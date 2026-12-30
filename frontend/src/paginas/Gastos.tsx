// Gastos: contas do mês (repetição mensal/semanal), pagos/vencidos, resumo do ano e planos de investimento.
import { useState } from 'react'
import {
  Button, Group, Stack, Text, TextInput, NumberInput, Select, Modal, ActionIcon, Switch, Checkbox, SimpleGrid, Autocomplete, Badge, Menu,
} from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { modals } from '@mantine/modals'
import { useQuery } from '@tanstack/react-query'
import {
  IconChevronLeft, IconChevronRight, IconPlus, IconDeviceFloppy, IconCheck, IconEdit, IconTrash, IconTrendingUp, IconDownload, IconCalendarEvent,
} from '@tabler/icons-react'
import { api, useAcao, avisarErro } from '../api'
import { Pagina, Secao, Carregando, ErroCarregar, CartaoValor, Grade } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { Grafico, barrasHorizontais } from '../componentes/Grafico'
import { baixarCsv } from '../componentes/exportar'
import { moeda, numero, pct, data, hojeIso, MESES } from '../formatacao'

type Gasto = {
  id: number; descricao: string; categoria: string | null; valor: number; data_vencimento: string; pago: number | boolean; observacoes: string | null
  situacao: 'pago' | 'vencido' | 'hoje' | 'a_pagar'; investimento: boolean; itens: ItemAporte[]; grupo_recorrencia: string | null
}
type ItemAporte = { ticker: string; quantidade: number | null; preco: number | null; grupo?: string | null }
type Plano = { plano: string; ativos: string[]; cotas: Record<string, number>; aportes_pagos: number; aportes_total: number; aportado: number; valor_atual: number; variacao: number; variacao_pct: number; previsto: number; sem_compra: number }
type Dados = {
  gastos: Gasto[]
  resumo: { total: number; pago: number; a_pagar: number; vencido: number; aportes: number; aportes_pagos: number; por_categoria: Record<string, number> }
  ano: { mes: number; total: number; pago: number; a_pagar: number; aportes: number }[]; total_ano: number; media_ano: number; aportes_ano: number
  investimentos: { planos: Plano[]; total_aportado: number; total_atual: number; variacao: number; variacao_pct: number }
  sem_cotacao: string[]; tem_cotacoes: boolean; categorias: string[]; ativos: string[]
}
const recarregar = ['gastos', 'saldo', 'saldo-corretora', 'inicio']
const SITUACAO: Record<Gasto['situacao'], { texto: string; cor?: string }> = {
  pago: { texto: '✔ Pago', cor: 'positivo' }, vencido: { texto: '⚠ Vencido', cor: 'negativo' }, hoje: { texto: 'Vence hoje', cor: 'alerta' }, a_pagar: { texto: 'A pagar' },
}
const fmtQtd = (q: number) => (Number.isInteger(q) ? String(q) : numero(q, 4).replace(/0+$/, '').replace(/,$/, ''))
const formVazio = () => ({ descricao: '', categoria: 'Boleto', valor: '' as string | number, data: hojeIso() as string | null, repeticoes: 1 as string | number, frequencia: 'mensal', pago: false, observacoes: '' })

export default function Gastos() {
  const hoje = new Date()
  const [ano, setAno] = useState(hoje.getFullYear())
  const [mes, setMes] = useState(hoje.getMonth() + 1)
  const q = useQuery({ queryKey: ['gastos', ano, mes], queryFn: () => api.get<Dados>(`/gastos?ano=${ano}&mes=${mes}`) })
  const { executar, ocupado } = useAcao()
  const [form, setForm] = useState(formVazio)
  const [editando, setEditando] = useState<number | null>(null)
  const [sel, setSel] = useState<Gasto | null>(null)
  const [aporte, setAporte] = useState<Gasto | null>(null)
  const [planoAtivos, setPlanoAtivos] = useState<Plano | null>(null)

  function mudarMes(delta: number) {
    const t = ano * 12 + (mes - 1) + delta
    setAno(Math.floor(t / 12)); setMes((t % 12) + 1)
  }

  async function salvar() {
    if (!form.descricao.trim()) return avisarErro('Informe o que é o gasto (ex: Fatura Nubank).')
    if (!Number(form.valor)) return avisarErro('Informe um valor maior que zero (ex: 1.250,90).')
    if (!form.data) return avisarErro('Informe a data de vencimento.')
    const corpo = { ...form, valor: Number(form.valor), repeticoes: Number(form.repeticoes) || 1 }
    const ok = await executar(() => (editando ? api.put(`/gastos/${editando}`, corpo) : api.post('/gastos', corpo)), { recarregar })
    if (ok) {
      setAno(Number(form.data.slice(0, 4))); setMes(Number(form.data.slice(5, 7)))
      setForm(formVazio()); setEditando(null)
    }
  }

  function editar(g: Gasto) {
    setEditando(g.id)
    setForm({ ...formVazio(), descricao: g.descricao, categoria: g.categoria || 'Outros', valor: g.valor, data: g.data_vencimento, observacoes: g.observacoes || '' })
  }

  function remover(g: Gasto) {
    const aviso = g.pago && !g.investimento ? ' Ele está pago: o valor volta para o Saldo Corretora.' : ''
    const apagar = (futuros: boolean) => executar(() => api.delete(`/gastos/${g.id}?futuros=${futuros}`), { recarregar }).then(() => {
      setSel(null); if (editando === g.id) { setEditando(null); setForm(formVazio()) }
    })
    modals.open({
      title: <Text fw={700}>Remover gasto</Text>, centered: true,
      children: (
        <Stack>
          <Text size="sm">Remover “{g.descricao}” ({moeda(g.valor)})?{aviso}</Text>
          {g.grupo_recorrencia && <Text size="sm" c="dimmed">Este gasto foi lançado com repetição. Você pode remover só este ou também as próximas repetições ainda não pagas.</Text>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => modals.closeAll()}>Cancelar</Button>
            {g.grupo_recorrencia && <Button color="red" variant="light" onClick={() => { modals.closeAll(); apagar(true) }}>Este e os próximos</Button>}
            <Button color="red" onClick={() => { modals.closeAll(); apagar(false) }}>{g.grupo_recorrencia ? 'Só este' : 'Remover'}</Button>
          </Group>
        </Stack>
      ),
    })
  }

  async function exportar(anoTodo: boolean) {
    try {
      const ls = await api.get<any[]>(`/gastos/exportar/lista?ano=${ano}${anoTodo ? '' : `&mes=${mes}`}`)
      if (!ls.length) return avisarErro('Não há gastos para exportar.')
      baixarCsv(anoTodo ? `gastos_${ano}` : `gastos_${ano}-${String(mes).padStart(2, '0')}`,
        ['Vencimento', 'Descrição', 'Categoria', 'Valor', 'Pago', 'Ativo(s) do aporte', 'Qtd. cotas', 'Preço por cota'],
        ls.map((g) => {
          const it = (g.itens ?? []) as ItemAporte[]
          return [data(g.data_vencimento), g.descricao, g.categoria ?? '', g.valor, g.pago ? 'Sim' : 'Não', it.map((i) => i.ticker).join(' / '),
            it.map((i) => (i.quantidade != null ? numero(i.quantidade, 6) : '')).join(' / '), it.map((i) => (i.preco != null ? numero(i.preco, 2) : '')).join(' / ')]
        }))
    } catch (e) { avisarErro(e) }
  }

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  const r = d?.resumo
  const ehHoje = ano === hoje.getFullYear() && mes === hoje.getMonth() + 1
  const inv = d?.investimentos
  const sinal = (v: number) => (v >= 0 ? '+' : '−')

  return (
    <Pagina titulo="Gastos"
      subtitulo="Contas do dia a dia e futuras (faturas, boletos, assinaturas). Ao marcar como pago, o valor sai do Saldo Corretora (desmarcar devolve). A categoria “Investimento” não mexe no saldo: serve para acompanhar um plano."
      acoes={<Menu position="bottom-end">
        <Menu.Target><Button variant="default" leftSection={<IconDownload size={16} />}>Exportar</Button></Menu.Target>
        <Menu.Dropdown>
          <Menu.Item onClick={() => exportar(false)}>Exportar {MESES[mes - 1]}/{ano}</Menu.Item>
          <Menu.Item onClick={() => exportar(true)}>Exportar o ano de {ano}</Menu.Item>
        </Menu.Dropdown>
      </Menu>}>
      <Group gap="xs">
        <ActionIcon variant="default" size="lg" onClick={() => mudarMes(-1)}><IconChevronLeft size={18} /></ActionIcon>
        <Text fw={700} size="xl" w={200} ta="center">{MESES[mes - 1]} {ano}</Text>
        <ActionIcon variant="default" size="lg" onClick={() => mudarMes(1)}><IconChevronRight size={18} /></ActionIcon>
        {!ehHoje && <Button variant="subtle" size="sm" leftSection={<IconCalendarEvent size={16} />} onClick={() => { setAno(hoje.getFullYear()); setMes(hoje.getMonth() + 1) }}>Mês atual</Button>}
      </Group>
      {!d || !r ? <Carregando /> : (
        <>
          <Grade min={180}>
            <CartaoValor rotulo="Despesas do mês" valor={moeda(r.total)} destaque />
            <CartaoValor rotulo="Já pago" valor={moeda(r.pago)} cor="var(--cor-positivo)" />
            <CartaoValor rotulo="A pagar" valor={moeda(r.a_pagar)} cor="var(--cor-alerta)" />
            <CartaoValor rotulo="Vencido (não pago)" valor={moeda(r.vencido)} cor={r.vencido ? 'var(--cor-negativo)' : undefined} />
            <CartaoValor rotulo="Aportes do mês" valor={moeda(r.aportes)} detalhe={r.aportes ? `✔ ${moeda(r.aportes_pagos)} já aportado` : undefined} />
          </Grade>
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(280px, 330px) minmax(0, 1fr)', gap: 16, alignItems: 'start' }}>
            <Secao titulo={editando ? 'Editando gasto' : 'Novo gasto'} cor={editando ? 'var(--mantine-primary-color-filled)' : undefined}>
              <Stack gap="sm">
                <TextInput label="Descrição" value={form.descricao} onChange={(e) => setForm({ ...form, descricao: e.currentTarget.value })} />
                <Autocomplete label="Categoria" data={d.categorias} value={form.categoria} onChange={(v) => setForm({ ...form, categoria: v })} />
                <NumberInput label="Valor" value={form.valor} onChange={(v) => setForm({ ...form, valor: v })} prefix="R$ " thousandSeparator="." decimalSeparator="," decimalScale={2} min={0} hideControls
                  onKeyDown={(e) => e.key === 'Enter' && salvar()} />
                <DateInput label="Vencimento / data" value={form.data} onChange={(v) => setForm({ ...form, data: v as any })} valueFormat="DD/MM/YYYY" />
                {!editando && (
                  <>
                    <Group gap="xs" align="flex-end" wrap="nowrap">
                      <NumberInput label="Repetir por" value={form.repeticoes} onChange={(v) => setForm({ ...form, repeticoes: v })} allowDecimal={false} min={1} max={form.frequencia === 'semanal' ? 520 : 120} w={100} />
                      <Select data={[{ value: 'mensal', label: 'mês(es)' }, { value: 'semanal', label: 'semana(s)' }]} value={form.frequencia} onChange={(v) => v && setForm({ ...form, frequencia: v })} allowDeselect={false} style={{ flex: 1 }} />
                    </Group>
                    <Switch label="Já está pago" checked={form.pago} onChange={(e) => setForm({ ...form, pago: e.currentTarget.checked })} />
                  </>
                )}
                <TextInput label="Observações" value={form.observacoes} onChange={(e) => setForm({ ...form, observacoes: e.currentTarget.value })} />
                <Button leftSection={editando ? <IconDeviceFloppy size={16} /> : <IconPlus size={16} />} loading={ocupado} onClick={salvar}>{editando ? 'Salvar alterações' : 'Adicionar gasto'}</Button>
                {editando && <Button variant="default" onClick={() => { setEditando(null); setForm(formVazio()) }}>Cancelar edição</Button>}
                <Text size="xs" c="dimmed">“Repetir” lança o mesmo valor nos meses ou semanas seguintes (parcelas, assinaturas).</Text>
              </Stack>
            </Secao>
            <Secao titulo={`Gastos de ${MESES[mes - 1]}`} descricao="Dois cliques para editar."
              acoes={<>
                <Button size="xs" color="green" variant="light" leftSection={<IconCheck size={14} />} disabled={!sel}
                  onClick={() => sel && executar(() => api.put(`/gastos/${sel.id}/pago`, { pago: !sel.pago }), { recarregar })}>{sel?.pago ? 'Marcar não pago' : 'Marcar pago'}</Button>
                <Button size="xs" variant="default" leftSection={<IconEdit size={14} />} disabled={!sel} onClick={() => sel && editar(sel)}>Editar</Button>
                <Button size="xs" variant="default" color="red" leftSection={<IconTrash size={14} />} disabled={!sel} onClick={() => sel && remover(sel)}>Remover</Button>
                <Button size="xs" variant="light" leftSection={<IconTrendingUp size={14} />} disabled={!sel?.investimento} onClick={() => setAporte(sel)}>Ativo(s) do aporte</Button>
              </>}>
              <Tabela<Gasto & { cor?: string }> linhas={d.gastos.map((g) => ({ ...g, cor: SITUACAO[g.situacao].cor }))} maxLinhasAuto={14} selecao="uma" idDaLinha={(g) => String(g.id)}
                aoSelecionar={(ls) => setSel(ls[0] ?? null)} aoDuploClique={editar} vazio="Nenhum gasto neste mês."
                colunas={[
                  col.data('data_vencimento', 'Vencimento'),
                  col.texto('descricao', 'Descrição', { minWidth: 200 }),
                  col.centro('categoria', 'Categoria'),
                  col.centro('ativo', 'Ativo(s)', {
                    valueGetter: (p: any) => {
                      const g = p.data as Gasto
                      if (!g?.investimento) return ''
                      if (!g.itens?.length) return '—'
                      return g.itens.map((i) => i.ticker + (i.quantidade ? ` (${fmtQtd(Math.round(i.quantidade * 100) / 100)})` : '')).join(', ')
                        + (g.itens.some((i) => i.grupo) ? ' 🔗' : '')
                    },
                  }),
                  col.moeda('valor', 'Valor'),
                  col.centro('situacao', 'Status', { valueFormatter: (p: any) => SITUACAO[p.value as Gasto['situacao']]?.texto ?? '' }),
                ]} />
            </Secao>
          </div>

          <SimpleGrid cols={{ base: 1, xl: 2 }}>
            <Secao titulo="Despesas por categoria" descricao="Mês selecionado, sem aportes.">
              {Object.keys(r.por_categoria).length === 0 ? <Text c="dimmed" size="sm">Nenhuma despesa neste mês.</Text> : (() => {
                const ent = Object.entries(r.por_categoria).sort((a, b) => b[1] - a[1])
                return <Grafico altura={Math.max(160, ent.length * 34 + 30)} opcao={{
                  ...barrasHorizontais(ent.map((e) => e[0]), ent.map((e) => e[1]), ''),
                  grid: { top: 8, right: 150 },
                  tooltip: { trigger: 'item', formatter: (p: any) => `${p.name}<br/><b>${moeda(p.value)}</b> · ${pct(r.total ? (p.value / r.total) * 100 : 0, 1)}` },
                  series: [{ ...(barrasHorizontais(ent.map((e) => e[0]), ent.map((e) => e[1]), '').series as any[])[0], label: { show: true, position: 'right', color: 'inherit', textBorderWidth: 0, formatter: (p: any) => `${moeda(p.value)} (${numero(r.total ? (p.value / r.total) * 100 : 0, 1)}%)` } }],
                }} />
              })()}
            </Secao>
            <Secao titulo={`Resumo de ${ano}`} descricao={`Despesas ${moeda(d.total_ano)} · média ${moeda(d.media_ano)}/mês · aportes ${moeda(d.aportes_ano)}. Clique num mês para abri-lo.`}>
              <Tabela<Record<string, any>> linhas={d.ano.map((l) => ({ ...l, negrito: l.mes === mes }))} maxLinhasAuto={12} aoClicar={(l) => setMes(l.mes)}
                colunas={[
                  col.texto('mes', 'Mês', { valueFormatter: (p: any) => MESES[p.value - 1] }),
                  col.moeda('total', 'Total'), col.moeda('pago', 'Pago'), col.moeda('a_pagar', 'A pagar'),
                  col.moeda('aportes', 'Aportes', { valueFormatter: (p: any) => (p.value ? moeda(p.value) : '—') }),
                ]} />
            </Secao>
          </SimpleGrid>

          {inv && (
            <Secao titulo={<Group gap="sm">Investimentos
              {inv.planos.length > 0 && <Badge variant="light" color={inv.variacao >= 0 ? 'green' : 'red'}>{sinal(inv.variacao)} {moeda(Math.abs(inv.variacao))} ({sinal(inv.variacao)}{numero(Math.abs(inv.variacao_pct), 2)}%)</Badge>}
            </Group>}
              descricao={inv.planos.length ? `Aportado ${moeda(inv.total_aportado)} · vale hoje ${moeda(inv.total_atual)}. Valor atual = cotas × preço atual do Dashboard. Só aportes pagos contam.` : 'Lance um gasto com a categoria “Investimento” para acompanhar um plano aqui.'}>
              {inv.planos.length > 0 && (
                <Tabela<Record<string, any>> linhas={inv.planos.map((p) => ({ ...p, cor: p.variacao > 0 ? 'positivo' : p.variacao < 0 ? 'negativo' : undefined }))} maxLinhasAuto={8}
                  totais={inv.planos.length > 1 ? [{ plano: 'TOTAL', aportado: inv.total_aportado, valor_atual: inv.total_atual, variacao: inv.variacao, variacao_pct: inv.variacao_pct }] : undefined}
                  colunas={[
                    col.texto('plano', 'Plano', { cellStyle: { fontWeight: 600 } }),
                    col.centro('ativos', 'Ativos', {
                      width: 150, sortable: false,
                      cellRenderer: (p: any) => (p.node?.rowPinned ? null : !(p.data.ativos as string[]).length ? '—' : (
                        <Button size="compact-xs" variant="subtle" leftSection={<IconPlus size={12} />} onClick={(e) => { e.stopPropagation(); setPlanoAtivos(p.data as Plano) }}>
                          informações ({p.data.ativos.length})
                        </Button>
                      )),
                    }),
                    col.centro('aportes', 'Aportes', { valueGetter: (p: any) => (p.node?.rowPinned ? '' : `${p.data.aportes_pagos}/${p.data.aportes_total}`) }),
                    col.moeda('aportado', 'Aportado'), col.moeda('valor_atual', 'Valor atual'),
                    col.moeda('variacao', 'Variação', { cellStyle: celula((p) => (p.value > 0 ? 'var(--cor-positivo)' : p.value < 0 ? 'var(--cor-negativo)' : null)) }),
                    col.pct('variacao_pct', '%'),
                    col.moeda('previsto', 'Total previsto'),
                  ]} />
              )}
              <Stack gap={2} mt="xs">
                {inv.planos.reduce((s, p) => s + p.sem_compra, 0) > 0 && <Text size="xs" c="dimmed">{inv.planos.reduce((s, p) => s + p.sem_compra, 0)} aporte(s) pago(s) sem compra registrada (contam pelo valor, sem variação) — use “Ativo(s) do aporte”.</Text>}
                {inv.planos.length > 0 && !d.tem_cotacoes && <Text size="xs" c="var(--cor-alerta)">Cotações ainda não carregadas — usando o preço médio de Meus Ativos.</Text>}
                {d.tem_cotacoes && d.sem_cotacao.length > 0 && <Text size="xs" c="var(--cor-alerta)">Sem cotação (usando preço médio): {d.sem_cotacao.join(', ')}.</Text>}
              </Stack>
            </Secao>
          )}
          {aporte && <JanelaAporte gastoId={aporte.id} aoFechar={() => setAporte(null)} />}
          <Modal opened={!!planoAtivos} onClose={() => setPlanoAtivos(null)} centered title={<Text fw={700}>Ativos do plano: {planoAtivos?.plano}</Text>}>
            {planoAtivos && (
              <Stack gap="xs">
                {planoAtivos.ativos.map((a) => (
                  <Group key={a} justify="space-between">
                    <Text fw={600}>{a}</Text>
                    <Text size="sm" c={a in planoAtivos.cotas ? undefined : 'dimmed'}>{a in planoAtivos.cotas ? `${fmtQtd(Math.round(planoAtivos.cotas[a] * 1e4) / 1e4)} cotas` : 'sem compra registrada'}</Text>
                  </Group>
                ))}
                <Text size="xs" c="dimmed">Cotas compradas com os aportes pagos deste plano. Aportado {moeda(planoAtivos.aportado)} · vale hoje {moeda(planoAtivos.valor_atual)}.</Text>
              </Stack>
            )}
          </Modal>
        </>
      )}
    </Pagina>
  )
}

type Outro = Gasto & { na_mesma_compra: boolean }
type DadosAporte = { gasto: Gasto; itens: ItemAporte[]; outros: Outro[]; ativos: string[] }
type Linha = { ticker: string | null; qtd: string | number; preco: string | number }

// Mesma regra do servidor: proporcional ao valor de cada aporte, o último leva o resto.
function dividir(q: number, valores: number[]) {
  const total = valores.reduce((s, v) => s + v, 0) || 1
  const r6 = (x: number) => Math.round(x * 1e6) / 1e6
  const partes = valores.slice(0, -1).map((v) => r6((q * v) / total))
  return [...partes, r6(q - partes.reduce((s, x) => s + x, 0))]
}

function JanelaAporte({ gastoId, aoFechar }: { gastoId: number; aoFechar: () => void }) {
  const q = useQuery({ queryKey: ['gasto-aporte', gastoId], queryFn: () => api.get<DadosAporte>(`/gastos/${gastoId}/aporte`), gcTime: 0 })
  const d = q.data
  return (
    <Modal opened onClose={aoFechar} centered size="xl" title={<Text fw={700}>Ativo(s) do aporte{d ? `: ${d.gasto.descricao}` : ''}</Text>}>
      {!d ? <Carregando /> : <FormAporte d={d} aoFechar={aoFechar} />}
    </Modal>
  )
}

function FormAporte({ d, aoFechar }: { d: DadosAporte; aoFechar: () => void }) {
  const g = d.gasto
  const { executar, ocupado } = useAcao()
  const linhaVazia = (): Linha => ({ ticker: null, qtd: '', preco: '' })
  const [linhas, setLinhas] = useState<Linha[]>(d.itens.length
    ? d.itens.map((i) => ({ ticker: i.ticker, qtd: i.quantidade ? Math.round(i.quantidade * 1e6) / 1e6 : '', preco: i.quantidade && i.preco ? i.preco : '' }))
    : [linhaVazia()])
  const [outros, setOutros] = useState<number[]>(d.outros.filter((o) => o.na_mesma_compra).map((o) => o.id))
  const [proximas, setProximas] = useState(!!g.grupo_recorrencia)

  const mudar = (i: number, campo: Partial<Linha>) => setLinhas(linhas.map((l, j) => (j === i ? { ...l, ...campo } : l)))
  const preenchidas = linhas.filter((l) => l.ticker)
  const usados = new Set(preenchidas.map((l) => l.ticker))
  const compras = preenchidas.filter((l) => Number(l.qtd) > 0 && Number(l.preco) > 0)
  const aportes = [g, ...d.outros.filter((o) => outros.includes(o.id))]
  const previsto = aportes.reduce((s, a) => s + a.valor, 0)
  const total = compras.reduce((s, l) => s + Number(l.qtd) * Number(l.preco), 0)
  const partes = compras.map((l) => dividir(Number(l.qtd), aportes.map((a) => a.valor)))

  async function salvar(desvincular = false) {
    if (!desvincular && !preenchidas.length) return avisarErro('Escolha pelo menos um ativo de Meus Ativos.')
    for (const l of preenchidas) {
      if ((l.qtd === '') !== (l.preco === '')) return avisarErro(`${l.ticker}: preencha a quantidade E o valor por cota (ou deixe os dois em branco).`)
    }
    if (aportes.length > 1 && !compras.length) return avisarErro('Para usar a compra em vários aportes, preencha a quantidade e o valor por cota.')
    const corpo = desvincular ? { itens: [], outros: [], aplicar_proximas: proximas } : {
      itens: preenchidas.map((l) => ({ ticker: l.ticker, quantidade: l.qtd === '' ? null : Number(l.qtd), preco: l.preco === '' ? null : Number(l.preco) })),
      outros, aplicar_proximas: proximas,
    }
    if (await executar(() => api.put(`/gastos/${g.id}/aporte`, corpo), { recarregar })) aoFechar()
  }

  return (
    <Stack>
      <Text size="sm" c="dimmed">Valor previsto {moeda(g.valor)} · vencimento {data(g.data_vencimento)}</Text>
      <Secao titulo="Ativos comprados" descricao="Uma linha por ativo. Deixe quantidade e valor em branco para só escolher o ativo (ex.: parcela futura).">
        <Stack gap="xs">
          {linhas.map((l, i) => (
            <Group key={i} gap="xs" align="flex-end" wrap="nowrap">
              <Select label={i === 0 ? 'Ativo (Meus Ativos)' : undefined} placeholder="Ativo" searchable style={{ flex: 1 }} value={l.ticker}
                data={d.ativos.map((t) => ({ value: t, label: t, disabled: usados.has(t) && t !== l.ticker }))} onChange={(v) => mudar(i, { ticker: v })} />
              <NumberInput label={i === 0 ? 'Quantidade de cotas' : undefined} placeholder="Qtd." w={150} value={l.qtd} onChange={(v) => mudar(i, { qtd: v })}
                decimalSeparator="," decimalScale={6} min={0} hideControls />
              <NumberInput label={i === 0 ? 'Valor pago por cota' : undefined} placeholder="R$" w={150} value={l.preco} onChange={(v) => mudar(i, { preco: v })}
                prefix="R$ " decimalSeparator="," thousandSeparator="." decimalScale={2} min={0} hideControls />
              <Text size="sm" w={110} ta="right" mb={8}>{Number(l.qtd) > 0 && Number(l.preco) > 0 ? moeda(Number(l.qtd) * Number(l.preco)) : ''}</Text>
              <ActionIcon variant="subtle" color="red" mb={4} disabled={linhas.length === 1 && !l.ticker}
                onClick={() => setLinhas(linhas.length === 1 ? [linhaVazia()] : linhas.filter((_, j) => j !== i))}><IconTrash size={16} /></ActionIcon>
            </Group>
          ))}
          <Group justify="space-between">
            <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => setLinhas([...linhas, linhaVazia()])}>Adicionar ativo</Button>
            {total > 0 && (
              <Text size="sm" fw={600}>Total da compra: {moeda(total)}{Math.abs(total - previsto) >= 0.005 && <Text span c="dimmed" fw={400}> ({total > previsto ? '+' : '−'} {moeda(Math.abs(total - previsto))} vs. previsto{aportes.length > 1 ? ' dos aportes marcados' : ''})</Text>}</Text>
            )}
          </Group>
        </Stack>
      </Secao>
      {d.outros.length > 0 && (
        <Secao titulo="Usar a mesma compra para outros aportes" descricao="Marque os investimentos pagos com esta compra. Cada ativo é dividido pelo valor de cada aporte (ex.: aportes de R$ 1.000 e R$ 500 ficam com 2/3 e 1/3 das cotas).">
          <Stack gap={4}>
            {d.outros.map((o) => (
              <Checkbox key={o.id} checked={outros.includes(o.id)} onChange={(e) => setOutros(e.currentTarget.checked ? [...outros, o.id] : outros.filter((x) => x !== o.id))}
                label={`${data(o.data_vencimento)} · ${o.descricao} · ${moeda(o.valor)}${o.itens.length && !o.na_mesma_compra ? ` (ativo ${o.itens.map((x) => x.ticker).join(', ')})` : ''}`} />
            ))}
            {aportes.length > 1 && compras.length > 0 && (
              <Stack gap={0} mt={4}>
                {aportes.map((a, k) => (
                  <Text key={a.id} size="xs">→ {a.descricao}: {compras.map((l, j) => `${l.ticker} ${fmtQtd(Math.round(partes[j][k] * 1e4) / 1e4)}`).join(' · ')}
                    {' '}({moeda(compras.reduce((s, l, j) => s + partes[j][k] * Number(l.preco), 0))})</Text>
                ))}
              </Stack>
            )}
          </Stack>
        </Secao>
      )}
      <Text size="xs" c="dimmed">Ao salvar com quantidade e valor por cota, os aportes marcados ficam pagos (Investimento não mexe no Saldo Corretora).</Text>
      {aportes.some((a) => a.grupo_recorrencia) && <Switch label="Usar estes ativos também nas próximas parcelas não pagas dos planos" checked={proximas} onChange={(e) => setProximas(e.currentTarget.checked)} />}
      <Group justify="flex-end">
        {g.itens.length > 0 && <Button variant="light" color="red" onClick={() => salvar(true)}>Desvincular</Button>}
        <Button variant="default" onClick={aoFechar}>Cancelar</Button>
        <Button loading={ocupado} onClick={() => salvar()}>Salvar</Button>
      </Group>
    </Stack>
  )
}
