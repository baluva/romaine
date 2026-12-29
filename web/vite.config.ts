import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  base: './',
  // la démo publique embarque un enregistrement ; l'application normale n'en a pas besoin
  publicDir: mode === 'demo' ? 'demo' : 'public',
  server: { proxy: { '/api': 'http://127.0.0.1:8010' } },
}))
