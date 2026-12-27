"""O dado corrigido numa parte muda no resto do documento, volta com um clique, e o Anexo I do edital é o termo aprovado (contato/troca_do_dado.py e contato/ficha_guardada.py, 27/12/2026)."""
from __future__ import annotations

from contato import anexo_do_termo, edital, redator, regras_do_edital
from contato import ficha_guardada as fg
from tests.test_compra_em_andamento import abrir, andar, ate, banco, certo, chamar, escrever, piloto, quem  # noqa: F401


def regra(texto, valor):
    return {"texto": texto, "origem": "o que Contagem mais usa", "valor": valor}


FICHA = {"regras": {"prazo": regra("Prazo da entrega: 15 dias, contados da ordem de fornecimento.", "15 dias"), "pagamento": regra("Pagamento em até 30 dias corridos, contados da nota fiscal.", "30 dias corridos"),
                    "local": {"texto": "Local: Rua das Acácias, 100, Bairro Eldorado.", "origem": "o pedido da secretaria"}},
         "decide": {"requisitos": [{"exigencia": "Peso do saco de ração", "medida": "15 kg", "origem": "o estudo"}]}}


def parte(ordem, titulo, texto, linhas=()):
    return {"ordem": ordem, "chave": f"p{ordem}", "titulo": titulo, "texto": texto, "quadros": [{"titulo": "Quadro", "cabeca": ["O que é", "Medida"], "linhas": [list(l) for l in linhas]}] if linhas else []}


def corrigida(p, de, para, ficha=FICHA):
    nova, mudou = fg.correcao(ficha, p, p["texto"].replace(de, para), "termo de referência")
    assert mudou, "a correção não achou o dado"
    return nova, mudou


def test_o_prazo_corrigido_muda_no_texto_e_no_quadro_e_o_prazo_de_outro_assunto_fica():
    partes = [parte(1, "Entrega", "A entrega será feita em até 15 dias, contados da ordem. A defesa prévia tem prazo de 15 dias."),
              parte(2, "Resumo", "", [["Prazo de entrega", "15 dias, contados da ordem"], ["Prazo do recurso", "15 dias"]]),
              parte(3, "Sanções", "O recurso contra a multa é apresentado em 15 dias.")]
    ficha, mudou = corrigida(parte(9, "Prazo de entrega", "O prazo de entrega é de 15 dias."), "15 dias", "20 dias")
    novas, feitas = fg.trocar(partes, ficha, mudou)
    assert novas[0]["texto"] == "A entrega será feita em até 20 dias, contados da ordem. A defesa prévia tem prazo de 15 dias."
    assert novas[1]["quadros"][0]["linhas"] == [["Prazo de entrega", "20 dias, contados da ordem"], ["Prazo do recurso", "15 dias"]] and novas[2] == partes[2]
    assert partes[1]["quadros"][0]["linhas"][0][1] == "15 dias, contados da ordem", "o quadro de antes não muda"
    assert feitas == [{"chave": "prazo", "nome": "Prazo da entrega", "antes": "15 dias, contados da ordem de fornecimento", "agora": "20 dias, contados da ordem de fornecimento", "partes": [1, 2]}]
    assert fg.diferencas(novas, ficha, mudou) == [] and [d["partes"] for d in fg.diferencas(partes, ficha, mudou)] == [[1, 2]]


def test_a_medida_do_requisito_e_o_endereco_tambem_mudam_no_quadro_e_no_texto():
    ficha, mudou = corrigida(parte(1, "Requisitos", "O saco de ração tem peso de 15 kg."), "15 kg", "20 kg")
    novas, feitas = fg.trocar([parte(2, "Quadro dos requisitos", "", [["Peso do saco de ração", "15 kg"], ["Peso da caixa de areia", "15 kg"]])], ficha, mudou)
    assert novas[0]["quadros"][0]["linhas"] == [["Peso do saco de ração", "20 kg"], ["Peso da caixa de areia", "15 kg"]] and feitas[0]["partes"] == [2]
    nova = {**FICHA, "regras": {**FICHA["regras"], "local": {"texto": "Local: Avenida Brasil, 500, Centro.", "origem": "corrigido por uma pessoa no termo de referência"}}}
    novas, feitas = fg.trocar([parte(3, "Entrega", "Os sacos vão para a RUA DAS ACÁCIAS, 100, Bairro Eldorado, em dia útil.")], nova, fg.comparar(FICHA, nova))
    assert novas[0]["texto"] == "Os sacos vão para a Avenida Brasil, 500, Centro, em dia útil." and feitas[0]["chave"] == "local"


def test_o_pagamento_corrigido_de_corridos_para_uteis_nao_mexe_na_medida_da_entrega():
    ficha = {**FICHA, "decide": {"requisitos": [{"exigencia": "Entrega", "medida": "entrega em até 15 dias corridos após a ordem", "origem": "o estudo"}]}}
    frase = "O pagamento sai em até 30 dias corridos depois da entrega."
    nova, mudou = fg.correcao(ficha, parte(1, "Pagamento", frase), frase.replace("30 dias corridos", "20 dias úteis"), "edital")
    assert [m["chave"] for m in mudou] == ["pagamento"] and nova["decide"] == ficha["decide"]
    nova, mudou = fg.correcao(ficha, parte(1, "Entrega", "A entrega será feita em até 15 dias."), "A entrega será feita em até 20 dias.", "estudo técnico")
    assert nova["decide"]["requisitos"][0]["medida"] == "entrega em até 20 dias após a ordem" and [m["chave"] for m in mudou] == ["prazo", "requisito:Entrega"], "a medida do requisito diz o mesmo prazo"
    frase = "A defesa da entrega recusada é feita em 10 dias corridos."
    assert fg.correcao(ficha, parte(1, "Sanções", frase), frase.replace("corridos", "úteis"), "edital")[1] == []


def test_o_edital_diz_o_prazo_que_esta_no_banco_e_nao_o_horario_da_entrega():
    termo = [parte(1, "Objeto", "Aquisição de ração por pregão, menor preço por item."), {**parte(2, "Execução", "A entrega é feita em dia útil, em horário das 8 às 16 horas. A entrega sai no prazo de 15 dias."), "chave": "execucao"}]
    r = edital.RedacaoDoEdital(edital.EDITAL, {"titulo": "Ração", "secretaria": "Saúde", "itens": []}, None, lambda *_: None, termo=termo)
    assert r.ficha["regras"]["prazo"]["valor"] == "15 dias"
    nova, mudou = corrigida(parte(9, "Prazo de entrega", "O prazo de entrega é de 15 dias."), "15 dias", "20 dias")
    r = edital.RedacaoDoEdital(edital.EDITAL, {"titulo": "Ração", "secretaria": "Saúde", "itens": []}, None, lambda *_: None, termo=termo, guardada=nova, mudancas=mudou)
    montado = {k: texto + str(quadros) for k, (texto, quadros, _) in r.montar().items()}
    assert "20 dias" in montado["capa"] and "A entrega sai no prazo de 15 dias." in montado["anexo_i_02"], "o corpo diz o valor de agora, e o anexo é o termo aprovado"


def test_o_preco_de_menos_de_um_real_sai_com_quatro_casas_no_termo_no_edital_e_na_minuta():
    assert [regras_do_edital.preco(v) for v in (0.024, 0.5, 1, 1234.5)] == ["R$ 0,0240", "R$ 0,5000", "R$ 1,00", "R$ 1.234,50"]
    itens = [{"id": 1, "texto": "Folha de papel A4", "quantidade": 100000, "unidade": "folha"}]
    compra = {"titulo": "Papel", "secretaria": "Administração", "itens": itens, "precos": {"itens": [{"item_id": 1, "unitario": 0.024, "total": 2400.0}], "total": 2400.0}}
    assert edital.itens_com_valor({**compra, "precos": {"itens": [{"item_id": 1, "total": 2400.0}], "total": 2400.0}})[0]["unitario"] == 0.024
    r = edital.RedacaoDoEdital(edital.EDITAL, compra, None, lambda *_: None, termo=[{"ordem": 1, "chave": "objeto", "titulo": "Objeto", "texto": "Compra de papel A4 por pregão, menor preço por item.", "quadros": []}])
    assert (r.linhas_dos_itens()[0]["preco"], r.linhas_dos_itens()[0]["soma"]) == ("R$ 0,0240", "R$ 2.400,00")
    assert any("R$ 0,0240 por unidade, R$ 2.400,00 no total" in f for f in redator.fatos_da_compra({**compra, "itens": [{**itens[0], "unitario": 0.024, "total": 2400.0}]}))


def escreve(usuario, compra, tipo, partes, ficha=None):
    d = certo("documento.comecar", usuario_id=usuario, processo_id=compra, tipo=tipo)["documento_id"]
    certo("documento.partes", usuario_id=usuario, documento_id=d, redator="Redator de teste", partes=[{k: p[k] for k in ("ordem", "chave", "titulo")} for p in partes])
    if ficha:
        certo("documento.guardar_ficha", usuario_id=usuario, documento_id=d, ficha=ficha)
    for p in partes:
        for estado in ("escrevendo", "pronta"):
            certo("documento.gravar_parte", usuario_id=usuario, documento_id=d, ordem=p["ordem"], estado=estado, texto=p["texto"], quadros=p["quadros"])
    certo("documento.terminar", usuario_id=usuario, documento_id=d)


def test_a_troca_volta_com_um_clique_e_o_termo_aprovado_volta_a_secretaria_antes_de_o_edital_seguir(quem):  # noqa: F811
    secretaria, central = quem["saude"], quem["central"]
    compra = abrir(secretaria)
    ate(secretaria, central, compra, "termo-de-referencia")
    paga, entrega = "O pagamento sai em até 30 dias corridos, contados da nota fiscal.", "A entrega será feita em até 15 dias."
    termo = [parte(1, "Entrega", entrega), parte(2, "Pagamento", paga), parte(3, "Obrigações", f"São da contratada: a entrega em até 15 dias. {paga}")]
    escreve(secretaria, compra, "termo_de_referencia", termo, FICHA)
    ler = lambda tipo, usuario=central: certo("documento.ler", usuario_id=usuario, processo_id=compra, tipo=tipo)          # noqa: E731
    textos = lambda tipo: [p["texto"] for p in ler(tipo)["partes"]]          # noqa: E731

    def corrige(usuario, tipo, ordem, de, para):
        p = next(p for p in ler(tipo)["partes"] if p["ordem"] == ordem)
        return certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=ordem, texto=p["texto"].replace(de, para), sobre=p["id"])

    # no termo: a parte 3 acompanha a 1, e o clique que desfaz não toca na que a pessoa mudou depois
    assert corrige(secretaria, "termo_de_referencia", 1, "15 dias", "20 dias")["trocou"] is True
    assert textos("termo_de_referencia")[2] == f"São da contratada: a entrega em até 20 dias. {paga}"
    trocou = ler("termo_de_referencia")["documento"]["trocou"]
    assert [(d["nome"], d["partes"]) for t in trocou for d in t["dados"]] == [("Prazo da entrega", [3])]
    desfaz = {"usuario_id": secretaria, "processo_id": compra, "tipo": "termo_de_referencia", "troca": trocou[0]["troca"]}
    assert certo("documento.desfazer_troca", **desfaz) == {"voltaram": [3]} and "em até 15 dias" in textos("termo_de_referencia")[2]
    assert certo("documento.desfazer_troca", **desfaz) == {"voltaram": []} and ler("termo_de_referencia")["documento"]["trocou"] == []
    assert corrige(secretaria, "termo_de_referencia", 3, "15 dias", "20 dias")["gravada"] is True
    assert "voltaram" not in str(chamar("documento.desfazer_troca", **{**desfaz, "usuario_id": quem["obras"]})), "a outra secretaria nem vê a compra"
    for usuario, acao, por in ((secretaria, "enviou", "secretaria"), (central, "aprovou", "compras")):
        assert andar(usuario, compra, "termo-de-referencia", acao, por)["feito"] is True
    escrever(secretaria, compra, "requisicao")
    for usuario, acao, por in ((secretaria, "enviou", "secretaria"), (central, "aprovou", "compras"), (central, "aprovou", "orcamento")):
        assert andar(usuario, compra, "requisicao", acao, por)["feito"] is True

    # no edital: a correção leva a minuta junto, não toca no Anexo I, e o edital só segue depois de o termo voltar
    anexo = [{"ordem": n, "chave": chave, "titulo": titulo, "texto": texto, "quadros": quadros} for n, (chave, titulo, texto, quadros) in enumerate(anexo_do_termo.partes(ler("termo_de_referencia")["partes"]), 3)]
    escreve(central, compra, "edital", [parte(1, "Entrega", entrega.replace("15", "20")), parte(2, "Pagamento", paga), *anexo])
    escreve(central, compra, "minuta_do_contrato", [parte(1, "Pagamento", paga)])
    envia = lambda: chamar("compra.andar", usuario_id=central, processo_id=compra, etapa="edital", acao="enviou", por="compras")          # noqa: E731
    assert corrige(central, "edital", 2, "30 dias corridos", "20 dias úteis")["mudou_na_ficha"][0]["chave"] == "pagamento"
    assert textos("minuta_do_contrato") == ["O pagamento sai em até 20 dias úteis, contados da nota fiscal."] and textos("edital")[3:] == textos("termo_de_referencia")[1:]
    assert "nao pode ser corrigido" in str(chamar("documento.corrigir_parte", usuario_id=central, processo_id=compra, tipo="edital", ordem=4, texto="outro", sobre=0))
    assert [(d["chave"], d["partes"]) for d in ler("edital")["documento"]["o_termo_diz"]] == [("pagamento", [2, 3])] and ler("edital")["documento"]["diferente"] == []
    assert "o termo aprovado ainda diz de outro jeito: prazo do pagamento" in str(envia())
    assert certo("documento.devolver_o_termo", usuario_id=secretaria, processo_id=compra) == {"feito": False}, "a vez é do setor de compras"
    assert certo("documento.devolver_o_termo", usuario_id=central, processo_id=compra) == {"feito": True} == {**certo("documento.devolver_o_termo", usuario_id=central, processo_id=compra), "feito": True}
    lida = certo("compra.ler", usuario_id=secretaria, processo_id=compra)
    assert lida["processo"]["etapa"] == "termo-de-referencia" and "“30 dias corridos”, e agora vale “20 dias úteis”" in lida["andamentos"][-1]["motivo"]
    # a parte 2 é do sistema e muda sozinha. A 3 a secretaria corrigiu à mão: o sistema mostra a frase, e ela troca com um clique, que também se desfaz
    lido = ler("termo_de_referencia")
    assert [d["partes"] for t in lido["documento"]["trocou"] for d in t["dados"]] == [[2]] and "30 dias corridos" in textos("termo_de_referencia")[2]
    assert [(d["chave"], d["trechos"]) for d in lido["documento"]["diferente"]] == [("pagamento", [{"parte": 3, "frase": paga}])] and lido["documento"]["duvida"] == []
    clique = {"usuario_id": secretaria, "processo_id": compra, "tipo": "termo_de_referencia", "ordem": 3, "chave": "pagamento", "sobre": lido["partes"][2]["id"]}
    assert certo("documento.trocar_dado", **{**clique, "sobre": lido["partes"][0]["id"]}) == {"trocada": False} == certo("documento.trocar_dado", **{**clique, "chave": "vigencia"}), "outra linha, ou outro dado"
    assert "trocada" not in str(chamar("documento.trocar_dado", **{**clique, "usuario_id": central})), "a vez é da secretaria"
    assert certo("documento.trocar_dado", **clique) == {"trocada": True} and certo("documento.trocar_dado", **clique) == {"trocada": False}, "o segundo clique não faz nada"
    lido = ler("termo_de_referencia")
    assert all("30 dias corridos" not in t for t in textos("termo_de_referencia")) and lido["documento"]["diferente"] == [] and lido["partes"][2]["por"] == "pessoa"
    assert [d["partes"] for t in lido["documento"]["trocou"] for d in t["dados"]] == [[2], [3]]
    for usuario, acao, por in ((secretaria, "enviou", "secretaria"), (central, "aprovou", "compras")):
        assert andar(usuario, compra, "termo-de-referencia", acao, por)["feito"] is True
    assert certo("compra.ler", usuario_id=central, processo_id=compra)["processo"]["etapa"] == "edital" and textos("edital")[2:] == textos("termo_de_referencia")
    assert envia()["resultado"]["feito"] is True and ler("edital")["documento"]["o_termo_diz"] == []
