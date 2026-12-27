// Páginas do app, agrupadas nas mesmas 4 áreas do app antigo.
import { lazy, type ComponentType, type LazyExoticComponent } from 'react'
import {
  IconLayoutDashboard, IconChartPie, IconTrendingUp, IconBriefcase, IconCoins, IconListDetails,
  IconChartCandle, IconFlask, IconRefresh, IconCalendarEvent, IconScale, IconWorldSearch, IconCalculator,
  IconWallet, IconReceipt2,
} from '@tabler/icons-react'

export type IdPagina =
  | 'dashboard' | 'visao-geral' | 'rentabilidade' | 'meus-ativos' | 'dividendos' | 'cadastro'
  | 'derivativos' | 'simular' | 'wheel' | 'planejamento'
  | 'comparacao' | 'explorar' | 'calculadora'
  | 'saldo' | 'gastos'

export type Pagina = {
  id: IdPagina
  titulo: string
  grupo: 'Carteira' | 'Opções' | 'Análise' | 'Dinheiro'
  icone: ComponentType<{ size?: number; stroke?: number }>
  componente: LazyExoticComponent<ComponentType<{ irPara: (id: IdPagina) => void }>>
}

export const PAGINAS: Pagina[] = [
  { id: 'dashboard', titulo: 'Dashboard', grupo: 'Carteira', icone: IconLayoutDashboard, componente: lazy(() => import('./paginas/Dashboard')) },
  { id: 'visao-geral', titulo: 'Visão Geral', grupo: 'Carteira', icone: IconChartPie, componente: lazy(() => import('./paginas/VisaoGeral')) },
  { id: 'rentabilidade', titulo: 'Rentabilidade', grupo: 'Carteira', icone: IconTrendingUp, componente: lazy(() => import('./paginas/Rentabilidade')) },
  { id: 'meus-ativos', titulo: 'Meus Ativos', grupo: 'Carteira', icone: IconBriefcase, componente: lazy(() => import('./paginas/MeusAtivos')) },
  { id: 'dividendos', titulo: 'Dividendos', grupo: 'Carteira', icone: IconCoins, componente: lazy(() => import('./paginas/Dividendos')) },
  { id: 'cadastro', titulo: 'Cadastro', grupo: 'Carteira', icone: IconListDetails, componente: lazy(() => import('./paginas/Cadastro')) },
  { id: 'derivativos', titulo: 'Derivativos', grupo: 'Opções', icone: IconChartCandle, componente: lazy(() => import('./paginas/Derivativos')) },
  { id: 'simular', titulo: 'Simular', grupo: 'Opções', icone: IconFlask, componente: lazy(() => import('./paginas/Simular')) },
  { id: 'wheel', titulo: 'Controle Wheel', grupo: 'Opções', icone: IconRefresh, componente: lazy(() => import('./paginas/Wheel')) },
  { id: 'planejamento', titulo: 'Planejamento', grupo: 'Opções', icone: IconCalendarEvent, componente: lazy(() => import('./paginas/Planejamento')) },
  { id: 'comparacao', titulo: 'Comparação', grupo: 'Análise', icone: IconScale, componente: lazy(() => import('./paginas/Comparacao')) },
  { id: 'explorar', titulo: 'Explorar Ativos', grupo: 'Análise', icone: IconWorldSearch, componente: lazy(() => import('./paginas/Explorar')) },
  { id: 'calculadora', titulo: 'Calculadora', grupo: 'Análise', icone: IconCalculator, componente: lazy(() => import('./paginas/Calculadora')) },
  { id: 'saldo', titulo: 'Saldo Corretora', grupo: 'Dinheiro', icone: IconWallet, componente: lazy(() => import('./paginas/Saldo')) },
  { id: 'gastos', titulo: 'Gastos', grupo: 'Dinheiro', icone: IconReceipt2, componente: lazy(() => import('./paginas/Gastos')) },
]

export const GRUPOS = ['Carteira', 'Opções', 'Análise', 'Dinheiro'] as const
