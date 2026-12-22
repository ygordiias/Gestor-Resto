import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/card';
import { toast } from 'sonner';
import { Loader2 } from 'lucide-react';
import { Logo } from '../components/Logo';
import Assinatura from '../components/Assinatura';

export default function LoginPage() {
  const [usuario, setUsuario] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const { login, user } = useAuth();
  const navigate = useNavigate();

  // Redirect if already logged in
  React.useEffect(() => {
    if (user) {
      const roleRoutes = {
        admin: '/dashboard',
        waiter: '/tables',
        cashier: '/cashier',
        kitchen: '/kitchen',
        bar: '/bar',
        grill: '/grill',
      };
      navigate(roleRoutes[user.role] || '/dashboard');
    }
  }, [user, navigate]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);

    try {
      const userData = await login(usuario, password);
      toast.success(`Bem-vindo, ${userData.name}!`);
      
      const roleRoutes = {
        admin: '/dashboard',
        waiter: '/tables',
        cashier: '/cashier',
        kitchen: '/kitchen',
        bar: '/bar',
      };
      navigate(roleRoutes[userData.role] || '/dashboard');
    } catch (error) {
      toast.error(error.response?.data?.detail || 'Erro ao fazer login');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen parchment-bg flex items-center justify-center p-4">
      <div className="w-full max-w-md space-y-8 animate-fade-in">
        {/* Logo */}
        <div className="text-center flex flex-col items-center">
          <Logo size="xl" className="mb-4" />
          <p className="text-muted-foreground mt-2 text-base">
            Sistema de Gestão para Restaurante
          </p>
        </div>

        {/* Login Card */}
        <Card className="border-2 border-border shadow-lg">
          <CardHeader className="space-y-1">
            <CardTitle className="font-heading text-2xl text-center">
              Entrar
            </CardTitle>
            <CardDescription className="text-center">
              Entre com o seu usuário (ex.: ana.emaus) ou e-mail
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="usuario">Usuário</Label>
                <Input
                  id="usuario"
                  type="text"
                  placeholder="ana.emaus ou e-mail"
                  autoComplete="username"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  value={usuario}
                  onChange={(e) => setUsuario(e.target.value)}
                  required
                  data-testid="login-email"
                  className="border-2 focus:border-primary"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="password">Senha</Label>
                <Input
                  id="password"
                  type="password"
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  data-testid="login-password"
                  className="border-2 focus:border-primary"
                />
              </div>
              <Button
                type="submit"
                className="w-full font-heading uppercase tracking-widest"
                disabled={loading}
                data-testid="login-submit"
              >
                {loading ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Entrando...
                  </>
                ) : (
                  'Entrar'
                )}
              </Button>
            </form>
            <div className="mt-4 text-center">
              <Button type="button" variant="link" className="text-sm whitespace-normal h-auto" onClick={() => navigate('/ativar')} data-testid="login-ativar-aparelho">
                Tablet fixo da cozinha? Ativar aparelho
              </Button>
            </div>

          </CardContent>
        </Card>

        <Assinatura />
      </div>
    </div>
  );
}
