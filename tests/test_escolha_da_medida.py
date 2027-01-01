"""Os preços achados são de medidas diferentes: a página já sai com uma escolhida, a pessoa troca com um clique, e o processo diz qual entrou no valor."""
from __future__ import annotations

import html
from decimal import Decimal

import psycopg
import pytest

from contato import acesso_do_piloto, db, juiz_da_base_de_leitura, juiz_dos_precos, tabela_dos_precos, tela_dos_precos
from tests.test_compra_em_andamento import andar, banco, certo, chamar, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco
from tests.test_preparo_dos_precos import tudo_em_duvida, modelo, preparar  # noqa: F401

SIMPLES, MOTORIZADA = "simples, em aço", "motorizada"


@pytest.fixture
def compra(banco, quem):  # noqa: F811
    carregar(banco, *(preco(n, v, descricao="CADEIRA DE RODAS EM ACO") for n, v in ((1, 500.0), (2, 520.0), (3, 540.0), (4, 510.0))),
             *(preco(n, v, descricao="CADEIRA DE RODAS MOTORIZADA") for n, v in ((11, 7000.0), (12, 7200.0), (13, 7400.0))))
    return abrir(quem)


def separa(perguntas, cai=False):
    """O modelo falso, que também separa as compras em dois tipos. Com `cai`, ele não responde a essa pergunta."""
    responde = modelo(vezes=perguntas)

    def chamada(chave, corpo):
        if corpo["system"] != juiz_dos_precos.SISTEMA_DOS_TIPOS:
            return responde(chave, corpo)
        perguntas.append("tipos")
        if cai:
            raise juiz_da_base_de_leitura.ErroDoJuiz("HTTP 529")
        linhas = corpo["messages"][0]["content"].split("Compras:\n")[1].splitlines()
        texto = f"O PEDIDO NÃO DIZ: se a cadeira é simples ou motorizada\nTIPO A: {SIMPLES}\nTIPO B: {MOTORIZADA}\n" + "\n".join(f"{l.split('.')[0]}: {'B' if 'MOTORIZADA' in l else 'A'}" for l in linhas)
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": texto}], "usage": {"input_tokens": 900, "output_tokens": 80}}
    return chamada


def ler(quem, compra):  # noqa: F811
    return certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)


def test_a_medida_da_maioria_ja_vem_escolhida_e_nada_segura_o_envio(quem, compra):  # noqa: F811
    perguntas = []
    assert preparar(quem, compra, separa(perguntas))["prontos"] == 1 and perguntas == ["adaptive", "tipos"]
    (item,) = ler(quem, compra)["itens"]
    assert item["escolha"]["escolhida"] == SIMPLES and item["escolha"]["da_pessoa"] is False and [f["nome"] for f in item["escolha"]["faixas"]] == [SIMPLES, MOTORIZADA]
    assert Decimal(str(item["unitario"])) == Decimal("515.00") and item["falta"] is None and item["incerto"] is None
    # ninguém abriu o item, e a compra segue
    assert andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")["feito"] is True


def test_a_pessoa_troca_a_medida_e_o_preco_que_ela_tirou_continua_fora(quem, compra):  # noqa: F811
    preparar(quem, compra, separa([]))
    item = ler(quem, compra)["itens"][0]
    tirado = next(p["id"] for p in item["precos"] if p["usa"] and p["preco"] == 540.0)
    faz = {"usuario_id": quem["saude"], "processo_id": compra, "item_id": item["item_id"]}
    certo("precos.anotar", **faz, acao="tirou", preco_id=tirado, texto="A cadeira era usada.")
    certo("precos.anotar", **faz, acao="escolheu", texto=MOTORIZADA)
    item = ler(quem, compra)["itens"][0]
    assert Decimal(str(item["unitario"])) == Decimal("7200.00") and item["escolha"]["da_pessoa"] is True and {p["faixa"] for p in item["precos"] if p["usa"]} == {MOTORIZADA}
    certo("precos.anotar", **faz, acao="escolheu", texto=SIMPLES)
    item = ler(quem, compra)["itens"][0]
    assert Decimal(str(item["unitario"])) == Decimal("510.00") and next(p for p in item["precos"] if p["id"] == tirado)["motivo"] == "A cadeira era usada."
    assert "não está mais na lista" in str(chamar("precos.anotar", **faz, acao="escolheu", texto="por quilo"))


def test_o_modelo_que_cai_na_pergunta_dos_tipos_deixa_o_item_pronto_com_o_aviso_e_ela_nao_se_repete(quem, compra):  # noqa: F811
    """A resposta que não veio não segura a página nem é paga de novo (31/12/2026)."""
    perguntas = []
    assert preparar(quem, compra, separa(perguntas, cai=True))["prontos"] == 1
    item = ler(quem, compra)["itens"][0]
    assert item["conferido"] is True and item["escolha"] is None and (item["incerto"] or item["a_cotar"])
    perguntas.clear()
    assert preparar(quem, compra, separa(perguntas))["prontos"] == 0 and perguntas == []
    # outra compra com o mesmo item paga só a pergunta que ficou sem resposta
    outra = abrir(quem)
    assert preparar(quem, outra, separa(perguntas))["prontos"] == 1 and perguntas == ["tipos"] and ler(quem, outra)["itens"][0]["escolha"]["escolhida"] == SIMPLES


def test_o_processo_diz_a_medida_que_entrou_e_quem_escolheu(quem, compra):  # noqa: F811
    preparar(quem, compra, separa([]))

    def conta():
        pesquisa = ler(quem, compra)
        pesquisa["itens"][0]["consultadas"] = []
        doc = tabela_dos_precos.documento(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra), pesquisa, "Ana", "Prefeitura de Contagem")
        assert "O valor usa" in html.unescape(tabela_dos_precos.em_html(doc)) and tabela_dos_precos.em_planilha(doc)[:2] == b"PK"
        return " ".join(next(q for q in doc["quadros"] if q[0] == "Como o valor foi calculado")[1]), pesquisa["itens"][0]
    frase, item = conta()
    assert f"O pedido não diz se a cadeira é simples ou motorizada. O valor usa {SIMPLES}, a medida da maioria das compras achadas." in frase
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item["item_id"], acao="escolheu", texto=MOTORIZADA)
    assert f"O valor usa {MOTORIZADA}, escolhida por quem fez a pesquisa." in conta()[0]


def test_a_tela_tem_um_botao_por_medida_que_nao_esta_no_valor(monkeypatch):
    monkeypatch.setattr(tela_dos_precos, "formulario", lambda pg, item, acao, dentro, **campos: f"<form>{acao} {campos['texto']}{dentro}</form>")
    pg = type("P", (), {"pode": True})()
    faixas = [{"nome": n, "quantos": q, "menor": v, "maior": v, "meio": v} for n, q, v in ((SIMPLES, 4, 515.0), (MOTORIZADA, 3, 7200.0))]
    item = {"falta": None, "valem": 4, "incerto": None, "provisorio": False, "espera": False, "escolha": {"frase": "O pedido não diz o tipo.", "faixas": faixas, "escolhida": SIMPLES, "da_pessoa": False}}
    pagina = tela_dos_precos.escolha_da_medida(pg, item)
    assert pagina.count("<button") == 1 and f"escolheu {MOTORIZADA}" in pagina and pagina.count('aria-current="true"') == 1 and "<h3>Medida usada no valor</h3>" in pagina
    assert "Medida provável" in tela_dos_precos.etiqueta_do_item(item) and tela_dos_precos.pede_atencao(item)
    item["escolha"]["da_pessoa"] = True
    assert "Resolvido" in tela_dos_precos.etiqueta_do_item(item) and not tela_dos_precos.pede_atencao(item)
    # com uma medida só, ou para quem só acompanha, não há botão: a frase diz a que entrou
    item["escolha"]["faixas"] = faixas[:1]
    assert "<button" not in tela_dos_precos.escolha_da_medida(pg, item) and SIMPLES in tela_dos_precos.escolha_da_medida(pg, item)


def test_o_banco_recusa_a_escolha_sem_a_medida(banco, quem, compra):  # noqa: F811
    item = ler(quem, compra)["itens"][0]["item_id"]
    with pytest.raises(psycopg.errors.CheckViolation), acesso_do_piloto.acao_do_usuario(banco, quem["saude"]) as a:
        a.execute("INSERT INTO acao_na_pesquisa_de_precos (processo_id, item_id, acao, texto, usuario_id, feita_em) VALUES (%s, %s, 'escolheu', ' ', %s, %s)", (compra, item, quem["saude"], db.agora_iso()))
