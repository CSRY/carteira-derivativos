// Painel de indicadores (Comparação e Explorar Ativos): escolha de indicadores e ativos, tabela, gráfico e detalhe.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Button, Checkbox, Group, ScrollArea, Select, Stack, Text, Tooltip, Badge, Modal, TextInput, Code } from '@mantine/core'
import type { ColDef } from 'ag-grid-community'
import { api, avisarErro } from '../api'
import { Secao } from './Layout'
import { Tabela } from './Tabela'
import { Grafico } from './Grafico'
import { useCores } from './cores'
import { numero, moeda, dataHora } from '../formatacao'

export type Indicador = { chave: string; rotulo: string; grupo: string; padrao: boolean; editavel: boolean; pct: boolean; formato: string }
export type MetaPainel = {
  classe: string; chave_config: string; explicacao: string; colunas_fixas: { chave: string; rotulo: string }[]
  indicadores: Indicador[]; grafico_padrao: string
  explicacoes: Record<string, { sentido: string; definicao: string; nota: string }>; sentidos: Record<string, string>
  ignorar: Record<string, string[]>; so_para: Record<string, string[]>; priorizar: Record<string, string[]>
  preferidos: string[]; desmarcados: string[]
}
export type LinhaInd = Record<string, any> & { ticker: string; categoria?: string | null; manual: string[]; ia: string[]; avisos: string[]; detalhe: string }
export type DadosPainel = { linhas: LinhaInd[]; ultima: string | null; ultima_ia: string | null; usar_ia: boolean }

const LIMITE_GRAFICO = 25
const NAO_SE_APLICA = 'não se aplica'

export function formatarIndicador(v: unknown, formato: string): string {
  if (v === null || v === undefined || typeof v !== 'number' || !Number.isFinite(v)) return '—'
  switch (formato) {
    case 'pct': return `${numero(Math.abs(v) < 0.00005 ? 0 : v * 100, 2)}%`
    case 'ipca': return `IPCA ${v >= 0 ? '+' : '−'} ${numero(Math.abs(v) * 100, 2)}%`
    case 'moeda': return moeda(v)
    case 'bilhoes': return `R$ ${numero(v / 1e9, 2)} bi`
    case 'milhoes': return `R$ ${numero(v / 1e6, 1)} mi`
    case 'inteiro': return numero(v, 0)
    case 'vezes': return `${numero(v, 2)}x`
    default: return numero(v, 2)
  }
}

function aplica(m: MetaPainel, chave: string, categoria?: string | null) {
  if (categoria && (m.ignorar[categoria] ?? []).includes(chave)) return false
  return !(chave in m.so_para) || (!!categoria && m.so_para[chave].includes(categoria))
}

export function PainelIndicadores({ meta, dados, carregando, textoVazio, textoSemDados, topo, aoEditar, acaoDetalhe }: {
  meta: MetaPainel; dados: DadosPainel | undefined; carregando?: boolean; textoVazio: string; textoSemDados: string
  topo?: ReactNode; aoEditar?: (ticker: string, chave: string, texto: string) => Promise<boolean>
  /** botão(ões) no quadro de detalhe, para o ativo selecionado (ex.: corrigir com IA só ele) */
  acaoDetalhe?: (l: LinhaInd | null) => ReactNode
}) {
  const c = useCores()
  const [preferidos, setPreferidos] = useState<Set<string>>(() => new Set(meta.preferidos))
  const [desmarcados, setDesmarcados] = useState<Set<string>>(() => new Set(meta.desmarcados))
  const [grafico, setGrafico] = useState<string | null>(meta.grafico_padrao)
  const [selecionada, setSelecionada] = useState<LinhaInd | null>(null)
  const [edicao, setEdicao] = useState<{ ticker: string; chave: string; texto: string } | null>(null)
  const ind = useMemo(() => Object.fromEntries(meta.indicadores.map((i) => [i.chave, i])), [meta])
  const linhas = dados?.linhas ?? []

  function salvar(p: Set<string> | null, d: Set<string> | null) {
    api.put('/comparacao/preferencias', { chave_config: meta.chave_config, indicadores: p ? [...p] : null, desmarcados: d ? [...d] : null }).catch(() => undefined)
  }

  const selecionadas = linhas.filter((l) => !desmarcados.has(l.ticker))
  const categoriasPriorizam = (k: string, ls = selecionadas) =>
    [...new Set(ls.map((l) => l.categoria).filter((cat): cat is string => !!cat && (meta.priorizar[cat] ?? []).includes(k)))].sort()
  const prioritario = (k: string, cat?: string | null) => !!cat && (meta.priorizar[cat] ?? []).includes(k)

  const bloqueados = useMemo(() => {
    const b: Record<string, string[]> = {}
    for (const i of meta.indicadores) {
      const k = i.chave
      let motivo = [...new Set(selecionadas.map((l) => l.categoria).filter((cat): cat is string => !!cat && (meta.ignorar[cat] ?? []).includes(k)))].sort()
      if (!motivo.length && k in meta.so_para && selecionadas.length && !selecionadas.some((l) => l.categoria && meta.so_para[k].includes(l.categoria)))
        motivo = [`só para ${[...meta.so_para[k]].sort().join(', ')}`]
      if (motivo.length) b[k] = motivo
    }
    return b
  }, [meta, selecionadas])

  const visiveis = meta.indicadores.filter((i) => preferidos.has(i.chave) && !bloqueados[i.chave]).map((i) => i.chave)
  useEffect(() => {
    if (grafico && !visiveis.includes(grafico)) setGrafico(visiveis.includes(meta.grafico_padrao) ? meta.grafico_padrao : visiveis[0] ?? null)
  }, [visiveis.join(','), grafico, meta.grafico_padrao]) // eslint-disable-line react-hooks/exhaustive-deps

  const colunas: ColDef<LinhaInd>[] = [
    { field: 'ticker', headerName: 'Ativo', pinned: 'left', width: 110, valueFormatter: (p) => (p.data?.avisos?.length ? '⚠ ' : '') + p.value,
      cellStyle: (p) => ({ fontWeight: 600, ...(p.data?.avisos?.length ? { color: c.alerta } : {}) }) },
    ...meta.colunas_fixas.map((f): ColDef<LinhaInd> => ({
      field: f.chave, headerName: f.rotulo, valueFormatter: (p) => (p.value || '—') + ((p.data?.ia ?? []).includes(f.chave) ? ' 🤖' : ''),
    })),
    ...visiveis.map((k): ColDef<LinhaInd> => {
      const i = ind[k]
      return {
        field: k, headerName: (categoriasPriorizam(k).length ? '★ ' : '') + i.rotulo + (i.editavel && aoEditar ? ' ✎' : ''),
        headerTooltip: meta.explicacoes[k]?.definicao,
        valueGetter: (p) => (p.data && aplica(meta, k, p.data.categoria) && typeof p.data[k] === 'number' ? p.data[k] : null),
        valueFormatter: (p) => {
          const l = p.data
          if (!l) return ''
          if (!aplica(meta, k, l.categoria)) return NAO_SE_APLICA
          let t = formatarIndicador(l[k], i.formato)
          if (prioritario(k, l.categoria)) t = '★ ' + t
          if (l.manual.includes(k)) t += ' ✎'
          else if (l.ia.includes(k)) t += ' 🤖'
          return t
        },
        cellStyle: (p) => ({ textAlign: 'right', fontVariantNumeric: 'tabular-nums', ...(p.data && !aplica(meta, k, p.data.categoria) ? { color: c.textoFraco, fontStyle: 'italic' } : {}) }),
        headerClass: 'ag-right-aligned-header',
      }
    }),
  ]

  // Gráfico: os melhores no topo conforme o sentido do indicador
  const g = grafico ? ind[grafico] : null
  const sentido = grafico ? meta.explicacoes[grafico]?.sentido ?? 'neutro' : 'neutro'
  let pontos = g ? selecionadas.filter((l) => typeof l[g.chave] === 'number' && aplica(meta, g.chave, l.categoria)).map((l) => ({ t: l.ticker, v: l[g.chave] as number, cat: l.categoria })) : []
  const totalPontos = pontos.length
  pontos.sort((a, b) => (sentido === 'menor' ? a.v - b.v : b.v - a.v))
  pontos = pontos.slice(0, LIMITE_GRAFICO)
  const exp = grafico ? meta.explicacoes[grafico] : null
  const priorizam = grafico ? categoriasPriorizam(grafico) : []
  const categorias = [...new Set(linhas.map((l) => l.categoria).filter(Boolean) as string[])].sort()

  function alternarIndicador(k: string, marcado: boolean) {
    const p = new Set(preferidos)
    if (marcado) p.add(k); else p.delete(k)
    setPreferidos(p); salvar(p, null)
  }
  function definirDesmarcados(d: Set<string>) { setDesmarcados(d); salvar(null, d) }

  const ignoradosPorCategoria: Record<string, string[]> = {}
  for (const [k, m] of Object.entries(bloqueados)) if (!m[0].startsWith('só para')) for (const cat of m) (ignoradosPorCategoria[cat] ??= []).push(ind[k].rotulo)

  let grupoAtual = ''
  return (
    <Stack gap="md">
      <Group justify="space-between" gap="xs">
        <Text size="sm" c="dimmed">
          {dados?.ultima ? `Dados de ${dataHora(dados.ultima)}` : textoSemDados}
          {dados?.ultima_ia && ` · IA de ${dataHora(dados.ultima_ia)}${dados.usar_ia ? '' : ' (desligada)'}`}
        </Text>
        {topo}
      </Group>
      <Text size="xs" c="dimmed">{meta.explicacao}</Text>
      <div style={{ display: 'grid', gridTemplateColumns: '250px minmax(0, 1fr)', gap: 16, alignItems: 'start' }}>
        <Stack gap="md">
          <Secao titulo="Indicadores">
            {Object.keys(ignoradosPorCategoria).length > 0 && (
              <Text size="xs" c="var(--cor-alerta)" mb="xs">🚫 Bloqueados por não fazerem sentido para: {Object.entries(ignoradosPorCategoria).sort().map(([cat, r]) => `${cat}: ${r.join(', ')}`).join(' · ')}</Text>
            )}
            <ScrollArea h={300} offsetScrollbars>
              <Stack gap={4}>
                {meta.indicadores.map((i) => {
                  const cab = i.grupo !== grupoAtual ? (grupoAtual = i.grupo) : null
                  const bloq = bloqueados[i.chave]
                  return (
                    <div key={i.chave}>
                      {cab && <Text size="xs" fw={700} c="ouro" mt={6} tt="uppercase">{cab}</Text>}
                      <Tooltip label={bloq ? `Bloqueado: ${bloq.join(', ')}` : meta.explicacoes[i.chave]?.definicao} multiline w={260} openDelay={400} disabled={!bloq && !meta.explicacoes[i.chave]}>
                        <Checkbox size="xs" ml={6} disabled={!!bloq} checked={!bloq && preferidos.has(i.chave)} onChange={(e) => alternarIndicador(i.chave, e.currentTarget.checked)}
                          label={`${categoriasPriorizam(i.chave).length ? '★ ' : ''}${i.rotulo}${bloq ? ' 🚫' : ''}`} />
                      </Tooltip>
                    </div>
                  )
                })}
              </Stack>
            </ScrollArea>
          </Secao>
          <Secao titulo={<Group gap={6}>Ativos <Badge size="sm" variant="light">{selecionadas.length}/{linhas.length}</Badge></Group>}>
            {linhas.length === 0 ? <Text size="sm" c="dimmed">{textoVazio}</Text> : (
              <>
                <Group gap={4} mb="xs" wrap="nowrap">
                  <Button size="compact-xs" variant="default" onClick={() => definirDesmarcados(new Set([...desmarcados].filter((t) => !linhas.some((l) => l.ticker === t))))}>Todos</Button>
                  <Button size="compact-xs" variant="default" onClick={() => definirDesmarcados(new Set([...desmarcados, ...linhas.map((l) => l.ticker)]))}>Nenhum</Button>
                  {categorias.length > 0 && (
                    <Select size="xs" placeholder="Só a categoria..." data={categorias} value={null} style={{ flex: 1 }} comboboxProps={{ withinPortal: true }}
                      onChange={(cat) => cat && definirDesmarcados(new Set([...[...desmarcados].filter((t) => !linhas.some((l) => l.ticker === t)), ...linhas.filter((l) => l.categoria !== cat).map((l) => l.ticker)]))} />
                  )}
                </Group>
                <ScrollArea h={Math.min(300, linhas.length * 26 + 8)} offsetScrollbars>
                  <Stack gap={4}>
                    {[...linhas].sort((a, b) => a.ticker.localeCompare(b.ticker)).map((l) => (
                      <Checkbox key={l.ticker} size="xs" checked={!desmarcados.has(l.ticker)}
                        onChange={(e) => { const d = new Set(desmarcados); if (e.currentTarget.checked) d.delete(l.ticker); else d.add(l.ticker); definirDesmarcados(d) }}
                        label={<Text size="xs" span><b>{l.ticker}</b>{l.categoria ? <Text span c="dimmed" size="xs"> · {l.categoria}</Text> : null}</Text>} />
                    ))}
                  </Stack>
                </ScrollArea>
              </>
            )}
          </Secao>
        </Stack>
        <Stack gap="md" style={{ minWidth: 0 }}>
          <Secao>
            <Tabela<LinhaInd> linhas={selecionadas} colunas={colunas} maxLinhasAuto={14} carregando={carregando} selecao="uma" idDaLinha={(l) => l.ticker}
              aoSelecionar={(ls) => setSelecionada(ls[0] ?? null)} vazio={linhas.length ? 'Nenhum ativo marcado.' : textoVazio}
              aoDuploClique={(l, campo) => {
                const i = ind[campo]
                if (!i?.editavel || !aoEditar) return
                const v = l[campo]
                let texto = typeof v !== 'number' ? '' : i.formato === 'bilhoes' ? numero(v / 1e9, 2) : i.pct ? numero(v * 100, 2) : numero(v, 2)
                if (campo === 'nav' && texto && l.nav_data) texto += ' ' + String(l.nav_data).split('-').reverse().join('/')
                setEdicao({ ticker: l.ticker, chave: campo, texto })
              }} />
          </Secao>
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.4fr) minmax(280px, 1fr)', gap: 16, alignItems: 'start' }}>
            <Secao titulo="Gráfico" acoes={<Select size="xs" w={240} data={visiveis.map((k) => ({ value: k, label: ind[k].rotulo }))} value={grafico} onChange={setGrafico} allowDeselect={false} />}>
              {exp && g && (
                <Stack gap={2} mb="sm">
                  <Text size="sm"><b>{g.rotulo}:</b> {exp.definicao}</Text>
                  <Text size="xs" c="dimmed">{meta.sentidos[exp.sentido]}{exp.nota ? `. ${exp.nota}` : '.'}</Text>
                  {priorizam.length > 0 && <Text size="xs" c="var(--cor-alerta)">★ Priorize em: {priorizam.join(', ')}.</Text>}
                </Stack>
              )}
              {!g || !pontos.length ? <Text c="dimmed" size="sm" ta="center" py="xl">Sem dados para o gráfico.</Text> : (
                <>
                  {totalPontos > pontos.length && <Text size="xs" c="dimmed">{pontos.length} {sentido === 'maior' || sentido === 'menor' ? 'melhores' : 'maiores'} de {totalPontos}</Text>}
                  <Grafico altura={Math.max(220, pontos.length * 24 + 40)} opcao={{
                    grid: { top: 8, right: 90, left: 8 },
                    tooltip: { trigger: 'item', formatter: (p: any) => `${p.name}<br/><b>${formatarIndicador(pontos[p.dataIndex]?.v, g.formato)}</b>` },
                    xAxis: { type: 'value', axisLabel: { formatter: (v: number) => (g.pct ? `${numero(v, 0)}%` : numero(v, 1)) } },
                    yAxis: { type: 'category', data: pontos.map((p) => (prioritario(g.chave, p.cat) ? '★ ' : '') + p.t), inverse: true, splitLine: { show: false } },
                    series: [{
                      type: 'bar', data: pontos.map((p) => (g.pct ? p.v * 100 : p.v)), barMaxWidth: 16,
                      itemStyle: { color: c.ouro, borderRadius: [0, 4, 4, 0] },
                      label: { show: true, position: 'right', color: 'inherit', textBorderWidth: 0, fontSize: 11, formatter: (p: any) => formatarIndicador(pontos[p.dataIndex]?.v, g.formato) },
                    }],
                  }} />
                </>
              )}
            </Secao>
            <Secao titulo="Detalhe do ativo selecionado" acoes={acaoDetalhe?.(selecionada)}>
              {selecionada ? <Code block style={{ whiteSpace: 'pre-wrap', fontSize: 12, background: 'transparent', padding: 0 }}>{selecionada.detalhe}</Code>
                : <Text size="sm" c="dimmed">Selecione um ativo na tabela.</Text>}
            </Secao>
          </div>
        </Stack>
      </div>
      {edicao && (
        <Modal opened onClose={() => setEdicao(null)} centered size="sm" title={<Text fw={700}>{edicao.ticker} — {ind[edicao.chave].rotulo}</Text>}>
          <Stack>
            <Text size="sm" c="dimmed">{edicao.chave === 'lucro_proj' ? 'Em R$ bilhões (ex: 12,5).'
              : edicao.chave === 'nav' ? 'NAV por cota e a data dele, do site da gestora (ex: 164,62 28/12/2026). Sem data, vale a do último preço. O prêmio/desconto usa o fechamento desse mesmo dia.'
              : 'Em % (ex: 45).'} Deixe vazio para voltar ao automático.</Text>
            <TextInput data-autofocus value={edicao.texto} onChange={(e) => setEdicao({ ...edicao, texto: e.currentTarget.value })}
              rightSection={edicao.chave === 'nav' ? undefined : <Text size="xs" c="dimmed">{edicao.chave === 'lucro_proj' ? 'bi' : '%'}</Text>}
              onKeyDown={async (e) => { if (e.key === 'Enter' && aoEditar && (await aoEditar(edicao.ticker, edicao.chave, edicao.texto))) setEdicao(null) }} />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setEdicao(null)}>Cancelar</Button>
              <Button onClick={async () => { if (aoEditar && (await aoEditar(edicao.ticker, edicao.chave, edicao.texto))) setEdicao(null) }}>Salvar</Button>
            </Group>
          </Stack>
        </Modal>
      )}
    </Stack>
  )
}

/** Edição do lucro projetado / payout das ações (mesma regra nas duas páginas). */
export async function editarValorAcao(ticker: string, chave: string, texto: string) {
  try {
    await api.put('/comparacao/valor-manual', { ticker, chave, texto })
    return true
  } catch (e) {
    avisarErro(e)
    return false
  }
}
