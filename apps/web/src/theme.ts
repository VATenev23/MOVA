export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'mova-theme'

// The theme is a per-browser preference; storage can be unavailable (private
// windows, blocked site data), so every access is guarded.
export function loadTheme(): Theme {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function saveTheme(theme: Theme) {
  try {
    localStorage.setItem(STORAGE_KEY, theme)
  } catch {
    // Not saved; the app still works with the default next time.
  }
}
