# Release

A maintainer publishes one GitHub Release. The **Mana-Agent release** workflow
builds and tests the tagged source, publishes or reuses Core on PyPI, verifies
the downloads, and updates that GitHub Release. Every native package includes
private Python and uses the same Core wheel.

| Distribution | Version source | Packages |
| --- | --- | --- |
| Core | `pyproject.toml` | PyPI wheel and sdist |
| Standalone TUI | Core version, mirrored in `apps/tui/release.json` | Windows ZIP or macOS and Linux tar.gz |
| Desktop | `apps/desktop/package.json` and its lockfile | macOS DMG and ZIP, Windows NSIS EXE, Linux AppImage and DEB |

Each native product covers ARM64 and x64 on macOS, Windows, and Linux. Stable
versions use `X.Y.Z`. For a prerelease, use PEP 440 `X.Y.ZbN` for Core and TUI
and SemVer `X.Y.Z-beta.N` for Desktop, and mark the GitHub Release as a
prerelease. Thus beta `1.0.0b1` is represented as `1.0.0-beta.1` by Desktop.
Desktop has its own version number and uses it for upgrade selection. Prepare
manifest versions and the changelog in a PR that passes CI.

The unreleased manifests specify Core and standalone TUI `1.0.0b1`, and
Desktop `0.5.1-beta.1`. Desktop and the standalone TUI bundle the same Core
wheel.
Review the candidate's CI, native package results, and representative P0-E0
evidence before publication. SWE-bench remains optional.
[Changelog](../CHANGELOG.md)

## Publish a release

1. In GitHub Releases, choose **Draft a new release**. In **Choose a tag**,
   create `vYYYY.MM.DD` and select `main` as the target. Use `vYYYY.MM.DD.1`,
   `vYYYY.MM.DD.2`, and so on if the date tag already exists.
2. Enter the release notes. Clear **Set as the latest release** if shown and
   select **This is a pre-release** for beta manifests.
3. Choose **Publish release**. Follow the Actions run from the managed status
   section in the release notes. Wait for **Verified downloads** before
   installing a package. The workflow promotes the newest completed stable
   release to Latest.

The tag identifies a release and its source. Product versions come from the
manifests at that commit. The workflow builds Core once and compares a complete
existing PyPI release with that build. When their archived files and permissions
match, the workflow uses the published wheel and source distribution for the
release and skips the PyPI upload. Desktop-only version bumps can keep the
existing Core and TUI version this way. If Core package contents change, bump
both the Core and TUI versions. The workflow runs the two native matrices in
parallel and verifies the complete inventory before publishing.
The original release notes stay outside the managed section. Checksums, SBOMs,
license notices, build reports, the manifest, and provenance accompany the
packages. [Installation and download verification](02-installation.md)

The public repository uses standard GitHub-hosted runners. macOS builds are
ad-hoc signed. Windows installers are unsigned. The installation guide
describes Gatekeeper, SmartScreen, and Linux compatibility.

## One-time maintainer setup

1. Keep **Immutable releases** disabled in repository settings. GitHub locks
   the asset list of an immutable release when the maintainer publishes it.
   Check the setting with
   `gh api repos/manaplatform/mana-agent/immutable-releases --jq .enabled`
   using a repository admin account. The workflow signs its own manifest and
   rejects a changed or conflicting asset.
2. Apply an active ruleset to `main` that requires a pull request before
   merging and successful CI checks. Set **Required approvals** to `0`.
   Retain deletion and force-push protection. The existing
   `ubuntu-latest / Python 3.12` and `Desktop / ubuntu-24.04` jobs can supply
   the required CI checks.
3. Create two active tag rulesets covering
   `refs/tags/v[0-9][0-9][0-9][0-9].*` in the REST ruleset conditions. In
   the tag rule editor use `v[0-9][0-9][0-9][0-9].*` as the tag pattern.
   Enable **Restrict creations** in one ruleset and grant **Always allow**
   bypass only to the release maintainers' team so they can create the tag
   from the release form. Enable **Restrict updates** and **Restrict
   deletions** in the other ruleset and leave its bypass list empty.
   Set the repository Actions variable `RELEASE_PUBLISHER_IDS` to those
   maintainers' comma-separated numeric GitHub user IDs. Resolve an ID with
   `gh api users/LOGIN --jq .id`. A rerun retains the original publisher's
   identity.
4. Create the `github-release` and `pypi` environments. In each, select
   **Selected branches and tags** and add a single **Tag** rule
   `v[0-9][0-9][0-9][0-9].*`. Leave required reviewers, wait timers, and
   custom deployment gates off. Keep GitHub Actions token permissions
   read-only by default. The workflow grants write access only to its
   publication and attestation jobs.
5. Add a GitHub Trusted Publisher with these values in the
   [PyPI project publishing settings](https://pypi.org/manage/project/mana-agent/settings/publishing/).

   | Field | Value |
   | --- | --- |
   | Owner | `manaplatform` |
   | Repository name | `mana-agent` |
   | Workflow name | `release-all.yml` |
   | Environment name | `pypi` |

   Check these values before releasing after a repository rename, workflow
   move, or environment change. Remove the old `publish-pypi.yml` binding
   after any legacy runs have drained. The job uses a short-lived OIDC credential.

After merging the workflow to `main` and applying these settings, publish
the first release from a commit containing the new workflow. Use a new Core
version or the same Core package contents as the complete PyPI release.

## Recover a partial publication

Open the Actions link in the failed release notes and rerun the failed jobs.
The workflow uses the original release ID, tag, source SHA, and Actions run
ID. It reuses retained Core, native, and attestation artifacts. Once frozen,
the original inventory hash is carried in the release notes across failures.
Do not remove the managed section during recovery.

```sh
gh run rerun RUN_ID --failed -R manaplatform/mana-agent
```

If PyPI succeeded before a GitHub upload failed, the rerun checks the public
PyPI distributions by size and SHA-256 and continues with missing GitHub
files. If only one of the two PyPI files exists, its bytes must match before
the other can be uploaded. GitHub uploads skip matching files. A moved tag,
different file or checksum, unknown upload reservation, or missing original
artifact blocks the run. Failed or incomplete releases do not offer verified
download links or Desktop updates.

GitHub Actions keeps release artifacts for up to 30 days, subject to
repository retention settings. If an original artifact has expired or been
deleted after the inventory was frozen, recover the original bytes before
continuing. A new build cannot stand in for previously published bytes.

### A beta was published as a stable GitHub Release

The [v2026.12.31 run](https://github.com/manaplatform/mana-agent/actions/runs/52962794519)
stopped in Resolve before any artifacts were built. Core and TUI were `1.0.0b1`
and Desktop was `0.5.1-beta.1`, while the publish event carried
`prerelease=false`. Resolve now reports the manifest versions, the flag, and
the setting to use when publishing.

Publish a new GitHub Release on a fresh date tag for the intended beta commit
with **This is a pre-release** selected. Editing the existing release leaves
the original publish event in place for reruns. The release-channel regression
case in `tests/test_publish_pypi_workflow.py` covers a stable event with beta
manifests and a matching prerelease event. **Do not reintroduce** allowing
manifest channels to disagree with each other or the publish event.

### A Desktop update conflicted with an existing PyPI release

In the [failed Desktop 0.1.4 run](https://github.com/manaplatform/mana-agent/actions/runs/47045866325),
`prepare_core_upload.py prepare` rejected the existing Core `0.17.2` wheel.
The rebuilt wheel and source distribution contained the same member files and
permissions as PyPI, but archive timestamps and SHA-256 hashes differed. The
old workflow froze the new archive hashes before checking PyPI. Its tests
covered byte-identical and partial uploads, leaving identical contents in
different archives uncovered.

The Core build now verifies the downloaded files by size and SHA-256, compares
archive members and their contents, and uses the original PyPI bytes for both
native builds and the frozen inventory. A complete pair with differing package
contents requires a new Core version. Partial uploads still require exact
matches for every published file. **Do not reintroduce** publishing a fresh
archive under an existing filename or relaxing hash checks after the inventory
has been frozen.

Publish from a new date tag on `main` that includes the fix. A rerun of the
failed tag uses the original commit and frozen inventory. The regression tests
are pending. Run `python -m pytest -q tests/test_publish_pypi_workflow.py -k 'reuse_published_core or partial_pypi_upload or exact_pypi'`
to check same-version reuse, corrupted downloads, and conflicts.

### PyPI rejected the Trusted Publisher

For `v2026.12.02.1` (Core `0.17.1`), GitHub finished the builds, attestation,
and inventory freeze. PyPI validated the GitHub OIDC token, then returned
`invalid-publisher` because it had no publisher matching the token's claims
for `release-all.yml` and `pypi`. Core `0.16.1`, the newest published version
at the time, records `publish-pypi.yml` as its publisher. The reusable Core
build keeps that filename, and the upload runs directly in `release-all.yml`.
[Failed Actions run](https://github.com/manaplatform/mana-agent/actions/runs/46948362585) · [Core 0.16.1 provenance](https://pypi.org/integrity/mana-agent/0.16.1/mana_agent-0.16.1-py3-none-any.whl/provenance)

Add the Trusted Publisher from [maintainer setup](#one-time-maintainer-setup)
on PyPI, then rerun the failed jobs in the original Actions run. The existing
tag and frozen artifacts are sufficient once PyPI accepts the same identity.
Verify that the `pypi` and `publish` jobs succeed, PyPI shows both `0.17.1`
distributions, and the original GitHub Release shows **Verified downloads**.
[PyPI token troubleshooting](https://docs.pypi.org/trusted-publishers/troubleshooting/#token-minting)

The public verification step can fail after an upload error because it
checks whether the frozen bytes still reached PyPI. The workflow records
the original upload step in the job summary when both steps fail.
**Do not reintroduce** the build-only `publish-pypi.yml` identity as the
coordinated publisher or bypass public byte verification during recovery.
Run `python -m pytest -q tests/test_publish_pypi_workflow.py -k 'publisher or pypi_upload or exact_pypi'`
to check the publisher, failure reporting, and reconciliation contracts.

### Authorization rejected zero required approvals

The `authorize` job previously failed with `Configure required PR reviews and
CI checks on main` when the active pull request rule set its required approval
count to zero, even with required CI checks configured. The script checked for
a positive count and treated a valid pull request rule as missing. Release
authorization now checks for an active pull request rule and at least one
required CI check. GitHub enforces the configured approval count, and release
authorization also checks the release publisher, source commit, and tag rules.

**Do not reintroduce** a minimum review count in the release gate. Preserve
the active pull request rule and nonempty required CI checks. The
`test_authorization_branch_rules` cases cover zero and positive approval counts
and rejection when either required branch rule is missing or CI is empty.
Regression test execution is pending.

If a release failed at `authorize` on the earlier script, publish from a new
date tag on `main` that includes the fix. GitHub reruns use the original ref
and commit. [GitHub workflow reruns](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)

### Native packaging failures

A local macOS bundle attempt could not resolve the pinned
`anthropic==0.125.0`. The wheel was present on public PyPI with the checksum
already in the runtime lock. For a local retry, use
`PIP_INDEX_URL=https://pypi.org/simple` and provide the exact wheel through a
local `PIP_FIND_LINKS` directory if needed. The bundler still checks the pinned
hash. **Do not reintroduce** an unpinned dependency or disable hash checks to
work around a local index lookup failure.

In the December 1 release, both Linux Desktop builds logged a missing project
homepage from Electron Builder and went on to staging with just an AppImage.
The Desktop package now declares its homepage for Debian metadata and packaging
errors exit nonzero. Staging still requires one installer of each format.

The pinned CPython 3.12.16 Windows ARM64 archive contains a root
`vcruntime140_1.dll` with an x64 PE header and ARM64EC metadata. Inspection
found no imports of this file in the archive's native ARM64 images. The
bundler removes this specific file by SHA-256 after verifying the archive and
before installing dependencies. Desktop and TUI then validate the remaining
native payloads. The ARM64 `vcruntime140.dll` stays in the bundle.

The Windows Desktop smoke run also failed after Playwright passed. NSIS
started a temporary child to perform the uninstall and the original process
exited before cleanup completed. The smoke test now runs a copy from outside
the installation with the final `_?=` argument, waits for it, and checks that
the installation directory is gone. [Release run](https://github.com/manaplatform/mana-agent/actions/runs/46664590970) · [NSIS command-line options](https://nsis.sourceforge.io/Docs/Chapter3.html#3.2.2)

During the next Windows ARM64 smoke run, cleanup of the scratch directory
failed with `WinError 5` on the copied uninstaller after a Playwright
failure. A transient handle on the executable can prevent Windows from
deleting it, although the log does not identify the process holding it. The
smoke script briefly retries Windows access-denied and sharing-violation
errors during scratch cleanup. A persistent cleanup error fails an otherwise
successful run. When smoke already failed, the script prints the cleanup
error and preserves the original failure.
[Windows ARM64 job](https://github.com/manaplatform/mana-agent/actions/runs/46740647269/job/142989570631) · [Windows file deletion](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-deletefile)

**Do not reintroduce** optional Debian packages, blanket architecture
exceptions for DLLs, or checks that run when only the first NSIS process has
exited. Preserve the original smoke failure if scratch cleanup also fails.
Run `python -m pytest -q tests/test_publish_pypi_workflow.py -k
'debian_metadata or windows_runtime or windows_desktop or desktop_smoke_workspace'` for the focused
regressions. For native verification, follow the [local packaging commands](electron-desktop.md#build-local-standalone-artifacts)
on Linux x64 and ARM64 and Windows x64 and ARM64. Check that both Linux
installers stage and smoke-test, Windows Desktop uninstalls, and Windows ARM64
starts the portable TUI without a system Python on `PATH`.

### macOS Desktop icon compilation and helper lookup

Release `v2026.12.03.1` failed at two different stages. The ARM64 job ran
Xcode 26.3 on macOS 15.8.2. `actool` started, but its asset runtime reported
missing CoreMedia and MediaToolbox symbols and terminated during Icon Composer
compilation. Both Desktop architectures now build and smoke-test on native
macOS 26 GitHub runners using the image's default Xcode. The checkout launcher
uses its existing legacy icon path on macOS versions that cannot render the
catalog. [ARM64 release job](https://github.com/manaplatform/mana-agent/actions/runs/46994955572/job/143880804532) · [GitHub-hosted macOS runner labels](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job)

The Intel job created and signed the package, but Electron aborted during the
DMG launch with `Unable to find helper app`. Electron Builder named the helper
bundles `Mana-Agent Desktop Helper…`, while the branding override set
`CFBundleName` to `Mana-Agent`. Electron uses `CFBundleName` to resolve branded
helper paths. Signature verification passed because the files it sealed were
present. Visible branding now uses `CFBundleDisplayName`, and Electron Builder
sets the internal bundle name to match the executable and helpers. The smoke
script validates the layout in both the DMG and update ZIP before launching
them. [Intel release job](https://github.com/manaplatform/mana-agent/actions/runs/46994955572/job/143880804422) · [Electron helper lookup](https://github.com/electron/electron/blob/v45.5.0/shell/app/electron_main_delegate_mac.mm) · [Electron bundle name lookup](https://github.com/electron/electron/blob/v45.5.0/shell/common/application_info_mac.mm)

**Do not reintroduce** an Xcode override that compiles the Icon Composer
catalog on a macOS 15 release host, or a `CFBundleName` branding override that
diverges from the packaged helper prefix. Run
`python -m pytest -q tests/test_publish_pypi_workflow.py -k 'macos_desktop or build_workflows'`
for the layout and runner regressions. Use the
[local packaging commands](electron-desktop.md#build-local-standalone-artifacts)
on macOS ARM64 and Intel to verify both installer formats, including the legacy
icon and the signature before and after launch. To check macOS 15 compatibility,
run the same smoke command there against the staged artifacts from the matching
macOS 26 architecture. Verify a fresh build from the corrected source. A rerun
of `v2026.12.03.1` uses its frozen source commit. Native package verification
is pending.

## Verification and regressions

```sh
python -m pytest -q tests/test_publish_pypi_workflow.py -k authorization
python -m pytest -q tests/test_publish_pypi_workflow.py
actionlint -ignore 'unexpected key "queue" for "concurrency" section' \
  .github/workflows/{ci,release-all,release-desktop,release-tui,publish-pypi}.yml
npm --prefix apps/desktop ci
npm --prefix apps/desktop run check
npm --prefix apps/desktop run test:e2e -- updates.spec.ts
```

On the first authorized release, confirm 12 native jobs, 10 Desktop packages,
six TUI archives, both PyPI downloads, and the verified asset inventory on the
original ID. Compare the installed Desktop and bundled Core versions to the
manifest. Confirm a Desktop client with the date-tag verifier can discover a
newer completed release. Older Desktop clients discover only the legacy
immutable product tags and need one manual download to gain this support.

Separate product tags and dispatches previously created overlapping
publication routes and required staging drafts. The published event now
authorizes one transaction for both products, and the frozen inventory
separates verified bytes from retries. The tests cover tag identity, missing
targets, conflicting assets, and interrupted publication. CI runs on branch
pushes and PRs so creating a release tag does not trigger a second Core build.
The actionlint filter applies to its outdated concurrency schema. GitHub
supports the [release queue](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency).
The v4 download
action nests a single artifact by name unless the destination is selected with
`merge-multiple: true`. Keep native artifacts separate until name collisions
and the complete matrix have been checked.

The pinned `cryptography` release lacks binaries for Intel macOS and
Windows ARM64. The Core workflow builds one dependency wheel per affected
target from hash-pinned source and statically linked OpenSSL, then shares it
with Core install smoke, Desktop, and TUI. The Intel macOS builder pins Rust
1.99 because Rust 1.95 with SDK 27 produced a Mach-O string table that was
rejected at import. The macOS TUI launcher passes the target architecture to
the C compiler explicitly.

**Do not reintroduce** product-tag or dispatch publishing, per-product Core
wheel builds, or replacement of conflicting public assets. Build every native
runtime from the same verified Core wheel and keep the original inventory on
recovery. Date-tag Desktop updates require a valid attestation and matching
installer bytes.
