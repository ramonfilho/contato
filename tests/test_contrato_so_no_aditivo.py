"""O contrato que a fonte só cita em aditivo conta como contrato ativo (contato/termo_do_contrato.py, 16/12/2026).

Palavras do Ramon, 16/12/2026: "Então precisa contar. Precisamos ter aditivos contando como contratos ativos." De
12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte." e "E o modelo em
dúvida continua na lista alvo até ser classificado." De 15/12/2026: "contrato único é contado uma vez só, independente da
fonte." e, sobre a data entre vários aditivos, "4- Maior data."

Os órgãos, os termos da busca e o dia do teste (09/12/2026, com o corte de 120 dias em 08/04/2027) são os de
tests/test_situacao.py. A fonte tem um nome inventado, porque a regra não conhece fonte nenhuma pelo nome. O órgão 2 é a
Câmara da Cidade A, que só compra a ouvidoria.
"""
from __future__ import annotations

import datetime as dt

import pytest

from contato import classificacao_do_contrato, comparacao_entre_fontes, db, publicacao, situacao, termo_do_contrato
from contato.lambdas import EventoInvalido, banco
from tests.test_situacao import AGORA, OUVIDORIA, PARES, cnpj, com_a_lista, con, pub  # noqa: F401 - fixtures
from tests.test_situacao_classificacao import classifica, linha
from tests.test_situacao_qualquer_fonte import ligar

HOJE = dt.date(2026, 12, 9)
FONTE = "fonte_nova"
OP = "termos_do_contrato.gravar_contratos_sem_o_original"
ANOTACAO = "aditivo sem o contrato original"


def termo(contrato: str, numero: int, tipo: str = "aditivo", **campos) -> dict:
    return {"fonte": FONTE, "tipo": tipo, "chave_origem": f"{tipo}-{numero}", "chave_origem_do_contrato": contrato,
            **campos}


def do_aditivo(chave: str, **campos) -> dict:
    """O contrato que só veio em aditivo, como o leitor da fonte entrega: o da Câmara da Cidade A, com o texto."""
    return {"fonte": FONTE, "chave_origem": chave, "ibge": "3100001", "orgao": "CAMARA MUNICIPAL DA CIDADE A",
            "tipo_do_orgao": "camara", "objeto": OUVIDORIA, "assinada_em": "2021-03-01", **campos}


def original(chave: str, **campos) -> dict:
    """O contrato original, como o leitor da fonte grava depois."""
    return {"fonte": FONTE, "chave_origem": chave, "etapa": "contrato", "objeto": OUVIDORIA, "cnpj_orgao": cnpj(2),
            "orgao": "CAMARA MUNICIPAL DA CIDADE A", "tipo": "Contrato (termo inicial)", "assinada_em": "2021-03-01",
            "vigencia_fim": "2025-12-31", **campos}


def contar_como_ativo(con, *contratos: dict) -> dict:  # noqa: F811 - a conexão do teste
    return termo_do_contrato.gravar_contratos_sem_o_original(con, list(contratos), HOJE)


def na_tabela(con, chave: str) -> dict | None:  # noqa: F811
    achada = con.execute("SELECT * FROM publicacao WHERE fonte = %s AND chave_origem = %s", (FONTE, chave)).fetchone()
    return dict(achada) if achada else None


def na_lista_alvo(con, orgao: int = 2) -> dict | None:  # noqa: F811
    """A linha do órgão na lista dos órgãos com potencial de compra, ou None quando ele saiu dela."""
    orgaos = situacao.orgaos_com_potencial(con, agora=AGORA, pares=PARES, nomes={
        "ouvidoria": "Ouvidoria", "atendimento": "Atendimento"})["orgaos"]
    return next((item for item in orgaos if item["cnpj_do_orgao"] == cnpj(orgao)), None)


def por_fonte(con) -> list[dict]:  # noqa: F811
    return situacao.contratos_por_fonte(con, agora=AGORA, pares=PARES)["contratos_por_fonte"]


def test_varios_aditivos_do_mesmo_contrato_viram_uma_linha_so_com_a_maior_data(con):  # noqa: F811
    termo_do_contrato.gravar(con, [
        termo("X1", 1, assinado_em="2024-01-10", novo_fim_da_vigencia="2027-12-31"),
        termo("X1", 2, assinado_em="2025-01-10", novo_fim_da_vigencia="2026-12-31"),  # assinado depois, com data menor
        termo("X1", 3)])                                                              # sem data nova
    assert na_tabela(con, "X1") is None and na_lista_alvo(con)["ainda_nao_tem"] == ["ouvidoria"]
    resultado = contar_como_ativo(con, do_aditivo("X1"))
    assert resultado == {"recebidos": 1, "gravados": 1, "com_texto": 1, "com_cnpj_do_orgao": 1, "sem_termo": 0,
                         "ja_tinham_o_original": 0, "sem_data_de_hoje_em_diante": 0, "encerrados_pela_rescisao": 0,
                         "achados_da_busca": 1, "erro_da_busca": None}
    gravada = na_tabela(con, "X1")
    assert {campo: gravada[campo] for campo in (
        "etapa", "tipo", "cnpj_orgao", "municipio", "uf", "ibge", "objeto", "assinada_em", "cancelada", "aditivos",
        "rescindido", "fim_da_vigencia_nos_aditivos", "vigencia_fim", "valor_final", "fornecedor_cnpj")} == {
        "etapa": "contrato", "tipo": ANOTACAO, "cnpj_orgao": cnpj(2), "municipio": "Cidade A", "uf": "MG",
        "ibge": "3100001", "objeto": OUVIDORIA, "assinada_em": "2021-03-01", "cancelada": 0, "aditivos": 3,
        "rescindido": 0, "fim_da_vigencia_nos_aditivos": "2027-12-31", "vigencia_fim": None, "valor_final": None,
        "fornecedor_cnpj": None}
    # Entregar de novo, com o texto do aditivo novo, troca a mesma linha, e o aditivo novo muda a data dela sozinho.
    termo_do_contrato.gravar(con, [termo("X1", 4, novo_fim_da_vigencia="2028-06-30")])
    assert na_tabela(con, "X1")["fim_da_vigencia_nos_aditivos"] == "2028-06-30"
    assert contar_como_ativo(con, do_aditivo("X1", objeto=f"{OUVIDORIA} | novo prazo"))["gravados"] == 1
    assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 1
    assert na_tabela(con, "X1")["objeto"].endswith("novo prazo")


def test_o_texto_do_aditivo_passa_pela_busca_e_pelo_modelo_e_o_orgao_so_sai_da_lista_com_a_leitura_sem_duvida(con):  # noqa: F811,E501
    termo_do_contrato.gravar(con, [termo("X1", 1, novo_fim_da_vigencia="2027-12-31")])
    contar_como_ativo(con, do_aditivo("X1"))
    contrato = {"fonte": FONTE, "chave_origem": "X1"}
    # A busca por palavras achou a ouvidoria, e o par entrou na fila do modelo barato com o texto do aditivo.
    fila = classificacao_do_contrato.sem_resposta(con, agora=AGORA)["pares"]
    assert [(par["fonte"], par["chave_origem"], par["produto"]) for par in fila] == [(FONTE, "X1", "ouvidoria")]
    assert OUVIDORIA in str(fila[0])
    # Sem leitura, e com a leitura em dúvida, o órgão continua na lista alvo.
    assert na_lista_alvo(con)["em_duvida"] == ["ouvidoria"]
    classifica(con, contrato, "produto_nosso", em_duvida=True)
    assert na_lista_alvo(con)["em_duvida"] == ["ouvidoria"]
    # Com a leitura sem dúvida, o órgão consta com contrato ativo, sai da lista, e a evidência traz a anotação.
    classifica(con, contrato, "produto_nosso")
    da_linha = linha(con, 2)
    assert (da_linha["situacao"], da_linha["evidencias"]) == ("tem", 1) and na_lista_alvo(con) is None
    evidencia = da_linha["evidencia"][0]
    assert (evidencia["fonte"], evidencia["tipo_do_documento"], evidencia["fim_da_vigencia_conferido"]) == (
        FONTE, ANOTACAO, "2027-12-31")
    assert por_fonte(con) == [{"fonte": FONTE, "tem": 1, "vence": 0, "contrato_vencido": 0}]


def test_sem_texto_o_contrato_e_de_produto_desconhecido_e_o_orgao_continua_na_lista_com_todos_os_produtos(con):  # noqa: F811,E501
    termo_do_contrato.gravar(con, [termo("X1", 1, novo_fim_da_vigencia="2027-12-31"),
                                   termo("X2", 2, novo_fim_da_vigencia="2027-12-31")])
    antes = na_lista_alvo(con)
    resultado = contar_como_ativo(con, do_aditivo("X1", objeto=None), do_aditivo("X2", objeto="   "))
    assert (resultado["gravados"], resultado["com_texto"], resultado["achados_da_busca"]) == (2, 0, 0)
    for chave in ("X1", "X2"):
        gravada = na_tabela(con, chave)
        assert (gravada["etapa"], gravada["tipo"], gravada["objeto"], gravada["fim_da_vigencia_nos_aditivos"]) == (
            "contrato", ANOTACAO, None, "2027-12-31")
    assert con.execute("SELECT COUNT(*) FROM contrato_potencial").fetchone()[0] == 0
    assert classificacao_do_contrato.sem_resposta(con, agora=AGORA)["pares"] == []
    assert na_lista_alvo(con) == antes and antes["ainda_nao_tem"] == ["ouvidoria"]


def test_so_conta_com_data_nova_de_hoje_em_diante_e_a_rescisao_encerra(con):  # noqa: F811
    termo_do_contrato.gravar(con, [
        termo("ultimo-dia", 1, novo_fim_da_vigencia="2026-12-09"),       # acaba hoje: ainda vale
        termo("data-absurda", 2, novo_fim_da_vigencia="2202-11-22"),     # a data fica como veio
        termo("vencido", 3, novo_fim_da_vigencia="2026-12-08"),
        termo("sem-data", 4),
        termo("rescindido", 5, novo_fim_da_vigencia="2027-12-31"),
        termo("rescindido", 6, "rescisao", rescindido_em="2026-11-30"),
        termo("rescindido-sem-data", 7, novo_fim_da_vigencia="2027-12-31"),
        termo("rescindido-sem-data", 8, "rescisao"),
        termo("rescisao-futura", 9, novo_fim_da_vigencia="2027-12-31"),
        termo("rescisao-futura", 10, "rescisao", rescindido_em="2027-03-01"),  # vale até o dia da rescisão
        termo("so-rescisao", 11, "rescisao", rescindido_em="2027-03-01")])
    chaves = ("ultimo-dia", "data-absurda", "vencido", "sem-data", "rescindido", "rescindido-sem-data",
              "rescisao-futura", "so-rescisao", "nenhum-termo")
    resultado = contar_como_ativo(con, *(do_aditivo(chave) for chave in chaves))
    assert {campo: resultado[campo] for campo in ("recebidos", "gravados", *termo_do_contrato.MOTIVOS)} == {
        "recebidos": 9, "gravados": 3, "sem_termo": 1, "ja_tinham_o_original": 0, "sem_data_de_hoje_em_diante": 3,
        "encerrados_pela_rescisao": 2}
    entraram = {chave for chave in chaves if na_tabela(con, chave)}
    assert entraram == {"ultimo-dia", "data-absurda", "rescisao-futura"}
    assert na_tabela(con, "data-absurda")["fim_da_vigencia_nos_aditivos"] == "2202-11-22"
    # A rescisão que chega depois de a linha existir encerra o contrato nela, sem apagar, e o órgão volta à lista.
    for chave in entraram:
        classifica(con, {"fonte": FONTE, "chave_origem": chave}, "produto_nosso")
    assert na_lista_alvo(con) is None
    termo_do_contrato.gravar(con, [termo("data-absurda", 12, "rescisao", rescindido_em="2026-12-01")])
    assert na_lista_alvo(con)["vence"] == ["ouvidoria"]  # sobraram o do último dia e o da rescisão de março
    assert (na_tabela(con, "data-absurda")["rescindido"], na_tabela(con, "data-absurda")["cancelada"]) == (1, 0)
    assert contar_como_ativo(con, do_aditivo("data-absurda"))["encerrados_pela_rescisao"] == 1


def test_o_original_com_a_mesma_chave_toma_o_lugar_da_linha_do_aditivo(con):  # noqa: F811
    termo_do_contrato.gravar(con, [termo("X1", 1, novo_fim_da_vigencia="2027-12-31")])
    contar_como_ativo(con, do_aditivo("X1"))
    classifica(con, {"fonte": FONTE, "chave_origem": "X1"}, "produto_nosso")
    publicacao.gravar(con, [original("X1", valor_final=1200.0)])
    gravada = na_tabela(con, "X1")
    assert (gravada["tipo"], gravada["vigencia_fim"], gravada["valor_final"], gravada["fim_da_vigencia_nos_aditivos"],
            gravada["aditivos"], gravada["cancelada"]) == (
        "Contrato (termo inicial)", "2025-12-31", 1200.0, "2027-12-31", 1, 0)
    assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 1
    da_linha = linha(con, 2)
    assert (da_linha["situacao"], da_linha["evidencias"], da_linha["evidencia"][0]["tipo_do_documento"]) == (
        "tem", 1, "Contrato (termo inicial)")
    # O aditivo entregue de novo não mexe no original.
    resultado = contar_como_ativo(con, do_aditivo("X1", objeto="texto do aditivo"))
    assert (resultado["gravados"], resultado["ja_tinham_o_original"]) == (0, 1)
    assert na_tabela(con, "X1") == gravada


def test_o_original_que_chega_com_outra_chave_encerra_a_linha_do_aditivo_e_o_contrato_conta_uma_vez(con):  # noqa: F811
    prazo, saida = termo("X1", 1, novo_fim_da_vigencia="2027-12-31"), termo("X1", 2, "rescisao", rescindido_em="2027-10-01")
    termo_do_contrato.gravar(con, [prazo, saida])
    contar_como_ativo(con, do_aditivo("X1"))
    classifica(con, {"fonte": FONTE, "chave_origem": "X1"}, "produto_nosso")
    publicacao.gravar(con, [original("Y9")])
    classifica(con, {"fonte": FONTE, "chave_origem": "Y9"}, "produto_nosso")
    assert linha(con, 2)["evidencias"] == 2  # antes de o leitor dizer que são o mesmo contrato
    # O leitor da fonte entrega os mesmos termos com a chave do original.
    resultado = termo_do_contrato.gravar(con, [{**item, "chave_origem_do_contrato": "Y9"} for item in (prazo, saida)])
    assert (resultado["contratos_ligados"], resultado["linhas_de_aditivo_encerradas"]) == (1, 1)
    do_original, encerrada = na_tabela(con, "Y9"), na_tabela(con, "X1")
    assert (do_original["fim_da_vigencia_nos_aditivos"], do_original["aditivos"], do_original["rescindido_em"]) == (
        "2027-12-31", 1, "2027-10-01")
    assert (encerrada["tipo"], encerrada["cancelada"], encerrada["fim_da_vigencia_nos_aditivos"], encerrada["aditivos"],
            encerrada["rescindido"], encerrada["rescindido_em"]) == (ANOTACAO, 1, None, 0, 0, None)
    da_linha = linha(con, 2)
    assert (da_linha["situacao"], da_linha["evidencias"], da_linha["evidencia"][0]["chave_origem"]) == ("tem", 1, "Y9")
    assert por_fonte(con) == [{"fonte": FONTE, "tem": 1, "vence": 0, "contrato_vencido": 0}]
    # Repetir não muda nada, e a linha encerrada só volta a contar se os termos voltarem para ela.
    de_novo = termo_do_contrato.gravar(con, [{**prazo, "chave_origem_do_contrato": "Y9"}])
    assert (de_novo["contratos_ligados"], de_novo["linhas_de_aditivo_encerradas"]) == (0, 0)
    assert contar_como_ativo(con, do_aditivo("X1"))["sem_termo"] == 1
    assert termo_do_contrato.gravar(con, [prazo])["linhas_de_aditivo_encerradas"] == 0  # Y9 é original e nunca é encerrado
    assert contar_como_ativo(con, do_aditivo("X1"))["gravados"] == 1
    assert (na_tabela(con, "X1")["cancelada"], na_tabela(con, "X1")["fim_da_vigencia_nos_aditivos"]) == (0, "2027-12-31")


def test_a_linha_encerrada_nao_conta_como_copia_e_a_classificacao_dela_continua_valendo_para_a_copia(con):  # noqa: F811
    """O aditivo X1 foi ligado ao contrato do Portal, que herda a leitura dele e nunca vai ao modelo. Quando o original
    chega com outra chave, a linha do aditivo é encerrada, e o do Portal não volta a valer como contrato não lido."""
    do_portal = pub(2, 1, vigencia_fim="2027-06-30")
    prazo = termo("X1", 1, novo_fim_da_vigencia="2027-12-31")
    termo_do_contrato.gravar(con, [prazo])
    contar_como_ativo(con, do_aditivo("X1"))
    publicacao.gravar(con, [do_portal])
    classifica(con, {"fonte": FONTE, "chave_origem": "X1"}, "produto_nosso")
    ligar(con, {"fonte": FONTE, "chave_origem": "X1"}, do_portal)
    junta = linha(con, 2)
    assert (junta["situacao"], junta["evidencias"], junta["contratos_em_duvida"]) == ("tem", 1, 0)
    assert (junta["evidencia"][0]["copias_em_outra_fonte"], junta["evidencia"][0]["fim_da_vigencia_conferido"]) == (
        1, "2027-12-31")
    publicacao.gravar(con, [original("Y9")])
    termo_do_contrato.gravar(con, [{**prazo, "chave_origem_do_contrato": "Y9"}])
    classifica(con, {"fonte": FONTE, "chave_origem": "Y9"}, "produto_nosso")
    depois = linha(con, 2)
    chaves = {item["chave_origem"]: (item["fim_da_vigencia_conferido"], item["copias_em_outra_fonte"])
              for item in depois["evidencia"]}
    assert chaves == {"Y9": ("2027-12-31", 0), do_portal["chave_origem"]: ("2027-06-30", 0)}
    assert depois["contratos_em_duvida"] == 0
    # A comparação seguinte liga o original ao do Portal, e o contrato volta a contar uma vez só.
    ligar(con, {"fonte": FONTE, "chave_origem": "Y9"}, do_portal)
    final = linha(con, 2)
    assert (final["situacao"], final["evidencias"], final["evidencia"][0]["copias_em_outra_fonte"],
            final["evidencia"][0]["fim_da_vigencia_conferido"]) == ("tem", 1, 1, "2027-12-31")


def test_o_cnpj_do_orgao_sai_da_cidade_e_do_tipo_e_o_que_a_fonte_trouxe_fica(con):  # noqa: F811
    casos = {"camara": do_aditivo("camara"), "prefeitura": do_aditivo("prefeitura", tipo_do_orgao="prefeitura"),
             "outro": do_aditivo("outro", tipo_do_orgao="outro"), "sem-tipo": do_aditivo("sem-tipo", tipo_do_orgao=None),
             "sem-cidade": do_aditivo("sem-cidade", ibge=None),
             "da-fonte": do_aditivo("da-fonte", cnpj_orgao=cnpj(22), municipio="Cidade da fonte", uf="SP")}
    termo_do_contrato.gravar(con, [termo(chave, numero, novo_fim_da_vigencia="2027-12-31")
                                   for numero, chave in enumerate(casos)])
    resultado = contar_como_ativo(con, *casos.values())
    assert (resultado["gravados"], resultado["com_cnpj_do_orgao"]) == (6, 3)
    assert {chave: (na_tabela(con, chave)["cnpj_orgao"], na_tabela(con, chave)["municipio"], na_tabela(con, chave)["uf"])
            for chave in casos} == {
        "camara": (cnpj(2), "Cidade A", "MG"), "prefeitura": (cnpj(1), "Cidade A", "MG"),
        "outro": (None, "Cidade A", "MG"), "sem-tipo": (None, "Cidade A", "MG"), "sem-cidade": (None, None, None),
        "da-fonte": (cnpj(22), "Cidade da fonte", "SP")}
    # Com duas Câmaras na mesma cidade do mapa, a cidade e o tipo não dizem qual é, e o contrato fica sem CNPJ.
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, '3100001', 'camara', 'OUTRA CAMARA')",
                    (cnpj(99),))
    contar_como_ativo(con, do_aditivo("camara"))
    assert na_tabela(con, "camara")["cnpj_orgao"] is None


def test_o_termo_do_contrato_que_so_veio_em_aditivo_continua_contado_como_termo_sem_contrato(con):  # noqa: F811
    primeiro = termo_do_contrato.gravar(con, [termo("X1", 1, novo_fim_da_vigencia="2027-12-31")])
    contar_como_ativo(con, do_aditivo("X1"))
    segundo = termo_do_contrato.gravar(con, [termo("X1", 1, novo_fim_da_vigencia="2027-12-31")])
    assert (primeiro["sem_contrato_na_hora"], segundo["sem_contrato_na_hora"]) == (1, 1)

    def dos_aditivos() -> tuple[int, int]:
        contagem = termo_do_contrato.contar(con, FONTE)["termos_por_fonte_e_tipo"][0]
        return contagem["com_contrato"], contagem["sem_contrato"]

    assert dos_aditivos() == (0, 1)
    publicacao.gravar(con, [original("X1")])
    assert dos_aditivos() == (1, 0)


@pytest.mark.parametrize("pedido", [
    "nao e lista", ["nao e objeto"], [do_aditivo("X1")] * (termo_do_contrato.MAXIMO_POR_PEDIDO + 1),
    [do_aditivo("X1", tipo="Contrato")], [do_aditivo("X1", etapa="contrato")], [do_aditivo("X1", cancelada=0)],
    [do_aditivo("")], [do_aditivo("X1", fonte="Fonte Nova")], [do_aditivo("X1", objeto=7)],
    [do_aditivo("X1", tipo_do_orgao=7)], [do_aditivo("X1", valor_final=-1)], [do_aditivo("X1", fim="2027-12-31")],
])
def test_o_pedido_fora_da_regra_e_recusado_inteiro(con, pedido):  # noqa: F811
    termo_do_contrato.gravar(con, [termo("X1", 1, novo_fim_da_vigencia="2027-12-31"),
                                   termo("X2", 2, novo_fim_da_vigencia="2027-12-31")])
    if isinstance(pedido, list) and len(pedido) == 1:
        pedido = [do_aditivo("X2"), *pedido]  # o item bom do mesmo pedido também não entra
    with pytest.raises(termo_do_contrato.PedidoInvalido):
        contar_como_ativo(con, *pedido) if isinstance(pedido, list) else banco.executar(con, OP, {"contratos": pedido})
    assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 0


def test_a_funcao_do_banco_tem_a_operacao_e_usa_a_data_de_hoje(con):  # noqa: F811
    hoje = dt.datetime.now(db.FUSO).date()
    termo_do_contrato.gravar(con, [termo("de-hoje", 1, novo_fim_da_vigencia=hoje.isoformat()),
                                   termo("de-ontem", 2, novo_fim_da_vigencia=(hoje - dt.timedelta(days=1)).isoformat())])
    assert OP in banco.OPERACOES
    resultado = banco.executar(con, OP, {"contratos": [do_aditivo("de-hoje"), do_aditivo("de-ontem"),
                                                       do_aditivo("de-ontem")]})  # o repetido do pedido conta uma vez
    assert (resultado["recebidos"], resultado["gravados"], resultado["sem_data_de_hoje_em_diante"]) == (2, 1, 1)
    assert banco.executar(con, OP, {"contratos": []})["recebidos"] == 0
    for errado in ({}, {"contratos": [], "hoje": "2026-12-09"}):
        with pytest.raises(EventoInvalido):
            banco.executar(con, OP, errado)


def test_a_comparacao_liga_o_aditivo_ao_contrato_de_outra_fonte_quando_ele_traz_fornecedor_e_texto(con, monkeypatch):  # noqa: F811,E501
    """O contrato único conta uma vez também quando um lado só veio em aditivo, pelas réguas que já existem. Sem o
    fornecedor e sem o valor no aditivo, as réguas não ligam, e o contrato conta nas duas fontes. Este é o limite de
    hoje, e trocar a régua é decisão do Ramon."""
    monkeypatch.setattr(comparacao_entre_fontes, "PARES", ((FONTE, "pncp"),))
    fornecedor, texto = "11222333000181", "Licença de software de ouvidoria com suporte técnico mensal"
    do_portal = pub(2, 1, texto, vigencia_fim="2026-12-31", assinada_em="2021-03-05", fornecedor_cnpj=fornecedor,
                    valor_final=1200.0)
    publicacao.gravar(con, [do_portal])
    termo_do_contrato.gravar(con, [termo("com-fornecedor", 1, novo_fim_da_vigencia="2027-12-31"),
                                   termo("sem-fornecedor", 2, novo_fim_da_vigencia="2027-12-31"),
                                   termo("sem-texto", 3, novo_fim_da_vigencia="2027-12-31")])
    contar_como_ativo(con, do_aditivo("com-fornecedor", objeto=texto, fornecedor_cnpj=fornecedor))
    assert classificacao_do_contrato.sem_resposta(con, agora=AGORA)["pares"][0]["fonte"] == "pncp"  # o outro espera
    comparar = {"fonte": FONTE, "outra_fonte": "pncp", "so_suspeitos": False}
    primeira = banco.executar(con, "contratos.comparar_entre_fontes", comparar)
    assert (primeira["tem"], primeira["mesmo_objeto"], primeira["nao_tem"]) == (1, 1, 0)
    for fonte, chave in ((FONTE, "com-fornecedor"), ("pncp", do_portal["chave_origem"])):
        classifica(con, {"fonte": fonte, "chave_origem": chave}, "produto_nosso")
    da_linha = linha(con, 2)
    assert (da_linha["situacao"], da_linha["evidencias"], da_linha["evidencia"][0]["fim_da_vigencia_conferido"]) == (
        "tem", 1, "2027-12-31")  # uma vez só, com a data do aditivo
    assert sum(sum(valor for campo, valor in item.items() if campo != "fonte") for item in por_fonte(con)) == 1
    # O limite: sem fornecedor e sem valor a régua não liga, e sem texto também não. O contrato aparece nas duas fontes.
    contar_como_ativo(con, do_aditivo("sem-fornecedor", objeto=texto), do_aditivo("sem-texto", objeto=None))
    segunda = banco.executar(con, "contratos.comparar_entre_fontes", comparar)
    assert (segunda["tem"], segunda["nao_tem"]) == (0, 2)
    assert linha(con, 2)["evidencias"] == 1 and linha(con, 2)["contratos_em_duvida"] == 1
