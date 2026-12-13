export async function droppedFiles(transfer) {
  const items = [...(transfer.items || [])].filter(item => item.kind === 'file')
  if (!items.length) return { files: [...transfer.files], unreadable: 0 }
  const sources = items.map(item => item.webkitGetAsEntry?.() || item.getAsFile())
  const result = { files: [], unreadable: 0 }
  for (const source of sources) await collect(source, result)
  return result
}

async function collect(source, result) {
  try {
    if (!source) throw new Error('Unreadable entry')
    if (source.isDirectory) {
      const reader = source.createReader()
      let entries
      do {
        entries = await new Promise((resolve, reject) => reader.readEntries(resolve, reject))
        for (const entry of entries) await collect(entry, result)
      } while (entries.length)
    } else {
      result.files.push(source.isFile
        ? await new Promise((resolve, reject) => source.file(resolve, reject))
        : source)
    }
  } catch { result.unreadable++ }
}

export function fileRejection(file, extensions, maximum) {
  if (!file.name.trim() || /[/\\:\u0000-\u001f]/.test(file.name) || file.name.length > 255) return 'اسم غير صالح'
  const dot = file.name.lastIndexOf('.')
  if (dot <= 0 || !extensions.has(file.name.slice(dot).toLowerCase())) return 'نوع غير مدعوم'
  if (!file.size) return 'ملف فارغ'
  if (file.size > maximum) return 'أكبر من الحد المسموح'
  return ''
}

export async function runUploadPool(items, limit, canContinue, send) {
  let next = 0
  await Promise.all(Array.from({ length: Math.min(items.length, limit) }, async () => {
    while (next < items.length && canContinue()) {
      await send(items[next++])
    }
  }))
}

export async function retryContextTransfer(transfer, canContinue) {
  for (let attempt = 0; ; attempt++) {
    try { return await transfer() }
    catch (error) {
      const status = error.response?.status
      const transient = ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(error.code)
        || [408, 429, 502, 503, 504].includes(status)
      if (attempt === 2 || !transient || error.restartRequired || !canContinue()) throw error
      await new Promise(resolve => setTimeout(resolve, 500 * (attempt + 1)))
      if (!canContinue()) throw error
    }
  }
}

// Reselection is an explicit action. This identity is only used to narrow the file
// list from the same source selection, never as a server-side duplicate check.
export const selectionKey = file => JSON.stringify([file.webkitRelativePath || file.name, file.size, file.lastModified])
