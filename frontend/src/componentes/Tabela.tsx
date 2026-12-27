// Tabela profissional (AG Grid): ordenação, redimensionar colunas, filtro rápido, linhas fixas de total.
import { useMemo, useRef } from 'react'
import { AgGridReact } from 'ag-grid-react'
import {
  CellStyleModule, CheckboxEditorModule, ClientSideRowModelModule, ColumnAutoSizeModule, DateEditorModule, LocaleModule,
  ModuleRegistry, NumberEditorModule, PinnedRowModule, QuickFilterModule, RowSelectionModule, RowStyleModule,
  TextEditorModule, TooltipModule, themeQuartz, type ColDef, type GetRowIdParams, type RowClassParams,
  type RowStyle, type CellDoubleClickedEvent, type CellValueChangedEvent, type GridApi, type SelectionChangedEvent,
  type RowClickedEvent, type CellClickedEvent,
} from 'ag-grid-community'
import { AG_GRID_LOCALE_BR } from './localeGrade'
import { useCores } from './cores'
import { moeda, numero, pct, data } from '../formatacao'

// Só os recursos usados pelas telas (o pacote completo traz filtros, paginação, exportação etc. que o app não usa).
ModuleRegistry.registerModules([
  ClientSideRowModelModule, CellStyleModule, RowStyleModule, ColumnAutoSizeModule, LocaleModule, PinnedRowModule,
  QuickFilterModule, RowSelectionModule, TooltipModule, TextEditorModule, NumberEditorModule, DateEditorModule,
  CheckboxEditorModule,
])

export type Linha = Record<string, any>

type Props<T extends Linha> = {
  linhas: T[] | undefined
  colunas: ColDef<T>[]
  altura?: number | 'auto'
  maxLinhasAuto?: number
  totais?: T[]
  filtro?: string
  idDaLinha?: (l: T) => string
  aoDuploClique?: (linha: T, coluna: string) => void
  aoClicar?: (linha: T) => void
  aoClicarCelula?: (linha: T, coluna: string) => void
  aoEditar?: (linha: T, coluna: string, valor: unknown, antigo: unknown) => void
  selecao?: 'uma' | 'varias'
  aoSelecionar?: (linhas: T[]) => void
  carregando?: boolean
  vazio?: string
  apiRef?: React.RefObject<GridApi<T> | null>
  ajustarColunas?: boolean
}

const ALTURA_LINHA = 34
const ALTURA_CABECALHO = 38

export function Tabela<T extends Linha>({
  linhas, colunas, altura = 'auto', maxLinhasAuto = 16, totais, filtro, idDaLinha, aoDuploClique, aoClicar, aoEditar,
  selecao, aoSelecionar, aoClicarCelula, carregando, vazio = 'Nada para mostrar.', apiRef, ajustarColunas = true,
}: Props<T>) {
  const c = useCores()
  const interna = useRef<GridApi<T> | null>(null)

  const tema = useMemo(() => themeQuartz.withParams({
    backgroundColor: c.superficie,
    foregroundColor: c.texto,
    headerBackgroundColor: c.superficie2,
    headerTextColor: c.ouro,
    headerFontWeight: 600,
    oddRowBackgroundColor: c.fundo === '#0B0B0D' ? '#161618' : '#F9F5EC',
    rowHoverColor: c.fundo === '#0B0B0D' ? '#221F19' : '#EFE7D6',
    selectedRowBackgroundColor: c.fundo === '#0B0B0D' ? '#2E2817' : '#EADFC2',
    accentColor: c.ouro,
    borderColor: c.borda,
    wrapperBorderRadius: 10,
    fontFamily: 'inherit',
    fontSize: 13,
    rowHeight: ALTURA_LINHA,
    headerHeight: ALTURA_CABECALHO,
    spacing: 6,
    columnBorder: false,
    chromeBackgroundColor: c.superficie2,
  }), [c])

  const quantidade = (linhas?.length ?? 0) + (totais?.length ?? 0)
  const alturaPx = altura === 'auto'
    ? ALTURA_CABECALHO + Math.max(3, Math.min(quantidade, maxLinhasAuto)) * ALTURA_LINHA + 4
    : altura

  const estiloLinha = (p: RowClassParams<T>): RowStyle | undefined => {
    const d = p.data as Linha | undefined
    if (!d) return undefined
    const estilo: RowStyle = {}
    if (d.cor) estilo.color = (c as Record<string, any>)[d.cor] ?? undefined
    if (d.negrito || p.node.rowPinned) estilo.fontWeight = 700
    return estilo
  }

  const padrao = useMemo<ColDef<T>>(() => ({ sortable: true, resizable: true, minWidth: 70, suppressMovable: true }), [])

  return (
    <div style={{ height: alturaPx, width: '100%' }}>
      <AgGridReact<T>
        theme={tema}
        localeText={AG_GRID_LOCALE_BR}
        rowData={linhas ?? null}
        columnDefs={colunas}
        defaultColDef={padrao}
        pinnedBottomRowData={totais}
        quickFilterText={filtro}
        getRowId={idDaLinha ? (p: GetRowIdParams<T>) => idDaLinha(p.data) : undefined}
        getRowStyle={estiloLinha}
        loading={carregando}
        overlayNoRowsTemplate={`<span style="opacity:.7">${vazio}</span>`}
        rowSelection={selecao ? { mode: selecao === 'uma' ? 'singleRow' : 'multiRow', checkboxes: selecao === 'varias', enableClickSelection: true } : undefined}
        onSelectionChanged={(e: SelectionChangedEvent<T>) => aoSelecionar?.(e.api.getSelectedRows())}
        onCellDoubleClicked={(e: CellDoubleClickedEvent<T>) => e.data && !e.node.rowPinned && aoDuploClique?.(e.data, e.colDef.field as string)}
        onRowClicked={(e: RowClickedEvent<T>) => e.data && !e.node.rowPinned && aoClicar?.(e.data)}
        onCellClicked={(e: CellClickedEvent<T>) => e.data && !e.node.rowPinned && aoClicarCelula?.(e.data, e.colDef.field as string)}
        onCellValueChanged={(e: CellValueChangedEvent<T>) => e.data && aoEditar?.(e.data, e.colDef.field as string, e.newValue, e.oldValue)}
        onGridReady={(e) => {
          interna.current = e.api
          if (apiRef) apiRef.current = e.api
        }}
        onFirstDataRendered={(e) => ajustarColunas && e.api.autoSizeAllColumns()}
        onRowDataUpdated={(e) => ajustarColunas && e.api.autoSizeAllColumns()}
        animateRows={false}
        suppressCellFocus={!aoEditar}
        enableCellTextSelection
        tooltipShowDelay={400}
      />
    </div>
  )
}

// ---------- Colunas prontas ----------

type Extra<T> = Partial<ColDef<T>>
const direita = { cellStyle: { textAlign: 'right' as const, fontVariantNumeric: 'tabular-nums' }, headerClass: 'ag-right-aligned-header' }
const centro = { cellStyle: { textAlign: 'center' as const } }

export const col = {
  texto: <T,>(field: string, titulo: string, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, ...extra }),
  centro: <T,>(field: string, titulo: string, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, ...centro, ...extra }),
  moeda: <T,>(field: string, titulo: string, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, valueFormatter: (p) => moeda(p.value), ...direita, ...extra }),
  numero: <T,>(field: string, titulo: string, casas = 2, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, valueFormatter: (p) => numero(p.value, casas), ...direita, ...extra }),
  inteiro: <T,>(field: string, titulo: string, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, valueFormatter: (p) => numero(p.value, 0), ...direita, ...extra }),
  pct: <T,>(field: string, titulo: string, casas = 2, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, valueFormatter: (p) => pct(p.value, casas), ...direita, ...extra }),
  data: <T,>(field: string, titulo: string, extra: Extra<T> = {}): ColDef<T> =>
    ({ field: field as any, headerName: titulo, valueFormatter: (p) => data(p.value), ...centro, ...extra }),
}

/** Cor por sinal do valor (verde positivo / vermelho negativo) numa célula. */
export const corPorSinal = (cores: { positivo: string; negativo: string }) => (p: { value: unknown }) => {
  const v = typeof p.value === 'number' ? p.value : null
  return {
    textAlign: 'right' as const, fontVariantNumeric: 'tabular-nums',
    color: v === null || v === 0 ? undefined : v > 0 ? cores.positivo : cores.negativo,
  }
}

/** Estilo de célula com cor calculada (undefined = cor normal do texto). */
export const celula = (cor: (p: any) => string | null | undefined, alinhar: 'left' | 'right' | 'center' = 'right'): any =>
  (p: any) => {
    const c = cor(p)
    return { textAlign: alinhar, fontVariantNumeric: 'tabular-nums', ...(c ? { color: c } : {}) }
  }

/** Verde se positivo, vermelho se negativo. */
export const corSinal = (p: { value: unknown }) =>
  typeof p.value !== 'number' || p.value === 0 ? undefined : p.value > 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'
