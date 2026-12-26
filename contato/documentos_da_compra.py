"""O lado do banco da leitura dos documentos das compras (pacote 1 da ligação do plano, 18/12/2026, migração 0009).

Entrada: a conexão do banco do piloto (a função carga-mapa-compras-banco abre) e o que a função dos leitores (fora da rede
privada, contato/documentos_da_compra_leitor.py) leu do portal: a lista de arquivos de uma compra e, de cada arquivo lido, a
situação e as citações da linha do plano anual (contato/referencia_ao_plano.py).
O que acontece:
1- pendentes: devolve as compras que ainda precisam de leitura, sem lista de arquivos nenhuma de outra compra. Precisa de
   leitura a compra sem linha em leitura_de_documentos_da_compra, a que ficou em 'pendente' ou 'erro' e a que o portal
   atualizou depois da última lista lida. Junto vai, de cada uma, o que já foi lido (sequencial e situação de cada arquivo), para
   o leitor não baixar de novo um arquivo de situação final. Desde 19/12/2026 a fila só traz compra de órgão 'incluido' em
   orgao_do_cliente. A compra de órgão em 'excecao' ou 'duvida' (ou sem linha na lista) sai da fila sem que nada seja escrito ou
   apagado, e a resposta conta quantas saíram por situação do órgão (puladas_fora_da_lista). O motivo fica na linha do órgão. Se uma
   pessoa incluir o órgão, a compra volta sozinha para a fila. Desde 24/12/2026 aceita sem_termo_lidas_antes_de: a compra sem termo de
   referência seguro cuja lista foi lida antes desse instante volta uma vez, no fim da fila, porque o leitor passou a achar pelo título o
   termo que o órgão publicou como "Outros Documentos". Só o disparo à mão manda o campo, e a rodada da noite não o tem.
2- gravar: uma compra por chamada, repetir não duplica. Nada é apagado (o papel da função só tem SELECT, INSERT e UPDATE). Lista que falhou
   (404, por exemplo) grava a compra em 'erro' com o motivo, e ela só volta depois da espera da configuração. A lista que nem
   respondeu (motivo começando por MOTIVO_SEM_RESPOSTA) também fica em 'erro', mas volta na rodada seguinte, sem a espera (19/12/2026).
   anotar_recusa (25/12/2026) conta as vezes que o portal recusou a compra (401, 403, 429, 451, 5xx ou página de verificação). Com uma ela
   volta na rodada seguinte, no fim da fila. Com duas entra na lista das recusadas, que contar mostra em recusadas_pelo_portal, e só volta
   depois da espera ou quando o portal atualiza a compra. A leitura completa da compra zera a conta.
   Grava a lista, o estado de cada arquivo e as citações dele, e calcula a
   situação da compra pelos arquivos que o banco tem.
2.1- gravar_texto (migração 0013, 18/12/2026): uma chamada por arquivo, logo depois do gravar da compra, com o texto inteiro que o
   leitor tirou do arquivo (até MAXIMO_DO_TEXTO caracteres). O texto vai para texto_do_documento_da_compra, de onde a busca da tela
   o lê, e as palavras dele entram em palavra_dos_documentos (a lista que a busca usa para tolerar erro de digitação). O arquivo
   de situação final que ainda não tem o texto guardado (leitura anterior à migração) conta como pendente e é lido de novo.
2.2- a guarda do texto (migração 0023, 19/12/2026): gravar_texto recebe também o método que tirou o texto (pdfminer, pdftotext,
   tesseract_por_0_90_180_270...) e mede o texto com contato/qualidade_do_texto.py, o mesmo código do script do Mac (PR 194). O
   texto só entra se for bom e, quando já existe texto bom, só se não for pior que ele (qualidade_do_texto.deve_trocar). O texto de
   fonte quebrada, ilegível ou vazio não entra e põe o arquivo na fila da leitura de imagem (contato/fila_da_leitura_de_imagem.py), e
   o arquivo da fila não volta para o leitor. O gravar também põe na fila o arquivo escaneado, o grande demais e o de formato não
   lido. A medida (método, legibilidade, lixo, páginas, páginas ruins, ilegível, fonte quebrada e data) fica na própria linha de
   texto_do_documento_da_compra. medir_textos mede os textos que ainda não têm medida, um lote por chamada, e gravar_medidas recebe
   a medida e o método dos textos que o Mac subiu (scripts/carga_das_medidas_do_texto.py), conferidos pelo md5 do texto.
2.3- o arquivo misto (23/12/2026): gravar_texto aceita paginas_sem_texto, os números das páginas que o leitor viu escaneadas num arquivo
   que tem texto nas outras. O texto entra pela guarda de sempre, e o arquivo entra na fila da leitura de imagem com o motivo
   "escaneado" enquanto alguma dessas páginas estiver vazia no texto guardado. Ele reusa a fila que existe, sem coluna nem motivo novo.
3- contar e citacoes: só leem. A contagem mostra as compras por situação e as citações, e a lista mostra as citações de um item
   ou de um plano, com o número e a modalidade da compra (a prova dos itens 208, 125 e 549 de Contagem).
Saída: dicionários simples, que a função do banco devolve como JSON. Do edital ficam as citações e, desde a migração 0013, o texto
(só para a busca da tela, em texto_do_documento_da_compra). Nada de assinatura, nome de servidor nem PDF.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
import string
from typing import Any

from psycopg.types.json import Jsonb

from contato import db
from contato import fila_da_leitura_de_imagem as fila
from contato import qualidade_do_texto as qualidade
from contato.codigo_html_no_texto import sem_codigo_html
from contato.cpf_no_texto import sem_cpf
from contato.partes_do_documento_da_compra import paginas_do_texto
from contato.numeros_em_duvida import ForaDoFormato, conferir_o_formato
from contato.referencia_ao_plano import (CITOU, ESCANEADO, FALHOU, FORMATO_NAO_LIDO, GRANDE_DEMAIS, NAO_CITOU,
                                         SITUACOES_DO_ARQUIVO, pagina_tem_texto)
from contato.porta_do_cpf import corta_sem_cpf

LIMITE_DE_PENDENTES = 500
LIMITE_DAS_CITACOES = 100
MAXIMO_DO_TITULO = 120
MAXIMO_DO_MOTIVO = 300
MAXIMO_DE_ARQUIVOS = 200
MAXIMO_DE_CITACOES_POR_ARQUIVO = 50
MAXIMO_DO_TEXTO = 1_500_000        # caracteres: o maior edital de Contagem lido até hoje tem 1,7 milhão, e o tsvector do Postgres aguenta 1 MB
MAXIMO_DE_PALAVRAS_NOVAS = 120_000
COM_TEXTO = "EXISTS (SELECT 1 FROM texto_do_documento_da_compra t WHERE t.chave_compra = d.chave_compra AND t.sequencial_documento = d.sequencial_documento)"
NA_FILA = ("EXISTS (SELECT 1 FROM leitura_de_imagem_do_documento f WHERE f.chave_compra = d.chave_compra "
           "AND f.sequencial_documento = d.sequencial_documento)")
COM_TEXTO_OU_NA_FILA = f"({COM_TEXTO} OR {NA_FILA})"   # o arquivo que o leitor não precisa ler de novo
METODO = re.compile(r"^[a-z0-9_+]{1,60}$")
MD5 = re.compile(r"^[0-9a-f]{32}$")
MAXIMO_DE_MEDIDAS = 500
METODO_DO_LEITOR = "pdfminer"     # o método da função dos leitores. Os outros (OCR, pdftotext) vêm da leitura de imagem ou do Mac
MOTIVOS_DE_TEXTO = ("fonte_quebrada", "ilegivel", "vazio")   # os motivos da fila que um texto bom de qualquer método resolve
LIMITE_DA_MEDIDA = 50
MAXIMO_DA_MEDIDA = 200
# 2 milhões de caracteres por chamada: a medida faz 5,7 milhões por segundo no Mac (55 milhões em 9,7 s, 19/12/2026). A função do banco
# tem 256 MB, uns 15% de um vCPU, e a hipótese é ela ser 15 a 20 vezes mais lenta: uns 6 s, dentro dos 30 s dela.
CARACTERES_POR_MEDIDA = 2_000_000
SITUACOES_PARA_A_FILA = (ESCANEADO, GRANDE_DEMAIS, FORMATO_NAO_LIDO)
SITUACOES_DA_COMPRA = ("citou", "nao_citou", "escaneado", "sem_arquivo", "nao_lido", "erro", "pendente")


_DOBRA = str.maketrans("ÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇáàâãäéèêëíìîïóòôõöúùûüç" + string.ascii_uppercase,
                       "aaaaaeeeeiiiiooooouuuuc" * 2 + string.ascii_lowercase)


class EntradaInvalida(ValueError):
    """O pedido não segue o formato combinado."""


ESPERA_PADRAO_DA_LISTA_DIAS = 7   # só vale quando o leitor não manda a da configuração (instancias/compras.toml, [leitor])
# O começo do motivo da lista que nem chegou a responder (rede, nome do host, TLS ou tempo esgotado): o leitor grava
# "o pedido falhou (URLError: ...)". Essa lista volta na rodada seguinte, sem a espera, porque a falha não é da compra. Em 19/12/2026,
# entre 20:39 e 21:02, metade dos pedidos da função dos leitores ao portal falhou assim, e 18 compras ficariam presas 7 dias.
MOTIVO_SEM_RESPOSTA = "o pedido falhou"
# A compra que o portal recusa. A recusa não deixava nada no banco, e toda rodada parava outra vez na mesma compra (25/12/2026). A conta mora no motivo da lista:
# "o portal recusou 2 vezes: HTTP 500 no arquivo 3".
MOTIVO_DE_RECUSA = "o portal recusou"
RECUSAS_PARA_A_LISTA = 2
MAXIMO_DA_RECUSA = 200
LIMITE_DAS_RECUSADAS = 50
_CONTA_DAS_RECUSAS = re.compile(rf"{MOTIVO_DE_RECUSA} (\d+) vez")


def _corte_da_espera(dias: int) -> str:
    """O instante, no mesmo formato de db.agora_iso(), antes do qual uma lista que falhou pode ser tentada de novo."""
    return (dt.datetime.now(db.FUSO) - dt.timedelta(days=dias)).isoformat(timespec="seconds")


_JA_RECUSADA = f"COALESCE(starts_with(l.lista_motivo, '{MOTIVO_DE_RECUSA} '), FALSE)"
_RECUSADA_UMA_VEZ = f"starts_with(l.lista_motivo, '{MOTIVO_DE_RECUSA} 1 vez:')"
_NA_LISTA_DAS_RECUSADAS = f"(l.situacao = 'erro' AND {_JA_RECUSADA} AND NOT {_RECUSADA_UMA_VEZ})"
# a que volta na rodada seguinte: a que ficou pela metade, a que o portal não respondeu e a recusada uma vez só
_VOLTA_SEM_ESPERA = ("(l.situacao = 'pendente' OR (l.situacao = 'erro' AND (l.lista_motivo IS NULL "
                     f"OR starts_with(l.lista_motivo, '{MOTIVO_SEM_RESPOSTA}') OR {_RECUSADA_UMA_VEZ})))")
_PRECISA_DE_LEITURA = (
    "(l.chave_compra IS NULL OR l.atualizada_no_portal_em IS DISTINCT FROM c.atualizada_no_portal_em "
    f"OR {_VOLTA_SEM_ESPERA} OR (l.situacao = 'erro' AND l.lista_lida_em <= %s) "
    "OR EXISTS (SELECT 1 FROM documento_da_compra d WHERE d.chave_compra = c.chave_origem AND d.situacao IN ('citou', 'nao_citou') AND NOT "
    + COM_TEXTO_OU_NA_FILA + "))")


# A compra só é lida quando o órgão dela está 'incluido' na lista do cliente (19/12/2026).
_DO_ORGAO_INCLUIDO = "EXISTS (SELECT 1 FROM orgao_do_cliente o WHERE o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido')"


# A carga das compras de 2024 e 2025 (Decisão 134, 23/12/2026). O piloto lia desde 01/01/2026, então a compra publicada antes disso é da
# carga. A revogada, anulada ou suspensa dela não tem documento lido, e sem documento não entra na base de leitura (Decisão 167). A regra
# olha a situação de hoje: a suspensa que voltar a valer entra sozinha. A compra de 2026 em diante segue como era.
INICIO_DO_PILOTO = "2026-01-01"
SITUACOES_FORA_DA_CARGA = ("Revogada", "Anulada", "Suspensa")
_DE_ANTES_DO_PILOTO = f"COALESCE(c.publicada_em < '{INICIO_DO_PILOTO}', FALSE)"
_NAO_VALE = "COALESCE(c.situacao IN (" + ", ".join(f"'{s}'" for s in SITUACOES_FORA_DA_CARGA) + "), FALSE)"
_FORA_PELA_SITUACAO = f"({_DE_ANTES_DO_PILOTO} AND {_NAO_VALE})"
# A compra da carga que ainda não foi lida até o fim: a que nunca foi tentada, a que ficou pela metade e a que o portal não respondeu.
# Quando não sobra nenhuma, a carga acabou. A lista com erro de verdade (404) e a recusada duas vezes não seguram a carga: elas têm a espera delas.
_DA_CARGA = f"({_DE_ANTES_DO_PILOTO} AND (l.chave_compra IS NULL OR {_VOLTA_SEM_ESPERA}))"


# A compra já lida que volta para a lista ser pedida de novo (24/12/2026): a lida antes do instante pedido, sem termo de referência seguro. Gravada a
# leitura nova, a hora dela passa do instante e a compra sai da fila, com ou sem termo achado. O instante nulo não traz nenhuma.
_VOLTA_SEM_TERMO = (
    "(l.lista_lida_em < %s::text AND NOT EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = c.chave_origem AND p.vigente "
    "AND p.separacao = 'segura' AND p.tipo = 'termo_de_referencia'))")


def _instante(valor: Any) -> str | None:
    """O instante no mesmo formato e no mesmo fuso de lista_lida_em, para os dois se compararem como texto. A hora que ainda não chegou é recusada: a
    leitura nova ficaria antes dela, e cada repetição pediria todas as listas de novo."""
    if valor is None:
        return None
    try:
        lido = dt.datetime.fromisoformat(valor)
    except (TypeError, ValueError):
        lido = None
    if lido is None or lido.tzinfo is None:
        raise EntradaInvalida("sem_termo_lidas_antes_de tem de ser uma data e hora ISO com o fuso, como 2026-12-26T10:00:00-03:00")
    if lido > dt.datetime.now(db.FUSO):
        raise EntradaInvalida("sem_termo_lidas_antes_de tem de ser uma hora que já passou")
    return lido.astimezone(db.FUSO).isoformat(timespec="seconds")


def pendentes(con: db.Conexao, limite: int, cnpj: str | None = None, espera_dias: int = ESPERA_PADRAO_DA_LISTA_DIAS,
              com_carga: bool = True, sem_termo_lidas_antes_de: str | None = None) -> dict:
    """A fila da leitura. As compras da carga vêm depois das outras, para a compra nova do dia não esperar por elas, e `da_carga` conta
    quantas ainda não foram lidas até o fim. Com com_carga falso elas não vêm na lista nem no total, mas `da_carga` conta do mesmo jeito.
    As que voltam só para a lista ser pedida de novo (sem_termo_lidas_antes_de) vêm depois de todas, e a que o portal já recusou é a última: se ela
    parar a rodada outra vez, as outras já foram lidas. A da lista das recusadas não vem enquanto a espera não passa."""
    corte = _corte_da_espera(espera_dias)
    antes_de = _instante(sem_termo_lidas_antes_de)
    vem = f" AND NOT {_FORA_PELA_SITUACAO}" + ("" if com_carga else f" AND NOT {_DA_CARGA}")
    na_espera = (f"COALESCE({_NA_LISTA_DAS_RECUSADAS} AND l.lista_lida_em > %s "
                 "AND l.atualizada_no_portal_em IS NOT DISTINCT FROM c.atualizada_no_portal_em, FALSE)")
    precisa = f"(({_PRECISA_DE_LEITURA} OR {_VOLTA_SEM_TERMO}) AND NOT {na_espera})"
    linhas = con.execute(
        "SELECT c.chave_origem, c.cnpj_orgao, c.atualizada_no_portal_em FROM compra_publicada_do_orgao c "
        "LEFT JOIN leitura_de_documentos_da_compra l ON l.chave_compra = c.chave_origem "
        "WHERE c.origem = 'contagem' AND (%s::text IS NULL OR c.cnpj_orgao = %s) AND " + _DO_ORGAO_INCLUIDO + " AND " + precisa + vem + " "
        f"ORDER BY {_JA_RECUSADA}, NOT COALESCE({_PRECISA_DE_LEITURA}, FALSE), {_DA_CARGA}, c.chave_origem LIMIT %s",
        (cnpj, cnpj, corte, antes_de, corte, corte, limite)).fetchall()
    chaves = [l["chave_origem"] for l in linhas]
    lidos: dict[str, list[dict]] = {k: [] for k in chaves}
    for d in con.execute(
            "SELECT d.chave_compra, d.sequencial_documento, d.situacao FROM documento_da_compra d WHERE d.chave_compra = ANY(%s) "
            f"AND d.situacao <> %s AND (d.situacao NOT IN ('citou', 'nao_citou') OR {COM_TEXTO_OU_NA_FILA}) "
            "ORDER BY d.chave_compra, d.sequencial_documento", (chaves, FALHOU)).fetchall():
        lidos[d["chave_compra"]].append({"sequencial_documento": int(d["sequencial_documento"]), "situacao": d["situacao"]})
    total = con.execute(
        "SELECT COUNT(*) AS n FROM compra_publicada_do_orgao c LEFT JOIN leitura_de_documentos_da_compra l "
        "ON l.chave_compra = c.chave_origem WHERE c.origem = 'contagem' AND (%s::text IS NULL OR c.cnpj_orgao = %s) AND " + _DO_ORGAO_INCLUIDO + " AND "
        + precisa + vem, (cnpj, cnpj, corte, antes_de, corte)).fetchone()["n"]
    carga = con.execute(
        f"SELECT COUNT(*) FILTER (WHERE NOT {_NAO_VALE}) AS faltam, COUNT(*) FILTER (WHERE {_NAO_VALE}) AS fora FROM compra_publicada_do_orgao c "
        "LEFT JOIN leitura_de_documentos_da_compra l ON l.chave_compra = c.chave_origem "
        f"WHERE c.origem = 'contagem' AND (%s::text IS NULL OR c.cnpj_orgao = %s) AND {_DO_ORGAO_INCLUIDO} AND {_DA_CARGA}", (cnpj, cnpj)).fetchone()
    puladas = con.execute(
        "SELECT COALESCE(o.situacao, 'fora_da_tabela') AS situacao, COUNT(*) AS n FROM compra_publicada_do_orgao c "
        "LEFT JOIN leitura_de_documentos_da_compra l ON l.chave_compra = c.chave_origem "
        "LEFT JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao "
        "WHERE c.origem = 'contagem' AND (%s::text IS NULL OR c.cnpj_orgao = %s) AND NOT " + _DO_ORGAO_INCLUIDO + " AND " + _PRECISA_DE_LEITURA + " "
        "GROUP BY 1 ORDER BY 1", (cnpj, cnpj, corte)).fetchall()
    return {"total_pendentes": int(total), "da_carga": int(carga["faltam"]), "da_carga_fora_pela_situacao": int(carga["fora"]),
            "puladas_fora_da_lista": {l["situacao"]: int(l["n"]) for l in puladas}, "compras": [
        {"chave_compra": l["chave_origem"], "atualizada_no_portal_em": l["atualizada_no_portal_em"], "arquivos_lidos": lidos[l["chave_origem"]]}
        for l in linhas]}


def _texto(valor: Any, maximo: int) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise EntradaInvalida("campo de texto com outro tipo")
    return valor[:maximo]


def _inteiro_ou_nulo(valor: Any) -> int | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise EntradaInvalida("campo inteiro com outro tipo")
    return valor


def situacao_da_compra(situacoes: list[str], arquivos_na_lista: int, completa: bool, lista_falhou: bool = False) -> str:
    """A situação da compra pelos arquivos que o banco tem. Erro vence citou, que vence escaneado, que vence nao_lido, que vence nao_citou."""
    if lista_falhou:
        return "erro"
    if not completa:
        return "pendente"
    if FALHOU in situacoes:
        return "erro"
    if CITOU in situacoes:
        return "citou"
    if arquivos_na_lista == 0 and not situacoes:
        return "sem_arquivo"
    if ESCANEADO in situacoes:
        return "escaneado"
    if FORMATO_NAO_LIDO in situacoes or GRANDE_DEMAIS in situacoes:
        return "nao_lido"
    if NAO_CITOU in situacoes:
        return "nao_citou"
    return "pendente"  # a lista tinha arquivo e nenhum foi lido: a compra volta na próxima rodada


def gravar(con: db.Conexao, *, chave_compra: str, atualizada_no_portal_em: str | None, arquivos_na_lista: int, completa: bool,
           arquivos: list[dict], lista_falhou: str | None = None) -> dict:
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if isinstance(arquivos_na_lista, bool) or not isinstance(arquivos_na_lista, int) or arquivos_na_lista < 0:
        raise EntradaInvalida("arquivos_na_lista tem de ser um inteiro a partir de 0")
    if not isinstance(arquivos, list) or len(arquivos) > MAXIMO_DE_ARQUIVOS:
        raise EntradaInvalida(f"arquivos tem de ser uma lista de ate {MAXIMO_DE_ARQUIVOS}")
    if lista_falhou is not None and (not isinstance(lista_falhou, str) or not lista_falhou or arquivos):
        raise EntradaInvalida("lista_falhou e um texto, e uma lista que falhou nao traz arquivos")
    limpos = []
    for a in arquivos:
        if not isinstance(a, dict) or a.get("situacao") not in SITUACOES_DO_ARQUIVO or isinstance(a.get("sequencial_documento"), bool) \
                or not isinstance(a.get("sequencial_documento"), int):
            raise EntradaInvalida("todo arquivo traz sequencial_documento (inteiro) e situacao (uma das seis)")
        referencias = a.get("referencias") or []
        if not isinstance(referencias, list) or len(referencias) > MAXIMO_DE_CITACOES_POR_ARQUIVO:
            raise EntradaInvalida("referencias tem de ser uma lista curta")
        for r in referencias:
            if not isinstance(r, dict) or not isinstance(r.get("linha"), str) or not isinstance(r.get("itens", []), list) \
                    or not all(isinstance(i, int) and not isinstance(i, bool) for i in r.get("itens", [])):
                raise EntradaInvalida("toda referencia traz linha (texto) e itens (lista de inteiros)")
        limpos.append({**a, "referencias": referencias})
    agora = db.agora_iso()
    with db.escrever(con):
        compra = con.execute(
            "SELECT coalesce(esfera_por_extenso(o.esfera), c.esfera) AS esfera FROM compra_publicada_do_orgao c LEFT JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao "
            "WHERE c.chave_origem = %s", (chave_compra,)).fetchone()
        if compra is None:
            raise EntradaInvalida("a compra nao esta em compra_publicada_do_orgao")
        # a esfera do órgão da compra (migração 0024) vai em cada documento, para a base de leitura do redator separar a prefeitura dos
        # outros órgãos. Órgão fora da lista ou sem esfera deixa a coluna nula, e a base nunca conta esse documento como de Contagem
        esfera = compra["esfera"]
        con.execute(
            "INSERT INTO leitura_de_documentos_da_compra (chave_compra, atualizada_no_portal_em, arquivos_na_lista, lista_lida_em, "
            "lista_motivo, situacao) VALUES (%s, %s, %s, %s, %s, 'pendente') ON CONFLICT (chave_compra) DO UPDATE SET "
            "atualizada_no_portal_em = EXCLUDED.atualizada_no_portal_em, arquivos_na_lista = EXCLUDED.arquivos_na_lista, "
            # a leitura que parou no meio guarda a conta das recusas, que só a leitura completa apaga
            "lista_lida_em = EXCLUDED.lista_lida_em, lista_motivo = CASE WHEN NOT %s "
            f"AND starts_with(leitura_de_documentos_da_compra.lista_motivo, '{MOTIVO_DE_RECUSA} ') "
            "THEN leitura_de_documentos_da_compra.lista_motivo ELSE EXCLUDED.lista_motivo END",
            (chave_compra, atualizada_no_portal_em, arquivos_na_lista, agora, _texto(lista_falhou, MAXIMO_DO_MOTIVO), completa))
        for a in limpos:
            con.execute(
                "INSERT INTO documento_da_compra (chave_compra, sequencial_documento, tipo_id, tipo_nome, titulo, tamanho_bytes, "
                "impressao_digital, situacao, motivo, lido_em, esfera) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (chave_compra, sequencial_documento) DO UPDATE SET tipo_id = EXCLUDED.tipo_id, tipo_nome = EXCLUDED.tipo_nome, "
                "titulo = EXCLUDED.titulo, tamanho_bytes = EXCLUDED.tamanho_bytes, impressao_digital = EXCLUDED.impressao_digital, "
                "situacao = EXCLUDED.situacao, motivo = EXCLUDED.motivo, lido_em = EXCLUDED.lido_em, esfera = EXCLUDED.esfera",
                (chave_compra, a["sequencial_documento"], _inteiro_ou_nulo(a.get("tipo_id")), _texto(a.get("tipo_nome"), 80),
                 _texto(sem_codigo_html(a.get("titulo")), MAXIMO_DO_TITULO), _inteiro_ou_nulo(a.get("tamanho_bytes")),
                 _texto(a.get("impressao_digital"), 64), a["situacao"], _texto(a.get("motivo"), MAXIMO_DO_MOTIVO), agora, esfera))
            # o papel da função do banco não apaga linha (só SELECT, INSERT e UPDATE): a releitura marca todas as citações do arquivo
            # como não vigentes e as que ela acha de novo voltam a valer, pela mesma chave
            con.execute("UPDATE referencia_ao_plano_na_compra SET vigente = FALSE WHERE chave_compra = %s AND sequencial_documento = %s",
                        (chave_compra, a["sequencial_documento"]))
            if a["situacao"] in SITUACOES_PARA_A_FILA and con.execute(
                    "SELECT 1 FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                    (chave_compra, a["sequencial_documento"])).fetchone() is None:
                fila.enfileirar(con, chave_compra, a["sequencial_documento"], a["situacao"])
            for ordem, r in enumerate(a["referencias"], 1):
                con.execute(
                    "INSERT INTO referencia_ao_plano_na_compra (chave_compra, sequencial_documento, ordem, id_pca, ano_do_plano, itens, "
                    "grupo_codigo, classe_codigo, linha, lida_em, vigente) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE) "
                    "ON CONFLICT (chave_compra, sequencial_documento, ordem) DO UPDATE SET id_pca = EXCLUDED.id_pca, "
                    "ano_do_plano = EXCLUDED.ano_do_plano, itens = EXCLUDED.itens, grupo_codigo = EXCLUDED.grupo_codigo, "
                    "classe_codigo = EXCLUDED.classe_codigo, linha = EXCLUDED.linha, lida_em = EXCLUDED.lida_em, vigente = TRUE",
                    (chave_compra, a["sequencial_documento"], ordem, _texto(r.get("id_pca"), 60), _inteiro_ou_nulo(r.get("ano_do_plano")),
                     list(r.get("itens", [])), _texto(r.get("grupo_codigo"), 40), _texto(r.get("classe_codigo"), 40), r["linha"][:400], agora))
        situacoes = [l["situacao"] for l in con.execute(
            "SELECT situacao FROM documento_da_compra WHERE chave_compra = %s", (chave_compra,)).fetchall()]
        situacao = situacao_da_compra(situacoes, arquivos_na_lista, completa, lista_falhou is not None)
        con.execute("UPDATE leitura_de_documentos_da_compra SET situacao = %s WHERE chave_compra = %s", (situacao, chave_compra))
    return {"chave_compra": chave_compra, "situacao": situacao, "arquivos_gravados": len(limpos)}


def anotar_recusa(con: db.Conexao, *, chave_compra: str, atualizada_no_portal_em: str | None, motivo: str) -> dict:
    """Conta mais uma recusa do portal nesta compra e guarda o motivo. Os documentos já lidos ficam como estão. Devolve quantas foram e se a compra está na
    lista das recusadas."""
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if not isinstance(motivo, str) or not 1 <= len(motivo) <= MAXIMO_DA_RECUSA:
        raise EntradaInvalida(f"motivo tem de ser um texto de 1 a {MAXIMO_DA_RECUSA} caracteres")
    with db.escrever(con):
        if con.execute("SELECT 1 FROM compra_publicada_do_orgao WHERE chave_origem = %s", (chave_compra,)).fetchone() is None:
            raise EntradaInvalida("a compra nao esta em compra_publicada_do_orgao")
        guardada = con.execute("SELECT lista_motivo FROM leitura_de_documentos_da_compra WHERE chave_compra = %s FOR UPDATE", (chave_compra,)).fetchone()
        antes = _CONTA_DAS_RECUSAS.match((guardada and guardada["lista_motivo"]) or "")
        vezes = 1 + (int(antes.group(1)) if antes else 0)
        con.execute(
            "INSERT INTO leitura_de_documentos_da_compra (chave_compra, atualizada_no_portal_em, arquivos_na_lista, lista_lida_em, lista_motivo, situacao) "
            "VALUES (%s, %s, 0, %s, %s, 'erro') ON CONFLICT (chave_compra) DO UPDATE SET atualizada_no_portal_em = EXCLUDED.atualizada_no_portal_em, "
            "lista_lida_em = EXCLUDED.lista_lida_em, lista_motivo = EXCLUDED.lista_motivo, situacao = EXCLUDED.situacao",
            (chave_compra, atualizada_no_portal_em, db.agora_iso(), f"{MOTIVO_DE_RECUSA} {vezes} {'vez' if vezes == 1 else 'vezes'}: {motivo}"))
    return {"chave_compra": chave_compra, "recusas": vezes, "na_lista": vezes >= RECUSAS_PARA_A_LISTA}


COLUNAS_DA_MEDIDA = ("legibilidade", "lixo", "paginas", "paginas_ruins", "ilegivel", "fonte_quebrada")


def texto_guardado(texto: str) -> str:
    """O texto como o banco o guarda: sem o caractere nulo (o Postgres não aceita) e cortado em MAXIMO_DO_TEXTO. A carga das medidas
    do Mac usa esta mesma função para calcular o md5 que confere se o texto do arquivo é o que está no banco."""
    return texto.replace("\x00", "")[:MAXIMO_DO_TEXTO]


def _valores_da_medida(n: qualidade.Nota) -> tuple:
    return (n.legibilidade, n.lixo, n.paginas, n.paginas_ruins, n.ilegivel, n.fonte_quebrada)


def _gravar_medida(con: db.Conexao, chave_compra: str, sequencial_documento: int, metodo: str | None, n: qualidade.Nota) -> None:
    """A medida na linha do texto. O método nulo não apaga o que já estava (a medida refeita não sabe de onde o texto veio)."""
    con.execute(
        "UPDATE texto_do_documento_da_compra SET metodo = COALESCE(%s, metodo), legibilidade = %s, lixo = %s, paginas = %s, "
        "paginas_ruins = %s, ilegivel = %s, fonte_quebrada = %s, medido_em = %s WHERE chave_compra = %s AND sequencial_documento = %s",
        (metodo, *_valores_da_medida(n), db.agora_iso(), chave_compra, sequencial_documento))


def _falta_ler(texto: str, paginas_sem_texto: list[int] | None) -> bool:
    """Alguma das páginas escaneadas continua sem texto no texto guardado?"""
    if not paginas_sem_texto:
        return False
    paginas = texto.split("\f")
    return any(p > len(paginas) or not pagina_tem_texto(paginas[p - 1]) for p in paginas_sem_texto)


def gravar_texto(con: db.Conexao, *, chave_compra: str, sequencial_documento: int, texto: str, metodo: str | None = None,
                 cortado_na_leitura: bool = False, paginas_sem_texto: list[int] | None = None,
                 conferencia_dos_numeros: dict | None = None) -> dict:
    """Guarda o texto de um arquivo que o `gravar` já registrou, para a busca da tela, se ele passar pela guarda (qualidade_do_texto).

    O texto que não é bom não entra e põe o arquivo na fila da leitura de imagem, quando o banco ainda não tem texto bom dele. O texto
    bom que é pior que o guardado também não entra. Repetir com o mesmo texto não regrava. A resposta diz se gravou e por quê.

    cortado_na_leitura (20/12/2026): quem leu já cortou o texto no teto, como a leitura de imagem faz para o pedido caber na função, ou
    deixou sem ler documentos de dentro do ZIP ou do RAR (24/12/2026). O texto chega inteiro aos olhos daqui, então a linha grava truncado
    verdadeiro por este aviso. O mesmo texto de novo com o aviso marca truncado na linha que já existe.

    paginas_sem_texto (23/12/2026): as páginas escaneadas do arquivo misto, a partir de 1. Com o texto bom guardado e alguma delas ainda
    vazia nele, o arquivo entra na fila da leitura de imagem, e na_fila volta verdadeiro.

    conferencia_dos_numeros (23/12/2026, Decisão 190): os números em que as duas leituras da página escaneada discordam (migração 0046).
    Fica na linha do texto e só entra com ele: a conferência de um texto recusado não vale para o guardado. O texto novo sem ela deixa a
    coluna nula."""
    if not isinstance(chave_compra, str) or not chave_compra:
        raise EntradaInvalida("chave_compra tem de ser um texto")
    if isinstance(sequencial_documento, bool) or not isinstance(sequencial_documento, int):
        raise EntradaInvalida("sequencial_documento tem de ser um inteiro")
    if not isinstance(texto, str):
        raise EntradaInvalida("texto tem de ser um texto")
    if metodo is not None and (not isinstance(metodo, str) or not METODO.match(metodo)):
        raise EntradaInvalida("metodo tem de ser um nome curto em minusculas (pdfminer, pdftotext, tesseract_por)")
    if not isinstance(cortado_na_leitura, bool):
        raise EntradaInvalida("cortado_na_leitura tem de ser verdadeiro ou falso")
    if paginas_sem_texto is not None and (not isinstance(paginas_sem_texto, list)
                                          or not all(isinstance(p, int) and not isinstance(p, bool) and p >= 1 for p in paginas_sem_texto)):
        raise EntradaInvalida("paginas_sem_texto tem de ser uma lista de inteiros a partir de 1")
    limpo = texto.replace("\x00", "")
    if not limpo.strip():
        raise EntradaInvalida("o arquivo nao tem texto para guardar")
    guardado = texto_guardado(texto)
    if conferencia_dos_numeros is not None:
        try:
            conferir_o_formato(conferencia_dos_numeros, guardado)
        except ForaDoFormato as erro:
            raise EntradaInvalida(str(erro)) from None
    conferida = None if conferencia_dos_numeros is None else Jsonb(conferencia_dos_numeros)
    truncado = len(limpo) > len(guardado) or cortado_na_leitura
    n = qualidade.nota(guardado)
    resposta = {"chave_compra": chave_compra, "sequencial_documento": sequencial_documento, "gravado": False, "metodo": metodo,
                **{k: v for k, v in n.como_dicionario().items() if k != "caracteres"}, "caracteres": len(guardado),
                "truncado": truncado, "palavras": 0, "na_fila": False}
    with db.escrever(con):
        if con.execute("SELECT 1 FROM documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                       (chave_compra, sequencial_documento)).fetchone() is None:
            raise EntradaInvalida("o arquivo nao esta em documento_da_compra: grave a compra antes do texto")
        antigo = con.execute("SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                             (chave_compra, sequencial_documento)).fetchone()
        antigo = antigo["texto"] if antigo else None
        trocar, por_que = qualidade.deve_trocar(antigo, guardado)
        resposta["motivo_da_guarda"] = por_que
        if not trocar:
            if antigo == guardado:   # a mesma leitura de novo: não regrava o texto, só deixa a medida com o método
                _gravar_medida(con, chave_compra, sequencial_documento, metodo, n)
                if conferida is not None:
                    con.execute("UPDATE texto_do_documento_da_compra SET conferencia_dos_numeros = %s WHERE chave_compra = %s "
                                "AND sequencial_documento = %s", (conferida, chave_compra, sequencial_documento))
                if truncado:
                    con.execute("UPDATE texto_do_documento_da_compra SET truncado = TRUE WHERE chave_compra = %s "
                                "AND sequencial_documento = %s AND NOT truncado", (chave_compra, sequencial_documento))
            if not n.bom and (antigo is None or antigo == guardado or not qualidade.nota(antigo).bom):
                fila.enfileirar(con, chave_compra, sequencial_documento, n.motivo)
                resposta["na_fila"] = True
            elif antigo is not None and _falta_ler(antigo, paginas_sem_texto):
                resposta["na_fila"] = fila.enfileirar(con, chave_compra, sequencial_documento, ESCANEADO)
            return resposta
        palavras = sorted(set(re.findall(r"[a-z]{4,40}", guardado.translate(_DOBRA))))[:MAXIMO_DE_PALAVRAS_NOVAS]
        agora = db.agora_iso()
        # o texto novo leva a medida e o método dele, mesmo nulo: o método do texto antigo não vale para o novo
        con.execute(
            "INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, truncado, gravado_em, metodo, "
            "legibilidade, lixo, paginas, paginas_ruins, ilegivel, fonte_quebrada, medido_em, conferencia_dos_numeros) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (chave_compra, sequencial_documento) DO UPDATE SET "
            "texto = EXCLUDED.texto, caracteres = EXCLUDED.caracteres, truncado = EXCLUDED.truncado, gravado_em = EXCLUDED.gravado_em, "
            "metodo = EXCLUDED.metodo, legibilidade = EXCLUDED.legibilidade, lixo = EXCLUDED.lixo, paginas = EXCLUDED.paginas, "
            "paginas_ruins = EXCLUDED.paginas_ruins, ilegivel = EXCLUDED.ilegivel, fonte_quebrada = EXCLUDED.fonte_quebrada, "
            "medido_em = EXCLUDED.medido_em, conferencia_dos_numeros = EXCLUDED.conferencia_dos_numeros",
            (chave_compra, sequencial_documento, guardado, len(limpo), truncado, agora, metodo, *_valores_da_medida(n),
             agora, conferida))
        con.execute("INSERT INTO palavra_dos_documentos (palavra) SELECT unnest(%s::text[]) ON CONFLICT DO NOTHING", (palavras,))
        # o texto bom resolve a fila quando o problema era o texto, ou quando veio de outro método que não o do leitor (o OCR da
        # leitura de imagem ou o texto do Mac). O escaneado que a pdfminer leu só pela capa continua esperando o OCR.
        con.execute(
            "UPDATE leitura_de_imagem_do_documento SET situacao = 'lido', metodo = %s, legibilidade = %s, "
            "resultado = 'texto bom gravado' WHERE chave_compra = %s AND sequencial_documento = %s "
            "AND situacao IN ('esperando', 'falhou') AND (motivo = ANY(%s) OR %s::text IS DISTINCT FROM %s)",
            (metodo, n.legibilidade, chave_compra, sequencial_documento, list(MOTIVOS_DE_TEXTO), metodo, METODO_DO_LEITOR))
        if _falta_ler(guardado, paginas_sem_texto):
            resposta["na_fila"] = fila.enfileirar(con, chave_compra, sequencial_documento, ESCANEADO)
    resposta.update(gravado=True, palavras=len(palavras))
    return resposta


def medir_textos(con: db.Conexao, limite: int = LIMITE_DA_MEDIDA) -> dict:
    """Mede os textos guardados que ainda não têm medida (os de antes da migração 0023) e põe na fila os que não são bons.

    Um lote por chamada, até `limite` textos e CARACTERES_POR_MEDIDA caracteres, para caber nos 30 s da função do banco. Repetir não
    refaz: o texto medido sai da conta. O método fica como estava (nulo, quando ninguém o mandou)."""
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= MAXIMO_DA_MEDIDA:
        raise EntradaInvalida(f"limite tem de ser um inteiro de 1 a {MAXIMO_DA_MEDIDA}")
    sem_medida = "FROM texto_do_documento_da_compra t WHERE t.medido_em IS NULL"
    chaves = con.execute("SELECT t.chave_compra, t.sequencial_documento, length(t.texto) AS tamanho " + sem_medida +
                         " ORDER BY t.chave_compra, t.sequencial_documento LIMIT %s", (limite,)).fetchall()
    medidos, enfileirados, ruins, lidos = 0, 0, 0, 0
    with db.escrever(con):
        for k in chaves:
            if medidos and lidos + int(k["tamanho"]) > CARACTERES_POR_MEDIDA:
                break
            texto = con.execute("SELECT texto FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                                (k["chave_compra"], k["sequencial_documento"])).fetchone()["texto"]
            lidos += len(texto)
            n = qualidade.nota(texto)
            _gravar_medida(con, k["chave_compra"], int(k["sequencial_documento"]), None, n)
            medidos += 1
            if not n.bom:
                ruins += 1
                enfileirados += fila.enfileirar(con, k["chave_compra"], int(k["sequencial_documento"]), n.motivo)
    faltam = con.execute("SELECT count(*) AS n " + sem_medida).fetchone()["n"]
    return {"medidos": medidos, "ruins": ruins, "enfileirados": enfileirados, "caracteres_lidos": lidos, "faltam": int(faltam)}


def _numero(valor: Any, minimo: float, maximo: float) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not minimo <= valor <= maximo:
        raise EntradaInvalida(f"medida fora da faixa de {minimo} a {maximo}")
    return float(valor)


def gravar_medidas(con: db.Conexao, *, medidas: list[dict]) -> dict:
    """Grava a medida e o método dos textos que o Mac subiu, sem mandar o texto de novo (scripts/carga_das_medidas_do_texto.py).

    Cada item traz chave_compra, sequencial_documento, metodo, md5 (do texto como o banco o guarda, por texto_guardado) e a medida que
    qualidade_do_texto.nota deu a esse texto. A medida só entra quando o md5 do texto do banco é o mesmo: assim ela vale para o texto
    que está lá, e o mesmo código mediu os dois. Texto diferente ou ausente fica de fora e volta na resposta. Repetir só regrava a
    mesma medida. O texto medido como não bom entra na fila da leitura de imagem."""
    if not isinstance(medidas, list) or not 1 <= len(medidas) <= MAXIMO_DE_MEDIDAS:
        raise EntradaInvalida(f"medidas tem de ser uma lista de 1 a {MAXIMO_DE_MEDIDAS}")
    limpas = []
    for m in medidas:
        if not isinstance(m, dict) or not isinstance(m.get("chave_compra"), str) or not m["chave_compra"] \
                or isinstance(m.get("sequencial_documento"), bool) or not isinstance(m.get("sequencial_documento"), int):
            raise EntradaInvalida("toda medida traz chave_compra (texto) e sequencial_documento (inteiro)")
        if not isinstance(m.get("md5"), str) or not MD5.match(m["md5"]):
            raise EntradaInvalida("md5 tem de ter 32 caracteres hexadecimais em minúscula")
        if m.get("metodo") is not None and (not isinstance(m["metodo"], str) or not METODO.match(m["metodo"])):
            raise EntradaInvalida("metodo tem de ser um nome curto em minusculas")
        if not all(isinstance(m.get(k), bool) for k in ("ilegivel", "fonte_quebrada")) or m.get("motivo") not in (None, *MOTIVOS_DE_TEXTO):
            raise EntradaInvalida("ilegivel e fonte_quebrada são verdadeiro ou falso, e motivo é nulo ou um dos três da nota")
        limpas.append((m["chave_compra"], m["sequencial_documento"], m["md5"], m.get("metodo"), m.get("motivo"),
                       _numero(m.get("legibilidade"), 0, 1), _numero(m.get("lixo"), 0, 1),
                       int(_numero(m.get("paginas"), 1, 100_000)), int(_numero(m.get("paginas_ruins"), 0, 100_000)),
                       m["ilegivel"], m["fonte_quebrada"]))
    gravadas, diferentes, ausentes, enfileirados = 0, [], [], 0
    agora = db.agora_iso()
    with db.escrever(con):
        for chave, seq, md5, metodo, motivo, leg, sujeira, paginas, ruins, ilegivel, quebrada in limpas:
            linha = con.execute("SELECT md5(texto) = %s AS igual FROM texto_do_documento_da_compra "
                                "WHERE chave_compra = %s AND sequencial_documento = %s", (md5, chave, seq)).fetchone()
            if linha is None:
                ausentes.append(f"{chave}#{seq}")
                continue
            if not linha["igual"]:
                diferentes.append(f"{chave}#{seq}")
                continue
            con.execute(
                "UPDATE texto_do_documento_da_compra SET metodo = %s, legibilidade = %s, lixo = %s, paginas = %s, paginas_ruins = %s, "
                "ilegivel = %s, fonte_quebrada = %s, medido_em = %s WHERE chave_compra = %s AND sequencial_documento = %s",
                (metodo, leg, sujeira, paginas, ruins, ilegivel, quebrada, agora, chave, seq))
            gravadas += 1
            if motivo is not None:
                enfileirados += fila.enfileirar(con, chave, seq, motivo)
    return {"gravadas": gravadas, "enfileirados": enfileirados, "texto_diferente": len(diferentes), "sem_texto": len(ausentes),
            "diferentes": diferentes[:50], "ausentes": ausentes[:50]}


def contar(con: db.Conexao) -> dict:
    """Só lê: as compras por situação (as que ainda não têm linha contam como sem_leitura), os arquivos por situação, as citações e os
    textos guardados, com quantos ainda não têm medida (o mesmo número que medir_textos devolve em faltam, sem escrever nada).
    Desde 20/12/2026 conta também as partes (migrações 0022 e 0028): as vigentes e quantas não têm md5_do_texto, os documentos com
    parte vigente e quantos deles têm as partes do texto que está gravado hoje (o md5 confere), as linhas guardadas nas substituídas
    e os textos guardados sem nenhuma parte vigente. É o que a conferência sem o CloudWatch usa para provar que o passo da leitura
    diária grava o md5 e para achar o texto que ficou sem partes. textos_truncados conta os textos que não têm tudo o que o arquivo tem: os
    cortados no teto e os de ZIP ou RAR com documento que a leitura não abriu (truncado). recusadas_pelo_portal é a lista das compras que o portal recusou
    duas vezes ou mais, com o motivo e a hora da última (até 50, com o total)."""
    compras = con.execute(
        "SELECT COALESCE(l.situacao, 'sem_leitura') AS situacao, COUNT(*) AS n FROM compra_publicada_do_orgao c "
        "LEFT JOIN leitura_de_documentos_da_compra l ON l.chave_compra = c.chave_origem WHERE c.origem = 'contagem' GROUP BY 1 ORDER BY 1").fetchall()
    arquivos = con.execute("SELECT d.situacao, COUNT(*) AS n FROM documento_da_compra d JOIN compra_publicada_do_orgao c ON c.chave_origem = d.chave_compra WHERE c.origem = 'contagem' GROUP BY 1 ORDER BY 1").fetchall()
    c = con.execute("SELECT COUNT(*) AS citacoes, COUNT(DISTINCT chave_compra) AS compras FROM referencia_ao_plano_na_compra WHERE vigente").fetchone()
    # os textos de todas as origens, como medir_textos os conta: textos_sem_medida é o "faltam" dela, lido sem medir nada
    t = con.execute("SELECT COUNT(*) AS textos, COUNT(*) FILTER (WHERE medido_em IS NULL) AS sem_medida, "
                    "COUNT(*) FILTER (WHERE truncado) AS truncados FROM texto_do_documento_da_compra").fetchone()
    p = con.execute("SELECT COUNT(*) AS vigentes, COUNT(*) FILTER (WHERE md5_do_texto IS NULL) AS sem_md5 FROM parte_do_documento_da_compra "
                    "WHERE vigente").fetchone()
    # um md5 por documento: o texto de cada documento entra uma vez só no md5 do Postgres
    d = con.execute(
        "SELECT COUNT(*) AS documentos, COUNT(*) FILTER (WHERE p.md5_do_texto = md5(t.texto)) AS do_texto_gravado FROM "
        "(SELECT DISTINCT chave_compra, sequencial_documento, md5_do_texto FROM parte_do_documento_da_compra WHERE vigente) p "
        "LEFT JOIN texto_do_documento_da_compra t ON t.chave_compra = p.chave_compra AND t.sequencial_documento = p.sequencial_documento"
    ).fetchone()
    substituidas = con.execute("SELECT COUNT(*) AS n FROM parte_do_documento_da_compra_substituida").fetchone()["n"]
    recusadas = con.execute(
        "SELECT l.chave_compra, l.lista_motivo, l.lista_lida_em, COUNT(*) OVER () AS total FROM leitura_de_documentos_da_compra l "
        "JOIN compra_publicada_do_orgao c ON c.chave_origem = l.chave_compra WHERE c.origem = 'contagem' AND " + _NA_LISTA_DAS_RECUSADAS + " "
        "ORDER BY l.lista_lida_em DESC, l.chave_compra LIMIT %s", (LIMITE_DAS_RECUSADAS,)).fetchall()
    sem_partes = con.execute(
        "SELECT COUNT(*) AS n FROM texto_do_documento_da_compra t WHERE NOT EXISTS (SELECT 1 FROM parte_do_documento_da_compra p "
        "WHERE p.chave_compra = t.chave_compra AND p.sequencial_documento = t.sequencial_documento AND p.vigente)").fetchone()["n"]
    return {"compras": sum(int(l["n"]) for l in compras), "compras_por_situacao": {l["situacao"]: int(l["n"]) for l in compras},
            "arquivos_por_situacao": {l["situacao"]: int(l["n"]) for l in arquivos},
            "citacoes": int(c["citacoes"]), "compras_que_citam": int(c["compras"]),
            "textos": int(t["textos"]), "textos_sem_medida": int(t["sem_medida"]), "textos_truncados": int(t["truncados"]),
            "textos_sem_partes": int(sem_partes),
            "partes_vigentes": int(p["vigentes"]), "partes_vigentes_sem_md5": int(p["sem_md5"]),
            "documentos_com_partes": int(d["documentos"]), "documentos_com_partes_do_texto_gravado": int(d["do_texto_gravado"]),
            "partes_substituidas": int(substituidas),
            "recusadas_pelo_portal": {"total": int(recusadas[0]["total"]) if recusadas else 0, "compras": [
                {"chave_compra": l["chave_compra"], "motivo": l["lista_motivo"], "recusada_em": l["lista_lida_em"]} for l in recusadas]}}


LIMITE_DOS_TEXTOS_SEM_PARTES = 500


def textos_sem_partes(con: db.Conexao) -> dict:
    """Só lê: lista, sem nenhum trecho do texto, os textos guardados que não têm nenhuma parte vigente, com o mesmo critério do
    textos_sem_partes de contar(), para o total fechar com ele. Cada linha diz a compra, o arquivo, o CNPJ e o nome do órgão, o tamanho em
    caracteres, o método e a leitura ('imagem' quando o método é tesseract ou a fila da leitura de imagem já leu o arquivo, 'texto' quando
    veio do texto do PDF e 'desconhecida' quando o método é nulo), se o texto foi cortado no teto e a situação do órgão na lista do cliente
    (incluido, excecao, duvida ou fora_da_lista)."""
    total = con.execute(
        "SELECT COUNT(*) AS n FROM texto_do_documento_da_compra t WHERE NOT EXISTS (SELECT 1 FROM parte_do_documento_da_compra p "
        "WHERE p.chave_compra = t.chave_compra AND p.sequencial_documento = t.sequencial_documento AND p.vigente)").fetchone()["n"]
    linhas = con.execute(
        "SELECT t.chave_compra, t.sequencial_documento, c.cnpj_orgao, COALESCE(o.nome, c.orgao) AS orgao, char_length(t.texto) AS caracteres, "
        "t.metodo, COALESCE(t.truncado, false) AS truncado, COALESCE(o.situacao, 'fora_da_lista') AS situacao_do_orgao, "
        "EXISTS (SELECT 1 FROM leitura_de_imagem_do_documento i WHERE i.chave_compra = t.chave_compra "
        "AND i.sequencial_documento = t.sequencial_documento AND i.situacao = 'lido') AS lido_por_imagem "
        "FROM texto_do_documento_da_compra t "
        "LEFT JOIN compra_publicada_do_orgao c ON c.chave_origem = t.chave_compra "
        "LEFT JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao "
        "WHERE NOT EXISTS (SELECT 1 FROM parte_do_documento_da_compra p WHERE p.chave_compra = t.chave_compra "
        "AND p.sequencial_documento = t.sequencial_documento AND p.vigente) "
        "ORDER BY t.chave_compra, t.sequencial_documento LIMIT %s", (LIMITE_DOS_TEXTOS_SEM_PARTES,)).fetchall()
    def leitura(l) -> str:
        if l["lido_por_imagem"] or (l["metodo"] or "").startswith("tesseract"):
            return "imagem"
        return "texto" if l["metodo"] else "desconhecida"
    return {"total": int(total), "devolvidos": len(linhas), "textos": [
        {"chave_compra": l["chave_compra"], "sequencial_documento": int(l["sequencial_documento"]), "cnpj_orgao": l["cnpj_orgao"],
         "orgao": l["orgao"], "caracteres": int(l["caracteres"]), "metodo": l["metodo"], "leitura": leitura(l),
         "truncado": bool(l["truncado"]), "situacao_do_orgao": l["situacao_do_orgao"]} for l in linhas]}


LIMITE_DAS_SOMAS = 100


def soma_do_texto(texto: str) -> str:
    """A soma de conferência de um texto, sem mostrar nada dele. O algarismo e a bolinha contam igual: quem lê o texto pela porta do CPF recebe
    bolinhas no lugar dos algarismos, e a conta do outro lado tem de dar a mesma."""
    return hashlib.md5(re.sub(r"[\d•]", "#", texto).encode(), usedforsecurity=False).hexdigest()


def somas_dos_textos(con: db.Conexao, depois_de: list | None = None) -> dict:
    """Só lê: o tamanho e a soma de conferência de cada texto guardado que tem parte vigente, em páginas, sem nenhum trecho do texto. O texto conta como as
    partes o trazem, sem a página em branco do fim. Serve para a cópia da base no Mac (scripts/bancada_da_busca/copia.py) provar que não perdeu texto."""
    if depois_de is not None and not (isinstance(depois_de, list) and len(depois_de) == 2 and isinstance(depois_de[0], str) and type(depois_de[1]) is int):
        raise EntradaInvalida("depois_de tem de ser [chave_compra, sequencial_documento]")
    linhas = con.execute(
        "SELECT t.chave_compra, t.sequencial_documento, t.texto FROM texto_do_documento_da_compra t WHERE EXISTS (SELECT 1 FROM parte_do_documento_da_compra p "
        "WHERE p.chave_compra = t.chave_compra AND p.sequencial_documento = t.sequencial_documento AND p.vigente) "
        + ("AND (t.chave_compra, t.sequencial_documento) > (%s::text, %s::integer) " if depois_de else "")
        + "ORDER BY t.chave_compra, t.sequencial_documento LIMIT %s", (*(depois_de or ()), LIMITE_DAS_SOMAS)).fetchall()
    textos = []
    for l in linhas:
        texto = "\f".join(paginas_do_texto(l["texto"]))
        textos.append({"chave_compra": l["chave_compra"], "sequencial_documento": int(l["sequencial_documento"]), "caracteres": len(texto), "md5": soma_do_texto(texto)})
    cheia = len(linhas) == LIMITE_DAS_SOMAS
    return {"textos": textos, "proxima": [textos[-1]["chave_compra"], textos[-1]["sequencial_documento"]] if cheia else None}


def citacoes(con: db.Conexao, *, item: int | None = None, id_pca: str | None = None, limite: int = 20) -> dict:
    """As citações guardadas, com o número e a modalidade da compra. `item` filtra pelo número de item citado, `id_pca` pelo plano."""
    linhas = con.execute(
        "SELECT r.chave_compra, c.numero_da_compra, c.modalidade_nome, c.ano_da_compra, c.objeto, r.sequencial_documento, "
        "r.id_pca, r.ano_do_plano, r.itens, r.grupo_codigo, r.classe_codigo, r.linha FROM referencia_ao_plano_na_compra r "
        "JOIN compra_publicada_do_orgao c ON c.chave_origem = r.chave_compra "
        "WHERE r.vigente AND (%s::integer IS NULL OR %s = ANY(r.itens)) AND (%s::text IS NULL OR r.id_pca = %s) "
        "ORDER BY r.chave_compra, r.sequencial_documento, r.ordem LIMIT %s", (item, item, id_pca, id_pca, limite)).fetchall()
    return {"citacoes": [{**{k: l[k] for k in ("chave_compra", "numero_da_compra", "modalidade_nome", "ano_da_compra", "objeto",
                                                "id_pca", "ano_do_plano", "grupo_codigo", "classe_codigo", "linha")},
                          "objeto": corta_sem_cpf(sem_cpf(l["objeto"] or ""), 120) or None, "sequencial_documento": int(l["sequencial_documento"]), "itens": list(l["itens"])} for l in linhas]}
