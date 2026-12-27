import React, { useState, useEffect } from 'react';
import Layout from '../components/Layout';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../components/ui/dialog';
import { Switch } from '../components/ui/switch';
import PermissoesDaConta from '../components/PermissoesDaConta';
import { authorizationAPI, usersAPI } from '../lib/api';
import { sugerirUsuario, usuarioValido } from '../lib/usuario';
import { useAuth } from '../contexts/AuthContext';
import { abrirCriarPin, ehAdmin } from '../lib/autorizacao';
import { NOME_MODELO, mudancas, resumoDaConta, tem } from '../lib/permissoes';
import { toast } from 'sonner';
import { Plus, Pencil, Trash2, Users, MonitorX, KeyRound, History } from 'lucide-react';

// PR 3: a função vira MODELO (as telas de partida); por pessoa, só os ajustes.
const ICONE_MODELO = {
  superadmin: '⭐', admin: '👑', waiter: '🍽️', cashier: '💰', kitchen: '👨‍🍳', bar: '🍸', grill: '🔥',
};
const ORDEM_MODELOS = ['waiter', 'cashier', 'kitchen', 'bar', 'grill', 'admin', 'superadmin'];
const CARGOS = ['admin', 'superadmin'];
const FORM_VAZIO = { name: '', username: '', email: '', password: '', role: 'waiter', is_active: true, liberados: [], retirados: [] };

const quando = (iso) => {
  try {
    return new Date(iso).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit',
      year: '2-digit', hour: '2-digit', minute: '2-digit' });
  } catch (_) { return ''; }
};

export default function UsersPage() {
  const { user: eu, updateUser } = useAuth();
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [form, setForm] = useState(FORM_VAZIO);
  const [catalogo, setCatalogo] = useState(null);
  const [historico, setHistorico] = useState(null); // null = fechado

  // Nome digitado em usuário novo: sugere o usuário curto até a pessoa mexer nele.
  const [usuarioEditado, setUsuarioEditado] = useState(false);
  const trocarNome = (name) => setForm((atual) => ({
    ...atual,
    name,
    username: usuarioEditado ? atual.username : sugerirUsuario(name, users.map((u) => u.username)),
  }));

  useEffect(() => {
    fetchUsers();
    usersAPI.catalog().then(({ data }) => setCatalogo(data)).catch(() => toast.error('Erro ao carregar as telas'));
  }, []);

  // Gerente: só contas e modelos da equipe. Superadmin: todos, inclusive dar cargo.
  const darCargo = !!catalogo?.posso_dar_cargo;
  // A própria conta: nome, usuário e senha sempre; as telas, nunca (o servidor também recusa).
  const podeMexer = (conta) => conta.id === eu?.id || darCargo || !CARGOS.includes(conta.role);
  const modelos = ORDEM_MODELOS.filter((m) => darCargo || !CARGOS.includes(m));
  const editandoASi = !!editingUser && editingUser.id === eu?.id;
  const trocarModelo = (role) => setForm((atual) => ({ ...atual, role, liberados: [], retirados: [] }));

  const abrirHistorico = async () => {
    setHistorico([]);
    try {
      const { data } = await usersAPI.history(editingUser.id);
      setHistorico(data);
    } catch (error) {
      setHistorico(null);
      toast.error(error.response?.data?.detail || 'Erro ao carregar o histórico');
    }
  };

  const fetchUsers = async () => {
    try {
      const response = await usersAPI.getAll();
      setUsers(response.data);
    } catch (error) {
      toast.error('Erro ao carregar usuários');
    } finally {
      setLoading(false);
    }
  };

  const openDialog = (user = null) => {
    if (user) {
      setEditingUser(user);
      setUsuarioEditado(true);
      setForm({
        name: user.name,
        username: user.username || '',
        email: user.email || '',
        password: '',
        role: user.role,
        is_active: user.is_active,
        liberados: user.liberados || [],
        retirados: user.retirados || [],
      });
    } else {
      setEditingUser(null);
      setUsuarioEditado(false);
      setForm(FORM_VAZIO);
    }
    setHistorico(null);
    setIsDialogOpen(true);
  };

  const handleSave = async () => {
    if (!form.name.trim() || (!editingUser && !form.password)) {
      toast.error('Preencha todos os campos obrigatórios');
      return;
    }
    if (!form.username.trim() && !form.email.trim()) {
      toast.error('Informe o usuário (ex.: ana.emaus) ou o e-mail');
      return;
    }
    if (form.username.trim() && !usuarioValido(form.username)) {
      toast.error('Usuário inválido: letras ou números separados por ponto (ex.: ana.emaus)');
      return;
    }

    try {
      if (editingUser) {
        const updateData = { ...form };
        if (!updateData.password) delete updateData.password;
        await usersAPI.update(editingUser.id, updateData);
        toast.success('Usuário atualizado!');
      } else {
        await usersAPI.create(form);
        toast.success('Usuário criado!');
      }
      setIsDialogOpen(false);
      fetchUsers();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao salvar usuário');
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Deseja desativar este usuário? Ele não conseguirá mais entrar.')) return;

    try {
      await usersAPI.delete(id);
      toast.success('Usuário desativado');
      fetchUsers();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao desativar usuário');
    }
  };

  const handleRevokeSessions = async (user) => {
    if (!window.confirm(`Desconectar todas as telas de ${user.name}? Quem estiver usando precisará entrar de novo.`)) return;
    try {
      const { data } = await usersAPI.revokeSessions(user.id);
      toast.success(`Telas desconectadas (${data.revoked_sessions} sessão(ões))`);
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao desconectar as telas');
    }
  };

  const handleResetPin = async (user) => {
    if (!window.confirm(`Zerar o PIN de ${user.name}? O PIN atual para de valer e será preciso criar outro.`)) return;
    try {
      await authorizationAPI.resetPin(user.id);
      toast.success('PIN zerado');
      if (user.id === eu?.id) updateUser({ has_pin: false });
      fetchUsers();
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao zerar o PIN');
    }
  };

  const getRoleBadgeColor = (role) => {
    const colors = {
      superadmin: 'bg-amber-100 text-amber-900 dark:bg-amber-900/30 dark:text-amber-200',
      admin: 'bg-purple-100 text-purple-800 dark:bg-purple-900/30 dark:text-purple-300',
      waiter: 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300',
      cashier: 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-300',
      kitchen: 'bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-300',
      bar: 'bg-pink-100 text-pink-800 dark:bg-pink-900/30 dark:text-pink-300',
      grill: 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-300',
    };
    return colors[role] || 'bg-gray-100 text-gray-800';
  };

  if (loading) {
    return (
      <Layout title="Usuários">
        <div className="flex items-center justify-center h-64">
          <div className="animate-pulse text-primary font-heading text-xl">
            Carregando...
          </div>
        </div>
      </Layout>
    );
  }

  return (
    <Layout title="Usuários">
      <div className="space-y-6" data-testid="users-page">
        {/* Header */}
        <div className="flex justify-between items-center">
          <p className="text-muted-foreground">
            {users.length} usuário(s) cadastrado(s)
          </p>
          <Button onClick={() => openDialog()} data-testid="add-user-btn">
            <Plus className="h-4 w-4 mr-2" />
            Novo Usuário
          </Button>
        </div>

        {/* Users Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {users.map(user => (
            <Card key={user.id} className="card-hover" data-testid={`user-card-${user.id}`}>
              <CardContent className="p-4">
                <div className="flex items-start justify-between mb-4">
                  <div className="flex items-center gap-3">
                    <div className="h-12 w-12 rounded-full bg-primary/20 flex items-center justify-center">
                      <span className="font-heading text-xl text-primary">
                        {user.name.charAt(0)}
                      </span>
                    </div>
                    <div>
                      <h3 className="font-medium">{user.name}</h3>
                      {user.username && (
                        <p className="text-sm text-muted-foreground" data-testid={`user-username-${user.id}`}>{user.username}</p>
                      )}
                      {user.email && <p className="text-xs text-muted-foreground">{user.email}</p>}
                    </div>
                  </div>
                  <Badge className={getRoleBadgeColor(user.role)}>
                    {NOME_MODELO[user.role] || user.role}
                  </Badge>
                </div>

                {catalogo && ((user.liberados || []).length > 0 || (user.retirados || []).length > 0) && (
                  <p className="text-sm mb-3" data-testid={`user-resumo-${user.id}`}>{resumoDaConta(catalogo, user)}</p>
                )}

                <div className="flex items-center justify-between text-sm mb-4">
                  <span className="text-muted-foreground">Status:</span>
                  <Badge variant={user.is_active ? 'default' : 'secondary'}>
                    {user.is_active ? 'Ativo' : 'Inativo'}
                  </Badge>
                </div>

                {ehAdmin(user) && typeof user.has_pin === 'boolean' && (
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm mb-4" data-testid={`user-pin-${user.id}`}>
                    <span className="text-muted-foreground">PIN:</span>
                    <span className="flex flex-wrap items-center justify-end gap-2">
                      <Badge variant={user.has_pin ? 'default' : 'secondary'}>{user.has_pin ? 'Criado' : 'Sem PIN'}</Badge>
                      {user.id === eu?.id && (
                        <Button variant="outline" size="sm" onClick={abrirCriarPin} data-testid="change-my-pin">
                          {user.has_pin ? 'Trocar' : 'Criar'}
                        </Button>
                      )}
                      {tem(eu, 'aparelhos') && user.has_pin && (
                        <Button variant="outline" size="sm" onClick={() => handleResetPin(user)}
                          data-testid={`reset-pin-${user.id}`}>
                          <KeyRound className="h-4 w-4 mr-1" />Zerar
                        </Button>
                      )}
                    </span>
                  </div>
                )}

                {podeMexer(user) && <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1"
                    onClick={() => openDialog(user)}
                    data-testid={`edit-user-${user.id}`}
                  >
                    <Pencil className="h-4 w-4 mr-2" />
                    Editar
                  </Button>
                  {/* Todos os perfis têm sessão que se renova: qualquer um pode ser desconectado. */}
                  <Button
                    variant="outline"
                    size="sm"
                    title="Desconectar telas"
                    onClick={() => handleRevokeSessions(user)}
                    data-testid={`revoke-sessions-${user.id}`}
                  >
                    <MonitorX className="h-4 w-4" />
                  </Button>
                  {user.id !== eu?.id && (
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-destructive"
                      onClick={() => handleDelete(user.id)}
                      data-testid={`delete-user-${user.id}`}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  )}
                </div>}
              </CardContent>
            </Card>
          ))}
        </div>

        {users.length === 0 && (
          <div className="text-center py-12">
            <Users className="h-12 w-12 mx-auto text-muted-foreground mb-4" />
            <p className="text-muted-foreground">Nenhum usuário cadastrado</p>
          </div>
        )}

        {/* Dialog */}
        <Dialog open={isDialogOpen} onOpenChange={setIsDialogOpen}>
          <DialogContent className="max-h-[92vh] overflow-y-auto">
            <DialogHeader>
              <DialogTitle className="font-heading">
                {editingUser ? 'Editar Usuário' : 'Novo Usuário'}
              </DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div className="space-y-2">
                <Label>Nome *</Label>
                <Input
                  value={form.name}
                  onChange={(e) => trocarNome(e.target.value)}
                  data-testid="user-name-input"
                />
              </div>
              <div className="space-y-2">
                <Label>Usuário</Label>
                <Input
                  value={form.username}
                  placeholder="ana.emaus"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  onChange={(e) => { setUsuarioEditado(true); setForm({ ...form, username: e.target.value }); }}
                  data-testid="user-username-input"
                />
                <p className="text-xs text-muted-foreground">É o que a pessoa digita para entrar. Sem acento, com ponto.</p>
              </div>
              <div className="space-y-2">
                <Label>E-mail (opcional)</Label>
                <Input
                  type="email"
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  data-testid="user-email-input"
                />
              </div>
              <div className="space-y-2">
                <Label>{editingUser ? 'Nova Senha (deixe em branco para manter)' : 'Senha *'}</Label>
                <Input
                  type="password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  data-testid="user-password-input"
                />
              </div>
              <div className="space-y-2">
                <Label>Modelo</Label>
                <Select value={form.role} onValueChange={trocarModelo} disabled={editandoASi}>
                  <SelectTrigger data-testid="user-role-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {modelos.map((m) => (
                      <SelectItem key={m} value={m}>
                        {ICONE_MODELO[m]} {NOME_MODELO[m]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">
                  O modelo marca as telas de partida e a tela de entrada. Ajuste abaixo só para esta pessoa.
                  {CARGOS.includes(form.role) && ' Gerente e superadmin autorizam com PIN.'}
                </p>
              </div>
              <PermissoesDaConta catalogo={catalogo} form={form} onChange={setForm}
                travado={editandoASi ? 'Você não muda as suas próprias telas: peça a quem cuida dos usuários.' : ''} />
              <div className="flex items-center gap-2">
                <Switch
                  checked={form.is_active}
                  onCheckedChange={(v) => setForm({ ...form, is_active: v })}
                />
                <Label>Usuário ativo</Label>
              </div>
            </div>
            {editingUser && (
              <div className="space-y-2 border-t pt-3" data-testid="user-historico">
                {historico === null ? (
                  <Button type="button" variant="ghost" size="sm" onClick={abrirHistorico} data-testid="abrir-historico">
                    <History className="h-4 w-4 mr-1" /> Ver histórico de permissões
                  </Button>
                ) : (
                  <>
                    <p className="text-sm font-medium">Histórico de permissões</p>
                    {historico.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma mudança registrada.</p>}
                    <ul className="space-y-2">
                      {historico.map((h) => (
                        <li key={h.id} className="rounded border p-2 text-sm">
                          <p className="text-xs text-muted-foreground">{quando(h.em)} · por {h.por_name}</p>
                          {mudancas(catalogo, h.antes, h.depois).map((linha) => <p key={linha}>{linha}</p>)}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}
            <DialogFooter>
              <Button variant="outline" onClick={() => setIsDialogOpen(false)}>
                Cancelar
              </Button>
              <Button onClick={handleSave} data-testid="save-user-btn">
                Salvar
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>
    </Layout>
  );
}
