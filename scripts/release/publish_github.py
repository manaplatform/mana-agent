"""Verify and publish complete GitHub artifact sets from a protected release job."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from bundle import sha256
from desktop_release import verify_set
from tui_release import VERSION, verify

VERIFY = {"desktop": verify_set, "tui": verify}


def github(*args: str, capture=False, check=True):
    return subprocess.run(["gh", *args], text=True, capture_output=capture, check=check, timeout=240)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, choices=tuple(VERIFY))
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--assets", required=True, type=Path)
    args = parser.parse_args()
    prefix = f"{args.product}-v"
    version = args.tag.removeprefix(prefix)
    if not args.tag.startswith(prefix) or not VERSION.fullmatch(version):
        parser.error("Invalid product release tag")
    if os.environ.get("GH_REPO") != "manaplatform/mana-agent":
        parser.error("This publisher targets manaplatform/mana-agent")

    VERIFY[args.product](version, args.assets)
    current = github("api", f"repos/{os.environ['GH_REPO']}/commits/{args.tag}", "--jq", ".sha", capture=True).stdout.strip()
    if current != args.commit:
        raise RuntimeError("The release tag moved after validation")
    assets = sorted(args.assets.iterdir())
    lookup = github("release", "view", args.tag, "--json", "isDraft", "--jq", ".isDraft", capture=True, check=False)
    if lookup.returncode:
        title = f"Mana-Agent {'TUI' if args.product == 'tui' else 'Desktop'} {version}"
        create = ["release", "create", args.tag, "--draft", "--verify-tag", "--latest=false",
                  "--target", args.commit, "--title", title, "--generate-notes"]
        if "-" in version:
            create.append("--prerelease")
        github(*create, *(str(item) for item in assets))
    with tempfile.TemporaryDirectory(prefix="mana-staged-release-") as scratch:
        staged = Path(scratch)
        github("release", "download", args.tag, "--dir", scratch, "--pattern", "*")
        if {item.name for item in staged.iterdir()} != {item.name for item in assets}:
            raise RuntimeError("GitHub release inventory does not match the verified artifacts")
        for item in assets:
            if sha256(item) != sha256(staged / item.name):
                raise RuntimeError(f"GitHub release content differs for {item.name}")
    if lookup.returncode or lookup.stdout.strip() == "true":
        github("release", "edit", args.tag, "--draft=false", "--latest=false")
    else:
        print("The immutable GitHub release already contains the verified artifacts.")


if __name__ == "__main__":
    main()
