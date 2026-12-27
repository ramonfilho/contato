"""A fala do programa sai do documento sem levar a frase junto, e a ficha técnica do fabricante nunca é confundida com ela (contato/redator_fala.py)."""
import pytest

from contato import redator_fala as fala

DE_VERDADE = [
    "O material e as dimensões deverão ser os declarados na ficha técnica do fabricante.",
    "O manuseio seguirá as medidas de proteção indicadas na ficha de informações de segurança do fabricante.",
    "A exigência é o valor que o próprio fabricante declara na ficha técnica, conferido no teste de recebimento, em vez de um número mínimo.",
    "O dado do paciente fica registrado na ficha clínica, e a ficha técnica exige leitura antes do uso.",
    "A compra anterior de ração foi a 118/2025.", "O sistema de gestão da secretaria registra a entrega.", "Os fatos que derem causa à sanção serão apurados.",
]
DO_PROGRAMA = {
    "A ficha veda a subcontratação.": "Este documento veda a subcontratação.",
    "O serviço recusado será refeito no prazo da ficha.": "O serviço recusado será refeito no prazo deste documento.",
    "Aplicam-se as sanções da ficha da contratação.": "Aplicam-se as sanções deste documento.",
    "Os fatos desta compra não trazem o número de salas.": "Os dados desta contratação não trazem o número de salas.",
    "A medida veio da compra parecida que serviu de modelo, feita para outro uso.": "A medida veio da contratação semelhante consultada.",
    "A dotação (SUGESTÃO DO SISTEMA) é de material de consumo.": "A dotação é de material de consumo.",
}


@pytest.mark.parametrize("frase", DE_VERDADE)
def test_ficha_de_verdade_nao_e_fala_do_programa(frase):
    assert fala.achar(frase) == []
    assert fala.em_portugues(frase) == frase


@pytest.mark.parametrize(("antes", "depois"), DO_PROGRAMA.items())
def test_a_fala_do_programa_e_trocada_e_a_frase_fica(antes, depois):
    assert fala.achar(antes)
    assert fala.em_portugues(antes) == depois
    assert fala.achar(depois) == []
