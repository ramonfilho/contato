"""A porta única da resposta guardada: toda pergunta à IA do sistema de compras passa por aqui, e a mesma pergunta não se paga duas vezes (Decisão 327, 27/12/2026).

Para que serve: Ramon, 27/12/2026: "coloca no sistema, não só nesse momento, mas em qualquer outro momento em que cache possa ajudar a construção dele, para evitar custos de IA e
dar respostas mais diretas e rápidas." Quem consome: a página Compras parecidas, a função dos outros órgãos, o leitor da noite, a pesquisa de preços, as obrigações da lei e a
escolha do item no Novo pedido.
A cópia das 23:50 (contato/lambdas/compras_copia.py) usa a guardar_os_nomes_prontos, que põe na tabela os nomes da coisa que vêm no pacote (contato/nomes_da_coisa.py), e a primeira
pessoa que digita a palavra não espera o modelo.
Como se prova: tests/test_respostas_guardadas.py, tests/test_precos_e_lei_na_porta.py e tests/test_toda_pergunta_tem_regra.py, que reprova a pergunta à IA que não está em NA_PORTA nem
em FORA_DA_PORTA.

Entrada: o assunto, o que a pessoa digitou, o que mais o modelo lê, e a versão da pergunta (a instrução inteira, o modelo e o jeito de perguntar).
O que acontece, em perguntar_uma_vez:
1- a chave é o resumo de tudo isso (chave_da_pergunta). Só caixa, espaço e o acento que falta se juntam (contato/mesmas_palavras.py). Trocou uma letra da instrução, a chave é outra.
2- o alcance entra na chave que vai à tabela, e quem o põe é a função do banco, pelo cadastro de quem pede: a tela não tem como ler a resposta de outra prefeitura.
3- achou e não venceu: devolve sem pagar, e a tela Custo de IA conta. Não achou: pergunta, e guarda só a resposta inteira. A cortada pelo tempo ou pelo teto nunca é guardada.
4- duas pessoas com a mesma pergunta ao mesmo tempo pagam uma vez. A segunda lê de novo por até ESPERA_S, até a resposta da primeira chegar, e sem ela pergunta por conta própria.
5- da resposta só se guardam os campos do assunto, cada um no formato dele. Texto da pessoa não é formato de nenhum, e o CPF sai antes. O trecho citado só se guarda quando está, palavra
   por palavra, na fonte que veio com a resposta.
   A pergunta que demora mais do que uma página (Regra.demora_s, as da lei) segura a vez e a espera por esse tempo.
6- a resposta que vale não é trocada por ninguém, a não ser quando a regra do assunto diz quando (Regra.vale e Regra.troca, só no item do pedido), e a que vale para todos os órgãos só o programa grava: o pedido que chega em nome de uma pessoa é recusado.
A pesquisa de preços lê e grava dentro da função do banco, junto com o preço, e por isso usa as peças da porta (ler, primeiras e a vez) no lugar de perguntar_uma_vez.
A falha da conta ou da guarda nunca derruba quem pergunta: ela desfaz só o passo dela, vai para o registro da função, e a pergunta segue.
Saída: a resposta e de onde ela veio (GUARDADA ou MODELO). A tabela é a resposta_guardada_do_modelo (mudança 0055). O usuário da função não apaga linha: a vencida é trocada quando a
pergunta volta, e a esquecida (esquecer) deixa de valer.
"""
from __future__ import annotations

import contextlib
import functools
import json
import re
import sys
import threading
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from contato.mesmas_palavras import chave_da_resposta, para_o_modelo
from contato.porta_do_cpf import para_o_log, resposta_sem_cpf, texto_sem_cpf

if TYPE_CHECKING:
    from contato import db      # a tela importa este arquivo, e o psycopg pesa na partida dela

TROCA_ANTES = 2                      # a rotina é uma por noite. A resposta do pacote é renovada dois dias antes de vencer, e a noite que falha não deixa ninguém esperando
MAXIMO_POR_VEZ = 20
TAMANHO_MAXIMO = 4000
CHAVE = re.compile(r"[0-9a-f]{64}")
COMPRA, PREFEITURA, TODOS = "só a compra", "a prefeitura toda", "todos os órgãos"
GUARDADA, MODELO = "guardada", "modelo"
ESPERA_S, DE_NOVO_S = 2.0, 0.25      # quem faz a pergunta que outra pessoa já está fazendo espera até 2 s pela resposta dela, e lê de novo a cada 0,25 s
VEZ_S = 20                           # a vez de quem pergunta acaba sozinha no tempo que a página espera: a chamada que caiu não segura ninguém depois disso
TRAVADA_MS = 2000                    # quanto a conta e a guarda esperam por uma tabela presa: depois disso a pergunta segue sem elas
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


def compras_de_cada_voto(v: Any) -> bool:
    """As chaves das compras que cada resposta do modelo citou, uma lista por resposta."""
    return isinstance(v, list) and all(isinstance(uma, list) and all(k is not None and compra_ou_nada(k) for k in uma) for uma in v)


def codigo(v: Any) -> bool:
    return isinstance(v, str) and re.fullmatch(r"[a-z0-9_]{0,60}", v) is not None


def texto_publico(v: Any) -> bool:
    """O trecho copiado de um documento que o órgão publicou. Só entra em assunto que nunca lê o que a pessoa digitou."""
    return isinstance(v, str)


def compras_publicas(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(c, dict) and "chave" in c for c in v)


def frase_do_modelo(ate: int) -> Callable[[Any], bool]:
    """O que o modelo escreveu com as palavras dele, até `ate` letras. Pode repetir o que a pessoa digitou, e por isso só entra em assunto da própria prefeitura, ou que só leu fatos."""
    return lambda v: isinstance(v, str) and len(v) <= ate


def itens_do_catalogo(ate: int, ao_menos: int = 0) -> Callable[[Any], bool]:
    """Itens do Catálogo Federal, cada um só pelo tipo e pelo código ("material:123")."""
    return lambda v: isinstance(v, list) and ao_menos <= len(v) <= ate and all(isinstance(i, str) and re.fullmatch(r"(material|servico):[1-9]\d{0,8}", i) for i in v)


def medida_do_item(v: Any) -> bool:
    """A medida que falta no pedido (contato/medida_que_falta.py): o rótulo e um item do Catálogo por medida."""
    return isinstance(v, dict) and set(v) == {"rotulo", "itens"} and isinstance(v["rotulo"], str) and 1 <= len(v["rotulo"]) <= 80 and itens_do_catalogo(8)(v["itens"])


def sim_ou_nao(v: Any) -> bool:
    return isinstance(v, bool)


def nomes(ate: int) -> Callable[[Any], bool]:
    """Até 3 nomes, cada um com até `ate` letras."""
    return lambda v: isinstance(v, list) and len(v) <= 3 and all(isinstance(n, str) and 0 < len(n) <= ate for n in v)


def tamanho_ou_nada(v: Any) -> bool:
    return v is None or isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def fatos_da_compra(v: Any) -> bool:
    return isinstance(v, dict) and all(codigo(f) and r in ("sim", "talvez") for f, r in v.items())


def obrigacoes_escolhidas(v: Any) -> bool:
    """[[o número da obrigação, vale ou depende, o motivo, a nota]]."""
    return isinstance(v, list) and all(isinstance(x, list) and len(x) == 4 and isinstance(x[0], int) and x[1] in ("vale", "depende") and frase_do_modelo(200)(x[2])
                                       and isinstance(x[3], (int, float)) for x in v)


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
    por_vez: int = MAXIMO_POR_VEZ                 # quantas chaves cabem em um pedido
    na_pergunta: int = 1                          # quantas delas vão em uma pergunta paga só: é o que a tela Custo de IA conta como respondida sem pagar
    tamanho: int = TAMANHO_MAXIMO                 # quantas letras a resposta guardada pode ter
    demora_s: float | None = None                 # quanto a pergunta pode levar, quando passa da espera de uma página: a vez dura isso, e quem faz a mesma pergunta espera isso
    vale: str = ""                                # o que mais a guardada (t) precisa para valer além do prazo, em SQL. Quando deixa de valer, ela some da leitura e dá lugar à nova
    troca: str = ""                               # quando a nova (EXCLUDED) toma o lugar da que ainda vale, em SQL
    citados: tuple[str, ...] = ()                 # os campos copiados de um texto publicado: só se guardam quando estão, palavra por palavra, em Resposta.fonte


_JUIZ, _PRECOS, _DECISOES = "contato/juiz_da_base_de_leitura.py", "contato/juiz_dos_precos.py", "contato/classificador_das_decisoes.py"
_DA_TELA, _RELACAO = "compras_parecidas", ("igual", "parecida", "nenhuma")
_LEI = "contato/leis_obrigacoes.py"
_DO_PAR = {"veredito": palavra_de("mesmo", "outra_unidade", "outro"), "cabem": tamanho_ou_nada, "porque": frase_do_modelo(400)}
_CHAVE_DO_PAR = "o texto e a unidade do item, a faixa da quantidade (1, 2 a 12, 13 a 999, 1.000 ou mais), e o texto e a unidade da compra comparada"

_ITEM = "contato/escolha_do_item.py"
_PRIMEIRO_ITEM = "COALESCE(t.resposta->'resposta', t.resposta)->'itens'->>0"      # a linha que o lote 36 guardou não tem o assunto em volta, e a do texto que falta pensar não tem item

NA_PORTA: dict[str, Regra] = {
    # o item do Catálogo Federal de cada linha do Novo pedido (contato/item_ja_escolhido.py). A pensada antes, no Mac, toma o lugar da que foi pensada na hora
    "item_do_pedido": Regra(
        "os itens do Catálogo Federal em ordem, os que ficam à vista e a medida que falta, só pelo tipo e pelo código",
        "o texto do pedido, com as escritas da mesma coisa juntas, sem os finalistas, porque a contagem deles muda toda noite", "180 dias, ou quando o primeiro item sai do Catálogo", PREFEITURA,
        (f"{_ITEM}:NA_HORA", f"{_ITEM}:corpo_na_hora", f"{_ITEM}:_NaHora"), 180,
        {"grau": lambda v: type(v) is int and v in (1, 2), "itens": itens_do_catalogo(10, 1), "a_vista": itens_do_catalogo(3), "medida": medida_do_item}, "escolha_do_item",
        vale=f"EXISTS (SELECT 1 FROM item_do_catalogo_federal c WHERE c.situacao = 'ativo' AND c.tipo = split_part({_PRIMEIRO_ITEM}, ':', 1) AND c.codigo = split_part({_PRIMEIRO_ITEM}, ':', 2)::int)",
        troca="(EXCLUDED.resposta->'resposta'->>'grau')::int = 2"),
    "compra_parecida": Regra(
        "a chave da compra igual ou da parecida, e os votos", "o texto do pedido e a lista das compras que o modelo lê", "30 dias, ou quando a lista muda", PREFEITURA,
        (f"{_JUIZ}:SISTEMA_COM_PARECIDA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar", f"{_JUIZ}:_responder"), 30, {"escolha": compra_ou_nada, "parecida": compra_ou_nada, "votos": votos}, _DA_TELA),
    "iguais_de_contagem": Regra(
        "as chaves das compras que cada resposta chamou de iguais e de parecidas", "o texto do pedido e a lista das compras que o modelo lê", "30 dias, ou quando a lista muda", PREFEITURA,
        (f"{_JUIZ}:SISTEMA_DE_CONTAGEM", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar", f"{_JUIZ}:_responder"), 30, {"iguais": compras_de_cada_voto, "parecidas": compras_de_cada_voto}, _DA_TELA),
    # os nomes que guiam a busca em Contagem e nos outros órgãos. Os das palavras que Contagem já comprou vêm prontos no pacote (guardar_os_nomes_prontos)
    "nomes_da_coisa": Regra(
        "até 3 nomes e o da compra mais comum", "o texto do pedido", "180 dias", PREFEITURA, (f"{_JUIZ}:SISTEMA_DOS_NOMES", f"{_JUIZ}:nomes_da_coisa", f"{_JUIZ}:chamar", f"{_JUIZ}:_responder"), 180,
        {"nomes": nomes(120), "comum": lambda v: v is None or nomes(120)([v])}, _DA_TELA),
    "relacao": Regra(
        "igual, parecida ou nenhuma, e se as duas respostas do modelo discordaram", "o texto do pedido e o objeto da compra", "30 dias", PREFEITURA, (f"{_JUIZ}:SISTEMA_COM_PARECIDA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar", f"{_JUIZ}:_responder"), 30,
        {"relacao": palavra_de(*_RELACAO), "duvida": sim_ou_nao}, _DA_TELA),
    "compra_de_fora": Regra(
        "as compras publicadas que servem ao pedido, sem a frase do modelo", "o texto do pedido, o documento, a forma, o índice do dia, o programa no ar e os nomes que não vieram do modelo",
        "1 dia, porque a lista das compras do país é refeita toda noite", PREFEITURA, (f"{_JUIZ}:SISTEMA_DE_FORA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar", f"{_JUIZ}:_responder"), 1,
        {"compras": compras_publicas, "reserva": compras_publicas, "recusadas_pelo_juiz": compras_publicas, "situacao": palavra_de("encontradas", "nenhuma"), "motivo": texto_publico,
         "regra_da_forma": lambda v: isinstance(v, dict)}, "compras_de_outros_orgaos"),
    "decisao_do_tribunal": Regra(
        "o grupo, a causa e o trecho da decisão publicada", "o texto que o tribunal publicou", "não vence: a decisão publicada não muda", TODOS,
        (f"{_DECISOES}:SISTEMA", f"{_DECISOES}:pedido", f"{_DECISOES}:chama", f"{_DECISOES}:_responder"), None, {"grupo": codigo, "causa_id": codigo, "trecho": texto_publico}, "leitura_da_noite",
        citados=("trecho",)),
    # a pesquisa de preços (contato/pesquisa_de_precos.py): a primeira resposta vale sempre, e a mesma compra com a mesma base dá o mesmo valor
    "tipo_do_item": Regra(
        "se o item é só desta compra, do que o tamanho depende, e até 3 nomes dele", "o texto, a unidade e a faixa da quantidade (1, 2 a 12, 13 a 999, 1.000 ou mais)",
        "não vence: a mesma compra tem de dar o mesmo valor", PREFEITURA, (f"{_PRECOS}:SISTEMA_DO_ITEM", f"{_PRECOS}:_perguntar"), None,
        {"so_deste_contrato": sim_ou_nao, "depende_de": frase_do_modelo(1000), "nomes": nomes(80)}, "pesquisa_de_precos"),
    "par_de_precos": Regra(
        "o veredito, quanto cabe na embalagem e o motivo", _CHAVE_DO_PAR, "não vence: os dois textos não mudam", PREFEITURA, (f"{_PRECOS}:SISTEMA_DAS_COMPRAS", f"{_PRECOS}:_perguntar"), None,
        _DO_PAR, "pesquisa_de_precos", por_vez=100, na_pergunta=20),
    "par_de_precos_pensando": Regra(
        "o veredito, quanto cabe na embalagem e o motivo, da segunda vez, em que o modelo pensa antes", _CHAVE_DO_PAR, "não vence: os dois textos não mudam", PREFEITURA,
        (f"{_PRECOS}:SISTEMA_DAS_COMPRAS", f"{_PRECOS}:_perguntar"), None, _DO_PAR, "pesquisa_de_precos", por_vez=100, na_pergunta=20),
    # o que a lei obriga na compra (contato/leis_obrigacoes.py). Quem relê a lei troca a impressão digital do artigo, e com ela a chave
    "fatos_da_compra": Regra(
        "os fatos com sim ou talvez, e o resumo da compra em três campos, sem quantidade, marca nem nome", "o texto do pedido e a instrução, com as 25 perguntas",
        "180 dias, ou quando uma das perguntas muda", PREFEITURA, (f"{_LEI}:INSTRUCAO_DOS_FATOS",), 180,
        {"objeto": frase_do_modelo(160), "jeito": frase_do_modelo(80), "uso": frase_do_modelo(160), "fatos": fatos_da_compra}, "obrigacoes_da_lei", demora_s=60),
    "obrigacoes_da_compra": Regra(
        "o número de cada obrigação escolhida, se ela vale ou depende, o motivo e a nota", "os fatos com as perguntas deles, o resumo, e cada obrigação aberta com a impressão digital do artigo",
        "180 dias, ou quando uma pergunta ou um dos artigos muda", TODOS, (f"{_LEI}:INSTRUCAO_DO_FILTRO", f"{_LEI}:INSTRUCAO_DA_ESCOLHA"), 180, {"escolha": obrigacoes_escolhidas},
        "obrigacoes_da_lei", tamanho=60_000, demora_s=120),      # o filtro e a escolha, um depois do outro, cada um em até um minuto
}

_NA_COMPRA = "não vence: fica nas tabelas da compra e some com ela"
_MANDA = "contato/tela_do_piloto.py:perguntar_ao_modelo"
_NO_MAC = "só o programa do Mac a faz (scripts/pensa_os_itens.py), pela assinatura, e o que ela ajudou a escolher fica guardado em item_do_pedido"
_442 = "com o agente do Complete o pedido: a resposta já fica nas tabelas da compra, e só a compra nova com os mesmos itens pagaria de novo"
_437 = "com os agentes do redator: a parte pronta já fica na compra, e a pergunta leva os fatos só dela"
_441 = "com o agente do edital: o documento pronto já fica na compra"


def _fora(guarda: str, chave: str, vence: str, alcance: str, motivo: str, *onde: str, dias: int | None = None) -> Regra:
    return Regra(guarda, chave, vence, alcance, onde, dias, motivo=motivo)


FORA_DA_PORTA: dict[str, Regra] = {
    "nomes_do_catalogo": _fora("os nomes do Catálogo Federal", "o texto do pedido", "180 dias", PREFEITURA, _NO_MAC, f"{_ITEM}:NOMES", f"{_ITEM}:_corpo", dias=180),
    "item_pensado_antes": _fora("os itens em ordem", "o texto do pedido, sem os finalistas", "180 dias, ou quando o primeiro item sai do Catálogo", PREFEITURA, _NO_MAC,
                                f"{_ITEM}:ESCOLHA", f"{_ITEM}:CONFERENCIA", f"{_ITEM}:_corpo", dias=180),
    "linha_do_plano": _fora("a linha do plano anual", "a compra e os itens dela", _NA_COMPRA, COMPRA, _442, "contato/complemento_do_pedido.py", _MANDA),
    "dotacao": _fora("a dotação", "a compra e a secretaria", _NA_COMPRA, COMPRA, _442, "contato/complemento_do_pedido.py", _MANDA),
    "motivo_da_compra": _fora("o motivo escrito", "a compra e os itens dela", _NA_COMPRA, COMPRA, _442, "contato/complemento_do_pedido.py", _MANDA),
    "medidas_do_preco": _fora("as medidas que formam o preço", "o objeto e a versão das normas", "90 dias, porque norma muda", PREFEITURA, _442, "contato/medidas_do_preco.py", _MANDA, dias=90),
    "valores_das_medidas": _fora("o valor que mais órgãos usam", "o objeto, as medidas e a versão das normas", "90 dias, porque norma muda", PREFEITURA, _442, "contato/medidas_do_preco.py", _MANDA, dias=90),
    **{nome: _fora(guarda, "a compra, a parte e os fatos dela", _NA_COMPRA, COMPRA, _437, "contato/redator.py") for nome, guarda in (
        ("ficha_da_compra", "a ficha"), ("partes_dificeis", "a parte escrita"), ("partes_leves", "a parte escrita"), ("leitura_das_partes", "as frases a corrigir"),
        ("correcao_da_parte", "a frase corrigida"), ("exigencia_que_faltou", "a frase nova"), ("leitura_do_fim", "as dúvidas do documento"))},
    "onde_o_termo_diz": _fora("onde o termo diz cada coisa", "a compra e o termo aprovado", _NA_COMPRA, COMPRA, _441, "contato/edital.py"),
    # as duas abaixo não estavam nas 25 do desenho: o teste que lê o código as achou
    "escolha_do_redator": _fora("a chave da compra igual", "o texto do pedido e a lista das compras", "30 dias", PREFEITURA,
                                "só a operação direta base_de_leitura.buscar a faz, e nenhuma página a chama", f"{_JUIZ}:SISTEMA", f"{_JUIZ}:corpo", f"{_JUIZ}:chamar", f"{_JUIZ}:_responder", dias=30),
    "linha_do_plano_pela_leitura": _fora("o veredito da linha do plano", "a linha e os candidatos", "não vence: vira a ligação gravada da linha", PREFEITURA,
                                         "nada no ar a chama: a função que a faz só roda nos testes", "contato/leitura_da_ligacao.py"),
    "leitura_do_artigo": _fora("o que o artigo obriga em uma compra, com o trecho literal", "a norma, o artigo e a impressão digital do texto", "quando o artigo muda", TODOS,
                               "a leitura já fica na tabela obrigacao_da_lei, e só o artigo que mudou volta à fila", "contato/leis_leitura.py:INSTRUCAO"),
    "prova_da_chave": _fora("nada: a chamada mínima só prova que a chave do modelo vale de dentro da função", "nenhuma", "na hora", TODOS, "a resposta guardada não provaria nada",
                            "contato/lambdas/redator.py:_pronto"),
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


def da_vez(assunto: str, chave: Any, prefeitura: Any, compra: Any) -> str:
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


def _ate_o_maximo(assunto: str, chaves: Any, tipo: type = list) -> None:
    if not isinstance(chaves, tipo) or not 1 <= len(chaves) <= regra(assunto).por_vez:
        raise EntradaInvalida(f"{assunto} recebe de 1 a {regra(assunto).por_vez} chaves por vez, em {'uma lista' if tipo is list else '{chave: resposta}'}")


@contextlib.contextmanager
def _sem_derrubar(con: db.Conexao, passo: str) -> Iterator[None]:
    """A falha da conta ou da guarda desfaz só o passo dela e vai para o registro da função. Quem perguntou segue, e o pior que acontece é pagar de novo."""
    import psycopg      # só quem está dentro da função do banco chega aqui
    de_fora = con.in_transaction
    try:
        with con.transaction():
            if not de_fora:          # dentro da transação de outro, o prazo ficaria valendo para o que ele ainda vai gravar
                con.execute(f"SET LOCAL lock_timeout = {TRAVADA_MS}")
            yield
    except psycopg.Error as erro:
        print(para_o_log(f"[respostas-guardadas] {passo}: {type(erro).__name__}: {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)


def ler(con: db.Conexao, assunto: str, chaves: Any, *, prefeitura: int | None = None, compra: int | None = None, conta: bool = True) -> dict[str, dict]:
    """{chave: resposta} das que estão guardadas e ainda valem para quem pede, contadas na tela Custo de IA como respondidas sem pagar. `conta` é falso em quem só confere a que vale."""
    _ate_o_maximo(assunto, chaves)
    qual, linhas = regra(assunto), {_na_tabela(assunto, c, prefeitura, compra): c for c in chaves}
    achadas: list[Any] = []
    with _sem_derrubar(con, "ler"):
        achadas = con.execute("SELECT t.chave, COALESCE(t.resposta->'resposta', t.resposta) AS resposta FROM resposta_guardada_do_modelo t "
                              f"WHERE t.chave = ANY(%s) AND t.guardada_em > {_LIMITE}{qual.vale and ' AND ' + qual.vale}", (list(linhas), qual.dias, qual.dias)).fetchall()
    if achadas and conta:
        with _sem_derrubar(con, "contar"):
            contar(con, assunto, -(-len(achadas) // qual.na_pergunta))
    return {linhas[l["chave"]]: l["resposta"] for l in achadas}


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
    _ate_o_maximo(assunto, respostas, dict)
    qual, linhas = regra(assunto), {}
    for chave, resposta in respostas.items():
        texto = json.dumps({"assunto": assunto, "resposta": _so_os_campos(assunto, resposta)}, ensure_ascii=False)
        if len(texto) > qual.tamanho:
            raise EntradaInvalida("resposta comprida demais")
        linhas[_na_tabela(assunto, chave, prefeitura, compra)] = texto
    with con.transaction():
        guardadas = con.execute(
            "INSERT INTO resposta_guardada_do_modelo AS t (chave, resposta) SELECT n.c, n.r::jsonb FROM unnest(%s::text[], %s::text[]) AS n(c, r) ORDER BY n.c "
            f"ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() WHERE t.guardada_em <= {_LIMITE}{qual.vale and ' OR NOT ' + qual.vale}{qual.troca and ' OR ' + qual.troca}",
            (list(linhas), list(linhas.values()), qual.dias, qual.dias)).rowcount
        soltar(con, assunto, list(respostas), prefeitura=prefeitura, compra=compra)
    return {"guardadas": guardadas}


def anotar_a_que_falta(con: db.Conexao, assunto: str, chave: Any, nota: dict[str, Any], *, prefeitura: int) -> int:
    """A pergunta que acabou sem resposta inteira, para o programa que a faz depois sem prazo. Ela não toma o lugar de nada, nunca é lida como resposta, e sai quando a resposta chega.
    Só serve ao assunto que tem `vale`, porque é ele que não deixa a nota passar por resposta."""
    if not regra(assunto).vale:
        raise EntradaInvalida(f"{assunto} nao tem lista do que falta responder")
    return con.execute("INSERT INTO resposta_guardada_do_modelo (chave, resposta) VALUES (%s, %s) ON CONFLICT (chave) DO NOTHING",
                       (_na_tabela(assunto, chave, prefeitura, None), json.dumps({**nota, "prefeitura": prefeitura}, ensure_ascii=False))).rowcount


def guardar_os_nomes_prontos(con: db.Conexao) -> dict[str, int]:
    """Põe na tabela, para cada prefeitura, os nomes da coisa que vêm no pacote. A resposta que já está nela e ainda vale fica como está, e a que está para vencer é renovada:
    {"no_pacote", "guardadas"}."""
    from contato import nomes_da_coisa      # só na função do banco: a tela importa este arquivo, e ele traz o banco junto
    assunto, prontas = "nomes_da_coisa", nomes_da_coisa.respostas_prontas()
    textos = {chave: json.dumps({"assunto": assunto, "resposta": _so_os_campos(assunto, r)}, ensure_ascii=False) for chave, r in prontas.items()}
    guardadas = 0
    with con.transaction():      # quem lê é a carga: a regra de acesso por linha esconde as prefeituras de quem não diz de onde é, e a rotina não gravaria nada
        con.execute("SELECT set_config('app.papel', 'carga', true)")
        prefeituras = con.execute("SELECT id FROM prefeitura ORDER BY id").fetchall()
    for l in prefeituras:
        linhas = {_na_tabela(assunto, chave, l["id"], None): texto for chave, texto in textos.items()}
        guardadas += con.execute(
            "INSERT INTO resposta_guardada_do_modelo AS t (chave, resposta) SELECT n.c, n.r::jsonb FROM unnest(%s::text[], %s::text[]) AS n(c, r) ORDER BY n.c ON CONFLICT (chave) DO UPDATE SET "
            "resposta = EXCLUDED.resposta, guardada_em = now() WHERE t.guardada_em <= now() - make_interval(days => %s::int)",
            (list(linhas), list(linhas.values()), regra(assunto).dias - TROCA_ANTES)).rowcount
    return {"no_pacote": len(prontas), "guardadas": guardadas}


def primeiras(con: db.Conexao, assunto: str, respostas: Mapping[str, dict], *, prefeitura: int | None = None, compra: int | None = None) -> dict[str, dict]:
    """A resposta que vale para cada chave, que é sempre a primeira que chegou: guarda as que faltam e lê de volta. É o que faz a pesquisa de preços dar o mesmo valor para a mesma compra
    com a mesma base (contato/pesquisa_de_precos.py). A que não está no formato do assunto serve a quem perguntou, volta como veio e não se guarda."""
    servem = _as_que_servem(assunto, {c: Resposta(r) for c, r in respostas.items()})
    if not servem:
        return dict(respostas)
    with _sem_derrubar(con, "guardar"):
        guardar(con, assunto, servem, prefeitura=prefeitura, compra=compra)
    return {**respostas, **ler(con, assunto, list(servem), prefeitura=prefeitura, compra=compra, conta=False)}


def pegar_a_vez(con: db.Conexao, chaves: list[str], quem: str, segundos: float) -> set[str]:
    """As perguntas que esta chamada pode fazer ao modelo. A que outra chamada já está fazendo não vem, até ela soltar ou o prazo dela acabar: a mesma pergunta não se paga duas vezes."""
    minhas = set(chaves)         # sem a guarda, quem chama pergunta todas
    if chaves:
        with _sem_derrubar(con, "pegar a vez"):
            minhas = {l["chave"] for l in con.execute(
        "INSERT INTO resposta_guardada_do_modelo AS t (chave, resposta) SELECT c, jsonb_build_object('quem', %s::text, 'ate', extract(epoch FROM now()) + %s) FROM unnest(%s::text[]) AS c "
        "ORDER BY c ON CONFLICT (chave) DO UPDATE SET resposta = EXCLUDED.resposta, guardada_em = now() WHERE (t.resposta->>'ate')::float8 < extract(epoch FROM now()) RETURNING chave",
        (quem, segundos, chaves)).fetchall()}
    return minhas


def soltar_a_vez(con: db.Conexao, quem: str, chaves: Any) -> int:
    if not isinstance(chaves, list) or not all(isinstance(c, str) and CHAVE.fullmatch(c) for c in chaves):
        raise EntradaInvalida("a vez se solta pela lista das chaves dela")
    # as linhas são presas na mesma ordem de pegar_a_vez: quem solta e quem relê ao mesmo tempo não se travam
    soltas = 0
    with _sem_derrubar(con, "soltar a vez"):
        soltas = con.execute("UPDATE resposta_guardada_do_modelo SET resposta = jsonb_build_object('quem', '', 'ate', 0) WHERE chave IN (SELECT chave FROM resposta_guardada_do_modelo "
                             "WHERE chave = ANY(%s) AND resposta->>'quem' = %s ORDER BY chave FOR UPDATE)", (chaves, quem)).rowcount
    return soltas


def ler_ou_pegar_a_vez(con: db.Conexao, assunto: str, chaves: Any, *, prefeitura: int | None = None, compra: int | None = None) -> tuple[dict[str, dict], list[str]]:
    """As guardadas, e as chaves que outra pessoa está perguntando agora. As que faltam nas duas ficam com quem chama por VEZ_S (ou pela demora_s do assunto), e a mesma pergunta feita nesse tempo espera por elas."""
    prontas = ler(con, assunto, chaves, prefeitura=prefeitura, compra=compra)
    if regra(assunto).alcance == TODOS and prefeitura is not None:       # a pessoa lê o que vale para todos, e não grava nem a vez
        return prontas, []
    vezes = {da_vez(assunto, c, prefeitura, compra): c for c in chaves if c not in prontas}
    minhas = pegar_a_vez(con, list(vezes), assunto, regra(assunto).demora_s or VEZ_S)
    if minhas:                   # a resposta da outra pessoa pode ter chegado entre a leitura e a vez que ela soltou
        prontas.update(ler(con, assunto, [vezes[vez] for vez in minhas], prefeitura=prefeitura, compra=compra))
    return prontas, [c for vez, c in vezes.items() if vez not in minhas]


def soltar(con: db.Conexao, assunto: str, chaves: Any, *, prefeitura: int | None = None, compra: int | None = None) -> dict[str, int]:
    """A pergunta acabou, com resposta ou sem: a próxima pessoa não espera por ela."""
    _so_o_programa(assunto, prefeitura)
    _ate_o_maximo(assunto, chaves)
    return {"soltas": soltar_a_vez(con, assunto, [da_vez(assunto, c, prefeitura, compra) for c in chaves])}


def esquecer(con: db.Conexao, assunto: str) -> dict[str, int]:
    """A resposta errada deixa de valer: todas as do assunto são perguntadas de novo."""
    regra(assunto)
    return {"esquecidas": con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = 'epoch' WHERE resposta->>'assunto' = %s AND guardada_em > 'epoch'", (assunto,)).rowcount}


# ---------- a porta

@dataclass(frozen=True)
class Resposta:
    dados: dict[str, Any]
    inteira: bool = True       # False: cortada pelo tempo ou pelo teto, ou com menos votos do que a pergunta pede. Serve a quem perguntou, e não se guarda
    fonte: str = ""            # o texto publicado de onde saem os campos citados do assunto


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


class NumaChamadaSo:
    """A guarda de várias perguntas do mesmo assunto feitas ao mesmo tempo: o que elas guardam e soltam vai ao banco em uma chamada só (`mandar`), antes de a página voltar. A resposta
    que chega depois disso vai sozinha."""

    def __init__(self, guarda: Any, assunto: str) -> None:
        self._guarda, self._assunto, self.espera, self._trava = guarda, assunto, guarda.espera, threading.Lock()
        self._novas: dict[str, dict] = {}
        self._soltas: list[str] = []
        self._mandou = False

    def ler(self, assunto: str, chaves: Sequence[str], ate_s: float | None = None) -> tuple[dict[str, dict], list[str]]:
        return self._guarda.ler(assunto, chaves, ate_s)

    def guardar(self, assunto: str, respostas: Mapping[str, dict]) -> None:
        with self._trava:
            if not self._mandou:
                self._novas.update(respostas)
                return
        self._guarda.guardar(assunto, respostas)

    def soltar(self, assunto: str, chaves: Sequence[str]) -> None:
        with self._trava:
            if not self._mandou:
                self._soltas += chaves
                return
        self._guarda.soltar(assunto, chaves)

    def mandar(self, da_vez: Collection[str] = ()) -> None:
        """Guarda as que chegaram e solta a vez das que não chegaram. `da_vez` são as que esta página ficou de perguntar: sem soltar, o pedido seguinte dela esperaria por quem já parou."""
        with self._trava:
            self._mandou, novas = True, self._novas
            soltas = [c for c in dict.fromkeys([*self._soltas, *da_vez]) if c not in novas]
        if novas:
            self._guarda.guardar(self._assunto, novas)
        if soltas:
            self._guarda.soltar(self._assunto, soltas)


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
            vez = self._deposito.pegar_a_vez_da_resposta(da_vez(assunto, c, self._prefeitura, None), VEZ_S) if r is None else ""
            if vez == "tomada":        # a resposta da outra pessoa pode ter chegado entre a leitura e a vez que ela soltou
                r = self._deposito.resposta(onde)
            elif r is None and not vez:
                com_outra.append(c)
            achadas.update({} if r is None else {c: r})
        return achadas, com_outra

    def soltar(self, assunto: str, chaves: Sequence[str]) -> None:
        for chave in chaves:
            self._deposito.soltar_a_vez_da_resposta(da_vez(assunto, chave, self._prefeitura, None))

    def guardar(self, assunto: str, respostas: Mapping[str, dict]) -> None:
        for chave, resposta in respostas.items():
            try:
                self._deposito.guardar_resposta(_na_tabela(assunto, chave, self._prefeitura, None), _so_os_campos(assunto, resposta))
            except EntradaInvalida as erro:      # a busca já tem a resposta na mão, e não cai por não a guardar
                print(para_o_log(f"[respostas-guardadas] {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)


def _as_que_servem(assunto: str, novas: Mapping[str, Resposta]) -> dict[str, dict[str, Any]]:
    """Das respostas do modelo, as inteiras, no formato do assunto e com o trecho citado na fonte. A outra serve a quem perguntou, e não se guarda."""
    servem, citados = {}, regra(assunto).citados
    for chave, r in novas.items():
        try:
            if r.inteira and any(str(r.dados.get(c) or "") not in r.fonte for c in citados):
                raise EntradaInvalida(f"{assunto} nao guarda trecho que nao esta na fonte, palavra por palavra")
            servem.update({chave: _so_os_campos(assunto, r.dados)} if r.inteira else {})
        except EntradaInvalida as erro:
            print(para_o_log(f"[respostas-guardadas] {para_o_log(erro)[:200]}"), file=sys.stderr, flush=True)
    return servem


def perguntar_uma_vez(assunto: str, chaves: Sequence[str], perguntar: Callable[[list[str]], Mapping[str, Resposta]], guarda: Any,
                      lidas: Mapping[str, dict] | None = None, com_outra: Collection[str] = (), espera_s: float | None = None) -> dict[str, tuple[dict[str, Any], str]]:
    """{chave: (resposta, GUARDADA ou MODELO)}. `perguntar` recebe só as chaves sem resposta. `guarda` lê e guarda (as duas classes acima), ou é None quando não se sabe de quem é a
    pergunta. `lidas` são as que já vieram do banco noutra chamada, e `com_outra` as que outra pessoa estava perguntando nessa hora: com elas a porta não lê de novo. A que está com outra
    pessoa é esperada por `espera_s` (sem ele, a demora_s do assunto ou ESPERA_S), e a que não chega nesse tempo vai junto com as outras em `perguntar`."""
    espera = (regra(assunto).demora_s or ESPERA_S) if espera_s is None else espera_s
    prontas, fim, de_novo = dict(lidas or {}), time.monotonic() + espera, max(DE_NOVO_S, espera / 120)      # quem espera um minuto lê de novo a cada meio segundo
    if lidas is None and guarda is not None:
        prontas, com_outra = guarda.ler(assunto, chaves)
    while com_outra and guarda is not None and guarda.espera and time.monotonic() < fim:
        chegaram, com_outra = guarda.ler(assunto, list(com_outra), max(DE_NOVO_S, fim - time.monotonic()))
        prontas.update(chegaram)
        if com_outra:
            time.sleep(de_novo)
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
