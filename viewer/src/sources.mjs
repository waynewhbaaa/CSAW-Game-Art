import { sources } from './session.mjs'

export const local = location.protocol === 'file:'
export const packed = document.documentElement.hasAttribute('data-packed')
const files = new Map()

export function rememberFiles(list, preferred) {
  const chosen = new Map()
  for (const file of list) {
    const tier = Object.keys(sources).find(key => sources[key].bytes === file.size)
    if (tier) chosen.set(tier, file)
  }
  if (!chosen.size) throw new Error('请选择 models 中的 CSAW_26.glb 或 CSAW_26_Lite.glb。')
  for (const [key, file] of chosen) files.set(key, file)
  return chosen.has(preferred) ? preferred : chosen.keys().next().value
}

export function canLoad(tier) {
  return files.has(tier) || packed || !local
}

export function forgetFile(tier) {
  files.delete(tier)
}

// Only the optional offline kit has adjacent scripts with base64 chunks. Read one
// tier on demand, without embedding both models in the tracked application bundle.
function unpack(spec, progress) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    const bytes = new Uint8Array(spec.bytes)
    let offset = 0
    window.csawChunk = chunk => {
      const raw = atob(chunk)
      for (let i = 0; i < raw.length; i++) bytes[offset++] = raw.charCodeAt(i)
      progress(offset, spec.bytes)
    }
    const finish = ok => {
      delete window.csawChunk
      script.remove()
      if (ok && offset === spec.bytes) resolve(bytes.buffer)
      else reject(new Error('离线包不完整，请解压整个文件夹或选择 GLB 原件。'))
    }
    script.src = '../models/' + spec.name + '.js'
    script.onload = () => finish(true)
    script.onerror = () => finish(false)
    document.head.append(script)
  })
}

export async function readModel(tier, progress) {
  const file = files.get(tier), spec = sources[tier]
  if (file) return file.arrayBuffer()
  if (packed) return unpack(spec, progress)
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('GET', '../models/' + spec.name)
    request.responseType = 'arraybuffer'
    request.timeout = 120000
    const fail = () => reject(new Error(`未能读取 models/${spec.name}，请检查文件或选择本地模型。`))
    request.onerror = request.ontimeout = fail
    request.onload = () => request.status === 200 ? resolve(request.response) : fail()
    request.onprogress = e => progress(e.loaded, spec.bytes)
    request.send()
  })
}
