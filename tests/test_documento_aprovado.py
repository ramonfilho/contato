"""O documento aprovado não muda (migração 0073): o PDF fica guardado como saiu, com quem pediu e quem aprovou, e sai igual depois de a conta ser apagada ou de o modelo mudar (28/12/2026)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import zipfile

import psycopg
import pytest

from contato import documento_aprovado, documento_em_pdf, papel_da_compra
from tests.test_baixar_e_avisos_pela_tela import uma_conexao  # noqa: F401
from tests.test_compra_em_andamento import abrir, andar, ate, banco, escolher, escrever, papel, piloto, quem  # noqa: F401
from tests.test_documento_em_pdf import paginas
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401

ATE_A_REQUISICAO = ("pedido", "estudo_tecnico", documento_em_pdf.MAPA, "termo_de_referencia", "requisicao")


@pytest.fixture
def com_cargo(banco, quem):  # noqa: F811
    banco.execute("UPDATE usuario SET cargo = 'Analista de compras', matricula = '445566' WHERE id = %s", (quem["saude"],))
    banco.execute("UPDATE usuario SET cargo = 'Diretora', matricula = '778899' WHERE id = %s", (quem["central"],))
    return quem


def baixa(site, compra, tipo, pessoa="central"):  # noqa: F811
    r = site.abre(pessoa, "/documento/baixar", f"processo={compra}&tipo={tipo}")
    assert r["statusCode"] == 200, r
    return base64.b64decode(r["body"])


def escrito(pdf):
    return " ".join(" ".join(paginas(pdf, inteira=True)).split())


def apaga(banco, pessoa):  # noqa: F811
    assert banco.execute("SELECT apagar_conta(%s, '2026-12-28T03:00:00') AS r", (pessoa,)).fetchone()["r"]["apagou"] is True


def linhas(banco, tipo):  # noqa: F811
    return banco.execute("SELECT * FROM documento_aprovado WHERE tipo = %s ORDER BY id", (tipo,)).fetchall()


def test_a_conta_apagada_nao_muda_nenhum_documento_aprovado(site, com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "edital")
    outra = abrir(com_cargo["saude"])      # ainda em rascunho
    escolher(com_cargo["saude"], outra)
    escrever(com_cargo["saude"], outra, "estudo_tecnico")
    banco.execute("UPDATE parte_do_documento SET texto = 'Quem fez foi Sara Saúde.'")
    antes = {t: baixa(site, compra, t) for t in ATE_A_REQUISICAO}
    apaga(banco, com_cargo["saude"])
    for tipo, pdf in antes.items():
        assert baixa(site, compra, tipo) == pdf, tipo
        assert "Sara Saúde" in escrito(pdf) and "445566" in escrito(pdf), tipo
        l = linhas(banco, tipo)[-1]
        assert bytes(l["arquivo"]) == pdf and l["impressao_digital"] == hashlib.sha256(pdf).hexdigest()
        assert (l["pediu"]["nome"], l["pediu"]["cargo"], l["pediu"]["matricula"]) == ("Sara Saúde", "Analista de compras", "445566") and l["pediu_em"]
        assert (l["aprovou"]["nome"], l["aprovou"]["cargo"]) == ("Carla Central", "Diretora") and l["aprovou_em"]
    # o texto do estudo aprovado diz o nome na página também, e o botão de baixar todos leva os mesmos arquivos
    assert [l["p"] for l in banco.execute("SELECT DISTINCT processo_id AS p FROM parte_do_documento WHERE texto = 'Quem fez foi Sara Saúde.'").fetchall()] == [compra], "o rascunho perde o nome, e o aprovado não"
    with zipfile.ZipFile(io.BytesIO(baixa(site, compra, "todos"))) as z:
        assert [z.read(n) for n in z.namelist()][:5] == list(antes.values())


def test_o_modelo_do_documento_que_muda_nao_muda_o_aprovado(site, com_cargo, monkeypatch):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "requisicao")
    escrever(com_cargo["saude"], compra, "requisicao")
    antes = {t: baixa(site, compra, t) for t in ATE_A_REQUISICAO}
    monkeypatch.setattr(documento_em_pdf, "_monta", lambda *_, **__: b"%PDF-1.4 outro modelo")
    assert [baixa(site, compra, t) == antes[t] for t in ATE_A_REQUISICAO] == [True] * 4 + [False], "só o rascunho segue o modelo novo"


def test_a_conta_apagada_entre_o_envio_e_a_aprovacao(site, com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "termo-de-referencia")
    escrever(com_cargo["saude"], compra, "termo_de_referencia")
    andar(com_cargo["saude"], compra, "termo-de-referencia", "enviou", "secretaria")
    apaga(banco, com_cargo["saude"])
    andar(com_cargo["central"], compra, "termo-de-referencia", "aprovou", "compras")
    termo = escrito(baixa(site, compra, "termo_de_referencia"))
    assert "Nome: Sara Saúde" in termo and "Matrícula: 445566" in termo


def test_o_termo_devolvido_e_aprovado_de_novo_ganha_outro_arquivo(site, com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "requisicao")
    escrever(com_cargo["saude"], compra, "requisicao")
    andar(com_cargo["saude"], compra, "requisicao", "enviou", "secretaria")
    andar(com_cargo["central"], compra, "requisicao", "devolveu", "compras", motivo="Falta a dotação.")
    assert "Rascunho" in escrito(baixa(site, compra, "requisicao")) and linhas(banco, "requisicao") == []      # a devolvida é rascunho, e o nome sai dela com a conta
    andar(com_cargo["saude"], compra, "requisicao", "enviou", "secretaria")
    andar(com_cargo["central"], compra, "requisicao", "aprovou", "compras")
    primeiro = baixa(site, compra, "requisicao")
    andar(com_cargo["central"], compra, "requisicao", "devolveu", "orcamento", motivo="Não há dinheiro neste ano.", liberacao=papel("nao_ha_dinheiro"))
    assert "Rascunho" in escrito(baixa(site, compra, "requisicao"))
    andar(com_cargo["saude"], compra, "requisicao", "enviou", "secretaria")
    assert baixa(site, compra, "requisicao") and linhas(banco, "requisicao")[-1]["arquivo"] is None      # espera a resposta: nada guardado ainda
    andar(com_cargo["central"], compra, "requisicao", "aprovou", "compras")
    segundo = baixa(site, compra, "requisicao")
    assert segundo == baixa(site, compra, "requisicao") and [bytes(l["arquivo"]) for l in linhas(banco, "requisicao")] == [primeiro, segundo]


def test_a_aprovacao_antiga_recebe_o_nome_de_hoje_e_o_primeiro_download_guarda(site, com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "edital")
    banco.execute("DELETE FROM documento_aprovado")
    banco.execute("SELECT acompanhar_o_documento(a) FROM andamento_da_compra a ORDER BY a.id")      # o que a migração faz com o que já existe
    assert [l["arquivo"] for t in ATE_A_REQUISICAO for l in linhas(banco, t)] == [None] * 5
    apaga(banco, com_cargo["saude"])
    for tipo in ATE_A_REQUISICAO:
        pdf = baixa(site, compra, tipo)
        assert "Sara Saúde" in escrito(pdf) and "445566" in escrito(pdf) and baixa(site, compra, tipo) == pdf, tipo


def test_o_erro_ao_guardar_nao_derruba_a_aprovacao(site, com_cargo, banco, monkeypatch):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    with monkeypatch.context() as m:
        m.setattr(papel_da_compra, "escrever", lambda *_: 1 / 0)
        ate(com_cargo["saude"], com_cargo["central"], compra, "pesquisa-de-precos")
    assert [l["arquivo"] for l in linhas(banco, "estudo_tecnico")] == [None]
    assert baixa(site, compra, "estudo_tecnico") == bytes(linhas(banco, "estudo_tecnico")[0]["arquivo"])


def test_ninguem_troca_o_arquivo_nem_cria_a_aprovacao_a_mao(com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "pesquisa-de-precos")
    with psycopg.connect(os.environ["CONTATO_COMPRAS_BANCO_URL"]) as app:      # o usuário do ar
        for ordem in ("UPDATE documento_aprovado SET arquivo = 'x', impressao_digital = encode(sha256('x'), 'hex')", "UPDATE documento_aprovado SET aprovou = '{\"nome\": \"Outra\"}'",
                      "INSERT INTO documento_aprovado (envio_id, tipo, pediu, pediu_em, assina) SELECT envio_id, 'edital', pediu, pediu_em, assina FROM documento_aprovado LIMIT 1", "DELETE FROM documento_aprovado"):
            with pytest.raises(psycopg.Error):
                mudou = app.execute(ordem).rowcount
                assert mudou == 0
                raise psycopg.Error("nenhuma linha mudou")
            app.rollback()
    with pytest.raises(psycopg.Error, match="nao muda"):
        banco.execute("UPDATE documento_aprovado SET pediu_em = 'x'")
    banco.rollback()
    assert compra


def test_a_saida_dos_dados_do_teste_leva_os_arquivos_e_o_nome(com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "edital")
    prefeitura = banco.execute("SELECT prefeitura_id FROM usuario WHERE id = %s", (com_cargo["central"],)).fetchone()["prefeitura_id"]
    banco.execute("UPDATE usuario SET ve_custo = true WHERE id = %s", (com_cargo["central"],))
    banco.execute("ALTER TABLE fim_do_teste DISABLE TRIGGER USER")
    banco.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em, avisado_em, aviso_mensagem) VALUES (%s, current_date - 40, now() - interval '20 days', 'm') "
                  "ON CONFLICT (prefeitura_id) DO UPDATE SET terminou_em = EXCLUDED.terminou_em, avisado_em = EXCLUDED.avisado_em, aviso_mensagem = 'm'", (prefeitura,))
    banco.execute("SELECT apagar_dados_do_teste(%s, %s, '2026-12-28T03:00:00')", (prefeitura, com_cargo["central"]))
    assert banco.execute("SELECT count(*) AS n FROM documento_aprovado").fetchone()["n"] == 0
    partes = json.dumps([dict(l) for l in banco.execute("SELECT texto, quadros FROM parte_do_documento").fetchall()], ensure_ascii=False)
    assert "Sara Saúde" not in partes and partes != "[]"


def test_o_edital_ganha_o_arquivo_na_autorizacao(site, com_cargo, banco):  # noqa: F811
    compra = abrir(com_cargo["saude"])
    ate(com_cargo["saude"], com_cargo["central"], compra, "aprovacoes")
    assert documento_aprovado.assinaturas(banco, com_cargo["central"], compra).get("edital") is None and [l["aprovou"] for l in linhas(banco, "edital")] == [None]      # enviado, à espera da autoridade
    andar(com_cargo["central"], compra, "aprovacoes", "aprovou", "juridico", liberacao=papel("favoravel"))
    andar(com_cargo["central"], compra, "aprovacoes", "aprovou", "autoridade", liberacao=papel("autorizada"))
    for tipo in ("edital", "minuta_do_contrato"):
        pdf = baixa(site, compra, tipo)
        assert pdf == baixa(site, compra, tipo) == bytes(linhas(banco, tipo)[-1]["arquivo"]), tipo
