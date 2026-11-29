# Release

| Distribution | Version source | Release tag |
| --- | --- | --- |
| Core | `pyproject.toml` | `core-v<VERSION>` |
| Desktop | `apps/desktop/package.json` | `desktop-v<VERSION>` |
| TUI | `apps/tui/release.json` | `tui-v<VERSION>` |

## Independent releases

1. Update the selected distribution's version and the changelog.
2. Merge the release-ready commit to protected `main` after review and CI.
3. Create and push the matching annotated tag once the release is authorized.
   Product tag pushes build and verify artifacts.
4. Dispatch **Release Core**, **Release Desktop**, or **Release TUI** from
   protected `main` with the corresponding existing tag. A validation run
   is the default. Select `publish` for an authorized publication.

Core builds one wheel and one source distribution, checks metadata, and tests
clean installations of both. It publishes to the immutable PyPI registry.
Register PyPI Trusted Publisher bindings for owner `manaplatform`, repository
`mana-agent`, workflow `publish-pypi.yml` or `release-all.yml`, and environment
`pypi`. A GitHub Release event no longer starts a PyPI publication.

Desktop builds macOS DMGs and ZIP payloads, Windows NSIS installers, and Linux
AppImages and DEBs on architecture-matched runners. The validation job exercises
packaged applications and checks the full asset set, installer hashes, and
architecture-specific update manifests. TUI builds and verifies native portable
archives. Both use ARM64 and x64 runners and stage and compare a GitHub draft
before publication. The `github-desktop` and `github-tui` environments protect
those operations.

Set up the protected `desktop-signing` environment to enable official signing.
On macOS use `MAC_CSC_LINK`, `MAC_CSC_KEY_PASSWORD`, `APPLE_ID`,
`APPLE_APP_SPECIFIC_PASSWORD`, and `APPLE_TEAM_ID`. On Windows use
`WIN_CSC_LINK` and `WIN_CSC_KEY_PASSWORD`. Without official signing credentials,
macOS builds use ad-hoc signing and Windows installers are unsigned. Desktop
checks and downloads hash-verified installers from the selected channel.

## Coordinated release

Dispatch **Release all products** from protected `main` with three existing
product tags pointing at the same commit. All three verification jobs must pass
before the workflow can publish any product. PyPI and GitHub are independent
systems. If a provider fails during publication, the workflow logs identify the
completed products. The GitHub publisher verifies the assets of an existing
draft or published release before taking further action. Do not change a tag
or overwrite public assets to retry. Rerun failed jobs so they reuse the verified
artifact set from the same workflow run.

Historical tags and assets remain available. The former combined release
workflow and rolling `latest-dev` publication have been retired.

## Verification

```sh
python .github/scripts/validate_release_version.py --tag core-v0.17.0 --tag-prefix core-v
python scripts/release/desktop_release.py --tag desktop-v0.1.0
python scripts/release/tui_release.py --tag tui-v0.1.0
```

See [Desktop development](electron-desktop.md) for local builds,
[Testing](12-testing.md) for the project suite, and
[Contributing](../CONTRIBUTING.md) for review requirements.
