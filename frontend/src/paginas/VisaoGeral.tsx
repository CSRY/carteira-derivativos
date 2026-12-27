// Visão Geral: patrimônio por classe vs % recomendada, aporte para balancear e Yield médio.
import { useState } from 'react'
import { Button, Group, Modal, Select, Stack, Text, TextInput, Badge, SimpleGrid } from '@mantine/core'
import { modals } from '@mantine/modals'
import { useQuery } from '@tanstack/react-query'
import { IconRefresh, IconSearch, IconList, IconBan, IconArrowBackUp, IconDeviceFloppy } from '@tabler/icons-react'
import { api, useAcao, useTarefa, avisarErro, avisarFimTarefa, type Tarefa } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col, celula, corSinal } from '../componentes/Tabela'
import { Grafico } from '../componentes/Grafico'
import { useCores } from '../componentes/cores'
import { numero, pct } from '../formatacao'

type Classe = { classe: string; valor_atual: number; pct_atual: number; pct_recomendada: number | null; aporte: number | null; internacional: boolean; margem_opcoes: boolean }
type Yield = {
  yield_medio: number | null; quantidade_considerados: number
  detalhes: { ticker: string; classe: string; yield: number; origem: 'auto' | 'manual' }[]
  pendentes: { ticker: string; classe: string }[]; ignorados: { ticker: string; classe: string }[]
}
type Dados = { classes: Classe[]; total_geral: number; soma_recomendada: number; yield: Yield }

export default function VisaoGeral() {
  const q = useQuery({ queryKey: ['visao-geral'], queryFn: () => api.get<Dados>('/visao-geral') })
  const { executar } = useAcao()
  const c = useCores()
  const [classe, setClasse] = useState<string | null>(null)
  const [pctTexto, setPctTexto] = useState('')
  const [selecionado, setSelecionado] = useState<{ ticker: string; status: string } | null>(null)
  const [yieldTexto, setYieldTexto] = useState('')
  const [verYields, setVerYields] = useState(false)
  const busca = useTarefa((t: Tarefa) => { avisarFimTarefa(t); q.refetch() })

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  if (!d) return <Carregando />
  const y = d.yield

  async function salvarPct() {
    if (!classe) return avisarErro('Selecione uma classe.')
    const ok = await executar(() => api.put('/visao-geral/percentual', { classe, percentual: pctTexto }), { recarregar: ['visao-geral', 'dashboard'] })
    if (ok) setPctTexto('')
  }

  async function iniciar(url: string) {
    try { busca.acompanhar(await api.post<Tarefa>(url)) } catch (e) { avisarErro(e) }
  }

  function atualizarTodos() {
    modals.openConfirmModal({
      title: 'Atualizar todos os Yields',
      children: <Text size="sm">Isso busca de novo o DY de todas as Ações e FIIs cadastrados, atualizando os valores salvos (o que não for encontrado mantém o valor anterior). Continuar?</Text>,
      labels: { confirm: 'Atualizar', cancel: 'Cancelar' },
      onConfirm: () => iniciar('/visao-geral/yield/atualizar-todos'),
    })
  }

  const pendentes = [
    ...y.pendentes.map((p) => ({ ...p, status: 'Pendente', cor: 'alerta' })),
    ...y.ignorados.map((p) => ({ ...p, status: 'Desconsiderado', cor: 'apagado' })),
  ]
  const comMeta = d.classes.filter((x) => x.pct_recomendada !== null)
  const linhas = d.classes.map((x) => ({ ...x, cor: x.internacional ? 'alerta' : x.margem_opcoes ? 'destaque' : null }))

  return (
    <Pagina titulo="Visão Geral da Carteira"
      subtitulo="Divisão do patrimônio entre as classes de ativo, separando investimentos marcados como “Exterior” ou “Margem para opções” no Cadastro. Renda Fixa usa o valor atualizado manualmente em Meus Ativos.">
      <SimpleGrid cols={{ base: 1, lg: 2 }}>
        <Secao titulo="Patrimônio por classe" descricao="Aporte para balancear: quanto falta (ou sobra) em cada classe para chegar na % recomendada.">
          <Tabela<any> linhas={linhas} maxLinhasAuto={14}
            totais={[{ classe: 'TOTAL', valor_atual: d.total_geral, pct_atual: 100, pct_recomendada: d.soma_recomendada || null }]}
            aoClicar={(l) => { setClasse(l.classe); setPctTexto(l.pct_recomendada !== null ? numero(l.pct_recomendada, 2) : '') }}
            colunas={[
              col.texto('classe', 'Classe', { flex: 1, minWidth: 180 }),
              col.moeda('valor_atual', 'Valor atual'),
              col.pct('pct_atual', '% atual'),
              col.pct('pct_recomendada', '% recomendada'),
              col.moeda('aporte', 'Aporte p/ balancear', { cellStyle: celula(corSinal) }),
            ]} />
          <Group mt="md" align="flex-end">
            <Select label="Classe" data={d.classes.map((x) => x.classe)} value={classe} onChange={setClasse} w={260} searchable />
            <TextInput label="% recomendada do patrimônio" value={pctTexto} onChange={(e) => setPctTexto(e.currentTarget.value)} w={190}
              onKeyDown={(e) => e.key === 'Enter' && salvarPct()} />
            <Button onClick={salvarPct} leftSection={<IconDeviceFloppy size={16} />}>Salvar</Button>
          </Group>
          <Text size="xs" c="dimmed" mt="xs">Clique numa classe da tabela para editá-la. As % não precisam somar 100%, mas o ideal é que somem (agora: {pct(d.soma_recomendada)}).</Text>
        </Secao>

        <Secao titulo="Atual vs recomendada (%)">
          {comMeta.length ? (
            <Grafico altura={Math.max(260, comMeta.length * 46 + 60)} opcao={{
              legend: { data: ['Atual', 'Recomendada'] },
              tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v) => pct(v as number) },
              xAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${v}%` } },
              yAxis: { type: 'category', data: comMeta.map((x) => x.classe), inverse: true, splitLine: { show: false } },
              series: [
                { name: 'Atual', type: 'bar', data: comMeta.map((x) => x.pct_atual), barMaxWidth: 14, itemStyle: { color: c.ouro, borderRadius: [0, 4, 4, 0] } },
                { name: 'Recomendada', type: 'bar', data: comMeta.map((x) => x.pct_recomendada), barMaxWidth: 14, itemStyle: { color: c.positivo, borderRadius: [0, 4, 4, 0] } },
              ],
            }} />
          ) : <Text c="dimmed">Defina ao menos uma % recomendada para ver o comparativo.</Text>}
        </Secao>
      </SimpleGrid>

      <Secao titulo="Yield médio da carteira (Ações + FIIs)"
        acoes={<>
          <Button variant="default" leftSection={<IconList size={16} />} onClick={() => setVerYields(true)}>Ver yields considerados</Button>
          <Button variant="default" leftSection={<IconRefresh size={16} />} onClick={atualizarTodos} disabled={busca.rodando}>Atualizar todos</Button>
          <Button leftSection={<IconSearch size={16} />} onClick={() => iniciar('/visao-geral/yield/buscar-pendentes')} loading={busca.rodando}>Buscar pendentes</Button>
        </>}>
        <Group align="baseline" gap="md">
          <Text fz={32} fw={700} c="var(--cor-positivo)">{y.yield_medio !== null ? `${numero(y.yield_medio, 2)}% a.a.` : 'sem dados'}</Text>
          <Text c="dimmed" size="sm">
            {y.quantidade_considerados} ativo(s) considerado(s){y.pendentes.length ? ` · ${y.pendentes.length} pendente(s)` : ''}{y.ignorados.length ? ` · ${y.ignorados.length} desconsiderado(s)` : ''}
          </Text>
          {busca.rodando && <Badge variant="light">{busca.tarefa?.progresso}</Badge>}
        </Group>
        <Text size="xs" c="dimmed" mb="md">Ponderado pelo valor de cada ativo. Só entram Ações e FIIs (inclusive Internacional e Margem p/ Opções). Ativos sem yield ficam fora do cálculo — não contam como 0%.</Text>

        <Text fw={600} mb={6}>Ativos sem yield automático — informe manualmente ou desconsidere</Text>
        <Tabela<any> linhas={pendentes} maxLinhasAuto={6} selecao="uma" vazio="Nenhum ativo pendente — todos têm yield disponível."
          aoSelecionar={(ls) => { setSelecionado(ls[0] ?? null); setYieldTexto('') }}
          colunas={[col.texto('ticker', 'Ticker'), col.texto('classe', 'Classe', { flex: 1 }), col.centro('status', 'Status')]} />
        <Group mt="sm" align="flex-end">
          <Text size="sm" fw={600} w={140}>{selecionado ? selecionado.ticker : 'Selecione um ativo'}</Text>
          <TextInput label="Yield manual (% a.a.)" value={yieldTexto} onChange={(e) => setYieldTexto(e.currentTarget.value)} w={170} disabled={!selecionado} />
          <Button disabled={!selecionado} leftSection={<IconDeviceFloppy size={16} />}
            onClick={() => executar(() => api.put('/visao-geral/yield-manual', { ticker: selecionado!.ticker, valor: yieldTexto }), { recarregar: ['visao-geral'], ok: `Yield manual de ${selecionado!.ticker} salvo.` })}>Salvar yield manual</Button>
          <Button variant="default" disabled={!selecionado || selecionado.status !== 'Pendente'} leftSection={<IconBan size={16} />}
            onClick={() => executar(() => api.put('/visao-geral/yield-ignorado', { ticker: selecionado!.ticker, ignorar: true }), { recarregar: ['visao-geral'] })}>Desconsiderar</Button>
          <Button variant="default" disabled={!selecionado || selecionado.status !== 'Desconsiderado'} leftSection={<IconArrowBackUp size={16} />}
            onClick={() => executar(() => api.put('/visao-geral/yield-ignorado', { ticker: selecionado!.ticker, ignorar: false }), { recarregar: ['visao-geral'] })}>Reconsiderar</Button>
        </Group>
      </Secao>

      <Nota>A Visão Geral agora usa as cotações atuais (as mesmas do Dashboard); o app antigo calculava esta página pelo preço médio.</Nota>

      <Modal opened={verYields} onClose={() => setVerYields(false)} title="Yields considerados no yield médio" size="lg" centered>
        <Stack>
          <Text fw={600} c="var(--cor-positivo)">Yield médio: {y.yield_medio !== null ? `${numero(y.yield_medio, 2)}% a.a.` : 'sem dados suficientes'}</Text>
          <Tabela<any> linhas={[...y.detalhes].sort((a, b) => b.yield - a.yield).map((x) => ({ ...x, origemTxt: x.origem === 'auto' ? 'Automático' : 'Manual', cor: x.origem === 'manual' ? 'destaque' : null }))}
            maxLinhasAuto={14} colunas={[col.texto('ticker', 'Ticker'), col.texto('classe', 'Classe', { flex: 1 }), col.pct('yield', 'Yield'), col.centro('origemTxt', 'Origem')]} />
          <Text size="xs" c="dimmed">{y.detalhes.length} considerado(s) · {y.pendentes.length} pendente(s) · {y.ignorados.length} desconsiderado(s)</Text>
        </Stack>
      </Modal>
    </Pagina>
  )
}

