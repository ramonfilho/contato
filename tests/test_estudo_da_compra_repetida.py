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
from tests.test_requisicao_e_liberacoes import documento
from tests.test_tela_da_compra import site  # noqa: F401


@pytest.fixture
def antigas(banco):  # noqa: F811
    return {"com": _compra(banco, 1, "Aquisição de cadeira de rodas", tipos=(ETP, TR, EDITAL)), "sem": _compra(banco, 2, "Compra de cadeira de rodas", tipos=(TR, EDITAL))}


def fica_com(usuario, compra, chave, **mais):
    return certo("compras_para_escolher.escolher", **({"usuario_id": usuario, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "contagem", "chave_compra": chave, "mostradas": [chave],
                                                       "texto_buscado": "cadeira de rodas", "sozinho": True} | mais))


def ler(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)


def onde(usuario, compra):
    s = ponto(usuario, compra)
    return s["etapa"], s["momento"]


def test_a_repetida_vai_direto_para_os_precos_e_o_termo_leva_a_justificativa_ate_a_requisicao(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")
    lida = ler(quem["saude"], compra)
    texto = estudo_dispensado.justificativa(lida)
    assert antigas["com"] in texto and "artigo 4º, § 1º, III" in texto and "Aquisição de cadeira de rodas" in texto and etapas_da_compra.estado_do_documento(lida, "estudo_tecnico") == "de_antes"
    assert estudo_dispensado.no_portal(lida) == f'https://pncp.gov.br/app/editais/{antigas["com"][:14]}/2026/1'
    com_precos(quem["saude"], compra)
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    assert andar(quem["central"], compra, "termo-de-referencia", "aprovou", "compras")["feito"] is True
    motivo = documento(quem["saude"], compra)[1]["motivo"]["texto"]
    assert texto in motivo and "aprovada junto com o termo" in motivo and "motivo da compra" in motivo       # o pedido deste teste não foi completado, e o motivo sai como falta


def test_sem_o_estudo_na_base_ou_sem_o_sistema_dizer_que_e_a_mesma_coisa_o_estudo_novo_continua(quem, antigas):  # noqa: F811
    sem_estudo, preferida, sem_modelo = (abrir(quem["saude"]) for _ in range(3))
    fica_com(quem["saude"], sem_estudo, antigas["sem"])
    fica_com(quem["saude"], preferida, antigas["com"], sozinho=False)      # a pessoa preferiu esta, e ninguém disse que ela é a mesma coisa
    escolher(quem["saude"], sem_modelo)
    assert {onde(quem["saude"], c) for c in (sem_estudo, preferida, sem_modelo)} == {("estudo-tecnico", "escrever")}
    assert estudo_dispensado.justificativa(ler(quem["saude"], preferida)) == ""


def test_a_sugerida_que_a_pessoa_aceitou_vale_como_a_do_sistema(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"], sozinho=False, sugerida=antigas["com"])
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")


def test_trocar_o_modelo_antes_de_enviar_os_precos_traz_o_estudo_de_volta(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    fica_com(quem["saude"], compra, antigas["sem"], sozinho=False, tipo="termo_de_referencia")
    assert onde(quem["saude"], compra) == ("estudo-tecnico", "escrever") and estudo_dispensado.chave(ler(quem["saude"], compra)) == ""
    assert ler(quem["saude"], compra)["modelo"]["chave_compra"] == antigas["sem"]
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir")


def test_depois_de_enviar_os_precos_a_troca_do_modelo_vale_so_para_o_documento(quem, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    com_precos(quem["saude"], compra)
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    fica_com(quem["saude"], compra, antigas["sem"], sozinho=False, tipo="termo_de_referencia")
    assert onde(quem["central"], compra) == ("pesquisa-de-precos", "aprovar") and ler(quem["saude"], compra)["modelo"]["chave_compra"] == antigas["com"]


def test_o_pedido_da_repetida_ainda_muda_ate_o_valor_fechar():
    muda = etapas_da_compra.o_pedido_ainda_muda
    assert muda("pesquisa-de-precos", True) and not muda("pesquisa-de-precos", False) and not muda("termo-de-referencia", True) and muda("pedido", False)


def test_as_telas_dizem_de_onde_vem_o_estudo_e_o_termo_mostra_o_que_se_aprova_junto(quem, site, antigas):  # noqa: F811
    compra = abrir(quem["saude"])
    fica_com(quem["saude"], compra, antigas["com"])
    da_compra = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Vem de uma compra anterior" in da_compra and "De uma compra anterior" in da_compra and "Conferir os preços" in da_compra and "Escrever o estudo técnico" not in da_compra
    assert "Completar o pedido" in da_compra and "Estudo técnico: vem de uma compra anterior que pede a mesma coisa" in da_compra
    do_estudo = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert estudo_dispensado.TITULO in do_estudo and f'https://pncp.gov.br/app/editais/{antigas["com"][:14]}/2026/1' in do_estudo and "ainda não começou" not in do_estudo
    assert "Nada foi gravado" not in site.pagina("saude", "/completar", f"processo={compra}")
    com_precos(quem["saude"], compra)
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "aprovou", "compras")
    escrever(quem["saude"], compra, "termo_de_referencia")
    andar(quem["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    do_termo = site.pagina("central", "/documento", f"processo={compra}&tipo=termo_de_referencia")
    assert estudo_dispensado.APROVA_JUNTO in do_termo and antigas["com"] in do_termo and "Aprovar" in do_termo
