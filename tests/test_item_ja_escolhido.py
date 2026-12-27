"""O item já escolhido para um texto, guardado para todas as secretarias (contato/item_ja_escolhido.py), sem chamar modelo nenhum."""
import json
import time

import pytest

from contato import compras_por_item, escolha_do_item
from contato import item_ja_escolhido as guardado
from contato import juiz_da_base_de_leitura as juiz
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from contato.respostas_guardadas import EntradaInvalida
from scripts import pensa_os_itens
from tests.test_pedido_pelo_catalogo import con, fonte, sessao_de, tok, tratar  # noqa: F401 - as fixtures do pedido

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
    for nome, valor in (("ESCOLHA", escolha_do_item.ESCOLHA + "."), ("MODELO_QUE_ESCOLHE", "outro"), ("ESFORCOS", ("low", "high"))):
        with monkeypatch.context() as so_aqui:
            so_aqui.setattr(escolha_do_item, nome, valor)
            chaves.add(guardado.chave("papel"))
    assert len(chaves) == 4


def _da_hora(*itens, por="pensando", a_vista=()):
    return {"itens": list(itens), "a_vista": list(a_vista), "por": por, "custo": 0.005}


def _de_antes(*itens, a_vista=()):
    return {"itens": list(itens), "a_vista": list(a_vista), "duvida": bool(a_vista)}


def test_a_pensada_antes_troca_a_da_hora_a_cortada_so_entra_na_lista_e_o_item_que_saiu_do_catalogo_nao_volta(con):  # noqa: F811
    por = lambda texto, escolha: guardado.guardar(con, guardado.resposta(texto, escolha))["guardadas"]
    primeiro = lambda texto: [i["codigo"] for i in guardado.ler(con, [texto]).get(texto, {"itens": []})["itens"]][:1]
    assert por("papel cpf 529.982.247-25", _da_hora(PAPEL, por="maioria")) == 1 and guardado.ler(con, ["papel cpf 529.982.247-25"]) == {}
    assert "529" not in "".join(guardado.por_pensar(con, 10)) and len(guardado.por_pensar(con, 10)) == 1
    assert por("resma", _da_hora(PAPEL, por="direto")) == 1 and por("resma", _da_hora(CANETA)) == 1 and primeiro("RESMAS") == [1003]
    assert por("resma", _da_hora(PAPEL)) == 0 and por("resma", _da_hora(PAPEL, por="conta")) == 0 and primeiro("resma") == [1003]      # a primeira pensada responde por todos
    assert por("resma", _de_antes(PAPEL, TOALHA, a_vista=[PAPEL, TOALHA])) == 1 and por("resma", _da_hora(CANETA)) == 0 and primeiro("resma") == [1001]
    assert [i["codigo"] for i in guardado.ler(con, ["resma"])["resma"]["a_vista"]] == [1001, 1002]
    assert len(guardado.por_pensar(con, 10)) == 1      # quem foi pensado saiu da lista
    con.execute("UPDATE item_do_catalogo_federal SET situacao = 'inativo' WHERE codigo = 1002")
    assert guardado.ler(con, ["resma"])["resma"]["a_vista"] == []
    con.execute("UPDATE item_do_catalogo_federal SET situacao = 'inativo' WHERE codigo = 1001")
    assert primeiro("resma") == [] and por("resma", _da_hora(CANETA)) == 1 and primeiro("resma") == [1003]
    con.execute("UPDATE resposta_guardada_do_modelo SET guardada_em = now() - interval '181 days'")
    assert primeiro("resma") == [] and por("resma", _da_hora(CANETA)) == 1


@pytest.mark.parametrize("estraga", [{"itens": []}, {"itens": ["papel"]}, {"grau": 7}, {"texto": "papel"}, {"a_vista": ["material:1"] * 4}])
def test_resposta_fora_da_forma_nao_entra(con, estraga):  # noqa: F811
    (chave, r), = guardado.resposta("papel", _da_hora(PAPEL)).items()
    with pytest.raises(EntradaInvalida):
        guardado.guardar(con, {chave: {**r, **estraga}})
    with pytest.raises(EntradaInvalida):
        guardado.guardar(con, {chave: {"grau": 0, "texto": "papel cpf 529.982.247-25"}})
    with pytest.raises(compras_banco.EventoInvalido):
        compras_banco.executar(con, "item_ja_escolhido.guardar", {"respostas": {"abc": r}})


def _linha(fonte, secretaria, acao, texto):  # noqa: F811
    sessao = sessao_de(fonte, secretaria)
    return tratar(fonte, "/pedido", "POST", {"token": tok(sessao), "acao": acao, "n": "1", "t": texto}, sessao=sessao)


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
    monkeypatch.setenv(tela.TRES_OPCOES_A_VISTA, "nao")
    assert "data-a-vista" not in _linha(fonte, "educacao", "linha", "papel sulfite")["body"] and pagas == ["papel sulfite"]


def test_a_resposta_cortada_mostra_as_tres_nao_fica_guardada_e_o_texto_entra_na_lista(fonte, con, monkeypatch):  # noqa: F811
    pagas = []
    monkeypatch.setenv(juiz.VARIAVEL_DO_PARAMETRO, "parametro")
    monkeypatch.setattr(juiz, "chave_do_parametro", lambda nome: "chave")
    monkeypatch.setattr(escolha_do_item, "escolher", lambda texto, *_, **__: pagas.append(texto) or _da_hora(CANETA, PAPEL, por="maioria", a_vista=[CANETA, PAPEL]))
    assert _linha(fonte, "saude", "escolher", "papel sulfite")["body"].count('type="radio"') == 2
    assert compras_banco.executar(con, "item_ja_escolhido.por_pensar", {"quantos": 5}) == {"textos": ["papel sulfite"]}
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
    assert pensa_os_itens.carregar(saida, lambda op, args: compras_banco.executar(con, op, args)) == 1
    assert [i["codigo"] for i in guardado.ler(con, ["papel a4"])["papel a4"]["itens"]][:2] == [1001, 1002]


def test_o_usuario_do_ar_guarda_le_e_lista_sem_poder_apagar(con):  # noqa: F811
    from contato.lambdas import compras_migracao
    papel = "teste_item_guardado"
    compras_migracao.conceder(con, "senha-de-teste", papel)
    con.execute(f'SET ROLE "{papel}"')
    try:
        executar = lambda op, **args: compras_banco.executar(con, op, args)
        for escolha in (_da_hora(PAPEL, por="direto"), _da_hora(CANETA), _de_antes(TOALHA, PAPEL)):
            assert executar("item_ja_escolhido.guardar", respostas=guardado.resposta("resma", escolha)) == {"guardadas": 1}
        assert executar("item_ja_escolhido.por_pensar", quantos=5) == {"textos": []} and executar("pedido.guardado", texto="Resmas") == {"guardado": True}
        assert executar("pedido.encaixar", textos=["RESMA"])["encaixes"][0]["item"]["codigo"] == 1002
    finally:
        con.execute("RESET ROLE")
        con.execute(f'DROP OWNED BY "{papel}"')
        con.execute(f'DROP ROLE "{papel}"')
