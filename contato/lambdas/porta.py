"""A Lambda contato-venda-porta: a porta da nuvem até o modelo (tarefa 3, item 11 do plano de 06/11/2026).

Entrada: {"op": "provar"}, a única operação deste ponto, sem endereço público. As entradas do e-mail (SES) e do WhatsApp
(Function URL) chegam juntas no ponto da entrada e usam esta mesma porta.
O que acontece: a porta roda fora da VPC e não abre o banco. Ela lê a chave da Anthropic no parâmetro cifrado
/contato/<instancia>/anthropic, monta o registro pela Lambda banco (nome em CONTATO_FUNCAO_BANCO) e chama
modelo.relatorio_da_prova, que faz o ping, confere o teto e o portão (o interruptor portao_modelo, em
contato/limite.py), chama o Haiku uma vez sem nova tentativa e lê a linha de historico_de_execucao_dos_programas_com_custo_e_erro de volta pela Lambda banco.
Saída: {"ok": true, "op": "provar", "resultado": <o relatório da prova>}, ou {"ok": false, ...} com o tipo do erro
(LimiteBarrou quando o portão está fechado). A chave nunca entra na resposta nem no log.
"""
from __future__ import annotations

import os
import sys

from contato import config, modelo, nuvem
from contato import registro as registro_runs
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

OPERACOES = ("provar",)
VARIAVEL_FUNCAO_BANCO = "CONTATO_FUNCAO_BANCO"
PARAMETRO_CHAVE = "anthropic"


def ler_chave(instancia: str) -> str:
    """A chave da Anthropic do parâmetro cifrado. Lida a cada execução, para uma troca de chave valer na hora."""
    return nuvem.ler_parametro(nuvem.nome_parametro(instancia, PARAMETRO_CHAVE), decifrar=True)


def novo_registro(funcao_banco: str) -> registro_runs.Registro:
    return registro_runs.RegistroLambda(funcao_banco)


def provar(instancia: str, argumentos: dict) -> dict:
    if argumentos:
        raise EventoInvalido(f"provar nao recebe campos, e vieram {sorted(argumentos)}")
    funcao_banco = os.environ.get(VARIAVEL_FUNCAO_BANCO, "")
    if not funcao_banco:
        raise EventoInvalido(f"{VARIAVEL_FUNCAO_BANCO} ausente: a porta nao grava em historico_de_execucao_dos_programas_com_custo_e_erro sem a Lambda banco")
    cfg = config.carregar(instancia)
    cliente = modelo._cliente(cfg, chave=ler_chave(instancia), max_retries=0)
    return modelo.relatorio_da_prova(cfg, novo_registro(funcao_banco), cliente)


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        op, argumentos = operacao(evento, OPERACOES)
        return ok(op, provar(instancia, argumentos))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem a chave
        resposta = falha(op, erro)
        print(f"[contato-porta] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
