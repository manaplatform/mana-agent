import { test, expect } from '@playwright/test'
import { compareReleases, immutableRelease, releaseAssetDigest, releaseDownloads } from '../src/main/updates'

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
