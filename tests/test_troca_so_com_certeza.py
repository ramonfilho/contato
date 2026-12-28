"""O dado corrigido nunca muda sozinho no que já está escrito. Só vem já escolhida a frase que fala dele com certeza, e a pessoa troca com um clique (contato/fg.py, 27/12/2026).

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
    """(a parte depois do clique, sem a pessoa mexer nas escolhas, a frase de cada lugar que veio sem escolha). Antes do clique, o texto é o mesmo."""
    nova, mudou = ficha(dado, para), fg.comparar(ficha(dado, de), ficha(dado, para))
    assert mudou, "a ficha não mudou"
    return clica(p, nova, mudou)


def clica(p, nova, mudou):
    lista = fg.a_trocar([p], nova, mudou)
    return fg.nos_lugares(p, [x for x in lista if x["certo"]]), [x["frase"] for x in lista if not x["certo"]]


def test_sao_30_frases_reais_e_metade_troca():
    assert len(REAIS) == 30 and sum(r["vai_trocar"] for r in REAIS) == 15 and len({r["frase"] for r in REAIS}) == 30


@pytest.mark.parametrize("r", REAIS, ids=[f"{'troca' if r['vai_trocar'] else 'fica'}-{r['dado']}-{i}" for i, r in enumerate(REAIS)])
def test_cada_frase_real(r):
    p, (nova, mudou) = parte(r["frase"], titulo=""), (ficha(r["dado"], r["para"]), fg.comparar(ficha(r["dado"], r["de"]), ficha(r["dado"], r["para"])))
    lista = fg.a_trocar([p], nova, mudou)
    if r["vai_trocar"]:
        assert [x["valor"] for x in lista] == [r["escrito"]] and r["frase"].count(r["escrito"]) == 1, "a frase que tem de mudar está na lista"
        assert fg.nos_lugares(p, lista)["texto"] == r["frase"].replace(r["escrito"], r["para"]), "e muda inteira com o clique"
    else:
        assert not any(x["certo"] for x in lista) and not fg.diferencas([p], nova, mudou), "a frase é de outro assunto: nunca vem escolhida nem segura a compra"


def test_das_15_que_mudam_14_ja_vem_escolhidas():
    """A que falta é a garantia das impressoras: a frase fala de quatro impressoras e da garantia delas, e a pessoa escolhe."""
    vem = [any(x["certo"] for x in fg.a_trocar([parte(r["frase"], titulo="")], ficha(r["dado"], r["para"]), fg.comparar(ficha(r["dado"], r["de"]), ficha(r["dado"], r["para"])))) for r in REAIS]
    assert sum(vem) == 14 and [r["frase"][:39] for r, v in zip(REAIS, vem, strict=True) if r["vai_trocar"] and not v] == ["Fornecimento de 04 (quatro) impressoras"]


def test_o_que_esta_entre_aspas_vem_sem_escolha():
    for abre, fecha in ("“”", '""', "«»"):
        citada = f"O contrato segue o art. 92 da lei: {abre}o pagamento é feito em até 30 dias corridos{fecha}. O pagamento é feito em até 30 dias corridos."
        p, sem_escolha = corrige("pagamento", "30 dias corridos", "20 dias corridos", parte(citada))
        assert p["texto"] == citada[:-len("30 dias corridos.")] + "20 dias corridos." and len(sem_escolha) == 1 and abre in sem_escolha[0]


def test_a_frase_do_pagamento_que_contagem_mais_usa_troca_inteira():
    frase = ("O pagamento será efetuado, em até 30 (trinta) dias corridos, após a apresentação dos documentos fiscais devidos, condicionado a conferência e atesto por servidores responsáveis, "
             "através de pagamento em carteira, ou seja, crédito em conta bancária, a ser indicada pela contratada no documento fiscal.")
    assert corrige("pagamento", "30 dias corridos", "20 dias corridos", parte(frase)) == (parte(frase.replace("30 (trinta) dias corridos", "20 dias corridos")), [])


def test_a_vigencia_da_minuta_padrao_vem_escolhida_e_a_da_ata_nao():
    frase = ("3.1. O contrato terá vigência de 12 meses, contada da data de sua assinatura ou da última assinatura digital, produzindo efeitos após a divulgação no Portal Nacional de Contratações "
             "Públicas (PNCP), nos termos da Lei nº 14.133/2021.")
    assert corrige("vigencia", "12 meses", "24 meses", parte(frase)) == (parte(frase.replace("12 meses", "24 meses")), [])
    da_ata = frase.replace("3.1. O contrato terá", "A Ata de Registro de Preços terá")
    assert corrige("vigencia", "12 meses", "24 meses", parte(da_ata)) == (parte(da_ata), [da_ata])


def test_na_duvida_a_frase_vem_sem_escolha():
    for dado, de, para, frase in (("prazo", "30 dias", "45 dias", "A entrega da amostra é feita em até 30 dias."), ("prazo", "10 dias", "20 dias", "A defesa da entrega recusada é feita em até 10 dias."),
                                  ("prazo", "30 dias", "45 dias", "A nota dos itens entregues tem até 30 dias para o pagamento.")):
        assert corrige(dado, de, para, parte(frase)) == (parte(frase), [frase]), frase
    for frase in ("O pagamento da multa é feito em até 30 dias corridos.", "O pagamento do relatório é feito em até 30 dias corridos."):
        assert corrige("pagamento", "30 dias corridos", "20 dias corridos", parte(frase)) == (parte(frase), []), "outro assunto, e a página nem pergunta"


def test_o_numero_do_artigo_nunca_e_prazo():
    for de, para in (("40 dias", "30 dias"), ("40 horas", "30 horas"), ("40 meses", "30 meses")):
        unidade = de.split()[1]
        for frase in ("Art. 40.", f"Art. 40. {unidade.capitalize()} de entrega.", f"Art. 40 (quarenta) {unidade} de entrega", f"A entrega segue o art. 40. {unidade.capitalize()} contados da ordem.",
                      "A entrega segue os arts. 40 e 137, § 2º, da Lei 14.133.", "Art. 40. O prazo da entrega é o do quadro."):
            assert corrige("prazo", de, para, parte(frase, titulo="Prazo de entrega"))[0]["texto"] == frase, frase
    p, _ = corrige("prazo", "40 dias", "30 dias", parte("Art. 40. O prazo de entrega é de 40 dias."))
    assert p["texto"] == "Art. 40. O prazo de entrega é de 30 dias."
    assert fg.frases("Vale o art. 137 da lei. A entrega segue os arts. 40 e 41. Art. 92. O contrato diz.") == ["Vale o art. 137 da lei.", "A entrega segue os arts. 40 e 41.", "Art. 92.", "O contrato diz."]


def test_o_mesmo_numero_em_duas_frases_muda_so_na_frase_do_dado():
    texto = "O recurso é apresentado em até 15 dias.\n15 dias, contados da ordem, para a entrega."
    p, _ = corrige("prazo", "15 dias", "20 dias", parte(texto))
    assert p["texto"] == "O recurso é apresentado em até 15 dias.\n20 dias, contados da ordem, para a entrega."
    assert corrige("prazo", "15 dias", "20 dias", parte("A entrega é feita a cada 15 dias."))[0]["texto"] == "A entrega é feita a cada 15 dias.", "de quanto em quanto tempo não é prazo"


def test_a_medida_do_requisito_so_muda_quando_a_frase_diz_o_nome_dele():
    antes, depois = ({"regras": {}, "decide": {"requisitos": [{"exigencia": "Comprimento da mangueira", "medida": m, "origem": "o estudo"}]}} for m in ("40 metros", "50 metros"))
    mudou = fg.comparar(antes, depois)
    p = parte("O comprimento da mangueira é de 40 metros, com bico de 40 mm.", linhas=[["Comprimento da mangueira", "40 metros"], ["Mangueira de sucção", "40 metros"]])
    nova, sem_escolha = clica(p, depois, mudou)
    assert nova["quadros"][0]["linhas"] == [["Comprimento da mangueira", "50 metros"], ["Mangueira de sucção", "40 metros"]], "a célula do dado já vem escolhida, e só muda com o clique"
    assert nova["texto"] == "O comprimento da mangueira é de 50 metros, com bico de 40 mm." and sem_escolha == ["Mangueira de sucção Medida: 40 metros"]
    assert fg.diferencas([nova], depois, mudou) == []


def test_o_endereco_da_visita_e_quem_recebe_dos_dois_jeitos_vem_sem_escolha():
    antes, depois = ({"regras": {"local": {"texto": f"Local: {rua}.", "origem": "o pedido"}}, "decide": {}} for rua in ("Rua das Acácias, 100", "Avenida Brasil, 500"))
    p = parte("Os itens são entregues na Rua das Acácias, 100. A visita técnica é na Rua das Acácias, 100.")
    nova, sem_escolha = clica(p, depois, fg.comparar(antes, depois))
    assert nova["texto"] == "Os itens são entregues na Avenida Brasil, 500. A visita técnica é na Rua das Acácias, 100." and sem_escolha == ["A visita técnica é na Rua das Acácias, 100."]
    antes, depois = ({"regras": {"provisorio": {"texto": f"Recebimento provisório pelo {q}.", "origem": "o que Contagem mais usa"}}, "decide": {}} for q in ("fiscal do contrato", "almoxarife"))
    p = parte("O recebimento provisório é feito pelo fiscal do contrato. O recebimento provisório e o definitivo são feitos pelo fiscal do contrato.")
    nova, sem_escolha = clica(p, depois, fg.comparar(antes, depois))
    assert nova["texto"].startswith("O recebimento provisório é feito pelo almoxarife. ") and nova["texto"].endswith("são feitos pelo fiscal do contrato.") and len(sem_escolha) == 1


# ---------- o que a caixa marca sozinha, e o que ela não pode deixar de mostrar ----------

DE_PARA = {"pagamento": ("30 dias corridos", "20 dias corridos"), "vigencia": ("12 meses", "24 meses"), "prazo": ("15 dias", "20 dias"), "garantia": ("12 meses", "24 meses"), "definitivo": ("10 dias", "5 dias"), "troca": ("10 dias", "5 dias")}
DE_OUTRO_ASSUNTO = {
 "pagamento": ["Pagamento das diárias", "Pagamento da indenização", "Pagamento do adicional", "Pagamento do reembolso", "Pagamento das multas", "Pagamento do seguro", "Pagamento dos salários", "Pagamento do aluguel do equipamento", "Pagamento das taxas", "Pagamento da caução", "Pagamento dos encargos trabalhistas", "Pagamento pela contratada aos empregados"],
 "vigencia": ["Vigência do credenciamento", "Vigência da ata", "Vigência do registro de preços", "Vigência da licença", "Vigência da apólice de seguro", "Vigência do seguro", "Vigência da garantia contratual", "Vigência do convênio", "Vigência do certificado", "Vigência da caução"],
 "prazo": ["Entrega dos manuais", "Entrega do plano de trabalho", "Entrega da nota fiscal", "Entrega das chaves", "Entrega do relatório", "Entrega da garantia", "Entrega dos uniformes", "Entrega da escala", "Prazo de entrega da apólice", "Entrega da relação de empregados"],
 "garantia": ["Garantia da bateria", "Garantia da instalação", "Garantia do serviço de instalação", "Garantia da proposta", "Garantia contratual", "Garantia da pintura", "Garantia de peças", "Garantia estendida"],
 "definitivo": ["Recebimento definitivo da obra", "Recebimento definitivo do relatório"],
 "troca": ["Troca do empregado", "Substituição do empregado", "Troca do uniforme", "Substituição do preposto", "Troca da peça", "Substituição do veículo"]}
# nestas três o nome da linha não diz de que coisa é, e elas continuam marcadas
SEM_COMO_SABER = {"Garantia estendida", "Garantia contratual", "Pagamento pela contratada aos empregados"}
DO_PROPRIO_DADO = [
    ("vigencia", "O prazo de vigência contratual será de 12 (doze) meses a contar da assinatura."), ("vigencia", "O contrato será celebrado pelo prazo de 12 meses."),
    ("vigencia", "O prazo do contrato é de 12 meses."), ("garantia", "A contratada oferece garantia contratual mínima de 12 meses."),
    ("definitivo", "Definitivamente, por servidor ou comissão designada pela autoridade competente, no prazo de até 10 dias."),
]


def _da_ficha(dado, valor):
    if dado == "garantia":
        return {"regras": {}, "decide": {"garantia": {"medida": valor}}}
    texto = {"prazo": f"Prazo da entrega: {valor}.", "definitivo": f"Recebimento definitivo em até {valor}, pelo gestor do contrato."}.get(dado, f"{fg.nome(dado)}: {valor}.")
    return {"regras": {dado: {"texto": texto, "valor": valor, "origem": "o que Contagem mais usa"}}, "decide": {}}


def _na_caixa(dado, texto="", linha=None):
    """O que a caixa das frases mostra quando o dado muda: a lista de (já marcada?) de cada frase."""
    de, para = DE_PARA[dado]
    parte = {"ordem": 1, "titulo": "", "texto": texto, "quadros": [{"titulo": "Quadro", "cabeca": ["O que é", "Medida"], "linhas": [[linha, de]]}] if linha else [], "por": "sistema"}
    nova = _da_ficha(dado, para)
    return [x["certo"] for x in fg.a_trocar([parte], nova, fg.comparar(_da_ficha(dado, de), nova))]


def test_a_caixa_nao_marca_a_linha_de_outro_assunto():
    """Um clique em "Trocar as escolhidas", sem mexer em nada, levava o prazo do contrato para o registro de preços e para as licenças."""
    marcadas = {nome for dado, nomes in DE_OUTRO_ASSUNTO.items() for nome in nomes if any(_na_caixa(dado, linha=nome))}
    assert marcadas == SEM_COMO_SABER
    for dado, nome in (("vigencia", "Vigência do contrato"), ("prazo", "Entrega dos produtos"), ("garantia", "Garantia dos bens"), ("pagamento", "Prazo de pagamento")):
        assert _na_caixa(dado, linha=nome) == [True], nome


@pytest.mark.parametrize("dado, frase", DO_PROPRIO_DADO)
def test_a_caixa_mostra_a_frase_que_e_do_proprio_dado(dado, frase):
    assert _na_caixa(dado, texto=frase), "a frase não aparecia, e o documento saía com dois prazos"
