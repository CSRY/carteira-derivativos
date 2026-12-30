// Meus Ativos: lotes de compra/venda de cada ativo, posição e dados específicos da classe.
import { useEffect, useMemo, useState } from 'react'
import { EVENTO_ABRIR_ATIVO } from '../componentes/BuscaRapida'
import {
  Button, Group, Select, Stack, Text, TextInput, Textarea, Switch, Badge, Grid, ScrollArea, NavLink, Modal,
  SegmentedControl, NumberInput, Anchor, Menu,
} from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { modals } from '@mantine/modals'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  IconSearch, IconPlus, IconTrash, IconHistory, IconExternalLink, IconDeviceFloppy, IconRefresh, IconSparkles, IconShieldCheck,
} from '@tabler/icons-react'
import { api, useAcao, useTarefa, avisarErro, avisarFimTarefa, type Tarefa } from '../api'
import { Pagina, Secao, CartaoValor, Grade, Carregando, ErroCarregar, Nota } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { moeda, numero, pct, data, dataHora, hojeIso } from '../formatacao'

type Lista = { ativos: { ticker: string; classe: string }[]; segmentos_fii: string[]; classes_acao: string[] }
type Lote = { id: number; ticker: string; operacao: 'Compra' | 'Venda'; data_compra: string; preco: number; quantidade: number }
type Detalhe = {
  ticker: string; classe: string; posicao: { quantidade_total: number; preco_medio: number; valor_investido: number }
  lotes: Lote[]; vendas_inconsistentes: { id: number; data: string; quantidade: number; disponivel: number }[]
  margem_opcoes: boolean; exterior: boolean; lista_margem: string; resumo: string; statusinvest: string
  resumo_ia: { texto: string; data_atualizacao: string } | null
  margem_garantia: { aceito: boolean; percentual: number | null; valor_margem: number | null; estimativa_fixa?: boolean; data_consulta: string | null; data_preco: string | null; preco_referencia: number | null } | null
  fii?: { segmento: string | null; periodos: Record<string, number | null> }
  acao?: { classe_acao: string | null; indicadores: Record<string, any> | null; nomes: Record<string, string> }
  renda_fixa?: { valor_atual: number | null; data_atualizacao: string | null }
}

const isoDe = (d: Date | string | null) => {
  if (!d) return null
  if (typeof d === 'string') return d.slice(0, 10)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export default function MeusAtivos() {
  const lista = useQuery({ queryKey: ['meus-ativos'], queryFn: () => api.get<Lista>('/meus-ativos') })
  const [busca, setBusca] = useState('')
  const [ticker, setTicker] = useState<string | null>(localStorage.getItem('meus_ativos_ticker'))
  // busca rápida (Ctrl+K) abrindo um ativo com a tela já aberta
  useEffect(() => {
    const abrir = (e: Event) => setTicker((e as CustomEvent<string>).detail)
    window.addEventListener(EVENTO_ABRIR_ATIVO, abrir)
    return () => window.removeEventListener(EVENTO_ABRIR_ATIVO, abrir)
  }, [])
  const [historico, setHistorico] = useState(false)
  const qc = useQueryClient()
  const lote = useTarefa((t: Tarefa) => { avisarFimTarefa(t); qc.invalidateQueries({ queryKey: ['ativo'] }) })
  const resumos = useTarefa((t: Tarefa) => { avisarFimTarefa(t); qc.invalidateQueries({ queryKey: ['ativo'] }) })
  const margem = useTarefa((t: Tarefa) => { avisarFimTarefa(t); qc.invalidateQueries({ queryKey: ['ativo'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }) })

  function calcularMargem() {
    modals.openConfirmModal({
      title: 'Margem dos ativos (Simulador B3)',
      children: <Text size="sm">Abrir o simulador da B3 em segundo plano e calcular, na aba Garantias, quanto cada ativo da carteira vale como margem? Cada ativo é calculado sozinho, com 1 unidade, e o valor da garantia é dividido pela cotação do ativo (ex.: 1 POMO4 = R$ 2,31 ÷ R$ 3,09 = 74,8%). Leva cerca de 7 segundos por ativo.</Text>,
      labels: { confirm: 'Calcular', cancel: 'Cancelar' },
      onConfirm: async () => { try { margem.acompanhar(await api.post<Tarefa>('/meus-ativos/margem-garantias')) } catch (e) { avisarErro(e) } },
    })
  }

  function gerarResumos() {
    modals.openConfirmModal({
      title: 'Resumos da IA de toda a carteira',
      children: <Text size="sm">Pedir à IA (Ponte Claude) um resumo de cada ativo que você tem em carteira? Os resumos atuais são substituídos. A cada pedido, abra a Ponte Claude e clique em Responder.</Text>,
      labels: { confirm: 'Gerar resumos', cancel: 'Cancelar' },
      onConfirm: async () => { try { resumos.acompanhar(await api.post<Tarefa>('/meus-ativos/resumos-ia')) } catch (e) { avisarErro(e) } },
    })
  }

  const grupos = useMemo(() => {
    const g: Record<string, string[]> = {}
    for (const a of lista.data?.ativos ?? []) {
      if (busca && !a.ticker.toLowerCase().includes(busca.toLowerCase())) continue
      ;(g[a.classe] ??= []).push(a.ticker)
    }
    for (const k of Object.keys(g)) g[k].sort()
    return Object.entries(g).sort(([a], [b]) => a.localeCompare(b))
  }, [lista.data, busca])

  if (lista.error) return <ErroCarregar erro={lista.error} />
  if (!lista.data) return <Carregando />
  const existe = lista.data.ativos.some((a) => a.ticker === ticker)
  const atual = existe ? ticker : lista.data.ativos[0]?.ticker ?? null

  function escolher(t: string) {
    setTicker(t)
    localStorage.setItem('meus_ativos_ticker', t)
  }

  async function emLote(url: string, pergunta: string) {
    modals.openConfirmModal({
      title: 'Busca em lote', children: <Text size="sm">{pergunta}</Text>, labels: { confirm: 'Buscar', cancel: 'Cancelar' },
      onConfirm: async () => { try { lote.acompanhar(await api.post<Tarefa>(url)) } catch (e) { avisarErro(e) } },
    })
  }

  return (
    <Pagina titulo="Meus Ativos" subtitulo="Compras e vendas de cada ativo, posição atual e dados específicos de cada classe."
      acoes={<>
        {lote.rodando && <Badge variant="light" size="lg">{lote.tarefa?.progresso}</Badge>}
        {resumos.rodando && <Badge variant="light" size="lg" color="violet">{resumos.tarefa?.progresso || 'Enviando pedido...'}</Badge>}
        {margem.rodando && <Badge variant="light" size="lg" color="teal">{margem.tarefa?.progresso || 'Abrindo o simulador...'}</Badge>}
        <Button variant="default" leftSection={<IconShieldCheck size={16} />} loading={margem.rodando} onClick={calcularMargem}>Calcular margem (B3)</Button>
        <Button variant="default" leftSection={<IconSparkles size={16} />} loading={resumos.rodando} onClick={gerarResumos}>Atualizar resumos da carteira</Button>
        <Button variant="default" leftSection={<IconHistory size={16} />} onClick={() => setHistorico(true)}>Histórico de aportes</Button>
        <Menu position="bottom-end">
          <Menu.Target><Button variant="default" leftSection={<IconRefresh size={16} />} loading={lote.rodando}>Buscas em lote</Button></Menu.Target>
          <Menu.Dropdown>
            <Menu.Item onClick={() => emLote('/meus-ativos/buscar-datas-fiis', 'Buscar a Data Com e o Pagamento de todos os FIIs cadastrados? Pode levar alguns minutos.')}>Datas de todos os FIIs</Menu.Item>
            <Menu.Item onClick={() => emLote('/meus-ativos/buscar-indicadores-acoes', 'Buscar os indicadores fundamentalistas de todas as ações cadastradas?')}>Indicadores de todas as ações</Menu.Item>
          </Menu.Dropdown>
        </Menu>
      </>}>
      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 3 }}>
          <Secao>
            <TextInput placeholder="Buscar ativo" leftSection={<IconSearch size={16} />} value={busca} onChange={(e) => setBusca(e.currentTarget.value)} mb="sm" />
            <ScrollArea.Autosize mah="calc(100vh - 260px)">
              {grupos.length === 0 && <Text c="dimmed" size="sm">Nenhum ativo. Cadastre na página Cadastro.</Text>}
              {grupos.map(([classe, tickers]) => (
                <div key={classe}>
                  <Text size="xs" fw={700} c="dimmed" tt="uppercase" mt="sm" mb={4}>{classe} · {tickers.length}</Text>
                  {tickers.map((t) => (
                    <NavLink key={t} label={t} active={t === atual} onClick={() => escolher(t)} variant="light" py={4} style={{ borderRadius: 6 }} />
                  ))}
                </div>
              ))}
            </ScrollArea.Autosize>
          </Secao>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 9 }}>
          {atual ? <DetalheAtivo ticker={atual} lista={lista.data} /> : <Nota>Cadastre um ativo na página Cadastro para começar.</Nota>}
        </Grid.Col>
      </Grid>
      <Historico aberto={historico} aoFechar={() => setHistorico(false)} />
    </Pagina>
  )
}

function DetalheAtivo({ ticker, lista }: { ticker: string; lista: Lista }) {
  const q = useQuery({ queryKey: ['ativo', ticker], queryFn: () => api.get<Detalhe>(`/meus-ativos/${ticker}`) })
  const { executar } = useAcao()
  const [operacao, setOperacao] = useState<'Compra' | 'Venda'>('Compra')
  const [dataLote, setDataLote] = useState<string | null>(hojeIso())
  const [preco, setPreco] = useState<string | number>('')
  const [qtd, setQtd] = useState<string | number>('')
  const [selecionado, setSelecionado] = useState<Lote | null>(null)
  const recarregar = ['ativo', 'dashboard', 'visao-geral']
  const qc = useQueryClient()
  const margemUm = useTarefa((t: Tarefa) => { avisarFimTarefa(t); qc.invalidateQueries({ queryKey: ['ativo'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }) })

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  if (!d) return <Carregando />

  async function adicionar() {
    if (!dataLote) return avisarErro('Informe a data.')
    const ok = await executar(() => api.post(`/meus-ativos/${ticker}/lotes`, { operacao, data: isoDe(dataLote), preco, quantidade: qtd }), { recarregar })
    if (ok) { setPreco(''); setQtd('') }
  }

  function remover() {
    if (!selecionado) return
    modals.openConfirmModal({
      title: 'Remover lote', children: <Text size="sm">Remover o lote de {selecionado.operacao.toLowerCase()} de {selecionado.quantidade} × {moeda(selecionado.preco, 4)}?</Text>,
      labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.delete(`/meus-ativos/lotes/${selecionado.id}`), { recarregar }).then(() => setSelecionado(null)),
    })
  }

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <Group gap="sm">
          <Text fz={26} fw={700}>{d.ticker}</Text>
          <Badge variant="light" size="lg">{d.classe}</Badge>
          {d.exterior && <Badge color="orange" variant="light">Exterior</Badge>}
        </Group>
        <Anchor href={d.statusinvest} target="_blank" size="sm"><Group gap={4}>Ver no Status Invest <IconExternalLink size={14} /></Group></Anchor>
      </Group>

      <Grade min={170}>
        <CartaoValor rotulo="Quantidade total" valor={numero(d.posicao.quantidade_total, 0)} />
        <CartaoValor rotulo="Preço médio" valor={moeda(d.posicao.preco_medio, 4)} />
        <CartaoValor rotulo="Valor investido" valor={moeda(d.posicao.valor_investido)} />
        <CartaoValor rotulo="Margem p/ opções" valor={
          <Switch checked={d.margem_opcoes} disabled={d.exterior} size="md" mt={4}
            onChange={(e) => executar(() => api.put(`/meus-ativos/${ticker}/margem-opcoes`, { valor: e.currentTarget.checked }), { recarregar })} />
        } detalhe={d.lista_margem || undefined} />
        {d.classe !== 'Renda Fixa' && !d.exterior && (
          <CartaoValor rotulo="Margem (B3)"
            valor={!d.margem_garantia ? '—' : !d.margem_garantia.aceito ? 'Não aceito' : d.margem_garantia.valor_margem != null ? moeda(d.margem_garantia.valor_margem) : '—'}
            detalhe={<Group gap={6} wrap="nowrap">
              <Text size="xs" c="dimmed">{!d.margem_garantia ? 'ainda não calculada' : d.margem_garantia.estimativa_fixa
                ? `estimativa fixa de ${pct(d.margem_garantia.percentual! * 100, 0)} do valor (FII não entra no simulador)`
                : d.margem_garantia.aceito && d.margem_garantia.percentual != null
                ? `${pct(d.margem_garantia.percentual * 100, 1)} do valor · ${data((d.margem_garantia.data_consulta ?? '').slice(0, 10))}` : `a B3 não aceita como garantia`}</Text>
              {!d.margem_garantia?.estimativa_fixa && <Button size="compact-xs" variant="subtle" loading={margemUm.rodando}
                onClick={async () => { try { margemUm.acompanhar(await api.post<Tarefa>(`/meus-ativos/${ticker}/margem-garantia`)) } catch (e) { avisarErro(e) } }}>
                {d.margem_garantia ? 'Atualizar' : 'Calcular'}</Button>}
            </Group>} />
        )}
      </Grade>

      <SecaoResumoIA d={d} />

      {d.vendas_inconsistentes.map((v) => (
        <Nota key={v.id} cor="orange" titulo="Confira a data desta venda">
          A venda de {numero(v.quantidade, 0)} cotas em {data(v.data)} tem mais cotas do que você tinha nessa data
          ({numero(v.disponivel, 0)}). Provavelmente a data foi digitada errada: dê dois cliques na data do lote para corrigir.
          Enquanto isso, a quantidade total está certa, mas o preço médio, a Rentabilidade e os proventos recebidos podem ficar distorcidos.
        </Nota>
      ))}

      <Secao titulo="Lotes de compra e venda" descricao="Dê dois cliques na data, no preço ou na quantidade para editar. Para Renda Fixa, cada aporte vira um lote de compra (preço = valor aportado, quantidade = 1, por exemplo).">
        <Group align="flex-end" mb="md" wrap="wrap">
          <SegmentedControl data={['Compra', 'Venda']} value={operacao} onChange={(v) => setOperacao(v as any)} color={operacao === 'Compra' ? 'green' : 'red'} />
          <DateInput label="Data" value={dataLote} onChange={(v) => setDataLote(v as any)} valueFormat="DD/MM/YYYY" w={140} />
          <NumberInput label="Preço por cota" value={preco} onChange={setPreco} decimalSeparator="," thousandSeparator="." decimalScale={4} prefix="R$ " w={150} hideControls />
          <NumberInput label="Quantidade" value={qtd} onChange={setQtd} thousandSeparator="." decimalSeparator="," allowDecimal={false} w={120} hideControls
            onKeyDown={(e) => e.key === 'Enter' && adicionar()} />
          <Button leftSection={<IconPlus size={16} />} onClick={adicionar}>Adicionar</Button>
          <Button variant="default" color="red" leftSection={<IconTrash size={16} />} disabled={!selecionado} onClick={remover}>Remover selecionado</Button>
        </Group>
        <Tabela<Lote> linhas={d.lotes} maxLinhasAuto={10} selecao="uma" idDaLinha={(l) => String(l.id)}
          aoSelecionar={(ls) => setSelecionado(ls[0] ?? null)}
          aoEditar={(l, campo, valor) => executar(() => api.put(`/meus-ativos/lotes/${l.id}`, { [campo]: valor }), { recarregar })}
          colunas={[
            col.data('data_compra', 'Data (editável)', { editable: true, cellEditor: 'agDateStringCellEditor' }),
            col.centro('operacao', 'Operação', { cellStyle: celula((p) => p.value === 'Compra' ? 'var(--cor-positivo)' : 'var(--cor-negativo)', 'center') }),
            col.numero('preco', 'Preço (editável)', 4, { editable: true, valueParser: (p: any) => p.newValue }),
            col.inteiro('quantidade', 'Quantidade (editável)', { editable: true, valueParser: (p: any) => p.newValue }),
            { headerName: 'Total', valueGetter: (p: any) => p.data.preco * p.data.quantidade, valueFormatter: (p: any) => moeda(p.value), cellStyle: { textAlign: 'right' }, headerClass: 'ag-right-aligned-header' },
          ]} />
      </Secao>

      {d.fii && <SecaoFii d={d} lista={lista} />}
      {d.acao && <SecaoAcao d={d} lista={lista} />}
      {d.renda_fixa && <SecaoRendaFixa d={d} />}
      <SecaoResumo d={d} />
    </Stack>
  )
}

function SecaoFii({ d, lista }: { d: Detalhe; lista: Lista }) {
  const { executar } = useAcao()
  const p = d.fii!.periodos
  const [segmento, setSegmento] = useState<string | null>(d.fii!.segmento)
  const [dias, setDias] = useState<Record<string, number | string>>({
    melhor_dia_compra: p.melhor_dia_compra ?? '', periodo_compra_inicio: p.periodo_compra_inicio ?? '', periodo_compra_fim: p.periodo_compra_fim ?? '',
    periodo_venda_inicio: p.periodo_venda_inicio ?? '', periodo_venda_fim: p.periodo_venda_fim ?? '',
  })
  const busca = useTarefa((t: Tarefa) => { avisarFimTarefa(t); executar(async () => null, { recarregar: ['ativo'] }) })
  const dia = (k: string, rotulo: string) => (
    <NumberInput key={k} label={rotulo} value={dias[k]} onChange={(v) => setDias({ ...dias, [k]: v })} min={1} max={31} allowDecimal={false} w={110} />
  )
  const valor = (k: string) => (dias[k] === '' ? null : Number(dias[k]))

  return (
    <Secao titulo="FII — segmento e períodos sazonais" descricao="Períodos recorrentes todo mês, baseados no dia do mês (o Dashboard compara o dia de hoje com eles)."
      acoes={<Button variant="light" leftSection={<IconSearch size={16} />} loading={busca.rodando}
        onClick={async () => { try { busca.acompanhar(await api.post<Tarefa>(`/meus-ativos/${d.ticker}/buscar-datas-fii`)) } catch (e) { avisarErro(e) } }}>Buscar dados do FII</Button>}>
      <Group align="flex-end" mb="md">
        <Select label="Segmento" data={lista.segmentos_fii} value={segmento} onChange={setSegmento} w={200} />
        <Button variant="default" leftSection={<IconDeviceFloppy size={16} />} onClick={() => executar(() => api.put(`/meus-ativos/${d.ticker}/segmento`, { valor: segmento }), { recarregar: ['dashboard'], ok: 'Segmento salvo.' })}>Salvar segmento</Button>
      </Group>
      <Group align="flex-end" wrap="wrap">
        {dia('melhor_dia_compra', 'Melhor dia de compra')}
        {dia('periodo_compra_inicio', 'Compra: do dia')}{dia('periodo_compra_fim', 'até o dia')}
        {dia('periodo_venda_inicio', 'Venda: do dia')}{dia('periodo_venda_fim', 'até o dia')}
        <Button leftSection={<IconDeviceFloppy size={16} />} onClick={() => executar(() => api.put(`/meus-ativos/${d.ticker}/periodos`, {
          melhor_dia_compra: valor('melhor_dia_compra'), periodo_compra_inicio: valor('periodo_compra_inicio'), periodo_compra_fim: valor('periodo_compra_fim'),
          periodo_venda_inicio: valor('periodo_venda_inicio'), periodo_venda_fim: valor('periodo_venda_fim'),
        }), { recarregar: ['ativo', 'dashboard'], ok: 'Períodos salvos.' })}>Salvar períodos</Button>
      </Group>
    </Secao>
  )
}

function SecaoAcao({ d, lista }: { d: Detalhe; lista: Lista }) {
  const { executar } = useAcao()
  const a = d.acao!
  const [classe, setClasse] = useState<string | null>(a.classe_acao)
  const busca = useTarefa((t: Tarefa) => { avisarFimTarefa(t); executar(async () => null, { recarregar: ['ativo', 'dashboard'] }) })
  const ind = a.indicadores ?? {}
  const itens = Object.keys(a.nomes).filter((k) => ind[k] !== null && ind[k] !== undefined).map((k) => [k, ind[k]] as const)

  return (
    <Secao titulo="Ação — classe e indicadores fundamentalistas"
      acoes={<Button variant="light" leftSection={<IconSearch size={16} />} loading={busca.rodando}
        onClick={async () => { try { busca.acompanhar(await api.post<Tarefa>(`/meus-ativos/${d.ticker}/buscar-indicadores`)) } catch (e) { avisarErro(e) } }}>Buscar indicadores</Button>}>
      <Group align="flex-end" mb="md" wrap="wrap">
        <Select label="Classe da ação" data={lista.classes_acao} value={classe} onChange={setClasse} w={300} searchable />
        <Button variant="default" leftSection={<IconDeviceFloppy size={16} />} onClick={() => executar(() => api.put(`/meus-ativos/${d.ticker}/classe-acao`, { valor: classe }), { ok: 'Classe salva.' })}>Salvar classe</Button>
      </Group>
      {itens.length ? (
        <>
          <Grade min={140}>
            {itens.map(([k, v]) => <CartaoValor key={k} rotulo={a.nomes[k] ?? k} valor={typeof v === 'number' ? numero(v, 2) : String(v)} />)}
          </Grade>
          <Text size="xs" c="dimmed" mt="xs">Última busca: {dataHora(ind.data_atualizacao)}</Text>
        </>
      ) : <Text size="sm" c="dimmed">Sem indicadores buscados ainda.</Text>}
    </Secao>
  )
}

function SecaoRendaFixa({ d }: { d: Detalhe }) {
  const { executar } = useAcao()
  const rf = d.renda_fixa!
  const [valor, setValor] = useState<string | number>(rf.valor_atual ?? d.posicao.valor_investido)
  return (
    <Secao titulo="Renda Fixa — valor atual" descricao="Renda Fixa não tem cotação automática: atualize aqui o valor atual do investimento (extrato do banco/corretora). Ele substitui quantidade × preço médio no Dashboard e na Visão Geral.">
      <Group align="flex-end">
        <NumberInput label="Valor atual do investimento" value={valor} onChange={setValor} prefix="R$ " decimalSeparator="," thousandSeparator="." decimalScale={2} w={220} hideControls />
        <Button leftSection={<IconDeviceFloppy size={16} />} onClick={() => executar(() => api.put(`/meus-ativos/${d.ticker}/valor-renda-fixa`, { valor }), { recarregar: ['ativo', 'dashboard', 'visao-geral'], ok: `Valor atual de ${d.ticker} atualizado.` })}>Atualizar valor atual</Button>
      </Group>
      <Text size="xs" c="dimmed" mt="xs">
        {rf.valor_atual !== null ? `Última atualização: ${dataHora(rf.data_atualizacao)} — valor investido (aportes): ${moeda(d.posicao.valor_investido)}`
          : `Ainda sem valor atualizado — usando o valor investido (aportes) como ponto de partida: ${moeda(d.posicao.valor_investido)}`}
      </Text>
    </Secao>
  )
}

function SecaoResumoIA({ d }: { d: Detalhe }) {
  const qc = useQueryClient()
  const tarefa = useTarefa((t: Tarefa) => { avisarFimTarefa(t); qc.invalidateQueries({ queryKey: ['ativo'] }) })
  async function atualizar() {
    try { tarefa.acompanhar(await api.post<Tarefa>(`/meus-ativos/${d.ticker}/resumo-ia`)) } catch (e) { avisarErro(e) }
  }
  const r = d.resumo_ia
  return (
    <Secao titulo={<Group gap={8}><IconSparkles size={18} />Sobre o ativo</Group>}
      descricao={r ? `Resumo escrito pela IA (Ponte Claude) em ${dataHora(r.data_atualizacao)}. Sem busca na web: confira fatos recentes.` : undefined}
      acoes={<Button variant="default" size="xs" leftSection={<IconRefresh size={14} />} loading={tarefa.rodando} onClick={atualizar}>
        {r ? 'Atualizar resumo' : 'Gerar resumo'}</Button>}>
      {tarefa.rodando && <Text size="sm" c="dimmed" mb="xs">{tarefa.tarefa?.progresso || 'Enviando pedido...'}</Text>}
      {r ? <Text size="sm" style={{ whiteSpace: 'pre-line' }}>{r.texto}</Text>
        : !tarefa.rodando && <Text size="sm" c="dimmed">Ainda sem resumo. Clique em “Gerar resumo” para a IA explicar o que a empresa faz, ou o que o fundo/ETF tem na carteira.</Text>}
    </Secao>
  )
}

function SecaoResumo({ d }: { d: Detalhe }) {
  const { executar } = useAcao()
  const [texto, setTexto] = useState(d.resumo)
  return (
    <Secao titulo="Anotações sobre o ativo" acoes={
      <Button variant="default" leftSection={<IconDeviceFloppy size={16} />} onClick={() => executar(() => api.put(`/meus-ativos/${d.ticker}/resumo`, { valor: texto }), { ok: 'Resumo salvo.' })}>Salvar</Button>
    }>
      <Textarea value={texto} onChange={(e) => setTexto(e.currentTarget.value)} autosize minRows={3} maxRows={10} placeholder="Tese de investimento, observações..." />
    </Secao>
  )
}

function Historico({ aberto, aoFechar }: { aberto: boolean; aoFechar: () => void }) {
  const q = useQuery({ queryKey: ['historico-aportes', aberto], queryFn: () => api.get<any[]>('/meus-ativos/historico'), enabled: aberto })
  const [selecionados, setSelecionados] = useState<any[]>([])
  // Vendas entram negativas: o total é o aporte líquido (compras − vendas)
  const total = selecionados.reduce((s, l) => s + (l.operacao === 'Venda' ? -1 : 1) * l.preco * l.quantidade, 0)
  return (
    <Modal opened={aberto} onClose={aoFechar} title={<Text fw={700}>Histórico de aportes — todos os ativos</Text>} size="xl" centered>
      <Text size="sm" c="dimmed" mb="sm">Do mais recente para o mais antigo. Selecione linhas (Ctrl/Shift + clique) para somar; vendas são descontadas.</Text>
      <Tabela<any> linhas={q.data} carregando={q.isLoading} altura={460} selecao="varias" aoSelecionar={setSelecionados}
        colunas={[
          col.data('data_compra', 'Data'), col.centro('ticker', 'Ticker'), col.texto('classe_nome', 'Classe'),
          col.centro('operacao', 'Operação', { cellStyle: celula((p) => p.value === 'Compra' ? 'var(--cor-positivo)' : 'var(--cor-negativo)', 'center') }),
          col.numero('preco', 'Preço', 4), col.inteiro('quantidade', 'Quantidade'),
          { headerName: 'Valor total', valueGetter: (p: any) => (p.data.operacao === 'Venda' ? -1 : 1) * p.data.preco * p.data.quantidade, valueFormatter: (p: any) => moeda(p.value),
            cellStyle: celula((p) => p.value < 0 ? 'var(--cor-negativo)' : undefined, 'right'), headerClass: 'ag-right-aligned-header' },
        ]} />
      <Group justify="space-between" mt="md">
        <Text size="sm" c="dimmed">{selecionados.length} linha(s) selecionada(s)</Text>
        <Text fw={700} size="lg" c={total < 0 ? 'var(--cor-negativo)' : 'var(--cor-positivo)'}>Total líquido selecionado: {moeda(total)}</Text>
      </Group>
    </Modal>
  )
}

