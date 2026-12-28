"""O dado corrigido numa parte só muda no resto do texto com o clique da pessoa, volta com outro clique, e o Anexo I do edital é o termo aprovado (contato/troca_do_dado.py e contato/ficha_guardada.py,
27/12/2026)."""
from __future__ import annotations

import re

import pytest

from contato import anexo_do_termo, edital, redator, regras_do_edital
from contato import ficha_guardada as fg
from tests.test_compra_em_andamento import abrir, andar, ate, banco, certo, chamar, escrever, papel, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401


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


def test_cada_frase_e_cada_celula_com_o_valor_de_antes_entra_na_caixa_e_so_muda_com_o_clique():
    partes = [parte(1, "Entrega", "A entrega será feita em até 15 dias, contados da ordem. A defesa prévia tem prazo de 15 dias."),
              parte(2, "Resumo", "", [["Prazo de entrega", "15 dias, contados da ordem"], ["Prazo do recurso", "15 dias"], ["Obrigações", "A entrega é feita em até 15 dias."]]),
              parte(3, "Sanções", "O recurso contra a multa é apresentado em 15 dias.")]
    ficha, mudou = corrigida(parte(9, "Prazo de entrega", "O prazo de entrega é de 15 dias."), "15 dias", "20 dias")
    lista = fg.a_trocar(partes, ficha, mudou)
    assert [(x["ordem"], x["tabela"]) for x in lista if x["certo"]] == [(1, ""), (2, "Prazo de entrega Medida"), (2, "Obrigações Medida")] and all((x["valor"], x["novo"]) == ("15 dias", "20 dias") for x in lista)
    assert [d["partes"] for d in fg.diferencas(partes, ficha, mudou)] == [[1, 2]]
    clicadas = [fg.nos_lugares(p, [x for x in lista if x["certo"] and x["ordem"] == p["ordem"]]) for p in partes]
    assert clicadas[0]["texto"] == "A entrega será feita em até 20 dias, contados da ordem. A defesa prévia tem prazo de 15 dias."
    assert [l[1] for l in clicadas[1]["quadros"][0]["linhas"]] == ["20 dias, contados da ordem", "15 dias", "A entrega é feita em até 20 dias."]
    assert partes[1]["quadros"][0]["linhas"][0][1] == "15 dias, contados da ordem", "o quadro de antes não muda"
    assert clicadas[2] == partes[2] and fg.diferencas(clicadas, ficha, mudou) == []


def test_o_clique_muda_a_medida_do_requisito_na_celula_dela_e_o_endereco_na_frase():
    ficha, mudou = corrigida(parte(1, "Requisitos", "O saco de ração tem peso de 15 kg."), "15 kg", "20 kg")
    p = parte(2, "Quadro dos requisitos", "", [["Peso do saco de ração", "15 kg"], ["Peso da caixa de areia", "15 kg"]])
    assert fg.nos_lugares(p, [x for x in fg.a_trocar([p], ficha, mudou) if x["certo"]])["quadros"][0]["linhas"] == [["Peso do saco de ração", "20 kg"], ["Peso da caixa de areia", "15 kg"]]
    nova = {**FICHA, "regras": {**FICHA["regras"], "local": {"texto": "Local: Avenida Brasil, 500, Centro.", "origem": "corrigido por uma pessoa no termo de referência"}}}
    p, mudou = parte(3, "Entrega", "Os sacos vão para a RUA DAS ACÁCIAS, 100, Bairro Eldorado, em dia útil."), fg.comparar(FICHA, nova)
    lista = fg.a_trocar([p], nova, mudou)
    assert [(x["chave"], x["certo"]) for x in lista] == [("local", True)] and fg.nos_lugares(p, lista)["texto"] == "Os sacos vão para a Avenida Brasil, 500, Centro, em dia útil."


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


def test_o_texto_so_muda_com_o_clique_e_o_termo_aprovado_volta_ou_fica_como_esta(quem):  # noqa: F811
    secretaria, central, termo_de = quem["saude"], quem["central"], "termo_de_referencia"
    compra = abrir(secretaria)
    ate(secretaria, central, compra, "termo-de-referencia")
    paga, entrega = "O pagamento sai em até 30 dias corridos, contados da nota fiscal.", "A entrega será feita em até 15 dias."
    escreve(secretaria, compra, termo_de, [parte(1, "Entrega", entrega, [["Prazo de entrega", "15 dias"]]), parte(2, "Pagamento", paga), parte(3, "Obrigações", f"São da contratada: a entrega em até 15 dias. {paga}")], FICHA)

    def ler(tipo, usuario=central):
        return certo("documento.ler", usuario_id=usuario, processo_id=compra, tipo=tipo)

    def do(tipo, campo, usuario=central):
        return ler(tipo, usuario)["documento"][campo]

    def textos(tipo):
        return [p["texto"] for p in ler(tipo)["partes"]]

    def corrige(usuario, tipo, ordem, de, para):
        p = next(p for p in ler(tipo)["partes"] if p["ordem"] == ordem)
        return certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=ordem, texto=p["texto"].replace(de, para), sobre=p["id"])

    def frases(tipo, usuario):
        return [(x["tipo"], x["ordem"], x["nome"], x["valor"], x["certo"]) for x in (do(tipo, "a_trocar", usuario) or {"frases": []})["frases"]]

    def clica(usuario, tipo, escolhidas, visto):
        return chamar("documento.trocar_dado", usuario_id=usuario, processo_id=compra, tipo=tipo, visto=visto, escolhidas=escolhidas).get("resultado", {}).get("feito", "recusado")

    def desfaz(usuario, tipo, troca):
        return certo("documento.desfazer_troca", usuario_id=usuario, processo_id=compra, tipo=tipo, troca=troca)

    def passos(etapa, *quem_faz):
        for usuario, acao, por in quem_faz:
            assert andar(usuario, compra, etapa, acao, por)["feito"] is True

    # no termo: nada muda sozinho. A célula da parte 1 e a frase da parte 3 esperam, já escolhidas, e só quem está com a vez as vê
    def celula():
        return ler(termo_de)["partes"][0]["quadros"][0]["linhas"][0][1]
    r = corrige(secretaria, termo_de, 1, "15 dias", "20 dias")
    assert r["trocou"] is True and celula() == "15 dias" and do(termo_de, "trocou", secretaria) == [] and "em até 15 dias" in textos(termo_de)[2]
    assert frases(termo_de, secretaria) == [(termo_de, n, "Prazo da entrega", "15 dias", True) for n in (1, 3)] and frases(termo_de, central) == []
    visto = do(termo_de, "a_trocar", secretaria)["visto"]
    assert clica(central, termo_de, [0], visto) == "recusado" == clica(quem["obras"], termo_de, [0], visto), "a vez é da secretaria"
    assert clica(secretaria, termo_de, [0], "outra marca") is False and clica(secretaria, termo_de, ["0"], visto) == "recusado" and "em até 15 dias" in textos(termo_de)[2]

    # um clique troca, o segundo clique igual não faz nada, e desfazer devolve o texto e a pergunta
    antes = len(do(termo_de, "trocou", secretaria))
    assert clica(secretaria, termo_de, [0, 1], visto) is True is clica(secretaria, termo_de, [0, 1], visto) and textos(termo_de)[2] == f"São da contratada: a entrega em até 20 dias. {paga}" and celula() == "20 dias"
    trocou = do(termo_de, "trocou", secretaria)
    assert len(trocou) == antes + 1 and [(d["nome"], d["partes"], d["certas"]) for d in trocou[-1]["dados"]] == [("Prazo da entrega", [1, 3], [])] and frases(termo_de, secretaria) == []
    assert desfaz(secretaria, termo_de, trocou[-1]["troca"]) == {"desfez": True, "voltaram": [1, 3]} and "em até 15 dias" in textos(termo_de)[2] and celula() == "15 dias"
    assert desfaz(secretaria, termo_de, trocou[-1]["troca"]) == {"desfez": False, "voltaram": []} and len(frases(termo_de, secretaria)) == 2
    assert "voltaram" not in str(chamar("documento.desfazer_troca", usuario_id=quem["obras"], processo_id=compra, tipo=termo_de, troca=trocou[-1]["troca"])), "a outra secretaria nem vê a compra"

    # "Está certo assim": o texto fica, a pergunta some com o nome de quem clicou, e desfazer a traz de volta
    assert clica(secretaria, termo_de, [], visto) is True and "em até 15 dias" in textos(termo_de)[2] and frases(termo_de, secretaria) == []
    certas = do(termo_de, "trocou", secretaria)[-1]
    assert [(d["nome"], d["partes"], d["certas"]) for d in certas["dados"]] == [("Prazo da entrega", [], [1, 3])] and certas["quem"] and do(termo_de, "diferente", secretaria) == []
    assert desfaz(secretaria, termo_de, certas["troca"]) == {"desfez": True, "voltaram": []} and len(frases(termo_de, secretaria)) == 2
    assert clica(secretaria, termo_de, [0, 1], visto) is True
    passos("termo-de-referencia", (secretaria, "enviou", "secretaria"), (central, "aprovou", "compras"))
    escrever(secretaria, compra, "requisicao")
    passos("requisicao", (secretaria, "enviou", "secretaria"), (central, "aprovou", "compras"))
    assert andar(central, compra, "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))["feito"] is True

    # no edital: a mesma caixa traz a frase da minuta, que vai no mesmo envio. O Anexo I não entra nela, e o edital não segue enquanto o termo diz outra coisa
    anexo = [{"ordem": n, "chave": chave, "titulo": titulo, "texto": texto, "quadros": quadros} for n, (chave, titulo, texto, quadros) in enumerate(anexo_do_termo.partes(ler(termo_de)["partes"]), 3)]
    escreve(central, compra, "edital", [parte(1, "Entrega", entrega.replace("15", "20")), parte(2, "Pagamento", paga), *anexo])
    escreve(central, compra, "minuta_do_contrato", [parte(1, "Pagamento", paga)])
    assert corrige(central, "edital", 2, "30 dias corridos", "20 dias úteis")["mudou_na_ficha"][0]["chave"] == "pagamento"
    assert frases("edital", central) == [("minuta_do_contrato", 1, "Prazo do pagamento", "30 dias corridos", True)] == frases("minuta_do_contrato", central) and textos("minuta_do_contrato") == [paga]
    assert clica(central, "edital", [0], do("edital", "a_trocar")["visto"]) is True and textos("minuta_do_contrato") == ["O pagamento sai em até 20 dias úteis, contados da nota fiscal."]
    assert textos("edital")[3:] == textos(termo_de)[1:] and "nao pode ser corrigido" in str(chamar("documento.corrigir_parte", usuario_id=central, processo_id=compra, tipo="edital", ordem=4, texto="outro", sobre=0))

    def envia():
        return chamar("compra.andar", usuario_id=central, processo_id=compra, etapa="edital", acao="enviou", por="compras")
    diz = do("edital", "o_termo_diz")
    assert [(d["chave"], d["partes"], [x["ordem"] for x in d["frases"]]) for d in diz] == [("pagamento", [2, 3], [2, 3])] and do("edital", "diferente") == []
    assert "o termo aprovado ainda diz de outro jeito: prazo do pagamento" in str(envia())

    # quem está com a vez diz que o termo está certo assim: fica o nome, nada muda no termo, o edital deixa de esperar. E desfazer traz o aviso de volta
    do_termo = do("edital", "o_termo_visto")
    assert clica(secretaria, "edital", [], do_termo) == "recusado" and clica(central, "edital", [0], do_termo) is False, "o termo aprovado nunca muda por aqui"
    antes = textos(termo_de)
    assert clica(central, "edital", [], do_termo) is True and do("edital", "o_termo_diz") == [] == do(termo_de, "diferente") and textos(termo_de) == antes and do("edital", "o_termo_visto") == ""
    certas = do("edital", "trocou")[-1]
    assert certas["no_termo"] is True and [(d["certas"], d["partes"]) for d in certas["dados"]] == [([2, 3], [])] and certas["quem"]
    assert desfaz(central, "edital", certas["troca"])["desfez"] is True and [d["partes"] for d in do("edital", "o_termo_diz")] == [[2, 3]] and "ainda diz de outro jeito" in str(envia())

    # ou devolve o termo, e a secretaria escolhe as frases que mudam
    assert certo("documento.devolver_o_termo", usuario_id=secretaria, processo_id=compra) == {"feito": False}, "a vez é do setor de compras"
    assert certo("documento.devolver_o_termo", usuario_id=central, processo_id=compra) == {"feito": True} == {**certo("documento.devolver_o_termo", usuario_id=central, processo_id=compra), "feito": True}
    lida = certo("compra.ler", usuario_id=secretaria, processo_id=compra)
    assert lida["processo"]["etapa"] == "termo-de-referencia" and "“30 dias corridos”, e agora vale “20 dias úteis”" in lida["andamentos"][-1]["motivo"]
    assert textos(termo_de) == antes and frases(termo_de, secretaria) == [(termo_de, 2, "Prazo do pagamento", "30 dias corridos", True), (termo_de, 3, "Prazo do pagamento", "30 dias corridos", True)]
    assert clica(secretaria, termo_de, [0, 1], do(termo_de, "a_trocar", secretaria)["visto"]) is True and all("30 dias corridos" not in x for x in textos(termo_de)) and do(termo_de, "diferente") == []
    passos("termo-de-referencia", (secretaria, "enviou", "secretaria"), (central, "aprovou", "compras"))
    assert certo("compra.ler", usuario_id=central, processo_id=compra)["processo"]["etapa"] == "edital" and textos("edital")[2:] == textos(termo_de)
    assert envia()["resultado"]["feito"] is True and do("edital", "o_termo_diz") == []


def test_a_escolha_de_uma_frase_so_deixa_a_outra_gravada_como_certa(quem):  # noqa: F811
    """Quem escolhe uma e deixa a outra responde às duas com um clique só, e a página não pergunta de novo."""
    secretaria, compra = quem["saude"], abrir(quem["saude"])
    ate(secretaria, quem["central"], compra, "termo-de-referencia")
    escreve(secretaria, compra, "termo_de_referencia", [parte(1, "Entrega", "A entrega será feita em até 15 dias."), parte(2, "Obrigações", "A entrega sai em até 15 dias. A entrega da amostra é feita em até 15 dias.")], FICHA)
    p = certo("documento.ler", usuario_id=secretaria, processo_id=compra, tipo="termo_de_referencia")["partes"][0]
    certo("documento.corrigir_parte", usuario_id=secretaria, processo_id=compra, tipo="termo_de_referencia", ordem=1, texto=p["texto"].replace("15", "20"), sobre=p["id"])
    lista = certo("documento.ler", usuario_id=secretaria, processo_id=compra, tipo="termo_de_referencia")["documento"]["a_trocar"]
    assert [(x["n"], x["certo"]) for x in lista["frases"]] == [(0, True), (1, False)]
    assert certo("documento.trocar_dado", usuario_id=secretaria, processo_id=compra, tipo="termo_de_referencia", visto=lista["visto"], escolhidas=[0]) == {"feito": True}
    lido = certo("documento.ler", usuario_id=secretaria, processo_id=compra, tipo="termo_de_referencia")
    assert lido["partes"][1]["texto"] == "A entrega sai em até 20 dias. A entrega da amostra é feita em até 15 dias." and lido["documento"]["a_trocar"] is None
    assert [(d["partes"], d["certas"]) for t in lido["documento"]["trocou"] for d in t["dados"]] == [([2], [2])]


PAGA_EM, ENTREGA_EM = ("pagamento", "O pagamento sai em até 30 dias corridos.", "30 dias corridos", "20 dias corridos"), ("prazo", "A entrega será feita em até 15 dias.", "15 dias", "20 dias")


@pytest.mark.usefixtures("operacoes_com_o_usuario_do_ar")
@pytest.mark.parametrize(("dado", "nome"), [(("vigencia", "O contrato terá vigência de 12 meses.", "12 meses", "24 meses"), "Vigência do credenciamento"), (PAGA_EM, "Pagamento das diárias"),
                                            (PAGA_EM, "Pagamento da indenização"), (ENTREGA_EM, "Entrega dos manuais"), (ENTREGA_EM, "Entrega do plano de trabalho")])
def test_a_celula_de_outro_assunto_nao_muda_quando_a_pessoa_corrige_o_dado_noutra_parte(quem, dado, nome):  # noqa: F811
    """Os cinco casos da conferência de 27/12/2026: a linha do quadro começa com a mesma palavra do dado e fala de outra coisa. Sem clique, ela fica como a pessoa ou a IA escreveu."""
    (chave, frase, de, para), secretaria, compra = dado, quem["saude"], abrir(quem["saude"])
    ate(secretaria, quem["central"], compra, "termo-de-referencia")
    ficha = {**FICHA, "regras": {**FICHA["regras"], "vigencia": regra("Vigência do contrato: 12 meses.", "12 meses")}}
    escreve(secretaria, compra, "termo_de_referencia", [parte(1, "Do contrato", frase), parte(2, "Resumo", "", [[nome, de]])], ficha)
    do_termo = {"usuario_id": secretaria, "processo_id": compra, "tipo": "termo_de_referencia"}
    p = certo("documento.ler", **do_termo)["partes"][0]
    r = certo("documento.corrigir_parte", **do_termo, ordem=1, texto=frase.replace(de, para), sobre=p["id"])
    lido = certo("documento.ler", **do_termo)
    assert [m["chave"] for m in r["mudou_na_ficha"]] == [chave] and r["trocou"] is True, "a página pergunta"
    assert lido["partes"][1]["quadros"][0]["linhas"] == [[nome, de]] and lido["documento"]["trocou"] == [], "sem clique, a célula fica como está"
    lista = lido["documento"]["a_trocar"]
    assert [(x["ordem"], x["tabela"], x["valor"], x["novo"]) for x in lista["frases"]] == [(2, f"{nome} Medida", de, para)]
    assert certo("documento.trocar_dado", **do_termo, visto=lista["visto"], escolhidas=[0]) == {"feito": True} and certo("documento.ler", **do_termo)["partes"][1]["quadros"][0]["linhas"] == [[nome, para]]


FICHA_DA_VIGENCIA = {"regras": {"vigencia": regra("Vigência do contrato: 12 meses, contados da assinatura.", "12 meses")}, "decide": {}}
LICENCA = "O prazo de vigência das licenças será de 12 (doze) meses contados a partir da data de ativação."
CONTRATUAL = "O prazo de vigência contratual será de 12 (doze) meses a contar da assinatura."


def test_um_clique_na_caixa_das_frases_nao_troca_o_que_e_de_outro_assunto(site, quem):  # noqa: F811
    s, compra, tipo = quem["saude"], abrir(quem["saude"]), "termo_de_referencia"
    ate(s, quem["central"], compra, "termo-de-referencia")
    escreve(s, compra, tipo, [parte(1, "Vigência", "O contrato terá vigência de 12 meses, contados da assinatura."), parte(2, "Prazos", "", [["Vigência do contrato", "12 meses"], ["Vigência do registro de preços", "12 meses"]]),
                              parte(3, "Licenças", LICENCA), parte(4, "Condições gerais", CONTRATUAL)], FICHA_DA_VIGENCIA)
    ler = lambda: certo("documento.ler", usuario_id=s, processo_id=compra, tipo=tipo)["partes"]  # noqa: E731
    base = {"processo": str(compra), "tipo": tipo}
    r = site.abre("saude", "/documento", campos={**base, "acao": "corrigir", "ordem": "1", "sobre": str(ler()[0]["id"]), "texto_da_parte": "O contrato terá vigência de 24 meses, contados da assinatura."})
    assert r["statusCode"] == 303
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo={tipo}")
    caixas = [(n, " checked" in resto, re.sub(r"<[^>]+>", "", dito)) for n, resto, dito in re.findall(r'<input id="frase-(\d+)"([^>]*)>\s*<label[^>]*>(.*?)</label>', pagina, re.S)]
    visto = re.search(r'name="visto" value="([^"]+)"', pagina)[1]
    r = site.abre("saude", "/documento", campos={**base, "acao": "trocar_dado", "visto": visto, **{f"frase_{n}": "1" for n, marcada, _ in caixas if marcada}})
    partes = ler()
    assert r["statusCode"] == 303
    assert partes[1]["quadros"][0]["linhas"][1][1] == "12 meses" and partes[2]["texto"] == LICENCA and any(CONTRATUAL[:40] in d for *_, d in caixas)
