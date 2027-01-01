"""A ficha única da compra: o que o programa preenche com a origem, o número sem fonte que não entra, o que se pergunta à pessoa, e a frase que diz diferente dela."""
import json
import re

import pytest

from contato import redator
from contato import redator_ficha as f
from contato import redator_trechos as t

COMPRA = {"secretaria": "Defesa Social", "titulo": "Coletes", "itens": [{"texto": "colete", "quantidade": "60", "unidade": "unidade"}], "entrega": {"local": "Almoxarifado", "prazo": "60 dias corridos"}}
PRAXE = {a["chave"]: a for a in redator.praxe_de_contagem("material")}
PARECIDA = "a compra parecida"
REGRAS = f.regras(COMPRA, "material", PRAXE, redator._praxe()["multas"])
RESPOSTA = json.dumps({"objeto": "Compra de coletes.", "solucao": "Compra com entrega única. Preço de 900 reais.", "garantia": {"medida": "6 anos", "origem": "compra anterior"},
                       "requisitos": [{"exigencia": "validade", "medida": "no mínimo 6 anos", "confere": "etiqueta", "origem": "compra anterior"},
                                      {"exigencia": "peso máximo", "medida": "até 3 kg", "confere": "pesagem", "origem": "usual"}]})
FONTES = {f.PEDIDO_DELA: "60 coletes", PARECIDA: "A validade é de 6 (seis) anos."}
FICHA = {"regras": REGRAS, "decide": f.ler(RESPOSTA, FONTES, ultima=True), "em_aberto": ["a memória de cálculo da quantidade"]}


def test_o_numero_da_compra_parecida_passa_com_a_origem_e_o_sem_fonte_vira_prova():
    with pytest.raises(f.SemFonte) as erro:
        f.ler(RESPOSTA, FONTES)
    assert erro.value.medidas == ["até 3 kg"]           # o modelo responde de novo, e só na última vez o programa troca
    validade, peso = FICHA["decide"]["requisitos"]
    assert validade["medida"] == "no mínimo 6 anos" and validade["origem"] == PARECIDA
    assert peso["medida"] == "comprovada por pesagem" and peso["origem"] == f.DO_ESTUDO
    assert FICHA["decide"]["solucao"] == "Compra com entrega única." and FICHA["decide"]["garantia"]["origem"] == PARECIDA
    assert "FALTA" not in " ".join(f.em_linhas(FICHA)[:-1]) and "60 dias corridos" in REGRAS["prazo"]["texto"]


def test_so_se_pergunta_o_que_a_prefeitura_sabe_e_uma_vez_em_cada_documento():
    estudo, termo = {"quantidades", "alinhamento_ao_plano_anual", "orcamento", "execucao"}, {"objeto", "execucao", "orcamento"}
    assert set(f.campos("estudo_tecnico", COMPRA, estudo, "material")) == {"quantidades", "alinhamento_ao_plano_anual"}
    assert f.campos("termo_de_referencia", COMPRA, termo, "material") == {"orcamento": "a dotação orçamentária", "execucao": "o endereço da entrega"}
    novo = {**COMPRA, "pedido": {"entrega": {"texto": "A entrega será neste endereço: Rua Um, 10.", "endereco": "Rua Um, 10", "partes": 4, "cada_dias": 30, "prazo_dias": 10, "prazo_uteis": True, "origem": "a última compra", "confirmado": True},
                                 "dotacao": {"texto": "A despesa corre pela dotação 1.2.3.", "origem": "a dotação da última compra", "confirmado": False}, "linha_do_plano": {"texto": "Linha 7 do plano de 2026.", "confirmado": True}, "variacoes": []}}
    assert f.campos("termo_de_referencia", novo, termo, "material") == {} and set(f.campos("estudo_tecnico", novo, estudo, "material")) == {"quantidades"}
    linhas = f.regras(novo, "material", PRAXE, {})
    assert linhas["local"]["texto"] == "Local: Almoxarifado, Rua Um, 10." and "4 partes, uma a cada 30 dias" in linhas["entregas"]["texto"] and "10 dias úteis" in linhas["prazo"]["texto"]
    por_confirmar = {**novo, "pedido": {**novo["pedido"], "entrega": {**novo["pedido"]["entrega"], "confirmado": False}}}         # o endereço da última compra pode ser de outro lugar
    assert f.campos("termo_de_referencia", por_confirmar, termo, "material") == {"execucao": "o endereço da entrega"}
    de = f.origens({"regras": linhas, "decide": {}}, novo)
    assert ("A despesa corre pela dotação 1.2.3.", "dotação orçamentária", "a dotação da última compra") in de and any(v == "5 dias úteis" and "termos de referência" in o for v, _, o in de)


def test_a_quantidade_que_o_motivo_ja_explica_nao_se_pergunta():
    explica = {**COMPRA, "entrega": {"local": "Almoxarifado", "motivo": "equipar as 60 guardas que tomam posse"}}
    assert "quantidades" not in f.campos("estudo_tecnico", explica, {"quantidades"}, "material")


def test_o_servico_sem_prazo_vale_o_contrato_e_o_lugar_no_plural_nao_pede_endereco():
    servico = {**COMPRA, "entrega": {"local": "unidades básicas de saúde"}}
    assert "durante a vigência do contrato, de 12 meses" in f.regras(servico, "servico", PRAXE, {})["prazo"]["texto"]
    assert f.campos("termo_de_referencia", servico, {"execucao"}, "servico") == {}


def test_a_frase_que_diz_diferente_da_ficha_e_achada():
    for ruim in ("O recebimento definitivo será feito pelo fiscal do contrato.", "O pagamento sai em até 30 dias corridos, contados do atesto.", "O produto terá garantia de 12 meses.",
                 "A multa compensatória será fixada dentro dos limites previstos em lei.", "O item recusado será trocado no prazo de 10 dias úteis.", "O colete terá peso reduzido.",
                 "A memória de cálculo consta da parte 6 do estudo técnico."):
        assert f.contradiz(ruim, FICHA), ruim
    for boa in ("O recebimento definitivo será feito pelo gestor do contrato, em até 10 dias úteis.", "O pagamento sai em até 30 dias corridos, contados da apresentação da nota fiscal.",
                "O produto terá garantia de 6 anos.", "A contratada só apresenta a nota fiscal depois do recebimento definitivo.", "As sanções se aplicam quando houver descumprimento.",
                "O defeito constatado na memória do lote é registrado pela parte 6.", "A multa por atraso é de 0,33% por dia.", "O item recusado será trocado em até 5 dias úteis.", "A fiscalização acompanha a entrega.",
                "Só depois do recebimento definitivo pelo gestor a contratada apresenta a nota fiscal, que será paga em até 30 dias corridos, contados da sua apresentação.",
                "O recebimento definitivo será feito pelo gestor do contrato, em até 10 dias úteis depois do recebimento provisório, por termo detalhado."):
        assert not f.contradiz(boa, FICHA), boa


def test_a_frase_fixa_de_servico_nao_entra_em_compra_de_produto():
    assert f.fixa_cabe("O prazo de garantia dos serviços é aquele estabelecido na Lei nº 8.078.", "material") is None
    assert f.fixa_cabe("Informar ao gestor do contato a ordem de serviço.", "material") == "Informar ao gestor do contrato a ordem de fornecimento."
    assert f.arrumar("O estudo técnico preliminar aprovado traz a conta.") == "O estudo técnico preliminar traz a conta."


EXTINTO = re.compile(r"(?i)\b(pis|co-? ?fins)\b|10\.833|10\.637")


def test_o_termo_de_obra_nao_pede_o_tributo_que_acabou_em_2027():
    obra = {**COMPRA, "secretaria": "Obras", "titulo": "Reforma da escola", "itens": [{"texto": "reforma do telhado da escola", "tipo": "servico", "quantidade": "1", "unidade": "serviço"}]}
    for compra in (COMPRA, obra):
        for tipo in ("estudo_tecnico", "termo_de_referencia"):
            frases = [x for p in redator.planejar(tipo, compra) for x in [*p.frases, *p.bases]]
            assert not [x for x in frases if EXTINTO.search(x)]
            assert frases.count(f.TRIBUTOS_NO_PRECO) == (compra is obra and tipo == "termo_de_referencia")
    antigas = [x["texto"] for m in redator._modelos().values() for s in m["secoes"] for x in s["frases"] if EXTINTO.search(x["texto"])]
    assert len(antigas) == 3 and {f.fixa_cabe(x, "obra") for x in antigas} == {f.TRIBUTOS_NO_PRECO}


def test_o_trecho_traz_a_parte_que_fala_do_assunto():
    texto = "\n".join([*(f"O parágrafo {n} trata da entrega dos coletes no almoxarifado e da conferência do lote.{' ' * 400}." for n in range(20)), "A multa por atraso segue a sanção da lei." + " " * 480 + "."])
    achado = t.trecho(texto, [t.raizes("sanções, multa e advertência")], 1200)
    assert "multa por atraso" in achado and len(achado) < 2000
