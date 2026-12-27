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
  situacao: 'pago' | 'vencido' | 'hoje' | 'a_pagar'; investimento: boolean; ativo_aporte: string | null; quantidade_aporte: number | null
  preco_aporte: number | null; grupo_compra_aporte: string | null; grupo_recorrencia: string | null
}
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
        ['Vencimento', 'Descrição', 'Categoria', 'Valor', 'Pago', 'Ativo do aporte', 'Qtd. cotas', 'Preço por cota'],
        ls.map((g) => [data(g.data_vencimento), g.descricao, g.categoria ?? '', g.valor, g.pago ? 'Sim' : 'Não', g.ativo_aporte ?? '', g.quantidade_aporte, g.preco_aporte]))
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
                <Button size="xs" variant="light" leftSection={<IconTrendingUp size={14} />} disabled={!sel?.investimento} onClick={() => setAporte(sel)}>Ativo do aporte</Button>
              </>}>
              <Tabela<Gasto & { cor?: string }> linhas={d.gastos.map((g) => ({ ...g, cor: SITUACAO[g.situacao].cor }))} maxLinhasAuto={14} selecao="uma" idDaLinha={(g) => String(g.id)}
                aoSelecionar={(ls) => setSel(ls[0] ?? null)} aoDuploClique={editar} vazio="Nenhum gasto neste mês."
                colunas={[
                  col.data('data_vencimento', 'Vencimento'),
                  col.texto('descricao', 'Descrição', { minWidth: 200 }),
                  col.centro('categoria', 'Categoria'),
                  col.centro('ativo', 'Ativo', {
                    valueGetter: (p: any) => {
                      const g = p.data as Gasto
                      if (!g?.investimento) return ''
                      if (!g.ativo_aporte) return '—'
                      return g.ativo_aporte + (g.quantidade_aporte ? ` (${fmtQtd(Math.round(g.quantidade_aporte * 100) / 100)})${g.grupo_compra_aporte ? ' 🔗' : ''}` : '')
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
                    col.texto('ativos', 'Ativo', { valueGetter: (p: any) => (p.node?.rowPinned ? '' : (p.data.ativos as string[]).map((a) => (a in p.data.cotas ? `${a} (${fmtQtd(p.data.cotas[a])})` : a)).join(', ') || '—') }),
                    col.centro('aportes', 'Aportes', { valueGetter: (p: any) => (p.node?.rowPinned ? '' : `${p.data.aportes_pagos}/${p.data.aportes_total}`) }),
                    col.moeda('aportado', 'Aportado'), col.moeda('valor_atual', 'Valor atual'),
                    col.moeda('variacao', 'Variação', { cellStyle: celula((p) => (p.value > 0 ? 'var(--cor-positivo)' : p.value < 0 ? 'var(--cor-negativo)' : null)) }),
                    col.pct('variacao_pct', '%'),
                    col.moeda('previsto', 'Total previsto'),
                  ]} />
              )}
              <Stack gap={2} mt="xs">
                {inv.planos.reduce((s, p) => s + p.sem_compra, 0) > 0 && <Text size="xs" c="dimmed">{inv.planos.reduce((s, p) => s + p.sem_compra, 0)} aporte(s) pago(s) sem compra registrada (contam pelo valor, sem variação) — use “Ativo do aporte”.</Text>}
                {inv.planos.length > 0 && !d.tem_cotacoes && <Text size="xs" c="var(--cor-alerta)">Cotações ainda não carregadas — usando o preço médio de Meus Ativos.</Text>}
                {d.tem_cotacoes && d.sem_cotacao.length > 0 && <Text size="xs" c="var(--cor-alerta)">Sem cotação (usando preço médio): {d.sem_cotacao.join(', ')}.</Text>}
              </Stack>
            </Secao>
          )}
          {aporte && <JanelaAporte gastoId={aporte.id} aoFechar={() => setAporte(null)} />}
        </>
      )}
    </Pagina>
  )
}

type DadosAporte = { gasto: Gasto; outros: Gasto[]; quantidade_compra: number | null; ativos: string[] }

function JanelaAporte({ gastoId, aoFechar }: { gastoId: number; aoFechar: () => void }) {
  const q = useQuery({ queryKey: ['gasto-aporte', gastoId], queryFn: () => api.get<DadosAporte>(`/gastos/${gastoId}/aporte`), gcTime: 0 })
  const d = q.data
  return (
    <Modal opened onClose={aoFechar} centered size="lg" title={<Text fw={700}>Ativo do aporte{d ? `: ${d.gasto.descricao}` : ''}</Text>}>
      {!d ? <Carregando /> : <FormAporte d={d} aoFechar={aoFechar} />}
    </Modal>
  )
}

function FormAporte({ d, aoFechar }: { d: DadosAporte; aoFechar: () => void }) {
  const g = d.gasto
  const grupo = g.grupo_compra_aporte
  const { executar, ocupado } = useAcao()
  const [ticker, setTicker] = useState<string | null>(g.ativo_aporte)
  const [qtd, setQtd] = useState<string | number>(d.quantidade_compra ? Math.round(d.quantidade_compra * 1e6) / 1e6 : '')
  const [preco, setPreco] = useState<string | number>(g.preco_aporte && g.quantidade_aporte ? g.preco_aporte : '')
  const [outros, setOutros] = useState<number[]>(d.outros.filter((o) => grupo && o.grupo_compra_aporte === grupo).map((o) => o.id))
  const [proximas, setProximas] = useState(!!g.grupo_recorrencia)
  const q = Number(qtd) || 0, p = Number(preco) || 0
  const aportes = [g, ...d.outros.filter((o) => outros.includes(o.id))]
  const previsto = aportes.reduce((s, a) => s + a.valor, 0)
  const total = q * p
  const divisao = useQuery({
    queryKey: ['dividir', q, aportes.map((a) => a.valor)], enabled: q > 0 && aportes.length > 1,
    queryFn: () => api.post<number[]>('/gastos/dividir', { quantidade: q, valores: aportes.map((a) => a.valor) }),
  })

  async function salvar(desvincular = false) {
    if (!desvincular && !ticker) return avisarErro('Selecione um ativo de Meus Ativos.')
    const corpo = desvincular ? { ticker: null, aplicar_proximas: proximas }
      : { ticker, quantidade: qtd === '' ? null : q, preco: preco === '' ? null : p, outros, aplicar_proximas: proximas }
    if (await executar(() => api.put(`/gastos/${g.id}/aporte`, corpo), { recarregar })) aoFechar()
  }

  return (
    <Stack>
      <Text size="sm" c="dimmed">Valor previsto {moeda(g.valor)} · vencimento {data(g.data_vencimento)}</Text>
      <Select label="Ativo (Meus Ativos)" data={d.ativos} value={ticker} onChange={setTicker} searchable />
      <Group grow>
        <NumberInput label="Quantidade de cotas" value={qtd} onChange={setQtd} decimalSeparator="," decimalScale={6} min={0} hideControls />
        <NumberInput label="Valor pago por cota" value={preco} onChange={setPreco} prefix="R$ " decimalSeparator="," thousandSeparator="." decimalScale={2} min={0} hideControls />
      </Group>
      {total > 0 && (
        <Text size="sm" fw={600}>Total da compra: {moeda(total)}{Math.abs(total - previsto) >= 0.005 && <Text span c="dimmed" fw={400}> ({total > previsto ? '+' : '−'} {moeda(Math.abs(total - previsto))} vs. previsto)</Text>}</Text>
      )}
      <Text size="xs" c="dimmed">Ao salvar com quantidade e valor por cota, o aporte é marcado como pago (Investimento não mexe no Saldo Corretora). Para só escolher o ativo de uma parcela futura, deixe quantidade e valor em branco.</Text>
      {d.outros.length > 0 && (
        <Secao titulo="Usar a mesma compra para outros aportes" descricao="Ex.: 100 ações de um exercício para um aporte de R$ 1.000 e outro de R$ 500. A quantidade é dividida pelo valor de cada aporte.">
          <Stack gap={4}>
            {d.outros.map((o) => (
              <Checkbox key={o.id} checked={outros.includes(o.id)} onChange={(e) => setOutros(e.currentTarget.checked ? [...outros, o.id] : outros.filter((x) => x !== o.id))}
                label={`${data(o.data_vencimento)} · ${o.descricao} · ${moeda(o.valor)}${o.ativo_aporte && o.grupo_compra_aporte !== grupo ? ` (ativo ${o.ativo_aporte})` : ''}`} />
            ))}
            {divisao.data && aportes.length > 1 && p > 0 && aportes.map((a, i) => (
              <Text key={a.id} size="xs">→ {a.descricao}: {fmtQtd(Math.round(divisao.data[i] * 1e4) / 1e4)} cotas ({moeda(divisao.data[i] * p)})</Text>
            ))}
          </Stack>
        </Secao>
      )}
      {g.grupo_recorrencia && <Switch label="Usar este ativo também nas próximas parcelas não pagas do plano" checked={proximas} onChange={(e) => setProximas(e.currentTarget.checked)} />}
      <Group justify="flex-end">
        {g.ativo_aporte && <Button variant="light" color="red" onClick={() => salvar(true)}>Desvincular</Button>}
        <Button variant="default" onClick={aoFechar}>Cancelar</Button>
        <Button loading={ocupado} onClick={() => salvar()}>Salvar</Button>
      </Group>
    </Stack>
  )
}
