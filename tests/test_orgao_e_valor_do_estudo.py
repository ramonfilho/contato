"""A mesma prefeitura conta uma vez, e o termo da nuvem explica por que o valor dele não é o do estudo aprovado."""
from contato import entre_documentos, pesquisa_do_objeto as objeto, valor_preliminar
from contato import valores_do_objeto as valores


def test_contagem_e_um_orgao_so_em_qualquer_grafia():
    nomes = ["MUNICIPIO DE CONTAGEM", "Prefeitura Municipal de Contagem", "Município de Contagem", "Prefeitura do Município de Contagem"]
    assert {valores.mesmo_orgao(n) for n in nomes} == {"municipio contagem"} == {valores.mesmo_orgao("Secretaria de Saúde", contagem=True)}
    assert valores.mesmo_orgao("Câmara Municipal de Contagem") != "municipio contagem" != valores.mesmo_orgao("Prefeitura Municipal de Betim") == valores.mesmo_orgao("MUNICIPIO DE BETIM")
    termos = [objeto.Termo(n, "", pede=(("norma", "NBR 1"),)) for n in [*nomes[:2], "Prefeitura Municipal de Betim"]]
    dito = [x for x in objeto.que_se_repetem(termos) if x["o_que"] == "NBR 1"]
    assert [(x["orgaos"], x["de"]) for x in dito] == [(2, 2)]


def test_o_termo_le_o_valor_que_o_estudo_escreveu_e_explica_a_diferenca():
    itens = [{"id": 1, "quantidade": 10}, {"id": 2, "quantidade": 4}]
    de_antes = {"total": 1400.0, "itens": [{"unitario": 100.0, "total": 1000.0, "precos": 7}, {"unitario": 100.0, "total": 400.0, "precos": 3}]}
    estudo = [{"chave": "objeto", "quadros": []}, {"chave": "valor_estimado", "gravada_em": "2026-12-20T10:00:00", "quadros": [valor_preliminar.quadro({"itens": itens, "preliminar": de_antes})]}]
    lido = valor_preliminar.lido_do_estudo(estudo, itens)
    assert lido["total"] == 1400.0 and [x["unitario"] for x in lido["itens"]] == [100.0, 100.0] and lido["itens"][0]["precos"] == 7
    precos = {"total": 1500.0, "itens": [{"unitario": 110.0, "total": 1100.0, "precos": 5, "menor": 90.0, "maior": 130.0}, {"unitario": 100.0, "total": 400.0, "precos": 3, "menor": 90.0, "maior": 110.0}]}
    frase = entre_documentos.frase_do_valor({"itens": itens, "preliminar": lido, "precos": precos})
    assert "R$ 1.400,00" in frase and "R$ 1.500,00" in frase and "7% a mais" in frase and "No item 1" in frase and "o meio de 7 preços" in frase and "()" not in frase
    assert entre_documentos.frase_do_valor({"itens": itens, "preliminar": lido, "precos": {**precos, "total": 1400.0}}) == ""
    assert valor_preliminar.lido_do_estudo([], itens) is None and valor_preliminar.lido_do_estudo(estudo, itens[:1]) is None
