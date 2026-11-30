import { test, expect } from '@playwright/test'
import { compareReleases, completedRelease, immutableRelease, releaseAssetDigest, releaseDownloads } from '../src/main/updates'
import { signedSubject, sourceIdentity, verifyListedAsset } from '../src/main/release-provenance'

test('Desktop update metadata must match its architecture and canonical asset name', () => {
  const asset = { name: 'mana-agent-desktop-0.2.0-macos-arm64.dmg', sha256: 'a'.repeat(64) }
  const manifest = { schema: 1, version: '0.2.0', platform: 'macos', architecture: 'arm64', installers: { dmg: asset } }
  expect(releaseDownloads(manifest, '0.2.0', 'macos', 'arm64', ['dmg'])).toEqual([
    { ...asset, url: `https://github.com/manaplatform/mana-agent/releases/download/desktop-v0.2.0/${asset.name}` },
  ])
  expect(() => releaseDownloads(manifest, '0.2.0', 'macos', 'x64', ['dmg'])).toThrow()
  expect(() => releaseDownloads({ ...manifest, installers: { dmg: { ...asset, name: '../installer.dmg' } } },
    '0.2.0', 'macos', 'arm64', ['dmg'])).toThrow()
  expect(compareReleases('1.0.0-rc.10', '1.0.0-rc.9')).toBeGreaterThan(0)
  expect(compareReleases('1.0.0-rc.10', '1.0.0')).toBeLessThan(0)
})

test('Desktop trusts only published immutable releases and unique GitHub asset digests', () => {
  const digest = 'a'.repeat(64)
  const asset = { name: 'desktop-update-macos-arm64.json', state: 'uploaded', digest: `sha256:${digest}` }
  const release = { tag_name: 'desktop-v0.2.0', draft: false, immutable: true, prerelease: false, assets: [asset] }
  expect(immutableRelease(release, 'stable')).toEqual({ version: '0.2.0', assets: [asset] })
  expect(immutableRelease({ ...release, immutable: false }, 'stable')).toBeUndefined()
  expect(immutableRelease({ ...release, draft: true }, 'stable')).toBeUndefined()
  expect(immutableRelease({ ...release, tag_name: 'core-v0.2.0' }, 'stable')).toBeUndefined()
  const beta = { ...release, tag_name: 'desktop-v0.2.0-beta.1', prerelease: true }
  expect(immutableRelease(beta, 'stable')).toBeUndefined()
  expect(immutableRelease(beta, 'prerelease')?.version).toBe('0.2.0-beta.1')
  expect(immutableRelease({ ...beta, prerelease: false }, 'prerelease')).toBeUndefined()
  expect(releaseAssetDigest([asset], asset.name)).toBe(digest)
  expect(() => releaseAssetDigest([asset, asset], asset.name)).toThrow()
  expect(() => releaseAssetDigest([{ ...asset, state: 'starter' }], asset.name)).toThrow()
  expect(() => releaseAssetDigest([{ ...asset, digest: 'md5:123' }], asset.name)).toThrow()
})

test('Desktop considers only completed calendar-tag releases in the selected channel', () => {
  const digest = 'a'.repeat(64)
  const notes = [
    'Maintainer notes',
    '<!-- mana-release:begin -->',
    '<!-- mana-release status=complete inventory=' + digest + ' -->',
    '<!-- mana-release:end -->',
  ].join('\n')
  const asset = { name: 'mana-agent-desktop-0.2.0-macos-arm64.dmg', size: 100 }
  const row = { id: 123, tag_name: 'v2026.12.01.2', draft: false, prerelease: false, body: notes, assets: [asset] }
  expect(completedRelease(row, 'stable', 'macos', 'arm64', 'dmg')).toMatchObject({
    version: '0.2.0', tag: row.tag_name, id: row.id, digest,
  })
  for (const invalid of [
    { ...row, tag_name: 'v2026.02.29' },
    { ...row, tag_name: 'v2026.12.01.0' },
    { ...row, body: notes + '\n<!-- mana-release:end -->' },
    { ...row, body: notes.replace('status=complete', 'status=failed') },
    { ...row, assets: [asset, asset] },
    { ...row, draft: true },
  ]) {
    expect(completedRelease(invalid, 'stable', 'macos', 'arm64', 'dmg')).toBeUndefined()
  }
  const beta = { ...row, prerelease: true, assets: [{ ...asset, name: asset.name.replace('0.2.0', '0.2.0-beta.1') }] }
  expect(completedRelease(beta, 'stable', 'macos', 'arm64', 'dmg')).toBeUndefined()
  expect(completedRelease(beta, 'prerelease', 'macos', 'arm64', 'dmg')?.version).toBe('0.2.0-beta.1')
  const installer = { name: asset.name, sha256: digest }
  const manifest = { schema: 1, version: '0.2.0', platform: 'macos', architecture: 'arm64', installers: { dmg: installer } }
  expect(releaseDownloads(manifest, '0.2.0', 'macos', 'arm64', ['dmg'], row.tag_name)[0].url)
    .toContain('/releases/download/v2026.12.01.2/' + asset.name)
})

test('Desktop binds provenance to the exact release and manifest digest', () => {
  const digest = 'b'.repeat(64)
  const release = { id: 123, tag: 'v2026.12.01', version: '0.2.0', prerelease: false, digest }
  const manifest = {
    schema: 2, repository: 'manaplatform/mana-agent', release_id: 123, tag: release.tag,
    desktop_version: release.version, prerelease: false, source_commit: 'c'.repeat(40),
    workflow_run_id: '124', files: { 'setup.exe': { sha256: digest, size: 100 } },
  }
  const { files } = sourceIdentity(manifest, release)
  expect(() => sourceIdentity({ ...manifest, release_id: 124 }, release)).toThrow()
  expect(() => sourceIdentity({ ...manifest, tag: 'v2026.12.01.2' }, release)).toThrow()
  verifyListedAsset(files, 'setup.exe', digest, 100)
  expect(() => verifyListedAsset(files, 'setup.exe', digest, 101)).toThrow()
  const payload = {
    _type: 'https://in-toto.io/Statement/v1', predicateType: 'https://slsa.dev/provenance/v1',
    subject: [{ name: 'release-manifest.json', digest: { sha256: digest } }],
  }
  const bundle = { dsseEnvelope: { payloadType: 'application/vnd.in-toto+json',
    payload: Buffer.from(JSON.stringify(payload)).toString('base64') } }
  signedSubject(bundle, digest)
  expect(() => signedSubject(bundle, 'a'.repeat(64))).toThrow()
  expect(() => signedSubject({}, digest)).toThrow()
})
