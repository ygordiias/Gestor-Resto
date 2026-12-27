#!/bin/bash
# Abre as telas de pedidos ao ligar o computador (Linux Mint). Um aparelho fixo, uma sessão, várias janelas.
# Uso: abrir-telas.sh cozinha | bar        Passo a passo: docs/kds-aparelho-fixo.md
# Dois monitores: a Cozinha fica no primeiro e o Grill no segundo. Para inverter: KDS_INVERTER=1
SITE="${KDS_SITE:-https://gestorresto.com.br}"
PERFIL="${KDS_PERFIL:-$HOME/.config/gestor-kds}"   # separado do navegador do dia a dia
case "$1" in
  cozinha) TELAS=(kitchen grill) ;;
  bar) TELAS=(bar) ;;
  *) echo "Uso: $0 cozinha | bar"; exit 1 ;;
esac
[ "$KDS_INVERTER" = 1 ] && [ ${#TELAS[@]} = 2 ] && TELAS=(grill kitchen)

for n in google-chrome chromium chromium-browser brave-browser; do command -v "$n" >/dev/null && NAVEGADOR="$n" && break; done
[ -z "$NAVEGADOR" ] && { echo "Instale o Google Chrome ou o Chromium"; exit 1; }

# A tela não apaga nem bloqueia.
xset s off -dpms 2>/dev/null

# Espera a internet por até 5 min. Depois abre assim mesmo: a tela tenta sozinha.
for _ in $(seq 60); do curl -fs -m 5 -o /dev/null "$SITE" && break; sleep 5; done

# Posição (X Y) de cada monitor, do mais à esquerda para o mais à direita.
mapfile -t MONITORES < <(xrandr --query 2>/dev/null | grep ' connected' | grep -oE '[0-9]+x[0-9]+\+[0-9]+\+[0-9]+' \
  | awk -F'[x+]' '{print $3, $4}' | sort -n)

for i in "${!TELAS[@]}"; do
  tela="${TELAS[$i]}"
  "$NAVEGADOR" --user-data-dir="$PERFIL" --app="$SITE/kds/$tela" --no-first-run --no-default-browser-check \
    --hide-crash-restore-bubble --autoplay-policy=no-user-gesture-required >/dev/null 2>&1 &
  # Leva a janela para o monitor dela e põe em tela cheia (precisa do wmctrl).
  for _ in $(seq 30); do
    janela=$(wmctrl -lx 2>/dev/null | grep -F "__kds_$tela" | awk '{print $1; exit}')
    [ -n "$janela" ] && break
    sleep 1
  done
  [ -z "$janela" ] && continue
  read -r x y <<< "${MONITORES[$i]:-${MONITORES[0]:-0 0}}"
  wmctrl -ir "$janela" -b remove,maximized_vert,maximized_horz
  wmctrl -ir "$janela" -e "0,$x,$y,900,600"
  sleep 1
  wmctrl -ir "$janela" -b add,fullscreen
done
