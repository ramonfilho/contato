"""A prova do par de modelos que classifica a decisão nova de tribunal, sem esperar uma decisão nova (item 0.1.11, Decisão 211, 23/12/2026).

Por que existe: o par (contato/classificador_das_decisoes.py, Decisão 120) só roda dentro do leitor da noite, e só quando sai uma decisão
que a regra escrita não rotula. Esta prova roda só o par, no mesmo contêiner, com a mesma chave, o mesmo papel e a mesma rede.
Quem usa: o disparo à mão do GitHub (.github/workflows/leitor-da-noite-manual.yml, campo prova_do_par), que troca o comando do contêiner
por `python -m contato.prova_do_par CHAVE [CHAVE ...]`.

Entrada: de 1 a 10 chaves de decisões já guardadas (a coluna chave de decisao_do_tribunal). O texto de cada uma vem de dois lugares:
- TCU: o enunciado, que o banco guarda na coluna decisao. A tese nova do TCU não tem regra e vai sempre ao par.
- TCE-MG: a ementa das 18 decisões de contato/dados/decisoes_com_texto_completado.jsonl, porque o banco não guarda ementa. Outra decisão
  do TCE-MG sai como "sem texto", sem chamar modelo nenhum.
O que acontece:
1- pede ao banco as chaves guardadas (decisoes.chaves, só leitura). É a única operação do banco que este programa chama, e ele não fala
   com o Portal nem com o site de tribunal nenhum.
2- monta a linha como a noite monta: a regra lê a ementa do TCE-MG. A decisão que a regra já rotula vai ao par mesmo assim, e a saída diz
   o grupo que a regra deu (na noite, ela ficaria com esse rótulo).
3- passa cada linha por classificador.classifica, a função da noite, uma decisão por vez.
Saída: linhas "PROVA_DO_PAR {json}" no registro: a abertura, uma por decisão (a resposta de cada modelo, se concordaram, o rótulo que
sairia, o rótulo guardado, o custo e o tempo) e o fecho com as somas. Nada é gravado. O código é 0 quando os dois modelos responderam em
todas as decisões pedidas, 1 quando alguma ficou sem as duas respostas, e 2 quando a lista veio fora do formato.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import classificador_das_decisoes as classificador
from contato import decisoes_tribunais as dtr
from contato import regra_no_texto_completado as completado

MAXIMO = 10
MARCA = "PROVA_DO_PAR"
CAMPOS_DO_ROTULO = ("grupo", "resultado", "decisao", "causa_id", "causa", "documento", "artigo", "trecho", "como_causa")
_SEM_CAUSA: dict[str, Any] = {"causa": "", "causa_id": "", "causas": [], "documento": "", "artigo": "", "trecho": "", "como_causa": ""}


def _escreve(dado: Mapping[str, Any]) -> None:
    print(MARCA, json.dumps(dado, ensure_ascii=False), flush=True)


def linha_da_noite(chave: str, guardadas: Sequence[Mapping[str, Any]], com_ementa: Sequence[dict[str, Any]]) -> tuple[dict, str, dict]:
    """A linha que a noite daria ao par, o grupo que a regra deu e a linha guardada. Sem decisão ou sem texto, LookupError com o motivo."""
    no_banco = [g for g in guardadas if g["chave"] == chave]
    if not no_banco:
        raise LookupError("a decisão não está guardada no banco")
    tcu = [g for g in no_banco if g["tribunal"] == "TCU"]
    if tcu:
        g = dict(tcu[0])
        return {**_SEM_CAUSA, **g, "natureza": "", "grupo": "a_ler"}, "sem regra para o TCU", g
    for x in com_ementa:
        for g in no_banco:
            if (x["chave"], x["numero"]) == (chave, g["numero"]):
                linha = {**dtr.linha_da_decisao(completado.decisao_pela_regra(x)), "numero": x["numero"], "chave": chave}
                da_regra = linha["grupo"]
                if da_regra != "a_ler":
                    linha = {**linha, **_SEM_CAUSA, "grupo": "a_ler"}
                return linha, da_regra, dict(g)
    raise LookupError("sem texto: o banco não guarda a ementa do TCE-MG, e ela não está entre as 18 do repositório")


def prova_uma(chave_da_decisao: str, guardadas: Sequence[Mapping[str, Any]], com_ementa: Sequence[dict[str, Any]], chave_do_modelo: str,
              abre: Callable, dorme: Callable, relogio: Callable[[], float]) -> dict[str, Any]:
    try:
        linha, da_regra, guardada = linha_da_noite(chave_da_decisao, guardadas, com_ementa)
    except LookupError as erro:
        return {"chave": chave_da_decisao, "completa": False, "motivo": str(erro), "custo_usd": 0.0}
    respostas: list[dict[str, Any]] = []
    rotulos: list[tuple[str, str]] = []
    inicio = ultimo = relogio()

    def anota(modelo: str, r: classificador.Resposta) -> None:
        nonlocal ultimo
        agora = relogio()
        respostas.append({"modelo": modelo, "grupo": r.grupo, "causa_id": r.causa_id, "trecho": r.trecho, "tokens_de_entrada": r.tokens_de_entrada,
                          "tokens_de_saida": r.tokens_de_saida, "custo_usd": round(r.custo_usd, 6), "segundos": round(agora - ultimo, 2)})
        rotulos.append(classificador.rotulo(r))
        ultimo = agora

    c = classificador.classifica([linha], chave_do_modelo, 1, abre=abre, dorme=dorme, modo="regra_e_par", ao_responder=anota)
    completa = len(rotulos) == len(classificador.PAR)
    return {"tribunal": linha["tribunal"], "numero": linha["numero"], "chave": chave_da_decisao, "completa": completa, "regra": da_regra,
            "respostas": respostas, "concordaram": rotulos[0] == rotulos[1] if completa else None,
            "rotulo_que_sairia": {k: c["linhas"][0][k] for k in CAMPOS_DO_ROTULO}, "resultado_guardado": guardada["resultado"],
            "motivo": "; ".join(c["motivos"]), "custo_usd": round(sum(r["custo_usd"] for r in respostas), 6),
            "segundos": round(relogio() - inicio, 2)}


def rodar(chaves: Sequence[str], pedir: Callable[[str, dict], Any], chave_do_modelo: Callable[[], str], *, modo_da_noite: str = "",
          abre: Callable = urllib.request.urlopen, dorme: Callable = time.sleep, relogio: Callable[[], float] = time.monotonic) -> int:
    if not 1 <= len(chaves) <= MAXIMO or len(set(chaves)) != len(chaves):
        _escreve({"etapa": "recusa", "motivo": f"a prova recebe de 1 a {MAXIMO} chaves de decisão, sem repetir, e vieram {len(chaves)}"})
        return 2
    inicio = relogio()
    guardadas = pedir("decisoes.chaves", {})["decisoes"]
    segredo = chave_do_modelo()
    _escreve({"etapa": "abertura", "decisoes": list(chaves), "guardadas_no_banco": len(guardadas), "modo_da_noite": modo_da_noite,
              "chave_do_modelo_lida": bool(segredo), "grava": False})
    com_ementa = completado.carregar()
    feitas = []
    for chave in chaves:
        feitas.append(prova_uma(chave, guardadas, com_ementa, segredo, abre, dorme, relogio))
        _escreve({"etapa": "decisao", **feitas[-1]})
    completas = [x for x in feitas if x["completa"]]
    _escreve({"etapa": "fecho", "pedidas": len(chaves), "com_as_duas_respostas": len(completas),
              "concordaram": sum(1 for x in completas if x["concordaram"]), "discordaram": sum(1 for x in completas if not x["concordaram"]),
              "custo_usd": round(sum(x["custo_usd"] for x in feitas), 6), "segundos": round(relogio() - inicio, 2), "gravadas": 0})
    return 0 if len(completas) == len(chaves) else 1


def main(argv: list[str] | None = None) -> int:
    import boto3  # só na nuvem: os testes chamam rodar com objetos de mentira

    from contato import compras_leitor, config
    chaves = list(sys.argv[1:] if argv is None else argv)
    cliente = compras_leitor.cliente_da_config(config.carregar("compras"))
    ssm = boto3.client("ssm", region_name=os.environ.get("AWS_REGION"))
    try:
        return rodar(chaves, compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"]), lambda: classificador.chave_do_parametro(ssm),
                     modo_da_noite=os.environ.get("CLASSIFICACAO_DAS_DECISOES", ""))
    except Exception as erro:  # noqa: BLE001 - o banco ou a chave não respondeu: o registro diz qual, sem o rastro inteiro
        _escreve({"etapa": "falha", "erro": f"{type(erro).__name__}: {str(erro)[:300]}"})
        return 1


if __name__ == "__main__":
    sys.exit(main())
