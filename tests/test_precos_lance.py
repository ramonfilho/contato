"""O preço mínimo de cada disputa: planilha, piso de R$ 2 mil de lucro por mês, marcas e o próximo lance, sem rede."""
import json
from decimal import Decimal

import pytest

from contato.precos import lance as mod
from contato.precos.planilha import CAMINHO_PADRAO, Planilha, carregar

PISO = Decimal("36471.80")


def marcas(resultado):
    return [m["marca"] for m in resultado["marcas"]]


def planilha_com(**entradas):
    dados = json.loads(CAMINHO_PADRAO.read_text(encoding="utf-8"))
    dados["entradas"].update({k: str(v) for k, v in entradas.items()})
    return Planilha.de_dict(dados)


def praticado(valores, sistema="whatsapp"):
    return [{"sistema": sistema, "entra": True, "valor_anual": str(v), "poder": "L", "fornecedor_ni": f"F{i}",
             "numero_controle_pncp": f"C{i}", "data_assinatura": "2026-01-01", "orgao_nome": "CAMARA", "uf": "MG",
             "modalidade": "Dispensa", "porte_fornecedor": None, "link": None} for i, v in enumerate(valores)]


@pytest.mark.parametrize(("sistema", "proposta", "minimo"), [
    ("whatsapp", "63424.02", "36471.80"),
    ("voz", "62718.75", "47670.45"),
    ("ata", "57200", "36471.80"),
    ("redacao", "58036.38", "39180"),
    ("assistente", "55499.97", "50499.99"),
])
def test_dispensa_com_a_planilha_de_13_11(sistema, proposta, minimo):
    r = mod.calcula(sistema, "dispensa")
    assert r["proposta_inicial"] == Decimal(proposta)
    assert r["valor_final_minimo"] == Decimal(minimo)
    assert r["valor_final_minimo"] >= PISO
    assert r["marcas"] == []


def test_ouvidoria_na_dispensa_nao_tem_espaco_para_lance():
    # o menor vendável (69 mil) passa do teto da dispensa (65.492,11), e o mínimo fica no teto
    r = mod.calcula("ouvidoria", "dispensa")
    assert r["valor_final_minimo"] == r["proposta_inicial"] == Decimal("65492.11")
    assert marcas(r) == ["sem_espaco_para_lance"]


def test_ouvidoria_fora_da_dispensa():
    r = mod.calcula("ouvidoria", "outros")
    assert r["proposta_inicial"] == Decimal("117888.96") and r["valor_final_minimo"] == Decimal("69000")


def test_voz_na_dispensa_vende_um_posto_so():
    assert mod.calcula("voz", "dispensa", postos=1)["postos"] == 1
    with pytest.raises(ValueError, match="um posto só"):
        mod.calcula("voz", "dispensa", postos=2)


def test_voz_fora_da_dispensa_multiplica_pelos_postos():
    r = mod.calcula("voz", "outros", postos=3)
    assert r["proposta_inicial"] == Decimal("188156.25")  # 3 x 62.718,75
    assert r["valor_final_minimo"] == Decimal("143011.35")  # 3 x 47.670,45
    assert r["marcas"] == []


def test_voz_sem_postos_usa_a_faixa_da_planilha():
    r = mod.calcula("voz", "outros")
    assert marcas(r) == ["postos_nao_informados"]
    assert r["valor_final_minimo"] == Decimal("47670.45") and r["proposta_inicial"] == Decimal("313593.75")


def test_minimo_nunca_fica_abaixo_do_piso():
    # o mínimo de mercado do WhatsApp (11.070,54) fica abaixo do piso, e o piso vence
    p = carregar()
    assert p.mercado_de("whatsapp")[0] < PISO
    assert mod.calcula("whatsapp", "outros")["valor_final_minimo"] == PISO


def test_piso_acima_do_teto():
    p = planilha_com(lucro_minimo_mes=5000)  # (60.000 + 983,178) / 0,685 = 89.026,54
    r = mod.calcula("whatsapp", "dispensa", planilha=p)
    assert r["piso"] == Decimal("89026.54")
    assert r["valor_final_minimo"] == r["proposta_inicial"] == Decimal("89026.54")
    assert marcas(r) == ["piso_acima_do_teto", "sem_espaco_para_lance"]


def test_minimo_acima_do_estimado_do_orgao():
    r = mod.calcula("assistente", "dispensa", valor_estimado=Decimal("45000"))
    assert marcas(r) == ["minimo_acima_do_estimado"]
    assert "art. 59, III" in r["marcas"][0]["texto"]
    assert marcas(mod.calcula("assistente", "dispensa", valor_estimado=Decimal("60000"))) == []


def test_minimo_abaixo_do_primeiro_quartil_do_praticado():
    # praticado de 40, 50, 60 e 70 mil: primeiro quartil de 47.500, e o mínimo de 36.471,80 fica 23,2% abaixo
    r = mod.calcula("whatsapp", "dispensa", praticados=praticado([40000, 50000, 60000, 70000]))
    assert marcas(r) == ["abaixo_do_praticado"]
    assert "23.2%" in r["marcas"][0]["texto"] and r["praticado"]["p25"] == Decimal("47500.00")


def test_minimo_acima_do_primeiro_quartil_nao_marca():
    r = mod.calcula("whatsapp", "dispensa", praticados=praticado([10000, 20000, 30000]))
    assert r["marcas"] == [] and r["praticado"]["n"] == 3


def test_sem_praticado_e_praticado_por_contrato_na_voz():
    assert marcas(mod.calcula("ata", "dispensa", praticados=[])) == ["sem_praticado"]
    voz = mod.calcula("voz", "dispensa", praticados=praticado([90000, 120000], sistema="voz"))
    assert marcas(voz) == ["praticado_por_contrato"]


def test_entrada_invalida():
    with pytest.raises(ValueError):
        mod.calcula("pesquisa", "dispensa")
    with pytest.raises(ValueError):
        mod.calcula("ata", "leilao")
    with pytest.raises(ValueError):
        mod.calcula("voz", "outros", postos=0)


def test_proximo_lance():
    assert mod.proximo_lance(Decimal("50000"), Decimal("36471.80")) == Decimal("49999.99")
    assert mod.proximo_lance(Decimal("50000"), Decimal("36471.80"), Decimal("100")) == Decimal("49900.00")
    assert mod.proximo_lance(Decimal("36471.80"), Decimal("36471.80")) is None
    assert mod.proximo_lance(Decimal("36471.81"), Decimal("36471.80")) == Decimal("36471.80")


def test_reais():
    assert mod.reais(Decimal("143011.35")) == "R$ 143.011,35"
    assert mod.reais(None) == "sem valor"


def test_texto_diz_que_o_minimo_e_sigiloso():
    r = mod.calcula("whatsapp", "dispensa", praticados=praticado([40000, 50000, 60000, 70000]))
    bloco = mod.texto(r)
    assert "R$ 36.471,80" in bloco and "sigiloso" in bloco and "art. 9º" in bloco
    assert "Praticado pelas Câmaras (4 fornecedores)" in bloco and "Marca:" in bloco


def test_cli_todos_em_json(capsys):
    assert mod.main(["--todos", "--modalidade", "dispensa", "--json"]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert [r["sistema"] for r in saida] == ["whatsapp", "voz", "ouvidoria", "ata", "redacao", "assistente"]
    assert saida[0]["valor_final_minimo"] == "36471.80"


def test_cli_com_praticados_e_melhor_lance(tmp_path, capsys):
    arquivo = tmp_path / "praticados.json"
    arquivo.write_text(json.dumps({"linhas": praticado([40000, 50000, 60000, 70000])}), encoding="utf-8")
    assert mod.main(["--sistema", "whatsapp", "--modalidade", "dispensa", "--praticados", str(arquivo),
                     "--melhor", "40000", "--intervalo", "100"]) == 0
    saida = capsys.readouterr().out
    assert "Próximo lance: R$ 39.900,00." in saida and "Marca:" in saida
    assert mod.main(["--sistema", "whatsapp", "--modalidade", "dispensa", "--melhor", "36000"]) == 0
    assert "Próximo lance: nenhum" in capsys.readouterr().out


def test_cli_sem_sistema_e_erro():
    with pytest.raises(SystemExit):
        mod.main(["--modalidade", "dispensa"])
