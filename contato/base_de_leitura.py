"""A base de leitura do redator (item 0.1.4 do fluxo da compra, 19/12/2026).

Para que serve: antes de escrever o estudo técnico (passo 3), o termo de referência (passo 5) ou o edital (passo 8) de uma compra nova,
a IA da redação lê os trechos dos documentos das compras parecidas que Contagem já fez. Esta é a operação que escolhe esses trechos e diz
quando Contagem não tem compra parecida (o único caso em que outro município pode ser buscado, numa etapa que ainda não existe).
O que consome: compra_publicada_do_orgao (o objeto de cada compra), documento_da_compra (com a esfera do órgão, migração 0024),
parte_do_documento_da_compra (as partes de cada documento, migração 0022), texto_do_documento_da_compra (o texto inteiro de cada
documento, migração 0013, só para o peso das palavras) e orgao_do_cliente (a lista de órgãos do cliente).
Quem usa: a redação dos passos 3, 5 e 8, pela operação base_de_leitura.buscar da função do banco (contato/lambdas/compras_banco.py).
Como se prova: tests/test_base_de_leitura.py, e a prova com objetos reais em scripts/prova_da_base_de_leitura.py, com os gabaritos escritos
antes em scripts/gabarito_da_base_de_leitura.py e scripts/gabarito_do_sinal_da_base_de_leitura.py.

Entrada: o usuário que o login devolveu, o tipo do documento que vai ser escrito (estudo_tecnico, termo_de_referencia ou edital), o objeto
da compra nova e, se quiser, o limite de trechos.
Processamento:
1- Recusa o usuário que não está no cadastro, como as outras operações.
2- As palavras do objeto passam pela mesma normalização da busca da tela (normaliza_busca, da migração 0013, e o dicionário português do
   Postgres), e o mesmo vale para o objeto de cada compra e para o texto de cada página. Palavra com algarismo (número solto, número de
   processo como 243/2025, CEP como 32.115-240, medida como 500g) e palavra de menos de três letras ficam de fora. Do objeto novo sai
   também o endereço: o que vem depois de rua, avenida, av, alameda, travessa, rodovia, bairro, cep ou endereço, até a primeira
   pontuação (MARCADOR_DE_ENDERECO, 9 marcadores e nenhum nome de rua). Nome de rua e de bairro pesava como palavra rara de assunto
   ("zarife" 6,65, "amendoeiras" 5,56) e escondia a compra parecida. Objeto novo que é só endereço fica com as palavras inteiras.
3- Cada palavra do objeto novo ganha um peso pela raridade entre os documentos inteiros das compras de Contagem que estão na base (o
   IDF): ln((N + 1) / (df + 0,5)), onde N é o número desses documentos com texto e df quantos deles têm a palavra. Com os 387 documentos
   da cópia local, "contratação" (em 369) pesa 0,05, "limpeza" (em 143) pesa 0,99, "esgoto" (em 51) pesa 2,02 e "chafariz" (em 1)
   pesa 5,56. Até 19/12/2026 o peso vinha da raridade entre os objetos das compras, e aí "limpeza", "preventiva" e "fonte", que são
   raras nos objetos e comuns nos documentos, pesavam como palavra de assunto: o pedido de desentupimento em paráfrase deu 0,35 com o
   transporte escolar, cujo objeto de 68 palavras fala de limpeza e manutenção preventiva. Sem nenhum documento de Contagem com texto,
   o peso volta a ser o dos objetos.
4- A semelhança de uma compra é a cobertura ponderada: a soma dos pesos das palavras do objeto novo que o objeto da compra também tem,
   dividida pela soma dos pesos de todas as palavras do objeto novo. Vai de 0 (nenhuma palavra em comum) a 1 (todas as palavras do objeto
   novo estão no objeto da compra). Na semelhança da compra, a palavra em comum só pelo radical (nenhuma forma da palavra do pedido,
   sem acento e no singular, aparece no objeto: "usina" e "usinado" viram o mesmo "usin") conta só FRACAO_DO_SO_RADICAL (0,5) do peso.
   A semelhança de uma página é a mesma conta, com as palavras da página no lugar do objeto da compra e sem a regra do radical.
5- Material de Contagem é o documento de compra de órgão que está na lista do cliente (orgao_do_cliente, situação incluido) e cuja esfera
   é municipal. O resto (estadual, federal, distrital ou sem esfera conhecida) sai em outra lista, com a esfera de cada trecho escrita, e
   nunca conta para o sinal. Na lista de outra esfera só entra a compra que tem parte segura do tipo pedido: o contrato de outro órgão
   (chave com -2-) e a compra de fora sem o documento que vai ser escrito não aparecem.
6- O sinal: Contagem tem compra parecida quando a compra de Contagem mais parecida tem semelhança igual ou maior que
   LIMIAR_DE_COMPRA_PARECIDA (0,300). O limiar foi calibrado nas compras reais rotuladas à mão, cada uma no texto do portal e numa
   paráfrase de servidor, e congelado antes da prova (scripts/prova_da_base_de_leitura.py, etapa calibrar_sinal). Era 0,331 até
   20/12/2026, e a base sem a TransCon e a FUNEC (32 compras, 64 formas) deu 0,300, com 55 acertos (etapa provar_radical).
7- Os trechos vêm só das compras parecidas (as de Contagem com semelhança no limiar ou acima), em ordem de semelhança da compra, e só das
   partes vigentes, de separação segura e do tipo pedido. Cada página dessas partes é um trecho, e dentro da compra as páginas vão pela
   semelhança com o objeto e depois pela ordem do documento. Parte duvidosa ou não identificada nunca entra, e cada compra diz quantas
   ficaram de fora.
8- Texto repetido (o mesmo edital publicado em duas compras, ou duas vezes na mesma compra) vira um texto só. Duas partes são o mesmo
   texto quando as sequências de cinco palavras que as duas têm coincidem em 90% ou mais (uma amostra fixa de 1 em 8 sequências, para a
   conta caber em uma chamada). A parte repetida não vira trecho: a origem dela entra em `repetido_em` do trecho que ficou, e a compra
   cujas partes do tipo são todas repetidas sai da lista e entra em `mesmo_texto_em` da compra que ficou.
9- A busca por sentido (22/12/2026, Decisão 91): quem chama pode mandar o vetor de sentido do objeto (vetor_do_pedido, calculado fora
   da rede privada pelo modelo aberto da Decisão 118, contato/vetor_de_sentido.py). Cada compra com vetor guardado (vetor_de_sentido_da_compra, migração
   0038) ganha a semelhança de sentido, o cosseno entre os dois vetores. Com LIMIAR_DE_SENTIDO calibrado, a compra é parecida quando as
   palavras passam de LIMIAR_DE_COMPRA_PARECIDA ou o sentido passa de LIMIAR_DE_SENTIDO, e a ordem das compras passa a ser a do sentido.
   Enquanto o limiar é None, o sentido só sai na resposta (sinal.sentido, e "sentido" em cada compra e em cada trecho).
10- O segundo passo, o juiz (22/12/2026, Decisão 110): quem chama pode pedir as candidatas do juiz (candidatas_do_juiz) e depois mandar
   a escolha dele (escolha_do_juiz). As candidatas são as CANDIDATAS_DO_JUIZ (10) compras de Contagem mais perto do pedido: sem vetor,
   as 10 primeiras pelas palavras. Com vetor, as PELAS_PALAVRAS_DO_JUIZ (3) primeiras pelas palavras e o resto pela nota de sentido (a
   compra sem vetor vem depois das que têm, pelas palavras), listadas por essa nota. Desde 24/12/2026 a nota desconta a
   parte que é igual em todo texto (contato/vetor_de_sentido.py, Comparador). O cosseno cru, que ordenava antes, continua na resposta como
   `sentido`. O objeto de cada uma vai cortado em CORTE_DO_OBJETO_DO_JUIZ (400) caracteres. Quem lê as candidatas e escolhe é o modelo barato, fora da rede privada (contato/juiz_da_base_de_leitura.py, pela
   tela). A escolha manda no sinal: "nenhuma" deixa Contagem sem compra parecida, e a chave de uma candidata põe essa compra como a mais
   parecida e a primeira da leitura, seguida das outras que passaram do limiar das palavras.
   As 10 candidatas são compras distintas (conserto de 22/12/2026, depois da prova cega no ar): a republicação no portal entra como
   outra linha, com o mesmo órgão, ano, número, processo e objeto (a compra 8 da Saúde, processo 40, está em 000037, 000105 "008-
   Republicação" e 000159, que só perde a etiqueta "[Portal de Compras Públicas] -" do objeto). Essas linhas viram uma candidata só, a
   primeira delas na ordem da busca, e a candidata leva em `linhas_da_mesma_compra` as chaves de todas, para a resposta apontar a compra.
   Desde 24/12/2026 a republicação que a página já juntava (compras_para_escolher.mesma_compra) também se junta antes do corte, e o objeto que o
   juiz lê começa depois do preâmbulo do edital (sem_preambulo).
11- Os números em dúvida (23/12/2026, Decisão 190): cada trecho de página escaneada leva os da página dele. Os das outras páginas das
   mesmas compras (parte duvidosa, de outro tipo, repetida ou além do limite) saem em `numeros_em_duvida_fora_dos_trechos`, por página, com
   o tipo e a separação da parte e o pedaço de texto em volta do número. O texto dessas partes continua fora da base (regra 7).
Saída: {"tipo", "objeto", "sinal", "compras_parecidas", "trechos", "numeros_em_duvida_fora_dos_trechos": {"total", "paginas"}, "outra_esfera":
{"aviso", "compras_parecidas", "trechos", "numeros_em_duvida_fora_dos_trechos"}, "repetidos"}.
Cada trecho traz o número da compra, o órgão e a esfera, o documento (sequencial, título e tipo no portal), a parte (ordem, tipo, título e
páginas), a página, as duas semelhanças e o texto da página. A parte inteira sai pela operação partes_do_documento_da_compra.buscar, com
a chave da compra, o sequencial do documento e o tipo. Nada aqui chama modelo de IA nem serviço pago (o vetor do pedido chega pronto, e o
das compras já está no banco), e nada conhece a cidade: o órgão e a esfera são dados das tabelas.
"""
from __future__ import annotations

import functools
import math
import time
import re
import unicodedata
import zlib
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

from contato import acesso_do_piloto, db, nomes_da_coisa, palavra_inteira, vetor_de_sentido
from contato.compras_na_memoria import ESFERA_DE_CONTAGEM as ESFERA_DE_CONTAGEM, ComprasNaMemoria, palavra_que_conta as _palavra_que_conta
from contato.cpf_no_texto import cpf_mal_lido_com_bolinhas, sem_cpf
from contato.numeros_em_duvida import conferencias_com_trecho, fora_dos_trechos, numeros_da_pagina
from contato.partes_do_documento_da_compra import CONTRATO, EDITAL, ESTUDO_TECNICO, SEGURA, TERMO_DE_REFERENCIA, paginas_do_texto

TIPOS_DA_REDACAO = (ESTUDO_TECNICO, TERMO_DE_REFERENCIA, EDITAL, CONTRATO)   # passo 3, passo 5 e passo 8 do fluxo da compra, e o contrato de órgão federal (só vem da busca fora)
# Calibrado em 19/12/2026 com as 33 compras reais rotuladas antes (20 com parecida em Contagem, 13 sem), cada uma no texto do portal e
# numa paráfrase de servidor (scripts/gabarito_do_sinal_da_base_de_leitura.py), sobre as partes da regra 3 da separação: com o peso
# pelos documentos, o limiar 0,331 acerta 50 dos 66 pedidos (12 com parecida ficam abaixo e 4 sem parecida ficam acima). O peso pelos
# objetos com o limiar 0,30, que valia antes, acerta 49 (7 abaixo e 10 acima), e a conta simétrica (que pune objeto comprido) acerta 49.
# A curva é plana: de 0,26 a 0,29 e de 0,32 a 0,34 o peso pelos documentos acerta 50, e o empate fica com o limiar mais longe da nota
# mais próxima (0,319 sem parecida e 0,344 com parecida). Congelado antes da prova. Com a regra do algarismo e do endereço (19/12/2026,
# gabarito novo), a calibração refeita dá o mesmo 0,331 e acerta 52 dos 66 (10 abaixo e 4 acima).
# Em 20/12/2026 a TransCon e a FUNEC saíram da lista de órgãos (Decisão 24, migração 0026), e o gabarito foi refeito antes de medir
# (fim de scripts/gabarito_do_sinal_da_base_de_leitura.py): a calibração fica com 32 compras e 64 formas (17 com parecida e 15 sem). Na
# base de 254 compras e 339 documentos, o melhor limiar das 64 formas é 0,300 (acerta 55, com 4 abaixo e 5 acima), e o 0,331 acertaria
# 54. O mesmo 0,300 sai com a fração do radical em 1, 0,5 e 0. Com 0,300, o sinal acerta 49 dos 52 pedidos da prova (eram 46 com 0,331)
# e 34 das 46 formas do gabarito novo (eram 35, porque a paráfrase dos estabilizadores de tensão, 0,330, passa a dizer "tem").
LIMIAR_DE_COMPRA_PARECIDA = 0.300
# O radical que bate sem nenhuma forma em comum (usina no pedido, usinado no objeto: os dois viram "usin") conta metade do peso. Medido
# em 20/12/2026 contra o gabarito inteiro (etapa provar_radical): com 0,5 e com 0 os 52 pedidos e as 46 formas acertam o mesmo que com
# 1 (49 e 34), e só a armadilha "construção de usina nuclear" muda, de 0,519 com a manutenção de vias (tem parecida) para 0,260 (não
# tem). A regra escrita antes manda a de 0,5 no empate, por mudar menos. Vale só para a semelhança das compras, não das páginas.
FRACAO_DO_SO_RADICAL = 0.5
# A busca por sentido (contato/vetor_de_sentido.py, Decisão 91 de 22/12/2026): quando quem chama manda o vetor do pedido, cada compra ganha
# também a semelhança de sentido (o cosseno entre o vetor do pedido e o da compra, de 0 a 1 na prática). O limiar dela é calibrado nas
# mesmas 64 formas da calibração, pelo mesmo método (scripts/prova_da_busca_por_sentido.py), depois que as compras têm vetor. Enquanto
# ele é None, o sentido só sai na resposta: o sinal e a ordem continuam pelas palavras.
LIMIAR_DE_SENTIDO: float | None = None
# O juiz (Decisão 110 de 22/12/2026): as candidatas que o modelo barato lê, na mesma conta da prova de 22/12/2026 (16 das 20 paráfrases
# e 19 dos 20 textos do portal achados, 2 falsas em 40 pedidos de compra que Contagem nunca fez, com as candidatas pelas palavras).
CANDIDATAS_DO_JUIZ = 10
PELAS_PALAVRAS_DO_JUIZ = 3
CORTE_DO_OBJETO_DO_JUIZ = 400
NENHUMA = "nenhuma"
# Até PEDIDO_CURTO palavras, o que a pessoa digitou também é um nome da coisa (contato/nomes_da_coisa.py). No pedido comprido valem só os que o modelo disse.
PEDIDO_CURTO = 4
DOS_OUTROS_NOMES = 6                     # o lugar das compras com os outros nomes na lista que já tem as do nome digitado
PARA_LER_NA_BUSCA_CURTA, LETRAS_NA_BUSCA_CURTA, MENOS_LETRAS_NA_BUSCA_CURTA = 20, 300, 150
LETRAS_DA_LISTA_CURTA = 4200             # a lista inteira. Eram 14 compras de 300 letras, e a que servia estava do 15o ao 19o lugar em 2 de 60 buscas de 28/12/2026
# na busca curta, quantas compras o modelo lê e quantas letras de cada uma: com até 40 de 400 letras, a mais cara custava 1,2 centavo de dólar
TITULO_ANTES_DO_ITEM = 85                # a relação lê 150 letras da compra, e o item achado tem de caber nelas
MEDIDA_DE_SENTIDO = f"cosseno entre o vetor do pedido e o do objeto da compra ({vetor_de_sentido.MODELO}, {vetor_de_sentido.DIMENSOES} numeros)"
LIMITE_PADRAO_DE_TRECHOS = 12
LIMITE_MAXIMO_DE_TRECHOS = 40
COMPRAS_NA_RESPOSTA = 5                  # quantas compras parecidas (sem contar as repetidas) a resposta lista e lê
COMPRAS_LIDAS_PARA_REPETIDOS = 20        # quantas compras parecidas, no máximo, são lidas para achar as repetidas
TAMANHO_MINIMO_DO_OBJETO = 3
TAMANHO_MAXIMO_DO_OBJETO = 2000
TAMANHO_MAXIMO_DO_TRECHO = 6000          # caracteres da página que vão no trecho (a parte inteira sai pela operação das partes)
SEMELHANCA_DE_TEXTO_REPETIDO = 0.9
PALAVRAS_DA_SEQUENCIA = 5
AMOSTRA_DA_SEQUENCIA = 8                 # 1 em 8 sequências de cinco palavras entra na comparação
PROPORCAO_DE_TAMANHO_PARA_REPETIDO = 0.8  # só compara duas partes quando a menor tem pelo menos 80% das palavras da maior
CASAS = 4
MEDIDA_PELOS_DOCUMENTOS = "cobertura das palavras do objeto, ponderada pela raridade nos documentos das compras de Contagem (0 a 1)"
MEDIDA_PELOS_OBJETOS = ("cobertura das palavras do objeto, ponderada pela raridade nos objetos das compras de Contagem (0 a 1), porque "
                        "nenhum documento de Contagem tem texto")
# O endereço sai do objeto novo: o marcador e o que vem depois dele, até a primeira vírgula, ponto, ponto e vírgula, parêntese, hífen
# ou quebra de linha. Escolhido antes da prova do gabarito novo (scripts/gabarito_do_sinal_da_base_de_leitura.py, regra R2).
MARCADOR_DE_ENDERECO = re.compile(r"\b(?:rua|avenida|av|alameda|travessa|rodovia|bairro|cep|endere[cç]o)\b[^,.;()\n\-\u2013]*", re.IGNORECASE)
AVISO_DE_OUTRA_ESFERA = ("material de orgao que nao e da prefeitura nem de orgao municipal da lista do cliente (estadual, federal, "
                         "distrital ou sem esfera conhecida). Nao conta como compra de Contagem.")


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado, ou o usuário não está no cadastro."""


# ---------------------------------------------------------------------------------------------------------------- semelhança

def palavras(con: db.Conexao, textos: list[str]) -> list[frozenset[str]]:
    """As palavras de cada texto pela normalização da busca da tela (sem acento, plural no singular, radical do dicionário português),
    sem palavra com algarismo e sem palavra de menos de três letras. Uma chamada ao banco para a lista inteira."""
    if not textos:
        return []
    linhas = con.execute(
        "SELECT x.n, coalesce(tsvector_to_array(to_tsvector('portuguese', normaliza_busca(x.t))), '{}') AS l "
        "FROM unnest(%s::text[]) WITH ORDINALITY AS x(t, n) ORDER BY x.n", ([t or "" for t in textos],)).fetchall()
    return [frozenset(p for p in linha["l"] if _palavra_que_conta(p)) for linha in linhas]


def formas(con: db.Conexao, textos: list[str]) -> list[frozenset[str]]:
    """As formas das palavras de cada texto, antes do radical: sem acento e no singular, como saem da normaliza_busca ("usina",
    "usinado"), com o mesmo corte de palavras(). Uma chamada ao banco para a lista inteira."""
    if not textos:
        return []
    linhas = con.execute(
        "SELECT x.n, coalesce(tsvector_to_array(to_tsvector('simple', normaliza_busca(x.t))), '{}') AS l "
        "FROM unnest(%s::text[]) WITH ORDINALITY AS x(t, n) ORDER BY x.n", ([t or "" for t in textos],)).fetchall()
    return [frozenset(p for p in linha["l"] if _palavra_que_conta(p)) for linha in linhas]


def sem_endereco(texto: str) -> str:
    """O texto sem o endereço (MARCADOR_DE_ENDERECO e o que vem depois dele, até a primeira pontuação)."""
    return MARCADOR_DE_ENDERECO.sub(" ", texto)


def _texto_do_pedido(con: db.Conexao, objeto: str) -> tuple[str, frozenset[str]]:
    sem, inteiro = palavras(con, [sem_endereco(objeto), objeto])
    return (sem_endereco(objeto), sem) if sem else (objeto, inteiro)


def palavras_do_pedido(con: db.Conexao, objeto: str) -> frozenset[str]:
    """As palavras do objeto novo sem o endereço. O objeto que é só endereço fica com as palavras inteiras."""
    return _texto_do_pedido(con, objeto)[1]


def formas_do_pedido(con: db.Conexao, objeto: str) -> dict[str, frozenset[str]]:
    """Cada radical do pedido (o mesmo texto de palavras_do_pedido) com as formas do pedido que dão nele: {"usin": {"usina"}}."""
    texto, pedido = _texto_do_pedido(con, objeto)
    linhas = con.execute(
        "SELECT f.forma, coalesce(tsvector_to_array(to_tsvector('portuguese', f.forma)), '{}') AS radicais "
        "FROM unnest(tsvector_to_array(to_tsvector('simple', normaliza_busca(%s)))) AS f(forma)", (texto,)).fetchall()
    mapa: dict[str, set[str]] = {}
    for linha in linhas:
        for radical in linha["radicais"]:
            if radical in pedido and _palavra_que_conta(linha["forma"]):
                mapa.setdefault(radical, set()).add(linha["forma"])
    return {radical: frozenset(f) for radical, f in mapa.items()}


def pesos(conjuntos: Iterable[frozenset[str]]) -> Callable[[str], float]:
    """O peso de cada palavra pela raridade nos conjuntos dados: ln((N + 1) / (df + 0,5)). Palavra que nenhum conjunto tem pesa o máximo."""
    conjuntos = list(conjuntos)
    n = len(conjuntos)
    df = Counter(p for c in conjuntos for p in c)
    return lambda p: math.log((n + 1) / (df.get(p, 0) + 0.5))


def pesos_pelos_documentos(con: db.Conexao, palavras_buscadas: Iterable[str], chaves: list[str]) -> Callable[[str], float] | None:
    """O peso de cada palavra pela raridade entre os documentos inteiros das compras dadas (texto_do_documento_da_compra, migração
    0013): ln((N + 1) / (df + 0,5)), com N = documentos dessas compras com texto e df = quantos deles têm a palavra. Só as palavras
    buscadas têm o df contado (uma chamada ao banco, pelo índice da busca), e a palavra fora delas pesa como a que nenhum documento tem.
    Sem nenhum documento com texto, devolve None."""
    lista = sorted(set(palavras_buscadas))
    n = con.execute("SELECT count(*) AS n FROM texto_do_documento_da_compra WHERE chave_compra = ANY(%s)", (chaves,)).fetchone()["n"]
    if not n:
        return None
    df = {linha["palavra"]: linha["df"] for linha in con.execute(
        "SELECT x.l AS palavra, (SELECT count(*) FROM texto_do_documento_da_compra t WHERE t.chave_compra = ANY(%s) "
        "AND t.busca @@ quote_literal(x.l)::tsquery) AS df FROM unnest(%s::text[]) AS x(l)", (chaves, lista)).fetchall()}
    return lambda p: math.log((n + 1) / (df.get(p, 0) + 0.5))


def peso_do_pedido(con: db.Conexao, palavras_buscadas: Iterable[str],
                   de_contagem: list[dict[str, Any]]) -> tuple[Callable[[str], float], str]:
    """O peso das palavras e o nome da medida: pela raridade nos documentos das compras de Contagem quando algum tem texto, e pela
    raridade nos objetos quando nenhum tem. A busca fora de Contagem usa este mesmo peso para escolher as palavras que manda ao portal."""
    peso = pesos_pelos_documentos(con, palavras_buscadas, [c["chave_compra"] for c in de_contagem])
    if peso is not None:
        return peso, MEDIDA_PELOS_DOCUMENTOS
    return pesos(c["palavras"] for c in de_contagem), MEDIDA_PELOS_OBJETOS


def cobertura(pedido: frozenset[str], outro: frozenset[str], peso: Callable[[str], float], *,
              formas_do_pedido: dict[str, frozenset[str]] | None = None, formas_do_outro: frozenset[str] | None = None) -> float:
    """A soma dos pesos das palavras do pedido que o outro texto também tem, dividida pela soma dos pesos de todas as palavras do pedido.
    Com as formas dos dois lados, o radical em comum sem nenhuma forma do pedido no outro texto conta só FRACAO_DO_SO_RADICAL do peso."""
    em_comum = pedido.intersection(outro)
    total = sum(peso(p) for p in pedido) if em_comum else 0.0
    if total <= 0:
        return 0.0
    def parte(p: str) -> float:
        if formas_do_pedido is None or formas_do_outro is None or not formas_do_pedido.get(p):
            return 1.0
        return 1.0 if formas_do_pedido[p] & formas_do_outro else FRACAO_DO_SO_RADICAL
    return sum(peso(p) * parte(p) for p in em_comum) / total


# ---------------------------------------------------------------------------------------------------------- texto repetido

def _chao(texto: str) -> list[str]:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    return re.findall(r"[a-z0-9]+", sem_acento)


def impressao_do_texto(texto: str) -> tuple[int, frozenset[int] | str]:
    """O tamanho em palavras e a amostra das sequências de cinco palavras do texto. Texto curto demais para ter amostra fica com as
    próprias palavras, e aí só o texto igual conta como repetido."""
    p = _chao(texto)
    amostra = frozenset(h for h in (zlib.crc32(" ".join(p[i:i + PALAVRAS_DA_SEQUENCIA]).encode())
                                    for i in range(len(p) - PALAVRAS_DA_SEQUENCIA + 1)) if h % AMOSTRA_DA_SEQUENCIA == 0)
    return len(p), (amostra if len(amostra) >= 4 else " ".join(p))


def mesmo_texto(a: tuple[int, frozenset[int] | str], b: tuple[int, frozenset[int] | str]) -> bool:
    """Verdadeiro quando os dois textos são iguais ou quase iguais (90% ou mais das sequências da amostra em comum)."""
    (tamanho_a, amostra_a), (tamanho_b, amostra_b) = a, b
    if min(tamanho_a, tamanho_b) < PROPORCAO_DE_TAMANHO_PARA_REPETIDO * max(tamanho_a, tamanho_b):
        return False
    if isinstance(amostra_a, str) or isinstance(amostra_b, str):
        return amostra_a == amostra_b
    return len(amostra_a & amostra_b) / len(amostra_a | amostra_b) >= SEMELHANCA_DE_TEXTO_REPETIDO


# ------------------------------------------------------------------------------------------------------------------- leitura

def compras_da_base(con: db.Conexao) -> list[dict[str, Any]]:
    """As compras que têm ao menos uma parte vigente, com o órgão, a esfera dos documentos e as palavras do objeto, em ordem de chave.
    `de_contagem` é verdadeiro quando o órgão está na lista do cliente e todos os documentos com parte da compra são da esfera municipal."""
    return ComprasNaMemoria().atualizar(con, com_vetores=False).compras()


def _numero(compra: dict[str, Any]) -> str | None:
    if compra.get("numero_da_compra") is None:
        return None
    return f"{compra['numero_da_compra']}/{compra['ano_da_compra']}"


def _partes_do_tipo(con: db.Conexao, chaves: list[str], tipo: str) -> list[dict[str, Any]]:
    linhas = con.execute(
        "SELECT p.chave_compra, p.sequencial_documento, p.ordem, p.tipo, p.pagina_inicial, p.pagina_final, p.titulo, p.texto, "
        "d.titulo AS titulo_do_documento, d.tipo_nome, d.esfera FROM parte_do_documento_da_compra p "
        "JOIN documento_da_compra d ON d.chave_compra = p.chave_compra AND d.sequencial_documento = p.sequencial_documento "
        "WHERE p.chave_compra = ANY(%s) AND p.vigente AND p.separacao = %s AND p.tipo = %s "
        "ORDER BY p.chave_compra, p.sequencial_documento, p.ordem", (chaves, SEGURA, tipo)).fetchall()
    return [dict(linha) for linha in linhas]


def _com_parte_segura_do_tipo(con: db.Conexao, compras: list[dict[str, Any]], tipo: str) -> list[dict[str, Any]]:
    """Só as compras que têm parte vigente, segura e do tipo pedido, na mesma ordem."""
    if not compras:
        return []
    com_o_tipo = {linha["chave_compra"] for linha in con.execute(
        "SELECT DISTINCT chave_compra FROM parte_do_documento_da_compra WHERE vigente AND separacao = %s AND tipo = %s "
        "AND chave_compra = ANY(%s)", (SEGURA, tipo, [c["chave_compra"] for c in compras])).fetchall()}
    return [c for c in compras if c["chave_compra"] in com_o_tipo]


def _resumo_das_partes(con: db.Conexao, chaves: list[str], tipo: str) -> dict[str, dict[str, Any]]:
    linhas = con.execute(
        "SELECT chave_compra, array_agg(DISTINCT tipo) FILTER (WHERE separacao = %s AND tipo <> 'nao_identificada') AS tipos, "
        "count(*) FILTER (WHERE separacao <> %s AND tipo = %s) AS duvidosas_do_tipo, "
        "count(*) FILTER (WHERE separacao <> %s OR tipo = 'nao_identificada') AS fora_por_duvida "
        "FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = ANY(%s) GROUP BY chave_compra",
        (SEGURA, SEGURA, tipo, SEGURA, chaves)).fetchall()
    return {linha["chave_compra"]: {"tipos_seguros": sorted(linha["tipos"] or []), "partes_duvidosas_do_tipo": linha["duvidosas_do_tipo"],
                                    "partes_fora_por_duvida": linha["fora_por_duvida"]} for linha in linhas}


def _origem(compra: dict[str, Any], parte: dict[str, Any], pagina: int | None) -> dict[str, Any]:
    return {"chave_compra": compra["chave_compra"], "numero_da_compra": _numero(compra), "orgao": compra["orgao"],
            "esfera": parte["esfera"], "origem": compra["origem"], "municipio": compra["municipio"], "uf": compra["uf"],
            "sequencial_documento": parte["sequencial_documento"], "ordem_da_parte": parte["ordem"],
            "pagina": pagina}


def _escolher(con: db.Conexao, candidatas: list[dict[str, Any]], tipo: str,
              ja_vistas: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, list[dict[str, Any]]]:
    """As compras da resposta, as partes novas que viram trechos, quantas partes repetidas foram juntadas e todas as partes que ficaram.
    `ja_vistas` são as partes que já ficaram na chamada anterior (as de Contagem, quando esta é a de outra esfera), para o texto repetido
    entre as duas listas também sair uma vez só, com a origem de fora guardada na parte de Contagem."""
    lidas = candidatas[:COMPRAS_LIDAS_PARA_REPETIDOS]
    por_compra: dict[str, list[dict[str, Any]]] = {}
    for parte in _partes_do_tipo(con, [c["chave_compra"] for c in lidas], tipo):
        por_compra.setdefault(parte["chave_compra"], []).append(parte)
    resumo = _resumo_das_partes(con, [c["chave_compra"] for c in lidas], tipo)
    ficaram = list(ja_vistas)
    compras_da_resposta: list[dict[str, Any]] = []
    repetidas = 0
    for compra in lidas:
        if len(compras_da_resposta) >= COMPRAS_NA_RESPOSTA:
            break
        partes = por_compra.get(compra["chave_compra"], [])
        novas = []
        for parte in partes:
            parte["impressao"] = impressao_do_texto(parte["texto"])
            igual = next((f for f in ficaram if mesmo_texto(f["impressao"], parte["impressao"])), None)
            if igual is None:
                parte["compra"] = compra
                parte["repetido_em"] = []
                ficaram.append(parte)
                novas.append(parte)
            else:
                repetidas += 1
                mesmas_paginas = igual["pagina_final"] - igual["pagina_inicial"] == parte["pagina_final"] - parte["pagina_inicial"]
                igual["repetido_em"].append({**_origem(compra, parte, None), "paginas": [parte["pagina_inicial"], parte["pagina_final"]],
                                             "mesmas_paginas": mesmas_paginas})
                parte["igual_a"] = igual
        repete = None
        if partes and not novas:
            dona = partes[0]["igual_a"]["compra"]
            dona_na_resposta = next((c for c in compras_da_resposta if c["chave_compra"] == dona["chave_compra"]), None)
            if dona_na_resposta is not None:
                dona_na_resposta["mesmo_texto_em"].append({"chave_compra": compra["chave_compra"], "numero_da_compra": _numero(compra),
                                                           "orgao": compra["orgao"], "semelhanca": round(compra["semelhanca"], CASAS),
                                                           "sentido": _arredonda(compra.get("sentido"))})
                continue
            # a dona é da outra lista (Contagem): a compra fica, sem trecho, dizendo de quem é o texto
            repete = {"chave_compra": dona["chave_compra"], "numero_da_compra": _numero(dona), "orgao": dona["orgao"]}
        compras_da_resposta.append({
            "chave_compra": compra["chave_compra"], "numero_da_compra": _numero(compra), "orgao": compra["orgao"],
            "cnpj_orgao": compra["cnpj_orgao"], "unidade": compra["unidade"], "esfera": compra["esfera"], "origem": compra["origem"],
            "municipio": compra["municipio"], "uf": compra["uf"], "objeto": sem_cpf(compra["objeto"]),
            "semelhanca": round(compra["semelhanca"], CASAS), "sentido": _arredonda(compra.get("sentido")),
            "tem_documento_do_tipo": bool(partes), "partes_do_tipo": len(partes),
            **resumo.get(compra["chave_compra"], {"tipos_seguros": [], "partes_duvidosas_do_tipo": 0, "partes_fora_por_duvida": 0}),
            "mesmo_texto_em": [], "repete_o_texto_de": repete})
    na_resposta = {c["chave_compra"] for c in compras_da_resposta}
    novas_partes = [p for p in ficaram[len(ja_vistas):] if p["chave_compra"] in na_resposta]
    return compras_da_resposta, novas_partes, repetidas, ficaram


def _arredonda(valor: float | None) -> float | None:
    return None if valor is None else round(valor, CASAS)


def _ordem_das_compras(usa_sentido: bool) -> Callable[[dict[str, Any]], tuple]:
    """A ordem das compras: pela semelhança das palavras, ou, com o limiar de sentido calibrado e o vetor do pedido, pela semelhança de
    sentido (a compra sem vetor vai para o fim) e depois pelas palavras. A chave da compra desempata."""
    if usa_sentido:
        return lambda c: (-(c["sentido"] if c.get("sentido") is not None else -2.0), -c["semelhanca"], c["chave_compra"])
    return lambda c: (-c["semelhanca"], c["chave_compra"])


def _e_parecida(compra: dict[str, Any], usa_sentido: bool) -> bool:
    """A compra é parecida quando as palavras passam do limiar delas, ou quando o sentido passa do dele (só com o limiar calibrado)."""
    if compra["semelhanca"] >= LIMIAR_DE_COMPRA_PARECIDA:
        return True
    return usa_sentido and compra.get("sentido") is not None and compra["sentido"] >= LIMIAR_DE_SENTIDO


def _paginas_que_podem_sair(paginas: list[tuple[dict[str, Any], int, str]], limite: int) -> list[tuple[dict[str, Any], int, str]]:
    """Só as páginas das compras que ainda podem entrar nos `limite` trechos. A ordem final põe primeiro a posição da compra (a ordem da
    busca) e só depois a nota da página: quando as compras que vêm antes já somam `limite` páginas, as das compras seguintes nunca saem,
    e o banco não precisa tirar as palavras delas (a conta que custava até 90% da leitura das partes). A compra que completa o limite
    entra inteira, porque a nota da página decide quais das suas páginas ficam."""
    por_compra: dict[int, list[tuple[dict[str, Any], int, str]]] = {}
    for item in paginas:
        por_compra.setdefault(item[0]["compra"]["posicao"], []).append(item)
    ficam: list[tuple[dict[str, Any], int, str]] = []
    for chave in sorted(por_compra):
        ficam.extend(por_compra[chave])
        if len(ficam) >= limite:
            break
    return ficam


def _titulo(titulo: str | None) -> str | None:
    """O título do documento ou da parte sem o CPF de quem o arquivo cita. O título nulo volta nulo."""
    return cpf_mal_lido_com_bolinhas(titulo) if titulo else titulo


def _trechos(con: db.Conexao, novas_partes: list[dict[str, Any]], pedido: frozenset[str], peso: Callable[[str], float],
             limite: int, conferidos: dict[tuple[str, int], dict]) -> list[dict[str, Any]]:
    """Cada página das partes escolhidas vira um trecho, com a origem de cada repetição. Roda depois das duas escolhas, para a parte de
    Contagem já ter as repetições achadas no material de outra esfera."""
    paginas = [(parte, indice, texto) for parte in novas_partes for indice, texto in enumerate(paginas_do_texto(parte["texto"])) if texto.strip()]
    paginas = _paginas_que_podem_sair(paginas, limite)
    trechos = []
    for (parte, indice, texto), conjunto in zip(paginas, palavras(con, [t for _, _, t in paginas]), strict=True):
        compra = parte["compra"]
        pagina = parte["pagina_inicial"] + indice
        trechos.append((compra["posicao"], {
            **_origem(compra, parte, pagina), "titulo_do_documento": _titulo(parte["titulo_do_documento"]), "tipo_no_portal": parte["tipo_nome"],
            "tipo_da_parte": parte["tipo"], "titulo_da_parte": _titulo(parte["titulo"]), "paginas_da_parte": [parte["pagina_inicial"], parte["pagina_final"]],
            "semelhanca_da_compra": round(compra["semelhanca"], CASAS), "sentido_da_compra": _arredonda(compra.get("sentido")),
            "semelhanca_da_pagina": round(cobertura(pedido, conjunto, peso), CASAS),
            # o CPF não sai para a redação, que manda este texto a um modelo. O texto guardado no banco e a conta de semelhança não mudam
            "texto": cpf_mal_lido_com_bolinhas(texto).strip()[:TAMANHO_MAXIMO_DO_TRECHO],
            # 23/12/2026, Decisão 190: os números em que as duas leituras da página escaneada discordam. None: a página não foi conferida
            "numeros_em_duvida": numeros_da_pagina(conferidos.get((compra["chave_compra"], int(parte["sequencial_documento"]))), pagina),
            "repetido_em": [{**r, "pagina": (r["paginas"][0] + indice) if r["mesmas_paginas"] else None}
                            for r in parte["repetido_em"]]}))
    for _, t in trechos:
        for r in t["repetido_em"]:
            r.pop("mesmas_paginas", None)
    # a posição da compra é a ordem da busca (palavras, ou sentido quando ele vale), e dentro da compra a página mais parecida vem antes
    trechos.sort(key=lambda pt: (pt[0], -pt[1]["semelhanca_da_pagina"], pt[1]["sequencial_documento"], pt[1]["ordem_da_parte"], pt[1]["pagina"]))
    return [t for _, t in trechos[:limite]]


def _conferidos(con: db.Conexao, compras: list[dict[str, Any]]) -> dict[tuple[str, int], dict]:
    """A conferência dos números de todos os documentos das compras da resposta e das que repetem o texto delas."""
    return conferencias_com_trecho(con, sorted({c["chave_compra"] for compra in compras for c in (compra, *compra["mesmo_texto_em"])}))


def _fora_dos_trechos(con: db.Conexao, conferidos: dict[tuple[str, int], dict], trechos: list[dict[str, Any]]) -> dict[str, Any]:
    return fora_dos_trechos(con, conferidos, {(t["chave_compra"], int(t["sequencial_documento"]), t["pagina"]) for t in trechos})


# -------------------------------------------------------------------------------------------------------------------- busca

_ETIQUETA_DO_OBJETO = re.compile(r"^\[[^\]]*\]\s*-\s*")  # "[Portal de Compras Públicas] - ", que a republicação às vezes perde


@functools.lru_cache(maxsize=16384)
def _numero_sem_enfeite(valor: Any) -> str:
    """O número da compra ou do processo sem zero à esquerda nem sufixo: "008-Republicação", "8" e "0008" dão "8", "063/2026" dá "63".
    Sem algarismo no começo, o texto inteiro, sem caixa e com os espaços juntados."""
    texto = " ".join(str(valor or "").split()).casefold()
    achado = re.match(r"0*(\d+)", texto)
    return achado.group(1) if achado else texto


# O preâmbulo do edital que o órgão publica no lugar do objeto: "A Prefeitura torna pública a abertura do Processo número 061/2024 [...]. O objeto da
# presente licitação é: Contratação de [...]", ou "CONCORRÊNCIA ELETRÔNICA N. 008/2026 PROCESSO N. 054/2026 OBJETO IMPLANTAÇÃO DA PISTA [...]".
_SINAL_DE_PREAMBULO = re.compile(r"\btorna(?:-se)? p[úu]blic|\bpre[âa]mbulo\b|\b(?:processo|edital|preg[ãa]o|concorr[êe]ncia|dispensa|chamada p[úu]blica)\b[^.;:]{0,40}?"
                                 r"\bn(?:[º°.o]|[úu]mero)", re.IGNORECASE)
_MARCADOR_DO_OBJETO = re.compile(
    r"\bobjeto\s*:\s*"
    r"|(?<!cujo )(?<!cujo o )(?-i:\bOBJETO\s+(?=[A-ZÀ-Ú]{4}))"
    r"|\bobjeto\s+d[aoe]\w*\s+[^.;:]{0,60}?\b(?:é|s[ãa]o)\b\s*:?\s*"
    r"|\b(?:constitui|tem|tendo)\s+(?:por\s+|como\s+)?objeto\s+(?:d[aoe]\w*\s+(?:presente\s+)?\w+\s+)?", re.IGNORECASE)
MINIMO_DEPOIS_DO_PREAMBULO = 20          # com menos caracteres que isso depois do marcador, o texto fica inteiro


@functools.lru_cache(maxsize=16384)
def sem_preambulo(texto: str) -> str:
    """O texto a partir do que a compra comprou. Só corta quando há marcador do objeto e o que vem antes dele é nada, a etiqueta do portal ou um
    preâmbulo (torna público, número do processo ou do edital). O texto que fala em objeto no meio da descrição fica inteiro."""
    achado = _MARCADOR_DO_OBJETO.search(texto)
    if achado is None or len(texto) - achado.end() < MINIMO_DEPOIS_DO_PREAMBULO:
        return texto
    antes = _ETIQUETA_DO_OBJETO.sub("", texto[:achado.start()]).strip()
    return texto[achado.end():] if not antes or _SINAL_DE_PREAMBULO.search(antes) else texto


@functools.lru_cache(maxsize=16384)
def _objeto_sem_enfeite(objeto: str) -> str:
    return _ETIQUETA_DO_OBJETO.sub("", " ".join(objeto.split()).casefold())


def _mesma_compra(compra: dict[str, Any]) -> tuple:
    """A identidade da compra para o juiz (regra 10): órgão, ano, número, processo e objeto, sem os enfeites da republicação."""
    return (compra.get("cnpj_orgao"), compra.get("ano_da_compra"), _numero_sem_enfeite(compra.get("numero_da_compra")),
            _numero_sem_enfeite(compra.get("processo")), _objeto_sem_enfeite(compra.get("objeto") or ""))


def _juntar_republicacoes(distintas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A republicação com outro ano ou com o objeto redigitado entra na primeira dela, antes do corte da lista, para não ocupar vaga. A regra é a
    da página (compras_para_escolher.mesma_compra), e só se comparam compras com o mesmo órgão, número e processo."""
    from contato.compras_para_escolher import mesma_compra  # só aqui: aquele módulo importa este
    por_numero: dict[tuple, list[dict[str, Any]]] = {}
    juntas: list[dict[str, Any]] = []
    for compra in distintas:
        irmas = por_numero.setdefault((compra.get("cnpj_orgao"), _numero_sem_enfeite(compra.get("numero_da_compra")),
                                       _numero_sem_enfeite(compra.get("processo"))), [])
        igual = next((j for j in irmas if mesma_compra(j, compra)), None)
        if igual is None:
            irmas.append(compra)
            juntas.append(compra)
        else:
            igual["linhas"] = igual["linhas"] + compra["linhas"]
            for campo in ("sentido", "nota"):
                igual[campo] = max((x[campo] for x in (igual, compra) if x[campo] is not None), default=None)
    return juntas


def _pela_nota(c: dict[str, Any]) -> tuple:
    """A ordem da nota de sentido. A compra sem vetor vem depois das que têm, pelas palavras."""
    return c["nota"] is None, -(c["nota"] or 0.0), -c["semelhanca"], c["chave_compra"]


def _no_catalogo(con: db.Conexao, palavras: list[str]) -> list[str]:
    """Das palavras digitadas, as que o catálogo federal de itens tem, no singular ou no plural. Elas são palavras de verdade, e não erro de digitação: "tinta" não é "trinta"."""
    formas = [palavra_inteira.formas_escritas(p) for p in palavras]
    return [l["palavra"] for l in con.execute(
        "SELECT p.palavra FROM (SELECT palavra, regra, to_tsquery('portuguese', consulta) AS achar FROM unnest(%s::text[], %s::text[], %s::text[]) AS u(palavra, regra, consulta) OFFSET 0) p "
        "WHERE EXISTS (SELECT 1 FROM nome_do_item_no_catalogo n WHERE n.busca @@ p.achar AND normaliza_busca(n.nome) ~ p.regra)",
        (palavras, [rf"\m({'|'.join(f)})\M" for f in formas], [" | ".join(f) for f in formas])).fetchall()]


def _pedido_curto(objeto: str | None) -> list[str]:
    """As palavras do pedido curto que dizem o que se procura. No pedido comprido, nenhuma."""
    contam = palavra_inteira.que_contam(objeto or "")
    return contam if len(contam) <= PEDIDO_CURTO else []


def _distintas(de_contagem: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Uma linha por compra, na ordem das palavras: a primeira delas, com as chaves de todas em `linhas` e com a melhor nota de sentido entre elas, e não só a da primeira."""
    juntas: dict[tuple, dict[str, Any]] = {}
    for compra in sorted(de_contagem, key=lambda c: (-c["semelhanca"], c["chave_compra"])):
        primeira = juntas.setdefault(_mesma_compra(compra), {**compra, "linhas": []})      # uma cópia: as linhas da busca não mudam
        primeira["linhas"].append(compra["chave_compra"])
        for campo in ("sentido", "nota"):
            if compra[campo] is not None and (primeira[campo] is None or compra[campo] > primeira[campo]):
                primeira[campo] = compra[campo]
    return _juntar_republicacoes(list(juntas.values()))          # na ordem das palavras, que é a de entrada no dict


def _numeradas(escolhidas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """As candidatas que o juiz lê, de 1 em diante, com o objeto cortado. A que veio pelos nomes diz em `bate_por` por que está ali, e a que veio pelos itens traz o item achado."""
    def lido(c: dict[str, Any]) -> str:
        titulo = cpf_mal_lido_com_bolinhas(sem_preambulo(sem_cpf(" ".join((c["objeto"] or "").split()))))
        return f'{titulo[:TITULO_ANTES_DO_ITEM]} Nos itens dela: {c["item"]}' if "item" in c else titulo[:CORTE_DO_OBJETO_DO_JUIZ]
    return [{"numero": i, "chave_compra": c["chave_compra"], "objeto": lido(c),
             "semelhanca": round(c["semelhanca"], CASAS), "sentido": _arredonda(c["sentido"]), "nota": _arredonda(c["nota"]), "linhas_da_mesma_compra": c["linhas"],
             **{k: c[k] for k in ("bate_por", "digitada", "item") if k in c}} for i, c in enumerate(escolhidas, 1)]


def _candidatas_do_juiz(distintas: list[dict[str, Any]], com_vetor: bool, quantas: int | None = None) -> list[dict[str, Any]]:
    """As compras de Contagem que o juiz lê (regra 10 do começo do arquivo), das que _distintas devolve: as mais perto do pedido, `quantas` ou CANDIDATAS_DO_JUIZ."""
    quantas = quantas or CANDIDATAS_DO_JUIZ
    if not com_vetor:
        return _numeradas(distintas[:quantas])
    pelas_palavras = distintas[:min(PELAS_PALAVRAS_DO_JUIZ, quantas)]
    ja_entraram = {c["chave_compra"] for c in pelas_palavras}
    pelo_sentido = [c for c in sorted(distintas, key=_pela_nota) if c["chave_compra"] not in ja_entraram]
    return _numeradas(sorted(pelas_palavras + pelo_sentido[:quantas - len(pelas_palavras)], key=_pela_nota))


def _quem_tem_o_nome(con: db.Conexao, as_distintas: list[dict[str, Any]], objeto: str, nomes: list[str] | None, nenhuma_digitada: bool = False) -> dict[str, list[Any]]:
    """{chave da compra: [por que ela entra, se tem o que a pessoa digitou, o item achado ou None]} das que têm um dos nomes. É a parte que lê os documentos, e não depende do sentido: ela corre
    enquanto o vetor do pedido é calculado (preparar_candidatas)."""
    distintas, curto = {c["chave_compra"]: c for c in as_distintas}, _pedido_curto(objeto)
    textos = {k: sem_preambulo(c["objeto"] or "") for k, c in distintas.items()}
    da_linha = {k: c["chave_compra"] for c in distintas.values() for k in c["linhas"]}
    no_catalogo = _no_catalogo(con, curto) if curto else []
    pelo_digitado = nomes_da_coisa.no_titulo(objeto, [], textos, no_catalogo, com_o_digitado=True)
    porque, itens = {k: p for k, p in pelo_digitado.items() if p == nomes_da_coisa.PALAVRA}, {}

    def pelos_itens(quais: list[str]) -> None:
        if quais and sum(p == nomes_da_coisa.PALAVRA for p in porque.values()) < nomes_da_coisa.BASTAM_PELO_TITULO:
            for linha, (por, item) in nomes_da_coisa.nos_itens(con, quais, da_linha, com_trechos=nomes_da_coisa.busca_curta(objeto)).items():
                if porque.get(da_linha[linha]) != nomes_da_coisa.PALAVRA and da_linha[linha] not in itens:
                    porque[da_linha[linha]], itens[da_linha[linha]] = por, cpf_mal_lido_com_bolinhas(sem_cpf(item))
    pelos_itens([objeto] if curto and not nenhuma_digitada else [])
    digitadas = set(porque)
    if nomes is not None:
        nomes = nomes_da_coisa.que_valem(objeto, nomes, list(textos.values()), no_catalogo) if curto else nomes
        pelos_nomes = nomes_da_coisa.no_titulo(objeto, nomes, textos, no_catalogo, com_o_digitado=False)
        porque.update({k: p for k, p in pelos_nomes.items() if p == nomes_da_coisa.PALAVRA and k not in digitadas})
        pelos_itens(nomes)
        for k, p in {**(pelo_digitado if curto or not nomes else {}), **pelos_nomes}.items():
            porque.setdefault(k, p)
    return {k: [p, k in digitadas, itens.get(k)] for k, p in porque.items()}


def _candidatas_pelos_nomes(as_distintas: list[dict[str, Any]], objeto: str, quem_tem: dict[str, list[Any]], quantas: int | None) -> list[dict[str, Any]]:
    """As compras que têm no título ou nos itens um dos nomes da coisa (_quem_tem_o_nome). O nome diz quem entra, e o sentido ordena dentro de cada jeito de entrar.
    As que têm o nome inteiro que a pessoa digitou vêm na frente, com `digitada`, e são as mesmas com e sem os outros nomes: a tela mostra essas primeiro e completa com as outras.
    Com `nomes` None, o modelo ainda não disse os outros, e só elas voltam. Com a lista vazia ele não disse nenhum, e vale também a que tem parte do que a pessoa digitou.
    Com `nenhuma_digitada`, a tela já soube que nenhuma tem o que ela digitou, e os documentos não são lidos outra vez por essa palavra."""
    distintas, curto = {c["chave_compra"]: c for c in as_distintas}, _pedido_curto(objeto)
    achadas = sorted(({**distintas[k], "bate_por": p, "digitada": digitada, **({"item": item} if item is not None else {})} for k, (p, digitada, item) in quem_tem.items() if k in distintas),
                     key=lambda c: (not c["digitada"], nomes_da_coisa.ORDEM.index(c["bate_por"]), *_pela_nota(c)))
    quantas, na_frente = quantas or CANDIDATAS_DO_JUIZ, [c for c in achadas if c["digitada"]]
    # na busca curta quem corta a lista é _as_que_o_modelo_le: a que perdia o lugar aqui voltava pelas mais perto, sem o nome que tem
    lugar_das_outras = quantas if curto or not na_frente else min(DOS_OUTROS_NOMES, max(0, quantas - len(na_frente)))
    return _numeradas(na_frente[:quantas] + [c for c in achadas if not c["digitada"]][:lugar_das_outras])


def _juntar_as_procuras(perto: list[dict[str, Any]], pelos_nomes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Uma lista só (28/12/2026): as mais perto do pedido, na ordem delas, e depois as que só a procura pelo nome acha. Sozinha, cada procura perde compra que a outra traz: de 30 pedidos de coisa que
    Contagem já comprou, a do nome não trazia a certa em 9. A que as duas trazem fica no lugar da primeira, com o que o nome diz dela: por que está ali e o item achado. A que veio só por estar perto
    leva PERTO em `bate_por`."""
    do_nome = {c["chave_compra"]: c for c in pelos_nomes}
    juntas = [do_nome.pop(c["chave_compra"], {**c, "bate_por": nomes_da_coisa.PERTO, "digitada": False}) for c in perto]
    return [{**c, "numero": n} for n, c in enumerate([*juntas, *do_nome.values()], 1)]


def _as_que_o_modelo_le(juntas: list[dict[str, Any]], letras: int | None = None) -> list[dict[str, Any]]:
    """Da lista da busca curta, as PARA_LER_NA_BUSCA_CURTA que o modelo lê, na mesma ordem: antes as que têm o nome da coisa, e as que só estão perto do pedido enchem o resto. O texto de cada
    uma vai sem a etiqueta do portal e com até LETRAS_NA_BUSCA_CURTA letras, e a lista inteira até `letras`, ou LETRAS_DA_LISTA_CURTA: os textos encolhem juntos até caber, e nunca para menos de
    MENOS_LETRAS_NA_BUSCA_CURTA, porque nenhuma compra sai da lista por causa do gasto."""
    quais = {c["chave_compra"] for c in sorted(juntas, key=lambda c: c["bate_por"] == nomes_da_coisa.PERTO)[:PARA_LER_NA_BUSCA_CURTA]}
    textos = {c["chave_compra"]: _ETIQUETA_DO_OBJETO.sub("", c["objeto"])[:LETRAS_NA_BUSCA_CURTA] for c in juntas if c["chave_compra"] in quais}
    ate, cabem = LETRAS_NA_BUSCA_CURTA, min(LETRAS_DA_LISTA_CURTA, LETRAS_DA_LISTA_CURTA if letras is None else letras)
    while ate > MENOS_LETRAS_NA_BUSCA_CURTA and sum(len(x[:ate]) for x in textos.values()) > cabem:
        ate -= 10
    return [{**c, "numero": n, "objeto": textos[c["chave_compra"]][:ate]} for n, c in enumerate((c for c in juntas if c["chave_compra"] in quais), 1)]


def _vetor_conferido(vetor_do_pedido: str | None) -> Any:
    if vetor_do_pedido is None:
        return None
    try:
        return vetor_de_sentido.de_base64(vetor_do_pedido)
    except vetor_de_sentido.VetorInvalido as erro:
        raise EntradaInvalida(f"vetor_do_pedido: {erro}") from None


def _dar_semelhanca(compras: list[dict[str, Any]], pedido: frozenset[str], formas_do_objeto: dict[str, frozenset[str]], peso: Callable[[str], float]) -> None:
    """Põe em cada compra a semelhança pelas palavras (regra 4)."""
    peso = {p: peso(p) for p in pedido}.__getitem__        # o logaritmo sai uma vez por palavra, e não uma vez por compra
    for compra in compras:
        compra["semelhanca"] = cobertura(pedido, compra["palavras"], peso, formas_do_pedido=formas_do_objeto, formas_do_outro=compra["formas"])


def _dar_sentido(compras: list[dict[str, Any]], vetor: Any) -> None:
    """Põe em cada compra o cosseno cru (`sentido`, regra 9) e a nota que ordena a lista do juiz (`nota`, regra 10). Sem vetor, os dois ficam None."""
    comparador = vetor_de_sentido.Comparador(vetor) if vetor is not None else None
    for compra in compras:
        compra["sentido"], compra["nota"] = comparador.notas(compra["vetor"]) if comparador and compra["vetor"] else (None, None)


def _pedido_em_palavras(con: db.Conexao, objeto: str) -> tuple[frozenset[str], dict[str, frozenset[str]]]:
    """As palavras do objeto novo e as formas de cada uma (palavras_do_pedido e formas_do_pedido)."""
    pedido = palavras_do_pedido(con, objeto)
    if not pedido:
        raise EntradaInvalida("o objeto nao tem nenhuma palavra que a busca entenda (so numeros ou palavras curtas)")
    return pedido, formas_do_pedido(con, objeto)


def preparar_candidatas(con: db.Conexao, objeto: str, guardada: ComprasNaMemoria, *, serve: Callable[[Any], bool] | None = None, nomes: list[str] | None = None) -> dict[str, Any]:
    """A parte da busca que não depende do vetor do pedido, para rodar enquanto ele é calculado: deixa a memória igual ao banco, já com os vetores das
    compras, e dá a semelhança de cada uma pelas palavras. Quem chama devolve a resposta inteira em `preparo`, no candidatas_de_contagem.
    Com `serve`, ela acha também as que têm o nome da coisa (31/12/2026): "quem_tem" vale para os mesmos `nomes`, que voltam junto, e poupa de 0,1 a 0,3 s depois do vetor."""
    pedido, formas_do_objeto = _pedido_em_palavras(con, objeto)
    de_contagem = [c for c in guardada.atualizar(con, com_vetores=True).compras() if c["de_contagem"]]
    _dar_semelhanca(de_contagem, pedido, formas_do_objeto, peso_do_pedido(con, pedido, de_contagem)[0])
    preparo = {"versao": guardada.versao, "palavras": {c["chave_compra"]: c["semelhanca"] for c in de_contagem if c["semelhanca"]}}
    if serve is None:
        return preparo
    _dar_sentido(de_contagem, None)
    distintas = _distintas([c for c in de_contagem if serve(c["modalidade_nome"])])
    return {**preparo, "nomes": nomes, "quem_tem": _quem_tem_o_nome(con, distintas, objeto, nomes)}


def candidatas_de_contagem(con: db.Conexao, objeto: str, vetor_do_pedido: str | None = None, *, quantas: int | None = None,
                           serve: Callable[[Any], bool] | None = None, guardada: ComprasNaMemoria | None = None,
                           preparo: dict[str, Any] | None = None, nomes: list[str] | None = None, nenhuma_digitada: bool = False, para_o_modelo: bool = False,
                           letras: int | None = None) -> list[dict[str, Any]]:
    """Só as candidatas do juiz (regra 10), sem ler documento nenhum: a mesma conta de `buscar`, para a página em que o servidor escolhe
    entre 3 compras (contato/compras_para_escolher.py). `serve` recebe a modalidade da compra, e a que não serve sai antes de a lista ser
    montada, para não ocupar o lugar de outra. O peso das palavras continua vindo de todas.
    São as `quantas` mais perto do pedido e, depois delas, até `quantas` que têm o nome da coisa no título ou nos itens (_juntar_as_procuras). `nomes` são os que o modelo disse, e com None vale só o
    que a pessoa digitou.
    Com `para_o_modelo`, a lista da busca curta é menor, e tem até `letras` (_as_que_o_modelo_le).
    Com `preparo` (preparar_candidatas), a semelhança pelas palavras já vem pronta, e a memória só é conferida no banco quando não é a mesma."""
    vetor, guardada = _vetor_conferido(vetor_do_pedido), guardada or ComprasNaMemoria()
    if preparo is None or preparo["versao"] != guardada.versao:
        guardada.atualizar(con, com_vetores=vetor is not None)
    de_contagem = [c for c in guardada.compras() if c["de_contagem"]]
    if preparo is None:
        pedido, formas_do_objeto = _pedido_em_palavras(con, objeto)
        _dar_semelhanca(de_contagem, pedido, formas_do_objeto, peso_do_pedido(con, pedido, de_contagem)[0])
    else:
        for compra in de_contagem:
            compra["semelhanca"] = preparo["palavras"].get(compra["chave_compra"], 0.0)
    de_contagem = [c for c in de_contagem if serve is None or serve(c["modalidade_nome"])]
    _dar_sentido(de_contagem, vetor)
    distintas = _distintas(de_contagem)
    da_vez = preparo is not None and "quem_tem" in preparo and preparo["versao"] == guardada.versao and preparo["nomes"] == nomes and not nenhuma_digitada
    quem_tem = preparo["quem_tem"] if da_vez else _quem_tem_o_nome(con, distintas, objeto, nomes, nenhuma_digitada)
    juntas = _juntar_as_procuras(_candidatas_do_juiz(distintas, vetor is not None, quantas), _candidatas_pelos_nomes(distintas, objeto, quem_tem, quantas))
    return _as_que_o_modelo_le(juntas, letras) if para_o_modelo and nomes_da_coisa.busca_curta(objeto) else juntas


def buscar(con: db.Conexao, usuario_id: int, *, tipo: str, objeto: str, limite: int = LIMITE_PADRAO_DE_TRECHOS,
           vetor_do_pedido: str | None = None, candidatas_do_juiz: bool = False,
           escolha_do_juiz: str | None = None, guardada: ComprasNaMemoria | None = None) -> dict[str, Any]:
    """Os trechos das compras de Contagem mais parecidas com o objeto, do tipo de documento que vai ser escrito, e o sinal de quando
    Contagem não tem compra parecida. O material de outra esfera sai separado, com o aviso.

    `vetor_do_pedido` (22/12/2026, Decisão 91) é o vetor de sentido do objeto, em base64, que quem chama calculou fora da rede privada
    (contato/vetor_de_sentido.py). Com ele, cada compra ganha a semelhança de sentido, e com LIMIAR_DE_SENTIDO calibrado a compra entra
    como parecida pelas palavras ou pelo sentido, e a ordem passa a ser a do sentido. Sem ele, a busca é a de sempre.

    `candidatas_do_juiz` (Decisão 110) acrescenta à resposta as compras que o juiz lê ("juiz": candidatas e a primeira parecida da busca
    sem juiz), e `escolha_do_juiz` é a resposta dele: NENHUMA ou a chave de uma compra de Contagem da base (regra 10).
    `guardada` são as compras que a função do banco mantém na memória entre um pedido e outro (contato/compras_na_memoria.py)."""
    inicio = time.perf_counter()
    if not isinstance(candidatas_do_juiz, bool):
        raise EntradaInvalida("candidatas_do_juiz tem de ser verdadeiro ou falso")
    if escolha_do_juiz is not None and (not isinstance(escolha_do_juiz, str) or not 1 <= len(escolha_do_juiz) <= 200):
        raise EntradaInvalida(f"escolha_do_juiz tem de ser {NENHUMA!r} ou a chave de uma compra de Contagem")
    vetor = _vetor_conferido(vetor_do_pedido)
    if acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise EntradaInvalida("usuario fora do cadastro")
    if tipo not in TIPOS_DA_REDACAO:
        raise EntradaInvalida(f"tipo tem de ser um de {list(TIPOS_DA_REDACAO)} (passo 3, passo 5 e passo 8)")
    if not isinstance(objeto, str) or not TAMANHO_MINIMO_DO_OBJETO <= len(objeto.strip()) <= TAMANHO_MAXIMO_DO_OBJETO:
        raise EntradaInvalida(f"objeto tem de ser um texto de {TAMANHO_MINIMO_DO_OBJETO} a {TAMANHO_MAXIMO_DO_OBJETO} caracteres")
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_DE_TRECHOS:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_DE_TRECHOS}")
    objeto = objeto.strip()
    pedido, formas_do_objeto = _pedido_em_palavras(con, objeto)
    t_montagem = time.perf_counter()
    guardada = (guardada or ComprasNaMemoria()).atualizar(con, com_vetores=vetor is not None)
    compras = guardada.compras()
    de_contagem = [c for c in compras if c["de_contagem"]]
    peso, medida = peso_do_pedido(con, pedido, de_contagem)
    t_consulta = time.perf_counter()
    _dar_semelhanca(compras, pedido, formas_do_objeto, peso)
    _dar_sentido(compras, vetor)
    usa_sentido = vetor is not None and LIMIAR_DE_SENTIDO is not None
    ordem = _ordem_das_compras(usa_sentido)
    de_contagem.sort(key=ordem)
    de_outra = sorted((c for c in compras if not c["de_contagem"]), key=ordem)
    for lista in (de_contagem, de_outra):
        for posicao, compra in enumerate(lista):
            compra["posicao"] = posicao
    parecidas = [c for c in de_contagem if _e_parecida(c, usa_sentido)]
    primeira_sem_juiz = parecidas[0]["chave_compra"] if parecidas else None
    candidatas = _candidatas_do_juiz(_distintas(de_contagem), vetor is not None) if candidatas_do_juiz else None
    mais = de_contagem[0] if de_contagem else None
    if escolha_do_juiz is not None:
        if escolha_do_juiz == NENHUMA:
            parecidas = []
        else:
            escolhida = next((c for c in de_contagem if c["chave_compra"] == escolha_do_juiz), None)
            if escolhida is None:
                raise EntradaInvalida("escolha_do_juiz nao e uma compra de Contagem da base")
            parecidas = [escolhida, *(c for c in parecidas if c is not escolhida)]
            mais = escolhida
        for posicao, compra in enumerate(parecidas):  # a ordem da leitura (e dos trechos) passa a ser a do juiz
            compra["posicao"] = posicao
    t_nota = time.perf_counter()
    outras_parecidas = _com_parte_segura_do_tipo(con, [c for c in de_outra if _e_parecida(c, usa_sentido)], tipo)
    compras_da_resposta, partes, repetidas, vistas = _escolher(con, parecidas, tipo, [])
    outras_da_resposta, partes_de_outra, repetidas_de_outra, _ = _escolher(con, outras_parecidas, tipo, vistas)
    conferidos, conferidos_de_outra = _conferidos(con, compras_da_resposta), _conferidos(con, outras_da_resposta)
    trechos = _trechos(con, partes, pedido, peso, limite, conferidos)
    trechos_de_outra = _trechos(con, partes_de_outra, pedido, peso, limite, conferidos_de_outra)
    fora = _fora_dos_trechos(con, conferidos, trechos)
    fora_de_outra = _fora_dos_trechos(con, conferidos_de_outra, trechos_de_outra)
    sentidos = [c["sentido"] for c in de_contagem if c["sentido"] is not None]
    fim = time.perf_counter()
    ms = lambda a, b: round((b - a) * 1000, 1)  # noqa: E731
    return {
        "tipo": tipo, "objeto": objeto,
        "sinal": {"contagem_tem_compra_parecida": bool(parecidas),
                  "semelhanca_da_mais_parecida": round(mais["semelhanca"], CASAS) if mais else None,
                  "compra_mais_parecida": {"chave_compra": mais["chave_compra"], "numero_da_compra": _numero(mais), "orgao": mais["orgao"]} if mais else None,
                  "limiar": LIMIAR_DE_COMPRA_PARECIDA,
                  "tem_documento_do_tipo": any(c["tem_documento_do_tipo"] for c in compras_da_resposta),
                  "compras_de_contagem_na_base": len(de_contagem),
                  "medida": medida,
                  # o juiz (Decisão 110): None quando a busca veio sem a escolha dele, e a escolha (NENHUMA ou a chave) quando veio
                  "escolha_do_juiz": escolha_do_juiz,
                  # a busca por sentido: None quando o pedido veio sem vetor. A maior nota de cada medida serve à calibração e à prova.
                  "sentido": None if vetor is None else {
                      "vale_no_sinal": usa_sentido, "limiar": LIMIAR_DE_SENTIDO, "medida": MEDIDA_DE_SENTIDO,
                      "da_mais_parecida": _arredonda(mais["sentido"]) if mais else None,
                      "maior_em_contagem": _arredonda(max(sentidos)) if sentidos else None,
                      "maior_semelhanca_em_contagem": _arredonda(max((c["semelhanca"] for c in de_contagem), default=None)),
                      "compras_de_contagem_sem_vetor": len(de_contagem) - len(sentidos)}},
        "compras_parecidas": compras_da_resposta,
        **({"juiz": {"candidatas": candidatas, "primeira_parecida_sem_juiz": primeira_sem_juiz}} if candidatas is not None else {}),
        "trechos": trechos,
        "numeros_em_duvida_fora_dos_trechos": fora,
        "outra_esfera": {"aviso": AVISO_DE_OUTRA_ESFERA, "compras_parecidas": outras_da_resposta, "trechos": trechos_de_outra,
                         "numeros_em_duvida_fora_dos_trechos": fora_de_outra},
        "repetidos": {"partes_juntadas": repetidas + repetidas_de_outra,
                      "compras_juntadas": sum(len(c["mesmo_texto_em"]) for c in compras_da_resposta + outras_da_resposta)},
        # o tempo de cada etapa dentro da função, em milissegundos, para a medida no ar não depender do relógio de quem chama
        "tempos_ms": {"montagem_do_pedido": ms(inicio, t_montagem), "consulta_ao_banco": round(ms(t_montagem, t_consulta) - guardada.ms_dos_vetores, 1),
                      "leitura_dos_vetores": guardada.ms_dos_vetores, "nota_de_parecenca": ms(t_consulta, t_nota),
                      "leitura_das_partes": ms(t_nota, fim), "total": ms(inicio, fim)},
    }

