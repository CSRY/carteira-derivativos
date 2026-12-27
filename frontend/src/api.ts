// Cliente da API local (backend/servidor.py) e acompanhamento de tarefas em segundo plano.
import { useEffect, useRef, useState } from 'react'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'

export class ErroApi extends Error {
  status: number
  constructor(mensagem: string, status: number) {
    super(mensagem)
    this.status = status
  }
}

async function pedir<T>(metodo: string, url: string, corpo?: unknown): Promise<T> {
  const opcoes: RequestInit = { method: metodo, headers: {} }
  if (corpo instanceof FormData) {
    opcoes.body = corpo
  } else if (corpo !== undefined) {
    opcoes.body = JSON.stringify(corpo)
    opcoes.headers = { 'Content-Type': 'application/json' }
  }
  let r: Response
  try {
    r = await fetch(`/api${url}`, opcoes)
  } catch {
    throw new ErroApi('Sem conexão com o servidor do app. Feche e abra o app de novo.', 0)
  }
  const texto = await r.text()
  const dados = texto ? safeJson(texto) : null
  if (!r.ok) {
    const detalhe = dados && typeof dados === 'object' && 'detail' in dados ? (dados as { detail: unknown }).detail : texto
    throw new ErroApi(typeof detalhe === 'string' ? detalhe : JSON.stringify(detalhe), r.status)
  }
  return dados as T
}

function safeJson(t: string) {
  try {
    return JSON.parse(t)
  } catch {
    return t
  }
}

export const api = {
  get: <T,>(url: string) => pedir<T>('GET', url),
  post: <T,>(url: string, corpo?: unknown) => pedir<T>('POST', url, corpo ?? {}),
  put: <T,>(url: string, corpo?: unknown) => pedir<T>('PUT', url, corpo ?? {}),
  delete: <T,>(url: string) => pedir<T>('DELETE', url),
  enviar: <T,>(url: string, form: FormData) => pedir<T>('POST', url, form),
}

export function avisarErro(e: unknown, titulo = 'Não foi possível concluir') {
  notifications.show({ color: 'red', title: titulo, message: e instanceof Error ? e.message : String(e), autoClose: 8000 })
}

export function avisarOk(mensagem: string, titulo = 'Pronto') {
  notifications.show({ color: 'green', title: titulo, message: mensagem })
}

/** Executa uma alteração, mostra erro se falhar e recarrega as consultas indicadas. */
export function useAcao() {
  const qc = useQueryClient()
  const [ocupado, setOcupado] = useState(false)
  async function executar<T>(acao: () => Promise<T>, opcoes: { recarregar?: string[]; ok?: string } = {}) {
    setOcupado(true)
    try {
      const r = await acao()
      for (const chave of opcoes.recarregar ?? []) await qc.invalidateQueries({ queryKey: [chave] })
      if (opcoes.ok) avisarOk(opcoes.ok)
      return r
    } catch (e) {
      avisarErro(e)
      return undefined
    } finally {
      setOcupado(false)
    }
  }
  return { executar, ocupado }
}

/** Mensagem padrão ao fim de uma tarefa: erro, resultado com pendências ou concluído. */
export function avisarFimTarefa(t: Tarefa<any>, titulo = 'Concluído') {
  if (t.estado === 'erro') return avisarErro(t.erro)
  if (t.estado === 'parada') return notifications.show({ color: 'yellow', title: 'Interrompido', message: t.resultado?.mensagem ?? 'Os dados já obtidos foram salvos.' })
  const r = t.resultado as { mensagem?: string; pendencias?: boolean } | null
  notifications.show({
    color: r?.pendencias ? 'yellow' : 'green', title: r?.pendencias ? 'Concluído com pendências' : titulo,
    message: r?.mensagem ?? 'Pronto.', autoClose: r?.pendencias ? 12000 : 5000,
  })
}

export type Tarefa<R = unknown> = {
  id: string
  nome: string
  estado: 'rodando' | 'concluida' | 'erro' | 'parada'
  progresso: string
  resultado: R | null
  erro: string | null
  segundos: number
}

/** Acompanha uma tarefa do servidor até terminar; ao_fim recebe a tarefa final. */
export function useTarefa<R = unknown>(ao_fim?: (t: Tarefa<R>) => void) {
  const [tarefa, setTarefa] = useState<Tarefa<R> | null>(null)
  const fim = useRef(ao_fim)
  fim.current = ao_fim

  useEffect(() => {
    if (!tarefa || tarefa.estado !== 'rodando') return
    const id = setTimeout(async () => {
      try {
        const t = await api.get<Tarefa<R>>(`/tarefas/${tarefa.id}`)
        setTarefa(t)
        if (t.estado !== 'rodando') fim.current?.(t)
      } catch (e) {
        setTarefa(null)
        avisarErro(e)
      }
    }, 700)
    return () => clearTimeout(id)
  }, [tarefa])

  return {
    tarefa,
    rodando: tarefa?.estado === 'rodando',
    acompanhar: (t: Tarefa<R>) => {
      setTarefa(t)
      if (t.estado !== 'rodando') fim.current?.(t)
    },
    parar: async () => {
      if (tarefa) setTarefa(await api.post<Tarefa<R>>(`/tarefas/${tarefa.id}/parar`))
    },
    limpar: () => setTarefa(null),
  }
}
