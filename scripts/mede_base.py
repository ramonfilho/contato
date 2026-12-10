#!/usr/bin/env python3
"""Roda as duas medições só de leitura da base de contratos pela função do banco, fatia por fatia, e soma (10/12/2026).

Entrada: a medição (atraso ou orgaos) e o perfil da AWS. O que acontece: cada fatia é um pedido à função
contato-venda-banco (operações contratos.atraso_de_publicacao e orgaos_municipais.por_tipo, de contato/medicao.py), um
de cada vez. A fatia que passa do tempo é dividida em fatias menores e pedida de novo. Com --estado, as fatias prontas
ficam guardadas num arquivo, e rodar de novo continua de onde parou. Saída: um JSON com a soma, só com contagens, nomes
de órgão e datas. As duas operações só leem, e este programa não grava nada no banco.

Uso:
  python3 scripts/mede_base.py atraso --perfil agentes --estado /tmp/atraso.json
  python3 scripts/mede_base.py orgaos --perfil agentes --estado /tmp/orgaos.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from contato.medicao import resumir_atraso  # noqa: E402 - o pacote entra no caminho na linha de cima

FUNCAO = "contato-venda-banco"
PROFUNDIDADE_MAXIMA = 6
EXEMPLOS = 5
NOMES_SEM_TIPO = 20


def documentos_json(texto: str) -> list:
    """Os documentos JSON de um texto, na ordem: o aws lambda invoke escreve a resposta e o resumo na mesma saída."""
    leitor, achados, i = json.JSONDecoder(), [], 0
    while i < len(texto or ""):
        if texto[i] not in "{[":
            i += 1
            continue
        try:
            documento, fim = leitor.raw_decode(texto, i)
        except ValueError:
            i += 1
            continue
        achados.append(documento)
        i = fim
    return achados


def pede(perfil: str, regiao: str, pedido: dict) -> dict | None:
    """O resultado da operação, ou None quando a função falhou ou passou do tempo."""
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", regiao, "--function-name", FUNCAO,
                        "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "30",
                        "--payload", json.dumps(pedido), "/dev/stdout"], capture_output=True, text=True, check=False)
    resposta = next((d for d in documentos_json(r.stdout) if isinstance(d, dict) and "ok" in d), None)
    return resposta["resultado"] if resposta and resposta.get("ok") is True else None


def fatias_do_atraso() -> list[tuple]:
    """Tudo o que foi publicado antes de 2025 numa fatia, um mês por fatia até janeiro de 2027, e o resto."""
    cortes = [f"{ano}-{mes:02d}-01" for ano in (2025, 2026) for mes in range(1, 13)] + ["2027-01-01"]
    pontos = [None, *cortes, None]
    return list(zip(pontos, pontos[1:]))


def divide_o_atraso(de: str | None, ate: str | None) -> list[tuple]:
    if de is None and ate is None:
        return []
    if de is None:
        meio = (date.fromisoformat(ate) - timedelta(days=365)).isoformat()
    elif ate is None:
        meio = (date.fromisoformat(de) + timedelta(days=31)).isoformat()
    else:
        dias = (date.fromisoformat(ate) - date.fromisoformat(de)).days
        if dias < 2:
            return []
        meio = (date.fromisoformat(de) + timedelta(days=dias // 2)).isoformat()
    return [(de, meio), (meio, ate)]


def fatias_dos_orgaos() -> list[tuple]:
    """O CNPJ de 5 em 5 nos dois primeiros dígitos, com a primeira fatia sem começo e a última sem fim."""
    pontos = [None, *[f"{n:02d}" for n in range(5, 100, 5)], None]
    return list(zip(pontos, pontos[1:]))


def divide_os_orgaos(de: str | None, ate: str | None) -> list[tuple]:
    base = de or "00"
    de_cinco = len(base) == 2 and int(base) % 5 == 0 and (ate is None or (len(ate) == 2 and int(ate) - int(base) == 5))
    cortes = [f"{int(base) + i:02d}" for i in range(1, 5)] if de_cinco else [base + str(i) for i in range(1, 10)]
    pontos = [de, *cortes, ate]
    return list(zip(pontos, pontos[1:]))


def roda(medicao: str, perfil: str, regiao: str, estado: Path | None, orcamento_s: float) -> dict:
    op, campos, fatias, divide = {
        "atraso": ("contratos.atraso_de_publicacao", ("publicada_de", "publicada_ate"), fatias_do_atraso(), divide_o_atraso),
        "orgaos": ("orgaos_municipais.por_tipo", ("cnpj_de", "cnpj_ate"), fatias_dos_orgaos(), divide_os_orgaos),
    }[medicao]
    guardado = json.loads(estado.read_text(encoding="utf-8")) if estado and estado.exists() else {}
    prontas: dict = guardado.get("prontas", {})
    fila = [(fatia, 0) for fatia in fatias]
    falharam, comeco = [], time.monotonic()
    while fila:
        (de, ate), profundidade = fila.pop(0)
        chave = f"{de}|{ate}"
        if chave in prontas or chave in guardado.get("divididas", []):
            if chave in guardado.get("divididas", []):
                fila = [(parte, profundidade + 1) for parte in divide(de, ate)] + fila
            continue
        if time.monotonic() - comeco > orcamento_s:
            falharam.append({"fatia": chave, "motivo": "o tempo desta rodada acabou, rode de novo com o mesmo --estado"})
            continue
        pedido = {"op": op, **{campo: valor for campo, valor in zip(campos, (de, ate)) if valor is not None}}
        resultado = pede(perfil, regiao, pedido)
        if resultado is None:
            partes = divide(de, ate) if profundidade < PROFUNDIDADE_MAXIMA else []
            if partes:
                guardado.setdefault("divididas", []).append(chave)
                fila = [(parte, profundidade + 1) for parte in partes] + fila
            else:
                falharam.append({"fatia": chave, "motivo": "a função não respondeu e a fatia não divide mais"})
        else:
            prontas[chave] = resultado
        if estado:
            estado.write_text(json.dumps({"prontas": prontas, "divididas": guardado.get("divididas", [])}), encoding="utf-8")
    soma = soma_o_atraso(prontas) if medicao == "atraso" else soma_os_orgaos(prontas)
    return {"medicao": medicao, "fatias_lidas": len(prontas), "fatias_que_falharam": falharam, **soma}


def soma_o_atraso(prontas: dict) -> dict:
    histograma: dict[str, int] = {}
    sem_assinatura, sem_publicacao, exemplos = 0, 0, []
    for resultado in prontas.values():
        for dias, quantos in resultado["histograma"].items():
            histograma[dias] = histograma.get(dias, 0) + quantos
        sem_assinatura += resultado["sem_data_de_assinatura"]
        sem_publicacao = max(sem_publicacao, resultado["sem_data_de_publicacao_na_base_inteira"])
        exemplos += resultado["exemplos"]
    exemplos = sorted(exemplos, key=lambda exemplo: exemplo["sorteio"])[:EXEMPLOS]
    return {"contratos_lidos": sum(histograma.values()) + sem_assinatura, "sem_data_de_assinatura": sem_assinatura,
            "sem_data_de_publicacao": sem_publicacao, "resumo": resumir_atraso(histograma),
            "exemplos_de_atraso_grande": [{campo: valor for campo, valor in exemplo.items() if campo != "sorteio"}
                                          for exemplo in exemplos]}


def soma_os_orgaos(prontas: dict) -> dict:
    grupos: dict[tuple, dict] = {}
    sem_tipo: list[str] = []
    metodo = ""
    for resultado in prontas.values():
        metodo = resultado["metodo"]
        sem_tipo += resultado["nomes_sem_tipo"]
        for grupo in resultado["grupos"]:
            soma = grupos.setdefault((grupo["poder"] or "", grupo["tipo"], grupo["metodo"]), {
                "poder": grupo["poder"], "tipo": grupo["tipo"], "metodo": grupo["metodo"], "orgaos": 0,
                "orgaos_com_contrato": 0, "orgaos_com_contrato_marcado": 0, "contratos": 0, "publicacoes": 0,
                "contratos_marcados_por_produto": {}})
            for campo in ("orgaos", "orgaos_com_contrato", "orgaos_com_contrato_marcado", "contratos", "publicacoes"):
                soma[campo] += grupo[campo]
            for produto, quantos in grupo["contratos_marcados_por_produto"].items():
                por_produto = soma["contratos_marcados_por_produto"]
                por_produto[produto] = por_produto.get(produto, 0) + quantos
    por_tipo: dict[str, dict] = {}
    for grupo in grupos.values():
        linha = por_tipo.setdefault(grupo["tipo"], {"tipo": grupo["tipo"], "orgaos": 0, "orgaos_com_contrato": 0,
                                                    "orgaos_com_contrato_marcado": 0, "contratos": 0,
                                                    "contratos_marcados_por_produto": {}})
        for campo in ("orgaos", "orgaos_com_contrato", "orgaos_com_contrato_marcado", "contratos"):
            linha[campo] += grupo[campo]
        for produto, quantos in grupo["contratos_marcados_por_produto"].items():
            linha["contratos_marcados_por_produto"][produto] = linha["contratos_marcados_por_produto"].get(produto, 0) + quantos
    return {"metodo": metodo, "por_tipo": sorted(por_tipo.values(), key=lambda linha: -linha["orgaos"]),
            "grupos": [grupos[chave] for chave in sorted(grupos)], "nomes_sem_tipo": sem_tipo[:NOMES_SEM_TIPO]}


def main() -> int:
    leitor = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    leitor.add_argument("medicao", choices=("atraso", "orgaos"))
    leitor.add_argument("--perfil", required=True)
    leitor.add_argument("--regiao", default="us-east-1")
    leitor.add_argument("--estado", type=Path, default=None, help="arquivo que guarda as fatias prontas")
    leitor.add_argument("--orcamento-s", type=float, default=140.0, help="segundos desta rodada antes de parar")
    argumentos = leitor.parse_args()
    resultado = roda(argumentos.medicao, argumentos.perfil, argumentos.regiao, argumentos.estado, argumentos.orcamento_s)
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    return 1 if resultado["fatias_que_falharam"] else 0


if __name__ == "__main__":
    sys.exit(main())
