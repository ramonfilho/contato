"""Escreve o estudo técnico e o termo de referência com a versão que a chave CONTATO_ESCRITA_DA_COMPRA escolheu: só com código, ou com o agente redator (01/01/2027).

Para que serve: o programa de cada versão foi medido no Mac, numa pasta. Aqui ele recebe a compra do sistema, no mesmo molde, e o texto dele entra no documento.
Entrada: o pacote de contato/entrada_da_escrita.py, a ficha da compra e, no termo, o estudo como ele está agora. Quem chama é contato/lambdas/redator.py, que já tem a vez de escrever o documento.
O que acontece:
1- a versão roda num processo só dela (contato/escrita_versoes/roda.py). A pergunta à IA volta para cá, e quem a faz é quem a função já tem: a mesma chave, o mesmo registro de custo;
2- o serviço da IA caiu ou demorou: espera e pergunta de novo sozinho, enquanto houver tempo. Acabou o tempo, a função chama a etapa seguinte. A pessoa não recebe nenhum aviso de tentar de novo;
3- a resposta que não fecha um documento é descartada e conta no teto do dia (documentos_do_processo.TETO_DE_FALHAS). O sistema pergunta outra vez, até VOLTAS por rodada;
4- o texto pronto vai para a ficha antes de as partes irem para o banco. A rodada que morre no meio continua dele, sem pagar de novo;
5- cada parte é gravada na ordem de contato/escrita_da_compra.py, QUEM GRAVA.
O QUE A VERSÃO LÊ, E DE ONDE VEM: o pedido, a forma, o plano e a verba, das tabelas da compra. Os preços, da pesquisa de preços. A compra modelo, do termo publicado que o banco guarda, ou da função que
  lê o portal quando ela é de outro órgão. A lei, de contato/dados/base_dos_decretos e da lista que veio com a versão. O horário e o endereço da última compra, de contato/tabelas_da_escrita.py.
  O arquivo anexado ainda não vem: o sistema não recebe anexo no pedido.
Saída: as partes no banco, e na ficha, em ficha["escrita"][tipo], `feito` com {documento_id, versao, arquivos} e `medida` com a versão, o tempo, os tokens e o custo daquela escrita.
Como se prova: tests/test_escrita_das_versoes.py.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from contato import db, escrita_da_compra, modelo, redator
from contato.escrita_da_compra import ESTUDO, TERMO, EscritaInvalida
from contato.redator_palavras import FALTA

PASTA = Path(__file__).with_name("escrita_versoes")
TAREFA, AUMENTO_DO_PAIS = redator.DA_ESCRITA, 1.1          # a resposta sai dos Estados Unidos, e custa 10% a mais (contato/lambdas/redator.py)
VOLTAS = 2                          # quantas vezes, na mesma rodada, se pergunta de novo porque o texto não fechou um documento
PROGRAMA_S = 120                    # quanto a versão pode pensar sem responder. No Mac ela leva menos de 1 segundo
TAMANHO_DA_FICHA = 180_000          # o banco aceita 200.000 letras (migração 0059)
NOME = {ESTUDO: "estudo", TERMO: "termo"}
_APROVADA = re.compile(r"autoridade aprovou a justificativa em (\d{2}/\d{2}/\d{4})")
_PEDE_A_APROVACAO = re.compile(r"(Aprovação: )\[PREENCHER(?:, pergunta (\d+))?: cargo e data\]")


class NaoServiu(Exception):
    """O texto não fecha um documento, mesmo depois de perguntar de novo. A etapa seguinte tenta outra vez."""


class ProgramaParou(RuntimeError):
    """O programa da versão caiu ou não respondeu. A mensagem diz o tipo do erro, e nunca o texto da compra."""


def versoes() -> dict[str, Any]:
    return json.loads((PASTA / "versoes.json").read_text(encoding="utf-8"))


def _ambiente() -> dict[str, str]:
    """Só o que o Python precisa para abrir. Nenhuma chave do sistema chega ao programa da versão."""
    do_yaml = importlib.util.find_spec("yaml")
    return {**{k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH", "TMPDIR") if k in os.environ}, "LANG": "C.UTF-8", "PYTHONUTF8": "1", "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1",
            **({"PYTHONPATH": str(Path(do_yaml.origin).parents[1])} if do_yaml and do_yaml.origin else {})}


def rodar(pedido: Mapping[str, Any], pergunta: Callable[[str, str], tuple[str, dict[str, Any]]], limite_s: float = PROGRAMA_S) -> dict[str, Any]:
    """O que a versão escreveu: {arquivos, avisos}. `pergunta` recebe (sistema, mensagem) e devolve (a resposta, a medida dela). O erro dela encerra o programa e sobe como está."""
    with tempfile.TemporaryFile() as erros, subprocess.Popen([sys.executable, str(PASTA / "roda.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=erros, text=True, encoding="utf-8",
                                                             env=_ambiente(), cwd=tempfile.gettempdir()) as programa:
        assert programa.stdin and programa.stdout

        def manda(x: Mapping[str, Any]) -> dict[str, Any]:
            relogio = threading.Timer(limite_s, programa.kill)
            relogio.start()
            try:
                programa.stdin.write(json.dumps(x, ensure_ascii=False) + "\n")          # type: ignore[union-attr]
                programa.stdin.flush()          # type: ignore[union-attr]
                linha = programa.stdout.readline()          # type: ignore[union-attr]
            except BrokenPipeError:
                linha = ""
            finally:
                relogio.cancel()
            if not linha:
                programa.wait()
                erros.seek(0)
                tipo = re.findall(r"(?m)^([A-Za-z_.]+(?:Error|Exception|Interrupt|Exit))\b", erros.read().decode(errors="replace"))
                raise ProgramaParou(f"o programa da versao {pedido['nome']} parou: {tipo[-1] if tipo else 'sem resposta'}")
            return json.loads(linha)
        try:
            lido = manda(pedido)
            while "pergunta" in lido:
                texto, medida = pergunta(lido["pergunta"]["sistema"], lido["pergunta"]["mensagem"])
                lido = manda({"texto": texto, "medida": medida})
        except BaseException:
            programa.kill()
            raise
    if "falhou" in lido:
        raise EscritaInvalida("a resposta veio sem o documento ou sem a lista")
    return lido


# --- o estudo que o termo lê ----------------------------------------------------------------------------------------------------------------------------

def _aberto(texto: str) -> str:
    return FALTA.sub(lambda m: f"[ABERTO: {m[0][7:-1].strip()}]", texto)


def _sugestao_mudada(pedaco: str, s: Mapping[str, Any], agora: str) -> str:
    """O pedaço do texto da versão com o valor que a pessoa pôs no lugar da sugestão. A origem sai, porque o valor já não é dela."""
    comeco = s["trecho"][:s["trecho"].index(s["valor"])]
    onde = pedaco.find(comeco + s["valor"])
    if onde < 0:
        return pedaco
    onde += len(comeco)
    depois = pedaco[onde + len(s["valor"]):]
    return pedaco[:onde] + agora + re.sub(r"^([^\n(]*?)" + escrita_da_compra.SUGESTAO.pattern, r"\1", depois, count=1, flags=re.IGNORECASE)


def estudo_de_agora(ficha: Mapping[str, Any], partes: Sequence[Mapping[str, Any]], versao: str) -> dict[str, str]:
    """Os arquivos que o estudo desta compra deixou, com o que as pessoas mudaram nele depois. Vazio quando ele não saiu desta versão: aí vale o texto que está no pacote.
    O lugar que a pessoa respondeu continua aberto no texto, com o número da pergunta: é assim que o termo abre o mesmo lugar, e a resposta entra nos dois."""
    dele = (ficha.get("escrita") or {}).get(ESTUDO) or {}
    feito = dele.get("feito") or {}
    arquivos = dict(feito.get("arquivos") or {})
    if feito.get("versao") != versao or "estudo.txt" not in arquivos:
        return {}
    alto, pedacos = escrita_da_compra.em_pedacos(arquivos["estudo.txt"])
    escritas = escrita_da_compra.converter({ESTUDO: arquivos["estudo.txt"]}, "")[ESTUDO]["partes"]
    for p in partes:
        n = p["ordem"] - 1
        if n >= len(pedacos):
            continue
        limpa = escrita_da_compra.sem_resposta(p, dele.get("sem") or {})
        if (limpa["texto"] or "").strip() != escritas[n]["texto"].strip():          # alguém corrigiu a parte à mão. As tabelas dela são as de agora
            pedacos[n] = pedacos[n].partition("\n")[0] + "\n\n" + _aberto(escrita_da_compra.por_extenso(limpa)) + "\n\n"
    for s in dele.get("sugestoes") or []:
        agora = (((ficha.get("respostas") or {}).get(escrita_da_compra.id_da_sugestao(s)) or {}).get("sugestao") or {}).get("agora")
        if agora and agora != s["valor"] and s["ordem"] <= len(pedacos):
            pedacos[s["ordem"] - 1] = _sugestao_mudada(pedacos[s["ordem"] - 1], s, agora)
    return {**arquivos, "estudo.txt": alto + "".join(pedacos).rstrip("\n") + "\n"}


def _do_pacote(pacote: Mapping[str, Any]) -> dict[str, str]:
    """O mesmo, para o estudo que outra versão escreveu: o texto de agora e as perguntas dele, numeradas."""
    if not pacote.get("texto_do_estudo"):
        return {}
    return {"estudo.txt": _aberto(pacote["texto_do_estudo"]) + "\n", "conferir_do_estudo.txt": "".join(
        f"{n}. [{p['assunto'] or 'objeto'}] {p['texto']}" + "".join(f" ({'abcdefgh'[k]}) {o['rotulo']}" for k, o in enumerate(p["opcoes"][:8])) + "\n" for n, p in enumerate(pacote["perguntas_do_estudo"], 1))}


# --- do texto da versão para o formato do sistema -------------------------------------------------------------------------------------------------------

def com_a_aprovacao(arquivos: Mapping[str, str], pacote: Mapping[str, Any]) -> dict[str, str]:
    """A versão só com código pergunta a data em que a autoridade aprovou seguir sem estudo. O sistema já tem essa data: ela entra no texto, e a pergunta sai da lista."""
    dia = _APROVADA.search(str((pacote["entrada"].get("alem_das_seis") or {}).get("estudo_da_mesma_compra") or ""))
    texto = arquivos.get("termo.txt", "")
    if not dia or not (m := _PEDE_A_APROVACAO.search(texto)):
        return dict(arquivos)
    saem = {**arquivos, "termo.txt": _PEDE_A_APROVACAO.sub(rf"\g<1>da autoridade, em {dia[1]}", texto)}
    if m[2] and not any(re.search(rf"pergunta {m[2]}\b", saem.get(n, "")) for n in ("estudo.txt", "termo.txt")):
        saem["o_que_conferir.txt"] = re.sub(rf"(?m)^{m[2]}\. .*\n?", "", saem["o_que_conferir.txt"])
    return saem


def na_compra(arquivos: Mapping[str, str], tipo: str, pacote: Mapping[str, Any]) -> escrita_da_compra.Escrita:
    """O documento no formato de contato/escrita_da_compra.py, com até 5 perguntas na compra e as respostas que já foram dadas."""
    lista = arquivos.get("o_que_conferir.txt") or arquivos.get("conferir_do_estudo.txt") or ""
    textos = {t: arquivos[f"{n}.txt"] for t, n in NOME.items() if arquivos.get(f"{n}.txt")}
    if tipo not in textos:
        raise EscritaInvalida("falta o documento")
    feitas = {p["id"] for p in pacote["perguntas_do_estudo"]} if tipo == TERMO else set()
    escrita = escrita_da_compra.converter(textos, lista)[tipo]
    escrita = {**escrita, "perguntas": [{**p, "ja_feita": p["id"] in feitas} for p in escrita["perguntas"]]}
    return escrita_da_compra.com_respostas(escrita_da_compra.no_limite(escrita, ja_na_compra=len(feitas)), pacote["respostas"])


def _cabe(ficha: dict[str, Any]) -> dict[str, Any]:
    """A ficha no tamanho que o banco aceita. O que sai primeiro é o texto guardado do termo, que só serve para continuar a rodada que morreu."""
    for tipo in (TERMO, ESTUDO):
        if len(json.dumps(ficha, ensure_ascii=False)) <= TAMANHO_DA_FICHA:
            break
        if "feito" in (ficha["escrita"].get(tipo) or {}):
            ficha["escrita"][tipo]["feito"] = {**ficha["escrita"][tipo]["feito"], "arquivos": {}}
    return ficha


class Redacao:
    """A escrita de um documento. `op` é a operação da função do banco. `escritor` pergunta à IA (contato/lambdas/redator.py, EscritorDaChavePaga), e é None na versão só com código."""

    def __init__(self, tipo: str, *, op: Callable[..., Any], quem: Mapping[str, int], documento_id: int, vez: str, nome: str, escritor: Any, resta: Callable[[], float],
                 de_outro_orgao: Callable[[str], str], dormir: Callable[[float], None] = time.sleep):
        self.tipo, self.op, self.quem, self.documento_id, self.vez, self.nome = tipo, op, dict(quem), documento_id, vez, nome
        self.escritor, self.resta, self.de_outro_orgao, self.dormir, self.versao = escritor, resta, de_outro_orgao, dormir, escrita_da_compra.versao()
        self.dele = {"usuario_id": quem["usuario_id"], "documento_id": documento_id}
        self.chamadas: list[dict[str, Any]] = []
        self.quedas, self.partes = 0, ()

    def _perguntar(self, sistema: str, mensagem: str) -> tuple[str, dict[str, Any]]:
        """Uma pergunta à IA. O que passa sozinho (fora do ar, cheio, tempo esgotado) espera e vai de novo, enquanto houver tempo."""
        espera = 2.0
        while True:
            try:
                r = self.escritor.escrever(sistema, mensagem, tarefa=TAREFA)
                break
            except redator.ServicoForaDoAr as erro:
                self.quedas += 1
                pausa = min(erro.espera or espera, 30.0)
                if self.resta() < pausa + 60:
                    raise
                self.dormir(pausa)
                espera = min(espera * 2, 30.0)
        nome = redator.modelo_da(TAREFA)[0]
        medida = {"modelo": [nome], "segundos": round(r.segundos, 1), "tokens_entrada": r.uso.prompt, "lidos_da_memoria": r.uso.cache_lidos, "gravados_na_memoria": r.uso.cache_escritos,
                  "tokens_saida": r.uso.saida, "custo_usd": round(modelo.custo_usd(nome, r.uso) * AUMENTO_DO_PAIS, 5)}
        self.chamadas.append(medida)
        return r.texto, medida

    def _escrever(self, pacote: dict[str, Any], ficha: Mapping[str, Any]) -> tuple[dict[str, str], escrita_da_compra.Escrita]:
        if pacote["parecida_de_fora"] and not pacote["texto_da_parecida"]:
            pacote["texto_da_parecida"] = self.de_outro_orgao(pacote["parecida_de_fora"])
        antes: dict[str, str] = {}
        if self.tipo == TERMO and self.versao == "agente_redator" and "estudo" in str(pacote["entrada"]["documento_pedido"]):
            estudo = self.op("documento.ler", tipo=ESTUDO, **self.quem) or {}
            antes = estudo_de_agora(ficha, estudo.get("partes") or [], self.versao) or _do_pacote(pacote)
            if not antes:          # sem o estudo, a versão escreveria ele no lugar do termo
                pacote["entrada"]["documento_pedido"] = "termo"
        pedido = {"versao": self.versao, "nome": versoes()[self.versao]["nome"], "tipo": NOME[self.tipo], "antes": antes, "tabelas": self.op("escrita.ler_tabelas") or {},
                  "pacote": {k: pacote[k] for k in ("caso", "entrada", "texto_da_parecida", "texto_do_anexo")}}
        for volta in range(1, VOLTAS + 1):
            try:
                arquivos = rodar(pedido, self._perguntar)["arquivos"]
                arquivos = com_a_aprovacao(arquivos, pacote) if self.versao == "sem_ia" else arquivos
                return arquivos, na_compra(arquivos, self.tipo, pacote)
            except (EscritaInvalida, ProgramaParou) as erro:
                if self.escritor is None:          # sem a IA, a mesma entrada dá o mesmo texto
                    raise
                self.escritor.nao_serviu(TAREFA, str(erro))
                if volta == VOLTAS:
                    raise NaoServiu(f"{type(erro).__name__}: {erro}"[:200]) from None
        raise AssertionError

    def escrever(self, prontas: Mapping[int, Mapping[str, Any]]) -> dict[str, int]:
        """Escreve e grava. `prontas` são as partes que já estão no banco, {ordem: parte}."""
        inicio = time.monotonic()
        pacote = self.op("documento.entrada", tipo=self.tipo, **self.quem)
        ficha = (self.op("documento.ler_ficha", **self.quem) or {}).get("ficha") or {}
        feito = ((ficha.get("escrita") or {}).get(self.tipo) or {}).get("feito") or {}
        if feito.get("documento_id") == self.documento_id and feito.get("versao") == self.versao and feito.get("arquivos"):          # outra rodada já escreveu este texto, e parou antes de gravar tudo
            escrita = na_compra(feito["arquivos"], self.tipo, pacote)
        else:
            arquivos, escrita = self._escrever(pacote, ficha)
            ficha = (self.op("documento.ler_ficha", **self.quem) or {}).get("ficha") or {}          # a pessoa pode ter respondido enquanto a IA escrevia
            nova = escrita_da_compra.na_ficha(ficha, self.tipo, escrita)
            nova["escrita"][self.tipo] |= {"feito": {"documento_id": self.documento_id, "versao": self.versao, "arquivos": arquivos}, "medida": self.medida(time.monotonic() - inicio)}
            self.op("documento.guardar_ficha", ficha=_cabe(nova), vez=self.vez, **self.dele)
        if not prontas:
            self.op("documento.partes", redator=self.nome, partes=escrita_da_compra.lista_das_partes(escrita), **self.dele)
        for p in escrita_da_compra.partes_prontas(escrita):
            if (prontas.get(p["ordem"]) or {}).get("estado") != "pronta":
                self.op("documento.gravar_parte", ordem=p["ordem"], estado="escrevendo", vez=self.vez, **self.dele)
                self.op("documento.gravar_parte", vez=self.vez, **p, **self.dele)
        return {"chamadas": len(self.chamadas), "quedas": self.quedas}

    def medida(self, segundos: float) -> dict[str, Any]:
        """O registro desta escrita, para a conta do ano. Os tokens e o custo somam todas as respostas que a IA deu nesta rodada, também a que não serviu. A chamada que caiu no meio está só em
        chamada_de_ia, com as outras."""
        v = versoes()[self.versao]
        soma = {k: sum(c[k] for c in self.chamadas) for k in ("tokens_entrada", "lidos_da_memoria", "tokens_saida")}
        return {"documento_id": self.documento_id, "versao": v["nome"], "sha256": v["sha256_da_pasta"][:12], "em": db.agora_iso(), "segundos": round(segundos, 2), "perguntas_a_ia": len(self.chamadas),
                "modelo": redator.modelo_da(TAREFA)[0] if self.chamadas else "", **soma, "custo_usd": round(sum(c["custo_usd"] for c in self.chamadas), 5)}
