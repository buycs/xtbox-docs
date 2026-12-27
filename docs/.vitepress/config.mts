import { defineConfig } from 'vitepress'

export default defineConfig({
  lang: 'zh-CN',
  title: 'XTBox 文档中心',
  description: 'XTBox 多产品使用指南与操作手册，涵盖拾级伴听与拾级远控等工具。',
  lastUpdated: true,
  cleanUrls: true,
  sitemap: {
    hostname: 'https://docs.xtbox.top'
  },
  head: [
    ['meta', { name: 'theme-color', content: '#2D6A57' }],
    ['meta', { name: 'viewport', content: 'width=device-width, initial-scale=1.0, viewport-fit=cover' }]
  ],
  themeConfig: {
    siteTitle: 'XTBox 文档',

    nav: [
      { text: '首页', link: '/' },
      { text: '拾级伴听与远控', link: '/listen/', activeMatch: '/listen/' },
      { text: '打开拾级远控', link: 'https://listen.xtbox.top' },
      { text: '主站', link: 'https://xtbox.top' },
      { text: '支持项目', link: '/sponsor' },
      { text: 'GitHub', link: 'https://github.com/buycs/listen' }
    ],

    // 按路径前缀独立配置侧边栏，后续新增其他产品互不干扰
    sidebar: {
      '/listen/': [
        {
          text: '拾级伴听 & 拾级远控',
          items: [
            { text: '5 分钟快速上手', link: '/listen/' },
            { text: '下载与安装', link: '/listen/download' },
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
            buttonText: '搜索文档',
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
      message: 'XTBox 多产品使用指南 · docs.xtbox.top',
      copyright: 'Copyright © 2026 xtbox.top'
    }
  }
})
