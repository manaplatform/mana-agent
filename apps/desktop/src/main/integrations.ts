import { clipboard, dialog, ipcMain, shell } from 'electron'
import type { BrowserWindow, IpcMainInvokeEvent } from 'electron'
import { randomBytes } from 'node:crypto'
import { open, rename, unlink, writeFile } from 'node:fs/promises'
import type { IntegrationMethods, McpServer } from '../contracts'
import type { Runtime } from './runtime'

const identifier = /^[a-zA-Z0-9_-]{1,100}$/
const revision = /^[a-f0-9]{64}$/
const transfers = ['mana', 'codex', 'claude', 'cursor']
const sizeLimit = 262_144
const credentialKinds = ['provider', 'web', 'external', 'mcp']
const methods: Record<keyof IntegrationMethods, string> = {
  toolsCatalog: 'tools.catalog',
  mcpRead: 'mcp.read', mcpSave: 'mcp.save', mcpState: 'mcp.state', mcpProbe: 'mcp.probe',
  mcpImport: 'mcp.import', mcpImportCommit: 'mcp.importcommit', mcpExport: 'mcp.export',
  credentialsRead: 'credentials.read', credentialChange: 'credentials.change', credentialProbe: 'credentials.probe',
  apiCredential: 'credentials.api', githubRead: 'github.read', githubConnect: 'github.connect',
  githubDisconnect: 'github.disconnect', githubTokenHelp: '', githubProbe: 'github.probe',
  integrationJob: 'integrations.job', integrationCancel: 'integrations.cancel',
}

function fields(value: unknown, allowed: string[]) {
  if (!value || typeof value !== 'object' || Array.isArray(value) ||
      Object.keys(value).some(key => !allowed.includes(key))) throw new Error('Invalid integration settings.')
  return value as Record<string, unknown>
}

function text(value: unknown, limit: number, pattern?: RegExp): string {
  if (typeof value !== 'string' || value.length > limit || (pattern && !pattern.test(value))) {
    throw new Error('Invalid integration field.')
  }
  return value
}

function option(value: unknown, choices: string[]) {
  if (typeof value !== 'string' || !choices.includes(value)) throw new Error('Invalid integration choice.')
  return value
}

function definition(value: unknown) {
  const data = fields(value, ['id', 'transport', 'command', 'args', 'url', 'timeout_seconds',
    'token_env', 'env_refs', 'header_refs', 'env', 'headers'])
  text(data.id, 100, identifier)
  option(data.transport, ['stdio', 'streamable_http', 'sse'])
  for (const field of ['command', 'url', 'token_env']) if (data[field] !== undefined) text(data[field], 2048)
  if (data.timeout_seconds !== undefined && (typeof data.timeout_seconds !== 'number' ||
      !Number.isInteger(data.timeout_seconds) || data.timeout_seconds < 1 || data.timeout_seconds > 300)) {
    throw new Error('Invalid connection timeout.')
  }
  if (data.args !== undefined) {
    if (!Array.isArray(data.args) || data.args.length > 64) throw new Error('Invalid MCP arguments.')
    for (const argument of data.args) text(argument, 1024)
  }
  for (const field of ['env_refs', 'header_refs', 'env', 'headers']) {
    const map = data[field]
    if (map === undefined) continue
    if (!map || typeof map !== 'object' || Array.isArray(map) || Object.keys(map).length > 32) {
      throw new Error('Invalid MCP values.')
    }
    for (const [name, item] of Object.entries(map)) {
      text(name, 128)
      text(item, field.endsWith('_refs') ? 256 : 4096)
    }
  }
  return data
}

async function readImportFile(window: BrowserWindow) {
  const selection = await dialog.showOpenDialog(window, {
    title: 'Import MCP configuration', properties: ['openFile'],
    filters: [{ name: 'MCP configuration', extensions: ['json', 'toml'] }],
  })
  if (selection.canceled) return null
  try {
    const handle = await open(selection.filePaths[0], 'r')
    try {
      const stat = await handle.stat()
      if (!stat.isFile() || stat.size > sizeLimit) throw new Error('Invalid file.')
      const buffer = Buffer.alloc(sizeLimit + 1)
      let length = 0
      while (length < buffer.length) {
        const { bytesRead } = await handle.read(buffer, length, buffer.length - length)
        if (!bytesRead) break
        length += bytesRead
      }
      if (length > sizeLimit) throw new Error('File exceeded the size limit.')
      return new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, length))
    } finally {
      await handle.close()
    }
  } catch {
    throw new Error('Choose a UTF-8 configuration file under 256 KiB.')
  }
}

async function exportConfig(window: BrowserWindow, runtime: Runtime) {
  const { text: body } = await runtime.call('mcp.export') as { text: string }
  const selection = await dialog.showSaveDialog(window, { title: 'Export MCP configuration',
    defaultPath: 'mana-mcp.json', filters: [{ name: 'JSON', extensions: ['json'] }] })
  if (selection.canceled || !selection.filePath) return { saved: false }
  const staging = selection.filePath + '.' + randomBytes(8).toString('hex') + '.tmp'
  try {
    await writeFile(staging, body, { mode: 0o600, flag: 'wx' })
    await rename(staging, selection.filePath)
  } catch {
    await unlink(staging).catch(() => undefined)
    throw new Error('The MCP configuration could not be exported.')
  }
  return { saved: true }
}

async function confirm(window: BrowserWindow, message: string, detail: string, action: string) {
  const reply = await dialog.showMessageBox(window, {
    type: 'question', message, detail, buttons: ['Cancel', action], defaultId: 0, cancelId: 0,
  })
  return reply.response === 1
}

export function registerIntegrations(runtime: Runtime, window: () => BrowserWindow,
  verifySender: (event: IpcMainInvokeEvent) => void) {
  ipcMain.handle('mana:integrations', async (event, operation: unknown, params: unknown) => {
    verifySender(event)
    if (typeof operation !== 'string' || !Object.hasOwn(methods, operation)) {
      throw new Error('This integration operation is unavailable.')
    }
    const method = methods[operation as keyof IntegrationMethods]
    switch (operation) {
      case 'mcpSave': {
        const p = fields(params, ['definition', 'version'])
        return runtime.call(method, { definition: definition(p.definition), version: text(p.version, 64, /^(?:[a-f0-9]{64})?$/) })
      }
      case 'mcpState':
      case 'mcpProbe': {
        const p = fields(params, operation === 'mcpState' ? ['server', 'version', 'action'] : ['server', 'version'])
        const server = text(p.server, 100, identifier)
        const version = text(p.version, 64, revision)
        if (operation === 'mcpProbe') return runtime.call(method, { server, version })
        const action = option(p.action, ['enable', 'disable', 'remove'])
        if (action === 'enable') {
          const rows = await runtime.call('mcp.read') as McpServer[]
          const row = rows.find(item => item.id === server && item.version === version)
          if (!row || row.hidden.arguments || row.hidden.destination || row.hidden.references) {
            throw new Error('Review and save the server’s launch settings first.')
          }
          const bindings = row.transport === 'stdio'
            ? [...Object.keys(row.env_refs ?? {}), ...row.hidden.legacy_environment]
            : [...Object.keys(row.header_refs ?? {}), ...row.hidden.legacy_headers]
          const credentials = bindings.length ? '\n\nCredential bindings: ' + bindings.join(', ') : ''
          const detail = row.transport === 'stdio'
            ? [row.command, ...(row.args ?? [])].map(item => JSON.stringify(item)).join(' ') + '\n\nRuns with your local account permissions.'
            : `${row.url}\n\nConnects to this endpoint using its configured credentials.`
          if (!await confirm(window(), `Enable ${server}?`, detail + credentials, 'Enable server')) return { saved: false }
        }
        if (action === 'remove' && !await confirm(window(), `Remove ${server}?`,
          'This removes the saved server and its managed credentials.', 'Remove server')) return { saved: false }
        return runtime.call(method, { server, version, action })
      }
      case 'mcpImport': {
        const p = fields(params, ['source'])
        const source = option(p.source, transfers)
        const body = await readImportFile(window())
        return body === null ? null : runtime.call(method, { source, text: body })
      }
      case 'mcpExport':
        fields(params ?? {}, [])
        return exportConfig(window(), runtime)
      case 'credentialChange':
      case 'credentialProbe': {
        const p = fields(params, operation === 'credentialChange' ? ['kind', 'id', 'value'] : ['kind', 'id'])
        const id = text(p.id, 100, identifier)
        const kind = option(p.kind, credentialKinds)
        if (operation === 'credentialProbe') return runtime.call(method, { id, kind })
        const value = p.value === null ? null : text(p.value, 4096)
        if (value === null && !await confirm(window(), `Remove credential for ${id}?`,
          'Connections that use this credential may stop working.', 'Remove credential')) return { saved: false }
        return runtime.call(method, { id, kind, value })
      }
      case 'apiCredential': {
        const { action: requested } = fields(params, ['action'])
        const action = option(requested, ['generate', 'rotate', 'revoke'])
        const detail = action === 'revoke' ? 'Clients using the managed token will lose access.'
          : 'The token will be copied to the clipboard once. Configure your API clients with it.'
        const label = action === 'generate' ? 'Generate token' : action === 'rotate' ? 'Rotate token' : 'Revoke token'
        if (!await confirm(window(), label + '?', detail, label)) return { saved: false }
        const value = action === 'revoke' ? '' : randomBytes(32).toString('base64url')
        const result = await runtime.call(method, { action, value }) as { saved?: boolean }
        if (result.saved && value) {
          try { clipboard.writeText(value) } catch { return { saved: true, copied: false } }
          return { saved: true, copied: true }
        }
        return result
      }
      case 'githubConnect': {
        const p = fields(params, ['source', 'reference', 'value'])
        const source = option(p.source, ['token', 'gh_cli', 'environment', 'reference'])
        return runtime.call(method, { source, reference: text(p.reference, 128), value: text(p.value, 4096) })
      }
      case 'githubDisconnect':
        fields(params ?? {}, [])
        if (!await confirm(window(), 'Disconnect GitHub?', 'This removes the local connection and any Mana-managed GitHub token.', 'Disconnect')) {
          return { saved: false }
        }
        return runtime.call(method)
      case 'githubTokenHelp':
        fields(params ?? {}, [])
        return shell.openExternal('https://github.com/settings/personal-access-tokens/new')
      case 'mcpImportCommit':
      case 'integrationJob':
      case 'integrationCancel':
        return runtime.call(method, { job: text(fields(params, ['job']).job, 100, identifier) })
      default:
        fields(params ?? {}, [])
        return runtime.call(method)
    }
  })
}
