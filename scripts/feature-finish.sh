#!/usr/bin/env bash
# Fecha a frente num comando só, de dentro da sala:
#   1. commit automático do que estiver pendente, com a mensagem passada;
#   2. o lint da CI (ruff E9,F63,F7,F82) e a suíte inteira com o Postgres de teste;
#   3. push do ramo, PR contra a main (ou a PR que já estiver aberta);
#   4. espera da CI (só o workflow CI, a revisão automática não segura) e squash merge na main.
#
# Porte do bring_data/scripts/feature-finish.sh (push e PR) mais duas regras da Bring Data: a PR só abre depois da
# suíte completa (incidente de 18/09/2026, CI verde com teste falhando) e "Fez PR, faz o merge" (16/08/2026).
# CI vermelha para o script antes do merge, e a sala continua aberta para o conserto.
#
# Uso:  bash scripts/feature-finish.sh "mensagem do commit"
#       bash scripts/feature-finish.sh --sem-merge "mensagem"   (para na PR aberta: decisão que espera o Ramon)
set -euo pipefail

REPO_GH="ramonfilho/contato"
sem_merge=0
msg=""
for a in "$@"; do
  case "$a" in
    --sem-merge) sem_merge=1 ;;
    *) msg="$a" ;;
  esac
done

sala="$(git rev-parse --show-toplevel)"
ramo="$(git -C "$sala" rev-parse --abbrev-ref HEAD)"
if [ "$ramo" = "main" ] || [ "$ramo" = "HEAD" ]; then
  echo "Você está na main (ou sem ramo). O feature-finish roda DENTRO da sala da frente." >&2
  exit 1
fi

if [ -n "$(git -C "$sala" status --porcelain)" ]; then
  if [ -z "$msg" ]; then
    echo "Há mudança sem commit na sala. Passe a mensagem: bash scripts/feature-finish.sh \"mensagem\"" >&2
    exit 1
  fi
  echo "-> commit automático do que está pendente"
  git -C "$sala" add -A
  git -C "$sala" commit -m "$msg"
fi

# A main atual entra no ramo antes da suíte, por merge (sem reescrever o ramo, porque push forçado é recusado). Sem
# isso, uma PR que conflita com a main não dispara a CI no GitHub, como a #5 em 13/11/2026, depois que a #4 entrou.
echo "-> trazendo a main atual para o ramo"
git -C "$sala" fetch origin --quiet
if ! git -C "$sala" merge-base --is-ancestor origin/main HEAD; then
  if ! git -C "$sala" merge --no-edit origin/main; then
    echo "Conflito com a main. Resolva na sala, faça o commit do merge e rode o feature-finish de novo." >&2
    exit 1
  fi
fi

if [ "$(git -C "$sala" rev-list --count origin/main..HEAD)" = "0" ]; then
  echo "O ramo não tem nada além da origin/main. Nada a fechar." >&2
  exit 1
fi

# O ambiente é o mesmo do README e do scripts/deploy.sh (~/.venvs/contato), com o requirements.txt fixado em dia. O
# Python solto do Mac não serve de rede: em 13/11/2026 ele não tinha o SDK da Anthropic da tarefa 3, e três arquivos
# de teste nem carregavam. O pytest acha o pacote pela raiz da sala (pythonpath do pyproject.toml).
VENV="${CONTATO_VENV:-$HOME/.venvs/contato}"
if [ ! -x "$VENV/bin/python" ]; then
  echo "-> criando o ambiente $VENV"
  python3 -m venv "$VENV"
fi
echo "-> requisitos fixados no ambiente $VENV"
"$VENV/bin/python" -m pip install --quiet -r "$sala/requirements.txt"

echo "-> lint da CI"
(cd "$sala" && "$VENV/bin/python" -m ruff check --select E9,F63,F7,F82 contato tests)

echo "-> suíte inteira, com o Postgres de teste"
(cd "$sala" && bash scripts/postgres_teste.sh iniciar >/dev/null && "$VENV/bin/python" -m pytest -q)

echo "-> push do ramo $ramo"
git -C "$sala" push -u origin "$ramo"

num="$(cd "$sala" && gh pr list --repo "$REPO_GH" --head "$ramo" --state open --json number -q '.[0].number')"
if [ -z "$num" ]; then
  echo "-> abrindo a PR contra a main"
  (cd "$sala" && gh pr create --repo "$REPO_GH" --base main --head "$ramo" --fill-first)
  num="$(cd "$sala" && gh pr list --repo "$REPO_GH" --head "$ramo" --state open --json number -q '.[0].number')"
fi
echo "PR #$num"

if [ "$sem_merge" = "1" ]; then
  echo "--sem-merge: a PR #$num fica aberta, esperando a decisão."
  exit 0
fi

# Só a CI (o workflow "CI" do ci.yml) decide o merge. A revisão automática (revisao.yml) comenta a PR e, quando falha,
# vira um aviso com o link do log. Antes de 13/11/2026 o script esperava com `gh pr checks | grep -q .` sob pipefail:
# o gh sai com 1 quando qualquer check falhou, então a revisão vermelha fazia o script dizer "a CI não começou em 3
# minutos" com a CI já verde, e o `--watch --fail-fast` parava na mesma falha. O scripts/espera_ci.py tem os testes.
echo "-> esperando a CI da PR #$num (só o workflow CI)"
set +e
python3 "$sala/scripts/espera_ci.py" "$num" --repo "$REPO_GH" --workflow CI
saida_ci=$?
set -e
case "$saida_ci" in
  0) ;;
  1) echo "CI vermelha na PR #$num: o merge não sai. Conserte na sala e rode o feature-finish de novo." >&2; exit 1 ;;
  2)
    estado="$(cd "$sala" && gh pr view "$num" --repo "$REPO_GH" --json mergeable -q .mergeable)"
    echo "Nenhum check da CI apareceu na PR #$num em 3 minutos (mergeable=$estado). Com CONFLICTING, rode o" >&2
    echo "feature-finish de novo: ele traz a main e para no conflito para você resolver." >&2
    exit 1 ;;
  *) echo "A espera da CI da PR #$num parou sem resposta (saída $saida_ci, linhas acima). O merge não sai." >&2; exit 1 ;;
esac

echo "-> squash merge da PR #$num na main"
(cd "$sala" && gh pr merge "$num" --repo "$REPO_GH" --squash)
git -C "$sala" fetch origin --quiet

echo ""
echo "Fechado: PR #$num na main."
echo "Se a versão subiu (contato/__init__.py e CHANGELOG), crie a etiqueta no commit da main e dê push dela."
echo "Para limpar a sala: bash scripts/worktree-janitor.sh (simula) e depois --apply."
