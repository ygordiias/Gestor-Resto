import React, { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { Bot, Loader2, Send, AlertTriangle, CheckCircle2 } from 'lucide-react';
import Layout from '../components/Layout';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Badge } from '../components/ui/badge';
import api from '../lib/api';

const INTENCOES = {
  origem_nome: 'origem do nome', ingredientes: 'ingredientes', preco: 'preço', cardapio: 'cardápio',
  horario: 'horário', recomendacao: 'recomendação', bebidas: 'bebidas', batata: 'batata', pedido: 'pedido',
  humano: 'atendente humano', reserva: 'reserva', pagamento: 'pagamento', confirmacao: 'confirmação', status_pedido: 'status do pedido', cartao: 'cartão', acolhimento: 'acolhimento', despedida: 'despedida',
  saudacao: 'saudação', lanche_nao_encontrado: 'lanche não encontrado', promocao: 'promoção', cupons: 'cupons', endereco: 'endereço', vegano: 'vegano', entrega: 'entrega', fora_do_escopo: 'fora do escopo',
};

const errorText = e => {
  const d = e?.response?.data?.detail;
  return typeof d === 'string' ? d : (e?.response ? 'Falha na operação' : 'Sem conexão com o servidor');
};

/** Lista simples com título; vazia mostra a mensagem de "tudo certo". */
export function StatusList({ title, items, empty, testId, warn }) {
  return (
    <div data-testid={testId}>
      <p className="mb-1 flex items-center gap-1 text-sm font-medium">
        {items.length && warn ? <AlertTriangle className="h-4 w-4 text-amber-500" /> : <CheckCircle2 className="h-4 w-4 text-emerald-500" />}
        {title} ({items.length})
      </p>
      {items.length ? (
        <div className="flex flex-wrap gap-1">
          {items.map(n => <Badge key={n} variant="outline">{n}</Badge>)}
        </div>
      ) : <p className="text-sm text-muted-foreground">{empty}</p>}
    </div>
  );
}

export default function BotPage() {
  const [config, setConfig] = useState(null);
  const [status, setStatus] = useState(null);
  const [saving, setSaving] = useState(false);
  const [cliente, setCliente] = useState({ nome: '', telefone: '', tratamento: '' });
  const [mensagem, setMensagem] = useState('');
  const [conversa, setConversa] = useState([]);
  const [sending, setSending] = useState(false);
  const fimRef = useRef(null);

  const carregar = useCallback(async () => {
    try {
      const [c, s] = await Promise.all([api.get('/bot/config'), api.get('/bot/status')]);
      setConfig(c.data);
      setStatus(s.data);
    } catch (e) {
      toast.error(errorText(e));
    }
  }, []);

  useEffect(() => { carregar(); }, [carregar]);
  useEffect(() => { fimRef.current?.scrollIntoView?.({ block: 'end' }); }, [conversa]);

  const salvar = async () => {
    setSaving(true);
    try {
      await api.put('/bot/config', {
        link_loja: config.link_loja || null, categorias_lanche: config.categorias_lanche, ia_ativa: config.ia_ativa,
        alta_demanda: !!config.alta_demanda,
      });
      toast.success('Configuração do bot salva');
      await carregar();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const enviar = async ev => {
    ev?.preventDefault();
    const texto = mensagem.trim();
    if (!texto || sending) return;
    setSending(true);
    setConversa(c => [...c, { de: 'cliente', texto }]);
    setMensagem('');
    try {
      const res = await api.post('/bot/conversar', {
        mensagem: texto, nome: cliente.nome || null, telefone: cliente.telefone || null,
        tratamento: cliente.tratamento || null,
      });
      setConversa(c => [...c, { de: 'bot', ...res.data }]);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSending(false);
    }
  };

  const alternarCategoria = id => setConfig(c => ({
    ...c,
    categorias_lanche: c.categorias_lanche.includes(id)
      ? c.categorias_lanche.filter(x => x !== id) : [...c.categorias_lanche, id],
  }));

  return (
    <Layout>
      <div className="space-y-4 p-2 sm:p-4" data-testid="bot-page">
        <h1 className="flex items-center gap-2 font-heading text-2xl"><Bot className="h-6 w-6" /> Bot EMAÚS</h1>
        <p className="text-sm text-muted-foreground">
          Teste do atendente virtual. O mesmo bot responde no WhatsApp quando ligado no servidor. A origem do nome dos lanches vem sempre
          da lista de referências, nunca da IA.
        </p>

        <div className="grid gap-4 lg:grid-cols-2">
          {/* ------------------------------------------------ conversa de teste */}
          <Card>
            <CardContent className="space-y-3 p-4">
              <p className="font-medium">Conversar com o bot</p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <Input placeholder="Nome (opcional)" value={cliente.nome}
                  onChange={e => setCliente(c => ({ ...c, nome: e.target.value }))} data-testid="bot-nome" />
                <Input placeholder="Telefone (opcional)" value={cliente.telefone}
                  onChange={e => setCliente(c => ({ ...c, telefone: e.target.value }))} data-testid="bot-telefone" />
                <select className="h-9 rounded-md border border-input bg-transparent px-2 text-sm"
                  value={cliente.tratamento} onChange={e => setCliente(c => ({ ...c, tratamento: e.target.value }))}
                  data-testid="bot-tratamento">
                  <option value="">Sem tratamento</option>
                  <option value="irmao">Irmão</option>
                  <option value="irma">Irmã</option>
                </select>
              </div>
              <p className="text-xs text-muted-foreground">
                Com telefone, a saudação "Paz do Senhor" sai só na 1ª mensagem do dia daquele número.
              </p>
              <div className="h-80 space-y-2 overflow-y-auto rounded-md border p-2" data-testid="bot-conversa">
                {!conversa.length && (
                  <p className="text-sm text-muted-foreground">Ex.: "por que o lanche chama Jonas?" ou "o jonas é de quê?"</p>
                )}
                {conversa.map((m, i) => (
                  <div key={i} className={m.de === 'cliente' ? 'text-right' : 'text-left'}>
                    <div className={`inline-block max-w-[85%] whitespace-pre-line rounded-lg px-3 py-2 text-sm ${m.de === 'cliente' ? 'bg-primary text-primary-foreground' : 'bg-muted'}`}>
                      {m.texto}
                    </div>
                    {m.de === 'bot' && (
                      <div className="mt-0.5 flex flex-wrap gap-1 text-xs text-muted-foreground">
                        <span>{INTENCOES[m.intencao] || m.intencao}</span>
                        {m.lanche && <span>· {m.lanche}</span>}
                        {m.ia && <span>· resposta da IA</span>}
                        {m.encaminhar_humano && <span className="font-medium text-amber-500">· passar para atendente</span>}
                      </div>
                    )}
                  </div>
                ))}
                <div ref={fimRef} />
              </div>
              <form className="flex gap-2" onSubmit={enviar}>
                <Input placeholder="Mensagem do cliente" value={mensagem} maxLength={1000}
                  onChange={e => setMensagem(e.target.value)} data-testid="bot-mensagem" />
                <Button type="submit" disabled={sending || !mensagem.trim()} data-testid="bot-enviar">
                  {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                </Button>
              </form>
            </CardContent>
          </Card>

          <div className="space-y-4">
            {/* ------------------------------------------------ referências */}
            <Card>
              <CardContent className="space-y-3 p-4">
                <p className="font-medium">Lanches sem referência no bot</p>
                {!status ? <Loader2 className="h-4 w-4 animate-spin" /> : (
                  <>
                    <StatusList title="Lanches do cardápio sem referência" items={status.lanches_sem_referencia}
                      empty="Nenhum lanche pendente nas categorias marcadas." testId="bot-sem-referencia" warn />
                    <StatusList title="Referências ainda não revisadas" items={status.referencias_nao_revisadas}
                      empty="Todas as referências foram revisadas." testId="bot-nao-revisadas" warn />
                    <StatusList title="Referências sem lanche no cardápio" items={status.referencias_fora_do_cardapio}
                      empty="Todas as referências têm lanche no cardápio." testId="bot-fora-cardapio" />
                    <p className="text-xs text-muted-foreground">
                      As referências ficam em backend/bot/referencias_cardapio.json. Para marcar uma como revisada,
                      mude "revisado" para true no arquivo.
                    </p>
                  </>
                )}
              </CardContent>
            </Card>

            {/* ------------------------------------------------ configuração */}
            <Card>
              <CardContent className="space-y-3 p-4">
                <p className="font-medium">Configuração</p>
                {!config ? <Loader2 className="h-4 w-4 animate-spin" /> : (
                  <>
                    <label className="block text-sm">
                      Link da loja online
                      <Input className="mt-1" placeholder="https://site.com.br/pedir (reservas: /reservar do mesmo site)"
                        value={config.link_loja || ''} onChange={e => setConfig(c => ({ ...c, link_loja: e.target.value }))}
                        data-testid="bot-link" />
                    </label>
                    <div>
                      <p className="text-sm">Categorias que contam como lanche</p>
                      {config.padrao && (
                        <p className="text-xs text-amber-500">Seleção automática (hambúrgueres e especiais): confira e salve.</p>
                      )}
                      <div className="mt-1 grid grid-cols-1 gap-1 sm:grid-cols-2">
                        {config.categorias.map(c => (
                          <label key={c.id} className="flex items-center gap-2 text-sm">
                            <input type="checkbox" checked={config.categorias_lanche.includes(c.id)}
                              onChange={() => alternarCategoria(c.id)} data-testid={`bot-cat-${c.id}`} />
                            {c.name}
                          </label>
                        ))}
                      </div>
                    </div>
                    <div className="rounded-md border p-3">
                      <label className="flex items-center gap-2 text-sm font-medium">
                        <input type="checkbox" checked={!!config.alta_demanda}
                          onChange={e => setConfig(c => ({ ...c, alta_demanda: e.target.checked }))}
                          data-testid="bot-alta-demanda" />
                        Modo alta demanda: {config.alta_demanda ? 'LIGADO' : 'desligado'}
                      </label>
                      <p className="mt-1 text-xs text-muted-foreground">
                        Para dias de muito movimento. O bot consulta o pedido, responde com os textos prontos e avisa quando
                        sair para entrega. Cancelamento, item errado e alergia vão para a equipe. Clique em salvar depois de mudar.
                      </p>
                    </div>
                    <label className="flex items-center gap-2 text-sm">
                      <input type="checkbox" checked={!!config.ia_ativa} disabled={!config.ia.chave_configurada}
                        onChange={e => setConfig(c => ({ ...c, ia_ativa: e.target.checked }))} data-testid="bot-ia" />
                      IA (Claude) para perguntas fora das regras
                    </label>
                    <p className="text-xs text-muted-foreground" data-testid="bot-ia-info">
                      {config.ia.chave_configurada
                        ? `Chave configurada. Modelo: ${config.ia.modelo}.`
                        : 'Desligada: sem ANTHROPIC_API_KEY no servidor, o bot responde só pelas regras.'}
                    </p>
                    <Button onClick={salvar} disabled={saving} data-testid="bot-salvar">
                      {saving ? 'Salvando...' : 'Salvar configuração'}
                    </Button>
                  </>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    </Layout>
  );
}
