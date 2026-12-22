"""A busca por sentido da base de leitura do redator (item 0.1.4 do fluxo da compra, Decisão 91 de 22/12/2026, registro 1183).

Para que serve: a busca por palavras (contato/base_de_leitura.py) acha a compra antiga quando o pedido usa as palavras do portal, e falha
quando o servidor escreve com as palavras dele ("geladeira pequena" para frigobar, "veneno para ratos" para rodenticida). No conjunto
novo de 22/12/2026 ela achou 20 de 20 pedidos no texto do portal e 8 de 20 em paráfrase. Este módulo dá a cada compra e a cada pedido um
vetor de sentido (uma lista de 1.024 números em que textos de mesmo sentido ficam perto), e a base de leitura compara os dois.
O que consome: o modelo Amazon Titan Text Embeddings V2 no Bedrock da região us-east-1 (MODELO), já autorizado na conta, a US$ 0,02 por
milhão de tokens de entrada (lista oficial de preços da AWS, lida em 22/12/2026), e a tabela vetor_de_sentido_da_compra (migração 0038).
Quem usa:
- a cópia noturna (contato/lambdas/compras_copia.py), que fica fora da rede privada, calcula o vetor de cada compra nova ou mudada
  (preencher) e manda à função do banco gravar. A mesma função calcula vetores à mão (calcular), para a prova no Mac, que não tem a
  permissão do Bedrock;
- a tela (contato/tela_do_piloto.py), também fora da rede privada, calcula o vetor do pedido e chama base_de_leitura.buscar com ele;
- a função do banco do piloto (contato/lambdas/compras_banco.py), na rede privada e sem internet, só lê e grava os vetores, pelas
  operações vetor_de_sentido.pendentes e vetor_de_sentido.gravar, e compara na busca (vetores_das_compras e cosseno).
Como se prova: tests/test_vetor_de_sentido.py, e a prova com os pedidos reais em scripts/prova_da_busca_por_sentido.py.

Entrada: textos (o objeto de cada compra, ou o objeto do pedido novo).
Processamento: o texto perde os espaços repetidos e é cortado em TAMANHO_MAXIMO_DO_TEXTO caracteres. O Titan devolve o vetor já com
tamanho 1 (normalize), e por isso a semelhança de dois vetores é só a soma dos produtos (o cosseno), que vai de -1 a 1 e na prática fica
entre 0 (nada a ver) e 1 (mesmo sentido). O vetor viaja entre as funções em base64 dos 1.024 números de 4 bytes (4.096 bytes, ordem
little-endian) e fica assim no banco, numa coluna bytea.
Saída: o vetor, os tokens que o modelo contou e o custo em dólar, que sai do número de tokens devolvido pelo próprio Bedrock.
Nada aqui abre o banco sozinho: as funções que leem ou gravam recebem a conexão de quem chama.
"""
from __future__ import annotations

import base64
import math
import sys
import time
from array import array
from collections.abc import Callable, Iterable
from operator import mul
from typing import Any

from contato import nuvem

MODELO = "amazon.titan-embed-text-v2:0"
DIMENSOES = 1024                       # o padrão do Titan V2 (aceita 256, 512 e 1024)
PRECO_POR_MILHAO_DE_TOKENS = 0.02      # US$, lista oficial de preços da AWS lida em 22/12/2026 (US$ 0,00002 por mil tokens de entrada)
TAMANHO_MAXIMO_DO_TEXTO = 8000         # caracteres; o Titan V2 aceita até 50.000 caracteres ou 8.192 tokens, e o maior objeto local tem 2.314
TEXTOS_POR_CHAMADA = 200               # o máximo de textos da operação calcular (prova no Mac)
COMPRAS_POR_PAGINA = 100               # quantas compras sem vetor a função do banco devolve por vez
TEMPO_MAXIMO_DO_PREENCHIMENTO_S = 240  # a cópia noturna tem 600 s, e as outras partes dela levam até 390 s no pior caso
BYTES_POR_NUMERO = 4
OP_PENDENTES = "vetor_de_sentido.pendentes"
OP_GRAVAR = "vetor_de_sentido.gravar"

Invocar = Callable[[str, dict], dict]
Pedir = Callable[[str, dict], Any]


class VetorInvalido(ValueError):
    """O vetor não tem o tamanho, os números ou o modelo combinados."""


# ------------------------------------------------------------------------------------------------------------ o vetor em si

def texto_do_vetor(texto: str) -> str:
    """O texto que vai ao modelo: sem espaço repetido e cortado em TAMANHO_MAXIMO_DO_TEXTO caracteres."""
    return " ".join(str(texto).split())[:TAMANHO_MAXIMO_DO_TEXTO]


def custo_em_dolar(tokens: int) -> float:
    return tokens * PRECO_POR_MILHAO_DE_TOKENS / 1_000_000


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


# ---------------------------------------------------------------------------------------------------------- a chamada ao Titan

def calcular_um(texto: str, invocar: Invocar | None = None) -> tuple[array, int]:
    """O vetor de um texto e os tokens que o Bedrock contou. Texto vazio levanta VetorInvalido antes de chamar o modelo."""
    entrada = texto_do_vetor(texto)
    if not entrada:
        raise VetorInvalido("texto vazio nao tem vetor")
    resposta = (invocar or nuvem.invocar_modelo)(MODELO, {"inputText": entrada, "dimensions": DIMENSOES, "normalize": True})
    tokens = resposta.get("inputTextTokenCount")
    if not isinstance(tokens, int) or isinstance(tokens, bool) or tokens < 0:
        raise VetorInvalido("o modelo nao devolveu a contagem de tokens")
    return _normalizado(resposta.get("embedding") or ()), tokens


def calcular(textos: list[str], invocar: Invocar | None = None) -> dict:
    """Os vetores de até TEXTOS_POR_CHAMADA textos, em base64, na mesma ordem, com os tokens, o custo e o tempo medido."""
    if not isinstance(textos, list) or not 1 <= len(textos) <= TEXTOS_POR_CHAMADA or not all(
            isinstance(t, str) and texto_do_vetor(t) for t in textos):
        raise VetorInvalido(f"textos tem de ser uma lista de 1 a {TEXTOS_POR_CHAMADA} textos com alguma letra")
    inicio = time.perf_counter()
    vetores, tokens = [], 0
    for texto in textos:
        vetor, n = calcular_um(texto, invocar)
        vetores.append(para_base64(vetor))
        tokens += n
    return {"modelo": MODELO, "dimensoes": DIMENSOES, "vetores": vetores, "tokens": tokens, "custo_usd": round(custo_em_dolar(tokens), 8),
            "ms": round((time.perf_counter() - inicio) * 1000, 1)}


def preencher(pedir: Pedir, invocar: Invocar | None = None, relogio: Callable[[], float] = time.monotonic,
              tempo_maximo_s: float = TEMPO_MAXIMO_DO_PREENCHIMENTO_S) -> dict:
    """Calcula o vetor das compras que ainda não têm (ou cujo objeto mudou) e manda gravar, página por página, até acabar ou até o
    tempo máximo. A compra cujo vetor falha fica para a noite seguinte, e a página seguinte começa depois dela, para nada repetir sem
    fim. O limite de chamadas da conta (HTTP 429, nuvem.LimiteDoModelo) para tudo na primeira recusa (22/12/2026, Decisão 110): com a
    cota do Titan V2 em zero, a noite de 22/12 fez 294 chamadas e as 294 voltaram com 429. O que já foi calculado na página é gravado
    antes de parar. Devolve quantas foram gravadas, quantas falharam, quantas faltam, se parou pelo tempo ou pelo limite, os tokens e o
    custo."""
    inicio = relogio()
    depois_de: str | None = None
    gravadas, falhas, tokens = 0, [], 0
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
        lote = []
        for compra in compras:
            if relogio() - inicio > tempo_maximo_s:
                parou_pelo_tempo = True
                break
            depois_de = compra["chave_compra"]
            try:
                vetor, n = calcular_um(compra["texto"], invocar)
            except nuvem.LimiteDoModelo as erro:
                parou_pelo_limite = f"{compra['chave_compra']}: {str(erro)[:120]}"
                break
            except (VetorInvalido, nuvem.NuvemErro) as erro:
                falhas.append(f"{compra['chave_compra']}: {str(erro)[:120]}")
                continue
            tokens += n
            lote.append({"chave_compra": compra["chave_compra"], "hash_do_texto": compra["hash_do_texto"], "vetor": para_base64(vetor)})
        if lote:
            gravadas += int(pedir(OP_GRAVAR, {"modelo": MODELO, "dimensoes": DIMENSOES, "vetores": lote}).get("gravados", 0))
        if parou_pelo_tempo or parou_pelo_limite or len(compras) < COMPRAS_POR_PAGINA:
            break
    return {"gravados": gravadas, "falhas": len(falhas), "falhas_exemplos": falhas[:10], "faltavam": faltam or 0,
            "faltam": max(0, (faltam or 0) - gravadas), "parou_pelo_tempo": parou_pelo_tempo,
            "parou_pelo_limite": parou_pelo_limite is not None, "limite_recusou": parou_pelo_limite, "tokens": tokens,
            "custo_usd": round(custo_em_dolar(tokens), 8), "s": round(relogio() - inicio, 1)}


# ----------------------------------------------------------------------------------------- leitura e gravação (função do banco)

# A compra que entra é a mesma da base de leitura (compras_da_base): a que tem ao menos uma parte vigente. O resumo do objeto (md5) diz
# se o vetor guardado ainda é do objeto de hoje.
_PENDENTES = (
    "FROM compra_publicada_do_orgao c LEFT JOIN vetor_de_sentido_da_compra v ON v.chave_compra = c.chave_origem "
    "WHERE btrim(coalesce(c.objeto, '')) <> '' "
    "AND EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = c.chave_origem AND p.vigente) "
    "AND (v.chave_compra IS NULL OR v.modelo <> %(modelo)s OR v.dimensoes <> %(dimensoes)s OR v.hash_do_texto <> md5(c.objeto))")


def pendentes(con: Any, limite: int = COMPRAS_POR_PAGINA, depois_de: str | None = None) -> dict:
    """As compras sem vetor do modelo de hoje, ou com o objeto mudado, em ordem de chave, a partir de `depois_de`, e quantas faltam."""
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= COMPRAS_POR_PAGINA:
        raise VetorInvalido(f"limite tem de ser um inteiro de 1 a {COMPRAS_POR_PAGINA}")
    if depois_de is not None and (not isinstance(depois_de, str) or not 1 <= len(depois_de) <= 200):
        raise VetorInvalido("depois_de tem de ser a chave de uma compra")
    parametros = {"modelo": MODELO, "dimensoes": DIMENSOES, "depois_de": depois_de or "", "limite": limite}
    linhas = con.execute(f"SELECT c.chave_origem AS chave_compra, c.objeto AS texto, md5(c.objeto) AS hash_do_texto {_PENDENTES} "
                         "AND c.chave_origem > %(depois_de)s ORDER BY c.chave_origem LIMIT %(limite)s", parametros).fetchall()
    faltam = con.execute(f"SELECT count(*) AS n {_PENDENTES}", parametros).fetchone()["n"]
    return {"compras": [dict(linha) for linha in linhas], "faltam": int(faltam)}


def gravar(con: Any, modelo: object, dimensoes: object, vetores: object) -> dict:
    """Grava (ou troca) o vetor de cada compra. Só aceita o modelo e o tamanho de hoje, e só grava compra que existe. Nada é apagado."""
    if modelo != MODELO or dimensoes != DIMENSOES:
        raise VetorInvalido(f"so o modelo {MODELO} com {DIMENSOES} numeros e aceito")
    if not isinstance(vetores, list) or not 1 <= len(vetores) <= COMPRAS_POR_PAGINA:
        raise VetorInvalido(f"vetores tem de ser uma lista de 1 a {COMPRAS_POR_PAGINA} itens")
    linhas = []
    for item in vetores:
        if not isinstance(item, dict) or set(item) != {"chave_compra", "hash_do_texto", "vetor"} or not all(
                isinstance(item[k], str) and item[k] for k in ("chave_compra", "hash_do_texto")):
            raise VetorInvalido("cada vetor tem chave_compra, hash_do_texto e vetor (base64)")
        linhas.append((item["chave_compra"], item["hash_do_texto"], empacotar(de_base64(item["vetor"]))))
    existem = {linha["chave_origem"] for linha in con.execute(
        "SELECT chave_origem FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)", ([c for c, _, _ in linhas],)).fetchall()}
    gravados = 0
    for chave, resumo, dados in linhas:
        if chave not in existem:
            continue
        con.execute("INSERT INTO vetor_de_sentido_da_compra (chave_compra, modelo, dimensoes, vetor, hash_do_texto) "
                    "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (chave_compra) DO UPDATE SET modelo = EXCLUDED.modelo, "
                    "dimensoes = EXCLUDED.dimensoes, vetor = EXCLUDED.vetor, hash_do_texto = EXCLUDED.hash_do_texto, gravado_em = now()",
                    (chave, MODELO, DIMENSOES, dados, resumo))
        gravados += 1
    return {"gravados": gravados, "sem_compra": len(linhas) - gravados}


def vetores_das_compras(con: Any) -> dict[str, array]:
    """O vetor de cada compra, só quando é do modelo de hoje e do objeto de hoje (o vetor de objeto que mudou fica de fora até a cópia
    noturna refazer)."""
    linhas = con.execute(
        "SELECT v.chave_compra, v.vetor FROM vetor_de_sentido_da_compra v JOIN compra_publicada_do_orgao c ON c.chave_origem = v.chave_compra "
        "WHERE v.modelo = %s AND v.dimensoes = %s AND v.hash_do_texto = md5(c.objeto)", (MODELO, DIMENSOES)).fetchall()
    return {linha["chave_compra"]: desempacotar(linha["vetor"]) for linha in linhas}
