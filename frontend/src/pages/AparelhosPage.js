import React, { useCallback, useEffect, useState } from 'react';
import Layout from '../components/Layout';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../components/ui/dialog';
import { devicesAPI } from '../lib/api';
import { SETORES, haQuanto } from '../lib/aparelhos';
import { toast } from 'sonner';
import { KeyRound, MonitorSmartphone, MonitorX, Plus } from 'lucide-react';

const erroDe = (err, padrao) => {
  const d = err?.response?.data?.detail;
  return typeof d === 'string' ? d : padrao;
};

const dataHora = (iso) => new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

// Aparelhos fixos (só superadmin): cadastra o tablet, mostra o código de ativação,
// o último uso e desconecta na hora.
export default function AparelhosPage() {
  const [aparelhos, setAparelhos] = useState([]);
  const [carregando, setCarregando] = useState(true);
  const [novoAberto, setNovoAberto] = useState(false);
  const [nome, setNome] = useState('');
  const [setor, setSetor] = useState('kitchen');
  const [salvando, setSalvando] = useState(false);
  const [codigo, setCodigo] = useState(null); // { nome, code, expira }
  const [desconectar, setDesconectar] = useState(null);

  const carregar = useCallback(async () => {
    try {
      const { data } = await devicesAPI.getAll();
      setAparelhos(data);
    } catch (err) {
      toast.error(erroDe(err, 'Erro ao carregar aparelhos'));
    } finally {
      setCarregando(false);
    }
  }, []);

  useEffect(() => { carregar(); }, [carregar]);

  const mostrarCodigo = (data) => setCodigo({
    nome: data.device.name, code: data.code, expira: Date.now() + data.expires_in * 1000,
  });

  const criar = async (e) => {
    e.preventDefault();
    if (!nome.trim() || salvando) return;
    setSalvando(true);
    try {
      const { data } = await devicesAPI.create({ name: nome.trim(), sector: setor });
      setNovoAberto(false);
      setNome('');
      mostrarCodigo(data);
      carregar();
    } catch (err) {
      toast.error(erroDe(err, 'Erro ao cadastrar aparelho'));
    } finally {
      setSalvando(false);
    }
  };

  const gerarCodigo = async (aparelho) => {
    try {
      const { data } = await devicesAPI.newCode(aparelho.id);
      mostrarCodigo(data);
      carregar();
    } catch (err) {
      toast.error(erroDe(err, 'Erro ao gerar código'));
    }
  };

  const confirmarDesconectar = async () => {
    const alvo = desconectar;
    setDesconectar(null);
    try {
      await devicesAPI.revoke(alvo.id);
      toast.success(`${alvo.name} desconectado`);
      carregar();
    } catch (err) {
      toast.error(erroDe(err, 'Erro ao desconectar'));
    }
  };

  const ativos = aparelhos.filter((a) => !a.revoked_at);
  const desligados = aparelhos.filter((a) => a.revoked_at)
    .sort((a, b) => String(b.revoked_at).localeCompare(String(a.revoked_at)));

  return (
    <Layout title="Aparelhos">
      <div className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground max-w-xl">
            Tablet ou computador fixo da Cozinha, do Bar ou da Churrasqueira. Ele entra com um código, não
            vence e só abre as telas do setor. Para ativar, abra <strong>/ativar</strong> nele. O da Cozinha
            abre duas janelas: <strong>/kds/kitchen</strong> e <strong>/kds/grill</strong>.
          </p>
          <Button onClick={() => setNovoAberto(true)} data-testid="aparelho-novo">
            <Plus className="h-4 w-4 mr-2" /> Novo aparelho
          </Button>
        </div>

        {carregando ? (
          <p className="text-muted-foreground">Carregando...</p>
        ) : ativos.length === 0 ? (
          <Card><CardContent className="py-8 text-center text-muted-foreground">Nenhum aparelho cadastrado.</CardContent></Card>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {ativos.map((a) => (
              <Card key={a.id} data-testid={`aparelho-${a.id}`}>
                <CardHeader className="pb-2">
                  <CardTitle className="text-lg flex items-center gap-2">
                    <MonitorSmartphone className="h-5 w-5 shrink-0" />
                    <span className="truncate">{a.name}</span>
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex flex-wrap gap-2 items-center">
                    <Badge variant="secondary">{a.sector_label}</Badge>
                    {a.code_pending ? (
                      <Badge variant="outline">Esperando ativar</Badge>
                    ) : !a.activated_at ? (
                      <Badge variant="outline">Código vencido</Badge>
                    ) : null}
                  </div>
                  <p className="text-sm text-muted-foreground" data-testid={`aparelho-uso-${a.id}`}>
                    Último uso: {haQuanto(a.last_used_at)}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button variant="outline" size="sm" className="flex-1" onClick={() => gerarCodigo(a)}
                      data-testid={`aparelho-codigo-${a.id}`}>
                      <KeyRound className="h-4 w-4 mr-2" /> Código novo
                    </Button>
                    <Button variant="destructive" size="sm" className="flex-1" onClick={() => setDesconectar(a)}
                      aria-label={`Desconectar ${a.name}`} data-testid={`aparelho-desconectar-${a.id}`}>
                      <MonitorX className="h-4 w-4 mr-2" /> Desconectar
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}

        {desligados.length > 0 && (
          <details open className="text-sm text-muted-foreground" data-testid="aparelhos-desconectados">
            <summary className="cursor-pointer">Desconectados ({desligados.length})</summary>
            <ul className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {desligados.map((a) => (
                <li key={a.id} className="rounded-lg border p-3" data-testid={`aparelho-desligado-${a.id}`}>
                  <p className="font-medium text-foreground">{a.name} · {a.sector_label}</p>
                  <p>{a.activated_at
                    ? `Ativado em ${dataHora(a.activated_at)}, com o código de ${a.activated_by_name || '?'}`
                    : 'Nunca foi ativado'}</p>
                  <p>Último uso: {a.last_used_at ? dataHora(a.last_used_at) : 'nunca'}</p>
                  <p>Desconectado em {dataHora(a.revoked_at)} por {a.revoked_by_name || '?'}</p>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>

      <Dialog open={novoAberto} onOpenChange={setNovoAberto}>
        <DialogContent>
          <DialogHeader><DialogTitle>Novo aparelho</DialogTitle></DialogHeader>
          <form onSubmit={criar} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="aparelho-nome">Nome</Label>
              <Input id="aparelho-nome" value={nome} maxLength={40} onChange={(e) => setNome(e.target.value)}
                placeholder="Tablet da cozinha" data-testid="aparelho-nome" />
            </div>
            <div className="space-y-2">
              <Label>Setor</Label>
              <Select value={setor} onValueChange={setSetor}>
                <SelectTrigger data-testid="aparelho-setor"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {SETORES.map((s) => <SelectItem key={s.value} value={s.value}>{s.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <DialogFooter>
              <Button type="submit" disabled={!nome.trim() || salvando} data-testid="aparelho-salvar">Cadastrar</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={!!codigo} onOpenChange={(aberto) => { if (!aberto) setCodigo(null); }}>
        <DialogContent>
          <DialogHeader><DialogTitle>Código de {codigo?.nome}</DialogTitle></DialogHeader>
          <p className="text-center font-mono text-4xl tracking-widest py-4 select-all" data-testid="aparelho-codigo-mostrado">
            {codigo?.code}
          </p>
          <p className="text-sm text-muted-foreground text-center">
            No tablet, abra <strong>/ativar</strong> e digite o código. Vale 10 minutos e uma vez só.
            Ele não aparece de novo: se perder, gere outro.
          </p>
          <DialogFooter><Button onClick={() => setCodigo(null)}>Pronto</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!desconectar} onOpenChange={(aberto) => { if (!aberto) setDesconectar(null); }}>
        <DialogContent>
          <DialogHeader><DialogTitle>Desconectar {desconectar?.name}?</DialogTitle></DialogHeader>
          <p className="text-sm text-muted-foreground">
            A tela de <strong>{desconectar?.name}</strong> sai na hora e vai pedir um código novo. Para usar de
            novo, cadastre outro aparelho. O registro fica em Desconectados.
          </p>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDesconectar(null)}>Voltar</Button>
            <Button variant="destructive" onClick={confirmarDesconectar} data-testid="aparelho-confirmar-desconectar">
              Desconectar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Layout>
  );
}
