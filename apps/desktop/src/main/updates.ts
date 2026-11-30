import { app, net } from 'electron'
import { createWriteStream } from 'node:fs'
import { rename, unlink } from 'node:fs/promises'
import { randomUUID, createHash } from 'node:crypto'
import { Readable, Transform } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { dirname, join } from 'node:path'
import type { Update, UpdateChannel } from '../contracts'
import { object, releaseBundle, releaseManifest, verifyListedAsset, verifyReleaseProvenance } from './release-provenance'

const repo = 'manaplatform/mana-agent'
const hosts = new Set(['github.com', 'api.github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'])
const versionShape = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(alpha|beta|rc)\.(0|[1-9]\d*))?$/
const dateTag = /^v(\d{4})\.(\d{2})\.(\d{2})(?:\.[1-9]\d*)?$/
const begin = '<!-- mana-release:begin -->'
const end = '<!-- mana-release:end -->'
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

async function readBytes(url: URL, maximum: number, digest?: string): Promise<Buffer> {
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
  return bytes
}

async function json(url: URL, maximum: number, digest?: string): Promise<unknown> {
  return JSON.parse((await readBytes(url, maximum, digest)).toString('utf8'))
}

const formatByOS = {
  darwin: { id: 'macos', formats: ['dmg'] },
  win32: { id: 'windows', formats: ['exe'] },
  linux: { id: 'linux', formats: ['AppImage', 'deb'] },
}

export function releaseDownloads(manifest: unknown, version: string, platform: string, architecture: string,
    formats: string[], tag = 'desktop-v' + version): Installer[] {
  if (!manifest || typeof manifest !== 'object' || !('schema' in manifest) || manifest.schema !== 1 ||
      !('version' in manifest) || manifest.version !== version ||
      !('platform' in manifest) || manifest.platform !== platform ||
      !('architecture' in manifest) || manifest.architecture !== architecture ||
      !('installers' in manifest) || !manifest.installers || typeof manifest.installers !== 'object') {
    throw new Error('Release metadata does not match this Desktop installation.')
  }
  const installments = manifest.installers as Record<string, unknown>
  if (tag !== 'desktop-v' + version && !validDateTag(tag)) throw new Error('Invalid Desktop release tag.')
  const base = `https://github.com/${repo}/releases/download/${tag}/`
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
type DatedRelease = GitHubRelease & { tag: string; id: number; prerelease: boolean; digest: string }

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

function validDateTag(tag: string): boolean {
  const date = dateTag.exec(tag)
  if (!date || date[1] === '0000') return false
  const day = date.slice(1, 4).join('-')
  const timestamp = Date.parse(day + 'T00:00:00.000Z')
  return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === day
}

export function completedRelease(value: unknown, channel: UpdateChannel, platform: string,
    architecture: string, format: string): DatedRelease | undefined {
  const row = object(value)
  if (typeof row.tag_name !== 'string' || !validDateTag(row.tag_name) || row.draft !== false ||
      typeof row.id !== 'number' || !Number.isSafeInteger(row.id) || row.id <= 0 ||
      typeof row.prerelease !== 'boolean' || (channel === 'stable' && row.prerelease) ||
      typeof row.body !== 'string' || !Array.isArray(row.assets)) return
  const sections = row.body.split(begin)
  if (sections.length !== 2 || sections[0].includes(end)) return
  const block = sections[1].split(end)
  if (block.length !== 2) return
  const state = /^\r?\n<!-- mana-release status=complete inventory=([a-f0-9]{64}) -->\r?\n/.exec(block[0])
  if (!state) return

  const prefix = 'mana-agent-desktop-'
  const suffix = '-' + platform + '-' + architecture + '.' + format
  const installers = row.assets.map(asset => object(asset).name).filter((name): name is string =>
    typeof name === 'string' && name.startsWith(prefix) && name.endsWith(suffix))
  if (installers.length !== 1) return
  const version = installers[0].slice(prefix.length, -suffix.length)
  if (!versionParts(version) || row.prerelease !== version.includes('-')) return
  return { version, assets: row.assets, tag: row.tag_name, id: row.id, prerelease: row.prerelease, digest: state[1] }
}

async function verifyTagSource(tag: string, source: string): Promise<void> {
  const base = `https://api.github.com/repos/${repo}/git`
  let target = object(object(await json(new URL(base + '/ref/tags/' + tag), 64 * 1024)).object)
  for (let depth = 0; depth < 5; depth += 1) {
    if (target.type === 'commit' && target.sha === source) return
    if (target.type !== 'tag' || typeof target.sha !== 'string' || !/^[a-f0-9]{40}$/.test(target.sha)) break
    target = object(object(await json(new URL(base + '/tags/' + target.sha), 64 * 1024)).object)
  }
  throw new Error('GitHub release tag no longer points to the attested source commit.')
}

async function verifyDatedRelease(release: DatedRelease, base: string): Promise<void> {
  if (releaseAssetDigest(release.assets, releaseManifest) !== release.digest) {
    throw new Error('GitHub release asset differs from the completed manifest.')
  }
  const [manifest, bundle] = await Promise.all([
    readBytes(new URL(base + releaseManifest), 1024 * 1024, release.digest),
    json(new URL(base + releaseBundle), 512 * 1024, releaseAssetDigest(release.assets, releaseBundle)),
  ])
  const { source, files } = await verifyReleaseProvenance(manifest, bundle, release,
    join(app.getPath('userData'), 'release-trust'))
  const names = Object.keys(files)
  if (release.assets.length !== names.length + 2) throw new Error('GitHub release asset inventory is incomplete.')
  const byName = new Map(release.assets.map(asset => [object(asset).name, object(asset)]))
  for (const name of names) {
    verifyListedAsset(files, name, releaseAssetDigest(release.assets, name), byName.get(name)?.size)
  }
  await verifyTagSource(release.tag, source)
}

export class Updates {
  private candidate?: Candidate

  get version() { return app.getVersion() }

  async check(channel: UpdateChannel): Promise<Update | null> {
    this.candidate = undefined
    const system = formatByOS[process.platform as keyof typeof formatByOS]
    const arch = process.arch
    if (!system || !['x64', 'arm64'].includes(arch)) throw new Error('No Desktop installer is provided for this platform.')
    let candidate: { release: GitHubRelease | DatedRelease; published: number; id: number } | undefined
    for (let page = 1; page <= 3; page += 1) {
      const response = await json(new URL(`https://api.github.com/repos/${repo}/releases?per_page=30&page=${page}`), 4 * 1024 * 1024)
      if (!Array.isArray(response)) throw new Error('GitHub returned invalid Desktop release data.')
      for (const row of response) {
        const release = immutableRelease(row, channel) || completedRelease(row, channel, system.id, arch, system.formats[0])
        if (!release || compareReleases(release.version, this.version) <= 0) continue
        const info = object(row)
        const published = typeof info.published_at === 'string' ? Date.parse(info.published_at) || 0 : 0
        const id = typeof info.id === 'number' ? info.id : 0
        const order = candidate ? compareReleases(release.version, candidate.release.version) : 1
        if (!candidate || order > 0 || (order === 0 &&
            (published > candidate.published || (published === candidate.published && id > candidate.id)))) {
          candidate = { release, published, id }
        }
      }
      if (response.length < 30) break
    }
    if (!candidate) return null
    const selected = candidate.release
    const dated = 'tag' in selected ? selected as DatedRelease : undefined
    const tag = dated?.tag || 'desktop-v' + selected.version
    const base = `https://github.com/${repo}/releases/download/${tag}/`
    if (dated) await verifyDatedRelease(dated, base)
    const manifestName = `desktop-update-${system.id}-${arch}.json`
    const manifestURL = new URL(base + manifestName)
    const manifest = await json(manifestURL, 64 * 1024, releaseAssetDigest(selected.assets, manifestName))
    const downloads = releaseDownloads(manifest, selected.version, system.id, arch, system.formats, tag)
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
