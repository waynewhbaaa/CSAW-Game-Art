import { Matrix4, OrthographicCamera, Vector3, Euler } from 'three'

const angles = {
  studio: [Math.PI - .37, -.255], right: [Math.PI, 0], left: [0, 0],
  front: [-Math.PI / 2, 0], rear: [Math.PI / 2, 0], top: [Math.PI, -Math.PI / 2]
}

export class Rig {
  camera = new OrthographicCamera(-1, 1, 1, -1, .05, 120)
  center = new Vector3()
  anchor = new Vector3()
  unit = 1
  pose = 'studio'
  autoFit = true

  constructor(canvas, changed, clicked) {
    this.canvas = canvas
    this.resize()
    this.orient('studio')
    this.bind(changed, clicked)
  }

  resize() {
    const { clientWidth, clientHeight } = this.canvas
    this.width = Math.max(clientWidth, 1)
    this.height = Math.max(clientHeight, 1)
    const aspect = this.width / this.height
    this.camera.left = -aspect
    this.camera.right = aspect
    if (this.pose === 'studio' && this.autoFit) this.orient(this.pose)
    this.update()
  }

  orient(pose, focused = false) {
    this.pose = pose
    const [yaw, pitch] = angles[pose]
    const roll = pose === 'studio' && !focused && this.width / this.height < .85 ? -1.02 : 0
    this.camera.quaternion.setFromEuler(new Euler(pitch, yaw, roll, 'YXZ'))
  }

  update() {
    this.camera.position.set(0, 0, 45).applyQuaternion(this.camera.quaternion).add(this.center)
    this.camera.updateProjectionMatrix()
    this.camera.updateMatrixWorld()
  }

  frame(model, id = null, follow = false) {
    if (!model || (id && !model.parts.get(id).active)) return
    if (!follow && this.pose === 'studio') this.orient(this.pose, !!id)
    const toView = new Matrix4().makeRotationFromQuaternion(this.camera.quaternion).invert()
    const box = model.bounds(id, toView)
    if (box.isEmpty()) return
    const size = box.getSize(new Vector3())
    // Keep the framing stable while playing. Widen or move it only when active
    // geometry would cross a toolbar (notably the magazine around frame 405).
    const sideTools = matchMedia('(max-height: 450px) and (min-width: 460px)').matches
    const reserve = sideTools ? (id ? 84 : 30) : (this.height < 362 ? 112 : 154)
    const usableHeight = Math.max(40, this.height - reserve) * (id ? .88 : 1)
    const usableWidth = sideTools ? this.width - 118 : this.width * (id ? .78 : .92)
    const fit = 2 * Math.min(usableWidth / size.x, usableHeight / size.y) / this.height
    if (!follow) {
      this.unit = fit
      this.autoFit = true
      box.getCenter(this.anchor)
    }
    if (this.autoFit) this.camera.zoom = Math.min(this.unit, fit * 1.015)
    if (id) {
      box.getCenter(this.center)
    } else {
      const span = 1 / (this.camera.zoom * this.height)
      const halfWidth = usableWidth * span * 1.015, halfHeight = usableHeight * span * 1.015
      this.center.copy(this.anchor)
      this.center.x = Math.max(box.max.x - halfWidth, Math.min(box.min.x + halfWidth, this.center.x))
      this.center.y = Math.max(box.max.y - halfHeight, Math.min(box.min.y + halfHeight, this.center.y))
    }
    this.floor = 50 + (this.center.y - box.min.y) * this.camera.zoom * 50
    this.center.applyQuaternion(this.camera.quaternion)
    this.update()
  }

  rotate(dx, dy) {
    const rate = 3.6 / Math.min(this.width, this.height)
    this.camera.rotateY(-dx * rate)
    this.camera.rotateX(-dy * rate)
    this.camera.quaternion.normalize()
    this.pose = 'free'
    this.autoFit = false
    this.update()
  }

  pan(dx, dy) {
    const v = new Vector3(-dx, dy, 0).multiplyScalar(2 / (this.camera.zoom * this.height))
    this.center.add(v.applyQuaternion(this.camera.quaternion))
    this.autoFit = false
    this.update()
  }

  zoom(factor, x = 0, y = 0) {
    const before = this.camera.zoom
    this.camera.zoom = Math.max(this.unit / 5, Math.min(this.unit * 35, before * factor))
    // Keep the point under the cursor stationary.
    const shift = 1 - this.camera.zoom / before
    this.pan(x * shift, y * shift)
  }

  bind(changed, clicked) {
    const canvas = this.canvas, points = new Map()
    let tap = null
    const center = () => {
      const [a, b = a] = points.values()
      return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, d: Math.hypot(a.x - b.x, a.y - b.y) }
    }
    const zoomAt = (factor, point) => {
      const rect = canvas.getBoundingClientRect()
      this.zoom(factor, point.x - rect.left - this.width / 2, point.y - rect.top - this.height / 2)
    }
    canvas.addEventListener('contextmenu', e => e.preventDefault())
    canvas.addEventListener('wheel', e => {
      e.preventDefault()
      zoomAt(Math.exp(-Math.max(-400, Math.min(400, e.deltaY * (e.deltaMode ? 20 : 1))) * .0015), e)
      changed('zoom')
    }, { passive: false })
    canvas.addEventListener('pointerdown', e => {
      if (points.size === 2) return
      canvas.focus({ preventScroll: true })
      canvas.setPointerCapture(e.pointerId)
      points.set(e.pointerId, e)
      tap = points.size === 1 && e.button === 0 && !e.shiftKey ? e : null
      canvas.classList.add('dragging')
    })
    canvas.addEventListener('pointermove', e => {
      if (!points.has(e.pointerId)) return
      if (tap && Math.hypot(tap.x - e.x, tap.y - e.y) < 5) return
      tap = null
      const before = center()
      points.set(e.pointerId, e)
      const next = center(), dx = next.x - before.x, dy = next.y - before.y
      if (points.size === 2 || e.shiftKey || (e.buttons & 6)) {
        if (before.d > 2 && next.d > 2) zoomAt(next.d / before.d, before)
        this.pan(dx, dy)
        changed('pan')
      } else {
        this.rotate(dx, dy)
        changed('rotate')
      }
    })
    const end = e => {
      if (!points.delete(e.pointerId)) return
      if (!points.size) canvas.classList.remove('dragging')
      if (tap && e.type === 'pointerup' && Math.hypot(tap.x - e.x, tap.y - e.y) < 5) {
        const rect = canvas.getBoundingClientRect()
        clicked({ x: (e.x - rect.left) * 2 / this.width - 1, y: 1 - (e.y - rect.top) * 2 / this.height })
      }
      tap = null
    }
    for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) canvas.addEventListener(event, end)
  }
}
