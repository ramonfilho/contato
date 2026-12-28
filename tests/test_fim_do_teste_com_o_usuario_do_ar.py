"""O que caiu na terceira conferência do pacote 436, com o login do ar (compras_app) e as permissões que a publicação dá a ele (27/12/2026).

As outras operações do pacote rodam com o mesmo usuário nos testes de cada página, por tests/usuario_do_ar.py. Aqui a conexão é a da própria função do banco, aberta com a senha dela."""
from __future__ import annotations

import datetime as dt
import os
import uuid

import pytest

from contato import acesso_do_piloto as acesso
from contato import db
from contato.lambdas import confere_agendados
from tests.test_compra_em_andamento import SENHA, banco, certo, chamar, piloto  # noqa: F401


@pytest.fixture
def bring(banco):  # noqa: F811
    return acesso.criar_usuario(banco, prefeitura="contagem", email="bring@x.example", nome="Rui da Bring", papel="central", senha_clara=SENHA, ve_custo=True)


def test_a_pagina_dados_do_teste_abre_e_o_aviso_dos_sete_dias_sai_com_a_secretaria_de_cada_conta(bring):
    contas = certo("teste.estado", usuario_id=bring)
    assert contas["prefeitura"] == "Prefeitura de Contagem"
    de_quem = {c["nome"]: c["secretaria"] for c in contas["contas"]}
    assert de_quem["Carla Central"] == "Setor de compras" and "Saúde" in de_quem["Sara Saúde"] and "Obras" in de_quem["Otto Obras"]
    acabou = (dt.datetime.now(db.FUSO).date() - dt.timedelta(days=24)).isoformat()
    assert certo("teste.marcar", usuario_id=bring, terminou_em=acabou)["terminou_em"] == acabou
    assert certo("teste.apagar", usuario_id=bring, palavra="APAGAR") == {"recusado": "o aviso dos sete dias ainda não saiu, e sem ele nada sai"}
    mensagens = []
    rotina = lambda: confere_agendados.do_dia_do_piloto("banco", lambda *m: mensagens.append(m) or {"MessageId": uuid.uuid4().hex}, lambda _funcao, evento: chamar(**evento))  # noqa: E731
    assert rotina()["avisos_do_teste"] == 1 and rotina()["avisos_do_teste"] == 0
    assert len(mensagens) == 1 and "Prefeitura de Contagem" in mensagens[0][1] and f"- Sara Saúde, {de_quem['Sara Saúde']}" in mensagens[0][1]
    assert certo("teste.estado", usuario_id=bring)["avisado_em"]


def test_a_regra_nova_so_le_e_so_as_secretarias_da_prefeitura_dita(banco):  # noqa: F811
    contagem = banco.execute("SELECT id FROM prefeitura").fetchone()["id"]
    outra = banco.execute("INSERT INTO prefeitura (slug, nome) SELECT 'outra', 'Outra' RETURNING id").fetchone()["id"]
    todas = banco.execute("SELECT count(*) AS n FROM secretaria WHERE prefeitura_id = %s", (contagem,)).fetchone()["n"]
    app = db.conectar_restrito("compras", os.environ["CONTATO_COMPRAS_BANCO_URL"])
    quantas = lambda con: con.execute("SELECT count(*) AS n FROM secretaria").fetchone()["n"]  # noqa: E731
    try:
        assert quantas(app) == 0
        with acesso.leitura_do_sistema(app, "fim_do_teste", contagem) as v:
            assert quantas(v) == todas > 0 and [p["id"] for p in v.execute("SELECT id FROM prefeitura")] == [contagem]
        with acesso.leitura_do_sistema(app, "fim_do_teste", outra) as v:
            assert quantas(v) == 0
        with db.escrever(app):
            app.execute("SELECT set_config('app.papel', 'fim_do_teste', true), set_config('app.prefeitura_id', %s, true)", (str(contagem),))
            assert app.execute("UPDATE secretaria SET nome = 'x'").rowcount == 0
        assert quantas(app) == 0      # fora da transação, a permissão acaba
    finally:
        app.close()


def test_a_tentativa_de_entrar_com_email_fora_do_cadastro_aparece_para_quem_administra(banco, bring):  # noqa: F811
    linha = {"pedido": str(uuid.uuid4()), "quando": dt.datetime.now(dt.timezone.utc).timestamp(), "o_que": "nao-entrou", "pagina": "entrar", "resposta": 401, "endereco": "203.0.113.9"}
    assert certo("registro_de_acesso.gravar", **linha) == {"gravou": True}
    assert [x["endereco"] for x in certo("registro_de_acesso.ler", usuario_id=bring)["linhas"]] == ["203.0.113.9"]
