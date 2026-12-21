"""O lado do banco da busca fora de Contagem (item 0.1.4 do fluxo da compra, 19/12/2026, migração 0025).

Para que serve: a busca no portal nacional (contato/busca_fora_de_contagem.py) roda FORA da rede privada, e o banco só fala por estas
operações. Elas guardam a compra de fora com a esfera e o município de origem, medem a semelhança do objeto das candidatas com o
pedido pela mesma conta da base de leitura, e dizem quais compras o banco já tem, para a busca não baixar de novo.
O que consome: compra_publicada_do_orgao (migração 0025: origem, esfera, município, UF e código do IBGE), orgao_do_cliente (a lista de
órgãos do cliente) e as tabelas de partes (migração 0015) pela base de leitura.
Quem usa: a busca fora de Contagem, pelas operações compra_de_fora.gravar, compra_de_fora.semelhanca e compra_de_fora.guardadas.
Como se prova: tests/test_compra_de_fora.py e tests/test_busca_fora_de_contagem.py.

Entrada e saída de cada operação:
- gravar: recebe a compra como o portal a descreve (chave, CNPJ, órgão, esfera, município, UF...) e a grava com origem = 'busca_fora'. Repetir
  não duplica nem muda a linha. Recusa a compra de órgão que está na lista do cliente (isso é material de Contagem, e entraria sem
  indicação) e a esfera ou a UF que faltam. Devolve {"chave_compra", "gravada"}.
- semelhanca: recebe o objeto do pedido e a lista de objetos das candidatas. Devolve a semelhança de cada uma (cobertura ponderada, a
  mesma de base_de_leitura.cobertura, com os pesos tirados das compras de Contagem e o radical que só bate pelo radical valendo
  FRACAO_DO_SO_RADICAL, como na semelhança das compras de Contagem), se o órgão dela é de Contagem, e as palavras do pedido da mais rara
  para a mais comum, com o peso, para a busca no portal usar as que distinguem o assunto.
- guardadas: recebe as chaves e devolve, das que o banco já tem com partes vigentes, os tipos de parte seguros de cada uma.
- estado (item 0.1.13, 20/12/2026): recebe as compras que a busca da captação achou ({"chave", "cnpj"}), o tipo pedido e se quer o trecho.
  Devolve, para cada chave, se o órgão é de Contagem (está na lista do cliente), se o banco já guarda a compra, se ela já tem arquivo lido
  (alguma parte vigente) e os tipos de parte seguros. Com com_trecho, devolve também o começo do texto da primeira compra da lista que já tem
  parte (a do tipo pedido, se houver). A tela usa a resposta duas vezes: para decidir se baixa na hora e, depois, para saber se o texto chegou.
"""
from __future__ import annotations

import re
from typing import Any

from contato import base_de_leitura, db
from contato.base_de_leitura import cobertura, palavras

ESFERAS = ("municipal", "estadual", "federal", "distrital")
MAXIMO_DE_CANDIDATAS = 200
MAXIMO_DO_OBJETO = 2000
PALAVRA_DA_BUSCA = re.compile(r"[^\W\d_]{4,}")
CHAVE = re.compile(r"^\d{14}-[12]-\d+/\d{4}$")   # 1 = compra, 2 = contrato (numeroControlePNCP)


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


def _texto(valor: Any, nome: str, maximo: int, obrigatorio: bool = False) -> str | None:
    if valor is None:
        if obrigatorio:
            raise EntradaInvalida(f"{nome} e obrigatorio")
        return None
    if not isinstance(valor, str) or (obrigatorio and not valor.strip()):
        raise EntradaInvalida(f"{nome} tem de ser um texto")
    return valor[:maximo]


def _inteiro(valor: Any, nome: str) -> int | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise EntradaInvalida(f"{nome} tem de ser um inteiro")
    return valor


CAMPOS = {"chave_origem", "cnpj_orgao", "orgao", "unidade", "unidade_codigo", "ano_da_compra", "numero_da_compra", "modalidade", "modalidade_nome",
          "objeto", "situacao", "cancelada", "publicada_em", "atualizada_no_portal_em", "link_do_portal", "esfera", "municipio", "uf",
          "codigo_ibge", "valor_estimado", "valor_final"}


def gravar(con: db.Conexao, *, compra: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(compra, dict) or set(compra) - CAMPOS:
        raise EntradaInvalida(f"compra tem de ser um objeto com os campos {sorted(CAMPOS)}")
    chave = _texto(compra.get("chave_origem"), "chave_origem", 60, True)
    if not CHAVE.match(chave):
        raise EntradaInvalida("chave_origem tem de ser o numero de controle do portal (CNPJ-1-SEQUENCIAL/ANO, ou CNPJ-2-SEQUENCIAL/ANO para o contrato)")
    cnpj = _texto(compra.get("cnpj_orgao"), "cnpj_orgao", 14, True)
    if not re.fullmatch(r"\d{14}", cnpj) or chave[:14] != cnpj:
        raise EntradaInvalida("cnpj_orgao tem de ter 14 digitos e ser o da chave")
    esfera = compra.get("esfera")
    if esfera not in ESFERAS:
        raise EntradaInvalida(f"esfera tem de ser uma de {list(ESFERAS)}")
    uf = _texto(compra.get("uf"), "uf", 2, True)
    ibge = _texto(compra.get("codigo_ibge"), "codigo_ibge", 7)
    if not re.fullmatch(r"[A-Z]{2}", uf) or (ibge is not None and not re.fullmatch(r"\d{7}", ibge)):
        raise EntradaInvalida("uf tem 2 letras maiusculas e codigo_ibge 7 digitos")
    cancelada = _inteiro(compra.get("cancelada", 0), "cancelada")
    if cancelada not in (0, 1):
        raise EntradaInvalida("cancelada tem de ser 0 ou 1")
    agora = db.agora_iso()
    with db.escrever(con):
        if con.execute("SELECT 1 FROM orgao_do_cliente WHERE cnpj = %s AND situacao = 'incluido'", (cnpj,)).fetchone():
            raise EntradaInvalida("o orgao esta na lista do cliente: e material de Contagem, nao de fora")
        existente = con.execute("SELECT origem FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave,)).fetchone()
        if existente is not None:
            return {"chave_compra": chave, "gravada": False, "origem": existente["origem"]}
        con.execute(
            "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade_codigo, unidade, ano_da_compra, numero_da_compra, "
            "modalidade, modalidade_nome, objeto, valor_estimado, valor_final, situacao, cancelada, publicada_em, atualizada_no_portal_em, "
            "link_do_portal, lido_em, atualizado_em, origem, esfera, municipio, uf, codigo_ibge) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'busca_fora', %s, %s, %s, %s)",
            (chave, cnpj, _texto(compra.get("orgao"), "orgao", 200), _texto(compra.get("unidade_codigo"), "unidade_codigo", 40),
             _texto(compra.get("unidade"), "unidade", 200), _inteiro(compra.get("ano_da_compra"), "ano_da_compra"),
             _texto(compra.get("numero_da_compra"), "numero_da_compra", 40), _inteiro(compra.get("modalidade"), "modalidade"),
             _texto(compra.get("modalidade_nome"), "modalidade_nome", 80), _texto(compra.get("objeto"), "objeto", MAXIMO_DO_OBJETO),
             compra.get("valor_estimado"), compra.get("valor_final"), _texto(compra.get("situacao"), "situacao", 80), cancelada,
             _texto(compra.get("publicada_em"), "publicada_em", 40), _texto(compra.get("atualizada_no_portal_em"), "atualizada_no_portal_em", 40),
             _texto(compra.get("link_do_portal"), "link_do_portal", 300), agora, agora, esfera,
             _texto(compra.get("municipio"), "municipio", 120), uf, ibge))
    return {"chave_compra": chave, "gravada": True, "origem": "busca_fora"}


def semelhanca(con: db.Conexao, *, objeto: str, candidatas: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(objeto, str) or not objeto.strip() or len(objeto) > MAXIMO_DO_OBJETO:
        raise EntradaInvalida(f"objeto tem de ser um texto de 1 a {MAXIMO_DO_OBJETO} caracteres")
    if not isinstance(candidatas, list) or len(candidatas) > MAXIMO_DE_CANDIDATAS or not all(
            isinstance(c, dict) and set(c) == {"chave_compra", "objeto", "cnpj_orgao"} and isinstance(c["objeto"], str) for c in candidatas):
        raise EntradaInvalida(f"candidatas tem de ser uma lista de ate {MAXIMO_DE_CANDIDATAS} com chave_compra, objeto e cnpj_orgao")
    # O mesmo pedido e o mesmo peso da base de leitura (palavras do objeto sem endereço e sem algarismo, peso pela raridade nos documentos
    # de Contagem), para escolher as palavras mandadas ao portal e para medir a semelhança das candidatas.
    pedido = base_de_leitura.palavras_do_pedido(con, objeto)
    de_contagem = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    peso, _ = base_de_leitura.peso_do_pedido(con, pedido, de_contagem)
    surface = list(dict.fromkeys(m.lower() for m in PALAVRA_DA_BUSCA.findall(base_de_leitura.sem_endereco(objeto))))
    por_palavra = palavras(con, surface)
    ranque = []
    for ordem, (p, radicais) in enumerate(zip(surface, por_palavra, strict=True)):
        radicais = radicais.intersection(pedido)
        if radicais:
            ranque.append((-max(peso(r) for r in radicais), ordem, p))
    ranque.sort()
    nos_orgaos = {r["cnpj"] for r in con.execute("SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido'").fetchall()}
    objetos = [c["objeto"] for c in candidatas]
    formas_do_pedido = base_de_leitura.formas_do_pedido(con, objeto)
    medidas = [round(cobertura(pedido, conj, peso, formas_do_pedido=formas_do_pedido, formas_do_outro=formas), base_de_leitura.CASAS)
               for conj, formas in zip(palavras(con, objetos), base_de_leitura.formas(con, objetos), strict=True)]
    return {
        "palavras_do_pedido": [{"palavra": p, "peso": round(-n, 4)} for n, _, p in ranque],
        "candidatas": [{"chave_compra": c["chave_compra"], "semelhanca": medida, "de_contagem": c["cnpj_orgao"] in nos_orgaos}
                       for c, medida in zip(candidatas, medidas, strict=True)],
    }


def guardadas(con: db.Conexao, *, chaves: list[str]) -> dict[str, Any]:
    if not isinstance(chaves, list) or len(chaves) > MAXIMO_DE_CANDIDATAS or not all(isinstance(c, str) for c in chaves):
        raise EntradaInvalida(f"chaves tem de ser uma lista de ate {MAXIMO_DE_CANDIDATAS} textos")
    linhas = con.execute(
        "SELECT chave_compra, array_agg(DISTINCT tipo) AS tipos FROM parte_do_documento_da_compra "
        "WHERE vigente AND separacao = 'segura' AND chave_compra = ANY(%s) GROUP BY chave_compra", (chaves,)).fetchall()
    conhecidas = {r["chave_origem"] for r in con.execute(
        "SELECT chave_origem FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)", (chaves,)).fetchall()}
    por_chave = {r["chave_compra"]: sorted(r["tipos"]) for r in linhas}
    return {"guardadas": {c: {"tipos_seguros": por_chave.get(c, [])} for c in chaves if c in conhecidas}}


MAXIMO_DO_ESTADO = 60
TAMANHO_DO_TRECHO = 1200


def estado(con: db.Conexao, *, compras: list[dict[str, Any]], tipo: str | None = None, com_trecho: bool = False) -> dict[str, Any]:
    """Para a tela que busca nos dois bancos (item 0.1.13): se cada compra de fora é de órgão de Contagem, se o banco já a guarda e se já tem
    arquivo lido. Arquivo lido é a parte vigente da busca fora de Contagem (parte_do_documento_da_compra) ou o texto guardado pela Decisão 66
    (texto_da_compra_de_fora, contato/texto_de_fora.py: o que o navegador de um servidor baixou ou o que a noite leu). Com com_trecho, o
    começo (TAMANHO_DO_TRECHO caracteres) do texto da primeira compra da lista que tem arquivo lido, das partes ou do texto guardado."""
    if not isinstance(compras, list) or len(compras) > MAXIMO_DO_ESTADO or not all(
            isinstance(c, dict) and set(c) == {"chave", "cnpj"} and isinstance(c["chave"], str) and 1 <= len(c["chave"]) <= 80
            and (c["cnpj"] is None or (isinstance(c["cnpj"], str) and re.fullmatch(r"\d{14}", c["cnpj"]))) for c in compras):
        raise EntradaInvalida(f"compras tem de ser uma lista de ate {MAXIMO_DO_ESTADO} objetos com chave (texto) e cnpj (14 digitos ou nulo)")
    if tipo is not None and tipo not in base_de_leitura.TIPOS_DA_REDACAO:
        raise EntradaInvalida(f"tipo tem de ser um de {list(base_de_leitura.TIPOS_DA_REDACAO)}")
    if not isinstance(com_trecho, bool):
        raise EntradaInvalida("com_trecho tem de ser verdadeiro ou falso")
    chaves = [c["chave"] for c in compras]
    de_contagem = {r["cnpj"] for r in con.execute("SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido' AND cnpj = ANY(%s)",
                                                  ([c["cnpj"] for c in compras if c["cnpj"]],)).fetchall()}
    guardadas = {r["chave_origem"] for r in con.execute(
        "SELECT chave_origem FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s)", (chaves,)).fetchall()}
    partes = {r["chave_compra"]: r for r in con.execute(
        "SELECT chave_compra, count(*) AS partes, array_agg(DISTINCT tipo) FILTER (WHERE separacao = 'segura') AS tipos "
        "FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = ANY(%s) GROUP BY chave_compra", (chaves,)).fetchall()}
    textos = {r["chave_compra"] for r in con.execute(
        "SELECT DISTINCT chave_compra FROM texto_da_compra_de_fora WHERE chave_compra = ANY(%s)", (chaves,)).fetchall()}
    saida = {c["chave"]: {"de_contagem": c["cnpj"] in de_contagem, "guardada": c["chave"] in guardadas,
                          "tem_arquivo_lido": c["chave"] in partes or c["chave"] in textos,
                          "tipos_seguros": sorted(t for t in (partes[c["chave"]]["tipos"] or []) if t) if c["chave"] in partes else []}
             for c in compras}
    trecho = None
    primeira = next((c for c in chaves if c in partes or c in textos), None)
    if com_trecho and primeira in partes:
        # a parte do tipo pedido primeiro, depois a parte segura de outro tipo, depois a primeira que houver, sempre na ordem do documento
        linha = con.execute(
            "SELECT chave_compra, sequencial_documento, tipo, titulo, pagina_inicial, pagina_final, left(texto, %s) AS texto "
            "FROM parte_do_documento_da_compra WHERE vigente AND chave_compra = %s "
            "ORDER BY (tipo = %s AND separacao = 'segura') DESC, (separacao = 'segura') DESC, sequencial_documento, ordem LIMIT 1",
            (TAMANHO_DO_TRECHO, primeira, tipo or "")).fetchone()
        trecho = {"chave_compra": linha["chave_compra"], "tipo": linha["tipo"], "titulo": linha["titulo"],
                  "paginas": [linha["pagina_inicial"], linha["pagina_final"]], "texto": " ".join((linha["texto"] or "").split()),
                  "origem": "partes"}
    elif com_trecho and primeira is not None:
        # o texto que a noite leu antes do que veio de navegador, e o primeiro arquivo da lista do portal
        linha = con.execute(
            "SELECT chave_compra, tipo_documento_nome, titulo, paginas, origem, left(texto, %s) AS texto FROM texto_da_compra_de_fora "
            "WHERE chave_compra = %s ORDER BY (origem = 'noite') DESC, sequencial_documento LIMIT 1", (TAMANHO_DO_TRECHO, primeira)).fetchone()
        trecho = {"chave_compra": linha["chave_compra"], "tipo": None,
                  "titulo": " · ".join(x for x in (linha["tipo_documento_nome"], linha["titulo"]) if x) or None,
                  "paginas": None, "paginas_do_arquivo": linha["paginas"], "texto": " ".join((linha["texto"] or "").split()),
                  "origem": linha["origem"]}
    return {"compras": saida, "trecho": trecho}
