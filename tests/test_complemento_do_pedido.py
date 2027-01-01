"""O complemento do pedido: a entrega, os tamanhos, a linha do plano e a dotação (contato/complemento_do_pedido.py e contato/passado_das_compras.py). Sem banco: as regras puras."""
from __future__ import annotations

import inspect
import re
from datetime import date
from decimal import Decimal

import pytest

from contato import complemento_do_pedido as c
from contato import (
    compra_em_andamento,
    orcamento_da_prefeitura,
    passado_das_compras,
    tamanhos_de_compras,
    tela_do_complemento,
    usuarios_na_tela,
)

TEXTO = ("12.1 O prazo de entrega será de até 10 (dez) dias úteis. As entregas serão mensais. Os produtos deverão ser entregues na Diretoria de Logística, localizada na Rua Dois, "
         "nº 225, Bairro Jardim Riacho das Pedras, Contagem/MG, CEP: 32250-010. O produto recusado será trocado no local de entrega em até 5 dias úteis, na Rua Outra, 10. "
         "Dotação orçamentária: 1123.12.361.0004.2062.33903000.01500000")


def test_o_texto_antigo_diz_o_endereco_o_prazo_a_forma_e_a_dotacao():
    lido = passado_das_compras.do_texto(TEXTO)
    assert [(e["via"], e["numero"], e["bairro"], e["cep"]) for e in lido["enderecos"]] == [("Rua Dois", "225", "Jardim Riacho das Pedras", "32250010")]
    assert lido["prazo"] == {"dias": 10, "uteis": True}
    assert lido["forma"] == {"partes": True, "cada_dias": 30}
    assert lido["dotacoes"] == ["1123.12.361.0004.2062.339030"]


def _antiga(**mais):
    lido = passado_das_compras.do_texto(TEXTO)
    return {"chave": "18715508000131-1-000208/2026", "objeto": "Aquisição de café moído", "publicada_em": "2026-10-01", **lido, **mais}


def test_a_entrega_sai_da_compra_parecida_e_diz_de_qual():
    antigas = c.com_peso("café torrado e moído", [_antiga()], date(2026, 12, 27))
    valor, _, origem = c.sugerir_entrega(antigas, antigas)
    assert (valor["partes"], valor["cada_dias"], valor["prazo_dias"], valor["prazo_uteis"]) == (12, 30, 10, True)
    assert "208/2026" in origem and valor["endereco"].startswith("Rua Dois, 225, Bairro Jardim")


@pytest.mark.parametrize("quantidade", [2, 7, 40, 333])
def test_a_divisao_por_tamanho_fecha_com_a_quantidade(quantidade):
    item = {"texto": "camiseta", "descricao": None, "tipo": "material", "quantidade": Decimal(quantidade)}
    assert sum(int(p["quantidade"]) for p in c.sugerir_variacao(item)[0]["partes"]) == quantidade


def _item(texto, quantidade=40, **mais):
    return {"texto": texto, "descricao": None, "tipo": "material", "quantidade": Decimal(quantidade), **mais}


@pytest.mark.parametrize("texto", ["luva tamanho M", "papel sulfite A4", "bota nº 42", "caneta esferográfica azul", "papel de parede com acabamento bem liso e textura uniforme"])
def test_o_item_que_nao_varia_nao_e_dividido(texto):
    assert c.sugerir_variacao(_item(texto, 10)) is None


def test_a_cor_do_uniforme_nao_esconde_o_tamanho():
    assert c.sugerir_variacao(_item("camiseta malha branca"))[0]["nome"] == "tamanho"


@pytest.mark.parametrize(("texto", "origem"), [("camiseta de malha", r"média de \d+ compras públicas de camisa e camiseta, de \d+ órgãos, entre 20\d\d e 20\d\d"),
                                               ("galocha", "contratos 3/2026, 36/2026 e 191/2026 da Prefeitura de Contagem"), ("caneta esferográfica", "Prefeitura de Contagem")])
def test_a_divisao_diz_de_que_compras_saiu(texto, origem):
    assert re.search(origem, c.sugerir_variacao(_item(texto))[2])


@pytest.mark.parametrize("texto", ["camiseta de uniforme escolar", "capa de chuva"])
def test_sem_compra_que_sirva_de_base_o_campo_vem_em_branco(texto):
    valor, _, origem = c.sugerir_variacao(_item(texto))
    assert valor["partes"] == [] and "Escreva pela lista de quem vai usar" in origem
    gravada = {"assunto": "variacao", "item_id": 1, "valor": valor, "origem": origem, "confirmado": False, "usuario_id": 1, "gravado_em": "2026-12-27"}
    pedido = c.no_formato([gravada], [_item(texto, id=1)])
    assert c.para_o_documento({**dict.fromkeys(("entrega", "linha_do_plano", "dotacao")), **pedido})[0]["texto"].endswith("[FALTA: confirmar os tamanhos]")


def test_toda_divisao_do_arquivo_tem_as_compras_de_onde_saiu():
    """A divisão de 15, 35, 35 e 15 foi inventada. Nenhuma volta sem a conta das compras reais, e nenhuma mora no código."""
    for chave, um in tamanhos_de_compras.medidos().items():
        assert um["contratos"] and um["pecas"] == sum(um["partes"].values()) or um["compras"] >= 10 and len(um["exemplos"]) == 3, chave
    assert "partes = {" not in inspect.getsource(tamanhos_de_compras) + inspect.getsource(c)


def test_a_soma_errada_e_recusada_com_os_dois_numeros():
    with pytest.raises(c.ComplementoInvalido, match="deu 10, e o pedido é de 40"):
        c._variacao_conferida({"texto": "camiseta", "quantidade": Decimal(40)}, {"nome": "tamanho", "partes": [{"nome": "P", "quantidade": "10"}]})


LINHAS = [{"ano": 2026, "numero": n, "classe_codigo": "1", "classe": k, "secretaria": s, "secretaria_slug": s, "valor": 10.0}
          for n, k, s in ((207, "CAFÉ, CHÁ E CHOCOLATE", "educacao"), (208, "CAFÉ, CHÁ E CHOCOLATE", "administracao"), (15, "GRÁFICA", "obras"))]


def test_a_linha_do_assunto_e_a_da_secretaria_que_pede():
    assert c.assuntos_do_plano(LINHAS) == ["CAFÉ, CHÁ E CHOCOLATE", "GRÁFICA"]
    assert [l["numero"] for l in c.linhas_do_modelo("ASSUNTOS: 1, 2, 9999", LINHAS, "educacao")] == [207, 15]
    assert [l["numero"] for l in c.linhas_do_modelo("ASSUNTOS: 1", LINHAS, "administracao")] == [208]
    assert c.linhas_do_modelo("ASSUNTOS: nenhum", LINHAS, "educacao") == []
    assert c.linhas_do_modelo("não sei", LINHAS, "educacao") is None


def test_a_linha_que_o_plano_deixou_sem_secretaria_vem_depois_da_dela_e_nunca_e_a_sugerida():
    sem = [{**LINHAS[0], "numero": n, "classe": k, "secretaria": s, "secretaria_slug": None, "valor": 90.0} for n, k, s in ((300, "CAFÉ, CHÁ E CHOCOLATE", None), (301, "GRÁFICA", " "), (302, "GRÁFICA", "Instituto de Previdência"))]
    assert [c.sem_dona(l) for l in sem] == [True, True, False]                   # a que traz um nome fora do cadastro tem dona
    assert [l["numero"] for l in c.linhas_do_modelo("ASSUNTOS: 1, 2", LINHAS + sem, "educacao")] == [207, 300, 301]
    do_modelo = lambda quem: c.arrumar_plano(c.linhas_do_modelo("ASSUNTOS: 1, 2", LINHAS + sem, quem), {"CAFÉ, CHÁ E CHOCOLATE"}, [], quem, 2026)
    assert [(v.get("numero"), [l["numero"] for l in o]) for v, o, _ in map(do_modelo, ("educacao", "saude"))] == [(207, [300, 301]), (None, [300, 301])]
    assert c.arrumar_plano([sem[2]], {"GRÁFICA"}, [], "saude", 2026)[1] == []
    assert c.texto_do_assunto("plano", do_modelo("saude")[1][0]) == "A compra está na linha 300 do plano anual de contratações de 2026, Café, chá e chocolate, sem secretaria no plano."


def _pedido(texto, tipo):
    return [{"id": 1, "tipo": tipo, "codigo": 1, "texto": texto, "descricao": None, "quantidade": Decimal(40), "unidade": "unidade"}]


def test_a_pergunta_do_plano_leva_so_os_assuntos_do_tipo_do_pedido():
    linhas = LINHAS + [{**LINHAS[0], "numero": 30, "classe": "SERVIÇOS DE  LAVANDERIA", "secretaria_slug": "saude"}]
    tipos = {"CAFÉ, CHÁ E CHOCOLATE": "material", "GRÁFICA": "servico", "SERVIÇOS DE  LAVANDERIA": "servico"}
    material = c.pergunta_do_plano(_pedido("pó de coador", "material"), linhas, "Secretaria Municipal de Educação", "educacao", [], tipos)
    assert "1 Café, chá e chocolate" in material["sistema"] and "avanderia" not in material["sistema"] + material["texto"]
    assert "Ela tem linha nos assuntos 1." in material["texto"]
    servico = c.pergunta_do_plano(_pedido("lavagem de roupa", "servico"), linhas, "Secretaria Municipal de Saúde", "saude", [], tipos)
    assert "2 Gráfica\n3 Lavanderia" in servico["sistema"] and "Café" not in servico["sistema"]


def test_a_compra_antiga_parecida_e_a_palavra_do_pedido_trazem_o_assunto_do_outro_tipo():
    tipos = {"CAFÉ, CHÁ E CHOCOLATE": "material", "GRÁFICA": "servico"}
    citadas = [{"objeto": "impressão de cartilhas coloridas", "classe": "GRÁFICA"}, {"objeto": "ração para cavalos", "classe": "CAFÉ, CHÁ E CHOCOLATE"}]
    texto = c.pergunta_do_plano(_pedido("cartilhas coloridas", "material"), LINHAS, "Obras", "obras", citadas, tipos)["texto"]
    assert "OUTROS ASSUNTOS QUE PODEM SERVIR\n2 Gráfica" in texto and "- impressão de cartilhas coloridas => 2" in texto
    assert "ração" not in texto                        # sem nada em comum com o pedido, a compra antiga não vira exemplo


def test_a_pergunta_da_dotacao_diz_o_numero_e_nao_o_codigo():
    opcoes = [{"codigo": "1123.12.361.0004.2062.339030", "acao": "2062", "nome_da_acao": "Merenda", "natureza": "material de consumo"}]
    antigas = [{"objeto": "café torrado", "dotacoes": ["1123.12.361.0004.2062.33903000.01500000", "1123.12.361.0004.9999.33903000"]}, {"objeto": "obra", "dotacoes": []}]
    texto = c.pergunta_da_dotacao("café", opcoes, antigas, "Secretaria Municipal de Educação")["texto"]
    assert "1. Merenda | material de consumo" in texto and "- café torrado => 1\n" in texto and "1123" not in texto and "obra" not in texto


def test_a_pergunta_cabe_em_um_centavo_de_dolar():
    """O plano de 2026 tem 207 assuntos, e o de 2027 tem 222. Com 130 do mesmo tipo e o pedido mais comprido que cabe, a pergunta e a resposta do maior modelo ficam abaixo do limite."""
    linhas = [{**LINHAS[0], "numero": n, "classe": f"SERVIÇOS DE {'MANUTENÇÃO E REPARO DE EQUIPAMENTOS ' * 3}{n}"} for n in range(130)]
    citadas = [{"objeto": "manutenção de elevadores " * 20, "classe": linhas[0]["classe"]}] * 30
    p = c.pergunta_do_plano(_pedido("manutenção de elevadores " * 200, "servico"), linhas, "Secretaria Municipal de Educação", "educacao", citadas, {})
    letras = len(p["sistema"]) + len(p["texto"])
    assert letras / 2.9 * 2 / 1e6 + 200 * 10 / 1e6 < 0.01      # 2,9 letras por token, a menor razão medida nas 35 compras, e 200 tokens de resposta


def test_o_modelo_recebe_o_que_a_anthropic_aceita(monkeypatch):
    """O Sonnet 5.6 devolve erro 400 quando o pedido desliga o pensamento, e a página ficaria sem a resposta dele."""
    from contato import juiz_da_base_de_leitura as juiz
    from contato import tela_do_piloto as tela
    pedidos = []
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/x")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _nome: "k")
    monkeypatch.setattr(juiz, "chamar", lambda _chave, pedido, tempo: pedidos.append(pedido) or {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "ASSUNTOS: 1"}],
                                                                                                "usage": {"input_tokens": 3000, "output_tokens": 100}})
    perguntas = {k: {"sistema": "s", "texto": "t", "modelo": m} for k, m in tela_do_complemento.MODELOS.items()}
    assert tela.perguntar_ao_modelo(perguntas) == dict.fromkeys(tela_do_complemento.MODELOS, "ASSUNTOS: 1")
    assert {p["model"] for p in pedidos} == set(tela_do_complemento.MODELOS.values())
    assert all("thinking" not in p and "temperature" not in p and p["max_tokens"] >= 1000 for p in pedidos)
    assert tela.custo_da_resposta("claude-sonnet-5-6", {"input_tokens": 3000, "output_tokens": 100}) == pytest.approx(0.007)


def test_o_nome_da_acao_perde_a_maiuscula_das_palavras_curtas():
    assert orcamento_da_prefeitura.nome_em_portugues("Manutenção, Ampliação E Fortalecimento Da Rede De Atenção Primária") == "Manutenção, Ampliação e Fortalecimento da Rede de Atenção Primária"


def test_a_dotacao_da_compra_antiga_vem_na_frente():
    antigas = c.com_peso("café", [_antiga()], date(2026, 12, 27))
    dotacoes, origem = c.sugerir_dotacao("café", antigas, [])
    assert dotacoes[0]["codigo"] == "1123.12.361.0004.2062.339030" and "208/2026" in origem


def test_o_que_falta_confirmar_leva_o_aviso_no_documento():
    entrega = {"endereco": "Rua Dois, 225", "partes": 1, "cada_dias": None, "prazo_dias": 10, "prazo_uteis": True}
    pedido = c.no_formato([{"assunto": "entrega", "item_id": None, "valor": entrega, "origem": "x", "confirmado": False, "usuario_id": 1, "gravado_em": "2026-12-27"}], [])
    assert c.para_o_documento(pedido)[0]["texto"].endswith("[FALTA: confirmar a entrega]")


def test_o_orcamento_guardado_fecha_com_o_total_da_lei():
    import json
    linhas = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text(encoding="utf-8"))["anos"]["2026"]
    assert (len(linhas), sum(l[-1] for l in linhas)) == (1305, 4257571297)


def test_o_formulario_vira_o_que_o_banco_confere():
    lido = tela_do_complemento.do_formulario({"endereco": "Rua Dois, 225", "partes": "4", "cada_dias": "30", "prazo_dias": "10", "v7": "tamanho", "v7n0": "P", "v7q0": "10", "v7n1": "M",
                                              "v7q1": "", "plano": "outra", "plano_outra": "207", "dotacao": "registro"})
    assert lido["variacoes"] == [{"item_id": 7, "nome": "tamanho", "partes": [{"nome": "P", "quantidade": "10"}, {"nome": "M", "quantidade": ""}]}]
    assert lido["plano"] == {"numero": "207"} and lido["dotacao"] == {"registro_de_precos": True} and lido["entrega"]["prazo_uteis"] is False


PESSOAS = {1: {"nome": "Ana Prado", "papel": "secretaria", "cargo": "Agente administrativo", "matricula": "1234-5"}, 2: {"nome": "Rui Melo", "papel": "central", "cargo": None, "matricula": None}}


@pytest.mark.parametrize(("escrito", "abriu", "nome", "cargo"), [(None, 1, "Ana Prado", "Agente administrativo"), ("ana prado ", 2, "ana prado", "Agente administrativo"),
                                                                ("Zeca Lima", 1, "Zeca Lima", None), (None, 2, "Rui Melo", None)])
def test_quem_elabora_o_documento_leva_o_cargo_da_tela_usuarios(escrito, abriu, nome, cargo):
    dito = compra_em_andamento.quem_faz(escrito, PESSOAS, abriu)
    assert (dito["nome"], dito["cargo"]) == (nome, cargo) and set(dito) == {"nome", "cargo", "matricula", "portaria"}


def test_a_tela_usuarios_mostra_e_recebe_o_cargo_e_a_matricula():
    ana = {"id": 7, "nome": "Ana Prado", "email": "ana@teste.invalid", "papel": "secretaria", "secretaria": "Saúde", "cargo": "Agente administrativo", "matricula": "1234-5", "muda": True}
    cascata = {"prefeitura": {"nome": "Prefeitura"}, "setor": {"nome": "Setor de compras"}, "usuario": {"nome": "Rui", "papel": "central"},
               "secretarias": [{"slug": "saude", "nome": "Saúde"}], "sistemas": [], "token": "t"}
    html = usuarios_na_tela.pagina(base="/p", cascata=cascata, usuarios=[ana, {**ana, "id": 8, "cargo": None, "matricula": None}])
    assert "Agente administrativo, matrícula 1234-5" in html and "Sem cargo e matrícula" in html
    assert 'name="muda" value="identifica"' in html and html.count('name="cargo"') == html.count('name="matricula"') == 3


def test_o_servico_e_feito_e_nao_entregue():
    valor = {"endereco": "Rua Dois, 225", "partes": 12, "cada_dias": 30, "prazo_dias": 10, "prazo_uteis": True}
    dito = c.texto_do_assunto("entrega", {**valor, **c._e_servico([{"tipo": "servico"}])})
    assert dito == "O serviço será feito neste endereço: Rua Dois, 225, em 12 etapas, uma a cada 30 dias, e cada etapa começa em até 10 dias úteis depois da ordem de serviço."
    assert c._e_servico([{"tipo": "servico"}, {"tipo": "material"}]) == {}


def test_a_dotacao_de_servico_nao_paga_material_nem_o_contrario():
    do_material, do_servico = "1123.12.361.0004.2062.33903000.01500000", "1123.12.361.0004.2062.33903900.01500000"
    antigas = c.com_peso("café", [_antiga(dotacoes=passado_das_compras.dotacoes("Dotação " + do_material) * 3), _antiga(dotacoes=passado_das_compras.dotacoes("Dotação " + do_servico))], date(2026, 12, 27))
    naturezas = [[d["codigo"][-6:] for d in c.sugerir_dotacao("café", antigas, [], 3, tipo)[0]] for tipo in ("material", "servico")]
    assert naturezas == [["339030"], ["339039"]]


def test_o_modelo_ve_como_a_prefeitura_escolheu_a_linha_antes():
    """A medida de 27/12/2026 foi feita com estas compras de exemplo. Sem elas no pacote, o sistema acertaria menos do que o medido."""
    import json
    compras = json.loads(c.QUE_CITAM_O_PLANO.read_text(encoding="utf-8"))["compras"]
    assert len({x["compra"] for x in compras}) == 31 and all(x["objeto"] and x["classe"] for x in compras)


# A linha do plano e a dotação são sugestão até alguém confirmar (27/12/2026, a segunda leitura do redator: o documento de um barco dizia que a compra estava na linha de um drone)
DO_BARCO = [{"ano": 2027, "numero": n, "classe_codigo": "1", "classe": k, "secretaria": s, "secretaria_slug": s, "valor": v, "data": "2027-06-01"}
            for n, k, s, v in ((491, "AERONAVES TELEGUIADAS", "meio-ambiente", 10790.0), (60, "EMBARCAÇÕES", "defesa-civil", 90000.0), (12, "OUTROS", "meio-ambiente", 500.0))]


@pytest.mark.parametrize("ordem, servem, numero, abaixo, frase", [
    ([0, 1], set(), None, [491], "Nenhuma linha do plano de 2027 compra a mesma coisa que o pedido."),                     # o drone não compra o barco
    ([1, 0], {"EMBARCAÇÕES"}, None, [491], "Esta secretaria não tem linha com este assunto no plano de 2027."),            # a linha é de outra secretaria, e não aparece
    ([1, 2], {"EMBARCAÇÕES", "OUTROS"}, None, [12], "Esta secretaria não tem linha com este assunto no plano de 2027."),   # a genérica da secretaria não toma o lugar
    ([2, 0], {"OUTROS"}, None, [12, 491], "Esta secretaria não tem linha com este assunto no plano de 2027."),                 # a classe do que não coube em nenhuma não serve de sugestão
    ([0, 1], {"AERONAVES TELEGUIADAS"}, 491, [], "Esta secretaria tem no plano de 2027 uma linha com o assunto do pedido."),
])
def test_a_primeira_linha_e_sempre_da_secretaria_e_do_assunto(ordem, servem, numero, abaixo, frase):
    valor, outras, origem = c.arrumar_plano([DO_BARCO[n] for n in ordem], servem, [_item("embarcação elétrica")], "meio-ambiente", 2027)
    assert (valor.get("numero"), [l["numero"] for l in outras], bool(valor.get("fora_do_plano"))) == (numero, abaixo, numero is None)
    assert origem.startswith(frase)


def test_a_classe_do_catalogo_poe_a_linha_da_secretaria_na_frente_e_o_plano_do_ano_passado_e_dito():
    valor, _, origem = c.arrumar_plano([DO_BARCO[1], DO_BARCO[0]], set(), [_item("drone", classe_nome="Aeronaves teleguiadas")], "meio-ambiente", 2028)
    assert valor["numero"] == 491 and origem.endswith("O plano de 2028 ainda não está no sistema, e o que vale aqui é o de 2027.")


def test_o_aviso_do_plano_do_ano_passado_sai_tambem_quando_nenhuma_linha_serve():
    linha = {"ano": 2027, "numero": 1, "classe": "EMBARCAÇÕES", "secretaria": "Saúde", "secretaria_slug": "saude", "valor": 10.0, "data": None}
    for ano, fim in ((2028, "O plano de 2028 ainda não está no sistema, e o que vale aqui é o de 2027."), (2027, "Nenhuma linha do plano anual tem este assunto.")):
        valor, abaixo, origem = c.sugerir_plano([_item("zircônia")], [linha], "saude", ano)
        assert valor == {"fora_do_plano": True} and abaixo == [] and origem.endswith(fim)


def test_o_modelo_diz_quais_assuntos_compram_a_mesma_coisa():
    assert c.assuntos_que_servem("ASSUNTOS: 2, 1\nSERVEM: 2, 3", DO_BARCO) == {"EMBARCAÇÕES"}
    assert c.assuntos_que_servem("ASSUNTOS: 2, 1\nSERVEM: nenhum", DO_BARCO) == c.assuntos_que_servem("ASSUNTOS: 2, 1", DO_BARCO) == set()


def test_a_frase_diz_que_e_sugestao_ate_alguem_confirmar():
    linha, dotacao = {"numero": 7, "ano": 2027, "classe": "EMBARCAÇÕES", "secretaria": "Defesa Civil"}, {"codigo": "1211.18.541", "nome_da_acao": "Limpeza da represa", "natureza": "equipamento"}
    for assunto, valor in (("plano", linha), ("dotacao", dotacao), ("plano", {"fora_do_plano": True})):
        antes, depois = (c.texto_do_assunto(assunto, valor, None, confirmado) for confirmado in (False, True))
        assert "a secretaria ainda não confirmou" in antes.lower() and "não confirmou" not in depois and antes != depois
        assert not re.search(r"compra está na linha|que a CCOAF confirma|confirmada pela CCOAF", antes)
    assert c.texto_do_assunto("dotacao", dotacao).endswith("a confirmar pela CCOAF antes da reserva.")


def test_o_ano_do_plano_e_o_da_assinatura():
    assert [c.ano_da_compra(d) for d in (date(2026, 9, 1), date(2026, 12, 27), date(2027, 1, 4))] == [2026, 2027, 2027]


def test_o_pedido_sem_item_nao_derruba_a_conta():
    assert c.pergunta_do_plano([], DO_BARCO, "Saúde", "saude", [], {})["texto"] and c.sugerir_motivo([], {}, date(2027, 1, 4))[0]["motivo"]


def test_o_objeto_comprido_vai_ao_modelo_cortado_com_o_nome_e_a_classe():
    from contato import complemento_do_pedido
    praxe = "Registro de preços para futura e eventual aquisição de ração para cães e gatos do canil municipal "
    um = complemento_do_pedido.texto_para_o_modelo([{"texto": praxe + "conforme as condições do edital " * 200, "descricao": None, "classe_nome": "ALIMENTOS PARA ANIMAIS"}])
    assert um.startswith("ração para cães e gatos") and um.endswith("ALIMENTOS PARA ANIMAIS") and len(um) <= complemento_do_pedido.LETRAS_DO_PEDIDO + 30
    muitos = [{"texto": f"item{n} " + "descrição longa " * 90, "descricao": None, "classe_nome": f"CLASSE {n}", "quantidade": "1"} for n in range(12)]
    dito = complemento_do_pedido.texto_para_o_modelo(muitos)
    assert all(f"item{n} " in dito and f"CLASSE {n}" in dito for n in range(8)) and dito.endswith("E mais 4 itens") and len(dito) < 700
    assert len(complemento_do_pedido.pergunta_do_motivo(muitos, [], "Saúde")["texto"]) < 1200
