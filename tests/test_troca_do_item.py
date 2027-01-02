"""A troca do item depois que o pedido abre e o cancelamento do pedido (contato/troca_do_item.py, Decisões 1410, 413 e 414), pela função do banco e pelas páginas."""
import re

import pytest

from contato import db, estudo_dispensado, verba_da_compra
from tests.test_compra_em_andamento import (  # noqa: F401
    PARTES,
    abrir,
    andar,
    ate,
    banco,
    certo,
    chamar,
    escolher,
    escrever,
    piloto,
    ponto,
    quem,
)
from tests.test_forma_da_compra import PORQUE, _banco_do_teste, confirma_o_motivo, mudar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

LINHA = {"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}


def ler(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)


def trocar(usuario, compra, visto=0, **muda):
    itens = [{**LINHA, "item_id": i["id"], **(muda if n == 0 else {"texto": i["texto"]})} for n, i in enumerate(ler(usuario, compra)["itens"])]
    return certo("compra.trocar_item", usuario_id=usuario, processo_id=compra, itens=itens, visto=visto)


def cancelar(usuario, compra):
    return certo("compra.cancelar", usuario_id=usuario, processo_id=compra)


def completar(usuario, compra, motivo="A cadeira de rodas atende o posto novo do bairro."):
    """A secretaria confirma o Complete o pedido, com o que o sistema sugeriu e o motivo dela."""
    certo("complemento.ler", usuario_id=usuario, processo_id=compra)
    r = certo("complemento.confirmar", usuario_id=usuario, processo_id=compra, motivo={"data": "2030-01-10", "prioridade": "alta", "vinculo": "", **(motivo if isinstance(motivo, dict) else {"motivo": motivo})},
              entrega={"endereco": "Rua A, 10", "partes": "1", "prazo_dias": "15", "prazo_uteis": False}, variacoes=[], plano={"no_plano": True}, dotacao={"registro_de_precos": True})
    assert "recusado" not in r, r


def test_antes_do_estudo_o_item_o_nome_e_o_modelo_mudam_e_o_que_ela_escreveu_volta_para_conferir(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    completar(eu, compra)
    escolher(eu, compra)
    assert ponto(eu, compra)["momento"] == "escrever"
    assert trocar(eu, compra, texto="maca hospitalar", quantidade="3") == {"trocou": 1}
    c = ler(eu, compra)
    assert [(i["texto"], float(i["quantidade"])) for i in c["itens"]] == [("maca hospitalar", 3)] and c["processo"]["titulo"] == "Pedido de 3 x maca hospitalar"
    assert c["modelo"] is None and ponto(eu, compra)["momento"] == "escolher"
    assert c["trocas"][0]["refaz"] == ["modelo", "complemento"] and c["trocas"][0]["mudou"][0]["antes"]["texto"] == "cadeira de rodas"
    # o motivo citava a cadeira: ele sai da sugestão e aparece na origem. A entrega dela volta, e nada fica confirmado sozinho
    p = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]
    assert "cadeira" not in p["motivo"]["motivo"] and "A cadeira de rodas atende o posto novo" in p["motivo"]["origem"] and p["motivo"]["data"] == "2030-01-10"
    assert p["entrega"]["endereco"] == "Rua A, 10" and not p["entrega"]["confirmado"] and not p["motivo"]["confirmado"] and not p["dotacao"]["confirmado"]
    completar(eu, compra, "A maca atende o posto novo do bairro.")                            # e confirma de novo, para o item novo
    assert ler(eu, compra)["pedido"]["motivo"]["motivo"].startswith("A maca")


def test_a_verba_confirmada_para_o_item_de_antes_conta_como_falta_no_documento_novo(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    completar(eu, compra)
    escolher(eu, compra)
    escrever(eu, compra, "estudo_tecnico", f"O custo sai da {verba_da_compra.COMECO}].")
    assert ler(eu, compra)["documentos"]["estudo_tecnico"]["faltas"] == 0
    trocar(eu, compra, texto="maca hospitalar")
    escolher(eu, compra)
    escrever(eu, compra, "estudo_tecnico", f"O custo sai da {verba_da_compra.COMECO}].")          # ninguém abriu o Complete o pedido depois da troca
    assert ler(eu, compra)["documentos"]["estudo_tecnico"]["faltas"] == len(PARTES)


@pytest.mark.parametrize("muda", [{"texto": "maca hospitalar"}, {"quantidade": "7"}], ids=["outro item", "outra quantidade"])
def test_o_clique_no_que_aconteceu_fica_e_a_frase_sai_com_o_item_de_agora(quem, muda):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    lido = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]["motivo"]
    completar(eu, compra, dict(motivo="", aconteceu="quebrou", outro=""))
    era = ler(eu, compra)["pedido"]["motivo"]["motivo"]
    assert "2 unidades de cadeira de rodas" in era and "quebrou" in era and era != lido["motivo"]
    trocar(eu, compra, **muda)
    p = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]["motivo"]
    agora = "2 unidades de maca hospitalar" if "texto" in muda else "7 unidades de cadeira de rodas"
    assert agora in p["motivo"] and p["motivo"] == era.replace("2 unidades de cadeira de rodas", agora) and p["aconteceu"] == "quebrou" and not p["confirmado"]


def test_depois_da_troca_ela_continua_pelo_complete_o_pedido(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    assert ler(eu, compra)["completado"] is False
    completar(eu, compra)
    assert ler(eu, compra)["completado"] is True
    trocar(eu, compra, texto="maca hospitalar")
    assert ler(eu, compra)["completado"] is False and "maca hospitalar" in ler(eu, compra)["processo"]["nome"]
    completar(eu, compra, "A maca atende o posto novo do bairro.")
    assert ler(eu, compra)["completado"] is True


def test_o_motivo_que_nao_cita_o_item_volta_inteiro(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    completar(eu, compra, "O posto novo do bairro abre em março.")
    trocar(eu, compra, texto="maca hospitalar")
    p = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]["motivo"]
    assert p["motivo"] == "O posto novo do bairro abre em março." and not p["confirmado"]


@pytest.mark.parametrize("parada", ["escrito", "enviado", "devolvido"])
def test_com_o_estudo_escrito_e_nao_aprovado_ele_sai_da_compra_e_fica_guardado(quem, banco, parada):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    escolher(eu, compra)
    velho = escrever(eu, compra, "estudo_tecnico", "O estudo da cadeira.")
    if parada != "escrito":
        assert andar(eu, compra, "estudo-tecnico", "enviou", "secretaria")["feito"]
    if parada == "devolvido":
        assert andar(quem["central"], compra, "estudo-tecnico", "devolveu", "compras", motivo="Falta a norma.")["feito"]
    assert trocar(eu, compra, texto="maca hospitalar") == {"trocou": 1}
    c = ler(eu, compra)
    assert "estudo_tecnico" not in c["documentos"] and ponto(eu, compra)["momento"] == "escolher"
    assert c["trocas"][0]["refaz"] == ["modelo", "estudo", *(["aprovacao"] if parada == "enviado" else [])]
    assert banco.execute("SELECT count(*) AS n FROM documento_do_processo").fetchone()["n"] == 1                    # nada foi apagado
    assert certo("documento.ler_ficha", usuario_id=eu, processo_id=compra)["ficha"] == {}
    # quem aprovava tinha a página aberta, e o redator ainda escrevia o texto da cadeira: nenhum dos dois grava
    if parada == "enviado":
        assert andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"] is False
    assert certo("documento.gravar_parte", usuario_id=eu, documento_id=velho, ordem=1, estado="pronta", texto="x") == {"gravada": False, "parar": True}
    # o estudo do item novo nasce, é enviado e aprovado, sem herdar o envio do outro
    escolher(eu, compra)
    assert ponto(eu, compra)["momento"] == "escrever"
    novo = escrever(eu, compra, "estudo_tecnico", "O estudo da maca.")
    assert novo != velho and ponto(eu, compra)["momento"] == "conferir"
    assert andar(eu, compra, "estudo-tecnico", "enviou", "secretaria")["feito"] and andar(quem["central"], compra, "estudo-tecnico", "aprovou", "compras")["feito"]
    assert ponto(eu, compra)["etapa"] == "pesquisa-de-precos"


def test_a_escrita_parada_no_meio_tambem_troca(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    escolher(eu, compra)
    d = certo("documento.comecar", usuario_id=eu, processo_id=compra, tipo="estudo_tecnico")["documento_id"]
    trocar(eu, compra, texto="maca hospitalar")
    assert certo("documento.pegar_a_vez", usuario_id=eu, documento_id=d, quem="redator")["parar"] is True
    assert "recusado" in certo("documento.retomar", usuario_id=eu, processo_id=compra, tipo="estudo_tecnico")


def test_depois_do_estudo_aprovado_a_troca_e_recusada_mesmo_que_a_compra_volte(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    ate(eu, quem["central"], compra, "pesquisa-de-precos")
    recusa = trocar(eu, compra, texto="maca hospitalar")["recusado"]
    assert "não muda mais" in recusa and ler(eu, compra)["itens"][0]["texto"] == "cadeira de rodas" and ler(eu, compra)["trocas"] == []


def na_justificativa(eu):
    """A dispensa de valor com a justificativa de seguir sem estudo esperando quem aprova."""
    compra = abrir(eu, forma=None)
    mudar(eu, compra, "dispensa_por_valor")
    confirma_o_motivo(eu, compra)
    escolher(eu, compra)
    if ponto(eu, compra)["momento"] == "justificar":
        assert certo("compra.justificar", usuario_id=eu, processo_id=compra, porque=PORQUE)["feito"] is True
    assert ponto(eu, compra)["momento"] == "justificativa"
    return compra


def limite(site, compra):
    return re.search(r"A troca vale ([^.<]+)\.", site.pagina("saude", "/pedido", f"troca={compra}"))[1]


def test_sem_estudo_a_troca_vale_ate_a_justificativa_ser_aceita(quem, site):  # noqa: F811
    eu, compra = quem["saude"], na_justificativa(quem["saude"])
    assert limite(site, compra) == "até a justificativa ser aceita"
    assert trocar(eu, compra, texto="maca hospitalar") == {"trocou": 1}
    c = ler(eu, compra)
    assert ponto(eu, compra)["momento"] == "escolher" and c["trocas"][0]["refaz"] == ["modelo", "aprovacao", "complemento"]
    assert not c["campos"].get("estudo-tecnico", {}).get("porque_sem_estudo")          # a frase era da cadeira
    outra = na_justificativa(eu)
    r = andar(quem["central"], outra, "estudo-tecnico", "aprovou", "compras", visto=estudo_dispensado.vista(ler(quem["central"], outra)))
    assert r["feito"] is True
    assert "não muda mais" in trocar(eu, outra, texto="maca hospitalar")["recusado"]


def test_na_emergencia_a_troca_vale_ate_a_compra_passar_aos_precos(quem, site):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"], forma=None)
    certo("compra.mudar_a_forma", usuario_id=eu, processo_id=compra, forma="emergencia", motivo="O telhado caiu com a chuva de ontem.")
    assert limite(site, compra) == "até a compra passar para os preços"          # antes do modelo, e depois dele
    escolher(eu, compra)
    assert limite(site, compra) == "até a compra passar para os preços"
    assert ponto(eu, compra)["momento"] == "completar" and trocar(eu, compra, texto="maca hospitalar") == {"trocou": 1}
    escolher(eu, compra)
    confirma_o_motivo(eu, compra)
    certo("compra.seguir_a_sugestao", usuario_id=eu, processo_id=compra)
    assert ponto(eu, compra)["etapa"] == "pesquisa-de-precos" and "recusado" in trocar(eu, compra, texto="cama")


def test_quem_troca_e_o_que_nao_grava(quem, banco):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    assert trocar(eu, compra) == {"trocou": 0} and ler(eu, compra)["trocas"] == []                    # nada mudou
    assert "outro setor" in trocar(quem["central"], compra, texto="maca")["recusado"]
    item = ler(eu, compra)["itens"][0]["id"]
    assert "recusado" in certo("compra.trocar_item", usuario_id=quem["obras"], processo_id=compra, itens=[{**LINHA, "item_id": item, "texto": "maca"}])
    assert "todas as linhas" in certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=[{**LINHA, "item_id": item + 1, "texto": "maca"}])["recusado"]
    # duas pessoas trocam ao mesmo tempo: a segunda é avisada
    trocar(eu, compra, texto="maca")
    assert "Outra pessoa trocou" in trocar(eu, compra, texto="cama")["recusado"]
    assert trocar(eu, compra, visto=ler(eu, compra)["trocas"][-1]["id"], texto="cama") == {"trocou": 1}
    assert [t["mudou"][0]["depois"]["texto"] for t in ler(eu, compra)["trocas"]] == ["maca", "cama"]
    # o setor de compras troca no pedido que ele abriu
    dele = abrir(quem["central"])
    assert trocar(quem["central"], dele, texto="maca") == {"trocou": 1}


def test_o_item_do_catalogo_que_ninguem_escolheu_para_o_texto_volta_para_conferir(quem, banco):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    codigo = banco.execute("SELECT codigo FROM item_do_catalogo_federal WHERE tipo = 'material' AND situacao = 'ativo' ORDER BY codigo LIMIT 1").fetchone()["codigo"]
    r = trocar(eu, compra, tipo="material", codigo=codigo, texto="maca")
    assert r["conferir"] == [0] and ler(eu, compra)["itens"][0]["codigo"] is None
    assert trocar(eu, compra, tipo="material", codigo=codigo, texto="maca", escolha={"por": "pessoa", "para": "maca"}, sem_ia="cheia") == {"trocou": 1}
    assert banco.execute("SELECT codigo, sem_ia FROM item_do_pedido").fetchone()["sem_ia"] == "cheia"


@pytest.mark.parametrize("parada", ["pedido", "pesquisa-de-precos", "edital", "aprovacoes"])
def test_so_quem_abriu_cancela_ate_o_pronto_e_nada_muda_depois(quem, site, parada):  # noqa: F811
    eu, central, compra = quem["saude"], quem["central"], abrir(quem["saude"])
    if parada != "pedido":
        ate(eu, central, compra, parada)
    assert "Só quem abriu" in cancelar(central, compra)["recusado"] and "recusado" in cancelar(quem["obras"], compra)
    assert cancelar(eu, compra) == {"feito": True} and cancelar(eu, compra) == {"feito": False}
    assert [ponto(eu, compra)[k] for k in ("momento", "vez")] == ["cancelada", None]
    for op, mais in (("compra.trocar_item", {"itens": []}), ("compra.mudar_a_forma", {"forma": "ata", "motivo": "Ata 1"}), ("compra.anotar", {"etapa": "pedido", "campos": {"processo_no_sei": "1"}}),
                     ("compra.andar", {"etapa": "edital", "acao": "enviou", "por": "compras"}), ("documento.comecar", {"tipo": "estudo_tecnico"}), ("complemento.trocar_verba", {"dotacao": {}})):
        assert "foi cancelado" in certo(op, usuario_id=eu, processo_id=compra, **mais)["recusado"], op
    era = ler(eu, compra)["modelo"]
    chamar("compras_para_escolher.escolher", usuario_id=eu, processo_id=compra, tipo="estudo_tecnico", origem="sem_modelo", mostradas=[], texto_buscado="x")
    assert ler(eu, compra)["modelo"] == era
    # ele continua na lista das duas, no fim, com o nome de quem cancelou na página
    for pessoa in ("saude", "central"):
        lista, pagina = site.pagina(pessoa, "/compras"), site.pagina(pessoa, "/compra", f"processo={compra}")
        assert "Cancelados (1)" in lista and "Cancelado hoje" in lista
        assert "Este pedido foi cancelado." in pagina and "Sara Saúde cancelou" in pagina and "Cancelou o pedido" in pagina and ">Preencher</a>" not in pagina and "data-adianta-os-precos" not in pagina
        for rota, consulta in (("/documento", "&tipo=pedido"), ("/documento", "&tipo=estudo_tecnico"), ("/documento", "&tipo=edital"), ("/precos", ""), ("/compras-parecidas", ""), ("/liberacoes", ""),
                               ("/publicar", ""), ("/completar", ""), ("/completar", "&so=verba")):
            assert site.abre(pessoa, rota, f"processo={compra}{consulta}")["statusCode"] in (200, 303, 404), (rota, consulta)


def test_o_pedido_que_o_central_abriu_e_dele_e_no_pronto_ninguem_cancela(quem):  # noqa: F811
    compra = abrir(quem["central"])
    assert "Só quem abriu" in cancelar(quem["saude"], compra)["recusado"] and cancelar(quem["central"], compra) == {"feito": True}
    outra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], outra, "fim")
    assert "pronta para publicar" in cancelar(quem["saude"], outra)["recusado"]


def test_pelas_paginas_a_troca_mostra_o_que_refaz_grava_e_diz_o_que_mudou(quem, site, banco):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    escolher(eu, compra)
    escrever(eu, compra, "estudo_tecnico")
    assert f"/pedido?troca={compra}" in site.pagina("saude", "/compra", f"processo={compra}") and "troca=" not in site.pagina("central", "/compra", f"processo={compra}")
    pagina = site.pagina("saude", "/pedido", f"troca={compra}")
    assert "Trocar o item do pedido" in pagina and ">cadeira de rodas</textarea>" in pagina and "O estudo técnico que já está escrito sai da compra" in pagina
    assert limite(site, compra) == "até a aprovação do estudo técnico"
    assert "data-mais-uma" not in pagina and "data-eliminar" not in pagina and f'data-ui-rascunho="troca-{compra}-0"' in pagina
    envio = {"troca": str(compra), "visto": "0", "acao": "abrir", "t_1": "maca hospitalar", "n_1": "3", "u_1": "unidade", "i_1": "nenhum", "a_1": "maca hospitalar", "c_1": "pessoa:maca hospitalar"}
    r = site.abre("saude", "/pedido", campos=envio)
    assert r["statusCode"] == 303 and f"/compra?processo={compra}&feito=trocou" in r["headers"]["location"], r["body"][:300]
    dita = site.pagina("saude", "/compra", f"processo={compra}&feito=trocou")
    assert "Era 2 unidades de cadeira de rodas. Agora é 3 unidades de maca hospitalar." in dita and "O estudo técnico que estava escrito sai da compra" in dita and "Trocou o item do pedido" in dita
    vazia = site.abre("saude", "/pedido", campos={**envio, "t_1": "", "n_1": ""})
    assert vazia["statusCode"] == 400 and "em pelo menos uma linha" in vazia["body"]
    velha = site.abre("saude", "/pedido", campos={**envio, "t_1": "cama", "a_1": "cama", "c_1": "pessoa:cama"})
    assert velha["statusCode"] == 400 and "Outra pessoa trocou" in velha["body"]
    assert site.abre("obras", "/pedido", f"troca={compra}")["statusCode"] == 404


def test_depois_de_aprovado_a_pagina_explica_e_so_quem_abriu_ve_o_cancelar(quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    dela, central = site.pagina("saude", "/compra", f"processo={compra}"), site.pagina("central", "/compra", f"processo={compra}")
    assert "O estudo técnico já foi aprovado, e o item não muda mais. Para comprar outro item, cancele este pedido e faça outro." in dela and "Trocar item" not in dela
    assert "Cancelar o pedido" in dela and "Cancelar o pedido" not in central
    assert site.abre("saude", "/pedido", f"troca={compra}")["statusCode"] == 303
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "cancelar"})
    assert r["statusCode"] == 303 and "feito=cancelou" in r["headers"]["location"]
    assert site.abre("central", "/compra", campos={"processo": str(compra), "acao": "cancelar"})["statusCode"] in (303, 400)


def test_o_usuario_do_banco_so_troca_o_item_pela_linha_da_troca(quem, banco):  # noqa: F811
    import psycopg

    from contato import acesso_do_piloto
    eu, compra = quem["saude"], abrir(quem["saude"])
    for comando in ("UPDATE item_do_pedido SET texto = 'x'", "UPDATE processo SET titulo = 'x'", "DELETE FROM troca_do_item", "UPDATE troca_do_item SET titulo = 'x'"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso_do_piloto.acao_do_usuario(banco, eu) as a:
            a.execute(comando)
    item = ler(eu, compra)["itens"][0]["id"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege), acesso_do_piloto.acao_do_usuario(banco, quem["obras"]) as a:
        a.execute("INSERT INTO troca_do_item (processo_id, mudou, refaz, corte, titulo, usuario_id, feita_em) VALUES (%s, %s, '[]', '{}', 'x', %s, %s)",
                  (compra, '[{"item_id": %d, "depois": {"texto": "x", "quantidade": "1"}}]' % item, quem["obras"], db.agora_iso()))
