"""Stage GitHub drafts and finish an attested transaction after PyPI reconciliation."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from prepare_core_upload import confirm, missing_files, snapshot
from release_inventory import MANIFEST, file_record, validate_manifest, verify_file
from release_plan import CORE_VERSION, DESKTOP_VERSION, REPO, read_json


def github(*args: str, stdout=None, timeout: int = 300) -> str:
    result = subprocess.run(["gh", *args], stdout=stdout or subprocess.PIPE, check=True, timeout=timeout)
    return result.stdout.decode("utf-8") if stdout is None else ""


def api(endpoint: str, *args: str):
    return json.loads(github("api", f"repos/{REPO}/{endpoint}", *args))


def pages(endpoint: str) -> list:
    return [row for page in api(endpoint, "--paginate", "--slurp") for row in page]


def environment(name: str) -> None:
    info = api(f"environments/{name}")
    protection = info["protection_rules"]
    policy = info["deployment_branch_policy"] or {}
    branches = (api(f"environments/{name}/deployment-branch-policies?per_page=100")["branch_policies"]
                if policy.get("custom_branch_policies") else ())
    if (not policy.get("custom_branch_policies")
            or [(row["name"], row["type"]) for row in branches] != [("main", "branch")]
            or not any(rule["type"] == "required_reviewers" and rule["reviewers"] for rule in protection)):
        raise ValueError(f"Configure the {name} environment for main with required reviewers")


def tag_protection(products) -> None:
    rulesets = pages("rulesets?per_page=100")
    patterns = set()
    for ruleset in rulesets:
        if ruleset["target"] != "tag" or ruleset["enforcement"] != "active":
            continue
        details = api(f"rulesets/{ruleset['id']}")
        conditions = details["conditions"]["ref_name"]
        if not conditions["exclude"] and {"update", "deletion"} <= {rule["type"] for rule in details["rules"]}:
            patterns.update(conditions["include"])
    for product in products:
        if f"refs/tags/{product}-v*" not in patterns:
            raise ValueError(f"Configure an active tag ruleset preventing changes to {product}-v*")


def preflight(products) -> None:
    branch = api("rules/branches/main")
    if not any(rule["type"] == "pull_request" and rule["parameters"]["required_approving_review_count"] > 0
               for rule in branch) or not any(rule["type"] == "required_status_checks"
                                             and rule["parameters"]["required_status_checks"] for rule in branch):
        raise ValueError("Configure reviewed pull requests and required CI checks on main")
    environment("github-release")
    if "core" in products:
        environment("pypi")
    tag_protection(products)


def releases() -> list:
    return pages("releases?per_page=100")


def lookup(rows: list, tag: str):
    matches = [row for row in rows if row["tag_name"] == tag]
    if len(matches) > 1:
        raise ValueError(f"Multiple GitHub releases for {tag}")
    return next(iter(matches), None)


def tag_commit(tag: str) -> str | None:
    reference = f"refs/tags/{tag}"
    objects = [row["object"] for row in api(f"git/matching-refs/tags/{tag}") if row["ref"] == reference]
    if not objects:
        return None
    obj, = objects
    for _ in range(5):
        if obj["type"] == "commit":
            return obj["sha"]
        if obj["type"] != "tag":
            break
        obj = api(f"git/tags/{obj['sha']}")["object"]
    raise ValueError(f"Tag {tag} does not resolve to a Git commit")


def asset_rows(release: dict) -> dict:
    assets = {}
    for row in pages(f"releases/{release['id']}/assets?per_page=100"):
        name = row["name"]
        digest = row.get("digest")
        if name in assets or row["state"] != "uploaded" or not isinstance(digest, str) or not digest.startswith("sha256:"):
            raise ValueError(f"GitHub has an incomplete or conflicting asset: {name}")
        assets[name] = row
    return assets


def verified_assets(release: dict, expected: dict, *, complete: bool) -> dict:
    assets = asset_rows(release)
    for name, row in assets.items():
        if expected.get(name) != {"sha256": row["digest"].removeprefix("sha256:"), "size": row["size"]}:
            raise ValueError(f"GitHub release asset differs from the attested inventory: {name}")
    if complete and set(assets) != set(expected):
        raise ValueError(f"GitHub draft {release['tag_name']} is missing verified assets")
    return assets


def verify_attestation(manifest: dict, path: Path) -> None:
    for delay in (0, 3, 8):
        if delay:
            time.sleep(delay)
        try:
            github("attestation", "verify", str(path), "--repo", REPO, "--deny-self-hosted-runners",
                   "--signer-workflow", f"{REPO}/.github/workflows/release-all.yml",
                   "--source-ref", "refs/heads/main", "--source-digest", manifest["source_commit"])
            return
        except subprocess.CalledProcessError:
            if delay == 8:
                raise


def expected_assets(manifest_path: Path, release: dict) -> dict:
    return {**release["files"], MANIFEST: file_record(manifest_path)}


def verify_release(row: dict, release: dict, commit: str) -> str | None:
    tag = release["tag"]
    tagged = tag_commit(tag)
    if ((tagged and tagged != commit) or (not tagged and row["target_commitish"] != commit)
            or row["name"] != release["title"] or row["prerelease"] != release["prerelease"]):
        raise ValueError(f"GitHub release {tag} points to a different source or release identity")
    if not row["draft"] and (not row["immutable"] or not tagged):
        raise ValueError(f"Published release {tag} is missing its immutable tag or release protection")
    return tagged


def create_draft(release: dict, commit: str, previous: str | None) -> None:
    tag = release["tag"]
    args = ["--method", "POST", "-f", f"tag_name={tag}", "-f", f"target_commitish={commit}"]
    if previous:
        args.extend(("-f", f"previous_tag_name={previous}"))
    generated = api("releases/generate-notes", *args)["body"]
    notes = (f"{generated.strip()}\n\nBuilt from commit `{commit}`.\n\n"
             "See `SHA256SUMS` and the release manifest for asset verification. "
             "Verify the installer or archive before opening it.\n")
    with tempfile.TemporaryDirectory(prefix="mana-release-notes-") as scratch:
        file = Path(scratch) / "release-notes.md"
        file.write_text(notes, encoding="utf-8")
        options = ["--prerelease"] if release["prerelease"] else []
        github("release", "create", tag, "--repo", REPO, "--draft", "--latest=false", "--target", commit,
               "--title", release["title"], "--notes-file", str(file), *options)


def download_asset(row: dict, output: Path) -> None:
    with output.open("xb") as handle:
        github("api", f"repos/{REPO}/releases/assets/{row['id']}", "-H", "Accept: application/octet-stream", stdout=handle)


def verify_all_drafts(manifest_path: Path, manifest: dict, rows: list) -> dict:
    verified = {}
    for product, release in manifest["releases"].items():
        row = lookup(rows, release["tag"])
        if row is None:
            raise ValueError(f"GitHub release {release['tag']} is missing")
        verify_release(row, release, manifest["source_commit"])
        assets = verified_assets(row, expected_assets(manifest_path, release), complete=True)
        verified[product] = (row, assets)
    return verified


def stage(inventory: Path, manifest_path: Path, manifest: dict, rows: list) -> None:
    commit = manifest["source_commit"]
    for product, release in manifest["releases"].items():
        folder = inventory / product
        if {path.name for path in folder.iterdir()} != set(release["files"]):
            raise ValueError(f"Local {product} inventory has unexpected or missing assets")
        for name, entry in release["files"].items():
            verify_file(folder / name, entry)
        tag = release["tag"]
        tagged = tag_commit(tag)
        if tagged and tagged != commit:
            raise ValueError(f"Release tag {tag} already points to a different source commit")
        if (row := lookup(rows, tag)) is not None:
            verify_release(row, release, commit)
            verified_assets(row, expected_assets(manifest_path, release), complete=not row["draft"])
    for product, release in manifest["releases"].items():
        tag = release["tag"]
        row = lookup(rows, tag)
        if row is None:
            previous = next((row["tag_name"] for row in rows if not row["draft"]
                             and row["tag_name"].startswith(f"{product}-v")
                             and (release["prerelease"] or not row["prerelease"])), None)
            create_draft(release, commit, previous)
            row = lookup(releases(), tag)
            if row is None:
                raise RuntimeError(f"New GitHub draft {tag} is unavailable")
        verify_release(row, release, commit)
        assets = verified_assets(row, expected_assets(manifest_path, release), complete=False)
        candidates = [manifest_path, *(inventory / product / name for name in sorted(release["files"]))]
        missing = [str(path) for path in candidates if path.name not in assets]
        if missing:
            if not row["draft"]:
                raise ValueError(f"The published release {tag} is incomplete")
            github("release", "upload", tag, *missing, "--repo", REPO, timeout=1800)


def prepare(inventory: Path | None, recovery: str | None, handoff: Path) -> None:
    handoff.mkdir(exist_ok=False)
    manifest_path = handoff / MANIFEST
    rows = releases()
    if inventory:
        shutil.copyfile(inventory / MANIFEST, manifest_path)
    else:
        pattern = CORE_VERSION if recovery.startswith("core-v") else DESKTOP_VERSION
        product, _, version = recovery.partition("-v")
        if product not in ("core", "desktop") or not pattern.fullmatch(version):
            raise ValueError("Recovery requires an existing core-v or desktop-v release tag")
        row = lookup(rows, recovery)
        if row is None:
            raise ValueError(f"No staged GitHub release exists for {recovery}")
        asset = asset_rows(row).get(MANIFEST)
        if asset is None or not 0 < asset["size"] < 1024 * 1024:
            raise ValueError("Recovery needs the original attested release manifest")
        download_asset(asset, manifest_path)

    manifest = read_json(manifest_path)
    validate_manifest(manifest)
    if recovery and recovery not in {release["tag"] for release in manifest["releases"].values()}:
        raise ValueError("Recovery tag differs from the attested transaction")
    verify_attestation(manifest, manifest_path)
    preflight(manifest["releases"])
    selected_core = "core" in manifest["releases"]
    if selected_core:
        published = snapshot(manifest["core_version"])
        missing_files(manifest["core_distributions"]["files"], published)
    if inventory:
        stage(inventory, manifest_path, manifest, rows)

    verified = verify_all_drafts(manifest_path, manifest, releases())
    commit = manifest["source_commit"]
    if selected_core:
        dist = handoff / "dist"
        dist.mkdir()
        for name, entry in manifest["core_distributions"]["files"].items():
            download_asset(verified["core"][1][name], dist / name)
            verify_file(dist / name, entry)

    for release in manifest["releases"].values():
        tag = release["tag"]
        if tag_commit(tag) is None:
            github("api", f"repos/{REPO}/git/refs", "--method", "POST", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={commit}")
        if tag_commit(tag) != commit:
            raise RuntimeError(f"GitHub did not reserve {tag} at the verified commit")


def finalize(handoff: Path) -> None:
    path = handoff / MANIFEST
    manifest = read_json(path)
    validate_manifest(manifest)
    verify_attestation(manifest, path)
    verified = verify_all_drafts(path, manifest, releases())
    for release in manifest["releases"].values():
        if tag_commit(release["tag"]) != manifest["source_commit"]:
            raise ValueError(f"Release tag {release['tag']} moved after staging")
    if "core" in verified:
        confirm(manifest)
    for product, (row, _) in verified.items():
        if row["draft"]:
            latest = product == "core" and not row["prerelease"]
            github("release", "edit", row["tag_name"], "--repo", REPO, "--draft=false",
                   f"--latest={'true' if latest else 'false'}")
    final = verify_all_drafts(path, manifest, releases())
    if any(row["draft"] for row, _ in final.values()):
        raise RuntimeError("A selected release remains a draft")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("preflight", "stage", "recover", "finalize"))
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--tag")
    parser.add_argument("--handoff", type=Path)
    parser.add_argument("--plan")
    args = parser.parse_args()
    if os.getenv("GH_REPO") != REPO:
        parser.error(f"This publisher targets {REPO}")
    if args.operation == "preflight":
        preflight(json.loads(args.plan)["releases"] if args.plan else ())
        return
    if args.handoff is None:
        parser.error(f"{args.operation} requires --handoff")
    if args.operation == "finalize":
        finalize(args.handoff)
    elif args.operation == "stage":
        if args.inventory is None:
            parser.error("stage requires --inventory")
        prepare(args.inventory, None, args.handoff)
    else:
        if not args.tag:
            parser.error("recover requires --tag")
        prepare(None, args.tag, args.handoff)


if __name__ == "__main__":
    main()
