"""A classificação do contrato potencial (migração 0021, contato/classificacao_do_contrato.py). O banco é o Postgres
de teste."""
from __future__ import annotations

import pytest

from contato import classificacao_do_contrato as classificacao
from contato import db
from contato.lambdas import banco
from contato.publicacao import PedidoInvalido

HORA = "2026-12-12T16:30:00-03:00"
CHAVE = "11111111000111-2-000321/2026"


def item(**troca) -> dict:
    base = {"fonte": "pncp", "chave_origem": CHAVE, "produto": "rpps", "termo": "gestão previdenciária",
            "classificacao": "modulo", "em_duvida": True, "motivo": "sistema de gestão inteiro",
            "classificada_por": "agente-haiku", "versao_do_criterio": "2026-12-13", "origem": "leitura_diaria"}
    base.update(troca)
    return base


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    with db.escrever(conexao):
        conexao.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, lido_em, atualizado_em) "
                        "VALUES ('pncp', %s, 'contrato', %s, %s)", (CHAVE, HORA, HORA))
    yield conexao
    conexao.close()


def _linhas(con) -> list[dict]:
    return [dict(linha) for linha in con.execute(
        "SELECT produto, termo, classificacao, em_duvida, classificada_por FROM classificacao_do_contrato_potencial "
        "ORDER BY produto, termo")]


def test_a_operacao_esta_na_lista_fechada_da_funcao_do_banco():
    assert "classificacoes.gravar" in banco.OPERACOES


@pytest.mark.parametrize("errado", [
    {"classificacao": "talvez"}, {"em_duvida": 1}, {"produto": "R"}, {"fonte": "PNCP"}, {"termo": " "},
    {"classificada_por": "Agente Haiku"}, {"motivo": "x" * 501}, {"sobra": 1},
    {"versao_do_criterio": "2020-01-01"}, {"versao_do_criterio": ""}, {"origem": "Leitura Diaria"},
])
def test_um_item_fora_da_regra_recusa_o_pedido_sem_gravar_nada(con, errado):
    with pytest.raises(PedidoInvalido):
        classificacao.gravar(con, [item(termo="outro termo"), item(**errado)])
    assert _linhas(con) == []


def test_a_lista_vazia_e_a_lista_grande_demais_sao_recusadas(con):
    for lista in ([], [item()] * (classificacao.LIMITE_MAXIMO + 1), "x"):
        with pytest.raises(PedidoInvalido):
            classificacao.gravar(con, lista)


def test_a_classificacao_final_troca_a_anotacao_de_duvida_na_mesma_linha(con):
    duas = [item(), item(termo="outro termo", classificacao="fora", em_duvida=False)]
    assert classificacao.gravar(con, duas, agora=HORA) == {"gravadas": 2, "sem_publicacao": 0}
    assert _linhas(con)[0] == {"produto": "rpps", "termo": "gestão previdenciária", "classificacao": "modulo",
                               "em_duvida": 1, "classificada_por": "agente-haiku"}
    final = item(classificacao="produto_nosso", em_duvida=False, classificada_por="agente-opus", motivo=None)
    assert classificacao.gravar(con, [final]) == {"gravadas": 1, "sem_publicacao": 0}
    assert _linhas(con) == [
        {"produto": "rpps", "termo": "gestão previdenciária", "classificacao": "produto_nosso", "em_duvida": 0,
         "classificada_por": "agente-opus"},
        {"produto": "rpps", "termo": "outro termo", "classificacao": "fora", "em_duvida": 0,
         "classificada_por": "agente-haiku"},
    ]


def test_o_item_sem_publicacao_fica_de_fora_e_e_contado(con):
    resultado = classificacao.gravar(con, [item(), item(chave_origem="22222222000122-2-000001/2026")])
    assert resultado == {"gravadas": 1, "sem_publicacao": 1}
    assert len(_linhas(con)) == 1


def test_a_operacao_da_funcao_do_banco_recusa_campo_a_mais_e_grava_o_pedido_certo(con):
    with pytest.raises(Exception):  # noqa: B017 - o tipo do erro é do despachante da função
        banco.executar(con, "classificacoes.gravar", {"classificacoes": [item()], "outro": 1})
    resultado = banco.executar(con, "classificacoes.gravar", {"classificacoes": [item()]})
    assert resultado == {"gravadas": 1, "sem_publicacao": 0}
