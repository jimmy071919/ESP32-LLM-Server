import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import Vue from 'vue/dist/vue.common.js'
import { compileToFunctions } from 'vue-template-compiler'
import { extractResources, messageParts } from '../src/utils/assistantWorkbenchUtils.mjs'

const source = readFileSync('src/views/AssistantWorkbench.vue', 'utf8')
const template = source.match(/<details>[\s\S]*?<\/details>/)[0]

function render(content) {
  const message = { content, createdAt: 123, resources: extractResources([{ content }]) }
  return new Vue({
    ...compileToFunctions(template),
    data: () => ({ message }),
    methods: { messageParts, formatTime: () => '時間', partClass: part => part.type === 'tool_result' ? 'tool-result' : '', copyPath() {} }
  }).$mount()
}

describe('query details', () => {
  it('renders stored tool output as text and links only its own safe sources and files', () => {
    const vm = render(JSON.stringify([{ type: 'tool_result', text: '<img src=x onerror=alert(1)> 結果 https://news.example/a https://files.example/report.pdf javascript:alert(1)' }]))
    expect(vm.$el.textContent).toContain('結果')
    expect(vm.$el.textContent).toContain('<img src=x onerror=alert(1)>')
    expect(vm.$el.querySelector('img')).toBeNull()
    expect([...vm.$el.querySelectorAll('a')].map(a => a.href)).toEqual(['https://news.example/a', 'https://files.example/report.pdf'])
    expect([...vm.$el.querySelectorAll('a')].every(a => a.rel === 'noopener noreferrer')).toBe(true)
    expect(vm.$el.querySelector('.tool-result')).not.toBeNull()
    vm.$destroy()
  })

  it('shows a no-source explanation without hiding the result or making local paths links', () => {
    const vm = render(JSON.stringify([{ type: 'tool_result', text: '找到資料 /home/user/result.pdf' }]))
    expect(vm.$el.textContent).toContain('找到資料')
    expect(vm.$el.textContent).toContain('沒有可開啟的網頁來源')
    expect(vm.$el.textContent).toContain('本機路徑')
    expect(vm.$el.querySelectorAll('a')).toHaveLength(0)
    vm.$destroy()
  })
})

// Exercise the saved device-history branch, not only the live web-chat tool card.
describe('device history query details', () => {
  it('renders type 2 query answers and keeps their sources on the originating message', () => {
    const historyTemplate = source.match(/<article\s+v-for="\(message, index\) in messagesWithResources"[\s\S]*?<\/article>/g)[1]
    const messagesWithResources = [
      { id: 1, chatType: 2, createdAt: 123, content: '詳細結果 https://first.example/news' },
      { id: 2, chatType: 2, createdAt: 124, content: '另一筆 https://second.example/report.pdf' },
      { id: 3, chatType: 3, createdAt: 125, content: JSON.stringify([{ type: 'tool_result', text: '工具輸出 https://tool.example/source' }]) }
    ].map(message => ({ ...message, resources: extractResources([message]) }))
    const vm = new Vue({
      ...compileToFunctions(`<div>${historyTemplate}</div>`),
      data: () => ({ messagesWithResources, selectedAgent: { agentName: '小智' } }),
      methods: { messageParts, formatTime: () => '時間', messageClass: () => '', partClass: part => part.type === 'tool_result' ? 'tool-result' : '', copyPath() {} }
    }).$mount()
    const rows = vm.$el.querySelectorAll('article')
    expect(rows).toHaveLength(3)
    expect(rows[0].textContent).toContain('詳細結果')
    expect([...rows[0].querySelectorAll('a')].map(a => a.href)).toEqual(['https://first.example/news'])
    expect([...rows[1].querySelectorAll('a')].map(a => a.href)).toEqual(['https://second.example/report.pdf'])
    expect(rows[2].textContent).toContain('工具輸出')
    expect([...rows[2].querySelectorAll('a')].map(a => a.href)).toEqual(['https://tool.example/source'])
    vm.$destroy()
  })
})
