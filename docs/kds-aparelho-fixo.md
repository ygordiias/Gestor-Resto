# Telas da cozinha e do bar: ativar e abrir sozinhas

Vale para computador com **Linux Mint**. Dá para fazer tudo pelo **RustDesk**. A tela não usa login de pessoa.

| Computador | Setor do aparelho | Endereços |
|---|---|---|
| Cozinha (duas telas) | Cozinha | `gestorresto.com.br/kds/kitchen` e `gestorresto.com.br/kds/grill` |
| Bar | Bar | `gestorresto.com.br/kds/bar` |

## 1. Preparar o computador (uma vez em cada um)

Entre pelo RustDesk, abra o **Terminal** e cole, uma linha por vez:

```bash
sudo apt install -y wmctrl curl
mkdir -p ~/kds
curl -fsSL https://raw.githubusercontent.com/ygordiias/Gestor-Resto/main/scripts/kds/abrir-telas.sh -o ~/kds/abrir-telas.sh
chmod +x ~/kds/abrir-telas.sh
```

O navegador precisa ser o Google Chrome ou o Chromium. O `curl` só funciona depois que esta mudança estiver na `main`. Antes disso, copie o arquivo `scripts/kds/abrir-telas.sh` pela transferência de arquivos do RustDesk para a pasta `kds`.

## 2. Abrir sozinho quando ligar

1. Menu do Mint > **Aplicativos de Sessão** > **+** > **Comando personalizado**.
2. Nome: `Telas de pedidos`. Atraso: `10` segundos.
3. Comando na cozinha: `bash -c "$HOME/kds/abrir-telas.sh cozinha"`. No bar: `bash -c "$HOME/kds/abrir-telas.sh bar"`.
4. Menu > **Janela de Início de Sessão** > **Usuários** > ligue o **início de sessão automático** com o usuário do computador. Sem isso ele para na senha do Mint.
5. Menu > **Gerenciamento de Energia**: desligar a tela e suspender = **Nunca**. Em **Proteção de Tela**: atraso = **Nunca**.

## 3. Ativar

1. Reinicie o computador. As janelas abrem em **Ativar aparelho**.
2. No **seu** computador ou celular, entre como superadmin > **Aparelhos** > **Novo aparelho**. Cozinha: nome `PC da cozinha`, setor **Cozinha**. Bar: nome `PC do bar`, setor **Bar**.
3. Pelo RustDesk, digite o código em **uma** das janelas. Ele vale 10 minutos. Na cozinha, a outra janela entra junto.
4. Confira: uma tela com todos os pedidos e botões, a outra só com os itens do grill.
5. Telas trocadas? No comando do passo 2, use `bash -c "KDS_INVERTER=1 $HOME/kds/abrir-telas.sh cozinha"`.

Nunca digite a senha do superadmin no computador da cozinha ou do bar. Se havia sessão do usuário "cozinha" no navegador antigo, pode deixar de usá-la: as telas novas usam um perfil separado.

## No dia a dia

- **"Reconectando..." em letras grandes:** caiu a internet ou o sistema. Os pedidos à vista são os últimos recebidos. Não precisa de F5: ela volta sozinha e busca o que faltou.
- **Pediu código de novo:** só acontece se alguém desconectou o aparelho ou gerou código novo em **Aparelhos**, ou se apagaram os dados do navegador. Há um caso raro: o sistema cair no instante exato em que a tela renovava a sessão e o computador ficar mais de 24 h sem conectar. Gere um código novo.
- **Ativou no computador errado:** na tela de pedidos, clique em **Sair deste aparelho** (no menu lateral ou, no Grill, no fim da tela) e digite o PIN de um administrador. Ou, em outro navegador, **Aparelhos** > **Desconectar**.
- **Fechou uma janela sem querer** (Alt+F4 fecha): reinicie o computador.
