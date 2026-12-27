// Explorar Ativos: catálogo de referência (Fundamentus + planilha + manuais), lista de margem, dados de mercado,
// indicadores dos ativos marcados (mesmos da Comparação) e categorização do catálogo pela IA.
import { useEffect, useMemo, useRef, useState } from 'react'
import { EVENTO_BUSCAR_EXPLORAR } from '../componentes/BuscaRapida'
import {
  Button, Group, Stack, Text, TextInput, Select, Switch, Modal, Tabs, Badge, SegmentedControl, FileButton, Radio, Checkbox, Autocomplete, Alert,
} from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { modals } from '@mantine/modals'
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  IconRobot, IconKey, IconFileSpreadsheet, IconPlus, IconRefresh, IconTrash, IconSquareCheck, IconSquare, IconPlayerStop,
  IconChartBar, IconBuilding, IconBasket, IconSearch,
} from '@tabler/icons-react'
import { api, avisarErro, avisarOk, avisarFimTarefa, useTarefa, useAcao, type Tarefa } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col } from '../componentes/Tabela'
import { PainelIndicadores, editarValorAcao, type MetaPainel, type DadosPainel } from '../componentes/PainelIndicadores'
import { ChaveUsarIa, JanelaChaveApi } from './Comparacao'
import { data } from '../formatacao'

type Classe = 'acao' | 'fii' | 'etf'
type Item = {
  ticker: string; empresa: string | null; setor: string | null; tipo: string | null; margem: number | boolean; classe: Classe | null
  setor_ia?: string | null; setor_original?: string | null; empresa_ia?: string | null; empresa_original?: string | null
  rendimento?: string | null; justificativa_ia?: string | null; ia_em?: string | null
}
type Catalogo = {
  itens: Item[]; setores: string[]; tipos: string[]; margem: { total: number; data: string | null }; usar_ia: boolean
  mercado: { texto: string; tem_dados: boolean }; classes: Record<string, Classe | null>; pendentes_ia: string[]; total_catalogo: number
  tarefas: Record<string, Tarefa | null>
}
type Meta = { paineis: Record<Classe, MetaPainel>; escopo: 'marcados' | 'exibidos'; tipos_manual: string[] }
const CLASSES: { id: Classe; nome: string; icone: React.ReactNode }[] = [
  { id: 'acao', nome: 'Ações', icone: <IconChartBar size={16} /> },
  { id: 'fii', nome: 'FIIs', icone: <IconBuilding size={16} /> },
  { id: 'etf', nome: 'ETFs', icone: <IconBasket size={16} /> },
]
const CHAVE_MARCADOS = 'explorar_marcados'
const empresaRendimento = (i: Item) => (i.rendimento ? `${i.empresa ?? ''} · ${i.rendimento}` : i.empresa ?? '')

export default function Explorar() {
  const qc = useQueryClient()
  const meta = useQuery({ queryKey: ['explorar-meta'], queryFn: () => api.get<Meta>('/explorar/meta'), staleTime: Infinity })
  const [setor, setSetor] = useState('Todos')
  const [tipo, setTipo] = useState('Todos')
  // vindo da busca rápida (Ctrl+K); só apaga depois de montar (a tela pode montar duas vezes enquanto carrega)
  const [busca, setBusca] = useState(() => localStorage.getItem('explorar_busca') ?? '')
  useEffect(() => {
    localStorage.removeItem('explorar_busca')
    const buscar = (e: Event) => { setBusca((e as CustomEvent<string>).detail); localStorage.removeItem('explorar_busca') }
    window.addEventListener(EVENTO_BUSCAR_EXPLORAR, buscar)
    return () => window.removeEventListener(EVENTO_BUSCAR_EXPLORAR, buscar)
  }, [])
  const [buscaD] = useDebouncedValue(busca, 250)
  const [soMargem, setSoMargem] = useState(false)
  const filtros = `setor=${encodeURIComponent(setor)}&tipo=${encodeURIComponent(tipo)}&busca=${encodeURIComponent(buscaD)}&so_margem=${soMargem}`
  const cat = useQuery({ queryKey: ['explorar-catalogo', filtros], queryFn: () => api.get<Catalogo>(`/explorar/catalogo?${filtros}`), placeholderData: keepPreviousData })
  const [marcados, setMarcados] = useState<Set<string>>(() => { try { return new Set(JSON.parse(localStorage.getItem(CHAVE_MARCADOS) ?? '[]')) } catch { return new Set() } })
  const [escopo, setEscopo] = useState<'marcados' | 'exibidos' | null>(null)
  const [aba, setAba] = useState<string | null>('acao')
  const [sel, setSel] = useState<Item | null>(null)
  const [manual, setManual] = useState(false)
  const [chave, setChave] = useState(false)
  const [escopoIa, setEscopoIa] = useState(false)
  const recarregarCatalogo = () => qc.invalidateQueries({ queryKey: ['explorar-catalogo'] })
  const recarregarIndicadores = () => qc.invalidateQueries({ queryKey: ['explorar-ind'] })
  const mercado = useTarefa((t) => { avisarFimTarefa(t, 'Dados de mercado'); recarregarCatalogo(); recarregarIndicadores() })
  const catalogoT = useTarefa((t) => { avisarFimTarefa(t, 'Catálogo'); recarregarCatalogo() })
  const ia = useTarefa((t) => { avisarFimTarefa(t, 'IA concluída'); recarregarCatalogo(); recarregarIndicadores() })

  useEffect(() => localStorage.setItem(CHAVE_MARCADOS, JSON.stringify([...marcados])), [marcados])
  // retoma o acompanhamento de tarefas que já estavam rodando (ex.: voltou para a página)
  const ret = useRef(false)
  useEffect(() => {
    const t = cat.data?.tarefas
    if (!t || ret.current) return
    ret.current = true
    if (t.dados_mercado) mercado.acompanhar(t.dados_mercado)
    if (t.catalogo_fundamentus) catalogoT.acompanhar(t.catalogo_fundamentus)
    if (t.ia_catalogo) ia.acompanhar(t.ia_catalogo)
  }, [cat.data]) // eslint-disable-line react-hooks/exhaustive-deps

  const d = cat.data
  const m = meta.data
  const esc = escopo ?? m?.escopo ?? 'marcados'
  const porClasse = useMemo(() => {
    const base = esc === 'exibidos' ? (d?.itens ?? []).map((i) => i.ticker) : [...marcados]
    const r: Record<Classe, string[]> = { acao: [], fii: [], etf: [] }
    for (const t of base.sort()) { const c = d?.classes[t]; if (c) r[c].push(t) }
    return r
  }, [esc, d, marcados])

  if (meta.error) return <ErroCarregar erro={meta.error} />
  if (cat.error) return <ErroCarregar erro={cat.error} />
  if (!m || !d) return <Carregando />

  function alternar(t: string) {
    const n = new Set(marcados)
    if (n.has(t)) n.delete(t); else n.add(t)
    setMarcados(n)
  }

  async function atualizarMercado() {
    if (mercado.rodando) return mercado.parar()
    const iniciar = async () => { try { mercado.acompanhar(await api.post('/explorar/mercado/atualizar', { prioridade: [...marcados] })) } catch (e) { avisarErro(e) } }
    if (d!.mercado.tem_dados) return iniciar()
    modals.openConfirmModal({
      title: 'Atualizar dados de mercado', size: 'lg', labels: { confirm: 'Continuar', cancel: 'Cancelar' }, onConfirm: iniciar,
      children: <Text size="sm">Baixar os dados de mercado de todo o catálogo? Fundamentus: 2 tabelas gerais (todas as ações e FIIs) e a página de cada ativo negociado nos últimos 2 meses (~800); Yahoo Finance: preços dos ETFs e histórico de lucros e dividendos das ações; IBGE e Banco Central: IPCA e CDI. A primeira vez leva de 5 a 10 minutos, em segundo plano: pode usar o app e parar quando quiser (o que já veio fica salvo). Nas próximas, só o que venceu é baixado de novo.</Text>,
    })
  }

  function atualizarCatalogo() {
    modals.openConfirmModal({
      title: 'Atualizar catálogo', labels: { confirm: 'Atualizar', cancel: 'Cancelar' },
      children: <Text size="sm">Baixar da Fundamentus a lista de todas as ações (com setor) e FIIs? Leva cerca de 3 minutos, porque o site pede uma pausa entre as páginas. Roda em segundo plano: pode continuar usando o app. Os ativos que você já tem no catálogo não são alterados.</Text>,
      onConfirm: async () => { try { catalogoT.acompanhar(await api.post('/explorar/catalogo/atualizar')) } catch (e) { avisarErro(e) } },
    })
  }

  function remover() {
    if (!sel) return
    modals.openConfirmModal({
      title: 'Confirmar remoção', labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      children: <Text size="sm">Remover “{sel.ticker}” do catálogo? Isso não afeta sua carteira real, só a lista de comparação.</Text>,
      onConfirm: async () => {
        try {
          await api.delete(`/explorar/catalogo/${sel.ticker}`)
          const n = new Set(marcados); n.delete(sel.ticker); setMarcados(n); setSel(null); recarregarCatalogo()
        } catch (e) { avisarErro(e) }
      },
    })
  }

  const detalheIa = sel?.setor_ia ? [
    `🤖 IA${sel.ia_em ? ` (${data(sel.ia_em)})` : ''}: setor “${sel.setor_original || '—'}” → “${sel.setor_ia}”`,
    sel.empresa_ia ? `nome “${sel.empresa_original || '—'}” → “${sel.empresa_ia}”` : null,
    sel.rendimento ? `rendimento: ${sel.rendimento}` : null,
  ].filter(Boolean).join('; ') + '.' + (sel.justificativa_ia ? ` ${sel.justificativa_ia}` : '') + (d.usar_ia ? '' : ' (correções desligadas: mostrando o original)') : null

  const exibidosMarcados = d.itens.filter((i) => marcados.has(i.ticker)).length
  return (
    <Pagina titulo="Explorar Ativos"
      subtitulo="Catálogo de referência: planilha original + todas as ações e FIIs da Fundamentus (atualizado sozinho uma vez por mês) + os que você adicionar. Marque os que quiser comparar (✓): os indicadores aparecem embaixo, os mesmos da Comparação. BDRs e renda fixa direta não têm indicadores."
      acoes={<>
        <Button color="blue" leftSection={<IconRobot size={16} />} loading={ia.rodando} onClick={() => setEscopoIa(true)}>Categorizar e corrigir com IA</Button>
        <Button variant="default" leftSection={<IconKey size={16} />} onClick={() => setChave(true)}>Chave da API</Button>
        <ChaveUsarIa url="/explorar/usar-ia" inicial={d.usar_ia} aoMudar={() => { recarregarCatalogo(); recarregarIndicadores() }} />
      </>}>
      {ia.rodando && <Nota titulo="IA trabalhando">{ia.tarefa?.progresso || 'Aguarde...'}</Nota>}
      {catalogoT.rodando && <Nota titulo="Atualizando catálogo">{catalogoT.tarefa?.progresso || 'Aguarde...'}</Nota>}

      <Secao titulo={<Group gap="xs">Catálogo <Badge variant="light">{d.itens.length} de {d.total_catalogo}</Badge></Group>}
        descricao={d.margem.total
          ? `${d.margem.total} ativos aceitos como margem (lista importada em ${data(d.margem.data)}). Ao cadastrar um deles, ele já entra marcado como Margem p/ Opções.`
          : 'Nenhuma lista de margem importada. Importe a planilha de ativos aceitos como garantia (B = ticker, C = nome, D = ISIN) para filtrar e marcar a margem automaticamente.'}
        acoes={<>
          <ImportarListaMargem aoTerminar={() => { setSoMargem(true); recarregarCatalogo() }} />
          <Button size="xs" variant="default" leftSection={<IconRefresh size={14} />} loading={catalogoT.rodando} onClick={atualizarCatalogo}>Atualizar catálogo (Fundamentus)</Button>
          <Button size="xs" color="green" leftSection={<IconPlus size={14} />} onClick={() => setManual(true)}>Adicionar manualmente</Button>
        </>}>
        <Group gap="sm" mb="sm" align="flex-end">
          <Select label="Setor" data={['Todos', ...d.setores]} value={setor} onChange={(v) => setSetor(v ?? 'Todos')} searchable w={260} allowDeselect={false} />
          <Select label="Tipo" data={['Todos', ...d.tipos]} value={tipo} onChange={(v) => setTipo(v ?? 'Todos')} w={150} allowDeselect={false} />
          <TextInput label="Buscar" leftSection={<IconSearch size={14} />} value={busca} onChange={(e) => setBusca(e.currentTarget.value)} w={220} placeholder="ticker ou nome" />
          <Switch label="Só margem p/ opções" checked={soMargem} mb={8} onChange={(e) => {
            if (e.currentTarget.checked && !d.margem.total) return avisarErro('Importe primeiro a planilha de ativos aceitos como margem.', 'Lista de margem')
            setSoMargem(e.currentTarget.checked)
          }} />
        </Group>
        <Tabela<Item & { cor?: string }> linhas={d.itens.map((i) => ({ ...i, cor: marcados.has(i.ticker) ? 'positivo' : undefined }))} altura={420} selecao="uma" idDaLinha={(i) => i.ticker}
          aoSelecionar={(ls) => setSel(ls[0] ?? null)} aoClicarCelula={(i, c) => c === 'sel' && alternar(i.ticker)} carregando={cat.isFetching && !cat.data} ajustarColunas={false}
          colunas={[
            { field: 'sel' as any, headerName: '✓', width: 54, cellStyle: { textAlign: 'center', cursor: 'pointer', fontSize: 15 }, valueGetter: (p: any) => (marcados.has(p.data?.ticker) ? '☑' : '☐'), sortable: false, headerTooltip: 'Clique para marcar/desmarcar' },
            col.texto('ticker', 'Ticker', { width: 100, cellStyle: { fontWeight: 600 } }),
            col.texto('empresa', 'Empresa/Rendimento', { flex: 2, minWidth: 220, valueGetter: (p: any) => p.data && empresaRendimento(p.data) }),
            col.texto('setor', 'Setor', { flex: 1, minWidth: 160 }),
            col.centro('tipo', 'Tipo', { width: 100 }),
            col.centro('margem', 'Margem', { width: 90, valueFormatter: (p: any) => (p.value ? '🛡' : '') }),
            col.centro('setor_ia', 'IA', { width: 64, valueFormatter: (p: any) => (p.value ? (d.usar_ia ? '🤖' : '·') : '') }),
          ]} />
        <Group justify="space-between" mt="xs">
          <Text size="xs" c="dimmed" maw={900}>{detalheIa ?? 'Clique em ☐ para marcar um ativo. Selecione uma linha para ver o que a IA mudou.'}</Text>
          <Button size="xs" variant="default" color="red" leftSection={<IconTrash size={14} />} disabled={!sel} onClick={remover}>Remover do catálogo</Button>
        </Group>
      </Secao>

      <Secao>
        <Group justify="space-between" gap="sm">
          <Group gap="sm">
            <Button color={mercado.rodando ? 'red' : 'green'} leftSection={mercado.rodando ? <IconPlayerStop size={16} /> : <IconRefresh size={16} />} onClick={atualizarMercado}>
              {mercado.rodando ? 'Parar atualização' : 'Atualizar dados de mercado'}
            </Button>
            <Text size="sm">Comparar:</Text>
            <SegmentedControl size="sm" value={esc} data={[{ value: 'marcados', label: 'os marcados ✓' }, { value: 'exibidos', label: 'a lista exibida (filtro)' }]}
              onChange={(v) => { setEscopo(v as 'marcados' | 'exibidos'); api.put('/explorar/escopo', { valor: v }).catch(() => undefined) }} />
            <Button size="xs" variant="default" leftSection={<IconSquareCheck size={14} />} onClick={() => setMarcados(new Set([...marcados, ...d.itens.map((i) => i.ticker)]))}>Marcar exibidos</Button>
            <Button size="xs" variant="default" leftSection={<IconSquare size={14} />} onClick={() => setMarcados(new Set())}>Limpar marcação</Button>
          </Group>
          <Badge size="lg" variant="light">{marcados.size} marcado(s){exibidosMarcados !== marcados.size ? ` · ${exibidosMarcados} na lista` : ''}</Badge>
        </Group>
        <Text size="xs" c="dimmed" mt="xs">{mercado.rodando ? `⏳ ${mercado.tarefa?.progresso || 'Atualizando...'}` : d.mercado.texto}</Text>
      </Secao>

      <Tabs value={aba} onChange={setAba} variant="outline" radius="md" keepMounted={false}>
        <Tabs.List>
          {CLASSES.map((c) => <Tabs.Tab key={c.id} value={c.id} leftSection={c.icone}>{c.nome} ({porClasse[c.id].length})</Tabs.Tab>)}
        </Tabs.List>
        {CLASSES.map((c) => (
          <Tabs.Panel key={c.id} value={c.id} pt="md">
            <PainelExplorar classe={c.id} meta={m.paineis[c.id]} tickers={porClasse[c.id]} soComDados={esc === 'exibidos'} />
          </Tabs.Panel>
        ))}
      </Tabs>

      {manual && <JanelaManual setores={d.setores} tipos={m.tipos_manual} aoFechar={() => setManual(false)} aoSalvar={recarregarCatalogo} />}
      {chave && <JanelaChaveApi aoFechar={() => setChave(false)} />}
      {escopoIa && <JanelaEscopoIa aoFechar={() => setEscopoIa(false)} aoIniciar={(t) => ia.acompanhar(t)} escopos={[
        { chave: 'pendentes', texto: 'Sem setor definido (ações em “Outros” e FIIs sem tipo), ainda não vistos pela IA', tickers: d.pendentes_ia },
        { chave: 'selecionados', texto: 'Os marcados com ✓', tickers: [...marcados].sort() },
        { chave: 'exibidos', texto: 'A lista exibida agora (filtro atual)', tickers: d.itens.map((i) => i.ticker) },
        { chave: 'todos', texto: 'Todo o catálogo (revisa também os setores já preenchidos)', tickers: Object.keys(d.classes) },
      ]} />}
    </Pagina>
  )
}

function PainelExplorar({ classe, meta, tickers, soComDados }: { classe: Classe; meta: MetaPainel; tickers: string[]; soComDados: boolean }) {
  const [tk] = useDebouncedValue(tickers, 300)
  const q = useQuery({
    queryKey: ['explorar-ind', classe, soComDados, tk.join(',')],
    queryFn: () => api.post<DadosPainel>('/explorar/indicadores', { classe, tickers: tk, so_com_dados: soComDados }),
    placeholderData: keepPreviousData,
  })
  if (q.error) return <ErroCarregar erro={q.error} />
  return (
    <PainelIndicadores meta={meta} dados={q.data} carregando={q.isFetching && !q.data}
      textoVazio="Marque ativos com ✓ na lista acima ou escolha “a lista exibida”."
      textoSemDados="Ainda sem dados de mercado: clique em “Atualizar dados de mercado”."
      aoEditar={classe === 'acao' ? async (t, ch, tx) => { const ok = await editarValorAcao(t, ch, tx); if (ok) q.refetch(); return ok } : undefined} />
  )
}

function JanelaManual({ setores, tipos, aoFechar, aoSalvar }: { setores: string[]; tipos: string[]; aoFechar: () => void; aoSalvar: () => void }) {
  const { executar, ocupado } = useAcao()
  const [f, setF] = useState({ ticker: '', empresa: '', setor: '', tipo: tipos[0] ?? 'Ação BR' })
  async function salvar() {
    if (!f.ticker.trim() || !f.setor.trim() || !f.tipo.trim()) return avisarErro('Preencha ao menos Ticker, Setor e Tipo.')
    if (await executar(() => api.post('/explorar/catalogo', f))) { avisarOk(`“${f.ticker.toUpperCase()}” foi adicionado ao catálogo.`); aoSalvar(); aoFechar() }
  }
  return (
    <Modal opened onClose={aoFechar} centered title={<Text fw={700}>Novo ativo no catálogo</Text>}>
      <Stack>
        <Alert color="yellow" variant="light">Isso só cadastra o ativo para fins de COMPARAÇÃO nesta página — não afeta sua carteira real (Cadastro/Meus Ativos).</Alert>
        <TextInput label="Ticker" required data-autofocus value={f.ticker} onChange={(e) => setF({ ...f, ticker: e.currentTarget.value.toUpperCase() })} />
        <TextInput label="Empresa/Rendimento" value={f.empresa} onChange={(e) => setF({ ...f, empresa: e.currentTarget.value })} />
        <Autocomplete label="Setor" required description="Escolha um existente ou digite um novo." data={setores} value={f.setor} onChange={(v) => setF({ ...f, setor: v })} limit={40} />
        <Select label="Tipo" required data={tipos} value={f.tipo} onChange={(v) => v && setF({ ...f, tipo: v })} allowDeselect={false} />
        <Group justify="flex-end">
          <Button variant="default" onClick={aoFechar}>Cancelar</Button>
          <Button loading={ocupado} onClick={salvar}>Adicionar</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function JanelaEscopoIa({ escopos, aoFechar, aoIniciar }: { escopos: { chave: string; texto: string; tickers: string[] }[]; aoFechar: () => void; aoIniciar: (t: Tarefa) => void }) {
  const info = useQuery({ queryKey: ['explorar-ia-info'], queryFn: () => api.get<{ via_ponte: boolean; modelo: string; lote_api: number; lote_ponte: number }>('/explorar/ia/info') })
  const [escolha, setEscolha] = useState(escopos.find((e) => e.tickers.length)?.chave ?? escopos[0].chave)
  const { executar, ocupado } = useAcao()
  const i = info.data
  const n = escopos.find((e) => e.chave === escolha)?.tickers.length ?? 0
  const lote = i ? (i.via_ponte ? i.lote_ponte : i.lote_api) : 1
  async function enviar() {
    const tickers = escopos.find((e) => e.chave === escolha)?.tickers ?? []
    const t = await executar(() => api.post<Tarefa>('/explorar/ia', { tickers }))
    if (t) { aoIniciar(t); aoFechar() }
  }
  return (
    <Modal opened onClose={aoFechar} centered size="lg" title={<Text fw={700}>Quais ativos enviar ao Claude?</Text>}>
      {!i ? <Carregando /> : (
        <Stack>
          <Radio.Group value={escolha} onChange={setEscolha}>
            <Stack gap="xs">
              {escopos.map((e) => <Radio key={e.chave} value={e.chave} disabled={!e.tickers.length} label={`${e.texto}: ${e.tickers.length}`} />)}
            </Stack>
          </Radio.Group>
          <Text size="sm" c="dimmed">A IA define o setor das ações sem setor, o tipo dos FIIs (Tijolo, Papel, Híbrido, Fundo de fundos, Fiagro), o tipo da renda fixa (Tesouro Selic, Tesouro IPCA+, Prefixado, CDI, Crédito Privado) com quanto ela rende (ex.: IPCA + 7,1% a.a.) e um nome legível. Só tickers, nomes e setores públicos são enviados. O setor original fica guardado.</Text>
          <Alert color={i.via_ponte ? 'blue' : 'yellow'} variant="light">
            {i.via_ponte
              ? `Sem chave da API: vai pela Ponte Claude, sem busca na web. Cada lote de ${i.lote_ponte} ativos é um pedido: deixe a Ponte aberta e clique em Responder em cada um.`
              : `O Claude (${i.modelo}) classifica em lotes de ${i.lote_api} ativos e só pesquisa na web os que não reconhecer. É cobrado na sua conta da API: centavos por lote, alguns reais para o catálogo inteiro.`}
          </Alert>
          <Text size="sm" fw={600}>{n} ativo(s) em {Math.ceil(n / lote)} lote(s).</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={aoFechar}>Cancelar</Button>
            <Button color="blue" disabled={!n} loading={ocupado} onClick={enviar}>Enviar</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  )
}

type Analise = { id: string; nome: string; total: number; ignoradas: number; exemplos: string[] }
type Confirmacao = { linhas: string[]; divergencias: { marcar: string[]; desmarcar: string[] } }

function ImportarListaMargem({ aoTerminar }: { aoTerminar: () => void }) {
  const [analise, setAnalise] = useState<Analise | null>(null)
  const [conf, setConf] = useState<Confirmacao | null>(null)
  const [marcar, setMarcar] = useState(true)
  const [desmarcar, setDesmarcar] = useState(true)
  const { executar, ocupado } = useAcao()
  const resetar = useRef<() => void>(null)

  async function escolher(f: File | null) {
    resetar.current?.()
    if (!f) return
    const form = new FormData()
    form.append('arquivo', f)
    try { setAnalise(await api.enviar<Analise>('/explorar/lista-margem/analisar', form)) } catch (e) { avisarErro(e, 'Planilha de margem') }
  }
  async function confirmar() {
    if (!analise) return
    const r = await executar(() => api.post<Confirmacao>(`/explorar/lista-margem/${analise.id}/confirmar`))
    setAnalise(null)
    if (r) { setConf(r); aoTerminar() }
  }
  async function finalizar() {
    if (!conf) return
    const corpo = { marcar: marcar ? conf.divergencias.marcar : [], desmarcar: desmarcar ? conf.divergencias.desmarcar : [] }
    if (corpo.marcar.length || corpo.desmarcar.length) await executar(() => api.post('/explorar/lista-margem/sincronizar', corpo), { recarregar: ['cadastro', 'meus-ativos'] })
    setConf(null)
  }

  return (
    <>
      <FileButton resetRef={resetar} onChange={escolher} accept=".xlsx,.xlsm,.xls,.csv,.txt">
        {(p) => <Button {...p} size="xs" variant="default" leftSection={<IconFileSpreadsheet size={14} />}>Importar lista de margem</Button>}
      </FileButton>
      {analise && (
        <Modal opened onClose={() => setAnalise(null)} centered title={<Text fw={700}>Importar lista de margem</Text>}>
          <Stack>
            <Text size="sm"><b>{analise.nome}</b>: {analise.total} ativo(s) encontrados ({analise.exemplos.join(', ')}{analise.total > 6 ? '...' : ''}).</Text>
            {analise.ignoradas > 0 && <Text size="sm" c="dimmed">{analise.ignoradas} linha(s) de título, cabeçalho ou total foram ignoradas.</Text>}
            <Alert color="yellow" variant="light">Esta lista vai SUBSTITUIR a anterior.</Alert>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAnalise(null)}>Cancelar</Button>
              <Button loading={ocupado} onClick={confirmar}>Importar</Button>
            </Group>
          </Stack>
        </Modal>
      )}
      {conf && (
        <Modal opened onClose={finalizar} centered size="lg" title={<Text fw={700}>Lista de margem importada</Text>}>
          <Stack>
            {conf.linhas.map((l, i) => <Text key={i} size="sm">{l}</Text>)}
            {conf.divergencias.marcar.length > 0 && (
              <Checkbox checked={marcar} onChange={(e) => setMarcar(e.currentTarget.checked)}
                label={`Marcar como Margem p/ Opções os seus ativos que estão na lista: ${conf.divergencias.marcar.join(', ')}`} />
            )}
            {conf.divergencias.desmarcar.length > 0 && (
              <Checkbox checked={desmarcar} onChange={(e) => setDesmarcar(e.currentTarget.checked)}
                label={`Desmarcar os seus ativos marcados como margem que NÃO estão na lista: ${conf.divergencias.desmarcar.join(', ')}`} />
            )}
            <Group justify="flex-end"><Button loading={ocupado} onClick={finalizar}>Concluir</Button></Group>
          </Stack>
        </Modal>
      )}
    </>
  )
}
