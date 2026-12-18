// Sau khi build: làm dist/index.html chạy được qua file:// (pywebview mở bằng đường dẫn tệp).
// Trình duyệt chặn <script type="module"> và thuộc tính crossorigin khi mở file://, nên đổi sang script thường có defer.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dist')
const file = path.join(dir, 'index.html')
let html = fs.readFileSync(file, 'utf8')
const before = html
html = html.replace(/<script type="module" crossorigin src="([^"]+)"><\/script>/g, '<script defer src="$1"></script>')
html = html.replace(/<link rel="stylesheet" crossorigin href="([^"]+)">/g, '<link rel="stylesheet" href="$1">')
if (html === before) throw new Error('file-friendly: không tìm thấy thẻ script/link cần sửa')
fs.writeFileSync(file, html)
console.log('file-friendly: dist/index.html đã sẵn sàng cho file://')
