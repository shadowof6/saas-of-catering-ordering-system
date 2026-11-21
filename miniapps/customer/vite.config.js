import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'

console.log('[diag] UNI_INPUT_DIR =', process.env.UNI_INPUT_DIR)
console.log('[diag] UNI_PLATFORM =', process.env.UNI_PLATFORM)
console.log('[diag] cwd =', process.cwd())

export default defineConfig({
  plugins: [uni()],
})
