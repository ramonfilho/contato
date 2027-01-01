"""A pergunta da medida que falta no pedido (contato/medida_que_falta.py), sem chamar modelo nenhum."""
import re

import pytest

from contato import escolha_do_item as escolha
from contato import item_ja_escolhido as guardado
from contato import juiz_da_base_de_leitura as juiz
from contato import medida_que_falta as medida
from contato import respostas_guardadas
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from tests.test_pedido_pelo_catalogo import CHAVES, con, envia, fonte, pedido, sessao_de, tratar  # noqa: F401


def item(codigo, descricao, **mais):
    return {"tipo": "material", "codigo": codigo, "descricao": descricao, **mais}


FORNO_110 = item(11, "FORNO MICROONDAS, MATERIAL: AÇO , CAPACIDADE: 32 L, VOLTAGEM: 110 V, COR: BRANCA")
FORNO_220 = item(12, "FORNO MICROONDAS, CAPACIDADE: 32 L, POTÊNCIA: 900 W, VOLTAGEM: 220 V, CARACTERÍSTICAS ADICIONAIS: ALARME SONORO")
PROTESE = "IMPLANTE CIRÚRGICO, MATERIAL: SILICONE , APLICAÇÃO: PRÓTESE TRAQUEOESOFÁGICA , TAMANHO: {} , USO: KIT"


def dois(rotulo, um, outro, nome="COISA"):
    return [item(1, f"{nome}, {rotulo}: {um} , COR: AZUL"), item(2, f"{nome}, {rotulo}: {outro} , COR: AZUL")]


@pytest.mark.parametrize("texto,itens,rotulo", [
    ("forno micro-ondas 32 litros", [FORNO_110, FORNO_220], "VOLTAGEM"),
    ("kit troca prótese fonatória Provox Vega", [item(1, PROTESE.format("8 MM")), item(2, PROTESE.format("10 MM"))], "TAMANHO"),
    ("pincel de cabo longo, 24,6cm, pra desenho", dois("TAMANHO", "03", "12"), "TAMANHO"),      # os 24,6 cm são do cabo
    ("grampo p/ raio x", dois("TAMANHO", "26", "W8A"), "TAMANHO"),                              # "p/" é para, e não o tamanho P
    ("azeitona inteira", dois("TAMANHO", "GRANDE", "MÉDIA"), "TAMANHO"), ("switch gerenciável", dois("QUANTIDADE PORTAS", "24 UN", "8 UN"), "QUANTIDADE PORTAS"),
    ("dipirona comprimido", dois("DOSAGEM", "500 MG", "1 G"), "DOSAGEM")])
def test_a_medida_em_que_os_escolhidos_diferem_vira_pergunta(texto, itens, rotulo):
    assert medida.rotulo(texto, itens) == rotulo


@pytest.mark.parametrize("texto,itens", [
    ("forno micro-ondas 32 litros 220v", [FORNO_110, FORNO_220]), ("forno micro-ondas bivolt", [FORNO_110, FORNO_220]), ("sonda de 6 mm", dois("TAMANHO", "8 MM", "6 MM")),
    ("escova de aço de 3 pol", dois("DIÂMETRO", "60 MM", "100 MM")),                            # a medida dita vale mesmo quando nenhum dos dois a tem
    ("fralda geriátrica G", dois("TAMANHO", "GRANDE", "MÉDIO")), ("luva tamanho 8", dois("TAMANHO", "7", "8")), ("marmitex nº 8", dois("TAMANHO", "8", "9")),
    ("switch de 24 portas", dois("QUANTIDADE PORTAS", "24 UN", "8 UN")), ("ar condicionado 18.000 btus", dois("CAPACIDADE", "18.000 BTU/H", "12.000 BTU/H")),
    ("dipirona 500mg", dois("DOSAGEM", "500 MG", "1 G")),
    ("placa de 20 x 20 cm", [item(1, "PLACA, COMPRIMENTO: 20 CM, LARGURA: 20 CM"), item(2, "PLACA, COMPRIMENTO: 30 CM, LARGURA: 20 CM")]),      # o 20 é das duas
    ("pneu 175/70 R13", dois("LARGURA", "175 MM", "185 MM")), ("pedra brita 1", dois("TAMANHO", "BRITA 1", "BRITA 2")), ("livro de ponto 100 fls", dois("QUANTIDADE FOLHAS", "160", "100"))])
def test_a_medida_que_esta_no_pedido_nunca_vira_pergunta(texto, itens):
    assert medida.rotulo(texto, itens) == ""


@pytest.mark.parametrize("itens", [
    dois("COMPRIMENTO", "300 MM", "30 CM"), dois("LARGURA", "11,9 MM", "12 MM"), dois("TAMANHO", "CERCA DE 6 MM", "6 MM"), dois("CAPACIDADE", "18.000 BTU", "18.000 BTU/H"),
    dois("QUANTIDADE PASSAGEIRO", "MÍNIMO 5", "5"), dois("POTÊNCIA MOTOR", "86 CV", "160 CV"), dois("DOSAGEM MÍNIMA EXTRATO ETÉREO", "8 PER", "10 PER"), dois("COR DO FIO", "2", "3"),
    dois("TAMANHO", "SOB MEDIDA", "ÚNICO"),
    [FORNO_110], [{"tipo": "servico", "codigo": 1, "descricao": "LIMPEZA"}, {"tipo": "servico", "codigo": 2, "descricao": "LIMPEZA PREDIAL"}]])
def test_a_mesma_medida_escrita_de_outro_jeito_e_o_que_nao_e_medida_nao_perguntam(itens):
    assert medida.rotulo("uma coisa qualquer", itens) == ""


def test_fica_um_item_por_medida_o_mais_parecido_e_do_mesmo_uso_em_ordem():
    lidos = [item(1, PROTESE.format("8 MM")), item(2, PROTESE.format("10 MM"))]
    irmaos = [item(3, PROTESE.format("CERCA DE 6 MM"), orgaos=1), item(4, PROTESE.format("6 MM"), orgaos=9), item(5, PROTESE.format("4,5 MM")), item(1, PROTESE.format("8 MM")),
              item(6, "IMPLANTE CIRÚRGICO, MATERIAL: SILICONE , APLICAÇÃO: MAMÁRIO , TAMANHO: 12 MM, USO: KIT")]
    saida = medida.uma_de_cada("kit de prótese fonatória", "TAMANHO", lidos, irmaos)
    assert [(i["codigo"], medida.valor(i, "TAMANHO")) for i in saida] == [(5, "4,5 mm"), (4, "6 mm"), (1, "8 mm"), (2, "10 mm")]
    assert [i["codigo"] for i in medida.uma_de_cada("kit de prótese", "TAMANHO", lidos, [])] == [1, 2] and medida.uma_de_cada("kit", "TAMANHO", lidos[:1], []) == []


def test_o_irmao_mantem_o_que_o_pedido_diz():
    de_20 = item(13, FORNO_110["descricao"].replace("32 L", "20 L").replace("110 V", "127 V"))
    assert [i["codigo"] for i in medida.uma_de_cada("forno micro-ondas 32 litros", "VOLTAGEM", [FORNO_110, FORNO_220], [de_20])] == [11, 12]
    assert [i["codigo"] for i in medida.uma_de_cada("forno micro-ondas", "VOLTAGEM", [FORNO_110, FORNO_220], [de_20])] == [11, 13, 12]


def test_com_medidas_demais_ficam_as_escolhidas_e_as_mais_compradas():
    lidos = [item(1, "LUVA, TAMANHO: 8 MM"), item(2, "LUVA, TAMANHO: 20 MM")]
    saida = medida.uma_de_cada("luva", "TAMANHO", lidos, [item(n, f"LUVA, TAMANHO: {n} MM", orgaos=n % 7) for n in range(30, 60)])
    assert len(saida) == medida.MAXIMO and {1, 2} <= {i["codigo"] for i in saida} and all(i["orgaos"] >= 5 for i in saida[2:])


@pytest.mark.parametrize("rotulo,pergunta", [("TAMANHO", "Qual o tamanho?"), ("VOLTAGEM", "Qual a voltagem?"), ("TENSÃO ALIMENTAÇÃO", "Qual a voltagem?"), ("DIÂMETRO INTERNO", "Qual o diâmetro interno?"),
                                             ("QUANTIDADE PORTAS", "Qual a quantidade de portas?"), ("QUANTIDADE DE FOLHAS", "Qual a quantidade de folhas?"), ("ESPESSURA TAMPO", "Qual a espessura?")])
def test_a_pergunta_e_curta(rotulo, pergunta):
    assert medida.pergunta(rotulo) == pergunta


@pytest.mark.parametrize("valor,dito", [("CERCA DE 6 MM", "6 mm"), ("110 V", "110 V"), ("110 / 220 V", "bivolt"), ("24 UN", "24"), ("G", "G"), ("GRANDE", "grande"), ("W8A", "W8A"), ("14A", "14A"),
                                        ("32 L", "32 L"), ("ATÉ 150KG", "até 150 kg"), ("1/2 POL", "1/2 pol"), ("BRITA 1", "brita 1")])
def test_a_medida_sai_como_a_pessoa_escreve(valor, dito):
    assert medida.valor(item(1, f"COISA, VOLTAGEM: {valor}"), "VOLTAGEM") == dito


FORNO_BIVOLT = item(13, FORNO_110["descricao"].replace("110 V", "110 / 220 V"))


def test_a_pergunta_so_toma_o_lugar_das_tres_quando_mostra_tres_medidas_com_elas_dentro():
    tres, do_catalogo = [FORNO_110, FORNO_220, FORNO_BIVOLT], lambda rotulo, codigos: [FORNO_110, FORNO_BIVOLT, FORNO_220] if (rotulo, codigos) == ("VOLTAGEM", [11, 12, 13]) else []
    assert escolha.pergunta_da_medida("forno micro-ondas", tres, do_catalogo) == {"rotulo": "VOLTAGEM", "itens": [FORNO_110, FORNO_BIVOLT, FORNO_220]}

    def falha(*_):
        raise TimeoutError
    for texto, itens, medidas in (("forno 110v", tres, do_catalogo), ("forno", tres, None), ("forno", tres, falha), ("forno", tres, lambda *_: [FORNO_110, FORNO_220]),
                                  ("forno", tres[:2], lambda *_: tres[:2]), ("forno", [*tres[:2], item(9, "ESTUFA, VOLTAGEM: 110 V")], do_catalogo)):
        assert escolha.pergunta_da_medida(texto, itens, medidas) is None


def _tijolo(codigo, comprimento, furos):
    return item(codigo, f"TIJOLO, MATERIAL: CERÂMICA , COMPRIMENTO: {comprimento} CM, LARGURA: 20 CM, ESPESSURA: 8 CM, QUANTIDADE FUROS: {furos} UN")


def test_a_resposta_que_contraria_o_pedido_sai_da_pergunta():
    """31/12/2026: em "tijolo cerâmico 8 furos", o botão "9 cm" levava a um tijolo de 6 furos."""
    tres, de_6 = [_tijolo(1, 20, 8), _tijolo(2, 19, 8), _tijolo(3, 18, 8)], _tijolo(4, 9, 6)
    pergunta = lambda opcoes, itens: escolha.pergunta_da_medida("tijolo cerâmico 8 furos", opcoes, lambda *_: itens)  # noqa: E731
    assert pergunta(tres, [de_6, *tres[::-1]]) == {"rotulo": "COMPRIMENTO", "itens": tres[::-1]}
    assert pergunta([tres[0], de_6], [de_6, tres[0]]) is None and pergunta([*tres[:2], de_6], [de_6, *tres[1::-1]]) is None      # sobra pouco para perguntar, e ficam as opções com o texto inteiro


def test_o_banco_demorado_na_medida_nao_passa_do_prazo_e_ficam_as_tres():
    import time
    comeco = time.perf_counter()
    dado = {"content": [{"type": "text", "text": "1, 2, 40"}], "usage": {}, "stop_reason": "end_turn"}
    saida = escolha.escolher("forno", lambda _: [{**i, "orgaos": 0, "exemplo": ""} for i in (FORNO_110, FORNO_220, FORNO_BIVOLT)], "chave", lambda *_, **__: dado, prazo_s=.4,
                             medidas=lambda *_: time.sleep(1.5))
    assert time.perf_counter() - comeco < 1 and saida["medida"] is None and saida["duvidou"] and [i["codigo"] for i in saida["a_vista"]] == [11, 12, 13]


@pytest.fixture
def fornos(con):  # noqa: F811
    for i in (FORNO_110, FORNO_220, FORNO_BIVOLT):
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, pdm_codigo, pdm_nome, situacao, incluido_em) "
                    "VALUES ('material', %s, %s, 73, 'COZINHA', 900, 'FORNO MICROONDAS', 'ativo', '2026-12-27')", (i["codigo"], i["descricao"]))
    return con


def test_a_operacao_do_banco_traz_um_item_por_medida_e_recusa_o_resto(fornos):
    pede = lambda **a: compras_banco.executar(fornos, "pedido.medidas", a)  # noqa: E731
    itens = pede(texto="forno micro-ondas 32 litros", rotulo="VOLTAGEM", codigos=[11, 12])["itens"]
    assert [i["codigo"] for i in itens] == [11, 13, 12] and set(itens[0]) == {"tipo", "codigo", "descricao"}
    assert pede(texto="forno", rotulo="COR", codigos=[11])["itens"] == pede(texto="forno", rotulo="VOLTAGEM", codigos=[999, 11])["itens"] == []
    for errado in ({"texto": "", "rotulo": "COR", "codigos": [1]}, {"texto": "x", "rotulo": "COR", "codigos": []}, {"texto": "x", "rotulo": "COR", "codigos": ["1"]}, {"texto": "x", "rotulo": "COR"}):
        with pytest.raises(compras_banco.EventoInvalido):
            pede(**errado)


def _escolha():
    return {"itens": [FORNO_110], "a_vista": [], "medida": {"rotulo": "VOLTAGEM", "itens": [FORNO_110, FORNO_220]}, "por": "escolha", "custo": 0.005}


def test_a_pergunta_fica_guardada_com_o_item(fornos):
    daqui = fornos.execute("SELECT prefeitura_id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["prefeitura_id"]
    guardado.guardar(fornos, guardado.resposta("forno", _escolha()), daqui)
    guardado.guardar(fornos, guardado.resposta("caneta", {**_escolha(), "medida": None}), daqui)      # a resposta de antes desta peça não tem a medida
    lido = guardado.ler(fornos, ["forno", "caneta"], daqui)
    assert [i["codigo"] for i in lido["forno"]["medida"]["itens"]] == [11, 12] and lido["forno"]["medida"]["rotulo"] == "VOLTAGEM" and lido["caneta"]["medida"] is None
    fornos.execute("UPDATE item_do_catalogo_federal SET situacao = 'inativo' WHERE codigo = 12")
    assert guardado.ler(fornos, ["forno"], daqui)["forno"]["medida"] is None                            # sobrou uma medida só, e não há o que perguntar
    chave, certa = next(iter(guardado.resposta("forno", _escolha()).items()))
    for errada in ({"rotulo": "", "itens": []}, {"rotulo": "X", "itens": ["papel"]}, {"rotulo": "X"}, "X"):
        with pytest.raises(respostas_guardadas.EntradaInvalida):
            guardado.guardar(fornos, {chave: {**certa, "medida": errada}}, daqui)


def test_a_linha_pergunta_a_medida_com_a_sugestao_marcada_e_a_lista_tem_todas(fornos, fonte, monkeypatch):  # noqa: F811
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "/x")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda _: "chave")
    monkeypatch.setattr(escolha, "escolher", lambda *_, **__: _escolha())
    sessao = sessao_de(fonte, "saude")
    escolher = lambda: envia(fonte, sessao, tratar(fonte, "/pedido", sessao=sessao), "escolher", n="1", t="forno")["body"]  # noqa: E731
    corpo = escolher()
    assert re.findall(r'type="radio" name="v_1" value="material:(\d+)"( checked)?> ([^<]+)', corpo) == [("11", " checked", "110 V"), ("12", "", "220 V")]
    assert "<legend>Qual a voltagem?</legend>" in corpo and '<option value="material:12">' in corpo and '<option value="material:11" selected>' in corpo
    monkeypatch.setenv(tela.TRES_OPCOES_A_VISTA, "nao")
    fornos.execute("DELETE FROM resposta_guardada_do_modelo")
    corpo = escolher()
    assert "data-a-vista" not in corpo and "material:12" not in corpo
