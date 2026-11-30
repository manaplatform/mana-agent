export function desktopEnvironment(overrides: NodeJS.ProcessEnv): Record<string, string> {
  const env = { ...process.env, ...overrides }
  const path = process.env.MANA_DESKTOP_E2E_PATH
  if (path) {
    for (const name of Object.keys(env)) {
      if (/^python|^path$|^virtual_env$|^mana_desktop_python$|^node_options$/i.test(name)) delete env[name]
    }
    env.PATH = path
  }
  return env as Record<string, string>
}
