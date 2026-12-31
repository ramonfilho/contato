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
    assert [l["numero"] for l in c.linhas_do_modelo("ASSUNTOS: 1, 2, 9999", LINHAS, "educacao")] == [207, 208, 15]      # a dela vem primeiro, e nenhuma do assunto some
    assert [l["numero"] for l in c.linhas_do_modelo("ASSUNTOS: 1", LINHAS, "administracao")] == [208, 207]
    assert c.linhas_do_modelo("ASSUNTOS: nenhum", LINHAS, "educacao") == []
    assert c.linhas_do_modelo("não sei", LINHAS, "educacao") is None


def _dita(saida):
    """(o número sugerido, os que esperam a escolha, as opções, se é a compra fora do plano)."""
    valor, outras, _ = saida
    return valor.get("numero"), valor.get("a_escolher"), [l["numero"] for l in outras], bool(valor.get("fora_do_plano"))


def test_a_linha_que_o_plano_deixou_sem_secretaria_vem_depois_da_dela_e_nunca_e_a_sugerida():
    sem = [{**LINHAS[0], "numero": n, "classe": k, "secretaria": s, "secretaria_slug": None, "valor": 90.0} for n, k, s in ((300, "CAFÉ, CHÁ E CHOCOLATE", None), (301, "GRÁFICA", " "), (302, "GRÁFICA", "Instituto de Previdência"))]
    assert [c.sem_dona(l) for l in sem] == [True, True, False]                   # a que traz um nome fora do cadastro tem dona
    assert [l["numero"] for l in c.linhas_do_modelo("ASSUNTOS: 1, 2", LINHAS + sem, "educacao")] == [207, 300, 208, 301, 15, 302]
    do_modelo = lambda quem: c.arrumar_plano(c.linhas_do_modelo("ASSUNTOS: 1, 2", LINHAS + sem, quem), {"CAFÉ, CHÁ E CHOCOLATE"}, [], quem, 2026)
    assert [_dita(do_modelo(quem)) for quem in ("educacao", "saude")] == [(207, None, [300, 301], False), (None, [207, 208], [300, 301, 207, 208], False)]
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
    ([1, 0], {"EMBARCAÇÕES"}, 0, [491, 60], "Esta secretaria não tem linha com este assunto no plano de 2027. Outra secretaria tem, e a linha está abaixo."),      # a linha é de outra secretaria, e a página pergunta
    ([1, 2], {"EMBARCAÇÕES", "OUTROS"}, 0, [12, 60], "Esta secretaria não tem linha com este assunto no plano de 2027. Outra secretaria tem"),   # a genérica da secretaria não toma o lugar
    ([2, 0], {"OUTROS"}, None, [12, 491], "Esta secretaria não tem linha com este assunto no plano de 2027."),                 # a classe do que não coube em nenhuma não serve de sugestão
    ([0, 1], {"AERONAVES TELEGUIADAS"}, 491, [], "Esta secretaria tem no plano de 2027 uma linha com o assunto do pedido."),
])
def test_a_primeira_linha_e_sempre_da_secretaria_e_do_assunto(ordem, servem, numero, abaixo, frase):
    saida = c.arrumar_plano([DO_BARCO[n] for n in ordem], servem, [_item("embarcação elétrica")], "meio-ambiente", 2027)
    assert _dita(saida) == (numero or None, [60] if numero == 0 else None, abaixo, numero is None)
    assert saida[2].startswith(frase)


DO_ESCRITORIO = [{"ano": 2027, "numero": n, "classe_codigo": "1", "classe": k, "secretaria": s, "secretaria_slug": s, "valor": v, "data": "2027-03-15"}
                 for n, k, s, v in ((308, "ACESSÓRIOS PARA ESCRITÓRIO", "transcon", 200000.0), (109, "ARTIGOS PARA ESCRITÓRIO", "transcon", 250000.0), (106, "ARTIGOS PARA ESCRITÓRIO", "transcon", 50000.0),
                                    (107, "ARTIGOS PARA ESCRITÓRIO", "transcon", 15000.0), (90, "ARTIGOS PARA ESCRITÓRIO", "saude", 900000.0))]


def test_com_tres_linhas_do_mesmo_assunto_o_sistema_pergunta_e_mostra_as_tres_com_o_valor():
    """O caso da TransCon de 31/12/2026: o programa pegava sozinho a de maior valor, e a 107 nem aparecia."""
    lidas = c.linhas_do_modelo("ASSUNTOS: 2, 1\nSERVEM: 2, 1", DO_ESCRITORIO, "transcon")
    for servem, itens in (({"ARTIGOS PARA ESCRITÓRIO", "ACESSÓRIOS PARA ESCRITÓRIO"}, [_item("estilete")]), (set(), [_item("estilete", classe_nome="Artigos para escritório")])):
        saida = c.arrumar_plano(lidas, servem, itens, "transcon", 2027)
        quais = [106, 107, 109] + [308] * bool(servem)                    # a 308 é de outro assunto, e entra na pergunta quando o modelo diz que ela também serve
        assert _dita(saida) == (None, quais, [106, 107, 109, 308], False) and f"Esta secretaria tem {len(quais)} linhas" in saida[2]
    gravada = {"assunto": "plano", "item_id": None, "valor": saida[0], "opcoes": saida[1], "origem": saida[2], "confirmado": False, "usuario_id": 1, "gravado_em": "2027-01-04"}
    texto = c.no_formato([gravada], [])["linha_do_plano"]["texto"]
    assert "as linhas 106, 107 e 109, que podem servir para esta compra, e ainda não escolheu qual é" in texto
    html = tela_do_complemento.bloco_do_plano({"pedido": c.no_formato([gravada], []), "opcoes": {"plano": c._opcoes_da_tela(gravada)}})
    assert " checked" not in html and "Sugerida" not in html and all(f'value="{n}"' in html for n in (106, 107, 109)) and "R$ 15.000,00, para 15/03/2027" in html
    escolhida = c._linha(DO_ESCRITORIO[3], "transcon", 2027)                      # depois de escolhida, ela é a marcada, e aparece uma vez só
    html = tela_do_complemento.bloco_do_plano({"pedido": c.no_formato([{**gravada, "valor": escolhida, "confirmado": True}], []), "opcoes": {"plano": saida[1]}})
    assert html.count('value="107"') == 1 and 'value="107" checked' in html and html.count(" checked") == 1
    assert tela_do_complemento.do_formulario({"endereco": "Rua Dois, 225"})["plano"] == {"depois": True}      # quem não sabe qual é segue, e a linha fica por confirmar


def test_a_linha_com_o_nome_da_coisa_entra_na_pergunta():
    """Os carimbos da TransCon, compra 000079/2026: a IA dizia que só "artigos para escritório" servia, e o plano tem uma linha de carimbos."""
    linhas = [{**DO_ESCRITORIO[1], "numero": n, "classe": k} for n, k in ((115, "ARTIGOS PARA ESCRITÓRIO"), (458, "SERVIÇOS DE MANUFATURA DE FUNDIDOS, CARIMBOS, MOLDES"), (113, "MÁQUINAS PARA ESCRITÓRIO"))]
    do_modelo = lambda texto: c.arrumar_plano(linhas, {"ARTIGOS PARA ESCRITÓRIO"}, [_item(texto)], "transcon", 2027)
    assert _dita(do_modelo("carimbo automático com refil")) == (None, [115, 458], [115, 458, 113], False)
    assert _dita(do_modelo("estilete")) == (115, None, [458, 113], False)


def test_a_linha_de_outra_secretaria_aparece_com_aviso_e_nunca_em_primeiro():
    """Os enfeites de Natal de 2026: Serviços Urbanos comprou, e a previsão era da Comunicação. A página marcava "não está no plano" e escondia a linha."""
    valor, outras, origem = c.arrumar_plano([DO_BARCO[1]], {"EMBARCAÇÕES"}, [_item("barco")], "meio-ambiente", 2027)
    assert valor == {"a_escolher": [60], "de_outra": True, "ano": 2027} and outras[0]["de_outra"] is True and "marque que a compra não está no plano" in origem
    gravada = {"assunto": "plano", "item_id": None, "valor": valor, "opcoes": outras, "origem": origem, "confirmado": False, "usuario_id": 1, "gravado_em": "2027-01-04"}
    html = tela_do_complemento.bloco_do_plano({"pedido": c.no_formato([gravada], []), "opcoes": {"plano": outras}})
    assert " checked" not in html and html.index('value="fora"') < html.index('value="60"') and "Esta linha é de outra secretaria" in html
    assert c.texto_do_assunto("plano", outras[0]) == ("A compra está na linha 60 do plano anual de contratações de 2027, Embarcações, da defesa-civil. "
                                                      "Esta linha é de outra secretaria, e não da que faz este pedido.")
    assert "não achou" not in c.texto_do_assunto("plano", valor, None, False) and "Outra secretaria tem a linha 60" in c.texto_do_assunto("plano", valor, None, False)
    muitas = [{**DO_BARCO[1], "numero": n, "secretaria": f"s{n}", "secretaria_slug": f"s{n}", "valor": float(n)} for n in range(1, 6)]
    valor, _, origem = c.arrumar_plano(muitas, {"EMBARCAÇÕES"}, [_item("barco")], "meio-ambiente", 2027)
    assert valor["a_escolher"] == [5, 4, 3] and "5 outras secretarias têm, e as 3 de maior valor estão abaixo." in origem


@pytest.mark.parametrize("confirmado", [False, True])
def test_o_papel_diz_que_falta_o_plano_do_ano_da_compra(confirmado):
    """A agulha da Saúde de 31/12/2026: a tela avisava que o plano de 2027 não estava no sistema, e o papel só dizia "de 2026"."""
    da_linha = c.arrumar_plano([DO_BARCO[0]], {"AERONAVES TELEGUIADAS"}, [_item("drone")], "meio-ambiente", 2028)[0]
    fora = c.arrumar_plano([DO_BARCO[0]], set(), [_item("barco")], "meio-ambiente", 2028)[0]
    pergunta = c.arrumar_plano([DO_BARCO[1]], {"EMBARCAÇÕES"}, [_item("barco")], "meio-ambiente", 2028)[0]
    assert da_linha["numero"] == 491 and fora["fora_do_plano"] and pergunta["a_escolher"] == [60]
    for valor in (da_linha, fora, *([] if confirmado else [pergunta])):
        dito = c.texto_do_assunto("plano", valor, None, confirmado)
        assert "O plano de 2028 ainda não está no sistema" in dito and "de 2027" in dito, dito
    do_ano = c.arrumar_plano([DO_BARCO[0]], {"AERONAVES TELEGUIADAS"}, [_item("drone")], "meio-ambiente", 2027)[0]
    assert "ainda não está no sistema" not in c.texto_do_assunto("plano", do_ano, None, confirmado) + c.texto_do_assunto("plano", {"fora_do_plano": True}, None, confirmado)


def test_o_motivo_diz_so_o_que_o_pedido_disse_e_o_resto_e_pergunta():
    """Em 31/12/2026 o modelo escreveu "o reforço previsto no programa", que não existe, e "uma delas com acessibilidade" num pedido de duas."""
    itens = [_item("Locação de ambulância tipo A", 11, unidade="unidade"), _item("Locação de ambulância tipo A furgão com acessibilidade", 2, unidade="unidade")]
    valor, _, origem = c.sugerir_motivo(itens, {}, date(2027, 1, 4))
    assert valor["motivo"] == "A secretaria precisa de locação de ambulância tipo A (11 unidades) e locação de ambulância tipo A furgão com acessibilidade (2 unidades)."
    assert valor["falta_o_porque"] and "só o que está no pedido" in origem and "motivo" not in tela_do_complemento.MODELOS
    gravada = {"assunto": "motivo", "item_id": None, "valor": valor, "origem": origem, "confirmado": True, "usuario_id": 1, "gravado_em": "2027-01-04"}
    assert f"[FALTA: {c.O_PORQUE}]" in c.no_formato([gravada], [])["motivo"]["texto"]                    # confirmado sem o porquê, o papel mostra a falta
    pedido = {"pedido": {"motivo": {**valor, "origem": origem}}}
    assert "o que aconteceu para precisar agora?" in tela_do_complemento.bloco_do_motivo(pedido)
    conferido = lambda motivo: c._motivo_conferido({**valor, "motivo": motivo, "data": "2027-02-01"}, [], date(2027, 1, 4), itens)
    assert conferido(valor["motivo"].replace(".", "") + " ").get("falta_o_porque") and "falta_o_porque" not in conferido(valor["motivo"] + " O contrato acabou.")


@pytest.mark.parametrize(("texto", "falta"), [("freezer horizontal para guardar vacina", False), ("borracha para carimbo", True), ("filtro de ar para uso em espirômetro", True), ("mochila para qualquer escola", True)])
def test_o_item_que_ja_diz_para_que_serve_nao_tem_a_falta(texto, falta):
    assert bool(c.sugerir_motivo([_item(texto)], {}, date(2027, 1, 4))[0].get("falta_o_porque")) is falta


def _da_lei(acao, nome, ano=2026):
    return {"ano": ano, "unidade": "1131", "nome_da_unidade": "FMS", "funcional": "10.302.0017", "acao": acao, "nome_da_acao": nome, "natureza": "44905200", "fonte": "01500000", "valor": 1000}


def test_a_verba_que_saiu_da_lei_do_ano_nao_entra_na_lista():
    """A triagem auditiva da Saúde de 31/12/2026: a primeira era a ação 2075, de uma compra de 2024, e ela não está na lei de 2026."""
    antigas = c.com_peso("triagem auditiva", [_antiga(objeto="triagem auditiva", dotacoes=["1131.10.302.0017.2075.449052"])], date(2026, 12, 31))
    dotacoes, origem = c.sugerir_dotacao("triagem auditiva", antigas, [_da_lei("2112", "Atenção especializada")], 24, "material", "saude", 2027)
    assert [d["acao"] for d in dotacoes] == ["2112"] and origem.endswith(" A lei de 2027 ainda não está no sistema, e o código é o de 2026.")
    assert [d["acao"] for d in c.sugerir_dotacao("triagem auditiva", antigas, [], 24, "material", "saude", 2027)[0]] == ["2075"]      # sem lei no banco não há com o que conferir
    assert "ainda não está" not in c.sugerir_dotacao("triagem auditiva", antigas, [_da_lei("2112", "Atenção especializada", 2027)], 24, "material", "saude", 2027)[1]


def test_a_classe_do_catalogo_poe_a_linha_da_secretaria_na_frente_e_o_plano_do_ano_passado_e_dito():
    valor, _, origem = c.arrumar_plano([DO_BARCO[1], DO_BARCO[0]], set(), [_item("drone", classe_nome="Aeronaves teleguiadas")], "meio-ambiente", 2028)
    assert valor["numero"] == 491 and origem.endswith("O plano de 2028 ainda não está no sistema, e o que vale aqui é o de 2027.")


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
