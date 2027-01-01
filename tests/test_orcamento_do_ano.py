"""O orçamento de cada ano no mesmo arquivo: o projeto vale até a lei sair, a carga vê qualquer troca, e a tela diz de onde o código saiu (31/12/2026)."""
from __future__ import annotations

import json

import pytest

from contato import complemento_do_pedido, tela_do_complemento
from contato import orcamento_da_prefeitura as orcamento
from tests.test_complemento_pela_tela import (  # noqa: F401 - as peças de teste de lá
    _campos,
    como_no_ar,
    con,
    fonte,
    pedido,
    saude,
    tok,
    tratar,
)

CONTINUA, SAIU, NOVO = (["1131", "FUNDO DE SAÚDE", "10.301.0016", acao, nome, "33903000", "01500000", 100] for acao, nome in (("2110", "Atenção básica"), ("2999", "Ação que acabou"), ("2888", "Ação que nasceu")))
ESCRITO = "1131.10.301.0016.{}.33903000"


def _arquivo(pasta, nome="orcamento.json", situacao="projeto", **anos):
    anos = {a.strip("_"): linhas for a, linhas in (anos or {"_2026": [CONTINUA, SAIU], "_2027": [CONTINUA, NOVO]}).items()}
    sobre = {a: {"situacao": situacao if a == max(anos) else "lei", "data": "", "origem": "teste", "total": sum(l[-1] for l in linhas)} for a, linhas in anos.items()}
    caminho = pasta / nome
    caminho.write_text(json.dumps({"campos": orcamento.CAMPOS, "situacao": sobre, "anos": anos}), encoding="utf-8")
    return caminho


@pytest.fixture
def vale(monkeypatch):
    """O arquivo que o código lê passa a ser o do teste."""
    def esquecer():
        orcamento._codigos.cache_clear()
        orcamento._do_mesmo_gasto.cache_clear()

    def troca(caminho):
        lido = json.loads(caminho.read_text(encoding="utf-8"))
        monkeypatch.setattr(orcamento, "_do_arquivo", lambda arquivo=None: lido)
        esquecer()
    yield troca
    esquecer()


def test_o_arquivo_guarda_os_dois_anos_e_diz_o_que_cada_um_e():
    guardado = orcamento._do_arquivo()
    assert {a: len(l) for a, l in guardado["anos"].items()}["2026"] == 1305 and guardado["situacao"]["2026"]["situacao"] == "lei"
    de_2027 = guardado["situacao"]["2027"]
    assert de_2027["data"] and de_2027["origem"]
    if de_2027["situacao"] == "projeto":          # a lei, quando sair, traz outros números
        assert (len(guardado["anos"]["2027"]), de_2027["total"]) == (1322, 4476326095)


def test_toda_unidade_menos_a_camara_tem_secretaria():
    sem = {l[0][:3] for linhas in orcamento._do_arquivo()["anos"].values() for l in linhas if not orcamento.secretaria_da_unidade(l[0])}
    assert sem == {"101"} and orcamento.secretaria_da_unidade("1331") == "iprevicon" == orcamento.secretaria_da_unidade("1072")


# --- a carga ------------------------------------------------------------------------------------------------------------------------------------------

def _no_banco(con, ano):  # noqa: F811
    return [[l[c] for c in orcamento.CAMPOS] for l in con.execute("SELECT * FROM dotacao_do_orcamento WHERE ano = %s ORDER BY ordem", (ano,)).fetchall()]


def test_a_troca_de_codigo_sem_mudar_a_quantidade_nem_a_soma_entra(con, tmp_path):  # noqa: F811
    orcamento.carregar(con, _arquivo(tmp_path, "a.json"))
    assert _no_banco(con, 2027) == [CONTINUA, NOVO]
    outro = _arquivo(tmp_path, "b.json", _2026=[CONTINUA, SAIU], _2027=[CONTINUA, SAIU])
    assert orcamento.carregar(con, outro) == {"gravadas": 1} and _no_banco(con, 2027) == [CONTINUA, SAIU] == _no_banco(con, 2026)
    assert orcamento.carregar(con, outro) == {"gravadas": 0}


def test_a_lei_com_menos_linhas_troca_o_projeto_com_o_usuario_do_ar(con, tmp_path, como_no_ar):  # noqa: F811
    """O usuário do ar não apaga. A linha que saiu vai para o ano negativo, e a troca pode se repetir quantas vezes for preciso."""
    projeto = _arquivo(tmp_path, "projeto.json", _2027=[CONTINUA, NOVO, SAIU])
    lei = _arquivo(tmp_path, "lei.json", "lei", _2027=[NOVO])
    for _ in range(3):
        orcamento.carregar(con, projeto)
        assert _no_banco(con, 2027) == [CONTINUA, NOVO, SAIU]
        orcamento.carregar(con, lei)
        assert _no_banco(con, 2027) == [NOVO] and complemento_do_pedido._do_ano(con, "dotacao_do_orcamento", 2027) == 2027


@pytest.mark.parametrize("estraga", [lambda g: g["anos"].update({"2027": []}), lambda g: g["situacao"]["2027"].update(total=201), lambda g: g["situacao"].pop("2027"), lambda g: g.update(anos={})])
def test_o_arquivo_vazio_ou_que_nao_soma_o_que_declara_e_recusado_antes_de_gravar(con, tmp_path, estraga):  # noqa: F811
    orcamento.carregar(con, _arquivo(tmp_path, "bom.json"))
    guardado = json.loads((tmp_path / "bom.json").read_text(encoding="utf-8"))
    guardado["anos"]["2026"] = [NOVO, SAIU]
    estraga(guardado)
    ruim = tmp_path / "ruim.json"
    ruim.write_text(json.dumps(guardado), encoding="utf-8")
    with pytest.raises(orcamento.OrcamentoInvalido):
        orcamento.carregar(con, ruim)
    assert _no_banco(con, 2026) == [CONTINUA, SAIU] and _no_banco(con, 2027) == [CONTINUA, NOVO]


# --- o que a tela diz -------------------------------------------------------------------------------------------------------------------------------

def test_o_aviso_do_projeto_some_quando_a_lei_sai(vale, tmp_path):
    vale(_arquivo(tmp_path))
    assert orcamento.aviso_da_verba([ESCRITO.format("2888") + ".01500000"], 2027) == "O código está no projeto da lei do orçamento de 2027, e a lei publicada pode mudar."
    assert orcamento.aviso_da_verba(["", "1131.10.301"], 2027) == ""
    vale(_arquivo(tmp_path, "lei.json", "lei"))
    assert orcamento.aviso_da_verba([ESCRITO.format("2888")], 2027) == ""


@pytest.mark.parametrize("escrito", [ESCRITO.format("2999"), "1131 10 301 0016 2999 339030-25", "1131.10.301.0016.2999.33903000.01500000"])
def test_o_codigo_da_lei_anterior_e_reconhecido_em_qualquer_escrita(vale, tmp_path, escrito):
    vale(_arquivo(tmp_path))
    assert orcamento.aviso_da_verba([escrito], 2027) == f"O código {escrito} é da lei do orçamento de 2026 e não está no projeto da lei do orçamento de 2027."


def test_a_compra_antiga_so_traz_o_codigo_que_o_orcamento_do_ano_tem(vale, tmp_path):
    vale(_arquivo(tmp_path))
    usou = [ESCRITO.format(a) for a in ("2999", "2110")]
    assert orcamento.no_orcamento_de(2027, usou) == usou[1:] and orcamento.no_orcamento_de(2026, usou) == usou


def test_a_pagina_diz_que_e_o_projeto_e_continua_dizendo_depois_do_modelo(con, fonte, saude, pedido, vale, tmp_path):  # noqa: F811
    arquivo = _arquivo(tmp_path)
    vale(arquivo)
    orcamento.carregar(con, arquivo)
    frase = "O código está no projeto da lei do orçamento de 2027, e a lei publicada pode mudar."
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert corpo.count(frase) == 1 and "ainda não está no sistema, e o código" not in corpo and ESCRITO.format("2999") not in corpo
    quem = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    depois = complemento_do_pedido.o_modelo_disse(con, quem, int(pedido), respostas={"dotacao": "DOTACOES: 1, 2"})
    assert depois["pedido"]["dotacao"]["codigo"] and tela_do_complemento.bloco_da_dotacao(depois).count(frase) == 1


def test_o_codigo_que_a_pessoa_ja_tinha_escolhido_fica_e_a_pagina_diz_que_ele_e_da_lei_de_2026(con, fonte, saude, pedido, vale, tmp_path):  # noqa: F811
    antes = _arquivo(tmp_path, "antes.json", "lei", _2026=[CONTINUA, SAIU])
    vale(antes)
    orcamento.carregar(con, antes)
    quem, dela = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"], ESCRITO.format("2999")
    c = complemento_do_pedido.ler(con, quem, int(pedido))
    with complemento_do_pedido.acesso_do_piloto.acao_do_usuario(con, quem) as a:
        complemento_do_pedido._gravar_o_conferido(a, quem, int(pedido), [("dotacao", None, {"codigo": dela})])
    agora = _arquivo(tmp_path)
    vale(agora)
    orcamento.carregar(con, agora)
    c = complemento_do_pedido.ler(con, quem, int(pedido))
    assert c["pedido"]["dotacao"]["codigo"] == dela and c["pedido"]["dotacao"]["confirmado"]
    assert f"O código {dela} é da lei do orçamento de 2026 e não está no projeto da lei do orçamento de 2027." in tela_do_complemento.bloco_da_dotacao(c)


# --- o comando que lê o PDF -------------------------------------------------------------------------------------------------------------------------

def _pdf(linhas, *, total=None, do_orgao=None, da_unidade=None):
    """O texto do PDF com as três tabelas que o comando confere, no formato do pdftotext."""
    soma = sum(l[-1] for l in linhas)
    com_ponto = lambda n: f"{n:,}".replace(",", ".")  # noqa: E731
    quadro = "\n".join(f"{l[4]}        {l[2]}.{l[3]}   {l[5]}   {l[6]}    {com_ponto(l[7])}" for l in linhas)
    return (f"Total das Despesas          {com_ponto(total or soma)}\n\n Código          Especificação           Total\n\n    13       SECRETARIA MUNICIPAL DE SAÚDE        {com_ponto(do_orgao or soma)}\n\n Total      {com_ponto(soma)}\n"
            f"       {orcamento.QUADRO}\nÓrgão:    113 - SAÚDE\n\nUnidade:       1 - FUNDO DE SAÚDE\n{quadro}\nTotal por Fonte\nTotal:       {com_ponto(da_unidade or soma)}\n\nTotal Geral:      {com_ponto(soma)}\n")


def test_a_lei_entra_no_lugar_do_projeto_e_o_comando_diz_o_que_mudou(tmp_path):
    arquivo = _arquivo(tmp_path)
    mais_caro = [*CONTINUA[:-1], 250]
    feito = orcamento.gravar_do_texto("2027", _pdf([mais_caro, SAIU]), situacao="lei", data="30/12/2026", origem="Lei 1/2026", arquivo=arquivo)
    guardado = orcamento._do_arquivo(arquivo)
    assert guardado["anos"] == {"2026": [CONTINUA, SAIU], "2027": [mais_caro, SAIU]} and guardado["situacao"]["2027"] == {"situacao": "lei", "data": "30/12/2026", "origem": "Lei 1/2026", "total": 350}
    assert feito["comparado"] == "projeto de 2027" and (feito["orgaos"], feito["unidades"]) == (1, 1)
    assert [len(feito["mudou"][k]) for k in ("saíram", "entraram", "mudaram de valor")] == [1, 1, 1] and "de 100 para 250" in feito["mudou"]["mudaram de valor"][0]
    with pytest.raises(orcamento.OrcamentoInvalido, match="ja tem a lei"):
        orcamento.gravar_do_texto("2027", _pdf([CONTINUA]), situacao="projeto", data="", origem="", arquivo=arquivo)


@pytest.mark.parametrize(("errado", "diz"), [({"total": 999}, "o total e 999"), ({"do_orgao": 999}, "orgao 13"), ({"da_unidade": 999}, "unidade 1131")])
def test_o_pdf_que_nao_fecha_com_os_proprios_quadros_nao_grava(tmp_path, errado, diz):
    arquivo = _arquivo(tmp_path)
    antes = arquivo.read_text(encoding="utf-8")
    with pytest.raises(orcamento.OrcamentoInvalido, match=diz):
        orcamento.gravar_do_texto("2027", _pdf([CONTINUA], **errado), situacao="lei", data="", origem="", arquivo=arquivo)
    assert arquivo.read_text(encoding="utf-8") == antes
