// Reservas: agenda interna do salão e pedidos da página pública (backend/reservations.py).
// Admin, caixa e garçom criam, editam e marcam "Chegou" (abre a mesa).
// Aprovar (escolhendo a mesa), recusar (com motivo), cancelar e "Não compareceu":
// só admin e caixa. Conflito de mesa ou falta de lugar no ambiente: admin e caixa
// podem salvar mesmo assim informando um motivo, que fica no histórico.
// O status aparece sempre escrito (com ícone), nunca só pela cor.
import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Layout from '../components/Layout';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../components/ui/dialog';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Textarea } from '../components/ui/textarea';
import { reservationsAPI, tablesAPI } from '../lib/api';
import { useAuth } from '../contexts/AuthContext';
import socketService from '../lib/socket';
import { toast } from 'sonner';
import {
  CalendarDays, ChevronLeft, ChevronRight, Plus, Users, Phone, Clock, Pencil, CheckCircle2, XCircle, UserX,
  CalendarCheck, History, AlertTriangle, Settings2, Hourglass, Ban, Globe, ThumbsUp, Moon, BarChart3,
} from 'lucide-react';

const todayLocal = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'America/Sao_Paulo' });
const shiftDay = (iso, days) => {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + days);
  return d.toLocaleDateString('sv-SE');
};
const dayLabel = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('pt-BR', {
  weekday: 'long', day: '2-digit', month: '2-digit',
});
const shortDay = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('pt-BR', {
  weekday: 'short', day: '2-digit', month: '2-digit',
});
const fmtAt = (s) => { try { return new Date(s).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' }); } catch { return s; } };
const fmtPhone = (digits) => {
  if (!digits) return '';
  const d = digits.length > 11 ? digits.slice(-11) : digits;
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
  return digits;
};
const errorText = (e, fallback) => {
  const detail = e?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail?.message) return detail.message;
  return fallback;
};

const AREAS = [['salao', 'Salão'], ['externa', 'Área externa'], ['calcada', 'Calçada']];
const AREA_LABEL = Object.fromEntries(AREAS);
const WEEKDAYS = [['1', 'Segunda'], ['2', 'Terça'], ['3', 'Quarta'], ['4', 'Quinta'], ['5', 'Sexta'], ['6', 'Sábado'], ['7', 'Domingo']];
// Sugestão para o botão "preencher com o horário atual" (o admin confere e salva).
const CURRENT_HOURS = {
  1: null, 2: { open: '19:00', close: '00:00' }, 3: { open: '19:00', close: '00:00' }, 4: { open: '19:00', close: '00:00' },
  5: { open: '19:00', close: '01:00' }, 6: { open: '19:00', close: '01:00' }, 7: { open: '19:00', close: '01:00' },
};

// Selo de status: texto + ícone + cor (a cor nunca é a única informação).
const STATUS = {
  pending: { label: 'Pendente', icon: Hourglass, className: 'border-amber-600 text-amber-900 bg-amber-50' },
  confirmed: { label: 'Confirmada', icon: CalendarCheck, className: 'border-blue-600 text-blue-800 bg-blue-50' },
  arrived: { label: 'Chegou', icon: CheckCircle2, className: 'border-green-700 text-green-800 bg-green-50' },
  cancelled: { label: 'Cancelada', icon: XCircle, className: 'border-gray-500 text-gray-700 bg-gray-100 line-through decoration-1' },
  no_show: { label: 'Não compareceu', icon: UserX, className: 'border-red-700 text-red-800 bg-red-50' },
  rejected: { label: 'Recusada', icon: Ban, className: 'border-gray-600 text-gray-800 bg-gray-100' },
};
const FILTERS = [['all', 'Todas'], ['pending', 'Pendentes'], ['confirmed', 'Confirmadas'], ['arrived', 'Chegou'],
  ['rejected', 'Recusadas'], ['cancelled', 'Canceladas'], ['no_show', 'Não compareceu']];
const HISTORY_LABELS = {
  created: 'Criada', requested: 'Pedido pela página de reservas', edited: 'Editada',
  forced_conflict: 'Salva com conflito de mesa', forced_capacity: 'Salva acima da capacidade do ambiente',
  confirmed: 'Aprovada', rejected: 'Recusada', arrived: 'Chegou', cancelled: 'Cancelada', no_show: 'Não compareceu',
};
const FIELD_LABELS = {
  customer_name: 'nome', customer_phone: 'telefone', date: 'data', time: 'hora',
  people: 'pessoas', table_id: 'mesa', note: 'observação', area: 'ambiente',
};

function StatusBadge({ status }) {
  const s = STATUS[status] || { label: status, icon: CalendarDays, className: '' };
  const Icon = s.icon;
  return (
    <Badge variant="outline" className={`gap-1 text-xs font-semibold ${s.className}`} data-testid={`reservation-status-${status}`}>
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {s.label}
    </Badge>
  );
}

const emptyForm = (date) => ({
  customer_name: '', customer_phone: '', date, time: '20:00', people: '2', area: 'salao', table_id: '', note: '',
});

function TableSelect({ id, value, onChange, tables, area, allowEmpty }) {
  // Mesas do ambiente da reserva primeiro.
  const sorted = [...tables].sort((a, b) => ((a.area === area ? 0 : 1) - (b.area === area ? 0 : 1)) || a.number - b.number);
  return (
    <select id={id} value={value} onChange={onChange}
      className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm">
      {allowEmpty ? <option value="">Sem mesa definida</option> : <option value="">Escolha a mesa</option>}
      {sorted.map((t) => (
        <option key={t.id} value={t.id}>
          Mesa {t.number} ({t.capacity} lugares{t.area ? ` · ${AREA_LABEL[t.area]}` : ''})
        </option>
      ))}
    </select>
  );
}

export default function ReservationsPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const role = user?.role;
  const isManager = ['admin', 'superadmin', 'cashier'].includes(role);
  const isAdmin = ['admin', 'superadmin'].includes(role);
  const canOpenOrder = ['admin', 'superadmin', 'waiter'].includes(role);

  const [day, setDay] = useState(todayLocal());
  const [filter, setFilter] = useState('all');
  const [pendingMode, setPendingMode] = useState(false); // todos os pendentes, de qualquer dia
  const [list, setList] = useState([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [occupancy, setOccupancy] = useState(null);
  const [showOccupancy, setShowOccupancy] = useState(false);
  const [tables, setTables] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(emptyForm(todayLocal()));
  const [conflict, setConflict] = useState(null);
  const [forceReason, setForceReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [openHistory, setOpenHistory] = useState(null);
  const [approving, setApproving] = useState(null);
  const [approveTable, setApproveTable] = useState('');
  const [approveConflict, setApproveConflict] = useState(null);
  const [approveReason, setApproveReason] = useState('');
  const [settings, setSettings] = useState(null);
  const [showSettings, setShowSettings] = useState(false);

  const load = useCallback(async () => {
    try {
      const [res, pend, occ] = await Promise.all([
        pendingMode ? reservationsAPI.pending() : reservationsAPI.list(day),
        reservationsAPI.pending(),
        reservationsAPI.occupancy(day),
      ]);
      setList(res.data);
      setPendingCount(pend.data.length);
      setOccupancy(occ.data);
    } catch (e) {
      toast.error(errorText(e, 'Erro ao carregar reservas'));
    } finally {
      setLoading(false);
    }
  }, [day, pendingMode]);

  useEffect(() => { load(); }, [load]);

  const loadTables = useCallback(() => {
    tablesAPI.getAll().then((r) => setTables([...r.data].sort((a, b) => a.number - b.number))).catch(() => {});
  }, []);

  useEffect(() => {
    loadTables();
    reservationsAPI.getSettings().then((r) => setSettings(r.data)).catch(() => {});
  }, [loadTables]);

  useEffect(() => {
    socketService.connect();
    socketService.on('reservations_updated', () => load());
    return () => socketService.off('reservations_updated');
  }, [load]);

  const openNew = () => {
    setEditing(null);
    setForm(emptyForm(day < todayLocal() ? todayLocal() : day));
    setConflict(null);
    setForceReason('');
    setShowForm(true);
  };

  const openEdit = (r) => {
    setEditing(r);
    setForm({
      customer_name: r.customer_name, customer_phone: fmtPhone(r.customer_phone), date: r.date, time: r.time,
      people: String(r.people), area: r.area || '', table_id: r.table_id || '', note: r.note || '',
    });
    setConflict(null);
    setForceReason('');
    setShowForm(true);
  };

  const save = async (force = false) => {
    const body = {
      customer_name: form.customer_name, customer_phone: form.customer_phone, date: form.date, time: form.time,
      people: parseInt(form.people, 10), area: form.area || null, table_id: form.table_id || null, note: form.note,
    };
    if (force) {
      if (!forceReason.trim()) { toast.error('Informe o motivo para salvar mesmo assim'); return; }
      body.force_reason = forceReason.trim();
    }
    setSaving(true);
    try {
      if (editing) await reservationsAPI.update(editing.id, body);
      else await reservationsAPI.create(body);
      toast.success(editing ? 'Reserva atualizada' : 'Reserva criada');
      setShowForm(false);
      if (!editing && form.date !== day) setDay(form.date); else load();
    } catch (e) {
      const detail = e?.response?.data?.detail;
      if (e?.response?.status === 409 && detail && typeof detail === 'object') setConflict(detail);
      else toast.error(errorText(e, 'Erro ao salvar reserva'));
    } finally {
      setSaving(false);
    }
  };

  const changeStatus = async (r, status) => {
    let note;
    if (status === 'rejected') {
      note = window.prompt(`Recusar o pedido de ${r.customer_name} (${r.time})?\nMotivo (obrigatório, fica no histórico):`, '');
      if (note === null) return;
      if (!note.trim()) { toast.error('Informe o motivo da recusa'); return; }
    } else if (status !== 'arrived') {
      const label = status === 'cancelled' ? 'Cancelar' : 'Marcar "Não compareceu" em';
      note = window.prompt(`${label} a reserva de ${r.customer_name} (${r.time})?\nObservação (opcional):`, '');
      if (note === null) return;
    }
    try {
      const res = await reservationsAPI.setStatus(r.id, status, note || undefined);
      const { table, table_had_open_order: hadOrder } = res.data;
      if (status === 'arrived' && table) {
        if (hadOrder) toast.warning(`Mesa ${table.number} já estava com comanda aberta. Confira antes de lançar.`);
        else toast.success(`${r.customer_name} chegou. Mesa ${table.number} aberta.`);
        if (canOpenOrder) { navigate(`/order/${table.id}`, { state: { table } }); return; }
      } else {
        toast.success(`Reserva: ${STATUS[status].label}`);
      }
      load();
    } catch (e) {
      toast.error(errorText(e, 'Erro ao atualizar reserva'));
    }
  };

  const openApprove = (r) => {
    setApproving(r);
    setApproveTable('');
    setApproveConflict(null);
    setApproveReason('');
  };

  const approve = async (force = false) => {
    if (!approveTable) { toast.error('Escolha a mesa'); return; }
    const extra = { table_id: approveTable };
    if (force) {
      if (!approveReason.trim()) { toast.error('Informe o motivo para aprovar mesmo assim'); return; }
      extra.force_reason = approveReason.trim();
    }
    try {
      await reservationsAPI.setStatus(approving.id, 'confirmed', undefined, extra);
      toast.success(`Reserva de ${approving.customer_name} aprovada. Confirme com o cliente pelo WhatsApp.`);
      setApproving(null);
      load();
    } catch (e) {
      const detail = e?.response?.data?.detail;
      if (e?.response?.status === 409 && detail && typeof detail === 'object') setApproveConflict(detail);
      else toast.error(errorText(e, 'Erro ao aprovar'));
    }
  };

  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setConflict(null); };
  const shown = filter === 'all' ? list : list.filter((r) => r.status === filter);
  const active = list.filter((r) => ['pending', 'confirmed', 'arrived'].includes(r.status));
  const people = active.reduce((sum, r) => sum + (r.people || 0), 0);

  return (
    <Layout title="Reservas">
      <div className="space-y-4" data-testid="reservations-page">
        {pendingCount > 0 && !pendingMode && (
          <button type="button" onClick={() => { setPendingMode(true); setFilter('all'); }}
            className="w-full text-left rounded-md border-2 border-amber-600 bg-amber-50 text-amber-900 p-3 flex items-center gap-2 font-semibold"
            data-testid="pending-banner">
            <Hourglass className="h-5 w-5 shrink-0" aria-hidden="true" />
            {pendingCount === 1 ? '1 pedido de reserva aguardando aprovação' : `${pendingCount} pedidos de reserva aguardando aprovação`}
            <span className="ml-auto underline text-sm">Ver pendentes</span>
          </button>
        )}

        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          {pendingMode ? (
            <div className="flex items-center gap-2">
              <Button variant="outline" onClick={() => setPendingMode(false)}>
                <ChevronLeft className="h-4 w-4 mr-1" /> Voltar para o dia
              </Button>
              <span className="font-semibold">Pedidos pendentes (todos os dias)</span>
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <Button variant="outline" size="icon" onClick={() => setDay(shiftDay(day, -1))} aria-label="Dia anterior">
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <Input type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)}
                className="w-40" data-testid="reservations-day" />
              <Button variant="outline" size="icon" onClick={() => setDay(shiftDay(day, 1))} aria-label="Próximo dia">
                <ChevronRight className="h-4 w-4" />
              </Button>
              {day !== todayLocal() && <Button variant="ghost" onClick={() => setDay(todayLocal())}>Hoje</Button>}
            </div>
          )}
          <div className="flex gap-2">
            {isAdmin && (
              <Button variant="outline" onClick={() => setShowSettings(true)} data-testid="reservation-settings-btn">
                <Settings2 className="h-4 w-4 mr-1" /> Configurações
              </Button>
            )}
            <Button onClick={openNew} data-testid="new-reservation-btn">
              <Plus className="h-4 w-4 mr-1" /> Nova reserva
            </Button>
          </div>
        </div>

        {!pendingMode && (
          <p className="text-sm text-muted-foreground capitalize">
            Noite de {dayLabel(day)} · {active.length} reserva(s) ativa(s) · {people} pessoa(s)
          </p>
        )}

        <div className="flex flex-wrap gap-1" role="group" aria-label="Filtrar por status">
          {FILTERS.map(([key, label]) => (
            <Button key={key} size="sm" variant={filter === key ? 'default' : 'outline'} onClick={() => setFilter(key)}
              aria-pressed={filter === key}>
              {label}
            </Button>
          ))}
        </div>

        {!pendingMode && occupancy && (
          <Card>
            <CardContent className="p-3">
              <button type="button" className="flex items-center gap-2 font-semibold w-full text-left"
                onClick={() => setShowOccupancy(!showOccupancy)} aria-expanded={showOccupancy}>
                <BarChart3 className="h-4 w-4" aria-hidden="true" />
                Ocupação por ambiente {showOccupancy ? '(esconder)' : '(ver)'}
                <span className="text-xs text-muted-foreground font-normal ml-auto">
                  janela de {occupancy.window_minutes} min
                </span>
              </button>
              {showOccupancy && (
                <div className="mt-3 space-y-3" data-testid="occupancy">
                  {occupancy.areas.map((a) => (
                    <div key={a.area}>
                      <p className="text-sm font-semibold">
                        {a.label} {a.capacity ? `(até ${a.capacity} pessoas)` : '(sem limite)'}
                      </p>
                      {a.slots.length === 0 ? <p className="text-xs text-muted-foreground">Fechado nesta noite.</p> : (
                        <div className="flex flex-wrap gap-1 mt-1">
                          {a.slots.map((s) => {
                            const full = a.capacity && s.people >= a.capacity;
                            return (
                              <span key={`${s.date}${s.time}`}
                                className={`text-xs rounded border px-2 py-1 ${full ? 'border-red-700 bg-red-50 text-red-800 font-semibold' : s.people ? 'border-amber-600 bg-amber-50' : ''}`}>
                                {s.time}: {s.people}{a.capacity ? ` de ${a.capacity}` : ' pessoas'}{full ? ' · lotado' : ''}
                              </span>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {loading ? (
          <div className="animate-pulse text-primary">Carregando reservas...</div>
        ) : shown.length === 0 ? (
          <Card><CardContent className="p-6 text-center text-muted-foreground">
            {pendingMode ? 'Nenhum pedido pendente.' : 'Nenhuma reserva com esse filtro nesta noite.'}
          </CardContent></Card>
        ) : (
          <div className="space-y-2">
            {shown.map((r) => (
              <Card key={r.id} data-testid={`reservation-${r.id}`}>
                <CardContent className="p-3 sm:p-4">
                  <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-heading text-lg flex items-center gap-1">
                          <Clock className="h-4 w-4" aria-hidden="true" />{r.time}
                        </span>
                        {(pendingMode || r.after_midnight) && (
                          <span className="text-xs text-muted-foreground flex items-center gap-1">
                            {r.after_midnight && <Moon className="h-3 w-3" aria-hidden="true" />}
                            {pendingMode ? `noite de ${shortDay(r.night)}` : ''}{r.after_midnight ? ' madrugada' : ''}
                          </span>
                        )}
                        <span className="font-semibold truncate">{r.customer_name}</span>
                        <StatusBadge status={r.status} />
                        {r.origin === 'online' && (
                          <Badge variant="outline" className="gap-1 text-xs"><Globe className="h-3 w-3" aria-hidden="true" />Pelo site</Badge>
                        )}
                      </div>
                      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
                        <span className="flex items-center gap-1"><Users className="h-3.5 w-3.5" aria-hidden="true" />{r.people} pessoa(s)</span>
                        <span>{r.area_label || 'Sem ambiente'}</span>
                        <span>{r.table_number != null ? `Mesa ${r.table_number}` : 'Sem mesa definida'}</span>
                        {r.customer_phone && (
                          <a href={`tel:${r.customer_phone}`} className="flex items-center gap-1 underline">
                            <Phone className="h-3.5 w-3.5" aria-hidden="true" />{fmtPhone(r.customer_phone)}
                          </a>
                        )}
                      </div>
                      {r.note && <p className="text-sm">{r.note}</p>}
                      <button type="button" className="text-xs text-muted-foreground flex items-center gap-1 hover:underline"
                        onClick={() => setOpenHistory(openHistory === r.id ? null : r.id)}>
                        <History className="h-3 w-3" aria-hidden="true" />
                        {openHistory === r.id ? 'Esconder histórico' : `Histórico (${(r.history || []).length})`}
                      </button>
                      {openHistory === r.id && (
                        <ul className="text-xs text-muted-foreground border-l pl-2 space-y-0.5">
                          {(r.history || []).map((h, i) => (
                            <li key={i}>
                              {fmtAt(h.at)}: <strong>{HISTORY_LABELS[h.action] || h.action}</strong> por {h.by_name || '?'}
                              {h.fields?.length ? ` (${h.fields.map((f) => FIELD_LABELS[f] || f).join(', ')})` : ''}
                              {h.reason ? `. Motivo: ${h.reason}` : ''}
                              {h.note ? `. Obs.: ${h.note}` : ''}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-2 sm:justify-end shrink-0">
                      {r.status === 'pending' && isManager && (
                        <>
                          <Button size="sm" onClick={() => openApprove(r)} data-testid={`approve-${r.id}`}>
                            <ThumbsUp className="h-4 w-4 mr-1" /> Aprovar
                          </Button>
                          <Button size="sm" variant="outline" className="text-destructive" onClick={() => changeStatus(r, 'rejected')}>
                            <Ban className="h-4 w-4 mr-1" /> Recusar
                          </Button>
                        </>
                      )}
                      {r.status === 'pending' && !isManager && (
                        <span className="text-xs text-muted-foreground">Aguardando admin ou caixa</span>
                      )}
                      {r.status === 'confirmed' && (
                        <Button size="sm" onClick={() => changeStatus(r, 'arrived')} data-testid={`arrived-${r.id}`}>
                          <CheckCircle2 className="h-4 w-4 mr-1" /> Chegou
                        </Button>
                      )}
                      {['pending', 'confirmed'].includes(r.status) && (
                        <Button size="sm" variant="outline" onClick={() => openEdit(r)}>
                          <Pencil className="h-4 w-4 mr-1" /> Editar
                        </Button>
                      )}
                      {r.status === 'confirmed' && isManager && (
                        <>
                          <Button size="sm" variant="outline" onClick={() => changeStatus(r, 'no_show')}>
                            <UserX className="h-4 w-4 mr-1" /> Não compareceu
                          </Button>
                          <Button size="sm" variant="outline" className="text-destructive" onClick={() => changeStatus(r, 'cancelled')}>
                            <XCircle className="h-4 w-4 mr-1" /> Cancelar
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      {/* Nova / editar */}
      <Dialog open={showForm} onOpenChange={setShowForm}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{editing ? 'Editar reserva' : 'Nova reserva'}</DialogTitle>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-3">
            <div className="col-span-2">
              <Label htmlFor="r-name">Nome</Label>
              <Input id="r-name" value={form.customer_name} onChange={set('customer_name')} maxLength={80} />
            </div>
            <div className="col-span-2">
              <Label htmlFor="r-phone">Telefone (WhatsApp, com DDD; opcional)</Label>
              <Input id="r-phone" type="tel" value={form.customer_phone} onChange={set('customer_phone')} placeholder="(16) 99999-9999" />
            </div>
            <div>
              <Label htmlFor="r-date">Data</Label>
              <Input id="r-date" type="date" value={form.date} onChange={set('date')} />
            </div>
            <div>
              <Label htmlFor="r-time">Hora</Label>
              <Input id="r-time" type="time" value={form.time} onChange={set('time')} />
            </div>
            <div>
              <Label htmlFor="r-people">Pessoas</Label>
              <Input id="r-people" type="number" min={1} max={100} value={form.people} onChange={set('people')} />
            </div>
            <div>
              <Label htmlFor="r-area">Ambiente</Label>
              <select id="r-area" value={form.area} onChange={set('area')}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm">
                <option value="">Escolha</option>
                {AREAS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
            {editing?.status !== 'pending' && (
              <div className="col-span-2">
                <Label htmlFor="r-table">Mesa</Label>
                <TableSelect id="r-table" value={form.table_id} onChange={set('table_id')} tables={tables} area={form.area} allowEmpty />
              </div>
            )}
            <div className="col-span-2">
              <Label htmlFor="r-note">Observação</Label>
              <Textarea id="r-note" value={form.note} onChange={set('note')} maxLength={300} rows={2} />
            </div>
            <p className="col-span-2 text-xs text-muted-foreground">
              Nome e telefone são dados pessoais: use só para a reserva.
            </p>
          </div>

          {conflict && (
            <div className="rounded-md border border-amber-600 bg-amber-50 p-3 text-sm space-y-2" role="alert">
              <p className="flex items-start gap-1 font-medium text-amber-900">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
                {conflict.message}
              </p>
              {conflict.can_force ? (
                <>
                  <Label htmlFor="r-force">Motivo para salvar mesmo assim (fica no histórico)</Label>
                  <Input id="r-force" value={forceReason} onChange={(e) => setForceReason(e.target.value)} maxLength={200}
                    placeholder="Ex.: mesas juntadas, cadeiras extras" />
                </>
              ) : (
                <p className="text-amber-900">Escolha outra mesa, ambiente ou horário. Só admin ou caixa podem salvar mesmo assim.</p>
              )}
            </div>
          )}

          <DialogFooter>
            <Button variant="outline" onClick={() => setShowForm(false)}>Fechar</Button>
            {conflict?.can_force ? (
              <Button onClick={() => save(true)} disabled={saving}>Salvar mesmo assim</Button>
            ) : (
              <Button onClick={() => save(false)} disabled={saving || !!conflict}>Salvar</Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Aprovar pedido: escolher a mesa */}
      <Dialog open={!!approving} onOpenChange={(o) => !o && setApproving(null)}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>Aprovar reserva</DialogTitle></DialogHeader>
          {approving && (
            <div className="space-y-3 text-sm">
              <p>
                <strong>{approving.customer_name}</strong> · {shortDay(approving.night)} às {approving.time} ·{' '}
                {approving.people} pessoa(s) · {approving.area_label}
              </p>
              <div>
                <Label htmlFor="ap-table">Mesa</Label>
                <TableSelect id="ap-table" value={approveTable} tables={tables} area={approving.area}
                  onChange={(e) => { setApproveTable(e.target.value); setApproveConflict(null); }} />
              </div>
              {approveConflict && (
                <div className="rounded-md border border-amber-600 bg-amber-50 p-3 space-y-2" role="alert">
                  <p className="flex items-start gap-1 font-medium text-amber-900">
                    <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />{approveConflict.message}
                  </p>
                  <Label htmlFor="ap-force">Motivo para aprovar mesmo assim (fica no histórico)</Label>
                  <Input id="ap-force" value={approveReason} onChange={(e) => setApproveReason(e.target.value)} maxLength={200} />
                </div>
              )}
              <p className="text-xs text-muted-foreground">Depois de aprovar, avise o cliente pelo WhatsApp.</p>
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setApproving(null)}>Fechar</Button>
            {approveConflict
              ? <Button onClick={() => approve(true)}>Aprovar mesmo assim</Button>
              : <Button onClick={() => approve(false)} data-testid="approve-confirm">Aprovar</Button>}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {isAdmin && settings && (
        <SettingsDialog open={showSettings} onClose={() => setShowSettings(false)} settings={settings}
          tables={tables}
          onSaved={(s) => { setSettings(s); loadTables(); load(); }} />
      )}
    </Layout>
  );
}

function SettingsDialog({ open, onClose, settings, tables, onSaved }) {
  const [draft, setDraft] = useState(null);
  const [tableAreas, setTableAreas] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setDraft({
      ...settings,
      closed_text: (settings.closed_dates || []).join(', '),
      caps: Object.fromEntries(AREAS.map(([k]) => [k, settings.capacities?.[k] ?? ''])),
    });
    setTableAreas(Object.fromEntries(tables.map((t) => [t.id, t.area || ''])));
  }, [open, settings, tables]);

  if (!draft) return null;
  const num = (key) => (e) => setDraft({ ...draft, [key]: e.target.value });
  const setDay = (d, value) => setDraft({ ...draft, schedule: { ...draft.schedule, [d]: value } });

  const save = async () => {
    const toInt = (v) => parseInt(v, 10);
    const body = {
      schedule: draft.schedule,
      closed_dates: draft.closed_text.split(/[,\s]+/).map((s) => s.trim()).filter(Boolean),
      tolerance_minutes: toInt(draft.tolerance_minutes),
      conflict_window_minutes: toInt(draft.conflict_window_minutes),
      slot_interval_minutes: toInt(draft.slot_interval_minutes),
      last_slot_before_close_minutes: toInt(draft.last_slot_before_close_minutes),
      online_enabled: !!draft.online_enabled,
      online_max_people: toInt(draft.online_max_people),
      online_max_days_ahead: toInt(draft.online_max_days_ahead),
      online_min_notice_minutes: toInt(draft.online_min_notice_minutes),
      capacities: Object.fromEntries(AREAS.map(([k]) => [k, draft.caps[k] === '' ? null : toInt(draft.caps[k])])),
    };
    setSaving(true);
    try {
      const res = await reservationsAPI.saveSettings(body);
      const changed = tables.filter((t) => (t.area || '') !== (tableAreas[t.id] || ''));
      await Promise.all(changed.map((t) => tablesAPI.update(t.id, { area: tableAreas[t.id] || null })));
      toast.success('Configurações de reservas salvas');
      onSaved({ ...settings, ...res.data });
      onClose();
    } catch (e) {
      toast.error(errorText(e, 'Erro ao salvar'));
    } finally {
      setSaving(false);
    }
  };

  const field = (key, label, help) => (
    <div>
      <Label htmlFor={`cfg-${key}`}>{label}</Label>
      <Input id={`cfg-${key}`} type="number" value={draft[key]} onChange={num(key)} />
      {help && <p className="text-xs text-muted-foreground">{help}</p>}
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader><DialogTitle>Configurações de reservas</DialogTitle></DialogHeader>
        <div className="space-y-5 text-sm">
          <section>
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-semibold">Horário de funcionamento</h3>
              <Button size="sm" variant="outline" onClick={() => setDraft({ ...draft, schedule: { ...CURRENT_HOURS } })}>
                Preencher com o horário atual
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">Fechamento depois da meia-noite vale para a mesma noite (ex.: sexta 19:00 às 01:00).</p>
            <div className="mt-2 space-y-1">
              {WEEKDAYS.map(([d, label]) => {
                const h = draft.schedule?.[d];
                return (
                  <div key={d} className="flex flex-wrap items-center gap-2">
                    <label className="w-28 flex items-center gap-2">
                      <input type="checkbox" checked={!!h}
                        onChange={(e) => setDay(d, e.target.checked ? { open: '19:00', close: '00:00' } : null)} />
                      {label}
                    </label>
                    {h ? (
                      <>
                        <Input type="time" className="w-28" value={h.open} aria-label={`${label}: abre`}
                          onChange={(e) => setDay(d, { ...h, open: e.target.value })} />
                        <span>às</span>
                        <Input type="time" className="w-28" value={h.close} aria-label={`${label}: fecha`}
                          onChange={(e) => setDay(d, { ...h, close: e.target.value })} />
                      </>
                    ) : <span className="text-muted-foreground">Fechado</span>}
                  </div>
                );
              })}
            </div>
            <div className="mt-2">
              <Label htmlFor="cfg-closed">Datas fechadas (AAAA-MM-DD, separadas por vírgula)</Label>
              <Input id="cfg-closed" value={draft.closed_text} placeholder="2026-12-24, 2026-12-31"
                onChange={(e) => setDraft({ ...draft, closed_text: e.target.value })} />
            </div>
          </section>

          <section className="grid grid-cols-2 gap-3">
            {field('tolerance_minutes', 'Tolerância de atraso (min)', 'Aparece para o cliente na página de reservas.')}
            {field('conflict_window_minutes', 'Janela da reserva (min)', 'Quanto tempo a reserva ocupa a mesa e o ambiente.')}
            {field('slot_interval_minutes', 'Intervalo entre horários (min)')}
            {field('last_slot_before_close_minutes', 'Último horário antes de fechar (min)')}
          </section>

          <section>
            <h3 className="font-semibold">Capacidade por ambiente (pessoas ao mesmo tempo)</h3>
            <p className="text-xs text-muted-foreground">Em branco: sem limite.</p>
            <div className="grid grid-cols-3 gap-3 mt-1">
              {AREAS.map(([k, l]) => (
                <div key={k}>
                  <Label htmlFor={`cap-${k}`}>{l}</Label>
                  <Input id={`cap-${k}`} type="number" min={1} value={draft.caps[k]}
                    onChange={(e) => setDraft({ ...draft, caps: { ...draft.caps, [k]: e.target.value } })} />
                </div>
              ))}
            </div>
          </section>

          <section>
            <h3 className="font-semibold">Página pública (/reservar)</h3>
            <label className="flex items-center gap-2 mt-1">
              <input type="checkbox" checked={!!draft.online_enabled}
                onChange={(e) => setDraft({ ...draft, online_enabled: e.target.checked })} />
              Receber pedidos de reserva pelo site
            </label>
            <div className="grid grid-cols-3 gap-3 mt-2">
              {field('online_max_people', 'Máx. pessoas por pedido')}
              {field('online_max_days_ahead', 'Dias à frente')}
              {field('online_min_notice_minutes', 'Antecedência mínima (min)')}
            </div>
            <p className="text-xs text-muted-foreground mt-1">O WhatsApp da loja é o de Configurações › Restaurante › "WhatsApp da loja (com DDD)".</p>
          </section>

          <section>
            <h3 className="font-semibold">Ambiente de cada mesa</h3>
            <p className="text-xs text-muted-foreground">Na aprovação, as mesas do ambiente pedido aparecem primeiro.</p>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 mt-1">
              {tables.map((t) => (
                <label key={t.id} className="flex items-center gap-2">
                  <span className="w-16">Mesa {t.number}</span>
                  <select value={tableAreas[t.id] || ''} aria-label={`Ambiente da mesa ${t.number}`}
                    onChange={(e) => setTableAreas({ ...tableAreas, [t.id]: e.target.value })}
                    className="flex h-9 w-full rounded-md border border-input bg-background px-2 text-sm">
                    <option value="">—</option>
                    {AREAS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </label>
              ))}
            </div>
          </section>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Fechar</Button>
          <Button onClick={save} disabled={saving}>Salvar</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
