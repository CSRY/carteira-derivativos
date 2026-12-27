// Busca rápida (Ctrl+K ou /): ir para qualquer tela, abrir um ativo da carteira ou procurar um ticker no Explorar.
import { useMemo, useState } from 'react'
import { Spotlight, type SpotlightActionData, type SpotlightActionGroupData } from '@mantine/spotlight'
import { useQuery } from '@tanstack/react-query'
import { Badge } from '@mantine/core'
import { IconBell, IconDeviceFloppy, IconPalette, IconRefresh, IconSearch, IconWorldSearch } from '@tabler/icons-react'
import { api, avisarErro, avisarOk } from '../api'
import { PAGINAS, type IdPagina } from '../paginas'

/** Evento que as páginas escutam para abrir um ticker já estando na tela. */
export const EVENTO_ABRIR_ATIVO = 'abrir-ativo'
export const EVENTO_BUSCAR_EXPLORAR = 'buscar-explorar'

type Props = {
  irPara: (id: IdPagina) => void
  alternarTema: () => void
  backup: () => void
  abrirAvisos: () => void
}

const normalizar = (t: string) => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

export function BuscaRapida({ irPara, alternarTema, backup, abrirAvisos }: Props) {
  const [consulta, setConsulta] = useState('')
  const ativos = useQuery({
    queryKey: ['busca-rapida-ativos'],
    queryFn: () => api.get<{ ativos: { ticker: string; classe: string }[] }>('/meus-ativos'),
    staleTime: 60_000,
  })

  const grupos = useMemo<SpotlightActionGroupData[]>(() => {
    const q = normalizar(consulta.trim())
    const casa = (...textos: string[]) => !q || textos.some((t) => normalizar(t).includes(q))

    const paginas: SpotlightActionData[] = PAGINAS.filter((p) => casa(p.titulo, p.grupo)).map((p) => ({
      id: `pagina-${p.id}`,
      label: p.titulo,
      description: p.grupo,
      leftSection: <p.icone size={20} stroke={1.6} />,
      onClick: () => irPara(p.id),
    }))

    const meus: SpotlightActionData[] = q
      ? (ativos.data?.ativos ?? []).filter((a) => casa(a.ticker, a.classe)).slice(0, 8).map((a) => ({
        id: `ativo-${a.ticker}`,
        label: a.ticker,
        description: `Abrir em Meus Ativos · ${a.classe}`,
        leftSection: <Badge variant="light" size="sm" w={44} px={0}>{a.classe.slice(0, 4)}</Badge>,
        onClick: () => {
          localStorage.setItem('meus_ativos_ticker', a.ticker)
          irPara('meus-ativos')
          window.dispatchEvent(new CustomEvent(EVENTO_ABRIR_ATIVO, { detail: a.ticker }))
        },
      }))
      : []

    const termo = consulta.trim()
    const explorar: SpotlightActionData[] = termo.length >= 2 ? [{
      id: 'explorar',
      label: `Procurar “${termo}” no Explorar Ativos`,
      description: 'Catálogo completo da B3, com indicadores',
      leftSection: <IconWorldSearch size={20} stroke={1.6} />,
      onClick: () => {
        localStorage.setItem('explorar_busca', termo)
        irPara('explorar')
        window.dispatchEvent(new CustomEvent(EVENTO_BUSCAR_EXPLORAR, { detail: termo }))
      },
    }] : []

    const comandos: SpotlightActionData[] = [
      { id: 'cmd-cotacoes', label: 'Atualizar cotações agora', leftSection: <IconRefresh size={20} stroke={1.6} />, onClick: () => {
        api.post('/cotacoes/atualizar').then(() => avisarOk('Atualizando cotações em segundo plano.')).catch(avisarErro)
      } },
      { id: 'cmd-backup', label: 'Fazer backup do banco', leftSection: <IconDeviceFloppy size={20} stroke={1.6} />, onClick: backup },
      { id: 'cmd-avisos', label: 'Ver avisos do dia', leftSection: <IconBell size={20} stroke={1.6} />, onClick: abrirAvisos },
      { id: 'cmd-tema', label: 'Alternar tema claro / escuro', leftSection: <IconPalette size={20} stroke={1.6} />, onClick: alternarTema },
    ].filter((c) => casa(c.label))

    return [
      { group: 'Meus ativos', actions: meus },
      { group: 'Telas', actions: paginas },
      { group: 'Explorar', actions: explorar },
      { group: 'Comandos', actions: comandos },
    ].filter((g) => g.actions.length)
  }, [consulta, ativos.data, irPara, alternarTema, backup, abrirAvisos])

  return (
    <Spotlight
      actions={grupos}
      query={consulta}
      onQueryChange={setConsulta}
      filter={(_, a) => a}  // a filtragem (sem acento, por ticker e classe) já é feita acima
      shortcut={['mod + K', '/']}
      nothingFound="Nada encontrado"
      scrollable
      maxHeight={460}
      searchProps={{ leftSection: <IconSearch size={18} stroke={1.6} />, placeholder: 'Ir para uma tela, abrir um ativo ou procurar um ticker…' }}
    />
  )
}
