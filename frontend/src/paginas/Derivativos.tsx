// Derivativos: posição real em opções (agrupada por ativo), ajustes e importação de notas de corretagem.
import { useEffect, useRef, useState } from 'react'
import {
  Button, Group, Stack, Text, TextInput, NumberInput, SegmentedControl, Modal, Checkbox, Radio, Select, Alert,
  List, Badge, FileButton, Divider,
} from '@mantine/core'
import { modals } from '@mantine/modals'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconFileImport, IconPlus, IconTrash, IconAlertTriangle } from '@tabler/icons-react'
import { api, useAcao, avisarErro } from '../api'
import { Pagina, Secao, Nota, Carregando, ErroCarregar } from '../componentes/Layout'
import { Tabela, col, celula } from '../componentes/Tabela'
import { moeda, data, lerNumero } from '../formatacao'

type Opcao = { ticker: string; ativo_base: string; tipo_opcao: string; quantidade: number; data_vencimento: string | null; strike?: number }
type Dados = { opcoes: Opcao[]; removidas_vencidas: Opcao[]; classes: { id: number; nome: string }[] }

export default function Derivativos() {
  const q = useQuery({ queryKey: ['derivativos'], queryFn: () => api.get<Dados>('/derivativos') })
  const { executar } = useAcao()
  const [ticker, setTicker] = useState('')
  const [qtd, setQtd] = useState<string | number>('')
  const [operacao, setOperacao] = useState('Compra')
  const [selecionada, setSelecionada] = useState<Opcao | null>(null)
  const [arquivos, setArquivos] = useState<File[]>([])
  const resetar = useRef<() => void>(null)

  if (q.error) return <ErroCarregar erro={q.error} />
  const d = q.data
  if (!d) return <Carregando />
  const recarregar = ['derivativos', 'saldo', 'meus-ativos', 'dashboard', 'wheel', 'wheel-recompras']

  async function ajustar() {
    const ok = await executar(() => api.post('/derivativos/ajustar', { ticker, quantidade: Number(qtd), operacao }), { recarregar })
    if (ok) { setTicker(''); setQtd('') }
  }

  function remover() {
    if (!selecionada) return
    modals.openConfirmModal({
      title: 'Remover opção', children: <Text size="sm">Remover completamente {selecionada.ticker} da carteira real?</Text>,
      labels: { confirm: 'Remover', cancel: 'Cancelar' }, confirmProps: { color: 'red' },
      onConfirm: () => executar(() => api.delete(`/derivativos/${selecionada.ticker}`), { recarregar }).then(() => setSelecionada(null)),
    })
  }

  function editar(o: Opcao, valor: unknown) {
    const n = Math.trunc(Number(String(valor).replace(',', '.')))
    if (!Number.isFinite(n)) return avisarErro('Informe um número inteiro (ex: 1500 ou -1500).')
    const gravar = () => executar(() => api.put(`/derivativos/${o.ticker}/quantidade`, { quantidade: n }), { recarregar })
    if (n === 0) {
      modals.openConfirmModal({ title: 'Remover opção?', children: <Text size="sm">Quantidade 0 remove {o.ticker} da carteira real. Continuar?</Text>,
        labels: { confirm: 'Remover', cancel: 'Cancelar' }, onConfirm: gravar, onCancel: () => q.refetch() })
    } else gravar()
  }

  const linhas = [...d.opcoes].sort((a, b) => (a.ativo_base + a.ticker).localeCompare(b.ativo_base + b.ticker))
  const ativos = new Set(linhas.map((o) => o.ativo_base)).size

  return (
    <Pagina titulo="Posição em Opções — Carteira Real"
      subtitulo="Ao importar uma nota, ações/FIIs/ETFs à vista encontrados nela também entram em Meus Ativos."
      acoes={<FileButton resetRef={resetar} onChange={(fs) => { setArquivos(fs); resetar.current?.() }} accept="application/pdf" multiple>
        {(props) => <Button {...props} leftSection={<IconFileImport size={16} />}>Importar nota(s)</Button>}
      </FileButton>}>
      {d.removidas_vencidas.length > 0 && (
        <Nota cor="yellow" titulo="Retiradas automaticamente por vencimento">
          {d.removidas_vencidas.map((r) => `${r.ticker} (${r.quantidade}, venc. ${data(r.data_vencimento)})`).join(', ')}
        </Nota>
      )}
      <Secao titulo="Adicionar ou ajustar manualmente">
        <Group align="flex-end">
          <TextInput label="Ticker da opção" value={ticker} onChange={(e) => setTicker(e.currentTarget.value.toUpperCase())} w={170} />
          <NumberInput label="Quantidade" value={qtd} onChange={setQtd} allowDecimal={false} min={1} thousandSeparator="." decimalSeparator="," w={130} hideControls />
          <SegmentedControl data={['Compra', 'Venda']} value={operacao} onChange={setOperacao} color={operacao === 'Compra' ? 'green' : 'red'} />
          <Button leftSection={<IconPlus size={16} />} onClick={ajustar}>Adicionar / ajustar</Button>
        </Group>
      </Secao>
      <Secao titulo={`Posição · ${linhas.length} opção(ões) em ${ativos} ativo(s)`} descricao="Dê dois cliques na quantidade para editar (ex: trocar 1500 por -1500)."
        acoes={<Button variant="default" color="red" size="sm" leftSection={<IconTrash size={16} />} disabled={!selecionada} onClick={remover}>Remover selecionada</Button>}>
        <Tabela<Opcao> linhas={linhas} maxLinhasAuto={20} selecao="uma" idDaLinha={(o) => o.ticker} aoSelecionar={(ls) => setSelecionada(ls[0] ?? null)}
          aoEditar={(o, _c, v) => editar(o, v)} vazio="Nenhuma opção na carteira real."
          colunas={[
            col.texto('ativo_base', 'Ativo', { width: 110, cellStyle: { fontWeight: 600 } }),
            col.texto('ticker', 'Opção', { width: 150 }),
            col.centro('tipo_opcao', 'Tipo'),
            col.inteiro('quantidade', 'Quantidade (editável)', { editable: true, valueParser: (p: any) => p.newValue, cellStyle: celula((p) => (p.value > 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)')) }),
            col.data('data_vencimento', 'Vencimento'),
          ]} />
      </Secao>
      {arquivos.length > 0 && (
        <ImportarNotas arquivos={arquivos} classes={d.classes} aoTerminar={() => { setArquivos([]); q.refetch() }} recarregar={recarregar} />
      )}
    </Pagina>
  )
}

// ---------- Importação de notas: analisa cada PDF e mostra uma revisão única por nota ----------

type Analise = {
  nome: string; situacao: 'revisar' | 'ja_importada' | 'sem_operacoes'; mensagem?: string; id?: string
  numero_nota: string | null; data_pregao: string | null; previa: boolean
  operacoes?: { opcoes: string[]; acoes: string[] }; exercicios_nota?: string[]
  liquido?: { valor: number; estimado: boolean }
  previas_casadas?: { numero_nota: string; data_pregao: string | null; data_importacao: string; qtd_operacoes: number }[]
  saldo_antigo?: { id: number; data: string; descricao: string; valor: number }[]
  extras_se_so_saldo?: { opcoes: string[]; acoes: string[] } | null
  exercicios_abertos?: { id: number; texto: string; ativo: string }[]
  tickers_novos?: string[]
  wheel?: PropostaWheel[]; wheel_extras?: PropostaWheel[] | null; wheel_avisos?: string[]
}
type PropostaWheel = {
  ativo: string; tipo_opcao: string; ticker_opcao: string; vencimento: string; quantidade: number
  valor_venda: number; custo_recompra: number; premio_total: number; premio: number; rolagem_de: string[]; strike: number | null
}
type AjusteWheel = { incluir: boolean; strike: string | number; premio: string | number }

export function ImportarNotas({ arquivos, classes, aoTerminar, recarregar }: {
  arquivos: File[]; classes: { id: number; nome: string }[]; aoTerminar: () => void; recarregar: string[]
}) {
  const qc = useQueryClient()
  const [indice, setIndice] = useState(0)
  const [analise, setAnalise] = useState<Analise | null>(null)
  const [resumo, setResumo] = useState<{ nome: string; texto: string; ok: boolean }[]>([])
  const [ocupado, setOcupado] = useState(false)
  const carregando = useRef(-1)

  const arquivo = arquivos[indice]
  useEffect(() => {
    if (!arquivo || carregando.current === indice) return
    carregando.current = indice
    const form = new FormData()
    form.append('arquivo', arquivo)
    api.enviar<Analise>('/derivativos/nota/analisar', form).then((a) => {
      if (a.situacao !== 'revisar') { registrar(a.nome, a.mensagem ?? '', false); avancar() } else setAnalise(a)
    }).catch((e) => { registrar(arquivo.name, e.message, false); avancar() })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [indice, arquivo])

  function registrar(nome: string, texto: string, ok: boolean) { setResumo((r) => [...r, { nome, texto, ok }]) }
  function avancar() { setAnalise(null); setIndice((i) => i + 1) }

  async function confirmar(decisoes: Record<string, unknown>) {
    if (!analise?.id) return
    setOcupado(true)
    try {
      const r = await api.post<{ mensagem: string }>(`/derivativos/nota/${analise.id}/confirmar`, decisoes)
      registrar(analise.nome, r.mensagem, true)
      for (const k of recarregar) qc.invalidateQueries({ queryKey: [k] })
    } catch (e) {
      registrar(analise.nome, e instanceof Error ? e.message : String(e), false)
    } finally {
      setOcupado(false)
      avancar()
    }
  }

  const terminou = indice >= arquivos.length
  return (
    <>
      {analise && <RevisaoNota analise={analise} classes={classes} ocupado={ocupado} prefixo={arquivos.length > 1 ? `(${indice + 1} de ${arquivos.length}) ` : ''}
        aoConfirmar={confirmar} aoCancelar={() => { registrar(analise.nome, 'Cancelada — nada foi alterado.', false); avancar() }} />}
      {!analise && !terminou && <Modal opened onClose={() => undefined} withCloseButton={false} centered><Carregando texto={`Lendo ${arquivo?.name}...`} /></Modal>}
      {terminou && (
        <Modal opened onClose={aoTerminar} title={<Text fw={700}>Importação concluída</Text>} size="lg" centered>
          <Stack>
            {resumo.map((r, i) => (
              <Alert key={i} color={r.ok ? 'green' : 'yellow'} variant="light" title={r.nome}><Text size="sm">{r.texto}</Text></Alert>
            ))}
            <Group justify="flex-end"><Button onClick={aoTerminar}>OK</Button></Group>
          </Stack>
        </Modal>
      )}
    </>
  )
}

function RevisaoNota({ analise: a, classes, ocupado, prefixo, aoConfirmar, aoCancelar }: {
  analise: Analise; classes: { id: number; nome: string }[]; ocupado: boolean; prefixo: string
  aoConfirmar: (d: Record<string, unknown>) => void; aoCancelar: () => void
}) {
  const temPrevias = (a.previas_casadas?.length ?? 0) > 0
  const temAntigo = (a.saldo_antigo?.length ?? 0) > 0
  const [previas, setPrevias] = useState<string[]>(a.previas_casadas?.map((p) => p.numero_nota) ?? [])
  const [antigo, setAntigo] = useState<number[]>([])
  const [modo, setModo] = useState(temPrevias ? 'so_saldo' : 'lancar_tudo')
  const [classesNovos, setClassesNovos] = useState<Record<string, string | null>>(Object.fromEntries((a.tickers_novos ?? []).map((t) => [t, String(classes[0]?.id ?? '')])))
  const [valor, setValor] = useState<string | number>(a.liquido?.valor ?? 0)
  const [lancarSaldo, setLancarSaldo] = useState(true)
  const [marcarEx, setMarcarEx] = useState(true)
  const ops = modo === 'so_saldo' && temPrevias ? a.extras_se_so_saldo : a.operacoes
  const liquido = a.liquido!
  const wheel = (modo === 'so_saldo' && temPrevias ? a.wheel_extras : a.wheel) ?? []
  const [wheelAj, setWheelAj] = useState<Record<string, AjusteWheel>>(() => Object.fromEntries(
    [...(a.wheel ?? []), ...(a.wheel_extras ?? [])].map((p) => [p.ticker_opcao, { incluir: true, strike: p.strike ?? '', premio: p.premio }])))
  const [pedirStrikes, setPedirStrikes] = useState<PropostaWheel[] | null>(null)
  const ajustar = (t: string, campos: Partial<AjusteWheel>) => setWheelAj((w) => ({ ...w, [t]: { ...w[t], ...campos } }))
  const semStrike = wheel.filter((p) => wheelAj[p.ticker_opcao]?.incluir && !((lerNumero(wheelAj[p.ticker_opcao].strike) ?? 0) > 0))

  function enviar() {
    if (semStrike.length) return setPedirStrikes(semStrike)
    if (wheel.some((p) => wheelAj[p.ticker_opcao]?.incluir && lerNumero(wheelAj[p.ticker_opcao].premio) === null))
      return avisarErro('Informe o prêmio unitário das opções que entram na Wheel.')
    aoConfirmar({
      previas, saldo_antigo: antigo, modo,
      classes: Object.fromEntries(Object.entries(classesNovos).map(([t, v]) => [t, v ? Number(v) : null])),
      valor_saldo: liquido.estimado ? (lancarSaldo ? Number(valor) : null) : null,
      marcar_exercicios: marcarEx,
      wheel: Object.fromEntries(wheel.map((p) => {
        const w = wheelAj[p.ticker_opcao]
        return [p.ticker_opcao, { incluir: w.incluir, strike: lerNumero(w.strike), premio: lerNumero(w.premio) }]
      })),
    })
  }

  return (
    <Modal opened onClose={aoCancelar} size="xl" centered closeOnClickOutside={false}
      title={<Text fw={700}>{prefixo}{a.numero_nota ? `Nota nº ${a.numero_nota}` : 'Nota PRÉVIA'} — {a.data_pregao ?? 'data não identificada'}</Text>}>
      <Stack>
        <Text size="sm" c="dimmed">{a.nome}</Text>

        {(temPrevias || temAntigo) && (
          <Secao titulo="Prévias já lançadas no saldo" descricao="Marque os lançamentos de nota prévia que esta nota definitiva substitui: eles saem e o valor real desta nota entra no lugar.">
            <Stack gap={6}>
              {a.previas_casadas?.map((p) => (
                <Checkbox key={p.numero_nota} checked={previas.includes(p.numero_nota)} label={`Prévia importada em ${p.data_importacao} — pregão ${p.data_pregao ?? '?'} — ${p.qtd_operacoes} operação(ões) (mesmas operações)`}
                  onChange={(e) => setPrevias(e.currentTarget.checked ? [...previas, p.numero_nota] : previas.filter((x) => x !== p.numero_nota))} />
              ))}
              {a.saldo_antigo?.map((m) => (
                <Checkbox key={m.id} checked={antigo.includes(m.id)} label={`${data(m.data)} — ${m.descricao} — ${moeda(m.valor)} (prévia antiga, sem identificação das operações)`}
                  onChange={(e) => setAntigo(e.currentTarget.checked ? [...antigo, m.id] : antigo.filter((x) => x !== m.id))} />
              ))}
              <Divider my={4} />
              <Radio.Group value={modo} onChange={setModo}>
                <Stack gap={4}>
                  <Radio value="so_saldo" label="As operações já estão na carteira (vieram das prévias) — só corrigir o saldo" />
                  <Radio value="lancar_tudo" label="Lançar as operações na carteira também" />
                </Stack>
              </Radio.Group>
            </Stack>
          </Secao>
        )}

        <Secao titulo={modo === 'so_saldo' && temPrevias ? 'Operações que não estavam nas prévias (serão lançadas)' : 'Operações identificadas'}>
          {ops && (ops.opcoes.length || ops.acoes.length) ? (
            <Stack gap="xs">
              {ops.opcoes.length > 0 && <><Badge variant="light">Opções</Badge><List size="sm">{ops.opcoes.map((o, i) => <List.Item key={i}>{o}</List.Item>)}</List></>}
              {ops.acoes.length > 0 && <><Badge variant="light" color="blue">Ações / FIIs / ETFs</Badge><List size="sm">{ops.acoes.map((o, i) => <List.Item key={i}>{o}</List.Item>)}</List></>}
            </Stack>
          ) : <Text size="sm" c="dimmed">Nenhuma operação a lançar.</Text>}
          {(a.exercicios_nota?.length ?? 0) > 0 && (
            <><Badge variant="light" color="orange" mt="sm">Exercícios (conferidos com o Controle Wheel)</Badge>
              <List size="sm">{a.exercicios_nota!.map((o, i) => <List.Item key={i}>{o}</List.Item>)}</List></>
          )}
        </Secao>

        {(wheel.length > 0 || (a.wheel_avisos?.length ?? 0) > 0) && (
          <Secao titulo="Controle Wheel"
            descricao="Opções vendidas de ativos da Wheel entram automaticamente. Rolagem (recompra + nova venda do mesmo ativo e tipo, com qualquer strike): prêmio = venda − recompra, podendo ser negativo. Strike real buscado no Opções.net.">
            <Stack gap="sm">
              {wheel.map((p) => {
                const w = wheelAj[p.ticker_opcao]
                const premioN = lerNumero(w.premio)
                const total = premioN !== null ? premioN * p.quantidade : null
                return (
                  <Group key={p.ticker_opcao} align="flex-end" wrap="nowrap" gap="sm">
                    <Checkbox checked={w.incluir} onChange={(e) => ajustar(p.ticker_opcao, { incluir: e.currentTarget.checked })} mb={8} />
                    <Stack gap={0} style={{ flex: 1, opacity: w.incluir ? 1 : 0.5 }}>
                      <Text size="sm" fw={600}>{p.tipo_opcao} {p.ticker_opcao} · {p.ativo} · {p.vencimento} · {p.quantidade} un.</Text>
                      <Text size="xs" c="dimmed">
                        {p.rolagem_de.length
                          ? <>Rolagem de {p.rolagem_de.join(', ')}: venda {moeda(p.valor_venda)} − recompra {moeda(p.custo_recompra)}</>
                          : <>Venda: {moeda(p.valor_venda)}</>}
                        {total !== null && <> → <b style={{ color: total < 0 ? 'var(--cor-negativo)' : 'var(--cor-positivo)' }}>{moeda(total)}</b></>}
                      </Text>
                    </Stack>
                    <NumberInput label="Strike" value={w.strike} onChange={(v) => ajustar(p.ticker_opcao, { strike: v })} disabled={!w.incluir}
                      decimalSeparator="," decimalScale={2} min={0} w={100} hideControls error={w.incluir && !((lerNumero(w.strike) ?? 0) > 0) ? 'informe' : undefined} />
                    <NumberInput label="Prêmio unit." value={w.premio} onChange={(v) => ajustar(p.ticker_opcao, { premio: v })} disabled={!w.incluir}
                      decimalSeparator="," decimalScale={4} w={110} hideControls />
                  </Group>
                )
              })}
              {a.wheel_avisos?.map((t, i) => <Text key={i} size="xs" c="var(--cor-alerta)">{t}</Text>)}
            </Stack>
          </Secao>
        )}

        {(a.tickers_novos?.length ?? 0) > 0 && (
          <Secao titulo="Ativos ainda não cadastrados" descricao="Escolha a classe para cadastrá-los agora, ou deixe em branco para pular o ticker.">
            <Stack gap="xs">
              {a.tickers_novos!.map((t) => (
                <Group key={t}><Text fw={600} w={90}>{t}</Text>
                  <Select data={classes.map((c) => ({ value: String(c.id), label: c.nome }))} value={classesNovos[t]} placeholder="Pular este ticker" clearable
                    onChange={(v) => setClassesNovos({ ...classesNovos, [t]: v })} w={220} />
                </Group>
              ))}
            </Stack>
          </Secao>
        )}

        {(a.exercicios_abertos?.length ?? 0) > 0 && (
          <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} title="Exercícios de opções ainda abertas no Controle Wheel">
            <List size="sm" mb="xs">{a.exercicios_abertos!.map((e) => <List.Item key={e.id}>{e.texto}</List.Item>)}</List>
            <Checkbox checked={marcarEx} onChange={(e) => setMarcarEx(e.currentTarget.checked)} label="Marcar como exercidas agora (o lote entra em Meus Ativos com o preço já descontado dos prêmios)" />
          </Alert>
        )}

        <Secao titulo="Saldo da corretora">
          {liquido.estimado ? (
            <Stack gap="xs">
              <Text size="sm" c="dimmed">Não encontrei o valor “Líquido para” nesta nota (comum em notas prévias). O valor abaixo é a soma das operações (vendas − compras), sem taxas. Corrija se souber o valor exato (negativo = saída de dinheiro).</Text>
              <Group align="flex-end">
                <NumberInput label="Valor a lançar" value={valor} onChange={setValor} decimalSeparator="," thousandSeparator="." decimalScale={2} prefix="R$ " w={200} disabled={!lancarSaldo} />
                <Checkbox label="Lançar no saldo" checked={lancarSaldo} onChange={(e) => setLancarSaldo(e.currentTarget.checked)} mb={8} />
              </Group>
            </Stack>
          ) : (
            <Text>Líquido da nota (já com taxas): <b style={{ color: liquido.valor >= 0 ? 'var(--cor-positivo)' : 'var(--cor-negativo)' }}>{liquido.valor >= 0 ? '+' : '−'} {moeda(Math.abs(liquido.valor))}</b></Text>
          )}
        </Secao>

        <Group justify="flex-end">
          <Button variant="default" onClick={aoCancelar} disabled={ocupado}>Cancelar esta nota</Button>
          <Button loading={ocupado} onClick={enviar}>Confirmar e salvar na carteira real</Button>
        </Group>
      </Stack>

      <Modal opened={!!pedirStrikes} onClose={() => setPedirStrikes(null)} centered size="md" title={<Text fw={700}>Informe o strike</Text>}>
        <Stack>
          <Text size="sm" c="dimmed">Não consegui confirmar no Opções.net o strike destas opções (com vencimento batendo com a nota). Informe o strike real — o número do ticker nem sempre é o strike.</Text>
          {pedirStrikes?.map((p, i) => (
            <NumberInput key={p.ticker_opcao} data-autofocus={i === 0 || undefined} label={`${p.tipo_opcao} ${p.ticker_opcao} · ${p.ativo} · ${p.vencimento}`}
              value={wheelAj[p.ticker_opcao].strike} onChange={(v) => ajustar(p.ticker_opcao, { strike: v })}
              decimalSeparator="," decimalScale={2} min={0} hideControls />
          ))}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPedirStrikes(null)}>Voltar</Button>
            <Button disabled={semStrike.length > 0} onClick={() => { setPedirStrikes(null); enviar() }}>Continuar</Button>
          </Group>
        </Stack>
      </Modal>
    </Modal>
  )
}

