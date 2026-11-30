// Number formats shared by the result panels.

const MINUS = '−'

export function seconds(value: number | null): string {
  return value === null ? '—' : `${Math.round(value)} сек`
}

export function signed(value: number, unit: string): string {
  const rounded = Math.round(value)
  return `${rounded > 0 ? '+' : rounded < 0 ? MINUS : ''}${Math.abs(rounded)} ${unit}`
}

// Longer times and fewer completed trips are worse; colour follows the legend.
export function tone(value: number | null, higherIsWorse: boolean): string {
  if (value === null || Math.round(value) === 0) return ''
  return (value > 0) === higherIsWorse ? 'worse' : 'better'
}
