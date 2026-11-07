import { useEffect, useState } from 'react'
import App from './App'
import { AuthError, fetchMe, logOut, type User } from './auth'
import LoginScreen from './LoginScreen'

type Auth =
  | { status: 'checking' }
  | { status: 'out'; message?: string }
  | { status: 'in'; user: User }

// The whole site needs a login (brief §14). On load it asks the API whether
// the browser still has a live session, so a reload doesn't log you out.
export default function AuthGate() {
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

  async function handleLogOut() {
    try {
      await logOut()
      setAuth({ status: 'out' })
    } catch (error) {
      setAuth({ status: 'out', message: error instanceof AuthError ? error.message : undefined })
    }
  }

  if (auth.status === 'checking') {
    return (
      <main className="login">
        <p className="login-checking">Проверявам входа…</p>
      </main>
    )
  }
  if (auth.status === 'out') {
    return <LoginScreen message={auth.message} onLoggedIn={(user) => setAuth({ status: 'in', user })} />
  }
  return <App user={auth.user} onLogOut={handleLogOut} />
}
