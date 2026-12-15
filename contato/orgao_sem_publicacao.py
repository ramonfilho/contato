"""Os órgãos do cadastro sem nenhuma publicação nos 12 meses lidos (12/12/2026).

Entrada: o tipo de órgão e o estado, os dois opcionais, e a página (depois_de e limite).

O que acontece: a consulta percorre a tabela orgao na ordem do CNPJ e fica com o órgão que não tem, na tabela
publicacao, nenhuma linha com data de publicação dentro do período lido (os últimos 365 dias, o mesmo período da
consulta de situação). A publicação sem data conta como publicação do período, para a consulta não chamar de calado
um órgão que a fonte mostrou sem dizer quando. Nada é gravado.

Saída: de cada órgão, o CNPJ, o nome, o tipo, a cidade, o estado, a data da última publicação dele que o banco tem
(vazia quando não há nenhuma) e a frase o_que_a_leitura_diz. A frase é "nada nos 12 meses lidos" quando o período foi
lido inteiro e "ainda não lido" quando não foi, pela mesma regra da consulta de situação (contato/situacao.py): a
fonte é lida por data, e por isso a resposta vale para todos os órgãos de uma vez. Ao lado vêm o total de órgãos do
filtro e a divisão por tipo.

O órgão que veio do contrato (contato/orgao_vindo_do_contrato.py) tem publicação por construção e só aparece aqui
quando a última dele saiu do período.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from contato import db, situacao
from contato.contrato_potencial import conferir_limite
from contato.publicacao import PedidoInvalido

NADA_NO_PERIODO = "nada nos 12 meses lidos"
AINDA_NAO_LIDO = "ainda não lido"
LIMITE_PADRAO = 100
LIMITE_MAXIMO = 500
TETO_DA_LEITURA_MS = 6_000   # são duas leituras por pedido, e a função do banco para aos 15 s

_PADRAO_UF = re.compile(r"^[A-Z]{2}$")
_PADRAO_CNPJ = re.compile(r"^[0-9A-Z]{14}$")

# Só a fonte do período lido conta (15/12/2026). A publicacao passou a receber contrato de outras fontes, que não
# trazem a data em que a linha entrou na fonte. Sem o filtro, o contrato de outra fonte tiraria o órgão desta lista
# como "publicação sem data", e a frase desta consulta fala só do período lido na fonte de contato/situacao.py.
_SEM_PUBLICACAO = f"""NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.cnpj_orgao = o.cnpj AND p.fonte = '{situacao.FONTE_DO_PERIODO_LIDO}'
                     AND (p.publicada_em IS NULL OR p.publicada_em >= %(primeiro)s))"""

_LINHAS = """
SELECT o.cnpj, o.razao AS nome, o.tipo, o.ibge, mu.nome AS cidade, mu.uf,
       (SELECT max(p.publicada_em) FROM publicacao p WHERE p.cnpj_orgao = o.cnpj AND p.fonte = '""" + situacao.FONTE_DO_PERIODO_LIDO + """') AS ultima_publicacao_em
  FROM orgao o JOIN municipio mu ON mu.ibge = o.ibge
 WHERE o.cnpj > %(depois)s{filtro} AND """ + _SEM_PUBLICACAO + """
 ORDER BY o.cnpj LIMIT %(limite)s"""

_POR_TIPO = """
SELECT o.tipo, count(*) AS quantos
  FROM orgao o JOIN municipio mu ON mu.ibge = o.ibge
 WHERE TRUE{filtro} AND """ + _SEM_PUBLICACAO + """
 GROUP BY o.tipo ORDER BY o.tipo"""


def _ler(con: db.Conexao, sql: str, parametros: dict) -> list:
    """Uma leitura com teto de tempo. O teto volta ao padrão da sessão mesmo quando a leitura é cortada."""
    con.execute(f"SET statement_timeout = {TETO_DA_LEITURA_MS}")
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.execute("RESET statement_timeout")


def listar(con: db.Conexao, tipo_de_orgao: Any = None, uf: Any = None, depois_de: Any = None, limite: Any = None,
           *, agora: str | None = None) -> dict:
    """Uma página dos órgãos do cadastro sem publicação no período lido, na ordem do CNPJ.

    depois_de é o campo proxima da página anterior, e limite é o tamanho da página (100 quando não vem, 500 no
    máximo). agora é trocado no teste: a hora de Brasília quando não vem."""
    if tipo_de_orgao is not None and tipo_de_orgao not in situacao.TIPOS_DE_ORGAO:
        raise PedidoInvalido(f"tipo_de_orgao tem de ser um de: {', '.join(situacao.TIPOS_DE_ORGAO)}")
    if uf is not None and (not isinstance(uf, str) or not _PADRAO_UF.match(uf)):
        raise PedidoInvalido("uf tem de vir no formato de duas letras maiusculas")
    if depois_de is not None and (not isinstance(depois_de, str) or not _PADRAO_CNPJ.match(depois_de)):
        raise PedidoInvalido("depois_de tem de ser o CNPJ que a pagina anterior devolveu em proxima")
    limite = conferir_limite(limite, LIMITE_PADRAO, LIMITE_MAXIMO)
    agora = agora or db.agora_iso()
    hoje = dt.date.fromisoformat(agora[:10])
    primeiro = (hoje - dt.timedelta(days=situacao.DIAS_DO_PERIODO)).isoformat()
    fontes = situacao.fontes_lidas(con, hoje)
    lido = situacao.periodo_lido(fontes)

    valores: dict[str, Any] = {"primeiro": primeiro, "depois": depois_de or "", "limite": limite + 1}
    filtro = ""
    if tipo_de_orgao is not None:
        valores["tipo"] = tipo_de_orgao
        filtro += " AND o.tipo = %(tipo)s"
    if uf is not None:
        valores["uf"] = uf
        filtro += " AND mu.uf = %(uf)s"
    lidas = _ler(con, _LINHAS.format(filtro=filtro), valores)
    por_tipo = {linha["tipo"]: int(linha["quantos"]) for linha in _ler(con, _POR_TIPO.format(filtro=filtro), valores)}
    pagina = lidas[:limite]
    frase = NADA_NO_PERIODO if lido else AINDA_NAO_LIDO
    return {
        "gerado_em": agora, "primeiro_dia_do_periodo": primeiro, "periodo_lido_inteiro": lido,
        "total": sum(por_tipo.values()), "por_tipo": por_tipo,
        "linhas": [{"cnpj": linha["cnpj"], "nome": linha["nome"], "tipo": linha["tipo"], "ibge": linha["ibge"],
                    "cidade": linha["cidade"], "uf": linha["uf"],
                    "ultima_publicacao_em": linha["ultima_publicacao_em"], "o_que_a_leitura_diz": frase}
                   for linha in pagina],
        "proxima": pagina[-1]["cnpj"] if len(lidas) > limite else None,
    }
