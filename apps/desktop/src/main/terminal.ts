import { BrowserWindow, WebContentsView, type IpcMainEvent } from 'electron'
import { spawn, type IPty } from 'node-pty'
import { join } from 'node:path'

type Shell = { binary: string; env: NodeJS.ProcessEnv; isolated?: boolean }

export class TerminalHost {
  private pane?: WebContentsView
  private process?: IPty
  private window?: BrowserWindow
  private buffered = ''
  private ready = false
  private visible = true

  get open() { return this.pane !== undefined }

  setVisible(visible: boolean) {
    this.visible = visible
    this.pane?.setVisible(visible)
  }

  start(window: BrowserWindow, project: string, shell: Shell): void {
    if (this.pane) return
    const pane = new WebContentsView({
      webPreferences: {
        preload: join(__dirname, '../preload/terminal.js'),
        nodeIntegration: false, contextIsolation: true, sandbox: true, webSecurity: true,
      },
    })
    this.window = window
    this.pane = pane
    try {
      const env: Record<string, string> = {}
      for (const [name, value] of Object.entries(shell.env)) if (value !== undefined) env[name] = value
      this.process = spawn(shell.binary, [...(shell.isolated ? ['-I', '-B'] : []), '-m', 'mana_agent.runtime.terminal'], {
        cwd: project, env, name: 'xterm-256color', cols: 80, rows: 14,
      })
    } catch {
      this.stop()
      throw new Error('Could not open an interactive terminal.')
    }
    this.process.onData((chunk) => {
      if (pane !== this.pane) return
      if (!this.ready) {
        this.buffered = (this.buffered + chunk).slice(-64_000)
        return
      }
      pane.webContents.send('mana:terminal:data', chunk)
    })
    this.process.onExit(({ exitCode }) => {
      if (pane !== this.pane) return
      this.process = undefined
      const message = `\r\nShell exited with code ${exitCode}.\r\n`
      if (this.ready) pane.webContents.send('mana:terminal:data', message)
      else this.buffered += message
    })
    pane.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    pane.webContents.on('will-navigate', (event) => event.preventDefault())
    pane.webContents.on('will-attach-webview', (event) => event.preventDefault())
    pane.webContents.on('render-process-gone', () => this.stop())
    pane.setVisible(this.visible)
    window.contentView.addChildView(pane)
    window.on('resize', this.layout)
    this.layout()
    void pane.webContents.loadURL('mana://app/terminal.html').catch(() => this.stop())
  }

  private layout = () => {
    if (!this.pane || !this.window || this.window.isDestroyed()) return
    const [width, height] = this.window.getContentSize()
    const terminalHeight = Math.min(330, Math.round(height * 0.55))
    this.pane.setBounds({ x: 0, y: height - terminalHeight, width, height: terminalHeight })
  }

  private isTerminal(event: IpcMainEvent): boolean {
    const pane = this.pane
    return !!pane && event.sender === pane.webContents && !!event.senderFrame &&
      event.senderFrame === event.sender.mainFrame && event.senderFrame.url === 'mana://app/terminal.html'
  }

  receive(event: IpcMainEvent, action: unknown, payload: unknown) {
    if (!this.isTerminal(event)) return
    if (action === 'ready' && !this.ready && this.pane) {
      this.ready = true
      this.pane.webContents.send('mana:terminal:data', this.buffered)
      this.buffered = ''
    }
    if (action === 'close') this.stop()
    if (action === 'input' && typeof payload === 'string' && payload.length <= 16_384) this.process?.write(payload)
    if (action === 'resize' && Array.isArray(payload) && payload.length === 2 &&
        payload.every((value) => Number.isInteger(value) && value >= 2 && value <= 500)) {
      this.process?.resize(payload[0], payload[1])
    }
  }

  stop() {
    const child = this.process
    this.process = undefined
    const pane = this.pane
    this.pane = undefined
    this.ready = false
    this.buffered = ''
    try { child?.kill() } catch { /* The child can exit before the view is closed. */ }
    if (this.window && !this.window.isDestroyed()) {
      this.window.removeListener('resize', this.layout)
      if (pane) this.window.contentView.removeChildView(pane)
    }
    if (pane && !pane.webContents.isDestroyed()) pane.webContents.close()
    this.window = undefined
  }
}
