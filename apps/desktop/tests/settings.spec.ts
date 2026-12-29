import { test, expect, _electron as electron } from '@playwright/test'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { DesktopAPI } from '../src/contracts'
import { desktopEnvironment } from './release-environment'

const sharedSettings = { timeout: 20_000 }

test('Desktop settings retain drafts, guard history, and keep project state', async () => {
  test.setTimeout(90_000)
  const scratch = await mkdtemp(join(tmpdir(), 'mana-settings-'))
  const folder = join(scratch, 'Settings project')
  const attachment = join(scratch, 'draft.txt')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  let application
  try {
    await mkdir(folder)
    await writeFile(attachment, 'Draft attachment')
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`],
      env: desktopEnvironment({ MANA_HOME: join(scratch, 'mana-home') }),
    })
    const page = await application.firstWindow()
    const settings = page.getByRole('button', { name: 'Settings', exact: true })
    const link = (name: string) => page.getByRole('link', { name, exact: true })
    const heading = (name: string) => page.getByRole('heading', { name, exact: true, level: 1 })
    const activity = page.getByRole('combobox', { name: 'Activity detail', exact: true })
    const discard = page.getByRole('dialog', { name: 'Discard changes?' })
    await settings.click()
    await expect(heading('General')).toBeFocused()
    await expect(page).toHaveURL(/#\/settings\/general$/)
    await expect(page.locator('.settings-brand img')).toHaveAttribute('src', /^\.\/mana-icon-(light|dark)\.png$/)
    await expect(page.locator('.settings-brand img')).not.toHaveJSProperty('naturalWidth', 0)

    await page.keyboard.press('Control+k')
    const search = page.getByRole('searchbox', { name: 'Search settings' })
    await expect(search).toBeFocused()
    await search.fill('unmatched query')
    await expect(page.getByRole('navigation', { name: 'Settings sections' }).getByText('No matching settings.')).toBeVisible()
    await search.fill('permissions')
    await link('Tools & Permissions').click()
    await expect(link('Tools & Permissions')).toHaveAttribute('aria-current', 'page')
    await expect(page.getByRole('heading', { name: 'Computer Control' })).toHaveCount(0)
    await page.evaluate(() => history.back())
    await expect(heading('General')).toBeVisible()
    await page.evaluate(() => history.forward())
    await expect(heading('Tools & Permissions')).toBeVisible()
    await page.reload()
    await expect(heading('Tools & Permissions')).toBeVisible()
    // The route renders before the Python sidecar returns the shared preferences.
    await expect(page.getByRole('combobox', { name: 'Shared approval policy' })).toBeVisible(sharedSettings)
    await page.getByRole('button', { name: 'Back to Welcome' }).click()
    await expect(page.locator('.welcome')).toBeVisible()

    await settings.click()
    await expect(heading('General')).toBeFocused()
    await expect(activity).toBeVisible(sharedSettings)
    const original = await activity.inputValue()
    const changed = original === 'verbose' ? 'normal' : 'verbose'
    await activity.selectOption(changed)
    await page.evaluate(() => history.back())
    await expect(discard).toBeVisible()
    await discard.getByRole('button', { name: 'Keep editing' }).click()
    await expect(page).toHaveURL(/#\/settings\/general$/)
    await expect(activity).toHaveValue(changed)

    await link('Memory & Context').click()
    const timeout = page.getByLabel('Memory request timeout in seconds', { exact: true })
    await timeout.fill('301')
    await link('General').click()
    await expect(activity).toHaveValue(changed)
    const save = page.getByRole('button', { name: 'Save changes', exact: true })
    await expect(save).toBeDisabled()
    await expect(page.getByText(/Enter a timeout from 1 to 300/)).toBeVisible()
    await page.getByRole('button', { name: 'Cancel', exact: true }).click()
    await expect(activity).toHaveValue(original)
    await activity.selectOption(changed)

    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 0, checkboxChecked: false })
    })
    await save.click()
    await expect(page.getByText('Save canceled. Your changes are still here.')).toBeVisible()
    await expect(activity).toHaveValue(changed)
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => { throw new Error('Fixture confirmation error') }
    })
    await save.click()
    await expect(page.getByText('Fixture confirmation error', { exact: true })).toBeVisible()
    await expect(activity).toHaveValue(changed)
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    })
    await save.click()
    await expect(page.getByText('Shared settings saved.')).toBeVisible()
    await expect.poll(() => page.evaluate(async () => {
      return (await (window as unknown as { mana: DesktopAPI }).mana.preferences()).activity
    })).toBe(changed)

    await link('About').click()
    const desktopVersion = await application.evaluate(({ app }) => app.getVersion())
    await expect(page.getByText(desktopVersion, { exact: true })).toBeVisible()
    await link('General').click()
    await activity.selectOption(original)
    await page.getByRole('button', { name: 'Back to Welcome' }).click()
    await expect(discard).toBeVisible()
    await discard.getByRole('button', { name: 'Discard changes' }).click()
    await expect(settings).toBeFocused()
    await settings.click()
    await expect(activity).toHaveValue(changed, sharedSettings)
    await activity.selectOption(original)
    await page.evaluate(() => history.back())
    await discard.getByRole('button', { name: 'Discard changes' }).click()
    await expect(page.locator('.welcome')).toBeVisible()
    await page.evaluate(() => history.forward())
    await expect(activity).toHaveValue(changed, sharedSettings)
    await page.getByRole('button', { name: 'Back to Welcome' }).click()
    await application.evaluate(({ dialog }, directory) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [directory] })
    }, folder)
    await page.locator('.welcome').getByRole('button', { name: 'Open project' }).click()

    await page.getByRole('textbox', { name: 'Message', exact: true }).fill('Keep this draft')
    await application.evaluate(({ dialog }, path) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [path] })
    }, attachment)
    await page.getByRole('button', { name: 'Add attachment' }).click()
    const retainedFile = page.getByRole('button', { name: 'draft.txt', exact: true })
    await expect(retainedFile).toBeVisible()
    await settings.click()
    await link('Tools & Permissions').click()
    await expect(page.getByRole('heading', { name: 'Computer Control' })).toBeVisible()
    const retention = page.getByLabel('Audit retention in days', { exact: true })
    await expect(retention).toBeVisible()
    const before = await retention.inputValue()
    const newRetention = before === '17' ? '18' : '17'
    await retention.fill(newRetention)
    await page.getByRole('button', { name: 'Refresh pending requests' }).click()
    await expect(page.getByRole('button', { name: 'Refresh pending requests' })).toBeEnabled()
    await expect(retention).toHaveValue(newRetention)
    await link('General').click()
    await link('Tools & Permissions').click()
    await expect(retention).toHaveValue(newRetention)
    await page.getByRole('button', { name: 'Back to workspace' }).click()
    await discard.getByRole('button', { name: 'Discard changes' }).click()
    await expect(page.getByRole('textbox', { name: 'Message', exact: true })).toHaveValue('Keep this draft')
    await expect(retainedFile).toBeVisible()
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})

test('Desktop edits and restores API URLs for each provider', async () => {
  test.setTimeout(90_000)
  const scratch = await mkdtemp(join(tmpdir(), 'mana-provider-url-'))
  const home = join(scratch, 'mana-home')
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  let application
  try {
    await mkdir(home)
    await writeFile(join(home, 'config.toml'), 'OPENAI_BASE_URL = "https://proxy.example.test/v1"\n')
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`],
      env: desktopEnvironment({ MANA_HOME: home }),
    })
    await application.evaluate(({ dialog }) => {
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false })
    })
    const page = await application.firstWindow()
    await page.getByRole('button', { name: 'Settings', exact: true }).click()
    await page.getByRole('link', { name: 'Models & Providers', exact: true }).click()
    const provider = page.getByLabel('Inference provider', { exact: true })
    const url = page.getByLabel('API base URL', { exact: true })
    const save = page.getByRole('button', { name: 'Save API URL', exact: true })

    await expect(url).toHaveValue('https://proxy.example.test/v1', sharedSettings)
    await provider.selectOption('custom')
    await expect(url).toHaveValue('')
    await url.fill('https://custom.example.test/compatible-mode/v1')
    await save.click()
    await expect(page.getByText('API base URL saved.', { exact: true })).toBeVisible()

    await provider.selectOption('openrouter')
    await expect(url).toHaveValue('https://openrouter.ai/api/v1')
    await provider.selectOption('openai')
    await expect(url).toHaveValue('https://proxy.example.test/v1')
    await page.getByRole('button', { name: 'Use default URL', exact: true }).click()
    await expect(url).toHaveValue('https://api.openai.com/v1')
    await save.click()
    await expect(page.getByText('API base URL saved.', { exact: true })).toBeVisible()

    await page.reload()
    await expect(url).toHaveValue('https://api.openai.com/v1', sharedSettings)
    await provider.selectOption('custom')
    await expect(url).toHaveValue('https://custom.example.test/compatible-mode/v1')
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})

test('Desktop settings fit wide, compact, and mobile viewports in light and dark', async () => {
  test.setTimeout(90_000)
  const scratch = await mkdtemp(join(tmpdir(), 'mana-settings-responsive-'))
  const packaged = process.env.MANA_DESKTOP_E2E_EXECUTABLE
  let application
  try {
    application = await electron.launch({
      executablePath: packaged,
      chromiumSandbox: Boolean(process.env.MANA_DESKTOP_E2E_PATH),
      args: [...(packaged ? [] : ['.']), `--user-data-dir=${join(scratch, 'electron')}`],
      env: desktopEnvironment({ MANA_HOME: join(scratch, 'mana-home') }),
    })
    const page = await application.firstWindow()
    await page.getByRole('button', { name: 'Settings', exact: true }).click()
    const appearance = page.getByRole('link', { name: 'Appearance', exact: true })
    await appearance.click()
    const contrast = (foreground: string, background: string) => {
      const luminance = (color: string) => {
        const rgb = color.match(/[\d.]+/g)!.map((channel) => Number(channel) / 255)
        const [red, green, blue] = rgb.map((channel) => channel <= 0.04045
          ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
      }
      const values = [luminance(foreground), luminance(background)].sort((a, b) => b - a)
      return (values[0] + 0.05) / (values[1] + 0.05)
    }
    const theme = page.getByLabel('Theme', { exact: true })
    const provider = page.getByRole('combobox', { name: 'Inference provider', exact: true })
    for (const scheme of ['light', 'dark'] as const) {
      await theme.selectOption(scheme)
      for (const width of [1280, 800, 390]) {
        await page.setViewportSize({ width, height: 700 })
        const narrow = width === 390
        if (narrow) {
          await expect(appearance).toBeHidden()
          await page.keyboard.press('Control+k')
          const drawer = page.getByRole('dialog', { name: 'Settings sections' })
          await expect(drawer.getByRole('searchbox')).toBeFocused()
          await drawer.getByRole('link', { name: 'Models & Providers' }).click()
          await expect(drawer).toBeHidden()
        } else {
          await page.getByRole('link', { name: 'Models & Providers', exact: true }).click()
        }
        await expect(page.getByRole('heading', { name: 'Models & Providers', level: 1 })).toBeFocused()
        // The route title gets focus before the Python sidecar returns the settings fields.
        await expect(provider).toBeVisible(sharedSettings)
        await expect(page.getByRole('heading', { name: 'Model assignments' })).toBeVisible()
        const colors = await page.locator('.settings-screen').evaluate((screen, mobile) => {
          const control = screen.querySelector('#settings-inference-provider')!
          const title = screen.querySelector('.settings-header h1')!
          const description = screen.querySelector('.settings-header p:last-child')!
          const nav = screen.querySelector(mobile ? '.settings-mobile-bar button:last-child' : 'aside a[aria-current="page"]')!
          const background = getComputedStyle(screen).backgroundColor
          const input = getComputedStyle(control)
          const active = getComputedStyle(nav)
          return {
            fits: screen.scrollWidth === screen.clientWidth &&
              screen.querySelector('.settings-scroll')!.scrollWidth === screen.querySelector('.settings-scroll')!.clientWidth,
            title: [getComputedStyle(title).color, background],
            description: [getComputedStyle(description).color, background],
            input: [input.color, input.backgroundColor],
            border: [input.borderTopColor, background],
            active: [active.color, active.backgroundColor],
          }
        }, narrow)
        expect(colors.fits).toBe(true)
        for (const pair of [colors.title, colors.description, colors.input, colors.active]) {
          expect(contrast(pair[0], pair[1])).toBeGreaterThanOrEqual(4.5)
        }
        expect(contrast(colors.border[0], colors.border[1])).toBeGreaterThanOrEqual(3)
        if (narrow) await page.getByRole('button', { name: 'Models & Providers', exact: true }).click()
        await appearance.click()
      }
      await page.setViewportSize({ width: 1280, height: 700 })
    }
  } finally {
    await application?.close()
    await rm(scratch, { recursive: true, force: true })
  }
})
