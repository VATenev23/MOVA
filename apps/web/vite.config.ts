import react from '@vitejs/plugin-react'
import { defineConfig, searchForWorkspaceRoot } from 'vite'

// The API (apps/api) runs on its own port. Passing /api through the dev
// server keeps the site and the API on one origin, so the login cookies
// (HttpOnly, SameSite=Lax) just work and no CORS is needed. 127.0.0.1, not
// localhost: on Windows localhost tries IPv6 first and each request hangs.
const API_URL = process.env.MOVA_API_URL ?? 'http://127.0.0.1:8000'
const proxy = { '/api': API_URL }

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy,
    fs: {
      // The app imports region fixtures straight from data/ (one copy, owned
      // by the simulation side), which sits outside apps/web.
      allow: [searchForWorkspaceRoot(process.cwd()), '../../data/regions'],
    },
  },
  preview: { proxy },
})
