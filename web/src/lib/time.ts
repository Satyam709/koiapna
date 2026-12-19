export const timeZone = 'Asia/Kolkata'
const time = new Intl.DateTimeFormat('en-IN', {
  timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})

// Keep datetime-local values independent of the device time zone and locale.
export function localTime(iso: string) {
  const timestamp = Date.parse(iso)
  if (!Number.isFinite(timestamp)) return ''
  const p = Object.fromEntries(time.formatToParts(timestamp).map(({ type, value }) => [type, value]))
  return p.year + '-' + p.month + '-' + p.day + 'T' + p.hour + ':' + p.minute
}

export function displayTime(iso: string) {
  const value = localTime(iso)
  return value ? value.replace('T', ' ') + ' IST' : '—'
}
