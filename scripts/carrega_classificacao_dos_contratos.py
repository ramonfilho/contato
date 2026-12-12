"""Carrega no banco da nuvem a classificação dos contratos lida pelos agentes da assinatura (12/12/2026).

Entrada: a pasta das respostas da passada grande (respostas_agente_lote_*.jsonl, uma linha por produto, termo e
contrato, com o id produto|termo|chave_origem, a categoria, o motivo e a dúvida).
O que acontece: cada linha vira um item da operação classificacoes.gravar da função contato-venda-banco, com a
categoria traduzida pela régua da medição (analises/medicao_modelo_termos_2026-12-11/classifica.py, pelo_criterio):
licença, e curso no produto treino_ia, é produto_nosso, módulo é modulo, serviço feito por pessoas é
servico_de_pessoas, e o resto é fora. Os itens vão em pedaços de 200 por pedido, com o perfil agentes, e o primeiro
erro para a carga com o número do pedaço, para a próxima rodada continuar dali com --desde.
Com --so-contar nada é enviado.
Saída: os totais por classificação e o que a função gravou.
"""
from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PERFIL = "agentes"
FUNCAO = "contato-venda-banco"
PEDACO = 200
PRODUTO_QUE_E_CURSO = "treino_ia"


def classificacao(produto: str, categoria: str) -> str:
    if categoria == "licenca" or (categoria == "curso" and produto == PRODUTO_QUE_E_CURSO):
        return "produto_nosso"
    if categoria == "modulo":
        return "modulo"
    if categoria == "servico_pessoas":
        return "servico_de_pessoas"
    return "fora"


def itens(pasta: Path) -> list[dict]:
    saida = []
    for arquivo in sorted(pasta.glob("respostas_agente_lote_*.jsonl")):
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            if not linha.strip():
                continue
            resposta = json.loads(linha)
            produto, termo, chave = resposta["id"].split("|", 2)
            saida.append({"fonte": "pncp", "chave_origem": chave, "produto": produto, "termo": termo,
                          "classificacao": classificacao(produto, resposta["categoria"]),
                          "em_duvida": bool(resposta.get("duvida")),
                          "motivo": (resposta.get("motivo") or "")[:500] or None,
                          "classificada_por": resposta.get("modelo") or "agente-haiku"})
    return saida


def envia(pedaco: list[dict], destino: Path) -> dict:
    evento = json.dumps({"op": "classificacoes.gravar", "classificacoes": pedaco}, ensure_ascii=False)
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", "us-east-1", "--function-name",
                        FUNCAO, "--cli-binary-format", "raw-in-base64-out", "--payload", evento, str(destino)],
                       capture_output=True, text=True, timeout=90, check=False)
    if r.returncode != 0:
        return {"ok": False, "erro": (r.stderr or r.stdout)[:300]}
    return json.loads(destino.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    partes = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    partes.add_argument("pasta", type=Path)
    partes.add_argument("--so-contar", action="store_true")
    partes.add_argument("--desde", type=int, default=0, help="o número do pedaço em que a carga anterior parou")
    args = partes.parse_args(argv)
    todos = itens(args.pasta)
    contagem = collections.Counter(i["classificacao"] for i in todos)
    duvidas = sum(i["em_duvida"] for i in todos)
    contratos = len({i["chave_origem"] for i in todos})
    print(f"{len(todos)} linhas, {contratos} contratos, {duvidas} em dúvida, {dict(sorted(contagem.items()))}")
    if args.so_contar:
        return 0
    gravadas = sem_publicacao = 0
    with tempfile.TemporaryDirectory() as pasta_temporaria:
        destino = Path(pasta_temporaria) / "resposta.json"
        pedacos = [todos[i:i + PEDACO] for i in range(0, len(todos), PEDACO)]
        for numero in range(args.desde, len(pedacos)):
            resposta = envia(pedacos[numero], destino)
            if not resposta.get("ok"):
                print(f"o pedaço {numero} falhou, e a carga para aqui (continue com --desde {numero}): "
                      f"{resposta.get('erro') or resposta.get('mensagem') or resposta}")
                return 1
            gravadas += resposta["resultado"]["gravadas"]
            sem_publicacao += resposta["resultado"]["sem_publicacao"]
    print(f"gravadas {gravadas}, sem publicação {sem_publicacao}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
