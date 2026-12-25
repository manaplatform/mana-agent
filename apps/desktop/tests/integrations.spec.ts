import { test, expect, _electron as electron } from '@playwright/test'
import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { desktopEnvironment } from './release-environment'

test('Integration settings validate launch changes and protect drafts', async () => {
  test.setTimeout(90_000)
  const sidecarWait = { timeout: 20_000 }
  const root = await mkdtemp(join(tmpdir(), 'mana-integrations-'))
  const config = join(root, 'mcp.json')
  const server = join(root, 'fixture.py')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  let application
  try {
    await writeFile(server, [
      'from mcp.server.fastmcp import FastMCP',
      'mcp = FastMCP("settings fixture")',
      '@mcp.tool()',
      'def echo(value: str) -> str: return value',
      'mcp.run(transport="stdio")',
    ].join('\n'))
    await writeFile(config, JSON.stringify({
      mcpServers: { fixture: { command: process.env.MANA_DESKTOP_E2E_PYTHON || process.env.MANA_DESKTOP_PYTHON ||
        (process.platform === 'win32' ? 'python.exe' : 'python3'), args: ['-I', '-B', server], enabled: true } },
    }))
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(root, 'electron')}`],
      env: desktopEnvironment({
        MANA_HOME: join(root, 'mana-home'),
        MANA_MCP_CONFIG_PATH: join(root, 'mcp.toml'),
      }),
    })
    await application.evaluate(({ dialog }, filePath) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [filePath] })
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    }, config)
    const page = await application.firstWindow()
    await page.getByRole('button', { name: 'Settings', exact: true }).click()
    await page.getByRole('link', { name: 'MCP Servers' }).click()
    await expect(page.getByText('No MCP servers configured.', { exact: true })).toBeVisible(sidecarWait)
    await page.getByText('Registered Tools', { exact: true }).click()
    await expect(page.getByText('read_file', { exact: true })).toBeVisible(sidecarWait)
    await page.getByText('Registered Tools', { exact: true }).click()
    await page.getByRole('button', { name: 'Add server', exact: true }).click()
    await page.getByLabel('Server name').fill('draft-server')
    await page.getByRole('link', { name: 'API Tokens' }).click()
    const discard = page.getByRole('dialog', { name: 'Discard changes?' })
    await expect(discard).toBeVisible()
    await discard.getByRole('button', { name: 'Keep editing' }).click()
    await expect(page.getByLabel('Server name')).toHaveValue('draft-server')
    await page.getByRole('link', { name: 'API Tokens' }).click()
    await discard.getByRole('button', { name: 'Discard changes' }).click()
    await expect(page.getByRole('heading', { name: 'Mana-Agent API' })).toBeVisible(sidecarWait)
    await expect(page.getByRole('heading', { name: 'AI providers' })).toBeVisible()
    await page.getByRole('link', { name: 'GitHub' }).click()
    await page.getByRole('button', { name: 'Connect GitHub', exact: true }).click()
    await page.getByLabel('Authentication source').selectOption('reference')
    await expect(page.getByLabel('Credential reference')).toBeVisible()
    await page.getByRole('button', { name: 'Cancel', exact: true }).click()
    await page.getByRole('link', { name: 'MCP Servers' }).click()

    await page.getByLabel('Import format').selectOption('claude')
    await page.getByRole('button', { name: 'Import', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Review imported servers' })).toBeVisible()
    await page.getByRole('button', { name: 'Import disabled servers' }).click()
    const toggle = page.getByRole('switch', { name: 'Enable fixture' })
    await expect(toggle).not.toBeChecked()
    expect(await page.evaluate(async () => {
      try {
        await (window.mana.integration as (name: string, input: unknown) => Promise<unknown>)(
          'mcpProbe', { server: 'fixture', version: 'bad' })
        return false
      } catch { return true }
    })).toBe(true)
    await toggle.click()
    await expect(toggle).toBeChecked()
    await page.getByRole('button', { name: 'Test connection' }).click()
    await expect(page.getByText('Connected', { exact: true })).toBeVisible({ timeout: 15_000 })
    await page.getByText('Tools', { exact: true }).click()
    await expect(page.getByText('echo', { exact: true })).toBeVisible()
  } finally {
    await application?.close()
    await rm(root, { recursive: true, force: true })
  }
})
