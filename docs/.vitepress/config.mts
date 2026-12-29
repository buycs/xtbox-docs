import { defineConfig } from 'vitepress'

export default defineConfig({
  lang: 'zh-CN',
  title: '拾级伴学 · 使用手册',
  description: '拾级伴学多产品使用手册与操作指南，当前收录拾级伴听与拾级远控完整教程。',
  lastUpdated: true,
  cleanUrls: true,
  sitemap: {
    hostname: 'https://docs.xtbox.top'
  },
  head: [
    [
      'script',
      { id: 'sync-xtbox-theme' },
      `(() => {
        try {
          const m = document.cookie.match(/(?:^|;\\s*)xtbox_theme=([^;]+)/);
          const v = m ? decodeURIComponent(m[1]) : '';
          if (v === 'dark' || v === 'light') {
            try {
              localStorage.setItem('vitepress-theme-appearance', v);
            } catch (_) {}
            document.documentElement.classList.toggle('dark', v === 'dark');
          }
        } catch (_) {}
      })();`
    ],
    ['meta', { name: 'theme-color', content: '#3F6A58' }],
    ['meta', { name: 'viewport', content: 'width=device-width, initial-scale=1.0, viewport-fit=cover' }]
  ],
  themeConfig: {
    logo: '/logo.svg',
    siteTitle: '拾级伴学',
    // 点击左上角标题/Logo 在当前标签页无缝跳回主站
    logoLink: {
      link: 'https://xtbox.top/',
      target: '_self'
    },

    // 与主站 xtbox.top 对齐的 4 个四字居中导航；主站链接隐藏外链箭头，「进入拾级远控 ↗」在 Layout.vue 插槽中渲染
    nav: [
      { text: '拾级伴听', link: 'https://xtbox.top/listen', target: '_self', noIcon: true },
      { text: '下载中心', link: 'https://xtbox.top/download', target: '_self', noIcon: true },
      { text: '使用手册', link: '/', activeMatch: '^/' },
      { text: '支持项目', link: 'https://xtbox.top/sponsor', target: '_self', noIcon: true }
    ],

    // 按路径前缀独立配置侧边栏，后续新增其他产品互不干扰
    sidebar: {
      '/listen/': [
        {
          text: '拾级伴听 & 拾级远控',
          items: [
            { text: '5 分钟快速上手', link: '/listen/' },
            { text: '安装、权限与后台保活', link: '/listen/install-keepalive' },
            { text: '音频接入：本地 / 网盘 / OpenList', link: '/listen/library' },
            { text: '排课计划与定时熏听', link: '/listen/schedule' },
            { text: '拾级远控：局域网与外出配对', link: '/listen/remote' },
            { text: '常见问题、数据隐私与反馈', link: '/listen/faq' }
          ]
        }
      ]
    },

    outline: {
      level: [2, 3],
      label: '本页目录'
    },

    docFooter: {
      prev: '上一页',
      next: '下一页'
    },

    lastUpdated: {
      text: '最后更新于',
      formatOptions: {
        dateStyle: 'short',
        timeStyle: 'short'
      }
    },

    returnToTopLabel: '返回顶部',
    sidebarMenuLabel: '目录',
    darkModeSwitchLabel: '外观',
    lightModeSwitchTitle: '切换到浅色模式',
    darkModeSwitchTitle: '切换到深色模式',
    skipToContentLabel: '跳转到正文',
    langMenuLabel: '多语言',

    notFound: {
      title: '页面未找到',
      quote: '你访问的页面可能已移动或尚未创建。',
      linkLabel: '返回首页',
      linkText: '返回首页'
    },

    search: {
      provider: 'local',
      options: {
        translations: {
          button: {
            buttonText: '搜索',
            buttonAriaLabel: '搜索文档'
          },
          modal: {
            noResultsText: '无法找到相关结果',
            resetButtonTitle: '清除查询条件',
            displayDetails: '显示详细列表',
            backButtonTitle: '返回',
            footer: {
              selectText: '选择',
              navigateText: '切换',
              closeText: '关闭'
            }
          }
        }
      }
    },

    footer: {
      message: '拾级伴学 · 使用手册中心（docs.xtbox.top）',
      copyright: 'Copyright © 2026 xtbox.top'
    }
  }
})
