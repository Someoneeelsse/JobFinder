export function ago(iso: string | null | undefined): string {
  if (!iso) return 'never'
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000
  if (seconds < 90) return 'just now'
  const units: [number, string][] = [[86400 * 30, 'mo'], [86400, 'd'], [3600, 'h'], [60, 'min']]
  for (const [size, unit] of units) if (seconds >= size) return `${Math.floor(seconds / size)} ${unit} ago`
  return 'just now'
}

export function isNew(iso: string | null | undefined, days = 2): boolean {
  return !!iso && Date.now() - new Date(iso).getTime() < days * 86400_000
}

export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return '—'
  if (seconds < 90) return `${Math.round(seconds)} s`
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`
  return `${(seconds / 3600).toFixed(1)} h`
}

export const number = (n: number) => n.toLocaleString('en-US')

export function plural(n: number, one: string, many = `${one}s`) {
  return `${number(n)} ${n === 1 ? one : many}`
}
