<template>
  <div class="dashboard">
    <div class="d-flex align-center flex-wrap ga-3 mb-5">
      <v-btn color="primary" prepend-icon="mdi-play-circle" :disabled="!clients.some(canRun)"
             @click="run()">执行全部已启用客户</v-btn>
      <v-btn color="primary" variant="tonal" prepend-icon="mdi-plus" @click="addDialog = true">添加客户</v-btn>
      <v-checkbox v-model="testMode" color="primary" density="compact" hide-details
                  label="测试模式（不发送）" />
      <v-spacer />
      <v-btn variant="text" prepend-icon="mdi-refresh" @click="fetchClients">刷新名单</v-btn>
    </div>

    <v-card rounded="xl" class="border mb-6" elevation="1">
      <v-data-table :headers="headers" :items="clients" :items-per-page="10" no-data-text="暂无客户，请先添加客户">
        <template #item.status="{ item }">
          <v-switch color="primary" density="compact" hide-details :model-value="item.status === 'active'"
                    :aria-label="'启用客户 ' + item.id" :disabled="saving"
                    @update:model-value="toggle(item, !!$event)" />
        </template>
        <template #item.friends="{ item }">
          <div class="d-flex flex-wrap ga-2 py-2">
            <v-chip v-for="name in item.friends" :key="name" size="small"
                    :color="isEnabled(item, name) ? 'primary' : 'default'"
                    :prepend-icon="isEnabled(item, name) ? 'mdi-check-circle' : 'mdi-pause-circle-outline'"
                    :aria-pressed="isEnabled(item, name)" :disabled="saving"
                    @click="toggle(item, !isEnabled(item, name), name)">{{ name }}</v-chip>
            <span v-if="!item.friends.length" class="text-medium-emphasis">暂无好友</span>
          </div>
        </template>
        <template #item.actions="{ item }">
          <v-btn size="small" color="primary" variant="tonal" :disabled="!canRun(item)" @click="run(item)">执行</v-btn>
          <v-btn size="small" color="error" variant="text" @click="remove(item)">移除</v-btn>
        </template>
      </v-data-table>
      <v-divider />
      <p class="pa-4 text-body-2 text-medium-emphasis">点击好友昵称即可单独启用或暂停。暂停客户会保留好友设置。请在桌面端扫码登录，切换窗口后刷新名单。</p>
    </v-card>

    <v-card rounded="xl" class="border" elevation="1">
      <v-card-title class="d-flex align-center px-5 py-3">
        运行日志
        <v-spacer />
        <v-btn prepend-icon="mdi-refresh" variant="text" size="small" @click="fetchLogs">刷新日志</v-btn>
      </v-card-title>
      <pre class="logs pa-5" ref="logContainer">{{ logs }}</pre>
    </v-card>

    <v-dialog v-model="addDialog" max-width="460">
      <v-card title="添加客户">
        <v-card-text>
          <v-text-field v-model.trim="draft.cid" label="客户编号" maxlength="64" variant="outlined" autofocus />
          <v-text-field v-model.trim="draft.alias" label="备注名" variant="outlined" />
          <v-textarea v-model="draft.names" label="好友名单（每行一个完整昵称）" variant="outlined" rows="4" />
          <p class="text-body-2">新客户默认暂停。请先在桌面端扫码登录，再启用该客户。</p>
        </v-card-text>
        <v-card-actions>
          <v-btn @click="addDialog = false">取消</v-btn>
          <v-btn color="primary" variant="flat" :disabled="saving || !draft.cid || !draft.alias" @click="add">保存</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
    <v-snackbar v-model="message.show" :color="message.color">{{ message.text }}</v-snackbar>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick } from 'vue'
import axios from 'axios'

type Client = { id: string, alias: string, status: string, friends: string[], disabled_friends: string[] }
const clients = ref<Client[]>([])
const testMode = ref(true)
const saving = ref(false)
const addDialog = ref(false)
const draft = ref({ cid: '', alias: '', names: '' })
const logs = ref('')
const logContainer = ref<HTMLElement | null>(null)
const message = ref({ show: false, text: '', color: 'success' })
let timer: number | undefined
const headers = [
  { title: '客户编号', key: 'id' }, { title: '备注名', key: 'alias' },
  { title: '启用客户', key: 'status' }, { title: '已启用 / 总数', key: 'count', sortable: false },
  { title: '好友名单', key: 'friends', sortable: false }, { title: '操作', key: 'actions', sortable: false },
]
const isEnabled = (client: Client, name: string) => !client.disabled_friends.includes(name)
const canRun = (client: Client) => client.status === 'active' && client.friends.some(n => isEnabled(client, n))
const notify = (text: string, color = 'success') => { message.value = { show: true, text, color } }
const report = (error: unknown) => {
  const detail = axios.isAxiosError(error) && error.response?.data?.detail
  notify(typeof detail === 'string' ? detail : '操作失败，请检查本地服务。', 'error')
}
async function fetchClients() {
  try {
    const res = await axios.get<Record<string, Partial<Client>>>('/api/clients')
    const names = (list: string[] = []) => [...new Set(list.map(n => n.trim()).filter(Boolean))]
    clients.value = Object.entries(res.data).map(([id, record]) => {
      const client = { id, alias: record.alias ?? id, status: record.status ?? 'inactive',
        friends: names(record.friends), disabled_friends: names(record.disabled_friends) }
      return { ...client, count: client.friends.filter(n => isEnabled(client, n)).length + ' / ' + client.friends.length }
    })
  } catch (error) { report(error) }
}
async function fetchLogs() {
  try {
    const res = await axios.get('/api/logs')
    if (logs.value === (res.data.logs || "暂无日志")) return
    logs.value = res.data.logs || '暂无日志'
    await nextTick()
    if (logContainer.value) logContainer.value.scrollTop = logContainer.value.scrollHeight
  } catch { logs.value = '无法获取日志，请检查本地服务。' }
}
async function save(action: () => Promise<unknown>) {
  if (saving.value) return
  saving.value = true
  try { await action() } catch (error) { report(error) }
  finally { await fetchClients(); saving.value = false }
}
const endpoint = (client: Client) => '/api/clients/' + encodeURIComponent(client.id)
function toggle(client: Client, enabled: boolean, friend?: string) {
  return save(() => axios.patch(endpoint(client), { enabled, friend }))
}
function add() {
  return save(async () => {
    const { cid, alias, names } = draft.value
    await axios.post('/api/clients', { cid, alias, friends: names.split('\n') })
    addDialog.value = false
    draft.value = { cid: '', alias: '', names: '' }
    notify('已添加客户，请先在桌面端扫码登录。')
  })
}
function remove(client: Client) {
  if (window.confirm('从名单移除客户「' + client.alias + '」？登录目录会保留。')) {
    return save(() => axios.delete(endpoint(client), { data: {} }))
  }
}
async function run(client?: Client) {
  if (!testMode.value && !window.confirm('将发送真实消息，请确认已核对客户和好友开关。')) return
  try {
    await axios.post('/api/run', { cid: client?.id, test_mode: testMode.value })
    notify('任务已启动，请查看运行日志。')
  } catch (error) { report(error) }
}
onMounted(() => {
  fetchClients()
  fetchLogs()
  timer = window.setInterval(fetchLogs, 3000)
  window.addEventListener('focus', fetchClients)
})
onUnmounted(() => {
  window.clearInterval(timer)
  window.removeEventListener('focus', fetchClients)
})
</script>
