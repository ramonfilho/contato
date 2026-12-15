"""As contas de prova andam em fatias pela chave da tabela e a soma das fatias dá a conta de um pedido só.

Em 15/12/2026 a conta `contratos.contar_por_fonte` leu a publicacao inteira num pedido e foi cortada aos 12 segundos,
depois que a tabela recebeu 610.383 contratos de uma fonte nova. A mesma contagem em pedaços pela chave respondeu em até
1,94 segundo por pedaço.
"""
from __future__ import annotations

import inspect
import json
import subprocess

import pytest

from contato import contagem_em_fatias, contrato_entre_fontes, db, tce_mg
from contato.lambdas import EventoInvalido, banco

HORA = "2026-12-15T10:00:00-03:00"


def _contrato(con, fonte, chave, etapa="contrato"):
    con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, cancelada, lido_em, atualizado_em) "
                "VALUES (%s, %s, %s, 0, %s, %s)", (fonte, chave, etapa, HORA, HORA))


def _base(con):
    """Sete linhas na publicacao, de duas fontes e duas etapas, e três comparações entre as fontes."""
    with db.escrever(con), con.cursor() as cursor:
        for chave in ("C1", "C2", "C3", "C4"):
            _contrato(con, "fonte_a", chave)
        _contrato(con, "fonte_a", "E1", etapa="compra")
        for chave in ("C1", "C2"):
            _contrato(con, "fonte_b", chave)
        contrato_entre_fontes.gravar(cursor, [
            {"fonte": "fonte_a", "chave_origem": "C1", "outra_fonte": "fonte_b", "resultado": "tem",
             "chave_origem_na_outra_fonte": "C1", "regra_que_casou": "mesmo_valor", "comparado_em": HORA},
            {"fonte": "fonte_a", "chave_origem": "C2", "outra_fonte": "fonte_b", "resultado": "nao_tem",
             "comparado_em": HORA},
            {"fonte": "fonte_a", "chave_origem": "C3", "outra_fonte": "fonte_b", "resultado": "nao_tem",
             "comparado_em": HORA},
        ])


INTEIRA = {
    "publicacoes_por_fonte": [{"fonte": "fonte_a", "etapa": "compra", "total": 1},
                              {"fonte": "fonte_a", "etapa": "contrato", "total": 4},
                              {"fonte": "fonte_b", "etapa": "contrato", "total": 2}],
    "comparacoes_entre_fontes": [{"fonte": "fonte_a", "outra_fonte": "fonte_b", "resultado": "nao_tem", "total": 2},
                                 {"fonte": "fonte_a", "outra_fonte": "fonte_b", "resultado": "tem", "total": 1}],
}


def test_o_modulo_das_fatias_e_a_conta_por_fonte_nao_sabem_o_nome_de_fonte_nenhuma():
    for modulo in (contagem_em_fatias, contrato_entre_fontes):
        fonte = inspect.getsource(modulo).lower()
        assert not any(nome in fonte for nome in ("tce", "minas", "pncp", "sicom", "tribunal"))


def test_a_conta_por_fonte_num_pedido_so_quando_cabe_no_tempo(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        assert banco.executar(con, "contratos.contar_por_fonte", {}) == {
            "publicacoes_por_fonte": [], "comparacoes_entre_fontes": [], "proxima": None}
        _base(con)
        assert banco.executar(con, "contratos.contar_por_fonte", {}) == {**INTEIRA, "proxima": None}
        # Com a fonte, só as linhas e as comparações dela.
        so_b = banco.executar(con, "contratos.contar_por_fonte", {"fonte": "fonte_b"})
        assert so_b == {"publicacoes_por_fonte": [{"fonte": "fonte_b", "etapa": "contrato", "total": 2}],
                        "comparacoes_entre_fontes": [], "proxima": None}
        # O teto de cada leitura não fica na conexão depois do pedido.
        assert con.execute("SHOW statement_timeout").fetchone()[0] != f"{contagem_em_fatias.TETO_DO_LOTE_MS // 1000}s"
    finally:
        con.close()


def test_a_conta_por_fonte_anda_em_fatias_pela_chave_e_a_soma_da_a_conta_inteira(banco_url, monkeypatch, capsys):
    con = db.conectar("venda", banco_url)
    try:
        _base(con)
        # Com o tempo do pedido já gasto, cada pedido lê um lote só, de 2 linhas.
        monkeypatch.setattr(contagem_em_fatias, "TETO_DO_PEDIDO_S", -1.0)
        fatias = []

        def pedir(op, argumentos):
            fatias.append(banco.executar(con, op, argumentos))
            return fatias[-1]

        somada = contagem_em_fatias.somar_as_fatias(pedir, "contratos.contar_por_fonte", {"limite": 2})
        assert somada == INTEIRA and list(somada) == list(INTEIRA)
        assert [fatia["proxima"] for fatia in fatias] == [
            {"parte": "publicacoes", "fonte": "fonte_a", "chave_origem": "C2"},
            {"parte": "publicacoes", "fonte": "fonte_a", "chave_origem": "C4"},
            {"parte": "publicacoes", "fonte": "fonte_b", "chave_origem": "C1"},  # a fatia passa de uma fonte à outra
            {"parte": "comparacoes"},                                            # a publicacao acabou
            {"parte": "comparacoes", "fonte": "fonte_a", "chave_origem": "C2", "outra_fonte": "fonte_b"},
            None]
        assert fatias[2]["publicacoes_por_fonte"] == [{"fonte": "fonte_a", "etapa": "compra", "total": 1},
                                                      {"fonte": "fonte_b", "etapa": "contrato", "total": 1}]
        # Só uma fonte, em fatias: a leitura não passa pela outra fonte.
        fatias.clear()
        so_a = contagem_em_fatias.somar_as_fatias(pedir, "contratos.contar_por_fonte", {"limite": 3, "fonte": "fonte_a"})
        assert so_a == {"publicacoes_por_fonte": INTEIRA["publicacoes_por_fonte"][:2],
                        "comparacoes_entre_fontes": INTEIRA["comparacoes_entre_fontes"]}
        assert all(linha["fonte"] == "fonte_a" for fatia in fatias for linha in fatia["publicacoes_por_fonte"])

        for errado in ({"limite": 0}, {"limite": contagem_em_fatias.MAXIMO_DO_LOTE + 1}, {"limite": True},
                       {"fonte": ""}, {"fonte": 7}, {"depois_de": "C2"}, {"depois_de": {"fonte": "fonte_a"}},
                       {"depois_de": {"parte": "outra"}}, {"depois_de": {"parte": "publicacoes", "fonte": "fonte_a"}},
                       {"depois_de": {"parte": "publicacoes", "fonte": "fonte_a", "chave_origem": 2}},
                       {"depois_de": {"parte": "publicacoes", "fonte": "a", "chave_origem": "b", "outra_fonte": "c"}}):
            with pytest.raises(contagem_em_fatias.PedidoInvalido):
                banco.executar(con, "contratos.contar_por_fonte", errado)
        with pytest.raises(EventoInvalido):
            banco.executar(con, "contratos.contar_por_fonte", {"etapa": "contrato"})
    finally:
        con.close()

    # O comando soma as fatias e imprime a resposta de antes, sem `proxima`, com o andamento na saída de erro.
    assert tce_mg.main(["contar", "--banco", banco_url, "--lote", "2"]) == 0
    saida = capsys.readouterr()
    assert saida.out.strip() == json.dumps(INTEIRA, ensure_ascii=False)
    assert saida.err.count("fatia ") == 6
    assert tce_mg.main(["contar", "--banco", banco_url, "--fonte", "fonte_b"]) == 0
    assert json.loads(capsys.readouterr().out)["publicacoes_por_fonte"] == INTEIRA["publicacoes_por_fonte"][2:]


def test_o_pedido_para_de_abrir_lote_quando_o_tempo_passa_e_o_primeiro_lote_sempre_roda(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        _base(con)
        horas = iter([0.0, 1.0, 3.0, 9.0, 99.0])  # o começo, e depois uma leitura do relógio antes de cada lote novo
        resposta = contrato_entre_fontes.contar(con, limite=2, relogio=lambda: next(horas))
        # Três lotes de 2 linhas couberam em 4 segundos, e o quarto não foi aberto.
        assert sum(linha["total"] for linha in resposta["publicacoes_por_fonte"]) == 6
        assert resposta["proxima"] == {"parte": "publicacoes", "fonte": "fonte_b", "chave_origem": "C1"}
        # Com o relógio já estourado na chegada, o pedido ainda lê um lote, e por isso todo pedido anda.
        resposta = contrato_entre_fontes.contar(con, limite=2, depois_de=resposta["proxima"], relogio=iter([0.0, 99.0]).__next__)
        assert resposta["publicacoes_por_fonte"] == [{"fonte": "fonte_b", "etapa": "contrato", "total": 1}]
        assert resposta["proxima"] == {"parte": "comparacoes"}
    finally:
        con.close()


def test_a_soma_das_fatias_para_no_erro_com_o_que_ja_somou_e_diz_onde_parou():
    respostas = [
        {"linhas": [{"fonte": "a", "tipo": "x", "total": 2, "com_data": 1}], "soltos": 3, "data": "2036-12-31",
         "proxima": {"chave": "1"}},
        {"linhas": [{"fonte": "a", "tipo": "x", "total": 5, "com_data": 0}, {"fonte": "a", "tipo": None, "total": 1,
                                                                             "com_data": 1}],
         "soltos": 4, "data": "2036-12-31", "proxima": None},
    ]
    pedidos = []

    def pedir(op, argumentos):
        pedidos.append((op, argumentos))
        resposta = respostas[len(pedidos) - 1]
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    total = contagem_em_fatias.somar_as_fatias(pedir, "uma.conta", {"data": "2036-12-31"})
    assert total == {"linhas": [{"fonte": "a", "tipo": None, "total": 1, "com_data": 1},
                                {"fonte": "a", "tipo": "x", "total": 7, "com_data": 1}],
                     "soltos": 7, "data": "2036-12-31"}
    assert pedidos == [("uma.conta", {"data": "2036-12-31"}),
                       ("uma.conta", {"data": "2036-12-31", "depois_de": {"chave": "1"}})]

    for falha in (RuntimeError("uma.conta: QueryCanceled: canceling statement"),
                  subprocess.TimeoutExpired("aws", 120)):
        pedidos.clear()
        respostas[1:] = [falha]
        total = contagem_em_fatias.somar_as_fatias(pedir, "uma.conta")
        assert total["linhas"] == [{"fonte": "a", "tipo": "x", "total": 2, "com_data": 1}] and total["soltos"] == 3
        assert total["proxima"] == {"chave": "1"} and total["parou_por"].startswith("erro na fatia depois de")
    # A fatia que devolve a mesma posição que recebeu para a soma, em vez de pedir para sempre.
    pedidos.clear()
    respostas[1:] = [{"linhas": [], "soltos": 0, "proxima": {"chave": "1"}}]
    total = contagem_em_fatias.somar_as_fatias(pedir, "uma.conta")
    assert len(pedidos) == 2 and "nao andou" in total["parou_por"]
    # A resposta da função antiga, sem `proxima`, vale como a conta inteira.
    assert contagem_em_fatias.somar_as_fatias(lambda op, argumentos: {"linhas": [], "soltos": 2}, "uma.conta") == {
        "linhas": [], "soltos": 2}
