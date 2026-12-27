"""A conta do decreto 826/2023 no caminho que a conferência do modelo usa, a leitura do Tribunal e quem lê os preços: cada teste cai se a regra dele sair do lugar."""
from __future__ import annotations

import datetime as dt

from contato import acesso_do_piloto, busca_de_precos as busca, preparo_dos_precos, precos_do_tribunal
from contato import juiz_da_base_de_leitura as juiz
from tests.test_compra_em_andamento import andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco
from tests.test_preparo_dos_precos import modelo, no_banco

HOJE = dt.date(2026, 12, 27)


def linha(n, valor, dias=30, orgao=None, **mais):
    return {"id": n, "dia": HOJE - dt.timedelta(days=dias), "quantidade": 10.0, "preco": valor, "unidade": "UNIDADE", "compra": f"contrato {n}", "descricao": "CADEIRA", "orgao_id": orgao or n,
            "empresa_id": None, "nota": 0.9, "veredito": "mesmo", "cabem": None, "porque": "", **mais}


def conta(*linhas):
    return {l["id"]: l for l in busca.escolher_conferidos(linhas, HOJE, 10.0)}


def test_o_preco_baixo_demais_e_o_alto_demais_saem_e_com_pouca_variacao_ninguem_sai():
    baixo = conta(*(linha(n, 100.0) for n in range(1, 5)), linha(5, 10.0))
    assert baixo[5]["usa"] is False and "inexequível" in baixo[5]["motivo"] and all(baixo[n]["usa"] for n in range(1, 5))
    alto = conta(*(linha(n, 100.0) for n in range(1, 5)), linha(5, 190.0))          # desvio de 34% da média
    assert alto[5]["usa"] is False and "excessivamente elevado" in alto[5]["motivo"]
    assert all(l["usa"] for l in conta(linha(1, 100.0), linha(2, 101.0), linha(3, 102.0), linha(4, 130.0)).values())       # 14%


def test_com_menos_de_tres_do_ultimo_ano_a_antiga_entra_corrigida():
    c = conta(linha(1, 100.0), linha(2, 100.0, dias=800), linha(3, 101.0, dias=800))
    vezes = busca.correcao(c[2]["dia"], HOJE)["vezes"]
    assert vezes > 1.05 and all(l["usa"] for l in c.values()) and c[1]["vale"] == 100.0 and c[2]["vale"] == round(100.0 * vezes, 2) and c[3]["vale"] == round(101.0 * vezes, 2)


def test_o_mesmo_orgao_com_o_mesmo_preco_conta_uma_vez():
    assert sorted(conta(linha(1, 100.0, orgao=7), linha(2, 100.0, orgao=7), linha(3, 100.0, orgao=8))) in ([1, 3], [2, 3])


def test_o_motivo_da_antiga_que_sobra_so_fala_em_tres_do_ultimo_ano_quando_ha_tres():
    c = conta(linha(99, 100.0), *(linha(n, 100.0 + n, dias=800) for n in range(1, 15)))
    sobram = [l["motivo"] for l in c.values() if not l["usa"]]
    assert sum(l["usa"] for l in c.values()) == busca.PARECIDOS and sobram and set(sobram) == {"Já há preços bastantes do mesmo produto."}
    com_tres = conta(*(linha(n, 100.0 + n) for n in range(1, 4)), linha(9, 100.0, dias=800))
    assert com_tres[9]["motivo"] == "A compra tem mais de um ano, e já há três preços do último ano."


def test_do_tribunal_a_obra_fica_de_fora_e_a_pessoa_fisica_sai_sem_nome():
    contrato = {"dat_assinatura": "20260510", "num_contrato": "7", "num_ano_contrato": "2026"}
    item = {"seq_orgao": "1", "vlr_item": "100.50", "dsc_item": "CADEIRA", "num_quant_item": "4", "dsc_unid_medida": "UNIDADE"}
    csvs = {"contratos": [{**contrato, "seq_contrato": "1", "dsc_naturezaobjeto": "1 - Obras"}, {**contrato, "seq_contrato": "2", "dsc_naturezaobjeto": "2 - Compras"}],
            "contContrato": [{"seq_contrato": "2", "num_doc_credor": "12345678909", "dsc_nome_credor": "FULANO DE TAL"}],
            "itemContrato": [{**item, "seq_contrato": "1", "seq_item_contrato": "10"}, {**item, "seq_contrato": "2", "seq_item_contrato": "20"}]}
    (p,) = precos_do_tribunal._da_cidade(csvs, "3118601", "Contagem", {})
    assert (p.chave, p.preco, p.quantidade, p.dia, p.compra) == ("20", 100.5, 4.0, "2026-05-10", "contrato 7/2026") and p.cnpj is None and p.empresa is None


def test_outra_secretaria_nao_le_no_banco_os_precos_nem_o_que_a_pessoa_fez(banco, quem):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 600.0), preco(3, 700.0))
    compra = abrir(quem)
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="tirou", preco_id=1, texto="Outro produto.")
    for usuario, ve in ((quem["saude"], True), (quem["obras"], False)):
        with acesso_do_piloto.visao_do_usuario(banco, usuario) as v:
            for tabela in ("precos_achados_do_item", "acao_na_pesquisa_de_precos"):
                assert bool(v.execute(f"SELECT count(*) AS n FROM {tabela}").fetchone()["n"]) is ve


def _muda(banco, compra):  # noqa: F811
    banco.execute("UPDATE item_do_pedido SET texto = 'muleta axilar' WHERE processo_id = %s", (compra,))
    banco.commit()


def test_o_item_que_muda_no_meio_da_resposta_nao_recebe_o_preco_do_texto_antigo(banco, quem):  # noqa: F811
    carregar(banco, *(preco(n, 500.0 + n) for n in range(1, 6)), *(preco(n, 50.0 + n, descricao="MULETA AXILAR EM ALUMINIO") for n in range(10, 15)))
    compra, responde, mudou = abrir(quem), modelo(), []

    def chamada(chave, corpo):
        if "Compras:" in corpo["messages"][0]["content"] and not mudou:
            mudou.append(_muda(banco, compra))
        return responde(chave, corpo)
    assert preparo_dos_precos.preparar(no_banco, quem["saude"], compra, "chave", chamada)["faltam"] == 1
    assert preparo_dos_precos.preparar(no_banco, quem["saude"], compra, "chave", modelo(outro=("CADEIRA",)))["prontos"] == 1
    assert float(certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["unitario"]) == 62.0


def test_o_item_que_mudou_com_o_modelo_fora_do_ar_e_pesquisado_pela_pagina(banco, quem):  # noqa: F811
    carregar(banco, *(preco(n, 500.0 + n) for n in range(1, 6)), *(preco(n, 50.0 + n, descricao="MULETA AXILAR EM ALUMINIO") for n in range(10, 15)))
    compra = abrir(quem)
    preparo_dos_precos.preparar(no_banco, quem["saude"], compra, "chave", modelo())
    _muda(banco, compra)

    def fora_do_ar(_chave, _corpo):
        raise juiz.ErroDoJuiz("HTTP 529")
    assert preparo_dos_precos.preparar(no_banco, quem["saude"], compra, "chave", fora_do_ar)["faltam"] == 1
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    assert (item["conferido"], float(item["unitario"])) == (False, 62.0) and andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True
