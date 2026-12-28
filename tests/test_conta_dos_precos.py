"""A conta do decreto 826/2023 no caminho que a conferência do modelo usa, a leitura do Tribunal e quem lê os preços: cada teste cai se a regra dele sair do lugar."""
from __future__ import annotations

import pytest

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

import psycopg
import pytest

from contato import acesso_do_piloto, busca_de_precos as busca, db, pesquisa_de_precos, preparo_dos_precos, precos_do_tribunal, tabela_dos_precos, tela_dos_precos
from contato import juiz_da_base_de_leitura as juiz
from tests.test_compra_em_andamento import andar, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco
from tests.test_preparo_dos_precos import modelo, no_banco
from tests.test_preparo_dos_precos import _a_resposta_curta_do_teste  # noqa: F401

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


def recusar_o_antigo(quem, compra, item_id):  # noqa: F811
    """A conferência aceita os três primeiros e recusa o 4, que é antigo e fica guardado sem valor até a pessoa pôr de volta."""
    respostas = [{"id": n, "nota": 0.9, "veredito": "outro" if n == 4 else "mesmo", "cabem": None, "porque": ""} for n in range(1, 5)]
    assert certo("precos.guardar", usuario_id=quem["saude"], processo_id=compra, item_id=item_id, conferencia=respostas)["valem"] == 3


def test_o_preco_abaixo_de_um_real_multiplica_com_quatro_casas(banco, quem):  # noqa: F811
    """500.000 comprimidos a R$ 0,0240 são R$ 12.000. Com o centavo antes da conta, eram R$ 10.000."""
    carregar(banco, *(preco(n, v, descricao="DIPIRONA 500 MG COMPRIMIDO") for n, v in enumerate((0.0238, 0.0240, 0.0242), 1)), preco(4, 0.0236, dias=800, descricao="DIPIRONA 500 MG COMPRIMIDO"))
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude",
              itens=[{"tipo": None, "codigo": None, "quantidade": "500000", "texto": "dipirona 500 mg comprimido", "unidade": "unidade"}])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    pesquisa = certo("precos.ler", usuario_id=quem["saude"], processo_id=r["id"])
    assert float(pesquisa["itens"][0]["unitario"]) == 0.024 and float(pesquisa["total"]) == 12000.0
    # o antigo que a pessoa põe de volta também entra com quatro casas
    recusar_o_antigo(quem, r["id"], pesquisa["itens"][0]["item_id"])
    volta = certo("precos.anotar", usuario_id=quem["saude"], processo_id=r["id"], item_id=pesquisa["itens"][0]["item_id"], acao="pos", preco_id=4)["itens"][0]
    assert 0.0236 < next(p["vale"] for p in volta["precos"] if p["id"] == 4) < 0.04


def test_dois_precos_do_mesmo_orgao_abaixo_de_um_real_nao_viram_um_so_e_o_descarte_nao_usa_meio_centavo():
    assert len(conta(linha(1, 0.0240, orgao=7), linha(2, 0.0210, orgao=7), linha(3, 0.0240, orgao=7))) == 2
    usa = {k: l["usa"] for k, l in conta(linha(1, 0.0100), linha(2, 0.0102), linha(3, 0.0101), linha(4, 0.0100), linha(5, 0.0180)).items()}
    assert usa == {1: True, 2: True, 3: True, 4: True, 5: False}


def test_o_valor_enviado_nao_muda_quando_a_resposta_da_empresa_faz_seis_meses(banco, quem, monkeypatch):  # noqa: F811
    carregar(banco, preco(1, 500.0), preco(2, 600.0))
    compra, etapa = abrir(quem), "pesquisa-de-precos"
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    r = certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", empresa="Casa do Hospital", valor="900.00", dia=HOJE.isoformat())
    assert float(r["total"]) == 1200.0 and andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    monkeypatch.setattr(pesquisa_de_precos, "_hoje", lambda: HOJE + dt.timedelta(days=200))
    assert float(certo("precos.ler", usuario_id=quem["central"], processo_id=compra)["total"]) == 1200.0
    # devolvida, a pesquisa abre de novo, e a resposta de 200 dias saiu da conta
    assert andar(quem["central"], compra, etapa, "devolveu", "compras", motivo="Confira.")["feito"] is True
    assert float(certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["total"]) == 1100.0


def test_o_antigo_posto_de_volta_guarda_o_valor_do_dia_e_o_ipca_novo_nao_mexe_nele(banco, quem, monkeypatch):  # noqa: F811
    carregar(banco, *(preco(n, 500.0 + n) for n in range(1, 4)), preco(4, 400.0, dias=500))
    compra = abrir(quem)
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    recusar_o_antigo(quem, compra, item["item_id"])
    r = certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="pos", preco_id=4)
    vale = next(p["vale"] for p in r["itens"][0]["precos"] if p["id"] == 4)
    indice = busca._ipca()
    monkeypatch.setattr(busca, "_ipca", lambda: {m: v * (2 if m == max(indice) else 1) for m, v in indice.items()})
    assert next(p["vale"] for p in certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["precos"] if p["id"] == 4) == vale > 400.0


def test_a_justificativa_nao_chama_de_compra_publica_a_resposta_da_empresa(banco, quem):  # noqa: F811
    compra = abrir(quem)
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]
    r = certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="cotou", empresa="Casa do Hospital", valor="900.00", dia=HOJE.isoformat())["itens"][0]
    assert "não achou preço do mesmo produto" in r["justificativa_do_sistema"] and "1 empresa respondeu ao pedido de preço da prefeitura." in r["justificativa_do_sistema"]
    um = [{"fonte": pesquisa_de_precos.TRIBUNAL, "uf": "MG", "antigo": False}]
    assert "achou só 1 preço do mesmo produto na mesma unidade, do Tribunal de Contas de Minas Gerais. O valor" in pesquisa_de_precos._explica(um)
    assert "achou só 1 preço" in pesquisa_de_precos._explica(um, 1) and "1 empresa respondeu" in pesquisa_de_precos._explica(um, 1)


def do_portal(n, valor, cidade="Campinas", uf="SP", **mais):
    """Uma compra do Portal Nacional de Contratações Públicas, que traz o país inteiro."""
    return preco(n, valor, cidade=cidade, **mais)._replace(fonte="portal", chave=f"46137410000180-1-{n:06d}/2026-1", uf=uf)


DO_TRIBUNAL, DO_PORTAL = "do Tribunal de Contas de Minas Gerais", "do Portal Nacional de Contratações Públicas"


@pytest.mark.parametrize(("achados", "diz"), [
    ([preco(1, 500.0), preco(2, 510.0)], f"achou só 2 preços do mesmo produto na mesma unidade, os 2 {DO_TRIBUNAL}."),
    ([do_portal(1, 500.0)], f"achou só 1 preço do mesmo produto na mesma unidade, {DO_PORTAL} (SP)."),
    ([do_portal(1, 500.0), do_portal(2, 510.0, "Curitiba", "PR")], f"achou só 2 preços do mesmo produto na mesma unidade, os 2 {DO_PORTAL} (PR e SP)."),
    ([preco(1, 500.0), do_portal(2, 510.0)], f"achou só 2 preços do mesmo produto na mesma unidade, 1 {DO_TRIBUNAL} e 1 {DO_PORTAL} (SP)."),
    ([preco(1, 500.0, dias=500), preco(2, 510.0), preco(3, 505.0)], f"Entraram na conta 3 preços de compras públicas, os 3 {DO_TRIBUNAL}."),
    ([do_portal(1, 500.0, dias=500), do_portal(2, 510.0), do_portal(3, 505.0)], f"Entraram na conta 3 preços de compras públicas, os 3 {DO_PORTAL} (SP)."),
    ([preco(1, 500.0), do_portal(2, 510.0, dias=500), do_portal(3, 505.0, "Curitiba", "PR", dias=480)],
     f"Entraram na conta 3 preços de compras públicas, 1 {DO_TRIBUNAL} e 2 {DO_PORTAL} (PR e SP)."),
], ids=["só do Tribunal", "um só de São Paulo", "dois de fora", "misturados", "antigos do Tribunal", "antigos de fora", "antigos misturados"])
def test_a_justificativa_cita_a_fonte_de_cada_preco_usado(banco, quem, achados, diz):  # noqa: F811
    """A frase dizia "compras públicas de Minas Gerais" com preço de Campinas. Ela vai igual para a tela, para a planilha, para o texto de colar e para os documentos."""
    carregar(banco, *achados)
    compra = abrir(quem)
    pesquisa = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)
    item = pesquisa["itens"][0]
    escrita = item["justificativa_do_sistema"]
    assert diz in escrita and ("Minas" in escrita) == any(p.fonte == "tribunal" for p in achados)
    assert {p["fonte"] for p in item["precos"]} == {"Tribunal de Contas de Minas" if p.fonte == "tribunal" else "Portal Nacional" for p in achados}
    if item["falta"] == "justificativa":
        certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="justificou", texto=escrita)
    aberta = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    assert aberta["precos"]["itens"][0]["justificativa"] == escrita          # é daqui que os documentos leem
    pesquisa["itens"][0]["consultadas"] = []
    quadros = {q[0]: q for q in tabela_dos_precos.documento(aberta, pesquisa, "Ana", "Prefeitura de Contagem")["quadros"]}
    assert [l[-1] for l in quadros["Justificativas"][3]] == [escrita]        # e daqui a planilha e o texto de colar
    assert "provisorio" not in item and not any("rovisório" in f for f in quadros["Objeto e valor estimado"][1])      # a pesquisa sem a marca do provisório abre, e sem o aviso


def direto_no_banco(banco, quem, de, compra, item):  # noqa: F811
    """O que o banco aceita desta pessoa, sem o programa na frente."""
    aceitas, agora = set(), db.agora_iso()
    for nome, comando, valores in (
            ("acao", "INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, texto, usuario_id, feita_em) VALUES (%s, %s, 'justificou', 'x', %s, %s)", ()),
            ("consulta", "INSERT INTO consulta_a_empresa (processo_id, item_id, acao, empresa, dia, usuario_id, feita_em) VALUES (%s, %s, 'consultou', 'Empresa B', %s, %s, %s)", (HOJE,)),
            ("achado", "INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, usuario_id, pesquisados_em) VALUES (%s, %s, 'x', '[]', %s, %s)", ())):
        try:
            with acesso_do_piloto.acao_do_usuario(banco, quem[de]) as a:
                a.execute(comando, (compra, item, *valores, quem[de], agora))
            aceitas.add(nome)
        except psycopg.errors.CheckViolation as erro:
            assert "Os preços desta compra não mudam agora" in str(erro)
    return aceitas


def test_o_banco_recusa_sozinho_quem_esta_fora_da_vez_e_o_valor_enviado_ou_fechado(banco, quem):  # noqa: F811
    carregar(banco, *(preco(n, 500.0 + n) for n in range(1, 4)))
    compra, etapa, tudo = abrir(quem), "pesquisa-de-precos", {"acao", "consulta", "achado"}
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["item_id"]
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa="Casa do Hospital", valor="900.00", dia=HOJE.isoformat())
    assert direto_no_banco(banco, quem, "saude", compra, item) == tudo and direto_no_banco(banco, quem, "central", compra, item) == {"achado"}       # a procura do sistema roda para quem abre
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    assert direto_no_banco(banco, quem, "saude", compra, item) == set() == direto_no_banco(banco, quem, "central", compra, item)
    with pytest.raises(psycopg.errors.CheckViolation), acesso_do_piloto.acao_do_usuario(banco, quem["saude"]) as a:
        a.execute("INSERT INTO anexo_da_cotacao (acao_id, processo_id, nome, tipo, arquivo) SELECT id, processo_id, 'p.pdf', 'application/pdf', '%%PDF'::bytea "
                  "FROM acao_na_pesquisa_de_precos WHERE processo_id = %s AND acao = 'cotou'", (compra,))
    assert andar(quem["central"], compra, etapa, "devolveu", "compras", motivo="Confira.")["feito"] is True
    assert direto_no_banco(banco, quem, "saude", compra, item) == tudo
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True and andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True
    assert direto_no_banco(banco, quem, "saude", compra, item) == set() == direto_no_banco(banco, quem, "central", compra, item)


def test_o_banco_deixa_o_setor_de_compras_mexer_na_compra_que_ele_abriu_e_so_na_etapa_dos_precos(banco, quem):  # noqa: F811
    compra = certo("pedido.abrir", usuario_id=quem["central"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])["id"]
    item = banco.execute("SELECT id FROM item_do_pedido WHERE processo_id = %s", (compra,)).fetchone()["id"]
    banco.commit()
    assert direto_no_banco(banco, quem, "central", compra, item) == {"achado"}
    ate(quem["central"], quem["central"], compra, "pesquisa-de-precos")
    assert direto_no_banco(banco, quem, "central", compra, item) == {"acao", "consulta", "achado"}


@pytest.mark.parametrize(("valores", "unitario"), [((0.0100, 0.0101), "0.0101"), ((0.0240, 0.0241), "0.0241"), ((1.13, 1.14), "1.14"), ((1.14, 1.15), "1.15"), ((1.015,), "1.02")])
def test_a_metade_vai_sempre_para_cima(banco, quem, valores, unitario):  # noqa: F811
    carregar(banco, *(preco(n, v) for n, v in enumerate(valores, 1)))
    compra = abrir(quem)
    assert Decimal(str(certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["unitario"])) == Decimal(unitario)


def test_nenhum_par_de_precos_vizinhos_arredonda_para_baixo():
    for casas, de, ate_ in ((4, 1, 9999), (2, 100, 3000), (2, 10 ** 9, 10 ** 9 + 2000)):       # de um décimo de milésimo a dez milhões de reais
        for k in range(de, ate_):
            a, b = Decimal(k).scaleb(-casas), Decimal(k + 1).scaleb(-casas)
            assert Decimal(str(busca.da_moeda(busca.meio([float(a), float(b)])))) == ((a + b) / 2).quantize(a, ROUND_HALF_UP)


@pytest.mark.parametrize(("valor", "escrito"), [(1.005, "1,01"), (2.675, "2,68"), (1.015, "1,02"), (0.01005, "0,0101"), (0.24, "0,24"), (1234.565, "1.234,57")])
def test_a_tela_e_a_planilha_escrevem_a_metade_para_cima_como_na_conta(valor, escrito):
    assert tela_dos_precos.dinheiro(valor).split()[-1] == escrito
    assert tabela_dos_precos._dinheiro(valor) == Decimal(escrito.replace(".", "").replace(",", "."))
    assert busca.reais(valor).split()[-1] == (escrito if valor >= 1 else escrito.ljust(6, "0"))


def test_a_frase_do_descarte_nunca_diz_que_o_preco_passa_dele_mesmo():
    for grupo in ([0.6028, 0.8261, 1.06], [0.2871, 0.3928, 0.8279, 0.8848, 0.9291, 1.04]):
        precos = [{"vale": v, "usa": True, "motivo": ""} for v in grupo]
        busca._descartar(precos)
        assert not [p for p in precos if not p["usa"] and f"passa de {busca.reais(p['vale'])}," in p["motivo"]]
