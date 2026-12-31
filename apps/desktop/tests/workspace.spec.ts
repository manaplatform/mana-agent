import { test, expect, _electron as electron } from '@playwright/test'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdtemp, mkdir, readFile, rm, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import type { DesktopAPI } from '../src/contracts'
import { desktopEnvironment } from './release-environment'

const { desktopExecutable } = require('../scripts/start.cjs') as { desktopExecutable: () => string }

test('Electron opens a real project and reads Python sessions, Git and TaskBoard', async () => {
  test.setTimeout(180_000)
  const scratch = await mkdtemp(join(tmpdir(), 'mana-electron-'))
  const folder = join(scratch, 'Smoke project')
  await mkdir(folder)
  const root = resolve('../..')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  const bundledPython = process.env.MANA_DESKTOP_E2E_PYTHON
  const binary = bundledPython || process.env.MANA_DESKTOP_PYTHON || 'python3'
  const env = {
    ...process.env, MANA_HOME: join(scratch, 'mana-home'), PYTHONPATH: join(root, 'src'),
  } as Record<string, string>
  let application
  try {
    execFileSync('git', ['init', '-q', folder])
    await writeFile(join(folder, 'smoke.txt'), 'before\n')
    execFileSync('git', ['add', '--', 'smoke.txt'], { cwd: folder })
    execFileSync('git', ['-c', 'user.name=Test', '-c', 'user.email=test@example.org',
      'commit', '--no-gpg-sign', '-qm', 'Initial commit'], { cwd: folder })
    await writeFile(join(folder, 'smoke.txt'), 'after\n')
    const runPython = (script: string) => execFileSync(binary,
      [...(bundledPython ? ['-I', '-B'] : []), '-c', script, folder], { env, cwd: root })
    runPython(`
from pathlib import Path
import sys
from mana_agent.canvas import CanvasService
from mana_agent.canvas.config import CanvasConfig
from mana_agent.canvas.models import OwnerRef
from mana_agent.coding.evidence_activity import evidence_activity_summary
from mana_agent.config.settings import mana_home
from mana_agent.execution_supervisor.models import ExecutionState, TaskRecord, VerificationStatus
from mana_agent.execution_supervisor.store import LocalExecutionStore
from mana_agent.services.chat_session_history import ChatSessionHistory
from mana_agent.services.execution_event_hub import ExecutionEventHub
from mana_agent.workspaces.service import WorkspaceService

root = Path(sys.argv[1])
workspace = WorkspaceService()
record = workspace.create_session(root, session_id="session_desktop_smoke")
session = record.session_id
history = ChatSessionHistory(session)
for turn, user, reply in (
    ("first-turn", "First request", "First reply"),
    ("second-turn", "Second request", "Second reply"),
):
    history.append(role="user", content=user, turn_id=turn)
    history.append(role="assistant", content=reply, turn_id=turn)
hub = ExecutionEventHub()
scope = dict(conversation_id=session, repository_id=record.primary_repository_id)
hub.emit("agent.started", title="First routing", execution_id="first-turn", **scope)
hub.emit("agent.started", title="Second routing", execution_id="second-turn", **scope)
read_label = evidence_activity_summary("read_file", {"path": "smoke.txt"}, "success",
    {"path": "smoke.txt", "start_line": 1, "end_line": 1})
hub.publish({**scope, "type": "tool.completed", "backend": "internal", "tool_name": "read_file",
    "title": read_label, "summary": read_label, "execution_id": "first-turn", "status": "success",
    "metadata": {"provenance": "native_tool_runner", "public_summary": read_label,
        "prompt": "fixture private reading prompt", "arguments": {"private": "fixture private argument"}}})
hub.emit("warning", title="Workspace diagnostic", **scope)
hub.emit("coding.progress", title="Detached coding activity", execution_id="unmatched-run",
    status="cancelled", **scope)
canvas = CanvasService(config=CanvasConfig(enabled=True), repository_id=record.primary_repository_id)
canvas.create_surface(session_id=session, conversation_id=session, surface_id="portable",
    owner=OwnerRef(agent_id="test"), correlation_id="test")
canvas.update_components(session_id=session, conversation_id=session, surface_id="portable",
    components=[{"id":"root","component":"Text","text":"Native canvas snapshot"}], correlation_id="test")
LocalExecutionStore(mana_home() / "execution").create_task(TaskRecord(
    session_id=session, repository_id=record.primary_repository_id, assigned_agent="lane:coding",
    state=ExecutionState.COMPLETED, verification_status=VerificationStatus.PASSED, token_usage=42))
`)
    const executablePath = packaged ?? (process.platform === 'darwin' ? desktopExecutable() : undefined)
    if (process.platform === 'darwin' && executablePath) {
      const contents = resolve(executablePath, '../..')
      const plist = join(contents, 'Info.plist')
      const bundleValue = (key: string) =>
        execFileSync('/usr/bin/plutil', ['-extract', key, 'raw', '-o', '-', plist], { encoding: 'utf8' }).trim()
      expect(bundleValue('CFBundleDisplayName')).toBe('Mana-Agent')
      expect(bundleValue('CFBundleName')).toBe(packaged ? 'Mana-Agent Desktop' : 'Electron')
      if (!packaged) {
        expect(bundleValue('CFBundleIconFile')).toBe('mana-agent.icns')
        const icon = await readFile(join(contents, 'Resources', 'mana-agent.icns'))
        expect(icon.toString('ascii', 0, 4)).toBe('icns')
        const xcode = spawnSync('/usr/bin/xcodebuild', ['-version'], { encoding: 'utf8' })
        const xcodeMajor = Number(xcode.stdout?.match(/^Xcode (\d+)/)?.[1])
        const macOS = Number.parseInt(execFileSync('/usr/bin/sw_vers', ['-productVersion'], { encoding: 'utf8' }), 10)
        const catalog = join(contents, 'Resources', 'Assets.car')
        if (macOS >= 26 && xcode.status === 0 && xcodeMajor >= 26) {
          expect(bundleValue('CFBundleIconName')).toBe('ManaAgent')
          expect((await stat(catalog)).size).toBeGreaterThan(0)
        } else {
          await expect(stat(catalog)).rejects.toMatchObject({ code: 'ENOENT' })
        }
      }
    }
    application = await electron.launch({
      executablePath,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`], env: desktopEnvironment(env),
    })
    const page = await application.firstWindow()
    expect(await application.evaluate(({ app }) => app.isPackaged)).toBe(Boolean(packaged))
    await expect(page).toHaveTitle('Mana-Agent')
    await expect(page.getByRole('heading', { name: 'Mana-Agent' })).toBeVisible()
    const welcomeLogo = page.getByRole('img', { name: 'Mana-Agent', exact: true })
    await expect(welcomeLogo).not.toHaveJSProperty('naturalWidth', 0)
    const appIcon = page.locator('.brand img')
    await expect(appIcon).toHaveAttribute('src', /^\.\/mana-icon-(light|dark)\.png$/)
    await expect(appIcon).toHaveJSProperty('naturalWidth', 1024)
    await expect(appIcon).toHaveJSProperty('naturalHeight', 1024)
    await page.getByRole('button', { name: /Smoke project/ }).click()
    await expect(page.getByRole('heading', { name: 'Sessions' })).toBeVisible()
    const core = process.env.MANA_DESKTOP_E2E_CORE_VERSION
    const desktop = process.env.MANA_DESKTOP_E2E_DESKTOP_VERSION
    if (core && desktop) {
      const diagnostics = await page.evaluate(() => (window as unknown as { mana: DesktopAPI }).mana.health())
      expect(diagnostics).toMatchObject({ ready: true, desktopVersion: desktop, coreVersion: core })
      expect(await application.evaluate(() => process.argv.includes('--no-sandbox'))).toBe(false)
    }

    const isolation = await page.evaluate(() => {
      const exposed = globalThis as typeof globalThis & { mana: DesktopAPI; require?: unknown; process?: unknown }
      return [typeof exposed.require, typeof exposed.process, Object.keys(exposed.mana).includes('execute')]
    })
    expect(isolation).toEqual(['undefined', 'undefined', false])
    const declined = await page.evaluate(async () => {
      const exposed = globalThis as typeof globalThis & { mana: DesktopAPI }
      return exposed.mana.gitStatus('other_project').then(() => false, () => true)
    })
    expect(declined).toBe(true)

    const timeline = page.locator('.timeline')
    const general = timeline.getByRole('region', { name: 'Activity', exact: true })
    const coding = timeline.getByRole('region', { name: 'Coding activity', exact: true })
    const transcript = timeline.locator('.message > div').or(general.or(coding).locator('summary'))
    await expect(transcript).toHaveText([
      'First request', /First routing/, /Read smoke\.txt, line 1/, 'First reply',
      'Second request', /Second routing/, 'Second reply',
    ])
    const firstActivity = general.filter({ hasText: 'First routing' })
    await expect(general).toHaveCount(2)
    await expect(coding.getByText('Read smoke.txt, line 1', { exact: true })).toBeVisible()
    await expect(coding).not.toContainText(/Evidence gathered|fixture private/)
    const inspector = page.getByRole('complementary', { name: 'Execution inspector' })
    const sessionActivity = inspector.getByText('Session activity', { exact: true })
    const diagnostic = inspector.getByText('Workspace diagnostic', { exact: true })
    const detachedCoding = inspector.getByText('Detached coding activity', { exact: true })
    await expect(sessionActivity).toBeVisible()
    await expect(diagnostic).toBeHidden()
    await expect(detachedCoding).toBeHidden()
    await sessionActivity.click()
    await expect(diagnostic).toBeVisible()
    await expect(inspector.getByRole('region', { name: 'Coding activity', exact: true })
      .getByText('Detached coding activity', { exact: true })).toBeVisible()
    await expect(timeline.getByText(/Session activity|Workspace diagnostic|Detached coding activity/)).toHaveCount(0)
    await sessionActivity.click()
    await expect(diagnostic).toBeHidden()
    await expect(detachedCoding).toBeHidden()
    await firstActivity.getByText('First routing', { exact: true }).click()

    runPython(`
from mana_agent.services.execution_event_hub import ExecutionEventHub
from mana_agent.workspaces.service import WorkspaceService

record = WorkspaceService().store.get_session("session_desktop_smoke")
ExecutionEventHub().emit("agent.completed", title="First routing completed", status="success",
    conversation_id=record.session_id, repository_id=record.primary_repository_id, execution_id="first-turn")
`)
    await expect(transcript).toHaveText([
      'First request', /^First routing\s*running$/, /First routing completed/, /Read smoke\.txt, line 1/, 'First reply',
      'Second request', /Second routing/, 'Second reply',
    ])
    await expect(general).toHaveCount(2)
    await expect(firstActivity.locator('details').first()).toHaveJSProperty('open', true)

    const appendReply = (turn: string, body: string) => runPython(`
from mana_agent.services.chat_session_history import ChatSessionHistory

ChatSessionHistory("session_desktop_smoke").append(
    role="assistant", content=${JSON.stringify(body)}, turn_id=${JSON.stringify(turn)})
`)
    const scrollDistance = () => timeline.evaluate((node) => node.scrollHeight - node.clientHeight - node.scrollTop)
    const scrollFromBottom = (distance: number) => timeline.evaluate((node, offset) => new Promise<number>((resolve) => {
      const target = node.scrollHeight - node.clientHeight - offset
      if (Math.abs(node.scrollTop - target) <= 1) {
        resolve(node.scrollTop)
        return
      }
      node.addEventListener('scroll', () => resolve(node.scrollTop), { once: true })
      node.scrollTop = target
    }), distance)

    appendReply('long-turn', 'Long reply\n'.repeat(100))
    await expect(timeline.getByText(/Long reply/)).toBeVisible()
    expect(await scrollFromBottom(0)).toBeGreaterThan(80)
    const readingPosition = await scrollFromBottom(48)

    appendReply('paused-turn', 'Reply while reading history')
    await expect(timeline.getByText('Reply while reading history', { exact: true })).toBeVisible()
    await expect(timeline).toHaveJSProperty('scrollTop', readingPosition)

    await scrollFromBottom(0)
    appendReply('following-turn', 'Reply after returning to the bottom')
    await expect(timeline.getByText('Reply after returning to the bottom', { exact: true })).toBeVisible()
    await expect.poll(scrollDistance).toBeLessThanOrEqual(1)

    await page.getByRole('button', { name: 'Changes', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Commit history' })).toBeVisible()
    await expect(page.getByText('Initial commit')).toBeVisible()
    await page.getByRole('button', { name: /smoke.txt/ }).click()
    await expect(page.getByLabel('Changes diff')).toBeVisible({ timeout: 30_000 })
    await page.getByRole('button', { name: 'Task Board' }).click()
    await expect(page.getByRole('main').getByText('No tasks recorded for this project.')).toBeVisible()
    await page.getByText('coding · completed').click()
    await expect(page.getByText('42 recorded tokens')).toBeVisible()
    await page.getByRole('button', { name: 'Live Canvas', exact: true }).click()
    await expect(page.getByText('Native canvas snapshot')).toBeVisible()

    const namespace = await page.evaluate(() => typeof (window as unknown as Record<string, unknown>).projectTerminal)
    expect(namespace).toBe('undefined')
    await application.evaluate(({ dialog }) => {
      // Replace only the native user interaction. PTY and runtime admission stay real.
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    })
    await page.getByRole('button', { name: 'Terminal', exact: true }).click()
    await page.getByRole('button', { name: 'Open shell' }).click()
    const getTerminal = () => application!.evaluate(({ webContents }) =>
      webContents.getAllWebContents().some((view) => view.getURL() === 'mana://app/terminal.html'))
    await expect.poll(getTerminal).toBe(true)
    const output = await application.evaluate(async ({ webContents }, command) => {
      const view = webContents.getAllWebContents().find((item) => item.getURL() === 'mana://app/terminal.html')
      if (!view) return ''
      return view.executeJavaScript(`
        new Promise((resolve) => {
          let received = ''
          const stop = window.projectTerminal.onData((chunk) => {
            received += chunk
            if (received.includes('MANA_PTY_OK')) {
              stop()
              resolve(received)
            }
          })
          setTimeout(() => { stop(); resolve(received) }, 12000)
          window.projectTerminal.input(${JSON.stringify(command)})
        })
      `)
    }, process.platform === 'win32' ? 'echo MANA_PTY_O^K\r' : "printf 'MANA_PTY_%s\\n' OK\r")
    expect(output).toContain('MANA_PTY_OK')
    await application.evaluate(async ({ webContents }) => {
      const view = webContents.getAllWebContents().find((item) => item.getURL() === 'mana://app/terminal.html')
      await view?.executeJavaScript('window.projectTerminal.close()').catch(() => undefined)
    })
    await expect.poll(getTerminal).toBe(false)
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})
