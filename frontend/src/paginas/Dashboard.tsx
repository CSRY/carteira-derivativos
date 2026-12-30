// Dashboard: patrimônio por classe, recomendação por lote, % recomendada, simulação de aporte e distribuição.
import { useMemo, useState } from 'react'
import {
  Button, Group, NumberInput, Select, SegmentedControl, Stack, Text, Table, Badge, Modal, TextInput,
} from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconRefresh, IconPigMoney, IconPencil } from '@tabler/icons-react'
import { api, useAcao, useTarefa, avisarErro, type Tarefa } from '../api'
import { Pagina, Secao, CartaoValor, Grade, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col, celula, corSinal } from '../componentes/Tabela'
import { Grafico, barrasHorizontais } from '../componentes/Grafico'
import { moeda, numero, pct } from '../formatacao'

type Linha = {
  ticker: string; classe: string; classe_exibicao: string; quantidade_total: number; preco_medio: number
  preco_mercado: number | null; recomendacao: string; quantidade_sugerida: number | null; p_vp: number | null; p_vp_data: string | null; status_periodo_fii: string
  valor_investido: number; valor_atual: number; percentual_patrimonio: number; percentual_classe: number
  percentual_recomendado: number; aporte_necessario: number | null; margem_percentual: number | null; margem_valor: number | null; margem_opcoes: boolean; cor: string | null; segmento_fii: string | null
}
type Resumo = {
  linhas: Linha[]; total_geral: number; totais_por_classe_exibicao: Record<string, number>; margem: number
  segmentos_fii: string[]; cotacoes: { texto: string; atualizando: boolean; tarefa: string | null; intervalo_min: number }
}
type Aporte = { classes: { classe: string; percentual: number; valor: number; ativos: { ticker: string; percentual: number; valor: number }[] }[] }

export default function Dashboard() {
  const q = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get<Resumo>('/dashboard'), refetchInterval: 60_000 })
  const { executar } = useAcao()
  const [classe, setClasse] = useState<string | null>(null)
  const [segmento, setSegmento] = useState('Todos')
  const [aporte, setAporte] = useState<string | number>('')
  const [resultadoAporte, setResultadoAporte] = useState<Aporte | null>(null)
  const [editando, setEditando] = useState<Linha | null>(null)
  const [novoPct, setNovoPct] = useState('')
  const cot = useTarefa((t: Tarefa) => {
    if (t.estado === 'erro') avisarErro(t.erro, 'Erro ao buscar cotações')
    q.refetch()
  })

  const r = q.data
  const classes = useMemo(() => (r ? Object.keys(r.totais_por_classe_exibicao).sort() : []), [r])
  const classeAtual = classe && classes.includes(classe) ? classe : classes[0] ?? null
  const ehFii = !!classeAtual?.startsWith('FII')

  const linhasClasse = useMemo(() => {
    if (!r || !classeAtual) return []
    return r.linhas.filter((l) => l.classe_exibicao === classeAtual).sort((a, b) => a.ticker.localeCompare(b.ticker))
  }, [r, classeAtual])
  const linhasTabela = ehFii && segmento !== 'Todos' ? linhasClasse.filter((l) => l.segmento_fii === segmento) : linhasClasse

  const totais = linhasTabela.length ? [{
    ticker: 'TOTAL',
    quantidade_total: soma(linhasTabela, 'quantidade_total'), valor_investido: soma(linhasTabela, 'valor_investido'),
    valor_atual: soma(linhasTabela, 'valor_atual'), percentual_patrimonio: soma(linhasTabela, 'percentual_patrimonio'),
    percentual_classe: soma(linhasTabela, 'percentual_classe'), percentual_recomendado: soma(linhasTabela, 'percentual_recomendado'),
    margem_valor: soma(linhasTabela, 'margem_valor'),
  } as any] : undefined

  if (q.error) return <ErroCarregar erro={q.error} />
  if (!r) return <Carregando />

  async function atualizarCotacoes() {
    try {
      cot.acompanhar(await api.post<Tarefa>('/cotacoes/atualizar'))
    } catch (e) {
      avisarErro(e)
    }
  }

  async function salvarMargem(v: string | number) {
    if (v === '' || v === r!.margem) return
    await executar(() => api.put('/dashboard/margem', { margem: v }), { recarregar: ['dashboard'] })
  }

  async function calcularAporte() {
    const res = await executar(() => api.post<Aporte>('/dashboard/aporte', { valor: aporte }))
    if (res) setResultadoAporte(res)
  }

  async function salvarPct() {
    if (!editando) return
    const ok = await executar(() => api.put('/dashboard/percentual', { ticker: editando.ticker, percentual: novoPct }),
      { recarregar: ['dashboard'] })
    if (ok) setEditando(null)
  }

  const atualizando = cot.rodando || r.cotacoes.atualizando
  const segmentos = ehFii ? distribuicaoSegmentos(linhasClasse, r.segmentos_fii) : []

  return (
    <Pagina
      titulo="Dashboard da Carteira"
      subtitulo={<>{r.cotacoes.texto} · atualização automática a cada {r.cotacoes.intervalo_min} min</>}
      acoes={<>
        <NumberInput label="Margem p/ recomendação" suffix=" %" decimalSeparator="," w={170} size="sm" min={0}
          defaultValue={r.margem} onBlur={(e) => salvarMargem(e.currentTarget.value.replace(' %', ''))} />
        <Button leftSection={<IconRefresh size={16} />} loading={atualizando} onClick={atualizarCotacoes} mt={24}>
          Atualizar cotações
        </Button>
      </>}
    >
      <Grade min={185}>
        <CartaoValor rotulo="Patrimônio total" valor={moeda(r.total_geral)} destaque />
        {(() => {
          const comMargem = r.linhas.filter((l) => l.margem_valor != null)
          const total = comMargem.reduce((s, l) => s + (l.margem_valor ?? 0), 0)
          const marcados = comMargem.filter((l) => l.margem_opcoes).reduce((s, l) => s + (l.margem_valor ?? 0), 0)
          return <CartaoValor rotulo="Margem estimada (B3)" valor={comMargem.length ? moeda(total) : '—'}
            detalhe={comMargem.length ? `${pct(r.total_geral ? (total / r.total_geral) * 100 : 0, 1)} do patrimônio · nos marcados p/ opções ${moeda(marcados)}` : 'Calcule em Meus Ativos › Calcular margem (B3)'} />
        })()}
        {classes.map((c) => (
          <CartaoValor key={c} rotulo={c} valor={moeda(r.totais_por_classe_exibicao[c])}
            detalhe={r.total_geral ? pct((r.totais_por_classe_exibicao[c] / r.total_geral) * 100, 1) + ' do patrimônio' : undefined}
            aoClicar={() => { setClasse(c); setSegmento('Todos'); document.getElementById('tabela-classe')?.scrollIntoView({ behavior: 'smooth' }) }} />
        ))}
      </Grade>

      <Secao titulo={<Group gap={8}><IconPigMoney size={20} />Simular aporte de novo dinheiro</Group>}
        descricao="Primeiro distribui o valor entre as classes (% recomendadas da página Visão Geral). Dentro de cada classe, distribui entre os ativos que têm % recomendada definida.">
        <Group align="flex-end" mb="md">
          <NumberInput label="Valor a aportar" prefix="R$ " thousandSeparator="." decimalSeparator="," decimalScale={2}
            w={200} value={aporte} onChange={setAporte} onKeyDown={(e) => e.key === 'Enter' && calcularAporte()} />
          <Button onClick={calcularAporte}>Calcular alocação</Button>
        </Group>
        {resultadoAporte && (
          <Table striped highlightOnHover withTableBorder verticalSpacing={6}>
            <Table.Thead><Table.Tr><Table.Th>Classe / ativo</Table.Th><Table.Th ta="right">% recomendada</Table.Th><Table.Th ta="right">Valor sugerido</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {resultadoAporte.classes.flatMap((c) => [
                <Table.Tr key={c.classe} fw={700}>
                  <Table.Td>{c.classe}</Table.Td><Table.Td ta="right">{pct(c.percentual)}</Table.Td><Table.Td ta="right">{moeda(c.valor)}</Table.Td>
                </Table.Tr>,
                ...(c.ativos.length ? c.ativos.map((a) => (
                  <Table.Tr key={c.classe + a.ticker}>
                    <Table.Td pl={32}>{a.ticker}</Table.Td><Table.Td ta="right">{pct(a.percentual)}</Table.Td><Table.Td ta="right">{moeda(a.valor)}</Table.Td>
                  </Table.Tr>
                )) : [<Table.Tr key={c.classe + '-vazio'}><Table.Td pl={32} c="dimmed" colSpan={3}>Sem % definida por ativo — distribua conforme preferir</Table.Td></Table.Tr>]),
              ])}
            </Table.Tbody>
          </Table>
        )}
      </Secao>

      <div id="tabela-classe" />
      <Secao
        titulo="Ativos da classe"
        acoes={<>
          <Select data={classes} value={classeAtual} onChange={(v) => { setClasse(v); setSegmento('Todos') }} w={260} allowDeselect={false} />
          {ehFii && <SegmentedControl size="xs" data={['Todos', ...r.segmentos_fii]} value={segmento} onChange={setSegmento} />}
        </>}
        descricao="A recomendação compara o preço atual com cada lote de compra (já descontando vendas, começando pelos lotes mais baratos). Dê dois cliques em “% Recomendada” para editar."
      >
        {ehFii && segmentos.length > 0 && (
          <Group gap="xs" mb="md">
            {segmentos.map((s) => (
              <Badge key={s.nome} size="lg" variant="light" color={s.nome === 'Sem segmento' ? 'orange' : 'ouro'}>
                {s.nome}: {numero(s.pct, 1)}% · {moeda(s.valor)}
              </Badge>
            ))}
          </Group>
        )}
        <Tabela<Linha>
          linhas={linhasTabela.map((l) => ({ ...l, cor: null, corRec: l.cor }))}
          totais={totais}
          maxLinhasAuto={18}
          aoDuploClique={(l, coluna) => { if (coluna === 'percentual_recomendado') { setEditando(l); setNovoPct(numero(l.percentual_recomendado, 2)) } }}
          colunas={[
            col.texto('ticker', 'Ativo', { pinned: 'left', width: 100 }),
            col.numero('preco_medio', 'Preço médio'),
            col.numero('preco_mercado', 'Preço atual'),
            col.texto('recomendacao', 'Recomendação', { cellStyle: celula((p) => corCelula(p.data?.corRec), 'left') }),
            ehFii
              ? col.numero('p_vp', 'P/VP', 2, { headerTooltip: 'P/VP dos FIIs (atualizado em Comparação › FIIs)',
                tooltipValueGetter: (p: any) => (p.data?.p_vp_data ? `Atualizado em ${p.data.p_vp_data.split('-').reverse().join('/')}` : undefined) })
              : col.inteiro('quantidade_sugerida', 'Qtd. sugerida'),
            col.texto('status_periodo_fii', 'Sazonalidade / fundamentos', { tooltipField: 'status_periodo_fii' as any, maxWidth: 260 }),
            col.inteiro('quantidade_total', 'Qtd. total'),
            col.moeda('valor_investido', 'Valor investido'),
            col.moeda('valor_atual', 'Valor atual'),
            col.moeda('margem_valor', 'Margem (R$)', {
              headerTooltip: 'Quanto o ativo conta como margem: valor atual × percentual aceito como garantia pela B3 (Meus Ativos › Calcular margem). FIIs: estimativa fixa de 75%.',
              tooltipValueGetter: (p: any) => (p.node?.rowPinned || p.data?.margem_percentual == null ? undefined : `${numero(p.data.margem_percentual * 100, 1)}% do valor conta como margem`),
            }),
            col.pct('percentual_patrimonio', '% patrimônio'),
            col.pct('percentual_classe', '% da classe'),
            col.pct('percentual_recomendado', '% recomendada', 2, { headerTooltip: 'Dois cliques para editar', cellRenderer: (p: any) => p.node.rowPinned ? pct(p.value) : <span>{pct(p.value)} <IconPencil size={11} style={{ opacity: 0.5 }} /></span> }),
            col.moeda('aporte_necessario', 'Aporte necessário', { cellStyle: celula(corSinal) }),
          ]}
        />
      </Secao>

      <Secao titulo={`Distribuição dentro da classe${classeAtual ? ` — ${classeAtual}` : ''}`}>
        {linhasTabela.length ? (
          <Grafico altura={Math.max(220, Math.min(linhasTabela.length, 30) * 24 + 40)}
            opcao={barrasHorizontais(
              [...linhasTabela].sort((a, b) => b.percentual_classe - a.percentual_classe).map((l) => l.ticker),
              [...linhasTabela].sort((a, b) => b.percentual_classe - a.percentual_classe).map((l) => l.percentual_classe),
            )} />
        ) : <Text c="dimmed">Nenhum ativo nessa classe.</Text>}
      </Secao>

      <Nota>Ativos marcados como “Exterior” ou “Margem para opções” no Cadastro aparecem em classes separadas. A sazonalidade de FII compara o dia de hoje com os períodos cadastrados em Meus Ativos.</Nota>

      <Modal opened={!!editando} onClose={() => setEditando(null)} title={`% recomendada de ${editando?.ticker} dentro da classe`} centered>
        <Stack>
          <TextInput label="% recomendada (0 a 99,99)" value={novoPct} onChange={(e) => setNovoPct(e.currentTarget.value)}
            data-autofocus onKeyDown={(e) => e.key === 'Enter' && salvarPct()} />
          <Group justify="flex-end"><Button variant="default" onClick={() => setEditando(null)}>Cancelar</Button><Button onClick={salvarPct}>Salvar</Button></Group>
        </Stack>
      </Modal>
    </Pagina>
  )
}

const corCelula = (c?: string | null) => c ? `var(--cor-${c})` : undefined

const soma = (ls: Linha[], k: keyof Linha) => ls.reduce((s, l) => s + ((l[k] as number) || 0), 0)

function distribuicaoSegmentos(linhas: Linha[], segmentos: string[]) {
  const total = soma(linhas, 'valor_atual')
  if (!total) return []
  const por: Record<string, number> = {}
  for (const l of linhas) por[l.segmento_fii || 'Sem segmento'] = (por[l.segmento_fii || 'Sem segmento'] || 0) + l.valor_atual
  return [...segmentos, 'Sem segmento'].filter((s) => por[s]).map((s) => ({ nome: s, valor: por[s], pct: (por[s] / total) * 100 }))
}

