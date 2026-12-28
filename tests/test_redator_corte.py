"""Nenhuma frase certa some, e a que sai fica registrada inteira (contato/redator_corte.py e contato/redator_conferencia.py). As 13 frases são as que o filtro apagou em 27/12/2026."""
import pytest

from contato import redator_conferencia as conferencia
from contato import redator_corte as corte

DOTACAO = "10.302.0021.2120.3.3.90.34.00"
FATOS = conferencia.Fatos([f"A despesa sai da dotação {DOTACAO}, fonte 1600.", "Item 1: raticida, 300 quilogramas. Prazo: 15 dias."], 2026)
CERTAS = [
    "O material e as dimensões são conferidos pelo que o próprio fabricante declara na ficha técnica, com medição por trena no produto entregue.",
    "Para o item 2, informará a marca, o fabricante, o material e as dimensões do porta-isca declarados na ficha técnica do fabricante.",
    "Entregar o raticida em bloco parafinado, com registro em vigor na ANVISA, número impresso no rótulo e informado na proposta, princípio ativo igual ao da ficha técnica.",
    "O material e as dimensões deverão ser os declarados na ficha técnica do fabricante.",
    f"A despesa correrá pela dotação orçamentária {DOTACAO}, fonte 1600, da Secretaria Municipal de Saúde.",
    f"A despesa desta contratação correrá à conta da dotação orçamentária {DOTACAO}, fonte 1600, da Secretaria Municipal de Saúde.",
    "Para o algicida, a composição declarada no rótulo e na ficha técnica do fabricante.",
    "Nessa etapa, confrontará o teor de cloro ativo declarado no rótulo e na ficha técnica do fabricante com o informado na proposta e com o laudo.",
    "A dosagem seguirá a orientação impressa no rótulo e na ficha técnica do fabricante.",
    "O manuseio seguirá as medidas de proteção indicadas na ficha de informações de segurança do fabricante.",
    "Antes de lavrar esse termo, conferirá o teor de cloro ativo do cloro granulado no rótulo, na ficha técnica do fabricante e no laudo de análise.",
    "O peso e as faixas de ajuste se conferem pelos valores que o próprio fabricante declara na ficha técnica.",
    "A exigência é o valor que o próprio fabricante declara na ficha técnica, conferido no teste de recebimento, em vez de um número mínimo.",
]


@pytest.mark.parametrize("frase", CERTAS)
def test_as_13_frases_certas_ficam(frase):
    assert conferencia.problemas(frase, FATOS) == []


def test_dotacao_que_ninguem_informou_continua_barrada():
    achados = conferencia.problemas("A despesa sai da dotação 11.302.0021.2120.3.3.90.34.00.", FATOS)
    assert [p.trecho for p in achados] == ["11.302.0021.2120.3.3.90.34.00"]


def _corte(frase, seguinte="", responde=False):
    return corte.decidir("PARTE", frase, conferencia.problemas(frase, FATOS), seguinte, responde)


def test_so_o_pedaco_inventado_sai():
    c = _corte("A contratada entregará o raticida no almoxarifado da Saúde, em até 45 dias úteis, com a nota fiscal.")
    assert c.ficou == "A contratada entregará o raticida no almoxarifado da Saúde, com a nota fiscal."
    assert "45 dias" in c.frase and "45 dias" in c.porque


def test_a_fala_do_programa_troca_e_a_frase_fica():
    assert _corte("A ficha veda a subcontratação do serviço.").ficou == "Este documento veda a subcontratação do serviço."


def test_na_duvida_a_frase_fica_com_aviso():
    c = _corte("O pregoeiro convocará as 37 primeiras colocadas pela ordem.")          # número sem unidade: ninguém sabe se é invenção
    assert c.ficou == c.frase and not c.saiu
    assert "deixou esta frase" in corte.aviso(c)["porque"]


def test_a_que_responde_a_lei_nunca_sai_inteira():
    assert not _corte("Vigência de 45 meses.", responde=True).saiu


@pytest.mark.parametrize(("seguinte", "fica"), [("Por isso, a entrega é única.", "A entrega é única."), ("Fará o mesmo com o algicida.", ""), ("A entrega é única.", None)])
def test_a_frase_seguinte_nunca_fica_solta(seguinte, fica):
    c = _corte("São 45 visitas.", seguinte)
    assert c.saiu and c.seguinte == fica
    assert c.frase in corte.aviso(c)["trecho"]          # a que saiu fica registrada inteira
