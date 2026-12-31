#!/usr/bin/env python3
"""Põe no banco do sistema de compras a lei do orçamento e o que as compras antigas dizem da entrega e da dotação.

Por que existe: até 31/12/2026 esta carga era chamada à mão depois de publicar, e ninguém a chamou. No ar, a página
Complete o pedido dizia "Não há compra antiga nem lei do orçamento para esta secretaria", e a dotação e o endereço da
entrega nunca eram sugeridos. O workflow .github/workflows/publica.yml chama este programa no fim de cada publicação, e
ele também roda à mão.

Entrada: o nome da função do banco do piloto (--funcao), quantas compras antigas cada chamada lê (--limite) e o teto de
chamadas (--chamadas).
O que acontece: cada chamada manda {"op": "complemento.preparar", "limite": N} e espera a resposta antes da seguinte. A
primeira grava a lei do ano (contato/dados/dotacoes_de_contagem.json), que só é gravada de novo quando muda. Todas leem
as compras antigas que ainda não foram lidas, ou que ganharam documento novo, até "faltam" dar zero. A chamada que cai é
repetida até 3 vezes seguidas. Rodar de novo não estraga nem repete nada.
Saída: 0 com a lei no banco, mesmo que ainda faltem compras antigas, porque a publicação seguinte continua dali. 1
quando nenhuma chamada respondeu, porque aí a lei pode não estar no banco, e a dotação fica sem sugestão.

Uso: python3 scripts/aws/carrega_o_orcamento.py --funcao carga-mapa-compras-banco
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PRONTO, FALHOU = 0, 1
TENTATIVAS = 3
PAUSA_S = 5                 # entre uma chamada que caiu e a seguinte
ESPERA_DA_RESPOSTA = "40"   # segundos. O limite da função é 30, e a espera maior evita a chamada repetida.


def invoca(funcao: str, limite: int, perfil: str = "") -> object:
    with tempfile.TemporaryDirectory() as pasta:
        resposta = Path(pasta) / "resposta.json"
        feito = subprocess.run(
            ["aws", "lambda", "invoke", "--function-name", funcao, "--region", "us-east-1", "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", ESPERA_DA_RESPOSTA,
             *(["--profile", perfil] if perfil else []), "--payload", json.dumps({"op": "complemento.preparar", "limite": limite}), str(resposta)],
            check=False, capture_output=True, text=True, env={**os.environ, "AWS_MAX_ATTEMPTS": "1"})
        if feito.returncode != 0:
            return {"ok": False, "erro": (feito.stderr or feito.stdout)[-300:]}
        try:
            return json.loads(resposta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ok": False, "erro": "a função não devolveu uma resposta em JSON"}


def roda(chama, chamadas: int, escreve=print, dorme=time.sleep) -> int:
    """`chama` faz uma chamada e volta a resposta da função. Uma por vez, até não faltar compra antiga ou o teto acabar."""
    gravadas = lidas = seguidas = 0
    faltam = None
    for numero in range(1, chamadas + 1):
        resposta = chama()
        r = resposta.get("resultado") if isinstance(resposta, dict) else None
        if not (isinstance(resposta, dict) and resposta.get("ok") is True and isinstance(r, dict) and {"gravadas", "lidas", "faltam"} <= set(r)):
            seguidas += 1
            escreve(f"a chamada {numero} caiu: {json.dumps(resposta, ensure_ascii=False)[:300]}")
            if seguidas == TENTATIVAS:
                break
            dorme(PAUSA_S)
            continue
        seguidas, gravadas, lidas, faltam = 0, gravadas + r["gravadas"], lidas + r["lidas"], r["faltam"]
        escreve(f"chamada {numero}: {r['gravadas']} dotações gravadas, {r['lidas']} compras antigas lidas, faltam {faltam}")
        if not faltam:
            escreve(f"pronto: {gravadas} dotações gravadas e {lidas} compras antigas lidas. Zero dotação gravada quer dizer que a lei já estava no banco.")
            return PRONTO
        if not r["lidas"]:
            break
    if faltam is None:
        escreve("::error::a lei do orçamento pode não estar no banco, e a dotação fica sem sugestão no Complete o pedido. Rode scripts/aws/carrega_o_orcamento.py outra vez")
        return FALHOU
    escreve(f"::warning::a lei do orçamento está no banco, e ainda faltam {faltam} compras antigas. A publicação seguinte continua dali, ou rode este programa outra vez")
    return PRONTO


def main(argumentos: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description="Carrega a lei do orçamento e as compras antigas no banco do sistema de compras, uma chamada por vez.")
    leitor.add_argument("--funcao", required=True)
    leitor.add_argument("--limite", type=int, default=50)
    leitor.add_argument("--chamadas", type=int, default=40)
    leitor.add_argument("--perfil", default="", help="o perfil da AWS, quando roda à mão")
    pedido = leitor.parse_args(argumentos)
    if pedido.chamadas < 1 or not 1 <= pedido.limite <= 100:
        leitor.error("--chamadas tem de ser 1 ou mais, e --limite vai de 1 a 100")
    return roda(lambda: invoca(pedido.funcao, pedido.limite, pedido.perfil), pedido.chamadas)


if __name__ == "__main__":
    sys.exit(main())
