// Autorização das ações protegidas: PIN do administrador + motivo. Admin logado só informa o motivo.
import React, { useCallback, useEffect, useState } from 'react';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from './ui/dialog';
import { authorizationAPI } from '../lib/api';
import { apiError } from '../lib/billing';
import { PIN_RE, codigoDoAparelho, ehAdmin, soNumeros } from '../lib/autorizacao';
import { useAuth } from '../contexts/AuthContext';
import { toast } from 'sonner';

// Campo de texto com bolinhas, e não type="password": assim o navegador do caixa
// não oferece para guardar (e depois preencher sozinho) o PIN do administrador.
export function CampoPin({ value, onChange, ...props }) {
  return (
    <Input type="text" inputMode="numeric" autoComplete="off" maxLength={6} value={value}
      style={{ WebkitTextSecurity: 'disc' }} data-lpignore="true" data-1p-ignore="true"
      onChange={(e) => onChange(soNumeros(e.target.value))} {...props} />
  );
}

/**
 * Campos de autorização de uma ação. `ativo`: o diálogo está aberto e a ação pede autorização.
 * Devolve { campos, falta, corpo, limpar }: `falta()` diz o que não foi preenchido (ou null)
 * e `corpo()` é o que vai junto no pedido.
 */
export function useAutorizacao(ativo) {
  const { user } = useAuth();
  const admin = ehAdmin(user);
  const precisa = Boolean(ativo) && !admin;
  const [modo, setModo] = useState(null);
  const [pin, setPin] = useState('');
  const [email, setEmail] = useState('');
  const [senha, setSenha] = useState('');

  const limpar = useCallback(() => { setPin(''); setSenha(''); }, []);

  useEffect(() => {
    limpar();
    setEmail('');
    if (!precisa) return undefined;
    let vale = true;
    setModo(null);
    authorizationAPI.mode()
      .then(({ data }) => vale && setModo(data?.mode === 'password' ? 'password' : 'pin'))
      // 404: servidor ainda sem o PIN (publicação em andamento), vale e-mail e senha.
      .catch((e) => vale && setModo(e?.response?.status === 404 ? 'password' : 'pin'));
    return () => { vale = false; };
  }, [precisa, limpar]);

  const falta = () => {
    if (!precisa) return null;
    if (!modo) return 'Aguarde um instante e tente de novo';
    if (modo === 'pin') return PIN_RE.test(pin) ? null : 'Peça o PIN do administrador (4 a 6 números)';
    return email.trim() && senha ? null : 'Informe o usuário e a senha do administrador';
  };

  const corpo = () => {
    if (!precisa) return {};
    const device_id = codigoDoAparelho();
    return modo === 'pin' ? { pin, device_id } : { admin_email: email.trim(), admin_password: senha, device_id };
  };

  const campos = !precisa ? null : (
    <div className="space-y-2 rounded border border-destructive/30 p-2" data-testid="autorizacao">
      <p className="text-xs text-muted-foreground">Autorização do administrador</p>
      {modo === 'pin' && (
        <CampoPin value={pin} onChange={setPin} placeholder="PIN do administrador"
          aria-label="PIN do administrador" data-testid="autorizacao-pin" />
      )}
      {modo === 'password' && (
        <>
          <Input type="text" placeholder="Usuário ou e-mail do administrador" value={email} autoComplete="off"
            autoCapitalize="none" spellCheck={false}
            onChange={(e) => setEmail(e.target.value)} data-testid="autorizacao-email" />
          <Input type="password" placeholder="Senha do administrador" value={senha} autoComplete="new-password"
            onChange={(e) => setSenha(e.target.value)} data-testid="autorizacao-senha" />
          <p className="text-[11px] text-muted-foreground">
            Vale só até o primeiro administrador criar o PIN dele.
          </p>
        </>
      )}
    </div>
  );

  return { campos, falta, corpo, limpar };
}

/**
 * Confirmação de uma ação protegida: motivo + autorização.
 * `acao`: { titulo, descricao, botao, motivo?, minimo?, confirmar(motivo, corpo) } ou null (fechado).
 * Se `confirmar` falhar, o erro aparece e o diálogo continua aberto.
 */
export function AutorizacaoDialog({ acao, onClose }) {
  const [motivo, setMotivo] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const { campos, falta, corpo, limpar } = useAutorizacao(Boolean(acao));

  useEffect(() => {
    setMotivo(acao?.motivo || '');
    setOcupado(false);
  }, [acao]);

  const enviar = async (e) => {
    e.preventDefault();
    if (ocupado) return;
    const texto = motivo.trim();
    if (texto.length < (acao.minimo || 1)) {
      toast.error(texto ? `Motivo com pelo menos ${acao.minimo} letras` : 'Informe o motivo');
      return;
    }
    const pendente = falta();
    if (pendente) { toast.error(pendente); return; }
    setOcupado(true);
    try {
      await acao.confirmar(texto, corpo());
      onClose();
    } catch (erro) {
      toast.error(apiError(erro, 'Não foi possível concluir. Confira se já foi feito antes de repetir.'));
      limpar();
      setOcupado(false);
    }
  };

  return (
    <Dialog open={Boolean(acao)} onOpenChange={(aberto) => !aberto && !ocupado && onClose()}>
      <DialogContent className="max-w-sm">
        {acao && (
          <form onSubmit={enviar} className="space-y-4" data-testid="autorizacao-dialog">
            <DialogHeader>
              <DialogTitle>{acao.titulo}</DialogTitle>
              <DialogDescription>{acao.descricao}</DialogDescription>
            </DialogHeader>
            <div className="space-y-1">
              <Label>Motivo</Label>
              <Input value={motivo} onChange={(e) => setMotivo(e.target.value)} maxLength={250} autoFocus
                aria-label="Motivo" data-testid="autorizacao-motivo" />
            </div>
            {campos}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onClose} disabled={ocupado}>Voltar</Button>
              <Button type="submit" variant="destructive" disabled={ocupado} data-testid="autorizacao-confirmar">
                {ocupado ? 'Enviando...' : acao.botao}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
