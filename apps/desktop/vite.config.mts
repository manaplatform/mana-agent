import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig({
  base: './',
  plugins: [react(), tailwind()],
  resolve: {
    alias: {
      // Monaco imports a vendored copy, so an npm override alone does not update the renderer.
      './dompurify/dompurify.js': fileURLToPath(import.meta.resolve('dompurify')),
    },
  },
  build: {
    outDir: 'dist/renderer',
    emptyOutDir: true,
    rollupOptions: { input: {
      workspace: resolve(import.meta.dirname, 'index.html'),
      terminal: resolve(import.meta.dirname, 'terminal.html'),
    } },
  },
})
