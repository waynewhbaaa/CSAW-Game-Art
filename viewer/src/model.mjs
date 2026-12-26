import {
  AnimationMixer, Box3, DoubleSide, Group, LoadingManager, LoopOnce, Matrix4, MeshBasicMaterial,
  MeshNormalMaterial, Raycaster, Vector3
} from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { checkSource, frames, timeAt } from './session.mjs'

// Display offsets in the model's coordinate system. Keep pivots and authored keys untouched.
const offsets = [
  null, [0, 1.24, 0], [0, .3, 0], [0, -.47, 0], [-.8, -1.45, .1],
  [1, -1.28, 0], [-1.8, 0, 0], [2.27, 0, 0], [-2.82, 0, 0],
  [-4.23, 0, 0], [-1.94, 1.09, .14], [1.24, 1.05, 0], [-.8, -.23, 1.16],
  [-.54, -.57, -1.3], [.93, .06, 0], [-2.04, -.78, 0], [-1, .47, -.57],
  [-1.03, 1.33, -.46], [-2.04, 1.94, 0], [.21, -1.46, .03], [-.62, -.05, -.91],
  [-1, -.45, -1.64], [1.04, -.57, -.94]
]

function releaseScene(scene) {
  const geometries = new Set(), materials = new Set(), textures = new Set(), bitmaps = new Set()
  scene.traverse(obj => {
    if (!obj.isMesh) return
    geometries.add(obj.geometry)
    materials.add(obj.material)
  })
  for (const material of materials) {
    for (const value of Object.values(material)) if (value?.isTexture) textures.add(value)
    material.dispose()
  }
  for (const geometry of geometries) geometry.dispose()
  for (const texture of textures) {
    bitmaps.add(texture.source.data)
    texture.dispose()
  }
  for (const bitmap of bitmaps) bitmap?.close?.()
}

export async function parseModel(bytes, spec) {
  await checkSource(bytes, spec)
  const manager = new LoadingManager()
  manager.setURLModifier(url => {
    if (!url.startsWith('blob:')) throw new Error('只支持内嵌贴图的 26 版模型。')
    return url
  })
  const gltf = await new GLTFLoader(manager).parseAsync(bytes, '')
  try {
    return new Model(gltf)
  } catch (error) {
    releaseScene(gltf.scene)
    throw error
  }
}

class Model {
  parts = new Map()
  meshes = []
  triangles = 0
  raycaster = new Raycaster()

  constructor({ scene, animations }) {
    this.scene = scene
    const root = scene.children[0], clip = animations[0]
    if (root?.children.length !== 22 || clip?.tracks.length !== 16 || clip.duration !== timeAt(frames)) {
      throw new Error('模型缺少 26 版的部件或动画轨道。')
    }
    for (const pivot of [...root.children]) {
      const { moduleIndex: id, label } = pivot.userData
      if (!offsets[id] || this.parts.has(id) || !label) throw new Error('无法识别部件编号。')
      const carrier = new Group()
      root.add(carrier)
      carrier.add(pivot)
      const part = { id, label, pivot, carrier, offset: new Vector3(...offsets[id]), meshes: [], triangles: 0 }
      this.parts.set(id, part)
      pivot.traverse(mesh => {
        if (!mesh.isMesh) return
        if (mesh.material.map && !mesh.material.map.image) throw new Error('材质贴图解码失败。')
        const geometry = mesh.geometry
        if (!geometry.boundingBox) geometry.computeBoundingBox()
        const triangles = (geometry.index || geometry.attributes.position).count / 3
        part.triangles += triangles
        this.triangles += triangles
        mesh.userData.part = id
        this.meshes.push({ mesh, material: mesh.material })
        part.meshes.push(mesh)
      })
    }
    this.mixer = new AnimationMixer(scene)
    this.action = this.mixer.clipAction(clip).setLoop(LoopOnce, 1).play()
    this.action.paused = this.action.clampWhenFinished = true
    this.diagnostics = {
      wire: new MeshBasicMaterial({ color: 0x12413a, wireframe: true, side: DoubleSide,
        transparent: true, opacity: .58, forceSinglePass: true, toneMapped: false }),
      normals: new MeshNormalMaterial({ side: DoubleSide })
    }
  }

  apply(view) {
    if (view.frame !== this.frame) {
      this.action.time = timeAt(view.frame)
      this.mixer.update(0)
      this.frame = view.frame
    }
    if (view.mode !== this.mode) {
      for (const { mesh, material } of this.meshes) mesh.material = this.diagnostics[view.mode] || material
      this.mode = view.mode
    }
    for (const part of this.parts.values()) {
      part.active = part.pivot.scale.x > .001
      part.carrier.visible = view.visible(part.id) && part.active
      part.carrier.position.copy(part.offset).multiplyScalar(view.spread / 100)
    }
    this.scene.updateMatrixWorld()
  }

  // Project individual primitive bounds instead of projecting the entire model's AABB.
  // This keeps an oblique or portrait framing tight while avoiding per-vertex CPU reads.
  bounds(id, basis) {
    const box = new Box3(), temp = new Box3(), matrix = new Matrix4()
    for (const part of this.parts.values()) {
      if (id ? part.id !== id : !part.carrier.visible) continue
      for (const mesh of part.meshes) {
        temp.copy(mesh.geometry.boundingBox).applyMatrix4(matrix.multiplyMatrices(basis, mesh.matrixWorld))
        box.union(temp)
      }
    }
    return box
  }

  pick(pointer, camera) {
    this.raycaster.setFromCamera(pointer, camera)
    const visible = []
    for (const part of this.parts.values()) if (part.carrier.visible) visible.push(...part.meshes)
    return this.raycaster.intersectObjects(visible, false)[0]?.object.userData.part ?? null
  }

  dispose() {
    this.scene.removeFromParent()
    this.mixer.stopAllAction()
    this.mixer.uncacheRoot(this.scene)
    for (const { mesh, material } of this.meshes) mesh.material = material
    for (const material of Object.values(this.diagnostics)) material.dispose()
    releaseScene(this.scene)
  }
}
