import { test, expect, _electron as electron } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import type { DesktopAPI } from '../src/contracts'
import { desktopEnvironment } from './release-environment'

test('Desktop loads the selected provider catalog and shares Configure model settings', async () => {
  test.setTimeout(120_000)
  const sidecarWait = { timeout: 20_000 }
  const scratch = await mkdtemp(join(tmpdir(), 'mana-model-selector-'))
  const folder = join(scratch, 'Model project')
  const root = resolve('../..')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  const bundledPython = process.env.MANA_DESKTOP_E2E_PYTHON
  const python = bundledPython || process.env.MANA_DESKTOP_PYTHON || 'python3'
  const env = desktopEnvironment({
    MANA_HOME: join(scratch, 'mana-home'), PYTHONPATH: join(root, 'src'), NO_PROXY: '127.0.0.1', no_proxy: '127.0.0.1',
  })
  const requests: string[] = []
  let holdOpenAI = false
  let releaseOpenAI: (() => boolean) | undefined
  const server = createServer((request, response) => {
    const provider = request.url === '/openai/v1/models' ? 'openai' :
      request.url === '/nvidia/v1/models' ? 'nvidia' : undefined
    if (!provider || request.headers.authorization !== `Bearer fixture-${provider}-saved-key`) {
      response.writeHead(401).end()
      return
    }
    requests.push(provider)
    const send = () => {
      const ids = provider === 'openai' ? [holdOpenAI ? 'fixture-openai-late' : 'fixture-openai-live'] :
        ['nvidia/fixture-main', 'nvidia/fixture-coding']
      response.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify({
        data: ids.map((id) => ({ id, input_modalities: ['text'], output_modalities: ['text'],
          context_window: 32768, max_output_tokens: 4096, tool_calling: id !== 'nvidia/fixture-main' })),
      }))
    }
    if (provider === 'openai' && holdOpenAI) {
      releaseOpenAI = () => {
        releaseOpenAI = undefined
        if (response.destroyed) return false
        send()
        return true
      }
    } else send()
  })
  let application
  try {
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    const address = server.address()
    if (!address || typeof address === 'string') throw new Error('Missing local catalog fixture address')
    await mkdir(folder)
    execFileSync(python, [...(bundledPython ? ['-I', '-B'] : []), '-c', `
import sys
from mana_agent.config.session import ConfigurationDraft

draft = ConfigurationDraft.load()
for provider in ("openai", "nvidia"):
    draft.values[f"{provider.upper()}_BASE_URL"] = f"{sys.argv[1]}/{provider}/v1"
    draft.set_secret(f"{provider.upper()}_API_KEY", f"fixture-{provider}-saved-key")
draft.set_models(provider="openai", high="fixture-openai-saved", coding="", fast="")
draft.save()
`, `http://127.0.0.1:${address.port}`], { cwd: root, env })
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`], env,
    })
    const page = await application.firstWindow()
    await application.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    }, folder)
    await page.locator('.welcome').getByRole('button', { name: 'Open project' }).click()
    await expect(page.getByRole('heading', { name: 'Sessions', exact: true })).toBeVisible(sidecarWait)
    await page.getByRole('button', { name: 'Settings', exact: true }).click()
    await page.getByRole('link', { name: 'Models & Providers', exact: true }).click()
    await expect(page.getByRole('link', { name: 'Capability Evidence' })).toHaveCount(0)
    const settingsProvider = page.getByLabel('Inference provider', { exact: true })
    const main = page.getByRole('combobox', { name: 'Main model', exact: true })
    await expect(settingsProvider).toHaveValue('openai', sidecarWait)
    await expect.poll(() => requests.includes('openai'), {
      ...sidecarWait, message: 'The catalog fixture should receive an authenticated OpenAI request',
    }).toBe(true)
    await expect(main.locator('option[value="fixture-openai-live"]')).toHaveCount(1, sidecarWait)
    await expect(main).toHaveValue('fixture-openai-saved')
    const openAI = page.getByRole('listitem').filter({ has: page.getByRole('button', { name: 'Manage OpenAI', exact: true }) })
    await expect(openAI.getByText('Key saved')).toBeVisible()
    await expect(page.getByLabel('Provider key', { exact: true })).toHaveCount(0)
    expect(new Set(requests)).toEqual(new Set(['openai']))

    await page.getByRole('button', { name: 'Manage NVIDIA', exact: true }).click()
    const key = page.getByLabel('Provider key', { exact: true })
    await expect(key).toBeFocused()
    await expect(key).toHaveValue('')
    await expect(settingsProvider).toHaveValue('openai')
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 0, checkboxChecked: false })
    })
    await key.fill('fixture-key-to-discard')
    await page.getByRole('button', { name: 'Save credential', exact: true }).click()
    await expect(page.getByText('Credential save canceled. Re-enter the key to try again.')).toBeVisible()
    await expect(key).toHaveValue('')
    await page.getByRole('button', { name: 'Cancel credential edit', exact: true }).click()
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    })

    await settingsProvider.selectOption('nvidia')
    await expect.poll(() => requests.includes('nvidia'), {
      ...sidecarWait, message: 'The catalog fixture should receive an authenticated NVIDIA request',
    }).toBe(true)
    await expect(main.locator('option[value="nvidia/fixture-main"]')).toHaveCount(1, sidecarWait)
    await expect(main.locator('option[value="fixture-openai-live"]')).toHaveCount(0)
    await expect(main).toHaveValue('')
    const save = page.getByRole('button', { name: 'Save changes' })
    await expect(save).toBeDisabled()
    await main.selectOption('nvidia/fixture-main')
    await page.getByRole('combobox', { name: 'Coding model', exact: true }).selectOption('nvidia/fixture-coding')
    await expect(save).toBeEnabled()
    await expect(page.locator('#settings-fast_model-diagnostic')).toContainText('Unsupported: Tool calling', sidecarWait)
    await expect(page.locator('#settings-model-diagnostic')).toHaveCount(0)
    await save.click()
    await expect(page.getByText('Shared settings saved.')).toBeVisible()
    const saved = await page.evaluate(() => (window as unknown as { mana: DesktopAPI }).mana.preferences())
    expect(saved).toMatchObject({
      provider: 'nvidia', model: 'nvidia/fixture-main', coding_model: 'nvidia/fixture-coding', fast_model: 'nvidia/fixture-main',
    })

    await page.getByRole('button', { name: 'Back to workspace', exact: true }).click()
    const chatProvider = page.getByLabel('Model provider', { exact: true })
    const chatModel = page.getByRole('combobox', { name: 'Model', exact: true })
    await expect(chatProvider.locator('option:checked')).toContainText('NVIDIA / nvidia/fixture-main')
    holdOpenAI = true
    await chatProvider.selectOption('openai')
    await expect.poll(() => Boolean(releaseOpenAI), sidecarWait).toBe(true)
    await chatProvider.selectOption('nvidia')
    await expect(chatModel.locator('option[value="nvidia/fixture-main"]')).toHaveCount(1, sidecarWait)
    expect(releaseOpenAI?.(), 'The held OpenAI connection should still accept the late response').toBe(true)
    await expect.poll(() => readFile(join(env.MANA_HOME, 'model_cache.json'), 'utf-8'), {
      ...sidecarWait, message: 'The sidecar should cache the late OpenAI catalog after switching providers',
    }).toContain('fixture-openai-late')
    await expect(chatModel.locator('option[value="fixture-openai-late"]')).toHaveCount(0)
    await expect(chatModel.locator('option[value="nvidia/fixture-main"]')).toHaveCount(1)

    const draft = page.getByRole('textbox', { name: 'Message', exact: true })
    const send = page.getByRole('button', { name: 'Send message' })
    const attachment = join(scratch, 'selection-notes.txt')
    await writeFile(attachment, 'Keep this attachment')
    await application.evaluate(({ dialog }, path) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [path] })
    }, attachment)
    await page.getByRole('button', { name: 'Add attachment' }).click()
    const attached = page.getByRole('button', { name: 'selection-notes.txt' })
    await expect(attached).toBeVisible()
    await draft.fill('Keep this draft')
    await expect(send).toBeDisabled()
    await page.locator('form.composer').evaluate((form) => (form as HTMLFormElement).requestSubmit())
    await expect(draft).toHaveValue('Keep this draft')
    await expect(attached).toBeVisible()
    await chatModel.selectOption('nvidia/fixture-main')
    await expect(send).toBeEnabled()
    await chatProvider.selectOption('')
    await expect(send).toBeEnabled()
  } finally {
    releaseOpenAI?.()
    try { await application?.close() }
    finally {
      server.closeAllConnections()
      await new Promise<void>((done) => server.close(() => done()))
      await rm(scratch, { recursive: true, force: true })
    }
  }
})
