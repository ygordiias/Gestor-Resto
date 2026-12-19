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
// "40" -> 40; vazio -> null (sem tempo no site)
export const parseEta = (text) => (String(text ?? '').trim() ? Number(text) : null);

export default function DeliveryZonesPanel() {
  const [zones, setZones] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [novo, setNovo] = useState({ name: '', fee: '', eta: '' });
  const [busy, setBusy] = useState(false);
  const [rules, setRules] = useState(null);
  const [ruleDraft, setRuleDraft] = useState({ min_order: '', max_change: '' });

  const load = useCallback(() => Promise.all([deliveryZonesAPI.list(), deliveryZonesAPI.getSettings()])
    .then(([{ data }, { data: saved }]) => {
      setRules(saved);
      setRuleDraft({ min_order: feeText(saved.min_order), max_change: feeText(saved.max_change) });
      setZones(data);
      setDrafts(Object.fromEntries(data.map((z) => [z.id, { name: z.name, fee: feeText(z.fee), eta: z.eta_minutes ?? '' }])));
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
    const ok = await run(() => deliveryZonesAPI.create({ name: novo.name, fee: parseFee(novo.fee), eta_minutes: parseEta(novo.eta) }), 'Bairro cadastrado');
    if (ok) setNovo({ name: '', fee: '', eta: '' });
  };

  if (!zones || !rules) {
    return <div className="flex justify-center py-10"><Loader2 className="h-6 w-6 animate-spin text-primary" /></div>;
  }

  const active = zones.filter((z) => z.is_active).length;

  return (
    <Card data-testid="delivery-zones-panel">
      <CardHeader>
        <CardTitle className="font-heading">Bairros e taxas de entrega</CardTitle>
        <CardDescription>
          O cliente escolhe o bairro no site e paga a taxa dele; o tempo estimado (minutos) aparece na sacola. Sem nenhum bairro ativo, o site oferece só retirada.
          Mudar uma taxa não altera pedidos já feitos.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <p className="font-medium" data-testid="delivery-zones-summary">
          {!rules.enabled ? 'Entrega desligada: o site mostra só retirada.'
            : active === 0 ? 'Entrega desligada: nenhum bairro ativo (só retirada).'
            : `${active} ${active === 1 ? 'bairro ativo' : 'bairros ativos'} para entrega.`}
        </p>

        <label className="flex items-center gap-2">
          <input type="checkbox" checked={rules.enabled} disabled={busy} data-testid="delivery-enabled"
            onChange={(e) => run(() => deliveryZonesAPI.saveSettings({ enabled: e.target.checked }),
              e.target.checked ? 'Entrega ligada' : 'Entrega desligada')} />
          Aceitar entrega no site
        </label>
        <form className="grid grid-cols-2 sm:grid-cols-[1fr_1fr_auto] items-end gap-2" onSubmit={(e) => {
          e.preventDefault();
          run(() => deliveryZonesAPI.saveSettings({
            min_order: parseFee(ruleDraft.min_order || '0'), max_change: parseFee(ruleDraft.max_change || '0'),
          }), 'Regras da entrega salvas');
        }}>
          <div className="space-y-1">
            <Label htmlFor="delivery-min">Pedido mínimo (R$)</Label>
            <Input id="delivery-min" inputMode="decimal" value={ruleDraft.min_order}
              onChange={(e) => setRuleDraft({ ...ruleDraft, min_order: e.target.value })} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="delivery-change">Maior troco que levamos (R$)</Label>
            <Input id="delivery-change" inputMode="decimal" value={ruleDraft.max_change}
              onChange={(e) => setRuleDraft({ ...ruleDraft, max_change: e.target.value })} />
          </div>
          <Button type="submit" variant="outline" disabled={busy} className="col-span-2 sm:col-span-1" data-testid="delivery-rules-save">
            <Save className="h-4 w-4 mr-1" /> Salvar
          </Button>
          <p className="col-span-2 sm:col-span-3 text-xs text-muted-foreground">
            0,00 = sem limite. O mínimo conta só os produtos, sem a taxa de entrega.
          </p>
        </form>

        <form onSubmit={add} className="grid grid-cols-[1fr_4.5rem_4.5rem_auto] items-end gap-2 border-t pt-4">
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
          <div className="space-y-1">
            <Label htmlFor="zone-new-eta">Minutos</Label>
            <Input id="zone-new-eta" inputMode="numeric" value={novo.eta} placeholder="40"
              onChange={(e) => setNovo({ ...novo, eta: e.target.value })} />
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
              const d = drafts[z.id] || { name: z.name, fee: feeText(z.fee), eta: z.eta_minutes ?? '' };
              const setD = (patch) => setDrafts({ ...drafts, [z.id]: { ...d, ...patch } });
              return (
                <li key={z.id} className="py-2 space-y-2" data-testid={`zone-${z.id}`}>
                  <div className="grid grid-cols-[1fr_4.5rem_4.5rem] gap-2">
                    <Input value={d.name} aria-label={`Nome do bairro ${z.name}`} maxLength={60}
                      onChange={(e) => setD({ name: e.target.value })} />
                    <Input value={d.fee} inputMode="decimal" aria-label={`Taxa de ${z.name}`}
                      onChange={(e) => setD({ fee: e.target.value })} />
                    <Input value={d.eta} inputMode="numeric" placeholder="min" aria-label={`Tempo estimado de ${z.name} (minutos)`}
                      onChange={(e) => setD({ eta: e.target.value })} />
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="flex items-center gap-2 mr-auto">
                      <input type="checkbox" checked={z.is_active} disabled={busy}
                        onChange={(e) => run(() => deliveryZonesAPI.update(z.id, { is_active: e.target.checked }),
                          e.target.checked ? 'Bairro ativado' : 'Bairro desativado')} />
                      {z.is_active ? 'Ativo' : 'Desativado'}
                    </label>
                    <Button size="sm" variant="outline" disabled={busy}
                      onClick={() => run(() => deliveryZonesAPI.update(z.id, { name: d.name, fee: parseFee(d.fee), eta_minutes: parseEta(d.eta) }), 'Bairro salvo')}>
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
