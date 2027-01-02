"""A dispensa por valor com um item sem preço (02/01/2027): a soma sem ele é menor do que a compra, e por isso nem a justificativa nem o mapa saem em PDF até o preço entrar. Os preços daqui são anotados como a pessoa anota, sem trocar a conta."""
from decimal import Decimal

import pytest

from contato import baixar_documentos, db, forma_da_compra, tela_da_compra
from tests.test_compra_em_andamento import andar, banco, certo, escolher, piloto, quem  # noqa: F401
from tests.test_forma_da_compra import CON, PARADA, PORQUE, _banco_do_teste, confirma_o_motivo, fecha_os_precos, ler, mudar, onde, responde  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

CADEIRAS, CAMISETAS = "cadeira de escritório da sala", "camiseta da campanha"
SOMA = "R$ 63.250,20"          # 90 cadeiras a R$ 702,78


def anota(eu, compra, nome, valor):
    item = next(i for i in certo("precos.ler", usuario_id=eu, processo_id=compra)["itens"] if i["texto"] == nome)["item_id"]
    for empresa in ("Empresa A", "Empresa B", "Empresa C"):
        r = certo("precos.anotar", usuario_id=eu, processo_id=compra, item_id=item, acao="cotou", empresa=empresa, valor=valor, dia=db.agora_iso()[:10])
        assert "recusado" not in r, r


def com_um_item_sem_preco(quem, forma="dispensa_por_valor", motivo=None):  # noqa: F811
    """90 cadeiras com preço e 100 camisetas sem, na etapa dos preços."""
    eu = quem["saude"]
    compra = certo("pedido.abrir", usuario_id=eu, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": "unidade"} for q, t in (("90", CADEIRAS), ("100", CAMISETAS))])["id"]
    confirma_o_motivo(eu, compra)
    assert mudar(eu, compra, forma, motivo)["mudou"] is True
    escolher(eu, compra)
    certo("precos.ler", usuario_id=eu, processo_id=compra)
    CON["banco"].execute("UPDATE precos_achados_do_item SET conferido = true")          # a conferência acabou, e nenhum dos dois tem preço
    CON["banco"].commit()
    if forma != "emergencia":
        certo("compra.justificar", usuario_id=eu, processo_id=compra, porque=PORQUE)
    return compra


def na_etapa_dos_precos(quem):  # noqa: F811
    compra = com_um_item_sem_preco(quem)
    r = responde(quem, compra)
    assert r.get("feito") is True, (r, ler(quem["saude"], compra)["precos"])          # o preço só se põe depois desta aprovação
    anota(quem["saude"], compra, CADEIRAS, "702.78")
    lida = ler(quem["saude"], compra)
    assert onde(quem["saude"], compra) == ("pesquisa-de-precos", "conferir") and lida["precos"]["total"] == Decimal("63250.20") and [n for _, n in forma_da_compra.sem_preco(lida)] == [CAMISETAS]
    return compra


def baixa(site, compra, tipo, **mais):  # noqa: F811
    r = site.abre("saude", "/documento/baixar", "&".join([f"processo={compra}", f"tipo={tipo}", *(f"{k}={v}" for k, v in mais.items())]))
    return r, r["headers"].get("content-type", "") == "application/pdf"


def test_a_aprovacao_segue_porque_o_preco_so_se_poe_na_etapa_dos_precos(quem, site):  # noqa: F811
    compra = com_um_item_sem_preco(quem)
    item = certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)["itens"][0]["item_id"]
    assert "recusado" in certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa="Empresa A", valor="10", dia=db.agora_iso()[:10])
    pagina = site.pagina("central", "/compra", f"processo={compra}")
    assert "Falta o preço de “cadeira de escritório da sala” e de mais 1 item. Ele entra na etapa seguinte" in pagina and 'value="aprovou"' in pagina


def test_com_item_sem_preco_nenhum_pdf_da_dispensa_sai_e_a_tela_leva_ao_item(quem, site):  # noqa: F811
    compra = na_etapa_dos_precos(quem)
    lida = ler(quem["saude"], compra)
    item = forma_da_compra.sem_preco(lida)[0][0]
    leva = f"/precos?processo={compra}&item={item}#item-{item}"
    for tipo in ("estudo_tecnico", "mapa_de_precos"):
        r, pdf = baixa(site, compra, tipo)
        assert not pdf and r["statusCode"] == 303 and r["headers"]["location"].endswith(leva)
        r, pdf = baixa(site, compra, tipo, na_tela=1)
        assert not pdf and r["statusCode"] == 409 and CAMISETAS in r["body"] and f"item={item}" in r["body"]
    assert baixar_documentos.prontos(lida) in (["pedido"], [])
    for rota, mais in ((tela_da_compra.LISTA, "&painel=documentos"), ("/documento", "&tipo=estudo_tecnico"), ("/precos", ""), ("/precos", "&tabela=1")):
        pagina = site.pagina("saude", rota, f"processo={compra}{mais}")
        assert leva in pagina and f"PDF: falta o preço de “{CAMISETAS}”" in pagina, rota
    assert f"Valor da compra: {SOMA}" not in site.pagina("saude", tela_da_compra.LISTA, f"processo={compra}&painel=documentos")
    assert "recusado" in andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    tabela = site.pagina("saude", "/precos", f"processo={compra}&tabela=1")          # é o texto do mapa e da planilha
    assert f"Valor estimado da compra: {SOMA}" not in tabela and f"ainda não está pronto. Falta o preço do item 2 ({CAMISETAS})." in tabela
    assert '<details class="item-preco" id="item-' + str(item) in site.pagina("saude", "/precos", f"processo={compra}&item={item}")


def test_o_preco_que_faltava_entra_e_a_compra_passa_do_limite(quem, site, banco):  # noqa: F811
    compra = na_etapa_dos_precos(quem)
    anota(quem["saude"], compra, CAMISETAS, "90")
    assert ler(quem["saude"], compra)["precos"]["total"] == Decimal("72250.20")
    assert not baixa(site, compra, "estudo_tecnico")[1]          # antes mesmo de o setor de compras fechar
    fecha_os_precos(quem, compra)
    assert onde(quem["saude"], compra) == PARADA
    assert banco.execute("SELECT para_etapa FROM movimento_do_processo WHERE processo_id = %s ORDER BY id DESC LIMIT 1", (compra,)).fetchone()["para_etapa"] == "estudo-tecnico"
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Escolha outra forma para a compra" in pagina and "R$ 72.250,20" in pagina and "R$ 68.817,19" in pagina
    assert not baixa(site, compra, "estudo_tecnico")[1] and "recusado" in mudar(quem["saude"], compra, "dispensa_por_valor")
    assert mudar(quem["saude"], compra, "licitacao")["mudou"] is True and onde(quem["saude"], compra) == ("estudo-tecnico", "escrever")


def test_o_preco_que_faltava_com_uma_cotacao_so_ja_segura_a_justificativa(quem, site):  # noqa: F811
    compra = na_etapa_dos_precos(quem)
    item = forma_da_compra.sem_preco(ler(quem["saude"], compra))[0][0]
    certo("precos.anotar", usuario_id=quem["saude"], processo_id=compra, item_id=item, acao="cotou", empresa="Empresa A", valor="90", dia=db.agora_iso()[:10])
    assert not baixa(site, compra, "estudo_tecnico")[1] and "PDF: o valor passou do limite da dispensa" in site.pagina("saude", tela_da_compra.LISTA, f"processo={compra}&painel=documentos")


def test_o_preco_que_faltava_entra_e_a_compra_fica_abaixo(quem, site):  # noqa: F811
    compra = na_etapa_dos_precos(quem)
    anota(quem["saude"], compra, CAMISETAS, "50")
    assert baixa(site, compra, "estudo_tecnico")[1] and baixa(site, compra, "mapa_de_precos")[1]
    assert "Valor estimado da compra: R$ 68.250,20." in site.pagina("saude", "/precos", f"processo={compra}&tabela=1")
    fecha_os_precos(quem, compra)
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever") and baixa(site, compra, "estudo_tecnico")[1]


def test_a_pessoa_tira_o_item_sem_preco(quem, site):  # noqa: F811
    """O item se tira até a justificativa ser aprovada. Depois dela a linha não muda mais (contato/troca_do_item.py), e o caminho é o preço de uma empresa."""
    eu, compra = quem["saude"], com_um_item_sem_preco(quem)
    c = ler(eu, compra)
    fica = next(i for i in c["itens"] if i["texto"] == CADEIRAS)
    so_as_cadeiras = [{"tipo": None, "codigo": None, "unidade": "unidade", "item_id": fica["id"], "texto": CADEIRAS, "quantidade": "90"}]
    r = certo("compra.trocar_item", usuario_id=eu, processo_id=compra, visto=c["trocas"][-1]["id"] if c.get("trocas") else 0, itens=so_as_cadeiras)
    assert "recusado" not in r, r
    if onde(eu, compra)[1] == "justificar":
        certo("compra.justificar", usuario_id=eu, processo_id=compra, porque=PORQUE)
    r = responde(quem, compra)
    assert r.get("feito") is True, (r, onde(eu, compra))
    anota(eu, compra, CADEIRAS, "702.78")
    lida = ler(eu, compra)
    assert lida["precos"]["total"] == Decimal("63250.20") and not forma_da_compra.sem_preco(lida)
    assert baixa(site, compra, "estudo_tecnico")[1] and baixa(site, compra, "mapa_de_precos")[1] and f"Valor estimado da compra: {SOMA}." in site.pagina("saude", "/precos", f"processo={compra}&tabela=1")
    fecha_os_precos(quem, compra)
    assert onde(eu, compra) == ("termo-de-referencia", "escrever")
    outra = na_etapa_dos_precos(quem)
    assert "não muda mais" in certo("compra.trocar_item", usuario_id=eu, processo_id=outra, visto=0, itens=so_as_cadeiras)["recusado"]


@pytest.mark.parametrize("valor", ["50", "900"])
def test_a_emergencia_nao_e_presa_pelo_item_sem_preco_nem_pelo_limite(quem, site, valor):  # noqa: F811
    compra = com_um_item_sem_preco(quem, "emergencia", "A chuva derrubou o telhado da unidade.")
    anota(quem["saude"], compra, CADEIRAS, "702.78")
    assert baixa(site, compra, "estudo_tecnico")[1] and baixa(site, compra, "mapa_de_precos")[1]
    assert SOMA not in site.pagina("saude", "/precos", f"processo={compra}&tabela=1").split("Quem fez a pesquisa")[0].split("Objeto e valor estimado")[-1].split("<table")[0]
    anota(quem["saude"], compra, CAMISETAS, valor)
    fecha_os_precos(quem, compra)
    assert onde(quem["saude"], compra) == ("termo-de-referencia", "escrever")
