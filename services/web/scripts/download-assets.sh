// Скачивает картинки и иконки из Figma-макета в public/assets.
// Ссылки временные (живут ~7 дней с 21.10.2026) — при истечении их нужно
// заново получить из Figma (Dev Mode → Assets) или через Figma MCP.
import { mkdir, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..', 'public', 'assets')
const B = 'https://www.figma.com/api/mcp/asset'

const assets = {
  // Страница входа-1
  'login/alfa-icon.svg': 'ba9f3923-c743-4a6c-833a-d7fb017f0f6c.svg',
  'login/avatar-circle.svg': '960be106-b294-45ad-9c2e-430ae2d8a60f.svg',
  // Личный кабинет
  'cabinet/stars.png': 'a32e763c-c572-4816-be1c-dc760e5706e8.png',
  'cabinet/logo.svg': '2b8bf6a1-64af-48ef-8899-07ff0d2b3257.svg',
  'cabinet/user-avatar.svg': 'f6d16f11-0b77-4a9a-b551-aa5c58782ecd.svg',
  'cabinet/home.svg': 'f8635e1c-be9e-49dd-a4a3-05b65be7bada.svg',
  'cabinet/wallet.svg': '92482b0c-4c69-40fd-8664-ae48dfe8cd8c.svg',
}

let failed = 0
for (const [file, id] of Object.entries(assets)) {
  const target = join(root, file)
  try {
    const res = await fetch(`${B}/${id}`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    await mkdir(dirname(target), { recursive: true })
    await writeFile(target, Buffer.from(await res.arrayBuffer()))
    console.log(`ok   ${file}`)
  } catch (e) {
    failed++
    console.error(`FAIL ${file}: ${e.message}`)
  }
}

if (failed) {
  console.error(`\nНе скачано файлов: ${failed}. Возможно, ссылки истекли.`)
  process.exit(1)
}
console.log('\nГотово.')
