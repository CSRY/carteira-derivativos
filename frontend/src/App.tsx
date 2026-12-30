import { Suspense, useEffect, useState } from 'react'
import {
  AppShell, Burger, Group, Kbd, NavLink, ScrollArea, Text, Button, ActionIcon, Tooltip, Badge, Stack, Divider,
  useMantineColorScheme, Loader,
} from '@mantine/core'
import { useDisclosure, useHotkeys } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { IconBell, IconDeviceFloppy, IconMoon, IconSun, IconRefresh, IconSearch, IconWallet } from '@tabler/icons-react'
import { api, avisarErro, avisarOk } from './api'
import { PAGINAS, GRUPOS, type IdPagina } from './paginas'
import { moeda } from './formatacao'
import { Avisos } from './paginas/Avisos'
import { Carregando } from './componentes/Layout'
import { BuscaRapida } from './componentes/BuscaRapida'
import { spotlight } from '@mantine/spotlight'

type Inicio = {
  saldo: number
  tema: string
  ultima_pagina: string
  cotacoes: { texto: string; atualizando: boolean; falhou?: boolean }
  atualizacao_automatica: { estado: string; progresso: string; erro: string | null; resultado: { resumos: string[] } | null } | null
}

function paginaDaUrl(): IdPagina | null {
  const id = location.hash.replace('#/', '') as IdPagina
  return PAGINAS.some((p) => p.id === id) ? id : null
}

export default function App() {
  const [aberto, { toggle }] = useDisclosure()
  const { colorScheme, setColorScheme } = useMantineColorScheme()
  const [pagina, setPagina] = useState<IdPagina | null>(paginaDaUrl())
  const [avisosAbertos, setAvisosAbertos] = useState(false)

  const inicio = useQuery({ queryKey: ['inicio'], queryFn: () => api.get<Inicio>('/inicio'), refetchInterval: 20_000 })
  const saldo = useQuery({ queryKey: ['saldo'], queryFn: () => api.get<{ saldo: number }>('/saldo'), refetchInterval: 30_000 })

  // primeira abertura: volta para a última página usada e aplica o tema salvo
  useEffect(() => {
    if (!inicio.data) return
    if (!pagina) {
      const ultima = inicio.data.ultima_pagina as IdPagina
      setPagina(PAGINAS.some((p) => p.id === ultima) ? ultima : 'dashboard')
    }
    const esquema = inicio.data.tema === 'marfim' ? 'light' : 'dark'
    if (!localStorage.getItem('tema_app')) setColorScheme(esquema)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inicio.data])

  useEffect(() => {
    const aoMudarHash = () => { const p = paginaDaUrl(); if (p) setPagina(p) }
    window.addEventListener('hashchange', aoMudarHash)
    return () => window.removeEventListener('hashchange', aoMudarHash)
  }, [])

  // avisos do dia: abre sozinho uma vez por dia se houver algo
  useEffect(() => {
    api.get<{ tem_alertas: boolean; mostrar_hoje: boolean }>('/alertas').then((a) => {
      if (a.mostrar_hoje && a.tem_alertas) setAvisosAbertos(true)
      else if (a.mostrar_hoje) api.get('/alertas?marcar=true')
    }).catch(() => undefined)
  }, [])

  function irPara(id: IdPagina) {
    setPagina(id)
    history.replaceState(null, '', `#/${id}`)
    api.put('/preferencias', { chave: 'web_ultima_pagina', valor: id }).catch(() => undefined)
    if (aberto) toggle()
    document.getElementById('conteudo')?.scrollTo({ top: 0 })
  }

  function alternarTema() {
    const novo = colorScheme === 'dark' ? 'light' : 'dark'
    setColorScheme(novo)
    const nome = novo === 'dark' ? 'onix-ouro' : 'marfim'
    localStorage.setItem('tema_app', nome)
    api.put('/preferencias', { chave: 'tema_app', valor: nome }).catch(() => undefined)
  }

  async function backup() {
    try {
      const r = await api.post<{ arquivo: string }>('/backup')
      avisarOk(`Cópia do banco salva em ${r.arquivo}`, 'Backup feito')
    } catch (e) {
      avisarErro(e, 'Erro no backup')
    }
  }

  // atalhos: Ctrl+1..9 trocam de página
  useHotkeys(PAGINAS.slice(0, 9).map((p, i) => [`mod+${i + 1}`, () => irPara(p.id)]))

  const atual = PAGINAS.find((p) => p.id === pagina)
  const Componente = atual?.componente
  const auto = inicio.data?.atualizacao_automatica
  const valorSaldo = saldo.data?.saldo ?? inicio.data?.saldo

  return (
    <AppShell
      header={{ height: 64 }}
      navbar={{ width: 236, breakpoint: 'sm', collapsed: { mobile: !aberto } }}
      padding="lg"
    >
      <BuscaRapida irPara={irPara} alternarTema={alternarTema} backup={backup} abrirAvisos={() => setAvisosAbertos(true)} />
      <AppShell.Header style={{ background: 'var(--superficie)' }}>
        <Group h="100%" px="lg" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={aberto} onClick={toggle} hiddenFrom="sm" size="sm" />
            <Group gap={10} wrap="nowrap"><img src="/diamante.svg" alt="" width={26} height={26} /><Text className="marca" size="lg">NEXUS</Text></Group>
            {auto?.estado === 'rodando' && (
              <Badge variant="light" color="gray" leftSection={<Loader size={10} />} visibleFrom="md">
                {auto.progresso}
              </Badge>
            )}
            {auto?.estado === 'erro' && (
              <Tooltip label={auto.erro} multiline w={360}>
                <Badge variant="light" color="orange" visibleFrom="md">Atualização automática com falha</Badge>
              </Tooltip>
            )}
            {inicio.data?.cotacoes.falhou && !inicio.data.cotacoes.atualizando && (
              <Tooltip label={inicio.data.cotacoes.texto} multiline w={380}>
                <Badge variant="light" color="orange" visibleFrom="md">Yahoo sem resposta · usando cotações salvas</Badge>
              </Tooltip>
            )}
            {inicio.data?.cotacoes.atualizando && (
              <Badge variant="light" leftSection={<IconRefresh size={12} />} visibleFrom="lg">Atualizando cotações</Badge>
            )}
          </Group>
          <Group gap="xs" wrap="nowrap">
            <Button variant="default" leftSection={<IconSearch size={16} />} onClick={() => spotlight.open()} visibleFrom="md"
              rightSection={<Kbd size="xs">Ctrl K</Kbd>} c="dimmed" fw={400} w={230} justify="space-between">
              Buscar…
            </Button>
            <Tooltip label="Buscar (Ctrl+K)">
              <ActionIcon variant="default" size="lg" onClick={() => spotlight.open()} hiddenFrom="md"><IconSearch size={18} /></ActionIcon>
            </Tooltip>
            <Button variant="subtle" leftSection={<IconWallet size={18} />} onClick={() => irPara('saldo')}
              c={valorSaldo !== undefined && valorSaldo < 0 ? 'var(--cor-negativo)' : 'var(--cor-positivo)'} fw={700}>
              {valorSaldo !== undefined ? moeda(valorSaldo) : '—'}
            </Button>
            <Tooltip label="Avisos do dia">
              <ActionIcon variant="default" size="lg" onClick={() => setAvisosAbertos(true)}><IconBell size={18} /></ActionIcon>
            </Tooltip>
            <Tooltip label="Fazer backup do banco agora">
              <ActionIcon variant="default" size="lg" onClick={backup}><IconDeviceFloppy size={18} /></ActionIcon>
            </Tooltip>
            <Tooltip label={colorScheme === 'dark' ? 'Tema claro (Marfim)' : 'Tema escuro (Ônix & Ouro)'}>
              <ActionIcon variant="default" size="lg" onClick={alternarTema}>
                {colorScheme === 'dark' ? <IconSun size={18} /> : <IconMoon size={18} />}
              </ActionIcon>
            </Tooltip>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="sm" style={{ background: 'var(--superficie)' }}>
        <AppShell.Section grow component={ScrollArea}>
          <Stack gap={2}>
            {GRUPOS.map((g, i) => (
              <div key={g}>
                {i > 0 && <Divider my={8} />}
                <Text size="xs" fw={700} c="dimmed" tt="uppercase" px="sm" py={4} style={{ letterSpacing: 1 }}>{g}</Text>
                {PAGINAS.filter((p) => p.grupo === g).map((p) => (
                  <NavLink
                    key={p.id}
                    className="link-nav"
                    label={p.titulo}
                    leftSection={<p.icone size={18} stroke={1.6} />}
                    active={p.id === pagina}
                    onClick={() => irPara(p.id)}
                    variant="light"
                    style={{ borderRadius: 8 }}
                  />
                ))}
              </div>
            ))}
          </Stack>
        </AppShell.Section>
        <AppShell.Section>
          <Text size="xs" c="dimmed" ta="center" pt="xs">Gestão de patrimônio · ações · opções · renda</Text>
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main id="conteudo">
        <Suspense fallback={<Carregando />}>
          {Componente ? <Componente key={pagina} irPara={irPara} /> : <Carregando texto="Abrindo..." />}
        </Suspense>
      </AppShell.Main>

      <Avisos aberto={avisosAbertos} aoFechar={() => setAvisosAbertos(false)} irPara={irPara} />
    </AppShell>
  )
}
