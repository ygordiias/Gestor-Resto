// Permissão por aba (PR 3). A fonte é o backend (permissoes.py): o servidor manda em
// `user.codigos` tudo o que a pessoa abre (modelo + liberados − retirados) e confere o
// código em toda rota. Aqui ficam só as telas, o código de cada uma e a ordem do menu.
import { ehAparelho, rotaDoSetor, telasDoSetor } from './aparelhos';

// Telas do menu, na ordem em que aparecem. `codigos`: abre com QUALQUER um deles.
// `rotas`: os endereços da tela (o primeiro é o do menu; /kds/* são os do aparelho fixo).
export const TELAS = [
  { id: 'dashboard', nome: 'Dashboard', codigos: ['dashboard'], rotas: ['/dashboard'] },
  { id: 'mesas', nome: 'Mesas', codigos: ['mesas'], rotas: ['/tables', '/order/:tableId'] },
  { id: 'reservas', nome: 'Reservas', codigos: ['reservas'], rotas: ['/reservations'] },
  { id: 'cozinha', nome: 'Cozinha', codigos: ['cozinha'], rotas: ['/kitchen', '/kds/kitchen'] },
  { id: 'bar', nome: 'Bar', codigos: ['bar'], rotas: ['/bar', '/kds/bar'] },
  { id: 'churrasqueira', nome: 'Churrasqueira', codigos: ['churrasqueira'], rotas: ['/grill', '/kds/grill'] },
  { id: 'caixa', nome: 'Caixa', codigos: ['caixa', 'pedidos_online'], rotas: ['/cashier'] },
  { id: 'historico_pedidos', nome: 'Histórico de pedidos', codigos: ['caixa'], rotas: ['/order-history'] },
  { id: 'cardapio', nome: 'Cardápio', codigos: ['cardapio'], rotas: ['/menu'] },
  { id: 'estoque', nome: 'Estoque', codigos: ['estoque'], rotas: ['/stock'] },
  { id: 'producao', nome: 'Produção', codigos: ['producao'], rotas: ['/production'] },
  { id: 'cmv', nome: 'CMV', codigos: ['cmv'], rotas: ['/cmv'] },
  { id: 'relatorios', nome: 'Relatórios', codigos: ['relatorios'], rotas: ['/reports'] },
  { id: 'financeiro', nome: 'Financeiro', codigos: ['financeiro'], rotas: ['/financeiro'] },
  { id: 'usuarios', nome: 'Usuários', codigos: ['usuarios'], rotas: ['/users'] },
  { id: 'aparelhos', nome: 'Aparelhos', codigos: ['aparelhos'], rotas: ['/aparelhos'] },
  { id: 'notas', nome: 'Notas Fiscais', codigos: ['notas'], rotas: ['/invoices'] },
  { id: 'notas_historico', nome: 'Histórico de Notas', codigos: ['notas'], rotas: ['/invoices/history'] },
  { id: 'tarefas', nome: 'Tarefas', codigos: ['tarefas', 'tarefas_gerir'], rotas: ['/tasks'] },
  { id: 'cartas', nome: 'Cartas EMAÚS', codigos: ['cartas'], rotas: ['/cartas'] },
  { id: 'atendimento', nome: 'Atendimento WhatsApp', codigos: ['atendimento'], rotas: ['/atendimento'] },
  { id: 'bot', nome: 'Bot EMAÚS', codigos: ['bot'], rotas: ['/bot'] },
  { id: 'fichas', nome: 'Fichas Tecnicas', codigos: ['fichas', 'fichas_editar'],
    rotas: ['/technical-sheets', '/technical-sheets/:id'] },
  { id: 'configuracoes', nome: 'Configurações', codigos: ['configuracoes'], rotas: ['/settings'] },
];

// Telas fora do menu: só com a ação (criar e editar ficha).
export const TELAS_DE_ACAO = [
  { id: 'fichas_editar', codigos: ['fichas_editar'], rotas: ['/technical-sheets/new', '/technical-sheets/:id/edit'] },
];

// Tela de entrada pelo modelo (o `role`); se a pessoa perdeu aquela tela, a primeira que tiver.
export const TELA_INICIAL = {
  superadmin: '/dashboard', admin: '/dashboard', waiter: '/tables', cashier: '/cashier',
  kitchen: '/kitchen', bar: '/bar', grill: '/grill',
};

export const NOME_MODELO = {
  superadmin: 'Superadmin', admin: 'Gerente', waiter: 'Garçom', cashier: 'Caixa',
  kitchen: 'Cozinha', bar: 'Bar', grill: 'Churrasqueira',
};

// Cargo (não é código): quem autoriza com PIN e quem dá cargo.
export const cargo = (user) => (['superadmin', 'admin'].includes(user?.role) ? user.role : 'equipe');

export function codigosDe(user) {
  if (!user) return new Set();
  return new Set(Array.isArray(user.codigos) ? user.codigos : []);
}

// True se a pessoa tem PELO MENOS UM dos códigos. O superadmin tem todos.
export function tem(user, ...codigos) {
  if (!user) return false;
  if (user.role === 'superadmin' && !ehAparelho(user)) return true;
  const meus = codigosDe(user);
  return codigos.flat().some((c) => meus.has(c));
}

const casa = (padrao, caminho) => {
  const re = new RegExp(`^${padrao.replace(/:[^/]+/g, '[^/]+')}/?$`);
  return re.test(caminho);
};

export function telaDoCaminho(caminho) {
  return [...TELAS_DE_ACAO, ...TELAS].find((t) => t.rotas.some((r) => casa(r, caminho))) || null;
}

export function podeAbrir(user, caminho) {
  if (ehAparelho(user)) return telasDoSetor(user.role).some((t) => t.rota === caminho);
  const tela = telaDoCaminho(caminho);
  return !!tela && tem(user, tela.codigos);
}

export function menuDe(user) {
  if (!user) return [];
  if (ehAparelho(user)) {
    return telasDoSetor(user.role).map(({ nome, rota }) => ({ ...telaDoCaminho(rota), nome, rotas: [rota] }));
  }
  const telas = TELAS.filter((t) => tem(user, t.codigos));
  // A tela de entrada do modelo vem primeiro (ex.: o caixa vê Caixa no topo).
  const inicio = telas.findIndex((t) => t.rotas[0] === TELA_INICIAL[user.role]);
  return inicio > 0 ? [telas[inicio], ...telas.slice(0, inicio), ...telas.slice(inicio + 1)] : telas;
}

export function telaInicial(user) {
  if (!user) return '/login';
  if (ehAparelho(user)) return rotaDoSetor(user.role);
  const doModelo = TELA_INICIAL[user.role];
  if (doModelo && podeAbrir(user, doModelo)) return doModelo;
  const primeira = menuDe(user)[0];
  return primeira ? primeira.rotas[0] : '/sem-acesso';
}

// Aviso "item pronto para a mesa X": quem tem Mesas (tabela aprovada: o caixa também).
export const avisoItemPronto = (user) => tem(user, 'mesas');

// ---------------------------------------------------------------------------
// Tela de usuário: caixas de marcar a partir do catálogo do servidor
// (GET /permissoes/catalogo). A conta guarda só o modelo (role) e os ajustes.

const modeloDe = (catalogo, role) => (catalogo?.modelos || []).find((m) => m.modelo === role);
export const codigosDoModelo = (catalogo, role) => new Set(modeloDe(catalogo, role)?.codigos || []);

// Origem de cada código para a pessoa: 'modelo', 'liberado', 'retirado' ou 'nao'.
export function origem(catalogo, form, codigo) {
  if (form.role === 'superadmin') return 'modelo'; // o superadmin tem tudo
  const base = codigosDoModelo(catalogo, form.role);
  if (base.has(codigo)) return (form.retirados || []).includes(codigo) ? 'retirado' : 'modelo';
  return (form.liberados || []).includes(codigo) ? 'liberado' : 'nao';
}

export const marcado = (catalogo, form, codigo) => ['modelo', 'liberado'].includes(origem(catalogo, form, codigo));

// Marca ou desmarca um código: mexe só nos ajustes, nunca no modelo.
export function alternar(catalogo, form, codigo) {
  const base = codigosDoModelo(catalogo, form.role);
  const tira = (lista) => (lista || []).filter((c) => c !== codigo);
  const poe = (lista) => [...tira(lista), codigo].sort();
  if (base.has(codigo)) {
    const retirado = (form.retirados || []).includes(codigo);
    return { ...form, retirados: retirado ? tira(form.retirados) : poe(form.retirados) };
  }
  const liberado = (form.liberados || []).includes(codigo);
  return { ...form, liberados: liberado ? tira(form.liberados) : poe(form.liberados) };
}

export const nomeDoCodigo = (catalogo, codigo) =>
  (catalogo?.codigos || []).find((c) => c.codigo === codigo)?.nome || codigo;

// "Garçom + Caixa − Fichas": o que aparece no cartão da pessoa.
export function resumoDaConta(catalogo, conta) {
  const nome = NOME_MODELO[conta?.role] || conta?.role || '';
  const mais = (conta?.liberados || []).map((c) => ` + ${nomeDoCodigo(catalogo, c)}`).join('');
  const menos = (conta?.retirados || []).map((c) => ` − ${nomeDoCodigo(catalogo, c)}`).join('');
  return nome + mais + menos;
}

// Histórico: o que mudou entre antes e depois, em palavras.
export function mudancas(catalogo, antes, depois) {
  const linhas = [];
  if (!antes) linhas.push(`Conta criada como ${NOME_MODELO[depois?.role] || depois?.role}`);
  else if (antes.role !== depois?.role) {
    linhas.push(`Modelo: ${NOME_MODELO[antes.role] || antes.role} → ${NOME_MODELO[depois?.role] || depois?.role}`);
  }
  const a = new Set(antes?.codigos || []);
  const d = new Set(depois?.codigos || []);
  const ganhou = [...d].filter((c) => !a.has(c)).map((c) => nomeDoCodigo(catalogo, c));
  const perdeu = [...a].filter((c) => !d.has(c)).map((c) => nomeDoCodigo(catalogo, c));
  if (antes && ganhou.length) linhas.push(`Ganhou: ${ganhou.join(', ')}`);
  if (antes && perdeu.length) linhas.push(`Perdeu: ${perdeu.join(', ')}`);
  return linhas.length ? linhas : ['Sem mudança de telas'];
}
