// Cadastro: ativos da carteira, classes e sinalizadores (Exterior / Margem para opções).
import { useEffect, useState } from 'react'
import { Button, Group, Select, Stack, Switch, Text, TextInput, Badge, Modal, Checkbox, ScrollArea, ActionIcon } from '@mantine/core'
import { modals } from '@mantine/modals'
import { useQuery } from '@tanstack/react-query'
import { IconPlus, IconTrash, IconPencil, IconSettings, IconBrush, IconSearch, IconShieldCheck } from '@tabler/icons-react'
import { api, useAcao } from '../api'
import { Pagina, Secao, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col } from '../componentes/Tabela'
import { moeda } from '../formatacao'

type Ativo = { id: number; ticker: string; classe_nome: string; classe_id: number; data_cadastro: string; exterior: boolean; margem_opcoes: boolean }
type Dados = { ativos: Ativo[]; classes: { id: number; nome: string }[] }
const RECARREGAR = ['cadastro', 'meus-ativos', 'dashboard', 'visao-geral']

export default function Cadastro() {
  const q = useQuery({ queryKey: ['cadastro'], queryFn: () => api.get<Dados>('/cadastro') })
  const { executar } = useAcao()
  const [ticker, setTicker] = useState('')
  const [classeId, setClasseId] = useState<string | null>(null)
  const [exterior, setExterior] = useState(false)
  const [margem, setMargem] = useState(false)
  const [margemAuto, setMargemAuto] = useState(false)
  const [naLista, setNaLista] = useState(false)
  const [filtro, setFiltro] = useState('')
  const [selecionado, setSelecionado] = useState<Ativo | null>(null)
  const [editando, setEditando] = useState<Ativo | null>(null)
  const [classesAberto, setClassesAberto] = useState(false)
  const [limparAberto, setLimparAberto] = useState(false)

  // ticker na lista de margem importada -> já marca "Margem para opções"
  useEffect(() => {
    const t = ticker.trim().toUpperCase()
    if (!t) { setNaLista(false); return }
    const id = setTimeout(async () => {
      const r = await api.get<{ na_lista: boolean }>(`/cadastro/na-lista-margem/${encodeURIComponent(t)}`).catch(() => ({ na_lista: false }))
      setNaLista(r.na_lista)
      if (r.na_lista && !margem && !exterior) { setMargem(true); setMargemAuto(true) }
      else if (!r.na_lista && margemAuto) { setMargem(false); setMargemAuto(false) }
    }, 250)
    return () => clearTimeout(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticker])

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  if (!d) return <Carregando />
  const classeSel = classeId ?? String(d.classes[0]?.id ?? '')

  async function cadastrar() {
    const ok = await executar(() => api.post('/cadastro/ativos', { ticker, classe_id: Number(classeSel), exterior, margem_opcoes: margem }),
      { recarregar: RECARREGAR, ok: `${ticker.toUpperCase()} cadastrado.` })
    if (ok) { setTicker(''); setExterior(false); setMargem(false); setMargemAuto(false) }
  }

  function remover() {
    if (!selecionado) return
    modals.openConfirmModal({
      title: 'Remover ativo', children: <Text size="sm">Remover {selecionado.ticker} do cadastro? Os lotes não são apagados.</Text>,
      labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.delete(`/cadastro/ativos/${selecionado.id}`), { recarregar: RECARREGAR }).then(() => setSelecionado(null)),
    })
  }

  return (
    <Pagina titulo="Cadastro de Ativos" acoes={<Button variant="default" leftSection={<IconSettings size={16} />} onClick={() => setClassesAberto(true)}>Gerenciar classes</Button>}>
      <Secao titulo="Novo ativo" descricao="“Exterior” e “Margem para opções” são mutuamente exclusivos. Esses ativos aparecem separados no Dashboard e na Visão Geral (ex: “Ação Internacional”, “Ação (Margem p/ Opções)”).">
        <Group align="flex-end" wrap="wrap">
          <TextInput label="Ticker" value={ticker} onChange={(e) => setTicker(e.currentTarget.value.toUpperCase())} w={150}
            onKeyDown={(e) => e.key === 'Enter' && cadastrar()} />
          <Select label="Classe" data={d.classes.map((c) => ({ value: String(c.id), label: c.nome }))} value={classeSel} onChange={setClasseId} w={200} allowDeselect={false} />
          <Switch label="Exterior" checked={exterior} onChange={(e) => { setExterior(e.currentTarget.checked); if (e.currentTarget.checked) setMargem(false) }} mb={8} />
          <Switch label="Margem para opções" checked={margem} onChange={(e) => { setMargem(e.currentTarget.checked); setMargemAuto(false); if (e.currentTarget.checked) setExterior(false) }} mb={8} />
          <Button leftSection={<IconPlus size={16} />} onClick={cadastrar}>Cadastrar</Button>
          {naLista && <Badge color="blue" variant="light" leftSection={<IconShieldCheck size={12} />} mb={8}>Na lista de margem</Badge>}
        </Group>
      </Secao>

      <Secao titulo={`Ativos cadastrados · ${d.ativos.length}`}
        acoes={<>
          <TextInput placeholder="Filtrar" leftSection={<IconSearch size={14} />} value={filtro} onChange={(e) => setFiltro(e.currentTarget.value)} w={180} size="sm" />
          <Button variant="default" size="sm" leftSection={<IconPencil size={16} />} disabled={!selecionado} onClick={() => setEditando(selecionado)}>Editar sinalizadores</Button>
          <Button variant="default" size="sm" leftSection={<IconBrush size={16} />} onClick={() => setLimparAberto(true)}>Limpar sem posição</Button>
          <Button variant="default" size="sm" color="red" leftSection={<IconTrash size={16} />} disabled={!selecionado} onClick={remover}>Remover</Button>
        </>}>
        <Tabela<Ativo> linhas={d.ativos.map((a) => ({ ...a, cor: a.exterior ? 'alerta' : a.margem_opcoes ? 'destaque' : null }))} altura={520}
          filtro={filtro} selecao="uma" aoSelecionar={(ls) => setSelecionado(ls[0] ?? null)} aoDuploClique={(a) => setEditando(a)} idDaLinha={(a) => String(a.id)}
          colunas={[
            col.texto('ticker', 'Ticker', { width: 130 }), col.texto('classe_nome', 'Classe', { flex: 1 }),
            col.centro('exterior', 'Exterior', { valueFormatter: (p: any) => (p.value ? 'Sim' : '—') }),
            col.centro('margem_opcoes', 'Margem p/ opções', { valueFormatter: (p: any) => (p.value ? 'Sim' : '—') }),
            col.data('data_cadastro', 'Cadastrado em'),
          ]} />
      </Secao>

      {editando && <EditarSinalizadores ativo={editando} aoFechar={() => setEditando(null)} />}
      <GerenciarClasses aberto={classesAberto} aoFechar={() => setClassesAberto(false)} classes={d.classes} />
      {limparAberto && <LimparSemPosicao aoFechar={() => setLimparAberto(false)} />}
    </Pagina>
  )
}

function EditarSinalizadores({ ativo, aoFechar }: { ativo: Ativo; aoFechar: () => void }) {
  const { executar } = useAcao()
  const [exterior, setExterior] = useState(ativo.exterior)
  const [margem, setMargem] = useState(ativo.margem_opcoes)
  return (
    <Modal opened onClose={aoFechar} title={<Text fw={700}>Sinalizadores — {ativo.ticker}</Text>} centered>
      <Stack>
        <Switch label="Exterior" checked={exterior} onChange={(e) => { setExterior(e.currentTarget.checked); if (e.currentTarget.checked) setMargem(false) }} />
        <Switch label="Margem para opções" checked={margem} onChange={(e) => { setMargem(e.currentTarget.checked); if (e.currentTarget.checked) setExterior(false) }} />
        <Text size="xs" c="dimmed">Marcar um desmarca o outro (mutuamente exclusivos).</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={aoFechar}>Cancelar</Button>
          <Button onClick={() => executar(() => api.put(`/cadastro/ativos/${ativo.ticker}/sinalizadores`, { exterior, margem_opcoes: margem }), { recarregar: RECARREGAR, ok: 'Sinalizadores atualizados.' }).then((r) => r && aoFechar())}>Salvar</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function GerenciarClasses({ aberto, aoFechar, classes }: { aberto: boolean; aoFechar: () => void; classes: { id: number; nome: string }[] }) {
  const { executar } = useAcao()
  const [nome, setNome] = useState('')
  return (
    <Modal opened={aberto} onClose={aoFechar} title={<Text fw={700}>Classes de ativo</Text>} centered>
      <Stack gap="xs">
        {classes.map((c) => (
          <Group key={c.id} justify="space-between">
            <Text>{c.nome}</Text>
            <ActionIcon variant="subtle" color="red" onClick={() => modals.openConfirmModal({
              title: 'Remover classe', children: <Text size="sm">Remover a classe “{c.nome}”?</Text>, labels: { confirm: 'Remover', cancel: 'Cancelar' },
              confirmProps: { color: 'red' }, onConfirm: () => executar(() => api.delete(`/cadastro/classes/${c.id}`), { recarregar: ['cadastro'] }),
            })}><IconTrash size={16} /></ActionIcon>
          </Group>
        ))}
        <Group mt="sm" align="flex-end">
          <TextInput label="Nova classe" value={nome} onChange={(e) => setNome(e.currentTarget.value)} style={{ flex: 1 }} />
          <Button onClick={() => executar(() => api.post('/cadastro/classes', { nome }), { recarregar: ['cadastro'] }).then((r) => r && setNome(''))}>Adicionar</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function LimparSemPosicao({ aoFechar }: { aoFechar: () => void }) {
  const q = useQuery({ queryKey: ['sem-posicao'], queryFn: () => api.get<any[]>('/cadastro/sem-posicao') })
  const { executar } = useAcao()
  const [marcados, setMarcados] = useState<Record<number, boolean> | null>(null)
  const lista = q.data ?? []
  const m = marcados ?? Object.fromEntries(lista.map((a) => [a.id, !a.no_wheel && !a.valor_manual]))
  const escolhidos = lista.filter((a) => m[a.id])

  function remover() {
    modals.openConfirmModal({
      title: 'Confirmar remoção', children: <Text size="sm">Remover {escolhidos.length} ativo(s) do cadastro? {escolhidos.map((a) => a.ticker).join(', ')}</Text>,
      labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.post('/cadastro/remover-varios', { ids: escolhidos.map((a) => a.id) }), { recarregar: RECARREGAR, ok: `${escolhidos.length} ativo(s) removido(s).` }).then(aoFechar),
    })
  }

  return (
    <Modal opened onClose={aoFechar} title={<Text fw={700}>Limpar ativos sem posição</Text>} size="lg" centered>
      {!q.data ? <Carregando /> : lista.length === 0 ? <Text>Todos os ativos cadastrados têm posição.</Text> : (
        <Stack>
          <Text size="sm" c="dimmed">Ativos com quantidade zero. Os lotes não são apagados. Ativos do Wheel ou com valor manual vêm desmarcados, pois provavelmente ainda são usados.</Text>
          <ScrollArea.Autosize mah={360}>
            <Stack gap={6}>
              {lista.map((a) => {
                const obs = [a.no_wheel && 'está no Wheel', a.valor_manual && `valor manual ${moeda(a.valor_manual)}`, a.qtd_lotes ? `${a.qtd_lotes} lote(s) antigos` : 'nunca comprado'].filter(Boolean).join(', ')
                return <Checkbox key={a.id} checked={!!m[a.id]} onChange={(e) => setMarcados({ ...m, [a.id]: e.currentTarget.checked })} label={<><b>{a.ticker}</b> ({a.classe_nome}) — {obs}</>} />
              })}
            </Stack>
          </ScrollArea.Autosize>
          <Group justify="space-between">
            <Group gap="xs">
              <Button variant="subtle" size="xs" onClick={() => setMarcados(Object.fromEntries(lista.map((a) => [a.id, true])))}>Marcar todos</Button>
              <Button variant="subtle" size="xs" onClick={() => setMarcados(Object.fromEntries(lista.map((a) => [a.id, false])))}>Desmarcar todos</Button>
            </Group>
            <Button color="red" leftSection={<IconTrash size={16} />} disabled={!escolhidos.length} onClick={remover}>Remover marcados ({escolhidos.length})</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  )
}
