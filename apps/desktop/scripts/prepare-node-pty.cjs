const { chmodSync, existsSync, statSync } = require('node:fs')
const { dirname, join } = require('node:path')

if (process.platform === 'darwin') {
  const prebuilds = join(dirname(require.resolve('node-pty/package.json')), 'prebuilds')
  for (const arch of ['arm64', 'x64']) {
    const helper = join(prebuilds, `darwin-${arch}`, 'spawn-helper')
    if (existsSync(helper)) {
      // node-pty 1.1.0 ships these helpers without execute permission.
      chmodSync(helper, statSync(helper).mode | 0o111)
    }
  }
}
