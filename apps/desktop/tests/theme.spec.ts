import { test, expect, _electron as electron } from '@playwright/test'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import tokens from '../../../src/mana_agent/ui/midnight-navy.json'
import { desktopEnvironment } from './release-environment'

const rgb = (hex: string) => 'rgb(' + [1, 3, 5].map((index) => parseInt(hex.slice(index, index + 2), 16)).join(', ') + ')'

test('Midnight Navy applies contrast tokens to the Electron workspace and live shell', async () => {
  test.setTimeout(120_000)
  const scratch = await mkdtemp(join(tmpdir(), 'mana-theme-'))
  const folder = join(scratch, 'Theme project')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  let application
  try {
    await mkdir(folder)
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`],
      env: desktopEnvironment({ MANA_HOME: join(scratch, 'mana-home') }),
    })
    const page = await application.firstWindow()
    await page.emulateMedia({ colorScheme: 'dark' })
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    const openProject = page.locator('.welcome').getByRole('button', { name: 'Open project' })
    await expect(openProject).toHaveCSS('background-color', rgb(tokens.shared.brand))
    await expect(openProject).toHaveCSS('color', rgb(tokens.shared['on-brand']))
    await application.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    }, folder)
    await openProject.click()
    const settings = page.getByRole('button', { name: 'Settings', exact: true })
    await settings.click()
    if (packaged && process.env.MANA_DESKTOP_E2E_CORE_VERSION) {
      await expect(page.getByText(`Mana-Agent Core ${process.env.MANA_DESKTOP_E2E_CORE_VERSION}`, { exact: true })).toBeVisible()
      await expect(page.getByText(`Mana-Agent Desktop ${process.env.MANA_DESKTOP_E2E_DESKTOP_VERSION}`, { exact: true })).toBeVisible()
    }
    const theme = page.getByLabel('Theme', { exact: true })
    await expect(settings).toHaveCSS('background-color', rgb(tokens.shared['brand-hover']))
    await page.mouse.move(0, 0)
    for (const scheme of ['dark', 'light'] as const) {
      await theme.selectOption(scheme)
      await expect(settings).toHaveAttribute('aria-current', 'page')
      await expect(settings).toHaveCSS('background-color', rgb(tokens.shared.brand))
      await expect(settings).toHaveCSS('color', rgb(tokens.shared['on-brand']))
      await expect(page.locator('body')).toHaveCSS('background-color', rgb(tokens[scheme].background))
      await expect.poll(() => application!.evaluate(({ nativeTheme }) => nativeTheme.themeSource)).toBe(scheme)
      await page.keyboard.press('Tab')
      const focused = page.locator(':focus-visible')
      await expect(focused).toHaveCSS('outline-style', 'solid')
      await expect(focused).toHaveCSS('outline-color', rgb(tokens[scheme].focus))
    }
    await page.getByRole('button', { name: 'Terminal', exact: true }).click()
    await expect(page.getByLabel('Command output')).toHaveCSS('background-color', rgb(tokens.light.input))
    await page.getByRole('button', { name: 'Open shell' }).click()
    const shellAppearance = () => application!.evaluate(async ({ webContents }) => {
      const view = webContents.getAllWebContents().find((item) => item.getURL() === 'mana://app/terminal.html')
      return view?.executeJavaScript('document.documentElement.dataset.theme')
    })
    await expect.poll(shellAppearance).toBe('light')
    await settings.click()
    await theme.selectOption('dark')
    await expect.poll(shellAppearance).toBe('dark')
    await theme.selectOption('system')
    await page.emulateMedia({ colorScheme: 'light' })
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    await page.emulateMedia({ colorScheme: 'dark' })
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})
