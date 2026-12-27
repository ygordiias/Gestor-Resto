// PIN do próprio administrador: criação (obrigatória após o login), aviso na tela e bloqueios.
import React, { useCallback, useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from './ui/dialog';
import { CampoPin } from './Autorizacao';
import { authorizationAPI } from '../lib/api';
import { apiError } from '../lib/billing';
import {
  PIN_RE, abrirCriarPin, aoPedirCriarPin, ehAdmin, marcarPinObrigatorio, pinObrigatorio, semPin,
} from '../lib/autorizacao';
import { useAuth } from '../contexts/AuthContext';
import { tem } from '../lib/permissoes';
import socketService from '../lib/socket';
import { toast } from 'sonner';

const PUBLICAS = /^\/(pedir|cliente|reservar|privacidade|login)(\/|$)/;

// Fica no App, fora das páginas. Abre sozinho depois do login de quem não tem PIN,
// pelo botão do aviso ou quando o servidor responde 428 (falta criar o PIN).
export function CriarPinDialog() {
  const { user, updateUser, logout } = useAuth();
  const { pathname } = useLocation();
  const [pedido, setPedido] = useState(false);
  const [pin, setPin] = useState('');
  const [repete, setRepete] = useState('');
  const [senha, setSenha] = useState('');
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => aoPedirCriarPin(() => setPedido(true)), []);

  const admin = ehAdmin(user);
  const obrigatorio = semPin(user) && pinObrigatorio();
  const aberto = admin && !PUBLICAS.test(pathname) && (obrigatorio || pedido);

  useEffect(() => { setPin(''); setRepete(''); setSenha(''); setOcupado(false); }, [aberto]);
  useEffect(() => { if (!user) setPedido(false); }, [user]);

  const salvar = async (e) => {
    e.preventDefault();
    if (ocupado) return;
    if (!PIN_RE.test(pin)) { toast.error('O PIN tem de 4 a 6 números'); return; }
    if (pin !== repete) { toast.error('Os dois PINs estão diferentes'); return; }
    if (!senha) { toast.error('Digite a senha da sua conta'); return; }
    setOcupado(true);
    try {
      await authorizationAPI.savePin(pin, senha);
      marcarPinObrigatorio(false);
      updateUser({ has_pin: true });
      setPedido(false);
      toast.success('PIN salvo. Use este PIN para autorizar no caixa.');
    } catch (erro) {
      toast.error(apiError(erro, 'Não foi possível salvar o PIN'));
      setOcupado(false);
    }
  };

  return (
    <Dialog open={aberto} onOpenChange={(abre) => !abre && !obrigatorio && setPedido(false)}>
      <DialogContent className={`max-w-sm ${obrigatorio ? '[&>button]:hidden' : ''}`}>
        <form onSubmit={salvar} className="space-y-4" data-testid="criar-pin">
          <DialogHeader>
            <DialogTitle>{user?.has_pin ? 'Trocar meu PIN' : 'Crie seu PIN de autorização'}</DialogTitle>
            <DialogDescription>
              Você digita este PIN no caixa para autorizar cancelamento, estorno, cortesia, desconto e sangria.
              Não conte para ninguém.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <Label>PIN (4 a 6 números)</Label>
            <CampoPin value={pin} onChange={setPin} autoFocus aria-label="PIN" data-testid="criar-pin-pin" />
          </div>
          <div className="space-y-1">
            <Label>Repita o PIN</Label>
            <CampoPin value={repete} onChange={setRepete} aria-label="Repita o PIN" data-testid="criar-pin-repete" />
          </div>
          <div className="space-y-1">
            <Label>Senha da sua conta</Label>
            <Input type="password" autoComplete="current-password" value={senha} aria-label="Senha da sua conta"
              onChange={(e) => setSenha(e.target.value)} data-testid="criar-pin-senha" />
          </div>
          <DialogFooter>
            {obrigatorio
              ? <Button type="button" variant="outline" onClick={logout} disabled={ocupado}
                  data-testid="criar-pin-sair">Sair da conta</Button>
              : <Button type="button" variant="outline" onClick={() => setPedido(false)} disabled={ocupado}>Voltar</Button>}
            <Button type="submit" disabled={ocupado} data-testid="criar-pin-salvar">
              {ocupado ? 'Salvando...' : 'Salvar PIN'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

const hora = (iso) => new Date(iso).toLocaleString('pt-BR', {
  day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', timeZone: 'America/Sao_Paulo',
});

// Avisos no alto de todas as telas (Layout): criar o PIN e, para o superadmin, aparelhos bloqueados.
export default function PinAvisos() {
  const { user } = useAuth();
  const superadmin = tem(user, 'aparelhos'); // avisos de bloqueio: código Aparelhos
  const [bloqueios, setBloqueios] = useState([]);

  const carregar = useCallback(() => {
    authorizationAPI.alerts()
      .then(({ data }) => setBloqueios(Array.isArray(data) ? data : []))
      .catch(() => {}); // sem rede ou servidor antigo: tenta de novo na próxima tela
  }, []);

  useEffect(() => {
    if (!superadmin) { setBloqueios([]); return undefined; }
    carregar();
    socketService.on('pin_blocked', (aviso) => {
      toast.warning(`PIN bloqueado: 5 erros na conta ${aviso?.user_name || ''}`, { duration: 10000 });
      carregar();
    });
    return () => socketService.off('pin_blocked');
  }, [superadmin, carregar]);

  const ciente = async () => {
    try {
      await authorizationAPI.alertsSeen();
      setBloqueios([]);
    } catch (e) {
      toast.error(apiError(e, 'Não foi possível marcar como visto'));
    }
  };

  return (
    <>
      {semPin(user) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded border border-amber-500 bg-amber-50 p-3 text-sm text-amber-900"
          role="status" data-testid="aviso-criar-pin">
          <span><strong>Crie seu PIN de autorização.</strong> Sem ele você não autoriza cancelamento, estorno nem sangria.</span>
          <Button size="sm" onClick={abrirCriarPin} data-testid="aviso-criar-pin-btn">Criar PIN</Button>
        </div>
      )}
      {bloqueios.length > 0 && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2 rounded border border-red-500 bg-red-50 p-3 text-sm text-red-900"
          role="alert" data-testid="aviso-bloqueio">
          <div>
            <strong>Aparelho bloqueado por erro de PIN</strong>
            {bloqueios.slice(0, 5).map((b) => (
              <p key={b.id}>{hora(b.created_at)}: conta {b.user_name} · {b.action}</p>
            ))}
            {bloqueios.length > 5 && <p>e mais {bloqueios.length - 5}</p>}
          </div>
          <Button size="sm" variant="outline" onClick={ciente} data-testid="aviso-bloqueio-ciente">Ciente</Button>
        </div>
      )}
    </>
  );
}
