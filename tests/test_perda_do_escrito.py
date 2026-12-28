"""O que a pessoa escreve em Complete o pedido não se perde, e o endereço da página recusada continua levando à compra dela (28/12/2026)."""
from __future__ import annotations

import re
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import tela_dos_acessos
from contato import tela_do_piloto as tela
from tests.test_complemento_pela_tela import _campos, como_no_ar, pedido, saude  # noqa: F401 - peças de teste de lá
from tests.test_pedido_pelo_catalogo import BASE, SEGREDO, con, fonte, sessao_de, tok, tratar  # noqa: F401

ESCRITO = {"motivo": "O motivo que ela escreveu.", "data": "31/12/2099", "prioridade": "alta", "vinculo": ""}


def _guarda(fonte, sessao, numero, **campos):  # noqa: F811
    return tratar(fonte, "/completar", "POST", {"token": tok(sessao), "processo": numero, "acao": "rascunho", **campos}, sessao=sessao)


def _abre(fonte, sessao, numero):  # noqa: F811
    return tratar(fonte, "/completar", consulta=f"processo={numero}", sessao=sessao)["body"]


def test_o_que_ela_escreveu_volta_em_outro_aparelho_ate_ela_confirmar(con, fonte, saude, pedido, como_no_ar):  # noqa: F811
    """Com o usuário do ar no banco. O rascunho é de quem escreveu: a colega que abre a mesma compra não o vê."""
    antes = _campos(_abre(fonte, saude, pedido))
    assert _guarda(fonte, saude, pedido, **ESCRITO)["statusCode"] == 200
    assert _guarda(fonte, saude, pedido, **ESCRITO, endereco="Rua da Pessoa, 77", partes="3")["statusCode"] == 200      # o segundo entra no lugar do primeiro
    corpo = _abre(fonte, sessao_de(fonte, "saude"), pedido)
    voltou = _campos(corpo)
    assert (voltou["motivo"], voltou["endereco"], voltou["partes"], voltou["data"]) == ("O motivo que ela escreveu.", "Rua da Pessoa, 77", "3", "31/12/2099")
    assert (voltou["plano"], voltou["dotacao"], voltou["prazo_dias"]) == (antes["plano"], antes["dotacao"], antes["prazo_dias"])      # o que ela não tocou segue com a sugestão
    assert "motivo" in re.search(r'data-mexeu="([^"]*)"', corpo)[1] and "ainda não foi confirmado" in corpo
    assert "O motivo que ela escreveu." not in _abre(fonte, sessao_de(fonte, "central"), pedido)
    r = tratar(fonte, "/completar", "POST", voltou | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "motivo": "O motivo confirmado.", "dotacao": "registro"}, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado[^<]*", r["body"])
    corpo = _abre(fonte, saude, pedido)
    assert _campos(corpo)["motivo"] == "O motivo confirmado." and "ainda não foi confirmado" not in corpo
    con.rollback()
    con.execute("RESET ROLE")
    guardados = con.execute("SELECT campos FROM rascunho_do_complemento").fetchall()
    assert len(guardados) == 1 and "motivo" not in str(guardados)


def test_a_recusa_tambem_guarda_e_o_rascunho_so_leva_campo_da_pagina(con, fonte, saude, pedido):  # noqa: F811
    ruim = _campos(_abre(fonte, saude, pedido)) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "data": "01/01/2020", "motivo": "O motivo da recusa."}
    assert tratar(fonte, "/completar", "POST", ruim, sessao=saude)["statusCode"] == 400
    assert _campos(_abre(fonte, saude, pedido))["motivo"] == "O motivo da recusa."
    _guarda(fonte, saude, pedido, motivo="Só isto.", feito="sim", qualquer="coisa")
    guardado = con.execute("SELECT campos FROM rascunho_do_complemento").fetchone()["campos"]
    assert guardado == {"motivo": "Só isto."}


def test_a_gravacao_atrasada_nao_passa_por_cima_da_mais_nova_nem_da_confirmacao(fonte, saude, pedido):  # noqa: F811
    """A ordem é a da porta da nuvem (timeEpoch): a gravação que ficou na fila chega ao banco depois, e não muda nada."""
    quem, agora = 1, int(time.time() * 1000)
    fonte.guardar_rascunho(quem, int(pedido), {"motivo": "O mais novo."}, agora)
    fonte.guardar_rascunho(quem, int(pedido), {"motivo": "O atrasado."}, agora - 5000)
    assert fonte.complemento(quem, int(pedido))["rascunho"]["campos"] == {"motivo": "O mais novo."}


def test_o_rascunho_de_antes_da_confirmacao_da_colega_avisa(con, fonte, saude, pedido):  # noqa: F811
    _guarda(fonte, saude, pedido, **ESCRITO)
    colega = sessao_de(fonte, "central")
    dela = _campos(_abre(fonte, colega, pedido))
    con.execute("UPDATE rascunho_do_complemento SET gravado_em = '2026-01-01T00:00:00+00:00'")
    con.commit()
    r = tratar(fonte, "/completar", "POST", dela | {"token": tok(colega), "processo": pedido, "acao": "confirmar", "motivo": "O motivo da colega.", "dotacao": "registro", "endereco": "Rua da Colega, 10", "partes": "1", "prazo_dias": "10"}, sessao=colega)
    corpo = _abre(fonte, saude, pedido)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado[^<]*", r["body"])
    assert _campos(corpo)["motivo"] == "O motivo que ela escreveu." and "outra pessoa confirmou este pedido" in corpo
    _guarda(fonte, saude, pedido, **{**ESCRITO, "motivo": "O motivo que ela escreveu, e mais uma letra."})      # ela continua escrevendo na aba de antes, e o aviso continua
    assert "outra pessoa confirmou este pedido" in _abre(fonte, saude, pedido)


@pytest.mark.parametrize(("rota", "mais"), [("completar", {}), ("publicar", {}), ("documento", {"tipo": "estudo_tecnico"}), ("precos", {}), ("liberacoes", {}), ("compra", {})])
def test_a_sessao_que_acaba_no_envio_volta_a_compra(fonte, saude, pedido, rota, mais):  # noqa: F811
    vencida = tela.abrir_sessao(SEGREDO, 1, time.time() - 9 * 3600)
    destino = tratar(fonte, f"/{rota}", "POST", {"processo": pedido, "motivo": "texto", **mais}, sessao=vencida)["headers"]["location"]
    volta = urlsplit(parse_qs(urlsplit(destino).query)["volta"][0])
    assert volta.path == f"{BASE}/{rota}" and {k: v[0] for k, v in parse_qs(volta.query).items()} == {"processo": str(pedido), **mais}
    assert "texto" not in destino


def test_o_endereco_da_pagina_recusada_tem_o_numero_da_compra(fonte, saude, pedido):  # noqa: F811
    """O navegador fica no endereço do envio quando a resposta é uma recusa. Sem o número, a volta da entrada dava em Página não encontrada."""
    for rota in ("completar", "compra"):
        corpo = tratar(fonte, f"/{rota}", consulta=f"processo={pedido}", sessao=saude)["body"]
        envios = [a for a in re.findall(r'<form[^>]*method="post"[^>]*action="([^"]*)"', corpo) if not a.endswith("/sair")]
        assert envios and all(f"?processo={pedido}" in a for a in envios), envios


def test_a_sessao_que_caiu_nao_diz_que_a_compra_andou():
    linha = {"o_que": "recusado", "pagina": "compras", "detalhe": "acesso-fechado", "resposta": 303}
    assert "andado" not in tela_dos_acessos.frase(linha, {}) and "o acesso foi bloqueado ou a senha foi trocada" in tela_dos_acessos.frase(linha, {})
    assert tela_dos_acessos.frase({**linha, "pagina": "compra", "detalhe": ""}, {}).endswith("porque a compra já tinha andado")
