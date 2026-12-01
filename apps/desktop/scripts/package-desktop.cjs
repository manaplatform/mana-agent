const { resolve } = require('node:path')
const { existsSync, writeSync } = require('node:fs')
const { chmod, copyFile } = require('node:fs/promises')
const { Arch, Platform, build } = require('electron-builder')

async function main() {
  const app = resolve(__dirname, '..')
  const platform = Platform.current()
  const arch = { x64: Arch.x64, arm64: Arch.arm64 }[process.arch]
  if (arch === undefined) throw new Error('Desktop packaging requires a native x64 or ARM64 Node.js process.')

  for (const name of Object.keys(process.env)) {
    if (/^(?:WIN_)?CSC_|^APPLE_/.test(name.toUpperCase())) delete process.env[name]
  }
  process.env.CSC_IDENTITY_AUTO_DISCOVERY = 'false'

  const runtime = resolve(process.env.MANA_DESKTOP_PACKAGE_RUNTIME || resolve(app, 'runtime-bundle'))
  if (!existsSync(resolve(runtime, 'mana-runtime.json'))) throw new Error('Bundle the private Python runtime before packaging Desktop.')
  const config = { extraResources: [{ from: runtime, to: 'runtime' }] }
  if (process.platform === 'darwin') {
    // Electron Builder 26 uses flat macOS signing properties.
    // The PR dry run signs only with "-" after clearing credential variables.
    process.env.CSC_FOR_PULL_REQUEST = 'true'
    config.mac = { identity: '-', hardenedRuntime: false, notarize: false }
    config.forceCodeSigning = true
  }
  if (process.platform === 'linux') {
    // Electron Builder 26 adds a sandbox bypass to its legacy AppImage
    // desktop entry and to its generated AppRun launcher.
    config.appImage = { executableArgs: [] }
    config.afterPack = async ({ appOutDir }) => {
      const launcher = resolve(appOutDir, 'AppRun')
      await copyFile(resolve(__dirname, 'appimage-launcher.sh'), launcher)
      await chmod(launcher, 0o755)
    }
  }
  if (process.env.MANA_DESKTOP_PACKAGE_OUTPUT) {
    config.directories = { output: resolve(process.env.MANA_DESKTOP_PACKAGE_OUTPUT) }
  }
  await build({ projectDir: app, config, targets: platform.createTarget(null, arch), publish: 'never' })
}

main().catch((error) => {
  writeSync(process.stderr.fd, `${error?.stack || error}\n`)
  process.exit(1)
})
