"""O que a pessoa escreve numa página da compra e ainda não grava fica no banco, e volta só para ela (guardar_tela, contato/complemento_do_pedido.py)."""
import html
import json
import re

from contato import complemento_do_pedido
from tests.test_compra_em_andamento import abrir, acesso, ate, banco, certo, chamar, papel, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401

FORMA = [["forma_da_compra", "emergencia"], ["motivo_da_forma", "O telhado caiu ontem.\nA chuva entrou."]]


def guarda(quem_e, compra, tela, campos, chegou):
    r = chamar("complemento.rascunho", usuario_id=quem_e, processo_id=compra, tela=tela, campos=campos, chegou=chegou)
    return r.get("resultado", r)


def no_formulario(pagina, nome):
    achado = re.search(rf'data-guarda="{nome}[|][^"]*" data-guardado="([^"]*)"', pagina)
    return json.loads(html.unescape(achado[1])) if achado else None


def test_o_que_ela_escreveu_volta_so_para_ela_e_so_enquanto_vale(quem, site):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    ler = lambda de: certo("compra.ler", usuario_id=quem[de], processo_id=compra)["guardado"]  # noqa: E731
    assert guarda(eu, compra, "forma|0", FORMA, 10) == {"feito": True} and guarda(eu, compra, "devolver|3-4", [["motivo", "Falta o prazo."]], 11) == {"feito": True}
    assert ler("saude") == {"forma": {"versao": "0", "campos": FORMA}, "devolver": {"versao": "3-4", "campos": [["motivo", "Falta o prazo."]]}} and ler("central") == {}
    # a gravação atrasada não troca a mais nova, e a lista vazia apaga só aquele formulário
    guarda(eu, compra, "forma|0", [["forma_da_compra", "licitacao"]], 9)
    assert ler("saude")["forma"]["campos"] == FORMA
    guarda(eu, compra, "forma|0", [], 20)
    guarda(eu, compra, "forma|0", FORMA, 19)
    assert list(ler("saude")) == ["devolver"]
    # quem é de outra secretaria não guarda nem descobre que a compra existe
    assert guarda(quem["obras"], compra, "forma|0", FORMA, 30) == guarda(quem["obras"], 99999, "forma|0", FORMA, 30) and "recusado" in guarda(quem["obras"], compra, "forma|0", FORMA, 30)
    for tela, campos in (("forma", FORMA), ("forma|0", {"a": "b"}), ("forma|0", [["a", 1]]), ("forma|0", [["a", "x" * 99_000]])):
        assert "recusado" in guarda(eu, compra, tela, campos, 40)


def test_os_dois_rascunhos_moram_juntos_e_um_nao_apaga_o_outro(quem, banco):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    guarda(eu, compra, "forma|0", FORMA, 10)
    assert certo("complemento.ler", usuario_id=eu, processo_id=compra)["rascunho"] is None          # o pedido não tem rascunho só porque outra página tem
    certo("complemento.rascunho", usuario_id=eu, processo_id=compra, campos={"motivo": "O estoque acabou."}, chegou=5)
    guarda(eu, compra, "sei|0", [["processo_no_sei", "12/2026"]], 11)
    assert certo("complemento.ler", usuario_id=eu, processo_id=compra)["rascunho"]["campos"] == {"motivo": "O estoque acabou."}
    certo("complemento.rascunho", usuario_id=eu, processo_id=compra, campos={}, chegou=12)
    assert set(certo("compra.ler", usuario_id=eu, processo_id=compra)["guardado"]) == {"forma", "sei"}
    # quando não cabe tudo, sai o mais antigo
    for n in range(3):
        guarda(eu, compra, f"parte-termo_de_referencia-{n}|1", [["texto_da_parte", "x" * 40_000]], 20 + n)
    assert set(certo("compra.ler", usuario_id=eu, processo_id=compra)["guardado"]) == {"parte-termo_de_referencia-1", "parte-termo_de_referencia-2"}
    assert banco.execute("SELECT length(campos::text) AS n FROM rascunho_do_complemento").fetchone()["n"] <= complemento_do_pedido.CABE_NO_RASCUNHO


def test_a_pagina_traz_o_escrito_no_formulario_dele_e_o_envio_aceito_o_tira(quem, site):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "rascunho", "formulario": "mudar-a-forma|0", "escrito": json.dumps(FORMA)})["statusCode"] == 200
    versao = lambda: re.search(r'data-guarda="mudar-a-forma[|]([^"]*)"', site.pagina("saude", "/compra", f"processo={compra}"))[1]  # noqa: E731
    agora = versao()
    site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "rascunho", "formulario": f"mudar-a-forma|{agora}", "escrito": json.dumps(FORMA)})
    assert no_formulario(site.abre("saude", "/compra", f"processo={compra}")["body"], "mudar-a-forma") == FORMA
    assert no_formulario(site.abre("central", "/compra", f"processo={compra}")["body"], "mudar-a-forma") is None
    envio = {"processo": str(compra), "acao": "mudar_a_forma", "tela_guardada": f"mudar-a-forma|{agora}", "forma": "emergencia"}
    assert site.abre("saude", "/compra", campos=envio)["statusCode"] == 400 and certo("compra.ler", usuario_id=eu, processo_id=compra)["guardado"]          # sem o motivo ela é recusada, e o escrito fica
    assert site.abre("saude", "/compra", campos={**envio, "motivo_da_forma": "O telhado caiu ontem."})["statusCode"] == 303
    assert certo("compra.ler", usuario_id=eu, processo_id=compra)["guardado"] == {} and versao() != agora


def test_depois_da_aprovacao_nada_pede_o_que_ja_nao_se_faz(quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    for pessoa in ("saude", "central"):
        pagina = site.pagina(pessoa, "/compra", f"processo={compra}")
        bloco = pagina[pagina.index('id="completa"'):]
        bloco = bloco[:bloco.index("</section>")]
        assert "Falta confirmar" not in bloco and "ainda não confirmou" not in bloco and "Trocar a verba" not in bloco and "e você confirma" not in bloco and "nos próximos documentos" not in bloco
        edital = site.pagina(pessoa, "/documento", f"processo={compra}&tipo=edital&corrigir=1")
        assert 'name="texto_da_parte"' not in edital and "Escrever de novo</button>" not in edital and not re.search(r"<a [^>]*>Corrigir</a>", edital)
