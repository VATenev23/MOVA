import { useEffect, useState } from 'react'

const DATE = new Intl.DateTimeFormat('bg-BG', { day: '2-digit', month: '2-digit', year: 'numeric' })
const TIME = new Intl.DateTimeFormat('bg-BG', { hour: '2-digit', minute: '2-digit', second: '2-digit' })

// The viewer's local date and time in the top bar. Not model time.
export default function Clock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <span className="clock" aria-label="Текущо време">
      <span className="clock-date">{DATE.format(now)}</span>
      <span className="clock-time">{TIME.format(now)}</span>
    </span>
  )
}
