import type { ReactNode } from 'react'

type Props = {
  title: string
  aside?: ReactNode // small text on the right of the title, e.g. a count
  className?: string
  children: ReactNode
}

// A dashboard panel: dark glass, thin emerald line, bright corner marks.
export default function Panel({ title, aside, className = '', children }: Props) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-head">
        <h2 className="panel-title">{title}</h2>
        {aside && <span className="panel-aside">{aside}</span>}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  )
}
