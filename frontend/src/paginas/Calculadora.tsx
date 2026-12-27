// Calculadora de crescimento patrimonial: recalcula sozinha a cada alteração dos parâmetros.
import { useState } from 'react'
import { Group, NumberInput, SegmentedControl, Switch, Text, SimpleGrid, Stack } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useQuery, keepPreviousData } from '@tanstack/react-query'
import { api } from '../api'
import { Pagina, Secao, Nota, CartaoValor, Grade, Carregando } from '../componentes/Layout'
import { Tabela, col } from '../componentes/Tabela'
import { Grafico } from '../componentes/Grafico'
import { useCores } from '../componentes/cores'
import { moeda, numero } from '../formatacao'

type Ponto = { mes: number; saldo: number; total_investido: number; rendimento_mes: number; rendimento_acumulado: number }
type Resultado = {
  serie: Ponto[]; anual: Ponto[]; total_investido: number; rendimento_acumulado: number; patrimonio_final: number; total_geral: number
  taxa_mensal: number; taxa_anual: number
}

export default function Calculadora() {
  const c = useCores()
  const [p, setP] = useState({ valor_inicial: 10000 as number | string, aporte_mensal: 500 as number | string, taxa: 1 as number | string, modo_taxa: 'mensal', anos: 10 as number | string, meses: 0 as number | string, reinvestir: true })
  const [pd] = useDebouncedValue(p, 300)
  const corpo = {
    valor_inicial: Number(pd.valor_inicial) || 0, aporte_mensal: Number(pd.aporte_mensal) || 0, taxa: Number(pd.taxa) || 0,
    modo_taxa: pd.modo_taxa, anos: Number(pd.anos) || 0, meses: Number(pd.meses) || 0, reinvestir: pd.reinvestir,
  }
  const q = useQuery({ queryKey: ['calculadora', corpo], queryFn: () => api.post<Resultado>('/calculadora', corpo), placeholderData: keepPreviousData, retry: false })
  const r = q.data
  const set = (k: string) => (v: unknown) => setP((x) => ({ ...x, [k]: v }))

  const linha = (nome: string, valores: number[], cor: string, largura = 2, tracejada = false) => ({
    name: nome, type: 'line' as const, data: valores, showSymbol: false,
    lineStyle: { width: largura, color: cor, type: tracejada ? 'dashed' as const : 'solid' as const }, itemStyle: { color: cor },
    endLabel: { show: true, formatter: '{a}', color: cor, fontSize: 11 },
  })

  return (
    <Pagina titulo="Calculadora de Crescimento Patrimonial"
      subtitulo="Simule quanto o patrimônio cresce com um valor inicial, aportes mensais e uma taxa de rendimento. Os resultados atualizam enquanto você digita.">
      <Secao titulo="Parâmetros">
        <Group align="flex-end" gap="md">
          <NumberInput label="Valor inicial" value={p.valor_inicial} onChange={set('valor_inicial')} prefix="R$ " thousandSeparator="." decimalSeparator="," decimalScale={2} min={0} w={160} hideControls />
          <NumberInput label="Aporte mensal" value={p.aporte_mensal} onChange={set('aporte_mensal')} prefix="R$ " thousandSeparator="." decimalSeparator="," decimalScale={2} min={0} w={150} hideControls />
          <Stack gap={4}>
            <SegmentedControl size="xs" value={p.modo_taxa} data={[{ value: 'mensal', label: 'Taxa mensal' }, { value: 'anual', label: 'Yield anual' }]}
              onChange={(v) => setP((x) => ({ ...x, modo_taxa: v, taxa: v === 'anual' ? 12 : 1 }))} />
            <NumberInput value={p.taxa} onChange={set('taxa')} suffix="%" decimalSeparator="," decimalScale={4} w={150} hideControls />
          </Stack>
          <NumberInput label="Anos" value={p.anos} onChange={set('anos')} allowDecimal={false} min={0} max={100} w={80} />
          <NumberInput label="Meses" value={p.meses} onChange={set('meses')} allowDecimal={false} min={0} max={11} w={80} />
          <Switch label="Reinvestir rendimentos" checked={p.reinvestir} onChange={(e) => set('reinvestir')(e.currentTarget.checked)} mb={8} />
        </Group>
        {r && (
          <Text size="xs" c="dimmed" mt="sm">
            {p.modo_taxa === 'anual' ? `≈ ${numero(r.taxa_mensal, 4)}% ao mês (juros compostos)` : `≈ ${numero(r.taxa_anual, 2)}% ao ano (juros compostos)`}
          </Text>
        )}
      </Secao>
      <Nota>“Yield anual” converte para a taxa mensal equivalente por juros compostos (10% a.a. ≈ 0,797% a.m., não 0,833% — dividir por 12 subestima o efeito composto). Sem reinvestir, o rendimento é somado à parte, como se você guardasse o dinheiro recebido em outro lugar.</Nota>
      {q.error && <Nota cor="red" titulo="Parâmetros inválidos">{(q.error as Error).message}</Nota>}
      {!r ? (!q.error && <Carregando />) : (
        <>
          <Grade min={200}>
            <CartaoValor rotulo="Total investido (aportes)" valor={moeda(r.total_investido)} />
            <CartaoValor rotulo="Total em rendimentos" valor={moeda(r.rendimento_acumulado)} cor="var(--cor-positivo)" />
            <CartaoValor rotulo={p.reinvestir ? 'Patrimônio final' : 'Saldo principal final'} valor={moeda(r.patrimonio_final)} destaque />
            {!pd.reinvestir && <CartaoValor rotulo="Total geral" valor={moeda(r.total_geral)} detalhe="saldo + rendimentos recebidos" />}
          </Grade>
          <SimpleGrid cols={{ base: 1, xl: 2 }}>
            <Secao titulo="Evolução patrimonial">
              <Grafico altura={380} opcao={{
                legend: {}, grid: { right: 130 },
                tooltip: { trigger: 'axis', valueFormatter: (v) => moeda(v as number) },
                xAxis: { type: 'category', data: r.serie.map((s) => s.mes), boundaryGap: false, name: 'meses', nameLocation: 'middle', nameGap: 26, splitLine: { show: false } },
                yAxis: { type: 'value', axisLabel: { formatter: (v: number) => (v >= 1e6 ? `${numero(v / 1e6, 1)} mi` : `${numero(v / 1000, 0)} mil`) } },
                series: [
                  linha('Total investido', r.serie.map((s) => s.total_investido), c.series[1], 1.6),
                  linha(pd.reinvestir ? 'Patrimônio' : 'Saldo principal', r.serie.map((s) => s.saldo), c.series[0], 2.6),
                  ...(!pd.reinvestir ? [linha('Saldo + rendimentos', r.serie.map((s) => s.saldo + s.rendimento_acumulado), c.series[2], 1.8, true)] : []),
                ],
              }} />
            </Secao>
            <Secao titulo="Ano a ano">
              <Tabela<Ponto> linhas={r.anual} maxLinhasAuto={11}
                colunas={[
                  col.centro('mes', 'Ano', { valueFormatter: (x: any) => (x.value === 0 ? 'Início' : `Ano ${x.value / 12}`) }),
                  col.moeda('total_investido', 'Total investido'),
                  col.moeda('rendimento_mes', 'Rend. no mês'),
                  col.moeda('rendimento_acumulado', 'Rend. acumulado'),
                  col.moeda('saldo', 'Patrimônio (saldo)', { cellStyle: { textAlign: 'right', fontWeight: 600 } }),
                ]} />
            </Secao>
          </SimpleGrid>
        </>
      )}
    </Pagina>
  )
}
