import React, { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { MessageCircle, Loader2, Send, Bot, UserCheck, XCircle, FlaskConical } from 'lucide-react';
import Layout from '../components/Layout';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Badge } from '../components/ui/badge';
import api from '../lib/api';
import socketService from '../lib/socket';
import { useAuth } from '../contexts/AuthContext';
import { tem } from '../lib/permissoes';

const errorText = e => {
  const d = e?.response?.data?.detail;
  return typeof d === 'string' ? d : (e?.response ? 'Falha na operação' : 'Sem conexão com o servidor');
};

/** "5516999990000" -> "(16) 99999-0000" */
export const formatPhone = waId => {
  const d = String(waId || '').replace(/\D/g, '').replace(/^55(?=\d{10,11}$)/, '');
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
  return waId || '';
};

const STATUS = { enviada: 'enviada', entregue: 'entregue', lida: 'lida', falhou: 'não enviada', simulada: 'simulada', desligado: 'WhatsApp desligado' };
const AUTOR = { cliente: 'Cliente', bot: 'Bot', atendente: 'Atendente' };

export function ConversationBadges({ c }) {
  return (
    <span className="flex flex-wrap gap-1">
      {c.aguardando && <Badge className="bg-amber-500 text-black" data-testid="badge-aguardando">Esperando atendente</Badge>}
      {!c.aguardando && c.modo === 'humano' && <Badge variant="outline">Com {c.atendente_nome || 'atendente'}</Badge>}
      {c.modo === 'bot' && <Badge variant="outline">Bot</Badge>}
      {c.simulada && <Badge variant="outline">simulada</Badge>}
      {c.nao_lidas > 0 && <Badge>{c.nao_lidas}</Badge>}
    </span>
  );
}

export default function WhatsAppPage() {
  const { user } = useAuth();
  const isAdmin = tem(user, 'bot'); // simulação do atendimento: código do Bot
  const [status, setStatus] = useState(null);
  const [conversas, setConversas] = useState([]);
  const [selecionada, setSelecionada] = useState(null);
  const [mensagens, setMensagens] = useState([]);
  const [resposta, setResposta] = useState('');
  const [busy, setBusy] = useState(false);
  const [sim, setSim] = useState({ telefone: '16999990000', nome: 'Ana', texto: '', tipo: 'text' });
  const fimRef = useRef(null);
  const selecionadaRef = useRef(null);
  selecionadaRef.current = selecionada;

  const carregarMensagens = useCallback(async id => {
    if (!id) return;
    try {
      const res = await api.get(`/whatsapp/conversas/${encodeURIComponent(id)}/mensagens`);
      setMensagens(res.data);
    } catch (e) {
      toast.error(errorText(e));
    }
  }, []);

  const carregar = useCallback(async () => {
    try {
      const [s, c] = await Promise.all([api.get('/whatsapp/status'), api.get('/whatsapp/conversas')]);
      setStatus(s.data);
      setConversas(c.data);
      const atual = selecionadaRef.current;
      if (atual) {
        setSelecionada(c.data.find(x => x.id === atual.id) || null);
        await carregarMensagens(atual.id);
      }
    } catch (e) {
      toast.error(errorText(e));
    }
  }, [carregarMensagens]);

  useEffect(() => {
    carregar();
    socketService.on('whatsapp_update', () => carregar());
    const timer = setInterval(carregar, 15000);
    return () => { socketService.off('whatsapp_update'); clearInterval(timer); };
  }, [carregar]);
  useEffect(() => { fimRef.current?.scrollIntoView?.({ block: 'end' }); }, [mensagens]);

  const abrir = async c => {
    setSelecionada(c);
    setResposta('');
    await carregarMensagens(c.id);
    setConversas(lista => lista.map(x => (x.id === c.id ? { ...x, nao_lidas: 0 } : x)));
  };

  const acao = async nome => {
    setBusy(true);
    try {
      const res = await api.post(`/whatsapp/conversas/${encodeURIComponent(selecionada.id)}/${nome}`);
      setSelecionada(s => ({ ...s, ...res.data }));
      await carregar();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const responder = async ev => {
    ev?.preventDefault();
    const texto = resposta.trim();
    if (!texto || busy) return;
    setBusy(true);
    try {
      await api.post(`/whatsapp/conversas/${encodeURIComponent(selecionada.id)}/responder`, { texto });
      setResposta('');
      await carregar();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const simular = async ev => {
    ev?.preventDefault();
    setBusy(true);
    try {
      const res = await api.post('/whatsapp/simular', {
        telefone: sim.telefone, nome: sim.nome || null, tipo: sim.tipo,
        texto: sim.tipo === 'text' ? sim.texto : null,
      });
      setSim(s => ({ ...s, texto: '' }));
      selecionadaRef.current = res.data.conversa;
      setSelecionada(res.data.conversa);
      await carregar();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const config = status?.config;
  return (
    <Layout>
      <div className="space-y-4 p-2 sm:p-4" data-testid="whatsapp-page">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="flex items-center gap-2 font-heading text-2xl"><MessageCircle className="h-6 w-6" /> Atendimento WhatsApp</h1>
          {status && (
            <span className="text-sm text-muted-foreground" data-testid="whatsapp-aguardando">
              {status.aguardando} esperando atendente
            </span>
          )}
        </div>
        {config && !config.ligado && (
          <p className="rounded-md border border-amber-500/50 p-2 text-sm text-amber-500" data-testid="whatsapp-desligado">
            WhatsApp desligado (WHATSAPP_BOT_ENABLED=false): nada é enviado nem recebido da Meta.
            {isAdmin ? ' Use a simulação abaixo para testar.' : ''}
          </p>
        )}
        {config?.ligado && ['token', 'phone_number_id', 'app_secret', 'verify_token'].some(k => !config[k]) && (
          <p className="rounded-md border border-red-500/50 p-2 text-sm text-red-500">
            WhatsApp ligado, mas falta configuração no servidor:{' '}
            {['token', 'phone_number_id', 'app_secret', 'verify_token'].filter(k => !config[k]).join(', ')}.
          </p>
        )}

        {isAdmin && (
          <Card>
            <CardContent className="p-3">
              <form className="grid grid-cols-1 gap-2 sm:grid-cols-[10rem_8rem_7rem_1fr_auto]" onSubmit={simular} data-testid="whatsapp-simular">
                <Input placeholder="Telefone" value={sim.telefone} onChange={e => setSim(s => ({ ...s, telefone: e.target.value }))} data-testid="sim-telefone" />
                <Input placeholder="Nome" value={sim.nome} onChange={e => setSim(s => ({ ...s, nome: e.target.value }))} data-testid="sim-nome" />
                <select className="h-9 rounded-md border border-input bg-transparent px-2 text-sm" value={sim.tipo}
                  onChange={e => setSim(s => ({ ...s, tipo: e.target.value }))} data-testid="sim-tipo">
                  <option value="text">Texto</option>
                  <option value="audio">Áudio</option>
                  <option value="image">Foto</option>
                </select>
                <Input placeholder="Mensagem do cliente (simulação)" value={sim.texto} disabled={sim.tipo !== 'text'}
                  onChange={e => setSim(s => ({ ...s, texto: e.target.value }))} data-testid="sim-texto" />
                <Button type="submit" disabled={busy || (sim.tipo === 'text' && !sim.texto.trim())} data-testid="sim-enviar">
                  <FlaskConical className="mr-1 h-4 w-4" /> Simular
                </Button>
              </form>
            </CardContent>
          </Card>
        )}

        <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
          <Card>
            <CardContent className="max-h-[70vh] space-y-1 overflow-y-auto p-2" data-testid="whatsapp-lista">
              {!status && <Loader2 className="h-4 w-4 animate-spin" />}
              {status && !conversas.length && <p className="p-2 text-sm text-muted-foreground">Nenhuma conversa ainda.</p>}
              {conversas.map(c => (
                <button key={c.id} type="button" onClick={() => abrir(c)} data-testid={`conversa-${c.id}`}
                  className={`w-full rounded-md border p-2 text-left text-sm ${selecionada?.id === c.id ? 'border-primary bg-muted' : ''}`}>
                  <span className="block font-medium">{c.nome_perfil || formatPhone(c.wa_id)}</span>
                  <span className="block text-xs text-muted-foreground">{formatPhone(c.wa_id)}</span>
                  <ConversationBadges c={c} />
                </button>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardContent className="flex min-h-[50vh] flex-col gap-2 p-3">
              {!selecionada ? (
                <p className="text-sm text-muted-foreground">Escolha uma conversa.</p>
              ) : (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-medium">{selecionada.nome_perfil || formatPhone(selecionada.wa_id)}</p>
                      <ConversationBadges c={selecionada} />
                    </div>
                    <div className="flex flex-wrap gap-1">
                      <Button size="sm" variant="outline" disabled={busy || (selecionada.modo === 'humano' && selecionada.atendente_id === user?.id)}
                        onClick={() => acao('assumir')} data-testid="whatsapp-assumir"><UserCheck className="mr-1 h-4 w-4" />Assumir</Button>
                      <Button size="sm" variant="outline" disabled={busy || selecionada.modo === 'bot'}
                        onClick={() => acao('devolver')} data-testid="whatsapp-devolver"><Bot className="mr-1 h-4 w-4" />Devolver ao bot</Button>
                      <Button size="sm" variant="outline" disabled={busy}
                        onClick={() => acao('encerrar')} data-testid="whatsapp-encerrar"><XCircle className="mr-1 h-4 w-4" />Encerrar</Button>
                    </div>
                  </div>
                  <div className="flex-1 space-y-2 overflow-y-auto rounded-md border p-2" data-testid="whatsapp-mensagens">
                    {mensagens.map(m => (
                      <div key={m.id} className={m.direcao === 'entrada' ? 'text-left' : 'text-right'}>
                        <div className={`inline-block max-w-[85%] whitespace-pre-line rounded-lg px-3 py-2 text-sm ${m.direcao === 'entrada' ? 'bg-muted' : m.autor === 'bot' ? 'bg-secondary' : 'bg-primary text-primary-foreground'}`}>
                          {m.texto || (m.tipo && m.tipo !== 'text' ? `[${m.tipo === 'audio' ? 'áudio' : m.tipo === 'image' ? 'foto' : m.tipo}]` : '')}
                        </div>
                        <div className="text-xs text-muted-foreground">
                          {m.autor === 'atendente' ? (m.autor_nome || 'Atendente') : AUTOR[m.autor]}
                          {' · '}{new Date(m.at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}
                          {m.direcao === 'saida' && m.status ? ` · ${STATUS[m.status] || m.status}` : ''}
                        </div>
                      </div>
                    ))}
                    <div ref={fimRef} />
                  </div>
                  {selecionada.janela_aberta === false && (
                    <p className="text-sm text-amber-500" data-testid="whatsapp-janela">
                      Fora da janela de 24 h da Meta: só dá para responder depois que o cliente mandar uma nova mensagem.
                    </p>
                  )}
                  <form className="flex gap-2" onSubmit={responder}>
                    <Input placeholder="Responder como atendente" value={resposta} maxLength={4096}
                      disabled={selecionada.janela_aberta === false}
                      onChange={e => setResposta(e.target.value)} data-testid="whatsapp-resposta" />
                    <Button type="submit" disabled={busy || !resposta.trim() || selecionada.janela_aberta === false}
                      data-testid="whatsapp-enviar"><Send className="h-4 w-4" /></Button>
                  </form>
                  {selecionada.modo === 'bot' && (
                    <p className="text-xs text-muted-foreground">Ao responder, você assume a conversa e o bot fica calado até "Devolver ao bot".</p>
                  )}
                </>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </Layout>
  );
}
