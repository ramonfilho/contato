"""A busca por sentido da base de leitura do redator (item 0.1.4, Decisão 91 de 22/12/2026, registro 1183, e Decisão 118 do mesmo dia).

Para que serve: a busca por palavras (contato/base_de_leitura.py) acha a compra antiga quando o pedido usa as palavras do portal, e falha
quando o servidor escreve com as palavras dele ("geladeira pequena" para frigobar, "teste da orelhinha" para triagem auditiva neonatal).
Este módulo dá a cada compra e a cada pedido um vetor de sentido (uma lista de 768 números em que textos de mesmo sentido ficam perto), e a
base de leitura compara os dois para trazer 7 das 10 candidatas que o juiz (contato/juiz_da_base_de_leitura.py) lê.
O que consome: desde a Decisão 118 (Ramon, 22/12/2026, às 17:37:57: "118: sim."), o modelo aberto intfloat/multilingual-e5-base, que roda
na função própria carga-mapa-compras-sentido (carga_mapa/sentido/, imagem de container, 2 GB, arm64), acordada a cada 5 minutos pelo
agendador. Antes era o Titan V2 do Bedrock, que nunca respondeu: a cota da conta em us-east-1 é 0. Na medida de 22/12/2026 no Mac
(dados/busca_por_sentido_destravar_2026-12-22.txt, parte B), o e5-base com o juiz achou 20 de 20 no texto do portal, 19 de 20 em
paráfrase e deu 2 falsas em 40 pedidos nunca comprados. A tabela é a vetor_de_sentido_da_compra (migração 0038), que guarda o modelo e o
tamanho em cada linha, então o vetor do modelo antigo fica de fora sozinho.
Quem usa:
- a cópia noturna (contato/lambdas/compras_copia.py), que fica fora da rede privada, calcula o vetor de cada compra nova ou mudada
  (preencher) e manda à função do banco gravar. A mesma função calcula vetores à mão (calcular), para a prova no Mac;
- a tela (contato/tela_do_piloto.py), também fora da rede privada, calcula o vetor do pedido e chama base_de_leitura.buscar com ele;
- a função do banco do piloto (contato/lambdas/compras_banco.py), na rede privada e sem internet, só lê e grava os vetores, pelas
  operações vetor_de_sentido.pendentes e vetor_de_sentido.gravar, e compara na busca (vetores_das_compras e cosseno).
Como se prova: tests/test_vetor_de_sentido.py, e a prova com os pedidos reais em scripts/prova_da_busca_por_sentido.py.

Entrada: textos (o objeto de cada compra, ou o objeto do pedido novo).
Processamento: o texto perde os espaços repetidos e é cortado em TAMANHO_MAXIMO_DO_TEXTO caracteres. A função do modelo põe "query: " na
frente do pedido e "passage: " na frente do objeto da compra (TIPO_PEDIDO e TIPO_COMPRA), como o e5 pede, e devolve o vetor com tamanho 1,
e por isso a semelhança de dois vetores é só a soma dos produtos (o cosseno), que vai de -1 a 1 e na prática fica entre 0 (nada a ver) e
1 (mesmo sentido). O vetor viaja entre as funções em base64 dos 768 números de 4 bytes (3.072 bytes, ordem little-endian) e fica assim no
banco, numa coluna bytea.
Saída: o vetor, o tempo que a função do modelo mediu e o custo em dólar, estimado pelo preço da Lambda Arm (não há cobrança por chamada).
Nada aqui abre o banco sozinho: as funções que leem ou gravam recebem a conexão de quem chama.

Os dois vetores de cada compra e a nota que ordena a busca (24/12/2026): entre 18:00 e 20:00 de 23/12/2026 entraram 447 compras antigas na base, e em
dois pedidos conhecidos a compra certa saiu das 20 que o modelo lê. O cosseno cru não separa bem: ele fica entre 0,75 e 0,90 para qualquer par de
textos, e a compra de texto genérico fica alta para todo pedido, então cada compra que entra empurra a certa para baixo. São dois consertos:
1- O segundo vetor (coluna vetor_sem_padrao, migração 0048) sai do objeto sem o texto que quase toda compra repete (contato/objeto_da_compra.py).
2- A nota desconta o que é igual em todo texto: do pedido sai a média dos pedidos, da compra sai a média das compras (contato/centros_do_sentido.json,
   feito por scripts/centros_do_sentido.py), e o cosseno é entre o que sobra. Ela vai de -1 a 1, e perto de 0 quer dizer nada a ver.
A nota da compra é a melhor das duas (Comparador). O cosseno cru do primeiro vetor continua saindo como `sentido`, porque o limiar da busca do redator é
sobre ele. Compra sem o segundo vetor vale pelo primeiro.
"""
from __future__ import annotations

import base64
import functools
import json
import math
import os
import sys
import time
from array import array
from collections.abc import Callable, Iterable
from operator import mul
from pathlib import Path
from typing import Any, NamedTuple

from contato import nuvem
from contato.objeto_da_compra import sem_texto_padrao

MODELO = "intfloat/multilingual-e5-base"
DIMENSOES = 768
FUNCAO_DO_MODELO = "carga-mapa-compras-sentido"   # carga_mapa/terraform/compras_sentido.tf
VARIAVEL_DA_FUNCAO = "CONTATO_FUNCAO_DO_SENTIDO"  # o Terraform passa o nome à tela e à cópia
TIPO_PEDIDO = "query"                             # o texto do servidor
TIPO_COMPRA = "passage"                           # o objeto da compra antiga
# Quanto cada chamada espera a função do modelo. O servidor espera a página por até 20 s, com as frases de espera na tela (Ramon,
# 23/12/2026: "teto de 20 segundos com múltiplos avisos"). O vetor fica com 17,5 s deles, porque o banco, o modelo que escolhe e a rede
# vêm depois, e sem ele a busca sai só pelas palavras. A cópia noturna e a prova à mão, que mandam pedidos em lote, não têm ninguém esperando.
ESPERA_S = {TIPO_PEDIDO: 17.5, TIPO_COMPRA: 100}
MEMORIA_DA_FUNCAO_GB = 2.0                        # compras_sentido.tf, memory_size = 2048
PRECO_GB_SEGUNDO = 0.0000133334                   # US$, Lambda Arm em us-east-1, primeira faixa (página de preços da AWS Lambda)
PRECO_POR_CHAMADA = 0.0000002                     # US$ 0,20 por milhão de pedidos
TAMANHO_MAXIMO_DO_TEXTO = 8000         # caracteres; o modelo corta em 512 tokens, e o maior objeto local tem 2.314 caracteres
TEXTOS_POR_CHAMADA = 64                # o máximo de textos numa chamada à função do modelo (carga_mapa/sentido/sentido.py)
COMPRAS_POR_LOTE_DO_PREENCHIMENTO = 8  # quantas compras vão juntas numa chamada da cópia noturna, com até 2 textos cada uma
COMPRAS_POR_PAGINA = 100               # quantas compras sem vetor a função do banco devolve por vez
TEMPO_MAXIMO_DO_PREENCHIMENTO_S = 240  # a cópia noturna tem 600 s, e as outras partes dela levam até 390 s no pior caso
BYTES_POR_NUMERO = 4
REGRA_SEM_PADRAO = "1"                 # a versão de sem_texto_padrao: quando a regra muda, muda aqui, e a cópia noturna refaz os segundos vetores
CENTROS = Path(__file__).resolve().parent / "centros_do_sentido.json"
OP_PENDENTES = "vetor_de_sentido.pendentes"
OP_GRAVAR = "vetor_de_sentido.gravar"

Invocar = Callable[[str, dict], Any]
Pedir = Callable[[str, dict], Any]


class VetorInvalido(ValueError):
    """O vetor não tem o tamanho, os números ou o modelo combinados."""


# ------------------------------------------------------------------------------------------------------------ o vetor em si

def texto_do_vetor(texto: str) -> str:
    """O texto que vai ao modelo: sem espaço repetido e cortado em TAMANHO_MAXIMO_DO_TEXTO caracteres."""
    return " ".join(str(texto).split())[:TAMANHO_MAXIMO_DO_TEXTO]


def custo_em_dolar(ms: float) -> float:
    """O custo de uma chamada à função do modelo: o tempo que ela levou, na memória dela, pelo preço da Lambda Arm, mais o pedido."""
    return max(0.0, float(ms)) / 1000 * MEMORIA_DA_FUNCAO_GB * PRECO_GB_SEGUNDO + PRECO_POR_CHAMADA


def _normalizado(numeros: Iterable[float]) -> array:
    vetor = array("f", numeros)
    if len(vetor) != DIMENSOES:
        raise VetorInvalido(f"o vetor tem {len(vetor)} numeros em vez de {DIMENSOES}")
    if not all(math.isfinite(x) for x in vetor):
        raise VetorInvalido("o vetor tem numero que nao e finito")
    norma = math.sqrt(sum(map(mul, vetor, vetor)))
    if norma == 0:
        raise VetorInvalido("o vetor e todo zero")
    if abs(norma - 1.0) > 1e-4:
        vetor = array("f", (x / norma for x in vetor))
    return vetor


def empacotar(vetor: Iterable[float]) -> bytes:
    """Os números em 4 bytes cada, na ordem little-endian, depois de conferir o tamanho e levar a norma a 1."""
    numeros = _normalizado(vetor)
    if sys.byteorder == "big":
        numeros.byteswap()
    return numeros.tobytes()


def desempacotar(dados: bytes) -> array:
    numeros = array("f")
    numeros.frombytes(bytes(dados))
    if sys.byteorder == "big":
        numeros.byteswap()
    if len(numeros) != DIMENSOES:
        raise VetorInvalido(f"o vetor guardado tem {len(numeros)} numeros em vez de {DIMENSOES}")
    return numeros


def para_base64(vetor: Iterable[float]) -> str:
    return base64.b64encode(empacotar(vetor)).decode("ascii")


def de_base64(texto: object) -> array:
    """O vetor que veio em base64, conferido (tamanho, números finitos) e com norma 1. Levanta VetorInvalido."""
    if not isinstance(texto, str) or len(texto) > 2 * DIMENSOES * BYTES_POR_NUMERO:
        raise VetorInvalido(f"o vetor tem de vir em base64, com {DIMENSOES} numeros de {BYTES_POR_NUMERO} bytes")
    try:
        dados = base64.b64decode(texto, validate=True)
    except ValueError:
        raise VetorInvalido("o vetor nao e base64 valido") from None
    if len(dados) != DIMENSOES * BYTES_POR_NUMERO:
        raise VetorInvalido(f"o vetor tem {len(dados)} bytes em vez de {DIMENSOES * BYTES_POR_NUMERO}")
    return _normalizado(desempacotar(dados))


def cosseno(a: array, b: array) -> float:
    """A semelhança de sentido de dois vetores de norma 1: a soma dos produtos, de -1 a 1 (1 é o mesmo sentido)."""
    return sum(map(mul, a, b))


# math.sumprod entrou no Python 3.12 (a função na nuvem roda no 3.13) e faz a conta em C, sobre listas, umas 5 vezes mais rápido
_produto: Callable[[list[float], list[float]], float] = getattr(math, "sumprod", None) or (lambda a, b: sum(map(mul, a, b)))


class Pronto(NamedTuple):
    """Um vetor de compra pronto para a comparação: o que não depende do pedido já vem calculado."""
    numeros: list[float]
    no_centro_do_pedido: float        # o produto com a média dos pedidos, para devolver o cosseno cru
    distancia: float                  # o tamanho do que sobra do vetor sem a média das compras


class VetoresDaCompra(NamedTuple):
    primeiro: Pronto
    segundo: Pronto | None = None     # o do objeto sem o texto padrão, ou None quando a cópia noturna ainda não o calculou


@functools.cache
def _centros() -> dict[str, list[float]]:
    dados = json.loads(CENTROS.read_text(encoding="utf-8"))
    if (dados["modelo"], dados["dimensoes"], dados["regra_sem_padrao"]) != (MODELO, DIMENSOES, REGRA_SEM_PADRAO):
        raise VetorInvalido(f"{CENTROS.name} e de outro modelo ou de outra regra: rode scripts/centros_do_sentido.py")
    return {nome: desempacotar(base64.b64decode(dados[nome])).tolist() for nome in ("pedido", "compra", "compra_sem_padrao")}


def aprontar(vetor: array, centro: str = "compra") -> Pronto:
    """`centro` é a média do mesmo tipo de vetor: compra (o do objeto inteiro) ou compra_sem_padrao."""
    numeros, media = vetor.tolist(), _centros()[centro]
    ao_quadrado = _produto(numeros, numeros) - 2 * _produto(numeros, media) + _produto(media, media)
    return Pronto(numeros, _produto(numeros, _centros()["pedido"]), math.sqrt(max(ao_quadrado, 1e-12)))


class Comparador:
    """O pedido sem a média dos pedidos, pronto para dar a nota de cada compra."""

    def __init__(self, vetor_do_pedido: array):
        media = _centros()["pedido"]
        sobra = [x - m for x, m in zip(vetor_do_pedido, media, strict=True)]
        self._tamanho = math.sqrt(max(_produto(sobra, sobra), 1e-12))
        self._pedido = [x / self._tamanho for x in sobra]
        self._no_centro = {nome: _produto(self._pedido, _centros()[nome]) for nome in ("compra", "compra_sem_padrao")}

    def notas(self, compra: VetoresDaCompra) -> tuple[float, float]:
        """(o cosseno cru do primeiro vetor, a nota que ordena a busca). As duas comparações saem na mesma passada."""
        produto = _produto(self._pedido, compra.primeiro.numeros)
        nota = (produto - self._no_centro["compra"]) / compra.primeiro.distancia
        if compra.segundo is not None:
            nota = max(nota, (_produto(self._pedido, compra.segundo.numeros) - self._no_centro["compra_sem_padrao"]) / compra.segundo.distancia)
        return produto * self._tamanho + compra.primeiro.no_centro_do_pedido, nota


# ------------------------------------------------------------------------------------------- a chamada à função do modelo

def funcao_do_modelo() -> str:
    return os.environ.get(VARIAVEL_DA_FUNCAO) or FUNCAO_DO_MODELO


def vetores(textos: list[str], tipo: str = TIPO_PEDIDO, invocar: Invocar | None = None) -> tuple[list[array], dict]:
    """Os vetores de 1 a TEXTOS_POR_CHAMADA textos, numa chamada só à função do modelo, na mesma ordem, e o gasto dela: o tempo que a
    função mediu (ms_do_modelo) e o custo estimado. Texto vazio levanta VetorInvalido antes de chamar. Resposta fora do contrato (outro
    modelo, outro tamanho, outra quantidade) também levanta VetorInvalido, e a falha da chamada levanta nuvem.NuvemErro."""
    if tipo not in (TIPO_PEDIDO, TIPO_COMPRA):
        raise VetorInvalido(f"tipo e {TIPO_PEDIDO} (o pedido) ou {TIPO_COMPRA} (o objeto da compra)")
    if not isinstance(textos, list) or not 1 <= len(textos) <= TEXTOS_POR_CHAMADA or not all(
            isinstance(t, str) and texto_do_vetor(t) for t in textos):
        raise VetorInvalido(f"textos tem de ser uma lista de 1 a {TEXTOS_POR_CHAMADA} textos com alguma letra")
    chamar = invocar or functools.partial(nuvem.invocar, leitura_s=ESPERA_S[tipo if len(textos) == 1 else TIPO_COMPRA])
    resposta = chamar(funcao_do_modelo(), {"op": "vetores", "tipo": tipo, "textos": [texto_do_vetor(t) for t in textos]})
    if not isinstance(resposta, dict) or resposta.get("ok") is not True:
        erro = resposta.get("erro") if isinstance(resposta, dict) else type(resposta).__name__
        raise VetorInvalido(f"a funcao do modelo recusou: {str(erro)[:200]}")
    if resposta.get("modelo") != MODELO or resposta.get("dimensoes") != DIMENSOES:
        raise VetorInvalido(f"a funcao do modelo respondeu {resposta.get('modelo')} com {resposta.get('dimensoes')} numeros")
    lista = resposta.get("vetores")
    if not isinstance(lista, list) or len(lista) != len(textos):
        raise VetorInvalido("a funcao do modelo devolveu outra quantidade de vetores")
    ms = resposta.get("ms")
    ms = float(ms) if isinstance(ms, (int, float)) and not isinstance(ms, bool) and ms >= 0 else 0.0
    return [de_base64(v) for v in lista], {"ms_do_modelo": round(ms, 1), "custo_usd": round(custo_em_dolar(ms), 10)}


def calcular_um(texto: str, invocar: Invocar | None = None, tipo: str = TIPO_PEDIDO) -> tuple[array, dict]:
    """O vetor de um texto (o pedido, por padrão) e o gasto da chamada. Texto vazio levanta VetorInvalido antes de chamar o modelo."""
    if not texto_do_vetor(texto):
        raise VetorInvalido("texto vazio nao tem vetor")
    lista, gasto = vetores([texto], tipo, invocar)
    return lista[0], gasto


def calcular(textos: list[str], invocar: Invocar | None = None, tipo: str = TIPO_PEDIDO) -> dict:
    """Os vetores de até TEXTOS_POR_CHAMADA textos, em base64, na mesma ordem, com o custo e o tempo medido."""
    inicio = time.perf_counter()
    lista, gasto = vetores(textos, tipo, invocar)
    return {"modelo": MODELO, "dimensoes": DIMENSOES, "tipo": tipo, "vetores": [para_base64(v) for v in lista], **gasto,
            "ms": round((time.perf_counter() - inicio) * 1000, 1)}


def _de_um_lote(lote: list[dict], invocar: Invocar | None) -> tuple[list[dict], float]:
    """Uma chamada só com os textos do lote: de cada compra, o objeto inteiro e o objeto sem o texto padrão, ou só o segundo quando o primeiro vetor
    guardado ainda vale. Devolve os itens para gravar e o custo."""
    textos = [(c, campo) for c in lote for campo in (("vetor_sem_padrao",) if c["so_o_segundo"] else ("vetor", "vetor_sem_padrao"))]
    lista, gasto = vetores([c["texto" if campo == "vetor" else "texto_sem_padrao"] for c, campo in textos], TIPO_COMPRA, invocar)
    itens = {c["chave_compra"]: {"chave_compra": c["chave_compra"], "hash_do_texto": c["hash_do_texto"], "regra_sem_padrao": REGRA_SEM_PADRAO} for c in lote}
    for (c, campo), vetor in zip(textos, lista, strict=True):
        itens[c["chave_compra"]][campo] = para_base64(vetor)
    return list(itens.values()), gasto["custo_usd"]


def _do_lote(lote: list[dict], invocar: Invocar | None, falhas: list[str]) -> tuple[list[dict], float]:
    """Os vetores de um lote de compras numa chamada só. Se a chamada falha por outro motivo que não o limite, cada compra vai sozinha,
    para a que tem o problema não levar as outras junto. Devolve os itens para gravar e o custo."""
    try:
        return _de_um_lote(lote, invocar)
    except nuvem.LimiteDoModelo:
        raise
    except (VetorInvalido, nuvem.NuvemErro):
        itens, custo = [], 0.0
        for compra in lote:
            try:
                da_compra, gasto = _de_um_lote([compra], invocar)
            except nuvem.LimiteDoModelo:
                raise
            except (VetorInvalido, nuvem.NuvemErro) as erro:
                falhas.append(f"{compra['chave_compra']}: {str(erro)[:120]}")
                continue
            itens += da_compra
            custo += gasto
        return itens, custo


def preencher(pedir: Pedir, invocar: Invocar | None = None, relogio: Callable[[], float] = time.monotonic,
              tempo_maximo_s: float = TEMPO_MAXIMO_DO_PREENCHIMENTO_S) -> dict:
    """Calcula os dois vetores das compras que ainda não têm (ou cujo objeto mudou, ou que têm o vetor de outro modelo ou de outra regra) e manda gravar,
    página por página, em lotes de COMPRAS_POR_LOTE_DO_PREENCHIMENTO compras por chamada, até acabar ou até o tempo máximo. A compra cujo vetor falha
    fica para a noite seguinte, e a página seguinte começa depois dela, para nada repetir sem fim. O limite de chamadas (HTTP 429,
    nuvem.LimiteDoModelo) para tudo na primeira recusa (22/12/2026, Decisão 110). O que já foi calculado na página é gravado antes de parar.
    Devolve quantas foram gravadas, quantas falharam, quantas faltam, se parou pelo tempo ou pelo limite, e o custo."""
    inicio = relogio()
    depois_de: str | None = None
    gravadas, falhas, custo = 0, [], 0.0
    faltam = None
    parou_pelo_tempo = False
    parou_pelo_limite: str | None = None
    while True:
        pagina = pedir(OP_PENDENTES, {"limite": COMPRAS_POR_PAGINA, **({"depois_de": depois_de} if depois_de else {})})
        compras = pagina.get("compras") or []
        if faltam is None:
            faltam = int(pagina.get("faltam", len(compras)))
        if not compras:
            break
        para_gravar = []
        for i in range(0, len(compras), COMPRAS_POR_LOTE_DO_PREENCHIMENTO):
            if relogio() - inicio > tempo_maximo_s:
                parou_pelo_tempo = True
                break
            lote = compras[i:i + COMPRAS_POR_LOTE_DO_PREENCHIMENTO]
            try:
                itens, gasto = _do_lote(lote, invocar, falhas)
            except nuvem.LimiteDoModelo as erro:
                parou_pelo_limite = f"{lote[0]['chave_compra']}: {str(erro)[:120]}"
                break
            depois_de = lote[-1]["chave_compra"]
            para_gravar += itens
            custo += gasto
        for j in range(0, len(para_gravar), COMPRAS_POR_PAGINA):
            gravadas += int(pedir(OP_GRAVAR, {"modelo": MODELO, "dimensoes": DIMENSOES,
                                              "vetores": para_gravar[j:j + COMPRAS_POR_PAGINA]}).get("gravados", 0))
        if parou_pelo_tempo or parou_pelo_limite or len(compras) < COMPRAS_POR_PAGINA:
            break
    return {"gravados": gravadas, "falhas": len(falhas), "falhas_exemplos": falhas[:10], "faltavam": faltam or 0,
            "faltam": max(0, (faltam or 0) - gravadas), "parou_pelo_tempo": parou_pelo_tempo,
            "parou_pelo_limite": parou_pelo_limite is not None, "limite_recusou": parou_pelo_limite, "modelo": MODELO,
            "custo_usd": round(custo, 10), "s": round(relogio() - inicio, 1)}


# ----------------------------------------------------------------------------------------- leitura e gravação (função do banco)

# A compra que entra é a mesma da base de leitura (compras_da_base): a que tem ao menos uma parte vigente. O resumo do objeto (md5) diz
# se o vetor guardado ainda é do objeto de hoje, e a regra diz se o segundo ainda é o da limpeza de hoje.
_PRIMEIRO_VALE = "v.modelo = %(modelo)s AND v.dimensoes = %(dimensoes)s AND v.hash_do_texto = md5(c.objeto)"
_PENDENTES = (
    "FROM compra_publicada_do_orgao c LEFT JOIN vetor_de_sentido_da_compra v ON v.chave_compra = c.chave_origem "
    "WHERE btrim(coalesce(c.objeto, '')) <> '' "
    "AND EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = c.chave_origem AND p.vigente) "
    f"AND (v.chave_compra IS NULL OR NOT ({_PRIMEIRO_VALE}) OR v.regra_sem_padrao IS DISTINCT FROM %(regra)s)")


def pendentes(con: Any, limite: int = COMPRAS_POR_PAGINA, depois_de: str | None = None) -> dict:
    """As compras a que falta algum dos dois vetores (do modelo e da regra de hoje, do objeto de hoje), em ordem de chave, a partir de `depois_de`, com
    os dois textos, e quantas faltam. `so_o_segundo` diz que o primeiro vetor guardado ainda vale."""
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= COMPRAS_POR_PAGINA:
        raise VetorInvalido(f"limite tem de ser um inteiro de 1 a {COMPRAS_POR_PAGINA}")
    if depois_de is not None and (not isinstance(depois_de, str) or not 1 <= len(depois_de) <= 200):
        raise VetorInvalido("depois_de tem de ser a chave de uma compra")
    parametros = {"modelo": MODELO, "dimensoes": DIMENSOES, "regra": REGRA_SEM_PADRAO, "depois_de": depois_de or "", "limite": limite}
    linhas = con.execute(f"SELECT c.chave_origem AS chave_compra, c.objeto AS texto, md5(c.objeto) AS hash_do_texto, "
                         f"coalesce({_PRIMEIRO_VALE}, FALSE) AS so_o_segundo {_PENDENTES} "
                         "AND c.chave_origem > %(depois_de)s ORDER BY c.chave_origem LIMIT %(limite)s", parametros).fetchall()
    faltam = con.execute(f"SELECT count(*) AS n {_PENDENTES}", parametros).fetchone()["n"]
    return {"compras": [{**dict(linha), "texto_sem_padrao": sem_texto_padrao(linha["texto"])} for linha in linhas], "faltam": int(faltam)}


def _conferido(item: Any) -> tuple[str, str, bytes | None, bytes | None]:
    """O item da gravação: a chave, o resumo do objeto, e o primeiro vetor, o segundo ou os dois. O segundo só entra com a regra de hoje."""
    sempre, os_dois = {"chave_compra", "hash_do_texto"}, {"vetor", "vetor_sem_padrao"}
    if (not isinstance(item, dict) or not sempre <= set(item) <= sempre | os_dois | {"regra_sem_padrao"} or os_dois.isdisjoint(item)
            or not all(isinstance(item[k], str) and item[k] for k in sempre)):
        raise VetorInvalido("cada item tem chave_compra, hash_do_texto e vetor, vetor_sem_padrao ou os dois (base64)")
    if "vetor_sem_padrao" in item and item.get("regra_sem_padrao") != REGRA_SEM_PADRAO:
        raise VetorInvalido(f"o vetor_sem_padrao tem de vir com a regra_sem_padrao {REGRA_SEM_PADRAO!r}")
    primeiro, segundo = (empacotar(de_base64(item[k])) if k in item else None for k in ("vetor", "vetor_sem_padrao"))
    return item["chave_compra"], item["hash_do_texto"], primeiro, segundo


def gravar(con: Any, modelo: object, dimensoes: object, vetores: object) -> dict:
    """Grava (ou troca) os vetores de cada compra. Só aceita o modelo, o tamanho e a regra de hoje, e só grava compra que existe. O primeiro vetor
    sozinho esvazia o segundo, que era do objeto antigo. O segundo sozinho só entra na linha cujo primeiro é do mesmo objeto. Nada é apagado."""
    if modelo != MODELO or dimensoes != DIMENSOES:
        raise VetorInvalido(f"so o modelo {MODELO} com {DIMENSOES} numeros e aceito")
    if not isinstance(vetores, list) or not 1 <= len(vetores) <= COMPRAS_POR_PAGINA:
        raise VetorInvalido(f"vetores tem de ser uma lista de 1 a {COMPRAS_POR_PAGINA} itens")
    linhas = [_conferido(item) for item in vetores]
    existem = {linha["chave_origem"] for linha in con.execute(
        "SELECT chave_origem FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)", ([c for c, *_ in linhas],)).fetchall()}
    gravados = 0
    for chave, resumo, primeiro, segundo in linhas:
        if chave not in existem:
            continue
        regra = None if segundo is None else REGRA_SEM_PADRAO
        if primeiro is None:
            gravados += con.execute(
                "UPDATE vetor_de_sentido_da_compra SET vetor_sem_padrao = %s, regra_sem_padrao = %s, gravado_em = now() "
                "WHERE chave_compra = %s AND modelo = %s AND dimensoes = %s AND hash_do_texto = %s",
                (segundo, regra, chave, MODELO, DIMENSOES, resumo)).rowcount
            continue
        con.execute("INSERT INTO vetor_de_sentido_da_compra (chave_compra, modelo, dimensoes, vetor, hash_do_texto, vetor_sem_padrao, regra_sem_padrao) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chave_compra) DO UPDATE SET modelo = EXCLUDED.modelo, "
                    "dimensoes = EXCLUDED.dimensoes, vetor = EXCLUDED.vetor, hash_do_texto = EXCLUDED.hash_do_texto, "
                    "vetor_sem_padrao = EXCLUDED.vetor_sem_padrao, regra_sem_padrao = EXCLUDED.regra_sem_padrao, gravado_em = now()",
                    (chave, MODELO, DIMENSOES, primeiro, resumo, segundo, regra))
        gravados += 1
    return {"gravados": gravados, "sem_compra": len(linhas) - gravados}


def ler_vetores(con: Any, chaves: list[str]) -> dict[str, VetoresDaCompra]:
    """Os vetores prontos das compras pedidas, só os do modelo de hoje e do objeto de hoje (o do objeto que mudou fica de fora até a cópia noturna
    refazer). O segundo só vem quando é da regra de hoje. Os números viajam em binário: em texto, cada byte ocupa dois caracteres."""
    linhas = con.execute(
        "SELECT v.chave_compra, v.vetor, CASE WHEN v.regra_sem_padrao = %s THEN v.vetor_sem_padrao END AS segundo FROM vetor_de_sentido_da_compra v "
        "JOIN compra_publicada_do_orgao c ON c.chave_origem = v.chave_compra "
        "WHERE v.chave_compra = ANY(%s) AND v.modelo = %s AND v.dimensoes = %s AND v.hash_do_texto = md5(c.objeto)",
        (REGRA_SEM_PADRAO, chaves, MODELO, DIMENSOES), binary=True).fetchall()
    return {linha["chave_compra"]: VetoresDaCompra(aprontar(desempacotar(linha["vetor"])),
                                                   aprontar(desempacotar(linha["segundo"]), "compra_sem_padrao") if linha["segundo"] is not None else None)
            for linha in linhas}
