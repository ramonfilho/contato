"""Preços praticados tirados do PNCP: texto, vigência, classificação pelas decisões de 13/11/2026, rede e resumo.

Nenhum teste toca a rede: o `pede` e o `abrir` são falsos.
"""
import io
import json
import urllib.error
from decimal import Decimal

import pytest

from contato.precos import praticados as mod

COMPRA = "02093122000103-1-000006/2026"


def item_busca(**mudancas):
    """Um item como a busca pública do PNCP devolve, com o texto em mojibake no objeto."""
    item = {
        "numero_controle_pncp": "02093122000103-2-000010/2026",
        "numero_contratacao": COMPRA,
        "item_url": "/contratos/02093122000103/2026/10",
        "orgao_cnpj": "02093122000103",
        "orgao_nome": "CAMARA MUNICIPAL DE EXEMPLO",
        "poder_id": "L",
        "esfera_id": "M",
        "municipio_nome": "Exemplo",
        "uf": "MG",
        "codigo_ibge": "3100000",
        "modalidade_licitacao_nome": "Dispensa",
        "description": "ContrataÃ§Ã£o de chatbot para WhatsApp",
        "fornecedor_ni": "12345678000199",
        "fornecedor_nome": "EMPRESA DE SOFTWARE LTDA",
        "fornecedor_tipo_pessoa": "PJ",
        "valor_global": 30000,
        "data_assinatura": "2026-03-01T00:00:00",
        "data_inicio_vigencia": "2026-03-01",
        "data_fim_vigencia": "2027-03-01",
        "cancelado": False,
    }
    item.update(mudancas)
    return item


# Texto, números e vigência


def test_conserta_texto_desfaz_o_mojibake_e_deixa_o_resto():
    assert mod.conserta_texto("ContrataÃ§Ã£o") == "Contratação"
    assert mod.conserta_texto("Contratação") == "Contratação"
    assert mod.conserta_texto(None) == ""


def test_sem_acento():
    assert mod.sem_acento("  Ouvidoria   e  Acesso à Informação ") == "ouvidoria e acesso a informacao"


def test_meses_de():
    assert mod.meses_de("2026-01-01", "2027-01-01") == 11.99
    assert mod.meses_de("2026-01-01", "2026-01-01") is None
    assert mod.meses_de(None, "2026-01-01") is None


def test_valor_anual_de_12_meses_fica_como_esta():
    assert mod.valor_anual(Decimal("30000"), 12.0) == (Decimal("30000"), "12_meses")


def test_valor_anual_proporcional_a_vigencia():
    # R$ 15.000 em 6 meses viram R$ 30.000 por ano
    assert mod.valor_anual(Decimal("15000"), 6.0) == (Decimal("30000.00"), "proporcional")


def test_valor_anual_sem_vigencia_ou_sem_valor():
    assert mod.valor_anual(Decimal("9000"), None) == (Decimal("9000"), "sem_vigencia")
    assert mod.valor_anual(None, 12.0) == (None, "sem_valor")
    assert mod.valor_anual(Decimal("0"), 12.0) == (None, "sem_valor")


def test_partes_compra_e_enderecos():
    assert mod.partes_compra(COMPRA) == ("02093122000103", 2026, 6)
    assert mod.url_itens(COMPRA).endswith("/02093122000103/compras/2026/6/itens?pagina=1&tamanhoPagina=200")
    assert mod.url_resultados(COMPRA, 3).endswith("/compras/2026/6/itens/3/resultados")
    with pytest.raises(ValueError):
        mod.partes_compra("sem número")


def test_url_busca_filtra_camaras_por_padrao():
    url = mod.url_busca("ouvidoria", 2)
    assert url.startswith(mod.BUSCA)
    assert "poderes=L" in url and "esferas=M" in url and "pagina=2" in url and "tipos_documento=contrato" in url
    assert "poderes" not in mod.url_busca("ouvidoria", 1, poderes=None, esferas=None)


# Linha de contrato


def test_linha_de_contrato():
    linha = mod.linha_de_contrato(item_busca(), "whatsapp", "chatbot")
    assert linha["objeto"] == "Contratação de chatbot para WhatsApp"
    assert linha["valor_anual"] == "30000" and linha["anualizacao"] == "12_meses"
    assert linha["link"] == "https://pncp.gov.br/app/contratos/02093122000103/2026/10"
    assert linha["fornecedor_nome"] == "EMPRESA DE SOFTWARE LTDA"


def test_contrato_cancelado_ou_sem_valor_nao_vira_linha():
    assert mod.linha_de_contrato(item_busca(cancelado=True), "whatsapp", "chatbot") is None
    assert mod.linha_de_contrato(item_busca(valor_global=0), "whatsapp", "chatbot") is None


def test_pessoa_fisica_sai_sem_cpf_e_sem_nome():
    linha = mod.linha_de_contrato(item_busca(fornecedor_ni="12345678901", fornecedor_nome="Fulano de Tal",
                                             fornecedor_tipo_pessoa="PF"), "voz", "recepcionista")
    assert linha["fornecedor_ni"] is None
    assert linha["fornecedor_nome"] == "pessoa física"
    assert "Fulano" not in json.dumps(linha, ensure_ascii=False)


def test_mei_sai_so_pelo_cnpj():
    linha = mod.linha_de_contrato(item_busca(fornecedor_nome="12.345.678 FULANO DE TAL"), "voz", "recepcionista")
    assert linha["fornecedor_ni"] == "12345678000199"
    assert linha["fornecedor_nome"] is None


# Classificação pelas decisões de 13/11/2026


def test_sistema_nosso_entra():
    c = mod.classifica("Contratação de chatbot para atendimento ao cidadão", "Dispensa", "whatsapp")
    assert c == {"sistema": "whatsapp", "entra": True, "motivo": "sistema nosso", "pacote": False, "junto": False}


def test_contrato_feito_por_pessoas_entra():
    c = mod.classifica("Prestação de serviço de recepcionista e telefonista", "Pregão - Eletrônico", "voz")
    assert c["sistema"] == "voz" and c["entra"] is True


def test_telefonia_sozinha_nao_e_a_voz():
    c = mod.classifica("Central de atendimento com PABX e ramais", "Dispensa", "voz")
    assert c["entra"] is False and "telefonia" in c["motivo"]


def test_ouvidoria_por_whatsapp_conta_como_ouvidoria():
    c = mod.classifica("Sistema de ouvidoria com atendimento por WhatsApp", "Dispensa", "whatsapp")
    assert c["sistema"] == "ouvidoria" and c["entra"] is True and c["pacote"] is False


def test_fronteira_entre_assistente_e_redacao_conta_como_assistente():
    c = mod.classifica("Inteligência artificial generativa para redação legislativa", "Dispensa", "redacao")
    assert c["sistema"] == "assistente" and c["entra"] is True


def test_pacote_por_dispensa_fica_fora_e_por_outro_meio_entra():
    objeto = "Chatbot de WhatsApp e degravação das sessões"
    assert mod.classifica(objeto, "Dispensa", "whatsapp")["entra"] is False
    pregao = mod.classifica(objeto, "Pregão - Eletrônico", "whatsapp")
    assert pregao["entra"] is True and pregao["pacote"] is True and "outro meio" in pregao["motivo"]


def test_ouvidoria_junto_espera_a_decisao_3():
    c = mod.classifica("Portal da transparência com módulo de ouvidoria", "Pregão - Eletrônico", "ouvidoria")
    assert c["sistema"] == "ouvidoria" and c["entra"] is None and c["junto"] is True


def test_fora_do_escopo():
    assert mod.classifica("Locação de veículo com motorista", "Dispensa", "voz")["entra"] is False
    c = mod.classifica("Inscrição no curso de redação legislativa", "Inexigibilidade", "redacao")
    assert c["entra"] is False and c["motivo"].startswith("fora do escopo")


def test_curso_vale_por_palavra_inteira():
    c = mod.classifica("Chatbot com recursos de inteligência no WhatsApp", "Dispensa", "whatsapp")
    assert c["entra"] is True


def test_objeto_sem_sistema_nosso():
    assert mod.classifica("Aquisição de material de escritório", "Dispensa", "ata")["entra"] is False


def test_decisao_3_compara_com_a_mediana_das_ouvidorias_sozinhas():
    linhas = [
        {"sistema": "ouvidoria", "entra": True, "valor_anual": "10000", "motivo": "sistema nosso"},
        {"sistema": "ouvidoria", "entra": True, "valor_anual": "30000", "motivo": "sistema nosso"},
        {"sistema": "ouvidoria", "entra": None, "valor_anual": "25000", "motivo": "junto"},
        {"sistema": "ouvidoria", "entra": None, "valor_anual": "15000", "motivo": "junto"},
    ]
    mod.aplica_decisao_3(linhas)
    assert linhas[2]["entra"] is True  # 25.000 >= mediana de 20.000
    assert linhas[3]["entra"] is False
    assert "mediana das sozinhas R$ 20000" in linhas[3]["motivo"]


def test_decisao_3_sem_ouvidoria_sozinha_fica_fora():
    linhas = [{"sistema": "ouvidoria", "entra": None, "valor_anual": "90000", "motivo": "junto"}]
    mod.aplica_decisao_3(linhas)
    assert linhas[0]["entra"] is False and "sem ouvidoria sozinha" in linhas[0]["motivo"]


# Rede


class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def abridor(*respostas):
    """Devolve as respostas na ordem: bytes viram corpo, exceção é lançada. Guarda os pedidos."""
    pedidos = []
    fila = list(respostas)

    def abrir(pedido, timeout):
        pedidos.append(pedido)
        proxima = fila.pop(0)
        if isinstance(proxima, Exception):
            raise proxima
        return Resposta(proxima)

    abrir.pedidos = pedidos
    return abrir


def http_erro(codigo):
    return urllib.error.HTTPError("https://pncp.gov.br/x", codigo, "erro", {}, None)


def test_pede_pncp_sucesso_com_user_agent_honesto():
    abrir = abridor(b'{"total": 1}')
    assert mod.pede_pncp("https://pncp.gov.br/x", abrir=abrir, dormir=lambda s: None) == ({"total": 1}, None)
    assert abrir.pedidos[0].get_header("User-agent") == mod.USER_AGENT


@pytest.mark.parametrize("codigo", [402, 403, 429])
def test_pede_pncp_bloqueio_para_tudo(codigo):
    abrir = abridor(http_erro(codigo))
    with pytest.raises(mod.FonteBloqueada):
        mod.pede_pncp("https://pncp.gov.br/x", abrir=abrir, dormir=lambda s: None)
    assert len(abrir.pedidos) == 1


def test_pede_pncp_404_e_erro_sem_nova_tentativa():
    abrir = abridor(http_erro(404))
    assert mod.pede_pncp("https://pncp.gov.br/x", abrir=abrir, dormir=lambda s: None) == (None, "HTTP 404")
    assert len(abrir.pedidos) == 1


def test_pede_pncp_conexao_caida_tenta_duas_vezes_e_para():
    abrir = abridor(ConnectionResetError("caiu"), ConnectionResetError("caiu de novo"))
    dados, erro = mod.pede_pncp("https://pncp.gov.br/x", abrir=abrir, dormir=lambda s: None)
    assert dados is None and "caiu de novo" in erro
    assert len(abrir.pedidos) == 2


def test_pede_pncp_segunda_tentativa_que_da_certo():
    abrir = abridor(ConnectionResetError("caiu"), b"[]")
    assert mod.pede_pncp("https://pncp.gov.br/x", abrir=abrir, dormir=lambda s: None) == ([], None)


def test_pede_pncp_resposta_que_nao_e_json():
    abrir = abridor(b"<html>")
    assert mod.pede_pncp("https://pncp.gov.br/x", abrir=abrir, dormir=lambda s: None) == (None,
                                                                                          "resposta que não é json")


# Porte e coleta


def pede_falso(respostas):
    """Pede por pedaço do endereço: o primeiro pedaço que aparece na URL decide a resposta."""
    chamadas = []

    def pede(url):
        chamadas.append(url)
        for pedaco, resposta in respostas.items():
            if pedaco in url:
                if isinstance(resposta, Exception):
                    raise resposta
                return resposta, None
        return None, "HTTP 404"

    pede.chamadas = chamadas
    return pede


RESULTADO = [{"niFornecedor": "12345678000199", "porteFornecedorNome": "ME", "aplicacaoBeneficioMeEpp": True,
              "aplicacaoCriterioDesempate": False, "valorTotalHomologado": 27000}]


def test_porte_do_fornecedor():
    pede = pede_falso({"/resultados": RESULTADO,
                       "/itens?": [{"numeroItem": 1, "temResultado": True, "valorTotal": 30000}]})
    porte = mod.porte_do_fornecedor(COMPRA, "12345678000199", pede)
    assert porte["porte_fornecedor"] == "ME" and porte["beneficio_me_epp"] is True
    assert porte["desconto_sobre_estimado"] == "10.0"


def test_porte_de_outro_fornecedor_fica_sem_resultado():
    pede = pede_falso({"/resultados": RESULTADO,
                       "/itens?": [{"numeroItem": 1, "temResultado": True, "valorTotal": 30000}]})
    porte = mod.porte_do_fornecedor(COMPRA, "99999999000199", pede)
    assert porte["porte_fornecedor"] is None and "nenhum resultado" in porte["porte_erro"]


def test_porte_sem_compra():
    assert mod.porte_do_fornecedor(None, "1", pede_falso({})) == {"porte_erro": "contrato sem compra ligada"}


def test_coletar_classifica_e_completa_o_porte():
    pede = pede_falso({
        "/api/search/": {"total": 1, "items": [item_busca()]},
        "/resultados": RESULTADO,
        "/itens?": [{"numeroItem": 1, "temResultado": True, "valorTotal": 30000}],
    })
    dados = mod.coletar(["whatsapp"], avisa=lambda m: None, pede=pede)
    assert dados["bloqueio"] is None
    assert len(dados["linhas"]) == 1  # o mesmo contrato achado pelos quatro termos vira uma linha
    linha = dados["linhas"][0]
    assert linha["sistema"] == "whatsapp" and linha["entra"] is True and linha["porte_fornecedor"] == "ME"
    assert sum(1 for url in pede.chamadas if "/api/search/" in url) == len(mod.CATALOGO["whatsapp"])


def test_coletar_para_inteira_no_bloqueio_e_guarda_o_que_ja_leu():
    respostas = {"chatbot": {"total": 1, "items": [item_busca()]},
                 "/api/search/": mod.FonteBloqueada("HTTP 429 em busca")}
    dados = mod.coletar(["whatsapp", "ata"], avisa=lambda m: None, pede=pede_falso(respostas))
    assert dados["bloqueio"] == "HTTP 429 em busca"
    assert len(dados["linhas"]) == 1
    assert dados["registro"][-1] == {"bloqueio": "HTTP 429 em busca"}


def test_coletar_registra_busca_sem_resposta_e_segue():
    dados = mod.coletar(["ata"], com_porte=False, avisa=lambda m: None, pede=pede_falso({}))
    assert dados["bloqueio"] is None and dados["linhas"] == []
    assert [r["erro"] for r in dados["registro"]] == ["HTTP 404"] * len(mod.CATALOGO["ata"])


# Resumo


def linha_resumo(valor, fornecedor, data, *, sistema="whatsapp", entra=True, poder="L"):
    return {"sistema": sistema, "entra": entra, "valor_anual": str(valor), "poder": poder,
            "fornecedor_ni": fornecedor, "numero_controle_pncp": f"{fornecedor}-{data}", "data_assinatura": data,
            "orgao_nome": "CAMARA", "uf": "MG", "modalidade": "Dispensa", "porte_fornecedor": None, "link": None}


def test_resumo_um_ponto_por_fornecedor_e_quartil_inclusivo():
    linhas = [
        linha_resumo(10000, "A", "2025-01-01"),
        linha_resumo(20000, "A", "2026-01-01"),  # o mais recente do fornecedor A
        linha_resumo(40000, "B", "2026-02-01"),
        linha_resumo(60000, "C", "2026-03-01"),
        linha_resumo(80000, "D", "2026-04-01"),
        linha_resumo(99000, "E", "2026-05-01", entra=False),
        linha_resumo(99000, "F", "2026-05-01", poder="E"),
        linha_resumo(99000, "G", "2026-05-01", sistema="ata"),
    ]
    r = mod.resumo(linhas, "whatsapp")
    assert r["n"] == 4 and r["contratos_lidos"] == 5
    assert r["minimo"] == Decimal("20000") and r["maximo"] == Decimal("80000")
    # PERCENTILE do Excel em 20, 40, 60 e 80 mil: 35, 50 e 65 mil
    assert (r["p25"], r["mediana"], r["p75"]) == (Decimal("35000.00"), Decimal("50000.00"), Decimal("65000.00"))
    assert mod.resumo(linhas, "whatsapp", poder=None)["n"] == 5


def test_resumo_de_um_ponto_e_de_nenhum():
    um = mod.resumo([linha_resumo(12345, "A", "2026-01-01")], "whatsapp")
    assert um["p25"] == um["mediana"] == um["p75"] == Decimal("12345")
    assert mod.resumo([], "voz") == {"sistema": "voz", "nome": "Voz (recepcionista por telefone)", "poder": "L",
                                     "n": 0, "contratos_lidos": 0, "pontos": []}


def test_reclassifica_e_o_cli(tmp_path, capsys):
    linha = mod.linha_de_contrato(item_busca(description="Inscrição no curso sobre chatbot"), "whatsapp", "chatbot")
    linha.update({"sistema": "whatsapp", "entra": True, "motivo": "sistema nosso", "pacote": False, "junto": False})
    arquivo = tmp_path / "praticados.json"
    arquivo.write_text(json.dumps({"linhas": [linha], "registro": []}), encoding="utf-8")
    assert mod.main(["reclassifica", str(arquivo)]) == 0
    gravado = json.loads(arquivo.read_text(encoding="utf-8"))
    assert gravado["linhas"][0]["entra"] is False and "reclassificado_em" in gravado
    assert mod.main(["resumo", str(arquivo)]) == 0
    assert "WhatsApp (chat): nenhum contrato na conta" in capsys.readouterr().out
