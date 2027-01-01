"""O item já escolhido para um texto, guardado para todas as secretarias da prefeitura (contato/item_ja_escolhido.py), sem chamar modelo nenhum."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from contato import acesso_do_piloto as acesso
from contato import compras_por_item, escolha_do_item
from contato import item_ja_escolhido as guardado
from contato import juiz_da_base_de_leitura as juiz
from contato import respostas_guardadas as porta
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from contato.mesmas_palavras import chave_da_resposta
from contato.respostas_guardadas import EntradaInvalida
from scripts import pensa_os_itens
from tests.test_pedido_pelo_catalogo import con, fonte, sessao_de, tok, tratar  # noqa: F401 - as fixtures do pedido

COM_CPF = "papel cpf 529.982.247" + "-25"
PAPEL, TOALHA, LIMPEZA, CANETA = ({"tipo": t, "codigo": c, "descricao": d} for t, c, d in (
    ("material", 1001, "PAPEL SULFITE A4 BRANCO 75 G"), ("material", 1002, "PAPEL TOALHA INTERFOLHA"), ("servico", 2001, "SERVICO DE LIMPEZA PREDIAL"),
    ("material", 1003, "CANETA ESFEROGRAFICA AZUL")))


@pytest.mark.parametrize("textos", [
    ("POSTE DE CONCRETO 9M", "poste de concreto  9 metros", "Postes de concreto 9,00 m."), ("papel A4 75g/m²", "PAPEL A4 75 g/m2"), ("cimento 1.000 kg", "Cimento 1000 quilos"),
    ("canetas esferograficas azul", "Caneta esferográfica azul"), ("gazes 10x20cm", "gaze 10 x 20 cm"), ('monitor 21,5"', "monitor 21,5 polegadas"), ("papéis", "papel"),
    ("lâmpada led 9w", "LAMPADA LED 9 WATTS"), ("tapete 3 metros quadrados", "tapete 3m²"), ("lápis preto", "LAPIS PRETO"), ("flores", "flor"), ("barris", "barril")])
def test_a_mesma_coisa_escrita_de_outro_jeito_e_o_mesmo_texto(textos):
    assert len({guardado.chave(t) for t in textos}) == 1


@pytest.mark.parametrize("um,outro", [
    ("poste 9 m", "poste 11 m"), ("maca", "maçã"), ("faca", "faça"), ("coco", "cocô"), ("cal", "cais"), ("tubo 2,5 m", "tubo 25 m"), ("cabo 1.500 m", "cabo 1,5 m"), ("cabo 10 m", "cabo 10 mm"),
    ("tela 3 x 4 m", "tela 4 x 3 m"), ("leite 1 l", "leite 1 kg"), ("tinta azul", "tinta preta"), ("poste de aço", "poste de concreto"), ("papel", "papelão")])
def test_o_que_muda_a_coisa_muda_o_texto(um, outro):
    assert guardado.chave(um) != guardado.chave(outro)


def test_mudou_a_instrucao_o_modelo_ou_o_esforco_a_pergunta_e_outra(monkeypatch):
    chaves = {guardado.chave("papel")}
    for nome, valor in (("ESCOLHA", escolha_do_item.ESCOLHA + "."), ("MODELO_QUE_ESCOLHE", "outro"), ("ESFORCOS", ("low", "high")),
                        ("NA_HORA", escolha_do_item.NA_HORA + "."), ("MODELO_NA_HORA", "outro")):
        with monkeypatch.context() as so_aqui:
            so_aqui.setattr(escolha_do_item, nome, valor)
            chaves.add(guardado.chave("papel"))
    assert len(chaves) == 6


def test_a_escolha_guardada_antes_da_regra_de_hoje_e_refeita(con):  # noqa: F811
    """Em 31/12/2026 o "arroz branco tipo 1 pacote de 5 kg" ainda abria com o arroz integral guardado antes da base das compras e da regra das três opções."""
    texto, daqui = "arroz branco tipo 1 pacote de 5 kg", _pessoa(con, "saude")["prefeitura_id"]
    sem_a_regra = chave_da_resposta("item do pedido", escolha_do_item.ESCOLHA, escolha_do_item.MODELO_QUE_ESCOLHE, escolha_do_item.ESFORCOS, guardado.o_mesmo_texto(texto))
    a_do_dia = chave_da_resposta("item do pedido", escolha_do_item.ESCOLHA, escolha_do_item.MODELO_QUE_ESCOLHE, escolha_do_item.ESFORCOS, "três opções sem contradição e de um tipo só, 31/12/2026",
                                 guardado.o_mesmo_texto(texto))
    (dita,) = guardado.resposta(texto, _da_hora(PAPEL)).values()
    guardado.guardar(con, {sem_a_regra: dita, a_do_dia: dita}, daqui)
    assert guardado.ler(con, [texto], daqui) == {}
    guardado.guardar(con, guardado.resposta(texto, _da_hora(CANETA)), daqui)
    assert guardado.ler(con, [texto], daqui)[texto]["itens"][0]["codigo"] == 1003


def _da_hora(*itens, por="escolha", a_vista=()):
    return {"itens": list(itens), "a_vista": list(a_vista), "por": por, "custo": 0.005}


def _pessoa(con, quem):  # noqa: F811
    return con.execute("SELECT id, prefeitura_id FROM usuario WHERE email = %s", (f"{quem}@teste.invalid",)).fetchone()


def _de_antes(*itens, a_vista=()):
    return {"itens": list(itens), "a_vista": list(a_vista), "duvida": bool(a_vista)}


def test_a_pensada_antes_troca_a_da_hora_a_cortada_so_entra_na_lista_e_o_item_que_saiu_do_catalogo_nao_volta(con):  # noqa: F811
    daqui = _pessoa(con, "saude")["prefeitura_id"]
    por = lambda texto, escolha: guardado.guardar(con, guardado.resposta(texto, escolha), daqui)["guardadas"]
    primeiro = lambda texto: [i["codigo"] for i in guardado.ler(con, [texto], daqui).get(texto, {"itens": []})["itens"]][:1]
    assert por(COM_CPF, _da_hora(PAPEL, por="maioria")) == 1 and guardado.ler(con, [COM_CPF], daqui) == {}
    assert "529" not in "".join(guardado.por_pensar(con, 10, daqui)) and len(guardado.por_pensar(con, 10, daqui)) == 1
    assert por("resma", _da_hora(PAPEL, por="direto")) == 1 and por("resma", _da_hora(CANETA)) == 1 and primeiro("RESMAS") == [1003]
    assert por("resma", _da_hora(PAPEL)) == 0 and por("resma", _da_hora(PAPEL, por="conta")) == 0 and primeiro("resma") == [1003]      # a primeira pensada responde por todos
    assert por("resma", _de_antes(PAPEL, TOALHA, a_vista=[PAPEL, TOALHA])) == 1 and por("resma", _da_hora(CANETA)) == 0 and primeiro("resma") == [1001]
    assert [i["codigo"] for i in guardado.ler(con, ["resma"], daqui)["resma"]["a_vista"]] == [1001, 1002]
    assert len(guardado.por_pensar(con, 10, daqui)) == 1      # quem foi pensado saiu da lista
    con.execute("UPDATE item_do_catalogo_federal SET situacao = 'inativo' WHERE codigo = 1002")
    assert guardado.ler(con, ["resma"], daqui)["resma"]["a_vista"] == []
    con.execute("UPDATE item_do_catalogo_federal SET situacao = 'inativo' WHERE codigo = 1001")
    assert primeiro("resma") == [] and por("resma", _da_hora(CANETA)) == 1 and primeiro("resma") == [1003]
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - interval '181 days'")
    assert primeiro("resma") == [] and por("resma", _da_hora(CANETA)) == 1


@pytest.mark.parametrize("estraga", [{"itens": []}, {"itens": ["papel"]}, {"grau": 7}, {"texto": "papel"}, {"a_vista": ["material:1"] * 4}])
def test_resposta_fora_da_forma_nao_entra(con, estraga):  # noqa: F811
    (chave, r), = guardado.resposta("papel", _da_hora(PAPEL)).items()
    with pytest.raises(EntradaInvalida):
        guardado.guardar(con, {chave: {**r, **estraga}}, 1)
    with pytest.raises(EntradaInvalida):
        guardado.guardar(con, {chave: {"grau": 0, "texto": COM_CPF}}, 1)
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "item_ja_escolhido.guardar", {"prefeitura": "contagem", "respostas": {"abc": r}})


def test_duas_prefeituras_no_mesmo_banco_nao_dividem_a_resposta_do_mesmo_texto(con):  # noqa: F811
    """O número da prefeitura entra na chave pela função do banco: a tela manda só a pessoa, e o programa do Mac, o nome curto."""
    con.execute("INSERT INTO prefeitura (slug, nome) VALUES ('outra', 'Outra prefeitura')")
    acesso.criar_usuario(con, prefeitura="outra", email="vizinha@teste.invalid", nome="Vizinha de teste", papel="central", senha_clara="uma senha comprida de teste 2712")
    saude, educacao, vizinha = (_pessoa(con, quem)["id"] for quem in ("saude", "educacao", "vizinha"))
    executar = lambda op, **args: compras_banco.executar(con, op, args)
    guardar = lambda texto, escolha, **de_quem: executar("item_ja_escolhido.guardar", respostas=guardado.resposta(texto, escolha), **de_quem)["guardadas"]
    tem = lambda pessoa: executar("pedido.guardado", usuario_id=pessoa, texto="Resmas")["guardado"]
    na_linha = lambda pessoa: [i["item"] and i["item"]["codigo"] for i in executar("pedido.encaixar", usuario_id=pessoa, textos=["resma"])["encaixes"]]
    assert guardar("resma", _da_hora(CANETA), usuario_id=saude) == 1
    assert (tem(saude), tem(educacao), tem(vizinha)) == (True, True, False) and na_linha(educacao) == [1003] and na_linha(vizinha) != [1003]
    assert guardar("resma", _de_antes(TOALHA), prefeitura="outra") == 1 and (na_linha(saude), na_linha(vizinha)) == ([1003], [1002])      # uma não troca a da outra
    assert guardar("tinta", _da_hora(CANETA, por="conta"), usuario_id=vizinha) == 1      # o texto que falta pensar também é de cada uma
    assert [executar("item_ja_escolhido.por_pensar", prefeitura=p, quantos=5)["textos"] for p in ("contagem", "outra")] == [[], ["tinta"]]
    for op, args in (("pedido.guardado", {"usuario_id": 999999, "texto": "resma"}), ("pedido.guardado", {"texto": "resma"}), ("pedido.guardado", {"prefeitura": "contagem", "texto": "resma"}),
                     ("item_ja_escolhido.por_pensar", {"prefeitura": "nenhuma", "quantos": 5}), ("item_ja_escolhido.guardar", {"respostas": guardado.resposta("resma", _da_hora(PAPEL))})):
        with pytest.raises(compras_banco.EventoInvalido):
            executar(op, **args)
    assert executar("pedido.encaixar", textos=["resma"])["encaixes"][0]["texto"] == "resma"      # a tela velha, que não diz a pessoa, segue com a busca


def _linha(fonte, secretaria, acao, texto, **mais):  # noqa: F811
    sessao = sessao_de(fonte, secretaria)
    return tratar(fonte, "/pedido", "POST", {"token": tok(sessao), "acao": acao, "n": "1", "t": texto, **mais}, sessao=sessao)


def test_o_texto_ja_pensado_vem_na_primeira_consulta_e_nenhuma_secretaria_paga_de_novo(fonte, monkeypatch):  # noqa: F811
    pagas = []
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *_, **__: pagas.append(texto) or _da_hora(CANETA, PAPEL, LIMPEZA, a_vista=[CANETA, PAPEL]))
    assert '<option value="material:1001" selected>' in _linha(fonte, "saude", "linha", "papel sulfite")["body"]      # ninguém escolheu ainda: é a sugestão da busca
    volta = _linha(fonte, "saude", "escolher", "papel sulfite")
    assert volta["statusCode"] == 200 and '<option value="material:1003" selected>' in volta["body"] and pagas == ["papel sulfite"]
    for escrita in ("papel sulfite", "PAPÉIS  SULFITES"):
        pagina = _linha(fonte, "educacao", "linha", escrita)["body"]
        assert '<option value="material:1003" selected>' in pagina and "data-a-vista" in pagina and _linha(fonte, "educacao", "escolher", escrita)["statusCode"] == 204
    # a linha que ficou com o item escolhido para outro texto recebe o guardado, e o do código, para virar sugestão. A que não acha nada volta sem item
    for escrita, item in (("PAPÉIS  SULFITES", 'value="material:1003" selected'), ("1003", 'value="material:1003" selected'), ("999999", 'name="i_1" value="nenhum"')):
        trouxe = _linha(fonte, "educacao", "escolher", escrita, trouxe="1")
        assert trouxe["statusCode"] == 200 and item in trouxe["body"] and pagas == ["papel sulfite"], escrita
    assert _linha(fonte, "educacao", "escolher", "1003")["statusCode"] == 204
    monkeypatch.setenv(tela.TRES_OPCOES_A_VISTA, "nao")
    assert "data-a-vista" not in _linha(fonte, "educacao", "linha", "papel sulfite")["body"] and pagas == ["papel sulfite"]


class _Modelo(list):
    """O modelo de mentira no lugar da chamada paga: cada pergunta entra nesta lista, e a resposta é a caneta com certeza. Com `demora`, ele só responde quando ela é solta."""
    demora: threading.Event | None = None

    def __call__(self, chave, corpo, tempo):
        self.append(corpo["messages"][0]["content"])
        assert self.demora is None or self.demora.wait(5)
        return {"content": [{"type": "text", "text": "2 95"}], "stop_reason": "end_turn", "usage": {}}


@pytest.fixture
def modelo(monkeypatch):
    m = _Modelo()
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(juiz, "chamar", m)
    monkeypatch.setattr(escolha_do_item, "lido_na_hora", lambda resposta, itens: ([itens[1]], 95))
    monkeypatch.setattr(compras_por_item, "finalistas", lambda _, texto, nomes: [{**i, "orgaos": 1, "exemplo": ""} for i in (PAPEL, CANETA, TOALHA)])
    return m


def test_a_segunda_pergunta_igual_nao_chama_o_modelo_e_o_custo_de_ia_a_conta(fonte, con, modelo):  # noqa: F811
    assert '<option value="material:1003" selected>' in _linha(fonte, "saude", "escolher", "papel sulfite")["body"] and len(modelo) == 1
    for quem, escrita in (("saude", "papel sulfite"), ("educacao", "PAPÉIS  SULFITES")):
        assert _linha(fonte, quem, "escolher", escrita)["statusCode"] == 204
    assert len(modelo) == 1
    assert [(l["passo"], l["n"]) for l in con.execute("SELECT passo, sum(itens)::int AS n FROM chamada_de_ia WHERE tarefa = %s GROUP BY passo", (porta.SEM_PAGAR,))] == [("escolha_do_item", 2)]
    assert _linha(fonte, "saude", "escolher", "lápis preto")["statusCode"] == 200 and len(modelo) == 2      # outro texto é outra pergunta


def test_duas_pessoas_com_o_mesmo_texto_ao_mesmo_tempo_pagam_uma_vez_e_as_duas_veem_o_item(fonte, modelo):  # noqa: F811
    modelo.demora = threading.Event()
    with ThreadPoolExecutor(2) as fila:
        primeira = fila.submit(_linha, fonte, "saude", "escolher", "papel sulfite")
        while not modelo:
            time.sleep(0.01)
        segunda = fila.submit(_linha, fonte, "educacao", "escolher", "PAPEL SULFITE")
        time.sleep(0.4)
        assert not segunda.done()
        modelo.demora.set()
        assert all('<option value="material:1003" selected>' in f.result(10)["body"] for f in (primeira, segunda)) and len(modelo) == 1


def test_quem_espera_demais_pela_outra_pessoa_pergunta_por_conta_propria(fonte, con, modelo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(escolha_do_item, "ESPERA_PELA_OUTRA_S", 0.3)
    daqui = _pessoa(con, "saude")["prefeitura_id"]
    assert porta.ler_ou_pegar_a_vez(con, guardado.ASSUNTO, [guardado.chave("papel sulfite")], prefeitura=daqui) == ({}, [])      # outra pessoa pegou a vez e nunca respondeu
    assert '<option value="material:1003" selected>' in _linha(fonte, "educacao", "escolher", "papel sulfite")["body"] and len(modelo) == 1


def test_a_escolha_que_o_lote_36_guardou_continua_valendo(con):  # noqa: F811
    """O lote 36 grava na mesma chave, sem o assunto em volta da resposta."""
    daqui = _pessoa(con, "saude")["prefeitura_id"]
    (chave, r), = guardado.resposta("resma", _de_antes(TOALHA)).items()
    con.execute("INSERT INTO resposta_guardada_do_modelo (chave, resposta) VALUES (%s, %s)", (porta._na_tabela(guardado.ASSUNTO, chave, daqui, None), json.dumps(r)))
    assert [i["codigo"] for i in guardado.ler(con, ["resma"], daqui)["resma"]["itens"]] == [1002]
    assert guardado.guardar(con, guardado.resposta("resma", _da_hora(CANETA)), daqui) == {"guardadas": 0}


def test_a_resposta_cortada_mostra_as_tres_nao_fica_guardada_e_o_texto_entra_na_lista(fonte, con, monkeypatch):  # noqa: F811
    pagas = []
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *_, **__: pagas.append(texto) or _da_hora(CANETA, PAPEL, por="maioria", a_vista=[CANETA, PAPEL]))
    assert _linha(fonte, "saude", "escolher", "papel sulfite")["body"].count('type="radio"') == 2
    assert compras_banco.executar(con, "item_ja_escolhido.por_pensar", {"prefeitura": "contagem", "quantos": 5}) == {"textos": ["papel sulfite"]}
    assert '<option value="material:1001" selected>' in _linha(fonte, "saude", "linha", "papel sulfite")["body"]
    assert _linha(fonte, "saude", "escolher", "papel sulfite")["statusCode"] == 200 and len(pagas) == 2


def test_o_programa_que_pensa_antes_pensa_cada_texto_uma_vez_continua_de_onde_parou_e_carrega(con, novo_banco_url, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(compras_por_item, "finalistas", lambda _, texto, nomes: [{**i, "orgaos": 1, "exemplo": ""} for i in (CANETA, PAPEL, TOALHA)])
    perguntas, saida = [], tmp_path / "pensados.jsonl"

    def perguntar(corpo):
        perguntas.append(corpo)
        if "falha" in corpo["messages"][0]["content"]:
            raise juiz.ErroDoJuiz("fora do ar")
        return "papel" if corpo["model"] == escolha_do_item.MODELO else "1001, 1002"
    textos = pensa_os_itens.um_de_cada(["Papel  A4", "PAPÉIS A4", "falha", "", "1003"])
    assert len(textos) == 2
    rodar = lambda: pensa_os_itens.pensar(textos, novo_banco_url(), saida, time.time() + 60, 1, perguntar)
    assert rodar() == {"pensados": 1, "sem item": 0, "sem resposta": 1, "faltam": 1} and len(perguntas) == 4
    assert rodar()["pensados"] == 0 and len(perguntas) == 5      # o pronto não é pensado de novo, e o que falhou volta para a fila
    assert "Papel" not in saida.read_text() and json.loads(saida.read_text())["duvida"] is False
    assert pensa_os_itens.carregar(saida, "contagem", lambda op, args: compras_banco.executar(con, op, args)) == 1
    assert [i["codigo"] for i in guardado.ler(con, ["papel a4"], _pessoa(con, "saude")["prefeitura_id"])["papel a4"]["itens"]][:2] == [1001, 1002]


def test_o_usuario_do_ar_guarda_le_e_lista_sem_poder_apagar(con):  # noqa: F811
    from contato.lambdas import compras_migracao
    papel, pessoa = "teste_item_guardado", _pessoa(con, "saude")["id"]
    compras_migracao.conceder(con, "senha-de-teste", papel)
    con.execute(f'SET ROLE "{papel}"')
    try:
        executar = lambda op, **args: compras_banco.executar(con, op, args)
        for escolha in (_da_hora(PAPEL, por="direto"), _da_hora(CANETA), _de_antes(TOALHA, PAPEL)):
            assert executar("item_ja_escolhido.guardar", usuario_id=pessoa, respostas=guardado.resposta("resma", escolha)) == {"guardadas": 1}
        assert executar("item_ja_escolhido.por_pensar", prefeitura="contagem", quantos=5) == {"textos": []} and executar("pedido.guardado", usuario_id=pessoa, texto="Resmas") == {"guardado": True}
        assert executar("pedido.encaixar", usuario_id=pessoa, textos=["RESMA"])["encaixes"][0]["item"]["codigo"] == 1002
        # o caminho da tela, que é a porta única: lê e pega a vez, guarda, e lê sem pagar
        nome, da_porta = guardado.chave("toalha"), {"usuario_id": pessoa, "assunto": guardado.ASSUNTO}
        assert executar("respostas_guardadas.ler", chaves=[nome], **da_porta) == {"respostas": {}, "com_outra_pessoa": []}
        assert executar("respostas_guardadas.guardar", respostas=guardado.resposta("toalha", _da_hora(TOALHA)), **da_porta) == {"guardadas": 1}
        assert executar("respostas_guardadas.ler", chaves=[nome], **da_porta)["respostas"][nome]["itens"] == ["material:1002"]
    finally:
        con.execute("RESET ROLE")
        con.execute(f'DROP OWNED BY "{papel}"')
        con.execute(f'DROP ROLE "{papel}"')
