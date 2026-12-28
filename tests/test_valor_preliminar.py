"""O valor preliminar e a conta das quantidades no estudo técnico: com preço, sem preço que baste e sem preço nenhum (contato/valor_preliminar.py)."""
import datetime as dt

import pytest

from contato import valor_preliminar as v

HOJE = dt.date(2026, 12, 27)


def _compra(*itens, motivo="", prazo="", **mais):
    return {"titulo": "", "itens": [{"texto": t, "quantidade": q, "unidade": u, "tipo": tipo} for t, q, u, tipo in itens], "entrega": {"motivo": motivo, "prazo": prazo}, **mais}


def _preco(preco, usa=True, motivo="", dia=dt.date(2026, 5, 10), compra="1/2026"):
    return {"usa": usa, "vale": preco if usa else None, "preco": preco, "motivo": motivo, "dia": dia, "compra": compra}


def _estima(monkeypatch, compra, precos):
    monkeypatch.setattr(v.busca, "achar", lambda *a, **k: precos)
    return {**compra, "preliminar": v.estimar(None, compra, HOJE)}


def test_com_tres_precos_o_estudo_traz_a_conta(monkeypatch):
    compra = _estima(monkeypatch, _compra(("ração para cães", "100", "quilograma", "material")), [_preco(5.0), _preco(6.0), _preco(9.0)])
    assert "R$ 600,00" in v.texto(compra) and v.quadro(compra)["linhas"] == [["1", "100", "R$ 6,00", "R$ 600,00", "3"]]
    assert v.mercado(compra) == "A consulta de 27/12/2026 ao portal nacional de contratações públicas achou 3 preços de compras públicas, em 10/05/2026, de R$ 5,00 a R$ 9,00."


def test_sem_preco_que_baste_o_estudo_diz_a_faixa_e_de_onde_o_valor_sai(monkeypatch):
    outra = "A unidade é outra: serviço, e o pedido é por evento."
    compra = _estima(monkeypatch, _compra(("organização de corrida de rua", "1", "evento", "servico")), [_preco(6360.0, False, outra, dt.date(2023, 12, 8), "a"), _preco(29800.0, False, outra, compra="b"),
                                                                                                         _preco(1.0, False, "É outro item.")])
    texto = v.texto(compra)
    assert "2 compras públicas de objeto parecido, entre 08/12/2023 e 10/05/2026, de R$ 6.360,00 a R$ 29.800,00" in texto and "ordem de grandeza" in texto
    assert v.TRES_EMPRESAS in texto and "FALTA" not in texto and v.quadro(compra) is None and "R$ 29.800,00" in v.mercado(compra)


def test_sem_preco_nenhum_o_estudo_diz_como_o_valor_sai(monkeypatch):
    compra = _estima(monkeypatch, _compra(("barco autônomo", "2", "unidade", "material")), [])
    assert "não achou compra pública concluída deste objeto" in v.texto(compra) and v.TRES_EMPRESAS in v.texto(compra) and v.mercado(compra).endswith("não achou compra pública concluída deste objeto.")
    assert v.TRES_EMPRESAS in v.texto(_compra(("barco", "2", "unidade", "material"))) and v.mercado(_compra(("barco", "2", "unidade", "material"))) == ""


def test_o_mes_de_95_cadeiras_nao_vale_o_mes_de_tres(monkeypatch):
    precos = [_preco(1000.0, compra="a"), _preco(1100.0, compra="b"), _preco(1200.0, compra="c")]
    cadeiras = _estima(monkeypatch, _compra(("manutenção de cadeira odontológica", "12", "mês", "servico"), motivo="manter as 95 cadeiras odontológicas funcionando"), precos)
    assert cadeiras["preliminar"]["total"] is None and "de R$ 1.000,00 a R$ 1.200,00" in v.texto(cadeiras)
    assert _estima(monkeypatch, _compra(("ensaio de proficiência", "12", "mês", "servico"), motivo="comprovar a qualidade"), precos)["preliminar"]["total"] == 13200.0


@pytest.mark.parametrize("item, prazo, conta", [
    (("fralda geriátrica", "60000", "unidade", "material"), "", "60.000 unidades para 12 meses são 5.000 por mês e 164 por dia"), (("sessão de realidade virtual", "1200", "sessão", "servico"), "", "1.200 sessões em 12 meses são 100 por mês"),
    (("medição de ruído", "30", "escola", "servico"), "10 meses", "30 escolas em 10 meses são 3 por mês"), (("posto de limpeza de 44 horas semanais", "85", "posto", "servico"), "", "3.740 horas de serviço por semana"),
    (("colete balístico", "60", "unidade", "material"), "", "60 unidades, a quantidade que a secretaria informou no pedido, para equipar as guardas"), (("corrida de rua", "1", "evento", "servico"), "", "1 evento, contratado de uma vez só"),
    (("plantão médico de 12 horas", "1460", "plantão", "servico"), "", "4 por dia"), (("manutenção", "12", "mês", "servico"), "", "12 meses de serviço")])
def test_todo_item_tem_a_conta(item, prazo, conta):
    [linha] = v.contas(_compra(item, motivo="equipar as guardas", prazo=prazo))
    assert linha.startswith("Conta do item 1: ") and conta in linha
