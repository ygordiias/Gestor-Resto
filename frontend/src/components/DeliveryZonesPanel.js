// Configurações › Entrega: bairros atendidos e a taxa de cada um (pedido direto
// pelo site). Sem nenhum bairro ativo, o site oferece só retirada.
import React, { useCallback, useEffect, useState } from 'react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './ui/card';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { toast } from 'sonner';
import { Loader2, Plus, Save, Trash2 } from 'lucide-react';
import { deliveryZonesAPI } from '../lib/api';

const errorText = (e, fallback) => {
  const detail = e?.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
};
// "5,50" ou "5.50" -> 5.5; vazio ou inválido -> NaN (o backend devolve a mensagem)
export const parseFee = (text) => Number(String(text ?? '').trim().replace(',', '.') || NaN);
const feeText = (fee) => Number(fee).toFixed(2).replace('.', ',');

export default function DeliveryZonesPanel() {
  const [zones, setZones] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [novo, setNovo] = useState({ name: '', fee: '' });
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => deliveryZonesAPI.list()
    .then(({ data }) => {
      setZones(data);
      setDrafts(Object.fromEntries(data.map((z) => [z.id, { name: z.name, fee: feeText(z.fee) }])));
    })
    .catch((e) => toast.error(errorText(e, 'Erro ao carregar os bairros'))), []);

  useEffect(() => { load(); }, [load]);

  const run = async (action, okMessage) => {
    setBusy(true);
    try {
      await action();
      toast.success(okMessage);
      await load();
      return true;
    } catch (e) {
      toast.error(errorText(e, 'Erro ao salvar'));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const add = async (e) => {
    e.preventDefault();
    const ok = await run(() => deliveryZonesAPI.create({ name: novo.name, fee: parseFee(novo.fee) }), 'Bairro cadastrado');
    if (ok) setNovo({ name: '', fee: '' });
  };

  if (!zones) {
    return <div className="flex justify-center py-10"><Loader2 className="h-6 w-6 animate-spin text-primary" /></div>;
  }

  const active = zones.filter((z) => z.is_active).length;

  return (
    <Card data-testid="delivery-zones-panel">
      <CardHeader>
        <CardTitle className="font-heading">Bairros e taxas de entrega</CardTitle>
        <CardDescription>
          O cliente escolhe o bairro no site e paga a taxa dele. Sem nenhum bairro ativo, o site oferece só retirada.
          Mudar uma taxa não altera pedidos já feitos.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <p className="font-medium" data-testid="delivery-zones-summary">
          {active === 0 ? 'Entrega desligada: nenhum bairro ativo (só retirada).'
            : `${active} ${active === 1 ? 'bairro ativo' : 'bairros ativos'} para entrega.`}
        </p>

        <form onSubmit={add} className="grid grid-cols-[1fr_6rem_auto] items-end gap-2">
          <div className="space-y-1">
            <Label htmlFor="zone-new-name">Bairro</Label>
            <Input id="zone-new-name" value={novo.name} placeholder="Ex.: Centro" maxLength={60}
              onChange={(e) => setNovo({ ...novo, name: e.target.value })} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="zone-new-fee">Taxa (R$)</Label>
            <Input id="zone-new-fee" inputMode="decimal" value={novo.fee} placeholder="5,00"
              onChange={(e) => setNovo({ ...novo, fee: e.target.value })} />
          </div>
          <Button type="submit" disabled={busy} aria-label="Adicionar bairro" data-testid="zone-add">
            <Plus className="h-4 w-4" />
          </Button>
        </form>

        {zones.length === 0 ? (
          <p className="text-muted-foreground">Nenhum bairro cadastrado.</p>
        ) : (
          <ul className="divide-y" data-testid="delivery-zones-list">
            {zones.map((z) => {
              const d = drafts[z.id] || { name: z.name, fee: feeText(z.fee) };
              const setD = (patch) => setDrafts({ ...drafts, [z.id]: { ...d, ...patch } });
              return (
                <li key={z.id} className="py-2 space-y-2" data-testid={`zone-${z.id}`}>
                  <div className="grid grid-cols-[1fr_6rem] gap-2">
                    <Input value={d.name} aria-label={`Nome do bairro ${z.name}`} maxLength={60}
                      onChange={(e) => setD({ name: e.target.value })} />
                    <Input value={d.fee} inputMode="decimal" aria-label={`Taxa de ${z.name}`}
                      onChange={(e) => setD({ fee: e.target.value })} />
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="flex items-center gap-2 mr-auto">
                      <input type="checkbox" checked={z.is_active} disabled={busy}
                        onChange={(e) => run(() => deliveryZonesAPI.update(z.id, { is_active: e.target.checked }),
                          e.target.checked ? 'Bairro ativado' : 'Bairro desativado')} />
                      {z.is_active ? 'Ativo' : 'Desativado'}
                    </label>
                    <Button size="sm" variant="outline" disabled={busy}
                      onClick={() => run(() => deliveryZonesAPI.update(z.id, { name: d.name, fee: parseFee(d.fee) }), 'Bairro salvo')}>
                      <Save className="h-4 w-4 mr-1" /> Salvar
                    </Button>
                    <Button size="sm" variant="outline" disabled={busy}
                      onClick={() => window.confirm(`Excluir o bairro ${z.name}?`)
                        && run(() => deliveryZonesAPI.remove(z.id), 'Bairro excluído')}>
                      <Trash2 className="h-4 w-4 mr-1" /> Excluir
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
