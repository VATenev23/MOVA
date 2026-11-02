import MapView from './MapView'
import { MEDEN_RUDNIK } from './region'
import './App.css'

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <h1 className="brand">
          <img src="/favicon.svg" alt="" width="28" height="28" />
          MOVA
        </h1>
        <span className="region">{MEDEN_RUDNIK.name}</span>
      </header>
      <main className="workspace">
        <MapView />
        <aside className="legend">
          <span className="swatch swatch-area" aria-hidden="true" />
          Изследван район ({MEDEN_RUDNIK.studyAreaStatus})
          <p className="note">
            Затваряне: {MEDEN_RUDNIK.closedStreet}. Още няма изчислени резултати.
          </p>
        </aside>
      </main>
    </div>
  )
}
