import { useComputedColorScheme } from '@mantine/core'
import { CORES, type Papel } from '../tema'

export function useCores() {
  const esquema = useComputedColorScheme('dark')
  return esquema === 'dark' ? CORES.escuro : CORES.claro
}

export function useEscuro() {
  return useComputedColorScheme('dark') === 'dark'
}

/** Cor (CSS var do Mantine) para usar em <Text c=...> conforme o papel. */
export function corDoPapel(papel: Papel | string | null | undefined): string | undefined {
  switch (papel) {
    case 'positivo':
      return 'var(--cor-positivo)'
    case 'negativo':
      return 'var(--cor-negativo)'
    case 'alerta':
      return 'var(--cor-alerta)'
    case 'apagado':
      return 'dimmed'
    case 'destaque':
      return 'var(--cor-destaque)'
    default:
      return undefined
  }
}

export const sinalCor = (v: number | null | undefined) =>
  v === null || v === undefined || v === 0 ? undefined : v > 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'
