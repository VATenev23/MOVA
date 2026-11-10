import { useEffect, useMemo, useState } from 'react'
import App, { type Viewer } from './App'
import { AuthError, fetchMe, logOut, type User } from './auth'
import LoginScreen from './LoginScreen'

type Auth =
  | { status: 'checking' }
  | { status: 'out'; message?: string }
  | { status: 'in'; user: User }

// /shared/<token>: a read-only link (brief §10.5). The token is the permission, so no login.
function sharedToken(): string | null {
  const match = window.location.pathname.match(/^\/shared\/([A-Za-z0-9_-]+)\/?$/)
  return match ? match[1] : null
}

export default function AuthGate() {
  const token = sharedToken()
  if (token) return <App viewer={{ kind: 'guest', token }} />
  return <LoggedIn />
}

// Everything else needs a login (brief §14). On load it asks the API whether
// the browser still has a live session, so a reload doesn't log you out.
function LoggedIn() {
  const [auth, setAuth] = useState<Auth>({ status: 'checking' })

  useEffect(() => {
    let cancelled = false
    fetchMe()
      .then((user) => !cancelled && setAuth(user ? { status: 'in', user } : { status: 'out' }))
      .catch((error: Error) => !cancelled && setAuth({ status: 'out', message: error.message }))
    return () => {
      cancelled = true
    }
  }, [])

  const user = auth.status === 'in' ? auth.user : null
  // One object per login, so the app doesn't reload its results on every render.
  const viewer = useMemo<Viewer | null>(
    () =>
      user && {
        kind: 'user',
        user,
        onLogOut: () =>
          logOut()
            .then(() => setAuth({ status: 'out' }))
            .catch((error) =>
              setAuth({ status: 'out', message: error instanceof AuthError ? error.message : undefined }),
            ),
      },
    [user],
  )

  if (auth.status === 'checking') {
    return (
      <main className="login">
        <p className="login-checking">Проверявам входа…</p>
      </main>
    )
  }
  if (!viewer) {
    return (
      <LoginScreen
        message={auth.status === 'out' ? auth.message : undefined}
        onLoggedIn={(user) => setAuth({ status: 'in', user })}
      />
    )
  }
  return <App viewer={viewer} />
}
