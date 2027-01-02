#!/bin/bash
# montar_pacote_lambda.sh [venda|partido|compras|tela|edital] [pasta de saída]: monta o zip único das duas Lambdas da instância
# (contato-<instancia>-banco e contato-<instancia>-porta) para Linux arm64 e python3.13, sem tocar na AWS.
# Tarefa 3 da captação, plano de 06/11/2026: um zip só para as duas Lambdas, sem bucket no S3, com o boto3 dentro.
#
# Entrada: o pacote contato do clone, instancias/<instancia>.toml, na venda também instancias/produtos.toml (o catálogo
# de produtos, que a marca de produto lê dentro da Lambda banco) e scripts/aws/requisitos_lambda.txt.
# O que acontece:
#   1- o pip baixa as rodas (wheels) para Linux arm64 e CPython 3.13 numa pasta temporária nova
#      (--platform manylinux2014_aarch64, manylinux_2_28_aarch64 e manylinux_2_34_aarch64, --only-binary=:all:),
#      porque o Mac roda outra plataforma e o zip roda na Lambda arm64;
#   2- o pacote contato entra inteiro, sem __pycache__, e só o TOML da instância pedida entra em instancias/,
#      porque a venda e o partido não compartilham nada (Lei 9.504, art. 57-E). O catálogo de produtos
#      (instancias/produtos.toml) é da venda e entra só no pacote dela;
#   3- o zip sai com a ordem dos arquivos e a data fixas, e todo arquivo legível por todos (0644), como a Lambda pede.
# Saída: <saída>/contato_lambda_<instancia>_arm64.zip, a lista do que entrou em
#   <saída>/contato_lambda_<instancia>_arm64.versoes.txt e um JSON no stdout com os tamanhos. Sai 1 quando o zip passa
#   dos 50 MB compactados ou dos 250 MB descompactados (os limites do envio direto, sem S3), ou quando falta peça.
#
# O handler de cada Lambda: contato.lambdas.banco.handler e contato.lambdas.porta.handler. No pacote da instância compras
# (o piloto de compras, 18/12/2026) as funções são contato.lambdas.compras_banco.handler e
# contato.lambdas.compras_migracao.handler, e o TOML dela é o único que entra em instancias/. Ele leva também contato/agendados.json, a lista dos
# programas agendados que scripts/aws/lista_dos_agendados.py tira da declaração da nuvem nesta hora (24/12/2026). No pacote "tela" (a tela do piloto
# de compras) as funções são contato.tela_do_piloto.handler e contato.lambdas.redator.handler, que escreve os documentos da compra (27/12/2026). Ele não tem TOML (a tela não abre o banco, só chama
# a função do banco do piloto) e leva as folhas, o script, a fonte e os logos de contato/tela_estatica/ junto do pacote contato/.
# No pacote "edital" (23/12/2026) a função é só uma, contato.entrega_do_edital_de_fora.handler, que entrega ao redator o edital de outro
# órgão. Ele também não tem TOML, leva o cliente do portal federal, e as dependências dele são só as de scripts/aws/requisitos_edital.txt.
# Variáveis para teste: CONTATO_PIP (um executável no lugar de "python3 -m pip") e CONTATO_PYTHON (o python que
# monta o zip). Nenhum segredo entra no zip: o TOML só tem nomes de variável, e o config recusa um TOML com valor.
set -euo pipefail

INSTANCIA="${1:-venda}"
case "$INSTANCIA" in
  venda|partido|compras|tela|edital) ;;
  *) echo "uso: scripts/aws/montar_pacote_lambda.sh [venda|partido|compras|tela|edital] [pasta de saida]" >&2; exit 2 ;;
esac
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
SAIDA="${2:-$RAIZ/dist}"
PYTHON="${CONTATO_PYTHON:-python3}"
if [ -n "${CONTATO_PIP:-}" ]; then
  PIP=("$CONTATO_PIP")
else
  PIP=("$PYTHON" -m pip)
fi
REQUISITOS="$RAIZ/scripts/aws/requisitos_lambda.txt"
TOML="$RAIZ/instancias/$INSTANCIA.toml"
NOME="contato_lambda_${INSTANCIA}_arm64"

ARQUIVOS_DA_INSTANCIA=("$TOML" "$RAIZ/contato/lambdas/banco.py" "$RAIZ/contato/lambdas/porta.py")
if [ "$INSTANCIA" = "tela" ]; then
  ARQUIVOS_DA_INSTANCIA=("$RAIZ/contato/tela_do_piloto.py")
fi
if [ "$INSTANCIA" = "edital" ]; then
  ARQUIVOS_DA_INSTANCIA=("$RAIZ/contato/entrega_do_edital_de_fora.py")
  REQUISITOS="$RAIZ/scripts/aws/requisitos_edital.txt"
fi
for arquivo in "$REQUISITOS" "${ARQUIVOS_DA_INSTANCIA[@]}"; do
  if [ ! -f "$arquivo" ]; then
    echo "falta $arquivo" >&2
    exit 1
  fi
done
mkdir -p "$SAIDA"
MONTAGEM="$(mktemp -d "${TMPDIR:-/tmp}/contato_lambda.XXXXXX")"
echo "montagem em $MONTAGEM" >&2

"${PIP[@]}" install \
  --quiet \
  --disable-pip-version-check \
  --no-compile \
  --target "$MONTAGEM" \
  --implementation cp \
  --python-version 3.13 \
  --platform manylinux2014_aarch64 \
  --platform manylinux_2_28_aarch64 \
  --platform manylinux_2_34_aarch64 \
  --only-binary=:all: \
  -r "$REQUISITOS"

"${PIP[@]}" freeze --path "$MONTAGEM" > "$SAIDA/$NOME.versoes.txt"

"$PYTHON" - "$RAIZ" "$MONTAGEM" "$INSTANCIA" "$SAIDA/$NOME.zip" <<'PY'
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

raiz, montagem, instancia, destino = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
LIMITE_ZIP = 50 * 1024 * 1024
LIMITE_ABERTO = 250 * 1024 * 1024
DATA_FIXA = (1980, 1, 1, 0, 0, 0)

pacote = montagem / "contato"
if pacote.exists():
    print(f"a montagem ja tem contato/ vindo do pip: {pacote}", file=sys.stderr)
    sys.exit(1)
shutil.copytree(raiz / "contato", pacote, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
# Do carga_mapa só entram a nova tentativa e o registro de rodada (rodada.py), a regra do item que o Portal recusa (recusa_do_portal.py) e as permissões
# do usuário restrito, que a função da migração concede depois de migrar (contato/lambdas/migracao.py). O resto do carga_mapa roda na imagem do leitor e na da varredura.
(montagem / "carga_mapa").mkdir()
# No pacote do piloto de compras entram também o cliente do portal federal e os campos de compra que a função dos leitores
# (contato/lambdas/compras_leitor.py) usa, e a leitura de lista que conta os itens (laco.py, 24/12/2026) com o que ela importa.
leitores = ("pncp.py", "compra.py", "publicacao.py", "laco.py", "armazem.py", "evento.py", "vez.py") if instancia in ("compras", "edital") else ()
for nome in ("__init__.py", "permissoes.py", "recusa_do_portal.py", "rodada.py", *leitores):
    shutil.copy2(raiz / "carga_mapa" / nome, montagem / "carga_mapa" / nome)
sem_toml = instancia in ("tela", "edital")
if not sem_toml:
    (montagem / "instancias").mkdir()
    shutil.copy2(raiz / "instancias" / f"{instancia}.toml", montagem / "instancias" / f"{instancia}.toml")
# O catálogo de produtos é da venda e só entra no pacote dela: a Lambda banco lê os termos dele para marcar a
# publicação (contato/marca.py). No pacote do partido ele não entra, e lá a marca não grava nada.
da_venda = ["instancias/produtos.toml"] if instancia == "venda" else []
for nome in da_venda:
    shutil.copy2(raiz / nome, montagem / nome)
# A lista que a conferência diária dos programas agendados lê (contato/agendados.py). O relógio que ela não souber ler para a montagem.
if instancia == "compras":
    with (pacote / "agendados.json").open("wb") as lista:
        subprocess.run([sys.executable, str(raiz / "scripts" / "aws" / "lista_dos_agendados.py")], stdout=lista, check=True)

arquivos = sorted(
    p for p in montagem.rglob("*")
    if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
)
nomes = {p.relative_to(montagem).as_posix() for p in arquivos}
obrigatorios = [
    "contato/lambdas/banco.py",
    "contato/lambdas/porta.py",
    "contato/lambdas/migracao.py",
    "contato/lambdas/compras_banco.py",
    "contato/partes_corrigidas_a_mao.json",
    "contato/compras_que_pararam.toml",
    "contato/assuntos_do_documento.json",
    "contato/lambdas/compras_migracao.py",
    "contato/lambdas/compras_copia.py",
    "contato/compras_contratos.py",
    "contato/compras_da_copia.py",
    "contato/compras_do_cliente.py",
    "contato/lambdas/compras_leitor.py",
    "contato/compras_leitor.py",
    "contato/migracoes_compras/0001_identidade_do_banco_e_prova_de_ligacao.sql",
    "carga_mapa/permissoes.py",
    "carga_mapa/recusa_do_portal.py",
    *(f"carga_mapa/{n}" for n in leitores),
    "contato/migrations/0001_init.sql",
    "contato/precos_modelo.json",
    f"instancias/{instancia}.toml",
    *da_venda,
    *(["contato/agendados.json"] if instancia == "compras" else []),
    "contato/marca.py",
    "psycopg/__init__.py",
    "pdfminer/__init__.py",
    "anthropic/__init__.py",
    "boto3/__init__.py",
]
if instancia == "tela":
    obrigatorios = [
        "contato/tela_do_piloto.py", "contato/tela_visual.py", "contato/tela_exemplo.py", "contato/nuvem.py",
        "contato/tela_estatica/govbr.css", "contato/tela_estatica/tema-bring.css", "contato/tela_estatica/tela.css",
        "contato/tela_estatica/tela.js", "contato/tela_estatica/sora-400-latin.woff2", "contato/tela_estatica/sora-400-latin-ext.woff2",
        "contato/tela_estatica/logo-branca-bring.svg", "contato/tela_estatica/logo-azul-escura-bring.svg",
        "boto3/__init__.py",
        # o redator dos documentos (compras_redator.tf) roda deste mesmo pacote
        "contato/lambdas/redator.py", "contato/redator_instrucoes/regras.md", "contato/redator_instrucoes/estudo_tecnico.md",
        "contato/redator_instrucoes/termo_de_referencia.md", "contato/precos_modelo.json", "anthropic/__init__.py", "psycopg/__init__.py",
        # as duas versões da escrita nova (contato/escrita_pelas_versoes.py), com a lei que elas leem
        "contato/escrita_versoes/roda.py", "contato/escrita_versoes/versoes.json", "contato/escrita_versoes/sem_ia/escreve.py", "contato/escrita_versoes/sem_ia/lista_da_lei.txt",
        "contato/escrita_versoes/agente_redator/especificacao.txt", "contato/escrita_versoes/agente_redator/prazos_mais_comuns.json", "contato/escrita_versoes/agente_redator/versoes/agente_redator/redige.py",
        "contato/dados/base_dos_decretos/leis_federais/lei_14133_2021.md", "yaml/__init__.py",
    ]
if instancia == "edital":
    obrigatorios = ["contato/entrega_do_edital_de_fora.py", "contato/formas_que_servem.json", "contato/juiz_da_base_de_leitura.py",
                    "contato/precos_modelo.json", "contato/nuvem.py", *(f"carga_mapa/{n}" for n in leitores), "boto3/__init__.py",
                    "psycopg/__init__.py", "pypdfium2/__init__.py", "numpy/__init__.py", "snowballstemmer/__init__.py",
                    "contato/indice_de_fora.py", "contato/partes_do_documento_da_compra.py", "contato/assuntos_do_documento.json"]
faltam = [nome for nome in obrigatorios if nome not in nomes]
outra = [n for n in nomes if n.startswith("instancias/") and (sem_toml or n not in (f"instancias/{instancia}.toml", *da_venda))]
if faltam or outra:
    print(json.dumps({"faltam": faltam, "de_outra_instancia": outra}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)

aberto = 0
temporario = destino.with_suffix(".zip.parcial")
with zipfile.ZipFile(temporario, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for p in arquivos:
        info = zipfile.ZipInfo(p.relative_to(montagem).as_posix(), DATA_FIXA)
        info.external_attr = 0o644 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        dados = p.read_bytes()
        aberto += len(dados)
        z.writestr(info, dados)
os.replace(temporario, destino)
tamanho = destino.stat().st_size
resumo = {
    "zip": str(destino),
    "arquivos": len(arquivos),
    "mb_compactado": round(tamanho / 1024 / 1024, 2),
    "mb_descompactado": round(aberto / 1024 / 1024, 2),
    "dentro_do_limite": tamanho <= LIMITE_ZIP and aberto <= LIMITE_ABERTO,
    "handlers": (
        ["contato.lambdas.compras_banco.handler", "contato.lambdas.compras_migracao.handler"]
        if instancia == "compras"
        else ["contato.tela_do_piloto.handler", "contato.lambdas.redator.handler"] if instancia == "tela"
        else ["contato.entrega_do_edital_de_fora.handler"] if instancia == "edital"
        else ["contato.lambdas.banco.handler", "contato.lambdas.porta.handler"]
    ),
    "runtime": "python3.13",
    "arquitetura": "arm64",
}
print(json.dumps(resumo, ensure_ascii=False, indent=1))
sys.exit(0 if resumo["dentro_do_limite"] else 1)
PY
