"""A ficha da compra guardada: a correção da pessoa acha o dado certo, quem escreve depois recebe o valor novo, e o documento pronto diz o que ficou diferente."""
import copy

import pytest

from contato import ficha_guardada as fg
from tests.test_compra_em_andamento import abrir, ate, banco, certo, escolher, piloto, quem  # noqa: F401

PEDIDO, USUAL = "pedido da secretaria", "o que Contagem mais usa (155 de 230 termos de referência)"
FICHA = {"regras": {
    "prazo": {"texto": "Prazo da entrega: 30 dias corridos, contados da ordem de fornecimento.", "origem": PEDIDO},
    "provisorio": {"texto": "Recebimento provisório: pelo fiscal do contrato, no ato da entrega, com a conferência sumária.", "origem": "Lei 14.133/2021"},
    "definitivo": {"texto": "Recebimento definitivo: pelo gestor do contrato, em até 10 dias úteis depois do provisório, por termo detalhado.", "origem": USUAL, "valor": "10 dias úteis"},
    "troca": {"texto": "O item recusado ou com defeito é trocado pela contratada em até 5 dias úteis, contados da notificação.", "origem": USUAL, "valor": "5 dias úteis"},
    "pagamento": {"texto": "Pagamento: em até 30 dias corridos, contados da apresentação da nota fiscal, que a contratada só apresenta depois do recebimento definitivo.", "origem": USUAL, "valor": "30 dias corridos"},
    "vigencia": {"texto": "Vigência do contrato: 12 meses, contados da assinatura.", "origem": USUAL, "valor": "12 meses"},
    "multa_atraso": {"texto": "Multa por atraso: 0,33% por dia sobre o valor da parte em atraso, até 9,9%, que correspondem a 30 dias.", "origem": USUAL, "valor": "0,33%"},
    "multa_extincao": {"texto": "Multa quando a contratada dá causa à extinção do contrato: 10% sobre o valor total do contrato.", "origem": USUAL, "valor": "10%"}},
    "decide": {"garantia": {"medida": "12 meses", "origem": USUAL}, "amostra": {"exige": False, "motivo": "O laudo basta", "teste": "Não se aplica"},
               "requisitos": [{"exigencia": "Peso da embalagem", "medida": "saco de 15 kg", "confere": "pesagem", "origem": PEDIDO},
                              {"exigencia": "Tecido da capa", "medida": "algodão com 200 g/m²", "confere": "laudo", "origem": PEDIDO}]},
    "do_pedido": {"prazo": "Prazo da entrega: 30 dias corridos, contados da ordem de fornecimento."}}


def corrige(antes, depois, titulo="EXECUÇÃO DO OBJETO", ficha=FICHA, chave="execucao"):
    nova, mudou = fg.correcao(ficha, {"chave": chave, "titulo": titulo, "texto": antes}, depois, "termo de referência")
    return nova, {m["chave"]: (m["antes"], m["agora"]) for m in mudou}


@pytest.mark.parametrize("antes, depois, espera", [
    ("A contratada entrega tudo em até 30 dias corridos, contados da ordem de fornecimento.", "A contratada entrega tudo em até 45 dias corridos, contados da ordem de fornecimento.",
     {"prazo": "45 dias corridos, contados da ordem de fornecimento"}),
    ("O recebimento provisório é feito pelo fiscal do contrato, no ato da entrega.", "O recebimento provisório é feito pela comissão de recebimento, no ato da entrega.", {"provisorio": "comissão de recebimento"}),
    ("Depois do provisório, o recebimento definitivo sai em até 10 dias úteis.", "Depois do provisório, o recebimento definitivo sai em até 15 dias úteis.", {"definitivo": "15 dias úteis, gestor do contrato"}),
    ("O pagamento sai em até 30 (trinta) dias corridos, contados da nota fiscal.", "O pagamento sai em até 20 (vinte) dias úteis, contados da nota fiscal.", {"pagamento": "20 (vinte) dias úteis"}),
    ("A garantia será de 12 meses, contada do recebimento definitivo.", "A garantia será de 24 meses, contada do recebimento definitivo.", {"garantia": "24 meses"}),
    ("Não será exigida amostra, porque o laudo basta.", "Será exigida amostra da primeira colocada.", {"amostra": "exigida"}),
    ("A multa é de 0,33% por dia de atraso, até 9,9%.", "A multa é de 0,5% por dia de atraso, até 9,9%.", {"multa_atraso": "0,5%"}),
    ("A ração vem em embalagem fechada, em saco de 15 kg.", "A ração vem em embalagem fechada, em saco de 10 kg.", {"requisito:Peso da embalagem": "saco de 10 kg"}),
    ("A capa é de tecido de algodão com 200 g/m².", "A capa é de tecido de poliéster com 200 g/m².", {"requisito:Tecido da capa": "poliéster com 200 g/m²"}),
    ("O critério é o menor preço.", "O critério é o menor preço.\nA licitação será exclusiva para microempresas e empresas de pequeno porte.", {"participacao": "só microempresa e empresa de pequeno porte"}),
    ("O pagamento segue a nota.", "O pagamento será feito em até 15 dias úteis, contados da nota fiscal.", {"pagamento": "15 dias úteis"}),
    # o que não é da ficha não mexe nela
    ("A Ata de Registro de Preços terá vigência de 12 meses, contados da assinatura.", "A Ata de Registro de Preços terá vigência de 24 meses, contados da assinatura.", {}),
    ("O credenciamento terá vigência de 12 meses.", "O credenciamento terá vigência de 24 meses.", {}),
    ("O contrato que vier da ata terá vigência de 12 meses.", "O contrato que vier da ata terá vigência de 24 meses.", {"vigencia": "24 meses"}),
    ("A empresa tem 5 dias úteis para apresentar defesa.", "A empresa tem 15 dias úteis para apresentar defesa.", {}),
    ("A secretaria atende 30 pessoas por dia.", "A secretaria atende 40 pessoas por dia.", {}),
    ("A proposta vale por 30 dias corridos.", "A proposta vale por 60 dias corridos.", {})])
def test_a_correcao_acha_o_dado_certo_e_so_ele(antes, depois, espera):
    nova, mudou = corrige(antes, depois)
    assert {k: v[1] for k, v in mudou.items()} == espera
    guardou = copy.deepcopy(FICHA)
    assert (nova == guardou) is (not espera)
    for k in espera:
        origem = nova["decide"][k]["origem"] if k in ("garantia", "amostra") else nova["regras"][k]["origem"] if k in nova["regras"] else next(r["origem"] for r in nova["decide"]["requisitos"] if k.endswith(r["exigencia"]))
        assert origem == "corrigido por uma pessoa no termo de referência"


def test_a_hora_da_entrega_nao_e_prazo():
    assert [(d.chaves[0], d.bruto) for d in fg.ditos("A entrega ocorre das 8 às 16 horas, em até 30 dias corridos.")] == [("prazo", "30 dias corridos"), ("horario", "das 8 às 16 horas")]


def test_o_prazo_que_faltava_entra_na_ficha_e_no_pedido_de_quem_escreve_depois():
    sem = copy.deepcopy(FICHA)
    sem["regras"]["prazo"]["texto"] = "Prazo da entrega: a secretaria ainda não informou. Escreva sem número: no prazo que o termo de referência marca."
    nova, mudou = corrige("Falta informar: [FALTA: o endereço da entrega e o prazo da entrega].", "Falta informar: 60 dias corridos.", ficha=sem)
    assert mudou["prazo"][1] == "60 dias corridos"
    compra = fg.na_compra({"entrega": {"local": "Almoxarifado"}, "pedido": {"entrega": {"prazo_dias": 10}}}, nova)
    assert compra["entrega"]["prazo"] == "60 dias corridos" and "prazo_dias" not in compra["pedido"]["entrega"]


def test_quem_escreve_depois_recebe_o_valor_de_agora_e_o_documento_pronto_diz_o_que_ficou_diferente():
    nova, _ = corrige("O pagamento sai em até 30 dias corridos.", "O pagamento sai em até 20 dias corridos.")
    mudancas = fg.comparar(FICHA, nova)
    def quadro(valor):
        return [{"titulo": "Prazos", "cabeca": ["O que é", "Prazo"], "linhas": [["Pagamento", valor], ["Entrega", "30 dias corridos"]]}]
    texto = "A entrega ocorre em até 30 dias corridos. O pagamento sai em até 30 dias corridos, contados da nota."
    aprovado = [{"ordem": 4, "chave": "execucao", "titulo": "EXECUÇÃO", "texto": texto, "quadros": quadro("30 dias corridos")}]
    levado = fg.levar(aprovado, nova, mudancas)
    assert levado == [{**aprovado[0], "quadros": quadro("20 dias corridos")}] and aprovado[0]["quadros"] == quadro("30 dias corridos"), "só a célula que é o próprio dado, e o texto vai como está"
    assert fg.diferencas(aprovado, nova, mudancas) == [{"chave": "pagamento", "nome": "Prazo do pagamento", "aqui": "30 dias corridos", "agora": "20 dias corridos", "partes": [4]}] == fg.diferencas(levado, nova, mudancas)
    assert fg.diferencas(levado, nova, mudancas, {("pagamento", 4, "O pagamento sai em até 30 dias corridos, contados da nota.")}) == [], "alguém disse que está certo assim, e o aviso não volta"


def test_o_estudo_escrito_de_novo_guarda_a_correcao_e_o_pedido_que_mudou_depois_vale_mais():
    corrigida, _ = corrige("A entrega ocorre em até 30 dias corridos.", "A entrega ocorre em até 45 dias corridos.")
    assert fg.valores(fg.com_as_correcoes(FICHA, corrigida))["prazo"].startswith("45 dias corridos")
    assert fg.do_dia(corrigida, FICHA["regras"]) == corrigida
    de_hoje = {**FICHA["regras"], "prazo": {"texto": "Prazo da entrega: 10 dias corridos.", "origem": PEDIDO}}
    assert fg.valores(fg.do_dia(corrigida, de_hoje))["prazo"] == "10 dias corridos"


def test_a_ficha_so_se_le_por_quem_ve_a_compra_e_sai_com_o_dado_de_teste(banco, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    d = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    r = certo("documento.guardar_ficha", usuario_id=quem["saude"], documento_id=d["documento_id"], ficha=FICHA)
    assert r["ficha"] == FICHA and certo("documento.ler_ficha", usuario_id=quem["saude"], processo_id=compra) == {"ficha": FICHA, "mudancas": []}
    outra = next(v for k, v in quem.items() if k not in ("saude", "central") and isinstance(v, int))
    assert certo("documento.ler_ficha", usuario_id=outra, processo_id=compra) == {"ficha": {}, "mudancas": []}
    assert "recusado" in certo("documento.guardar_ficha", usuario_id=outra, documento_id=d["documento_id"], ficha=FICHA)
    assert "recusado" in certo("documento.guardar_ficha", usuario_id=quem["saude"], documento_id=d["documento_id"], ficha={"regras": 1})


def test_a_equipe_de_planejamento_se_escreve_uma_vez_por_secretaria(banco, quem):  # noqa: F811
    def estudo(usuario: int, integrantes: str, secretaria: str = "saude") -> int:
        compra = abrir(usuario, secretaria)
        escolher(usuario, compra)
        d = certo("documento.comecar", usuario_id=usuario, processo_id=compra, tipo="estudo_tecnico")
        banco.execute("INSERT INTO parte_do_documento (processo_id, documento_id, ordem, chave, titulo, texto, estado, por, usuario_id, gravada_em) VALUES (%s, %s, 90, 'responsavel_pela_elaboracao', 'Quem assina', %s, "
                      "'pronta', 'pessoa', %s, '2026-12-27T00:00:00Z')", (compra, d["documento_id"], f"Este estudo é da equipe.\n\nIntegrantes da área técnica e da área de contratação: {integrantes}\n\nAssinatura: ____", usuario))
        return compra
    primeira = estudo(quem["saude"], "\n- Área técnica: ____________________, cargo ____________________, matrícula __________")
    segunda = estudo(quem["saude"], "Servidora Teste Cinco, enfermeira, matrícula 1\nServidor Teste Seis, agente de contratação, matrícula 2")
    assert certo("documento.ler_ficha", usuario_id=quem["saude"], processo_id=primeira)["equipe"] == "Servidora Teste Cinco, enfermeira, matrícula 1\nServidor Teste Seis, agente de contratação, matrícula 2"
    assert "equipe" not in certo("documento.ler_ficha", usuario_id=quem["saude"], processo_id=segunda)          # a própria compra não se copia
    assert "equipe" not in certo("documento.ler_ficha", usuario_id=quem["obras"], processo_id=estudo(quem["obras"], "[FALTA: o nome]", "obras"))
