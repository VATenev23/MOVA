// Login against apps/api (brief §14). The session lives in an HttpOnly
// cookie that this code never sees; the browser sends it by itself. Every
// request that changes something must echo the readable `mova_csrf` cookie
// in the X-CSRF-Token header.

export type User = { id: string; email: string; role: 'planner' | 'admin' }

export const ROLE_LABELS: Record<User['role'], string> = {
  planner: 'планировчик',
  admin: 'администратор',
}

const CSRF_COOKIE = 'mova_csrf'
export const CSRF_HEADER = 'X-CSRF-Token'

// What went wrong, in words for the person in front of the screen.
export class AuthError extends Error {}

const SERVER_DOWN = 'Сървърът не отговаря. Пуснат ли е API-то (docker compose up -d)?'

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  try {
    return await fetch(path, { credentials: 'same-origin', ...init })
  } catch {
    throw new AuthError(SERVER_DOWN)
  }
}

export function csrfToken(): string {
  const cookie = document.cookie.split('; ').find((c) => c.startsWith(`${CSRF_COOKIE}=`))
  return cookie ? decodeURIComponent(cookie.slice(CSRF_COOKIE.length + 1)) : ''
}

/** The logged-in user, or null when there is no live session. */
export async function fetchMe(): Promise<User | null> {
  const response = await request('/api/me')
  if (response.status === 401) return null
  if (!response.ok) throw new AuthError(SERVER_DOWN)
  return ((await response.json()) as { user: User }).user
}

export async function logIn(email: string, password: string): Promise<User> {
  const response = await request('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (response.status === 401) throw new AuthError('Грешен имейл или парола.')
  if (response.status === 422) throw new AuthError('Попълни имейл и парола.')
  if (!response.ok) throw new AuthError(SERVER_DOWN)
  return ((await response.json()) as { user: User }).user
}

export async function logOut(): Promise<void> {
  const response = await request('/api/auth/logout', {
    method: 'POST',
    headers: { [CSRF_HEADER]: csrfToken() },
  })
  // 401: the session had already ended, which is what we wanted anyway.
  if (!response.ok && response.status !== 401) throw new AuthError('Изходът не успя. Опитай пак.')
}
