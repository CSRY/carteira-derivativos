// Dividendos: agenda dos próximos proventos, visão por mês, recebidos e previsão do próximo mês.
import { useMemo, useState } from 'react'
import { Button, Group, Select, Stack, Tabs, Text, Badge, Switch, ActionIcon, Modal, Table } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconRefresh, IconCrystalBall, IconChevronLeft, IconChevronRight, IconCalendar, IconCalendarMonth, IconChartBar } from '@tabler/icons-react'
import { api, useTarefa, avisarErro, avisarFimTarefa, type Tarefa } from '../api'
import { Pagina, Secao, CartaoValor, Grade, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col } from '../componentes/Tabela'
import { Grafico } from '../componentes/Grafico'
import { useCores } from '../componentes/cores'
import { moeda, numero, MESES } from '../formatacao'

type Provento = { ticker: string; classe: string; tipo: string; data_com: string | null; pagamento: string; valor: number; qtd: number; total: number; estimado: boolean; recebido: boolean; qtd_atual: number }
type Dados = {
  proventos: Provento[]
  cards: Record<string, any>
  agenda: (Provento & { situacao: string; cor: string })[]
  recebidos: { por_ativo: any[]; meses: string[]; valores: number[]; media12: (number | null)[]; soma_doze: number }
  buscando: Tarefa | null
}
const CURTOS = MESES.map((m) => m.slice(0, 3).toLowerCase())
const mesTxt = (chave: string) => `${MESES[+chave.slice(5, 7) - 1]}/${chave.slice(0, 4)}`

export default function Dividendos() {
  const q = useQuery({ queryKey: ['dividendos'], queryFn: () => api.get<Dados>('/dividendos') })
  const [previsao, setPrevisao] = useState(false)
  const busca = useTarefa((t: Tarefa) => { avisarFimTarefa(t); q.refetch() })

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  if (!d) return <Carregando />
  const c = d.cards

  async function atualizar() {
    try { busca.acompanhar(await api.post<Tarefa>('/dividendos/atualizar')) } catch (e) { avisarErro(e) }
  }

  return (
    <Pagina titulo="Dividendos"
      acoes={<>
        {busca.rodando && <Badge variant="light" size="lg">{busca.tarefa?.progresso}</Badge>}
        <Button variant="default" leftSection={<IconCrystalBall size={16} />} onClick={() => setPrevisao(true)}>Prever próximo mês</Button>
        <Button leftSection={<IconRefresh size={16} />} onClick={atualizar} loading={busca.rodando}>Atualizar dividendos</Button>
      </>}>
      <Grade min={190}>
        <CartaoValor rotulo="A receber (garantido)" valor={moeda(c.garantido.valor)} detalhe={`${c.garantido.qtd} pagamento(s)`} cor="var(--cor-positivo)" destaque />
        <CartaoValor rotulo="Previsto (data com futura)" valor={moeda(c.previsto.valor)} detalhe={`${c.previsto.qtd} provento(s) — se mantiver a posição`} cor="var(--cor-alerta)" />
        <CartaoValor rotulo="Recebido neste mês" valor={moeda(c.mes.valor)} detalhe={c.mes.a_receber ? `+ ${moeda(c.mes.a_receber)} a receber até o fim do mês` : `${c.mes.qtd} pagamento(s)`} />
        <CartaoValor rotulo="Últimos 12 meses" valor={moeda(c.doze.valor)} detalhe={`média de ${moeda(c.doze.media)}/mês`} />
        <CartaoValor rotulo="Recebido no ano" valor={moeda(c.ano.valor)} detalhe={`${c.ano.ano_anterior}: ${moeda(c.ano.ano_passado)}`} />
      </Grade>

      <Tabs defaultValue="agenda" variant="outline" radius="md">
        <Tabs.List>
          <Tabs.Tab value="agenda" leftSection={<IconCalendar size={16} />}>Agenda</Tabs.Tab>
          <Tabs.Tab value="mes" leftSection={<IconCalendarMonth size={16} />}>Por mês</Tabs.Tab>
          <Tabs.Tab value="recebidos" leftSection={<IconChartBar size={16} />}>Recebidos</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="agenda" pt="md"><Agenda d={d} /></Tabs.Panel>
        <Tabs.Panel value="mes" pt="md"><PorMes d={d} /></Tabs.Panel>
        <Tabs.Panel value="recebidos" pt="md"><Recebidos d={d} /></Tabs.Panel>
      </Tabs>
      <Previsao aberto={previsao} aoFechar={() => setPrevisao(false)} />
    </Pagina>
  )
}

function Agenda({ d }: { d: Dados }) {
  const grupos = useMemo(() => {
    const g: Record<string, typeof d.agenda> = {}
    for (const p of d.agenda) (g[p.pagamento.slice(0, 7)] ??= []).push(p)
    return Object.entries(g).sort(([a], [b]) => a.localeCompare(b))
  }, [d])
  return (
    <Stack>
      <Nota>Próximos proventos já anunciados dos ativos que você tem. Data com passada = garantido (pela quantidade que você tinha no dia). Data com futura = previsto pela quantidade de hoje (*): mantenha o ativo até o fim da data com. Em vermelho: data com nos próximos 3 dias.</Nota>
      {grupos.length === 0 && <Text c="dimmed">Nenhum provento anunciado para os ativos da carteira.</Text>}
      {grupos.map(([mes, itens]) => (
        <Secao key={mes} titulo={<Group gap="sm"><span style={{ textTransform: 'capitalize' }}>{mesTxt(mes)}</span><Badge variant="light">{itens.length} provento(s)</Badge></Group>}
          acoes={<Text fw={700} c="var(--cor-positivo)">{moeda(itens.reduce((s, p) => s + p.total, 0))}</Text>}>
          <Tabela<any> linhas={itens.map((p) => ({ ...p, qtdTxt: `${p.qtd}${p.estimado ? '*' : ''}` }))} maxLinhasAuto={12} colunas={[
            col.texto('ticker', 'Ativo'), col.centro('tipo', 'Tipo'), col.data('data_com', 'Data com'), col.data('pagamento', 'Pagamento'),
            col.numero('valor', 'Valor/cota', 4), col.centro('qtdTxt', 'Qtd.'), col.moeda('total', 'Total'), col.texto('situacao', 'Situação', { flex: 1, minWidth: 280 }),
          ]} />
        </Secao>
      ))}
    </Stack>
  )
}

function PorMes({ d }: { d: Dados }) {
  const hoje = new Date()
  const [ano, setAno] = useState(hoje.getFullYear())
  const [mes, setMes] = useState(hoje.getMonth() + 1)
  const [todos, setTodos] = useState(false)
  const [soCarteira, setSoCarteira] = useState(true)
  const chave = `${ano}-${String(mes).padStart(2, '0')}`
  const mover = (delta: number) => { const m = mes - 1 + delta; setAno(ano + Math.floor(m / 12)); setMes(((m % 12) + 12) % 12 + 1); setTodos(false) }

  let itens = d.proventos.filter((p) => todos || p.pagamento.slice(0, 7) === chave)
  if (soCarteira) itens = itens.filter((p) => p.qtd > 0)
  itens = [...itens].sort((a, b) => (a.pagamento + a.ticker).localeCompare(b.pagamento + b.ticker) * (todos ? -1 : 1))
  const linhas: any[] = itens.map((p) => ({
    ...p, status: p.recebido ? 'Recebido' : p.estimado ? 'Previsto (data com futura)' : 'A receber',
    cor: p.recebido ? 'positivo' : 'alerta', totalTxt: p.qtd ? p.total : null,
  }))
  const hojeChave = `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, '0')}`
  if (!todos && chave >= hojeChave) {
    const com = new Set(itens.map((p) => p.ticker))
    const jaPagaram = new Set(d.proventos.map((p) => p.ticker))
    const carteira = new Map(d.proventos.filter((p) => p.qtd_atual > 0).map((p) => [p.ticker, p.classe]))
    for (const [t, classe] of [...carteira].sort()) if (!com.has(t) && jaPagaram.has(t)) linhas.push({ ticker: t, classe, status: 'Ainda não divulgado', cor: 'apagado' })
  }
  const total = itens.reduce((s, p) => s + p.total, 0)

  return (
    <Secao>
      <Group mb="md" justify="space-between">
        <Group gap="xs">
          <ActionIcon variant="default" onClick={() => mover(-1)}><IconChevronLeft size={16} /></ActionIcon>
          <Text fw={700} w={170} ta="center" tt="capitalize">{todos ? 'Todos os meses' : `${MESES[mes - 1]}/${ano}`}</Text>
          <ActionIcon variant="default" onClick={() => mover(1)}><IconChevronRight size={16} /></ActionIcon>
          <Button variant="subtle" size="xs" onClick={() => { setAno(hoje.getFullYear()); setMes(hoje.getMonth() + 1); setTodos(false) }}>Hoje</Button>
        </Group>
        <Group>
          <Switch label="Histórico completo" checked={todos} onChange={(e) => setTodos(e.currentTarget.checked)} />
          <Switch label="Só proventos com quantidade" checked={soCarteira} onChange={(e) => setSoCarteira(e.currentTarget.checked)} />
        </Group>
      </Group>
      <Tabela<any> linhas={linhas} maxLinhasAuto={16} vazio="Nenhum provento neste mês"
        totais={[{ ticker: todos ? 'TOTAL (histórico)' : 'TOTAL DO MÊS', totalTxt: total }]}
        colunas={[
          col.texto('ticker', 'Ativo'), col.centro('classe', 'Classe'), col.centro('tipo', 'Tipo'), col.data('data_com', 'Data com'),
          col.data('pagamento', 'Pagamento'), col.centro('status', 'Status'), col.numero('valor', 'Valor/cota', 4), col.inteiro('qtd', 'Qtd. elegível'),
          col.moeda('totalTxt', 'Total'),
        ]} />
    </Secao>
  )
}

function Recebidos({ d }: { d: Dados }) {
  const c = useCores()
  const r = d.recebidos
  const rotulos = r.meses.map((k) => `${CURTOS[+k.slice(5) - 1]}/${k.slice(2, 4)}`)
  return (
    <Stack>
      <Secao titulo="Proventos recebidos por mês" descricao="Barras: total recebido no mês. Linha: média dos últimos 12 meses.">
        {r.valores.some(Boolean) ? (
          <Grafico altura={300} opcao={{
            legend: { data: ['Recebido', 'Média 12 meses'] },
            tooltip: { trigger: 'axis', valueFormatter: (v) => (v == null ? '—' : moeda(v as number)) },
            xAxis: { type: 'category', data: rotulos, splitLine: { show: false } },
            yAxis: { type: 'value', axisLabel: { formatter: (v: number) => numero(v, 0) } },
            series: [
              { name: 'Recebido', type: 'bar', data: r.valores, barMaxWidth: 26, itemStyle: { color: c.series[0], borderRadius: [4, 4, 0, 0] },
                label: { show: true, position: 'top', fontSize: 10, color: c.textoFraco, formatter: (p: any) => (p.dataIndex >= 12 && p.value ? numero(p.value, 0) : '') } },
              { name: 'Média 12 meses', type: 'line', data: r.media12, showSymbol: false, lineStyle: { width: 2, color: c.series[1] }, itemStyle: { color: c.series[1] } },
            ],
          }} />
        ) : <Text c="dimmed">Nenhum provento recebido nos últimos 24 meses.</Text>}
      </Secao>
      <Secao titulo="Por ativo">
        <Tabela<any> linhas={r.por_ativo} maxLinhasAuto={14}
          totais={[{ ticker: 'TOTAL', doze: r.soma_doze, media: r.soma_doze / 12, total: r.por_ativo.reduce((s, a) => s + a.total, 0), pagamentos: r.por_ativo.reduce((s, a) => s + a.pagamentos, 0) }]}
          colunas={[
            col.texto('ticker', 'Ativo'), col.centro('classe', 'Classe'), col.moeda('doze', 'Últimos 12 meses'), col.moeda('media', 'Média/mês (12m)'),
            col.moeda('total', 'Total histórico'), col.inteiro('pagamentos', 'Pagamentos'), col.data('ultimo', 'Último pagamento'), col.pct('pct', '% dos 12 meses', 1),
          ]} />
      </Secao>
    </Stack>
  )
}

function Previsao({ aberto, aoFechar }: { aberto: boolean; aoFechar: () => void }) {
  const [classe, setClasse] = useState('Todas')
  const q = useQuery({ queryKey: ['previsao', classe, aberto], queryFn: () => api.get<any>(`/dividendos/previsao?classe=${encodeURIComponent(classe)}`), enabled: aberto })
  return (
    <Modal opened={aberto} onClose={aoFechar} title={<Text fw={700}>Estimativa para o próximo mês</Text>} size="lg" centered>
      <Stack>
        <Nota cor="yellow">Valor estimado: assume que o próximo pagamento repete o valor por cota do último provento já pago, aplicado à quantidade que você tem hoje. Não é garantia do valor real.</Nota>
        <Select label="Classe" data={['Todas', ...(q.data?.classes ?? [])]} value={classe} onChange={(v) => v && setClasse(v)} w={220} allowDeselect={false} />
        {q.data ? (
          <>
            <Table striped highlightOnHover withTableBorder>
              <Table.Thead><Table.Tr><Table.Th>Ativo</Table.Th><Table.Th>Classe</Table.Th><Table.Th ta="right">Qtd. hoje</Table.Th><Table.Th ta="right">Últ. valor/cota</Table.Th><Table.Th>Data últ. pgto</Table.Th><Table.Th ta="right">Estimado</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {q.data.linhas.map((l: any) => (
                  <Table.Tr key={l.ticker} c={l.estimado === null ? 'dimmed' : undefined}>
                    <Table.Td>{l.ticker}</Table.Td><Table.Td>{l.classe}</Table.Td><Table.Td ta="right">{l.quantidade}</Table.Td>
                    <Table.Td ta="right">{l.ultimo_valor !== null ? numero(l.ultimo_valor, 4) : '—'}</Table.Td><Table.Td>{l.data_ultimo ?? '—'}</Table.Td>
                    <Table.Td ta="right">{l.estimado !== null ? moeda(l.estimado) : '—'}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
            <Text fw={700} size="lg" c="var(--cor-positivo)" ta="right">Total estimado ({classe}): {moeda(q.data.total)}</Text>
          </>
        ) : <Carregando />}
      </Stack>
    </Modal>
  )
}

