// Group names come from the simulation: "<from>-><to>", where each end is
// "inside" (homes in the study area) or "<street> <side>", the street where
// the trip crosses the edge of the area and which side (N/S/E/W) that is.
// Only the wording changes for the screen, e.g.
// "unnamed W->Георги Попаянов N" -> "от улица без име (запад) → към Георги Попаянов (север)".
const SIDES: Record<string, string> = { N: 'север', S: 'юг', E: 'изток', W: 'запад' }

function end(part: string, direction: 'от' | 'към'): string {
  const text = part.trim()
  if (text === 'inside') return direction === 'от' ? 'от домовете в квартала' : 'към квартала'
  const m = /^(.*) ([NSEW])$/.exec(text)
  const street = (m ? m[1] : text).replace(/\bunnamed\b/g, 'улица без име')
  return m ? `${direction} ${street} (${SIDES[m[2]]})` : `${direction} ${street}`
}

export function groupLabel(name: string): string {
  const [from, to] = name.split('->')
  if (to === undefined) return end(from, 'от')
  return `${end(from, 'от')} → ${end(to, 'към')}`
}
