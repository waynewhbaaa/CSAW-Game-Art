const stroke = {
  folder: 'M3 19V5a1 1 0 0 1 1-1h5l2 3h8a1 1 0 0 1 1 1v1 M3 19l3-8h16l-3 9H4a1 1 0 0 1-1-1',
  help: 'M9 9a3 3 0 1 1 4.6 2.5c-1.5.9-1.6 1.2-1.6 2.5m0 3h.01M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0Z',
  expand: 'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
  shrink: 'M3 9h6V3m6 0v6h6m0 6h-6v6m-6 0v-6H3',
  layers: 'm12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5',
  collapse: 'M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM9 4v16m7-11-3 3 3 3',
  search: 'M17.5 10.5a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM16 16l5 5',
  eye: 'M2 12q10-14 20 0-10 14-20 0Zm13 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  off: 'M3 3l18 18M9 5.7q7-2 13 6.3l-3.4 4M6 7q-2 1.5-4 5 6 9 14 6M10 10a3 3 0 0 0 4 4',
  view: 'm12 2 9 5v10l-9 5-9-5V7ZM3 7l9 5 9-5m-9 5v10',
  down: 'm6 9 6 6 6-6',
  ball: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM6.5 11a6 6 0 0 1 4.5-4.5',
  wire: 'm12 2 9 5v10l-9 5-9-5V7ZM3 7l9 5 9-5m-9 5v10M3 7l9 15 9-15M3 7h18',
  normal: 'M12 2.5a9.5 9.5 0 1 1 0 19 9.5 9.5 0 1 1 0-19Zm0 0V12l8 5m-8-5-8 5',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  focus: 'M3 9V4h5m8 0h5v5m0 6v5h-5m-8 0H3v-5m13-3a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z',
  solo: 'm12 6 5.5 3v6L12 18l-5.5-3V9ZM3 7V3h4m10 0h4v4m0 10v4h-4M7 21H3v-4',
  close: 'm6 6 12 12M6 18 18 6',
  plus: 'M5 12h14m-7-7v14', minus: 'M5 12h14',
  reset: 'M3 10a9 9 0 1 1 1 7M3 4v6h6',
  explode: 'm12 2 9 4-9 4-9-4Zm-6 9-3 1 9 4 9-4-3-1M6 17l-3 1 9 4 9-4-3-1',
  loop: 'm15 2 4 4-4 4m4-4H7a4 4 0 0 0-4 4v2m6 10-4-4 4-4m-4 4h12a4 4 0 0 0 4-4v-2',
  activity: 'M2 13h4l3-9 5 16 3-10 2 3h3',
  mouse: 'M5 9a7 7 0 1 1 14 0v6a7 7 0 1 1-14 0Zm7-3v4'
}
const fill = {
  prev: 'M5 5h2v14H5zM18 5v14L8 12Z', next: 'M17 5h2v14h-2zM6 5l10 7-10 7Z',
  play: 'M6 4.8q0-1.7 1.5-.9l12 7.1q1.6 1 0 2l-12 7.1q-1.5.8-1.5-.9Z',
  pause: 'M6 4h4v16H6zm8 0h4v16h-4z'
}

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('class', 'icon')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  svg.innerHTML = `<path d="${stroke[name] || fill[name]}" fill="${fill[name] ? 'currentColor' : 'none'}" stroke="${fill[name] ? 'none' : 'currentColor'}"/>`
  return svg
}
export function decorate(el, name = el.dataset.icon, title = el.title) {
  el.querySelector(':scope > svg.icon')?.remove()
  el.prepend(icon(name))
  if (title) {
    el.title = title
    el.setAttribute('aria-label', title)
  }
}
