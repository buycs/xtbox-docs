<script setup lang="ts">
import DefaultTheme from 'vitepress/theme'
import { useData } from 'vitepress'
import { onBeforeUnmount, onMounted, provide } from 'vue'

const { isDark } = useData()

const THEME_COOKIE_KEY = 'xtbox_theme'
const VP_STORAGE_KEY = 'vitepress-theme-appearance'

function readThemeCookie(): 'dark' | 'light' | null {
  try {
    const match = document.cookie.match(/(?:^|;\s*)xtbox_theme=([^;]+)/)
    const val = match ? decodeURIComponent(match[1]) : null
    return val === 'dark' || val === 'light' ? val : null
  } catch {
    return null
  }
}

function writeThemeCookie(dark: boolean) {
  try {
    const val = dark ? 'dark' : 'light'
    const isXtbox = /(^|\.)xtbox\.top$/i.test(window.location.hostname)
    const domainAttr = isXtbox ? '; domain=.xtbox.top' : ''
    document.cookie = `${THEME_COOKIE_KEY}=${val}; path=/; max-age=31536000; SameSite=Lax${domainAttr}`
  } catch {
    // 忽略隐私模式或受限环境下的 Cookie 写入异常
  }
}

function toggleTheme() {
  const next = !isDark.value
  isDark.value = next
  writeThemeCookie(next)
}

// 接管 VitePress 原生切换逻辑，确保移动端抽屉内的外观开关同样回写跨站 Cookie
provide('toggle-appearance', toggleTheme)

function syncFromCookie() {
  const cookieTheme = readThemeCookie()
  if (!cookieTheme) return
  const nextDark = cookieTheme === 'dark'
  if (isDark.value !== nextDark) {
    isDark.value = nextDark
  }
  document.documentElement.classList.toggle('dark', nextDark)
  try {
    localStorage.setItem(VP_STORAGE_KEY, cookieTheme)
  } catch {
    // 忽略隐私模式下的 localStorage 写入异常
  }
}

function handleVisibilityChange() {
  if (document.visibilityState === 'visible') {
    syncFromCookie()
  }
}

onMounted(() => {
  window.addEventListener('pageshow', syncFromCookie)
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onBeforeUnmount(() => {
  window.removeEventListener('pageshow', syncFromCookie)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<template>
  <DefaultTheme.Layout>
    <template #nav-bar-content-after>
      <div class="xt-nav-actions">
        <button
          type="button"
          class="xt-theme-toggle"
          :aria-label="isDark ? '切换为浅色模式' : '切换为深色模式'"
          :aria-pressed="isDark"
          title="切换浅色 / 深色模式"
          @click="toggleTheme"
        >
          <svg class="xt-icon-moon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M20.2 14.3A8.2 8.2 0 1 1 9.7 3.8a6.6 6.6 0 0 0 10.5 10.5Z"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
          <svg class="xt-icon-sun" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <circle cx="12" cy="12" r="4" stroke="currentColor" stroke-width="1.8" />
            <path
              d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
            />
          </svg>
        </button>
        <a
          class="xt-nav-cta"
          href="https://listen.xtbox.top"
          target="_blank"
          rel="noopener noreferrer"
        >
          进入拾级远控 ↗
        </a>
      </div>
    </template>

    <template #nav-screen-content-after>
      <div class="xt-screen-cta-wrap">
        <a
          class="xt-screen-cta"
          href="https://listen.xtbox.top"
          target="_blank"
          rel="noopener noreferrer"
        >
          进入拾级远控 ↗
        </a>
      </div>
    </template>
  </DefaultTheme.Layout>
</template>
