// MOVA pitch: navigation (#slide.step), counters and the animated scenes.
'use strict'

const deck = document.getElementById('deck')
const slides = [...deck.querySelectorAll('.slide')]
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
let cur = -1
let step = 0

// ---------- helpers ----------
const fmt = (v, dec) => v.toFixed(dec).replace('.', ',')
const rand = (a, b) => a + Math.random() * (b - a)
const SVG = 'http://www.w3.org/2000/svg'

function fit() {
  const s = Math.min(innerWidth / 1600, innerHeight / 900)
  deck.style.setProperty('--scale', s)
}
addEventListener('resize', fit)
fit()

// ---------- traffic: dots that drive along SVG paths ----------
class Traffic {
  constructor(svg) {
    this.svg = svg
    this.layer = svg.querySelector('.cars')
    this.routes = {}
    this.cars = []
  }
  route(id, d, opts = {}) {
    const p = document.createElementNS(SVG, 'path')
    p.setAttribute('d', d)
    p.setAttribute('fill', 'none')
    p.setAttribute('stroke', 'none')
    this.svg.insertBefore(p, this.layer)
    this.routes[id] = { path: p, len: p.getTotalLength(), acc: Math.random(), rate: 0, speed: 120, cls: '', r: 6, ...opts }
    return this
  }
  set(id, opts) { Object.assign(this.routes[id], opts) }
  clear() { this.cars.forEach((c) => c.el.remove()); this.cars = [] }
  fade(id) {
    this.cars.filter((c) => c.route === this.routes[id]).forEach((c) => {
      c.el.style.transition = 'opacity .5s'
      c.el.style.opacity = 0
      c.dead = true
      setTimeout(() => c.el.remove(), 500)
    })
    this.cars = this.cars.filter((c) => !c.dead)
  }
  warm(seconds) { for (let t = 0; t < seconds; t += 0.05) this.tick(0.05) }
  tick(dt) {
    for (const r of Object.values(this.routes)) {
      if (!r.rate) continue
      r.acc += dt * r.rate
      while (r.acc >= 1) {
        r.acc -= rand(0.6, 1.2)
        const el = document.createElementNS(SVG, 'circle')
        el.setAttribute('r', r.r)
        if (r.cls) el.setAttribute('class', typeof r.cls === 'function' ? r.cls() : r.cls)
        this.layer.appendChild(el)
        this.cars.push({ el, route: r, d: 0, v: r.speed * rand(0.85, 1.15) })
      }
    }
    this.cars = this.cars.filter((c) => {
      c.d += c.v * dt
      if (c.d > c.route.len) { c.el.remove(); return false }
      const p = c.route.path.getPointAtLength(c.d)
      c.el.setAttribute('cx', p.x)
      c.el.setAttribute('cy', p.y)
      return true
    })
  }
}

// ---------- 3D buildings: CSS boxes standing on a map ----------
// A small seeded random, so the skyline looks the same on every run.
function seeded(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

// Split one block (x, y, w, d in map units) into 1..max lots of about `unit` along its long side.
function lots(b, rnd, gap, max = 3, unit = 70) {
  const long = b.w >= b.d ? 'w' : 'd'
  const n = Math.max(1, Math.min(max, Math.floor(b[long] / unit)))
  const out = []
  const size = (b[long] - gap * (n - 1)) / n
  for (let i = 0; i < n; i++) {
    const o = i * (size + gap)
    // a little jitter so the lots are not all the same box
    const shrink = rnd() * 0.18
    out.push(long === 'w'
      ? { x: b.x + o, y: b.y + b.d * shrink / 2, w: size, d: b.d * (1 - shrink) }
      : { x: b.x + b.w * shrink / 2, y: b.y + o, w: b.w * (1 - shrink), d: size })
  }
  return out
}

// Put buildings into a .blds layer. k = px per map unit, (ox, oy) = offset in px.
function addBuildings(layer, list, k, ox, oy) {
  const frag = document.createDocumentFragment()
  for (const b of list) {
    const el = document.createElement('div')
    el.className = 'bld' + (b.cls ? ` ${b.cls}` : '')
    el.style.cssText = `left:${(ox + b.x * k).toFixed(1)}px;top:${(oy + b.y * k).toFixed(1)}px;` +
      `width:${(b.w * k).toFixed(1)}px;height:${(b.d * k).toFixed(1)}px;--h:${(b.h * k).toFixed(1)}px`
    el.innerHTML = '<i class="n"></i><i class="s"></i><i class="w"></i><i class="e"></i><b></b>'
    frag.appendChild(el)
  }
  layer.appendChild(frag)
}

const windowClass = (rnd) => { const r = rnd(); return r < 0.2 ? 'cool' : r < 0.45 ? 'dim' : '' }

// ---------- scenes ----------
const timers = new Set()
const later = (fn, ms) => { const id = setTimeout(() => { timers.delete(id); fn() }, ms); timers.add(id); return id }
const clearTimers = () => { timers.forEach(clearTimeout); timers.clear() }

const scenes = {
  // Title and last slide: a grid of streets with cars.
  city: {
    init(s) {
      const g = s.querySelector('.streets')
      const ys = [110, 290, 470, 640, 810]
      const xs = [140, 420, 700, 980, 1260, 1500]
      const lines = []
      ys.forEach((y, i) => lines.push({ d: `M-20 ${y} H1620`, major: i === 2 }))
      xs.forEach((x, i) => lines.push({ d: `M${x} -20 V920`, major: i === 2 }))
      for (const l of lines) {
        const p = document.createElementNS(SVG, 'path')
        p.setAttribute('d', l.d)
        if (l.major) p.setAttribute('class', 'major')
        g.appendChild(p)
      }
      // Buildings in the blocks between the streets. The SVG uses "slice" in a
      // .dive box of 2240 x 1440 px (inset -20% / -30% of the 1600 x 900 slide).
      const W = 1600 * 1.4, H = 900 * 1.6, k = Math.max(W / 1600, H / 900)
      const rnd = seeded(7)
      const X = [-160, ...xs, 1760], Y = [-80, ...ys, 980]
      const half = (i, major) => (i === major ? 11 : 7) + 16
      const list = []
      for (let r = 0; r < Y.length - 1; r++) {
        for (let c = 0; c < X.length - 1; c++) {
          if (rnd() < 0.12) continue // a park or a car park
          const x0 = X[c] + (c > 0 ? half(c - 1, 2) : 0), x1 = X[c + 1] - (c < xs.length ? half(c, 2) : 0)
          const y0 = Y[r] + (r > 0 ? half(r - 1, 2) : 0), y1 = Y[r + 1] - (r < ys.length ? half(r, 2) : 0)
          if (x1 - x0 < 30 || y1 - y0 < 30) continue
          const centre = Math.hypot((x0 + x1) / 2 - 800, (y0 + y1) / 2 - 450) < 420
          for (const l of lots({ x: x0, y: y0, w: x1 - x0, d: y1 - y0 }, rnd, 14, 2)) {
            list.push({ ...l, h: (centre ? 34 : 16) + rnd() * (centre ? 56 : 30), cls: windowClass(rnd) })
          }
        }
      }
      addBuildings(s.querySelector('.blds'), list, k, (W - 1600 * k) / 2, (H - 900 * k) / 2)

      const t = new Traffic(s.querySelector('.city'))
      const cls = () => (Math.random() < 0.3 ? 'car cool' : 'car')
      ys.forEach((y, i) => {
        t.route(`h${i}`, `M-20 ${y - 4} H1620`, { rate: i === 2 ? 1.3 : 0.5, speed: rand(150, 220), cls })
        t.route(`h${i}r`, `M1620 ${y + 4} H-20`, { rate: i === 2 ? 1.1 : 0.4, speed: rand(150, 220), cls })
      })
      xs.forEach((x, i) => {
        t.route(`v${i}`, `M${x + 4} -20 V920`, { rate: i === 2 ? 0.9 : 0.35, speed: rand(130, 190), cls })
        t.route(`v${i}r`, `M${x - 4} 920 V-20`, { rate: 0.3, speed: rand(130, 190), cls })
      })
      t.route('turn1', 'M-20 286 H700 V-20', { rate: 0.4, speed: 180, cls })
      t.route('turn2', 'M1620 474 H980 V920', { rate: 0.4, speed: 180, cls })
      s._t = t
    },
    enter(s) { s._t.clear(); s._t.warm(6) },
    tick(s, dt) { s._t.tick(dt) },
  },

  // A street closes; traffic moves to the bypasses.
  problem: {
    init(s) {
      // Buildings on the blocks of the street map; the map is tilted in CSS.
      const map = s.querySelector('.street-map')
      const rnd = seeded(3)
      const label = { y0: 330, y1: 372 } // keep „ул. Петрова нива“ readable
      const list = []
      for (const r of map.querySelectorAll('.blocks rect')) {
        let b = { x: +r.getAttribute('x') + 8, y: +r.getAttribute('y') + 8, w: +r.getAttribute('width') - 16, d: +r.getAttribute('height') - 16 }
        if (b.y < label.y1 && b.y + b.d > label.y0 && b.x < 500 && b.x + b.w > 300) b = { ...b, y: label.y1, d: b.y + b.d - label.y1 }
        for (const l of lots(b, rnd, 10)) list.push({ ...l, h: 12 + rnd() * 26, cls: windowClass(rnd) })
      }
      addBuildings(s.querySelector('.blds'), list, 760 / 800, 0, 0)
      const t = new Traffic(map)
      t.route('main', 'M20 300 H780', { speed: 170, r: 7 })
      t.route('north', 'M20 300 H220 V140 H580 V300 H780', { speed: 170, r: 7 })
      t.route('south', 'M20 300 H220 V460 H580 V300 H780', { speed: 170, r: 7 })
      s._t = t
    },
    enter(s) { s._t.clear(); this.step(s, step); s._t.warm(5) },
    step(s, k) {
      const t = s._t
      if (k >= 1) {
        if (t.routes.main.rate) t.fade('main')
        t.set('main', { rate: 0 })
        t.set('north', { rate: 2.4, cls: 'detour' })
        t.set('south', { rate: 2.0, cls: 'detour' })
      } else {
        t.set('main', { rate: 2.6, cls: '' })
        t.set('north', { rate: 0.35, cls: '' })
        t.set('south', { rate: 0.35, cls: '' })
      }
    },
    tick(s, dt) { s._t.tick(dt) },
  },

  // Three small maps: A open, B closed, C closed with a measure.
  abc: {
    init(s) {
      // The same small town in A, B and C (same seed): only the street changes.
      const blocks = [
        { x: 84, y: 32, w: 132, d: 42 }, // inside the loop
        { x: 8, y: 10, w: 50, d: 64 }, { x: 242, y: 10, w: 50, d: 64 }, // left and right of it
        { x: 10, y: 108, w: 280, d: 34 }, // below the main road
      ]
      s._ts = [...s.querySelectorAll('.mini')].map((svg) => {
        const kind = svg.dataset.mini
        const rnd = seeded(5)
        const list = []
        for (const b of blocks) {
          for (const l of lots(b, rnd, 8, 4, 45)) {
            const h = 8 + rnd() * 16, cls = windowClass(rnd)
            const light = kind === 'C' && l.x < 84 && l.x + l.w > 56 && l.y > 100 // C's traffic light stays visible
            if (!light) list.push({ ...l, h, cls })
          }
        }
        addBuildings(svg.parentElement.querySelector('.blds'), list, (svg.parentElement.clientWidth || 400) / 300, 0, 0)
        const t = new Traffic(svg)
        if (kind === 'A') t.route('r', 'M10 90 H290', { rate: 1.8, speed: 110, r: 5 })
        if (kind === 'B') t.route('r', 'M10 90 H70 V20 H230 V90 H290', { rate: 1.8, speed: 80, r: 5, cls: 'detour' })
        if (kind === 'C') t.route('r', 'M10 90 H70 V20 H230 V90 H290', { rate: 1.8, speed: 100, r: 5, cls: 'detour' })
        return t
      })
    },
    enter(s) { s._ts.forEach((t) => { t.clear(); t.warm(4) }) },
    tick(s, dt) { s._ts.forEach((t) => t.tick(dt)) },
  },

  // Find variants: 33 cells run, 6 rows drop out, 3 bars compare with B.
  search: {
    rows: [
      { name: 'A · преди', base: true },
      { name: 'B · само затварянето', base: true },
      { name: 'C2 · предимство', bar: 6.0 },
      { name: 'C1a · светофар', bar: 10.9 },
      { name: 'C4 · без ляв завой', bar: 19.5 },
      ...[4, 5, 6, 7, 8, 9].map((n) => ({ name: `кандидат ${n}`, tele: true })),
    ],
    init(s) {
      const grid = s.querySelector('#search-grid')
      s._cells = []
      for (const r of this.rows) {
        const row = document.createElement('div')
        row.className = 'grid-row' + (r.tele ? ' tele' : '')
        row.innerHTML = `<span class="name">${r.name}</span>`
        for (let i = 0; i < 3; i++) {
          const c = document.createElement('span')
          c.className = 'cell' + (r.base ? ' base' : '')
          row.appendChild(c)
          s._cells.push(c)
        }
        const last = document.createElement('span')
        if (r.bar) last.innerHTML = `<i class="bar" style="--w:${Math.round((r.bar / 19.5) * 230)}px"><b>+${fmt(r.bar, 1)} сек</b></i>`
        row.appendChild(last)
        grid.appendChild(row)
      }
    },
    enter(s) {
      s._cells.forEach((c) => c.classList.remove('run', 'done'))
      const order = [...s._cells].sort(() => Math.random() - 0.5)
      order.forEach((c, i) => {
        later(() => c.classList.add('run'), 500 + i * 95)
        later(() => { c.classList.remove('run'); c.classList.add('done') }, 500 + i * 95 + 380)
      })
    },
  },

  // Queue, workers, a worker that stops, a job that comes back exactly once.
  workers: {
    N: 12,
    init(s) {
      const wk = s.querySelector('#wk')
      const box = wk.querySelector('.wk-workers')
      s._workers = [0, 1, 2].map((i) => {
        const el = document.createElement('div')
        el.className = 'wk-worker'
        el.style.top = `${i * 155}px`
        el.innerHTML = `<b>работник ${i + 1}</b><span class="st">чака</span><div class="pb"><i></i></div><span class="wk-timer"></span>`
        box.appendChild(el)
        return { el, i, job: null, dead: false }
      })
      const jobs = wk.querySelector('.wk-jobs')
      s._jobs = Array.from({ length: this.N }, () => {
        const el = document.createElement('div')
        el.className = 'wk-job'
        jobs.appendChild(el)
        return { el }
      })
    },
    // Positions in .wk coordinates (layout pixels, not scaled).
    slotQueue(k) { return { x: 400 + 26 + (k % 6) * 54, y: 20 + 110 + Math.floor(k / 6) * 54 } },
    slotDone(k) { return { x: 400 + 26 + (k % 8) * 42, y: 20 + 292 + Math.floor(k / 8) * 42 } },
    slotWorker(w) { return { x: 950 + 410 - 22 - 34, y: w.i * 155 + 20 } },
    place(job, p) { job.el.style.left = `${p.x}px`; job.el.style.top = `${p.y}px` },
    reset(s) {
      clearTimers()
      s._queue = [...s._jobs]
      s._done = 0
      s._crashed = false
      s.querySelector('.wk-count').textContent = '0'
      s.querySelector('.wk-once').classList.remove('flash')
      s._jobs.forEach((j, k) => {
        j.el.className = 'wk-job'
        j.el.style.transition = 'none'
        this.place(j, this.slotQueue(k))
        j.el.offsetWidth
        j.el.style.transition = ''
      })
      s._workers.forEach((w) => {
        w.job = null
        w.dead = false
        w.el.className = 'wk-worker'
        w.el.querySelector('.st').textContent = 'чака'
        w.el.querySelector('.wk-timer').textContent = ''
        this.bar(w, 0, 0)
      })
    },
    bar(w, pct, ms) {
      const i = w.el.querySelector('.pb i')
      i.style.transition = ms ? `width ${ms}ms linear` : 'none'
      i.style.width = `${pct}%`
    },
    enter(s) {
      this.reset(s)
      s._loop = setInterval(() => this.dispatch(s), 250)
    },
    leave(s) { clearInterval(s._loop); clearTimers() },
    step(s, k) {
      s._wantCrash = k >= 1
      if (!s._wantCrash || s._crashed) return
      // Stop worker 2 now if it is running a job; otherwise when it takes the next one.
      const w = s._workers[1]
      if (w.job && w.job.timer) {
        clearTimeout(w.job.timer)
        timers.delete(w.job.timer)
        w.job.timer = null
        this.crash(s, w, w.job)
      }
    },
    dispatch(s) {
      for (const w of s._workers) {
        if (w.dead || w.job || !s._queue.length) continue
        const job = s._queue.shift()
        w.job = job
        this.place(job, this.slotWorker(w))
        w.el.classList.add('busy')
        w.el.querySelector('.st').textContent = 'пуска SUMO…'
        const dur = rand(1500, 2400)
        later(() => {
          if (w.job !== job) return
          if (s._wantCrash && !s._crashed && w.i === 1) { this.crash(s, w, job); return }
          this.bar(w, 100, dur)
          job.timer = later(() => { job.timer = null; this.finish(s, w, job) }, dur)
        }, 700)
      }
      if (s._done === this.N) {
        s._done = -1
        later(() => this.reset(s), 2200)
      }
    },
    finish(s, w, job) {
      w.job = null
      w.el.classList.remove('busy')
      w.el.querySelector('.st').textContent = 'чака'
      this.bar(w, 0, 0)
      job.el.classList.add('done')
      const k = s._done
      this.place(job, this.slotDone(k))
      s._done += 1
      s.querySelector('.wk-count').textContent = String(s._done)
      if (job.el.classList.contains('saved')) s.querySelector('.wk-once').classList.add('flash')
    },
    crash(s, w, job) {
      s._crashed = true
      const pct = parseFloat(getComputedStyle(w.el.querySelector('.pb i')).width) / w.el.querySelector('.pb').clientWidth * 100
      this.bar(w, pct, 0)
      later(() => {
        w.dead = true
        w.el.classList.remove('busy')
        w.el.classList.add('dead')
        w.el.querySelector('.st').textContent = 'спря'
        job.el.classList.add('lost')
        const timer = w.el.querySelector('.wk-timer')
        let left = 45
        const tick = () => {
          timer.textContent = `${left} сек`
          if (left === 0) {
            timer.textContent = ''
            w.job = null
            job.el.classList.remove('lost')
            job.el.classList.add('saved')
            this.place(job, this.slotQueue(0))
            s._queue.unshift(job)
            return
          }
          left -= 3
          if (left < 0) left = 0
          later(tick, 200)
        }
        tick()
      }, 900)
    },
  },

  // Same search on 1, 2 and 4 workers, played 10× faster.
  race: {
    enter(s) {
      const lanes = [...s.querySelectorAll('.lane')]
      lanes.forEach((l) => {
        l.classList.remove('finished')
        l.querySelector('.lane-bar').style.width = '0'
        l.querySelector('.lane-time b').textContent = '0,0'
        l.querySelector('em').textContent = ''
      })
      s._lanes = lanes
      s._t = -0.8
    },
    tick(s, dt) {
      s._t += dt
      if (s._t < 0) return
      const sim = s._t * 10
      for (const l of s._lanes) {
        const t = +l.dataset.t
        const f = Math.min(sim / t, 1)
        l.querySelector('.lane-bar').style.width = `${(Math.min(sim, t) / 41.3) * 100}%`
        l.querySelector('.lane-time b').textContent = fmt(Math.min(sim, t), 1)
        if (f === 1 && !l.classList.contains('finished')) {
          l.classList.add('finished')
          l.querySelector('em').textContent = l.dataset.x
        }
      }
    },
  },
}

slides.forEach((s) => { const sc = scenes[s.dataset.scene]; if (sc && sc.init) sc.init(s) })

// ---------- counters ----------
function runCounters(s) {
  s.querySelectorAll('.count').forEach((el) => {
    const host = el.closest('[data-step]')
    if (host && !host.classList.contains('on')) return
    if (el.dataset.ran) return
    el.dataset.ran = '1'
    const text = (el.dataset.prefix || '') + fmt(+el.dataset.to, +(el.dataset.dec || 0))
    el.textContent = ''
    const strips = []
    ;[...text].forEach((ch, i) => {
      if (!/[0-9]/.test(ch)) { el.append(ch); return }
      const d = document.createElement('span')
      d.className = 'odo-d'
      const strip = document.createElement('span')
      strip.className = 'odo-s'
      strip.style.transitionDelay = `${i * 90}ms`
      for (let r = 0; r < 30; r++) { const n = document.createElement('span'); n.textContent = r % 10; strip.appendChild(n) }
      d.appendChild(strip)
      el.appendChild(d)
      strips.push([strip, 20 + +ch])
    })
    requestAnimationFrame(() => requestAnimationFrame(() => {
      strips.forEach(([strip, k]) => { strip.style.transform = `translateY(${-k * 1.12}em)` })
    }))
  })
}
function resetCounters(s) {
  s.querySelectorAll('.count').forEach((el) => {
    delete el.dataset.ran
    el.textContent = (el.dataset.prefix || '') + fmt(0, +(el.dataset.dec || 0))
  })
}


// ---------- v2: words, ghosts, mouse, shake, confetti, buses ----------
// Headlines break in word by word.
deck.querySelectorAll('.slide h2').forEach((h) => {
  let i = 0
  const walk = (node) => {
    for (const c of [...node.childNodes]) {
      if (c.nodeType === 3) {
        const frag = document.createDocumentFragment()
        c.textContent.split(/(\s+)/).forEach((part) => {
          if (!part) return
          if (/^\s+$/.test(part)) { frag.append(part); return }
          const w = document.createElement('span')
          w.className = 'w'
          w.style.setProperty('--i', i++)
          w.textContent = part
          frag.append(w)
        })
        c.replaceWith(frag)
      } else if (c.nodeType === 1 && c.tagName !== 'BR') walk(c)
    }
  }
  walk(h)
  h.classList.add('kinetic')
})

// A giant outlined word behind each slide.
slides.forEach((s) => {
  if (!s.dataset.ghost) return
  const g = document.createElement('div')
  g.className = 'ghost'
  g.setAttribute('aria-hidden', 'true')
  g.textContent = s.dataset.ghost
  s.prepend(g)
})

// Tech chips fly in from random places in 3D.
deck.querySelectorAll('.tech-group span').forEach((c, i) => {
  c.style.setProperty('--tx', `${rand(-700, 700)}px`)
  c.style.setProperty('--ty', `${rand(-500, 500)}px`)
  c.style.setProperty('--rz', `${rand(-180, 180)}deg`)
  c.style.setProperty('--cd', `${0.3 + i * 0.06}s`)
})

// The slide leans with the mouse; a soft light follows it.
addEventListener('mousemove', (e) => {
  const r = deck.getBoundingClientRect()
  const x = (e.clientX - r.left) / r.width
  const y = (e.clientY - r.top) / r.height
  deck.style.setProperty('--mx', (x * 2 - 1).toFixed(3))
  deck.style.setProperty('--my', (y * 2 - 1).toFixed(3))
  deck.style.setProperty('--gx', `${x * 1600}px`)
  deck.style.setProperty('--gy', `${y * 900}px`)
})

function specials(s) {
  if (s.classList.contains('verdict') && !reduced) {
    later(() => { deck.classList.remove('shake'); deck.offsetWidth; deck.classList.add('shake') }, 1250)
    later(() => deck.classList.remove('shake'), 1800)
  }
  if (s.classList.contains('outro') && !reduced) later(() => confetti(s.querySelector('.confetti')), 1600)
}

function confetti(canvas) {
  const ctx = canvas.getContext('2d')
  const colors = ['#e23d4f', '#ffffff', '#fbbf77', '#38bdf8', '#f08a24']
  const parts = []
  for (const x0 of [200, 800, 1400]) {
    for (let i = 0; i < 70; i++) {
      const a = rand(-Math.PI * 0.85, -Math.PI * 0.15)
      const v = rand(500, 1100)
      parts.push({ x: x0, y: 920, vx: Math.cos(a) * v, vy: Math.sin(a) * v, w: rand(8, 16), h: rand(4, 9), r: rand(0, 6), vr: rand(-10, 10), c: colors[i % colors.length] })
    }
  }
  const t0 = performance.now()
  let last = t0
  const frame = (now) => {
    const dt = Math.min((now - last) / 1000, 0.05)
    last = now
    ctx.clearRect(0, 0, 1600, 900)
    for (const p of parts) {
      p.vy += 900 * dt
      p.vx *= 0.99
      p.x += p.vx * dt
      p.y += p.vy * dt
      p.r += p.vr * dt
      ctx.save()
      ctx.translate(p.x, p.y)
      ctx.rotate(p.r)
      ctx.fillStyle = p.c
      ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.abs(Math.cos(p.r * 2)))
      ctx.restore()
    }
    if (now - t0 < 5000 && slides[cur] === canvas.closest('.slide')) requestAnimationFrame(frame)
    else ctx.clearRect(0, 0, 1600, 900)
  }
  requestAnimationFrame(frame)
}

// Buses on lines 9 and Б12: the usual route, then the detour with C4.
scenes.buses = {
  init(s) {
    // Buildings on the blocks, but not under the „+240 м“ label.
    const map = s.querySelector('.bus-map')
    const rnd = seeded(11)
    const keepClear = { x0: 262, x1: 418, y0: 84, y1: 136 }
    const list = []
    for (const r of map.querySelectorAll('.blocks rect')) {
      const b = { x: +r.getAttribute('x') + 8, y: +r.getAttribute('y') + 8, w: +r.getAttribute('width') - 16, d: +r.getAttribute('height') - 16 }
      for (const l of lots(b, rnd, 10)) {
        const hit = l.x < keepClear.x1 && l.x + l.w > keepClear.x0 && l.y < keepClear.y1 && l.y + l.d > keepClear.y0
        if (!hit) list.push({ ...l, h: 12 + rnd() * 24, cls: windowClass(rnd) })
      }
    }
    addBuildings(s.querySelector('.blds'), list, (map.parentElement.clientWidth || 700) / 800, 0, 0)
    const t = new Traffic(map)
    t.route('9a', 'M780 296 H164 V580', { speed: 120, r: 11, cls: 'bus b9' })
    t.route('12a', 'M780 474 H604 V304 H156 V580', { speed: 120, r: 11, cls: 'bus b12' })
    t.route('9b', 'M780 296 H524 V144 H164 V580', { speed: 120, r: 11, cls: 'bus b9' })
    t.route('12b', 'M780 474 H604 V304 H516 V136 H156 V580', { speed: 120, r: 11, cls: 'bus b12' })
    s._t = t
  },
  enter(s) { s._t.clear(); this.step(s, step); s._t.warm(6) },
  step(s, k) {
    const t = s._t
    const detour = k >= 1
    if (detour && t.routes['9a'].rate) { t.fade('9a'); t.fade('12a') }
    if (!detour && t.routes['9b'].rate) { t.fade('9b'); t.fade('12b') }
    t.set('9a', { rate: detour ? 0 : 0.45 })
    t.set('12a', { rate: detour ? 0 : 0.35 })
    t.set('9b', { rate: detour ? 0.45 : 0 })
    t.set('12b', { rate: detour ? 0.35 : 0 })
  },
  tick(s, dt) { s._t.tick(dt) },
}
slides.forEach((s) => { if (s.dataset.scene === 'buses') scenes.buses.init(s) })

// ---------- navigation ----------
const steps = (s) => +(s.dataset.steps || 0)
const notes = document.getElementById('notes')
const wipe = deck.querySelector('.wipe')

function go(n, k, replay) {
  n = Math.max(0, Math.min(slides.length - 1, n))
  k = Math.max(0, Math.min(steps(slides[n]), k))
  const changed = n !== cur || replay
  const old = slides[cur]
  if (changed && old) {
    const sc = scenes[old.dataset.scene]
    if (sc && sc.leave) sc.leave(old)
    resetCounters(old)
  }
  cur = n
  step = k
  const s = slides[cur]
  slides.forEach((x, i) => { x.classList.toggle('active', i === cur); x.classList.toggle('past', i < cur) })
  for (let j = 1; j <= 6; j++) s.classList.toggle(`st-${j}`, step >= j)
  s.querySelectorAll('[data-step]').forEach((e) => e.classList.toggle('on', step >= +e.dataset.step))
  const sc = scenes[s.dataset.scene]
  if (changed) {
    if (old && old !== s && !reduced) {
      wipe.className = 'wipe'
      wipe.offsetWidth
      wipe.className = `wipe ${n > slides.indexOf(old) ? 'go' : 'back'}`
    }
    deck.classList.toggle('on-light', s.classList.contains('light'))
    // restart the CSS entrance animations
    s.querySelectorAll('.rise, .pop, .mova span, .w, .ghost, .sign, .stamp, .blob, .tech-group span, .dive .city, .pin i, .title-wrap, .barrier-strip')
      .forEach((e) => { e.style.animation = 'none'; e.offsetWidth; e.style.animation = '' })
    specials(s)
    if (sc && sc.enter) sc.enter(s)
  }
  if (sc && sc.step) sc.step(s, step)
  runCounters(s)
  history.replaceState(null, '', `#${cur + 1}.${step + 1}`)
  const total = slides.reduce((a, x) => a + steps(x) + 1, 0)
  const done = slides.slice(0, cur).reduce((a, x) => a + steps(x) + 1, 0) + step + 1
  document.getElementById('progress').style.width = `${(done / total) * 100}%`
  document.getElementById('counter').textContent = `${cur + 1} / ${slides.length}`
  notes.textContent = s.dataset.notes || ''
}
const next = () => (step < steps(slides[cur]) ? go(cur, step + 1) : go(cur + 1, 0))
const prev = () => (step > 0 ? go(cur, step - 1) : go(cur - 1, steps(slides[Math.max(0, cur - 1)])))

function fromHash() {
  const m = /^#(\d+)(?:\.(\d+))?/.exec(location.hash)
  if (!m) return go(0, 0)
  go(+m[1] - 1, (+m[2] || 1) - 1)
}

addEventListener('keydown', (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey) return
  const k = e.key
  if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'].includes(k)) { e.preventDefault(); next() }
  else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'].includes(k)) { e.preventDefault(); prev() }
  else if (k === 'Home') go(0, 0)
  else if (k === 'End') go(slides.length - 1, 0)
  else if (k === 'f' || k === 'F') { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen() }
  else if (k === 'n' || k === 'N') notes.hidden = !notes.hidden
  else if (k === 'r' || k === 'R') go(cur, step, true)
})
deck.addEventListener('click', (e) => { if (!e.target.closest('a')) next() })
deck.addEventListener('contextmenu', (e) => { e.preventDefault(); prev() })
let tx = null
addEventListener('touchstart', (e) => { tx = e.touches[0].clientX }, { passive: true })
addEventListener('touchend', (e) => {
  if (tx === null) return
  const dx = e.changedTouches[0].clientX - tx
  if (Math.abs(dx) > 40) (dx < 0 ? next : prev)()
  tx = null
})
addEventListener('hashchange', () => {
  const m = /^#(\d+)(?:\.(\d+))?/.exec(location.hash)
  if (m && (+m[1] - 1 !== cur || (+m[2] || 1) - 1 !== step)) fromHash()
})

// ---------- remote: next / back from a phone or watch ----------
// Opt-in: index.html?remote=<secret topic>. The slides then listen to
// https://ntfy.sh/<topic> (server-sent events) and obey the messages
// "next", "prev", "home" and "end". Anything else is ignored. A watch or
// phone Shortcut posts the word to that address (docs/pitch/REMOTE.md).
// The keyboard and clicks keep working; without ?remote nothing connects.
const REMOTE_ACTIONS = { next, prev, home: () => go(0, 0), end: () => go(slides.length - 1, 0) }
const REMOTE_MAX_AGE_S = 15 // after a reconnect, never replay old presses

function remote(topic) {
  const dot = document.createElement('span')
  dot.className = 'remote-dot'
  dot.title = 'дистанционно'
  document.getElementById('counter').after(dot)
  const es = new EventSource(`https://ntfy.sh/${topic}/sse`)
  es.onopen = () => dot.classList.add('on')
  es.onerror = () => dot.classList.remove('on') // EventSource reconnects by itself
  es.onmessage = (e) => {
    let m
    try { m = JSON.parse(e.data) } catch { return }
    if (m.event !== 'message' || Date.now() / 1000 - m.time > REMOTE_MAX_AGE_S) return
    const act = REMOTE_ACTIONS[String(m.message).trim().toLowerCase()]
    if (act) act()
  }
}
const remoteTopic = new URLSearchParams(location.search).get('remote')
if (remoteTopic && /^[A-Za-z0-9_-]{16,64}$/.test(remoteTopic)) remote(remoteTopic)

// ---------- animation loop: only the shown slide moves ----------
let last = performance.now()
function loop(now) {
  const dt = Math.min((now - last) / 1000, 0.05)
  last = now
  const s = slides[cur]
  const sc = s && scenes[s.dataset.scene]
  if (sc && sc.tick && !reduced) sc.tick(s, dt)
  requestAnimationFrame(loop)
}
fromHash()
requestAnimationFrame(loop)
