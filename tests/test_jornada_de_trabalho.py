"""Nenhum documento pede posto de 44 horas: a Emenda Constitucional 141/2026 limita a jornada a 42 horas por semana desde 16/12/2026 e a 40 a partir de 16/12/2027."""
from datetime import date

import pytest

from contato import db
from contato import jornada_de_trabalho as jornada
from contato import regras_por_tipo as rt
from tests.test_compra_em_andamento import abrir, banco, certo, escolher, escrever, piloto, quem  # noqa: F401
from tests.test_regras_por_tipo import compra as da_ficha
from tests.test_regras_por_tipo import ficha

HOJE, EM_2028, ANTES = date(2026, 12, 28), date(2028, 1, 10), date(2026, 12, 15)


@pytest.mark.parametrize("escrito, sai", [
    ("85 postos de 44 horas semanais", "85 postos de 42 horas semanais"),
    ("jornada de 44 (quarenta e quatro) horas por semana", "jornada de 42 (quarenta e duas) horas por semana"),
    ("Servente, 44h/semana, diurno", "Servente, 42h/semana, diurno"),
    ("posto de quarenta e quatro horas semanais", "posto de quarenta e duas horas semanais"),
    ("quarenta e quatro horas semanais",) * 2, ("O equipamento opera 44 horas por semana.",) * 2, ("Locação de retroescavadeira, 44 horas semanais.",) * 2, ("Curso de 44 horas semanais.",) * 2,
    ("Plantão de sobreaviso de 44 horas semanais.",) * 2, ("Banco de horas de 44 horas semanais.",) * 2, ("Aluguel de andaime, 44 horas semanais.",) * 2, ("Caminhão disponível 44 horas por semana.",) * 2,
    ("A empresa atende 44 horas por semana.",) * 2,
    ("carga horária semanal de 44 horas, de segunda a sexta", "carga horária semanal de 42 horas, de segunda a sexta"),
    ("jornada de trabalho de 43 horas", "jornada de trabalho de 42 horas"),
    ("jornada de 40 horas semanais", "jornada de 40 horas semanais"),
    ("curso com carga horária de 44 horas", "curso com carga horária de 44 horas"),
    ("entrega em até 44 horas depois da ordem", "entrega em até 44 horas depois da ordem"),
    ("escala de 12 por 36 horas", "escala de 12 por 36 horas"),
    ("salão aberto 60 horas semanais", "salão aberto 60 horas semanais")])
def test_a_jornada_que_passa_do_limite_vira_o_limite_e_o_resto_fica(escrito, sai):
    assert jornada.trocar(escrito, HOJE)[0] == sai and jornada.trocar(sai, HOJE) == (sai, 0)
    assert jornada.trocar(escrito, ANTES) == (escrito, 0)


@pytest.mark.parametrize("escrito, sai", [
    ("Posto de limpeza, 220 horas por mês.", "Posto de limpeza, 210 horas por mês."),
    ("Jornada de 44 horas semanais, ou 220 (duzentas e vinte) horas mensais.", "Jornada de 42 horas semanais, ou 210 (duzentas e dez) horas mensais."),
    ("A carga horária mensal de 220 horas vale para cada empregado.", "A carga horária mensal de 210 horas vale para cada empregado."),
    ("Escala de 12x36, com jornada de 220 horas mensais.",) * 2, ("Posto em jornada de 180 horas mensais.",) * 2, ("Posto de 200 horas mensais.",) * 2,
    ("Posto de operador de máquina, jornada de 44 horas semanais, 220 horas mensais.", "Posto de operador de máquina, jornada de 42 horas semanais, 210 horas mensais."),
    ("Posto de motorista de veículo, jornada de 44 horas semanais, 220 horas mensais.", "Posto de motorista de veículo, jornada de 42 horas semanais, 210 horas mensais."),
    ("Posto de vigilante de 44 horas semanais. Consultoria de 220 horas por mês.", "Posto de vigilante de 42 horas semanais. Consultoria de 220 horas por mês."),
    ("Consultoria de 220 horas por mês, com profissional sênior.",) * 2, ("Plantão médico: 220 horas por mês.",) * 2, ("Pacote de suporte de 220 horas por mês.",) * 2, ("Franquia de van, 220 horas por mês.",) * 2,
    ("Posto de servente, 220 horas por mês, a R$ 20,00 a hora, total de R$ 4.400,00.",) * 2, ("Posto de vigia, 44 horas semanais. São 220 horas por mês, a R$ 20,00 cada.",) * 2,
    ("Locação de trator, 220 horas por mês.",) * 2, ("O sistema fica no ar 220 horas por mês.",) * 2,
])
def test_o_posto_dito_pelo_mes_muda_junto_com_a_semana(escrito, sai):
    assert jornada.trocar(escrito, date(2026, 12, 28))[0] == sai


def test_o_mesmo_aviso_acompanha_as_horas_do_mes_ate_na_tabela():
    parte = jornada.na_parte({"texto": "Jornada de 44 horas semanais.", "quadros": [{"linhas": [["Servente", "220 horas mensais"]]}]}, date(2026, 12, 28))
    assert parte["quadros"][0]["linhas"][0][1] == "210 horas mensais" and len(parte["avisos"]) == 1
    so_o_mes = jornada.na_parte({"texto": "Cada posto tem 220 horas por mês.", "quadros": []}, date(2027, 12, 16))
    assert so_o_mes["texto"] == "Cada posto tem 200 horas por mês." and so_o_mes["avisos"][0]["trecho"] == "200 horas" and "44 horas por semana" in so_o_mes["avisos"][0]["porque"]


def test_em_dezembro_de_2027_o_limite_cai_para_40():
    assert jornada.trocar("Posto de 44 (quarenta e quatro) horas semanais e 42 horas por semana", EM_2028) == ("Posto de 40 (quarenta) horas semanais e 40 horas por semana", 44)
    assert "até 40 horas desde 16/12/2027 (Emenda" in jornada.aviso(44, EM_2028)["porque"] and "desde 16/12/2026, e a 40 a partir de 16/12/2027" in jornada.aviso(44, HOJE)["porque"]


def test_a_conta_das_horas_sai_do_numero_certo_e_a_pessoa_le_por_que():
    compra, dizia = jornada.na_compra({"titulo": "Limpeza", "itens": [{"id": 1, "texto": "posto de servente, 44 horas semanais", "descricao": None, "quantidade": 85}], "pedido": {"motivo": {"texto": "44 horas por semana"}},
                                       "campos": {"pedido": {"x": "44 horas semanais"}}}, HOJE)
    assert dizia == 44 and compra["itens"][0]["texto"] == "posto de servente, 44 horas semanais" and compra["pedido"]["motivo"]["texto"] == "44 horas por semana"          # o pedido é dela
    parte = jornada.na_parte({"texto": "São 85 postos de 42 horas semanais.", "quadros": [], "avisos": []}, HOJE, dizia)
    assert parte["avisos"] == [jornada.aviso(44, HOJE)] and jornada.na_parte(parte, HOJE, dizia)["avisos"] == parte["avisos"]          # o aviso não se repete
    assert jornada.na_parte({"texto": "O prazo é de 30 dias.", "quadros": [], "avisos": []}, HOJE, dizia)["avisos"] == []
    c = da_ficha(rt.MAO_DE_OBRA)
    assert ficha(c)["regras"]["jornada"]["origem"] == jornada.NORMA and "jornada" not in ficha(da_ficha(rt.MATERIAL))["regras"]


def test_a_parte_gravada_no_banco_nunca_pede_44_horas(quem, monkeypatch):  # noqa: F811
    """Pelo redator e pela mão da pessoa: a parte entra com 42, e o aviso dela cita a emenda."""
    monkeypatch.setattr(db, "agora_iso", lambda: "2026-12-28T09:00:00-03:00")
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico", texto="São 10 postos de 44 horas semanais.")
    lidas = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")["partes"]
    assert all(p["texto"] == "São 10 postos de 42 horas semanais." and "Emenda Constitucional 141/2026, art. 6º" in str(p["avisos"]) for p in lidas)
    pagina = lambda: certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    corrige = lambda texto: certo("documento.corrigir_parte", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", ordem=lidas[0]["ordem"], texto=texto, sobre=pagina()["partes"][0]["id"])
    corrige("Curso de 44 horas semanais.")
    lida = pagina()
    assert lida["partes"][0]["texto"] == "Curso de 44 horas semanais." and jornada.NORMA not in str(lida["partes"][0]["avisos"]) and not lida["documento"]["a_trocar"]
    corrige("Posto de quarenta e quatro horas semanais.")
    lida = pagina()
    [x] = lida["documento"]["a_trocar"]["frases"]
    assert lida["partes"][0]["texto"] == "Posto de quarenta e quatro horas semanais." and x["novo"] == "quarenta e duas horas semanais" and x["certo"] and jornada.NORMA in x["porque"]
    assert certo("documento.trocar_dado", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", visto=lida["documento"]["a_trocar"]["visto"], escolhidas=[x["n"]])["feito"]
    lida = pagina()
    assert lida["partes"][0]["texto"] == "Posto de quarenta e duas horas semanais." and not lida["documento"]["a_trocar"]
    certo("documento.desfazer_troca", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", troca=lida["documento"]["trocou"][0]["troca"])
    assert pagina()["partes"][0]["texto"] == "Posto de quarenta e quatro horas semanais."


def test_a_linha_com_valor_em_reais_fica_e_ganha_o_aviso_dela():
    linhas = [["Servente", "220 horas mensais", "R$ 20,00", "R$ 4.400,00"], ["Consultoria", "220 horas mensais", "R$ 100,00", "R$ 22.000,00"]]
    parte = jornada.na_parte({"texto": "Jornada de 44 horas semanais.", "quadros": [{"cabeca": [], "linhas": linhas}], "avisos": []}, HOJE)
    assert parte["quadros"][0]["linhas"] == linhas and parte["texto"] == "Jornada de 44 horas semanais."          # a semana e o mês mudam juntos, ou nenhum dos dois
    assert [a["trecho"] for a in parte["avisos"]] == [" | ".join(linhas[0])] and "refaça a conta" in parte["avisos"][0]["porque"]
    assert [x["valor"] for x in jornada.a_trocar([{**parte, "ordem": 1}], HOJE)] == ["44 horas"]
