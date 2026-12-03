const { execFileSync, spawn, spawnSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const { constants, cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, statSync } = require('node:fs')
const { release } = require('node:os')
const { basename, dirname, join, resolve } = require('node:path')
const { build } = require('../package.json')

function writeFallbackIcon(source, destination, temporary) {
  const iconset = join(temporary, 'ManaAgent.iconset')
  mkdirSync(iconset)
  for (const size of [16, 32, 128, 256, 512]) {
    for (const scale of [1, 2]) {
      const pixels = String(size * scale)
      const filename = `icon_${size}x${size}${scale === 2 ? '@2x' : ''}.png`
      execFileSync('/usr/bin/sips', ['-z', pixels, pixels, source, '--out', join(iconset, filename)])
    }
  }
  execFileSync('/usr/bin/iconutil', ['-c', 'icns', '-o', destination, iconset])
}

function desktopExecutable() {
  const electron = require('electron')
  if (process.platform !== 'darwin') return electron

  const source = resolve(dirname(electron), '../..')
  if (!source.endsWith('.app')) return electron

  const { CFBundleDisplayName } = build.mac.extendInfo
  const metadata = {
    CFBundleDisplayName,
    CFBundleIdentifier: `${build.appId}.development`,
    CFBundleIconFile: 'mana-agent.icns',
  }
  const icon = resolve(__dirname, '../public/mana-icon-light.png')
  const iconDocument = resolve(__dirname, '..', build.mac.icon)
  const iconName = basename(iconDocument, '.icon')
  // Darwin 25 is macOS 26, the first release that renders the Icon Composer catalog.
  const actool = Number.parseInt(release(), 10) >= 25
    ? spawnSync('/usr/bin/xcrun', ['actool', '--version'], { encoding: 'utf8' })
    : undefined
  const compilerMajor = Number(actool?.stdout?.match(/<key>short-bundle-version<\/key>\s*<string>(\d+)/)?.[1])
  const useNativeIcon = actool?.status === 0 && compilerMajor >= 26
  const { ino, mtimeMs } = statSync(electron)
  const hash = createHash('sha256').update(JSON.stringify([electron, ino, mtimeMs, metadata]))
  if (useNativeIcon) {
    hash.update(actool.stdout)
    const layers = readdirSync(iconDocument, { recursive: true, withFileTypes: true })
      .filter((entry) => entry.isFile()).map((entry) => join(entry.parentPath, entry.name)).sort()
    for (const file of layers) hash.update(file).update(readFileSync(file))
  } else {
    hash.update(readFileSync(icon))
  }
  const fingerprint = hash.digest('hex').slice(0, 16)
  const cache = resolve(__dirname, '../node_modules/.cache/mana-agent', fingerprint)
  const bundle = join(cache, `${CFBundleDisplayName}.app`)
  // Electron uses the binary name to distinguish a checkout from an installed app.
  const executable = join(bundle, 'Contents', 'MacOS', basename(electron))
  if (existsSync(executable)) return executable

  mkdirSync(cache, { recursive: true })
  const temporary = mkdtempSync(join(cache, 'staging-'))
  const stagedBundle = join(temporary, basename(bundle))
  try {
    cpSync(source, stagedBundle, { recursive: true, verbatimSymlinks: true, mode: constants.COPYFILE_FICLONE })
    const plist = join(stagedBundle, 'Contents', 'Info.plist')
    for (const [key, value] of Object.entries(metadata)) {
      execFileSync('/usr/bin/plutil', ['-replace', key, '-string', value, plist])
    }
    const resources = join(stagedBundle, 'Contents', 'Resources')
    const bundledIcon = join(resources, metadata.CFBundleIconFile)
    if (useNativeIcon) {
      execFileSync('/usr/bin/xcrun', ['actool', iconDocument, '--compile', resources,
        '--output-partial-info-plist', join(temporary, 'icon-info.plist'), '--app-icon', iconName,
        '--platform', 'macosx', '--target-device', 'mac', '--minimum-deployment-target', '26.0'])
      renameSync(join(resources, `${iconName}.icns`), bundledIcon)
      execFileSync('/usr/bin/plutil', ['-insert', 'CFBundleIconName', '-string', iconName, plist])
    } else {
      writeFallbackIcon(icon, bundledIcon, temporary)
    }
    execFileSync('/usr/bin/codesign', ['--force', '--sign', '-', stagedBundle])
    try {
      renameSync(stagedBundle, bundle)
    } catch (error) {
      // Another launcher may have finished preparing the same bundle.
      if (!existsSync(executable)) throw error
    }
  } finally {
    rmSync(temporary, { recursive: true, force: true })
  }
  return executable
}

if (require.main === module) {
  const desktop = spawn(desktopExecutable(), ['.', ...process.argv.slice(2)], { stdio: 'inherit' })
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGUSR2']) {
    process.on(signal, () => desktop.kill(signal))
  }
  desktop.once('error', (error) => {
    console.error(error.message)
    process.exitCode = 1
  })
  desktop.once('exit', (code) => { process.exitCode = code ?? 1 })
}

module.exports = { desktopExecutable }
