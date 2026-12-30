// Simular: posição simulada em opções (cópia editável da real), simulação monetária com fila de ordens e margem B3.
import { useEffect, useMemo, useState } from 'react'
import {
  Button, Group, Stack, Text, TextInput, NumberInput, SegmentedControl, Modal, Badge, ActionIcon, Tooltip, Switch, SimpleGrid,
} from '@mantine/core'
import { modals } from '@mantine/modals'
import { useQuery } from '@tanstack/react-query'
import {
  IconPlus, IconTrash, IconRefresh, IconArrowUp, IconArrowDown, IconCheck, IconPlayerPlay, IconBuildingBank, IconScale,
  IconSend,
} from '@tabler/icons-react'
import { api, useAcao, avisarErro, avisarOk, useTarefa } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar, CartaoValor, Grade } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { moeda, numero, inteiro, lerNumero } from '../formatacao'

type Opcao = { ticker: string; ativo_base: string; tipo_opcao: string; quantidade: number; preco_medio: number | null; projetada?: number; strike?: number | null; strike_venc?: string }
type Strikes = Record<string, { strike: number; vencimento?: string }>
type Dados = {
  opcoes: Opcao[]; saldo_corretora: number
  resultado: { total_comprado: number; total_vendido: number; resultado_liquido: number; sem_preco: string[] }
}
type Ordem = { id: number; ticker: string; operacao: 'Compra' | 'Venda'; quantidade: number; preco: number; concluida: boolean }
type LinhaFila = Ordem & { valor: number; saldo_apos: number }
type TotalMargem = { saldo: number | null; detalhes: Record<string, number | null> }
type Margem = { por_tipo: Record<string, TotalMargem>; blocos: { ativo: string; tipo: string; opcoes: number; saldo: number | null; detalhes: Record<string, number | null> }[] }

const CHAVE_FILA = 'simular_fila'
const CHAVE_SALDO = 'simular_saldo_inicial'
const lerFila = (): Ordem[] => { try { return JSON.parse(localStorage.getItem(CHAVE_FILA) ?? '[]') } catch { return [] } }

export default function Simular() {
  const [filtro, setFiltro] = useState('ambas')
  const [monetario, setMonetario] = useState(() => localStorage.getItem('simular_monetario') === '1')
  const q = useQuery({ queryKey: ['simular', filtro], queryFn: () => api.get<Dados>(`/simular?filtro=${filtro}`) })
  // Strike real (Opções.net): consulta separada e lenta, não segura a tabela
  const qStrikes = useQuery({
    queryKey: ['simular-strikes', [...new Set((q.data?.opcoes ?? []).map((o) => o.ticker))].sort().join(',')],
    queryFn: () => api.get<Strikes>('/simular/strikes'), enabled: !!q.data, staleTime: 30 * 60_000, retry: 1,
  })
  const { executar } = useAcao()
  const [ticker, setTicker] = useState('')
  const [qtd, setQtd] = useState<string | number>('')
  const [operacao, setOperacao] = useState('Compra')
  const [preco, setPreco] = useState<string | number>('')
  const [selecao, setSelecao] = useState<Opcao[]>([])
  const [fila, setFila] = useState<Ordem[]>(lerFila)
  const [saldoInicial, setSaldoInicial] = useState<number | null>(() => lerNumero(localStorage.getItem(CHAVE_SALDO)))
  const [margem, setMargem] = useState<Margem | null>(null)
  const tarefaMargem = useTarefa<Margem>((t) => {
    if (t.estado === 'erro') avisarErro(t.erro, 'Erro na consulta de margem (B3)')
    else if (t.resultado) setMargem(t.resultado)
  })

  useEffect(() => localStorage.setItem(CHAVE_FILA, JSON.stringify(fila)), [fila])
  useEffect(() => { if (saldoInicial !== null) localStorage.setItem(CHAVE_SALDO, String(saldoInicial)) }, [saldoInicial])
  useEffect(() => localStorage.setItem('simular_monetario', monetario ? '1' : '0'), [monetario])
  useEffect(() => { if (saldoInicial === null && q.data) setSaldoInicial(q.data.saldo_corretora) }, [q.data, saldoInicial])

  const d = q.data
  const linhas = useMemo(() => {
    const st = qStrikes.data ?? {}
    const ls = [...(d?.opcoes ?? [])].sort((a, b) => (a.ativo_base + a.ticker).localeCompare(b.ativo_base + b.ticker))
      .map((o) => ({ ...o, strike: st[o.ticker]?.strike ?? null, strike_venc: st[o.ticker]?.vencimento }))
    if (!monetario) return ls
    return ls.map((o) => ({
      ...o,
      projetada: o.quantidade + fila.filter((f) => f.ticker === o.ticker).reduce((s, f) => s + (f.operacao === 'Compra' ? f.quantidade : -f.quantidade), 0),
    }))
  }, [d, monetario, fila, qStrikes.data])

  if (q.error) return <ErroCarregar erro={q.error} />
  if (!d) return <Carregando />
  const recarregar = ['simular']

  async function adicionar() {
    const p = monetario ? lerNumero(preco) : null
    const ok = await executar(() => api.post('/simular/ajustar', { ticker, quantidade: Number(qtd), operacao, preco: p }), { recarregar })
    if (ok) { setTicker(''); setQtd(''); setPreco('') }
  }

  function editar(o: Opcao, campo: string, valor: unknown) {
    const n = lerNumero(String(valor ?? ''))
    if (n === null) { q.refetch(); return avisarErro('Informe um número válido.') }
    if (campo === 'preco_medio') return executar(() => api.put(`/simular/${o.ticker}/preco`, { valor: n }), { recarregar })
    const inteiroN = Math.trunc(n)
    const gravar = () => executar(() => api.put(`/simular/${o.ticker}/quantidade`, { valor: inteiroN }), { recarregar })
    if (inteiroN === 0) {
      modals.openConfirmModal({
        title: 'Remover ticker?', children: <Text size="sm">Quantidade 0 remove {o.ticker} da simulação. Continuar?</Text>,
        labels: { confirm: 'Remover', cancel: 'Cancelar' }, onConfirm: gravar, onCancel: () => q.refetch(),
      })
    } else gravar()
  }

  function remover() {
    const o = selecao[0]
    if (o) executar(() => api.delete(`/simular/${o.ticker}`), { recarregar }).then(() => setSelecao([]))
  }

  function resetar() {
    modals.openConfirmModal({
      title: 'Resetar simulação',
      children: <Text size="sm">Isso descarta todas as alterações da simulação (incluindo preços definidos e a fila de ordens) e recarrega sua posição real. Continuar?</Text>,
      labels: { confirm: 'Resetar', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: async () => {
        const r = await executar(() => api.post<{ total: number }>('/simular/resetar'), { recarregar })
        if (r) { setFila([]); setFiltro('ambas'); avisarOk(`Posição real recarregada: ${r.total} ticker(s) na simulação.`, 'Simulação resetada') }
      },
    })
  }

  async function consultarMargem() {
    setMargem(null)
    try { tarefaMargem.acompanhar(await api.post(`/simular/margem-b3?filtro=${filtro}`)) } catch (e) { avisarErro(e) }
  }

  // Soma da seleção (vendidas e compradas à parte)
  const vendidas = selecao.filter((o) => o.quantidade < 0)
  const compradas = selecao.filter((o) => o.quantidade > 0)
  const somaV = vendidas.reduce((s, o) => s - o.quantidade, 0)
  const somaC = compradas.reduce((s, o) => s + o.quantidade, 0)
  const calls = linhas.filter((o) => o.tipo_opcao === 'CALL').length
  const ativos = new Set(linhas.map((o) => o.ativo_base)).size

  return (
    <Pagina titulo="Simulação de Posição em Opções"
      subtitulo="Uma cópia da sua posição real para testar montagens sem mexer na carteira. Nada aqui altera a posição real."
      acoes={<>
        <Button variant="default" leftSection={<IconRefresh size={16} />} onClick={resetar}>Resetar (posição real)</Button>
        <Switch label="Simulação monetária" checked={monetario} onChange={(e) => setMonetario(e.currentTarget.checked)} />
        {!monetario && (
          <Button leftSection={<IconScale size={16} />} loading={tarefaMargem.rodando} onClick={consultarMargem}>Consultar margem (B3)</Button>
        )}
      </>}>

      {monetario && (
        <Grade min={200}>
          <CartaoValor rotulo="Total comprado" valor={moeda(d.resultado.total_comprado)} />
          <CartaoValor rotulo="Total vendido" valor={moeda(d.resultado.total_vendido)} />
          <CartaoValor rotulo="Resultado líquido" destaque valor={(d.resultado.resultado_liquido >= 0 ? '+' : '') + moeda(d.resultado.resultado_liquido)}
            cor={d.resultado.resultado_liquido >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'} />
        </Grade>
      )}
      {monetario && d.resultado.sem_preco.length > 0 && (
        <Nota cor="yellow" titulo="Sem preço definido (não entram na soma)">{d.resultado.sem_preco.join(', ')}</Nota>
      )}
      {margem && (
        <Secao titulo="Resultado da consulta de margem (B3)" cor="var(--mantine-primary-color-filled)"
          acoes={<Button size="xs" variant="subtle" onClick={() => setMargem(null)}>Fechar</Button>}>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            {(['CALL', 'PUT'] as const).filter((t) => margem.por_tipo[t]).map((t) => {
              const tot = margem.por_tipo[t]
              return (
                <div key={t}>
                  <Text fw={700} size="lg" c={(tot.saldo ?? 0) >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'}>
                    {t === 'CALL' ? 'Opções de compra' : 'Opções de venda'}: {tot.saldo != null ? moeda(tot.saldo) : 'não encontrado'}
                  </Text>
                  <Stack gap={2} mt={4}>
                    {Object.entries(tot.detalhes).filter(([, v]) => v != null).map(([k, v]) => (
                      <Group key={k} justify="space-between" maw={420}><Text size="sm" c="dimmed">{k}</Text><Text size="sm">{moeda(v as number)}</Text></Group>
                    ))}
                  </Stack>
                  <Stack gap={0} mt="xs">
                    {margem.blocos.filter((b) => b.tipo === t).map((b, i) => (
                      <Text key={i} size="xs" c="dimmed">{b.ativo} · {b.opcoes} opç{b.opcoes > 1 ? 'ões' : 'ão'} · saldo {b.saldo != null ? moeda(b.saldo) : '-'}</Text>
                    ))}
                  </Stack>
                </div>
              )
            })}
          </SimpleGrid>
          <Text size="xs" c="dimmed" mt="sm">Opções de compra nunca são calculadas junto com opções de venda. Em cada tipo, até 20 opções vão num cálculo só (limite do simulador); passando disso, as da BOVA são calculadas à parte e as demais juntas, ou cada ativo-objeto separado se ainda passarem de 20. Os totais de compra e de venda não são somados, porque as margens são contabilizadas de forma diferente.</Text>
        </Secao>
      )}
      {tarefaMargem.rodando && <Nota titulo="Consultando o simulador da B3">{tarefaMargem.tarefa?.progresso || 'Aguarde...'}</Nota>}

      <Secao titulo="Adicionar ou ajustar na simulação">
        <Group align="flex-end">
          <TextInput label="Ticker da opção" value={ticker} onChange={(e) => setTicker(e.currentTarget.value.toUpperCase())} w={170} />
          <NumberInput label="Quantidade" value={qtd} onChange={setQtd} allowDecimal={false} min={1} thousandSeparator="." decimalSeparator="," w={130} hideControls />
          <SegmentedControl data={['Compra', 'Venda']} value={operacao} onChange={setOperacao} color={operacao === 'Compra' ? 'green' : 'red'} />
          {monetario && <NumberInput label="Preço (opcional)" value={preco} onChange={setPreco} decimalSeparator="," decimalScale={2} min={0} w={130} hideControls />}
          <Button leftSection={<IconPlus size={16} />} onClick={adicionar}>Adicionar / ajustar</Button>
        </Group>
      </Secao>

      <div style={{ display: 'grid', gridTemplateColumns: monetario ? 'minmax(0, 1.2fr) minmax(0, 1fr)' : '1fr', gap: 16 }}>
        <Secao
          titulo={<Group gap="xs">Posição simulada
            <Badge variant="light">{linhas.length} ticker(s){filtro === 'ambas' ? ` · ${calls} calls · ${linhas.length - calls} puts` : ''} · {ativos} ativo(s)</Badge>
          </Group>}
          descricao={monetario ? 'Dois cliques na quantidade ou no preço para editar. "Projetada" = quantidade após a fila de ordens.' : 'Dois cliques na quantidade para editar.'}
          acoes={<>
            <SegmentedControl size="xs" value={filtro} onChange={setFiltro} data={[{ value: 'ambas', label: 'Ambas' }, { value: 'calls', label: 'Calls' }, { value: 'puts', label: 'Puts' }]} />
            <Button variant="default" size="xs" color="red" leftSection={<IconTrash size={14} />} disabled={selecao.length !== 1} onClick={remover}>Remover</Button>
          </>}>
          {selecao.length > 0 && (
            <Group gap="md" mb="xs">
              <Text size="sm" fw={600}>Seleção: {selecao.length} opção(ões)</Text>
              {vendidas.length > 0 && <Text size="sm" c="var(--cor-negativo)">Vendidas: {inteiro(somaV)} ({vendidas.length})</Text>}
              {compradas.length > 0 && <Text size="sm" c="var(--cor-positivo)">Compradas: {inteiro(somaC)} ({compradas.length})</Text>}
              {vendidas.length > 0 && compradas.length > 0 && <Text size="sm">Saldo: {inteiro(somaC - somaV)}</Text>}
            </Group>
          )}
          <Tabela<Opcao> linhas={linhas} maxLinhasAuto={20} selecao="varias" idDaLinha={(o) => o.ticker} aoSelecionar={setSelecao}
            aoEditar={(o, c, v) => editar(o, c, v)} vazio="Nenhuma opção na simulação."
            colunas={[
              col.texto('ativo_base', 'Ativo', { cellStyle: { fontWeight: 600 } }),
              col.texto('ticker', 'Opção'),
              col.centro('tipo_opcao', 'Tipo'),
              col.numero<Opcao>('strike', 'Strike', 2, {
                valueFormatter: (p: any) => (p.value != null ? numero(p.value, 2) : qStrikes.isFetching ? '…' : '—'),
                tooltipValueGetter: (p: any) => p.value == null
                  ? (qStrikes.isFetching ? 'Buscando no Opções.net...' : 'Não encontrado no Opções.net')
                  : `Strike atual no Opções.net${p.data?.strike_venc ? ` · vencimento ${p.data.strike_venc.split('-').reverse().join('/')}` : ''}`,
              }),
              col.inteiro('quantidade', 'Quantidade', { editable: true, valueParser: (p: any) => p.newValue, cellStyle: celula((p) => (p.value > 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)')) }),
              ...(monetario ? [
                col.inteiro<Opcao>('projetada', 'Projetada', { cellStyle: celula((p) => (p.value !== p.data?.quantidade ? 'var(--cor-alerta)' : null)) }),
                col.numero<Opcao>('preco_medio', 'Preço', 2, {
                  editable: true, valueParser: (p: any) => p.newValue,
                  valueFormatter: (p: any) => (p.value == null ? 'definir' : numero(p.value, 2)),
                  cellStyle: celula((p) => (p.value == null ? 'var(--cor-alerta)' : null)),
                }),
              ] : []),
            ]} />
        </Secao>
        {monetario && <Planejamento fila={fila} setFila={setFila} saldoInicial={saldoInicial ?? d.saldo_corretora} setSaldoInicial={setSaldoInicial}
          saldoCorretora={d.saldo_corretora} selecionado={selecao.length === 1 ? selecao[0] : null} aoAplicar={() => q.refetch()} />}
      </div>
    </Pagina>
  )
}

// ---------- Planejamento: fila de ordens com saldo projetado ----------

function Planejamento({ fila, setFila, saldoInicial, setSaldoInicial, saldoCorretora, selecionado, aoAplicar }: {
  fila: Ordem[]; setFila: (f: Ordem[] | ((f: Ordem[]) => Ordem[])) => void; saldoInicial: number; setSaldoInicial: (v: number) => void
  saldoCorretora: number; selecionado: Opcao | null; aoAplicar: () => void
}) {
  const { executar, ocupado } = useAcao()
  const [qtdEnviar, setQtdEnviar] = useState<string | number>('')
  const [opEnviar, setOpEnviar] = useState<'Compra' | 'Venda'>('Venda')
  const [manual, setManual] = useState({ ticker: '', qtd: '' as string | number, preco: '' as string | number, op: 'Venda' as 'Compra' | 'Venda' })
  const [pedirPreco, setPedirPreco] = useState<Omit<Ordem, 'id' | 'concluida' | 'preco'> | null>(null)
  const [precoPedido, setPrecoPedido] = useState<string | number>('')
  const [sel, setSel] = useState<number | null>(null)

  let saldo = saldoInicial
  const linhas: LinhaFila[] = fila.map((o) => {
    const valor = o.quantidade * o.preco
    saldo += o.operacao === 'Compra' ? -valor : valor
    return { ...o, valor, saldo_apos: saldo }
  })

  function incluir(o: Omit<Ordem, 'id' | 'concluida'>) {
    setFila((f) => [...f, { ...o, id: Math.max(0, ...f.map((x) => x.id)) + 1, concluida: false }])
  }

  function enviarSelecionado() {
    if (!selecionado) return avisarErro('Selecione uma opção na tabela para enviar à fila.')
    const n = Number(qtdEnviar)
    if (!Number.isInteger(n) || n <= 0) return avisarErro('Informe uma quantidade inteira positiva.')
    const base = { ticker: selecionado.ticker, operacao: opEnviar, quantidade: n }
    if (selecionado.preco_medio == null) { setPrecoPedido(''); setPedirPreco(base) } else incluir({ ...base, preco: selecionado.preco_medio })
    setQtdEnviar('')
  }

  async function adicionarManual() {
    const t = manual.ticker.trim().toUpperCase()
    const n = Number(manual.qtd)
    if (!t || !manual.qtd) return avisarErro('Preencha ticker e quantidade.')
    if (!Number.isInteger(n) || n <= 0) return avisarErro('A quantidade deve ser inteira positiva.')
    if (!(await executar(() => api.get(`/simular/validar/${t}`)))) return
    const p = lerNumero(manual.preco)
    const base = { ticker: t, operacao: manual.op, quantidade: n }
    if (p === null) { setPrecoPedido(''); setPedirPreco(base) } else incluir({ ...base, preco: p })
    setManual({ ...manual, ticker: '', qtd: '', preco: '' })
  }

  function mover(dir: number) {
    const i = fila.findIndex((o) => o.id === sel)
    const j = i + dir
    if (i < 0 || j < 0 || j >= fila.length) return
    const nova = [...fila]
    ;[nova[i], nova[j]] = [nova[j], nova[i]]
    setFila(nova)
  }

  function aplicar() {
    if (!fila.length) return avisarErro('Não há ordens na fila para aplicar.')
    modals.openConfirmModal({
      title: 'Aplicar fila de ordens',
      children: <Text size="sm">Isso aplica {fila.length} ordem(ns) na posição simulada (estejam ou não marcadas como executadas). Continuar?</Text>,
      labels: { confirm: 'Aplicar', cancel: 'Cancelar' },
      onConfirm: async () => {
        const r = await executar(() => api.post<{ aplicadas: number; ignoradas: string[] }>('/simular/aplicar-fila', { ordens: fila }), { recarregar: ['simular'] })
        if (r) {
          setFila([]); aoAplicar()
          avisarOk(`${r.aplicadas} ordem(ns) aplicada(s) à posição simulada.${r.ignoradas.length ? ` Ignoradas (ticker inválido): ${r.ignoradas.join(', ')}` : ''}`)
        }
      },
    })
  }

  function editar(o: LinhaFila, campo: string, valor: unknown) {
    const n = lerNumero(String(valor ?? ''))
    if (n === null || n < 0 || (campo === 'quantidade' && Math.trunc(n) <= 0)) { setFila([...fila]); return avisarErro('Informe um número válido.') }
    setFila(fila.map((x) => (x.id === o.id ? { ...x, [campo]: campo === 'quantidade' ? Math.trunc(n) : n } : x)))
  }

  const final = linhas.length ? linhas[linhas.length - 1].saldo_apos : saldoInicial
  return (
    <Secao titulo="Planejamento de ordens" descricao="Monte a sequência de ordens e acompanhe o saldo da corretora após cada uma. Clique em ✓ para marcar como executada.">
      <Stack gap="sm">
        <Group align="flex-end" gap="xs">
          <NumberInput label="Saldo inicial" value={saldoInicial} onChange={(v) => setSaldoInicial(Number(v) || 0)} decimalSeparator="," thousandSeparator="." decimalScale={2} prefix="R$ " w={170} hideControls />
          <Tooltip label="Voltar ao saldo atual da corretora"><ActionIcon variant="default" size="lg" onClick={() => setSaldoInicial(saldoCorretora)}><IconBuildingBank size={18} /></ActionIcon></Tooltip>
          <div style={{ marginLeft: 'auto', textAlign: 'right' }}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={600}>Saldo final projetado</Text>
            <Text fw={700} size="lg" c={final >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'}>{moeda(final)}</Text>
          </div>
        </Group>
        <Group align="flex-end" gap="xs">
          <TextInput label="Selecionado" value={selecionado?.ticker ?? '—'} readOnly w={130} />
          <NumberInput label="Qtd" value={qtdEnviar} onChange={setQtdEnviar} allowDecimal={false} min={1} thousandSeparator="." decimalSeparator="," w={100} hideControls />
          <SegmentedControl size="sm" data={['Compra', 'Venda']} value={opEnviar} onChange={(v) => setOpEnviar(v as 'Compra' | 'Venda')} />
          <Button variant="light" leftSection={<IconSend size={16} />} disabled={!selecionado} onClick={enviarSelecionado}>Enviar à fila</Button>
        </Group>
        <Group align="flex-end" gap="xs">
          <TextInput label="Ordem manual" placeholder="Ticker" value={manual.ticker} onChange={(e) => setManual({ ...manual, ticker: e.currentTarget.value.toUpperCase() })} w={130} />
          <NumberInput label="Qtd" value={manual.qtd} onChange={(v) => setManual({ ...manual, qtd: v })} allowDecimal={false} min={1} thousandSeparator="." decimalSeparator="," w={100} hideControls />
          <NumberInput label="Preço" placeholder="opcional" value={manual.preco} onChange={(v) => setManual({ ...manual, preco: v })} decimalSeparator="," decimalScale={2} min={0} w={90} hideControls />
          <SegmentedControl size="sm" data={['Compra', 'Venda']} value={manual.op} onChange={(v) => setManual({ ...manual, op: v as 'Compra' | 'Venda' })} />
          <Button variant="light" leftSection={<IconPlus size={16} />} loading={ocupado} onClick={adicionarManual}>Adicionar</Button>
        </Group>
        <Tabela<LinhaFila> linhas={linhas} maxLinhasAuto={12} selecao="uma" idDaLinha={(o) => String(o.id)} aoSelecionar={(ls) => setSel(ls[0]?.id ?? null)}
          aoEditar={editar} vazio="Fila vazia."
          aoDuploClique={(o, c) => c === 'concluida' && setFila(fila.map((x) => (x.id === o.id ? { ...x, concluida: !x.concluida } : x)))}
          colunas={[
            { field: 'concluida', headerName: '✓', width: 56, cellStyle: { textAlign: 'center' }, valueFormatter: (p) => (p.value ? '✔' : '○'), tooltipValueGetter: () => 'Dois cliques para marcar/desmarcar' },
            col.texto('ticker', 'Ticker'),
            col.centro('operacao', 'Op.', { cellStyle: celula((p) => (p.value === 'Compra' ? 'var(--cor-positivo)' : 'var(--cor-negativo)'), 'center') }),
            col.inteiro('quantidade', 'Qtd', { editable: true, valueParser: (p: any) => p.newValue }),
            col.numero('preco', 'Preço', 2, { editable: true, valueParser: (p: any) => p.newValue }),
            col.moeda('valor', 'Valor'),
            col.moeda('saldo_apos', 'Saldo após', { cellStyle: celula((p) => (p.value < 0 ? 'var(--cor-negativo)' : null)) }),
          ]} />
        <Group gap="xs">
          <ActionIcon variant="default" size="lg" disabled={sel === null} onClick={() => mover(-1)}><IconArrowUp size={16} /></ActionIcon>
          <ActionIcon variant="default" size="lg" disabled={sel === null} onClick={() => mover(1)}><IconArrowDown size={16} /></ActionIcon>
          <Button variant="default" size="sm" leftSection={<IconCheck size={16} />} disabled={sel === null}
            onClick={() => setFila(fila.map((x) => (x.id === sel ? { ...x, concluida: !x.concluida } : x)))}>Marcar executada</Button>
          <Button variant="default" size="sm" color="red" leftSection={<IconTrash size={16} />} disabled={sel === null}
            onClick={() => { setFila(fila.filter((x) => x.id !== sel)); setSel(null) }}>Remover</Button>
          <Button ml="auto" size="sm" leftSection={<IconPlayerPlay size={16} />} disabled={!fila.length} onClick={aplicar}>Aplicar fila</Button>
        </Group>
      </Stack>

      <Modal opened={!!pedirPreco} onClose={() => setPedirPreco(null)} title={<Text fw={700}>Preço de {pedirPreco?.ticker}</Text>} centered size="sm">
        <Stack>
          <Text size="sm" c="dimmed">Este ticker ainda não tem preço na simulação. Informe o preço por opção para calcular o valor da ordem.</Text>
          <NumberInput data-autofocus label="Preço" value={precoPedido} onChange={setPrecoPedido} decimalSeparator="," decimalScale={2} min={0} hideControls />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPedirPreco(null)}>Cancelar</Button>
            <Button onClick={() => {
              const p = lerNumero(precoPedido)
              if (p === null || p < 0) return avisarErro('Informe um número válido.')
              if (pedirPreco) incluir({ ...pedirPreco, preco: p })
              setPedirPreco(null)
            }}>Adicionar à fila</Button>
          </Group>
        </Stack>
      </Modal>
    </Secao>
  )
}
