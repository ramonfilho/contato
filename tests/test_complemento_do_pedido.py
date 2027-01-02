"""O complemento do pedido: a entrega, os tamanhos, o plano anual e a verba (contato/complemento_do_pedido.py e contato/passado_das_compras.py). Sem banco: as regras puras."""
from __future__ import annotations

import inspect
import re
from datetime import date
from decimal import Decimal

import pytest

from contato import complemento_do_pedido as c
from contato import (
    compra_em_andamento,
    falta_no_pedido,
    orcamento_da_prefeitura,
    passado_das_compras,
    tamanhos_de_compras,
    tela_da_compra,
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


@pytest.mark.parametrize("texto", ["Bolinha tênis de mesa", "BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA", "raquete de tênis de mesa", "mesa de tênis de mesa", "graxa para calçado",
                                   "tomate de tamanho uniforme", "luva de correr pvc 50 mm", "luva de conexão de PVC soldável, 25 mm", "luva de redução de ferro galvanizado",
                                   "luva de eletroduto de PVC, 3/4", "luva de eletroduto de engate rápido", "bota de unna", "camisa de cilindro do motor", "camisa de compressor",
                                   "SAIA DE PÁRA-CHOQUE, APLICAÇÃO: TOYOTA HILUX", "BOINA POLIMENTO, MATERIAL: ESPUMA", "SAPATILHA, MATERIAL: AÇO GALVANIZADO", "meia cana de gesso", "meia pérola 6 mm",
                                   "FARDAMENTO / ACESSÓRIO, TIPO: TARJETA , MATERIAL: TECIDO", "CAMISA EQUIPAMENTO GRÁFICO, MATERIAL: MOLETON", "boné de brim", "touca descartável",
                                   "COLETE IMOBILIZAÇÃO, MODELO: RESGATE TIPO KED"])
def test_o_que_nao_e_roupa_nem_calcado_nao_se_divide(texto):
    assert c.sugerir_variacao(_item(texto, 100)) is None and not tamanhos_de_compras.varia(texto)


@pytest.mark.parametrize("texto", ["camiseta de malha", "tênis escolar", "uniforme escolar camiseta", "aquisição de luva de procedimento", "bota de segurança", "kit uniforme calça",
                                   "GUARDA-PÓ, NOME: GUARDA - PÓ", "pijama cirúrgico", "toga de cetim preta", "beca infantil", "meia social", "MEIA VESTUÁRIO MASCULINO, MATERIAL: 100% POLIAMIDA , COR: PRETA",
                                   "saia executiva", "paletó masculino", "camisola hospitalar", "cueca infantil", "chuteira society", "meia cano longo"])
def test_a_roupa_e_o_calcado_seguem_divididos(texto):
    assert c.sugerir_variacao(_item(texto, 100))[0]["nome"] == "tamanho" and tamanhos_de_compras.varia(texto)


@pytest.mark.parametrize("texto", ["JALECO, MATERIAL: OXFORD , TAMANHO: MÉDIO", "luva de procedimento tamanho grande", "camiseta tam. extra grande", "FRALDA DESCARTÁVEL, TAMANHO: RN ATÉ 3,5 KG", "LUVA, TAMANHO: ÚNICO",
                                   "VESTIMENTA HOSPITALAR, TAMANHO: ADULTO MÉDIO (M)", "LUVA CIRÚRGICA, TAMANHO: Nº 7,50", "TÊNIS, TAMANHO: 37/38", "ROUPÃO BANHO, TAMANHO: MÉDIO LONGO", "CAMISETA, TAMANHO: 12 ANO", "luva térmica com punho longo, tamanho 8", "LUVA INFANTIL, TAMANHO: NÃO APLICÁVEL",
                                   "AVENTAL, TAMANHO: 70 CM X 70 CM", "AVENTAL, MATERIAL: LONA , COMPRIMENTO: 100 CM, LARGURA: 70 CM"])
def test_o_tamanho_escrito_por_extenso_e_lido(texto):
    """A tela oferecia P, M e G ao item que já dizia "tamanho: médio". Era quase todo o erro da medida de 01/01/2027."""
    assert c.sugerir_variacao(_item(texto, 100)) is None


@pytest.mark.parametrize("texto", ["CALÇA MASCULINA, TAMANHO: 38 A 58", "CAMISA UNIFORME, TAMANHO: P AO GG", "camiseta tamanho P, M e G", "camiseta nos tamanhos P, M, G e GG", "BOTA, TAMANHO: 34 A 45", "COLETE, TAMANHO: VARIADO",
                                   "BOINA, MATERIAL: LÃ , TAMANHO: 46 A 60", "CALÇA, TAMANHO: X E XG", "camisa com bolso bordado no tamanho 10 cm x 8 cm", "luva de látex, tamanho pequeno e médio"])
def test_quem_lista_varios_tamanhos_segue_dividido(texto):
    assert c.sugerir_variacao(_item(texto, 100))


@pytest.mark.parametrize("texto", ["CAMISA SOCIAL, TAMANHO: SOB MEDIDA", "blazer feminino sob medida"])
def test_a_peca_sob_medida_nao_se_divide(texto):
    """Em 106 compras publicadas de roupa e calçado sob medida, 7 listam quantas peças de cada tamanho."""
    assert c.sugerir_variacao(_item(texto, 100)) is None


@pytest.mark.parametrize("texto", ["TINTA PINCEL ATÔMICO, NOME: TINTA PINCEL ATÔMICO", "tinta para pincel atômico", "refil de tinta para pincel de quadro branco"])
def test_a_tinta_do_pincel_varia_na_cor(texto):
    valor, _, _ = c.sugerir_variacao(_item(texto, 100))
    assert valor["nome"] == "cor" and {"Azul", "Preta", "Vermelha"} <= {p["nome"] for p in valor["partes"]}


def test_a_cor_da_tinta_ja_dita_nao_se_divide():
    assert c.sugerir_variacao(_item("PINCEL ATÔMICO, TIPO PONTA: FELTRO , COR TINTA: PRATA")) is None and c.sugerir_variacao(_item("tinta azul para pincel atômico")) is None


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
    assert c.para_o_documento({**dict.fromkeys(("entrega", "linha_do_plano", "dotacao")), **pedido}) == [], "a sugestão em que ninguém mexeu não sai no papel"


def test_toda_divisao_do_arquivo_tem_as_compras_de_onde_saiu():
    """A divisão de 15, 35, 35 e 15 foi inventada. Nenhuma volta sem a conta das compras reais, e nenhuma mora no código."""
    for chave, um in tamanhos_de_compras.medidos().items():
        assert um["contratos"] and um["pecas"] == sum(um["partes"].values()) or um["compras"] >= 10 and len(um["exemplos"]) == 3, chave
    assert "partes = {" not in inspect.getsource(tamanhos_de_compras) + inspect.getsource(c)


def test_a_soma_errada_e_recusada_com_os_dois_numeros():
    with pytest.raises(c.ComplementoInvalido, match="deu 10, e o pedido é de 40"):
        c._variacao_conferida({"texto": "camiseta", "quantidade": Decimal(40)}, {"nome": "tamanho", "partes": [{"nome": "P", "quantidade": "10"}]})


def test_a_pergunta_da_dotacao_diz_o_numero_e_nao_o_codigo():
    opcoes = [{"codigo": "1123.12.361.0004.2062.339030", "acao": "2062", "nome_da_acao": "Merenda", "natureza": "material de consumo"}]
    antigas = [{"objeto": "café torrado", "dotacoes": ["1123.12.361.0004.2062.33903000.01500000", "1123.12.361.0004.9999.33903000"]}, {"objeto": "obra", "dotacoes": []}]
    texto = c.pergunta_da_dotacao("café", opcoes, antigas, "Secretaria Municipal de Educação")["texto"]
    assert "1. Merenda | material de consumo" in texto and "- café torrado => 1\n" in texto and "1123" not in texto and "obra" not in texto


def test_o_modelo_recebe_o_que_a_anthropic_aceita(monkeypatch):
    """O Sonnet 5.6 devolve erro 400 quando o pedido desliga o pensamento, e a página ficaria sem a resposta dele."""
    from contato import juiz_da_base_de_leitura as juiz
    from contato import tela_do_piloto as tela
    pedidos = []
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/x")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _nome: "k")
    monkeypatch.setattr(juiz, "chamar", lambda _chave, pedido, tempo: pedidos.append(pedido) or {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "ASSUNTOS: 1"}],
                                                                                                "usage": {"input_tokens": 3000, "output_tokens": 100}})
    monkeypatch.setitem(tela_do_complemento.MODELOS, "outra", "claude-sonnet-5-6")
    perguntas = {k: {"sistema": "s", "texto": "t", "modelo": m} for k, m in tela_do_complemento.MODELOS.items()}
    assert tela.perguntar_ao_modelo(perguntas, falhas := {}) == dict.fromkeys(tela_do_complemento.MODELOS, "ASSUNTOS: 1")
    assert falhas == {} and {p["model"] for p in pedidos} == set(tela_do_complemento.MODELOS.values())
    assert all("thinking" not in p and "temperature" not in p and p["max_tokens"] >= 1000 for p in pedidos)
    assert tela.custo_da_resposta("claude-sonnet-5-6", {"input_tokens": 3000, "output_tokens": 100}) == pytest.approx(0.007)


@pytest.mark.parametrize(("erro", "motivo", "detalhe"), [
    ("HTTP 429 rate_limit_error: x", "muitas pessoas usaram o sistema no mesmo minuto", " (HTTP 429)"), ("TimeoutError", "a IA passou de 20 segundos sem responder", ""),
    ("HTTP 529 overloaded_error: x", "o serviço de IA está fora do ar", " (HTTP 529)"), ("HTTP 400 invalid_request_error: credit balance", "o serviço de IA está fora do ar", " (HTTP 400)"),
    ("sem a chave: x", "o serviço de IA está fora do ar", " (sem a chave)"), ("ConnectionError", "o serviço de IA está fora do ar", " (a chamada falhou)"),
    ("", "o serviço de IA está fora do ar", " (a resposta veio sem a ordem das verbas)")])
def test_o_porque_da_falha_da_ia_sai_em_palavras_de_quem_le(erro, motivo, detalhe):
    from contato import tela_do_piloto
    assert tela_do_complemento.porque_da_falha(erro) == (motivo, motivo + detalhe) and tela_do_piloto.TEMPO_DO_COMPLEMENTO_S == 20, "o aviso diz 20 segundos"


def test_a_falha_da_chamada_chega_a_tela_com_o_tempo_que_a_ia_pediu(monkeypatch):
    from contato import juiz_da_base_de_leitura as juiz
    from contato import tela_do_piloto as tela
    monkeypatch.delenv(juiz.VARIAVEL_DO_PARAMETRO, raising=False)
    assert tela.perguntar_ao_modelo({"dotacao": {}}, falhas := {}) == {} and falhas["dotacao"]["erro"].startswith("sem a chave")
    erro = juiz.ErroDoJuiz("HTTP 429 rate_limit_error: x")
    erro.espera_s = 45
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/x")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _nome: "k")
    monkeypatch.setattr(juiz, "chamar", lambda *_a, **_k: (_ for _ in ()).throw(erro))
    assert tela.perguntar_ao_modelo({"dotacao": {"sistema": "s", "texto": "t", "modelo": "claude-sonnet-5-6"}}, falhas := {}) == {}
    assert falhas == {"dotacao": {"erro": "HTTP 429 rate_limit_error: x", "espera_s": 45}}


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
                                              "v7q1": "", "plano": "207", "dotacao": "registro"})
    assert lido["variacoes"] == [{"item_id": 7, "nome": "tamanho", "partes": [{"nome": "P", "quantidade": "10"}, {"nome": "M", "quantidade": ""}]}]
    assert lido["plano"] == {"no_plano": True} and lido["dotacao"] == {"registro_de_precos": True} and lido["entrega"]["prazo_uteis"] is False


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


def test_a_frase_diz_que_e_sugestao_ate_alguem_confirmar():
    dotacao = {"codigo": "1131.10.301.0016.2110.44905200", "nome_da_acao": "Limpeza da represa", "natureza": "equipamento"}
    antes, depois = (c.texto_do_assunto("dotacao", dotacao, None, confirmado) for confirmado in (False, True))
    assert "a secretaria ainda não confirmou" in antes.lower() and "não confirmou" not in depois and "a confirmar pela CCOAF" not in antes
    assert depois.endswith("a confirmar pela CCOAF antes da reserva.")


def test_o_plano_anual_e_so_o_sim_ou_o_nao_da_pessoa():
    assert c._plano_conferido({"no_plano": True}) == c._plano_conferido({"numero": "7"}) == {"no_plano": True} and c._plano_conferido({"fora_do_plano": True}) == {"fora_do_plano": True}
    with pytest.raises(c.ComplementoInvalido, match="diga se a compra está no plano anual"):
        c._plano_conferido({})
    dito = lambda valor, confirmado=True: c.texto_do_assunto("plano", valor, None, confirmado)          # noqa: E731
    assert dito({"no_plano": True}) == dito({"ano": 2026, "numero": 7, "classe": "CAFÉ"}) == "Esta compra está no plano anual de contratações."          # a linha gravada antes de 31/12/2026 não volta ao papel
    assert "aprovação do secretário de Planejamento (Decreto Municipal 1.316/2024, artigos 13 e 14)" in dito({"fora_do_plano": True})
    motivo = {"assunto": "motivo", "item_id": None, "valor": c.sugerir_motivo("Secretaria Municipal de Saúde", [_item("papel")], date(2027, 1, 4))[0], "origem": "x", "confirmado": True, "usuario_id": 1, "gravado_em": "2027-01-04"}
    no_papel = c.para_o_documento(c.no_formato([motivo], []))
    assert no_papel[-1]["texto"] == "A secretaria ainda não disse se esta compra está no plano anual de contratações. [FALTA: dizer se a compra está no plano anual]"


def test_o_ano_do_plano_e_o_da_assinatura():
    assert [c.ano_da_compra(d) for d in (date(2026, 9, 1), date(2026, 12, 27), date(2027, 1, 4))] == [2026, 2027, 2027]


def test_o_objeto_comprido_vai_ao_modelo_cortado_com_o_nome_e_a_classe():
    from contato import complemento_do_pedido
    praxe = "Registro de preços para futura e eventual aquisição de ração para cães e gatos do canil municipal "
    um = complemento_do_pedido.texto_para_o_modelo([{"texto": praxe + "conforme as condições do edital " * 200, "descricao": None, "classe_nome": "ALIMENTOS PARA ANIMAIS"}])
    assert um.startswith("ração para cães e gatos") and um.endswith("ALIMENTOS PARA ANIMAIS") and len(um) <= complemento_do_pedido.LETRAS_DO_PEDIDO + 30
    muitos = [{"texto": f"item{n} " + "descrição longa " * 90, "descricao": None, "classe_nome": f"CLASSE {n}", "quantidade": "1"} for n in range(12)]
    dito = complemento_do_pedido.texto_para_o_modelo(muitos)
    assert all(f"item{n} " in dito and f"CLASSE {n}" in dito for n in range(8)) and dito.endswith("E mais 4 itens") and len(dito) < 700


# ---- o motivo é um clique, e o programa escreve a frase com o que o sistema já sabe (01/01/2027)

HOJE, ESPORTES = date(2027, 1, 4), "Secretaria Municipal de Esporte, Lazer e Juventude"
BOLINHA = [_item("Bolinha de tênis de mesa", 100, unidade="unidade")]
AMBULANCIAS = [_item("Locação de ambulância tipo A", 11, unidade="unidade", tipo="servico"), _item("Locação de ambulância tipo A furgão com acessibilidade", 2, unidade="unidade", tipo="servico")]


def _dito(itens, **mais):
    return c._motivo_conferido({"data": "2027-03-01", **mais}, [], HOJE, itens, ESPORTES)


@pytest.mark.parametrize(("aconteceu", "frase"), [
    ("acabou", "precisa repor 100 unidades de bolinha de tênis de mesa, porque o estoque acabou."), ("quebrou", "precisa de 100 unidades de bolinha de tênis de mesa, porque o que estava em uso quebrou."),
    ("contrato", "precisa de 100 unidades de bolinha de tênis de mesa, porque o contrato atual vence."), ("justica", "precisa de 100 unidades de bolinha de tênis de mesa para cumprir uma ordem da Justiça."),
    ("nova", "precisa de 100 unidades de bolinha de tênis de mesa para uma atividade nova.")])
def test_o_clique_sozinho_escreve_a_frase_e_cala_o_aviso(aconteceu, frase):
    valor = _dito(BOLINHA, aconteceu=aconteceu)
    assert valor["motivo"] == f"A {ESPORTES} {frase}" and "falta_o_porque" not in valor and "FALTA" not in c.texto_do_assunto("motivo", valor)
    assert valor["motivo"] == c.frases_prontas(ESPORTES, BOLINHA)[aconteceu] and set(c.ACONTECEU) == {"acabou", "quebrou", "contrato", "justica", "nova", "outro"}


def test_a_frase_so_diz_o_que_o_pedido_disse():
    """Em 31/12/2026 o modelo escreveu uma ambulância onde o pedido tinha duas. Serviço não fica em estoque, e a sigla não vira minúscula."""
    assert c.frase_do_motivo("Chefia de Gabinete", AMBULANCIAS, "acabou") == ("A Chefia de Gabinete precisa de 11 unidades de locação de ambulância tipo A e 2 unidades de locação de ambulância tipo A furgão com "
                                                                              "acessibilidade, porque o serviço que havia acabou.")
    dito = lambda *itens: c.frase_do_motivo("Gabinete do Prefeito", [_item(t, q, unidade=u) for t, q, u in itens], "nova")          # noqa: E731
    assert dito(("TNT branco", 20, "rolo")) == "O Gabinete do Prefeito precisa de 20 rolos de TNT branco para uma atividade nova."
    assert "1 unidade de bolinha tenis de mesa oficial" in dito(("BOLINHA TENIS DE MESA OFICIAL", 1, "unidade")), "o catálogo escreve em maiúsculas, e a frase não"
    assert dito(*[("lápis", 2, "caixa")] * 5).endswith("2 caixas de lápis e mais 1 item para uma atividade nova.") and " e mais 2 itens" in dito(*[("lápis", 2, "caixa")] * 6)


def test_sem_o_clique_a_falta_aparece():
    valor, _, _ = c.sugerir_motivo(ESPORTES, BOLINHA, HOJE)
    assert valor["motivo"] == f"A {ESPORTES} precisa de 100 unidades de bolinha de tênis de mesa." and valor["falta_o_porque"] == c.O_PORQUE
    assert f"[FALTA: {c.O_PORQUE}]" in c.texto_do_assunto("motivo", valor) and _dito(BOLINHA)["falta_o_porque"] == _dito(BOLINHA, motivo=valor["motivo"])["falta_o_porque"] == c.O_PORQUE


@pytest.mark.parametrize("linha", ["", "ok", "ok ok ok"])
def test_so_outro_motivo_pede_uma_linha(linha):
    valor = _dito(BOLINHA, aconteceu="outro", outro=linha)
    assert valor["falta_o_porque"] == "qual é o motivo" and "ok" not in valor["motivo"] and "[FALTA: qual é o motivo]" in c.texto_do_assunto("motivo", valor)
    certo = _dito(BOLINHA, aconteceu="outro", outro=" torneio das  escolas em maio. ")
    assert certo["motivo"].endswith("de mesa. O motivo: torneio das escolas em maio.") and "falta_o_porque" not in certo


def test_a_frase_que_a_pessoa_mudou_vale_como_ela_deixou():
    dela, prontas = "A escola de esportes ficou sem bolinhas depois do torneio.", c.frases_prontas(ESPORTES, BOLINHA)
    assert _dito(BOLINHA, aconteceu="acabou", motivo=dela)["motivo"] == dela
    assert _dito(BOLINHA, aconteceu="quebrou", motivo=prontas["acabou"])["motivo"] == prontas["quebrou"], "sem JavaScript, o clique trocado chega com a frase do anterior"
    assert _dito(BOLINHA, aconteceu="quebrou", motivo="")["motivo"] == prontas["quebrou"]
    with pytest.raises(c.ComplementoInvalido, match="numa frase"):
        _dito(BOLINHA, aconteceu="acabou", motivo="ok")
    with pytest.raises(c.ComplementoInvalido, match="escolha o que aconteceu"):
        _dito(BOLINHA, aconteceu="sumiu")
    for campo, teto in (("outro", "300"), ("motivo", "1.000")):
        with pytest.raises(c.ComplementoInvalido, match=f"até {teto} letras"):
            _dito(BOLINHA, aconteceu="outro", **{campo: "aula " * 250})


def _na_pagina(itens, valor):
    return {"pedido": {"motivo": {"origem": "", "confirmado": False, **valor}}, "itens": itens, "outros_pedidos": [], "secretaria": ESPORTES}


def test_o_pedido_de_antes_segue_com_o_texto_dele():
    """O pedido gravado até 31/12/2026 tem o texto inteiro, a prioridade, a ligação e a falta como sim ou não."""
    so_o_pedido = "A secretaria precisa de bolinha de tênis de mesa (100 unidades)."
    de_antes = {"motivo": so_o_pedido + " O contrato antigo acabou.", "data": "2027-03-01", "prioridade": "alta", "vinculo": "P-7"}
    assert c.texto_do_assunto("motivo", de_antes) == de_antes["motivo"] + " A contratação precisa estar pronta até 01/03/2027."
    bloco = tela_do_complemento.bloco_do_motivo(_na_pagina(BOLINHA, de_antes))
    assert f">{de_antes['motivo']}</textarea>" in bloco and "data-a-frase>" in bloco and falta_no_pedido.falta_no_assunto("motivo", de_antes, True) == []
    assert _dito(BOLINHA, motivo=de_antes["motivo"])["motivo"] == de_antes["motivo"] and "falta_o_porque" not in _dito(BOLINHA, motivo=de_antes["motivo"])
    sem_motivo = {**de_antes, "motivo": so_o_pedido, "falta_o_porque": True}
    bloco = tela_do_complemento.bloco_do_motivo(_na_pagina(BOLINHA, sem_motivo))
    assert f"[FALTA: {c.O_PORQUE}]" in c.texto_do_assunto("motivo", sem_motivo) and "data-a-frase hidden" in bloco and "></textarea>" in bloco and " checked" not in bloco
    # o campo vazio conta como falta, e quem avança sem ele o vê em vermelho
    assert falta_no_pedido.falta_no_assunto("motivo", sem_motivo, True) == ["motivo"] and 'class="obrigatorio sem-preencher" data-obrigatorio="motivo"' in tela_do_complemento.bloco_do_motivo(_na_pagina(BOLINHA, sem_motivo), faltam=["motivo"])


def test_a_prioridade_e_a_ligacao_voltam_com_uma_troca(monkeypatch):
    valor = {**_dito(BOLINHA, aconteceu="acabou"), "prioridade": "alta", "vinculo": ""}
    pagina = _na_pagina(BOLINHA, valor)
    sem, sem_papel = tela_do_complemento.bloco_do_motivo(pagina), c.texto_do_assunto("motivo", valor)
    monkeypatch.setattr(c, "PARA_O_GOVPLAN", True)
    com, com_papel = tela_do_complemento.bloco_do_motivo(pagina), c.texto_do_assunto("motivo", valor)
    for nome in ('name="prioridade"', 'name="vinculo"'):
        assert nome not in sem and nome in com
    assert "prioridade" not in sem_papel and "A prioridade é alta." in com_papel and "não depende de outro pedido" in com_papel
    with pytest.raises(c.ComplementoInvalido):
        _dito(BOLINHA, aconteceu="acabou")          # ligada, a prioridade volta a ser exigida


def test_varias_entregas_pedem_o_intervalo_e_uma_so_nao():
    entrega = {"endereco": "Rua Dois, 225", "prazo_dias": "10", "prazo_uteis": False}
    assert c._entrega_conferida({**entrega, "partes": "1"})["cada_dias"] is None
    with pytest.raises(c.ComplementoInvalido, match="de quanto em quanto tempo"):
        c._entrega_conferida({**entrega, "partes": "2"})
    assert c._entrega_conferida({**entrega, "partes": "2", "cada_dias": "30"})["cada_dias"] == 30
    assert [tela_do_complemento.do_formulario({"prazo_uteis": v})["entrega"]["prazo_uteis"] for v in ("0", "1")] == [False, True]


def test_a_divisao_errada_de_antes_some_e_a_que_a_pessoa_confirmou_fica():
    def lidas(confirmado):
        g = {"assunto": "variacao", "item_id": 1, "valor": {"nome": "tamanho", "partes": [{"nome": "38", "quantidade": "100"}]}, "origem": "", "confirmado": confirmado, "usuario_id": 1, "gravado_em": "2026-12-31"}
        return c.no_formato([g], [{**BOLINHA[0], "id": 1}])["variacoes"]
    assert lidas(False) == [] and len(lidas(True)) == 1


def test_o_titulo_cortado_ainda_diz_que_ha_outros_itens():
    comprido = "BOLINHA TENIS DE MESA OFICIAL 40 MM TRES ESTRELAS BRANCA PARA CAMPEONATO"
    curto = tela_da_compra.nome_curto(comprido + " e mais 1")
    assert curto.endswith("… e mais 1") and len(curto) <= 60 and tela_da_compra.nome_curto("papel e mais 1") == "papel e mais 1"
    assert tela_da_compra.nome_curto(comprido).endswith("…")


def test_nenhuma_pergunta_ao_modelo_fala_do_motivo_nem_do_plano():
    assert set(tela_do_complemento.MODELOS) == {"dotacao"} and not [n for n in dir(c) if n.startswith("SISTEMA_") and n != "SISTEMA_DA_DOTACAO"]


# ---- a primeira verba vem com três opções, todas da lei do orçamento

def _da_lei(acao, nome, natureza="33903000", unidade="1131", fonte="01500000"):
    return {"ano": 2026, "ordem": 1, "unidade": unidade, "nome_da_unidade": "Fundo", "funcional": "10.301.0016", "acao": acao, "nome_da_acao": nome, "natureza": natureza, "fonte": fonte, "valor": 1000}


def test_a_verba_que_saiu_da_lei_nao_e_sugerida_nem_a_da_folha_de_pagamento():
    lei = [_da_lei("2110", "Triagem auditiva"), _da_lei("2111", "Vigilância"), _da_lei("2112", "Pagamento de Pessoal Triagem"), _da_lei("2113", "Triagem", "33903600")]
    antigas = c.com_peso("triagem auditiva", [_antiga(objeto="triagem auditiva", dotacoes=["1131.10.301.0016.2075.33903000", "1131.10.301.0016.2111.33903000"])], date(2026, 12, 31))
    ditas, origem = c.sugerir_dotacao("triagem auditiva", antigas, lei, 9, None, "saude")
    assert [d["acao"] for d in ditas] == ["2111", "2110"] and "208/2026" in origem
    assert ditas[0]["codigo"] == "1131.10.301.0016.2111.33903000" and ditas[0]["fonte"] == "01500000"


def test_a_pagina_traz_tres_opcoes_a_busca_e_as_acrescentadas():
    tres = [c.da_lei(_da_lei(a, n)) for a, n in (("2110", "Triagem"), ("2111", "Vigilância"), ("2112", "Farmácia"))]
    lei = [[c.verba_da_compra.escrito(d), d["nome_da_acao"], d["natureza"], d["unidade"]] for d in tres]
    pagina = {"pedido": {"dotacao": {**tres[0], "verbas": c.verba_da_compra.lista(tres[0]), "origem": "x", "confirmado": False}}, "opcoes": {"dotacao": tres[1:]}, "lei": lei, "ano_da_lei": 2026, "ano_da_compra": 2027}
    html = tela_do_complemento.bloco_da_dotacao(pagina)
    assert html.count('name="dotacao" type="radio" value="1131.') == 3 and html.count(" checked") == 1 and f'value="{lei[0][0]}" checked' in html
    assert "Acrescentar outra verba" in html and "A lei do orçamento de 2027 ainda não está no sistema, e os códigos são os de 2026." in html
    assert tela_do_complemento.da_verba({"dotacao": lei[0][0], "dotacao_mais": ""}) == {"codigos": [lei[0][0]]}, "quem usa uma só não clica em nada"
    duas = tela_do_complemento.bloco_da_dotacao({**pagina, "enviado": {"dotacao": lei[1][0], "dotacao_mais": f"{lei[0][0]}|{lei[1][0]}|1131.10.301.0016.2999.33903000"}})
    assert re.findall(r'data-verba="([\d.~]+)"', duas.split("<template")[0]) == [lei[0][0], "1131.10.301.0016.2999.33903000~"] and f'value="{lei[1][0]}" checked' in duas
    assert tela_do_complemento.da_verba({"dotacao": "registro", "dotacao_mais": lei[0][0]}) == {"registro_de_precos": True}
    vazia = tela_do_complemento.bloco_da_dotacao({"pedido": {"dotacao": {"codigo": "", "verbas": [], "origem": "Procure."}}, "opcoes": {}, "lei": []})
    assert 'value="outra" checked' in vazia and "Sugestão" not in vazia
