import React, { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { Loader2, MonitorSmartphone } from 'lucide-react';
import { Logo } from '../components/Logo';
import { codigoCompleto, formatarCodigo, rotaDoSetor } from '../lib/aparelhos';

// /ativar: o tablet da Cozinha, do Bar ou da Churrasqueira entra com o código que o
// superadmin gerou em Aparelhos. Sem senha de ninguém no tablet.
export default function AtivarAparelhoPage() {
  const { ativarAparelho, user } = useAuth();
  const navigate = useNavigate();
  const tela = useSearchParams()[0].get('tela'); // a tela em que esta janela estava
  const [codigo, setCodigo] = useState('');
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    if (user?.is_device) navigate(rotaDoSetor(user.role, tela), { replace: true });
  }, [user, navigate, tela]);

  const enviar = async (e) => {
    e.preventDefault();
    if (!codigoCompleto(codigo) || enviando) return;
    setEnviando(true);
    setErro('');
    try {
      const aparelho = await ativarAparelho(codigo);
      navigate(rotaDoSetor(aparelho.role, tela), { replace: true });
    } catch (err) {
      const detail = err?.response?.data?.detail;
      setErro(typeof detail === 'string' ? detail : 'Sem conexão. Confira a internet e tente de novo.');
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 parchment-bg">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center space-y-3">
          <div className="flex justify-center"><Logo /></div>
          <CardTitle className="font-heading text-2xl flex items-center justify-center gap-2">
            <MonitorSmartphone className="h-6 w-6" /> Ativar aparelho
          </CardTitle>
          <CardDescription>
            Digite o código que o administrador gerou em Aparelhos. Ele vale 10 minutos e só uma vez.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={enviar} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="codigo-aparelho">Código</Label>
              <Input
                id="codigo-aparelho"
                value={codigo}
                onChange={(e) => { setCodigo(formatarCodigo(e.target.value)); setErro(''); }}
                placeholder="ABCD-EFGH"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                inputMode="text"
                className="text-center text-2xl tracking-widest font-mono h-14"
                data-testid="ativar-codigo"
              />
            </div>
            {user && !user.is_device && (
              <p className="rounded border-2 border-amber-500 p-3 text-sm font-medium" role="alert" data-testid="ativar-aviso-sessao">
                Atenção: {user.name} está usando o sistema neste navegador. Ativar aqui transforma o navegador
                inteiro em tela de pedidos e tira {user.name} do sistema. Ative só no computador da cozinha ou do bar.
              </p>
            )}
            {erro && <p className="text-sm text-destructive" role="alert" data-testid="ativar-erro">{erro}</p>}
            <Button type="submit" className="w-full h-12" disabled={!codigoCompleto(codigo) || enviando} data-testid="ativar-enviar">
              {enviando ? <><Loader2 className="h-4 w-4 mr-2 animate-spin" /> Ativando...</> : 'Ativar'}
            </Button>
            <Button type="button" variant="link" className="w-full" onClick={() => navigate('/login')}>
              Entrar com usuário e senha
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
