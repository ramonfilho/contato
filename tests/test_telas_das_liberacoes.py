"""As telas da requisição, das três liberações e do Pronto para publicar, pelo endereço e pelos envios, como o navegador faz, com o banco de teste."""
from __future__ import annotations

import base64
import html
import re
from datetime import timedelta

import pytest

from contato import complemento_do_pedido, falta_no_pedido, publicacao_da_compra, registro_de_acesso, regras_do_edital, tela_da_compra, tela_das_liberacoes
from contato import tela_do_piloto as tela
from tests.test_complemento_pela_tela import _campos
from tests.test_compra_em_andamento import abrir, andar, banco, certo, piloto, quem  # noqa: F401
from tests.test_pedido_pelo_catalogo import BASE, SEGREDO
from tests.test_requisicao_e_liberacoes import HOJE, NUMEROS, PDF, ate_a_ccoaf, ate_a_requisicao, ate_o_parecer, ate_os_numeros, com_precos, escrever_o_edital  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

HOJE_BR = f"{HOJE():%d/%m/%Y}"


def manda_com_arquivo(con, usuario, campos, nome, conteudo):
    """O envio de um formulário com arquivo, na forma em que o navegador manda: multipart/form-data, em bytes."""
    sessao, limite, corpo = tela.abrir_sessao(SEGREDO, usuario), "----limite7", b""
    for campo, valor in {"token": tela.token_do_formulario(SEGREDO, sessao), **campos}.items():
        corpo += f'--{limite}\r\nContent-Disposition: form-data; name="{campo}"\r\n\r\n{valor}\r\n'.encode()
    corpo += f'--{limite}\r\nContent-Disposition: form-data; name="arquivo"; filename="{nome}"\r\nContent-Type: application/pdf\r\n\r\n'.encode() + conteudo + f"\r\n--{limite}--\r\n".encode()
    return tela.tratar({"rawPath": BASE + "/liberacoes", "rawQueryString": "", "cookies": [f"{tela.COOKIE}={sessao}"], "body": base64.b64encode(corpo).decode(), "isBase64Encoded": True,
                        "headers": {"content-type": f"multipart/form-data; boundary={limite}"}, "requestContext": {"http": {"method": "POST"}}}, tela.fonte_direta(con), SEGREDO, BASE)


def test_a_requisicao_chega_pronta_com_o_texto_para_o_sigma(com_precos, site, quem):  # noqa: F811
    compra = ate_a_requisicao(quem)
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "A requisição está escrita. Falta conferir e enviar." in pagina and ">Continuar</a>" in pagina and "Requisição: montada pelo sistema com os dados da compra" in pagina
    aberta = site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert "Copiar o texto" in aberta and "REQUISIÇÃO DE COMPRA" in aberta and "Itens, quantidades e valores" in aberta and "Enviar ao setor de compras" in aberta
    assert "Copiar o texto" not in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")


def test_a_pagina_diz_o_que_entra_ali_e_so_a_da_vez_tem_formulario(com_precos, site, quem):  # noqa: F811
    compra = ate_a_ccoaf(quem)
    assert ">Continuar</a>" in site.pagina("central", "/compra", f"processo={compra}")
    pagina = site.pagina("central", "/liberacoes", f"processo={compra}")
    assert tela_das_liberacoes.O_QUE_ENTRA in pagina and pagina.count("<form class=\"liberar\"") == 1 and "Registrar que há dinheiro" in pagina and "o grupo da Secretaria de Planejamento que libera o dinheiro" in pagina
    assert pagina.count("Vem depois do edital") == 2 and f'value="{HOJE_BR}"' in pagina
    dela = site.pagina("saude", "/liberacoes", f"processo={compra}")
    assert "<form class=\"liberar\"" not in dela and "Quem registra a resposta é o setor de compras." in dela
    assert site.abre("obras", "/liberacoes", f"processo={compra}")["statusCode"] == 404


@pytest.mark.parametrize("dotacao, dito, colunas", [
    ({"dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"}, "A dotação indicada para a despesa é a 1131.10.301.0016.2110.33903000, a confirmar pela CCOAF antes da reserva.",
     [["1131", "2110", "33903000", ""]]),
    ({"dotacao": "registro"}, "A dotação orçamentária será indicada na formalização de cada contrato (Decreto Municipal 846/2023, artigo 18).", None)], ids=["codigo digitado", "registro de preços"])
def test_o_que_a_pessoa_confirma_no_complete_o_pedido_sai_na_requisicao(com_precos, site, banco, quem, dotacao, dito, colunas):  # noqa: F811
    """O pedido entrega para a requisição, duas etapas depois: o endereço e o prazo da entrega, o plano anual e a dotação, sem ninguém escrever de novo."""
    compra = abrir(quem["saude"])
    banco.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123' WHERE id = %s", (quem["saude"],))          # sem eles a página pergunta antes de seguir
    aberta = site.abre("saude", "/completar", f"processo={compra}")["body"]
    feito = site.abre("saude", "/completar", campos={**_campos(aberta), "processo": str(compra), "acao": "confirmar", "aconteceu": "contrato", "endereco": "Rua Dois, 225, Centro", "plano": "sim", **dotacao})
    assert feito["statusCode"] == 303, re.findall(r'class="br-message danger".*?</div>|data-pergunta-do-que-falta.*?</p>', html.unescape(feito["body"]), re.S)
    ate_a_requisicao(quem, termo="A vigência do contrato é de 12 meses.", compra=compra)
    lido = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao")
    partes = {p["chave"]: p for p in lido["partes"]}
    assert "Entrega: A entrega será neste endereço: Rua Dois, 225, Centro, de uma vez só, e chega em até " in partes["responsavel"]["texto"]
    assert complemento_do_pedido.NO_PLANO in partes["pedido"]["texto"]
    assert f"A verba da compra, como está no pedido:\n\n{dito}" in partes["dinheiro"]["texto"]
    assert "confirmar a" not in "".join(p["texto"] for p in partes.values()) and "[FALTA: a dotação" not in partes["previsao"]["texto"]
    quadro = [q["linhas"] for q in partes["previsao"]["quadros"] if q["titulo"] == "Dotação orçamentária"]
    assert quadro == ([colunas] if colunas else []) and lido["documento"]["faltas"] == 0                # o prazo é o dia que ela disse no Complete o pedido
    pagina = site.pagina("central", "/documento", f"processo={compra}&tipo=requisicao")
    assert "Rua Dois, 225, Centro" in pagina and complemento_do_pedido.NO_PLANO in pagina


def liberar_pela_tela(site, compra, por, resposta, **mais):  # noqa: F811
    return site.abre("central", "/liberacoes", campos={"processo": str(compra), "por": por, "resposta": resposta, "dia": HOJE_BR, "de": "compra", **mais})


def test_a_compra_diz_os_dados_que_faltam_e_a_conta_da_requisicao_bate_com_a_lista(com_precos, site, quem):  # noqa: F811
    """02/01/2027: a página da compra dizia "O pedido seguiu sem estes dados" e não dizia quais, sugeria outra forma depois da escolha, e a requisição contava duas vezes o dado pedido em duas partes."""
    compra = ate_a_requisicao(quem)
    onde, lida = f"processo={compra}", certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    faltam, da_compra = falta_no_pedido.falta(lida), html.unescape(site.pagina("saude", "/compra", onde))
    dita = re.search(r"O pedido seguiu sem estes dados: ([^<]*)\.</p>", da_compra)
    assert faltam and dita[1].lower().split(", ") == [falta_no_pedido.NOMES[c].lower() for c in faltam] and "modelo" not in dita[1] and "dados fecharam" not in da_compra
    assert certo("compra.mudar_a_forma", usuario_id=quem["saude"], processo_id=compra, forma="licitacao")
    escolhida = html.unescape(site.pagina("saude", "/compra", onde))
    assert "Escolhida por" in escolhida and "O sistema sugere" not in escolhida and 'data-abre="campos-forma"' in escolhida
    requisicao = html.unescape(site.pagina("saude", "/documento", f"{onde}&tipo=requisicao"))
    na_lista = requisicao.split('id="falta-no-papel"')[1].split("</ul>")[0].count("<li>")
    contas = [int(n) for n in re.findall(r"Faltam? (\d+) dados?\b", requisicao)]
    assert na_lista and contas and set(contas) == {na_lista}


def test_da_ccoaf_ate_pronto_para_publicar_com_uma_volta_por_correcao(com_precos, site, quem):  # noqa: F811
    compra = ate_a_ccoaf(quem)
    onde = f"processo={compra}"
    ruim = liberar_pela_tela(site, compra, "orcamento", "ha_dinheiro")
    assert ruim["statusCode"] == 400 and "escreva o número da resposta da CCOAF" in html.unescape(ruim["body"])
    torta = liberar_pela_tela(site, compra, "orcamento", "ha_dinheiro", numero="77/2026", dia="31/02/2026")
    assert torta["statusCode"] == 400 and "Escreva o dia, o mês e o ano" in html.unescape(torta["body"]) and 'value="77/2026"' in torta["body"]          # o que já estava escrito fica
    certo_ = liberar_pela_tela(site, compra, "orcamento", "ha_dinheiro", numero="77/2026")
    assert certo_["headers"]["location"] == f"{BASE}/compra?{onde}&feito=ha_dinheiro"
    assert "O edital já pode ser escrito." in site.pagina("central", "/compra", f"{onde}&feito=ha_dinheiro")
    escrever_o_edital(quem, compra)
    edital = site.pagina("central", "/documento", f"{onde}&tipo=edital")
    assert "Faltam só os números da capa, que o Pronto para publicar pede no fim." in edital and re.search(r'type="submit">Mandar para o parecer</button>', edital)
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    # o parecer com correções traz a compra de volta, com o motivo à vista nas duas páginas
    assert "Escreva o que veio na resposta" in html.unescape(liberar_pela_tela(site, compra, "juridico", "com_correcoes")["body"])
    volta = liberar_pela_tela(site, compra, "juridico", "com_correcoes", numero="12/2026", texto_da_liberacao="Falta o índice que corrige o preço.")
    assert volta["headers"]["location"] == f"{BASE}/compra?{onde}&feito=voltou"
    da_compra, do_edital = site.pagina("central", "/compra", onde), site.pagina("central", "/documento", f"{onde}&tipo=edital")
    assert "O jurídico pediu correções. O edital e a minuta voltaram para corrigir." in da_compra and "Motivo: Falta o índice que corrige o preço." in da_compra
    assert "O jurídico pediu correções." in do_edital and "Número 12/2026." in do_edital and "Mandar para a conferência das correções" in do_edital
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True
    registradas = site.pagina("central", "/liberacoes", onde)
    assert "Há dinheiro. Número 77/2026, de " + HOJE_BR in registradas and "em nome da CCOAF" in registradas and "Com correções. Número 12/2026, de " + HOJE_BR in registradas
    assert "Registrar que atendem" in registradas and "Registrar a autorização" not in registradas and "no lugar de um segundo parecer" in registradas
    assert liberar_pela_tela(site, compra, "ressalvas", "atendidas")["headers"]["location"].endswith("&feito=atendidas#ordenador")
    assert "nome e o cargo de quem assinou" in html.unescape(liberar_pela_tela(site, compra, "ordenador", "atestado")["body"])
    assert liberar_pela_tela(site, compra, "ordenador", "atestado", texto_da_liberacao="Secretária da pasta")["headers"]["location"].endswith("&feito=atestado#autoridade")
    fim = liberar_pela_tela(site, compra, "autoridade", "autorizada", numero="31/2026")
    assert fim["headers"]["location"] == f"{BASE}/publicar?{onde}&feito=autorizada"
    # os números, só agora
    pagina = site.pagina("central", "/publicar", onde)
    disputa = regras_do_edital.calendario(HOJE(), "material").disputa
    assert "Faltam os números, o nome do pregoeiro e o dia da disputa." in pagina and f'value="{disputa:%d/%m/%Y}"' in pagina and "8 dias úteis" in pagina and 'name="pregoeiro"' in pagina and pagina.count(">Abrir</a>") >= 7
    assert "Quem preenche é o setor de compras." in site.pagina("saude", "/publicar", onde)
    sem_sei = site.abre("central", "/publicar", campos={"processo": str(compra), **{**NUMEROS, "processo_no_sei": ""}, "dia_da_disputa": f"{disputa:%d/%m/%Y}", "sugerido": disputa.isoformat()})
    assert sem_sei["statusCode"] == 400 and "falta preencher o número do processo no SEI" in html.unescape(sem_sei["body"]) and 'value="15/2027"' in sem_sei["body"]
    feito = site.abre("central", "/publicar", campos={"processo": str(compra), **NUMEROS, "dia_da_disputa": f"{disputa:%d/%m/%Y}", "sugerido": disputa.isoformat()})
    assert feito["statusCode"] == 303 and feito["headers"]["location"].endswith("&feito=pronta")
    pronta = site.pagina("central", "/publicar", onde)
    assert "O edital está pronto para publicar." in pronta and "26.0.000001234-5" in pronta and f"{disputa:%d/%m/%Y}, às 09h30min" in pronta and "Mudar os números ou a data" in pronta
    assert "Prontas para publicar (1)" in site.pagina("central", "/compras") or "Pronta" in site.pagina("central", "/compras")
    # o histórico diz quem fez cada passo e em nome de quem
    historico = site.pagina("saude", "/compra", onde)
    for dito in ("Registrou que a CCOAF disse que há dinheiro, número 77/2026, de ", "Carla Central, do setor de compras, em nome da CCOAF", "Registrou que o jurídico pediu correções",
                 "em nome do jurídico", "Registrou que as correções atendem ao parecer", "em nome do ordenador de despesas", "em nome da autoridade", "Sara Saúde, da secretaria (Secretaria Municipal de Saúde)", "Gravou os números do edital"):
        assert dito in historico, dito


def test_o_registro_de_acesso_diz_quem_respondeu_e_se_liberou_ou_devolveu(com_precos, site, banco, quem):  # noqa: F811
    """O formulário daqui não manda "aprovou" nem "devolveu", e a página nova sem nome no registro caía em "Endereço que não existe"."""
    compra = ate_a_ccoaf(quem)
    liberar_pela_tela(site, compra, "orcamento", "ha_dinheiro")                                        # falta o número, e nada é gravado
    for _ in range(2):                                                                                 # o segundo envio chega depois de a compra andar
        liberar_pela_tela(site, compra, "orcamento", "ha_dinheiro", numero="77/2026")
    escrever_o_edital(quem, compra)
    andar(quem["central"], compra, "edital", "enviou", "compras")
    liberar_pela_tela(site, compra, "juridico", "com_correcoes", texto_da_liberacao="Falta o anexo dos itens.")
    linhas = banco.execute("SELECT o_que, pagina, detalhe, processo_id FROM registro_de_acesso WHERE o_que <> 'abriu' ORDER BY id").fetchall()
    assert [tuple(dict(l).values()) for l in linhas] == [("recusado", "liberacoes", None, compra), ("aprovou", "liberacoes", "orcamento", compra), ("recusado", "liberacoes", None, compra),
                                                         ("devolveu", "liberacoes", "juridico", compra)]
    assert {"liberacoes", "publicar"} <= set(registro_de_acesso.PAGINAS)


def test_o_envio_direto_pela_pagina_da_compra_nao_registra_liberacao(com_precos, site, quem):  # noqa: F811
    """As páginas da compra e dos documentos aceitavam aprovar em nome da CCOAF, do jurídico e da autoridade, sem número, texto nem arquivo."""
    compra = ate_a_ccoaf(quem)
    for por, etapa in (("orcamento", "requisicao"), ("juridico", "aprovacoes"), ("autoridade", "aprovacoes")):
        for rota in ("/compra", "/documento"):
            for acao in ("aprovou", "devolveu"):
                r = site.abre("central", rota, campos={"processo": str(compra), "tipo": "requisicao", "por": por, "etapa": etapa, "acao": acao, "motivo": "Falta algo.", "texto": "Pela legalidade."})
                assert r["statusCode"] == 400 and "página das três liberações" in html.unescape(r["body"]), (por, rota, acao)
        assert certo("compra.ler", usuario_id=quem["central"], processo_id=compra)["andamentos"][-1]["por"] != por
        if por == "orcamento":
            liberar_pela_tela(site, compra, "orcamento", "ha_dinheiro", numero="77/2026")
            escrever_o_edital(quem, compra)
            andar(quem["central"], compra, "edital", "enviou", "compras")
        elif por == "juridico":
            assert liberar_pela_tela(site, compra, "juridico", "favoravel", texto_da_liberacao="   ")["statusCode"] == 400
            liberar_pela_tela(site, compra, "juridico", "favoravel", texto_da_liberacao="Pela legalidade.")
    assert liberar_pela_tela(site, compra, "autoridade", "autorizada", dia="")["statusCode"] == 400


def test_o_parecer_em_pdf_sobe_e_desce_inteiro(com_precos, site, banco, quem):  # noqa: F811
    compra = ate_o_parecer(quem)
    campos = {"processo": str(compra), "por": "juridico", "resposta": "favoravel", "dia": HOJE_BR, "numero": "12/2026", "texto_da_liberacao": ""}
    trocado = manda_com_arquivo(banco, quem["central"], campos, "parecer.pdf", b"MZ programa")
    assert trocado["statusCode"] == 400 and "PDF ou uma foto em PNG ou JPG. Escolha o arquivo de novo." in html.unescape(trocado["body"])
    grande = manda_com_arquivo(banco, quem["central"], campos, "parecer.pdf", PDF + b"0" * 4_000_000)
    assert grande["statusCode"] == 400 and "O arquivo passa de 4 MB." in html.unescape(grande["body"])
    r = manda_com_arquivo(banco, quem["central"], campos, "Parecer nº 12.pdf", PDF)
    assert r["statusCode"] == 303, html.unescape(re.sub("<[^>]+>", " ", r["body"]))[:900]
    pagina = site.pagina("central", "/liberacoes", f"processo={compra}")
    qual = re.search(r"arquivo=(\d+)", pagina)[1]
    assert "Baixar Parecer nº 12.pdf" in pagina
    baixado = site.abre("saude", "/liberacoes", f"processo={compra}&arquivo={qual}")
    assert baixado["isBase64Encoded"] is True and base64.b64decode(baixado["body"]) == PDF and baixado["headers"]["content-type"] == "application/pdf"
    assert "attachment" in baixado["headers"]["content-disposition"]
    assert site.abre("obras", "/liberacoes", f"processo={compra}&arquivo={qual}")["statusCode"] == 404


def test_a_data_que_ficou_curta_e_refeita_num_botao(com_precos, site, quem, monkeypatch):  # noqa: F811
    compra = ate_os_numeros(quem)
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    assert "Refazer a data" not in site.pagina("central", "/publicar", f"processo={compra}")
    depois, agora = HOJE() + timedelta(days=10), tela_da_compra.agora
    monkeypatch.setattr(tela_da_compra, "agora", lambda: agora() + timedelta(days=10))
    monkeypatch.setattr(publicacao_da_compra, "hoje", lambda: depois)
    assert "Refazer a data" in site.pagina("central", "/publicar", f"processo={compra}")
    r = site.abre("central", "/publicar", campos={"processo": str(compra), "refazer": "1"})
    assert r["statusCode"] == 303
    pagina = site.pagina("central", "/publicar", f"processo={compra}")
    assert "Refazer a data" not in pagina and f"{regras_do_edital.calendario(depois, 'material').disputa:%d/%m/%Y}, às" in pagina


@pytest.mark.parametrize("rota", ["/liberacoes", "/publicar"])
def test_antes_da_hora_a_pagina_diz_o_que_falta(com_precos, site, quem, rota):  # noqa: F811
    compra = ate_a_requisicao(quem)
    pagina = site.pagina("central", rota, f"processo={compra}")
    assert "A requisição está escrita. Falta conferir e enviar." in pagina and '<form class="liberar"' not in pagina and '<form class="numeros"' not in pagina
    assert site.abre("central", rota, "processo=999")["statusCode"] == 404
