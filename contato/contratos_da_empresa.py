"""Os contratos de uma empresa em outros órgãos, lidos na hora do banco da captação (item 4.3, parte 2, Decisão 205, 23/12/2026).

Para que serve: ao abrir uma empresa na aba de fornecedores, o servidor vê para quem mais ela já vendeu.
O que consome: a tabela publicacao (etapa contrato, qualquer fonte) pelo índice da migração 0034, comparacao_do_contrato_com_outra_fonte
(o mesmo contrato em duas fontes) e progresso_da_leitura_por_data_e_fonte (os dias do portal que já foram copiados).
Quem usa: a operação contratos.da_empresa_em_outros_orgaos da função do banco da captação, chamada por contato/entrega_do_edital_de_fora.py.
Como se prova: tests/test_contratos_da_empresa.py, e no ar as 20 empresas medidas em 23/12/2026.

Entrada: o CNPJ da empresa, os CNPJs dos órgãos que a aba já mostra (até 200) e o código IBGE da cidade, para o contrato sem CNPJ de órgão.
O que acontece:
1- Confere se o índice da 0034 existe e está inteiro. Sem ele a leitura varreria a tabela (2,6 GB em 23/12/2026), e por isso a operação para.
2- Lê os contratos da empresa do mais novo para o mais velho, pula os dos órgãos da lista e para em LIDOS. Assim a empresa com dezenas de
   milhares de contratos custa o mesmo que a de cem.
3- O contrato que está nas duas fontes aparece uma vez, com a linha do portal. Ele só sai quando a outra cópia também foi lida.
4- Diz desde que dia os contratos do portal estão guardados e que período ainda falta copiar. Quando a cópia acabar, o período some sozinho.
Saída: {"contratos": [até MOSTRADOS], "ha_mais": bool, "guardados": {"desde", "faltam_de", "faltam_ate"}}. Só lê.
"""
from __future__ import annotations

from typing import Any

from contato import db
from contato.cpf_no_texto import sem_cpf

INDICE = "idx_publicacao_contrato_por_fornecedor_e_assinatura"
MOSTRADOS = 100
LIDOS = 150                       # a folga cobre o contrato que está nas duas fontes
MAXIMO_DE_ORGAOS = 200
TEMPO_MAXIMO_MS = 5_000
FONTE_DO_PORTAL, LISTA_DO_PORTAL = "pncp", "contrato"
CAMPOS = ("fonte", "chave_origem", "orgao", "municipio", "uf", "objeto", "valor_final", "assinada_em", "fim", "situacao", "cancelada",
          "rescindido", "aditivos", "link")

_INDICE_PRONTO = ("SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                  "WHERE c.relname = %s AND c.relnamespace = current_schema()::regnamespace AND i.indisvalid")
# A expressão (fornecedor_cnpj || '') é a do índice da 0034, e só com ela o banco o usa (o motivo está na migração).
# A comparação só é procurada para as linhas que o LIMIT deixou.
_CONTRATOS = f"""SELECT a.*, v.outra_fonte, v.chave_origem_na_outra_fonte AS outra_chave FROM (
  SELECT p.fonte, p.chave_origem, p.orgao, p.municipio, p.uf, p.objeto, p.valor_final, p.assinada_em, p.situacao, p.cancelada, p.rescindido,
         p.aditivos, COALESCE(p.link_fonte, p.link_origem) AS link,
         CASE WHEN p.rescindido = 1 AND p.rescindido_em IS NOT NULL THEN p.rescindido_em
              ELSE GREATEST(p.vigencia_fim, p.fim_da_vigencia_nos_aditivos, p.fim_da_vigencia_no_contrato) END AS fim
  FROM publicacao p
  WHERE p.etapa = 'contrato' AND (p.fornecedor_cnpj || '') = %(cnpj)s
    AND (p.cnpj_orgao IS NULL OR p.cnpj_orgao <> ALL(%(orgaos)s::text[]))
    AND NOT (p.cnpj_orgao IS NULL AND p.ibge IS NOT DISTINCT FROM %(ibge)s::text)
  ORDER BY p.assinada_em DESC NULLS LAST LIMIT {LIDOS + 1}) a
LEFT JOIN comparacao_do_contrato_com_outra_fonte v
  ON v.fonte = a.fonte AND v.chave_origem = a.chave_origem AND v.resultado = 'tem'
ORDER BY a.assinada_em DESC NULLS LAST, a.fonte, a.chave_origem"""
_GUARDADOS = """WITH dias AS (
  SELECT DISTINCT dia::date AS dia FROM progresso_da_leitura_por_data_e_fonte WHERE fonte = %s AND lista = %s AND dia IS NOT NULL),
pares AS (SELECT dia, lag(dia) OVER (ORDER BY dia) AS antes FROM dias)
SELECT min(dia)::text AS desde, (min(antes + 1) FILTER (WHERE dia - antes > 1))::text AS faltam_de,
       (max(dia - 1) FILTER (WHERE dia - antes > 1))::text AS faltam_ate FROM pares"""


class PedidoInvalido(ValueError):
    """O pedido veio fora da regra."""


class IndiceAusente(RuntimeError):
    """A migração 0034 ainda não terminou neste banco."""


def _digitos(valor: Any, tamanho: int) -> bool:
    return isinstance(valor, str) and len(valor) == tamanho and valor.isascii() and valor.isdigit()


def conferir(cnpj: Any, orgaos: Any, ibge: Any) -> None:
    if not _digitos(cnpj, 14):
        raise PedidoInvalido("cnpj tem de ser o CNPJ da empresa, com 14 dígitos")
    if not isinstance(orgaos, list) or not 1 <= len(orgaos) <= MAXIMO_DE_ORGAOS or not all(_digitos(o, 14) for o in orgaos):
        raise PedidoInvalido(f"orgaos tem de ser uma lista de 1 a {MAXIMO_DE_ORGAOS} CNPJs de 14 dígitos")
    if not _digitos(ibge, 7):
        raise PedidoInvalido("ibge tem de ser o código da cidade, com 7 dígitos")


def _sem_a_segunda_copia(linhas: list[Any]) -> list[Any]:
    """Tira a linha cujo mesmo contrato, na outra fonte, já ficou na lista. Nenhum contrato some: uma das cópias sempre fica."""
    lidas = {(x["fonte"], x["chave_origem"]) for x in linhas}
    ligadas: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for x in linhas:
        uma, outra = (x["fonte"], x["chave_origem"]), (x["outra_fonte"], x["outra_chave"])
        if outra in lidas:
            ligadas.setdefault(uma, set()).add(outra)
            ligadas.setdefault(outra, set()).add(uma)
    ficam: set[tuple[str, str]] = set()
    for x in sorted(linhas, key=lambda x: x["fonte"] != FONTE_DO_PORTAL):   # a linha do portal escolhe primeiro
        chave = (x["fonte"], x["chave_origem"])
        if ficam.isdisjoint(ligadas.get(chave, ())):
            ficam.add(chave)
    saida = {(x["fonte"], x["chave_origem"]): x for x in linhas if (x["fonte"], x["chave_origem"]) in ficam}
    return list(saida.values())


def em_outros_orgaos(con: db.Conexao, cnpj: Any, orgaos: Any, ibge: Any) -> dict[str, Any]:
    conferir(cnpj, orgaos, ibge)
    with con.transaction():
        con.execute("SET TRANSACTION READ ONLY")
        con.execute(f"SET LOCAL statement_timeout = {TEMPO_MAXIMO_MS}")
        if con.execute(_INDICE_PRONTO, (INDICE,)).fetchone() is None:
            raise IndiceAusente(f"o indice {INDICE} (migracao 0034) ainda nao esta pronto")
        linhas = con.execute(_CONTRATOS, {"cnpj": cnpj, "orgaos": orgaos, "ibge": ibge}).fetchall()
        guardados = con.execute(_GUARDADOS, (FONTE_DO_PORTAL, LISTA_DO_PORTAL)).fetchone()
    ficam = _sem_a_segunda_copia(linhas)
    lidos = len({(x["fonte"], x["chave_origem"]) for x in linhas})
    contratos = [{**{c: x[c] for c in CAMPOS}, "objeto": sem_cpf(x["objeto"] or "(sem objeto)")} for x in ficam[:MOSTRADOS]]
    return {"contratos": contratos, "ha_mais": lidos > LIDOS or len(ficam) > MOSTRADOS,
            "guardados": {c: guardados[c] for c in ("desde", "faltam_de", "faltam_ate")}}
