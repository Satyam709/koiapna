import type { Map as MapLibre, Marker } from 'maplibre-gl'

// Try nearby screen positions in increasing distance order. Keep the actual
// coordinates intact for selection, panning, filtering and the location list.
const offsets: [number, number][] = [[0, 0]]
for (let ring = 1; ring <= 5; ring++) {
  for (let i = 0; i < ring * 6; i++) {
    const angle = i * Math.PI / (3 * ring)
    offsets.push([Math.round(40 * ring * Math.cos(angle)), Math.round(40 * ring * Math.sin(angle))])
  }
}

export function layoutMarkers(map: MapLibre, pins: Iterable<Marker>) {
  const { clientWidth: width, clientHeight: height } = map.getContainer()
  const used: { x: number; y: number }[] = []
  for (const pin of pins) {
    const origin = map.project(pin.getLngLat())
    const visible = origin.x >= 0 && origin.x <= width && origin.y >= 0 && origin.y <= height
    const [dx, dy] = (visible && offsets.find(([left, top]) => {
      const x = origin.x + left
      const y = origin.y + top
      if (x < 19 || x > width - 19 || y < 19 || y > height - 19) return false
      if ((x > width - 76 && y < 125) || (x > width - 124 && y > height - 82)) return false
      return !used.some(p => Math.hypot(p.x - x, p.y - y) < 38)
    })) || [0, 0]
    if (visible) used.push({ x: origin.x + dx, y: origin.y + dy })
    if (pin.getOffset().x === dx && pin.getOffset().y === dy) continue
    pin.setOffset([dx, dy])
    const style = pin.getElement().style
    style.setProperty('--stem', Math.max(0, Math.hypot(dx, dy) - 16) + 'px')
    style.setProperty('--angle', Math.atan2(-dy, -dx) + 'rad')
  }
}
