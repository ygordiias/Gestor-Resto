"""Permissão por aba (PR 3).

- Cada aba do Gestor tem um CÓDIGO (CODIGOS). Algumas ações dentro de uma aba também
  têm código próprio (tipo "acao").
- Cada pessoa tem um MODELO, que é o próprio campo `role` (garçom, caixa, cozinha, bar,
  churrasqueira, gerente = "admin" ou superadmin). O modelo traz um conjunto pronto de
  códigos (MODELOS) e decide a tela de entrada.
- Em cima do modelo, códigos LIBERADOS e RETIRADOS só para aquela pessoa
  (campos `liberados` e `retirados` do usuário). Acesso = (modelo + liberados) − retirados.
- Quem não tem `liberados`/`retirados` fica só com o modelo: ninguém precisa ser migrado
  para continuar entrando, e o código antigo (que lê só `role`) continua funcionando.
- O superadmin tem todos os códigos, sempre.
- O CARGO (superadmin, gerente ou equipe) decide quem autoriza com PIN e quem libera
  códigos. Nenhum código dá PIN.

A tabela de cada rota fica em rotas_permissoes.py. Esta é a única fonte: o menu do
frontend (lib/permissoes.js) é um espelho conferido por teste.
"""
from typing import Iterable, Optional

# ---------------------------------------------------------------- códigos
# código: (área, nome na tela, "aba" ou "acao")
CODIGOS = {
    "mesas": ("salao", "Mesas e comandas", "aba"),
    "reservas": ("salao", "Reservas", "aba"),
    "cartas": ("salao", "Cartas EMAÚS", "aba"),
    "caixa": ("caixa", "Caixa", "aba"),
    "pedidos_online": ("caixa", "Pedidos online", "aba"),
    "entrega_ligar": ("caixa", "Ligar/desligar a entrega", "acao"),
    "notas": ("caixa", "Notas fiscais", "aba"),
    "atendimento": ("caixa", "Atendimento WhatsApp", "aba"),
    "cozinha": ("producao", "Cozinha", "aba"),
    "bar": ("producao", "Bar", "aba"),
    "churrasqueira": ("producao", "Churrasqueira", "aba"),
    "tarefas": ("producao", "Tarefas", "aba"),
    "tarefas_gerir": ("producao", "Criar e revisar tarefas", "acao"),
    "fichas": ("producao", "Fichas técnicas (ler)", "aba"),
    "fichas_editar": ("producao", "Criar e editar fichas técnicas", "acao"),
    "producao": ("producao", "Produção", "aba"),
    "dashboard": ("gestao", "Dashboard", "aba"),
    "cardapio": ("gestao", "Cardápio, promoções, cupons e ligação NostFood", "aba"),
    "estoque": ("gestao", "Estoque", "aba"),
    "cmv": ("gestao", "CMV", "aba"),
    "relatorios": ("gestao", "Relatórios", "aba"),
    "consumo_cadastro": ("gestao", "Cadastro do consumo de funcionários", "acao"),
    "cartas_gerir": ("gestao", "Anular e estornar cartas, ver contatos", "acao"),
    "usuarios": ("gestao", "Usuários da equipe", "aba"),
    "configuracoes": ("sistema", "Configurações", "aba"),
    "financeiro": ("sistema", "Financeiro", "aba"),
    "exportar": ("sistema", "Exportar relatórios", "acao"),
    "bot": ("sistema", "Bot EMAÚS", "aba"),
    "mesas_cadastro": ("sistema", "Criar e excluir mesas e comandas físicas", "acao"),
    "aparelhos": ("sistema", "Aparelhos, PIN e avisos de bloqueio", "aba"),
}
AREAS = {
    "salao": "Salão",
    "caixa": "Caixa",
    "producao": "Produção",
    "gestao": "Gestão",
    "sistema": "Sistema",
}
TODOS = frozenset(CODIGOS)
# P3 (22/12/2026): o gerente libera só os códigos destas áreas.
AREAS_DA_EQUIPE = ("salao", "caixa", "producao")
CODIGOS_DA_EQUIPE = frozenset(c for c, (area, _, _) in CODIGOS.items() if area in AREAS_DA_EQUIPE)


def area(codigo: str) -> str:
    return CODIGOS[codigo][0]


# ---------------------------------------------------------------- modelos
# Tabela "modelo × códigos" aprovada pelo dono em 22/12/2026 (plano, seção 4).
# Cada modelo reproduz o acesso de hoje do perfil, com duas exceções aprovadas:
# P1: o gerente perde configuracoes, financeiro, exportar, bot e mesas_cadastro;
# P2: o caixa ganha entrega_ligar.
# Cartas EMAÚS (27/12/2026): mesmo acesso da main, garçom, caixa, bar e gestão; só a gestão gere.
_EQUIPE_BASE = {"tarefas", "fichas"}
MODELOS = {
    "waiter": frozenset({"mesas", "reservas", "cartas"} | _EQUIPE_BASE),
    "cashier": frozenset({"mesas", "reservas", "caixa", "pedidos_online", "entrega_ligar", "notas", "atendimento", "cartas"} | _EQUIPE_BASE),
    "kitchen": frozenset({"cozinha", "churrasqueira"} | _EQUIPE_BASE),  # P4: a cozinha mantém a churrasqueira
    "bar": frozenset({"bar", "cartas"} | _EQUIPE_BASE),
    "grill": frozenset({"churrasqueira"}),
    "admin": TODOS - {"configuracoes", "financeiro", "exportar", "bot", "mesas_cadastro", "aparelhos"},
    "superadmin": TODOS,
}
NOME_MODELO = {
    "waiter": "Garçom",
    "cashier": "Caixa",
    "kitchen": "Cozinha",
    "bar": "Bar",
    "grill": "Churrasqueira",
    "admin": "Gerente",
    "superadmin": "Superadmin",
}
TELA_INICIAL = {
    "waiter": "/tables",
    "cashier": "/cashier",
    "kitchen": "/kitchen",
    "bar": "/bar",
    "grill": "/grill",
    "admin": "/dashboard",
    "superadmin": "/dashboard",
}
# Cargo: quem autoriza com PIN e quem libera códigos. Gestão não se ajusta por código.
CARGOS_GESTAO = ("superadmin", "admin")
MODELOS_DA_EQUIPE = ("waiter", "cashier", "kitchen", "bar", "grill")
# Aparelho fixo (L2): só os códigos das telas do setor, nunca o modelo inteiro.
# A Cozinha é um computador com duas telas: /kds/kitchen e /kds/grill.
CODIGOS_DO_APARELHO = {"kitchen": frozenset({"cozinha", "churrasqueira"}), "bar": frozenset({"bar"}),
                       "grill": frozenset({"churrasqueira"})}
# Setor das tarefas (operational_modules.py) que cada código dá.
SETOR_DO_CODIGO = {"mesas": "service", "caixa": "cashier", "cozinha": "kitchen", "bar": "bar"}


def cargo(user: Optional[dict]) -> str:
    """"superadmin", "admin" (gerente) ou "equipe"."""
    role = (user or {}).get("role")
    return role if role in CARGOS_GESTAO else "equipe"


def _lista(valor) -> set:
    if not isinstance(valor, (list, tuple, set, frozenset)):
        return set()
    return {c for c in valor if isinstance(c, str) and c in CODIGOS}


def ajustes(user: Optional[dict]) -> tuple:
    """(liberados, retirados) válidos da pessoa. Códigos desconhecidos são ignorados."""
    user = user or {}
    return _lista(user.get("liberados")), _lista(user.get("retirados"))


def codigos(user: Optional[dict]) -> frozenset:
    """Todos os códigos que a pessoa tem agora. Lido do banco a cada requisição."""
    if not user:
        return frozenset()
    role = user.get("role")
    if user.get("is_device"):
        return CODIGOS_DO_APARELHO.get(role, frozenset())
    if role == "superadmin":
        return TODOS
    base = MODELOS.get(role)
    if base is None:
        return frozenset()
    liberados, retirados = ajustes(user)
    return frozenset((base | liberados) - retirados)


def tem(user: Optional[dict], *codigos_aceitos: str) -> bool:
    """True se a pessoa tem PELO MENOS UM dos códigos."""
    return bool(codigos(user) & set(codigos_aceitos))


def ve_dados_cliente(user: Optional[dict]) -> bool:
    """Telefone, endereço e troco do cliente: quem tem caixa ou pedidos online."""
    return tem(user, "caixa", "pedidos_online")


def setores_de_tarefa(user: Optional[dict]) -> set:
    return {SETOR_DO_CODIGO[c] for c in codigos(user) if c in SETOR_DO_CODIGO}


def normalizar_ajustes(role: str, liberados: Iterable, retirados: Iterable) -> tuple:
    """Guarda só o que muda algo em relação ao modelo: liberado que o modelo já tem
    e retirado que o modelo não tem são descartados. Listas ordenadas."""
    base = MODELOS.get(role, frozenset())
    lib, ret = _lista(list(liberados or [])), _lista(list(retirados or []))
    lib, ret = lib - base, (ret & base) - lib
    return sorted(lib), sorted(ret)


def foto(user: Optional[dict]) -> dict:
    """Estado de permissão gravado no histórico (antes e depois)."""
    liberados, retirados = ajustes(user)
    return {
        "role": (user or {}).get("role"),
        "liberados": sorted(liberados),
        "retirados": sorted(retirados),
        "codigos": sorted(codigos(user)),
    }


def recusa_de_mudanca(editor: dict, antes: Optional[dict], depois: dict) -> Optional[str]:
    """Motivo da recusa (403), ou None se o editor pode fazer a mudança.

    `antes` é a conta como está (None no cadastro); `depois`, como ficaria
    (role, liberados, retirados).
    - Superadmin: tudo.
    - Gerente (ou alguém da equipe a quem o superadmin liberou `usuarios`): só contas
      da equipe, antes e depois; só modelos da equipe; e os códigos que liga ou desliga
      à mão têm de ser de Salão, Caixa ou Produção (P3). Nunca cria nem promove gerente
      ou superadmin.
    """
    if cargo(editor) == "superadmin":
        return None
    if not tem(editor, "usuarios"):
        return "Sem permissão para mudar usuários"
    if antes is not None and cargo(antes) != "equipe":
        return "Só o superadmin muda contas de gerente e de superadmin"
    if depois.get("role") not in MODELOS_DA_EQUIPE:
        return "Só o superadmin cria ou promove gerente e superadmin"
    lib_antes, ret_antes = ajustes(antes)
    lib_depois, ret_depois = ajustes(depois)
    mexidos = (lib_antes ^ lib_depois) | (ret_antes ^ ret_depois)
    proibidos = sorted(c for c in mexidos if c not in CODIGOS_DA_EQUIPE)
    if proibidos:
        return "Só o superadmin libera ou retira: " + ", ".join(proibidos)
    return None


def catalogo() -> dict:
    """O que o frontend precisa para montar a tela de usuário."""
    return {
        "areas": [{"id": a, "nome": n} for a, n in AREAS.items()],
        "codigos": [{"codigo": c, "area": a, "nome": n, "tipo": t} for c, (a, n, t) in CODIGOS.items()],
        "modelos": [
            {"modelo": m, "nome": NOME_MODELO[m], "codigos": sorted(MODELOS[m]), "tela_inicial": TELA_INICIAL[m]}
            for m in MODELOS
        ],
        "codigos_da_equipe": sorted(CODIGOS_DA_EQUIPE),
    }
