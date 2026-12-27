"""A ficha única da compra: o que o programa preenche com a origem, o número sem fonte que não entra, o que se pergunta à pessoa, e a frase que diz diferente dela."""
import json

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


def test_o_numero_da_compra_parecida_passa_com_a_origem_e_o_sem_fonte_sai():
    with pytest.raises(f.SemFonte) as erro:
        f.ler(RESPOSTA, FONTES)
    assert erro.value.medidas == ["até 3 kg"]           # o modelo responde de novo, e na última vez a medida de memória sai: "comprovada por pesagem" não reprova ninguém
    [validade] = FICHA["decide"]["requisitos"]
    assert validade["medida"] == "no mínimo 6 anos" and validade["origem"] == PARECIDA
    assert FICHA["decide"]["solucao"] == "Compra com entrega única." and FICHA["decide"]["garantia"]["origem"] == PARECIDA
    assert "FALTA" not in " ".join(f.em_linhas(FICHA)[:-1]) and "60 dias corridos" in REGRAS["prazo"]["texto"]


def test_o_que_falta_para_cotar_a_ficha_decide_e_a_medida_do_produto_nao():
    def le(**r):
        return f.ler(json.dumps({"objeto": "Locação de banheiros.", "solucao": "Locação.", "requisitos": [{"exigencia": "limpeza", "confere": "vistoria", **r}]}), FONTES, ultima=True)["requisitos"]
    [limpeza] = le(medida="no mínimo 1 vez por diária", decidido=True)
    assert limpeza["origem"] == f.DECIDIDO
    assert le(medida="no mínimo 1 vez por diária") == [] and le(medida="tanque de 220 litros", decidido=True) == []          # sem a marca, e a medida do equipamento, o número precisa de fonte
    with pytest.raises(f.SemFonte):
        f.ler(json.dumps({"objeto": "x", "solucao": "y", "requisitos": [{"exigencia": "norma", "medida": "pela NBR 9999", "decidido": True}]}), FONTES)


def test_o_dado_recusado_vira_alerta_e_o_documento_da_secretaria_vira_um_so():
    lida = f.ler(json.dumps({"objeto": "x", "solucao": "y", "mercado": "há vários fornecedores", "requisitos": [], "junta": "a lista das 95 cadeiras, com marca e modelo.",
                             "recusados": [{"dado": "Linha 278 do plano", "porque": "é de outra secretaria"}, "solto"]}), FONTES)
    assert lida["alertas"] == ["Linha 278 do plano: é de outra secretaria"] and "mercado" not in lida and lida["junta"] == "a lista das 95 cadeiras, com marca e modelo"
    assert any("acompanha o edital como anexo: a lista das 95 cadeiras" in x for x in f.em_linhas({"regras": {}, "decide": lida}))
    assert f.ler(json.dumps({"objeto": "x", "solucao": "y", "requisitos": [], "junta": "nenhum documento"}), FONTES)["junta"] == ""


def test_o_que_o_pedido_nao_diz_sai_pronto_com_a_origem():
    novo = {**COMPRA, "pedido": {"entrega": {"texto": "A entrega será neste endereço: Rua Um, 10.", "endereco": "Rua Um, 10", "partes": 4, "cada_dias": 30, "prazo_dias": 10, "prazo_uteis": True, "origem": "a última compra", "confirmado": True},
                                 "dotacao": {"texto": "A despesa corre pela dotação 1.2.3.", "origem": "a dotação da última compra", "confirmado": False}, "linha_do_plano": {"texto": "Linha 7 do plano de 2026.", "confirmado": True}, "variacoes": []}}
    linhas = f.regras(novo, "material", PRAXE, {})
    assert linhas["local"]["texto"] == "Local: Almoxarifado, Rua Um, 10." and "4 partes, uma a cada 30 dias" in linhas["entregas"]["texto"] and "10 dias úteis" in linhas["prazo"]["texto"]
    de = f.origens({"regras": linhas, "decide": {}}, novo)
    assert ("A despesa corre pela dotação 1.2.3.", "dotação orçamentária", "a dotação da última compra") in de and any(v == "5 dias úteis" and "termos de referência" in o for v, _, o in de)
    sem_prazo = f.regras({**COMPRA, "entrega": {"local": "Almoxarifado"}}, "material", PRAXE, {})["prazo"]
    assert "30 dias corridos" in sem_prazo["texto"] and "art. 6º, inciso X" in sem_prazo["origem"]
    assert "durante a vigência do contrato, de 12 meses" in f.regras({**COMPRA, "entrega": {"local": "unidades básicas de saúde"}}, "servico", PRAXE, {})["prazo"]["texto"]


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


def test_o_trecho_traz_a_parte_que_fala_do_assunto():
    texto = "\n".join([*(f"O parágrafo {n} trata da entrega dos coletes no almoxarifado e da conferência do lote.{' ' * 400}." for n in range(20)), "A multa por atraso segue a sanção da lei." + " " * 480 + "."])
    achado = t.trecho(texto, [t.raizes("sanções, multa e advertência")], 1200)
    assert "multa por atraso" in achado and len(achado) < 2000


# o número técnico sem fonte: espessura, camadas, capacidade, autonomia (as três leituras de 27/12/2026)

def _com_requisito(exigencia, medida, fonte):
    pedido = {"objeto": "Compra.", "solucao": "Compra com entrega.", "divisao": "item único", "requisitos": [{"exigencia": exigencia, "medida": medida, "confere": "na entrega", "decidido": True}]}
    return f.ler(json.dumps(pedido), {"a compra parecida": fonte}, ultima=True)


@pytest.mark.parametrize("exigencia,medida", [("Autonomia do barco", "4 horas de uso contínuo"), ("Capacidade de lixo", "300 litros"), ("Camadas do painel", "10 camadas de aramida"), ("Espessura do painel", "5 mm")])
def test_o_numero_tecnico_sem_fonte_vira_pergunta_e_o_da_compra_parecida_fica_com_a_origem(exigencia, medida):
    lida = _com_requisito(exigencia, medida, "Compra de 10 barcos em 4 lotes, com 300 pessoas e 5 galpões.")
    assert lida["requisitos"] == [] and (lida["perguntar"][0]["exigencia"], lida["perguntar"][0]["sugestao"]) == (exigencia, medida)
    lida = _com_requisito(exigencia, medida, f"{exigencia}: no mínimo {medida}.")
    assert lida["requisitos"][0]["origem"] == "a compra parecida" and lida["perguntar"] == []


def test_a_medida_repetida_a_marca_e_a_que_nao_cabe_no_mundo_saem():
    linhas = [("Camadas de Kevlar", "10 camadas"), ("Gramatura do tecido", "201 g/m²"), ("Espessura do painel", "0,45 mm"), ("Teor mínimo de proteína bruta", "22 a 26%"), ("Composição", "proteína bruta no mínimo 26%"),
              ("Tamanho de cada bloco", "20 g por bloco"), ("Tamanho do bloco", "20 g por bloco")]
    ficam, perguntas = f.acertar_os_requisitos([{"exigencia": e, "medida": m, "confere": "na entrega", "origem": "pedido por dois ou mais órgãos" if e == "Composição" else "a compra parecida"} for e, m in linhas])
    textos = " ".join(x["exigencia"] + " " + x["medida"] for x in ficam)
    assert "Kevlar" not in textos and "aramida" in textos and "0,45" not in textos and perguntas[0]["exigencia"] == "Espessura do painel"
    assert textos.count("20 g") == 1 and "22 a 26%" not in textos and "no mínimo 26%" in textos


def test_o_item_que_nenhum_requisito_mede_vira_pergunta():
    compra = {"itens": [{"texto": "raticida em bloco parafinado", "tipo": "material"}, {"texto": "porta-isca com chave", "tipo": "material"}]}
    ditos = [{"exigencia": "Princípio ativo e teor do raticida em bloco parafinado", "medida": "Flocoumafen 0,005%"}, {"exigencia": "Fechamento do porta-isca", "medida": "trancado, abre com a chave"}]
    assert [x["exigencia"] for x in f.sem_medida(ditos, compra)] == ["tamanho e material de porta-isca com chave"]


FALTA_DO_VALOR = (       # como o modelo disse nas provas de 25 a 27/12/2026, em 7 dos 118 alertas
    "Os fatos não trazem o valor da pesquisa de preços, então ainda não se sabe se o item fica exclusivo para microempresa, empresa de pequeno porte e microempreendedor individual (limite de R$ 80.000,00).",
    "Os fatos não trazem o valor estimado de cada item, e sem ele não dá para definir se o item é exclusivo para microempresa.",
    "Falta a pesquisa de preços, que decide se o item é exclusivo de ME, EPP e MEI ou se tem participação ampla com cota de 25%.",
    "Não há valor estimado nos fatos. A pesquisa de preços decide se o item é exclusivo de ME, EPP e MEI ou se tem participação ampla com cota de 25%.",
    "A participação exclusiva ou ampla depende do valor do item na pesquisa de preços, que ainda não está nos fatos.")
DE_VERDADE = (
    "Os valores do seguro, da caução e da operação de trânsito dependem da autoridade de trânsito, e o termo deve dizer se a empresa os inclui no preço.",
    "Falta dizer se as peças estão dentro do preço mensal ou se são pagas à parte, por demanda e com orçamento prévio, como era na compra anterior. Isso muda a cotação.",
    "A dotação sugerida é de Acolhimento Institucional, mas este serviço é executado na residência do idoso.")


def test_a_falta_do_valor_nao_vira_aviso_porque_o_preco_chega_depois_da_ficha():
    """27/12/2026: a ficha do mapa de ruído dizia que não havia valor, o preço chegou depois do estudo, e o termo saiu com R$ 138.500,00 e o aviso de que faltava o valor."""
    todos = [*FALTA_DO_VALOR, *DE_VERDADE]
    assert f.alertas({"alertas": todos}) == list(DE_VERDADE) and f.alertas({}) == []
    recusados = [{"dado": a, "porque": "não está nos fatos"} for a in todos]                                                         # a ficha nova só leva o dado que ela recusou, e já nasce sem ele
    assert f.ler(json.dumps({**json.loads(RESPOSTA), "recusados": recusados}), FONTES, ultima=True)["alertas"] == [f"{a.rstrip('.')}: não está nos fatos" for a in DE_VERDADE]
    velha = {**FICHA, "decide": {**FICHA["decide"], "alertas": todos}}                                                              # e a que está guardada com ele não o leva ao termo
    termo = redator.Redacao("termo_de_referencia", COMPRA, None, lambda p, e: None, estudo="O objeto é a compra de coletes.", ficha=velha)
    assert termo.alertas == list(DE_VERDADE) and "pesquisa de preços, então" not in str(termo.sistema) and "autoridade de trânsito" in str(termo.sistema)
