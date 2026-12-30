// Peças de layout: cabeçalho de página, seções, cartões de valor e avisos.
import type { ReactNode } from 'react'
import { Alert, Card, Group, Stack, Text, Title, ThemeIcon, Loader, Center } from '@mantine/core'
import { IconInfoCircle } from '@tabler/icons-react'

export function Pagina({ titulo, subtitulo, acoes, children }: {
  titulo: string; subtitulo?: ReactNode; acoes?: ReactNode; children: ReactNode
}) {
  return (
    <Stack gap="lg" pb="xl">
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="sm">
        <div>
          <Title order={2} fw={600}>{titulo}</Title>
          {subtitulo && <Text c="dimmed" size="sm" mt={4} maw={900}>{subtitulo}</Text>}
        </div>
        {acoes && <Group gap="sm">{acoes}</Group>}
      </Group>
      {children}
    </Stack>
  )
}

export function Secao({ titulo, descricao, acoes, children, cor }: {
  titulo?: ReactNode; descricao?: ReactNode; acoes?: ReactNode; children: ReactNode; cor?: string
}) {
  return (
    <Card style={cor ? { borderColor: cor } : undefined}>
      {(titulo || acoes) && (
        <Group justify="space-between" mb={descricao ? 4 : 'md'} wrap="wrap" gap="xs">
          {titulo && <Title order={4} fw={600}>{titulo}</Title>}
          {acoes && <Group gap="xs">{acoes}</Group>}
        </Group>
      )}
      {descricao && <Text c="dimmed" size="sm" mb="md">{descricao}</Text>}
      {children}
    </Card>
  )
}

export function CartaoValor({ rotulo, valor, detalhe, cor, icone, destaque, aoClicar }: {
  rotulo: ReactNode; valor: ReactNode; detalhe?: ReactNode; cor?: string; icone?: ReactNode; destaque?: boolean
  aoClicar?: () => void
}) {
  return (
    <Card
      padding="md"
      onClick={aoClicar}
      style={{
        cursor: aoClicar ? 'pointer' : undefined,
        borderColor: destaque ? 'var(--mantine-primary-color-filled)' : undefined,
        background: destaque ? 'linear-gradient(135deg, var(--superficie-2), var(--superficie))' : 'var(--superficie)',
      }}
    >
      <Group justify="space-between" wrap="nowrap" align="flex-start" gap="xs">
        <Text size="xs" c="dimmed" tt="uppercase" fw={600} style={{ letterSpacing: 0.4 }}>{rotulo}</Text>
        {icone && <ThemeIcon variant="light" size="sm" radius="md">{icone}</ThemeIcon>}
      </Group>
      <Text fw={700} size={destaque ? 'clamp(1.1rem, 1.25vw, 1.6rem)' : '1.25rem'} mt={6} c={cor} style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
        {valor}
      </Text>
      {detalhe && <Text component="div" size="xs" c="dimmed" mt={2}>{detalhe}</Text>}
    </Card>
  )
}

export function Grade({ children, min = 190 }: { children: ReactNode; min?: number }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(${min}px, 1fr))`, gap: 12 }}>
      {children}
    </div>
  )
}

export function Nota({ children, cor = 'ouro', titulo }: { children: ReactNode; cor?: string; titulo?: string }) {
  return (
    <Alert variant="light" color={cor} icon={<IconInfoCircle size={18} />} title={titulo} radius="md">
      <Text size="sm">{children}</Text>
    </Alert>
  )
}

export function Carregando({ texto = 'Carregando...' }: { texto?: string }) {
  return (
    <Center py="xl">
      <Group gap="sm"><Loader size="sm" /><Text c="dimmed">{texto}</Text></Group>
    </Center>
  )
}

export function ErroCarregar({ erro }: { erro: unknown }) {
  return (
    <Alert color="red" title="Não foi possível carregar" variant="light">
      {erro instanceof Error ? erro.message : String(erro)}
    </Alert>
  )
}
