import React, { useState, useEffect } from 'react';
import Layout from '../components/Layout';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Switch } from '../components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import { toast } from 'sonner';
import NostfoodPanel from '../components/NostfoodPanel';
import PromotionsPanel from '../components/PromotionsPanel';
import FidelidadePanel from '../components/FidelidadePanel';
import StoreHoursPanel from '../components/StoreHoursPanel';
import DeliveryZonesPanel from '../components/DeliveryZonesPanel';
import { Settings, Store, Receipt, Database, Save, Loader2, Bike, Tag, Clock, MapPin, Ticket } from 'lucide-react';
import { fetchComSessao } from '../lib/api';

const API = process.env.REACT_APP_BACKEND_URL;
const SELF_SAVING_TABS = ['hours', 'delivery', 'nostfood', 'promotions', 'loyalty'];

export default function SettingsPage() {
  const [loading, setLoading] = useState(true);
  // Abas com botão próprio de salvar: o "Salvar Configurações" de baixo não vale para elas.
  const [tab, setTab] = useState('restaurant');
  const [saving, setSaving] = useState(false);
  const [restaurant, setRestaurant] = useState({
    name: '',
    cnpj: '',
    address: '',
    whatsapp: '',
  });
  const [operations, setOperations] = useState({
    serviceFeePercentage: 10,
    // Virada do dia de operação (Nº do pedido): pedidos antes dessa hora contam
    // como o dia anterior. A loja fecha ~01h, então o padrão é 5.
    business_day_start_hour: 5,
    autoCloseKitchenItems: true,
    enableNotifications: true,
  });
  const [fiscal, setFiscal] = useState({
    taxEnabled: false,
    // A chave salva nunca volta da API: só taxApiKeyConfigured. O campo fica
    // vazio; vazio ao salvar mantém a chave atual.
    taxApiKey: '',
    taxApiKeyConfigured: false,
    taxApiKeyClear: false,
  });

  useEffect(() => {
    fetchComSessao(`${API}/api/settings`)
      .then(r => r.json())
      .then(data => {
        if (data.restaurant) setRestaurant(prev => ({ ...prev, ...data.restaurant }));
        if (data.operations) setOperations(prev => ({ ...prev, ...data.operations }));
        if (data.fiscal) setFiscal(prev => ({ ...prev, ...data.fiscal }));
      })
      .catch(() => toast.error('Erro ao carregar configurações'))
      .finally(() => setLoading(false));
  }, []);

  const handleSave = async () => {
    setSaving(true);
    try {
      const res = await fetchComSessao(`${API}/api/settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ restaurant, operations, fiscal }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(typeof body.detail === 'string' ? body.detail : '');
      }
      setFiscal(prev => ({
        ...prev,
        taxApiKeyConfigured: prev.taxApiKey.trim() ? true : (prev.taxApiKeyClear ? false : prev.taxApiKeyConfigured),
        taxApiKey: '',
        taxApiKeyClear: false,
      }));
      toast.success('Configurações salvas!');
    } catch (err) {
      toast.error(err.message || 'Erro ao salvar');
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <Layout title="Configurações">
        <div className="flex items-center justify-center py-20">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
        </div>
      </Layout>
    );
  }

  return (
    <Layout title="Configurações">
      <div className="space-y-6 max-w-4xl" data-testid="settings-page">
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="mb-6 h-auto flex-wrap">
            <TabsTrigger value="restaurant">
              <Store className="h-4 w-4 mr-2" />
              Estabelecimento
            </TabsTrigger>
            <TabsTrigger value="hours" data-testid="settings-tab-hours">
              <Clock className="h-4 w-4 mr-2" />
              Funcionamento
            </TabsTrigger>
            <TabsTrigger value="delivery" data-testid="settings-tab-delivery">
              <MapPin className="h-4 w-4 mr-2" />
              Entrega
            </TabsTrigger>
            <TabsTrigger value="operation">
              <Settings className="h-4 w-4 mr-2" />
              Operação
            </TabsTrigger>
            <TabsTrigger value="fiscal">
              <Receipt className="h-4 w-4 mr-2" />
              Fiscal
            </TabsTrigger>
            <TabsTrigger value="nostfood">
              <Bike className="h-4 w-4 mr-2" />
              NostFood
            </TabsTrigger>
            <TabsTrigger value="promotions" data-testid="settings-tab-promotions">
              <Tag className="h-4 w-4 mr-2" />
              Promoções
            </TabsTrigger>
            <TabsTrigger value="loyalty" data-testid="settings-tab-loyalty">
              <Ticket className="h-4 w-4 mr-2" />
              Cupons e pontos
            </TabsTrigger>
          </TabsList>

          <TabsContent value="nostfood">
            <NostfoodPanel />
          </TabsContent>

          <TabsContent value="hours">
            <StoreHoursPanel />
          </TabsContent>

          <TabsContent value="delivery">
            <DeliveryZonesPanel />
          </TabsContent>

          <TabsContent value="promotions">
            <PromotionsPanel />
          </TabsContent>

          <TabsContent value="loyalty">
            <FidelidadePanel />
          </TabsContent>

          <TabsContent value="restaurant">
            <Card>
              <CardHeader>
                <CardTitle className="font-heading">Dados do Estabelecimento</CardTitle>
                <CardDescription>Informações básicas do seu restaurante</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="space-y-2">
                    <Label>Nome do Restaurante</Label>
                    <Input
                      value={restaurant.name}
                      onChange={e => setRestaurant({ ...restaurant, name: e.target.value })}
                      data-testid="restaurant-name-input"
                    />
                  </div>
                  <div className="space-y-2">
                    <Label>CNPJ</Label>
                    <Input
                      value={restaurant.cnpj}
                      onChange={e => setRestaurant({ ...restaurant, cnpj: e.target.value })}
                      placeholder="00.000.000/0000-00"
                      data-testid="cnpj-input"
                    />
                  </div>
                  <div className="space-y-2 md:col-span-2">
                    <Label>Endereço</Label>
                    <Input
                      value={restaurant.address}
                      onChange={e => setRestaurant({ ...restaurant, address: e.target.value })}
                      placeholder="Rua, número, bairro, cidade - UF"
                      data-testid="address-input"
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="store-whatsapp">WhatsApp da loja (com DDD)</Label>
                    <Input
                      id="store-whatsapp"
                      type="tel"
                      inputMode="tel"
                      value={restaurant.whatsapp || ''}
                      onChange={e => setRestaurant({ ...restaurant, whatsapp: e.target.value })}
                      placeholder="(16) 99999-9999"
                      data-testid="store-whatsapp-input"
                    />
                    <p className="text-xs text-muted-foreground">
                      Usado no botão "Avisar no WhatsApp" da página de reservas. Em branco, o botão não aparece.
                    </p>
                  </div>
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="operation">
            <Card>
              <CardHeader>
                <CardTitle className="font-heading">Configurações de Operação</CardTitle>
                <CardDescription>Ajuste o funcionamento do sistema</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="space-y-2">
                  <Label>Taxa de Serviço (%)</Label>
                  <Input
                    type="number"
                    value={operations.serviceFeePercentage}
                    onChange={e => setOperations({ ...operations, serviceFeePercentage: parseFloat(e.target.value) || 0 })}
                    data-testid="service-fee-input"
                  />
                  <p className="text-sm text-muted-foreground">
                    Porcentagem aplicada automaticamente nas comandas
                  </p>
                </div>
                <div className="space-y-2">
                  <Label>Virada do dia de operação (hora)</Label>
                  <Input
                    type="number"
                    min="0"
                    max="23"
                    step="1"
                    value={operations.business_day_start_hour}
                    onChange={e => setOperations({
                      ...operations,
                      business_day_start_hour: Math.min(23, Math.max(0, parseInt(e.target.value, 10) || 0)),
                    })}
                    data-testid="business-day-start-input"
                  />
                  <p className="text-sm text-muted-foreground">
                    O Nº do pedido recomeça em 1 nesse horário (São Paulo). Pedidos antes dele continuam a numeração da noite anterior.
                  </p>
                </div>
                <div className="flex items-center justify-between">
                  <div>
                    <Label>Fechar itens automaticamente</Label>
                    <p className="text-sm text-muted-foreground">
                      Marcar itens como entregues automaticamente após "Pronto"
                    </p>
                  </div>
                  <Switch
                    checked={operations.autoCloseKitchenItems}
                    onCheckedChange={v => setOperations({ ...operations, autoCloseKitchenItems: v })}
                  />
                </div>
                <div className="flex items-center justify-between">
                  <div>
                    <Label>Notificações sonoras</Label>
                    <p className="text-sm text-muted-foreground">
                      Alertas sonoros para novos pedidos na cozinha/bar
                    </p>
                  </div>
                  <Switch
                    checked={operations.enableNotifications}
                    onCheckedChange={v => setOperations({ ...operations, enableNotifications: v })}
                  />
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="fiscal">
            <Card>
              <CardHeader>
                <CardTitle className="font-heading">Configurações Fiscais</CardTitle>
                <CardDescription>Integração com sistemas de NF-e (em desenvolvimento)</CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="flex items-center justify-between">
                  <div>
                    <Label>Emissão de NF-e</Label>
                    <p className="text-sm text-muted-foreground">
                      Habilitar emissão automática de notas fiscais
                    </p>
                  </div>
                  <Switch
                    checked={fiscal.taxEnabled}
                    onCheckedChange={v => setFiscal({ ...fiscal, taxEnabled: v })}
                  />
                </div>
                {fiscal.taxEnabled && (
                  <div className="space-y-2">
                    <Label>Chave da API (NF-e)</Label>
                    <Input
                      type="password"
                      autoComplete="off"
                      data-testid="fiscal-api-key-input"
                      value={fiscal.taxApiKey}
                      onChange={e => setFiscal({ ...fiscal, taxApiKey: e.target.value, taxApiKeyClear: false })}
                      placeholder={fiscal.taxApiKeyConfigured
                        ? 'Chave configurada. Digite uma nova para trocar.'
                        : 'Sua chave de API do serviço de NF-e'}
                    />
                    <div className="flex items-center justify-between">
                      <p className="text-sm text-muted-foreground" data-testid="fiscal-api-key-status">
                        {fiscal.taxApiKeyClear
                          ? 'A chave será removida ao salvar.'
                          : fiscal.taxApiKeyConfigured
                            ? 'Chave configurada. Por segurança, o valor não é exibido.'
                            : 'Nenhuma chave configurada.'}
                      </p>
                      {fiscal.taxApiKeyConfigured && !fiscal.taxApiKeyClear && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          data-testid="fiscal-api-key-clear"
                          onClick={() => setFiscal({ ...fiscal, taxApiKey: '', taxApiKeyClear: true })}
                        >
                          Remover chave
                        </Button>
                      )}
                    </div>
                  </div>
                )}
                <div className="p-4 bg-muted rounded-lg">
                  <p className="text-sm text-muted-foreground">
                    A integração com NF-e requer contratação de serviço de emissão e certificado digital.
                  </p>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>

        {!SELF_SAVING_TABS.includes(tab) && (
        <div className="flex justify-end">
          <Button onClick={handleSave} disabled={saving} className="font-heading uppercase tracking-widest" data-testid="save-settings-btn">
            {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Save className="h-4 w-4 mr-2" />}
            Salvar Configurações
          </Button>
        </div>
        )}

        <Card className="bg-muted/50">
          <CardContent className="p-4">
            <div className="flex items-center gap-4">
              <Database className="h-8 w-8 text-primary" />
              <div>
                <p className="font-heading">Gestor Restô v1.0</p>
                <p className="text-sm text-muted-foreground">Sistema de Gestão para Restaurante</p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </Layout>
  );
}
