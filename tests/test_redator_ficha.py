"""A ficha única da compra: o que o programa preenche, o número sem fonte que vira campo, e a frase que diz diferente dela."""
import json

from contato import redator
from contato import redator_ficha as f
from contato import redator_trechos as t

COMPRA = {"secretaria": "Defesa Social", "titulo": "Coletes", "itens": [{"texto": "colete", "quantidade": "60", "unidade": "unidade"}], "entrega": {"local": "Almoxarifado", "prazo": "60 dias corridos"}}
PRAXE = {a["chave"]: a["valor"] for a in redator.praxe_de_contagem("material")}
REGRAS = f.regras(COMPRA, "material", PRAXE, redator._praxe()["multas"])
RESPOSTA = json.dumps({"objeto": "Compra de coletes.", "solucao": "Compra com entrega única. Preço de 900 reais.", "garantia": {"medida": "6 anos", "origem": "compra anterior"},
                       "requisitos": [{"exigencia": "validade", "medida": "no mínimo 6 anos", "confere": "etiqueta", "origem": "compra anterior"},
                                      {"exigencia": "peso máximo", "medida": "até 3 kg", "confere": "pesagem", "origem": "usual"}]})
FICHA = {"regras": REGRAS, "decide": f.ler(RESPOSTA, "A validade é de 6 (seis) anos."), "em_aberto": ["a memória de cálculo da quantidade"]}


def test_o_numero_da_compra_parecida_passa_e_o_sem_fonte_vira_campo_com_sugestao():
    validade, peso = FICHA["decide"]["requisitos"]
    assert validade["medida"] == "no mínimo 6 anos" and peso["medida"] == "[FALTA: peso máximo. Sugestão: até 3 kg]"
    assert FICHA["decide"]["solucao"] == "Compra com entrega única."
    assert "[FALTA: o endereço da entrega" in REGRAS["local"]["texto"] and "60 dias corridos" in REGRAS["prazo"]["texto"]


def test_a_frase_que_diz_diferente_da_ficha_e_achada():
    for ruim in ("O recebimento definitivo será feito pelo fiscal do contrato.", "O pagamento sai em até 30 dias corridos, contados do atesto.", "O produto terá garantia de 12 meses.",
                 "A multa compensatória será fixada dentro dos limites previstos em lei.", "O item recusado será trocado no prazo de 10 dias úteis.", "O colete terá peso reduzido.",
                 "A memória de cálculo consta da parte 6 do estudo técnico."):
        assert f.contradiz(ruim, FICHA), ruim
    for boa in ("O recebimento definitivo será feito pelo gestor do contrato, em até 10 dias úteis.", "O pagamento sai em até 30 dias corridos, contados da apresentação da nota fiscal.",
                "O produto terá garantia de 6 anos.", "A contratada só apresenta a nota fiscal depois do recebimento definitivo.", "As sanções se aplicam quando houver descumprimento.",
                "O defeito constatado na memória do lote é registrado pela parte 6.", "A multa por atraso é de 0,33% por dia.", "O item recusado será trocado em até 5 dias úteis.", "A fiscalização acompanha a entrega."):
        assert not f.contradiz(boa, FICHA), boa


def test_a_frase_fixa_de_servico_nao_entra_em_compra_de_produto():
    assert f.fixa_cabe("O prazo de garantia dos serviços é aquele estabelecido na Lei nº 8.078.", "material") is None
    assert f.fixa_cabe("Informar ao gestor do contato a ordem de serviço.", "material") == "Informar ao gestor do contrato a ordem de fornecimento."
    assert f.arrumar("O estudo técnico preliminar aprovado traz a conta.") == "O estudo técnico preliminar traz a conta."


def test_o_trecho_traz_a_parte_que_fala_do_assunto():
    texto = "\n".join([*(f"O parágrafo {n} trata da entrega dos coletes no almoxarifado e da conferência do lote.{' ' * 400}." for n in range(20)), "A multa por atraso segue a sanção da lei." + " " * 480 + "."])
    achado = t.trecho(texto, [t.raizes("sanções, multa e advertência")], 1200)
    assert "multa por atraso" in achado and len(achado) < 2000
