"""A planilha de preço como entrada do lance: o json do pacote, as fórmulas e a importação do xlsx, sem rede."""
import json
import zipfile
from decimal import Decimal

import pytest

from contato.precos import planilha as mod

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PNS = "http://schemas.openxmlformats.org/package/2006/relationships"


class Bruto(str):
    """Número gravado em <v> do jeito que vem, como o Excel grava 0.16500000000000001."""


def grava_xlsx(caminho, abas):
    """Um xlsx mínimo, com texto em sharedStrings e número em <v>, como o Excel grava."""
    compartilhados = []
    with zipfile.ZipFile(caminho, "w") as pacote:
        folhas = "".join(f'<sheet name="{nome}" sheetId="{i}" r:id="rId{i}"/>' for i, nome in enumerate(abas, 1))
        pacote.writestr("xl/workbook.xml",
                        f'<workbook xmlns="{NS}" xmlns:r="{RNS}"><sheets>{folhas}</sheets></workbook>')
        relacoes = "".join(f'<Relationship Id="rId{i}" Type="worksheet" Target="worksheets/sheet{i}.xml"/>'
                           for i, _ in enumerate(abas, 1))
        pacote.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PNS}">{relacoes}</Relationships>')
        for i, celulas in enumerate(abas.values(), 1):
            partes = []
            for ref, valor in celulas.items():
                if isinstance(valor, str) and not isinstance(valor, Bruto):
                    compartilhados.append(valor)
                    partes.append(f'<c r="{ref}" t="s"><v>{len(compartilhados) - 1}</v></c>')
                else:
                    partes.append(f'<c r="{ref}"><v>{valor}</v></c>')
            pacote.writestr(f"xl/worksheets/sheet{i}.xml",
                            f'<worksheet xmlns="{NS}"><sheetData><row>{"".join(partes)}</row></sheetData></worksheet>')
        pacote.writestr("xl/sharedStrings.xml",
                        f'<sst xmlns="{NS}">' + "".join(f"<si><t>{s}</t></si>" for s in compartilhados) + "</sst>")


def abas_reais():
    """As células de entrada da planilha de 13/11/2026, com o imposto gravado como o Excel às vezes grava."""
    por_camara = {
        "A13": "WhatsApp (chat)", "B13": 11070.54, "C13": 63424.02,
        "A14": "Voz (recepcionista por telefone)",
        "A15": "Ouvidoria e e-SIC", "B15": 69000, "C15": 117888.96,
        "A16": "Ata da sessão", "B16": 19130, "C16": 57200,
        "A17": "Redação legislativa", "B17": 39180, "C17": 58036.38,
        "A18": "Assistente do servidor", "B18": 50499.99, "C18": 55499.97,
        "A21": "Teto da dispensa em 2026, por ramo", "B21": 65492.11,
        "A22": "Lucro mínimo por sistema, por mês", "B22": 2000,
        "A23": "Comissão usada no piso", "B23": 0.15,
        "A27": "Preço mínimo de um posto, por ano", "B27": 47670.45,
        "A28": "Preço máximo de um posto, por ano", "B28": 62718.75,
        "A29": "Menor número de postos de uma Câmara", "B29": 1,
        "A30": "Maior número de postos de uma Câmara (o n)", "B30": 5,
        "A31": "Postos de voz numa dispensa", "B31": 1,
    }
    cenarios = {"A6": "Imposto", "B6": Bruto("0.16500000000000001"), "A8": "Hospedagem por sistema, por ano",
                "B8": 983.178}
    return {"Por Câmara": por_camara, "Cenários": cenarios}


def dados_do_pacote():
    return json.loads(mod.CAMINHO_PADRAO.read_text(encoding="utf-8"))


def test_o_json_do_pacote_e_a_planilha_de_5_postos():
    p = mod.carregar()
    assert p.origem == "modelo_camara_voz_2026-11-13.xlsx"
    assert p.voz_postos_max == 5 and p.voz_postos_dispensa == 1
    assert p.teto_dispensa == Decimal("65492.11")


def test_piso_e_o_da_planilha_com_o_centavo_para_cima():
    # (12 x 2.000 + 983,178) / (1 - 0,15 - 0,165) = 36.471,792..., e a planilha mostra 36.471,79
    assert mod.carregar().piso() == Decimal("36471.80")


def test_colunas_d_e_e_de_cada_sistema():
    linhas = {linha["sistema"]: linha for linha in mod.resumo(mod.carregar())}
    assert linhas["whatsapp"]["menor_vendavel"] == Decimal("36471.80")
    assert linhas["whatsapp"]["valor_dispensa"] == Decimal("63424.02")
    assert linhas["voz"]["menor_vendavel"] == Decimal("47670.45")
    assert linhas["voz"]["maximo_mercado"] == Decimal("313593.75")  # 5 postos de R$ 62.718,75
    assert linhas["voz"]["valor_dispensa"] == Decimal("62718.75")  # um posto só na dispensa
    assert linhas["ouvidoria"]["menor_vendavel"] == Decimal("69000")
    assert linhas["ouvidoria"]["valor_dispensa"] == Decimal("65492.11")  # o teto
    assert linhas["ata"]["menor_vendavel"] == Decimal("36471.80")
    assert linhas["redacao"]["menor_vendavel"] == Decimal("39180")
    assert linhas["assistente"]["valor_dispensa"] == Decimal("55499.97")


def test_piso_nunca_usa_lucro_abaixo_de_2_mil():
    dados = dados_do_pacote()
    dados["entradas"]["lucro_minimo_mes"] = "1000"
    assert mod.Planilha.de_dict(dados).piso() == mod.carregar().piso()
    dados["entradas"]["lucro_minimo_mes"] = "3000"
    assert mod.Planilha.de_dict(dados).piso() > mod.carregar().piso()


def test_piso_sem_divisor_e_erro():
    dados = dados_do_pacote()
    dados["entradas"]["imposto"] = "0.85"
    with pytest.raises(mod.PlanilhaInvalida):
        mod.Planilha.de_dict(dados).piso()


def test_json_sem_campo_e_erro():
    dados = dados_do_pacote()
    del dados["entradas"]["teto_dispensa"]
    with pytest.raises(mod.PlanilhaInvalida):
        mod.Planilha.de_dict(dados)


def test_sistema_desconhecido():
    with pytest.raises(ValueError):
        mod.carregar().mercado_de("pesquisa")


def test_importar_le_as_celulas_e_grava_o_json(tmp_path):
    xlsx = tmp_path / "planilha.xlsx"
    grava_xlsx(xlsx, abas_reais())
    destino = tmp_path / "planilha.json"
    p = mod.importar(xlsx, destino, lida_em="2026-11-13 17:00")
    gravado = json.loads(destino.read_text(encoding="utf-8"))
    assert gravado["entradas"]["imposto"] == "0.165"
    assert gravado["entradas"] == dados_do_pacote()["entradas"]
    assert gravado["mercado"] == dados_do_pacote()["mercado"]
    assert p.piso() == Decimal("36471.80")


def test_importar_recusa_linha_trocada(tmp_path):
    abas = abas_reais()
    abas["Por Câmara"]["A16"] = "Redação legislativa"
    xlsx = tmp_path / "trocada.xlsx"
    grava_xlsx(xlsx, abas)
    with pytest.raises(mod.PlanilhaInvalida, match="mudou de lugar"):
        mod.importar(xlsx, tmp_path / "x.json")


def test_importar_recusa_aba_que_falta(tmp_path):
    abas = abas_reais()
    del abas["Cenários"]
    xlsx = tmp_path / "sem_aba.xlsx"
    grava_xlsx(xlsx, abas)
    with pytest.raises(mod.PlanilhaInvalida, match="aba"):
        mod.importar(xlsx, tmp_path / "x.json")


def test_mostrar(capsys):
    assert mod.main(["mostrar"]) == 0
    saida = capsys.readouterr().out
    assert "36471.80" in saida and "Ouvidoria e e-SIC" in saida
