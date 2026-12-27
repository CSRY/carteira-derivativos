// Identidade visual: "Ônix & Ouro" (escuro, padrão) e "Marfim" (claro) — mesmas cores medidas do app antigo (tema.py).
import { createTheme, type CSSVariablesResolver, type MantineColorsTuple } from '@mantine/core'

export const TEMA_ESCURO = 'onix-ouro'
export const TEMA_CLARO = 'marfim'

const ouro: MantineColorsTuple = [
  '#FBF6E6', '#F3E7C2', '#E9D592', '#DFC262', '#D4AF37', '#C9A227', '#A8861C', '#8A6A12', '#6B520C', '#4D3A07',
]

// Mantine usa dark[0] como texto, dark[6] como superfície (cartões/campos) e dark[7] como fundo
const onix: MantineColorsTuple = [
  '#E6CF96', '#D4C08E', '#9A8F78', '#7D7462', '#3A3428', '#26221B', '#151518', '#0B0B0D', '#08080A', '#050506',
]

export const tema = createTheme({
  primaryColor: 'ouro',
  primaryShade: { light: 7, dark: 5 },
  colors: { ouro, dark: onix },
  fontFamily: '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif',
  headings: { fontFamily: '"Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif', fontWeight: '600' },
  defaultRadius: 'md',
  cursorType: 'pointer',
  components: {
    Card: { defaultProps: { withBorder: true, radius: 'lg', padding: 'lg' } },
    Paper: { defaultProps: { radius: 'lg' } },
    Button: { defaultProps: { radius: 'md' } },
    Tooltip: { defaultProps: { withArrow: true, openDelay: 300 } },
  },
})

export const resolverVariaveis: CSSVariablesResolver = () => ({
  variables: {},
  light: {
    '--mantine-color-body': '#F7F3EA',
    '--mantine-color-text': '#2B2418',
    '--mantine-color-dimmed': '#6E6656',
    '--mantine-color-default': '#FFFDF8',
    '--mantine-color-default-border': '#D8CDB4',
    '--mantine-color-default-hover': '#EFE7D6',
    '--superficie': '#FFFDF8',
    '--superficie-2': '#EFE7D6',
    '--borda': '#D8CDB4',
  },
  dark: {
    '--mantine-color-body': '#0B0B0D',
    '--mantine-color-text': '#E6CF96',
    '--mantine-color-dimmed': '#9A8F78',
    '--mantine-color-default': '#151518',
    '--mantine-color-default-border': '#3A3428',
    '--mantine-color-default-hover': '#221F19',
    '--superficie': '#131315',
    '--superficie-2': '#1A1814',
    '--borda': '#3A3428',
  },
})

export type Papel = 'positivo' | 'negativo' | 'alerta' | 'apagado' | 'destaque' | 'realce'

export const CORES = {
  escuro: {
    positivo: '#2ECC71', negativo: '#E74C3C', alerta: '#E0A43A', apagado: '#8A8274', destaque: '#9FB3C8',
    realce: '#F1E3BD', ouro: '#C9A227', texto: '#E6CF96', textoFraco: '#9A8F78', grade: '#2A261F',
    fundo: '#0B0B0D', superficie: '#131315', superficie2: '#1A1814', borda: '#3A3428',
    series: ['#D4AF37', '#9FB3C8', '#C0703A', '#EDE6D6', '#2ECC71', '#B07CC6', '#E0A43A', '#5FA8A0'],
  },
  claro: {
    positivo: '#1B7A43', negativo: '#C0392B', alerta: '#A15C00', apagado: '#6E6656', destaque: '#2F5F8F',
    realce: '#5C460B', ouro: '#8A6A12', texto: '#2B2418', textoFraco: '#6E6656', grade: '#E4DAC4',
    fundo: '#F7F3EA', superficie: '#FFFDF8', superficie2: '#EFE7D6', borda: '#D8CDB4',
    series: ['#9C7A12', '#2F5F8F', '#7A2E5C', '#3B3530', '#1B7A43', '#6A3D8A', '#A15C00', '#2F7A72'],
  },
}
