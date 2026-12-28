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
Com --grava (a prova da gravação, 23/12/2026) cada decisão pedida vira uma decisão de teste, com o mesmo texto e a chave com TESTE- na
frente, e passa pelo caminho inteiro da decisão nova: a regra escrita, o par quando a regra não rotula, e a gravação
(contato.atualizacao_da_noite.classifica_e_grava, o código da noite). O programa lê de volta o que ficou no banco e apaga as de teste no fim,
também quando algo falha no meio ou a tarefa recebe ordem de parar. Se a tarefa for morta sem aviso, a prova seguinte apaga a sobra antes de
começar. Nenhuma outra leitura das decisões devolve as de teste, e a função que apaga (migração 0047) só alcança a chave TESTE-.
Com --simula-recusa (a prova do alarme) nenhuma chave é pedida: o leitor do diário do TCE-MG roda duas vezes pelo caminho de São Paulo, dentro
deste contêiner, com um diário de mentira que primeiro recusa com HTTP 403 e depois não responde. Nada vai ao site, ao estado no S3 nem ao
banco. O código de saída é o da noite: 3 quando saiu aviso, e é essa parada que manda o e-mail do alarme.
Saída: linhas "PROVA_DO_PAR {json}" no registro: a abertura, uma por decisão (a resposta de cada modelo, se concordaram, o rótulo que
sairia, o rótulo guardado, o custo e o tempo) e o fecho com as somas. Nada é gravado. O código é 0 quando os dois modelos responderam em
todas as decisões pedidas, 1 quando alguma ficou sem as duas respostas, e 2 quando a lista veio fora do formato. Com --grava, o 0 pede que
cada decisão tenha sido gravada, lida igual e apagada, com as de verdade iguais antes e depois.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from contato import atualizacao_da_noite as noite
from carga_mapa import rodada
from contato import classificador_das_decisoes as classificador
from contato import decisoes_doc_tce_mg as doc
from contato import decisoes_tribunais as dtr
from contato import leitor_da_noite
from contato import regra_no_texto_completado as completado
from contato import repasse_do_diario as repasse
from contato.decisoes_no_banco import CAMPOS_DO_ARQUIVO, PREFIXO_DE_TESTE

MAXIMO = 10
MARCA = "PROVA_DO_PAR"
CAMPOS_DO_ROTULO = ("grupo", "resultado", "decisao", "causa_id", "causa", "documento", "artigo", "trecho", "como_causa")
_SEM_CAUSA: dict[str, Any] = {"causa": "", "causa_id": "", "causas": [], "documento": "", "artigo": "", "trecho": "", "como_causa": ""}


def _escreve(dado: Mapping[str, Any]) -> None:
    print(MARCA, json.dumps(dado, ensure_ascii=False), flush=True)


def linha_da_noite(chave: str, guardadas: Sequence[Mapping[str, Any]], com_ementa: Sequence[dict[str, Any]],
                  forca_o_par: bool = True) -> tuple[dict, str, dict]:
    """A linha que a noite daria ao par, o grupo que a regra deu e a linha guardada. Sem forca_o_par, a que a regra rotula fica com o
    rótulo dela, como na noite. Sem decisão ou sem texto, LookupError com o motivo."""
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
                if forca_o_par and da_regra != "a_ler":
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


# ---------------------------------------------------------------------------------------------------------------------------------
# A prova com gravação
# ---------------------------------------------------------------------------------------------------------------------------------
def linha_de_teste(chave: str, guardadas: Sequence[Mapping[str, Any]], com_ementa: Sequence[dict[str, Any]]) -> tuple[dict, str]:
    """A decisão nova de teste: o texto da de verdade, com a chave e o número marcados. Devolve também o grupo que a regra deu."""
    linha, da_regra, guardada = linha_da_noite(chave, guardadas, com_ementa, forca_o_par=False)
    return {"orgao": "", "municipio": "", "de_contagem": False, **linha, "data": guardada["data"], "link": "https://portal.invalid/teste",
            "numero": f"TESTE {linha['numero']}", "chave": PREFIXO_DE_TESTE + chave}, da_regra


def _apaga_as_de_teste(pedir: Callable[[str, dict], Any], dorme: Callable) -> tuple[list[str], int | None, str]:
    """Apaga e confere que nada sobrou, com até 3 tentativas. Devolve (chaves apagadas, quantas sobraram ou None, erro)."""
    apagadas: list[str] = []
    erro = ""
    for tentativa in range(3):
        try:
            apagadas += pedir("decisoes_de_teste.apagar", {})["apagadas"]
            return apagadas, len(pedir("decisoes_de_teste.ler", {})["decisoes"]), ""
        except Exception as e:  # noqa: BLE001 - o banco falhou: tenta de novo, porque a sobra é o que esta função existe para evitar
            erro = f"{type(e).__name__}: {str(e)[:200]}"
            dorme(2 * (tentativa + 1))
    return apagadas, None, erro


def _grava_uma(chave: str, guardadas: Sequence[Mapping[str, Any]], com_ementa: Sequence[dict[str, Any]], pedir: Callable[[str, dict], Any],
               segredo: str, abre: Callable, dorme: Callable) -> dict[str, Any]:
    try:
        linha, da_regra = linha_de_teste(chave, guardadas, com_ementa)
    except LookupError as erro:
        return {"chave": chave, "provada": False, "motivo": str(erro)}
    respostas: list[dict[str, Any]] = []
    classificacao, gravacao, foram = noite.classifica_e_grava(
        pedir, [linha], segredo, "regra_e_par", abre=abre, dorme=dorme,
        ao_responder=lambda modelo, r: respostas.append({"modelo": modelo, "grupo": r.grupo, "causa_id": r.causa_id}))
    no_banco = [x for x in pedir("decisoes_de_teste.ler", {})["decisoes"] if x["chave"] == linha["chave"]]
    igual = len(no_banco) == 1 and {c: no_banco[0][c] for c in CAMPOS_DO_ARQUIVO} == foram[0]
    return {"chave": chave, "chave_de_teste": linha["chave"], "regra": da_regra, "respostas": respostas,
            "gravado": {k: no_banco[0][k] for k in ("numero", *CAMPOS_DO_ROTULO)} if no_banco else None, "lido_igual_ao_enviado": igual,
            "provada": igual and gravacao is not None and gravacao["novas"] == 1 and classificacao["aguardando"] == 0,
            "motivo": "; ".join(classificacao["motivos"]), "custo_usd": classificacao["custo_usd"]}


def rodar_com_gravacao(chaves: Sequence[str], pedir: Callable[[str, dict], Any], chave_do_modelo: Callable[[], str], *, modo_da_noite: str = "",
                       abre: Callable = urllib.request.urlopen, dorme: Callable = time.sleep) -> int:
    if not 1 <= len(chaves) <= MAXIMO or len(set(chaves)) != len(chaves):
        _escreve({"etapa": "recusa", "motivo": f"a prova recebe de 1 a {MAXIMO} chaves de decisão, sem repetir, e vieram {len(chaves)}"})
        return 2
    verdadeiras = pedir("decisoes.chaves", {})["decisoes"]
    exigencias = pedir("exigencias.contar", {})
    sobra_antiga = pedir("decisoes_de_teste.apagar", {})["apagadas"]
    segredo = chave_do_modelo()
    _escreve({"etapa": "abertura", "decisoes": list(chaves), "guardadas_no_banco": len(verdadeiras), "modo_da_noite": modo_da_noite,
              "chave_do_modelo_lida": bool(segredo), "grava": True, "sobra_de_prova_anterior_apagada": sobra_antiga})
    com_ementa = completado.carregar()
    feitas: list[dict[str, Any]] = []
    escondidas = False
    apagadas: list[str] = []
    sobraram: int | None = None
    try:
        for chave in chaves:
            feitas.append(_grava_uma(chave, verdadeiras, com_ementa, pedir, segredo, abre, dorme))
            _escreve({"etapa": "gravada", **feitas[-1]})
        durante = pedir("decisoes.chaves", {})["decisoes"]
        escondidas = not any(x["chave"].startswith(PREFIXO_DE_TESTE) for x in durante) and pedir("exigencias.contar", {}) == exigencias
        _escreve({"etapa": "enquanto_existem", "as_outras_leituras_nao_veem_as_de_teste": escondidas})
    except Exception as erro:  # noqa: BLE001 - a prova falhou no meio: o registro diz onde, e a limpeza abaixo roda do mesmo jeito
        _escreve({"etapa": "falha", "erro": f"{type(erro).__name__}: {str(erro)[:300]}"})
    finally:
        apagadas, sobraram, erro_da_limpeza = _apaga_as_de_teste(pedir, dorme)
        _escreve({"etapa": "limpeza", "apagadas": apagadas, "sobraram": sobraram, "erro": erro_da_limpeza})
    depois = {(x["tribunal"], x["numero"], x["chave"]): x for x in pedir("decisoes.chaves", {})["decisoes"]}
    iguais = all(depois.get((x["tribunal"], x["numero"], x["chave"])) == x for x in verdadeiras)
    provadas = [x for x in feitas if x["provada"]]
    certo = len(provadas) == len(chaves) and escondidas and sobraram == 0 and iguais and set(apagadas) == {x["chave_de_teste"] for x in provadas}
    _escreve({"etapa": "fecho", "pedidas": len(chaves), "gravadas_e_lidas": len(provadas),
              "sem_classe": sum(1 for x in provadas if x["gravado"]["grupo"] == "a_ler"), "apagadas": len(apagadas), "sobraram": sobraram,
              "decisoes_de_verdade_iguais": iguais, "passou": certo})
    return 0 if certo else 1


# ---------------------------------------------------------------------------------------------------------------------------------
# A recusa simulada
# ---------------------------------------------------------------------------------------------------------------------------------
class _DiarioDeMentira:
    """O lugar da conexão HTTPS que a função de São Paulo abre com o diário. Nenhum pedido sai do contêiner."""

    def __init__(self, responde: bool):
        self.responde, self.status = responde, 403

    def __call__(self, host: str, timeout: float) -> _DiarioDeMentira:
        return self

    def request(self, metodo: str, caminho: str, body: bytes | None = None, headers: Mapping[str, str] | None = None) -> None:
        if not self.responde:
            raise TimeoutError("timed out (simulado)")

    def getresponse(self) -> _DiarioDeMentira:
        return self

    def read(self, tamanho: int) -> bytes:
        return b"recusa simulada"

    def getheader(self, nome: str) -> str | None:
        return None

    def getheaders(self) -> list[tuple[str, str]]:
        return []

    def close(self) -> None:
        pass


def _csv_sem_mudanca(req: urllib.request.Request, timeout: float = 0) -> None:
    raise urllib.error.HTTPError(req.full_url, 304, "sem mudança (simulado)", {}, io.BytesIO(b""))  # type: ignore[arg-type]


def simula_recusa(pedir: Callable[[str, dict], Any], ambiente: Mapping[str, str]) -> int:
    """Roda a parte das decisões da noite com o diário recusando e com ele mudo, e sai com o código que a noite sairia."""
    def so_le(op: str, argumentos: dict) -> Any:
        if op.startswith("recusas_do_portal."):
            return {}      # a recusa de mentira não lê nem deixa marca em edição nenhuma
        if op != "decisoes.chaves":
            raise RuntimeError(f"a simulação não chama {op}")
        return pedir(op, argumentos)

    avisaram = []
    for caso, responde in (("o diário recusa com HTTP 403", True), ("o diário não responde", False)):
        conexao = _DiarioDeMentira(responde)
        cliente = doc.Cliente(pausa=0, abre=repasse.abre_por_sao_paulo(lambda evento, c=conexao: repasse.handler(evento, conecta=c)))
        with tempfile.TemporaryDirectory(prefix="recusa_simulada_") as pasta:
            r = noite.atualiza_decisoes(so_le, Path(pasta), dt.date.today(), cliente=cliente, abre_csv=_csv_sem_mudanca, modo="regra",
                                        chave_do_modelo=lambda: "", recusa_do_diario_sem_alarme=ambiente.get(noite.CHAVE_DIARIO_SEM_ALARME) == "1")
        avisaram.append(bool(r["aviso"]))
        _escreve({"etapa": "recusa_simulada", "caso": caso, "aviso": r["aviso"], "nota": r["nota"]})
    codigo = leitor_da_noite.SAIDA_COM_AVISO if any(avisaram) else 0
    _escreve({"etapa": "fecho", "os_dois_casos_avisaram": all(avisaram), "codigo_de_saida": codigo, "o_alarme_deve_tocar": codigo != 0})
    return codigo


def _ordem_de_parar(sinal: int, quadro: object) -> None:
    raise SystemExit(143)     # a AWS manda parar e espera 30 s: a exceção faz a limpeza da prova com gravação rodar


def main(argv: list[str] | None = None) -> int:
    argumentos = list(sys.argv[1:] if argv is None else argv)
    grava, simula = "--grava" in argumentos, "--simula-recusa" in argumentos
    chaves = [a for a in argumentos if a not in ("--grava", "--simula-recusa")]
    if (simula and (grava or chaves)) or any(c.startswith("-") for c in chaves):
        _escreve({"etapa": "recusa", "motivo": "--simula-recusa roda sozinha, e as opções são só --grava e --simula-recusa"})
        return 2
    signal.signal(signal.SIGTERM, _ordem_de_parar)
    import boto3  # só na nuvem: os testes chamam rodar com objetos de mentira

    from contato import compras_leitor, config
    cliente = compras_leitor.cliente_da_config(config.carregar("compras"))
    ssm = boto3.client("ssm", region_name=os.environ.get("AWS_REGION"))
    pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
    try:
        if simula:
            return simula_recusa(pedir, os.environ)
        prova = rodar_com_gravacao if grava else rodar
        try:
            return prova(chaves, pedir, lambda: classificador.chave_do_parametro(ssm),
                         modo_da_noite=os.environ.get("CLASSIFICACAO_DAS_DECISOES", ""))
        finally:       # a prova também paga na chave
            rodada.gravar_chamadas(lambda evento: pedir(evento["op"], {"linhas": evento["linhas"]}), "leitura_da_noite")
    except Exception as erro:  # noqa: BLE001 - o banco ou a chave não respondeu: o registro diz qual, sem o rastro inteiro
        _escreve({"etapa": "falha", "erro": f"{type(erro).__name__}: {str(erro)[:300]}"})
        return 1


if __name__ == "__main__":
    sys.exit(main())
