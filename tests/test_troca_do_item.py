"""A troca do item depois que o pedido abre e o cancelamento do pedido (contato/troca_do_item.py, Decisões 1410, 413 e 414), pela função do banco e pelas páginas."""
import base64
import re
import time
from unittest import mock

import pytest

from contato import db, estudo_dispensado, forma_da_compra, pesquisa_de_precos, verba_da_compra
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
from tests.test_forma_da_compra import PORQUE, _banco_do_teste, confirma_o_motivo, mudar, precos  # noqa: F401
from tests.test_papel_so_sai_completo import cadastro  # noqa: F401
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
    r = certo("complemento.confirmar", usuario_id=usuario, processo_id=compra, motivo={"motivo": motivo, "data": "2030-01-10", "prioridade": "alta", "vinculo": ""},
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
    assert c["modelo"] is None and ponto(eu, compra)["momento"] == "pedido"
    assert c["trocas"][0]["refaz"] == ["modelo", "complemento"] and c["trocas"][0]["mudou"][0]["antes"]["texto"] == "cadeira de rodas"
    # o motivo citava a cadeira, e fica no campo como ela o escreveu. A entrega dela volta, e nada fica confirmado sozinho
    p = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]
    assert p["motivo"]["motivo"] == "A cadeira de rodas atende o posto novo do bairro." and p["motivo"]["data"] == "2030-01-10"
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


def rascunhar(usuario, compra, **campos):
    return certo("complemento.rascunho", usuario_id=usuario, processo_id=compra, campos=campos, chegou=int(time.time() * 1000))


@pytest.mark.parametrize("confirmou", [False, True], ids=["nada confirmado", "ja confirmado"])
def test_o_que_ela_digitou_e_nao_confirmou_continua_na_pagina_depois_da_troca(quem, site, confirmou):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    certo("complemento.ler", usuario_id=eu, processo_id=compra)
    if confirmou:
        completar(eu, compra, "O motivo confirmado.")
    item = ler(eu, compra)["itens"][0]["id"]
    rascunhar(eu, compra, motivo="A cadeira de rodas do posto quebrou ontem.", endereco="Rua Nova, 45", plano="fora", **{f"v{item}": "tamanho", f"v{item}n0": "Grande", f"v{item}q0": "2"})
    trocar(eu, compra, texto="maca hospitalar")
    for vez in range(2):
        pagina = site.pagina("saude", "/completar", f"processo={compra}")
        assert ">A cadeira de rodas do posto quebrou ontem.</textarea>" in pagina and ">Rua Nova, 45</textarea>" in pagina
        assert "data-confira-o-texto" in pagina and "Tamanho de cadeira de rodas, ainda sem confirmar:</strong> Grande: 2" in pagina and "A compra não está no plano." in pagina
        rascunhar(eu, compra, motivo="A cadeira de rodas do posto quebrou ontem.", endereco="Rua Nova, 45")          # a página grava sozinha por cima, e o texto de antes continua
    completar(eu, compra, "A maca atende o posto.")
    depois = site.pagina("saude", "/completar", f"processo={compra}")
    assert "data-item-novo" not in depois and "data-confira-o-texto" not in depois


def test_o_texto_confirmado_do_item_de_antes_aparece_inteiro_e_sobrevive_a_outra_troca(quem, site):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    longo = "A cadeira de rodas atende o posto novo. " + "Cada palavra conta. " * 40 + "Fim do motivo."
    completar(eu, compra, longo)
    trocar(eu, compra, texto="maca hospitalar")
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert f">{longo}</textarea>" in pagina and "data-confira-o-texto" in pagina and "responda de novo ao plano anual" in pagina and "<strong>Motivo:</strong>" not in pagina
    completar(eu, compra, "O posto abre em março.")
    for texto in ("cama", "berço"):          # o motivo que não cita o item volta, é confirmado como está, e volta outra vez
        trocar(eu, compra, texto=texto, visto=ler(eu, compra)["trocas"][-1]["id"])
        assert certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]["motivo"]["motivo"] == "O posto abre em março."
        completar(eu, compra, "O posto abre em março.")


def test_o_que_ela_corrigiu_no_estudo_de_antes_fica_a_vista(quem, site):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    escolher(eu, compra)
    escrever(eu, compra, "estudo_tecnico", "O texto do sistema.")
    parte = certo("documento.ler", usuario_id=eu, processo_id=compra, tipo="estudo_tecnico")["partes"][0]
    certo("documento.corrigir_parte", usuario_id=eu, processo_id=compra, tipo="estudo_tecnico", ordem=1, texto="O texto que ela escreveu.", sobre=parte["id"])
    assert "item de antes" not in site.pagina("saude", "/completar", f"processo={compra}")
    trocar(eu, compra, texto="maca hospitalar")
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "O que foi corrigido no estudo técnico do item de antes" in pagina and "O texto que ela escreveu." in pagina and "O texto do sistema." not in pagina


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
    assert "estudo_tecnico" not in c["documentos"] and ponto(eu, compra)["momento"] == "pedido"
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
    return re.search(r"O pedido muda ([^.<]+)\.", site.pagina("saude", "/pedido", f"troca={compra}"))[1]


def test_sem_estudo_a_troca_vale_ate_a_justificativa_ser_aceita(quem, site):  # noqa: F811
    eu, compra = quem["saude"], na_justificativa(quem["saude"])
    assert limite(site, compra) == "até a justificativa ser aceita"
    assert trocar(eu, compra, texto="maca hospitalar") == {"trocou": 1}
    c = ler(eu, compra)
    assert ponto(eu, compra)["momento"] == "pedido" and c["trocas"][0]["refaz"] == ["modelo", "aprovacao", "complemento", "justificativa"]
    assert c["campos"]["estudo-tecnico"]["porque_sem_estudo"] == PORQUE and c["trocas"][0]["refaz"][-1] == "justificativa"
    assert "A frase que você escreveu para seguir sem o estudo técnico continua guardada" in site.pagina("saude", "/completar", f"processo={compra}&feito=trocou")
    # depois do modelo, ela volta para a pessoa conferir, com o aviso, e não vai sozinha para quem aprova
    escolher(eu, compra)
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert ponto(eu, compra)["momento"] == "justificar" and f">{PORQUE}</textarea>" in pagina and "data-confira-o-texto=\"porque\"" in pagina and "br-message warning" not in pagina
    assert certo("compra.justificar", usuario_id=eu, processo_id=compra, porque=PORQUE)["feito"] is True
    assert ponto(eu, compra)["momento"] == "justificativa" and "data-confira-o-texto" not in site.pagina("saude", "/compra", f"processo={compra}")
    outra = na_justificativa(eu)
    with mock.patch.object(pesquisa_de_precos, "resumo", lambda *_: precos(220)):          # sem o valor ninguém aprova a dispensa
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
    assert "não é deste pedido" in certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=[{**LINHA, "item_id": item + 1, "texto": "maca"}])["recusado"]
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
    assert f"/pedido?troca={compra}" in site.pagina("saude", "/completar", f"processo={compra}") and "/pedido?troca=" not in site.pagina("central", "/completar", f"processo={compra}")
    pagina = site.pagina("saude", "/pedido", f"troca={compra}")
    assert "<h1>Editar pedido</h1>" in pagina and ">cadeira de rodas</textarea>" in pagina and "O estudo técnico que já está escrito sai da compra" in pagina
    assert limite(site, compra) == "até a aprovação do estudo técnico"
    assert "data-mais-uma" in pagina and "data-eliminar" in pagina and f'data-ui-rascunho="troca-{compra}-0"' in pagina
    envio = {"troca": str(compra), "visto": "0", "acao": "abrir", "t_1": "maca hospitalar", "n_1": "3", "u_1": "unidade", "i_1": "nenhum", "a_1": "maca hospitalar", "c_1": "pessoa:maca hospitalar", "d_1": str(ler(eu, compra)["itens"][0]["id"])}
    r = site.abre("saude", "/pedido", campos=envio)
    assert r["statusCode"] == 303 and f"/completar?processo={compra}&feito=trocou" in r["headers"]["location"], r["body"][:300]
    dita = site.pagina("saude", "/completar", f"processo={compra}&feito=trocou")
    assert "Era 2 unidades de cadeira de rodas. Agora é 3 unidades de maca hospitalar." in dita and "O estudo técnico que estava escrito sai da compra" in dita and "Editou o pedido" in site.pagina("saude", "/compra", f"processo={compra}")
    vazia = site.abre("saude", "/pedido", campos={**envio, "t_1": "", "n_1": ""})
    assert vazia["statusCode"] == 400 and "em pelo menos uma linha" in vazia["body"]
    velha = site.abre("saude", "/pedido", campos={**envio, "t_1": "cama", "a_1": "cama", "c_1": "pessoa:cama"})
    assert velha["statusCode"] == 400 and "Outra pessoa trocou" in velha["body"]
    assert site.abre("obras", "/pedido", f"troca={compra}")["statusCode"] == 404


def test_depois_de_aprovado_a_pagina_explica_e_so_quem_abriu_ve_o_cancelar(quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    dela, central = site.pagina("saude", "/completar", f"processo={compra}"), site.pagina("central", "/completar", f"processo={compra}")
    assert "O estudo técnico já foi aprovado, e o item não muda mais. Para comprar outro item, cancele este pedido e faça outro." in dela and "/pedido?troca=" not in dela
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


def test_editar_o_pedido_poe_e_tira_linha(quem, banco):  # noqa: F811
    """O Editar pedido: uma linha nova, outra quantidade e uma linha a menos. A que saiu some das telas e continua no banco."""
    eu, compra = quem["saude"], abrir(quem["saude"])
    completar(eu, compra)
    velha = ler(eu, compra)["itens"][0]["id"]
    edita = lambda itens, visto=0: certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=itens, visto=visto)          # noqa: E731
    assert edita([{**LINHA, "item_id": velha}, {**LINHA, "texto": "maca hospitalar", "quantidade": "3"}]) == {"trocou": 1}
    c = ler(eu, compra)
    assert [(i["texto"], float(i["quantidade"])) for i in c["itens"]] == [("cadeira de rodas", 2), ("maca hospitalar", 3)] and c["trocas"][-1]["mudou"][0]["antes"] is None
    assert edita([{**LINHA, "item_id": c["itens"][1]["id"], "texto": "maca hospitalar", "quantidade": "4"}], c["trocas"][-1]["id"]) == {"trocou": 2}
    c = ler(eu, compra)
    assert [(i["texto"], float(i["quantidade"])) for i in c["itens"]] == [("maca hospitalar", 4)] and c["processo"]["titulo"] == "Pedido de 4 x maca hospitalar"
    assert banco.execute("SELECT saiu_em IS NOT NULL AS saiu FROM item_do_pedido WHERE id = %s", (velha,)).fetchone()["saiu"]
    assert "recusado" in certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=[{**LINHA, "item_id": velha}], visto=c["trocas"][-1]["id"])
    assert "recusado" in certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=[], visto=c["trocas"][-1]["id"])
    p = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]
    assert p["entrega"]["endereco"] == "Rua A, 10" and not p["motivo"]["confirmado"]


def test_outra_secretaria_nao_edita_nem_cancela_e_ninguem_leva_item_de_outra_compra(quem, banco, site):  # noqa: F811
    """As duas migrações do Editar pedido: a regra de acesso do banco segura também quem chama por fora da tela."""
    import psycopg

    from contato import acesso_do_piloto
    eu, outra, compra, dela = quem["saude"], quem["obras"], abrir(quem["saude"]), abrir(quem["obras"], "obras")
    antes, item, alheio = ler(eu, compra)["itens"], ler(eu, compra)["itens"][0]["id"], ler(outra, dela)["itens"][0]["id"]
    assert "recusado" in certo("compra.trocar_item", usuario_id=outra, processo_id=compra, itens=[{**LINHA, "texto": "maca"}], visto=0)
    assert "recusado" in cancelar(outra, compra)
    assert "recusado" in certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=[{**LINHA, "item_id": alheio, "texto": "maca"}], visto=0)
    assert site.abre("obras", "/pedido", f"troca={compra}")["statusCode"] == 404 and site.abre("obras", "/completar", f"processo={compra}")["statusCode"] == 404
    mudou = lambda numero, depois: '[{"item_id": %d, "antes": {"texto": "x"}, "depois": %s}]' % (numero, depois)          # noqa: E731
    for usuario, processo, numero in ((outra, compra, item), (eu, compra, alheio)):          # direto no banco: a compra de outra, e a minha com o item de outra
        with pytest.raises(psycopg.Error), acesso_do_piloto.acao_do_usuario(banco, usuario) as a:
            a.execute("INSERT INTO troca_do_item (processo_id, mudou, refaz, corte, titulo, usuario_id, feita_em) VALUES (%s, %s, '[]', '{}', 'x', %s, 'agora')", (processo, mudou(numero, "null"), usuario))
        banco.rollback()
    with pytest.raises(psycopg.Error), acesso_do_piloto.acao_do_usuario(banco, outra) as a:
        a.execute("INSERT INTO item_do_pedido (processo_id, texto, quantidade) VALUES (%s, 'maca', 1)", (compra,))
    banco.rollback()
    with pytest.raises(psycopg.Error), acesso_do_piloto.acao_do_usuario(banco, eu) as a:          # ninguém tira nem muda linha por fora da troca
        a.execute("UPDATE item_do_pedido SET saiu_em = 'agora' WHERE id = %s", (item,))
    banco.rollback()
    with acesso_do_piloto.visao_do_usuario(banco, outra) as v:
        assert v.execute("SELECT count(*) AS n FROM item_do_pedido WHERE processo_id = %s", (compra,)).fetchone()["n"] == 0
    assert ler(eu, compra)["itens"] == antes and ler(outra, dela)["itens"][0]["id"] == alheio and not ler(eu, compra)["cancelada"]


def test_depois_de_editar_o_continuar_volta_a_pagina_do_pedido(quem):  # noqa: F811
    from contato import onde_parou, tela_da_compra
    eu, compra = quem["saude"], abrir(quem["saude"])
    completar(eu, compra)
    escolher(eu, compra)
    trocar(eu, compra, texto="maca hospitalar")
    c, s = ler(eu, compra), ponto(eu, compra)
    assert onde_parou.falta_completar(c, s) and "/completar?processo=" in tela_da_compra.continua_em("", compra, s, onde_parou.falta_completar(c, s))
    completar(eu, compra, "A maca atende o posto novo.")
    assert not onde_parou.falta_completar(ler(eu, compra), ponto(eu, compra))


def _com_duas_linhas(eu):
    """Um pedido de cadeira e maca, com o modelo escolhido e tudo preenchido."""
    compra = abrir(eu)
    certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=[{**LINHA, "item_id": ler(eu, compra)["itens"][0]["id"]}, {**LINHA, "texto": "maca hospitalar", "quantidade": "3"}], visto=0)
    completar(eu, compra, "O posto novo precisa de 2 cadeira de rodas e de maca hospitalar.")
    escolher(eu, compra)
    return compra


def _editar(eu, compra, itens):
    c = ler(eu, compra)
    return certo("compra.trocar_item", usuario_id=eu, processo_id=compra, itens=itens(c["itens"]), visto=c["trocas"][-1]["id"])


def _linha(i, **muda):
    return {**LINHA, "item_id": i["id"], "texto": i["texto"], "quantidade": str(float(i["quantidade"])), **muda}


def test_mudar_a_quantidade_e_tirar_uma_linha_deixam_o_resto_como_estava(quem, site):  # noqa: F811
    """Ramon, lista de 02/01/2027, item 151: "mude uma quantidade e tire uma linha. O resto deve ficar igual." """
    eu = quem["saude"]
    compra = _com_duas_linhas(eu)
    antes = ler(eu, compra)
    assert _editar(eu, compra, lambda i: [_linha(i[1], quantidade="5")]) == {"trocou": 2}
    c = ler(eu, compra)
    assert [(i["texto"], float(i["quantidade"])) for i in c["itens"]] == [("maca hospitalar", 5)]
    assert c["modelo"]["id"] == antes["modelo"]["id"] and c["trocas"][-1]["refaz"] == [] and c["falta_no_pedido"] == antes["falta_no_pedido"] == []
    for nome in ("motivo", "entrega", "linha_do_plano", "dotacao"):
        assert c["pedido"][nome] == antes["pedido"][nome], nome
    assert ponto(eu, compra)["etapa"] == "estudo-tecnico"
    pagina = site.pagina("saude", "/completar", f"processo={compra}&feito=trocou")
    assert pagina.count("data-confira-o-texto") == 1 and "data-item-novo" not in pagina and "para o item de antes" not in pagina and "br-message warning" not in pagina


def test_a_frase_pronta_do_motivo_sai_com_a_quantidade_nova_e_continua_confirmada(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    certo("complemento.ler", usuario_id=eu, processo_id=compra)
    r = certo("complemento.confirmar", usuario_id=eu, processo_id=compra, motivo={"motivo": "", "aconteceu": "acabou", "data": "2030-01-10"}, entrega={"endereco": "Rua A, 10", "partes": "1", "prazo_dias": "15", "prazo_uteis": False},
              variacoes=[], plano={"no_plano": True}, dotacao={"registro_de_precos": True})
    assert "recusado" not in r, r
    trocar(eu, compra, texto="cadeira de rodas", quantidade="7")
    m = ler(eu, compra)["pedido"]["motivo"]
    assert "7 unidades de cadeira de rodas" in m["motivo"] and m["confirmado"] and m["aconteceu"] == "acabou" and m["data"] == "2030-01-10"


def test_os_tamanhos_escritos_ficam_e_esperam_conferencia_quando_o_total_muda(quem):  # noqa: F811
    eu, compra = quem["saude"], abrir(quem["saude"])
    trocar(eu, compra, texto="camiseta de malha")          # a cadeira não se divide em tamanhos
    item = ler(eu, compra)["itens"][0]["id"]
    certo("complemento.ler", usuario_id=eu, processo_id=compra)
    r = certo("complemento.confirmar", usuario_id=eu, processo_id=compra, motivo={"motivo": "O posto abre em março.", "data": "2030-01-10"}, entrega={"endereco": "Rua A, 10", "partes": "1", "prazo_dias": "15", "prazo_uteis": False},
              variacoes=[{"item_id": item, "nome": "tamanho", "partes": [{"nome": "G", "quantidade": "2"}]}], plano={"no_plano": True}, dotacao={"registro_de_precos": True})
    assert "recusado" not in r, r
    trocar(eu, compra, texto="camiseta de malha", quantidade="7", visto=ler(eu, compra)["trocas"][-1]["id"])
    [v] = ler(eu, compra)["pedido"]["variacoes"]
    assert v["partes"][0]["nome"] == "G" and not v["confirmado"]


@pytest.mark.parametrize("misto", [False, True], ids=["item novo", "item novo, quantidade e linha a menos"])
def test_o_item_novo_pergunta_de_novo_o_modelo_e_o_plano_e_diz_por_que(quem, site, misto):  # noqa: F811
    eu = quem["saude"]
    compra = _com_duas_linhas(eu)
    nova = {**LINHA, "texto": "cama", "quantidade": "1"}
    _editar(eu, compra, lambda i: [_linha(i[1], quantidade="5"), nova] if misto else [*map(_linha, i), nova])
    c = ler(eu, compra)
    assert c["modelo"] is None and "plano" in c["falta_no_pedido"]
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert "Um item deste pedido é novo ou foi trocado por outro. Por isso, responda de novo ao plano anual e escolha de novo a compra que serve de modelo." in pagina
    assert ">O posto novo precisa de 2 cadeira de rodas e de maca hospitalar.</textarea>" in pagina and "Rua A, 10" in pagina and "data-confira-o-texto" in pagina
    _editar(eu, compra, lambda i: [_linha(x, quantidade="9") for x in i])          # o ajuste depois do item novo não responde por ela
    assert ler(eu, compra)["modelo"] is None and "data-item-novo" in site.pagina("saude", "/completar", f"processo={compra}")


MUDANCAS = {"quantidade": lambda i: [_linha(i[0], quantidade="15000"), _linha(i[1])], "linha a menos": lambda i: [_linha(i[0])], "item trocado": lambda i: [_linha(i[0], texto="cama"), _linha(i[1])]}
LINHA_CINZA = "O pedido mudou. Confira se este texto ainda está certo."


def _no_papel(site, compra):
    """O texto do PDF do pedido, numa linha só. Sem a biblioteca que lê o PDF, o teste é pulado."""
    r = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=pedido")
    assert r["statusCode"] == 200, r["headers"]
    pdfium = pytest.importorskip("pypdfium2")
    return " ".join(" ".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(base64.b64decode(r["body"]))).split())


def _pedido(eu, compra, **motivo):
    certo("complemento.ler", usuario_id=eu, processo_id=compra)
    r = certo("complemento.confirmar", usuario_id=eu, processo_id=compra, motivo={"motivo": "", "data": "2030-01-10", **motivo}, entrega={"endereco": "Rua A, 10", "partes": "1", "prazo_dias": "15", "prazo_uteis": False},
              variacoes=[], plano={"no_plano": True}, dotacao={"registro_de_precos": True})
    assert "recusado" not in r, r


@pytest.mark.parametrize("como", MUDANCAS)
@pytest.mark.parametrize("campo", ["motivo", "outro"])
def test_o_texto_escrito_a_mao_pede_para_conferir_ate_ela_mexer_ou_confirmar(quem, site, como, campo):  # noqa: F811
    eu = quem["saude"]
    compra, escrito = _com_duas_linhas(eu), "Faltam 20000 unidades de papel no posto novo."          # nem o nome nem o número batem com o pedido, e a linha aparece do mesmo jeito
    _pedido(eu, compra, **{"aconteceu": "acabou" if campo == "motivo" else "outro", campo: escrito})
    pagina = lambda: site.pagina("saude", "/completar", f"processo={compra}")          # noqa: E731
    assert LINHA_CINZA not in pagina()
    _editar(eu, compra, MUDANCAS[como])
    assert pagina().count(LINHA_CINZA) == 1 and f'data-confira-o-texto="{campo}"' in pagina() and escrito in pagina() and "br-message warning" not in pagina()
    rascunhar(eu, compra, motivo=escrito if campo == "motivo" else "", outro=escrito if campo == "outro" else "", aconteceu="acabou" if campo == "motivo" else "outro", endereco="Rua B, 20")
    assert LINHA_CINZA in pagina()          # mexer em outro campo não responde por ela
    _pedido(eu, compra, **{"aconteceu": "acabou" if campo == "motivo" else "outro", campo: escrito, "data": "2030-02-11"})
    assert LINHA_CINZA in pagina()          # nem avançar com o mesmo texto
    troca = ler(eu, compra)["trocas"][-1]["id"]
    assert certo("compra.texto_certo", usuario_id=eu, processo_id=compra, qual="motivo", troca=troca) == {"feito": True}
    assert LINHA_CINZA not in pagina() and escrito in pagina()
    _editar(eu, compra, lambda i: [_linha(i[0], quantidade="7"), *map(_linha, i[1:])])
    assert LINHA_CINZA in pagina()          # a edição seguinte pergunta de novo
    rascunhar(eu, compra, motivo="Faltam papéis." if campo == "motivo" else "", outro="Faltam papéis." if campo == "outro" else "", aconteceu="acabou" if campo == "motivo" else "outro")
    assert LINHA_CINZA not in pagina()


@pytest.mark.parametrize("como", MUDANCAS)
def test_a_frase_pronta_se_refaz_e_nao_pede_para_conferir(quem, site, como):  # noqa: F811
    eu = quem["saude"]
    compra = _com_duas_linhas(eu)
    _pedido(eu, compra, aconteceu="acabou")
    _editar(eu, compra, MUDANCAS[como])
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    frase = certo("complemento.ler", usuario_id=eu, processo_id=compra)["pedido"]["motivo"]["motivo"]
    assert LINHA_CINZA not in pagina and frase in pagina
    assert {"quantidade": "15000 unidades de cadeira de rodas", "linha a menos": "2 unidades de cadeira de rodas", "item trocado": "2 unidades de cama"}[como] in frase and ("maca" in frase) == (como != "linha a menos")


def test_o_texto_que_ela_nao_confirmou_e_o_motivo_da_forma_tambem_pedem_para_conferir(quem, site):  # noqa: F811
    eu = quem["saude"]
    compra = _com_duas_linhas(eu)
    rascunhar(eu, compra, motivo="Ainda escrevendo sobre 20000 papéis.")
    mudar(eu, compra, forma_da_compra.UNICO, "Só ela vende as 20000 unidades de papel.")
    assert "recusado" not in _editar(eu, compra, MUDANCAS["quantidade"])
    rascunhar(eu, compra, motivo="Ainda escrevendo sobre 20000 papéis.", endereco="Rua B, 20")
    assert 'data-confira-o-texto="motivo"' in site.pagina("saude", "/completar", f"processo={compra}")
    da_forma = lambda: 'data-confira-o-texto="motivo_da_forma"' in site.pagina("saude", "/compra", f"processo={compra}")          # noqa: E731
    assert da_forma()
    assert certo("compra.texto_certo", usuario_id=eu, processo_id=compra, qual="forma", troca=ler(eu, compra)["trocas"][-1]["id"])["feito"]
    assert not da_forma() and 'data-confira-o-texto="motivo"' in site.pagina("saude", "/completar", f"processo={compra}")


def test_so_quem_ve_a_compra_confirma_o_texto_e_so_o_da_edicao_dela(quem):  # noqa: F811
    eu = quem["saude"]
    compra = _com_duas_linhas(eu)
    troca = ler(eu, compra)["trocas"][-1]["id"]
    for usuario, qual, qual_troca in ((quem["obras"], "motivo", troca), (eu, "motivo", troca + 999), (eu, "outra coisa", troca)):
        r = chamar("compra.texto_certo", usuario_id=usuario, processo_id=compra, qual=qual, troca=qual_troca)
        assert "feito" not in str(r), r


@pytest.mark.parametrize("como", MUDANCAS)
@pytest.mark.parametrize("a_mao", [True, False], ids=["motivo a mao", "motivo pronto"])
def test_o_pdf_leva_os_numeros_novos_e_o_texto_dela_como_ela_deixou(quem, site, cadastro, como, a_mao):  # noqa: F811
    eu = quem["saude"]
    compra, motivo = _com_duas_linhas(eu), {"aconteceu": "acabou", **({"motivo": "Faltam 20000 unidades de papel no posto novo."} if a_mao else {})}
    _pedido(eu, compra, **motivo)
    _editar(eu, compra, MUDANCAS[como])
    if como == "item trocado":          # o plano anual é perguntado de novo, e sem ele o papel não sai
        _pedido(eu, compra, **motivo)
    papel = _no_papel(site, compra)
    assert ("Faltam 20000 unidades de papel no posto novo." in papel) == a_mao
    assert {"quantidade": "15.000", "linha a menos": "cadeira de rodas", "item trocado": "cama"}[como] in papel and ("maca" in papel) == (como != "linha a menos")
    if como == "quantidade" and not a_mao:
        assert "15000 unidades de cadeira de rodas" in papel and "repor 2 unidades" not in papel


def test_a_compra_modelo_marcada_fica_no_rascunho_e_sai_quando_entra_item_novo(quem, site):  # noqa: F811
    """A segunda conferência no site, em 02/01/2027: quem marcava o modelo, saía e voltava achava o quadro sem a marca."""
    eu, compra = quem["saude"], abrir(quem["saude"])
    certo("complemento.ler", usuario_id=eu, processo_id=compra)
    envio = {"processo": str(compra), "acao": "rascunho", "chegou": str(int(time.time() * 1000)), "endereco": "Rua A, 10", "modelo_da_compra": "18715508000131-1-000006/2026", "lista_do_modelo": "um selo"}
    assert site.abre("saude", "/completar", campos=envio)["statusCode"] == 200
    guardado = certo("complemento.ler", usuario_id=eu, processo_id=compra)["rascunho"]["campos"]
    assert guardado == {"endereco": "Rua A, 10", "modelo_da_compra": "18715508000131-1-000006/2026"}
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert 'data-escolhida="18715508000131-1-000006/2026"' in pagina and "modelo-da-compra" in re.search(r'data-mexeu="([^"]*)"', pagina)[1]
    trocar(eu, compra, texto="cadeira de rodas", quantidade="9")
    assert 'data-escolhida="18715508000131-1-000006/2026"' in site.pagina("saude", "/completar", f"processo={compra}")          # a quantidade não muda o modelo
    trocar(eu, compra, texto="maca hospitalar", visto=ler(eu, compra)["trocas"][-1]["id"])
    assert 'data-escolhida=""' in site.pagina("saude", "/completar", f"processo={compra}")
