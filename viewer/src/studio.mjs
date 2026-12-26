import {
  ACESFilmicToneMapping, DirectionalLight, HemisphereLight, Matrix4, MeshStandardMaterial,
  DoubleSide, PMREMGenerator,
  Scene, Vector3, WebGLRenderer
} from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { Rig } from './camera.mjs'

const lighting = {
  studio: { env: 1.32, rotation: 2.38, exposure: 1.18, ambient: .58,
    key: [0xfff6e5, 2, -5, 3, -1], fill: [0xdcecff, 2.05, 3, 3, -2] },
  day: { env: 1.35, rotation: 1, exposure: 1.15, ambient: 1.48,
    key: [0xfff0d5, 3.1, 2, 6, -1], fill: [0xd1e7ff, 1.6, -2, 1, -3] },
  rim: { env: .67, rotation: 2.77, exposure: 1.24, ambient: .44,
    key: [0xffdbb1, 5.5, 4, 2, 1], fill: [0xabcfff, 4.7, -6, 1, -1] }
}

export class Studio {
  scene = new Scene()
  key = new DirectionalLight()
  fill = new DirectionalLight()
  sky = new HemisphereLight(0xf2f7ff, 0xc2c8cc)
  lost = false
  backing = new MeshStandardMaterial({
    color: 0xc0d4ce, roughness: .92, side: DoubleSide,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1
  })

  constructor(canvas, changed, clicked) {
    this.renderer = new WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'high-performance' })
    this.renderer.toneMapping = ACESFilmicToneMapping
    this.rig = new Rig(canvas, changed, clicked)
    this.scene.add(this.sky, this.key, this.fill)
    this.environment()
    this.resize()
  }

  environment() {
    const pmrem = new PMREMGenerator(this.renderer), room = new RoomEnvironment()
    this.env?.dispose()
    this.env = pmrem.fromScene(room, .04)
    this.scene.environment = this.env.texture
    room.dispose()
    pmrem.dispose()
    this.prepared = false
    this.lost = false
  }

  illuminate(name) {
    const light = lighting[name]
    this.scene.environmentIntensity = light.env
    this.scene.environmentRotation.y = light.rotation
    this.renderer.toneMappingExposure = light.exposure
    this.sky.intensity = light.ambient
    for (const source of ['key', 'fill']) {
      const [color, power, ...position] = light[source]
      this[source].color.setHex(color)
      this[source].intensity = power
      this[source].position.set(...position)
    }
  }

  resize() {
    this.rig.resize()
    const { width, height } = this.rig
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2, Math.sqrt(4000000 / (width * height))))
    this.renderer.setSize(width, height, false)
  }

  setModel(model, view) {
    this.model?.dispose()
    this.model = model
    this.prepared = false
    this.scene.add(model.scene)
    model.apply(view)
  }

  draw(view) {
    this.model.apply(view)
    if (view.focus || this.rig.autoFit) this.rig.frame(this.model, view.focus, true)
    this.illuminate(view.light)
    const { renderer, scene, rig } = this
    // Occlude back edges. Include both passes in the displayed draw-call counter.
    if (view.mode === 'wire') {
      renderer.info.autoReset = false
      renderer.info.reset()
      scene.overrideMaterial = this.backing
      renderer.render(scene, rig.camera)
      scene.overrideMaterial = null
      renderer.autoClear = false
    }
    renderer.render(scene, rig.camera)
    renderer.autoClear = renderer.info.autoReset = true
    // The light effect and prop are absent on frame 1. Compile their materials
    // before playback so the first STEP key doesn't stall to build a shader.
    if (!this.prepared && view.mode === 'material') {
      for (const id of [18, 21]) renderer.compile(this.model.parts.get(id).carrier, rig.camera, scene)
      this.prepared = true
    }
    return renderer.info.render
  }

  selection(view) {
    if (!view.selected || view.solo || !this.model.parts.get(view.selected).carrier.visible) return null
    const { camera, width, height } = this.rig
    const projection = new Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse)
    const { min, max } = this.model.bounds(view.selected, projection)
    const x = (1 + min.x) * width / 2, y = (1 - max.y) * height / 2
    return { x, y, w: (max.x - min.x) * width / 2, h: (max.y - min.y) * height / 2 }
  }

  axes() {
    const inv = this.rig.camera.quaternion.clone().invert()
    return [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)].map(v => v.applyQuaternion(inv))
  }
}
