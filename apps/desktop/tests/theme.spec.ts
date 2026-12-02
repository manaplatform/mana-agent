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
    const topBar = page.locator('header.top')
    const expectBranding = async (scheme: 'dark' | 'light') => {
      const icon = `./mana-icon-${scheme}.png`
      const brand = topBar.locator('.brand img')
      await expect(topBar).toHaveCSS('background-color', rgb(tokens[scheme].panel))
      await expect(brand).toHaveAttribute('src', icon)
      await expect(brand).toHaveJSProperty('complete', true)
      await expect(brand).toHaveJSProperty('naturalWidth', 1024)
      await expect(page.locator('link[rel="icon"]')).toHaveAttribute('href', icon)
    }
    await expectBranding('dark')
    const openProject = page.locator('.welcome').getByRole('button', { name: 'Open project' })
    await expect(openProject).toHaveCSS('background-color', rgb(tokens.shared.brand))
    await expect(openProject).toHaveCSS('color', rgb(tokens.shared['on-brand']))
    await application.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    }, folder)
    await openProject.click()
    const sidecarWait = { timeout: 20_000 }
    await expect(page.getByRole('heading', { name: 'Sessions', exact: true })).toBeVisible(sidecarWait)
    const settings = page.getByRole('button', { name: 'Settings', exact: true })
    await settings.click()
    const appearance = page.getByRole('link', { name: 'Appearance', exact: true })
    const back = page.getByRole('button', { name: 'Back to workspace', exact: true })
    const coreVersion = process.env.MANA_DESKTOP_E2E_CORE_VERSION
    const desktopVersion = process.env.MANA_DESKTOP_E2E_DESKTOP_VERSION
    if (packaged && (coreVersion !== undefined || desktopVersion !== undefined)) {
      if (!coreVersion || !desktopVersion) throw new Error('Packaged smoke requires both expected versions.')
      await page.getByRole('link', { name: 'About', exact: true }).click()
      const versionRow = (label: string) => page.locator('.settings-facts > div')
        .filter({ has: page.getByText(label, { exact: true }) })
      const core = versionRow('Mana-Agent Core').locator('dd')
      const desktop = versionRow('Mana-Agent Desktop').locator('dd')
      // About displays both version rows after the sidecar health request settles.
      await expect(core).toBeVisible(sidecarWait)
      await expect(core).toHaveText(coreVersion)
      await expect(desktop).toBeVisible()
      await expect(desktop).toHaveText(desktopVersion)
    }
    await appearance.click()
    const theme = page.getByLabel('Theme', { exact: true })
    await page.mouse.move(0, 0)
    for (const scheme of ['dark', 'light'] as const) {
      await theme.selectOption(scheme)
      await expectBranding(scheme)
      await expect(page.locator('.settings-brand img')).toHaveAttribute('src', `./mana-icon-${scheme}.png`)
      await expect(appearance).toHaveAttribute('aria-current', 'page')
      await expect(appearance).toHaveCSS('background-color', rgb(tokens.shared.brand))
      await expect(appearance).toHaveCSS('color', rgb(tokens.shared['on-brand']))
      await expect(page.locator('body')).toHaveCSS('background-color', rgb(tokens[scheme].background))
      await expect.poll(() => application!.evaluate(({ nativeTheme }) => nativeTheme.themeSource)).toBe(scheme)
      await page.keyboard.press('Tab')
      const focused = page.locator(':focus-visible:not(input[type=search]), .settings-search:has(input:focus-visible)')
      await expect(focused).toHaveCSS('outline-style', 'solid')
      await expect(focused).toHaveCSS('outline-color', rgb(tokens[scheme].focus))
    }
    await back.click()
    await expectBranding('light')
    await page.getByRole('button', { name: 'Terminal', exact: true }).click()
    await expect(page.getByLabel('Command output')).toHaveCSS('background-color', rgb(tokens.light.input))
    await page.getByRole('button', { name: 'Open shell' }).click()
    const shellAppearance = () => application!.evaluate(async ({ webContents }) => {
      const view = webContents.getAllWebContents().find((item) => item.getURL() === 'mana://app/terminal.html')
      return view?.executeJavaScript('document.documentElement.dataset.theme')
    })
    const shellVisibility = () => application!.evaluate(({ BrowserWindow }) =>
      BrowserWindow.getAllWindows()[0]?.contentView.children.find((view) =>
        'webContents' in view && (view as Electron.WebContentsView).webContents.getURL() === 'mana://app/terminal.html')?.getVisible())
    await expect.poll(shellAppearance).toBe('light')
    await expect.poll(shellVisibility).toBe(true)
    await settings.click()
    await expect.poll(shellVisibility).toBe(false)
    await appearance.click()
    await theme.selectOption('dark')
    await expect.poll(shellAppearance).toBe('dark')
    await theme.selectOption('system')
    await page.emulateMedia({ colorScheme: 'light' })
    await expectBranding('light')
    await page.emulateMedia({ colorScheme: 'dark' })
    await expectBranding('dark')
    await back.click()
    await expect(page.getByRole('heading', { name: 'Command history' })).toBeVisible()
    await expect.poll(shellVisibility).toBe(true)
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})
