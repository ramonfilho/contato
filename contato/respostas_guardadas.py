"""A porta única da resposta guardada: toda pergunta à IA do sistema de compras passa por aqui, e a mesma pergunta não se paga duas vezes (Decisão 327, 27/12/2026).

Para que serve: Ramon, 27/12/2026: "coloca no sistema, não só nesse momento, mas em qualquer outro momento em que cache possa ajudar a construção dele, para evitar custos de IA e
dar respostas mais diretas e rápidas." Quem consome: a página Compras parecidas, a função dos outros órgãos e o leitor da noite. Como se prova: tests/test_respostas_guardadas.py e
tests/test_toda_pergunta_tem_regra.py, que reprova a pergunta à IA que não está em NA_PORTA nem em FORA_DA_PORTA.

Entrada: o assunto, o que a pessoa digitou, o que mais o modelo lê, e a versão da pergunta (a instrução inteira, o modelo e o jeito de perguntar).
O que acontece, em perguntar_uma_vez:
1- a chave é o resumo de tudo isso (chave_da_pergunta). Só caixa, espaço e o acento que falta se juntam (contato/mesmas_palavras.py). Trocou uma letra da instrução, a chave é outra.
2- o alcance entra na chave que vai à tabela, e quem o põe é a função do banco, pelo cadastro de quem pede: a tela não tem como ler a resposta de outra prefeitura.
3- achou e não venceu: devolve sem pagar, e a tela Custo de IA conta. Não achou: pergunta, e guarda só a resposta inteira. A cortada pelo tempo ou pelo teto nunca é guardada.
4- duas pessoas com a mesma pergunta ao mesmo tempo pagam uma vez. A segunda lê de novo por até ESPERA_S, até a resposta da primeira chegar, e sem ela pergunta por conta própria.
5- da resposta só se guardam os campos do assunto, cada um no formato dele. Texto da pessoa não é formato de nenhum, e o CPF sai antes.
6- a resposta que vale não é trocada por ninguém, e a que vale para todos os órgãos só o programa grava: o pedido que chega em nome de uma pessoa é recusado.
Saída: a resposta e de onde ela veio (GUARDADA ou MODELO). A tabela é a resposta_guardada_do_modelo (mudança 0055). O usuário da função não apaga linha: a vencida é trocada quando a
pergunta volta, e a esquecida (esquecer) deixa de valer.
"""
from __future__ import annotations

import functools
import json
import re
import sys
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from contato.mesmas_palavras import chave_da_resposta, para_o_modelo
from contato.porta_do_cpf import para_o_log, resposta_sem_cpf, texto_sem_cpf

if TYPE_CHECKING:
    from contato import db      # a tela importa este arquivo, e o psycopg pesa na partida dela

MAXIMO_POR_VEZ = 20
TAMANHO_MAXIMO = 4000
CHAVE = re.compile(r"[0-9a-f]{64}")
COMPRA, PREFEITURA, TODOS = "só a compra", "a prefeitura toda", "todos os órgãos"
GUARDADA, MODELO = "guardada", "modelo"
ESPERA_S, DE_NOVO_S = 2.0, 0.25      # quem faz a pergunta que outra pessoa já está fazendo espera até 2 s pela resposta dela, e lê de novo a cada 0,25 s
VEZ_S = 20                           # a vez de quem pergunta acaba sozinha no tempo que a página espera: a chamada que caiu não segura ninguém depois disso
SEM_PAGAR = "resposta_guardada"      # a tarefa da linha de chamada_de_ia que conta as perguntas respondidas sem pagar


class EntradaInvalida(ValueError):
    """O assunto, as chaves ou as respostas não seguem o formato."""


# ---------- o formato de cada campo que se guarda

def palavra_de(*palavras: str) -> Callable[[Any], bool]:
    return lambda v: v in palavras


def compra_ou_nada(v: Any) -> bool:
    return v is None or isinstance(v, str) and 0 < len(v) <= 80 and " " not in v


def votos(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) and re.fullmatch(r"(igual|parecida|nenhuma)( \S{1,80})?", x) for x in v)


def codigo(v: Any) -> bool:
    return isinstance(v, str) and re.fullmatch(r"[a-z0-9_]{0,60}", v) is not None


def texto_publico(v: Any) -> bool:
    """O trecho copiado de um documento que o órgão publicou. Só entra em assunto que nunca lê o que a pessoa digitou."""
    return isinstance(v, str)


def compras_publicas(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(c, dict) and "chave" in c for c in v)


@dataclass(frozen=True)
class Regra:
    guarda: str                                   # o que fica guardado
    chave: str                                    # do que a chave é feita, além da versão da instrução e do modelo
    vence: str                                    # quando a resposta deixa de valer
    alcance: str                                  # quem a vê: COMPRA, PREFEITURA ou TODOS
    onde: tuple[str, ...]                         # arquivo:instrução e arquivo:função que fazem a pergunta. Só o arquivo, no que ainda está em rascunho
    dias: int | None = None                       # o prazo de `vence`, ou None quando ela não vence pelo tempo
    campos: Mapping[str, Callable[[Any], bool]] | None = None
    passo: str = ""                               # o nome do passo na tela Custo de IA
    tipo: str = "leitura"
    motivo: str = ""                              # em FORA_DA_PORTA, por que ainda não passa por aqui


_JUIZ, _PRECOS, _DECISOES = "contato/juiz_da_base_de_leitura.py", "contato/juiz_dos_precos.py", "contato/classificador_das_decisoes.py"
_DA_TELA, _RELACAO = "compras_parecidas", ("igual", "parecida", "nenhuma")

NA_PORTA: dict[str, Regra] = {
    "compra_parecida": Regra(
        "a chave da compra igual ou da parecida, e os votos", "o texto do pedido e a lista das compras que o modelo lê", "30 dias, ou quando a lista muda", PREFEITURA,
        (f"{_JUIZ}:SISTEMA_COM_PARECIDA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar"), 30, {"escolha": compra_ou_nada, "parecida": compra_ou_nada, "votos": votos}, _DA_TELA),
    "relacao": Regra(
        "igual, parecida ou nenhuma", "o texto do pedido e o objeto da compra", "30 dias", PREFEITURA, (f"{_JUIZ}:SISTEMA_COM_PARECIDA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar"), 30,
        {"relacao": palavra_de(*_RELACAO)}, _DA_TELA),
    "compra_de_fora": Regra(
        "as compras publicadas que servem ao pedido, sem a frase do modelo", "o texto do pedido, o documento, a forma, o índice do dia, o programa no ar e os nomes que não vieram do modelo",
        "1 dia, porque a lista das compras do país é refeita toda noite", PREFEITURA, (f"{_JUIZ}:SISTEMA_DE_FORA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar"), 1,
        {"compras": compras_publicas, "reserva": compras_publicas, "recusadas_pelo_juiz": compras_publicas, "situacao": palavra_de("encontradas", "nenhuma"), "motivo": texto_publico,
         "regra_da_forma": lambda v: isinstance(v, dict)}, "compras_de_outros_orgaos"),
    "decisao_do_tribunal": Regra(
        "o grupo, a causa e o trecho da decisão publicada", "o texto que o tribunal publicou", "não vence: a decisão publicada não muda", TODOS,
        (f"{_DECISOES}:SISTEMA", f"{_DECISOES}:pedido", f"{_DECISOES}:chama"), None, {"grupo": codigo, "causa_id": codigo, "trecho": texto_publico}, "leitura_da_noite"),
}

_NA_COMPRA = "não vence: fica nas tabelas da compra e some com ela"
_449 = "no rascunho 449, com o agente da escolha do item"
_442 = "nos rascunhos 442 e 457, e a resposta depende da compra"
_437 = "nos rascunhos 437 e 457, com os agentes do redator, e a parte pronta já fica na compra"
_441 = "no rascunho 441, e o documento pronto já fica na compra"
_464 = "com o agente do rascunho 464, que já guarda a resposta na mesma tabela e passa a usar a porta"


def _fora(guarda: str, chave: str, vence: str, alcance: str, motivo: str, *onde: str, dias: int | None = None) -> Regra:
    return Regra(guarda, chave, vence, alcance, onde, dias, motivo=motivo)


FORA_DA_PORTA: dict[str, Regra] = {
    "nomes_do_catalogo": _fora("os nomes do Catálogo Federal", "o texto e a unidade", "180 dias", PREFEITURA, _449, "contato/escolha_do_item.py", dias=180),
    "item_do_pedido": _fora("o código do item", "o texto e a unidade, sem os finalistas", "180 dias, ou quando o código sai do Catálogo", PREFEITURA, _449, "contato/escolha_do_item.py", dias=180),
    "item_sem_pensar": _fora("o código do item", "o texto e a unidade, sem os finalistas", "180 dias, ou quando o código sai do Catálogo", PREFEITURA, _449, "contato/escolha_do_item.py", dias=180),
    "nomes_da_coisa": _fora("até 3 nomes e o da compra mais comum", "o texto do pedido", "180 dias", PREFEITURA, "com o agente do ramo procura-do-pedido-2026-12-27, que já guarda os nomes",
                            f"{_JUIZ}:SISTEMA_DOS_NOMES", f"{_JUIZ}:nomes_da_coisa", f"{_JUIZ}:chamar", dias=180),
    "linha_do_plano": _fora("a linha do plano anual", "a compra e os itens dela", _NA_COMPRA, COMPRA, _442, "contato/complemento_do_pedido.py"),
    "dotacao": _fora("a dotação", "a compra e a secretaria", _NA_COMPRA, COMPRA, _442, "contato/complemento_do_pedido.py"),
    "motivo_da_compra": _fora("o motivo escrito", "a compra e os itens dela", _NA_COMPRA, COMPRA, _442, "contato/complemento_do_pedido.py"),
    "medidas_do_preco": _fora("as medidas que formam o preço", "o objeto e a versão das normas", "90 dias, porque norma muda", PREFEITURA, _442, "contato/medidas_do_preco.py", dias=90),
    "valores_das_medidas": _fora("o valor que mais órgãos usam", "o objeto, as medidas e a versão das normas", "90 dias, porque norma muda", PREFEITURA, _442, "contato/medidas_do_preco.py", dias=90),
    "tipo_do_item": _fora("se o item é só desta compra, e os nomes dele", "o texto, a unidade e a faixa da quantidade (1, 2 a 12, 13 a 999, 1.000 ou mais)", "180 dias", PREFEITURA, _464,
                          f"{_PRECOS}:SISTEMA_DO_ITEM", f"{_PRECOS}:_perguntar", dias=180),
    "par_de_precos": _fora("o veredito e os tamanhos", "o texto e a unidade do item e os da compra", "não vence: os dois textos não mudam", PREFEITURA, _464,
                           f"{_PRECOS}:SISTEMA_DAS_COMPRAS", f"{_PRECOS}:_perguntar"),
    "par_de_precos_pensando": _fora("o veredito e os tamanhos", "o texto e a unidade do item e os da compra", "não vence: os dois textos não mudam", PREFEITURA, _464,
                                    f"{_PRECOS}:SISTEMA_DAS_COMPRAS", f"{_PRECOS}:_perguntar"),
    **{nome: _fora(guarda, "a compra, a parte e os fatos dela", _NA_COMPRA, COMPRA, _437, "contato/redator.py") for nome, guarda in (
        ("ficha_da_compra", "a ficha"), ("partes_dificeis", "a parte escrita"), ("partes_leves", "a parte escrita"), ("leitura_das_partes", "as frases a corrigir"),
        ("correcao_da_parte", "a frase corrigida"), ("exigencia_que_faltou", "a frase nova"), ("leitura_do_fim", "as dúvidas do documento"))},
    "onde_o_termo_diz": _fora("onde o termo diz cada coisa", "a compra e o termo aprovado", _NA_COMPRA, COMPRA, _441, "contato/edital.py"),
    # as duas abaixo não estavam nas 25 do desenho: o teste que lê o código as achou
    "escolha_do_redator": _fora("a chave da compra igual", "o texto do pedido e a lista das compras", "30 dias", PREFEITURA,
                                "só a operação direta base_de_leitura.buscar a faz, e nenhuma página a chama", f"{_JUIZ}:SISTEMA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar", dias=30),
    "linha_do_plano_pela_leitura": _fora("o veredito da linha do plano", "a linha e os candidatos", "não vence: vira a ligação gravada da linha", PREFEITURA,
                                         "nada no ar a chama: a função que a faz só roda nos testes", "contato/leitura_da_ligacao.py"),
    "regras_do_termo": _fora("as regras do termo", "a compra e o termo aprovado", _NA_COMPRA, COMPRA, _441, "contato/edital.py"),
}


def regra(assunto: Any) -> Regra:
    if assunto not in NA_PORTA:
        raise EntradaInvalida(f"o assunto {str(assunto)[:60]!r} nao tem regra em NA_PORTA (contato/respostas_guardadas.py)")
    return NA_PORTA[assunto]


# ---------- a chave

def versao_da_pergunta(instrucao: str, modelo: str, *jeito: Any) -> str:
    """O que faz a mesma entrada ter outra resposta: a instrução inteira, o modelo e o jeito de perguntar (o esforço, os votos)."""
    return chave_da_resposta(instrucao, modelo, *jeito)


def chave_da_pergunta(assunto: str, digitado: str, lido: Any = None, *, versao: str) -> str:
    """O nome da pergunta. `digitado` é o texto da pessoa, arrumado como o modelo o lê e sem CPF. `lido` é o resto do que o modelo lê, letra por letra."""
    regra(assunto)
    if not CHAVE.fullmatch(versao):
        raise EntradaInvalida("a versao e o resumo que versao_da_pergunta devolve")
    return chave_da_resposta(assunto, versao, para_o_modelo(texto_sem_cpf(digitado)), lido)


def _na_tabela(assunto: str, chave: Any, prefeitura: Any, compra: Any) -> str:
    """A chave da linha: a da pergunta com quem pode ver a resposta."""
    alcance = regra(assunto).alcance
    if not isinstance(chave, str) or not CHAVE.fullmatch(chave):
        raise EntradaInvalida("a chave tem de ser um resumo de chave_da_pergunta")
    de_quem = {TODOS: ["todos"], PREFEITURA: ["prefeitura", prefeitura], COMPRA: ["compra", prefeitura, compra]}[alcance]
    if None in de_quem:
        raise EntradaInvalida(f"{assunto} so se guarda sabendo de quem e: {alcance}")
    return chave_da_resposta(chave, *de_quem)


def _da_vez(assunto: str, chave: Any, prefeitura: Any, compra: Any) -> str:
    """A chave da linha que diz que alguém está fazendo esta pergunta agora."""
    return chave_da_resposta(_na_tabela(assunto, chave, prefeitura, compra), "a vez")


def _so_o_programa(assunto: str, prefeitura: Any) -> None:
    """O que vale para todos os órgãos só o programa grava. O pedido em nome de uma pessoa chega com a prefeitura dela, que o banco lê do cadastro."""
    if regra(assunto).alcance == TODOS and prefeitura is not None:
        raise EntradaInvalida(f"{assunto} vale para todos os orgaos, e so o programa grava, nunca o pedido de uma pessoa")


def _so_os_campos(assunto: str, resposta: Any) -> dict[str, Any]:
    campos = regra(assunto).campos or {}
    if not isinstance(resposta, dict):
        raise EntradaInvalida("a resposta tem de ser um objeto")
    limpa = resposta_sem_cpf({c: resposta[c] for c in campos if c in resposta})
    errados = [c for c, v in limpa.items() if not campos[c](v)]
    if not limpa or errados:
        raise EntradaInvalida(f"{assunto} nao guarda esta resposta: {', '.join(errados) or 'nenhum campo dela'}")
    return limpa


# ---------- a tabela, dentro da função do banco

_LIMITE = "CASE WHEN %s::int IS NULL THEN 'epoch'::timestamptz ELSE now() - make_interval(days => %s::int) END"


def ler(con: db.Conexao, assunto: str, chaves: Any, *, prefeitura: int | None = None, compra: int | None = None) -> dict[str, dict]:
    """{chave: resposta} das que estão guardadas e ainda valem para quem pede, contadas na tela Custo de IA como respondidas sem pagar."""
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_POR_VEZ:
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_POR_VEZ} resumos")
    qual, linhas = regra(assunto), {_na_tabela(assunto, c, prefeitura, compra): c for c in chaves}
    achadas = con.execute(f"SELECT chave, resposta FROM resposta_guardada_do_modelo WHERE chave = ANY(%s) AND guardada_em > {_LIMITE}", (list(linhas), qual.dias, qual.dias)).fetchall()
    if achadas:
        contar(con, assunto, len(achadas))
    return {linhas[l["chave"]]: l["resposta"]["resposta"] for l in achadas}


def contar(con: db.Conexao, assunto: str, quantas: int = 1) -> dict[str, int]:
    """Uma linha de custo zero em chamada_de_ia, com as perguntas respondidas sem pagar. É dela que a tela Custo de IA tira a coluna "Sem pagar"."""
    from contato import db as banco, registro
    qual = regra(assunto)
    with banco.escrever(con):
        con.execute("INSERT INTO chamada_de_ia (run_id, inicio, fim, passo, tipo, tarefa, modelo, lote, itens, tokens_entrada, tokens_saida, tokens_cache_lidos, tokens_cache_escritos, "
                    "custo_usd, estado) VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, 0, 0, 0, 0, 0, 'ok')",
                    (registro.novo_run_id(), banco.agora_iso(), banco.agora_iso(), qual.passo, qual.tipo, SEM_PAGAR, SEM_PAGAR, quantas))
    return {"contadas": quantas}


def guardar(con: db.Conexao, assunto: str, respostas: Any, *, prefeitura: int | None = None, compra: int | None = None) -> dict[str, int]:
    """Guarda as que ainda não existem, e solta a vez de cada uma no mesmo passo. A que já está guardada e vale fica como está: quem chegou primeiro responde por todos."""
    _so_o_programa(assunto, prefeitura)
    if not isinstance(respostas, dict) or not 1 <= len(respostas) <= MAXIMO_POR_VEZ:
        raise EntradaInvalida(f"respostas tem de ser {{chave: resposta}}, de 1 a {MAXIMO_POR_VEZ}")
    qual, linhas = regra(assunto), []
    for chave, resposta in respostas.items():
        texto = json.dumps({"assunto": assunto, "resposta": _so_os_campos(assunto, resposta)}, ensure_ascii=False)
        if len(texto) > TAMANHO_MAXIMO:
            raise EntradaInvalida("resposta comprida demais")
        linhas.append((_na_tabela(assunto, chave, prefeitura, compra), texto, qual.dias, qual.dias))
    guardadas = 0
    with con.transaction():
        for linha in sorted(linhas):
            guardadas += con.execute(
                "INSERT INTO resposta_guardada_do_modelo AS t (chave, resposta) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() "
                f"WHERE t.guardada_em <= {_LIMITE}", linha).rowcount
        soltar(con, assunto, list(respostas), prefeitura=prefeitura, compra=compra)
    return {"guardadas": guardadas}


def primeiras(con: db.Conexao, respostas: dict[str, dict]) -> dict[str, dict]:
    """Guarda as respostas que ainda não existem e devolve a que vale para cada chave, que é sempre a primeira que chegou, sem prazo. É o que faz a pesquisa de preços dar o mesmo valor
    para a mesma compra com a mesma base (contato/pesquisa_de_precos.py)."""
    if respostas:
        con.execute("INSERT INTO resposta_guardada_do_modelo (chave, resposta) SELECT t.c, t.r::jsonb FROM unnest(%s::text[], %s::text[]) AS t(c, r) ON CONFLICT (chave) DO NOTHING",
                    (list(respostas), [json.dumps(r, ensure_ascii=False) for r in respostas.values()]))
    return as_que_ha(con, list(respostas))


def as_que_ha(con: db.Conexao, chaves: list[str]) -> dict[str, dict]:
    return {l["chave"]: l["resposta"] for l in con.execute("SELECT chave, resposta FROM resposta_guardada_do_modelo WHERE chave = ANY(%s)", (chaves,)).fetchall()} if chaves else {}


def pegar_a_vez(con: db.Conexao, chaves: list[str], quem: str, segundos: float) -> set[str]:
    """As perguntas que esta chamada pode fazer ao modelo. A que outra chamada já está fazendo não vem, até ela soltar ou o prazo dela acabar: a mesma pergunta não se paga duas vezes."""
    return {l["chave"] for l in con.execute(
        "INSERT INTO resposta_guardada_do_modelo AS t (chave, resposta) SELECT c, jsonb_build_object('quem', %s::text, 'ate', extract(epoch FROM now()) + %s) FROM unnest(%s::text[]) AS c "
        "ORDER BY c ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() WHERE (t.resposta->>'ate')::float8 < extract(epoch FROM now()) RETURNING chave",
        (quem, segundos, chaves)).fetchall()} if chaves else set()


def soltar_a_vez(con: db.Conexao, quem: str, chaves: list[str]) -> int:
    # as linhas são presas na mesma ordem de pegar_a_vez: quem solta e quem relê ao mesmo tempo não se travam
    return con.execute("UPDATE resposta_guardada_do_modelo SET resposta = jsonb_build_object('quem', '', 'ate', 0) WHERE chave IN (SELECT chave FROM resposta_guardada_do_modelo "
                       "WHERE chave = ANY(%s) AND resposta->>'quem' = %s ORDER BY chave FOR UPDATE)", (chaves, quem)).rowcount


def ler_ou_pegar_a_vez(con: db.Conexao, assunto: str, chaves: Any, *, prefeitura: int | None = None, compra: int | None = None) -> tuple[dict[str, dict], list[str]]:
    """As guardadas, e as chaves que outra pessoa está perguntando agora. As que faltam nas duas ficam com quem chama por VEZ_S, e a mesma pergunta feita nesse tempo espera por elas."""
    prontas = ler(con, assunto, chaves, prefeitura=prefeitura, compra=compra)
    if regra(assunto).alcance == TODOS and prefeitura is not None:       # a pessoa lê o que vale para todos, e não grava nem a vez
        return prontas, []
    vezes = {_da_vez(assunto, c, prefeitura, compra): c for c in chaves if c not in prontas}
    minhas = pegar_a_vez(con, list(vezes), assunto, VEZ_S)
    if minhas:                   # a resposta da outra pessoa pode ter chegado entre a leitura e a vez que ela soltou
        prontas.update(ler(con, assunto, [vezes[vez] for vez in minhas], prefeitura=prefeitura, compra=compra))
    return prontas, [c for vez, c in vezes.items() if vez not in minhas]


def soltar(con: db.Conexao, assunto: str, chaves: Any, *, prefeitura: int | None = None, compra: int | None = None) -> dict[str, int]:
    """A pergunta acabou, com resposta ou sem: a próxima pessoa não espera por ela."""
    _so_o_programa(assunto, prefeitura)
    if not isinstance(chaves, list) or not 1 <= len(chaves) <= MAXIMO_POR_VEZ:
        raise EntradaInvalida(f"chaves tem de ser uma lista de 1 a {MAXIMO_POR_VEZ} resumos")
    return {"soltas": soltar_a_vez(con, assunto, [_da_vez(assunto, c, prefeitura, compra) for c in chaves])}


def esquecer(con: db.Conexao, assunto: str) -> dict[str, int]:
    """A resposta errada deixa de valer: todas as do assunto são perguntadas de novo."""
    regra(assunto)
    return {"esquecidas": con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = 'epoch' WHERE resposta->>'assunto' = %s AND guardada_em > 'epoch'", (assunto,)).rowcount}


# ---------- a porta

@dataclass(frozen=True)
class Resposta:
    dados: dict[str, Any]
    inteira: bool = True       # False: cortada pelo tempo ou pelo teto, ou com menos votos do que a pergunta pede. Serve a quem perguntou, e não se guarda


class PelaFuncaoDoBanco:
    """A tabela para quem não está dentro do banco. A falha nunca derruba a página: sem ler, pergunta ao modelo, e sem guardar, a próxima pergunta paga."""

    def __init__(self, chamar: Callable[[str, dict], Any], usuario_id: int | None = None, disparar: Callable[[str, dict], Any] | None = None, espera: bool = True) -> None:
        """`espera` é falso para quem não guarda nada, como a bancada, e para o leitor da noite, que anda sozinho. Com ela, `chamar` aceita leitura_s."""
        self._chamar, self._disparar, self._quem, self.espera = chamar, disparar or chamar, {} if usuario_id is None else {"usuario_id": usuario_id}, espera

    def _sem_derrubar(self, op: str, pedir: Callable[[str, dict], Any], argumentos: dict) -> Any:
        try:
            return pedir(op, {**argumentos, **self._quem})
        except Exception as erro:  # noqa: BLE001 - qualquer falha daqui só custa perguntar de novo
            print(para_o_log(f"[respostas-guardadas] {op}: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
            return None

    def ler(self, assunto: str, chaves: Sequence[str], ate_s: float | None = None) -> tuple[dict[str, dict], list[str]]:
        """As guardadas, e as chaves que outra pessoa está perguntando agora. `ate_s` é quanto a releitura de quem espera pode levar: o banco lento também não prende ninguém."""
        chamar = self._chamar if ate_s is None else functools.partial(self._chamar, leitura_s=ate_s)
        r = self._sem_derrubar("respostas_guardadas.ler", chamar, {"assunto": assunto, "chaves": list(chaves)}) or {}
        return r.get("respostas") or {}, r.get("com_outra_pessoa") or []

    def guardar(self, assunto: str, respostas: Mapping[str, dict]) -> None:
        self._sem_derrubar("respostas_guardadas.guardar", self._disparar, {"assunto": assunto, "respostas": dict(respostas)})

    def soltar(self, assunto: str, chaves: Sequence[str]) -> None:
        self._sem_derrubar("respostas_guardadas.soltar", self._disparar, {"assunto": assunto, "chaves": list(chaves)})

    def contar(self, assunto: str) -> None:
        """A resposta que a função dos outros órgãos já tinha no arquivo da nuvem: ela não fala com o banco das compras, e quem conta é a tela que a recebeu."""
        self._sem_derrubar("respostas_guardadas.contar", self._disparar, {"assunto": assunto})


class NoDeposito:
    """O arquivo da nuvem que some em 1 dia (contato/deposito_de_um_dia.py), para a função dos outros órgãos, que não fala com o banco das compras."""

    espera = True

    def __init__(self, deposito: Any, prefeitura: str) -> None:
        self._deposito, self._prefeitura = deposito, prefeitura

    def ler(self, assunto: str, chaves: Sequence[str], _ate_s: float | None = None) -> tuple[dict[str, dict], list[str]]:
        """As guardadas, e as chaves que outra pessoa está perguntando agora."""
        achadas, com_outra = {}, []
        for c in chaves:
            onde = _na_tabela(assunto, c, self._prefeitura, None)
            r = self._deposito.resposta(onde)
            vez = self._deposito.pegar_a_vez_da_resposta(_da_vez(assunto, c, self._prefeitura, None), VEZ_S) if r is None else ""
            if vez == "tomada":        # a resposta da outra pessoa pode ter chegado entre a leitura e a vez que ela soltou
                r = self._deposito.resposta(onde)
            elif r is None and not vez:
                com_outra.append(c)
            achadas.update({} if r is None else {c: r})
        return achadas, com_outra

    def soltar(self, assunto: str, chaves: Sequence[str]) -> None:
        for chave in chaves:
            self._deposito.soltar_a_vez_da_resposta(_da_vez(assunto, chave, self._prefeitura, None))

    def guardar(self, assunto: str, respostas: Mapping[str, dict]) -> None:
        for chave, resposta in respostas.items():
            try:
                self._deposito.guardar_resposta(_na_tabela(assunto, chave, self._prefeitura, None), _so_os_campos(assunto, resposta))
            except EntradaInvalida as erro:      # a busca já tem a resposta na mão, e não cai por não a guardar
                print(para_o_log(f"[respostas-guardadas] {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)


def _as_que_servem(assunto: str, novas: Mapping[str, Resposta]) -> dict[str, dict[str, Any]]:
    """Das respostas do modelo, as inteiras e no formato do assunto. A outra serve a quem perguntou, e não se guarda."""
    servem = {}
    for chave, r in novas.items():
        try:
            servem.update({chave: _so_os_campos(assunto, r.dados)} if r.inteira else {})
        except EntradaInvalida as erro:
            print(para_o_log(f"[respostas-guardadas] {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
    return servem


def perguntar_uma_vez(assunto: str, chaves: Sequence[str], perguntar: Callable[[list[str]], Mapping[str, Resposta]], guarda: Any,
                      lidas: Mapping[str, dict] | None = None, com_outra: Collection[str] = (), espera_s: float | None = None) -> dict[str, tuple[dict[str, Any], str]]:
    """{chave: (resposta, GUARDADA ou MODELO)}. `perguntar` recebe só as chaves sem resposta. `guarda` lê e guarda (as duas classes acima), ou é None quando não se sabe de quem é a
    pergunta. `lidas` são as que já vieram do banco noutra chamada, e `com_outra` as que outra pessoa estava perguntando nessa hora: com elas a porta não lê de novo. A que está com outra
    pessoa é esperada por `espera_s` (ESPERA_S sem ele), e a que não chega nesse tempo vai junto com as outras em `perguntar`."""
    regra(assunto)
    prontas, fim = dict(lidas or {}), time.monotonic() + (ESPERA_S if espera_s is None else espera_s)
    if lidas is None and guarda is not None:
        prontas, com_outra = guarda.ler(assunto, chaves)
    while com_outra and guarda is not None and guarda.espera and time.monotonic() < fim:
        chegaram, com_outra = guarda.ler(assunto, list(com_outra), max(DE_NOVO_S, fim - time.monotonic()))
        prontas.update(chegaram)
        if com_outra:
            time.sleep(DE_NOVO_S)
    faltam = [c for c in dict.fromkeys(chaves) if c not in prontas]
    servem: dict[str, dict[str, Any]] = {}
    try:
        novas = dict(perguntar(faltam)) if faltam else {}
        servem = _as_que_servem(assunto, novas)
        if servem and guarda is not None:
            guarda.guardar(assunto, servem)
    finally:                     # a que caiu ou veio cortada solta a vez: quem espera por ela pergunta na hora
        sem_resposta = [c for c in faltam if c not in servem and c not in com_outra]
        if sem_resposta and guarda is not None:
            guarda.soltar(assunto, sem_resposta)
    return {**{c: (r, GUARDADA) for c, r in prontas.items()}, **{c: (r.dados, MODELO) for c, r in novas.items()}}
