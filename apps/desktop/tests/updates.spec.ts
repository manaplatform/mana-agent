import { test, expect } from '@playwright/test'
import { compareReleases, releaseDownloads } from '../src/main/updates'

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
