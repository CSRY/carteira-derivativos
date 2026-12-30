// Controle Wheel: PUTs (entrada na carteira) e CALLs cobertas (saída) vendidas por semana, exercícios e resumo.
import { useState } from 'react'
import {
  Button, Group, Stack, Text, TextInput, NumberInput, Select, Modal, Tabs, Badge, ActionIcon, Autocomplete, Alert,
  Table, Divider, Tooltip,
} from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { modals } from '@mantine/modals'
import { useQuery } from '@tanstack/react-query'
import {
  IconChevronLeft, IconChevronRight, IconSettings, IconDownload, IconPlus, IconCheck, IconArrowBackUp,
  IconArrowsExchange, IconTrash, IconCalendar, IconX,
} from '@tabler/icons-react'
import { api, useAcao, avisarErro, avisarOk } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar, CartaoValor, Grade } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { baixarCsv } from '../componentes/exportar'
import { moeda, numero, pct, data, dataBrParaIso, lerNumero, MESES } from '../formatacao'

type Tipo = 'PUT' | 'CALL'
type Op = {
  id: number; ativo: string; ticker_opcao: string | null; strike: number; quantidade: number; premio: number; pct: number
  data_venda: string | null; dias: number | null; anualizado: number | null; premio_total: number; valor_exercicio: number
  exercida: boolean; data_exercicio: string | null; preco_exercicio: number | null; nota_exercicio: boolean
}
type Semana = { semana: string; vencimento: string | null; oficial: boolean; operacoes: Op[]; total_premios: number; unidades: number; total_exercido: number; se_exercidas: number }
type Dados = {
  tipos: Record<Tipo, { semanas: Semana[]; total_mes: number }>; total_mes: number
  ativos_wheel: string[]; lista_ativos: string[]; classes: { id: number; nome: string }[]
}
const SEMANAS = ['W1', 'W2', 'W3', 'W4', 'W5']
const recarregar = ['wheel', 'wheel-resumo', 'saldo', 'meus-ativos', 'dashboard']

export default function Wheel() {
  const hoje = new Date()
  const [ano, setAno] = useState(hoje.getFullYear())
  const [mes, setMes] = useState(hoje.getMonth() + 1)
  const [aba, setAba] = useState<string | null>('PUT')
  const [ativosAberto, setAtivosAberto] = useState(false)
  const q = useQuery({ queryKey: ['wheel', ano, mes], queryFn: () => api.get<Dados>(`/wheel?ano=${ano}&mes=${mes}`) })

  function moverMes(delta: number) {
    let m = mes + delta, a = ano
    if (m < 1) { m = 12; a-- } else if (m > 12) { m = 1; a++ }
    setMes(m); setAno(a)
  }

  async function exportar() {
    try {
      const ls = await api.get<any[]>('/wheel/exportar')
      if (!ls.length) return avisarErro('Não há operações para exportar.')
      baixarCsv('wheel_operacoes', ['Ano', 'Mês', 'Semana', 'Vencimento', 'Tipo', 'Ativo', 'Opção', 'Strike', 'Qtd.', 'Prêmio', 'Prêmio total', 'Exercida', 'Data exercício'],
        ls.map((o) => [o.ano, MESES[o.mes - 1], o.semana, data(o.vencimento), o.tipo, o.ativo, o.opcao, o.strike, o.quantidade, o.premio, o.premio_total, o.exercida ? 'Sim' : 'Não', data(o.data_exercicio)]))
    } catch (e) { avisarErro(e) }
  }

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data

  return (
    <Pagina titulo="Controle Wheel"
      subtitulo="Venda PUT com garantia → se exercida, o ativo entra na carteira → venda CALL coberta → se exercida, o ativo sai. O preço lançado em Meus Ativos desconta (PUT) ou soma (CALL) os prêmios do ciclo."
      acoes={<>
        <Button variant="default" leftSection={<IconSettings size={16} />} onClick={() => setAtivosAberto(true)}>Ativos do Wheel</Button>
        <Button variant="default" leftSection={<IconDownload size={16} />} onClick={exportar}>Exportar operações</Button>
      </>}>
      <Group justify="space-between">
        <Group gap="xs">
          <ActionIcon variant="default" size="lg" onClick={() => moverMes(-1)}><IconChevronLeft size={18} /></ActionIcon>
          <Select data={MESES.map((m, i) => ({ value: String(i + 1), label: m }))} value={String(mes)} onChange={(v) => v && setMes(Number(v))} w={140} allowDeselect={false} />
          <NumberInput value={ano} onChange={(v) => Number(v) > 1999 && setAno(Number(v))} w={90} min={2000} max={2100} />
          <ActionIcon variant="default" size="lg" onClick={() => moverMes(1)}><IconChevronRight size={18} /></ActionIcon>
        </Group>
        {d && <Text size="sm" c="dimmed">Ativos no Wheel: <b>{d.ativos_wheel.join(', ') || 'nenhum'}</b></Text>}
      </Group>
      <RecomprasPendentes />
      {!d ? <Carregando /> : (
        <>
          <Grade min={210}>
            <CartaoValor rotulo={`Prêmios de ${MESES[mes - 1]}/${ano}`} valor={moeda(d.total_mes)} destaque />
            <CartaoValor rotulo="PUT no mês" valor={moeda(d.tipos.PUT.total_mes)} cor="var(--cor-positivo)" />
            <CartaoValor rotulo="CALL no mês" valor={moeda(d.tipos.CALL.total_mes)} cor="var(--cor-negativo)" />
          </Grade>
          <Tabs value={aba} onChange={setAba} variant="outline" radius="md" keepMounted={false}>
            <Tabs.List>
              <Tabs.Tab value="PUT"><Text span c="var(--cor-positivo)" fw={600}>PUT</Text> — entrada na carteira</Tabs.Tab>
              <Tabs.Tab value="CALL"><Text span c="var(--cor-negativo)" fw={600}>CALL</Text> — saída da carteira</Tabs.Tab>
              <Tabs.Tab value="resumo">Resumo por ativo</Tabs.Tab>
            </Tabs.List>
            {(['PUT', 'CALL'] as Tipo[]).map((t) => (
              <Tabs.Panel key={t} value={t} pt="md">
                <PainelTipo tipo={t} dados={d} ano={ano} mes={mes} />
              </Tabs.Panel>
            ))}
            <Tabs.Panel value="resumo" pt="md"><Resumo /></Tabs.Panel>
          </Tabs>
          {ativosAberto && <AtivosWheel ativos={d.ativos_wheel} sugestoes={d.lista_ativos} aoFechar={() => setAtivosAberto(false)} />}
        </>
      )}
    </Pagina>
  )
}

function PainelTipo({ tipo, dados, ano, mes }: { tipo: Tipo; dados: Dados; ano: number; mes: number }) {
  const t = dados.tipos[tipo]
  const [semana, setSemana] = useState<string | null>('W1')
  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Text size="sm" c="dimmed" maw={760}>
          {tipo === 'PUT'
            ? 'PUT vendida: você recebe o prêmio e assume a obrigação de COMPRAR o ativo pelo strike. Se for exercida, o ativo ENTRA na sua carteira.'
            : 'CALL coberta vendida: você recebe o prêmio e assume a obrigação de VENDER o ativo pelo strike. Se for exercida, o ativo SAI da sua carteira.'}
        </Text>
        <Text fw={700}>Total {tipo} em {MESES[mes - 1]}/{ano}: {moeda(t.total_mes)}</Text>
      </Group>
      <Tabs value={semana} onChange={setSemana} variant="pills" radius="md" keepMounted={false}>
        <Tabs.List>
          {t.semanas.map((s) => (
            <Tabs.Tab key={s.semana} value={s.semana} rightSection={s.operacoes.length ? <Badge size="xs" variant="filled">{s.operacoes.length}</Badge> : undefined}>{s.semana}</Tabs.Tab>
          ))}
        </Tabs.List>
        {t.semanas.map((s) => (
          <Tabs.Panel key={s.semana} value={s.semana} pt="md">
            <PainelSemana tipo={tipo} s={s} ano={ano} mes={mes} dados={dados} />
          </Tabs.Panel>
        ))}
      </Tabs>
    </Stack>
  )
}

function PainelSemana({ tipo, s, ano, mes, dados }: { tipo: Tipo; s: Semana; ano: number; mes: number; dados: Dados }) {
  const { executar } = useAcao()
  const [form, setForm] = useState({ ativo: '', ticker: '', strike: '' as string | number, qtd: 100 as string | number, premio: '' as string | number })
  const [sel, setSel] = useState<Op[]>([])
  const [exercer, setExercer] = useState<Op | null>(null)
  const [mover, setMover] = useState(false)
  const um = sel.length === 1 ? sel[0] : null

  async function adicionar() {
    const strike = lerNumero(form.strike), premio = lerNumero(form.premio)
    if (!form.ativo.trim()) return avisarErro('Informe o ativo (ex: BBAS3).')
    if (strike === null || strike <= 0) return avisarErro('Informe o strike (ex: 16,50).')
    if (premio === null) return avisarErro('Informe o prêmio unitário recebido (ex: 0,35). Use valor negativo se a operação deu prejuízo (ex: -0,12).')
    const ok = await executar(() => api.post('/wheel/operacoes', {
      tipo_opcao: tipo, ano, mes, semana: s.semana, ativo: form.ativo, ticker_opcao: form.ticker || null, strike, quantidade: Number(form.qtd), premio,
    }), { recarregar })
    if (ok) setForm({ ...form, ativo: '', ticker: '', strike: '', premio: '' })
  }

  function editar(o: Op, campo: string, valor: unknown) {
    let v: unknown = valor
    if (campo === 'data_venda') {
      const texto = String(valor ?? '').trim()
      v = /^\d{4}-\d{2}-\d{2}$/.test(texto) ? texto : dataBrParaIso(texto)
      if (!v) return avisarErro('Use o formato DD/MM/AAAA.')
    } else if (campo === 'ativo') {
      v = String(valor ?? '').trim().toUpperCase()
      if (!v || v === o.ativo) return
    } else if (campo !== 'ticker_opcao') {
      v = lerNumero(String(valor ?? ''))
      if (v === null) return avisarErro('Informe um valor válido.')
    }
    executar(() => api.put(`/wheel/operacoes/${o.id}`, { campo, valor: v }), { recarregar })
  }

  function desfazer() {
    if (!um) return
    if (!um.exercida) return avisarErro('Esta opção não está marcada como exercida.')
    modals.openConfirmModal({
      title: 'Desfazer exercício',
      children: <Text size="sm">Desfazer o exercício da {tipo} de {um.ativo}? O lote lançado em Meus Ativos será removido{um.nota_exercicio ? '. O saldo da corretora não muda, porque o valor veio da nota importada.' : ' e o valor do exercício será estornado do saldo da corretora.'}</Text>,
      labels: { confirm: 'Desfazer', cancel: 'Cancelar' },
      onConfirm: () => executar(() => api.post(`/wheel/operacoes/${um.id}/desfazer`), { recarregar }),
    })
  }

  function remover() {
    if (!um) return
    const aviso = um.exercida ? (um.nota_exercicio ? ' Ela está exercida: o lote lançado em Meus Ativos também será removido.'
      : ' Ela está exercida: o lote em Meus Ativos e o lançamento no saldo da corretora também serão removidos.') : ''
    modals.openConfirmModal({
      title: 'Confirmar remoção', children: <Text size="sm">Remover a {tipo} de {um.ativo} (strike {moeda(um.strike)})?{aviso}</Text>,
      labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.delete(`/wheel/operacoes/${um.id}`), { recarregar }).then(() => setSel([])),
    })
  }

  const verbo = tipo === 'PUT' ? 'entrou a' : 'saiu a'
  return (
    <Stack gap="md">
      <Group gap="xs">
        <IconCalendar size={16} />
        {s.vencimento
          ? <Text size="sm" fw={600}>Vencimento {s.semana}: {data(s.vencimento)} {!s.oficial && <Text span size="xs" c="dimmed" fw={400}>(estimado pela sexta-feira — busque as semanas no Planejamento para a data oficial)</Text>}</Text>
          : <Text size="sm" c="dimmed">Este mês não tem {s.semana} (não há 5ª sexta-feira).</Text>}
      </Group>
      <Secao titulo={`Registrar ${tipo} vendida nesta semana`} descricao="Prêmio = valor recebido POR UNIDADE (ex: 0,35; negativo se deu prejuízo, ex: -0,12 numa rolagem).">
        <Group align="flex-end" gap="xs">
          <Autocomplete label="Ativo" data={dados.lista_ativos} value={form.ativo} onChange={(v) => setForm({ ...form, ativo: v.toUpperCase() })} w={130} limit={30} />
          <TextInput label="Ticker da opção (opcional)" value={form.ticker} onChange={(e) => setForm({ ...form, ticker: e.currentTarget.value.toUpperCase() })} w={180} />
          <NumberInput label="Strike (R$)" value={form.strike} onChange={(v) => setForm({ ...form, strike: v })} decimalSeparator="," decimalScale={2} min={0} w={110} hideControls />
          <NumberInput label="Quantidade" value={form.qtd} onChange={(v) => setForm({ ...form, qtd: v })} allowDecimal={false} min={1} thousandSeparator="." decimalSeparator="," w={110} hideControls />
          <NumberInput label="Prêmio unitário (R$)" value={form.premio} onChange={(v) => setForm({ ...form, premio: v })} decimalSeparator="," decimalScale={4} w={150} hideControls
            onKeyDown={(e) => e.key === 'Enter' && adicionar()} />
          <Button color={tipo === 'PUT' ? 'green' : 'red'} leftSection={<IconPlus size={16} />} onClick={adicionar}>Adicionar</Button>
        </Group>
      </Secao>
      <Secao titulo={`${s.operacoes.length} opção(ões) vendida(s)`}
        descricao="Dois cliques em Ativo, Opção, Strike, Quantidade, Prêmio ou Venda para editar — se a opção já foi exercida, o preço em Meus Ativos é recalculado. Retorno a.a. = (prêmio ÷ strike) × 365 ÷ dias entre a venda e o vencimento."
        acoes={<>
          <Button size="xs" color="yellow" leftSection={<IconCheck size={14} />} disabled={!um || um.exercida} onClick={() => setExercer(um)}>
            Exercido ({tipo === 'PUT' ? 'comprar' : 'vender'} pelo strike)
          </Button>
          <Button size="xs" variant="default" leftSection={<IconArrowBackUp size={14} />} disabled={!um?.exercida} onClick={desfazer}>Desfazer exercício</Button>
          <Button size="xs" variant="default" leftSection={<IconArrowsExchange size={14} />} disabled={!sel.length} onClick={() => setMover(true)}>Mover de semana</Button>
          <Button size="xs" variant="default" color="red" leftSection={<IconTrash size={14} />} disabled={!um} onClick={remover}>Remover</Button>
        </>}>
        <Tabela<Op & { cor?: string }> linhas={s.operacoes.map((o) => ({ ...o, cor: o.exercida ? 'alerta' : undefined }))} selecao="varias" idDaLinha={(o) => String(o.id)}
          aoSelecionar={setSel} aoEditar={(o, c, v) => editar(o, c, v)} vazio="Nenhuma opção registrada nesta semana."
          colunas={[
            col.texto('ativo', 'Ativo', { editable: (p: any) => !p.data?.exercida, cellStyle: { fontWeight: 600 },
              tooltipValueGetter: (p: any) => p.data?.exercida ? 'Opção exercida: desfaça o exercício para trocar o ativo' : 'Dois cliques para trocar o ativo' }),
            col.texto('ticker_opcao', 'Opção', { editable: true, valueFormatter: (p: any) => p.value || '—' }),
            col.moeda('strike', 'Strike', { editable: true, valueParser: (p: any) => p.newValue }),
            col.inteiro('quantidade', 'Quantidade', { editable: true, valueParser: (p: any) => p.newValue }),
            col.moeda('premio', 'Prêmio unit.', { editable: true, valueParser: (p: any) => p.newValue, cellStyle: celula((p) => (p.value < 0 ? 'var(--cor-negativo)' : null)) }),
            col.pct('pct', '% Prêmio/Strike'),
            col.data('data_venda', 'Venda', { editable: true, valueParser: (p: any) => p.newValue }),
            col.inteiro('dias', 'Dias', { valueFormatter: (p: any) => (p.value == null ? '—' : String(p.value)) }),
            col.pct('anualizado', 'Retorno a.a.', 1),
            col.moeda('premio_total', 'Prêmio total', { cellStyle: celula((p) => (p.value < 0 ? 'var(--cor-negativo)' : null)) }),
            col.moeda('valor_exercicio', 'Valor exercício'),
            col.texto('status', 'Status', {
              valueGetter: (p: any) => (p.data?.exercida ? `Exercida em ${data(p.data.data_exercicio)} (${verbo} ${moeda(p.data.preco_exercicio)})` : 'Não exercida'),
            }),
          ]} />
        <Divider my="sm" />
        <Group gap="xl">
          <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>Prêmios recebidos</Text><Text fw={700} c="var(--cor-positivo)">{moeda(s.total_premios)}</Text></div>
          <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>Unidades</Text><Text fw={700}>{numero(s.unidades, 0)}</Text></div>
          <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>{tipo === 'PUT' ? 'Comprado via PUT' : 'Vendido via CALL'} (exercícios)</Text><Text fw={700}>{moeda(s.total_exercido)}</Text></div>
          <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>Se todas forem exercidas</Text><Text fw={700} c={tipo === 'PUT' ? 'var(--cor-negativo)' : 'var(--cor-positivo)'}>{moeda(s.se_exercidas)}</Text></div>
        </Group>
      </Secao>
      {exercer && <ConfirmarExercicio op={exercer} tipo={tipo} classes={dados.classes} aoFechar={() => setExercer(null)} />}
      {mover && <MoverSemana ops={sel} ano={ano} mes={mes} semana={s.semana} aoFechar={() => setMover(false)} aoMover={() => { setMover(false); setSel([]) }} />}
    </Stack>
  )
}

type Previa = {
  operacao: { ativo: string; quantidade: number; strike: number; tipo_opcao: Tipo }; premio_unit: number
  ciclo: { preco: number; premios_ciclo: number; qtd_opcoes_ciclo: number }
  data_sugerida: string; cadastrado: boolean; posicao: number; valor_saldo: number
}

function ConfirmarExercicio({ op, tipo, classes, aoFechar }: { op: Op; tipo: Tipo; classes: { id: number; nome: string }[]; aoFechar: () => void }) {
  const q = useQuery({ queryKey: ['wheel-previa', op.id], queryFn: () => api.get<Previa>(`/wheel/operacoes/${op.id}/exercicio`), gcTime: 0 })
  const { executar, ocupado } = useAcao()
  const [dataEx, setDataEx] = useState<string | null>(null)
  const [classe, setClasse] = useState<string | null>(classes[0] ? String(classes[0].id) : null)
  const p = q.data
  const eh_put = tipo === 'PUT'

  async function confirmar() {
    if (!p) return
    const r = await executar(() => api.post<{ mensagem: string; lancou_saldo: boolean; saldo: number }>(`/wheel/operacoes/${op.id}/exercer`, {
      data: dataEx ?? p.data_sugerida, classe_id: !p.cadastrado && eh_put ? Number(classe) : null,
    }), { recarregar })
    if (r) {
      avisarOk(r.mensagem + (r.lancou_saldo ? ` Saldo da corretora: ${eh_put ? '−' : '+'} ${moeda(p.valor_saldo)} → saldo atual ${moeda(r.saldo)}.` : ''), 'Exercício registrado')
      aoFechar()
    }
  }

  return (
    <Modal opened onClose={aoFechar} title={<Text fw={700}>{tipo} de {op.ativo} exercida</Text>} centered size="lg">
      {q.error ? <Alert color="red">{(q.error as Error).message}</Alert> : !p ? <Carregando /> : (
        <Stack>
          <Table withRowBorders={false} verticalSpacing={4}>
            <Table.Tbody>
              <Linha r="Operação na carteira" v={eh_put ? 'COMPRA (entra na carteira)' : 'VENDA (sai da carteira)'} />
              <Linha r="Quantidade" v={numero(op.quantidade, 0)} />
              <Linha r="Strike" v={moeda(op.strike)} />
              <Linha r={`Prêmios do ciclo (${p.ciclo.qtd_opcoes_ciclo} ${tipo}(s) desde o último exercício)`} v={`${moeda(p.ciclo.premios_ciclo)} (${moeda(p.premio_unit)} por unidade)`} />
              <Linha r="Preço médio lançado" v={<b>{moeda(op.strike)} {eh_put ? '−' : '+'} {moeda(p.premio_unit)} = {moeda(p.ciclo.preco)}</b>} />
              <Linha r="Valor total" v={moeda(p.ciclo.preco * op.quantidade)} />
              <Linha r="Saldo da corretora" v={`${eh_put ? '−' : '+'} ${moeda(p.valor_saldo)} (strike × quantidade)`} />
            </Table.Tbody>
          </Table>
          {!eh_put && p.posicao < op.quantidade && (
            <Alert color="yellow" title="Quantidade insuficiente">
              Você tem {p.posicao} unidade(s) de {op.ativo} em carteira, mas a CALL exercida é de {op.quantidade}. Confirmar registra a venda mesmo assim.
            </Alert>
          )}
          {eh_put && !p.cadastrado && (
            <Select label={`${op.ativo} ainda não está cadastrado — escolha a classe para cadastrá-lo`} data={classes.map((c) => ({ value: String(c.id), label: c.nome }))} value={classe} onChange={setClasse} allowDeselect={false} />
          )}
          <DateInput label="Data do exercício" value={dataEx ?? p.data_sugerida} onChange={(v) => setDataEx(v as any)} valueFormat="DD/MM/YYYY" w={180} />
          <Group justify="flex-end">
            <Button variant="default" onClick={aoFechar}>Cancelar</Button>
            <Button color="green" leftSection={<IconCheck size={16} />} loading={ocupado} onClick={confirmar}>Confirmar exercício</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  )
}

const Linha = ({ r, v }: { r: string; v: React.ReactNode }) => (
  <Table.Tr><Table.Td c="dimmed" w="45%">{r}</Table.Td><Table.Td>{v}</Table.Td></Table.Tr>
)

function MoverSemana({ ops, ano, mes, semana, aoFechar, aoMover }: { ops: Op[]; ano: number; mes: number; semana: string; aoFechar: () => void; aoMover: () => void }) {
  const i = SEMANAS.indexOf(semana)
  const [destSemana, setDestSemana] = useState(SEMANAS[i + 1] ?? SEMANAS[i - 1])
  const [destMes, setDestMes] = useState(mes)
  const [destAno, setDestAno] = useState(ano)
  const { executar, ocupado } = useAcao()
  const v = useQuery({
    queryKey: ['wheel-venc', destAno, destMes, destSemana],
    queryFn: () => api.get<{ data: string | null }>(`/wheel/vencimento?ano=${destAno}&mes=${destMes}&semana=${destSemana}`),
  })
  const mesma = destAno === ano && destMes === mes && destSemana === semana

  async function confirmar() {
    const r = await executar(() => api.post<{ movidas: number }>('/wheel/operacoes/mover', { ids: ops.map((o) => o.id), ano: destAno, mes: destMes, semana: destSemana }), { recarregar })
    if (r) { avisarOk(`${r.movidas} opção(ões) movida(s) para ${destSemana} de ${MESES[destMes - 1]}/${destAno}.`, 'Movida(s)'); aoMover() }
  }

  return (
    <Modal opened onClose={aoFechar} title={<Text fw={700}>Mover opção(ões) de semana</Text>} centered>
      <Stack>
        <Text size="sm" c="dimmed">De {semana} de {MESES[mes - 1]}/{ano}:</Text>
        <Stack gap={2}>
          {ops.slice(0, 8).map((o) => <Text key={o.id} size="sm">• {o.ativo} {o.ticker_opcao ?? ''} strike {moeda(o.strike)} ({o.quantidade})</Text>)}
          {ops.length > 8 && <Text size="sm">• ... e mais {ops.length - 8}</Text>}
        </Stack>
        <Group grow>
          <Select label="Para a semana" data={SEMANAS} value={destSemana} onChange={(x) => x && setDestSemana(x)} allowDeselect={false} />
          <Select label="Mês" data={MESES.map((m, k) => ({ value: String(k + 1), label: m }))} value={String(destMes)} onChange={(x) => x && setDestMes(Number(x))} allowDeselect={false} />
          <NumberInput label="Ano" value={destAno} onChange={(x) => Number(x) > 1999 && setDestAno(Number(x))} min={2000} max={2100} />
        </Group>
        <Text size="sm" c={v.data?.data ? undefined : 'var(--cor-alerta)'}>
          {v.data ? (v.data.data ? `Vencimento ${destSemana}: ${data(v.data.data)}` : `${MESES[destMes - 1]}/${destAno} não tem ${destSemana}.`) : ' '}
        </Text>
        {ops.some((o) => o.exercida) && <Nota cor="yellow">Há opção exercida na seleção: o preço lançado em Meus Ativos será recalculado conforme a nova ordem dos ciclos.</Nota>}
        <Group justify="flex-end">
          <Button variant="default" onClick={aoFechar}>Cancelar</Button>
          <Button leftSection={<IconArrowsExchange size={16} />} disabled={mesma || !v.data?.data} loading={ocupado} onClick={confirmar}>Mover</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function AtivosWheel({ ativos, sugestoes, aoFechar }: { ativos: string[]; sugestoes: string[]; aoFechar: () => void }) {
  const [ticker, setTicker] = useState('')
  const { executar, ocupado } = useAcao()
  async function adicionar() {
    if (await executar(() => api.post('/wheel/ativos', { ticker }), { recarregar: ['wheel'] })) setTicker('')
  }
  return (
    <Modal opened onClose={aoFechar} title={<Text fw={700}>Ativos do Wheel</Text>} centered>
      <Stack>
        <Text size="sm" c="dimmed">Ativos usados na estratégia Wheel. Ao importar uma nota, as opções vendidas destes ativos entram no Wheel automaticamente (rolagens com prêmio = venda − recompra); também dá para lançar manualmente. Em Derivativos, as opções destes ativos são agrupadas no ativo real.</Text>
        <Group align="flex-end" gap="xs">
          <Autocomplete label="Ativo" placeholder="ex: BBAS3" data={sugestoes.filter((s) => !ativos.includes(s))} value={ticker} onChange={(v) => setTicker(v.toUpperCase())} limit={30}
            onKeyDown={(e) => e.key === 'Enter' && adicionar()} style={{ flex: 1 }} />
          <Button leftSection={<IconPlus size={16} />} loading={ocupado} onClick={adicionar}>Adicionar</Button>
        </Group>
        <Group gap="xs">
          {ativos.length === 0 && <Text size="sm" c="dimmed">Nenhum ativo no Wheel.</Text>}
          {ativos.map((a) => (
            <Badge key={a} size="lg" variant="light" rightSection={
              <ActionIcon size="xs" variant="transparent" color="red" onClick={() => executar(() => api.delete(`/wheel/ativos/${a}`), { recarregar: ['wheel'] })}><IconX size={12} /></ActionIcon>
            }>{a}</Badge>
          ))}
        </Group>
      </Stack>
    </Modal>
  )
}

type Resumo = {
  linhas: { ativo: string; premios_put: number; premios_call: number; premios_total: number; qtd_put: number; preco_medio_put: number | null; qtd_call: number; preco_medio_call: number | null; aberto_put: number; aberto_call: number; anualizado: number | null; premio_dia: number | null }[]
  soma_put: number; soma_call: number; total: number; anualizado: number | null; premio_dia: number | null; dias_medio: number | null
}

function Resumo() {
  const q = useQuery({ queryKey: ['wheel-resumo'], queryFn: () => api.get<Resumo>('/wheel/resumo') })
  if (q.error) return <ErroCarregar erro={q.error} />
  const r = q.data
  if (!r) return <Carregando />
  return (
    <Stack>
      <Grade min={210}>
        <CartaoValor rotulo="Total de prêmios (todos os meses)" valor={moeda(r.total)} destaque />
        <CartaoValor rotulo="PUT" valor={moeda(r.soma_put)} cor="var(--cor-positivo)" />
        <CartaoValor rotulo="CALL" valor={moeda(r.soma_call)} cor="var(--cor-negativo)" />
        <CartaoValor rotulo="Retorno médio a.a." valor={r.anualizado != null ? pct(r.anualizado, 1) : '—'}
          detalhe={r.dias_medio ? `sobre o capital comprometido · média de ${numero(r.dias_medio, 0)} dias por operação` : undefined} />
      </Grade>
      <Nota>Preço médio de entrada (PUT) = strike − prêmios das PUTs vendidas desde o último exercício de PUT. Preço médio de saída (CALL) = strike + prêmios das CALLs desde o último exercício de CALL. "Ciclo em aberto" = prêmios já recebidos que serão usados no próximo exercício.</Nota>
      <Secao>
        <Tabela<Record<string, any>> linhas={r.linhas} vazio="Nenhuma opção registrada ainda." maxLinhasAuto={20}
          totais={r.linhas.length ? [{ ativo: 'TOTAL', premios_put: r.soma_put, premios_call: r.soma_call, premios_total: r.total, anualizado: r.anualizado, premio_dia: r.premio_dia }] : undefined}
          colunas={[
            col.texto('ativo', 'Ativo', { cellStyle: { fontWeight: 600 } }),
            col.moeda('premios_put', 'Prêmios PUT'),
            col.moeda('premios_call', 'Prêmios CALL'),
            col.moeda('premios_total', 'Total de prêmios'),
            col.pct('anualizado', 'Retorno a.a. médio', 1),
            col.moeda('premio_dia', 'Prêmio/dia por opção'),
            col.inteiro('qtd_put', 'Qtd recebida (PUT)', { valueFormatter: (p: any) => (p.value ? numero(p.value, 0) : p.node?.rowPinned ? '' : '—') }),
            col.moeda('preco_medio_put', 'Preço médio entrada'),
            col.inteiro('qtd_call', 'Qtd entregue (CALL)', { valueFormatter: (p: any) => (p.value ? numero(p.value, 0) : p.node?.rowPinned ? '' : '—') }),
            col.moeda('preco_medio_call', 'Preço médio saída'),
            col.texto('aberto', 'Ciclo em aberto (PUT / CALL)', { valueGetter: (p: any) => (p.node?.rowPinned ? '' : `${moeda(p.data?.aberto_put)} / ${moeda(p.data?.aberto_call)}`) }),
          ]} />
      </Secao>
    </Stack>
  )
}

// ---------- Recompras importadas sem nova venda (descontadas da próxima venda) ----------

type Recompra = { id: number; ativo: string; tipo_opcao: string; ticker_opcao: string; quantidade: number; valor: number; data: string }

function RecomprasPendentes() {
  const q = useQuery({ queryKey: ['wheel-recompras'], queryFn: () => api.get<Recompra[]>('/wheel/recompras-pendentes') })
  const { executar } = useAcao()
  if (!q.data?.length) return null
  function descartar(r: Recompra) {
    modals.openConfirmModal({
      title: 'Descartar recompra pendente?',
      children: <Text size="sm">O custo de {moeda(r.valor)} da recompra de {r.ticker_opcao} não será descontado de nenhuma venda. Continuar?</Text>,
      labels: { confirm: 'Descartar', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.delete(`/wheel/recompras-pendentes/${r.id}`), { recarregar: ['wheel-recompras'] }),
    })
  }
  return (
    <Nota cor="yellow" titulo="Recompras aguardando a próxima venda">
      <Text size="sm" mb={4}>Estas recompras vieram de notas sem nova venda do mesmo ativo/tipo. O custo será descontado da próxima venda importada (a opção antiga não muda).</Text>
      <Stack gap={2}>
        {q.data.map((r) => (
          <Group key={r.id} gap="xs">
            <Text size="sm">{data(r.data)} · {r.tipo_opcao} {r.ticker_opcao} · {r.ativo} · {r.quantidade} un. · <b>{moeda(r.valor)}</b></Text>
            <Tooltip label="Descartar"><ActionIcon size="sm" variant="subtle" color="red" onClick={() => descartar(r)}><IconX size={14} /></ActionIcon></Tooltip>
          </Group>
        ))}
      </Stack>
    </Nota>
  )
}
