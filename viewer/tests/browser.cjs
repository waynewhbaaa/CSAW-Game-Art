// Optional browser acceptance check. Requires an existing Playwright + Chromium installation.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const http = require('node:http')
const path = require('node:path')
const fs = require('node:fs')
const { pathToFileURL } = require('node:url')
const root = path.resolve(__dirname, '../..')
const out = path.join(root, 'renders/live-checks')
const types = { html: 'text/html', css: 'text/css', js: 'text/javascript', glb: 'model/gltf-binary', webp: 'image/webp' }

// Hardware compositing can round gradient colors differently by a single level.
async function samePixels(page, a, b) {
  if (a.equals(b)) return true
  return page.evaluate(async sources => {
    const pixels = await Promise.all(sources.map(async source => {
      const image = new Image()
      image.src = 'data:image/png;base64,' + source
      await image.decode()
      const canvas = document.createElement('canvas')
      canvas.width = image.width
      canvas.height = image.height
      const ctx = canvas.getContext('2d')
      ctx.drawImage(image, 0, 0)
      return ctx.getImageData(0, 0, image.width, image.height).data
    }))
    const [left, right] = pixels
    if (left.length !== right.length) return false
    for (let i = 0; i < left.length; i++) if (Math.abs(left[i] - right[i]) > 1) return false
    return true
  }, [a.toString('base64'), b.toString('base64')])
}

const server = http.createServer((req, res) => {
  const key = req.url.split('?')[0]
  if (!/^\/(viewer\/(live\.(html|css|js)|parts\.webp)|images\/26-overview\.webp|models\/CSAW_26(_Lite)?\.glb)$/.test(key)) {
    return res.writeHead(404).end()
  }
  const file = path.join(root, key)
  res.writeHead(200, { 'Content-Type': types[key.split('.').pop()], 'Content-Length': fs.statSync(file).size })
  fs.createReadStream(file).pipe(res)
})

async function run() {
  fs.mkdirSync(out, { recursive: true })
  assert.ok(fs.existsSync(path.join(root, 'viewer/live.html')), 'missing V27 page')
  const channel = process.env.CSAW_BROWSER
  const browser = await chromium.launch(channel
    ? { channel, args: ['--enable-gpu'] }
    : { args: ['--enable-unsafe-swiftshader'] })
  try {
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
    const url = 'http://127.0.0.1:' + server.address().port + '/viewer/live.html'
    const errors = []
    const expectedErrors = new Map()
    const open = async (width, height, options = {}, address = url) => {
      const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'reduce', ...options })
      page.setDefaultTimeout(30000)
      page.on('pageerror', e => { console.error(e); errors.push(e.message) })
      page.on('console', m => {
        if (m.type() === 'error' && !expectedErrors.get(page)?.test(m.text())) {
          console.error(m.text())
          errors.push(m.text())
        }
      })
      await page.goto(address)
      return page
    }
    const ready = async (page, tier) => {
      try {
        await page.locator('body[data-ready="' + tier + '"]').waitFor({ timeout: 60000 })
      } catch (error) {
        console.log(await page.locator('body').innerText())
        await page.screenshot({ path: path.join(out, 'failed.png') })
        throw error
      }
    }
    const capture = async (page, name) => {
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))
      await page.screenshot({ path: path.join(out, name + '.png') })
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        document.documentElement.scrollHeight <= innerHeight), 'overflow ' + name)
    }

    const page = await open(1440, 900)
    await ready(page, 'full')
    const click = selector => page.click(selector)
    const checked = selector => page.getAttribute(selector, 'aria-pressed')
    const draws = async () => Number(await page.textContent('#draws'))
    const selection = id => '[data-part="' + id + '"]'
    const frame = async n => {
      await page.fill('#frame', String(n))
      await page.press('#frame', 'Enter')
      await flush(page)
      assert.equal(await page.inputValue('#timeline'), String(n))
    }
    // Locator screenshots also include overlapping DOM. Exclude toolbar hover and focus styles.
    const image = async () => page.locator('#canvas').screenshot({
      style: '#stage > :not(canvas) { visibility: hidden !important } #canvas { outline: none !important }'
    })
    const flush = p => p.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
    assert.equal(await page.locator('[data-part]').count(), 22)
    assert.equal(await page.locator('#shot option').count(), 13)
    assert.equal(await page.textContent('#triangles'), '757,873')
    assert.ok(parseFloat(await page.textContent('#load-time')) > 0)
    const fullDraws = await draws()
    assert.ok(fullDraws > 0)
    await capture(page, 'desktop')
    const initial = await image()
    await click('[data-part="4"] .part-name')
    await page.locator('#selection').waitFor()
    const rect = await page.locator('#selection').boundingBox()
    await click('#deselect')
    await page.mouse.click(rect.x + rect.width / 2, rect.y + rect.height / 2)
    assert.equal(await checked('[data-part="4"] .part-name'), 'true', 'pick actual 3D surface')
    await page.keyboard.press('h')
    await flush(page)
    assert.equal(await page.locator('[data-part="4"][data-hidden]').count(), 1)
    assert.ok((await draws()) < fullDraws)
    await click('#show-all')
    await click('#explode')
    await capture(page, 'exploded')
    assert.equal(await page.inputValue('#spread'), '100')
    assert.ok(!await samePixels(page, initial, await image()), 'explosion moved visible geometry')
    await click('#explode')
    await click('#home')
    await flush(page)
    assert.ok(await samePixels(page, initial, await image()), 'assembly returns to its initial pose')
    console.log('Full GLB, metadata, ray picking, visibility and assembly passed.')

    const viewport = await page.locator('#canvas').boundingBox()
    const drag = async button => {
      await page.mouse.move(viewport.x + 310, viewport.y + 310)
      await page.mouse.down({ button })
      await page.mouse.move(viewport.x + 410, viewport.y + 345, { steps: 4 })
      await page.mouse.up({ button })
      await flush(page)
    }
    await drag('left')
    const rotated = await image()
    assert.equal(await page.inputValue('#view'), 'free')
    assert.ok(!await samePixels(page, initial, rotated))
    assert.equal(await page.isVisible('#context'), false, 'drag must not select')
    await drag('right')
    const moved = await image()
    assert.ok(!await samePixels(page, rotated, moved))
    await page.mouse.wheel(0, -200)
    await flush(page)
    assert.ok(!await samePixels(page, moved, await image()))
    await click('#home')
    await page.fill('#search', '灯')
    assert.equal(await page.textContent('#count'), '1')
    await page.fill('#search', 'XX99')
    assert.ok(await page.isVisible('#no-results'))
    await page.fill('#search', '')
    await click('[data-part="1"] .part-name')
    await click('#focus')
    await flush(page)
    assert.ok((await page.locator('#selection').boundingBox()).width > 300)
    await click('#solo')
    assert.equal(await page.textContent('#part-size'), '113,026 面')
    await capture(page, 'isolated')
    const one = await draws()
    await click('[data-mode="wire"]')
    await capture(page, 'wire')
    assert.ok(await draws() > one, 'wireframe must include the occlusion pass')
    await click('[data-mode="normals"]')
    await capture(page, 'normals')
    await click('[data-mode="material"]')
    await page.selectOption('#light', 'rim')
    await capture(page, 'rim')
    await page.selectOption('#light', 'day')
    await page.selectOption('#light', 'studio')
    console.log('Orbit, right-drag, zoom, focus, search and render modes passed.')

    await page.setViewportSize({ width: 1100, height: 680 })
    for (let i = 1; i <= 22; ++i) {
      await click(selection(i) + ' .part-name')
      await flush(page)
      assert.equal(await checked(selection(i) + ' .part-name'), 'true')
      assert.equal(await page.locator('[data-part]:not([data-hidden])').count(), 1)
      assert.ok(!await page.isVisible('#empty') && await draws() > 0, 'isolated part ' + i)
      if (i === 18 || i === 21) {
        assert.equal(await page.inputValue('#frame'), i === 18 ? '49' : '258')
        const [first, end] = i === 18 ? [49, 76] : [255, 272]
        await frame(first - 1)
        assert.ok(await page.isVisible('#empty'))
        await frame(first)
        assert.ok(!await page.isVisible('#empty'))
        await frame(end - 1)
        assert.ok(!await page.isVisible('#empty'))
        await frame(end)
        assert.ok(await page.isVisible('#empty'))
        await click('#empty')
        await flush(page)
        assert.ok(!await page.isVisible('#empty'))
      }
    }
    await click('#deselect')
    await page.selectOption('#shot', '90')
    await click('#next')
    assert.equal(await page.inputValue('#frame'), '91')
    await click('#prev')
    assert.equal(await page.inputValue('#frame'), '90')
    await frame(405)
    await click('[data-part="4"] .part-name')
    await flush(page)
    const magazine = await page.locator('#selection').boundingBox()
    const slider = await page.locator('.explode').boundingBox()
    assert.ok(magazine.y + magazine.height - 9 < slider.y, 'entire animated part remains above the spread control')
    await click('#deselect')
    await frame(125)
    await capture(page, 'folded')
    await page.selectOption('#speed', '2')
    await click('#loop')
    await frame(540)
    await click('#play')
    await page.locator('#play[aria-pressed="false"]').waitFor()
    assert.equal(await page.inputValue('#frame'), '552')
    await click('#loop')
    await click('#play')
    await page.waitForFunction(() => Number(document.querySelector('#frame').value) > 5)
    await click('#help')
    assert.equal(await checked('#play'), 'false')
    await page.keyboard.press('Escape')
    await frame(549)
    await click('#play')
    await page.waitForFunction(() => Number(document.querySelector('#frame').value) < 100)
    await click('#loop')
    await flush(page)
    assert.equal(await checked('#play'), 'true', 'turning off loop finishes the current pass')
    await click('#play')
    await click('#loop')
    await page.selectOption('#speed', '1')
    console.log('All 22 isolated parts, STEP boundaries, shots, stepping, end and pause passed.')

    await frame(258)
    await click('[data-part="9"] .eye')
    await click('[data-part="8"] .part-name')
    await page.fill('#spread', '48')
    await page.selectOption('#light', 'rim')
    await page.selectOption('#view', 'left')
    await click('[data-mode="normals"]')
    await click('[data-tier="lite"]')
    await ready(page, 'lite')
    assert.equal(await page.textContent('#triangles'), '374,761')
    assert.equal(await page.inputValue('#frame'), '258')
    assert.equal(await page.inputValue('#spread'), '48')
    assert.equal(await page.inputValue('#view'), 'left')
    assert.equal(await page.inputValue('#light'), 'rim')
    assert.equal(await checked('[data-mode="normals"]'), 'true')
    assert.equal(await checked('[data-part="8"] .part-name'), 'true')
    assert.equal(await page.locator('[data-part="9"][data-hidden]').count(), 1)
    await click('#solo')
    await click('[data-tier="full"]')
    await ready(page, 'full')
    assert.equal(await checked('#solo'), 'true')
    await click('#deselect')
    await click('#show-all')
    await click('[data-mode="material"]')
    await page.selectOption('#light', 'studio')
    await click('#home')
    await click('#explode')
    await frame(1)
    const before = await image()
    await page.evaluate(() => {
      const ext = document.querySelector('#canvas').getContext('webgl2').getExtension('WEBGL_lose_context')
      ext.loseContext()
      window.recover = () => ext.restoreContext()
    })
    await page.locator('#gate').waitFor()
    await page.evaluate(() => window.recover())
    await ready(page, 'full')
    await flush(page)
    assert.ok(await samePixels(page, before, await image()), 'same pixels after WebGL recovery')
    await page.close()
    console.log('Full → Lite → Full state and WebGL context restoration passed.')
    const mobile = await open(390, 844, { hasTouch: true, isMobile: true, deviceScaleFactor: 2 })
    await ready(mobile, 'lite')
    assert.equal(await mobile.isVisible('#library'), false)
    await capture(mobile, 'portrait')
    await mobile.tap('#parts-toggle')
    await mobile.tap('[data-part="4"] .part-name')
    await mobile.tap('#solo')
    assert.equal(await mobile.getAttribute('#solo', 'aria-pressed'), 'true')
    await mobile.tap('#deselect')
    const touch = await mobile.context().newCDPSession(mobile)
    const send = (type, points) => touch.send('Input.dispatchTouchEvent', {
      type, touchPoints: points.map(([x, y], id) => ({ id, x, y }))
    })
    await send('touchStart', [[180, 300]])
    await send('touchMove', [[260, 370]])
    await send('touchEnd', [])
    await flush(mobile)
    assert.equal(await mobile.inputValue('#view'), 'free')
    assert.ok(!await mobile.isVisible('#context'), 'touch rotation must not pick a part')
    const snapshot = () => mobile.locator('#canvas').screenshot()
    const startImage = await snapshot()
    await send('touchStart', [[160, 300], [200, 360]])
    await send('touchMove', [[130, 280], [235, 405]])
    await send('touchEnd', [])
    await flush(mobile)
    assert.ok(!await samePixels(mobile, startImage, await snapshot()), 'pinch changed framing')
    await mobile.tap('#home')
    for (const [width, height] of [[320, 568], [568, 320], [844, 390], [1024, 768]]) {
      await mobile.setViewportSize({ width, height })
      await flush(mobile)
      await capture(mobile, 'view-' + width)
      assert.ok(await mobile.evaluate(() => {
        const boxes = [...document.querySelectorAll('.modes,.camera,.explode,.light,.left-tools')]
          .map(el => el.getBoundingClientRect())
        return boxes.every((a, i) => boxes.slice(i + 1).every(b =>
          a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top))
      }), 'tool collision at ' + width)
    }
    await mobile.close()
    console.log('Touch rotation, pinch, part drawer and responsive controls passed.')

    const local = await open(1200, 770, {}, pathToFileURL(path.join(root, 'viewer/live.html')).href)
    await local.locator('#choose').waitFor()
    await local.setInputFiles('#files', { name: 'bad.glb', mimeType: 'model/gltf-binary', buffer: Buffer.alloc(42) })
    await local.getByText('未找到匹配的模型').waitFor()
    await local.setInputFiles('#files', ['CSAW_26.glb', 'CSAW_26_Lite.glb'].map(n => path.join(root, 'models', n)))
    await ready(local, 'full')
    await local.click('[data-tier="lite"]')
    await ready(local, 'lite')
    await local.close()

    const missing = await open(960, 660, {}, 'about:blank')
    expectedErrors.set(missing, /404 \(Not Found\)/)
    await missing.route('**/models/*.glb', route => route.fulfill({ status: 404 }))
    await missing.goto(url)
    await missing.getByText('模型加载失败').waitFor()
    await missing.unroute('**/models/*.glb')
    await missing.click('#retry')
    await ready(missing, 'full')
    await missing.close()
    const noGL = await open(960, 660, {}, 'about:blank')
    expectedErrors.set(noGL, /Error creating WebGL context/)
    await noGL.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext
      HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
        return type === 'webgl2' ? null : original.call(this, type, ...rest)
      }
    })
    await noGL.goto(url)
    await noGL.getByText('当前环境无法启动 WebGL 2').waitFor()
    assert.ok(await noGL.isVisible('#still'))
    await capture(noGL, 'fallback')
    await noGL.close()
    console.log('File picker, invalid input, missing GLB, retry and WebGL fallback passed.')

    if (process.argv[2]) {
      const kit = await open(1280, 800, {}, 'about:blank')
      const external = []
      kit.on('request', r => { if (/^https?:/.test(r.url())) external.push(r.url()) })
      await kit.context().setOffline(true)
      await kit.goto(pathToFileURL(path.resolve(process.argv[2])).href)
      await ready(kit, 'full')
      await kit.click('[data-tier="lite"]')
      await ready(kit, 'lite')
      await kit.click('#explode')
      await capture(kit, 'offline')
      assert.deepEqual(external, [])
      await kit.close()
      console.log('Offline kit opened both tiers without HTTP requests.')
    }
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
    server.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
