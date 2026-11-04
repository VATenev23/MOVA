import react from '@vitejs/plugin-react'
import { defineConfig, searchForWorkspaceRoot } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    fs: {
      // The app imports region fixtures straight from data/ (one copy, owned
      // by the simulation side), which sits outside apps/web.
      allow: [searchForWorkspaceRoot(process.cwd()), '../../data/regions'],
    },
  },
})
