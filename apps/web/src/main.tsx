import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Manrope (SIL OFL) has Cyrillic; bundled so no font request leaves the app.
import '@fontsource-variable/manrope'
import './index.css'
import AuthGate from './AuthGate.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthGate />
  </StrictMode>,
)
