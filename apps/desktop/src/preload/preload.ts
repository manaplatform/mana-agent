import { contextBridge, ipcRenderer } from 'electron'
import type { DesktopAPI } from '../contracts'

const remote = (method: string, params: object = {}) => ipcRenderer.invoke('mana:runtime', method, params)
const api: DesktopAPI = {
  setTheme: (theme) => ipcRenderer.invoke('mana:theme', theme),
  setSettingsVisible: (visible) => ipcRenderer.invoke('mana:settings:visibility', visible),
  canvasSurfaces: (scope) => remote('canvas.surfaces', scope),
  canvasAction: (scope) => remote('canvas.action', scope),
  canvasClose: (scope) => remote('canvas.close', scope),
  nativeTerminal: (project) => ipcRenderer.invoke('mana:terminal:open', project),
  version: () => ipcRenderer.invoke('mana:version'),
  checkUpdate: (channel) => ipcRenderer.invoke('mana:update:check', channel),
  downloadUpdate: (id, name) => ipcRenderer.invoke('mana:update:download', id, name),
  health: () => remote('runtime.health'),
  projects: () => remote('project.list'),
  openProject: () => ipcRenderer.invoke('mana:project', 'open'),
  newProject: () => ipcRenderer.invoke('mana:project', 'create'),
  cloneProject: (url) => ipcRenderer.invoke('mana:project', 'clone', url),
  recentProject: (id) => ipcRenderer.invoke('mana:project', 'recent', id),
  connectTelegram: (params) => ipcRenderer.invoke('mana:telegram:connect', params),
  computer: (scope) => remote('computer.read', scope),
  configureComputer: (settings) => ipcRenderer.invoke('mana:computer:configure', settings),
  approveComputer: (params) => ipcRenderer.invoke('mana:computer:approve', params),
  projectAction: (params) => ipcRenderer.invoke('mana:project:action', params),
  inbox: (params) => remote('inbox.list', params),
  respondInbox: (params) => ipcRenderer.invoke('mana:inbox:respond', params),
  projectView: (params) => remote('project.view', params),
  sessions: (project) => remote('session.list', { project }),
  createSession: (project) => remote('session.create', { project }),
  deleteSession: (scope) => ipcRenderer.invoke('mana:session:delete', scope),
  session: (scope) => remote('session.read', scope),
  watchSession: (scope) => remote('session.watch', scope),
  onActivity(listener) {
    const receive: Parameters<typeof ipcRenderer.on>[1] = (_event, event) => listener(event)
    ipcRenderer.on('mana:session:activity', receive)
    return () => ipcRenderer.removeListener('mana:session:activity', receive)
  },
  events: (scope, after) => remote('session.events', { ...scope, after }),
  executions: (scope) => remote('execution.inspect', scope),
  attach: (scope) => ipcRenderer.invoke('mana:attach', scope),
  start: (params) => remote('execution.start', params),
  preview: (params) => remote('execution.preview', params),
  steer: (params) => remote('execution.steer', params),
  cancel: (params) => remote('execution.cancel', params),
  pause: (params) => remote('execution.pause', params),
  resume: (params) => remote('execution.resume', params),
  approve: (params) => remote('execution.approve', params),
  respond: (params) => remote('execution.respond', params),
  output: (params) => remote('execution.content', params),
  tasks: (project) => remote('taskboard.read', { project }),
  gitAction: (params) => ipcRenderer.invoke('mana:git', params),
  gitStatus: (project) => remote('git.status', { project }),
  gitDiff: (params) => remote('git.diff', params),
  settings: () => remote('settings.read'),
  models: (provider) => remote('settings.models', { provider }),
  modelCapabilities: (request) => remote('settings.model_capabilities', request),
  preferences: () => remote('settings.preferences'),
  configureRuntime: (values) => ipcRenderer.invoke('mana:settings:configure', values),
  saveCredential: (provider, key) => ipcRenderer.invoke('mana:credential', provider, key),
  saveProviderUrl: (values) => ipcRenderer.invoke('mana:settings:provider-url', values),
  integration: (method, params) => ipcRenderer.invoke('mana:integrations', method, params),
  menuEvent(listener) {
    const receive = (_event: Electron.IpcRendererEvent, action: unknown) => {
      if (typeof action === 'string') listener(action)
    }
    ipcRenderer.on('mana:menu', receive)
    return () => ipcRenderer.removeListener('mana:menu', receive)
  },
}

contextBridge.exposeInMainWorld('mana', api)
