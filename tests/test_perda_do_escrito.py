"""O que a pessoa escreve em Complete o pedido não se perde, e o endereço da página recusada continua levando à compra dela (28/12/2026)."""
from __future__ import annotations

import contextlib
import itertools
import re
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from contato import db, tela_dos_acessos
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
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
    r = tratar(fonte, "/completar", "POST", voltou | {"token": tok(saude), "processo": pedido, "acao": "seguir", "motivo": "O motivo confirmado.", "dotacao": "registro"}, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado[^<]*", r["body"])
    corpo = _abre(fonte, saude, pedido)
    assert _campos(corpo)["motivo"] == "O motivo confirmado." and "ainda não foi confirmado" not in corpo
    con.rollback()
    con.execute("RESET ROLE")
    guardados = con.execute("SELECT campos FROM rascunho_do_complemento").fetchall()
    assert len(guardados) == 1 and "motivo" not in str(guardados)


def test_a_recusa_tambem_guarda_e_o_rascunho_so_leva_campo_da_pagina(con, fonte, saude, pedido):  # noqa: F811
    ruim = _campos(_abre(fonte, saude, pedido)) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "data": "01/01/2020", "motivo": "O motivo da recusa."}      # quem segue sem preencher não é recusada por um campo (02/01/2027)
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


def _a_colega_confirma(fonte, pedido):  # noqa: F811
    colega = sessao_de(fonte, "central")
    dela = _campos(_abre(fonte, colega, pedido))
    r = tratar(fonte, "/completar", "POST", dela | {"token": tok(colega), "processo": pedido, "acao": "seguir", "motivo": "O motivo da colega.", "dotacao": "registro", "endereco": "Rua da Colega, 10",
                                                     "partes": "1", "prazo_dias": "10"}, sessao=colega)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado[^<]*", r["body"])


@pytest.mark.parametrize("passo", [0, 1], ids=["no mesmo segundo", "com segundos entre uma e outra"])
@pytest.mark.parametrize("quando", ["só antes da colega", "antes e depois da colega", "só depois da colega"])
def test_o_rascunho_avisa_que_a_colega_confirmou(fonte, saude, pedido, monkeypatch, quando, passo):  # noqa: F811
    """A hora não decide: a página aberta grava o rascunho de novo a cada pausa, quem a abriu antes pode começar a escrever só depois da colega, e o banco guarda só o segundo."""
    comeco, vezes = datetime.fromisoformat(db.agora_iso()), itertools.count()
    monkeypatch.setattr(db, "agora_iso", lambda: (comeco + timedelta(seconds=passo * next(vezes))).isoformat(timespec="seconds"))
    if quando != "só depois da colega":
        _guarda(fonte, saude, pedido, **ESCRITO)
    _a_colega_confirma(fonte, pedido)
    if quando != "só antes da colega":
        _guarda(fonte, saude, pedido, **ESCRITO)
    corpo = _abre(fonte, saude, pedido)
    assert _campos(corpo)["motivo"] == "O motivo que ela escreveu." and "Outra pessoa confirmou este pedido" in corpo


def test_o_aviso_da_colega_so_sai_na_parte_que_vale_como_ela_confirmou(fonte, saude, pedido):  # noqa: F811
    _a_colega_confirma(fonte, pedido)
    dela = _campos(_abre(fonte, saude, pedido)) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "motivo": "O motivo da secretaria."}
    assert tratar(fonte, "/completar", "POST", dela, sessao=saude)["statusCode"] == 303
    _guarda(fonte, saude, pedido, **ESCRITO)                                        # o motivo já é dela, e não troca nada da colega
    corpo = _abre(fonte, saude, pedido)
    assert "ainda não foi confirmado" in corpo and "Outra pessoa confirmou" not in corpo
    _guarda(fonte, saude, pedido, **ESCRITO, endereco="Rua da Pessoa, 77")          # o endereço é o da colega
    assert "Outra pessoa confirmou este pedido" in _abre(fonte, saude, pedido)


def test_sem_a_tabela_do_rascunho_a_pagina_abre_recusa_e_confirma(con, fonte, saude, pedido):  # noqa: F811
    """Entre a troca do código e a migração 0072 a tabela não existe. A página segue no ar, e só não guarda rascunho."""
    con.execute("DROP TABLE rascunho_do_complemento")
    con.commit()
    campos = _campos(_abre(fonte, saude, pedido)) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "motivo": "O motivo da secretaria.", "dotacao": "registro", "endereco": "Rua Dois, 225",
                                                     "partes": "1", "prazo_dias": "10"}
    assert _guarda(fonte, saude, pedido, **ESCRITO)["statusCode"] == 404              # a página recebe a recusa e tenta de novo em 10 segundos
    assert tratar(fonte, "/completar", "POST", campos | {"data": "01/01/2020", "acao": "confirmar"}, sessao=saude)["statusCode"] == 400
    assert tratar(fonte, "/completar", "POST", campos, sessao=saude)["statusCode"] == 303
    assert _campos(_abre(fonte, saude, pedido))["motivo"] == "O motivo da secretaria."


def test_a_tela_que_troca_antes_da_funcao_do_banco_abre_recusa_e_confirma(fonte, saude, pedido, monkeypatch):  # noqa: F811
    """Na publicação a tela troca uns 11 segundos antes da função do banco. A de antes não manda a última linha gravada nem o rascunho, e não tem a operação que o guarda."""
    do_banco, de_antes = fonte._chamar, tuple(op for op in compras_banco.OPERACOES if op != "complemento.rascunho")

    def chamar(op, argumentos, **mais):
        try:
            compras_banco.operacao({"op": op}, de_antes)
        except ValueError as erro:
            raise tela.FonteIndisponivel(f"{type(erro).__name__}: {erro}") from None
        assert op != "complemento.confirmar" or "visto" not in argumentos              # a de antes recusa o campo que não conhece
        resposta = do_banco(op, argumentos, **mais)
        return {k: v for k, v in resposta.items() if k not in ("visto", "rascunho")} if op == "complemento.ler" else resposta
    monkeypatch.setattr(fonte, "_chamar", chamar)
    aberta = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)
    assert aberta["statusCode"] == 200 and 'name="visto"' not in aberta["body"]
    campos = _campos(aberta["body"]) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "motivo": "O motivo da secretaria.", "dotacao": "registro", "endereco": "Rua Dois, 225", "partes": "1",
                                        "prazo_dias": "10"}
    assert _guarda(fonte, saude, pedido, **ESCRITO)["statusCode"] == 404              # a página recebe a recusa e tenta de novo em 10 segundos
    recusada = tratar(fonte, "/completar", "POST", campos | {"data": "01/01/2020", "acao": "confirmar"}, sessao=saude)
    assert recusada["statusCode"] == 400 and _campos(recusada["body"])["motivo"] == "O motivo da secretaria."
    assert tratar(fonte, "/completar", "POST", campos, sessao=saude)["statusCode"] == 303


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


def _do_formulario(corpo):
    return _campos(corpo) | {"visto": re.search(r'name="visto" value="(\d+)"', corpo)[1]}


def _confirma(fonte, sessao, numero, campos, **muda):  # noqa: F811
    return tratar(fonte, "/completar", "POST", campos | {"token": tok(sessao), "processo": numero, "acao": "seguir", "dotacao": "registro", **muda}, sessao=sessao)


def test_quem_abriu_antes_da_colega_e_avisada_uma_vez_ao_confirmar(fonte, saude, pedido):  # noqa: F811
    """A aba aberta antes confirma sem passar pela página nova. O aviso vem antes de qualquer outra recusa, e o clique seguinte vale."""
    aba = _do_formulario(_abre(fonte, saude, pedido)) | {"motivo": "O motivo da secretaria.", "endereco": "Rua da Secretaria, 20", "partes": "1", "prazo_dias": "10"}
    _a_colega_confirma(fonte, pedido)
    r = _confirma(fonte, saude, pedido, aba, data="01/01/2020")
    assert r["statusCode"] == 400 and "Nada foi gravado: outra pessoa confirmou este pedido" in r["body"] and _campos(r["body"])["motivo"] == "O motivo da secretaria."
    assert _campos(_abre(fonte, sessao_de(fonte, "central"), pedido))["motivo"] == "O motivo da colega."
    assert _confirma(fonte, saude, pedido, _do_formulario(r["body"]), data="31/12/2099")["statusCode"] == 303
    assert _campos(_abre(fonte, sessao_de(fonte, "central"), pedido))["motivo"] == "O motivo da secretaria."


def test_quem_abriu_depois_da_colega_confirma_direto(fonte, saude, pedido):  # noqa: F811
    _a_colega_confirma(fonte, pedido)
    assert _confirma(fonte, saude, pedido, _do_formulario(_abre(fonte, saude, pedido)), motivo="O motivo da secretaria.")["statusCode"] == 303
    assert _confirma(fonte, saude, pedido, _do_formulario(_abre(fonte, saude, pedido)), motivo="Outro motivo da secretaria.")["statusCode"] == 303


@contextlib.contextmanager
def _o_dono(con, papel):  # noqa: F811
    """O dono do banco prepara e confere, e depois a conexão volta ao usuário do ar."""
    con.commit()
    con.execute("RESET ROLE")
    yield
    con.execute(f'SET ROLE "{papel}"')
    con.commit()


def test_o_rascunho_esquecido_sai_na_rotina_do_dia(con, fonte, saude, pedido, como_no_ar):  # noqa: F811
    """Pelo usuário do ar, que não apaga em tabela nenhuma: sai o que passou de 30 dias sem ninguém mexer e o de conta apagada, e o da compra apagada sai junto com ela."""
    colega, ha = sessao_de(fonte, "central"), lambda dias: (datetime.now(UTC) - timedelta(days=dias)).isoformat(timespec="seconds")

    def rotina():
        saiu = compras_banco.executar(con, "teste.do_dia", {})["sairam_dos_rascunhos"]
        with _o_dono(con, como_no_ar):
            return saiu, [linha["email"].split("@")[0] for linha in con.execute("SELECT email FROM rascunho_do_complemento r JOIN usuario u ON u.id = r.usuario_id ORDER BY email").fetchall()]
    for sessao in (saude, colega):
        assert _guarda(fonte, sessao, pedido, **ESCRITO)["statusCode"] == 200
    with _o_dono(con, como_no_ar):
        con.execute("UPDATE rascunho_do_complemento SET gravado_em = %s", (ha(29),))
    assert rotina() == (0, ["central", "saude"])
    with _o_dono(con, como_no_ar):
        con.execute("UPDATE rascunho_do_complemento SET gravado_em = %s WHERE usuario_id = (SELECT id FROM usuario WHERE email = 'saude@teste.invalid')", (ha(31),))
    assert rotina() == (1, ["central"])
    assert _guarda(fonte, saude, pedido, **ESCRITO)["statusCode"] == 200                  # quem voltou a escrever começa outro
    with _o_dono(con, como_no_ar):
        con.execute("SELECT apagar_conta(id, %s) FROM usuario WHERE email = 'central@teste.invalid'", (ha(0),))
    assert rotina() == (1, ["saude"])
    with _o_dono(con, como_no_ar):
        con.execute("UPDATE processo SET referencia = 'TESTE-1' WHERE id = %s", (pedido,))
        con.execute("SELECT apagar_dado_de_teste()")
        assert not con.execute("SELECT 1 FROM processo WHERE id = %s", (pedido,)).fetchall()
    assert rotina() == (0, [])


def test_a_rotina_do_dia_nao_cai_antes_da_migracao_do_rascunho(con):  # noqa: F811
    con.execute("DROP FUNCTION limpar_rascunho_do_complemento()")
    con.execute("DROP TABLE rascunho_do_complemento")
    con.commit()
    assert compras_banco.executar(con, "teste.do_dia", {})["sairam_dos_rascunhos"] == 0
