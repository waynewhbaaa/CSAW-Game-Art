import { Review, duration, fps, frameAt, frames, shotAt, shots, sources } from './session.mjs'
import { canLoad, forgetFile, readModel, rememberFiles } from './sources.mjs'
import { parseModel } from './model.mjs'
import { Studio } from './studio.mjs'
import { decorate } from './icons.mjs'

const $ = id => document.getElementById(id)
const all = selector => document.querySelectorAll(selector)
const pad = n => String(n).padStart(2, '0')
const pressed = (button, value) => button.setAttribute('aria-pressed', value)
const desktop = matchMedia('(min-width: 1024px)')
const body = document.body, canvas = $('canvas'), view = new Review()
const rows = new Map()
let studio, tier, desired = matchMedia('(max-width: 800px), (pointer: coarse)').matches ? 'lite' : 'full'
let loading = false, playing = false, loop = true, speed = 1, start = 0
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)')
let transition = null
let ticket = 0, dirty = false, noticeTimer, idleTimer, sampleStart = 0, lastPaint = 0, paints = 0

for (const node of all('[data-icon]')) decorate(node)

function notice(message) {
  clearTimeout(noticeTimer)
  $('notice').textContent = message
  $('notice').hidden = !message
  noticeTimer = setTimeout(() => { $('notice').hidden = true }, 3800)
}

function library(show) {
  const modal = show && !desktop.matches
  if (modal) pause()
  $('library').hidden = !show
  $('parts-toggle').hidden = show
  $('parts-toggle').setAttribute('aria-expanded', show)
  $('backdrop').hidden = !modal
  document.querySelector('main').inert = modal
  document.querySelector('header').inert = modal
  if (modal) $('close-list').focus()
}

function filter() {
  const query = $('search').value.trim().toLowerCase()
  let matches = 0
  for (const row of rows.values()) {
    row.hidden = !row.textContent.toLowerCase().includes(query)
    if (!row.hidden) matches++
  }
  $('count').textContent = matches
  $('no-results').hidden = !!matches
}

function buildList() {
  for (const { id, label } of studio.model.parts.values()) {
    const row = document.createElement('div')
    row.className = 'part'
    row.dataset.part = id
    const button = document.createElement('button')
    button.className = 'part-name'
    const num = document.createElement('small')
    num.textContent = pad(id)
    const preview = document.createElement('span')
    preview.className = 'thumb'
    preview.style.backgroundPosition = `${(id - 1) % 4 * 100 / 3}% ${Math.floor((id - 1) / 4) * 20}%`
    button.append(num, preview, label)
    button.title = '选择' + label
    button.onclick = () => {
      if (!desktop.matches) library(false)
      select(id)
    }
    const eye = document.createElement('button')
    eye.className = 'eye'
    eye.onclick = () => visibility(id)
    row.append(button, eye)
    $('parts').append(row)
    rows.set(id, row)
  }
  filter()
}

function syncList() {
  for (const [id, row] of rows) {
    const visible = view.visible(id), selected = id === view.selected
    row.toggleAttribute('data-selected', selected)
    row.toggleAttribute('data-hidden', !visible)
    pressed(row.firstElementChild, selected)
    const label = studio.model.parts.get(id).label
    decorate(row.lastElementChild, visible ? 'eye' : 'off', (visible ? '隐藏' : '显示') + label)
  }
  $('hidden-count').textContent = view.solo ? '仅显示所选部件' : `已隐藏 ${view.hidden.size} 项`
  $('show-all').disabled = !view.hidden.size && !view.solo
  $('context').hidden = !view.selected
  pressed($('solo'), view.solo)
  if (view.selected) {
    const { id, label, triangles } = studio.model.parts.get(view.selected)
    $('part-name').textContent = pad(id) + '  ' + label
    $('part-size').textContent = triangles.toLocaleString('en-US') + ' 面'
    $('part-name').title = $('part-size').textContent
  }
}

function setRange(el, value) {
  el.value = value
  el.style.setProperty('--value', (value - el.min) * 100 / (el.max - el.min) + '%')
}

function syncTime() {
  const index = shotAt(view.frame)
  $('number').textContent = pad(index + 1)
  $('chapter').textContent = shots[index][1]
  $('shot').selectedIndex = index
  if (document.activeElement !== $('frame')) $('frame').value = view.frame
  setRange($('timeline'), view.frame)
  $('timeline').setAttribute('aria-valuetext', `第 ${view.frame} 帧，${shots[index][1]}`)
  $('prev').disabled = view.frame === 1
  $('next').disabled = view.frame === frames
}

function syncCamera() {
  $('view').value = studio.rig.pose
  $('view-name').textContent = $('view').selectedOptions[0].textContent
  $('stage').dataset.light = view.light
  $('light-name').textContent = $('light').selectedOptions[0].textContent
}

function syncOverlay() {
  const box = studio.selection(view)
  $('selection').hidden = !box
  if (box) {
    const { x, y, w, h } = box
    Object.assign($('selection').style, {
      left: x - 9 + 'px', top: y - 9 + 'px', width: w + 18 + 'px', height: h + 18 + 'px'
    })
  }
  const active = [...studio.model.parts.values()].some(p => p.carrier.visible)
  const idle = view.selected && !studio.model.parts.get(view.selected).active
  $('empty').hidden = active
  if (!active) $('empty').textContent = idle ? '本帧未出现，跳到展示帧' : '当前无可见部件，全部显示'
  $('focus').title = idle ? '跳到可见帧并聚焦 (F)' : '聚焦 (F)'
  const axes = studio.axes()
  $('axes').querySelectorAll('g').forEach((group, i) => {
    const { x, y, z } = axes[i], line = group.firstElementChild, text = group.lastElementChild
    line.setAttribute('x2', x * 24)
    line.setAttribute('y2', -y * 24)
    text.setAttribute('x', x * 33)
    text.setAttribute('y', -y * 33)
    group.style.opacity = Math.abs(z) > .96 ? 0 : .9
  })
  const floor = document.querySelector('.floor')
  floor.style.top = studio.rig.floor + '%'
  floor.hidden = view.focus || view.solo || view.spread || view.hidden.size ||
    studio.rig.pose !== 'studio' || !studio.rig.autoFit
}

function metrics(info, now) {
  $('draws').textContent = info.calls
  $('triangles').title = `本帧实际绘制 ${info.triangles.toLocaleString('en-US')} 个三角面，${info.lines.toLocaleString('en-US')} 条线`
  if (!lastPaint || (!playing && now - lastPaint > 220)) {
    $('fps').textContent = '—'
    sampleStart = now
    paints = 0
  } else {
    paints++
    if (paints >= 2 && now - sampleStart >= 500) {
      $('fps').textContent = Math.round(paints * 1000 / (now - sampleStart))
      sampleStart = now
      paints = 0
    }
  }
  lastPaint = now
  clearTimeout(idleTimer)
  idleTimer = setTimeout(() => { $('fps').textContent = '—'; lastPaint = 0 }, 1300)
}

function draw() {
  if (!studio?.model || studio.lost) return
  const info = studio.draw(view)
  syncOverlay()
  metrics(info, performance.now())
  dirty = false
}

function tick(now) {
  ticket = 0
  if (playing) {
    const ms = Math.max(0, now - start) * speed
    const frame = frameAt(ms, loop)
    if (frame !== view.frame) {
      view.frame = frame
      syncTime()
      dirty = true
    }
    if (ms >= duration) {
      if (loop) start += Math.floor(ms / duration) * duration / speed
      else pause()
    }
  }
  if (transition) {
    const { from, to, since } = transition
    const t = Math.min(1, Math.max(0, (now - since) / 420))
    spread(Math.round(from + (to - from) * (t * t * (3 - 2 * t))))
    if (t === 1) transition = null
  }
  if (dirty) draw()
  if (playing || transition) ticket = requestAnimationFrame(tick)
}

function invalidate() {
  dirty = true
  if (!ticket) ticket = requestAnimationFrame(tick)
}

function pause() {
  if (!playing) return
  playing = false
  pressed($('play'), false)
  decorate($('play'), 'play', '播放 (空格)')
}

function play() {
  if (playing) return pause()
  if (view.frame === frames) seek(1)
  playing = true
  start = performance.now() - (view.frame - 1) * 1000 / (fps * speed)
  pressed($('play'), true)
  decorate($('play'), 'pause', '暂停 (空格)')
  invalidate()
}

function seek(frame) {
  pause()
  view.frame = Math.min(frames, Math.max(1, Math.round(frame)))
  syncTime()
  invalidate()
}

function ensureActive() {
  const id = view.selected
  if (!id) return
  studio.model.apply(view)
  const part = studio.model.parts.get(id)
  if (!part.active) {
    seek(id === 18 ? 49 : 258)
    studio.model.apply(view)
    notice(`${part.label}在原帧不可见，已跳到第 ${view.frame} 帧`)
  }
}

function fit() {
  transition = null
  studio.model.apply(view)
  studio.rig.frame(studio.model, view.focus)
  syncCamera()
  invalidate()
}

function select(id, fromCanvas = false) {
  const refit = view.focus || view.solo
  view.select(id)
  if (view.solo) { pause(); ensureActive() }
  if (refit) fit()
  if (id && fromCanvas && !$('library').hidden) {
    if (rows.get(id).hidden) { $('search').value = ''; filter() }
    rows.get(id).scrollIntoView({ block: 'nearest' })
  }
  if (id && !studio.model.parts.get(id).active) notice('本帧未出现该部件，点聚焦跳到展示帧')
  else if (id === 8 && view.visible(9) && !view.spread) notice('此处被消音器遮住，可用独显查看枪口')
  syncList()
  invalidate()
}

function visibility(id) {
  if (!id) return
  const refit = view.solo || view.focus === id
  if (view.visible(id)) view.hide(id)
  else {
    if (view.solo) view.select(null)
    view.hidden.delete(id)
  }
  if (refit) fit()
  syncList()
  invalidate()
}

function focus() {
  if (!view.selected) return
  pause()
  view.focusPart(view.selected)
  ensureActive()
  fit()
  syncList()
}

function isolate() {
  if (!view.selected) return
  pause()
  view.isolate()
  if (view.solo) ensureActive()
  fit()
  syncList()
}

function showAll() {
  view.showAll()
  fit()
  syncList()
}

function preset(name) {
  view.focus = view.solo ? view.selected : null
  studio.rig.orient(name)
  fit()
}

function spread(value) {
  view.spread = value
  pressed($('explode'), value > 0)
  setRange($('spread'), value)
  $('percent').textContent = value + '%'
  studio.model.apply(view)
  studio.rig.frame(studio.model, view.focus)
  dirty = true
}

function toggleSpread() {
  const to = (transition?.to ?? view.spread) ? 0 : 100
  if (reducedMotion.matches) {
    transition = null
    spread(to)
  } else {
    transition = { from: view.spread, to, since: performance.now() }
  }
  invalidate()
}

function changeCamera(operation) {
  transition = null
  if (operation === 'pan') view.focus = null
  syncCamera()
  invalidate()
}

function zoom(factor) {
  studio.rig.zoom(factor)
  changeCamera('zoom')
}

function setReady(ready) {
  if (!ready) transition = null
  if (ready) body.dataset.ready = tier
  else delete body.dataset.ready
  $('gate').hidden = ready
  canvas.inert = !ready
  document.querySelector('.transport').inert = !ready
  $('library').inert = !ready
}

function gate(label, description = '', options = {}) {
  setReady(false)
  $('progress-label').textContent = label
  $('progress').hidden = !!description
  $('progress').removeAttribute('value')
  $('instructions').hidden = !description
  $('instructions').textContent = description
  $('choose').hidden = !options.choose
  $('retry').hidden = !options.retry
  $('still').hidden = !options.still
}

function tierControls() {
  for (const button of all('[data-tier]')) {
    pressed(button, button.dataset.tier === (tier || desired))
    button.disabled = loading
  }
  $('open').disabled = loading
  body.toggleAttribute('data-loading', loading)
  body.toggleAttribute('data-switching', loading && !!tier)
  $('stage').setAttribute('aria-busy', loading)
}

function resize() {
  if (!studio || studio.lost) return
  const changed = studio.rig.width !== canvas.clientWidth || studio.rig.height !== canvas.clientHeight
  studio.resize()
  if (!studio.model) return
  // A WebGL restart is not a request to reframe around the current animation pose.
  if (changed && studio.rig.autoFit) studio.rig.frame(studio.model, view.focus)
  invalidate()
}

function prepare() {
  if (studio) return
  studio = new Studio(canvas, changeCamera, pointer => {
    if (!loading && tier) select(studio.model.pick(pointer, studio.rig.camera), true)
  })
  new ResizeObserver(resize).observe(canvas)
  canvas.addEventListener('webglcontextlost', event => {
    event.preventDefault()
    pause()
    studio.lost = true
    gate('图形设备已断开', '浏览器恢复 WebGL 后会重新绘制。也可以重新打开查看器。', { retry: true, still: true })
  })
  canvas.addEventListener('webglcontextrestored', () => {
    studio.environment()
    resize()
    if (tier && !loading) { draw(); setReady(true) }
    else if (!loading) load(desired, true)
  })
}

async function load(target, replace = false) {
  if (loading || studio?.lost || (tier === target && !replace)) return
  desired = target
  if (!canLoad(target)) {
    if (tier) {
      notice('请选择 ' + sources[target].name + '，也可同时选择两档 GLB')
      $('files').click()
    } else {
      tierControls()
      gate('打开 26 版模型', '从 models 文件夹中选择或拖入 CSAW_26.glb 和 CSAW_26_Lite.glb。可只选一档，文件仅在本机读取。', { choose: true })
    }
    return
  }
  pause()
  loading = true
  tierControls()
  const spec = sources[target], begin = performance.now()
  gate('正在读取' + spec.label + '…')
  try {
    prepare()
    const data = await readModel(target, (n, total) => {
      $('progress-label').textContent = `读取${spec.label} · ${(n / 1e6).toFixed(1)} / ${(total / 1e6).toFixed(1)} MB`
      $('progress').value = n / total * 100
    })
    if (studio.lost) throw new Error('图形设备已断开。')
    gate('正在准备材质与动画…')
    const model = await parseModel(data, spec)
    if (studio.lost) {
      model.dispose()
      throw new Error('图形设备已断开。')
    }
    studio.setModel(model, view)
    $('triangles').textContent = model.triangles.toLocaleString('en-US')
    if (!tier) {
      buildList()
      library(desktop.matches)
      studio.resize()
      studio.rig.frame(model, view.focus)
    }
    tier = target
    syncCamera()
    syncTime()
    syncList()
    draw()
    $('load-time').textContent = ((performance.now() - begin) / 1000).toFixed(2) + ' s'
    if (!studio.lost) setReady(true)
  } catch (error) {
    if (studio?.lost) return
    forgetFile(target)
    if (!studio && !canvas.getContext('webgl2')) {
      gate('当前环境无法启动 WebGL 2', '请尝试支持 WebGL 2 的浏览器，并开启图形加速。', { retry: true, still: true })
    } else {
      if (tier) {
        setReady(true)
        notice('未能切换模型。' + error.message)
      } else {
        gate('模型加载失败', error.message, { choose: true, retry: true, still: true })
      }
    }
  } finally {
    loading = false
    tierControls()
  }
}

function openFiles(list) {
  if (loading || !list.length) return
  try {
    load(rememberFiles(list, desired), true)
  } catch (error) {
    if (tier) notice(error.message)
    else gate('未找到匹配的模型', error.message, { choose: true, retry: canLoad(desired) })
  }
}

$('choose').onclick = $('open').onclick = () => $('files').click()
$('files').onchange = e => { openFiles(e.target.files); e.target.value = '' }
$('retry').onclick = () => {
  if (studio?.lost || !studio) location.reload()
  else load(desired, true)
}
document.addEventListener('dragover', event => {
  event.preventDefault()
  if (event.dataTransfer.types.includes('Files') && !loading) body.setAttribute('data-drop', '')
})
document.addEventListener('dragleave', event => { if (!event.relatedTarget) body.removeAttribute('data-drop') })
document.addEventListener('drop', event => {
  event.preventDefault()
  body.removeAttribute('data-drop')
  if (!$('manual').open) openFiles(event.dataTransfer.files)
})
for (const el of all('[data-tier]')) el.onclick = () => load(el.dataset.tier)
for (const el of all('[data-mode]')) el.onclick = () => {
  view.mode = el.dataset.mode
  for (const item of all('[data-mode]')) pressed(item, item === el)
  invalidate()
}
$('view').onchange = e => preset(e.target.value)
$('light').onchange = e => { view.light = e.target.value; syncCamera(); invalidate() }
$('home').onclick = () => preset('studio')
$('in').onclick = () => zoom(1.25)
$('out').onclick = () => zoom(.8)
$('parts-toggle').onclick = () => library(true)
$('close-list').onclick = $('backdrop').onclick = () => { library(false); $('parts-toggle').focus() }
desktop.addEventListener('change', () => library(!!tier && desktop.matches))
$('search').oninput = filter
$('show-all').onclick = showAll
$('empty').onclick = () => {
  if (view.selected && !studio.model.parts.get(view.selected).active) focus()
  else showAll()
}
$('focus').onclick = focus
$('solo').onclick = isolate
$('hide').onclick = () => visibility(view.selected)
$('deselect').onclick = () => select(null)
$('spread').oninput = e => {
  transition = null
  spread(+e.target.value)
  invalidate()
}
$('explode').onclick = toggleSpread

for (const [i, [frame, name]] of shots.entries()) {
  $('shot').add(new Option(pad(i + 1) + '  ' + name + '  ·  ' + frame, frame))
  const tick = document.createElement('i')
  tick.style.left = ((frame - 1) * 100 / (frames - 1)) + '%'
  $('ticks').append(tick)
}
$('shot').onchange = e => seek(+e.target.value)
$('play').onclick = play
$('prev').onclick = () => seek(view.frame - 1)
$('next').onclick = () => seek(view.frame + 1)
$('speed').onchange = e => {
  speed = Number(e.target.value)
  $('rate').textContent = speed + '×'
  if (playing) start = performance.now() - (view.frame - 1) * 1000 / (fps * speed)
}
$('loop').onclick = () => pressed($('loop'), loop = !loop)
$('timeline').oninput = e => seek(+e.target.value)
$('frame').onfocus = e => { pause(); e.target.select() }
$('frame').onchange = e => {
  seek(e.target.value ? e.target.valueAsNumber : view.frame)
  e.target.value = view.frame
}
$('frame').onkeydown = e => { if (e.key === 'Enter') e.target.blur() }
$('help').onclick = () => { pause(); $('manual').showModal() }
$('dismiss').onclick = () => $('manual').close()
$('manual').onclick = event => { if (event.target === $('manual')) $('manual').close() }
$('fullscreen').hidden = !document.fullscreenEnabled
$('fullscreen').onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await document.documentElement.requestFullscreen()
  } catch {
    notice('当前浏览器未允许全屏显示')
  }
}
document.addEventListener('fullscreenchange', () => {
  const active = !!document.fullscreenElement
  decorate($('fullscreen'), active ? 'shrink' : 'expand', active ? '退出全屏' : '进入全屏')
})
document.addEventListener('visibilitychange', () => { if (document.hidden) pause() })
document.addEventListener('keydown', e => {
  if (!body.dataset.ready || $('manual').open || e.ctrlKey || e.metaKey || e.altKey) return
  if (e.key === 'Escape' && !$('library').hidden && !desktop.matches) { library(false); return }
  if (e.target.matches('input, select') || (!$('library').hidden && !desktop.matches)) return
  if (e.code === 'Space' && e.target.matches('button, a')) return
  const action = {
    ' ': play, arrowleft: () => seek(view.frame - 1), arrowright: () => seek(view.frame + 1),
    f: focus, i: isolate, h: () => visibility(view.selected), r: () => preset('studio'),
    escape: () => select(null), e: () => $('explode').click(), '/': () => { library(true); $('search').focus() },
    '+': () => zoom(1.25), '=': () => zoom(1.25), '-': () => zoom(.8)
  }[e.key.toLowerCase()]
  if (action) {
    e.preventDefault()
    if (!e.repeat || ['ArrowRight', 'ArrowLeft', '+', '-', '='].includes(e.key)) action()
  }
})

setReady(false)
load(desired)
