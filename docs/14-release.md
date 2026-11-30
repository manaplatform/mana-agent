# Release

| Distribution | Version source | GitHub release |
| --- | --- | --- |
| Core and PyPI | `pyproject.toml` | `core-v<VERSION>` |
| Standalone TUI | Core version, mirrored in `apps/tui/release.json` | The same Core release |
| Desktop | `apps/desktop/package.json` and matching lockfile | `desktop-v<VERSION>` |

**Mana-Agent Release Creator** is the publishing workflow. A run selects
`all`, `desktop`, or `core`. Core includes the standalone TUI and production
PyPI. Prepare manifest versions and a changelog entry in a reviewed PR.
Stable releases use `X.Y.Z`. For beta releases, use PEP 440 `X.Y.ZbN` in Core
and TUI and SemVer `X.Y.Z-beta.N` in Desktop. Coordinated publishing requires
both selected versions to match the requested channel. A Desktop-only run
builds its verified Core wheel from the same commit and may bundle a different
Core version. A Core beta is available through `pip install --pre mana-agent`.

Historical releases and tags remain available. New source tags are generated
by the controller after verification. Stable Core can become GitHub's Latest
release. Desktop and beta releases use their product tags.

## Build and publish

Create the repository label `release-build` if needed. Apply it to a
same-repository PR targeting `main` to exercise all six native targets for
each product before merge. The run builds the PR merge commit with read-only
permissions and uploads verified artifacts. Remove and re-add the label
after changes that need another native run.

Once the workflow is on the default branch, dispatch a build-only run:

```sh
gh workflow run release-all.yml -R manaplatform/mana-agent --ref main \
  -f operation=build-only -f products=all -f channel=stable
gh run list -R manaplatform/mana-agent --workflow release-all.yml
```

Review the verified inventory, bundled Core digest, native smoke results, and
Core wheel and sdist installation results. For an authorized publication:

```sh
gh workflow run release-all.yml -R manaplatform/mana-agent --ref main \
  -f operation=publish -f products=all -f channel=stable
```

The workflow pins the dispatch commit, builds Core once, and verifies the selected
Desktop and TUI packages against the same wheel digest. It generates build-provenance
attestations, product manifests, checksum lists, SBOMs, and license notices.

The pinned `cryptography` release has no published wheel for Intel macOS or
Windows ARM64. The Core workflow builds one dependency wheel on each of those
native targets from the hash-pinned source and statically linked OpenSSL. Its
artifact is shared by the Desktop, TUI, and Core install smoke jobs for that
target. The dependency digest is recorded alongside the Core digest.

GitHub publication first stages and verifies every selected draft and reserves
its tag at the verified commit. PyPI then receives any missing verified
distributions. The workflow checks the public PyPI download bytes before
finalizing the GitHub releases. Follow the protected GitHub staging and
finalization approvals and the PyPI approval when Core is selected. Production
dispatches share one concurrency group, with one running and one pending
dispatch. Submit another dispatch after the active one finishes.

## One-time maintainer setup

1. Enable immutable releases in repository Settings. Confirm it with
   `gh api repos/manaplatform/mana-agent/immutable-releases --jq .enabled`
   using a repository admin account. The endpoint requires admin access, so
   the GitHub release reviewer confirms this setting before approving staging.
2. Use an active `main` branch ruleset with required PR approval and CI
   status checks. Add an active tag ruleset with `refs/tags/core-v*` and
   `refs/tags/desktop-v*` and rules to restrict updates and deletion. Keep tag
   creation available to the workflow's GitHub token.
3. Create `github-release` and `pypi` environments with required reviewers.
   Under deployment branches and tags, select an explicit branch rule for
   `main` in each environment.
4. In the `mana-agent` PyPI project, register a GitHub Trusted Publisher for
   owner `manaplatform`, repo `mana-agent`, workflow `release-all.yml`, and
   environment `pypi`. Retire the former `publish-pypi.yml` binding after its
   legacy runs have drained. The release creator uses short-lived OIDC credentials.

This setup uses standard GitHub-hosted runners in the public repository.
Desktop distribution uses ad-hoc-signed macOS packages and unsigned Windows
installers. See [Installation](02-installation.md) for platform security prompts.

## Recover a partial publication

If the verified set exists in all selected GitHub releases, dispatch recovery
using any tag from that transaction:

```sh
gh workflow run release-all.yml -R manaplatform/mana-agent --ref main \
  -f operation=recover -f recovery_tag=core-v0.17.0
```

Recovery verifies the original attestation, commit, and exact GitHub asset
inventory. It checks the public PyPI files and uploads only the missing files
from the verified draft. It then finalizes remaining drafts. Complete drafts
hold the original bytes even after the three-day Actions artifact retention
period. A version conflict, moved tag, mismatched digest, or unexpected asset
blocks publication.

If staging stopped before the drafts were complete, rerun the failed jobs of
the **original** run while its verified assets are available:

```sh
gh run rerun RUN_ID --failed -R manaplatform/mana-agent
```

If the original bytes expired or GitHub left an incomplete upload reservation,
first inspect the draft manifest, tags, and PyPI inventory. Escalate any public
or ambiguous state to a maintainer. An incomplete draft with no public upload
can be abandoned through an explicitly approved maintainer cleanup. Use the
original verified bytes whenever a public file or release already exists.

## Verification

```sh
actionlint .github/workflows/{release-all,release-desktop,release-tui,publish-pypi}.yml
python -m pytest -q tests/test_publish_pypi_workflow.py tests/test_package_version.py tests/runtime
npm --prefix apps/desktop run check
```

To check the release and build provenance from a downloaded file, see
[Installation](02-installation.md). For local native packaging, see
[Desktop development](electron-desktop.md).

## Release regression checks

The former tag and dispatch entry points overlapped. Each native builder also
made a separate wheel, so matching source SHAs did not establish byte identity.
The controller now validates the source, wheel digest, and full selected
inventory, then waits for GitHub staging and PyPI verification in that order.
The recovery tests cover tampering, tag conflicts, and retries after partial
publication. The pinned download action stores downloads by ID under a named
directory by default. A single-artifact download explicitly selects the
requested destination with `merge-multiple: true`; native matrix artifacts
stay in separate directories until duplicate names are checked.

An Intel macOS source wheel built with Rust 1.95 and SDK 27 had a 4-byte
aligned Mach-O string table. The loader rejected the extension at import.
The dependency builder pins Rust 1.99, preserves the linked macOS layout,
and exercises an import and encryption round trip before upload. OpenSSL
builds its providers into the static library so the extension stays usable
after the build directory is removed. The macOS TUI launcher passes the target
architecture explicitly to the C compiler.

**Do not reintroduce** tag-triggered packaging, per-product Core wheel builds,
or asset replacement during recovery. Keep source builds of native
dependencies scoped to architectures with verified wheel gaps, and keep the
original locked source and generated wheel digests in the release record.
