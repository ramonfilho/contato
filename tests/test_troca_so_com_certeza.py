"""O dado corrigido só muda sozinho onde a frase fala dele com certeza (contato/ficha_guardada.py, 27/12/2026).

As 30 frases de tests/fixtures/frases_dos_termos_de_contagem.json saíram de termos de referência publicados pela prefeitura de Contagem. Quem decidiu quais trocam foi a leitura de cada uma."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from contato import ficha_guardada as fg

REAIS = json.loads((Path(__file__).parent / "fixtures" / "frases_dos_termos_de_contagem.json").read_text(encoding="utf-8"))


def ficha(dado, valor):
    if dado == "garantia":
        return {"regras": {}, "decide": {"garantia": {"medida": valor}}}
    texto = {"prazo": f"Prazo da entrega: {valor}.", "definitivo": f"Recebimento definitivo em até {valor}, pelo gestor do contrato."}.get(dado, f"{fg.nome(dado)}: {valor}.")
    return {"regras": {dado: {"texto": texto, "valor": valor, "origem": "o que Contagem mais usa"}}, "decide": {}}


def parte(texto, titulo="Execução", linhas=(), por="sistema"):
    quadros = [{"titulo": "Quadro", "cabeca": ["O que é", "Medida"], "linhas": [list(l) for l in linhas]}] if linhas else []
    return {"ordem": 1, "titulo": titulo, "texto": texto, "quadros": quadros, "por": por}


def corrige(dado, de, para, p):
    """(a parte depois da troca, o que ficou dito do jeito antigo, o que ficou na dúvida)."""
    nova, mudou = ficha(dado, para), fg.comparar(ficha(dado, de), ficha(dado, para))
    assert mudou, "a ficha não mudou"
    novas, _ = fg.trocar([p], nova, mudou)
    return novas[0], fg.diferencas(novas, nova, mudou), fg.duvidas(novas, nova, mudou)


def test_sao_30_frases_reais_e_metade_troca():
    assert len(REAIS) == 30 and sum(r["vai_trocar"] for r in REAIS) == 15 and len({r["frase"] for r in REAIS}) == 30


@pytest.mark.parametrize("r", REAIS, ids=[f"{'troca' if r['vai_trocar'] else 'fica'}-{r['dado']}-{i}" for i, r in enumerate(REAIS)])
def test_cada_frase_real(r):
    p, diferente, duvida = corrige(r["dado"], r["de"], r["para"], parte(r["frase"], titulo=""))
    if r["vai_trocar"]:
        assert r["frase"].count(r["escrito"]) == 1 and p["texto"] == r["frase"].replace(r["escrito"], r["para"]) and not diferente and not duvida
    else:
        assert p["texto"] == r["frase"] and not diferente, "a frase é de outro assunto, e não muda nem segura a compra"


def test_o_que_esta_entre_aspas_e_apontado_e_nao_muda():
    for abre, fecha in ("“”", '""', "«»"):
        citada = f"O contrato segue o art. 92 da lei: {abre}o pagamento é feito em até 30 dias corridos{fecha}. O pagamento é feito em até 30 dias corridos."
        p, diferente, duvida = corrige("pagamento", "30 dias corridos", "20 dias corridos", parte(citada))
        assert p["texto"] == citada[:-len("30 dias corridos.")] + "20 dias corridos." and not diferente
        assert [(d["chave"], d["aqui"], d["agora"], d["partes"]) for d in duvida] == [("pagamento", "30 dias corridos", "20 dias corridos", [1])] and abre in duvida[0]["trechos"][0]["frase"]


def test_a_frase_do_pagamento_que_contagem_mais_usa_troca_inteira():
    frase = ("O pagamento será efetuado, em até 30 (trinta) dias corridos, após a apresentação dos documentos fiscais devidos, condicionado a conferência e atesto por servidores responsáveis, "
             "através de pagamento em carteira, ou seja, crédito em conta bancária, a ser indicada pela contratada no documento fiscal.")
    assert corrige("pagamento", "30 dias corridos", "20 dias corridos", parte(frase)) == (parte(frase.replace("30 (trinta) dias corridos", "20 dias corridos")), [], [])


def test_na_duvida_aponta_e_nao_troca():
    for dado, de, para, frase in (("prazo", "30 dias", "45 dias", "A entrega da amostra é feita em até 30 dias."), ("prazo", "10 dias", "20 dias", "A defesa da entrega recusada é feita em até 10 dias."),
                                  ("prazo", "30 dias", "45 dias", "A nota dos itens entregues tem até 30 dias para o pagamento.")):
        p, diferente, duvida = corrige(dado, de, para, parte(frase))
        assert p["texto"] == frase and not diferente and [d["trechos"] for d in duvida] == [[{"parte": 1, "frase": frase}]], frase
    for frase in ("O pagamento da multa é feito em até 30 dias corridos.", "O pagamento do relatório é feito em até 30 dias corridos."):
        assert corrige("pagamento", "30 dias corridos", "20 dias corridos", parte(frase)) == (parte(frase), [], []), "outro assunto, e a página nem pergunta"


def test_o_numero_do_artigo_nunca_e_prazo():
    for de, para in (("40 dias", "30 dias"), ("40 horas", "30 horas"), ("40 meses", "30 meses")):
        unidade = de.split()[1]
        for frase in ("Art. 40.", f"Art. 40. {unidade.capitalize()} de entrega.", f"Art. 40 (quarenta) {unidade} de entrega", f"A entrega segue o art. 40. {unidade.capitalize()} contados da ordem.",
                      "A entrega segue os arts. 40 e 137, § 2º, da Lei 14.133.", "Art. 40. O prazo da entrega é o do quadro."):
            assert corrige("prazo", de, para, parte(frase, titulo="Prazo de entrega"))[0]["texto"] == frase, frase
    p, _, _ = corrige("prazo", "40 dias", "30 dias", parte("Art. 40. O prazo de entrega é de 40 dias."))
    assert p["texto"] == "Art. 40. O prazo de entrega é de 30 dias."
    assert fg.frases("Vale o art. 137 da lei. A entrega segue os arts. 40 e 41. Art. 92. O contrato diz.") == ["Vale o art. 137 da lei.", "A entrega segue os arts. 40 e 41.", "Art. 92.", "O contrato diz."]


def test_o_mesmo_numero_em_duas_frases_muda_so_na_frase_do_dado():
    texto = "O recurso é apresentado em até 15 dias.\n15 dias, contados da ordem, para a entrega."
    p, _, _ = corrige("prazo", "15 dias", "20 dias", parte(texto))
    assert p["texto"] == "O recurso é apresentado em até 15 dias.\n20 dias, contados da ordem, para a entrega."
    assert corrige("prazo", "15 dias", "20 dias", parte("A entrega é feita a cada 15 dias."))[0]["texto"] == "A entrega é feita a cada 15 dias.", "de quanto em quanto tempo não é prazo"


def test_a_medida_do_requisito_so_muda_quando_a_frase_diz_o_nome_dele():
    antes, depois = ({"regras": {}, "decide": {"requisitos": [{"exigencia": "Comprimento da mangueira", "medida": m, "origem": "o estudo"}]}} for m in ("40 metros", "50 metros"))
    mudou = fg.comparar(antes, depois)
    p = parte("O comprimento da mangueira é de 40 metros, com bico de 40 mm.", linhas=[["Comprimento da mangueira", "40 metros"], ["Mangueira de sucção", "40 metros"]])
    novas, _ = fg.trocar([p], depois, mudou)
    assert novas[0]["texto"] == "O comprimento da mangueira é de 50 metros, com bico de 40 mm." and novas[0]["quadros"][0]["linhas"] == [["Comprimento da mangueira", "50 metros"], ["Mangueira de sucção", "40 metros"]]
    assert fg.diferencas(novas, depois, mudou) == [] and fg.duvidas(novas, depois, mudou)[0]["trechos"] == [{"parte": 1, "frase": "40 metros"}]


def test_o_endereco_da_visita_e_quem_recebe_dos_dois_jeitos_ficam_na_duvida():
    antes, depois = ({"regras": {"local": {"texto": f"Local: {rua}.", "origem": "o pedido"}}, "decide": {}} for rua in ("Rua das Acácias, 100", "Avenida Brasil, 500"))
    p = parte("Os itens são entregues na Rua das Acácias, 100. A visita técnica é na Rua das Acácias, 100.")
    novas, _ = fg.trocar([p], depois, fg.comparar(antes, depois))
    assert novas[0]["texto"] == "Os itens são entregues na Avenida Brasil, 500. A visita técnica é na Rua das Acácias, 100."
    assert fg.duvidas(novas, depois, fg.comparar(antes, depois))[0]["trechos"] == [{"parte": 1, "frase": "A visita técnica é na Rua das Acácias, 100."}]
    antes, depois = ({"regras": {"provisorio": {"texto": f"Recebimento provisório pelo {q}.", "origem": "o que Contagem mais usa"}}, "decide": {}} for q in ("fiscal do contrato", "almoxarife"))
    p = parte("O recebimento provisório é feito pelo fiscal do contrato. O recebimento provisório e o definitivo são feitos pelo fiscal do contrato.")
    novas, _ = fg.trocar([p], depois, fg.comparar(antes, depois))
    assert novas[0]["texto"].startswith("O recebimento provisório é feito pelo almoxarife. ") and novas[0]["texto"].endswith("são feitos pelo fiscal do contrato.")
    assert len(fg.duvidas(novas, depois, fg.comparar(antes, depois))) == 1
