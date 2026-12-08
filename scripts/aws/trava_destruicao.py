#!/usr/bin/env python3
"""Trava da publicação: reprova o plano do Terraform que destrói recurso.

O workflow .github/workflows/publica.yml chama este programa entre o `terraform plan` e o `terraform apply`. Com a
saída diferente de 0 o passo falha, e o apply não roda.

Entrada: o plano em JSON, feito por `terraform show -json plano.tfplan`.
O que acontece: o programa lê as ações de cada recurso do plano. Toda ação com "delete" conta como destruição: o
recurso apagado de vez e o recurso substituído, que é apagado e criado de novo e perde o que tinha dentro.
Saída: 0 quando o plano não destrói nada, 1 quando destrói (uma linha por recurso) e 2 quando o arquivo não é um plano.

A única substituição que passa é a da definição de tarefa do ECS. Ela é imutável na AWS: toda mudança registra uma
revisão nova e aposenta a anterior, e o Terraform mostra isso como substituição. Apagar a definição de tarefa sem
criar outra continua reprovado.

Uso: python3 scripts/aws/trava_destruicao.py carga_mapa/terraform/plano.json
"""
import json
import sys

PASSA, DESTROI, NAO_E_PLANO = 0, 1, 2

# Tipos de recurso em que substituir é o jeito normal de mudar, sem perda de dado.
SUBSTITUICAO_LIBERADA = frozenset({"aws_ecs_task_definition"})


def _acoes(mudanca: dict) -> list:
    return list((mudanca.get("change") or {}).get("actions") or [])


def destruicoes(plano: dict) -> list[dict]:
    """Os recursos que o plano apaga ou substitui, fora a substituição liberada."""
    achadas = []
    for mudanca in plano.get("resource_changes") or []:
        acoes = _acoes(mudanca)
        if "delete" not in acoes:
            continue
        substitui = "create" in acoes
        if substitui and mudanca.get("type") in SUBSTITUICAO_LIBERADA:
            continue
        achadas.append({
            "endereco": mudanca.get("address", "?"),
            "tipo": mudanca.get("type", "?"),
            "acao": "substitui" if substitui else "apaga",
        })
    return achadas


def resumo(plano: dict) -> dict:
    """Quantos recursos o plano cria, muda, substitui e apaga, para a linha do log."""
    conta = {"cria": 0, "muda": 0, "substitui": 0, "apaga": 0}
    for mudanca in plano.get("resource_changes") or []:
        acoes = _acoes(mudanca)
        if "delete" in acoes and "create" in acoes:
            conta["substitui"] += 1
        elif "delete" in acoes:
            conta["apaga"] += 1
        elif "create" in acoes:
            conta["cria"] += 1
        elif "update" in acoes:
            conta["muda"] += 1
    return conta


def le_plano(caminho: str) -> dict:
    """O plano em JSON. Levanta ValueError quando o arquivo não é um plano do Terraform."""
    try:
        with open(caminho, encoding="utf-8") as f:
            plano = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"não consegui ler {caminho}: {e}") from e
    if not isinstance(plano, dict) or "format_version" not in plano:
        raise ValueError(f"{caminho} não é a saída de terraform show -json de um plano")
    if not isinstance(plano.get("resource_changes") or [], list):
        raise ValueError(f"{caminho} tem resource_changes fora do formato de lista")
    return plano


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("uso: python3 scripts/aws/trava_destruicao.py <plano.json>", file=sys.stderr)
        return NAO_E_PLANO
    try:
        plano = le_plano(argv[0])
    except ValueError as e:
        print(f"trava: {e}", file=sys.stderr)
        return NAO_E_PLANO

    conta = resumo(plano)
    print(f"trava: o plano cria {conta['cria']}, muda {conta['muda']}, substitui {conta['substitui']} "
          f"e apaga {conta['apaga']}.")
    achadas = destruicoes(plano)
    if not achadas:
        print("trava: nenhum recurso destruído, o apply pode rodar.")
        return PASSA
    print(f"trava: o plano destrói {len(achadas)} recurso(s), e o apply não roda.", file=sys.stderr)
    for d in achadas:
        print(f"trava: {d['acao']} {d['endereco']} ({d['tipo']})", file=sys.stderr)
    print("trava: se a destruição é mesmo o que se quer, ela sai do Mac, com login de administrador, e nunca por "
          "este workflow.", file=sys.stderr)
    return DESTROI


if __name__ == "__main__":
    sys.exit(main())
