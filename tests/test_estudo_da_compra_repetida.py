"""A compra que o sistema reconhece como repetida aproveita o estudo técnico da compra de antes (contato/estudo_dispensado.py, Decreto Municipal 832/2023, artigo 4º, § 1º, III)."""
import pytest

from contato import estudo_dispensado, etapas_da_compra
from tests.test_compra_em_andamento import (  # noqa: F401
    abrir,
    andar,
    banco,
    certo,
    com_precos,
    escolher,
    escrever,
    piloto,
    ponto,
    quem,
)
from tests.test_compras_para_escolher import EDITAL, ETP, TR, _compra
from tests.test_forma_da_compra import DO_PEDIDO, _banco_do_teste, confirma_o_motivo, responde  # noqa: F401
from tests.test_requisicao_e_liberacoes import documento
from tests.test_tela_da_compra import site  # noqa: F401


@pytest.fixture
def antigas(banco):  # noqa: F811
    return {"com": _compra(banco, 1, "Aquisição de cadeira de rodas", tipos=(ETP, TR, EDITAL)), "sem": _compra(banco, 2, "Compra de cadeira de rodas", tipos=(TR, EDITAL))}


def fica_com(usuario, compra, chave, **mais):
    return certo("compras_para_escolher.escolher", **({"usuario_id": usuario, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "contagem", "chave_compra": chave, "mostradas": [chave],
                                                       "texto_buscado": "cadeira de rodas"} | mais))


def ler(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)


def onde(usuario, compra):
    s = ponto(usuario, compra)
    return s["etapa"], s["momento"]


DO_ESTUDO = ("ESTUDO TÉCNICO PRELIMINAR\n\n5. DESCRIÇÃO DA SOLUÇÃO\nCadeiras de rodas dobráveis.\n\n6. ESTIMATIVA DAS QUANTIDADES\nForam estimadas 40 cadeiras para as\noito unidades, com base no consumo de 2024.\n\n"
             "7. ESTIMATIVA DO PREÇO DA CONTRATAÇÃO\nR$ 40.000,00")


@pytest.fixture
def com_quantidade(banco, antigas):  # noqa: F811
    banco.execute("UPDATE parte_do_documento_da_compra SET texto = %s WHERE chave_compra = %s AND tipo = 'estudo_tecnico'", (DO_ESTUDO, antigas["com"]))


def test_o_sistema_so_aponta_o_estudo_e_a_compra_espera_quem_aprova(quem, antigas, com_quantidade):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    s = ponto(quem["saude"], compra)
    assert (s["etapa"], s["momento"], s["vez"]) == ("estudo-tecnico", "justificativa", "compras") and ler(quem["saude"], compra)["movimentos"] == []
    lida = ler(quem["central"], compra)
    texto = estudo_dispensado.justificativa(lida)
    for dado in (antigas["com"], "artigo 4º, § 1º, III", "Aquisição de cadeira de rodas", "Este pedido é de 2 unidades de cadeira de rodas", "Foram estimadas 40 cadeiras para as oito unidades, com base no consumo de 2024."):
        assert dado in texto
    assert "40.000" not in texto and etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "enviado"
    assert estudo_dispensado.no_portal(lida) == f'https://pncp.gov.br/app/editais/{antigas["com"][:14]}/2026/1'
    # a secretaria que pede não confirma, e sem o texto na tela ninguém confirma
    assert "recusado" in responde(quem, compra, pessoa="saude")
    assert andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] is False
    assert "ainda não confirmou o motivo" in responde(quem, compra)["recusado"]
    confirma_o_motivo(quem["saude"], compra)
    assert responde(quem, compra)["feito"] is True and onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")
    lida = ler(quem["saude"], compra)
    assert etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "de_antes" and lida["andamentos"][-1]["usuario_id"] == quem["central"] and "Foram estimadas 40" in lida["andamentos"][-1]["justificativa"]


def test_quem_aprova_diz_que_o_estudo_nao_serve_e_a_secretaria_escreve_um(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    assert responde(quem, compra, "devolveu", motivo="A quantidade nova pede outra solução.")["feito"] is True
    s = ponto(quem["saude"], compra)
    assert (s["momento"], s["vez"], s["motivo"]) == ("justificar", "secretaria", "A quantidade nova pede outra solução.") and estudo_dispensado.chave(ler(quem["saude"], compra)) == ""
    assert "precisa de um estudo técnico" in certo("compra.justificar", usuario_id=quem["saude"], processo_id=compra, porque="Porque é a mesma cadeira de sempre.")["recusado"]          # é licitação
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    assert andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] is True
    assert etapas_da_compra.estado_do_documento(ler(quem["saude"], compra), "estudo_tecnico") == "aprovado"


def test_o_estudo_confirmado_vale_ate_a_requisicao_e_em_qualquer_forma(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    confirma_o_motivo(quem["saude"], compra)
    responde(quem, compra)
    for forma, motivo in (("compra_por_ata", "Ata 12/2026"), ("dispensa_por_valor", None), ("licitacao", None)):
        certo("compra.mudar_a_forma", usuario_id=quem["saude"], processo_id=compra, forma=forma, **({"motivo": motivo} if motivo else {}))
        assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")
    com_precos(quem["saude"], compra)
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")["feito"] is True
    motivo = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert antigas["com"] in motivo and "aprovada antes do termo" in motivo and DO_PEDIDO in motivo


@pytest.mark.parametrize(("objeto", "unidade"), [("Aquisição de cadeira de rodas", "Secretaria Municipal de Educação"), ("Aquisição de cadeira de rodas", "Unidade Única"),
                                                 ("Aquisição de cadeira de banho", "Secretaria Municipal de Saúde"), ("Manutenção de cadeira de rodas", "Secretaria Municipal de Saúde")])
def test_o_estudo_de_outra_secretaria_ou_de_outra_coisa_nunca_e_apontado_mesmo_que_a_ia_diga_que_e_igual(quem, banco, objeto, unidade):  # noqa: F811
    outra, compra = _compra(banco, 9, objeto, unidade=unidade, tipos=(ETP, TR, EDITAL)), abrir(quem["saude"])
    fica_com(quem["saude"], compra, outra, sugerida=outra)
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever") and estudo_dispensado.chave(ler(quem["saude"], compra)) == "" and estudo_dispensado.justificativa(ler(quem["saude"], compra)) == ""


def test_sem_o_estudo_na_base_ou_sem_modelo_o_estudo_novo_continua(quem, antigas):  # noqa: F811
    sem_estudo, sem_modelo = abrir(quem["saude"]), abrir(quem["saude"])
    fica_com(quem["saude"], sem_estudo, antigas["sem"])
    escolher(quem["saude"], sem_modelo)
    assert {onde(quem["saude"], c) for c in (sem_estudo, sem_modelo)} == {("estudo-tecnico", "escrever")}


def test_o_mesmo_item_e_conta_de_programa():
    igual = lambda nomes, objeto: estudo_dispensado.mesmo_item([{"texto": n} for n in nomes], objeto)  # noqa: E731
    assert igual(["cadeira de rodas"], "[Portal] - AQUISIÇÃO DE CADEIRAS DE RODAS para as unidades") and igual(["papel sulfite A4"], "Compra de papel A4 sulfite e canetas") and igual(["locação de tenda"], "Locação de tendas e palco")
    assert not igual(["cadeira de rodas"], "Locação de cadeira de rodas") and not igual(["cadeira de rodas", "cama hospitalar"], "Aquisição de cadeira de rodas") and not igual(["cadeira de rodas 120 kg"], "Cadeira de rodas 200 kg")
    assert not igual([], "Aquisição de cadeira") and not igual(["cadeira"], "") and not igual(["de"], "Aquisição de cadeira")


def test_trocar_o_modelo_antes_da_resposta_muda_o_que_se_espera(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])          # quem aponta é o programa, com ou sem a sugestão da IA
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "justificativa")
    velha = estudo_dispensado.vista(ler(quem["central"], compra))
    fica_com(quem["saude"], compra, antigas["sem"])
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever") and estudo_dispensado.chave(ler(quem["saude"], compra)) == ""
    assert ler(quem["saude"], compra)["modelo"]["chave_compra"] == antigas["sem"] and responde(quem, compra, visto=velha)["feito"] is False


def test_depois_da_resposta_a_troca_do_modelo_vale_so_para_o_documento(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    confirma_o_motivo(quem["saude"], compra)
    responde(quem, compra)
    fica_com(quem["saude"], compra, antigas["sem"], tipo="termo_de_referencia")
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir") and lida["modelo"]["chave_compra"] == estudo_dispensado.chave(lida) == antigas["com"]


def test_o_que_o_estudo_diz_da_quantidade():
    le = estudo_dispensado.quantidades_do_texto
    assert le(DO_ESTUDO) == "Foram estimadas 40 cadeiras para as oito unidades, com base no consumo de 2024."
    assert le("5. ESTIMATIVAS DAS QUANTIDADES PARA CONTRATAÇÃO\n" + "palavra " * 200).endswith("palavra…") and len(le("6 — ESTIMATIVA DAS QUANTIDADES\n" + "palavra " * 200)) <= 501
    assert le("O estudo não tem essa parte.") == le("") == ""


def test_a_tela_mostra_o_estudo_e_a_conta_a_quem_aprova(quem, site, antigas, com_quantidade):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    confirma_o_motivo(quem["saude"], compra)
    assert "A compra está com o setor de compras." in site.pagina("saude", "/compra", f"processo={compra}")
    da_compra = site.pagina("central", "/compra", f"processo={compra}")
    assert "O estudo de uma compra anterior serve para esta?" in da_compra and "Quem decide se ele atende por inteiro a este pedido é você" in da_compra
    # a resposta é um clique só, com o caminho do estudo e a quantidade antiga ao lado da nova à vista
    for dito in ("A conta da quantidade", "2 unidades de cadeira de rodas", "Foram estimadas 40 cadeiras", f'https://pncp.gov.br/app/editais/{antigas["com"][:14]}/2026/1', "Confirmar que serve e aprovar", 'value="aprovou"'):
        assert dito in da_compra, dito
    do_estudo = site.pagina("central", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    for dito in ("A conta da quantidade", "2 unidades de cadeira de rodas", "Foram estimadas 40 cadeiras", "O estudo começa na página 1 do arquivo", f'https://pncp.gov.br/app/editais/{antigas["com"][:14]}/2026/1', "Confirmar que serve e aprovar", "Quem decide se ele atende por inteiro a este pedido é você"):
        assert dito in do_estudo, dito
    assert "Confirmar que serve e aprovar" not in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    r = site.abre("central", "/documento", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "aprovou", "por": "compras", "etapa": "estudo-tecnico", "visto": estudo_dispensado.vista(ler(quem["central"], compra))})
    assert "feito=aprovou" in r["headers"]["location"]
    da_compra = site.pagina("saude", "/compra", f"processo={compra}")
    assert "De uma compra anterior" in site.pagina("saude", "/compras", f"processo={compra}&painel=documentos") and ">Continuar</a>" in da_compra and "O sistema achou um estudo técnico de uma compra anterior" in da_compra
    assert estudo_dispensado.TITULO in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
