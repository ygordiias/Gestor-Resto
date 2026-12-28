import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import Layout from '../components/Layout';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Badge } from '../components/ui/badge';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Textarea } from '../components/ui/textarea';
import { Switch } from '../components/ui/switch';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger, DialogFooter } from '../components/ui/dialog';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import { productsAPI, categoriesAPI, cmvAPI, fetchComSessao } from '../lib/api';
import SiteVisibilitySwitch from '../components/SiteVisibilitySwitch';
import { aparece, filtrarNaLoja } from '../lib/siteVisibility';
import ProductPhotoField from '../components/ProductPhotoField';
import RecipeDialog from '../components/RecipeDialog';
import ProductOptionsDialog from '../components/ProductOptionsDialog';
import { summary as optionsSummary } from '../lib/productOptionsEditor';
import { DeleteReasonDialog, DeletedItemsList } from '../components/SoftDelete';
import { COST_SOURCE_LABEL } from '../lib/cmv';
import { cn, formatCurrency } from '../lib/utils';
import { toast } from 'sonner';
import PromotionsPanel from '../components/PromotionsPanel';
import FidelidadePanel from '../components/FidelidadePanel';
import NostfoodPanel from '../components/NostfoodPanel';
import { buildProductPayload, SELO_MAX } from '../lib/productForm';
import { 
  Plus, 
  Pencil, 
  Trash2, 
  Search,
  UtensilsCrossed,
  Wine,
  Image,
  DollarSign,
  FileText,
  Calculator,
  ListChecks,
  Store,
  ArrowUp,
  ArrowDown,
} from 'lucide-react';

const API = process.env.REACT_APP_BACKEND_URL;

export default function MenuPage() {
  const navigate = useNavigate();
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('all');
  const [loading, setLoading] = useState(true);
  // Loja online: o que aparece agora (conta do servidor) e o filtro.
  const [siteVisibility, setSiteVisibility] = useState(null);
  const [onlyOnSite, setOnlyOnSite] = useState(false);
  const [savingSite, setSavingSite] = useState(null);
  const [savingOrder, setSavingOrder] = useState(false);
  
  // Product Form State
  const [isProductDialogOpen, setIsProductDialogOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState(null);
  const [sendingPhoto, setSendingPhoto] = useState(false);
  const [productForm, setProductForm] = useState({
    name: '',
    description: '',
    category_id: '',
    price: '',
    cost: '',
    image_url: '',
    type: 'food',
    is_available: true,
    preparation_time: 10,
    counter_item: false,
  });

  // Category Form State
  const [isCategoryDialogOpen, setIsCategoryDialogOpen] = useState(false);
  const [editingCategory, setEditingCategory] = useState(null);
  const [categoryForm, setCategoryForm] = useState({
    name: '',
    type: 'food',
    description: '',
    icon: '',
  });

  // Receita técnica (CMV)
  const [recipeProduct, setRecipeProduct] = useState(null);
  const [optionsProduct, setOptionsProduct] = useState(null);
  // Exclusão lógica
  const [deletingProduct, setDeletingProduct] = useState(null);
  const [deletedProducts, setDeletedProducts] = useState([]);
  // Map de CMV por product_id: {cost, profit, margin, has_recipe}
  const [cmvMap, setCmvMap] = useState({});

  useEffect(() => {
    fetchData();
  }, []);

  const loadCmv = () => cmvAPI.getReport()
    .then(res => {
      const m = {};
      res.data.forEach(row => { m[row.product_id] = row; });
      setCmvMap(m);
    })
    .catch(() => {});

  const loadSiteVisibility = () => productsAPI.getSiteVisibility()
    .then(res => setSiteVisibility(res.data))
    .catch(() => { setSiteVisibility(null); setOnlyOnSite(false); });

  // Na própria lista, sem abrir o formulário: dá para revisar o cardápio inteiro de uma vez.
  const handleSiteVisible = async (product, visible) => {
    setSavingSite(product.id);
    try {
      await productsAPI.update(product.id, { site_visible: visible });
      setProducts(list => list.map(p => (p.id === product.id ? { ...p, site_visible: visible } : p)));
      toast.success(visible ? `${product.name}: ligado na loja online` : `${product.name} saiu da loja online`);
      await loadSiteVisibility();
    } catch (error) {
      toast.error('Erro ao mudar a loja online');
    } finally {
      setSavingSite(null);
    }
  };

  const fetchData = async () => {
    try {
      const [productsRes, categoriesRes, deletedRes] = await Promise.all([
        productsAPI.getAll(),
        categoriesAPI.getAll(),
        productsAPI.getDeleted().catch(() => ({ data: [] })),
      ]);
      setProducts(productsRes.data);
      setCategories(categoriesRes.data);
      setDeletedProducts(deletedRes.data);
      loadCmv();
      loadSiteVisibility();
    } catch (error) {
      toast.error('Erro ao carregar dados');
    } finally {
      setLoading(false);
    }
  };

  // Product Functions
  const openProductDialog = (product = null) => {
    if (product) {
      setEditingProduct(product);
      setProductForm({
        name: product.name,
        description: product.description || '',
        category_id: product.category_id,
        price: product.price.toString(),
        cost: (product.cost ?? 0).toString(),
        image_url: product.image_url || '',
        type: product.type,
        is_available: product.is_available,
        preparation_time: product.preparation_time,
        counter_item: !!product.counter_item,
        site_price: product.site_price != null ? product.site_price.toString() : '',
        site_side_product_id: product.site_side_product_id || '',
        site_visible: product.site_visible !== false,
        site_featured: !!product.site_featured,
        site_featured_label: product.site_featured_label || '',
        site_drink_by: product.site_drink_by || '',
      });
    } else {
      setEditingProduct(null);
      setProductForm({
        name: '',
        description: '',
        category_id: categories[0]?.id || '',
        price: '',
        cost: '',
        image_url: '',
        type: 'food',
        is_available: true,
        preparation_time: 10,
        counter_item: false,
        site_price: '',
        site_side_product_id: '',
        site_visible: true,
        site_featured: false,
        site_featured_label: '',
        site_drink_by: '',
      });
    }
    setIsProductDialogOpen(true);
  };

  const handleSaveProduct = async () => {
    if (!productForm.name || !String(productForm.price ?? '').trim() || !productForm.category_id) {
      toast.error('Preencha os campos obrigatórios');
      return;
    }

    // Aceita vírgula: "38,90" -> 38.9 (antes o parseFloat cortava para 38).
    const { data, error } = buildProductPayload(productForm);
    if (error) {
      toast.error(error);
      return;
    }

    try {
      if (editingProduct) {
        await productsAPI.update(editingProduct.id, data);
        toast.success('Produto atualizado!');
      } else {
        await productsAPI.create(data);
        toast.success('Produto criado!');
      }
      setIsProductDialogOpen(false);
      fetchData();
    } catch (error) {
      toast.error('Erro ao salvar produto');
    }
  };

  const handleDeleteProduct = async (reason) => {
    try {
      await productsAPI.delete(deletingProduct.id, reason);
      toast.success('Produto excluído — pode ser restaurado na aba Excluídos');
      setDeletingProduct(null);
      fetchData();
    } catch (error) {
      const d = error.response?.data?.detail;
      toast.error(typeof d === 'string' ? d : 'Erro ao excluir produto');
    }
  };

  const handleRestoreProduct = async (product) => {
    try {
      await productsAPI.restore(product.id);
      toast.success(`${product.name} voltou ao cardápio`);
      fetchData();
    } catch (error) {
      toast.error('Erro ao restaurar produto');
    }
  };

  // Category Functions
  const openCategoryDialog = (category = null) => {
    if (category) {
      setEditingCategory(category);
      setCategoryForm({
        name: category.name,
        type: category.type,
        description: category.description || '',
        icon: category.icon || '',
      });
    } else {
      setEditingCategory(null);
      setCategoryForm({
        name: '',
        type: 'food',
        description: '',
        icon: '',
      });
    }
    setIsCategoryDialogOpen(true);
  };

  const handleSaveCategory = async () => {
    if (!categoryForm.name) {
      toast.error('Informe o nome da categoria');
      return;
    }

    try {
      if (editingCategory) {
        await categoriesAPI.update(editingCategory.id, categoryForm);
        toast.success('Categoria atualizada!');
      } else {
        await categoriesAPI.create(categoryForm);
        toast.success('Categoria criada!');
      }
      setIsCategoryDialogOpen(false);
      fetchData();
    } catch (error) {
      toast.error('Erro ao salvar categoria');
    }
  };

  const moveCategory = async (index, delta) => {
    const before = categories;
    const next = [...categories];
    [next[index], next[index + delta]] = [next[index + delta], next[index]];
    setCategories(next);
    setSavingOrder(true);
    try {
      await categoriesAPI.reorder(next.map(c => c.id));
    } catch (error) {
      setCategories(before);
      const detail = error.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : 'Erro ao salvar a ordem');
    } finally {
      setSavingOrder(false);
    }
  };

  const handleDeleteCategory = async (id) => {
    if (!window.confirm('Deseja excluir esta categoria?')) return;
    
    try {
      await categoriesAPI.delete(id);
      toast.success('Categoria excluída');
      fetchData();
    } catch (error) {
      toast.error('Erro ao excluir categoria');
    }
  };

  // Filter Products
  const onSiteCount = products.filter(p => aparece(siteVisibility, p.id)).length;
  const filteredProducts = filtrarNaLoja(products, siteVisibility, onlyOnSite).filter(product => {
    const matchesSearch = product.name.toLowerCase().includes(searchTerm.toLowerCase());
    const matchesCategory = selectedCategory === 'all' || product.category_id === selectedCategory;
    return matchesSearch && matchesCategory;
  });

  const getCategoryName = (categoryId) => {
    const category = categories.find(c => c.id === categoryId);
    return category?.name || 'Sem categoria';
  };

  // Abre ficha tecnica existente ou cria uma nova ja vinculada ao produto
  const openTechnicalSheet = async (product) => {
    try {
      const res = await fetchComSessao(`${API}/api/technical-sheets/by-product/${product.id}`);
      if (res.ok) {
        const sheet = await res.json();
        navigate(`/technical-sheets/${sheet.id}`);
      } else if (res.status === 404) {
        toast.info('Criando nova ficha tecnica para ' + product.name);
        navigate(`/technical-sheets/new?product_id=${product.id}`);
      } else {
        toast.error('Erro ao verificar ficha tecnica');
      }
    } catch (e) {
      toast.error('Erro de conexao');
    }
  };

  if (loading) {
    return (
      <Layout title="Cardápio">
        <div className="flex items-center justify-center h-64">
          <div className="animate-pulse text-primary font-heading text-xl">
            Carregando...
          </div>
        </div>
      </Layout>
    );
  }

  return (
    <Layout title="Cardápio">
      <div className="space-y-6" data-testid="menu-page">
        <Tabs defaultValue="products">
          <TabsList className="w-full sm:w-auto h-auto flex-wrap justify-start">
            <TabsTrigger value="products">Produtos</TabsTrigger>
            <TabsTrigger value="categories">Categorias</TabsTrigger>
            <TabsTrigger value="deleted" data-testid="tab-deleted">
              Excluídos{deletedProducts.length ? ` (${deletedProducts.length})` : ''}
            </TabsTrigger>
            {/* PR 3 (decisão 1): saíram de Configurações e vieram para o Cardápio. */}
            <TabsTrigger value="promotions" data-testid="menu-tab-promotions">Promoções</TabsTrigger>
            <TabsTrigger value="loyalty" data-testid="menu-tab-loyalty">Cupons e pontos</TabsTrigger>
            <TabsTrigger value="nostfood" data-testid="menu-tab-nostfood">Ligação NostFood</TabsTrigger>
          </TabsList>

          <TabsContent value="products" className="space-y-4">
            {/* Actions */}
            <div className="flex flex-col sm:flex-row gap-3 sm:gap-4 sm:justify-between">
              <div className="flex flex-col sm:flex-row gap-3 sm:gap-4 flex-1">
                <div className="relative flex-1 sm:max-w-md">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                  <Input
                    placeholder="Buscar produto..."
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    className="pl-10"
                    data-testid="search-product"
                  />
                </div>
                <Select value={selectedCategory} onValueChange={setSelectedCategory}>
                  <SelectTrigger className="w-full sm:w-48">
                    <SelectValue placeholder="Categoria" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Todas</SelectItem>
                    {categories.map(cat => (
                      <SelectItem key={cat.id} value={cat.id}>
                        {cat.icon} {cat.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <Button onClick={() => openProductDialog()} data-testid="add-product-btn" className="w-full sm:w-auto">
                <Plus className="h-4 w-4 mr-2" />
                Novo Produto
              </Button>
            </div>

            {/* Filtros rápidos por categoria (scroll horizontal em mobile) */}
            <div className="flex gap-2 overflow-x-auto pb-1 -mx-3 px-3 sm:mx-0 sm:px-0 scrollbar-thin snap-x" data-testid="category-quick-filter">
              <Button
                variant={selectedCategory === 'all' ? 'default' : 'outline'}
                size="sm"
                onClick={() => setSelectedCategory('all')}
                className="shrink-0 snap-start"
              >
                Todos
              </Button>
              {categories.map(cat => (
                <Button
                  key={cat.id}
                  variant={selectedCategory === cat.id ? 'default' : 'outline'}
                  size="sm"
                  onClick={() => setSelectedCategory(cat.id)}
                  className="shrink-0 snap-start"
                  data-testid={`cat-pill-${cat.id}`}
                >
                  <span className="mr-1">{cat.icon}</span>
                  {cat.name}
                </Button>
              ))}
            </div>

            {siteVisibility && (
              <Button
                variant={onlyOnSite ? 'default' : 'outline'}
                size="sm"
                aria-pressed={onlyOnSite}
                onClick={() => setOnlyOnSite(v => !v)}
                data-testid="filter-on-site"
              >
                <Store className="h-4 w-4 mr-2" />
                Só o que aparece na loja ({onSiteCount})
              </Button>
            )}

            {/* Products Grid */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {filteredProducts.map(product => (
                <Card key={product.id} className="card-hover" data-testid={`product-card-${product.id}`}>
                  <CardContent className="p-4">
                    <div className="flex gap-4">
                      {product.image_url ? (
                        <img
                          src={product.image_url}
                          alt={product.name}
                          className="w-24 h-24 object-cover rounded-lg"
                        />
                      ) : (
                        <div className="w-24 h-24 bg-muted rounded-lg flex items-center justify-center">
                          <Image className="h-8 w-8 text-muted-foreground" />
                        </div>
                      )}
                      <div className="flex-1">
                        <div className="flex items-start justify-between">
                          <div>
                            <h3 className="font-medium">{product.name}</h3>
                            <p className="text-sm text-muted-foreground">
                              {getCategoryName(product.category_id)}
                            </p>
                          </div>
                          <Badge variant={product.type === 'food' ? 'default' : 'secondary'}>
                            {product.type === 'food' ? <UtensilsCrossed className="h-3 w-3" /> : <Wine className="h-3 w-3" />}
                          </Badge>
                        </div>
                        <div className="mt-2 flex items-center gap-2">
                          <span className="text-lg font-bold text-primary">
                            {formatCurrency(product.price)}
                          </span>
                          {product.site_price != null && (
                            <span className="text-sm text-muted-foreground" data-testid={`site-price-${product.id}`}>
                              · site {formatCurrency(product.site_price)}
                            </span>
                          )}
                        </div>
                        {product.site_side_product_id && (
                          <p className="mt-1 text-xs text-muted-foreground" data-testid={`site-side-${product.id}`}>
                            No site acompanha: {products.find(p => p.id === product.site_side_product_id)?.name || '—'}
                          </p>
                        )}
                        <div className="mt-2 flex items-center gap-2">
                          <Badge variant={product.is_available ? 'default' : 'destructive'}>
                            {product.is_available ? 'Disponível' : 'Indisponível'}
                          </Badge>
                          {product.counter_item && <Badge variant="outline">Balcão</Badge>}
                          {product.site_featured && (
                            <Badge variant="outline" data-testid={`site-featured-${product.id}`}>
                              Destaque no site{product.site_featured_label ? `: ${product.site_featured_label}` : ''}
                            </Badge>
                          )}
                        </div>
                      </div>
                    </div>

                    <SiteVisibilitySwitch
                      product={product}
                      info={siteVisibility?.[product.id]}
                      saving={savingSite === product.id}
                      onChange={handleSiteVisible}
                    />

                    {/* CMV / Lucro / Margem (salão) — mesma regra da tela de CMV */}
                    {cmvMap[product.id]?.has_cost ? (
                      <div className="mt-3 grid grid-cols-3 gap-2 text-center" data-testid={`cmv-summary-${product.id}`}>
                        <div className="rounded-md border border-border bg-muted/40 p-2">
                          <p className="text-[10px] text-muted-foreground uppercase tracking-wider">Custo</p>
                          <p className="text-sm font-bold text-foreground">
                            {formatCurrency(cmvMap[product.id].cost)}
                          </p>
                          <p className="text-[10px] text-muted-foreground">{COST_SOURCE_LABEL[cmvMap[product.id].cost_source]}</p>
                        </div>
                        <div className="rounded-md border border-border bg-muted/40 p-2">
                          <p className="text-[10px] text-muted-foreground uppercase tracking-wider">Lucro</p>
                          <p className={cn(
                            "text-sm font-bold",
                            cmvMap[product.id].profit >= 0 ? "text-emerald-500" : "text-destructive"
                          )}>
                            {formatCurrency(cmvMap[product.id].profit)}
                          </p>
                        </div>
                        <div className="rounded-md border border-border bg-muted/40 p-2">
                          <p className="text-[10px] text-muted-foreground uppercase tracking-wider">Margem</p>
                          <p className={cn(
                            "text-sm font-bold",
                            cmvMap[product.id].margin >= 50 ? "text-emerald-500" :
                            cmvMap[product.id].margin >= 20 ? "text-amber-400" : "text-destructive"
                          )}>
                            {cmvMap[product.id].margin != null ? `${cmvMap[product.id].margin.toFixed(1)}%` : '—'}
                          </p>
                        </div>
                      </div>
                    ) : cmvMap[product.id] && (
                      <p className="mt-2 text-[11px] text-muted-foreground italic" data-testid={`no-cost-${product.id}`}>
                        Sem custo · cadastre a receita, o custo do item de estoque ou o custo manual
                      </p>
                    )}
                    {cmvMap[product.id]?.incomplete_ingredients?.length > 0 && (
                      <p className="mt-1 text-[11px] text-amber-500" data-testid={`incomplete-${product.id}`}>
                        Receita incompleta: {cmvMap[product.id].incomplete_ingredients.map(i => i.name).join(', ')}
                      </p>
                    )}
                    <div className="flex gap-2 mt-4 pt-4 border-t">
                      <Button
                        variant="outline"
                        size="sm"
                        className="flex-1"
                        onClick={() => openProductDialog(product)}
                        data-testid={`edit-product-${product.id}`}
                      >
                        <Pencil className="h-4 w-4 mr-2" />
                        Editar
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="flex-1 border-primary/40 text-primary hover:bg-primary/10"
                        onClick={() => openTechnicalSheet(product)}
                        data-testid={`technical-sheet-${product.id}`}
                        title="Abrir ou criar ficha tecnica"
                      >
                        <FileText className="h-4 w-4 mr-2" />
                        Ficha Tecnica
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="flex-1 border-emerald-500/40 text-emerald-500 hover:bg-emerald-500/10"
                        onClick={() => setRecipeProduct(product)}
                        data-testid={`recipe-btn-${product.id}`}
                        title="Receita tecnica para calculo de CMV"
                      >
                        <Calculator className="h-4 w-4 mr-2" />
                        Receita
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="text-destructive"
                        onClick={() => setDeletingProduct(product)}
                        data-testid={`delete-product-${product.id}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full mt-2 justify-start"
                      onClick={() => setOptionsProduct(product)}
                      data-testid={`options-btn-${product.id}`}
                      title="Adicionais e escolhas do site (ex.: Como você quer?)"
                    >
                      <ListChecks className="h-4 w-4 mr-2 shrink-0" />
                      <span className="truncate">Escolhas: {optionsSummary(product.option_groups)}</span>
                    </Button>
                  </CardContent>
                </Card>
              ))}
            </div>

            {filteredProducts.length === 0 && (
              <div className="text-center py-12">
                <p className="text-muted-foreground">Nenhum produto encontrado</p>
              </div>
            )}
          </TabsContent>

          <TabsContent value="categories" className="space-y-4">
            <div className="flex flex-col sm:flex-row gap-3 sm:items-center sm:justify-between">
              <p className="text-sm text-muted-foreground">
                Use as setas para mudar a ordem. É a ordem das seções na loja online e das categorias no Gestor.
              </p>
              <Button onClick={() => openCategoryDialog()} data-testid="add-category-btn">
                <Plus className="h-4 w-4 mr-2" />
                Nova Categoria
              </Button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {categories.map((category, index) => (
                <Card key={category.id} className="card-hover" data-testid={`category-card-${category.id}`}>
                  <CardContent className="p-4">
                    <div className="flex items-center justify-between mb-2">
                      <div className="flex items-center gap-2">
                        <span className="text-2xl">{category.icon}</span>
                        <h3 className="font-heading text-lg">{category.name}</h3>
                      </div>
                      <Badge variant={category.type === 'food' ? 'default' : 'secondary'}>
                        {category.type === 'food' ? 'Comida' : 'Bebida'}
                      </Badge>
                    </div>
                    {category.description && (
                      <p className="text-sm text-muted-foreground mb-4">
                        {category.description}
                      </p>
                    )}
                    <div className="flex gap-2">
                      <Button variant="outline" size="sm" disabled={savingOrder || index === 0}
                        onClick={() => moveCategory(index, -1)} aria-label={`Subir ${category.name}`}
                        data-testid={`category-up-${category.id}`}>
                        <ArrowUp className="h-4 w-4" />
                      </Button>
                      <Button variant="outline" size="sm" disabled={savingOrder || index === categories.length - 1}
                        onClick={() => moveCategory(index, 1)} aria-label={`Descer ${category.name}`}
                        data-testid={`category-down-${category.id}`}>
                        <ArrowDown className="h-4 w-4" />
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="flex-1"
                        onClick={() => openCategoryDialog(category)}
                      >
                        <Pencil className="h-4 w-4 mr-2" />
                        Editar
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        className="text-destructive"
                        onClick={() => handleDeleteCategory(category.id)}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          </TabsContent>

          <TabsContent value="deleted" className="space-y-4">
            <p className="text-sm text-muted-foreground">
              Produtos excluídos não aparecem no cardápio, no PDV nem no site, mas continuam nos relatórios.
            </p>
            <DeletedItemsList
              items={deletedProducts}
              nameOf={p => p.name}
              subtitleOf={p => `${getCategoryName(p.category_id)} · ${formatCurrency(p.price || 0)}`}
              onRestore={handleRestoreProduct}
              emptyText="Nenhum produto excluído."
            />
          </TabsContent>
          <TabsContent value="promotions">
            <PromotionsPanel />
          </TabsContent>

          <TabsContent value="loyalty">
            <FidelidadePanel />
          </TabsContent>

          <TabsContent value="nostfood">
            <NostfoodPanel parte="ligacao" />
          </TabsContent>
        </Tabs>

        {/* Product Dialog */}
        <Dialog open={isProductDialogOpen} onOpenChange={setIsProductDialogOpen}>
          <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
            <DialogHeader>
              <DialogTitle className="font-heading">
                {editingProduct ? 'Editar Produto' : 'Novo Produto'}
              </DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div className="col-span-2 space-y-2">
                  <Label>Nome *</Label>
                  <Input
                    value={productForm.name}
                    onChange={(e) => setProductForm({ ...productForm, name: e.target.value })}
                    data-testid="product-name-input"
                  />
                </div>
                <div className="col-span-2 space-y-2">
                  <Label>Descrição</Label>
                  <Textarea
                    value={productForm.description}
                    onChange={(e) => setProductForm({ ...productForm, description: e.target.value })}
                  />
                </div>
                <div className="space-y-2">
                  <Label>Categoria *</Label>
                  <Select
                    value={productForm.category_id}
                    onValueChange={(v) => setProductForm({ ...productForm, category_id: v })}
                  >
                    <SelectTrigger data-testid="product-category-select">
                      <SelectValue placeholder="Selecione" />
                    </SelectTrigger>
                    <SelectContent>
                      {categories.map(cat => (
                        <SelectItem key={cat.id} value={cat.id}>
                          {cat.icon} {cat.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-2">
                  <Label>Tipo</Label>
                  <Select
                    value={productForm.type}
                    onValueChange={(v) => setProductForm({ ...productForm, type: v })}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="food">Comida</SelectItem>
                      <SelectItem value="drink">Bebida</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-2">
                  <Label>Preço de Venda *</Label>
                  <Input
                    inputMode="decimal"
                    placeholder="ex.: 38,90"
                    value={productForm.price}
                    onChange={(e) => setProductForm({ ...productForm, price: e.target.value })}
                    data-testid="product-price-input"
                  />
                </div>
                <div className="space-y-2">
                  <Label>Custo manual</Label>
                  <Input
                    inputMode="decimal"
                    placeholder="ex.: 12,50"
                    value={productForm.cost}
                    onChange={(e) => setProductForm({ ...productForm, cost: e.target.value })}
                    data-testid="product-cost-input"
                  />
                  <p className="text-[11px] text-muted-foreground">
                    Usado só se o produto não tiver receita nem item de estoque com custo.
                  </p>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="product-site-price">Preço no site (delivery próprio)</Label>
                  <Input
                    id="product-site-price"
                    inputMode="decimal"
                    placeholder={productForm.price ? `Vazio = ${productForm.price}` : 'Vazio = preço de venda'}
                    value={productForm.site_price}
                    onChange={(e) => setProductForm({ ...productForm, site_price: e.target.value })}
                    data-testid="product-site-price-input"
                  />
                  <p className="text-[11px] text-muted-foreground">
                    Site e WhatsApp. Salão, garçom e caixa usam o preço de venda.
                  </p>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="product-site-side">Acompanha no site (incluso no preço)</Label>
                  <select
                    id="product-site-side"
                    className="h-10 w-full min-w-0 rounded-md border border-input bg-background px-2 text-sm"
                    value={productForm.site_side_product_id}
                    onChange={(e) => setProductForm({ ...productForm, site_side_product_id: e.target.value })}
                    data-testid="product-site-side-select"
                  >
                    <option value="">Nada</option>
                    {products.filter(p => p.id !== editingProduct?.id).map(p => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                  <p className="text-[11px] text-muted-foreground">
                    Ex.: Batata 100 g. Entra a R$ 0,00 em cada lanche do site, baixa no estoque e aparece na cozinha.
                  </p>
                </div>
                <div className="col-span-2">
                  <ProductPhotoField
                    value={productForm.image_url}
                    onChange={(url) => setProductForm(f => ({ ...f, image_url: url }))}
                    onBusyChange={setSendingPhoto}
                  />
                </div>
                <div className="space-y-2">
                  <Label>Tempo de Preparo (min)</Label>
                  <Input
                    type="number"
                    value={productForm.preparation_time}
                    onChange={(e) => setProductForm({ ...productForm, preparation_time: parseInt(e.target.value) })}
                  />
                </div>
                <div className="flex items-center gap-2">
                  <Switch
                    checked={productForm.is_available}
                    onCheckedChange={(v) => setProductForm({ ...productForm, is_available: v })}
                  />
                  <Label>Disponível</Label>
                </div>
                {productForm.type === 'drink' && !productForm.counter_item && (
                  <div className="space-y-1">
                    <Label htmlFor="product-site-drink-by">No pedido do site, quem pega a bebida</Label>
                    <select id="product-site-drink-by" value={productForm.site_drink_by || ''} data-testid="product-site-drink-by"
                      className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
                      onChange={(e) => setProductForm({ ...productForm, site_drink_by: e.target.value })}>
                      <option value="">Automático, pelo nome</option>
                      <option value="caixa">Caixa: lata, garrafa, 2 L</option>
                      <option value="bar">Bar: preparada na hora</option>
                    </select>
                    <p className="text-xs text-muted-foreground">
                      Automático: lata, garrafa, água e refrigerante ficam com o caixa; suco, drink e o resto, com o bar.
                    </p>
                  </div>
                )}
                <div className="flex items-start gap-2">
                  <Switch
                    checked={!!productForm.counter_item}
                    onCheckedChange={(v) => setProductForm({ ...productForm, counter_item: v })}
                    data-testid="product-counter-item"
                  />
                  <div>
                    <Label>Item de balcão</Label>
                    <p className="text-xs text-muted-foreground">
                      Entregue na hora (água, trufa...): não vai para Cozinha, Bar nem Churrasqueira e não paga os 10%.
                    </p>
                  </div>
                </div>
                <div className="flex items-start gap-2">
                  <Switch
                    id="product-site-visible"
                    checked={productForm.site_visible !== false}
                    onCheckedChange={(v) => setProductForm({ ...productForm, site_visible: v })}
                    data-testid="product-site-visible"
                  />
                  <div>
                    <Label htmlFor="product-site-visible">Mostrar na loja online</Label>
                    <p className="text-xs text-muted-foreground">
                      Desligado, sai do /pedir e continua no salão e no caixa. Adicional aparece só dentro do lanche.
                    </p>
                  </div>
                </div>
                <div className="flex items-start gap-2">
                  <Switch
                    id="product-site-featured"
                    checked={!!productForm.site_featured}
                    onCheckedChange={(v) => setProductForm({ ...productForm, site_featured: v })}
                    data-testid="product-site-featured"
                  />
                  <div className="flex-1 space-y-2">
                    <Label htmlFor="product-site-featured">Destaque no site</Label>
                    <p className="text-xs text-muted-foreground">
                      Aparece no carrossel do topo da loja. Sem nenhum produto marcado, o carrossel não aparece.
                    </p>
                    {productForm.site_featured && (
                      <div className="space-y-1">
                        <Label htmlFor="product-site-featured-label">Texto do selo (até {SELO_MAX} letras)</Label>
                        <Input
                          id="product-site-featured-label"
                          maxLength={SELO_MAX}
                          placeholder="Ex.: PROMOÇÃO, NOVO (vazio = DESTAQUE)"
                          value={productForm.site_featured_label}
                          onChange={(e) => setProductForm({ ...productForm, site_featured_label: e.target.value })}
                          data-testid="product-site-featured-label"
                        />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setIsProductDialogOpen(false)}>
                Cancelar
              </Button>
              <Button onClick={handleSaveProduct} disabled={sendingPhoto} data-testid="save-product-btn">
                Salvar
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        {/* Category Dialog */}
        <Dialog open={isCategoryDialogOpen} onOpenChange={setIsCategoryDialogOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle className="font-heading">
                {editingCategory ? 'Editar Categoria' : 'Nova Categoria'}
              </DialogTitle>
            </DialogHeader>
            <div className="space-y-4">
              <div className="space-y-2">
                <Label>Nome *</Label>
                <Input
                  value={categoryForm.name}
                  onChange={(e) => setCategoryForm({ ...categoryForm, name: e.target.value })}
                  data-testid="category-name-input"
                />
              </div>
              <div className="space-y-2">
                <Label>Tipo</Label>
                <Select
                  value={categoryForm.type}
                  onValueChange={(v) => setCategoryForm({ ...categoryForm, type: v })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="food">Comida</SelectItem>
                    <SelectItem value="drink">Bebida</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label>Ícone (emoji)</Label>
                <Input
                  value={categoryForm.icon}
                  onChange={(e) => setCategoryForm({ ...categoryForm, icon: e.target.value })}
                  placeholder="🍔"
                />
              </div>
              <div className="space-y-2">
                <Label>Descrição</Label>
                <Textarea
                  value={categoryForm.description}
                  onChange={(e) => setCategoryForm({ ...categoryForm, description: e.target.value })}
                />
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setIsCategoryDialogOpen(false)}>
                Cancelar
              </Button>
              <Button onClick={handleSaveCategory} data-testid="save-category-btn">
                Salvar
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <ProductOptionsDialog
          open={!!optionsProduct}
          onOpenChange={(v) => { if (!v) setOptionsProduct(null); }}
          product={optionsProduct}
          products={products}
          onSaved={fetchData}
        />

        <RecipeDialog
          open={!!recipeProduct}
          onOpenChange={(v) => { if (!v) setRecipeProduct(null); }}
          product={recipeProduct}
          onSaved={loadCmv}
        />

        <DeleteReasonDialog
          open={!!deletingProduct}
          onOpenChange={(v) => { if (!v) setDeletingProduct(null); }}
          title="Excluir produto"
          itemName={deletingProduct?.name}
          description="Sai do cardápio, do PDV e do site, mas não é apagado: continua nos relatórios e pode ser restaurado."
          onConfirm={handleDeleteProduct}
        />
      </div>
    </Layout>
  );
}
