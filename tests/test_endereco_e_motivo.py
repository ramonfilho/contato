"""O endereço da entrega e o motivo mudam até a compra ficar pronta para publicar, e o documento já aprovado não muda sozinho (contato/endereco_e_motivo.py)."""
from __future__ import annotations

import datetime as dt
import html
import re

import pytest

from contato import acesso_do_piloto as acesso
from contato import complemento_do_pedido, db, etapas_da_compra, troca_do_dado
from tests.test_consertos_do_qa import NUMEROS
from tests.test_dotacao_da_compra import VELHA, aberta, compra, envia_e_aprova, guardado, lei, lida, no_edital  # noqa: F401 - a requisição pronta
from tests.test_papel_so_sai_completo import baixa, no_pdf
from tests.test_requisicao_e_liberacoes import ate_os_numeros, banco, certo, chamar, com_precos, documento, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

MOTIVO, NOVO = {"motivo": "A unidade nova precisa.", "aconteceu": "", "outro": ""}, "Avenida das Flores, 900, galpão 2"


@pytest.fixture
def relogio(monkeypatch):
    """Cada passo do teste um minuto depois do outro: a hora gravada vai até o segundo, e é ela que diz o que veio antes da aprovação."""
    agora = [dt.datetime.fromisoformat(db.agora_iso())]

    def anda():
        agora[0] += dt.timedelta(minutes=1)
        monkeypatch.setattr(db, "agora_iso", lambda: agora[0].isoformat())
    return anda


def troca(usuario, n, endereco=NOVO, **motivo):
    return chamar("complemento.trocar_endereco", usuario_id=usuario, processo_id=n, endereco=endereco, motivo=MOTIVO | motivo)["resultado"]


def _espalha_as_horas(banco, n):  # noqa: F811
    """A fixture grava tudo no mesmo segundo. O complemento passa a ser de uma hora antes, como numa compra de verdade."""
    antes = (dt.datetime.fromisoformat(db.agora_iso()) - dt.timedelta(hours=1)).isoformat()
    with db.escrever(banco):
        banco.execute("ALTER TABLE complemento_do_pedido DISABLE TRIGGER USER")
        banco.execute("UPDATE complemento_do_pedido SET gravado_em = %s WHERE processo_id = %s", (antes, n))
        banco.execute("ALTER TABLE complemento_do_pedido ENABLE TRIGGER USER")


def test_depois_dos_precos_os_dois_mudam_o_aprovado_fica_igual_e_a_pagina_diz_qual_e(banco, quem, compra, site, relogio):  # noqa: F811
    _espalha_as_horas(banco, compra)
    era = guardado(banco, compra)
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "Documento do pedido" in pagina and 'name="endereco"' in pagina and 'name="motivo"' in pagina
    assert not any(f'name="{c}"' in pagina for c in ("data", "partes", "prazo_dias", "plano", "dotacao")), "só os dois mudam"
    assert all(x in pagina for x in ("A contratação precisa estar pronta até 15/03/2027.", "Uma vez só, em até 15 dias úteis.", 'class="so-para-ler" data-assunto="plano"', 'class="so-para-ler" data-assunto="dotacao"')), "o resto se lê"
    assert "Mudar o endereço ou o motivo" in site.pagina("saude", "/compra", f"processo={compra}")
    relogio()
    r = site.abre("saude", "/completar", campos={"processo": str(compra), "acao": "confirmar", "endereco": NOVO, "motivo": "O prédio antigo fechou e a equipe mudou.", "aconteceu": "", "outro": ""})
    assert r["statusCode"] == 303 and f"/documento?processo={compra}&tipo=requisicao" in r["headers"]["location"], "o botão é o Continuar a compra, e leva à etapa em que ela está"
    assert guardado(banco, compra) == era, "nenhum documento escrito muda sozinho"
    p = lida(quem, compra)["pedido"]
    assert p["entrega"]["endereco"] == NOVO and p["entrega"]["prazo_dias"] == 15 and p["motivo"]["motivo"] == "O prédio antigo fechou e a equipe mudou." and p["motivo"]["data"] == "2027-03-15"
    depois = site.pagina("saude", "/compra", f"processo={compra}")
    for nome in ("Estudo técnico", "Termo de referência"):
        assert f"<strong>{nome}:</strong> já foi aprovado e não mudou sozinho. Ele foi enviado quando o endereço era “Rua A, 10”." in depois
        assert f"<strong>{nome}:</strong> já foi aprovado e não mudou sozinho. Ele foi enviado quando o motivo era “A unidade nova precisa.”." in depois
    assert "<strong>Requisição:</strong>" not in depois, "a requisição ainda não foi enviada"
    for do_pedido in (site.pagina("saude", "/completar", f"processo={compra}"), " ".join(no_pdf(baixa(site, "saude", compra, "pedido")).split())):
        assert NOVO in do_pedido and "O prédio antigo fechou" in do_pedido


def test_muda_em_toda_etapa_ate_os_numeros_e_para_quando_a_compra_esta_pronta(banco, com_precos, lei, quem, site, monkeypatch):  # noqa: F811
    import tests.test_requisicao_e_liberacoes as r
    monkeypatch.setattr(r, "abrir", lambda _u: aberta(banco, quem, {"codigo": VELHA}))
    n = ate_os_numeros(quem)
    assert etapas_da_compra.situar(lida(quem, n))["momento"] == "numeros"
    for k, pessoa in enumerate(("saude", "central")):
        assert troca(quem[pessoa], n, f"Rua Nova, {k + 100}")["mudou"] == ["entrega"]
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=n, campos=NUMEROS)
    assert "pronta para publicar" in troca(quem["saude"], n, "Rua Tarde Demais, 1")["recusado"]
    assert lida(quem, n)["pedido"]["entrega"]["endereco"] == "Rua Nova, 101"
    assert "Os dados deste pedido não mudam mais." in site.pagina("saude", "/completar", f"processo={n}") and "Mudar o endereço ou o motivo" not in site.pagina("saude", "/compra", f"processo={n}")
    assert "O endereço e o motivo mudam" not in site.pagina("saude", "/completar", f"processo={n}"), "a página não diz as duas coisas"


def test_outra_secretaria_nao_troca_e_o_endereco_pela_metade_e_recusado(quem, compra):  # noqa: F811
    assert "recusado" in troca(quem["obras"], compra) and "a rua e o número" in troca(quem["saude"], compra, "Rua")["recusado"]
    assert lida(quem, compra)["pedido"]["entrega"]["endereco"] == "Rua A, 10"


def test_quem_so_troca_o_endereco_nao_muda_o_motivo(quem, compra):  # noqa: F811
    assert troca(quem["saude"], compra)["mudou"] == ["entrega"] and lida(quem, compra)["pedido"]["motivo"]["motivo"] == MOTIVO["motivo"]
    assert troca(quem["saude"], compra)["mudou"] == []


def _aviso(r):
    achado = re.search(r'Parte do que você escreveu não foi gravada\..*?</div>', html.unescape(r["body"]), re.S)
    return re.sub(r"<[^>]+>", " ", achado[0]) if achado else ""


def test_a_pagina_aberta_antes_dos_precos_volta_com_o_que_a_pessoa_escreveu(quem, compra, site):  # noqa: F811
    """A compra chegou aos preços por outra aba. O endereço e o motivo são gravados, e a página volta dizendo pelo nome cada campo que não foi, com o que a pessoa escreveu."""
    era = lida(quem, compra)["pedido"]
    dela = {"processo": str(compra), "acao": "confirmar", "endereco": NOVO, "motivo": "O prédio antigo fechou.", "data": "20/05/2027", "partes": "3", "cada_dias": "15", "prazo_dias": "40", "prazo_uteis": "0",
            "plano": "fora", "dotacao": "1131.10.301.0016.2111.33903000.01600000"}
    r = site.abre("saude", "/completar", campos=dela)
    vale, aviso = lida(quem, compra)["pedido"], _aviso(r)
    assert r["statusCode"] == 200 and vale["entrega"]["endereco"] == NOVO and vale["motivo"]["motivo"] == "O prédio antigo fechou."
    assert (vale["motivo"]["data"], vale["entrega"]["partes"], vale["entrega"]["prazo_dias"], vale["dotacao"]["verbas"]) == (era["motivo"]["data"], era["entrega"]["partes"], era["entrega"]["prazo_dias"], era["dotacao"]["verbas"])
    for campo, escrito in (("Data", "20/05/2027"), ("Número de entregas", "3, a cada 15 dias"), ("Prazo de cada entrega", "40 dias"), ("Plano anual", "Não"), ("Verba", "1131.10.301.0016.2111.33903000.01600000")):
        assert re.search(rf"{campo}:\s+{re.escape(escrito)}", aviso), (campo, aviso)
    assert "O resto foi gravado." in aviso and "Endereço" not in aviso
    # recusado, nada é gravado, e o aviso continua a dizer o que não muda mais
    r = site.abre("saude", "/completar", campos=dela | {"endereco": "Rua"})
    assert r["statusCode"] == 400 and "Nada foi gravado" in html.unescape(r["body"]) and "20/05/2027" in _aviso(r) and "O resto foi gravado" not in _aviso(r)
    assert lida(quem, compra)["pedido"]["entrega"]["endereco"] == NOVO


def test_a_pagina_aberta_antes_dos_precos_sem_nada_diferente_segue_sem_aviso(quem, compra, site):  # noqa: F811
    p = lida(quem, compra)["pedido"]
    e, dia = p["entrega"], p["motivo"]["data"]
    iguais = {"processo": str(compra), "acao": "confirmar", "endereco": NOVO, "motivo": "O prédio antigo fechou.", "data": f"{dia[8:]}/{dia[5:7]}/{dia[:4]}", "partes": str(e["partes"]), "prazo_dias": str(e["prazo_dias"]),
              "prazo_uteis": "1" if e["prazo_uteis"] else "0", "plano": "fora" if p["linha_do_plano"].get("fora_do_plano") else "sim", "dotacao": p["dotacao"]["verbas"][0]["codigo"]}
    r = site.abre("saude", "/completar", campos=iguais)
    assert r["statusCode"] == 303, _aviso(r)


def test_a_compra_sem_nada_gravado_abre_com_os_campos_para_preencher(com_precos, quem, site):  # noqa: F811
    """Até 02/01/2027 a página dela vinha fechada, e a compra que passou dos preços sem o endereço não tinha mais onde escrevê-lo."""
    from tests.test_requisicao_e_liberacoes import ate_a_requisicao
    n = ate_a_requisicao(quem)
    pagina = site.pagina("saude", "/completar", f"processo={n}")
    assert [c for c in ("motivo", "data", "endereco", "partes", "prazo_dias", "plano") if f'name="{c}"' not in pagina] == []
    assert 'class="so-para-ler" data-assunto="dotacao"' in pagina and ">Trocar a verba</a>" in pagina, "a verba já veio do termo de referência"
    assert "Os dados deste pedido não mudam mais." not in pagina, "a página não diz as duas coisas"
    r = site.abre("saude", "/completar", campos={"processo": str(n), "acao": "seguir", "endereco": NOVO, "partes": "1", "prazo_dias": "15", "prazo_uteis": "1", "aconteceu": "acabou", "motivo": "", "data": "15/03/2027", "plano": "sim"})
    p = lida(quem, n)["pedido"]
    assert r["statusCode"] == 303 and p["entrega"]["endereco"] == NOVO and p["entrega"]["prazo_dias"] == 15 and p["motivo"]["data"] == "2027-03-15" and p["linha_do_plano"]["confirmado"]


def test_o_termo_aprovado_que_diz_o_endereco_antigo_segura_o_edital_e_aparece_pelo_nome(banco, quem, compra, site, relogio):  # noqa: F811
    _espalha_as_horas(banco, compra)
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        termo = lida(quem, compra)["documentos"]["termo_de_referencia"]["id"]
        parte = dict(next(p for p in troca_do_dado.partes_de_agora(a, termo)))
        troca_do_dado.inserir_parte(a, compra, termo, quem["saude"], "sistema", {**parte, "texto": "A entrega será feita na Rua A, 10, em dia útil."})
        regra = {"texto": "Local: Rua A, 10.", "origem": "pedido da secretaria"}
        troca_do_dado.inserir_ficha(a, compra, termo, quem["saude"], "sistema", {"regras": {"local": regra}, "decide": {}, "do_pedido": {"local": regra["texto"]}}, [])
    relogio()
    assert troca(quem["saude"], compra)["mudou"] == ["entrega"]
    relogio()
    no_edital(quem, compra, corpo="O pregão é pelo menor preço.")
    assert "o termo aprovado ainda diz de outro jeito: local da entrega" in chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras")["resultado"]["recusado"]
    do_edital = site.pagina("central", "/documento", f"processo={compra}&tipo=edital")
    assert "Rua A, 10" in do_edital and NOVO in do_edital and "no documento do pedido" in do_edital
    assert any("A entrega será feita na Rua A, 10" in (p["texto"] or "") for p in documento(quem["saude"], compra, "termo_de_referencia")[0]["partes"])


def test_o_pedido_aberto_em_4_de_janeiro_sugere_uma_segunda_feira(banco, quem, lei, monkeypatch):  # noqa: F811
    """A data sugerida no dia do teste com a prefeitura. Noventa dias depois de 04/01/2027 é domingo, 04/04/2027."""
    monkeypatch.setattr(db, "agora_iso", lambda: "2027-01-04T09:00:00-03:00")
    from tests.test_compra_em_andamento import abrir
    c = complemento_do_pedido.ler(banco, quem["saude"], abrir(quem["saude"]))
    assert c["pedido"]["motivo"]["data"] == "2027-04-05" and dt.date(2027, 4, 5).weekday() == 0 and c["ano_da_compra"] == 2027
    assert c["pedido"]["motivo"]["origem"] == "A data sugerida é o primeiro dia útil daqui a 90 dias."


def test_o_historico_diz_quem_trocou_o_endereco_o_motivo_e_a_verba_o_que_era_e_o_que_ficou(banco, quem, compra, site, relogio):  # noqa: F811
    _espalha_as_horas(banco, compra)
    antes = site.pagina("saude", "/compra", f"processo={compra}&painel=historico")
    assert "Mudou o endereço" not in antes and "Mudou o motivo" not in antes and "Mudou a verba" not in antes, "a primeira resposta não é troca"
    relogio()
    assert troca(quem["saude"], compra)["mudou"] == ["entrega"]
    relogio()
    assert troca(quem["central"], compra, NOVO, motivo="O prédio antigo fechou e a equipe mudou.")["mudou"] == ["motivo"]
    relogio()
    assert certo("complemento.trocar_verba", usuario_id=quem["saude"], processo_id=compra, dotacao={"registro_de_precos": True})["mudou"] is True
    assert "recusado" in chamar("complemento.trocar_endereco", usuario_id=quem["obras"], processo_id=compra, endereco="Rua de Outra, 1", motivo=MOTIVO).get("resultado", {"recusado": ""}), "outra_secretaria não troca"
    ditas = lida(quem, compra)["trocas_do_pedido"]
    assert [(x["o_que"], x["usuario_id"]) for x in ditas] == [("o endereço da entrega", quem["saude"]), ("o motivo", quem["central"]), ("a verba", quem["saude"])]
    for onde in ("&painel=historico", ""):          # o painel da lista e o fim da página
        pagina = html.unescape(site.pagina("central", "/compra", f"processo={compra}{onde}"))
        assert f"Era “Rua A, 10”. Ficou “{NOVO}”." in pagina and "Era “A unidade nova precisa.”. Ficou “O prédio antigo fechou e a equipe mudou.”." in pagina, onde
        assert "Mudou a verba" in pagina and "Ficou “registro de preços”." in pagina and re.search(r"Mudou a verba.*?Era “[A-ZÀ-Ú][^“”]*, \d[\d.]+", pagina, re.S) and "Rua de Outra" not in pagina
    assert site.abre("obras", "/compra", f"processo={compra}&painel=historico")["statusCode"] == 404
