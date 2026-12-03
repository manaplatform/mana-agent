"""Reconcile verified release files with the immutable PyPI version."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import shutil
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

from release_inventory import validate_manifest, verify_file
from release_plan import read_json, sha256


def snapshot(version: str) -> dict:
    try:
        with urlopen(f"https://pypi.org/pypi/mana-agent/{quote(version, safe='')}/json", timeout=20) as response:
            payload = json.load(response)
    except HTTPError as exc:
        if exc.code == 404:
            return {}
        raise
    if payload["info"]["version"] != version or payload["info"]["name"].lower() != "mana-agent":
        raise ValueError("PyPI returned the wrong project or version")
    results = {}
    for entry in payload["urls"]:
        name = entry["filename"]
        if name in results or entry.get("yanked"):
            raise ValueError(f"PyPI distribution is duplicated or yanked: {name}")
        results[name] = entry
    return results


def missing_files(expected: dict, published: dict) -> list[str]:
    for name, entry in published.items():
        if expected.get(name) != distribution_record(entry):
            raise ValueError(f"Published distribution conflicts with the verified artifact set: {name}")
    return sorted(expected.keys() - published.keys())


def distribution_record(entry: dict) -> dict:
    return {"sha256": entry["digests"]["sha256"], "size": entry["size"]}


def check_public_files(published: dict, expected: dict, *, destination: Path | None = None) -> None:
    for name, entry in published.items():
        url = urlsplit(entry["url"])
        if url.scheme != "https" or url.netloc != "files.pythonhosted.org" or not url.path.endswith("/" + name):
            raise ValueError(f"Invalid PyPI download URL for {name}")
        digest, size = hashlib.sha256(), 0
        target_file = (destination / name).open("xb") if destination is not None else nullcontext()
        with target_file as target, urlopen(entry["url"], timeout=60) as response:
            if response.geturl() != entry["url"]:
                raise ValueError(f"Unexpected PyPI download redirect for {name}")
            for block in iter(lambda: response.read(1024 * 1024), b""):
                size += len(block)
                if size > expected[name]["size"]:
                    raise ValueError(f"PyPI download is larger than the verified distribution: {name}")
                digest.update(block)
                if target is not None:
                    target.write(block)
        if expected[name] != {"sha256": digest.hexdigest(), "size": size}:
            raise ValueError(f"Downloaded PyPI distribution differs from the verified bytes: {name}")


def confirm(manifest: dict) -> None:
    files = manifest["core_distributions"]["files"]
    for delay in (0, 2, 4, 8, 16, 30):
        if delay:
            time.sleep(delay)
        published = snapshot(manifest["core_version"])
        if not missing_files(files, published):
            check_public_files(published, files)
            return
    raise RuntimeError("PyPI does not yet expose the complete verified distribution set")


def prepare(manifest: dict, dist: Path, output: Path) -> list[str]:
    files = manifest["core_distributions"]["files"]
    if {path.name for path in dist.iterdir()} != set(files):
        raise ValueError("PyPI handoff distribution inventory differs from the verified files")
    for name, entry in files.items():
        verify_file(dist / name, entry)
    published = snapshot(manifest["core_version"])
    missing = missing_files(files, published)
    check_public_files(published, files)
    output.mkdir(exist_ok=False)
    for name in missing:
        shutil.copyfile(dist / name, output / name)
    return missing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "confirm"))
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--dist", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--outputs-file", type=Path)
    args = parser.parse_args()
    if sha256(args.manifest) != args.digest:
        raise ValueError("PyPI handoff differs from the inventory verified before publication")
    manifest = read_json(args.manifest)
    validate_manifest(manifest)
    if args.operation == "confirm":
        confirm(manifest)
        return
    if args.dist is None or args.output is None or args.outputs_file is None:
        parser.error("prepare requires --dist, --output, and --outputs-file")
    missing = prepare(manifest, args.dist, args.output)
    with args.outputs_file.open("a", encoding="utf-8") as outputs:
        outputs.write("upload=" + ("true" if missing else "false") + "\n")
    print(f"{len(missing)} verified files remain to be uploaded.")


if __name__ == "__main__":
    main()
