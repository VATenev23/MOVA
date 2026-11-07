import { useState, type FormEvent } from 'react'
import { AuthError, logIn, type User } from './auth'
import './LoginScreen.css'

type Props = {
  onLoggedIn: (user: User) => void
  message?: string // e.g. "the server is down" from the first session check
}

// The first screen: no public sign-up (brief §14), accounts come from the team.
export default function LoginScreen({ onLoggedIn, message }: Props) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(message ?? '')

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      onLoggedIn(await logIn(email, password))
    } catch (failure) {
      setError(failure instanceof AuthError ? failure.message : 'Нещо се обърка. Опитай пак.')
      setPassword('')
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <div className="login-rings" aria-hidden="true" />
      <form className="login-card" onSubmit={submit} aria-labelledby="login-title">
        <div className="login-brand">
          <img src="/logo.png" alt="" width="56" height="56" />
          <span className="brand">MOVA</span>
        </div>
        <h1 id="login-title" className="login-title">Вход</h1>
        <p className="login-lead">Пробвай промяна в движението, преди да се случи на улицата.</p>

        <label className="field">
          <span>Имейл</span>
          <input
            type="email"
            name="email"
            autoComplete="username"
            required
            autoFocus
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="field">
          <span>Парола</span>
          <input
            type="password"
            name="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>

        <p className="login-error" role="alert">{error}</p>

        <button className="login-button" type="submit" disabled={busy}>
          {busy ? 'Влизам…' : 'Влез'}
        </button>
        <p className="login-note">Няма свободна регистрация. Акаунт дава екипът на MOVA.</p>
      </form>
    </main>
  )
}
