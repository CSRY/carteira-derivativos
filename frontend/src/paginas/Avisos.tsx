// Avisos do dia: gastos vencendo, opções do Wheel e da carteira vencendo, data com próxima.
import { Modal, Stack, Text, Button, Group, Badge, Card } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { IconCheck } from '@tabler/icons-react'
import { api } from '../api'
import { Tabela, col } from '../componentes/Tabela'
import { Carregando } from '../componentes/Layout'
import { moeda, numero, data } from '../formatacao'
import type { IdPagina } from '../paginas'

type Alertas = {
  gastos: any[]; wheel: any[]; opcoes: any[]; proventos: any[]; dias_wheel: number; dias_data_com: number
}

export function Avisos({ aberto, aoFechar, irPara }: { aberto: boolean; aoFechar: () => void; irPara: (id: IdPagina) => void }) {
  const q = useQuery({ queryKey: ['alertas', aberto], queryFn: () => api.get<Alertas>('/alertas?marcar=true'), enabled: aberto })
  const a = q.data
  const abrir = (id: IdPagina) => { aoFechar(); irPara(id) }

  return (
    <Modal opened={aberto} onClose={aoFechar} title={<Text fw={700} size="lg">Avisos do dia</Text>} size="xl" centered>
      {!a ? <Carregando /> : (
        <Stack gap="md">
          <Bloco titulo="Gastos vencidos ou vencendo hoje/amanhã" qtd={a.gastos.length} cor="red"
            extra={a.gastos.length ? moeda(a.gastos.filter((g) => !g.aporte).reduce((s, g) => s + g.valor, 0)) + ' (sem aportes)' : undefined}
            vazio="Nenhum gasto pendente para hoje/amanhã." botao="Abrir Gastos" aoAbrir={() => abrir('gastos')}>
            <Tabela linhas={a.gastos.map((g) => ({ ...g, cor: g.situacao === 'vencido' ? 'negativo' : g.situacao === 'hoje' ? 'alerta' : undefined }))}
              maxLinhasAuto={5} colunas={[
                col.data('data_vencimento', 'Vencimento'), col.centro('situacao', 'Situação'),
                col.texto('descricao', 'Descrição', { flex: 1 }), col.texto('categoria', 'Categoria'), col.moeda('valor', 'Valor'),
              ]} />
          </Bloco>
          <Bloco titulo={`Opções do Wheel vencendo nos próximos ${a.dias_wheel} dias`} qtd={a.wheel.length} cor="orange"
            vazio="Nenhuma opção do Wheel vencendo nesta semana." botao="Abrir Controle Wheel" aoAbrir={() => abrir('wheel')}>
            <Tabela linhas={a.wheel.map((o) => ({ ...o, se_exercida: (o.tipo_opcao === 'PUT' ? -1 : 1) * o.strike * o.quantidade }))}
              maxLinhasAuto={5} colunas={[
                col.data('data_vencimento', 'Vencimento'), col.centro('tipo_opcao', 'Tipo'), col.centro('ativo', 'Ativo'),
                col.centro('ticker_opcao', 'Opção'), col.numero('strike', 'Strike'), col.inteiro('quantidade', 'Qtd.'),
                col.moeda('se_exercida', 'Se exercida'),
              ]} />
          </Bloco>
          <Bloco titulo={`Opções da carteira (Derivativos) vencendo nos próximos ${a.dias_wheel} dias`} qtd={a.opcoes.length} cor="blue"
            vazio="Nenhuma opção da carteira vencendo nesta semana." botao="Abrir Derivativos" aoAbrir={() => abrir('derivativos')}>
            <Tabela linhas={a.opcoes} maxLinhasAuto={5} colunas={[
              col.data('data_vencimento', 'Vencimento'), col.centro('ticker', 'Opção'), col.centro('ativo_base', 'Ativo'),
              col.centro('tipo_opcao', 'Tipo'), col.numero('strike', 'Strike'), col.inteiro('quantidade', 'Qtd. (− vendida)'),
            ]} />
          </Bloco>
          {a.proventos.length > 0 && (
            <Bloco titulo={`Data com nos próximos ${a.dias_data_com} dias — não venda antes para receber`} qtd={a.proventos.length}
              cor="green" vazio="" botao="Abrir Dividendos" aoAbrir={() => abrir('dividendos')}>
              <Stack gap={4}>
                {a.proventos.map((p, i) => (
                  <Text size="sm" key={i}>
                    <b>{p.ticker}</b>: {p.tipo} de {numero(p.valor, 4)}/cota — data com {data(p.data_com)}, paga em {data(p.pagamento)} (≈ {moeda(p.total)} pela sua posição)
                  </Text>
                ))}
              </Stack>
            </Bloco>
          )}
          <Group justify="flex-end"><Button onClick={aoFechar}>OK</Button></Group>
        </Stack>
      )}
    </Modal>
  )
}

function Bloco({ titulo, qtd, cor, extra, vazio, botao, aoAbrir, children }: {
  titulo: string; qtd: number; cor: string; extra?: string; vazio: string; botao: string; aoAbrir: () => void
  children: React.ReactNode
}) {
  return (
    <Card padding="md">
      <Group justify="space-between" mb="xs">
        <Group gap="xs">
          <Text fw={600}>{titulo}</Text>
          <Badge color={qtd ? cor : 'gray'} variant="light">{qtd}</Badge>
          {extra && <Text size="sm" c="dimmed">{extra}</Text>}
        </Group>
        {qtd > 0 && <Button variant="subtle" size="xs" onClick={aoAbrir}>{botao}</Button>}
      </Group>
      {qtd ? children : <Group gap={6}><IconCheck size={16} color="var(--cor-positivo)" /><Text size="sm" c="dimmed">{vazio}</Text></Group>}
    </Card>
  )
}
