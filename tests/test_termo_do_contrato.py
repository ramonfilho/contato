"""O aditivo e a rescisão de contrato de qualquer fonte num lugar só, e a peça única da ligação (migração 0024).

Palavras do Ramon, 15/12/2026: "O aditivo de qualquer fonte mora num lugar só, também com a fonte na linha.", "4- Maior
data.", "5- Entra." (a rescisão, "com o contrato rescindido valendo como encerrado na data da rescisão") e "6- Pode
manter a data absurda original do aditivo."
"""
from __future__ import annotations

import inspect

import pytest

from contato import contagem_em_fatias, db, termo_do_contrato
from contato.lambdas import EventoInvalido, banco

HORA = "2026-12-15T10:00:00-03:00"


def _contrato(con, fonte, chave, **colunas):
    campos = {"fonte": fonte, "chave_origem": chave, "etapa": "contrato", "cancelada": 0, "lido_em": HORA,
              "atualizado_em": HORA, **colunas}
    con.execute(f"INSERT INTO publicacao ({', '.join(campos)}) VALUES ({', '.join(['%s'] * len(campos))})",
                tuple(campos.values()))


def _dos_termos(con, fonte, chave):
    return tuple(con.execute("SELECT fim_da_vigencia_nos_aditivos, aditivos, rescindido, rescindido_em FROM publicacao "
                             "WHERE fonte = %s AND chave_origem = %s", (fonte, chave)).fetchone())


def _termo(fonte, tipo, chave, contrato, **campos):
    return {"fonte": fonte, "tipo": tipo, "chave_origem": chave, "chave_origem_do_contrato": contrato, **campos}


def test_o_modulo_nao_sabe_o_nome_de_fonte_nenhuma_e_a_regra_da_data_mora_numa_constante_so():
    fonte = inspect.getsource(termo_do_contrato).lower()
    assert not any(nome in fonte for nome in ("tce", "minas", "pncp", "sicom"))
    assert termo_do_contrato.DATA_QUE_VALE_ENTRE_OS_ADITIVOS == "MAX(t.novo_fim_da_vigencia)"
    assert termo_do_contrato._LIGAR.count(termo_do_contrato.DATA_QUE_VALE_ENTRE_OS_ADITIVOS) == 1
    assert inspect.getsource(termo_do_contrato).count("MAX(") == 1  # a regra não está repetida em outra consulta


def test_grava_o_termo_de_qualquer_fonte_e_liga_ao_contrato_com_a_maior_data_e_a_data_da_rescisao(banco_url,
                                                                                                  monkeypatch):
    con = db.conectar("venda", banco_url)
    try:
        with db.escrever(con):
            _contrato(con, "fonte_a", "C1", vigencia_fim="2026-12-31")
            _contrato(con, "fonte_b", "C1", vigencia_fim="2026-12-31")  # a mesma chave em outra fonte é outro contrato
            _contrato(con, "fonte_c", "C9", fim_da_vigencia_nos_aditivos="2027-12-31", aditivos=1, rescindido=0)
        termos = [
            # o aditivo assinado por último traz a data menor: vale a maior data, e não a do mais recente
            _termo("fonte_a", "aditivo", "A1", "C1", assinado_em="2026-01-10", novo_fim_da_vigencia="2028-01-31",
                   numero="1", tipo_na_fonte="PRAZO", alteracao_de_valor="NENHUMA", valor=0, ano_do_arquivo=2025),
            _termo("fonte_a", "aditivo", "A2", "C1", assinado_em="2026-06-10", novo_fim_da_vigencia="2027-06-30"),
            _termo("fonte_a", "aditivo", "A3", "C1"),  # sem data nova: conta e não muda a data
            _termo("fonte_b", "aditivo", "A1", "C1", novo_fim_da_vigencia="2202-11-22"),  # a data sem teto, como veio
            _termo("fonte_a", "aditivo", "A4", "C2", novo_fim_da_vigencia="2029-01-31"),  # o contrato ainda não chegou
            _termo("fonte_a", "rescisao", "R1", "C2", rescindido_em="2026-10-05"),
            _termo("fonte_a", "rescisao", "R2", "C2", rescindido_em="2026-09-20"),
        ]
        resultado = banco.executar(con, "termos_do_contrato.gravar", {"termos": termos})
        assert resultado == {"gravados": 7, "iguais": 0, "aditivos": 5, "rescisoes": 2, "apostilas": 0, "com_data": 6, "sem_contrato_na_hora": 3,
                             "contratos_ligados": 2, "linhas_de_aditivo_encerradas": 0}
        assert _dos_termos(con, "fonte_a", "C1") == ("2028-01-31", 3, 0, None)
        assert _dos_termos(con, "fonte_b", "C1") == ("2202-11-22", 1, 0, None)
        assert _dos_termos(con, "fonte_c", "C9") == ("2027-12-31", 1, 0, None)  # a fonte sem termo aqui fica como estava
        assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 3  # nenhum contrato nasce do termo

        # O termo sem contrato fica guardado, e é ligado quando o contrato chega (quem grava o contrato chama ligar).
        with db.escrever(con), con.cursor() as cursor:
            _contrato(con, "fonte_a", "C2")
            assert termo_do_contrato.ligar(cursor, "fonte_a", ["C2", "C2", "C3"], HORA) == 1
            assert termo_do_contrato.ligar(cursor, "fonte_a", [], HORA) == 0
        assert _dos_termos(con, "fonte_a", "C2") == ("2029-01-31", 1, 1, "2026-09-20")  # rescindido na primeira data

        # Gravar de novo não repete linha nem muda contrato, e o termo trocado refaz a conta do contrato dele.
        de_novo = banco.executar(con, "termos_do_contrato.gravar", {"termos": termos})
        assert (de_novo["gravados"], de_novo["sem_contrato_na_hora"], de_novo["contratos_ligados"]) == (7, 0, 0)
        assert con.execute("SELECT COUNT(*) FROM termo_do_contrato").fetchone()[0] == 7
        trocado = banco.executar(con, "termos_do_contrato.gravar", {"termos": [
            _termo("fonte_a", "aditivo", "A1", "C1", novo_fim_da_vigencia="2027-01-31"),
            _termo("fonte_a", "aditivo", "A1", "C1", novo_fim_da_vigencia="2027-02-28")]})  # repetido: vale o último
        assert (trocado["gravados"], trocado["contratos_ligados"]) == (1, 1)
        assert _dos_termos(con, "fonte_a", "C1") == ("2027-06-30", 3, 0, None)

        contagem = banco.executar(con, "termos_do_contrato.contar", {"data_nova_depois_de": "2036-12-31"})
        assert contagem == {"data_nova_depois_de": "2036-12-31", "proxima": None, "termos_por_fonte_e_tipo": [
            {"fonte": "fonte_a", "tipo": "aditivo", "termos": 4, "com_contrato": 4, "sem_contrato": 0, "com_data": 3,
             "sem_data": 1, "com_data_nova_depois_da_data_pedida": 0},
            {"fonte": "fonte_a", "tipo": "rescisao", "termos": 2, "com_contrato": 2, "sem_contrato": 0, "com_data": 2,
             "sem_data": 0, "com_data_nova_depois_da_data_pedida": 0},
            {"fonte": "fonte_b", "tipo": "aditivo", "termos": 1, "com_contrato": 1, "sem_contrato": 0, "com_data": 1,
             "sem_data": 0, "com_data_nova_depois_da_data_pedida": 1}]}
        so_b = banco.executar(con, "termos_do_contrato.contar", {"fonte": "fonte_b"})
        assert [linha["fonte"] for linha in so_b["termos_por_fonte_e_tipo"]] == ["fonte_b"]

        # Em fatias de 3 termos, com o tempo do pedido já gasto, a soma das fatias dá a conta de um pedido só.
        monkeypatch.setattr(contagem_em_fatias, "TETO_DO_PEDIDO_S", -1.0)
        fatias = []
        somada = contagem_em_fatias.somar_as_fatias(
            lambda op, argumentos: fatias.append(banco.executar(con, op, argumentos)) or fatias[-1],
            "termos_do_contrato.contar", {"data_nova_depois_de": "2036-12-31", "limite": 3})
        assert len(fatias) == 3 and [fatia["proxima"] is None for fatia in fatias] == [False, False, True]
        assert fatias[0]["proxima"] == {"fonte": "fonte_a", "tipo": "aditivo", "chave_origem": "A3"}
        assert somada == {chave: valor for chave, valor in contagem.items() if chave != "proxima"}
        for errado in ({"limite": 0}, {"limite": "3"}, {"depois_de": "A3"}, {"depois_de": {"fonte": "fonte_a"}},
                       {"depois_de": {"fonte": "fonte_a", "tipo": "aditivo", "chave_origem": 3}}):
            with pytest.raises(termo_do_contrato.PedidoInvalido):
                banco.executar(con, "termos_do_contrato.contar", errado)
    finally:
        con.close()


def test_diz_quais_termos_sao_novos_ou_diferentes_sem_gravar_nada(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        um = _termo("fonte_a", "aditivo", "A1", "C1", novo_fim_da_vigencia="2028-01-31", valor=10.5, ano_do_arquivo=2025)
        outro = _termo("fonte_a", "aditivo", "A2", "C1")
        rescisao = _termo("fonte_a", "rescisao", "R1", "C2", rescindido_em="2026-10-05")
        assert termo_do_contrato.que_mudaram(con, "fonte_a", [um, outro, rescisao]) == [um, outro, rescisao]
        assert con.execute("SELECT COUNT(*) FROM termo_do_contrato").fetchone()[0] == 0
        termo_do_contrato.gravar(con, [um, outro, rescisao])
        assert termo_do_contrato.que_mudaram(con, "fonte_a", [um, outro, rescisao]) == []
        assert termo_do_contrato.que_mudaram(con, "fonte_a", []) == []
        com_outra_data = {**um, "novo_fim_da_vigencia": "2028-02-29"}
        de_outro_contrato = {**outro, "chave_origem_do_contrato": "C3"}
        assert termo_do_contrato.que_mudaram(con, "fonte_a", [com_outra_data, de_outro_contrato, rescisao]) == [
            com_outra_data, de_outro_contrato]
        # A mesma chave em outra fonte é outro termo.
        de_outra_fonte = {**um, "fonte": "fonte_b"}
        assert termo_do_contrato.que_mudaram(con, "fonte_b", [de_outra_fonte]) == [de_outra_fonte]
    finally:
        con.close()


def test_a_apostila_fica_guardada_e_nunca_muda_o_contrato_nem_o_que_so_tem_apostila(banco_url):
    """A apostila é o terceiro tipo de termo (migração 0033): o fim, a contagem de aditivos e a rescisão do contrato são
    os mesmos antes e depois dela, também no contrato conferido por outro caminho e no que só tem apostila."""
    con = db.conectar("venda", banco_url)
    try:
        with db.escrever(con):
            _contrato(con, "fonte_a", "C1", vigencia_fim="2026-12-31")
            _contrato(con, "fonte_a", "C2", fim_da_vigencia_nos_aditivos="2027-12-31", aditivos=4, rescindido=0)
            _contrato(con, "fonte_a", "C3")
            _contrato(con, "fonte_a", "C4", tipo=termo_do_contrato.SEM_O_ORIGINAL)
        termo_do_contrato.gravar(con, [
            _termo("fonte_a", "aditivo", "A1", "C1", novo_fim_da_vigencia="2028-01-31"),
            _termo("fonte_a", "rescisao", "R1", "C1", rescindido_em="2026-10-05"),
            _termo("fonte_a", "aditivo", "A4", "C4", novo_fim_da_vigencia="2028-01-31")])
        antes = [tuple(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")]
        assert [_dos_termos(con, "fonte_a", chave) for chave in ("C1", "C2", "C3")] == [
            ("2028-01-31", 1, 1, "2026-10-05"), ("2027-12-31", 4, 0, None), (None, None, None, None)]
        reajuste = {"tipo_na_fonte": "REAJUSTE", "descricao": "REAJUSTE PELO IPCA", "valor": 10.5}
        apostilas = [
            # a mesma chave do aditivo é outro termo, porque o tipo entra na chave
            _termo("fonte_a", "apostila", "A1", "C1", assinado_em="2026-03-01", **reajuste),
            _termo("fonte_a", "apostila", "P2", "C2", assinado_em="2026-04-01", **reajuste),
            _termo("fonte_a", "apostila", "P3", "C3", assinado_em="2026-05-01", **reajuste),
            _termo("fonte_a", "apostila", "P4", "C4"),
            _termo("fonte_a", "apostila", "P5", "C5", assinado_em="2026-05-01")]  # o contrato não está na base
        pedido = {"termos": apostilas, "so_o_que_mudou": True}
        assert banco.executar(con, "termos_do_contrato.gravar", pedido) == {
            "gravados": 5, "iguais": 0, "aditivos": 0, "rescisoes": 0, "apostilas": 5, "com_data": 4,
            "sem_contrato_na_hora": 2, "contratos_ligados": 0, "linhas_de_aditivo_encerradas": 0}  # o C4 e o C5
        # Quem grava o contrato chama ligar, e o contrato que só tem apostila continua como estava.
        with db.escrever(con), con.cursor() as cursor:
            assert termo_do_contrato.ligar(cursor, "fonte_a", ["C1", "C2", "C3", "C4"], HORA) == 0
        assert [tuple(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")] == antes
        # A segunda rodada grava 0, e a que mudou entra sozinha.
        de_novo = banco.executar(con, "termos_do_contrato.gravar", pedido)
        assert (de_novo["gravados"], de_novo["iguais"]) == (0, 5)
        apostilas[1]["descricao"] = "REAJUSTE PELO INPC"
        mudou = banco.executar(con, "termos_do_contrato.gravar", pedido)
        assert (mudou["gravados"], mudou["iguais"], mudou["apostilas"]) == (1, 4, 1)
        assert con.execute("SELECT descricao FROM termo_do_contrato WHERE chave_origem = 'P2'").fetchone()[0].endswith("INPC")
        contagem = termo_do_contrato.contar(con, "fonte_a")["termos_por_fonte_e_tipo"]
        assert [(c["tipo"], c["termos"], c["com_contrato"], c["com_data"]) for c in contagem] == [
            ("aditivo", 2, 1, 2), ("apostila", 5, 3, 4), ("rescisao", 1, 1, 1)]
        # O contrato que só tem apostila não tem termo que diga se ele conta como ativo.
        sem_original = termo_do_contrato.gravar_contratos_sem_o_original(con, [{"fonte": "fonte_a", "chave_origem": "C5"}])
        assert (sem_original["gravados"], sem_original["sem_termo"]) == (0, 1)
        # O aditivo que passa para outro contrato encerra a linha que só existia por ele, mesmo com a apostila ali.
        trocado = termo_do_contrato.gravar(con, [
            _termo("fonte_a", "aditivo", "A4", "C3", novo_fim_da_vigencia="2028-01-31")])
        assert trocado["linhas_de_aditivo_encerradas"] == 1
        for errado in ({"so_o_que_mudou": True}, {"termos": [], "so_o_que_mudou": "sim"}):
            with pytest.raises(EventoInvalido):
                banco.executar(con, "termos_do_contrato.gravar", errado)
    finally:
        con.close()


def test_recusa_o_termo_fora_da_regra_sem_gravar_nada(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        bom = _termo("fonte_a", "aditivo", "A1", "C1")
        errados = (
            "nao e lista", [bom] * (termo_do_contrato.MAXIMO_POR_PEDIDO + 1), ["nao e objeto"],
            [{**bom, "campo_a_mais": 1}], [{**bom, "fonte": ""}], [{**bom, "chave_origem_do_contrato": None}],
            [{**bom, "tipo": "outro"}], [{**bom, "numero": 1}], [{**bom, "descricao": 7}], [{**bom, "valor": -1}], [{**bom, "valor": True}],
            [{**bom, "novo_fim_da_vigencia": "31/01/2027"}], [{**bom, "ano_do_arquivo": 1999}],
            [{**bom, "rescindido_em": "2026-09-15"}],
            [_termo("fonte_a", "rescisao", "R1", "C1", novo_fim_da_vigencia="2027-01-31")],
            [_termo("fonte_a", "apostila", "P1", "C1", novo_fim_da_vigencia="2027-01-31")],
            [_termo("fonte_a", "apostila", "P1", "C1", rescindido_em="2027-01-31")],
        )
        for termos in errados:
            with pytest.raises(termo_do_contrato.PedidoInvalido):
                termo_do_contrato.gravar(con, termos)
        for fonte, depois_de in (("", None), (7, None), (None, "31/12/2036")):
            with pytest.raises(termo_do_contrato.PedidoInvalido):
                termo_do_contrato.contar(con, fonte, depois_de)
        assert termo_do_contrato.gravar(con, [])["gravados"] == 0
        assert con.execute("SELECT COUNT(*) FROM termo_do_contrato").fetchone()[0] == 0
    finally:
        con.close()
