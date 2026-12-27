// Gráficos (ECharts) com as cores do tema ativo, tooltip e eixos discretos.
import ReactEChartsCore from 'echarts-for-react/lib/core'
import * as echarts from 'echarts/core'
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsOption } from 'echarts'
import { useCores } from './cores'
import { numero } from '../formatacao'

// Só o que o app usa (barras e linhas): a biblioteca inteira tem mais de 1 MB.
echarts.use([BarChart, LineChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

type Props = { opcao: EChartsOption; altura?: number; aoClicar?: (nome: string) => void }

export function Grafico({ opcao, altura = 320, aoClicar }: Props) {
  const c = useCores()
  const base: EChartsOption = {
    backgroundColor: 'transparent',
    color: c.series,
    textStyle: { color: c.texto, fontFamily: 'Segoe UI, system-ui, sans-serif' },
    tooltip: {
      backgroundColor: c.superficie2, borderColor: c.borda, textStyle: { color: c.texto },
      confine: true,
    },
    legend: { textStyle: { color: c.textoFraco }, top: 0, icon: 'roundRect' },
    grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
  }
  const opcaoFinal = mesclar(base, opcao, c)
  return (
    <ReactEChartsCore
      echarts={echarts}
      option={opcaoFinal}
      notMerge
      style={{ height: altura, width: '100%' }}
      opts={{ renderer: 'canvas' }}
      onEvents={aoClicar ? { click: (p: { name: string }) => aoClicar(p.name) } : undefined}
    />
  )
}

function eixo(e: any, c: ReturnType<typeof useCores>) {
  if (!e) return e
  const um = (x: any) => ({
    axisLine: { lineStyle: { color: c.borda } },
    axisTick: { show: false },
    axisLabel: { color: c.textoFraco, ...(x.axisLabel ?? {}) },
    splitLine: { lineStyle: { color: c.grade, type: 'dashed' } , ...(x.splitLine ?? {}) },
    ...x,
  })
  return Array.isArray(e) ? e.map(um) : um(e)
}

function mesclar(base: EChartsOption, o: EChartsOption, c: ReturnType<typeof useCores>): EChartsOption {
  return {
    ...base,
    ...o,
    tooltip: { ...(base.tooltip as object), ...((o.tooltip as object) ?? {}) },
    legend: o.legend === undefined ? { show: false } : { ...(base.legend as object), ...(o.legend as object) },
    grid: { ...(base.grid as object), ...((o.grid as object) ?? {}) },
    xAxis: eixo(o.xAxis, c),
    yAxis: eixo(o.yAxis, c),
  }
}

/** Barras horizontais ordenadas (participação, ranking). */
export function barrasHorizontais(nomes: string[], valores: number[], sufixo = '%', cor?: string): EChartsOption {
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v) => `${numero(v as number, 2)}${sufixo}` },
    grid: { top: 8 },
    xAxis: { type: 'value', axisLabel: { formatter: (v: number) => `${numero(v, 0)}${sufixo}` } },
    yAxis: { type: 'category', data: nomes, inverse: true, splitLine: { show: false } },
    series: [{
      type: 'bar', data: valores, barMaxWidth: 18, itemStyle: { borderRadius: [0, 4, 4, 0], ...(cor ? { color: cor } : {}) },
      label: { show: valores.length <= 30, position: 'right', formatter: (p: any) => `${numero(p.value, 1)}${sufixo}`, fontSize: 11, color: 'inherit', textBorderWidth: 0 },
    }],
  }
}
