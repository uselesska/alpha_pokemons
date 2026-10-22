import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // На Windows localhost может указывать на 127.0.0.1, а Vite по умолчанию слушает только ::1.
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
})
