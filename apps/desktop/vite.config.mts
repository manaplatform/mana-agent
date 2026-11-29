import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig({
  base: './',
  plugins: [react(), tailwind()],
  build: {
    outDir: 'dist/renderer',
    emptyOutDir: true,
    rollupOptions: { input: {
      workspace: resolve(import.meta.dirname, 'index.html'),
      terminal: resolve(import.meta.dirname, 'terminal.html'),
    } },
  },
})
