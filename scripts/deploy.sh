#!/bin/bash
# deploy.sh <tag> [venda|partido ...] [--sem-fetch] [--kickstart]: instala a tag pedida e recarrega os
# timers (engenharia 3.12). Voltar uma versão é rodar o mesmo script com a tag anterior, desde que ela
# já tenha o scripts/rodada.sh e o plist de launchd/ (a v0.0.1 não tem, e voltar para ela deixaria o
# plist instalado chamando um script que não existe):
#   scripts/deploy.sh v0.1.0 venda
#
# Passos: git fetch, git checkout da tag, pip install (requirements.txt fixado e o pacote em modo
# editável), as migrações de cada instância, e os timers. No Mac, cada plist de launchd/ da instância é
# copiado para ~/Library/LaunchAgents/ e recarregado (bootout e bootstrap), que é o "reiniciar o timer"
# do launchd: a rodada seguinte já roda o código da tag. No Linux, systemctl restart
# contato-<instancia>.target, quando as units existirem (fase 2, engenharia 4.4).
# Nenhum job dispara na hora, a não ser com --kickstart. Para disparar um à mão:
#   launchctl kickstart gui/$(id -u)/com.bringdata.<instancia>-<job>
# Só os plists que estão direto em launchd/ são instalados. O que fica em launchd/desligados/ é registro e
# nunca vai para ~/Library/LaunchAgents: é o caso do com.bringdata.venda-batimento, desligado em 11/11/2026,
# porque o batimento roda no agendamento contato-venda-batimento da AWS às 06:50 de Brasília.
# --sem-fetch instala o que já está no clone (teste local, sem rede).
# O script recusa três coisas antes de mexer em qualquer coisa: clone com mudança não commitada (o
# launchd roda o código do clone, e o deploy tem que ser a tag e só a tag), nome que não é tag, e tag
# cujo contato/__init__.py diz outra versão (historico_de_execucao_dos_programas_com_custo_e_erro.versao grava v<__version__>, e tem que ser a tag).
set -euo pipefail

TAG=""
SEM_FETCH=0
KICKSTART=0
INSTANCIAS=()
for arg in "$@"; do
  case "$arg" in
    --sem-fetch) SEM_FETCH=1 ;;
    --kickstart) KICKSTART=1 ;;
    venda|partido) INSTANCIAS+=("$arg") ;;
    -*) echo "opcao desconhecida: $arg" >&2; exit 2 ;;
    *)
      if [ -z "$TAG" ]; then TAG="$arg"; else echo "argumento a mais: $arg" >&2; exit 2; fi
      ;;
  esac
done
if [ -z "$TAG" ]; then
  echo "uso: scripts/deploy.sh <tag> [venda|partido ...] [--sem-fetch] [--kickstart]" >&2
  exit 2
fi
if [ ${#INSTANCIAS[@]} -eq 0 ]; then
  INSTANCIAS=(venda partido)
fi

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${CONTATO_VENV:-$HOME/.venvs/contato}"
PY="$VENV/bin/python"
if [ ! -x "$PY" ]; then
  echo "venv nao encontrado em $VENV (crie com: python3 -m venv $VENV)" >&2
  exit 1
fi
INICIO=$(date +%s)

cd "$RAIZ"
if ! git diff --quiet HEAD --; then
  echo "o clone tem mudanca nao commitada (veja git status): commite ou guarde com git stash antes do deploy" >&2
  exit 1
fi
if [ "$SEM_FETCH" = "1" ]; then
  echo "1/5 git fetch pulado (--sem-fetch)"
else
  echo "1/5 git fetch --tags origin"
  git fetch --tags --quiet origin
fi
if ! git rev-parse -q --verify "refs/tags/$TAG" > /dev/null; then
  echo "tag nao existe: $TAG (tags do clone: $(git tag --list 'v*' | tr '\n' ' '))" >&2
  exit 1
fi
VERSAO_DA_TAG="$(git show "$TAG:contato/__init__.py" | sed -n 's/^__version__ = "\(.*\)"$/\1/p')"
if [ "v$VERSAO_DA_TAG" != "$TAG" ]; then
  echo "a tag $TAG traz contato.__version__ = \"$VERSAO_DA_TAG\", e historico_de_execucao_dos_programas_com_custo_e_erro.versao gravaria v$VERSAO_DA_TAG: marque a tag de novo" >&2
  exit 1
fi
echo "2/5 git checkout $TAG"
git checkout --quiet "$TAG"
echo "3/5 pip install (requirements.txt fixado e o pacote em modo editavel)"
"$PY" -m pip install --quiet -r requirements.txt
"$PY" -m pip install --quiet -e .
echo "4/5 migracoes"
for instancia in "${INSTANCIAS[@]}"; do
  "$PY" -m contato.db migrar "$instancia"
done
echo "5/5 timers"
case "$(uname -s)" in
  Darwin)
    DOMINIO="gui/$(id -u)"
    AGENTES="$HOME/Library/LaunchAgents"
    mkdir -p "$AGENTES"
    for instancia in "${INSTANCIAS[@]}"; do
      achou=0
      for plist in "$RAIZ"/launchd/com.bringdata."$instancia"-*.plist; do
        [ -e "$plist" ] || continue
        achou=1
        rotulo="$(basename "$plist" .plist)"
        destino="$AGENTES/$rotulo.plist"
        plutil -lint -s "$plist"
        # O launchd abre o stdout e o stderr do plist antes de chamar o programa, e não cria a pasta.
        mkdir -p "$HOME/sistemas/$instancia/logs"
        cp "$plist" "$destino"
        if launchctl print "$DOMINIO/$rotulo" >/dev/null 2>&1; then
          launchctl bootout "$DOMINIO/$rotulo"
          # O bootout devolve antes de o serviço sumir, e um bootstrap nessa hora cai com "Input/output error".
          for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
            launchctl print "$DOMINIO/$rotulo" >/dev/null 2>&1 || break
            sleep 0.5
          done
        fi
        launchctl bootstrap "$DOMINIO" "$destino"
        if [ "$KICKSTART" = "1" ]; then
          launchctl kickstart "$DOMINIO/$rotulo"
        fi
        # awk lê tudo até o fim: um grep -m1 fecharia o pipe cedo e o launchctl morreria por SIGPIPE (pipefail).
        estado="$(launchctl print "$DOMINIO/$rotulo" | awk '!achou && /^[[:space:]]*state = / { sub(/^[[:space:]]+/, ""); print; achou = 1 }')"
        echo "   $rotulo recarregado ($estado)"
      done
      if [ "$achou" = "0" ]; then
        echo "   $instancia: nenhum plist em launchd/ ainda"
      fi
    done
    ;;
  Linux)
    for instancia in "${INSTANCIAS[@]}"; do
      unidade="$(systemctl list-units --all --no-legend "contato-${instancia}.target" 2>/dev/null || true)"
      if [ -n "$unidade" ]; then
        systemctl restart "contato-${instancia}.target"
      else
        echo "   contato-${instancia}.target ainda nao existe (fase 2, engenharia 4.4)"
      fi
    done
    ;;
esac
echo "instalada: $TAG ($(git rev-parse --short HEAD)) em $(( $(date +%s) - INICIO ))s"
