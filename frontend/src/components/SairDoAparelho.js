import React, { useState } from 'react';
import { LogOut } from 'lucide-react';
import { Button } from './ui/button';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from './ui/dialog';
import { CampoPin } from './Autorizacao';
import { useAuth } from '../contexts/AuthContext';
import { ehAparelho } from '../lib/aparelhos';
import { PIN_RE } from '../lib/autorizacao';
import { apiError } from '../lib/billing';

// Só no aparelho fixo: quem ativou no computador errado sai por aqui, com o PIN
// de um administrador, sem limpar o navegador. Volta para /ativar.
export function SairDoAparelho({ soIcone = false }) {
  const { user, sairDoAparelho } = useAuth();
  const [aberto, setAberto] = useState(false);
  const [pin, setPin] = useState('');
  const [erro, setErro] = useState('');
  const [ocupado, setOcupado] = useState(false);

  if (!ehAparelho(user)) return null;

  const abrir = (sim) => {
    if (ocupado) return;
    setAberto(sim);
    setPin('');
    setErro('');
  };

  const enviar = async (e) => {
    e.preventDefault();
    if (ocupado || !PIN_RE.test(pin)) return;
    setOcupado(true);
    setErro('');
    try {
      await sairDoAparelho(pin); // a tela troca para /ativar
    } catch (err) {
      setErro(apiError(err, 'Sem conexão. Tente de novo.'));
      setPin('');
      setOcupado(false);
    }
  };

  return (
    <>
      <Button type="button" variant="ghost" size="sm" onClick={() => abrir(true)}
        className="h-auto max-w-full gap-2 whitespace-normal px-2 py-2 text-xs font-normal opacity-70"
        title="Sair deste aparelho" aria-label="Sair deste aparelho" data-testid="sair-do-aparelho">
        <LogOut className="h-4 w-4 shrink-0" /> {!soIcone && 'Sair deste aparelho'}
      </Button>
      <Dialog open={aberto} onOpenChange={abrir}>
        {/* As telas de pedidos usam Enter e setas: as teclas daqui não chegam lá. */}
        <DialogContent className="max-w-sm" onKeyDown={(e) => e.stopPropagation()}>
          <form onSubmit={enviar} className="space-y-4" data-testid="sair-dialog">
            <DialogHeader>
              <DialogTitle>Sair deste aparelho?</DialogTitle>
              <DialogDescription>
                {user.name} é desconectado e todas as telas dele neste computador param de receber pedidos. Para
                voltar, só com um código novo.
              </DialogDescription>
            </DialogHeader>
            <CampoPin value={pin} onChange={setPin} placeholder="PIN do gerente ou superadmin" autoFocus
              aria-label="PIN do gerente ou superadmin" data-testid="sair-pin" />
            {erro && <p className="text-sm font-medium text-destructive" role="alert" data-testid="sair-erro">{erro}</p>}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => abrir(false)} disabled={ocupado}>Voltar</Button>
              <Button type="submit" variant="destructive" disabled={ocupado || !PIN_RE.test(pin)} data-testid="sair-confirmar">
                {ocupado ? 'Saindo...' : 'Sair'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
