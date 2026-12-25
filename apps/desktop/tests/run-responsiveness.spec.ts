import { test, expect, _electron as electron } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import type { Activity, DesktopAPI, ExecutionScope } from '../src/contracts'
import { desktopEnvironment } from './release-environment'

type HeldRun = {
  scope?: ExecutionScope
  secondScope?: ExecutionScope
  releaseSecond?: () => void
  releaseRun?: () => void
  historyWaiting: boolean
  releaseReads?: () => void
  cancelled: boolean
  modelReady: boolean
}

test('two held runs stream to their own chats and can settle independently', async () => {
  test.setTimeout(120_000)
  const sidecarWait = { timeout: 20_000 }
  const scratch = await mkdtemp(join(tmpdir(), 'mana-active-run-'))
  const origin = join(scratch, 'Original project')
  const alternate = join(scratch, 'Alternate project')
  const root = resolve('../..')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  const bundledPython = process.env.MANA_DESKTOP_E2E_PYTHON
  const python = bundledPython || process.env.MANA_DESKTOP_PYTHON || 'python3'
  const env = desktopEnvironment({ MANA_HOME: join(scratch, 'mana-home'), PYTHONPATH: join(root, 'src') })
  let application
  try {
    await Promise.all([mkdir(origin), mkdir(alternate)])
    execFileSync(python, [...(bundledPython ? ['-I', '-B'] : []), '-c', `
import sys
from mana_agent.workspaces.service import WorkspaceService

service = WorkspaceService()
for session, title in (("session_existing", "Existing chat"), ("session_origin", "Original chat")):
    service.create_session(sys.argv[1], session_id=session)
    service.rename_session(session, title)
`, origin], { cwd: root, env })
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`], env,
    })
    const page = await application.firstWindow()
    await application.evaluate(({ app, BrowserWindow, dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
      // Hold only the turn and its projections. The real bridge, main-process
      // scope checks, project selection, and session creation stay in use.
      const load = process.getBuiltinModule('module')!.createRequire(`${app.getAppPath()}/package.json`)
      const runtime = (load('./dist/main/runtime.js') as typeof import('../src/main/runtime')).Runtime.prototype
      const original = runtime.call
      const fixture: HeldRun = { historyWaiting: false, cancelled: false, modelReady: false }
      const heldReads = new Promise<void>((release) => { fixture.releaseReads = release })
      const globals = globalThis as typeof globalThis & { heldRun: HeldRun }
      globals.heldRun = fixture
      runtime.call = async function (method, params = {}) {
        const requested = params as Partial<ExecutionScope> & { after?: number }
        if (method === 'execution.start') {
          if (requested.session === 'session_existing') {
            fixture.secondScope = params as ExecutionScope
            BrowserWindow.getAllWindows()[0].webContents.send('mana:session:activity', {
              type: 'agent.checkout', title: 'Second chat is waiting for the checkout writer', status: 'running',
              repository_id: requested.project, conversation_id: requested.session,
              execution_id: 'second-task', turn_id: requested.turn, event_id: 'second-live', sequence: 1,
            })
            await new Promise<void>((release) => { fixture.releaseSecond = release })
            return { answer: 'Answer for the second chat' }
          }
          fixture.scope = params as ExecutionScope
          await new Promise<void>((release) => { fixture.releaseRun = release })
          return { answer: 'Answer for the original chat', next_prompt: {
            kind: 'mode.approval', task_id: 'task_original', inbox_id: 'inbox_original',
            digest: 'a'.repeat(64), preview: 'Review in the original chat',
          } }
        }
        if (method === 'execution.cancel' && fixture.scope?.turn === requested.turn) {
          fixture.cancelled = true
          fixture.releaseRun?.()
          return { cancelled: true }
        }
        if (method === 'execution.cancel' && fixture.secondScope?.turn === requested.turn) {
          fixture.releaseSecond?.()
          return { cancelled: true }
        }
        if (fixture.scope && fixture.scope.project === requested.project && fixture.scope.session === requested.session) {
          if (method === 'execution.preview') return { text: 'Preview for the original chat' }
          if (method === 'session.read') {
            fixture.historyWaiting = true
            await heldReads
          }
          if (method === 'session.events') {
            const metadata = { execution_id: fixture.scope.turn, type: 'model.metadata',
              operation_id: 'fixture_metadata', title: 'Checking model capabilities' }
            const rows: Activity[] = [{
              event_id: 'fixture_event', execution_id: fixture.scope.turn, sequence: 1,
              type: 'agent.routing', title: 'Routing the held turn', status: 'running',
            }, { ...metadata, event_id: 'fixture_metadata_started', sequence: 2, status: 'running' }]
            if (fixture.modelReady) rows.push(
              { ...metadata, event_id: 'fixture_metadata_completed', sequence: 3, status: 'success' },
              { event_id: 'fixture_model', execution_id: fixture.scope.turn, sequence: 4,
                type: 'model.started', title: 'Waiting for model', status: 'running', metadata: { model: 'fixture-model' } },
            )
            return rows.filter((row) => (row.sequence ?? 0) > (requested.after ?? 0))
          }
        }
        return original.call(this, method, params)
      }
    }, origin)

    await page.locator('.welcome').getByRole('button', { name: 'Open project' }).click()
    const originalChat = page.getByRole('button', { name: 'Original chat' })
    await originalChat.click(sidecarWait)
    await page.getByRole('textbox', { name: 'Message', exact: true }).fill('Keep this turn active')
    await page.getByRole('button', { name: 'Send message' }).click()
    await expect(page.getByText('Run in progress · Original project')).toBeVisible()
    await expect(page.getByText('Preview for the original chat')).toBeVisible(sidecarWait)
    await expect.poll(() => application!.evaluate(() =>
      (globalThis as typeof globalThis & { heldRun: HeldRun }).heldRun.historyWaiting), sidecarWait).toBe(true)
    await expect(page.getByText('Routing the held turn')).toBeVisible(sidecarWait)
    await expect(page.locator('.run-banner').getByText('Checking model capabilities')).toBeVisible(sidecarWait)
    await application.evaluate(() => {
      (globalThis as typeof globalThis & { heldRun: HeldRun }).heldRun.modelReady = true
    })
    await expect(page.getByText('Waiting for fixture-model', { exact: true })).toBeVisible(sidecarWait)

    await page.getByRole('button', { name: 'Settings', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Back to workspace' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Return to run' })).toBeVisible()
    await page.getByRole('button', { name: 'Back to workspace' }).click()

    await page.getByRole('button', { name: 'Existing chat' }).click()
    await expect(page.getByText('Preview for the original chat')).toHaveCount(0)
    await page.getByRole('textbox', { name: 'Message', exact: true }).fill('Start the second turn')
    await page.getByRole('button', { name: 'Send message' }).click()
    await expect(page.getByRole('region', { name: 'Activity', exact: true })
      .getByText('Second chat is waiting for the checkout writer')).toBeVisible(sidecarWait)
    await expect(page.getByRole('button', { name: 'Cancel run', exact: true })).toHaveCount(2)
    await page.locator('.run-banner').filter({ hasText: 'Existing chat' })
      .getByRole('button', { name: 'Cancel run', exact: true }).click()
    await expect(page.getByText('Answer for the second chat')).toBeVisible(sidecarWait)
    await expect(page.getByRole('button', { name: 'Cancel run', exact: true })).toHaveCount(1)
    await page.getByRole('button', { name: 'New session' }).click()
    await expect(page.getByRole('button', { name: 'New chat' })).toHaveAttribute('aria-current', 'true', sidecarWait)
    await page.getByRole('textbox', { name: 'Message', exact: true }).fill('Keep my second draft')
    await expect(page.getByRole('button', { name: 'Send message' })).toBeEnabled()
    await page.getByRole('button', { name: 'Return to run' }).click()
    await expect(page.getByRole('textbox', { name: 'Steer execution' })).toBeVisible()
    await page.getByRole('button', { name: 'New chat' }).click()
    await expect(page.getByRole('textbox', { name: 'Message', exact: true })).toHaveValue('Keep my second draft')

    await application.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
    }, alternate)
    await page.getByRole('button', { name: 'Open project' }).click()
    await expect(page.locator('.project-crumb')).toHaveText('Alternate project', sidecarWait)
    await expect(page.getByRole('textbox', { name: 'Message', exact: true })).toBeEnabled(sidecarWait)
    const scope = await application.evaluate(() => (globalThis as typeof globalThis & { heldRun: HeldRun }).heldRun.scope!)
    const rejection = await page.evaluate(async (target) => {
      const mana = (window as unknown as { mana: DesktopAPI }).mana
      try { await mana.cancel({ ...target, turn: 'another-turn' }) }
      catch (error) { return String(error) }
      return ''
    }, scope)
    expect(rejection).toContain('selected turn is no longer active')
    await page.getByRole('button', { name: 'Return to run' }).click()
    await expect(originalChat).toHaveAttribute('aria-current', 'true', sidecarWait)
    await page.getByRole('button', { name: 'Open project' }).click()
    await expect(page.locator('.project-crumb')).toHaveText('Alternate project', sidecarWait)
    await page.getByRole('textbox', { name: 'Message', exact: true }).fill('Keep my other project draft')
    await page.getByRole('button', { name: 'Cancel run', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Return to run' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Send message' })).toBeEnabled()
    await expect(page.getByText('Answer for the original chat')).toHaveCount(0)
    await expect(page.getByText('Review in the original chat')).toHaveCount(0)
    expect(await application.evaluate(() =>
      (globalThis as typeof globalThis & { heldRun: HeldRun }).heldRun.cancelled)).toBe(true)

    await application.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
    }, origin)
    await page.getByRole('button', { name: 'Open project' }).click()
    await originalChat.click(sidecarWait)
    await expect(page.getByText('Answer for the original chat')).toBeVisible()
    await expect(page.getByText('Review in the original chat')).toBeVisible()
    await application.evaluate(() => (globalThis as typeof globalThis & { heldRun: HeldRun }).heldRun.releaseReads?.())
    await page.getByLabel('Actions for Existing chat').click()
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 0, checkboxChecked: false })
    })
    const deleteButton = page.getByRole('button', { name: 'Delete session Existing chat' })
    await deleteButton.click()
    await expect(page.getByRole('button', { name: 'Existing chat', exact: true })).toBeVisible(sidecarWait)
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    })
    await deleteButton.click()
    await expect(page.getByRole('button', { name: 'Existing chat', exact: true })).toHaveCount(0, sidecarWait)
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})
