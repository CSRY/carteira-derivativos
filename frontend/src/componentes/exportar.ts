// Exporta uma tabela como CSV que o Excel em português abre direto (separador ";", vírgula decimal, BOM UTF-8).
export function baixarCsv(nome: string, cabecalhos: string[], linhas: (string | number | null | undefined)[][]) {
  const celula = (v: string | number | null | undefined) => {
    if (v === null || v === undefined) return ''
    const t = typeof v === 'number' ? String(v).replace('.', ',') : v
    return /[;"\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t
  }
  const texto = [cabecalhos, ...linhas].map((l) => l.map(celula).join(';')).join('\r\n')
  const blob = new Blob(['\ufeff' + texto], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  const d = new Date()
  a.href = url
  a.download = `${nome}_${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}.csv`
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
