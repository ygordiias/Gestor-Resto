// PR 3 (decisão 5 e P2): ligar/desligar a entrega do site pela tela do Caixa.
// Só aparece para quem tem o código entrega_ligar (caixa, gerente e superadmin).
// Pedido mínimo, troco, bairros e taxas continuam em Configurações (superadmin).
import React, { useCallback, useEffect, useState } from 'react';
import { Bike } from 'lucide-react';
import { toast } from 'sonner';
import { useAuth } from '../contexts/AuthContext';
import { deliveryZonesAPI } from '../lib/api';
import { tem } from '../lib/permissoes';
import { Button } from './ui/button';

const quando = (iso) => {
  try {
    return new Date(iso).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit',
      hour: '2-digit', minute: '2-digit' });
  } catch (_) { return ''; }
};

export default function EntregaNoCaixa() {
  const { user } = useAuth();
  const pode = tem(user, 'entrega_ligar');
  const [ligada, setLigada] = useState(null);
  const [ultimo, setUltimo] = useState(null);
  const [confirmar, setConfirmar] = useState(false);
  const [salvando, setSalvando] = useState(false);

  const carregar = useCallback(async () => {
    try {
      const [cfg, hist] = await Promise.all([deliveryZonesAPI.getSettings(), deliveryZonesAPI.history()]);
      setLigada(!!cfg.data?.enabled);
      setUltimo((hist.data || [])[0] || null);
    } catch (_) {
      setLigada(null);
    }
  }, []);

  useEffect(() => { if (pode) carregar(); }, [pode, carregar]);

  if (!pode || ligada === null) return null;

  const trocar = async () => {
    setSalvando(true);
    try {
      await deliveryZonesAPI.setEnabled(!ligada);
      toast.success(ligada ? 'Entrega desligada no site' : 'Entrega ligada no site');
      setConfirmar(false);
      await carregar();
    } catch (error) {
      toast.error(error?.response?.data?.detail || 'Não deu para mudar a entrega');
    } finally {
      setSalvando(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border bg-card p-3" data-testid="entrega-no-caixa">
      <Bike className="h-5 w-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">
          Entrega do site:{' '}
          <span className={ligada ? 'text-emerald-700' : 'text-red-700'} data-testid="entrega-estado">
            {ligada ? 'ligada' : 'desligada'}
          </span>
        </p>
        {ultimo && (
          <p className="text-xs text-muted-foreground" data-testid="entrega-ultimo">
            {ultimo.acao === 'ligar' ? 'Ligada' : 'Desligada'} por {ultimo.por_name} em {quando(ultimo.em)}
          </p>
        )}
      </div>
      {confirmar ? (
        <div className="flex gap-2">
          <Button size="sm" variant={ligada ? 'destructive' : 'default'} disabled={salvando} onClick={trocar}
            data-testid="entrega-confirmar">
            {salvando ? 'Salvando...' : ligada ? 'Sim, desligar' : 'Sim, ligar'}
          </Button>
          <Button size="sm" variant="outline" disabled={salvando} onClick={() => setConfirmar(false)}>Voltar</Button>
        </div>
      ) : (
        <Button size="sm" variant="outline" onClick={() => setConfirmar(true)} data-testid="entrega-trocar">
          {ligada ? 'Desligar entrega' : 'Ligar entrega'}
        </Button>
      )}
    </div>
  );
}
