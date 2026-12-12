"""O órgão de água e esgoto, de previdência municipal, consórcio ou associação de municípios que aparece em contrato e
falta no cadastro entra na tabela orgao direto do contrato (12/12/2026).

Entrada: os CNPJs de órgão da tabela publicacao que não estão na tabela orgao. O cadastro nasceu do arquivo da
Receita, filtrado pela atividade "administração pública em geral", e por isso não tem o serviço de água (atividade de
captação e distribuição de água), o instituto de previdência (seguridade social), boa parte dos consórcios nem a
associação de municípios.

O que acontece: o tipo sai do nome do órgão na publicação, pela função tipo_pelo_nome. O nome com a palavra consórcio
é consórcio, inclusive o "Consórcio Público da Associação dos Municípios", e a agência reguladora intermunicipal fica
de fora mesmo com a palavra no nome (Ramon, 12/12/2026, perto das 10:15: "se ela precisar de algum tipo de produto que
a gente oferece ou pode oferecer, eu aprovo. Mas aí no caso a gente tem que fazer uma pesquisa na internet"). A
associação de municípios ou de prefeituras é o tipo associacao_de_municipios (Ramon, 12/12/2026, 09:19: "Associação de
municípios é justamente um alvo que já discutimos e já falamos que é alvo nosso"), em qualquer esfera, porque o Portal
escreve a esfera dela ora como municipal, ora como nacional. O serviço de água e esgoto e a previdência só entram com
a esfera municipal (a letra "M" que a fonte escreve). O fundo de previdência conta como instituto. A companhia e a
empresa de água ficam de fora. A cidade é o código do IBGE da publicação mais recente do órgão que traz cidade, e o
órgão só entra quando essa cidade existe na tabela municipio.

Saída: uma linha nova em orgao com CNPJ, cidade, tipo, nome e a fonte da publicação na coluna fonte (pncp). A linha
que já existe nunca é regravada (ON CONFLICT DO NOTHING), e nenhuma linha da publicacao é tocada. O telefone e o
e-mail não vêm do contrato: eles chegam quando a carga da Receita alcançar esses órgãos. A coluna
nome_e_registro_da_receita_discordam fica vazia aqui, porque o contrato não traz o registro da Receita.

A regra de nome é a regra larga medida em 11/12/2026 (a regra estreita do cadastro perde 10% dos serviços de água e
14% dos órgãos de previdência, porque o Portal abrevia os nomes).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from contato import db
from contato.publicacao import PedidoInvalido

AGUA_E_ESGOTO = "saae"
PREVIDENCIA = "rpps"
CONSORCIO = "consorcio"
ASSOCIACAO_DE_MUNICIPIOS = "associacao_de_municipios"
TIPOS = (AGUA_E_ESGOTO, PREVIDENCIA, CONSORCIO, ASSOCIACAO_DE_MUNICIPIOS)
ESFERA_MUNICIPAL = "M"
TETO_DA_LEITURA_MS = 12_000   # o pedido para antes dos 15 s da função do banco
LOTE_DE_CNPJS = 500

# A associação de municípios (ou de prefeituras), com ou sem "pública" e com ou sem o gentílico no nome: "Associação
# dos Municípios do Alto Rio Pardo", "Associação Pública dos Municípios", "Associação Mineira de Municípios" (a AMM,
# que o Ramon mandou entrar com o tipo próprio em 12/12/2026), "Associação Matogrossense dos Municípios". O nome com a
# palavra consórcio é lido antes, por isso o "Consórcio Público da Associação dos Municípios" fica consórcio.
_ASSOCIACAO = re.compile(r"associacao( publica)?( [a-z]+)? d[aeo]s? (municipios|prefeituras)")
# A agência reguladora intermunicipal (ARES-PCJ, ARISB-MG) fica de fora até o Ramon aprovar, mesmo com "consórcio" no nome.
_AGENCIA_REGULADORA = re.compile(r"agencia regulad")
_FORA_DA_PREVIDENCIA = re.compile(r"consorcio|complementar|ministerio|fundo municipal de (saude|educacao|assistencia)")
_PREVIDENCIA = re.compile(r"previd|prev\b|aposentad|\bpens(ao|oes)\b|\brpps\b|seguridade social|regime proprio")
_FORA_DA_AGUA = re.compile(
    r"fundo|agencia|regulac|secretaria|camara|companhia|empresa|consorcio|previd|sociedade|associac|fundacao")
_AGUA = re.compile(
    r"\b(saae|samae|semae|dmae|demae|daae|dae|samasa|semasa|sanear)\b"
    r"|servico autonomo (municipal )?(de )?(agua|aqua|saneamento)"
    r"|aguas? e esgo|agua,? esgoto"
    r"|servico (municipal |colatinense )?de (agua|saneamento)"
    r"|departamento (municipal )?de (agua|saneamento)"
    r"|superintendencia de agua"
    r"|autarquia (municipal )?de (agua|saneamento)"
    r"|^saneamento (basico|ambiental|de) |^aguas? de ")
_PADRAO_CNPJ = re.compile(r"^[0-9A-Z]{14}$")

# Os CNPJs distintos da publicacao saem de um salto pelo índice do CNPJ (um valor por passo), em vez de uma varredura
# das 2,2 milhões de linhas. De cada CNPJ que falta no cadastro vem o nome e a esfera de uma publicação dele.
_CANDIDATOS = """
WITH RECURSIVE salto AS (
  (SELECT p.cnpj_orgao FROM publicacao p
    WHERE p.cnpj_orgao IS NOT NULL AND (%(de)s::text IS NULL OR p.cnpj_orgao >= %(de)s)
    ORDER BY p.cnpj_orgao LIMIT 1)
  UNION ALL
  SELECT (SELECT p.cnpj_orgao FROM publicacao p WHERE p.cnpj_orgao > s.cnpj_orgao ORDER BY p.cnpj_orgao LIMIT 1)
    FROM salto s WHERE s.cnpj_orgao IS NOT NULL)
SELECT s.cnpj_orgao AS cnpj, x.orgao AS nome, x.esfera
  FROM salto s
  CROSS JOIN LATERAL (SELECT p.orgao, p.esfera FROM publicacao p WHERE p.cnpj_orgao = s.cnpj_orgao LIMIT 1) x
 WHERE s.cnpj_orgao IS NOT NULL
   AND (%(ate)s::text IS NULL OR s.cnpj_orgao < %(ate)s)
   AND NOT EXISTS (SELECT 1 FROM orgao o WHERE o.cnpj = s.cnpj_orgao)"""

# A linha que entra no cadastro sai da publicação mais recente do órgão que traz cidade.
_MAIS_RECENTE = """
SELECT DISTINCT ON (p.cnpj_orgao) p.cnpj_orgao AS cnpj, p.orgao AS nome, p.esfera, p.ibge, p.fonte,
       (m.ibge IS NOT NULL) AS cidade_no_mapa
  FROM publicacao p LEFT JOIN municipio m ON m.ibge = p.ibge
 WHERE p.cnpj_orgao = ANY(%(cnpjs)s) AND p.ibge IS NOT NULL AND p.orgao IS NOT NULL
 ORDER BY p.cnpj_orgao, p.publicada_em DESC NULLS LAST, p.fonte, p.chave_origem DESC"""

_INCLUI = """INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte, atualizado_em)
VALUES (%(cnpj)s, %(ibge)s, %(tipo)s, %(nome)s, %(fonte)s, %(agora)s) ON CONFLICT (cnpj) DO NOTHING"""


def nome_limpo(nome: str | None) -> str:
    """O nome em minúsculas, sem acento e com um espaço só entre as palavras."""
    base = unicodedata.normalize("NFD", (nome or "").lower())
    return " ".join("".join(letra for letra in base if unicodedata.category(letra) != "Mn").split())


_limpo = nome_limpo


def tipo_pelo_nome(nome: str | None, esfera: str | None) -> str | None:
    """O tipo do órgão pelo nome que a fonte escreveu: consorcio, associacao_de_municipios, rpps (previdência
    municipal), saae (água e esgoto) ou None quando o nome não é de nenhum dos quatro. O consórcio e a associação
    entram em qualquer esfera, e a agência reguladora fica de fora. Água e previdência pedem a esfera municipal. A
    carga da Receita (contato/fontes/receita.py) usa esta mesma regra na seleção pelo tipo jurídico, e o script do Glue
    tem uma cópia."""
    n = _limpo(nome)
    if not n:
        return None
    if "consorcio" in n:
        return None if _AGENCIA_REGULADORA.search(n) else CONSORCIO
    if _ASSOCIACAO.search(n):
        return ASSOCIACAO_DE_MUNICIPIOS
    if esfera != ESFERA_MUNICIPAL:
        return None
    if _PREVIDENCIA.search(n) and not _FORA_DA_PREVIDENCIA.search(n):
        return PREVIDENCIA
    if _AGUA.search(n + " ") and not _FORA_DA_AGUA.search(n):
        return AGUA_E_ESGOTO
    return None


def _limite_da_fatia(nome: str, valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor or len(valor) > 14:
        raise PedidoInvalido(f"{nome} tem de ser um texto de ate 14 letras, o comeco de um CNPJ")
    return valor


def _ler(con: db.Conexao, sql: str, parametros: dict) -> list:
    """Uma leitura com teto de tempo. O teto volta ao padrão da sessão mesmo quando a leitura é cortada."""
    con.execute(f"SET statement_timeout = {TETO_DA_LEITURA_MS}")
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.execute("RESET statement_timeout")


def a_incluir(con: db.Conexao, cnpj_de: Any = None, cnpj_ate: Any = None) -> dict:
    """Só lê: os órgãos dos três tipos que estão em publicação e faltam no cadastro, numa fatia de CNPJ, com a linha
    que cada um ganharia, e quantos ficam de fora por falta de cidade."""
    de, ate = _limite_da_fatia("cnpj_de", cnpj_de), _limite_da_fatia("cnpj_ate", cnpj_ate)
    candidatos = _ler(con, _CANDIDATOS, {"de": de, "ate": ate})
    pelo_nome = [linha["cnpj"] for linha in candidatos if tipo_pelo_nome(linha["nome"], linha["esfera"])]
    linhas: list[dict] = []
    fora = {"sem_cidade_na_publicacao": 0, "cidade_fora_do_mapa": 0, "cnpj_fora_do_formato": 0,
            "nome_mais_recente_de_outro_tipo": 0}
    achados: set[str] = set()
    for inicio in range(0, len(pelo_nome), LOTE_DE_CNPJS):
        for linha in _ler(con, _MAIS_RECENTE, {"cnpjs": pelo_nome[inicio:inicio + LOTE_DE_CNPJS]}):
            achados.add(linha["cnpj"])
            tipo = tipo_pelo_nome(linha["nome"], linha["esfera"])
            if tipo is None:
                fora["nome_mais_recente_de_outro_tipo"] += 1
            elif not _PADRAO_CNPJ.match(linha["cnpj"]):
                fora["cnpj_fora_do_formato"] += 1
            elif not linha["cidade_no_mapa"]:
                fora["cidade_fora_do_mapa"] += 1
            else:
                linhas.append({"cnpj": linha["cnpj"], "ibge": linha["ibge"], "tipo": tipo,
                               "nome": " ".join(linha["nome"].split()), "fonte": linha["fonte"]})
    fora["sem_cidade_na_publicacao"] = len(set(pelo_nome) - achados)
    return {"fatia": {"cnpj_de": de, "cnpj_ate": ate}, "fora_do_cadastro_com_publicacao": len(candidatos),
            "linhas": linhas, "fora": fora}


def incluir(con: db.Conexao, cnpj_de: Any = None, cnpj_ate: Any = None, so_contar: Any = False) -> dict:
    """Grava no cadastro os órgãos de a_incluir. Com so_contar, não grava nada e devolve a mesma contagem. A linha que
    já existe fica como está."""
    if not isinstance(so_contar, bool):
        raise PedidoInvalido("so_contar tem de ser true ou false")
    achado = a_incluir(con, cnpj_de, cnpj_ate)
    por_tipo = {tipo: 0 for tipo in TIPOS}
    incluidos = 0
    if so_contar:
        for linha in achado["linhas"]:
            por_tipo[linha["tipo"]] += 1
        incluidos = len(achado["linhas"])
    elif achado["linhas"]:
        agora = db.agora_iso()
        with db.escrever(con):
            for linha in achado["linhas"]:
                if con.execute(_INCLUI, {**linha, "agora": agora}).rowcount:
                    por_tipo[linha["tipo"]] += 1
                    incluidos += 1
    return {"fatia": achado["fatia"], "gravou": not so_contar,
            "fora_do_cadastro_com_publicacao": achado["fora_do_cadastro_com_publicacao"],
            "incluidos": incluidos, "por_tipo": por_tipo, "fora": achado["fora"]}
