"""Authorize, update, and reconcile one maintainer-published GitHub Release."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlencode

from prepare_core_upload import confirm
from release_inventory import BUNDLE, CHECKSUMS, MANIFEST, file_record, validate_manifest, verify_payload
from release_plan import REPO, TAG_POLICY, TARGETS, read_json, resolve, tag_date, validate_identity

REPO_ID = 1163361809
WORKFLOW = ".github/workflows/release-all.yml"
BASE = f"https://github.com/{REPO}"
BEGIN = "<!-- mana-release:begin -->"
END = "<!-- mana-release:end -->"
STATE = re.compile(r"<!-- mana-release status=(in-progress|failed|complete) inventory=(none|[a-f0-9]{64}) -->")


def github(*args: str, timeout: int = 300) -> str:
    return subprocess.run(["gh", *args], stdout=subprocess.PIPE, check=True, timeout=timeout, text=True).stdout


def api(endpoint: str, *args: str):
    return json.loads(github("api", f"repos/{REPO}/{endpoint}", *args))


def pages(endpoint: str) -> list:
    return [row for page in api(endpoint, "--paginate", "--slurp") for row in page]


def tag_commit(tag: str) -> str:
    reference = f"refs/tags/{tag}"
    matches = [row["object"] for row in api(f"git/matching-refs/tags/{tag}") if row["ref"] == reference]
    if len(matches) == 1:
        obj, = matches
        for _ in range(5):
            if obj["type"] == "commit":
                return obj["sha"]
            if obj["type"] != "tag":
                break
            obj = api(f"git/tags/{obj['sha']}")["object"]
    raise ValueError(f"Tag {tag} does not resolve to one Git commit")


def live_release(identity: dict) -> dict:
    validate_identity(identity)
    row = api(f"releases/{identity['release_id']}")
    if (row["id"] != identity["release_id"] or row["tag_name"] != identity["tag"]
            or row["draft"] is not False or not row["published_at"]
            or row["prerelease"] is not identity["prerelease"]
            or tag_commit(identity["tag"]) != identity["source_commit"]):
        raise ValueError("The published GitHub Release, tag, or source changed")
    return row


def authorize(event: dict, env: dict) -> tuple[dict, dict]:
    actors = {part.strip() for part in env["RELEASE_PUBLISHER_IDS"].split(",")}
    sender = str(event["sender"]["id"])
    if (env["GITHUB_EVENT_NAME"] != "release" or event["action"] != "published"
            or env["GITHUB_REPOSITORY"] != REPO or event["repository"]["full_name"] != REPO
            or event["repository"]["id"] != REPO_ID
            or not all(re.fullmatch(r"[1-9][0-9]*", actor) for actor in actors)
            or sender != env["GITHUB_ACTOR_ID"] or sender not in actors):
        raise ValueError("This event did not come from an authorized Mana-Agent release publisher")
    release = event["release"]
    tag = release["tag_name"]
    identity = {
        "schema": 2, "repository": REPO, "release_id": release["id"], "tag": tag,
        "source_commit": env["GITHUB_SHA"], "prerelease": release["prerelease"],
    }
    validate_identity(identity)
    if release["draft"] is not False or env["GITHUB_REF"] != f"refs/tags/{tag}":
        raise ValueError("The event does not identify a published release at the workflow tag")
    row = live_release(identity)
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != identity["source_commit"]:
        raise ValueError("The checkout differs from the release event commit")
    subprocess.run(["git", "merge-base", "--is-ancestor", identity["source_commit"], "refs/remotes/origin/main"],
                   check=True)
    rules = api("rules/branches/main")
    if not any(rule["type"] == "pull_request" for rule in rules):
        raise ValueError("Configure an active pull request rule on main")
    if not any(rule["type"] == "required_status_checks" and rule["parameters"]["required_status_checks"]
               for rule in rules):
        raise ValueError("Configure required CI checks in an active ruleset on main")
    protections = set()
    for ruleset in pages("rulesets?includes_parents=true&per_page=100"):
        if ruleset["target"] == "tag" and ruleset["enforcement"] == "active":
            details = api(f"rulesets/{ruleset['id']}")
            condition = details["conditions"]["ref_name"]
            if not condition["exclude"] and f"refs/tags/{TAG_POLICY}" in condition["include"]:
                protections.update(rule["type"] for rule in details["rules"])
    if not {"creation", "update", "deletion"} <= protections:
        raise ValueError("Configure active creation, update, and deletion rules for release tags")
    return identity, row


def require_environment(name: str) -> None:
    info = api(f"environments/{name}")
    policy = info["deployment_branch_policy"] or {}
    selected = api(f"environments/{name}/deployment-branch-policies?per_page=100")
    if (not policy.get("custom_branch_policies") or selected["total_count"] != 1
            or [(row["name"], row["type"]) for row in selected["branch_policies"]] != [(TAG_POLICY, "tag")]
            or any(rule["type"] != "branch_policy" for rule in info["protection_rules"])):
        raise ValueError(f"Configure {name} for the protected date-tag pattern without approval or wait rules")


def managed(body: str) -> tuple[tuple[int, int] | None, str | None, str | None]:
    if BEGIN not in body and END not in body:
        return None, None, None
    if body.count(BEGIN) != 1 or body.count(END) != 1:
        raise ValueError("Release notes have duplicate or incomplete managed markers")
    start = body.index(BEGIN)
    end = body.index(END)
    section = body[start:end].splitlines()
    if len(section) < 2 or section[0] != BEGIN or not section[1].startswith("<!-- mana-release "):
        raise ValueError("Release notes have an invalid managed section")
    state = STATE.fullmatch(section[1])
    if state is None:
        raise ValueError("Release notes have an invalid managed status")
    status, digest = state.groups()
    if status == "complete" and digest == "none":
        raise ValueError("Completed release is missing its inventory hash")
    return (start, end + len(END)), status, None if digest == "none" else digest


def notes(body: str, status: str, inventory: str | None, content: str) -> str:
    span, _, frozen = managed(body)
    if frozen is not None and inventory is not None and frozen != inventory:
        raise ValueError("This release is already bound to a different verified inventory")
    block = f"{BEGIN}\n<!-- mana-release status={status} inventory={inventory or frozen or 'none'} -->\n\n{content}\n\n{END}"
    if span is None:
        return f"{body}\n\n{block}" if body else block
    return body[:span[0]] + block + body[span[1]:]


def set_status(identity: dict, status: str, content: str, *, inventory: str | None = None,
               title: str | None = None, latest: bool = False) -> None:
    row = live_release(identity)
    body = row.get("body") or ""
    _, previous, frozen = managed(body)
    if previous == "complete" and status == "in-progress":
        if inventory is not None and frozen != inventory:
            raise ValueError("This release is already bound to a different verified inventory")
        return
    payload = notes(body, status, inventory, content)
    params = ["--method", "PATCH", "-f", f"body={payload}", "-f", f"make_latest={'true' if latest else 'false'}"]
    if title is not None:
        params.extend(("-f", f"name={title}"))
    updated = api(f"releases/{identity['release_id']}", *params)
    if updated["body"] != payload or (title is not None and updated["name"] != title):
        raise RuntimeError("GitHub did not store the expected release title and notes")


def attest(manifest: dict, path: Path, bundle: Path) -> None:
    ref = f"refs/tags/{manifest['tag']}"
    for delay in (0, 3, 8):
        if delay:
            time.sleep(delay)
        try:
            github("attestation", "verify", str(path), "--repo", REPO, "--bundle", str(bundle),
                   "--deny-self-hosted-runners",
                   "--cert-identity", f"{BASE}/{WORKFLOW}@{ref}", "--source-ref", ref,
                   "--source-digest", manifest["source_commit"], "--predicate-type", "https://slsa.dev/provenance/v1")
            return
        except subprocess.CalledProcessError:
            if delay == 8:
                raise


def verified_inventory(identity: dict, run_id: str, metadata: Path, bundle: Path) -> tuple[dict, dict]:
    path = metadata / MANIFEST
    manifest = read_json(path)
    validate_manifest(manifest)
    if any(manifest[key] != value for key, value in identity.items()) or manifest["workflow_run_id"] != run_id:
        raise ValueError("The inventory belongs to a different release, commit, or workflow run")
    attest(manifest, path, bundle)
    return manifest, {**manifest["files"], MANIFEST: file_record(path), BUNDLE: file_record(bundle)}


def reservation_label(run_id: str) -> str:
    return f"Mana-Agent release run {run_id}"


def has_run_marker(row: dict, run_id: str) -> bool:
    return (row.get("label") == reservation_label(run_id)
            and (row.get("uploader") or {}).get("login") == "github-actions[bot]")


def own_reservation(row: dict, run_id: str) -> bool:
    return (row["state"] == "starter" and row["size"] == 0 and not row.get("digest")
            and has_run_marker(row, run_id))


def assets(identity: dict, expected: dict, run_id: str) -> tuple[dict[str, dict], dict[str, int]]:
    present = {}
    reserved = {}
    for row in pages(f"releases/{identity['release_id']}/assets?per_page=100"):
        name = row["name"]
        if name in present or name in reserved or name not in expected:
            raise ValueError(f"Unexpected or duplicate GitHub release asset: {name}")
        if own_reservation(row, run_id):
            reserved[name] = row["id"]
        elif (row["state"] == "uploaded" and row.get("digest") == f"sha256:{expected[name]['sha256']}"
              and row["size"] == expected[name]["size"]):
            present[name] = row
        else:
            raise ValueError(f"GitHub release asset {name} conflicts with the attested inventory")
    return present, reserved


def publish_assets(identity: dict, expected: dict, paths: dict[str, Path], run_id: str) -> None:
    present, reserved = assets(identity, expected, run_id)
    endpoint = f"https://uploads.github.com/repos/{REPO}/releases/{identity['release_id']}/assets"
    for name, path in paths.items():
        if name in present:
            continue
        if name in reserved:
            settled, pending = assets(identity, expected, run_id)
            if name in settled:
                continue
            if name in pending:
                print(f"Retrying empty workflow upload reservation for {name}")
                github("api", f"repos/{REPO}/releases/assets/{pending[name]}", "--method", "DELETE")
        query = urlencode({"name": name, "label": reservation_label(run_id)})
        try:
            github("api", f"{endpoint}?{query}", "--method", "POST",
                   "-H", "Content-Type: application/octet-stream", "--input", str(path), timeout=1800)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            # GitHub may have saved the complete file before the response failed.
            if name not in assets(identity, expected, run_id)[0]:
                raise

    present, _ = assets(identity, expected, run_id)
    missing = expected.keys() - present.keys()
    if missing:
        raise RuntimeError(f"GitHub release is missing verified assets: {', '.join(sorted(missing))}")

    # GitHub displays labels in place of filenames. Keep the run marker on
    # upload reservations and give each verified file its own display label.
    for name, row in present.items():
        if has_run_marker(row, run_id):
            time.sleep(1)  # Space out GitHub mutations to avoid secondary rate limits.
            updated = api(f"releases/assets/{row['id']}", "--method", "PATCH", "-f", f"label={name}")
            if updated["label"] != name or updated["name"] != name:
                raise RuntimeError(f"GitHub did not store the expected display label for {name}")


def complete_notes(manifest: dict, provenance_url: str) -> str:
    from desktop_release import FORMATS, expected_name

    tag = manifest["tag"]
    base = f"{BASE}/releases/download/{tag}"
    core, desktop = manifest["core_version"], manifest["desktop_version"]
    install = f"pip install {'--pre ' if manifest['prerelease'] else ''}mana-agent=={core}"
    desktop_rows = []
    tui_rows = []
    for target in TARGETS:
        system, arch = target.rsplit("-", 1)
        formats = [f"[{fmt}]({base}/{expected_name(desktop, system, arch, fmt)})" for fmt in FORMATS[system]]
        extension = "zip" if system == "windows" else "tar.gz"
        portable = f"mana-agent-tui-{core}-{target}.{extension}"
        label = {"macos": "macOS", "windows": "Windows", "linux": "Linux"}[system]
        desktop_rows.append(f"| {label} {arch} | {' · '.join(formats)} |")
        tui_rows.append(f"| {label} {arch} | [{extension}]({base}/{portable}) |")
    return "\n".join([
        "## Verified downloads",
        "",
        f"Desktop **{desktop}** bundles Core **{core}**. Standalone TUI and PyPI both use **{core}**.",
        f"Source commit: [`{manifest['source_commit']}`]({BASE}/commit/{manifest['source_commit']}).",
        "",
        "### Desktop",
        "",
        "| Operating system | Installers |",
        "| --- | --- |",
        *desktop_rows,
        "",
        "### Standalone TUI",
        "",
        "| Operating system | Archive |",
        "| --- | --- |",
        *tui_rows,
        "",
        f"**PyPI:** `{install}` · [mana-agent {core}](https://pypi.org/project/mana-agent/{core}/)",
        "",
        f"[SHA-256 checksums]({base}/{CHECKSUMS}) · [Release manifest]({base}/{MANIFEST}) · "
        f"[Sigstore bundle]({base}/{BUNDLE}) · [Build provenance]({provenance_url})",
        "",
        "macOS packages are ad-hoc signed. Windows installers are unsigned. Verify the checksum before opening a package.",
    ])


def is_latest_stable(release: dict) -> bool:
    if release["prerelease"]:
        return False
    order = (release["published_at"], release["id"])
    for row in pages("releases?per_page=100"):
        if row["draft"] or row["prerelease"] or (row["published_at"], row["id"]) <= order:
            continue
        try:
            tag_date(row["tag_name"])
            if managed(row.get("body") or "")[1] == "complete":
                return False
        except ValueError:
            continue
    return True


def output(**values) -> None:
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as target:
        for key, value in values.items():
            target.write(f"{key}={value}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("authorize", "start", "resolve", "freeze", "publish", "fail"))
    parser.add_argument("--identity", default=os.getenv("RELEASE_IDENTITY"))
    parser.add_argument("--core", type=Path, default=Path("core-artifact"))
    parser.add_argument("--native", type=Path, default=Path("native"))
    parser.add_argument("--metadata", type=Path, default=Path("release-metadata"))
    parser.add_argument("--bundle", type=Path, default=Path("release-proof") / BUNDLE)
    args = parser.parse_args()
    if os.environ["GITHUB_REPOSITORY"] != REPO:
        parser.error(f"This publisher targets {REPO}")
    run_id = os.environ["GITHUB_RUN_ID"]
    run_url = f"{BASE}/actions/runs/{run_id}"
    if args.operation == "authorize":
        identity, row = authorize(read_json(Path(os.environ["GITHUB_EVENT_PATH"])), os.environ)
        _, _, frozen = managed(row.get("body") or "")
        output(identity=json.dumps(identity, separators=(",", ":")), frozen=str(frozen is not None).lower())
        return

    identity = json.loads(args.identity)
    row = live_release(identity)
    if args.operation == "start":
        set_status(identity, "in-progress", f"Builds and verification are in progress. [Actions run]({run_url})")
        return
    if args.operation == "fail":
        set_status(identity, "failed", f"Build or publication is incomplete. [Inspect or rerun the Actions run]({run_url}).")
        return
    if row["immutable"]:
        raise ValueError("The GitHub Release is immutable. Its assets cannot be added after publication.")
    if args.operation == "resolve":
        require_environment("github-release")
        require_environment("pypi")
        output(plan=json.dumps(resolve(identity), separators=(",", ":")))
        return

    manifest, expected = verified_inventory(identity, run_id, args.metadata, args.bundle)
    digest = expected[MANIFEST]["sha256"]
    _, _, frozen = managed(row.get("body") or "")
    if frozen is not None and frozen != digest:
        raise ValueError("The retained inventory differs from the one recorded before publication")
    if args.operation == "freeze":
        assets(identity, expected, run_id)
        set_status(identity, "in-progress", f"Builds verified. Publication is in progress. [Actions run]({run_url})",
                   inventory=digest)
        output(digest=digest)
        return

    if frozen != digest:
        raise ValueError("GitHub release has no matching inventory recorded before PyPI publication")
    confirm(manifest)
    paths = verify_payload(manifest, args.core, args.native, args.metadata)
    live_release(identity)
    publish_assets(identity, expected, {**paths, MANIFEST: args.metadata / MANIFEST, BUNDLE: args.bundle}, run_id)
    title = f"{identity['tag']} · Desktop {manifest['desktop_version']} · Core and TUI {manifest['core_version']}"
    url = args.bundle.with_name("attestation-url.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(re.escape(f"{BASE}/attestations/") + r"[A-Za-z0-9_-]+", url):
        raise ValueError("Invalid URL for the GitHub build attestation")
    set_status(identity, "complete", complete_notes(manifest, url),
               inventory=digest, title=title, latest=is_latest_stable(row))


if __name__ == "__main__":
    main()
