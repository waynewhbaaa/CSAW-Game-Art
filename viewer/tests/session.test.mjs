import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { shots, shotAt, frameAt, timeAt, sources, checkSource, Review } from '../src/session.mjs'

test('13 shot boundaries use Blender frame numbers from the shot sheet', () => {
  const sheet = readFileSync(new URL('../../docs/modules.md', import.meta.url), 'utf8')
  const rows = [...sheet.matchAll(/^\| \d\d \| (\d+)–(\d+) \| (.+) \|/gm)]
  assert.equal(rows.length, 13)
  assert.equal(shots.length, rows.length)
  for (const [index, [, start, end, label]] of rows.entries()) {
    assert.deepEqual(shots[index], [+start, label])
    for (let i = +start; i <= +end; ++i) assert.equal(shotAt(i), index)
  }
})

test('24 fps playback includes the last frame for one tick and never seeks past it', () => {
  assert.equal(frameAt(0), 1)
  assert.equal(frameAt(1000), 25)
  assert.equal(frameAt(22999), 552)
  assert.equal(frameAt(23000), 552)
  assert.equal(frameAt(23000, true), 1)
  assert.equal(frameAt(46500, true), 13)
  assert.equal(timeAt(1), 0)
  assert.equal(timeAt(552), Math.fround(551 / 24))
})

for (const [tier, spec] of Object.entries(sources)) {
  test(tier + ' uses the shipped embedded GLB, including exact STEP key times', async () => {
    const data = readFileSync(new URL('../../models/' + spec.name, import.meta.url))
    assert.equal(data.length, spec.bytes)
    assert.equal(createHash('sha256').update(data).digest('hex'), spec.sha)
    await checkSource(data.buffer, spec)
    const end = data.readUInt32LE(12) + 20
    const gltf = JSON.parse(data.toString('utf8', 20, end))
    const animation = gltf.animations[0]
    assert.equal(animation.channels.length, 16)
    const parts = gltf.nodes.filter(n => n.extras?.moduleIndex > 0)
    assert.deepEqual(parts.map(p => p.extras.moduleIndex), Array.from({ length: 22 }, (_, i) => i + 1))
    const paths = []
    for (const channel of animation.channels) {
      const { target, sampler } = channel
      const track = animation.samplers[sampler]
      paths.push([gltf.nodes[target.node].extras.moduleIndex, target.path])
      const input = gltf.accessors[track.input]
      const start = end + 8 + (gltf.bufferViews[input.bufferView].byteOffset || 0) + (input.byteOffset || 0)
      assert.equal(input.count, 552)
      assert.equal(gltf.accessors[track.output].count, 552)
      for (let i = 0; i < 552; i++) assert.equal(timeAt(i + 1), data.readFloatLE(start + i * 4))
    }
    assert.deepEqual(paths.filter(p => p[1] === 'scale'), [[18, 'scale'], [21, 'scale']])
  })
}

test('incorrect sizes and wrong-tier files are rejected before parsing', async () => {
  await assert.rejects(checkSource(new ArrayBuffer(32), sources.full), /26/)
  const bytes = readFileSync(new URL('../../models/' + sources.lite.name, import.meta.url))
  await assert.rejects(checkSource(bytes.buffer, sources.full), /26/)
  bytes[bytes.length - 2] ^= 1
  await assert.rejects(checkSource(bytes.buffer, sources.lite), /校验/)
})

test('isolation is temporary, independent of the manual visibility mask', () => {
  const view = new Review()
  view.hide(9)
  view.select(8)
  view.isolate()
  assert.equal(view.visible(8), true)
  assert.equal(view.visible(4), false)
  view.select(12)
  assert.equal(view.visible(12), true)
  assert.equal(view.visible(8), false)
  view.isolate()
  assert.equal(view.visible(4), true)
  assert.equal(view.visible(9), false)
  view.showAll()
  assert.equal(view.visible(9), true)
})

test('hiding the focused part never traps the camera in a blank solo view', () => {
  const view = new Review()
  view.select(5)
  view.isolate()
  view.hide(5)
  assert.equal(view.focus, null)
  assert.equal(view.solo, false)
  assert.equal(view.visible(5), false)
  assert.equal(view.visible(6), true)
  view.focusPart(5)
  assert.equal(view.visible(5), true)
  assert.equal(view.focus, 5)
  view.select(null)
  assert.equal(view.focus, null)
})

test('leaving isolation restores the mask and clears any now-hidden selection', () => {
  const view = new Review()
  view.hide(9)
  view.select(4)
  view.isolate()
  view.select(9)
  assert.equal(view.visible(9), true)
  view.isolate()
  assert.equal(view.visible(9), false)
  assert.equal(view.selected, null)
  assert.equal(view.focus, null)
})
