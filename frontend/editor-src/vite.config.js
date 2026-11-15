import { defineConfig } from 'vite'
export default defineConfig({
  build: {
    outDir: '../assets/editor', emptyOutDir: true,
    lib: { entry: 'src/editor.js', formats: ['es'], fileName: () => 'workspace-editor.js' },
    minify: true,
  },
})
