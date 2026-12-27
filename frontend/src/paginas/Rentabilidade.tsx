// Rentabilidade: patrimônio x aplicado e rentabilidade acumulada x CDI, IBOV e IPCA, mês a mês.
import { useEffect, useRef, useState } from 'react'
import { Button, Select, SimpleGrid, Text, Badge, List } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconRefresh, IconFileExport } from '@tabler/icons-react'
import { api, useTarefa, avisarErro, avisarFimTarefa, type Tarefa } from '../api'
import { Pagina, Secao, CartaoValor, Grade, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col } from '../componentes/Tabela'
import { Grafico } from '../componentes/Grafico'
import { useCores } from '../componentes/cores'
import { baixarCsv } from '../componentes/exportar'
import { moeda, numero, data } from '../formatacao'

type Ponto = { data: string; valor: number; aplicado: number; saldo: number; acum_carteira: number; acum_cdi: number; acum_ibov: number; acum_ipca: number }
type Mes = { mes: string; patrimonio: number; aportes: number; proventos: number; carteira: number; cdi: number; ibov: number; ipca: number }
type Dados = {
  vazio: boolean; serie: Ponto[]; meses: Mes[]; periodos: string[]; desatualizado: boolean; baixando: Tarefa | null
  resumo: { inicio: string; fim: string; patrimonio: number; aplicado: number; saldo: number; proventos: number; carteira: number; cdi: number; ibov: number; ipca: number }
  sem_preco: string[]; negativos: Record<string, string>
}

const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
const sinalPct = (v: number, casas = 2) => `${v >= 0 ? '+' : ''}${numero(v * 100, casas)}%`

export default function Rentabilidade() {
  const [periodo, setPeriodo] = useState('Ano atual')
  const q = useQuery({ queryKey: ['rentabilidade', periodo], queryFn: () => api.get<Dados>(`/rentabilidade?periodo=${encodeURIComponent(periodo)}`) })
  const c = useCores()
  const tentou = useRef(false)
  const manual = useRef(false)
  const baixa = useTarefa((t: Tarefa) => { if (manual.current || t.estado === 'erro') avisarFimTarefa(t); q.refetch() })

  // 1x por abertura: se os dados de mercado estão velhos, baixa sozinho
  useEffect(() => {
    if (q.data?.desatualizado && !tentou.current && !baixa.rodando) {
      tentou.current = true
      api.post<Tarefa>('/rentabilidade/atualizar-dados').then(baixa.acompanhar).catch(() => undefined)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data?.desatualizado])

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data

  async function baixar() {
    manual.current = true
    try { baixa.acompanhar(await api.post<Tarefa>('/rentabilidade/atualizar-dados')) } catch (e) { avisarErro(e) }
  }

  function exportar() {
    if (!d || d.vazio) return
    baixarCsv('rentabilidade_mensal', ['Mês', 'Patrimônio', 'Aportes líquidos', 'Proventos', 'Carteira %', 'CDI %', 'IBOV %', 'IPCA %'],
      d.meses.map((m) => [m.mes, round(m.patrimonio), round(m.aportes), round(m.proventos), round(m.carteira * 100), round(m.cdi * 100), round(m.ibov * 100), round(m.ipca * 100)]))
  }

  const acoes = <>
    {baixa.rodando && <Badge variant="light" size="lg">{baixa.tarefa?.progresso || 'Baixando...'}</Badge>}
    <Select data={d?.periodos ?? [periodo]} value={periodo} onChange={(v) => v && setPeriodo(v)} w={190} allowDeselect={false} />
    <Button variant="default" leftSection={<IconFileExport size={16} />} onClick={exportar} disabled={!d || d.vazio}>Exportar meses</Button>
    <Button leftSection={<IconRefresh size={16} />} onClick={baixar} loading={baixa.rodando}>Atualizar dados de mercado</Button>
  </>

  if (!d) return <Pagina titulo="Rentabilidade" acoes={acoes}><Carregando /></Pagina>
  if (d.vazio) return (
    <Pagina titulo="Rentabilidade" acoes={acoes}>
      <Nota>Sem dados ainda. Cadastre lotes em Meus Ativos e clique em “Atualizar dados de mercado”.</Nota>
    </Pagina>
  )

  const r = d.resumo
  const ganho = r.patrimonio - r.aplicado
  const pctCdi = r.cdi > 0 ? (r.carteira / r.cdi) * 100 : null
  const datas = d.serie.map((s) => s.data)
  const temSaldo = d.serie.some((s) => s.saldo)

  const linha = (nome: string, valores: number[], cor: string, largura = 2) => ({
    name: nome, type: 'line' as const, data: valores, showSymbol: false, smooth: false,
    lineStyle: { width: largura, color: cor }, itemStyle: { color: cor },
    endLabel: { show: true, formatter: '{a}', color: cor, fontSize: 11 },
  })

  return (
    <Pagina titulo="Rentabilidade" subtitulo={`Período: ${data(r.inicio)} a ${data(r.fim)}`} acoes={acoes}>
      <Grade min={170}>
        <CartaoValor rotulo="Patrimônio em ativos" valor={moeda(r.patrimonio)} detalhe={`+ saldo corretora ${moeda(r.saldo)}`} destaque />
        <CartaoValor rotulo="Valor aplicado (líquido)" valor={moeda(r.aplicado)} detalhe={`${ganho >= 0 ? 'ganho' : 'perda'} de ${moeda(Math.abs(ganho))}`} />
        <CartaoValor rotulo="Carteira" valor={sinalPct(r.carteira)} cor={r.carteira >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'}
          detalhe={pctCdi !== null ? `${numero(pctCdi, 0)}% do CDI` : undefined} />
        <CartaoValor rotulo="CDI" valor={sinalPct(r.cdi)} />
        <CartaoValor rotulo="IBOV" valor={sinalPct(r.ibov)} />
        <CartaoValor rotulo="IPCA" valor={sinalPct(r.ipca)} detalhe="inflação do período" />
        <CartaoValor rotulo="Proventos no período" valor={moeda(r.proventos)} cor="var(--cor-positivo)" detalhe="somados à rentabilidade" />
      </Grade>

      <SimpleGrid cols={{ base: 1, xl: 2 }}>
        <Secao titulo="Patrimônio em ativos × valor aplicado">
          <Grafico altura={330} opcao={{
            legend: {},
            grid: { right: 110 },
            tooltip: { trigger: 'axis', valueFormatter: (v) => moeda(v as number) },
            xAxis: { type: 'category', data: datas, boundaryGap: false, axisLabel: { formatter: (v: string) => `${v.slice(5, 7)}/${v.slice(2, 4)}` }, splitLine: { show: false } },
            yAxis: { type: 'value', scale: true, axisLabel: { formatter: (v: number) => `${numero(v / 1000, 0)} mil` } },
            series: [
              linha('Patrimônio', d.serie.map((s) => s.valor), c.series[0], 2.4),
              linha('Aplicado', d.serie.map((s) => s.aplicado), c.series[1]),
              ...(temSaldo ? [linha('Saldo corretora', d.serie.map((s) => s.saldo), c.series[2])] : []),
            ],
          }} />
        </Secao>
        <Secao titulo="Rentabilidade acumulada no período">
          <Grafico altura={330} opcao={{
            legend: {},
            grid: { right: 70 },
            tooltip: { trigger: 'axis', valueFormatter: (v) => `${numero(v as number, 2)}%` },
            xAxis: { type: 'category', data: datas, boundaryGap: false, axisLabel: { formatter: (v: string) => `${v.slice(5, 7)}/${v.slice(2, 4)}` }, splitLine: { show: false } },
            yAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${v}%` } },
            series: [
              { ...linha('Carteira', d.serie.map((s) => +(s.acum_carteira * 100).toFixed(2)), c.series[0], 2.6), markLine: { silent: true, symbol: 'none', data: [{ yAxis: 0 }], lineStyle: { color: c.borda } , label: { show: false } } },
              linha('CDI', d.serie.map((s) => +(s.acum_cdi * 100).toFixed(2)), c.series[1]),
              linha('IBOV', d.serie.map((s) => +(s.acum_ibov * 100).toFixed(2)), c.series[2]),
              linha('IPCA', d.serie.map((s) => +(s.acum_ipca * 100).toFixed(2)), c.series[3]),
            ],
          }} />
        </Secao>
      </SimpleGrid>

      <Secao titulo="Mês a mês" descricao="Verde = mês acima do CDI.">
        <Tabela<any> maxLinhasAuto={12}
          linhas={[...d.meses].reverse().map((m) => {
            const [ano, mes] = m.mes.split('-')
            return { ...m, mesTxt: `${MESES[+mes - 1]}/${ano.slice(2)}`, pct_cdi: m.cdi > 0 ? (m.carteira / m.cdi) * 100 : null, acima: m.carteira >= m.cdi }
          })}
          colunas={[
            col.centro('mesTxt', 'Mês', { sortable: false }),
            col.moeda('patrimonio', 'Patrimônio (fim)'),
            col.moeda('aportes', 'Aportes líquidos'),
            col.moeda('proventos', 'Proventos'),
            { field: 'carteira', headerName: 'Carteira', valueFormatter: (p: any) => `${p.value >= 0 ? '▲' : '▼'} ${sinalPct(p.value)}`, cellStyle: (p: any) => ({ textAlign: 'right', color: p.data.acima ? c.positivo : c.negativo }), headerClass: 'ag-right-aligned-header' },
            { field: 'cdi', headerName: 'CDI', valueFormatter: (p: any) => sinalPct(p.value), cellStyle: { textAlign: 'right' }, headerClass: 'ag-right-aligned-header' },
            col.pct('pct_cdi', '% do CDI', 0),
            { field: 'ibov', headerName: 'IBOV', valueFormatter: (p: any) => sinalPct(p.value), cellStyle: { textAlign: 'right' }, headerClass: 'ag-right-aligned-header' },
            { field: 'ipca', headerName: 'IPCA', valueFormatter: (p: any) => sinalPct(p.value), cellStyle: { textAlign: 'right' }, headerClass: 'ag-right-aligned-header' },
          ]} />
      </Secao>

      <Nota titulo="Como é calculado">
        Histórico reconstruído pelos lotes de Meus Ativos e preços de fechamento do Yahoo; rentabilidade por cotas (aportes e vendas não contam como ganho). Proventos entram como rendimento. Prêmios de opções não entram aqui (veja o Controle Wheel).
        {(d.sem_preco.length > 0 || Object.keys(d.negativos).length > 0) && (
          <List size="sm" mt="xs">
            {d.sem_preco.length > 0 && <List.Item>Sem cotação de mercado (avaliados pelo custo do lote): {d.sem_preco.join(', ')}.</List.Item>}
            {Object.entries(d.negativos).map(([t, dia]) => (
              <List.Item key={t}><Text span c="var(--cor-alerta)">{t}: há uma venda em {data(dia)} maior que a quantidade comprada até ali — confira as datas dos lotes em Meus Ativos.</Text></List.Item>
            ))}
          </List>
        )}
      </Nota>
    </Pagina>
  )
}

const round = (v: number) => Math.round(v * 100) / 100
