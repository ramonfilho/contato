"""O fabricante que o item do pedido indica: quem escolhe um precisa do motivo, e quem só cita não (01/01/2027)."""
from __future__ import annotations

import pytest

from contato.entrada_da_escrita import _fabricante
from contato.fabricante_no_pedido import achar


@pytest.mark.parametrize("texto,nome", [
    ("cartucho de toner HP CF258A original", "HP CF258A"), ("toner hp cf258a para impressora hp m404", "hp cf258a"), ("impressora térmica Zebra ZD220", "Zebra ZD220"), ("tira de glicemia Accu-Chek Active", "Accu-Chek Active"),
    ("notebook Dell Latitude 3440", "Dell Latitude"), ("pneu 175/70 R13 marca Pirelli", "Pirelli"), ("licença Autodesk AutoCAD", "Autodesk AutoCAD"), ("Licença sem prazo do Microsoft SQL Server Enterprise 2022", "Microsoft"),
    ("Conjunto de infusão Quick-set MMT-399A, cânula de 6 mm", "MMT-399A"), ("Pediasure (Abbott), pó, 850 g", "Pediasure"), ("toner TN-1060", "TN-1060"), ("cadeira giratória, marca: Foobar", "Foobar"),
    ("respirador 3M 8801", "3M"), ("tubo de PVC Tigre 100 mm", "Tigre"), ("ônibus Iveco 2027", "Iveco"), ("gerador Honda a gasolina", "Honda")])
def test_o_item_que_escolhe_o_fabricante(texto, nome):
    assert achar(texto) == (nome, True)


@pytest.mark.parametrize("texto", [
    "toner compatível com HP CF258A", "toner para impressora HP M404", "cartucho da impressora Epson L3250", "cartucho de toner impressora Samsung", "palha de aço tipo Bombril", "fita durex 12 mm", "tinta acrílica Suvinil ou similar",
    "cadeira giratória, marca Foobar ou equivalente", "filtro de óleo ônibus Iveco", "válvula de admissão Volare", "esguicho semelhante à marca Foobar"])
def test_o_nome_que_so_diz_com_o_que_funciona_ou_e_exemplo(texto):
    achado = achar(texto)
    assert achado is not None and not achado.escolhe


@pytest.mark.parametrize("texto", [
    "", "papel sulfite a4 branco", "motor elétrico de 5 HP", "bomba de 1,5 hp", "caneta marca texto amarela", "chave philips 1/4", "drone com câmera [modelo a definir]", "cadeira com a marca da prefeitura", "fita de 3M de largura",
    "diesel S500", "cimento CP II E 32", "lâmpada led e27 9w", "notebook i5 8gb ssd 256gb", "bateria CR2032", "parafuso A325", "aço SAE1020", "vitamina B12 5000mcg", "seguro do veículo placa QNP-7040", "camiseta azul bic",
    "embalagem com data, prazo de validade e marca do fabricante"])
def test_o_item_que_nao_fala_de_fabricante(texto):
    assert achar(texto) is None


def test_o_nome_que_aparece_num_servico_nao_e_escolha():
    assert _fabricante("manutenção de impressora HP", True) == {} and _fabricante("impressora HP", False) == {"fabricante_ou_modelo": "HP"} and _fabricante("toner para impressora HP", False) == {"cita_o_fabricante": "HP"}
