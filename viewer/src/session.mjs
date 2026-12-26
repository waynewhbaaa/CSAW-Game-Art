// V27 reviews the unchanged V26 exports. Frame numbers match Blender, starting at 1.
export const sources = {
  full: {
    label: '完整版', name: 'CSAW_26.glb', bytes: 76668004,
    sha: 'dc08b6e0b86492fe43508f08079fc4f5570109d2b37740059d7a6cd797e7a25d'
  },
  lite: {
    label: 'Lite', name: 'CSAW_26_Lite.glb', bytes: 60525140,
    sha: '91b5bd73739afed3aed6e1f524c6fdcba9e15746e39d650ef9226b1c76d03120'
  }
}

export async function checkSource(buffer, spec) {
  if (buffer.byteLength !== spec.bytes || new DataView(buffer).getUint32(0, true) !== 0x46546c67) {
    throw new Error(`请使用 26 版原件 ${spec.name}。文件不匹配或下载不完整。`)
  }
  if (globalThis.crypto?.subtle) {
    const digest = await crypto.subtle.digest('SHA-256', buffer)
    const sha = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('')
    if (sha !== spec.sha) throw new Error(spec.name + ' 未通过校验，请重新下载原件。')
  }
}

export const shots = [
  [1, '整体外观'], [37, '鼠尾与压板'], [90, '折叠枪托'], [160, '拉机柄与防尘盖'],
  [208, '快慢机与扳机'], [246, '单发演示'], [292, '切到全自动'], [322, '全自动演示'],
  [376, '换弹匣'], [438, '挂机释放片'], [467, '切回保险'], [490, '防尘盖复位'], [514, '俯视轮廓']
]
export const fps = 24
export const frames = 552
export const duration = frames * 1000 / fps
export const shotAt = frame => shots.findLastIndex(([start]) => start <= frame)
// STEP tracks use Float32 timestamps. An unrounded JS double can miss a key by one frame.
export const timeAt = frame => Math.fround((frame - 1) / fps)
export const frameAt = (ms, loop = false) =>
  Math.min(frames, 1 + Math.floor((loop ? ms % duration : ms) * fps / 1000 + 1e-9))

// Keep review state separate from the model so changing detail levels is lossless.
export class Review {
  frame = 1
  mode = 'material'
  light = 'studio'
  spread = 0
  selected = null
  focus = null
  solo = false
  hidden = new Set()

  visible(id) {
    return this.solo ? id === this.selected : !this.hidden.has(id)
  }

  select(id) {
    this.selected = id
    if (!id) this.solo = false
    if (id && !this.solo) this.hidden.delete(id)
    this.focus = this.solo ? id : null
  }

  focusPart(id) {
    this.selected = this.focus = id
    if (!this.solo) this.hidden.delete(id)
  }

  isolate() {
    this.solo = !!this.selected && !this.solo
    if (!this.solo && this.hidden.has(this.selected)) this.selected = null
    this.focus = this.solo ? this.selected : null
  }

  hide(id) {
    if (this.selected === id) this.select(null)
    this.hidden.add(id)
  }

  showAll() {
    this.solo = false
    this.focus = null
    this.hidden.clear()
  }
}
