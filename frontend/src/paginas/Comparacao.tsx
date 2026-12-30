// Comparação: indicadores das ações, FIIs e ETFs em carteira, com premissas e revisão pela IA.
import { useState } from 'react'
import { Button, Group, Stack, Text, Tabs, Switch, Select, NumberInput, Modal, PasswordInput, Badge } from '@mantine/core'
import { modals } from '@mantine/modals'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconRobot, IconKey, IconRefresh, IconChartBar, IconBuilding, IconBasket } from '@tabler/icons-react'
import { api, avisarErro, avisarFimTarefa, useTarefa } from '../api'
import { Pagina, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { PainelIndicadores, editarValorAcao, type MetaPainel, type DadosPainel } from '../componentes/PainelIndicadores'
import { numero } from '../formatacao'

type Parametros = { ke: number; taxa_bazin: number; premio_fii: number; tesouro_ipca: number; tesouro_ipca_origem?: string; metodos: Record<string, string>; metodo: string }
type Dados = DadosPainel & { ipca: { valor: number; referencia: string } | null; parametros: Parametros; atualizando: boolean }
type Meta = Record<'acao' | 'fii' | 'etf', MetaPainel> & { sub_aba: string }
const CLASSES = [
  { id: 'acao', nome: 'Ações', icone: <IconChartBar size={16} /> },
  { id: 'fii', nome: 'FIIs', icone: <IconBuilding size={16} /> },
  { id: 'etf', nome: 'ETFs', icone: <IconBasket size={16} /> },
] as const

export default function Comparacao() {
  const meta = useQuery({ queryKey: ['comparacao-meta'], queryFn: () => api.get<Meta>('/comparacao/meta'), staleTime: Infinity })
  const qc = useQueryClient()
  const [aba, setAba] = useState<string | null>(null)
  const [chaveAberta, setChaveAberta] = useState(false)
  const usarIa = useQuery({ queryKey: ['comparacao', 'acao'], queryFn: () => api.get<Dados>('/comparacao/acao'), enabled: false })
  const ia = useTarefa((t) => { avisarFimTarefa(t, 'IA concluída'); qc.invalidateQueries({ queryKey: ['comparacao'] }) })

  if (meta.error) return <ErroCarregar erro={meta.error} />
  const m = meta.data
  if (!m) return <Carregando />
  const atual = aba ?? CLASSES[Number(m.sub_aba) || 0].id

  async function corrigirUm(ticker: string, classe: string) {
    try {
      const info = await api.get<{ via_ponte: boolean; modelo: string }>('/comparacao/ia/info')
      const oque = classe === 'acao' ? 'a categoria e os dados do setor (e consenso de lucro, com fonte)'
        : classe === 'fii' ? 'o tipo do FII' : 'o índice, a taxa, o patrimônio e o NAV (primeiro o app baixa o NAV oficial do site da gestora; a IA só procura o que faltar)'
      const texto = info.via_ponte
        ? `Pela Ponte Claude: revisa só ${ticker} (${oque}). A ponte pode não ter busca na web; nesse caso o NAV fica vazio. Deixe a Ponte Claude aberta e clique em Responder.`
        : `O Claude (${info.modelo}) vai pesquisar na web só ${ticker}: ${oque}. É cobrado na sua conta da API, bem menos que a análise de toda a carteira. Os outros ativos continuam como estão.`
      modals.openConfirmModal({
        title: `Corrigir ${ticker} com IA`, children: <Text size="sm">{texto}</Text>,
        labels: { confirm: 'Continuar', cancel: 'Cancelar' },
        onConfirm: async () => { try { ia.acompanhar(await api.post('/comparacao/ia', { tickers: [ticker] })) } catch (e) { avisarErro(e) } },
      })
    } catch (e) { avisarErro(e) }
  }

  async function dispararIa() {
    try {
      const info = await api.get<{ via_ponte: boolean; modelo: string; tem_dados: boolean; acoes: number; fiis: number; etfs: number }>('/comparacao/ia/info')
      if (!info.tem_dados) return avisarErro('Clique em “Atualizar dados” na sub-aba Ações (e nas de FIIs e ETFs) antes: a IA usa os setores do Fundamentus como ponto de partida.', 'Atualize os dados primeiro')
      const texto = info.via_ponte
        ? `Sem chave da API: o pedido vai pela Ponte Claude e classifica ${info.acoes} ações, ${info.fiis} FIIs e ${info.etfs} ETFs. Só tickers, setores e indicadores públicos são enviados. A ponte não busca na web, então Basileia, consenso de lucro, taxas e Tesouro IPCA+ não são atualizados (exigem a chave da API). Deixe a Ponte Claude aberta e clique em Responder quando o pedido aparecer.`
        : `O Claude (${info.modelo}) vai pesquisar na web e revisar ${info.acoes} ações, ${info.fiis} FIIs e ${info.etfs} ETFs: categoria de cada ação e tipo de cada FII; Basileia, inadimplência e eficiência dos bancos; índice combinado das seguradoras; consenso de lucro e payout distorcido (só com fonte); índice, taxa, patrimônio e NAV dos ETFs (o NAV só dos que o app não conseguiu baixar da gestora); taxa do Tesouro IPCA+. Só tickers, setores e indicadores públicos são enviados (nada de quantidades ou valores seus). Leva alguns minutos e é cobrado na sua conta da API (em geral alguns reais por análise).`
      modals.openConfirmModal({
        title: 'Categorizar e corrigir com IA', size: 'lg', children: <Text size="sm">{texto}</Text>,
        labels: { confirm: 'Continuar', cancel: 'Cancelar' },
        onConfirm: async () => { try { ia.acompanhar(await api.post('/comparacao/ia')) } catch (e) { avisarErro(e) } },
      })
    } catch (e) { avisarErro(e) }
  }

  return (
    <Pagina titulo="Comparação"
      subtitulo="Indicadores dos ativos em carteira, lado a lado. Marque os indicadores e ativos à esquerda; clique no título de uma coluna para ordenar; selecione um ativo para ver o cálculo."
      acoes={<>
        <Button color="blue" leftSection={<IconRobot size={16} />} loading={ia.rodando} onClick={dispararIa}>Categorizar e corrigir com IA</Button>
        <Button variant="default" leftSection={<IconKey size={16} />} onClick={() => setChaveAberta(true)}>Chave da API</Button>
        <ChaveUsarIa url="/comparacao/usar-ia" inicial={usarIa.data?.usar_ia ?? true} aoMudar={() => qc.invalidateQueries({ queryKey: ['comparacao'] })} />
      </>}>
      {ia.rodando && <Nota titulo="IA trabalhando">{ia.tarefa?.progresso || 'Aguarde...'}</Nota>}
      <Tabs value={atual} onChange={(v) => { setAba(v); api.put('/comparacao/sub-aba', { valor: String(CLASSES.findIndex((c) => c.id === v)) }).catch(() => undefined) }} variant="outline" radius="md" keepMounted={false}>
        <Tabs.List>
          {CLASSES.map((c) => <Tabs.Tab key={c.id} value={c.id} leftSection={c.icone}>{c.nome}</Tabs.Tab>)}
        </Tabs.List>
        {CLASSES.map((c) => (
          <Tabs.Panel key={c.id} value={c.id} pt="md">
            <PainelClasse classe={c.id} meta={m[c.id]} iaRodando={ia.rodando} aoCorrigir={(t) => corrigirUm(t, c.id)} />
          </Tabs.Panel>
        ))}
      </Tabs>
      {chaveAberta && <JanelaChaveApi aoFechar={() => setChaveAberta(false)} />}
    </Pagina>
  )
}

function PainelClasse({ classe, meta, iaRodando, aoCorrigir }: {
  classe: 'acao' | 'fii' | 'etf'; meta: MetaPainel; iaRodando: boolean; aoCorrigir: (ticker: string) => void
}) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['comparacao', classe], queryFn: () => api.get<Dados>(`/comparacao/${classe}`) })
  const t = useTarefa((x) => { avisarFimTarefa(x, 'Dados atualizados'); q.refetch() })
  const d = q.data
  if (q.error) return <ErroCarregar erro={q.error} />

  async function atualizar() {
    try { t.acompanhar(await api.post(`/comparacao/${classe}/atualizar`)) } catch (e) { avisarErro(e) }
  }
  async function parametro(chave: string, valor: number | null) {
    try { await api.put('/comparacao/parametro', { chave, valor }); qc.invalidateQueries({ queryKey: ['comparacao'] }) } catch (e) { avisarErro(e) }
  }

  const p = d?.parametros
  const topo = (
    <Group gap="sm" align="flex-end">
      {classe === 'acao' && p && (
        <>
          <Select size="xs" label="Lucro projetado" w={190} data={Object.entries(p.metodos).map(([value, label]) => ({ value, label }))} value={p.metodo} allowDeselect={false}
            onChange={async (v) => { if (v) { await api.put('/comparacao/metodo-lucro', { valor: v }).catch(avisarErro); q.refetch() } }} />
          <Badge variant="light" size="lg" mb={2}>{d?.ipca ? `IPCA 12m (IBGE, ${d.ipca.referencia}): ${numero(d.ipca.valor * 100, 2)}%` : 'IPCA 12m: atualize os dados'}</Badge>
          <CampoTaxa rotulo="Ke (P/VP justo)" valor={p.ke} aoSalvar={(v) => parametro('ke', v)} />
          <CampoTaxa rotulo="Taxa Bazin" valor={p.taxa_bazin} aoSalvar={(v) => parametro('taxa_bazin', v)} />
        </>
      )}
      {classe === 'fii' && p && (
        <>
          <CampoTaxa rotulo="Tesouro IPCA+" valor={p.tesouro_ipca_origem === 'digitado' ? p.tesouro_ipca : null} vazio
            dica={p.tesouro_ipca_origem && p.tesouro_ipca_origem !== 'digitado' ? `IA: ${numero(p.tesouro_ipca * 100, 2)}%` : undefined} aoSalvar={(v) => parametro('tesouro_ipca', v)} />
          <CampoTaxa rotulo="Prêmio" valor={p.premio_fii} aoSalvar={(v) => parametro('premio_fii', v)} />
        </>
      )}
      <Button size="xs" color="green" leftSection={<IconRefresh size={14} />} loading={t.rodando || d?.atualizando} onClick={atualizar}>Atualizar dados</Button>
    </Group>
  )

  return (
    <Stack>
      {t.rodando && <Nota titulo="Atualizando">{t.tarefa?.progresso || 'Aguarde...'}</Nota>}
      <PainelIndicadores meta={meta} dados={d} carregando={q.isFetching && !d} topo={topo}
        textoVazio="Nenhum ativo desta classe em carteira." textoSemDados="Ainda sem dados: clique em “Atualizar dados”."
        aoEditar={classe !== 'fii' ? async (tk, ch, tx) => { const ok = await editarValorAcao(tk, ch, tx); if (ok) q.refetch(); return ok } : undefined}
        acaoDetalhe={(l) => (
          <Button size="xs" variant="light" leftSection={<IconRobot size={14} />} disabled={!l} loading={iaRodando} onClick={() => l && aoCorrigir(l.ticker)}>
            {l ? `Corrigir ${l.ticker} com IA` : 'Corrigir com IA'}
          </Button>
        )} />
    </Stack>
  )
}

function CampoTaxa({ rotulo, valor, aoSalvar, vazio, dica }: { rotulo: string; valor: number | null; aoSalvar: (v: number | null) => void; vazio?: boolean; dica?: string }) {
  const [texto, setTexto] = useState<string | number>(valor == null ? '' : +(valor * 100).toFixed(4))
  const salvar = () => {
    if (texto === '' && vazio) return aoSalvar(null)
    const n = Number(texto)
    if (!Number.isFinite(n) || n < 0 || n >= 100) return setTexto(valor == null ? '' : +(valor * 100).toFixed(4))
    if (valor == null || Math.abs(n / 100 - valor) > 1e-9) aoSalvar(n / 100)
  }
  return (
    <NumberInput size="xs" label={rotulo} description={dica} w={120} value={texto} onChange={setTexto} suffix="%" decimalSeparator="," decimalScale={2} hideControls
      onBlur={salvar} onKeyDown={(e) => e.key === 'Enter' && salvar()} />
  )
}

export function ChaveUsarIa({ url, inicial, aoMudar }: { url: string; inicial: boolean; aoMudar: () => void }) {
  const [ligado, setLigado] = useState<boolean | null>(null)
  const v = ligado ?? inicial
  return <Switch label="Usar correções da IA" checked={v} onChange={async (e) => {
    const n = e.currentTarget.checked
    setLigado(n)
    try { await api.put(url, { ligado: n }); aoMudar() } catch (er) { avisarErro(er) }
  }} />
}

export function JanelaChaveApi({ aoFechar }: { aoFechar: () => void }) {
  const q = useQuery({ queryKey: ['ia-chave'], queryFn: () => api.get<{ definida: boolean; final: string | null; via_ponte: boolean }>('/comparacao/ia/chave') })
  const [chave, setChave] = useState('')
  const qc = useQueryClient()
  async function salvar(valor: string | null) {
    try { await api.put('/comparacao/ia/chave', { chave: valor }); qc.invalidateQueries({ queryKey: ['ia-chave'] }); aoFechar() } catch (e) { avisarErro(e) }
  }
  return (
    <Modal opened onClose={aoFechar} centered title={<Text fw={700}>Chave da API do Claude</Text>}>
      <Stack>
        <Text size="sm" c="dimmed">Deixe em branco para usar o app Ponte Claude (só classifica, sem busca na web) ou a variável ANTHROPIC_API_KEY. Para a análise completa, cole uma chave criada em console.anthropic.com. A chave fica só no banco local (carteira.db).</Text>
        {q.data && <Text size="sm">{q.data.definida ? `Chave salva (termina em …${q.data.final}).` : q.data.via_ponte ? 'Nenhuma chave: usando a Ponte Claude.' : 'Nenhuma chave salva: usando ANTHROPIC_API_KEY do sistema.'}</Text>}
        <PasswordInput data-autofocus label="Nova chave" value={chave} onChange={(e) => setChave(e.currentTarget.value)} placeholder="sk-ant-..." />
        <Group justify="flex-end">
          {q.data?.definida && <Button variant="light" color="red" onClick={() => salvar(null)}>Remover chave</Button>}
          <Button variant="default" onClick={aoFechar}>Cancelar</Button>
          <Button disabled={!chave.trim()} onClick={() => salvar(chave)}>Salvar</Button>
        </Group>
      </Stack>
    </Modal>
  )
}
