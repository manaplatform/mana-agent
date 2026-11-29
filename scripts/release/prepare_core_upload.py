"""Stage missing files for one immutable PyPI release after hash verification."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from bundle import sha256


def missing_files(local: dict[str, str], existing: list[dict]) -> list[str]:
    published = {}
    for row in existing:
        name, checksum = row["filename"], row["digests"]["sha256"]
        if name in published or name not in local or local[name] != checksum:
            raise ValueError(f"Published distribution conflicts with the verified artifact set: {name}")
        published[name] = checksum
    return sorted(local.keys() - published.keys())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--dist", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--outputs-file", required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"core-v[0-9][0-9a-z.]*", args.tag):
        parser.error("Invalid Core tag")
    wheel, = args.dist.glob("*.whl")
    sdist, = args.dist.glob("*.tar.gz")
    local = {path.name: sha256(path) for path in (wheel, sdist)}
    version = quote(args.tag.removeprefix("core-v"), safe="")
    try:
        with urlopen(f"https://pypi.org/pypi/mana-agent/{version}/json", timeout=20) as response:
            existing = json.load(response)["urls"]
    except HTTPError as exc:
        if exc.code != 404:
            raise
        existing = []

    missing = missing_files(local, existing)
    args.output.mkdir(exist_ok=False)
    for name in missing:
        shutil.copyfile(args.dist / name, args.output / name)
    with args.outputs_file.open("a", encoding="utf-8") as outputs:
        outputs.write("upload=" + ("true" if missing else "false") + "\n")
    print(f"{len(missing)} verified files remain to be uploaded.")


if __name__ == "__main__":
    main()
