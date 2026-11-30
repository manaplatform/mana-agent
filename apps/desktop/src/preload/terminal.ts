import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('projectTerminal', {
  ready: () => ipcRenderer.send('mana:terminal', 'ready'),
  input: (text: string) => ipcRenderer.send('mana:terminal', 'input', text),
  resize: (columns: number, rows: number) => ipcRenderer.send('mana:terminal', 'resize', [columns, rows]),
  close: () => ipcRenderer.send('mana:terminal', 'close'),
  onData(listener: (text: string) => void) {
    const callback = (_event: Electron.IpcRendererEvent, text: unknown) => {
      if (typeof text === 'string') listener(text)
    }
    ipcRenderer.on('mana:terminal:data', callback)
    return () => ipcRenderer.removeListener('mana:terminal:data', callback)
  },
})
