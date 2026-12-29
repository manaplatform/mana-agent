import { app, BrowserWindow, dialog, ipcMain, Menu, nativeTheme, net, protocol, session } from 'electron'
import type { IpcMainInvokeEvent, MenuItemConstructorOptions } from 'electron'
import { execFile } from 'node:child_process'
import { existsSync } from 'node:fs'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join, resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { promisify } from 'node:util'
import { Runtime } from './runtime'
import { registerIntegrations } from './integrations'
import { Updates } from './updates'
import { TerminalHost } from './terminal'
import { appIconFiles } from '../branding'
import type { ExecutionScope, Project, SessionScope } from '../contracts'

if (app.isPackaged && process.platform === 'linux' &&
    (app.commandLine.hasSwitch('no-sandbox') || process.env.ELECTRON_DISABLE_SANDBOX === '1')) {
  throw new Error('The packaged Linux application requires the Electron sandbox.')
}

const ORIGIN = 'mana://app'
const ROOT = resolve(__dirname, '../renderer')
const appIconPath = () => join(ROOT, appIconFiles[nativeTheme.shouldUseDarkColors ? 'dark' : 'light'])
const usesMacIconCatalog = process.platform === 'darwin' && Number.parseInt(process.getSystemVersion(), 10) >= 26 &&
  existsSync(join(process.resourcesPath, 'Assets.car'))
const launchGit = promisify(execFile)
const allowed = new Set([
  'runtime.health', 'project.list', 'project.view', 'session.list', 'session.create', 'session.read', 'session.events', 'session.watch',
  'execution.start', 'execution.inspect', 'execution.steer', 'execution.cancel', 'execution.preview', 'execution.pause', 'execution.resume',
  'canvas.surfaces', 'canvas.action', 'canvas.close',
  'execution.approve', 'execution.respond', 'execution.content', 'taskboard.read', 'git.status', 'git.diff',
  'settings.read', 'settings.models', 'settings.model_capabilities', 'settings.preferences', 'inbox.list', 'computer.read',
])
const idPattern = /^[a-zA-Z0-9_-]{1,100}$/
let window: BrowserWindow
let project: Project | undefined
const activeTurns = new Map<string, ExecutionScope & { directory: string }>()
const cancellingTurns = new Set<string>()
let watchedSession: SessionScope | undefined
let quitting = false
const updates = new Updates()
const terminal = new TerminalHost()

protocol.registerSchemesAsPrivileged([{ scheme: 'mana', privileges: {
  standard: true, secure: true, supportFetchAPI: true,
} }])

function runtimeLaunch() {
  const env = { ...process.env }
  delete env.PYTHONHOME
  delete env.PYTHONSTARTUP
  delete env.PYTHONUSERBASE
  env.PYTHONNOUSERSITE = '1'
  const windows = process.platform === 'win32'
  if (app.isPackaged) {
    delete env.PYTHONPATH
    return { binary: join(process.resourcesPath, 'runtime', windows ? 'python.exe' : 'bin/python3'),
             cwd: app.getPath('userData'), env, isolated: true }
  }
  const cwd = resolve(app.getAppPath(), '../..')
  env.PYTHONPATH = join(cwd, 'src')
  return { binary: env.MANA_DESKTOP_PYTHON || (windows ? 'python.exe' : 'python3'), cwd, env }
}

const runtime = new Runtime(runtimeLaunch, () => project, (event) => {
  if (typeof event !== 'object' || event === null || window?.isDestroyed() !== false) return
  const row = event as Record<string, unknown>
  if (typeof row.conversation_id !== 'string' || typeof row.repository_id !== 'string') return
  const active = activeTurns.get(row.conversation_id)
  const watched = watchedSession?.session === row.conversation_id && watchedSession.project === row.repository_id
  const titleUpdate = row.type === 'agent.session_title' && project?.id === row.repository_id
  if (watched || titleUpdate ||
      (active?.project === row.repository_id && (active.turn === row.turn_id || active.turn === row.execution_id))) {
    window.webContents.send('mana:session:activity', row)
  }
})

function verifySender(event: IpcMainInvokeEvent) {
  const source = event.senderFrame
  if (!source || event.sender !== window?.webContents || source !== event.sender.mainFrame) {
    throw new Error('Unauthorized Desktop frame.')
  }
  const url = new URL(source.url)
  if (url.protocol !== 'mana:' || url.host !== 'app') throw new Error('Unauthorized Desktop origin.')
}

function object(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid Desktop arguments.')
  return value as Record<string, unknown>
}

registerIntegrations(runtime, () => window, verifySender)

function verifyProject(params: Record<string, unknown>) {
  if (!project || params.project !== project.id) throw new Error('Select the current project first.')
}

async function openDirectory(directory: string) {
  const result = await runtime.call('project.open', { directory }) as Project
  if (!result || !idPattern.test(result.id) || typeof result.directory !== 'string') throw new Error('Invalid project reply.')
  if (project?.id !== result.id) watchedSession = undefined
  project = result
  return result
}

const projectActions: Record<string, string> = {
  'automation.delete': 'Delete automation', 'automation.run': 'Run automation',
  'process.stop': 'Stop process', 'process.restart': 'Restart process',
  'skill.install': 'Install reviewed skill', 'report.generate': 'Generate repository analysis',
}
ipcMain.handle('mana:telegram:connect', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  const answer = await dialog.showMessageBox(window, {
    type: 'question', message: 'Connect Telegram to this project?',
    detail: `Mana-Agent will validate the bot with Telegram and configure access for ${project?.name}.`,
    buttons: ['Cancel', 'Connect Telegram'], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return {}
  verifyProject(params)
  return runtime.call('connector.telegram', params)
})
ipcMain.handle('mana:computer:configure', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  const answer = await dialog.showMessageBox(window, {
    type: 'question', message: 'Save computer-control policy?',
    detail: `Computer control ${params.enabled === true ? 'enabled' : 'disabled'} · Remote control ${params.allow_remote_control === true ? 'enabled' : 'disabled'}`,
    buttons: ['Cancel', 'Save policy'], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return {}
  return runtime.call('computer.configure', params)
})
ipcMain.handle('mana:computer:approve', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  if (typeof params.request !== 'string' || !idPattern.test(params.request)) throw new Error('Invalid permission request.')
  const answer = await dialog.showMessageBox(window, {
    type: 'question', message: 'Decide this computer-control request?',
    detail: `${String(params.decision)} · ${params.request}`,
    buttons: ['Cancel', 'Confirm decision'], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return {}
  verifyProject(params)
  return runtime.call('computer.approve', params)
})

ipcMain.handle('mana:project:action', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  if (typeof params.operation !== 'string' || !Object.hasOwn(projectActions, params.operation) ||
      typeof params.target !== 'string' || params.target.length > 250) throw new Error('Invalid project action.')
  const name = projectActions[params.operation]
  const answer = await dialog.showMessageBox(window, {
    type: 'question', message: name + '?', detail: `${params.target} · ${project?.name}`,
    buttons: ['Cancel', name], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return { dismissed: true }
  verifyProject(params)
  return runtime.call('project.action', params)
})

ipcMain.handle('mana:inbox:respond', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  if (typeof params.item !== 'string' || !idPattern.test(params.item) ||
      !['approve', 'deny', 'answer', 'cancel'].includes(String(params.operation))) throw new Error('Invalid review response.')
  const answer = await dialog.showMessageBox(window, {
    type: 'question', message: 'Submit the reviewed response?',
    detail: `${String(params.operation)} · ${params.item} · ${project?.name}`,
    buttons: ['Cancel', 'Submit response'], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return { dismissed: true }
  verifyProject(params)
  return runtime.call('inbox.respond', params)
})

ipcMain.handle('mana:terminal:open', async (event, projectId: unknown) => {
  verifySender(event)
  verifyProject({ project: projectId })
  if (terminal.open) return { opened: true }
  const answer = await dialog.showMessageBox(window, {
    type: 'question', message: 'Open an interactive project shell?',
    detail: project?.directory,
    buttons: ['Cancel', 'Open shell'], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return { opened: false }
  verifyProject({ project: projectId })
  if (!project) throw new Error('Select a project before opening a terminal.')
  terminal.start(window, project.directory, runtimeLaunch())
  return { opened: true }
})
ipcMain.on('mana:terminal', (event, action: unknown, payload: unknown) => terminal.receive(event, action, payload))

ipcMain.handle('mana:settings:configure', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  const result = await dialog.showMessageBox(window, {
    type: 'question', message: 'Save shared Mana-Agent settings?',
    detail: `Engine ${String(params.engine)} · Approval policy ${String(params.approval)}`,
    buttons: ['Cancel', 'Save settings'], defaultId: 0, cancelId: 0,
  })
  if (result.response !== 1) return {}
  return runtime.call('settings.configure', params)
})

ipcMain.handle('mana:credential', async (event, provider: unknown, key: unknown) => {
  verifySender(event)
  if (typeof provider !== 'string' || !idPattern.test(provider) || typeof key !== 'string' ||
      key.length > 4096 || !key.trim()) throw new Error('Enter a valid provider key.')
  const confirmation = await dialog.showMessageBox(window, {
    type: 'question', message: 'Save this provider credential?',
    detail: `Mana-Agent will save the key for ${provider} in your operating system credential store.`,
    buttons: ['Cancel', 'Save credential'], defaultId: 0, cancelId: 0,
  })
  if (confirmation.response !== 1) return { saved: false }
  return runtime.call('settings.credential', { provider, key })
})

ipcMain.handle('mana:settings:provider-url', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  const { provider, base_url, previous_base_url } = params
  if (typeof provider !== 'string' || !idPattern.test(provider) ||
      typeof base_url !== 'string' || base_url.length > 2048 ||
      typeof previous_base_url !== 'string' || previous_base_url.length > 2048) {
    throw new Error('Enter a valid provider API base URL.')
  }
  let endpoint: URL
  try {
    endpoint = new URL(base_url)
    if (!/^https?:\/\//i.test(base_url) || /[\s\\?#]/.test(base_url) || endpoint.username || endpoint.password) {
      throw new Error()
    }
  } catch {
    throw new Error('Enter an HTTP or HTTPS API base URL without credentials, a query, or a fragment.')
  }
  const confirmation = await dialog.showMessageBox(window, {
    type: 'question', message: 'Save this provider API base URL?',
    detail: `Mana-Agent will use ${base_url} for ${provider} with its saved key, if configured.`,
    buttons: ['Cancel', 'Save API URL'], defaultId: 0, cancelId: 0,
  })
  if (confirmation.response !== 1) return { saved: false }
  return runtime.call('settings.provider_url', { provider, base_url, previous_base_url })
})

ipcMain.handle('mana:version', (event) => {
  verifySender(event)
  return updates.version
})

ipcMain.handle('mana:settings:visibility', (event, visible: unknown) => {
  verifySender(event)
  if (typeof visible !== 'boolean') throw new Error('Invalid Desktop settings visibility.')
  terminal.setVisible(!visible)
})

ipcMain.handle('mana:theme', (event, theme: unknown) => {
  verifySender(event)
  if (theme !== 'system' && theme !== 'light' && theme !== 'dark') throw new Error('Invalid Desktop theme.')
  nativeTheme.themeSource = theme
})

let checkingUpdate = false
ipcMain.handle('mana:update:check', async (event, channel: unknown) => {
  verifySender(event)
  if (channel !== 'stable' && channel !== 'prerelease') throw new Error('Invalid update channel.')
  if (checkingUpdate) throw new Error('An update check is already running.')
  checkingUpdate = true
  try { return await updates.check(channel) } finally { checkingUpdate = false }
})

ipcMain.handle('mana:update:download', async (event, id: unknown, name: unknown) => {
  verifySender(event)
  if (typeof id !== 'string' || typeof name !== 'string') throw new Error('Invalid Desktop installer.')
  const installer = updates.select(id, name)
  const destination = await dialog.showSaveDialog(window, { title: 'Save verified installer', defaultPath: installer.name })
  if (destination.canceled || !destination.filePath) return null
  await updates.download(installer, destination.filePath)
  return destination.filePath
})

ipcMain.handle('mana:runtime', async (event, method: unknown, values: unknown) => {
  verifySender(event)
  if (typeof method !== 'string' || !allowed.has(method)) throw new Error('This Desktop operation is unavailable.')
  const params = object(values)
  if (method === 'runtime.health') {
    const health = object(await runtime.call(method, params))
    return { ...health, desktopVersion: app.getVersion(), coreVersion: await runtime.version() }
  }
  if (method === 'execution.cancel') {
    const active = typeof params.session === 'string' ? activeTurns.get(params.session) : undefined
    if (!active || params.project !== active.project || params.turn !== active.turn) throw new Error('The selected turn is no longer active.')
    if (cancellingTurns.has(active.turn)) throw new Error('Cancellation is already in progress.')
    cancellingTurns.add(active.turn)
    try { return await runtime.call(method, params) }
    finally { cancellingTurns.delete(active.turn) }
  }
  if (!['project.list', 'settings.read', 'settings.models', 'settings.model_capabilities', 'settings.preferences'].includes(method)) verifyProject(params)
  if (method === 'session.watch') {
    if (!project || typeof params.session !== 'string' || !idPattern.test(params.session)) throw new Error('Invalid session.')
    watchedSession = { project: project.id, session: params.session }
    return runtime.call(method, watchedSession)
  }
  if (method === 'execution.start') {
    const selected = project
    if (!selected || typeof params.session !== 'string' || !idPattern.test(params.session) ||
        typeof params.turn !== 'string' || !idPattern.test(params.turn)) throw new Error('Invalid run target.')
    if (activeTurns.has(params.session)) throw new Error('This session already has an active run.')
    const active = { project: selected.id, session: params.session, turn: params.turn, directory: selected.directory }
    activeTurns.set(active.session, active)
    try {
      if (params.permission === 'full_access') {
        const result = await dialog.showMessageBox(window, {
          type: 'question', message: 'Run with full access?',
          detail: `The existing execution policy will auto-approve supported actions for ${selected.name}.`,
          buttons: ['Cancel', 'Run with full access'], defaultId: 0, cancelId: 0,
        })
        if (result.response !== 1) return { answer: '', error: 'Run cancelled before it started.' }
        verifyProject(params)
      }
      return await runtime.call(method, params)
    } finally { activeTurns.delete(active.session) }
  }
  if (method === 'execution.respond' && params.operation === 'approve') {
    if (typeof params.digest !== 'string' || !/^[0-9a-f]{64}$/.test(params.digest)) throw new Error('Invalid plan revision.')
    const answer = await dialog.showMessageBox(window, {
      type: 'question', message: 'Approve the displayed plan?',
      detail: `Mana-Agent can execute the reviewed revision ${params.digest.slice(0, 12)} for ${project?.name}.`,
      buttons: ['Cancel', 'Approve plan'], defaultId: 0, cancelId: 0,
    })
    if (answer.response !== 1) return { dismissed: true }
    verifyProject(params)
  }
  if (method === 'execution.approve') {
    if (typeof params.request !== 'string' || !idPattern.test(params.request) || typeof params.approve !== 'boolean') {
      throw new Error('Invalid approval target.')
    }
    const answer = await dialog.showMessageBox(window, {
      type: 'question',
      message: params.approve ? 'Approve this pending action?' : 'Deny this pending action?',
      detail: `Request ${params.request} in ${project?.name ?? 'the selected project'}.`,
      buttons: ['Cancel', params.approve ? 'Approve' : 'Deny'], defaultId: 0, cancelId: 0,
    })
    if (answer.response !== 1) return { dismissed: true }
    verifyProject(params)
  }
  return runtime.call(method, params)
})

ipcMain.handle('mana:project', async (event, operation: unknown, argument: unknown) => {
  verifySender(event)
  if (terminal.open) throw new Error('Close the project terminal before switching projects.')
  if (operation === 'recent') {
    if (typeof argument !== 'string' || !idPattern.test(argument)) throw new Error('Invalid project.')
    const active = [...activeTurns.values()].find((turn) => turn.project === argument)
    if (active) return openDirectory(active.directory)
    const known = (await runtime.call('project.list') as Project[]).find((item) => item.id === argument)
    if (!known) throw new Error('This project is no longer available.')
    return openDirectory(known.directory)
  }
  if (operation === 'open') {
    const selection = await dialog.showOpenDialog(window, { properties: ['openDirectory'] })
    return selection.canceled ? null : openDirectory(selection.filePaths[0])
  }
  if (operation === 'create' || operation === 'clone') {
    let url: URL | undefined
    if (operation === 'clone') {
      if (typeof argument !== 'string' || argument.length > 2048) throw new Error('Enter a repository URL.')
      url = new URL(argument)
      if (!['https:', 'ssh:'].includes(url.protocol) || !url.hostname || url.password ||
          (url.protocol === 'https:' && url.username)) throw new Error('Use an HTTPS or SSH Git repository URL without credentials.')
    }
    const selection = await dialog.showSaveDialog(window, {
      title: url ? 'Clone Git repository into a new folder' : 'Create project folder',
      defaultPath: join(app.getPath('documents'), 'mana-project'),
    })
    if (selection.canceled || !selection.filePath) return null
    if (url) {
      try {
        await launchGit('git', ['clone', '--', url.href, selection.filePath], {
          env: { ...process.env, GIT_TERMINAL_PROMPT: '0' }, timeout: 180_000, windowsHide: true,
        })
      } catch {
        throw new Error('Git could not clone this repository. Check the installed Git client, URL, and account access.')
      }
    } else {
      await mkdir(selection.filePath)
    }
    return openDirectory(selection.filePath)
  }
  throw new Error('Unknown project action.')
})

ipcMain.handle('mana:git', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  const preview = await runtime.call('git.preview', params) as { action: string; digest: string; message: string }
  if (!preview || !idPattern.test(preview.action) || !/^[0-9a-f]{64}$/.test(preview.digest) ||
      typeof preview.message !== 'string') throw new Error('Invalid Git operation preview.')
  const response = await dialog.showMessageBox(window, {
    type: 'question', message: 'Apply this Git operation?',
    detail: `${preview.message}\n\nProject ${project?.directory}`,
    buttons: ['Cancel', 'Apply'], defaultId: 0, cancelId: 0,
  })
  if (response.response !== 1) return { dismissed: true }
  verifyProject(params)
  return runtime.call('git.apply', { project: params.project, action: preview.action, digest: preview.digest })
})

ipcMain.handle('mana:attach', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  if (typeof params.session !== 'string' || !idPattern.test(params.session)) throw new Error('Invalid session.')
  const selection = await dialog.showOpenDialog(window, { properties: ['openFile'] })
  if (selection.canceled) return null
  verifyProject(params)
  return runtime.call('session.attach', { project: params.project, session: params.session, path: selection.filePaths[0] })
})

ipcMain.handle('mana:session:delete', async (event, values: unknown) => {
  verifySender(event)
  const params = object(values)
  verifyProject(params)
  if (typeof params.session !== 'string' || !idPattern.test(params.session)) throw new Error('Invalid session.')
  const target = { project: project!.id, session: params.session }
  if (activeTurns.has(target.session)) throw new Error("Cancel this session's run before deleting the session.")
  const details = await runtime.call('session.describe', target) as { title: string }
  verifyProject(target)
  const answer = await dialog.showMessageBox(window, {
    type: 'warning', message: 'Permanently delete this session?',
    detail: details.title,
    buttons: ['Cancel', 'Delete session'], defaultId: 0, cancelId: 0,
  })
  if (answer.response !== 1) return { deleted: false }
  verifyProject(target)
  if (activeTurns.has(target.session)) throw new Error("Cancel this session's run before deleting the session.")
  const result = await runtime.call('session.delete', target)
  if (watchedSession?.session === target.session) watchedSession = undefined
  return result
})

async function makeWindow() {
  const boundsFile = join(app.getPath('userData'), 'window.json')
  const bounds = await readFile(boundsFile, 'utf-8').then((value) => JSON.parse(value)).catch(() => ({})) as {
    width?: number; height?: number
  }
  window = new BrowserWindow({
    width: Number.isInteger(bounds.width) ? Math.max(800, Math.min(3000, bounds.width!)) : 1280,
    height: Number.isInteger(bounds.height) ? Math.max(600, Math.min(2000, bounds.height!)) : 820,
    minWidth: 800, minHeight: 600, show: false,
    icon: process.platform === 'darwin' ? undefined : appIconPath(),
    webPreferences: {
      preload: join(__dirname, '../preload/preload.js'),
      nodeIntegration: false, contextIsolation: true, sandbox: true, webSecurity: true,
    },
  })
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  window.webContents.on('will-attach-webview', (event) => event.preventDefault())
  window.once('ready-to-show', () => window.show())
  window.on('close', () => {
    terminal.stop()
    const { width, height } = window.getNormalBounds()
    void writeFile(boundsFile, JSON.stringify({ width, height }), { mode: 0o600 }).catch(() => undefined)
  })
  await window.loadURL(ORIGIN + '/index.html')
}

function updateNativeIcon() {
  if (process.platform === 'darwin') {
    // A Dock override would replace the icon that macOS renders in the selected style.
    if (usesMacIconCatalog) return
    app.dock?.setIcon(appIconPath())
  } else if (window && !window.isDestroyed()) {
    window.setIcon(appIconPath())
  }
}

app.whenReady().then(async () => {
  updateNativeIcon()
  nativeTheme.on('updated', updateNativeIcon)
  protocol.handle('mana', async (request) => {
    const url = new URL(request.url)
    if (url.host !== 'app' || request.method !== 'GET') return new Response(null, { status: 404 })
    let path: string
    try { path = resolve(ROOT, '.' + decodeURIComponent(url.pathname)) } catch { return new Response(null, { status: 400 }) }
    if (!path.startsWith(ROOT + sep)) return new Response(null, { status: 404 })
    const response = await net.fetch(pathToFileURL(path).href)
    const headers = new Headers(response.headers)
    headers.set('Content-Security-Policy',
      "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; img-src 'self' data: https://avatars.githubusercontent.com https://avatars0.githubusercontent.com; connect-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'")
    return new Response(response.body, { status: response.status, headers })
  })
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false))
  session.defaultSession.setPermissionCheckHandler(() => false)
  const menu: MenuItemConstructorOptions[] = [
    ...(process.platform === 'darwin' ? [{ role: 'appMenu', label: 'Mana-Agent' } as const] : []),
    { label: 'File', submenu: [
      { label: 'Open Project…', accelerator: 'CommandOrControl+O', click: () => window?.webContents.send('mana:menu', 'open') },
      { label: 'New Session', accelerator: 'CommandOrControl+N', click: () => window?.webContents.send('mana:menu', 'session') },
      { type: 'separator' }, { role: 'close' },
    ] },
    { role: 'editMenu' },
    { label: 'View', submenu: [
      { label: 'Execution Inspector', accelerator: 'CommandOrControl+Shift+I', click: () => window?.webContents.send('mana:menu', 'inspector') },
      { role: 'togglefullscreen' },
    ] },
  ]
  Menu.setApplicationMenu(Menu.buildFromTemplate(menu))
  await makeWindow()
  app.on('activate', () => { if (!BrowserWindow.getAllWindows().length) void makeWindow() })
}).catch(() => app.quit())
app.on('before-quit', (event) => {
  if (quitting) return
  event.preventDefault()
  quitting = true
  terminal.stop()
  void runtime.close().finally(() => app.quit())
})
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit() })
