// Planejamento de rolagem: linha do tempo das semanas de vencimento e o plano de cada rolagem (W → W seguinte).
import { useState } from 'react'
import { Button, Group, Stack, Text, TextInput, NumberInput, Select, Modal, Card, ActionIcon, Textarea, Badge, Tooltip } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconChevronLeft, IconChevronRight, IconRefresh, IconArrowRight, IconPlus, IconTrash, IconDeviceFloppy } from '@tabler/icons-react'
import { api, useAcao, avisarErro, avisarFimTarefa, useTarefa } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar, CartaoValor, Grade } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { moeda, data, lerNumero, MESES } from '../formatacao'

type Venc = { semana: string; data_iso: string; dias_uteis?: number | null; sintetica?: number | boolean; proximo_mes?: boolean }
type OpPlano = { id: number; tipo: string; ticker: string; quantidade: number; valor: number | null; total: number | null; data_origem?: string }
type Dados = { semanas: Venc[]; operacoes: OpPlano[]; total_pagar: number; total_receber: number; saldo: number; busca: { estado: string; segundos: number; resultado?: { mensagem: string } } | null }
type Rolagem = { id: number; observacoes: string; compras: OpPlano[]; vendas: OpPlano[]; resumo: { total_receber: number; total_pagar: number; saldo_liquido: number } }

export default function Planejamento() {
  const hoje = new Date()
  const [ano, setAno] = useState(hoje.getFullYear())
  const [mes, setMes] = useState(hoje.getMonth() + 1)
  const [rolagem, setRolagem] = useState<{ origem: Venc; destino: Venc } | null>(null)
  const q = useQuery({ queryKey: ['planejamento', ano, mes], queryFn: () => api.get<Dados>(`/planejamento?ano=${ano}&mes=${mes}`) })
  const qc = useQueryClient()
  const busca = useTarefa((t) => { avisarFimTarefa(t, 'Semanas atualizadas'); qc.invalidateQueries({ queryKey: ['planejamento'] }); qc.invalidateQueries({ queryKey: ['wheel'] }) })

  function moverMes(delta: number) {
    let m = mes + delta, a = ano
    if (m < 1) { m = 12; a-- } else if (m > 12) { m = 1; a++ }
    setMes(m); setAno(a)
  }

  async function buscar() {
    try { busca.acompanhar(await api.post('/planejamento/buscar-semanas')) } catch (e) { avisarErro(e) }
  }

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  const totais = d && d.operacoes.length ? [
    { ticker: 'Total a pagar (compras)', total: d.total_pagar },
    { ticker: 'Total a receber (vendas)', total: d.total_receber },
    { ticker: 'Saldo líquido estimado', total: d.saldo },
  ] : undefined

  return (
    <Pagina titulo="Planejamento de Rolagem de Opções"
      subtitulo="As semanas (W1–W5) e datas de vencimento vêm do Opções.net (grade de BOVA11). Clique na seta entre duas semanas para planejar a rolagem: o que comprar, o que vender/zerar e o seu raciocínio. A última seta leva ao W1 do mês seguinte."
      acoes={<Button leftSection={<IconRefresh size={16} />} loading={busca.rodando} onClick={buscar}>Buscar semanas (Opções.net)</Button>}>
      <Group gap="xs">
        <ActionIcon variant="default" size="lg" onClick={() => moverMes(-1)}><IconChevronLeft size={18} /></ActionIcon>
        <Select data={MESES.map((m, i) => ({ value: String(i + 1), label: m }))} value={String(mes)} onChange={(v) => v && setMes(Number(v))} w={140} allowDeselect={false} />
        <NumberInput value={ano} onChange={(v) => Number(v) > 1999 && setAno(Number(v))} w={90} min={2000} max={2100} />
        <ActionIcon variant="default" size="lg" onClick={() => moverMes(1)}><IconChevronRight size={18} /></ActionIcon>
        {d?.busca && d.busca.estado === 'concluida' && <Text size="xs" c="dimmed" ml="md">Última busca nesta sessão: {d.busca.resultado?.mensagem}</Text>}
      </Group>
      {busca.rodando && <Nota titulo="Buscando semanas">{busca.tarefa?.progresso || 'Aguarde...'}</Nota>}
      {!d ? <Carregando /> : (
        <>
          <Secao titulo="Semanas de vencimento">
            {d.semanas.length === 0
              ? <Text c="dimmed" ta="center" py="lg">Nenhum vencimento buscado para este mês ainda. Clique em “Buscar semanas (Opções.net)”.</Text>
              : (
                <Group gap={4} wrap="wrap">
                  {d.semanas.map((v, i) => (
                    <Group key={v.data_iso} gap={4} wrap="nowrap">
                      <Card padding="sm" w={120} style={{ textAlign: 'center', borderColor: v.sintetica ? 'var(--cor-alerta)' : v.proximo_mes ? 'var(--borda)' : 'var(--mantine-primary-color-filled)', opacity: v.proximo_mes ? 0.75 : 1 }}>
                        <Text fw={700} c={v.sintetica ? 'var(--cor-alerta)' : 'ouro'}>{v.semana}</Text>
                        <Text fw={600} size="sm">{data(v.data_iso)}</Text>
                        {v.dias_uteis != null && <Text size="xs" c="dimmed">{v.dias_uteis} d.u.</Text>}
                        {!!v.sintetica && <Text size="xs" c="var(--cor-alerta)" fs="italic">estimado: W2 + 7 dias</Text>}
                        {v.proximo_mes && <Text size="xs" c="dimmed">mês seguinte</Text>}
                      </Card>
                      {i < d.semanas.length - 1 && (
                        <Tooltip label={`Planejar rolagem ${v.semana} → ${d.semanas[i + 1].semana}`}>
                          <ActionIcon variant="light" size="xl" radius="xl" onClick={() => setRolagem({ origem: v, destino: d.semanas[i + 1] })}>
                            <IconArrowRight size={20} />
                          </ActionIcon>
                        </Tooltip>
                      )}
                    </Group>
                  ))}
                </Group>
              )}
          </Secao>
          <Grade min={210}>
            <CartaoValor rotulo="A pagar (compras)" valor={moeda(d.total_pagar)} cor="var(--cor-negativo)" />
            <CartaoValor rotulo="A receber (vendas)" valor={moeda(d.total_receber)} cor="var(--cor-positivo)" />
            <CartaoValor rotulo="Saldo líquido estimado" destaque valor={(d.saldo >= 0 ? '+' : '') + moeda(d.saldo)} cor={d.saldo >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'} />
          </Grade>
          <Secao titulo="Resumo do planejamento do mês">
            <Tabela<Record<string, any>> linhas={d.operacoes} totais={totais} vazio="Nenhuma operação planejada neste mês." maxLinhasAuto={18}
              colunas={[
                col.texto('ticker', 'Ticker', { cellStyle: { fontWeight: 600 } }),
                col.data('data_origem', 'Rolagem de'),
                col.centro('tipo', 'Operação', { cellStyle: celula((p) => (p.value === 'Compra' ? 'var(--cor-positivo)' : 'var(--cor-negativo)'), 'center') }),
                col.inteiro('quantidade', 'Quantidade'),
                col.moeda('valor', 'Valor unitário'),
                col.moeda('total', 'Total'),
              ]} />
          </Secao>
        </>
      )}
      {rolagem && <JanelaRolagem {...rolagem} aoFechar={() => setRolagem(null)} />}
    </Pagina>
  )
}

function JanelaRolagem({ origem, destino, aoFechar }: { origem: Venc; destino: Venc; aoFechar: () => void }) {
  const qc = useQueryClient()
  const chave = ['rolagem', origem.data_iso, destino.data_iso]
  const q = useQuery({ queryKey: chave, queryFn: () => api.get<Rolagem>(`/planejamento/rolagem?origem=${origem.data_iso}&destino=${destino.data_iso}`) })
  const { executar, ocupado } = useAcao()
  const [obs, setObs] = useState<string | null>(null)
  const r = q.data

  async function alterar(acao: () => Promise<Rolagem>) {
    const novo = await executar(acao, { recarregar: ['planejamento'] })
    if (novo) qc.setQueryData(chave, novo)
    return !!novo
  }

  return (
    <Modal opened onClose={aoFechar} size="xl" centered
      title={<Text fw={700}>Rolagem: {origem.semana} ({data(origem.data_iso)}) → {destino.semana} ({data(destino.data_iso)})</Text>}>
      {!r ? <Carregando /> : (
        <Stack>
          <BlocoOperacoes tipo="Compra" titulo="Comprar" linhas={r.compras} rotuloTotal="Total a pagar"
            aoIncluir={(o) => alterar(() => api.post(`/planejamento/rolagem/${r.id}/operacoes`, { ...o, tipo: 'Compra' }))}
            aoRemover={(id) => alterar(() => api.delete(`/planejamento/rolagem/${r.id}/operacoes/${id}`))} />
          <BlocoOperacoes tipo="Venda" titulo="Vender / zerar" linhas={r.vendas} rotuloTotal="Total a receber"
            aoIncluir={(o) => alterar(() => api.post(`/planejamento/rolagem/${r.id}/operacoes`, { ...o, tipo: 'Venda' }))}
            aoRemover={(id) => alterar(() => api.delete(`/planejamento/rolagem/${r.id}/operacoes/${id}`))} />
          <Textarea label="Observações / raciocínio" autosize minRows={3} value={obs ?? r.observacoes} onChange={(e) => setObs(e.currentTarget.value)} />
          <Group justify="space-between" align="flex-end">
            <Group gap="xl">
              <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>A receber</Text><Text fw={700}>{moeda(r.resumo.total_receber)}</Text></div>
              <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>A pagar</Text><Text fw={700}>{moeda(r.resumo.total_pagar)}</Text></div>
              <div><Text size="xs" c="dimmed" tt="uppercase" fw={600}>Saldo líquido estimado</Text>
                <Text fw={700} size="lg" c={r.resumo.saldo_liquido >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)'}>{(r.resumo.saldo_liquido >= 0 ? '+' : '') + moeda(r.resumo.saldo_liquido)}</Text></div>
            </Group>
            <Button leftSection={<IconDeviceFloppy size={16} />} loading={ocupado} disabled={obs === null}
              onClick={() => executar(() => api.put(`/planejamento/rolagem/${r.id}/observacoes`, { observacoes: obs ?? '' }), { ok: 'Rolagem salva.' }).then(() => setObs(null))}>
              Salvar observações
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  )
}

function BlocoOperacoes({ tipo, titulo, linhas, rotuloTotal, aoIncluir, aoRemover }: {
  tipo: 'Compra' | 'Venda'; titulo: string; linhas: OpPlano[]; rotuloTotal: string
  aoIncluir: (o: { ticker: string; quantidade: number; valor: number | null }) => Promise<boolean>; aoRemover: (id: number) => void
}) {
  const [ticker, setTicker] = useState('')
  const [qtd, setQtd] = useState<string | number>('')
  const [valor, setValor] = useState<string | number>('')
  const [sel, setSel] = useState<OpPlano | null>(null)
  const cor = tipo === 'Compra' ? 'green' : 'red'

  async function incluir() {
    if (!ticker.trim() || !qtd) return avisarErro('Preencha ao menos o Ticker e a Quantidade.')
    if (await aoIncluir({ ticker, quantidade: Number(qtd), valor: lerNumero(valor) })) { setTicker(''); setQtd(''); setValor('') }
  }

  return (
    <Secao titulo={<Group gap="xs"><Badge color={cor} variant="dot" size="lg">{titulo}</Badge></Group>} descricao="O valor é por UNIDADE da opção — o total é calculado automaticamente."
      acoes={<Button size="xs" variant="default" color="red" leftSection={<IconTrash size={14} />} disabled={!sel} onClick={() => { if (sel) aoRemover(sel.id); setSel(null) }}>Remover</Button>}>
      <Group align="flex-end" gap="xs" mb="sm">
        <TextInput label="Ticker" value={ticker} onChange={(e) => setTicker(e.currentTarget.value.toUpperCase())} w={150} />
        <NumberInput label="Qtd." value={qtd} onChange={setQtd} allowDecimal={false} min={1} thousandSeparator="." decimalSeparator="," w={110} hideControls />
        <NumberInput label="Valor unitário (R$)" value={valor} onChange={setValor} decimalSeparator="," decimalScale={2} min={0} w={150} hideControls onKeyDown={(e) => e.key === 'Enter' && incluir()} />
        <Button color={cor} leftSection={<IconPlus size={16} />} onClick={incluir}>Adicionar</Button>
      </Group>
      <Tabela<OpPlano> linhas={linhas} maxLinhasAuto={6} selecao="uma" idDaLinha={(o) => String(o.id)} aoSelecionar={(ls) => setSel(ls[0] ?? null)} vazio="Nada planejado."
        colunas={[
          col.texto('ticker', 'Ticker', { cellStyle: { fontWeight: 600 } }),
          col.inteiro('quantidade', 'Quantidade'),
          col.moeda('valor', 'Valor unitário'),
          col.moeda('total', rotuloTotal),
        ]} />
    </Secao>
  )
}
