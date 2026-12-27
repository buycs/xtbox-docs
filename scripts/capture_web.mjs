#!/usr/bin/env node
/**
 * Web 端自动采图 + 敏感信息脱敏 + 抓取 DOM boundingBox 坐标脚本
 *
 * 用法：
 *   node scripts/capture_web.mjs --url http://192.168.1.50:8080
 *   node scripts/capture_web.mjs --url http://192.168.1.50:8080 --only 08-web-remote-home
 *
 * 输出：
 *   scripts/raw/<id>.png          （430x900 视口，deviceScaleFactor=2，860x1800 物理像素）
 *   scripts/raw/<id>.bounds.json  （每个 annotation 的物理像素坐标 [x1, y1, x2, y2]）
 */

import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __filename = fileURLToPath(import.meta.url)
const SCRIPT_DIR = path.dirname(__filename)
const SHOTS_JSON = path.join(SCRIPT_DIR, 'shots.json')
const RAW_DIR = path.join(SCRIPT_DIR, 'raw')
const DEVICE_SCALE = 2

function parseArgs(argv) {
  const args = { url: null, only: null }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--url' && i + 1 < argv.length) {
      args.url = argv[++i]
    } else if (a === '--only' && i + 1 < argv.length) {
      args.only = argv[++i]
    }
  }
  return args
}

async function loadPlaywright() {
  try {
    return await import('playwright')
  } catch {
    console.error('[错误] 当前环境未安装 playwright。')
    console.error('请执行以下最小安装命令后重试（建议在仓库根目录或独立工具目录安装）：')
    console.error('  npm.cmd install --no-save playwright')
    console.error('  npx.cmd playwright install chromium')
    process.exit(1)
  }
}

/**
 * 截屏前临时脱敏页面中的敏感展示信息（仅改动当前 DOM，不影响后端真实配置）
 */
async function sanitizePage(page) {
  return await page.evaluate(() => {
    const counters = { ip: 0, secret: 0, deviceId: 0, pin: 0 }

    const sanitizeText = (text) => {
      let out = text
      // 1. 局域网/公网 IPv4 地址（保留 127.0.0.1），同时脱敏 192.168.x.x 掩码写法
      out = out.replace(
        /\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b/g,
        () => {
          counters.ip++
          return '192.168.1.100'
        }
      )
      out = out.replace(
        /\b(?!127\.0\.0\.x\b)(?:\d{1,3}\.){3}x\b/gi,
        () => {
          counters.ip++
          return '192.168.1.x'
        }
      )
      // 2. URL 参数中的 token/key/secret/pin/pass
      out = out.replace(
        /([?&](?:token|key|secret|pwd|password|aes|k)=)([^&\s#]+)/gi,
        (_, prefix) => {
          counters.secret++
          return `${prefix}DEMO-KEY-REDACTED`
        }
      )
      out = out.replace(/([?&]pin=)(\d{4,6})/gi, (_, prefix) => {
        counters.pin++
        return `${prefix}1234`
      })
      // 3. 明确前缀的设备 ID / PIN 码
      out = out.replace(
        /(设备\s*ID\s*[:：]?\s*)([A-Za-z0-9_-]{6,})/gi,
        (_, prefix) => {
          counters.deviceId++
          return `${prefix}xunting-demo`
        }
      )
      out = out.replace(
        /(PIN\s*码?\s*[:：]?\s*)(\d{4,6})/gi,
        (_, prefix) => {
          counters.pin++
          return `${prefix}1234`
        }
      )
      // 4. 常见真实设备 ID 前缀（xt-xxxx / xunting-xxxx 非 demo）
      out = out.replace(
        /\b(?:xunting|xt)-(?!demo\b)[a-zA-Z0-9]{6,}\b/gi,
        () => {
          counters.deviceId++
          return 'xunting-demo'
        }
      )
      // 5. 长 hex / base64 密钥串（>= 32 字符，避免误伤中文与常规路径）
      out = out.replace(
        /(?<![A-Za-z0-9/_.-])[A-Fa-f0-9]{32,}(?![A-Za-z0-9/_.-])/g,
        () => {
          counters.secret++
          return 'DEMO-AES-KEY-REDACTED'
        }
      )
      return out
    }

    // 遍历所有文本节点
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    let node
    while ((node = walker.nextNode())) {
      const parent = node.parentElement
      if (!parent) continue
      const tag = parent.tagName
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue
      const orig = node.nodeValue
      if (!orig || !orig.trim()) continue
      const updated = sanitizeText(orig)
      if (updated !== orig) {
        node.nodeValue = updated
      }
    }

    // 脱敏表单输入框内容
    const inputs = document.querySelectorAll('input, textarea')
    for (const el of inputs) {
      const val = el.value || ''
      if (!val) continue
      const hint = [
        el.name,
        el.id,
        el.placeholder,
        el.getAttribute('aria-label'),
        el.closest('label')?.textContent || '',
      ]
        .join(' ')
        .toLowerCase()

      if (/(pin|校验码)/.test(hint) && /^\d{4,6}$/.test(val.trim())) {
        el.value = '1234'
        counters.pin++
      } else if (/(device|设备)/.test(hint) && /(id|号|标识)/.test(hint)) {
        el.value = 'xunting-demo'
        counters.deviceId++
      } else if (/(key|secret|aes|password|pwd|token|密钥|密码)/.test(hint)) {
        el.value = 'DEMO-AES-KEY-REDACTED'
        counters.secret++
      } else {
        const updated = sanitizeText(val)
        if (updated !== val) {
          el.value = updated
        }
      }
    }

    return counters
  })
}

async function prepareShotState(page, shotId) {
  // 等待前端框架（如 Alpine.js）渲染稳定
  await page.waitForTimeout(800)

  if (shotId === '08-web-remote-home') {
    const healthBtn = page.locator('.group button.row.health-row').first()
    if ((await healthBtn.count()) > 0) {
      const expanded = await healthBtn.getAttribute('aria-expanded')
      if (expanded !== 'true') {
        await healthBtn.click()
        await page.waitForTimeout(350)
      }
      // 展开折叠条后回到顶部，确保顶栏与曲目区完整可见
      await page.evaluate(() => window.scrollTo(0, 0))
      await page.waitForTimeout(200)
      console.log('  [动作] 已展开「设备体检」折叠条并回到顶部')
    } else {
      console.log('  [提示] 未找到 .group button.row.health-row，跳过自动展开')
    }
  } else if (shotId === '09-web-pairing-drawer') {
    const drawer = page.locator('.modal-backdrop[x-show="pairingOpen"]').first()
    const isDrawerVisible = (await drawer.count()) > 0 && (await drawer.isVisible())
    if (!isDrawerVisible) {
      const pill = page
        .locator('header.topbar button.conn-pill[aria-label="打开连接与配对"]')
        .first()
      if ((await pill.count()) > 0) {
        await pill.click()
        await page.waitForTimeout(400)
        console.log('  [动作] 已打开「连接与配对」抽屉')
      } else {
        console.log('  [警告] 未找到右上角连接状态胶囊')
      }
    }

    // 若配对表单默认折叠，点击「修改配置」或「扫码配对与线路」展开
    const saveBtn = page.getByText('保存并连接播放端', { exact: false }).first()
    const formVisible = (await saveBtn.count()) > 0 && (await saveBtn.isVisible())
    if (!formVisible) {
      for (const triggerText of ['修改配置', '扫码配对与线路']) {
        const trigger = page.getByText(triggerText, { exact: false }).first()
        if ((await trigger.count()) > 0 && (await trigger.isVisible())) {
          await trigger.click()
          await page.waitForTimeout(350)
          console.log(`  [动作] 已点击「${triggerText}」展开配对表单`)
          break
        }
      }
    }

    // 放宽抽屉最大高度并解除内部滚动限制，确保底部「保存并连接播放端」完整进入截图视口
    await page.addStyleTag({
      content: `
        .modal-backdrop[x-show="pairingOpen"],
        .modal-backdrop[x-show="pairingOpen"] > *,
        .modal-backdrop[x-show="pairingOpen"] .sheet,
        .modal-backdrop[x-show="pairingOpen"] .drawer,
        .modal-backdrop[x-show="pairingOpen"] .modal-body {
          max-height: none !important;
          overflow: visible !important;
        }
      `,
    })
    await page.waitForTimeout(250)

    // 动态校验底部按钮是否超出视口，超出则自动增高视口
    const needHeight = await page.evaluate(() => {
      const btns = Array.from(document.querySelectorAll('button, a'))
      const save = btns.find((el) => (el.textContent || '').includes('保存并连接播放端'))
      if (!save) return 0
      const rect = save.getBoundingClientRect()
      return Math.ceil(rect.bottom + 48)
    })
    const curVp = page.viewportSize()
    if (curVp && needHeight > curVp.height) {
      await page.setViewportSize({ width: curVp.width, height: needHeight })
      await page.waitForTimeout(250)
      console.log(`  [动作] 已自动扩展视口高度至 ${needHeight}px 以完整容纳底部按钮`)
    }
  }
}

async function resolveFirstVisibleBox(locator) {
  const count = await locator.count()
  for (let i = 0; i < count; i++) {
    const item = locator.nth(i)
    if (await item.isVisible()) {
      const box = await item.boundingBox()
      if (box && box.width > 1 && box.height > 1) {
        return box
      }
    }
  }
  return null
}

async function collectAnnotationBounds(page, shot) {
  const results = []
  for (const ann of shot.annotations || []) {
    let cssBox = null
    let matchedBy = null

    if (ann.match_type === 'css' && ann.selector) {
      cssBox = await resolveFirstVisibleBox(page.locator(ann.selector))
      if (cssBox) matchedBy = `css:${ann.selector}`
    } else if (ann.match_type === 'text' && ann.value) {
      cssBox = await resolveFirstVisibleBox(
        page.getByText(ann.value, { exact: true })
      )
      if (!cssBox) {
        cssBox = await resolveFirstVisibleBox(
          page.getByText(ann.value, { exact: false })
        )
      }
      if (cssBox) matchedBy = `text:${ann.value}`
    } else if (ann.match_type === 'text_any' && Array.isArray(ann.values)) {
      for (const v of ann.values) {
        cssBox = await resolveFirstVisibleBox(page.getByText(v, { exact: true }))
        if (!cssBox) {
          cssBox = await resolveFirstVisibleBox(
            page.getByText(v, { exact: false })
          )
        }
        if (cssBox) {
          matchedBy = `text_any:${v}`
          break
        }
      }
    }

    if (!cssBox) {
      console.warn(
        `  [未命中] ${shot.id} #${ann.index}「${ann.label}」（${ann.match_type}）`
      )
      results.push({
        index: ann.index,
        label: ann.label,
        matched: false,
        box: null,
        css_box: null,
      })
    } else {
      const pxBox = [
        Math.round(cssBox.x * DEVICE_SCALE),
        Math.round(cssBox.y * DEVICE_SCALE),
        Math.round((cssBox.x + cssBox.width) * DEVICE_SCALE),
        Math.round((cssBox.y + cssBox.height) * DEVICE_SCALE),
      ]
      console.log(
        `  [命中] #${ann.index}「${ann.label}」-> ${JSON.stringify(pxBox)} (${matchedBy})`
      )
      results.push({
        index: ann.index,
        label: ann.label,
        matched: true,
        matched_by: matchedBy,
        box: pxBox,
        css_box: [
          Math.round(cssBox.x),
          Math.round(cssBox.y),
          Math.round(cssBox.x + cssBox.width),
          Math.round(cssBox.y + cssBox.height),
        ],
      })
    }
  }
  return results
}

async function main() {
  const args = parseArgs(process.argv.slice(2))
  if (!args.url) {
    console.error('[错误] 请通过 --url 指定拾级远控 Web 地址，例如：')
    console.error('  node scripts/capture_web.mjs --url http://192.168.1.50:8080')
    process.exit(1)
  }

  const config = JSON.parse(fs.readFileSync(SHOTS_JSON, 'utf-8'))
  let webShots = (config.shots || []).filter((s) => s.platform === 'web')
  if (args.only) {
    webShots = webShots.filter((s) => s.id === args.only)
    if (webShots.length === 0) {
      console.error(`[错误] 未找到 Web 采图任务：${args.only}`)
      process.exit(1)
    }
  }

  fs.mkdirSync(RAW_DIR, { recursive: true })
  const { chromium } = await loadPlaywright()

  // 优先探测已下载的完整 Chrome for Testing，避免缺失 headless-shell 时启动失败
  const launchOpts = { headless: true }
  const localAppData = process.env.LOCALAPPDATA || ''
  const msPwDir = path.join(localAppData, 'ms-playwright')
  if (fs.existsSync(msPwDir)) {
    const dirs = fs.readdirSync(msPwDir).filter((d) => d.startsWith('chromium-')).sort().reverse()
    for (const d of dirs) {
      const exe = path.join(msPwDir, d, 'chrome-win64', 'chrome.exe')
      if (fs.existsSync(exe)) {
        launchOpts.executablePath = exe
        break
      }
    }
  }

  const browser = await chromium.launch(launchOpts)
  try {
    for (const shot of webShots) {
      const vp = shot.viewport || { width: 430, height: 900 }
      console.log(`\n[采图] ${shot.id} — ${shot.title} (${vp.width}x${vp.height} @${DEVICE_SCALE}x)`)

      const context = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        deviceScaleFactor: DEVICE_SCALE,
        isMobile: true,
        hasTouch: true,
        locale: 'zh-CN',
      })
      const page = await context.newPage()
      await page.goto(args.url, { waitUntil: 'domcontentloaded', timeout: 30000 })
      try {
        await page.waitForLoadState('networkidle', { timeout: 6000 })
      } catch {
        // 远控页可能存在长连接/轮询，允许忽略 networkidle 超时
      }

      await prepareShotState(page, shot.id)

      const redacted = await sanitizePage(page)
      console.log(
        `  [脱敏] IP:${redacted.ip} 设备ID:${redacted.deviceId} 密钥:${redacted.secret} PIN:${redacted.pin}`
      )

      const annotations = await collectAnnotationBounds(page, shot)
      const outPng = path.join(RAW_DIR, `${shot.id}.png`)
      const outJson = path.join(RAW_DIR, `${shot.id}.bounds.json`)

      await page.screenshot({ path: outPng, fullPage: false })
      fs.writeFileSync(
        outJson,
        JSON.stringify(
          {
            id: shot.id,
            url: args.url,
            viewport: vp,
            deviceScaleFactor: DEVICE_SCALE,
            annotations,
          },
          null,
          2
        ),
        'utf-8'
      )
      console.log(`  [OK] 已保存 ${path.basename(outPng)} 与 ${path.basename(outJson)}`)
      await context.close()
    }
  } finally {
    await browser.close()
  }

  console.log('\nWeb 端采图完成！下一步可运行：python scripts/annotate_and_preview.py')
}

main().catch((err) => {
  console.error('[异常]', err)
  process.exit(1)
})
