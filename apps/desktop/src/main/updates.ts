import { app, net } from 'electron'
import { createWriteStream } from 'node:fs'
import { rename, unlink } from 'node:fs/promises'
import { randomUUID, createHash } from 'node:crypto'
import { Readable, Transform } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { dirname, join } from 'node:path'
import type { Update, UpdateChannel } from '../contracts'

const repo = 'manaplatform/mana-agent'
const hosts = new Set(['github.com', 'api.github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'])
const versionShape = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(alpha|beta|rc)\.(0|[1-9]\d*))?$/
type Installer = { name: string; sha256: string; url: string }
type Candidate = Update & { downloads: Installer[] }

function versionParts(version: string): number[] | undefined {
  const match = versionShape.exec(version)
  if (!match) return
  const stages = { alpha: 0, beta: 1, rc: 2 }
  const stage = match[4] ? stages[match[4] as keyof typeof stages] : 3
  return [...match.slice(1, 4).map(Number), stage, Number(match[5] || 0)]
}

export function compareReleases(a: string, b: string): number {
  const left = versionParts(a)
  const right = versionParts(b)
  if (!left || !right) throw new Error('Invalid Desktop release version.')
  for (let i = 0; i < left.length; i += 1) {
    if (left[i] !== right[i]) return left[i] > right[i] ? 1 : -1
  }
  return 0
}

async function github(url: URL, allowRedirects = true, redirects = 0): Promise<Response> {
  if (url.protocol !== 'https:' || !hosts.has(url.hostname) || url.username || url.password || url.port || redirects > 3) {
    throw new Error('Invalid GitHub release URL.')
  }
  const response = await net.fetch(url.toString(), { redirect: 'manual', signal: AbortSignal.timeout(120_000) })
  const location = response.headers.get('location')
  if (allowRedirects && response.status >= 300 && response.status < 400 && location) {
    return github(new URL(location, url), true, redirects + 1)
  }
  if (!response.ok) throw new Error(`GitHub release request failed (HTTP ${response.status}).`)
  return response
}

async function json(url: URL, maximum: number, digest?: string): Promise<unknown> {
  const response = await github(url, digest !== undefined)
  if (!response.body) throw new Error('GitHub did not return release metadata.')
  const reader = response.body.getReader()
  let length = 0
  const chunks: Buffer[] = []
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      length += value.byteLength
      if (length > maximum) throw new Error('GitHub release metadata exceeded its size limit.')
      chunks.push(Buffer.from(value))
    }
  } finally {
    await reader.cancel()
  }
  const bytes = Buffer.concat(chunks)
  if (digest && createHash('sha256').update(bytes).digest('hex') !== digest) {
    throw new Error('Update manifest differs from its GitHub release asset.')
  }
  return JSON.parse(bytes.toString('utf-8')) as unknown
}

const formatByOS = {
  darwin: { id: 'macos', formats: ['dmg'] },
  win32: { id: 'windows', formats: ['exe'] },
  linux: { id: 'linux', formats: ['AppImage', 'deb'] },
}

export function releaseDownloads(manifest: unknown, version: string, platform: string, architecture: string, formats: string[]): Installer[] {
  if (!manifest || typeof manifest !== 'object' || !('schema' in manifest) || manifest.schema !== 1 ||
      !('version' in manifest) || manifest.version !== version ||
      !('platform' in manifest) || manifest.platform !== platform ||
      !('architecture' in manifest) || manifest.architecture !== architecture ||
      !('installers' in manifest) || !manifest.installers || typeof manifest.installers !== 'object') {
    throw new Error('Release metadata does not match this Desktop installation.')
  }
  const installments = manifest.installers as Record<string, unknown>
  const base = `https://github.com/${repo}/releases/download/desktop-v${version}/`
  return formats.map((format) => {
    const asset = installments[format]
    const name = `mana-agent-desktop-${version}-${platform}-${architecture}.${format}`
    if (!asset || typeof asset !== 'object' || !('name' in asset) || asset.name !== name ||
        !('sha256' in asset) || typeof asset.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(asset.sha256)) {
      throw new Error('Release metadata contains an invalid installer.')
    }
    return { name, sha256: asset.sha256, url: base + name }
  })
}

type GitHubRelease = { version: string; assets: unknown[] }

export function immutableRelease(value: unknown, channel: UpdateChannel): GitHubRelease | undefined {
  if (!value || typeof value !== 'object' || !('tag_name' in value) || typeof value.tag_name !== 'string' ||
      !value.tag_name.startsWith('desktop-v') || !('draft' in value) || value.draft !== false ||
      !('immutable' in value) || value.immutable !== true || !('prerelease' in value) ||
      !('assets' in value) || !Array.isArray(value.assets)) return
  const version = value.tag_name.slice('desktop-v'.length)
  if (!versionParts(version) || value.prerelease !== version.includes('-') ||
      (channel === 'stable' && value.prerelease)) return
  return { version, assets: value.assets }
}

export function releaseAssetDigest(assets: unknown[], name: string): string {
  const matches = assets.filter((asset) => asset && typeof asset === 'object' && 'name' in asset && asset.name === name)
  const asset = matches[0]
  if (matches.length !== 1 || !asset || typeof asset !== 'object' || !('state' in asset) || asset.state !== 'uploaded' ||
      !('digest' in asset) || typeof asset.digest !== 'string' ||
      !/^sha256:[a-f0-9]{64}$/.test(asset.digest)) {
    throw new Error(`GitHub did not report a verified digest for ${name}.`)
  }
  return asset.digest.slice('sha256:'.length)
}

export class Updates {
  private candidate?: Candidate

  get version() { return app.getVersion() }

  async check(channel: UpdateChannel): Promise<Update | null> {
    this.candidate = undefined
    const system = formatByOS[process.platform as keyof typeof formatByOS]
    const arch = process.arch
    if (!system || !['x64', 'arm64'].includes(arch)) throw new Error('No Desktop installer is provided for this platform.')
    let selected: GitHubRelease | undefined
    for (let page = 1; page <= 3; page += 1) {
      const response = await json(new URL(`https://api.github.com/repos/${repo}/releases?per_page=30&page=${page}`), 4 * 1024 * 1024)
      if (!Array.isArray(response)) throw new Error('GitHub returned invalid Desktop release data.')
      for (const row of response) {
        const release = immutableRelease(row, channel)
        if (!release || compareReleases(release.version, this.version) <= 0) continue
        if (!selected || compareReleases(release.version, selected.version) > 0) selected = release
      }
      if (response.length < 30) break
    }
    if (!selected) return null
    const manifestName = `desktop-update-${system.id}-${arch}.json`
    const manifestURL = new URL(`https://github.com/${repo}/releases/download/desktop-v${selected.version}/${manifestName}`)
    const manifest = await json(manifestURL, 64 * 1024, releaseAssetDigest(selected.assets, manifestName))
    const downloads = releaseDownloads(manifest, selected.version, system.id, arch, system.formats)
    for (const installer of downloads) {
      if (releaseAssetDigest(selected.assets, installer.name) !== installer.sha256) {
        throw new Error(`Update manifest and GitHub disagree about ${installer.name}.`)
      }
    }
    const result = { version: selected.version, id: randomUUID(), files: downloads.map(({ name, sha256 }) => ({ name, sha256 })) }
    this.candidate = { ...result, downloads }
    return result
  }

  select(id: string, name: string): Installer {
    const selected = this.candidate?.id === id && this.candidate.downloads.find((item) => item.name === name)
    if (!selected) throw new Error('Check for Desktop updates before downloading.')
    return selected
  }

  async download(installer: Installer, destination: string) {
    const response = await github(new URL(installer.url))
    if (!response.body) throw new Error('GitHub did not return the installer.')
    const temporary = join(dirname(destination), `.mana-download-${randomUUID()}`)
    const hash = createHash('sha256')
    let length = 0
    const verifier = new Transform({
      transform(chunk: Buffer, _encoding, done) {
        length += chunk.length
        if (length > 2 * 1024 * 1024 * 1024) {
          done(new Error('Downloaded installer exceeded its size limit.'))
          return
        }
        hash.update(chunk)
        done(null, chunk)
      },
    })
    try {
      await pipeline(Readable.fromWeb(response.body as import('node:stream/web').ReadableStream),
        verifier, createWriteStream(temporary, { mode: 0o600, flags: 'wx' }))
      if (hash.digest('hex') !== installer.sha256) throw new Error('Installer SHA-256 verification failed.')
      await rename(temporary, destination)
    } finally {
      await unlink(temporary).catch(() => undefined)
    }
  }
}
