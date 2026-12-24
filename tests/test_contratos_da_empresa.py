"""Os contratos de uma empresa em outros órgãos (item 4.3, parte 2, Decisão 205): o índice da migração 0034, a leitura no banco da captação
(contato/contratos_da_empresa.py) e a passagem pela função do edital de fora. Dados inventados."""
from __future__ import annotations

import json

import pytest

from contato import contratos_da_empresa as peca
from contato import db, nuvem
from contato import entrega_do_edital_de_fora as entrega
from contato.lambdas import EventoInvalido, banco

AGORA = "2026-12-23T10:00:00-03:00"
EMPRESA, OUTRA = "11222333000181", "44555666000192"
DA_CASA, BETIM = "00000000000191", "18715508000131"
IBGE = "3118601"
OP = "contratos.da_empresa_em_outros_orgaos"


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("venda", banco_url)
    yield conexao
    conexao.close()


def _contrato(con, chave, assinada="2026-03-02", *, cnpj=EMPRESA, orgao=BETIM, fonte="pncp", etapa="contrato", ibge="3106705", objeto="Café", **mais):
    linha = {"fonte": fonte, "chave_origem": chave, "etapa": etapa, "cnpj_orgao": orgao, "orgao": "Prefeitura de Betim", "municipio": "Betim",
             "uf": "MG", "ibge": ibge, "objeto": objeto, "valor_final": 10.0, "fornecedor_cnpj": cnpj, "assinada_em": assinada,
             "lido_em": AGORA, "atualizado_em": AGORA, **mais}
    con.execute(f"INSERT INTO publicacao ({', '.join(linha)}) VALUES ({', '.join(['%s'] * len(linha))})", list(linha.values()))


def _dia_lido(con, dia):
    con.execute("INSERT INTO progresso_da_leitura_por_data_e_fonte (fonte, lista, pedaco, etapa, dia, total_gravado, primeira_leitura_em, lido_em) "
                "VALUES ('pncp', 'contrato', %s, 'contrato', %s, 1, %s, %s)", (dia, dia, AGORA, AGORA))


def _pede(con, cnpj=EMPRESA, orgaos=(DA_CASA,), ibge=IBGE):
    return banco.executar(con, OP, {"cnpj": cnpj, "orgaos": list(orgaos), "ibge": ibge})


def _chaves(r):
    return [c["chave_origem"] for c in r["contratos"]]


def test_vem_os_contratos_dos_outros_orgaos_do_mais_novo_para_o_mais_velho(con):
    with db.escrever(con):
        _contrato(con, "velho", "2023-01-10")
        _contrato(con, "novo", "2026-05-01", vigencia_fim="2027-05-01", fim_da_vigencia_nos_aditivos="2028-05-01")
        _contrato(con, "sem-data", None)
        _contrato(con, "da-casa", orgao=DA_CASA)
        _contrato(con, "da-casa-sem-cnpj", orgao=None, ibge=IBGE)
        _contrato(con, "de-fora-sem-cnpj", "2024-01-01", orgao=None)
        _contrato(con, "de-outra-empresa", cnpj=OUTRA)
        _contrato(con, "compra", etapa="compra")
    r = _pede(con)
    assert _chaves(r) == ["novo", "de-fora-sem-cnpj", "velho", "sem-data"]
    assert r["contratos"][0]["fim"] == "2028-05-01" and r["contratos"][0]["orgao"] == "Prefeitura de Betim" and r["ha_mais"] is False
    assert _pede(con, "99888777000166")["contratos"] == []


def test_o_mesmo_contrato_nas_duas_fontes_aparece_uma_vez_e_o_que_so_tem_uma_copia_fica(con):
    with db.escrever(con):
        _contrato(con, "portal")
        _contrato(con, "tribunal", fonte="tce_mg")
        _contrato(con, "tribunal-so", "2026-01-01", fonte="tce_mg")
        for chave, outra in (("tribunal", "portal"), ("tribunal-so", "nao-lido")):
            con.execute("INSERT INTO comparacao_do_contrato_com_outra_fonte (fonte, chave_origem, outra_fonte, resultado, chave_origem_na_outra_fonte, "
                        "comparado_em) VALUES ('tce_mg', %s, 'pncp', 'tem', %s, %s)", (chave, outra, AGORA))
        con.execute("INSERT INTO comparacao_do_contrato_com_outra_fonte (fonte, chave_origem, outra_fonte, resultado, chave_origem_na_outra_fonte, "
                    "comparado_em) VALUES ('pncp', 'portal', 'tce_mg', 'tem', 'tribunal', %s)", (AGORA,))   # a ligação nos dois sentidos
    assert _chaves(_pede(con)) == ["portal", "tribunal-so"]


def test_empresa_com_muitos_contratos_devolve_os_100_mais_novos_e_diz_que_ha_mais(con):
    with db.escrever(con):
        for n in range(160):
            _contrato(con, f"c{n:03d}", f"20{10 + n // 28}-{1 + n % 12:02d}-{1 + n % 28:02d}")
    r = _pede(con)
    datas = [c["assinada_em"] for c in r["contratos"]]
    assert len(datas) == peca.MOSTRADOS and r["ha_mais"] is True and datas == sorted(datas, reverse=True)
    todas = sorted((x["assinada_em"] for x in con.execute("SELECT assinada_em FROM publicacao").fetchall()), reverse=True)
    assert datas == todas[:peca.MOSTRADOS]


def test_diz_desde_que_dia_os_contratos_estao_guardados_e_o_periodo_que_falta(con):
    assert _pede(con)["guardados"] == {"desde": None, "faltam_de": None, "faltam_ate": None}
    with db.escrever(con):
        for dia in ("2022-01-01", "2022-01-02", "2022-01-05", "2022-01-06"):
            _dia_lido(con, dia)
    assert _pede(con)["guardados"] == {"desde": "2022-01-01", "faltam_de": "2022-01-03", "faltam_ate": "2022-01-04"}
    with db.escrever(con):
        for dia in ("2022-01-03", "2022-01-04"):
            _dia_lido(con, dia)
    assert _pede(con)["guardados"] == {"desde": "2022-01-01", "faltam_de": None, "faltam_ate": None}


def test_a_leitura_usa_o_indice_da_0034_e_sem_ele_recusa(con):
    with db.escrever(con):
        for n in range(600):
            _contrato(con, f"x{n}", cnpj=f"{n:014d}")
    con.execute("ANALYZE publicacao")
    plano = "\n".join(str(x[0]) for x in con.execute("EXPLAIN " + peca._CONTRATOS, {"cnpj": EMPRESA, "orgaos": [DA_CASA], "ibge": IBGE}).fetchall())
    assert peca.INDICE in plano and "Seq Scan on publicacao" not in plano
    # a volta tira o índice, a operação para antes de ler a tabela, e a ida de novo o refaz
    ida = db.PASTA_MIGRACOES / "0034_indice_dos_contratos_por_fornecedor.sql"
    con.execute((ida.parent / "volta" / ida.name).read_text(encoding="utf-8"))
    with pytest.raises(peca.IndiceAusente):
        _pede(con)
    # o migrar só aplica o que passa da versão atual, e a 0035 vem depois desta: ela sai também, pela volta dela
    con.execute((ida.parent / "volta" / "0035_linhas_e_tentativas_de_cada_rodada.sql").read_text(encoding="utf-8"))
    con.execute("DELETE FROM schema_version WHERE versao >= 34")
    assert db.migrar(con) == [34, 35]
    assert _pede(con)["contratos"] == []


def test_o_cpf_escrito_no_objeto_nao_sai(con):
    cpf = "123.456." + "789-09"
    with db.escrever(con):
        _contrato(con, "c", objeto=f"Oficina com {cpf}")
    assert _pede(con)["contratos"][0]["objeto"] == "Oficina com [CPF oculto]"


def test_pedido_fora_da_regra_e_recusado_e_a_conexao_continua_boa(con):
    for ruim in ({"cnpj": "123"}, {"cnpj": None}, {"orgaos": []}, {"orgaos": ["x"]}, {"orgaos": [DA_CASA] * 201}, {"ibge": "31"}):
        with pytest.raises(peca.PedidoInvalido):
            _pede(con, **ruim)
    with pytest.raises(EventoInvalido):
        banco.executar(con, OP, {"cnpj": EMPRESA})
    assert _pede(con)["ha_mais"] is False


# --- a passagem pela função do edital de fora, sem rede

PEDIDO = {"op": entrega.OP_CONTRATOS, "cnpj": EMPRESA, "orgaos": [DA_CASA], "ibge": IBGE}


def test_a_funcao_do_edital_de_fora_so_repassa_a_leitura(monkeypatch):
    vistos = []
    resultado = {"contratos": [], "ha_mais": False, "guardados": {}}
    monkeypatch.setenv(entrega.VARIAVEL_FUNCAO_DA_BUSCA, "funcao-do-banco")
    monkeypatch.setattr(nuvem, "invocar", lambda funcao, pedido, **k: vistos.append((funcao, json.loads(json.dumps(pedido)))) or {"ok": True, "resultado": resultado})
    assert entrega.handler(PEDIDO) == {"ok": True, "op": entrega.OP_CONTRATOS, "resultado": resultado}
    assert vistos == [("funcao-do-banco", {"op": OP, "cnpj": EMPRESA, "orgaos": [DA_CASA], "ibge": IBGE})]
    assert entrega.handler({**PEDIDO, "sql": "x"})["ok"] is False and len(vistos) == 1   # campo a mais nem chega ao banco


def test_a_recusa_do_banco_volta_como_falha(monkeypatch):
    monkeypatch.setattr(nuvem, "invocar", lambda *a, **k: {"ok": False, "erro": "IndiceAusente: x"})
    r = entrega.handler(PEDIDO)
    assert r["ok"] is False and "IndiceAusente" in r["erro"]
