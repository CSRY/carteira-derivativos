// Saldo da corretora: extrato de movimentações, depósitos/retiradas, correção do saldo e saldo projetado.
import { useState } from 'react'
import { Button, Group, Stack, Text, TextInput, NumberInput, SegmentedControl, Modal, Alert } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { modals } from '@mantine/modals'
import { useQuery } from '@tanstack/react-query'
import { IconPencil, IconPlus, IconMinus, IconTrash, IconDownload, IconEdit } from '@tabler/icons-react'
import { api, useAcao, avisarErro } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar, CartaoValor, Grade } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { baixarCsv } from '../componentes/exportar'
import { moeda, data, hojeIso } from '../formatacao'

type Mov = { id: number; data: string; descricao: string; origem: string; origem_nome: string; valor: number; saldo_apos: number }
type Projecao = {
  data_limite: string; gastos_pendentes: number; qtd_gastos: number; gastos_vencidos: number; puts_exercicio: number; calls_exercicio: number
  qtd_puts: number; qtd_calls: number; projetado_sem_exercicio: number; projetado_com_exercicio: number; aportes_pendentes: number; qtd_aportes: number
}
type Dados = { saldo: number; movimentacoes: Mov[]; entradas: number; saidas: number; projecao: Projecao | null; erro_projecao: string | null }
const recarregar = ['saldo-corretora', 'saldo', 'inicio', 'rentabilidade']
const cor = (v: number) => (v >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)')

export default function Saldo() {
  const q = useQuery({ queryKey: ['saldo-corretora'], queryFn: () => api.get<Dados>('/saldo-corretora') })
  const { executar } = useAcao()
  const [sel, setSel] = useState<Mov | null>(null)
  const [editando, setEditando] = useState<{ mov?: Mov; entrada: boolean } | null>(null)
  const [corrigir, setCorrigir] = useState(false)

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  if (!d) return <Carregando />
  const p = d.projecao

  function remover() {
    if (!sel) return
    const aviso = sel.origem === 'wheel' ? ' Isto só altera o saldo — a opção continua exercida no Controle Wheel. Para desfazer por completo, use “Desfazer exercício” lá.'
      : sel.origem === 'nota' ? ' Isto só altera o saldo — as operações da nota continuam na carteira.'
      : sel.origem === 'gasto' ? ' O gasto continua marcado como pago na aba Gastos. Para devolver o valor de forma consistente, prefira desmarcar o “pago” lá.' : ''
    modals.openConfirmModal({
      title: 'Remover lançamento', children: <Text size="sm">Remover “{sel.descricao}” ({moeda(sel.valor)})?{aviso}</Text>,
      labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.delete(`/saldo-corretora/movimentacoes/${sel.id}`), { recarregar }).then(() => setSel(null)),
    })
  }

  function exportar() {
    if (!d) return
    const ls = [...d.movimentacoes].reverse()
    if (!ls.length) return avisarErro('Não há lançamentos para exportar.')
    baixarCsv('extrato_saldo', ['Data', 'Descrição', 'Origem', 'Valor', 'Saldo após'], ls.map((m) => [data(m.data), m.descricao, m.origem_nome, m.valor, m.saldo_apos]))
  }

  return (
    <Pagina titulo="Saldo na Corretora"
      subtitulo="Atualizado sozinho ao importar notas (Derivativos), ao marcar exercícios no Controle Wheel (PUT: sai strike × qtd; CALL: entra) e ao pagar gastos. Para corrigir, use “Corrigir saldo” ou edite/remova um lançamento."
      acoes={<>
        <Button color="yellow" variant="light" leftSection={<IconPencil size={16} />} onClick={() => setCorrigir(true)}>{d.movimentacoes.length ? 'Corrigir saldo' : 'Informar saldo inicial'}</Button>
        <Button color="green" leftSection={<IconPlus size={16} />} onClick={() => setEditando({ entrada: true })}>Depósito</Button>
        <Button color="red" leftSection={<IconMinus size={16} />} onClick={() => setEditando({ entrada: false })}>Retirada</Button>
      </>}>
      <Grade min={220}>
        <CartaoValor rotulo="Saldo atual" valor={moeda(d.saldo)} cor={cor(d.saldo)} destaque
          detalhe={d.movimentacoes.length ? `${d.movimentacoes.length} lançamento(s)` : 'Nenhum lançamento ainda'} />
        <CartaoValor rotulo="Entradas (total)" valor={moeda(d.entradas)} cor="var(--cor-positivo)" />
        <CartaoValor rotulo="Saídas (total)" valor={moeda(d.saidas)} cor="var(--cor-negativo)" />
      </Grade>
      {d.erro_projecao && <Nota cor="red" titulo="Saldo projetado indisponível">{d.erro_projecao}</Nota>}
      {p && (
        <Secao titulo={`Saldo projetado até ${data(p.data_limite)}`}
          descricao={p.qtd_aportes ? `Aportes (Investimento) previstos no período: ${moeda(p.aportes_pendentes)} em ${p.qtd_aportes} parcela(s) — não entram no cálculo (não mexem no saldo da corretora).` : undefined}>
          <Grade min={220}>
            <CartaoValor rotulo="Gastos a pagar" valor={`− ${moeda(p.gastos_pendentes)}`} cor={p.gastos_pendentes ? 'var(--cor-negativo)' : undefined}
              detalhe={`${p.qtd_gastos} gasto(s)${p.gastos_vencidos ? ` · vencidos ${moeda(p.gastos_vencidos)}` : ''}`} />
            <CartaoValor rotulo="Se nenhuma opção for exercida" valor={moeda(p.projetado_sem_exercicio)} cor={cor(p.projetado_sem_exercicio)} detalhe="saldo atual − gastos" />
            <CartaoValor rotulo="Exercícios possíveis (Wheel)" valor={`− ${moeda(p.puts_exercicio)} / + ${moeda(p.calls_exercicio)}`}
              detalhe={`${p.qtd_puts} PUT(s) compram · ${p.qtd_calls} CALL(s) vendem`} />
            <CartaoValor rotulo="Se todas forem exercidas" valor={moeda(p.projetado_com_exercicio)} cor={cor(p.projetado_com_exercicio)} detalhe="PUTs saem e CALLs entram" />
          </Grade>
        </Secao>
      )}
      <Secao titulo="Extrato" descricao="Mais recente no topo. Dois cliques num lançamento para editar."
        acoes={<>
          <Button size="xs" variant="default" leftSection={<IconEdit size={14} />} disabled={!sel} onClick={() => sel && setEditando({ mov: sel, entrada: sel.valor >= 0 })}>Editar</Button>
          <Button size="xs" variant="default" color="red" leftSection={<IconTrash size={14} />} disabled={!sel} onClick={remover}>Remover</Button>
          <Button size="xs" variant="default" leftSection={<IconDownload size={14} />} onClick={exportar}>Exportar</Button>
        </>}>
        <Tabela<Mov> linhas={d.movimentacoes} maxLinhasAuto={18} selecao="uma" idDaLinha={(m) => String(m.id)} aoSelecionar={(ls) => setSel(ls[0] ?? null)}
          aoDuploClique={(m) => setEditando({ mov: m, entrada: m.valor >= 0 })} vazio="Nenhum lançamento — use “Informar saldo inicial”." ajustarColunas={false}
          colunas={[
            col.data('data', 'Data', { width: 110 }),
            col.texto('descricao', 'Descrição', { flex: 1, minWidth: 260 }),
            col.centro('origem_nome', 'Origem', { width: 150 }),
            col.moeda('valor', 'Valor', { width: 150, valueFormatter: (x: any) => `${x.value >= 0 ? '+' : '−'} ${moeda(Math.abs(x.value))}`, cellStyle: celula((x) => cor(x.value)) }),
            col.moeda('saldo_apos', 'Saldo após', { width: 160 }),
          ]} />
      </Secao>
      {editando && <JanelaMovimentacao {...editando} aoFechar={() => setEditando(null)} />}
      {corrigir && <JanelaCorrigir saldo={d.saldo} primeira={!d.movimentacoes.length} aoFechar={() => setCorrigir(false)} />}
    </Pagina>
  )
}

function JanelaMovimentacao({ mov, entrada, aoFechar }: { mov?: Mov; entrada: boolean; aoFechar: () => void }) {
  const { executar, ocupado } = useAcao()
  const [dataM, setDataM] = useState<string | null>(mov?.data ?? hojeIso())
  const [descricao, setDescricao] = useState(mov?.descricao ?? (entrada ? 'Depósito' : 'Retirada'))
  const [tipo, setTipo] = useState(entrada ? 'entrada' : 'saida')
  const [valor, setValor] = useState<string | number>(mov ? Math.abs(mov.valor) : '')
  const automatico = mov && ['nota', 'wheel', 'gasto'].includes(mov.origem)

  async function salvar() {
    const v = Math.abs(Number(valor) || 0)
    if (!dataM) return avisarErro('Informe a data.')
    if (!v) return avisarErro('Informe um valor maior que zero (ex: 1.500,00).')
    const corpo = { data: dataM, descricao, valor: tipo === 'saida' ? -v : v }
    const ok = await executar(() => (mov ? api.put(`/saldo-corretora/movimentacoes/${mov.id}`, corpo) : api.post('/saldo-corretora/movimentacoes', corpo)), { recarregar })
    if (ok) aoFechar()
  }

  return (
    <Modal opened onClose={aoFechar} centered title={<Text fw={700}>{mov ? 'Editar lançamento' : entrada ? 'Novo depósito / entrada' : 'Nova retirada / saída'}</Text>}>
      <Stack>
        {automatico && <Alert color="yellow" variant="light">Lançamento automático ({mov!.origem_nome}). A edição vale só para o saldo.</Alert>}
        <DateInput label="Data" value={dataM} onChange={(v) => setDataM(v as any)} valueFormat="DD/MM/YYYY" w={160} />
        <TextInput label="Descrição" value={descricao} onChange={(e) => setDescricao(e.currentTarget.value)} />
        <SegmentedControl value={tipo} onChange={setTipo} color={tipo === 'entrada' ? 'green' : 'red'}
          data={[{ value: 'entrada', label: 'Entrada (+)' }, { value: 'saida', label: 'Saída (−)' }]} />
        <NumberInput label="Valor" data-autofocus value={valor} onChange={setValor} prefix="R$ " thousandSeparator="." decimalSeparator="," decimalScale={2} min={0} hideControls
          onKeyDown={(e) => e.key === 'Enter' && salvar()} />
        <Group justify="flex-end">
          <Button variant="default" onClick={aoFechar}>Cancelar</Button>
          <Button loading={ocupado} onClick={salvar}>Salvar</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function JanelaCorrigir({ saldo, primeira, aoFechar }: { saldo: number; primeira: boolean; aoFechar: () => void }) {
  const { executar, ocupado } = useAcao()
  const [valor, setValor] = useState<string | number>(saldo)
  const [dataC, setDataC] = useState<string | null>(hojeIso())
  async function salvar() {
    if (!dataC) return avisarErro('Informe a data.')
    const r = await executar(() => api.post<{ diferenca: number }>('/saldo-corretora/corrigir', { saldo: Number(valor) || 0, data: dataC }), { recarregar })
    if (r) aoFechar()
  }
  return (
    <Modal opened onClose={aoFechar} centered title={<Text fw={700}>{primeira ? 'Informar saldo inicial' : 'Corrigir saldo da corretora'}</Text>}>
      <Stack>
        <Text size="sm" c="dimmed">
          {primeira ? 'Digite o saldo que aparece hoje na sua corretora.'
            : `Saldo calculado pelo app: ${moeda(saldo)}. Digite o saldo correto — a diferença vira um ajuste no extrato (o histórico é mantido e você pode remover o ajuste depois).`}
        </Text>
        <NumberInput label="Saldo correto" data-autofocus value={valor} onChange={setValor} prefix="R$ " thousandSeparator="." decimalSeparator="," decimalScale={2} hideControls
          onKeyDown={(e) => e.key === 'Enter' && salvar()} />
        <DateInput label="Data" value={dataC} onChange={(v) => setDataC(v as any)} valueFormat="DD/MM/YYYY" w={160} />
        <Group justify="flex-end">
          <Button variant="default" onClick={aoFechar}>Cancelar</Button>
          <Button loading={ocupado} onClick={salvar}>Salvar</Button>
        </Group>
      </Stack>
    </Modal>
  )
}
