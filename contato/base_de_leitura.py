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
   Regra do assunto (22/12/2026), só na semelhança da compra. Palavra genérica é a que está em FRACAO_DE_PALAVRA_GENERICA (20%) ou
   mais dos objetos das compras de Contagem na base, e em mais de um objeto ("contratação", "aquisição", "compra"), e palavra de
   assunto é a outra. A cabeça do pedido é a primeira palavra de assunto dele, na ordem do texto ("açúcar" em "aquisição de açúcar").
   a) A compra que não tem a cabeça do pedido nem PALAVRAS_DE_ASSUNTO_EM_COMUM (2) palavras de assunto do pedido fica com semelhança 0
      (o pedido com menos de duas palavras de assunto precisa de todas as que tem). Uma palavra só em comum, fora a cabeça, costuma ser
      quem recebe, o lugar ou um detalhe ("estagiários", "prédios", "tensão"), e não o que se compra.
   b) Na soma do numerador, a palavra de assunto só pesa quando está entre as JANELA_DO_ASSUNTO_DO_OBJETO (10) primeiras palavras de
      assunto do objeto da compra, na ordem do texto. O objeto comprido diz o que compra no começo e, depois, para quem, onde e como, e
      é aí que o pedido de outra coisa achava palavra em comum. A palavra genérica pesa onde estiver.
   Medido em 22/12/2026 (scripts/prova_da_base_de_leitura.py, etapa provar_assunto): a "avaliação do valor de um imóvel ocupado pelo
   órgão" dava 0,815 com a portaria e vigia "de imóveis ocupados" (as duas palavras ficam além da 10ª de assunto, e "avaliação", que
   está em 222 dos 339 documentos, pesava 0,42), e o "seguro de vida para os estagiários" dava 0,786 com o agente de integração, que só
   tem "estagiários" em comum.
5- Material de Contagem é o documento de compra de órgão que está na lista do cliente (orgao_do_cliente, situação incluido) e cuja esfera
   é municipal. O resto (estadual, federal, distrital ou sem esfera conhecida) sai em outra lista, com a esfera de cada trecho escrita, e
   nunca conta para o sinal. Na lista de outra esfera só entra a compra que tem parte segura do tipo pedido: o contrato de outro órgão
   (chave com -2-) e a compra de fora sem o documento que vai ser escrito não aparecem.
6- O sinal: Contagem tem compra parecida quando a compra de Contagem mais parecida tem semelhança igual ou maior que
   LIMIAR_DE_COMPRA_PARECIDA. O limiar foi calibrado nas compras reais rotuladas à mão, cada uma no texto do portal e numa
   paráfrase de servidor, e congelado antes da prova (scripts/prova_da_base_de_leitura.py, etapa calibrar_sinal). Era 0,331 até
   20/12/2026, a base sem a TransCon e a FUNEC (32 compras, 64 formas) deu 0,300, com 55 acertos (etapa provar_radical), e a regra do
   assunto deu o valor de hoje nas mesmas 64 formas (etapa provar_assunto). A busca fora de Contagem e a busca na captação continuam
   com a cobertura sem a regra do assunto e com o limiar dela, LIMIAR_DA_COBERTURA (0,300).
7- Os trechos vêm só das compras parecidas (as de Contagem com semelhança no limiar ou acima), em ordem de semelhança da compra, e só das
   partes vigentes, de separação segura e do tipo pedido. Cada página dessas partes é um trecho, e dentro da compra as páginas vão pela
   semelhança com o objeto e depois pela ordem do documento. Parte duvidosa ou não identificada nunca entra, e cada compra diz quantas
   ficaram de fora.
8- Texto repetido (o mesmo edital publicado em duas compras, ou duas vezes na mesma compra) vira um texto só. Duas partes são o mesmo
   texto quando as sequências de cinco palavras que as duas têm coincidem em 90% ou mais (uma amostra fixa de 1 em 8 sequências, para a
   conta caber em uma chamada). A parte repetida não vira trecho: a origem dela entra em `repetido_em` do trecho que ficou, e a compra
   cujas partes do tipo são todas repetidas sai da lista e entra em `mesmo_texto_em` da compra que ficou.
Saída: {"tipo", "objeto", "sinal", "compras_parecidas", "trechos", "outra_esfera": {"aviso", "compras_parecidas", "trechos"}, "repetidos"}.
Cada trecho traz o número da compra, o órgão e a esfera, o documento (sequencial, título e tipo no portal), a parte (ordem, tipo, título e
páginas), a página, as duas semelhanças e o texto da página. A parte inteira sai pela operação partes_do_documento_da_compra.buscar, com
a chave da compra, o sequencial do documento e o tipo. Nada aqui chama modelo de IA nem serviço pago, e nada conhece a cidade: o órgão e
a esfera são dados das tabelas.
"""
from __future__ import annotations

import math
import time
import re
import unicodedata
import zlib
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Any

from contato import acesso_do_piloto, db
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
# Em 22/12/2026 entrou a regra do assunto (passo 4 do processamento), e o limiar foi refeito nas mesmas 64 formas, pela mesma regra de
# escolha (mais acertos e, no empate, o limiar mais longe da nota mais próxima): 0,151 acerta 58 das 64 (eram 55), entre a nota sem
# parecida mais alta abaixo dele (0,1495) e a nota com parecida mais baixa acima (0,1533). A faixa é estreita. Com 0,151, o sinal acerta
# 49 dos 52 pedidos (os mesmos 49 de antes, com 25 compras certas no topo em vez de 24), 39 das 46 formas do gabarito novo (eram 34) e
# 9 das 10 formas das cinco armadilhas do login (eram 4). A que sobra é o texto do portal de "instrumentos musicais para a banda de
# música", que tem "musical" e "banda" no começo do objeto da apresentação musical. A usina nuclear (0,146) e o texto do portal do
# seguro de vida dos estagiários (0,147) ficam abaixo do limiar por pouco.
LIMIAR_DE_COMPRA_PARECIDA = 0.151
# A cobertura sem a regra do assunto e o limiar dela, que a busca fora de Contagem (busca_fora_de_contagem) e a busca na captação
# (compra_parecida_na_captacao) continuam usando: as duas medem compras que não estão na base, e a regra do assunto não foi medida nelas.
LIMIAR_DA_COBERTURA = 0.300
# A regra do assunto (passo 4 do processamento, 22/12/2026). Os três números foram escolhidos nas 64 formas da calibração: de 15% a 25%
# de objetos para a palavra genérica e de 8 a 12 palavras na janela, a calibração acerta 56 ou 57 das 64, e ficou o meio de cada faixa.
FRACAO_DE_PALAVRA_GENERICA = 0.20
PALAVRAS_DE_ASSUNTO_EM_COMUM = 2
JANELA_DO_ASSUNTO_DO_OBJETO = 10
# O radical que bate sem nenhuma forma em comum (usina no pedido, usinado no objeto: os dois viram "usin") conta metade do peso. Medido
# em 20/12/2026 contra o gabarito inteiro (etapa provar_radical): com 0,5 e com 0 os 52 pedidos e as 46 formas acertam o mesmo que com
# 1 (49 e 34), e só a armadilha "construção de usina nuclear" muda, de 0,519 com a manutenção de vias (tem parecida) para 0,260 (não
# tem). A regra escrita antes manda a de 0,5 no empate, por mudar menos. Vale só para a semelhança das compras, não das páginas.
FRACAO_DO_SO_RADICAL = 0.5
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
TAMANHO_MINIMO_DA_PALAVRA = 3
CASAS = 4
ESFERA_DE_CONTAGEM = "municipal"
MEDIDA_PELOS_DOCUMENTOS = ("cobertura das palavras do objeto, ponderada pela raridade nos documentos das compras de Contagem (0 a 1), "
                           "com a regra do assunto (duas palavras de assunto em comum e só as do começo do objeto da compra)")
MEDIDA_PELOS_OBJETOS = ("cobertura das palavras do objeto, ponderada pela raridade nos objetos das compras de Contagem (0 a 1), porque "
                        "nenhum documento de Contagem tem texto, com a regra do assunto (duas palavras de assunto em comum e só as do "
                        "começo do objeto da compra)")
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


def _palavra_que_conta(p: str) -> bool:
    return len(p) >= TAMANHO_MINIMO_DA_PALAVRA and not any(ch.isdigit() for ch in p)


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
    total = sum(peso(p) for p in pedido)
    if total <= 0:
        return 0.0
    def parte(p: str) -> float:
        if formas_do_pedido is None or formas_do_outro is None or not formas_do_pedido.get(p):
            return 1.0
        return 1.0 if formas_do_pedido[p] & formas_do_outro else FRACAO_DO_SO_RADICAL
    return sum(peso(p) * parte(p) for p in pedido & outro) / total


def palavras_em_ordem(con: db.Conexao, textos: list[str]) -> list[list[str]]:
    """As palavras de cada texto na ordem em que aparecem pela primeira vez, pela mesma normalização e com o mesmo corte de palavras().
    Uma chamada ao banco para a lista inteira."""
    if not textos:
        return []
    linhas = con.execute(
        "SELECT x.n, coalesce((SELECT array_agg(v.lexeme ORDER BY v.positions[1], v.lexeme) "
        "FROM unnest(to_tsvector('portuguese', normaliza_busca(x.t))) AS v), '{}') AS l "
        "FROM unnest(%s::text[]) WITH ORDINALITY AS x(t, n) ORDER BY x.n", ([t or "" for t in textos],)).fetchall()
    return [[p for p in linha["l"] if _palavra_que_conta(p)] for linha in linhas]


def palavras_genericas(compras_de_contagem: list[dict[str, Any]]) -> frozenset[str]:
    """As palavras que estão em FRACAO_DE_PALAVRA_GENERICA ou mais dos objetos das compras de Contagem, e em mais de um objeto (numa
    base de poucas compras, a palavra de um objeto só não vira genérica). Regra do assunto."""
    df = Counter(p for c in compras_de_contagem for p in c["palavras"])
    corte = max(2.0, FRACAO_DE_PALAVRA_GENERICA * len(compras_de_contagem))
    return frozenset(p for p, n in df.items() if n >= corte)


def ordem_do_pedido(con: db.Conexao, objeto: str) -> list[str]:
    """As palavras do pedido (o mesmo texto de palavras_do_pedido, sem o endereço) na ordem em que aparecem."""
    texto, pedido = _texto_do_pedido(con, objeto)
    return [p for p in palavras_em_ordem(con, [texto])[0] if p in pedido]


def cabeca_do_pedido(ordem: list[str], genericas: frozenset[str]) -> str | None:
    """A primeira palavra de assunto do pedido, na ordem do texto: o que se compra ("açúcar" em "aquisição de açúcar")."""
    return next((p for p in ordem if p not in genericas), None)


def passa_nas_palavras_em_comum(pedido: frozenset[str], outro: frozenset[str], genericas: frozenset[str], cabeca: str | None) -> bool:
    """Regra do assunto, parte a: o outro texto tem a cabeça do pedido (a primeira palavra de assunto), ou pelo menos
    PALAVRAS_DE_ASSUNTO_EM_COMUM palavras de assunto do pedido (todas, quando o pedido tem menos que isso)."""
    em_comum = (pedido & outro) - genericas
    if cabeca is not None and cabeca in em_comum:
        return True
    return len(em_comum) >= min(PALAVRAS_DE_ASSUNTO_EM_COMUM, len(pedido - genericas))


def assunto_do_objeto(ordem: list[str], genericas: frozenset[str]) -> frozenset[str]:
    """Regra do assunto, parte b: as JANELA_DO_ASSUNTO_DO_OBJETO primeiras palavras de assunto do objeto, na ordem do texto."""
    janela: list[str] = []
    for p in ordem:
        if len(janela) >= JANELA_DO_ASSUNTO_DO_OBJETO:
            break
        if p not in genericas and p not in janela:
            janela.append(p)
    return frozenset(janela)


def semelhanca_da_compra(pedido: frozenset[str], compra: dict[str, Any], ordem: list[str] | None, peso: Callable[[str], float],
                         genericas: frozenset[str], formas_do_pedido: dict[str, frozenset[str]] | None, cabeca: str | None) -> float:
    """A cobertura do pedido pelo objeto da compra com a regra do assunto: 0 quando falta a cabeça do pedido e faltam palavras de assunto
    em comum (parte a), e no numerador só a palavra genérica e a palavra de assunto do começo do objeto (parte b). `ordem` são as
    palavras do objeto em ordem (palavras_em_ordem), e com ela None a parte b não corta nada."""
    if not passa_nas_palavras_em_comum(pedido, compra["palavras"], genericas, cabeca):
        return 0.0
    valem = compra["palavras"]
    if ordem is not None:
        janela = assunto_do_objeto(ordem, genericas)
        valem = frozenset(p for p in compra["palavras"] if p in genericas or p in janela)
    return cobertura(pedido, valem, peso, formas_do_pedido=formas_do_pedido, formas_do_outro=compra["formas"])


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
    """As compras que têm ao menos uma parte vigente, com o órgão, a esfera dos documentos e as palavras do objeto. `de_contagem` é
    verdadeiro quando o órgão está na lista do cliente e todos os documentos com parte da compra são da esfera municipal."""
    linhas = con.execute(
        "SELECT c.chave_origem AS chave_compra, c.numero_da_compra, c.ano_da_compra, c.orgao, c.cnpj_orgao, c.unidade, c.objeto, "
        "c.origem, c.municipio, c.uf, c.palavras_do_objeto, c.formas_do_objeto, e.esfera, e.esferas, "
        "coalesce(o.situacao = 'incluido', FALSE) AS na_lista "
        "FROM compra_publicada_do_orgao c "
        "JOIN (SELECT d.chave_compra, min(d.esfera) AS esfera, count(DISTINCT coalesce(d.esfera, '-')) AS esferas FROM documento_da_compra d "
        "      WHERE EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = d.chave_compra "
        "                    AND p.sequencial_documento = d.sequencial_documento AND p.vigente) "
        "      GROUP BY d.chave_compra) e ON e.chave_compra = c.chave_origem "
        "LEFT JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao ORDER BY c.chave_origem").fetchall()
    compras = [dict(linha) for linha in linhas]
    for compra in compras:
        # as palavras e as formas vêm guardadas na compra (migração 0034), com o mesmo corte de palavras() e formas()
        compra["palavras"] = frozenset(p for p in compra.pop("palavras_do_objeto") if _palavra_que_conta(p))
        compra["formas"] = frozenset(p for p in compra.pop("formas_do_objeto") if _palavra_que_conta(p))
        compra["esfera"] = compra["esfera"] if compra.pop("esferas") == 1 else None
        compra["de_contagem"] = bool(compra.pop("na_lista")) and compra["esfera"] == ESFERA_DE_CONTAGEM
    return compras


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
                                                           "orgao": compra["orgao"], "semelhanca": round(compra["semelhanca"], CASAS)})
                continue
            # a dona é da outra lista (Contagem): a compra fica, sem trecho, dizendo de quem é o texto
            repete = {"chave_compra": dona["chave_compra"], "numero_da_compra": _numero(dona), "orgao": dona["orgao"]}
        compras_da_resposta.append({
            "chave_compra": compra["chave_compra"], "numero_da_compra": _numero(compra), "orgao": compra["orgao"],
            "cnpj_orgao": compra["cnpj_orgao"], "unidade": compra["unidade"], "esfera": compra["esfera"], "origem": compra["origem"],
            "municipio": compra["municipio"], "uf": compra["uf"], "objeto": compra["objeto"],
            "semelhanca": round(compra["semelhanca"], CASAS), "tem_documento_do_tipo": bool(partes), "partes_do_tipo": len(partes),
            **resumo.get(compra["chave_compra"], {"tipos_seguros": [], "partes_duvidosas_do_tipo": 0, "partes_fora_por_duvida": 0}),
            "mesmo_texto_em": [], "repete_o_texto_de": repete})
    na_resposta = {c["chave_compra"] for c in compras_da_resposta}
    novas_partes = [p for p in ficaram[len(ja_vistas):] if p["chave_compra"] in na_resposta]
    return compras_da_resposta, novas_partes, repetidas, ficaram


def _paginas_que_podem_sair(paginas: list[tuple[dict[str, Any], int, str]], limite: int) -> list[tuple[dict[str, Any], int, str]]:
    """Só as páginas das compras que ainda podem entrar nos `limite` trechos. A ordem final põe primeiro a nota da compra e a chave da
    compra, e só depois a nota da página: quando as compras que vêm antes já somam `limite` páginas, as das compras seguintes nunca saem,
    e o banco não precisa tirar as palavras delas (a conta que custava até 90% da leitura das partes). A compra que completa o limite
    entra inteira, porque a nota da página decide quais das suas páginas ficam."""
    por_compra: dict[tuple[float, str], list[tuple[dict[str, Any], int, str]]] = {}
    for item in paginas:
        compra = item[0]["compra"]
        por_compra.setdefault((-round(compra["semelhanca"], CASAS), compra["chave_compra"]), []).append(item)
    ficam: list[tuple[dict[str, Any], int, str]] = []
    for chave in sorted(por_compra):
        ficam.extend(por_compra[chave])
        if len(ficam) >= limite:
            break
    return ficam


def _trechos(con: db.Conexao, novas_partes: list[dict[str, Any]], pedido: frozenset[str], peso: Callable[[str], float],
             limite: int) -> list[dict[str, Any]]:
    """Cada página das partes escolhidas vira um trecho, com a origem de cada repetição. Roda depois das duas escolhas, para a parte de
    Contagem já ter as repetições achadas no material de outra esfera."""
    paginas = [(parte, indice, texto) for parte in novas_partes for indice, texto in enumerate(paginas_do_texto(parte["texto"])) if texto.strip()]
    paginas = _paginas_que_podem_sair(paginas, limite)
    trechos = []
    for (parte, indice, texto), conjunto in zip(paginas, palavras(con, [t for _, _, t in paginas]), strict=True):
        compra = parte["compra"]
        pagina = parte["pagina_inicial"] + indice
        trechos.append({
            **_origem(compra, parte, pagina), "titulo_do_documento": parte["titulo_do_documento"], "tipo_no_portal": parte["tipo_nome"],
            "tipo_da_parte": parte["tipo"], "titulo_da_parte": parte["titulo"], "paginas_da_parte": [parte["pagina_inicial"], parte["pagina_final"]],
            "semelhanca_da_compra": round(compra["semelhanca"], CASAS), "semelhanca_da_pagina": round(cobertura(pedido, conjunto, peso), CASAS),
            "texto": texto.strip()[:TAMANHO_MAXIMO_DO_TRECHO],
            "repetido_em": [{**r, "pagina": (r["paginas"][0] + indice) if r["mesmas_paginas"] else None}
                            for r in parte["repetido_em"]]})
    for t in trechos:
        for r in t["repetido_em"]:
            r.pop("mesmas_paginas", None)
    trechos.sort(key=lambda t: (-t["semelhanca_da_compra"], t["chave_compra"], -t["semelhanca_da_pagina"], t["sequencial_documento"],
                                t["ordem_da_parte"], t["pagina"]))
    return trechos[:limite]


# -------------------------------------------------------------------------------------------------------------------- busca

def buscar(con: db.Conexao, usuario_id: int, *, tipo: str, objeto: str, limite: int = LIMITE_PADRAO_DE_TRECHOS) -> dict[str, Any]:
    """Os trechos das compras de Contagem mais parecidas com o objeto, do tipo de documento que vai ser escrito, e o sinal de quando
    Contagem não tem compra parecida. O material de outra esfera sai separado, com o aviso."""
    inicio = time.perf_counter()
    if acesso_do_piloto.usuario_por_id(con, usuario_id) is None:
        raise EntradaInvalida("usuario fora do cadastro")
    if tipo not in TIPOS_DA_REDACAO:
        raise EntradaInvalida(f"tipo tem de ser um de {list(TIPOS_DA_REDACAO)} (passo 3, passo 5 e passo 8)")
    if not isinstance(objeto, str) or not TAMANHO_MINIMO_DO_OBJETO <= len(objeto.strip()) <= TAMANHO_MAXIMO_DO_OBJETO:
        raise EntradaInvalida(f"objeto tem de ser um texto de {TAMANHO_MINIMO_DO_OBJETO} a {TAMANHO_MAXIMO_DO_OBJETO} caracteres")
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_DE_TRECHOS:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_DE_TRECHOS}")
    objeto = objeto.strip()
    pedido = palavras_do_pedido(con, objeto)
    if not pedido:
        raise EntradaInvalida("o objeto nao tem nenhuma palavra que a busca entenda (so numeros ou palavras curtas)")
    formas_do_objeto = formas_do_pedido(con, objeto)
    t_montagem = time.perf_counter()
    compras = compras_da_base(con)
    de_contagem = [c for c in compras if c["de_contagem"]]
    peso, medida = peso_do_pedido(con, pedido, de_contagem)
    t_consulta = time.perf_counter()
    genericas = palavras_genericas(de_contagem)
    cabeca = cabeca_do_pedido(ordem_do_pedido(con, objeto), genericas)
    # a ordem das palavras do objeto (parte b da regra do assunto) só é pedida ao banco para as compras que passam na parte a
    passam = [c for c in compras if passa_nas_palavras_em_comum(pedido, c["palavras"], genericas, cabeca)]
    ordens = dict(zip((c["chave_compra"] for c in passam), palavras_em_ordem(con, [c["objeto"] for c in passam]), strict=True))
    for compra in compras:
        ordem_da_compra = ordens.get(compra["chave_compra"])
        compra["semelhanca"] = (semelhanca_da_compra(pedido, compra, ordem_da_compra, peso, genericas, formas_do_objeto, cabeca)
                                if ordem_da_compra is not None else 0.0)
    ordem = lambda c: (-c["semelhanca"], c["chave_compra"])
    de_contagem.sort(key=ordem)
    de_outra = sorted((c for c in compras if not c["de_contagem"]), key=ordem)
    parecidas = [c for c in de_contagem if c["semelhanca"] >= LIMIAR_DE_COMPRA_PARECIDA]
    t_nota = time.perf_counter()
    outras_parecidas = _com_parte_segura_do_tipo(con, [c for c in de_outra if c["semelhanca"] >= LIMIAR_DE_COMPRA_PARECIDA], tipo)
    compras_da_resposta, partes, repetidas, vistas = _escolher(con, parecidas, tipo, [])
    outras_da_resposta, partes_de_outra, repetidas_de_outra, _ = _escolher(con, outras_parecidas, tipo, vistas)
    trechos = _trechos(con, partes, pedido, peso, limite)
    trechos_de_outra = _trechos(con, partes_de_outra, pedido, peso, limite)
    mais = de_contagem[0] if de_contagem else None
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
                  "medida": medida},
        "compras_parecidas": compras_da_resposta,
        "trechos": trechos,
        "outra_esfera": {"aviso": AVISO_DE_OUTRA_ESFERA, "compras_parecidas": outras_da_resposta, "trechos": trechos_de_outra},
        "repetidos": {"partes_juntadas": repetidas + repetidas_de_outra,
                      "compras_juntadas": sum(len(c["mesmo_texto_em"]) for c in compras_da_resposta + outras_da_resposta)},
        # o tempo de cada etapa dentro da função, em milissegundos, para a medida no ar não depender do relógio de quem chama
        "tempos_ms": {"montagem_do_pedido": ms(inicio, t_montagem), "consulta_ao_banco": ms(t_montagem, t_consulta),
                      "nota_de_parecenca": ms(t_consulta, t_nota), "leitura_das_partes": ms(t_nota, fim), "total": ms(inicio, fim)},
    }

