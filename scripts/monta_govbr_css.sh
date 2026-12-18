#!/bin/sh
# Refaz contato/tela_estatica/govbr.css a partir do pacote @govbr-ds/core 3.7.0 do registro npm (MIT). Uso: scripts/monta_govbr_css.sh <pasta do pacote descompactado>
set -e
G="$1"; S="$(dirname "$0")/../contato/tela_estatica"
{ echo "/* @govbr-ds/core 3.7.0 (MIT): tokens e os componentes usados pela tela, sem alteração. Montagem: scripts/monta_govbr_css.sh */"
  cat "$G/dist/core-tokens.min.css"
  for c in button input select table tag message pagination breadcrumb card divider skiplink list; do echo; cat "$G/dist/components/$c/$c.min.css"; done
  echo; grep -o "body{margin:0}" "$G/dist/core-base.min.css" | head -1; grep -o "body{--bg-color[^}]*}" "$G/dist/core-base.min.css" | head -1; } > "$S/govbr.css"
cp "$G/LICENSE" "$S/govbr-LICENSE.txt"
