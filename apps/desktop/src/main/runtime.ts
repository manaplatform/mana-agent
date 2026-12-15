import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { randomUUID } from 'node:crypto'

const LIMIT = 8 * 1024 * 1024
const PROTOCOL = 2

type Pending = { resolve: (value: unknown) => void; reject: (reason: Error) => void; timer: NodeJS.Timeout }

export class Runtime {
  private state?: {
    process: ChildProcessWithoutNullStreams
    pending: Map<string, Pending>
    buffer: Buffer
    ready?: Promise<string>
  }

  constructor(
    private readonly launch: () => { binary: string; env: NodeJS.ProcessEnv; cwd: string; isolated?: boolean },
    private readonly selectedProject: () => { id: string; directory: string } | undefined,
    private readonly onActivity: (activity: unknown) => void,
  ) {}

  async call(method: string, params: object = {}): Promise<unknown> {
    const child = this.state ?? this.start()
    await child.ready
    return this.request(child, method, params)
  }

  async version(): Promise<string> {
    const child = this.state ?? this.start()
    const version = await child.ready
    if (!version) throw new Error('The Mana-Agent runtime is unavailable.')
    return version
  }

  private start() {
    const { binary, env, cwd, isolated } = this.launch()
    if (!binary) throw new Error('The bundled Mana-Agent runtime is missing.')
    const process = spawn(binary, [...(isolated ? ['-I', '-B'] : []), '-m', 'mana_agent.runtime'], { cwd, env, windowsHide: true, stdio: 'pipe' })
    const state: NonNullable<Runtime['state']> = { process, pending: new Map(), buffer: Buffer.alloc(0) }
    this.state = state
    const fail = () => this.disconnect(state)
    process.once('exit', fail)
    process.once('error', fail)
    process.stdin.on('error', fail)
    process.stderr.resume()
    process.stdout.on('data', (data: Buffer) => {
      try {
        state.buffer = Buffer.concat([state.buffer, data])
        while (state.buffer.length >= 4) {
          const size = state.buffer.readUInt32BE(0)
          if (!size || size > LIMIT) throw new Error('Invalid runtime frame')
          if (state.buffer.length < size + 4) break
          const message = JSON.parse(state.buffer.subarray(4, 4 + size).toString('utf8')) as unknown
          state.buffer = state.buffer.subarray(size + 4)
          this.receive(state, message)
        }
      } catch {
        process.kill()
        fail()
      }
    })
    state.ready = this.request(state, 'runtime.hello', { protocol: PROTOCOL }).then(async (result) => {
      if (typeof result !== 'object' || result === null || !('protocol' in result) || result.protocol !== PROTOCOL) {
        throw new Error('Desktop and the bundled runtime use different protocol versions.')
      }
      if (!('runtime_version' in result) || typeof result.runtime_version !== 'string' || !result.runtime_version) {
        throw new Error('The Mana-Agent runtime did not report its Core version.')
      }
      const project = this.selectedProject()
      if (project) {
        const restored = await this.request(state, 'project.open', { directory: project.directory })
        if (typeof restored !== 'object' || restored === null || !('id' in restored) || restored.id !== project.id) {
          throw new Error('The saved project cannot be restored. Select the project again.')
        }
      }
      return result.runtime_version
    }).catch((error: unknown) => {
      process.kill()
      fail()
      throw error
    })
    return state
  }

  private receive(state: NonNullable<Runtime['state']>, value: unknown) {
    if (typeof value === 'object' && value !== null && 'event' in value &&
        value.event === 'session.activity' && 'activity' in value && !('id' in value)) {
      if (this.state === state) this.onActivity(value.activity)
      return
    }
    if (typeof value !== 'object' || value === null || !('id' in value) || typeof value.id !== 'string') {
      throw new Error('Invalid runtime response')
    }
    const request = state.pending.get(value.id)
    if (!request) return
    if (('result' in value) === ('error' in value)) throw new Error('Invalid runtime response')
    state.pending.delete(value.id)
    clearTimeout(request.timer)
    if ('result' in value) {
      request.resolve(value.result)
    } else if ('error' in value && typeof value.error === 'object' && value.error !== null &&
               'message' in value.error && typeof value.error.message === 'string') {
      request.reject(new Error(value.error.message))
    } else {
      request.reject(new Error('Invalid runtime error response'))
    }
  }

  private request(state: NonNullable<Runtime['state']>, method: string, params: object) {
    if (this.state !== state || state.pending.size >= 24) {
      return Promise.reject(new Error('Mana-Agent runtime is unavailable or busy.'))
    }
    const id = randomUUID()
    const data = Buffer.from(JSON.stringify({ id, method, params }))
    if (data.length > LIMIT) return Promise.reject(new Error('The runtime request is too large.'))
    const header = Buffer.alloc(4)
    header.writeUInt32BE(data.length)
    return new Promise<unknown>((resolve, reject) => {
      const timeout = method === 'execution.start' || method === 'execution.resume' ? 24 * 60 * 60_000 : 60_000
      const timer = setTimeout(() => {
        state.pending.delete(id)
        reject(new Error('The runtime did not respond. Inspect the session before retrying.'))
      }, timeout)
      state.pending.set(id, { resolve, reject, timer })
      state.process.stdin.write(Buffer.concat([header, data]))
    })
  }

  private disconnect(state: NonNullable<Runtime['state']>) {
    if (this.state === state) this.state = undefined
    for (const pending of state.pending.values()) {
      clearTimeout(pending.timer)
      pending.reject(new Error('The Mana-Agent runtime disconnected. Reopen the session to inspect its saved state.'))
    }
    state.pending.clear()
  }

  async close() {
    const state = this.state
    if (!state) return
    await new Promise<void>((resolve) => {
      const timer = setTimeout(() => {
        state.process.kill()
        resolve()
      }, 4000)
      state.process.once('close', () => {
        clearTimeout(timer)
        resolve()
      })
      state.process.stdin.end()
    })
  }
}
