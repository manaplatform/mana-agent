import { createHash } from 'node:crypto'
import { ASN1Obj } from '@sigstore/core'
import type { Bundle } from 'sigstore'

export const releaseManifest = 'release-manifest.json'
export const releaseBundle = 'release-provenance.sigstore.json'
const slsa = 'https://slsa.dev/provenance/v1'
const repository = 'manaplatform/mana-agent'
const repositoryURL = 'https://github.com/' + repository
const workflow = '/.github/workflows/release-all.yml'
const oid = '1.3.6.1.4.1.57264.1.'
const sha256 = /^[a-f0-9]{64}$/

type ReleaseIdentity = { id: number; tag: string; version: string; prerelease: boolean; digest: string }

export function object(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ?
    value as Record<string, unknown> : {}
}

export function sourceIdentity(value: unknown, release: ReleaseIdentity) {
  const manifest = object(value)
  if (manifest.schema !== 2 || manifest.repository !== repository ||
      manifest.release_id !== release.id || manifest.tag !== release.tag ||
      manifest.desktop_version !== release.version || manifest.prerelease !== release.prerelease ||
      typeof manifest.workflow_run_id !== 'string' || !/^[1-9]\d*$/.test(manifest.workflow_run_id) ||
      typeof manifest.source_commit !== 'string' || !/^[a-f0-9]{40}$/.test(manifest.source_commit)) {
    throw new Error('Release manifest does not match the completed Desktop release.')
  }
  return { source: manifest.source_commit, run: manifest.workflow_run_id, files: object(manifest.files) }
}

export function signedSubject(bundle: unknown, digest: string): void {
  const envelope = object(object(bundle).dsseEnvelope)
  if (envelope.payloadType !== 'application/vnd.in-toto+json' || typeof envelope.payload !== 'string') {
    throw new Error('Release provenance is missing an in-toto statement.')
  }
  const statement = object(JSON.parse(Buffer.from(envelope.payload, 'base64').toString('utf8')))
  if (statement._type !== 'https://in-toto.io/Statement/v1' || statement.predicateType !== slsa ||
      !Array.isArray(statement.subject) || statement.subject.length !== 1 ||
      object(statement.subject[0]).name !== releaseManifest ||
      object(object(statement.subject[0]).digest).sha256 !== digest) {
    throw new Error('Release provenance does not attest the exact release manifest.')
  }
}

export async function verifyReleaseProvenance(bytes: Buffer, bundle: unknown, release: ReleaseIdentity, cachePath: string) {
  if (createHash('sha256').update(bytes).digest('hex') !== release.digest) {
    throw new Error('Release manifest digest differs from the completed release.')
  }
  const { source, run, files } = sourceIdentity(JSON.parse(bytes.toString('utf8')), release)
  const ref = 'refs/tags/' + release.tag
  const identity = repositoryURL + workflow + '@' + ref
  const { verify } = await import('sigstore')
  const signer = await verify(bundle as Bundle, {
    certificateIssuer: 'https://token.actions.githubusercontent.com',
    certificateIdentityURI: '^' + identity.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '$',
    tufCachePath: cachePath,
    tlogThreshold: 1,
    ctLogThreshold: 1,
  })
  const claim = (id: string) => {
    const matches = signer.identity?.oids?.filter(extension => extension.oid?.id.join('.') === oid + id) || []
    if (matches.length !== 1 || matches[0].value[0] !== 0x0c) {
      throw new Error('Missing or invalid Fulcio certificate claim ' + id + '.')
    }
    return ASN1Obj.parseBuffer(Buffer.from(matches[0].value)).value.toString('utf8')
  }
  if (claim('11') !== 'github-hosted' || claim('13') !== source || claim('14') !== ref ||
      claim('15') !== '1163361809' || claim('20') !== 'release') {
    throw new Error('Release provenance was issued for different source or runner claims.')
  }
  const runPrefix = repositoryURL + '/actions/runs/' + run + '/attempts/'
  const invocation = claim('21')
  if (!invocation.startsWith(runPrefix) || !/^[1-9]\d*$/.test(invocation.slice(runPrefix.length))) {
    throw new Error('Release provenance was issued for a different Actions run.')
  }
  // DSSE verification authenticates the statement. Bind its subject to the actual downloaded bytes.
  signedSubject(bundle, release.digest)
  return { source, files }
}

export function verifyListedAsset(files: Record<string, unknown>, name: string, digest: string, size: unknown): void {
  const entry = object(files[name])
  if (!sha256.test(digest) || entry.sha256 !== digest ||
      typeof size !== 'number' || !Number.isSafeInteger(size) || size <= 0 || entry.size !== size) {
    throw new Error('Release manifest and GitHub disagree about ' + name + '.')
  }
}
