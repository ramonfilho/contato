"""As páginas da compra pela tela, sem navegador: o que cada pessoa vê e o que cada envio grava (27/12/2026). O percurso clicado é o de tests/test_compra_no_navegador.py."""
from __future__ import annotations

import html
import json
import re

import pytest

from contato import documentos_do_processo, etapas_da_compra, nuvem, redator_de_exemplo, tela_da_compra
from contato import tela_do_documento as doc
from contato import tela_do_piloto as tela
from tests.test_compra_em_andamento import abrir, andar, ate, banco, com_precos, escolher, escrever, nomear, piloto, quem  # noqa: F401
from tests.test_pedido_pelo_catalogo import BASE, SEGREDO


@pytest.fixture
def site(banco, quem):  # noqa: F811
    fonte = tela.fonte_direta(banco)

    class Site:
        def abre(self, pessoa, rota, consulta="", campos=None):
            sessao = tela.abrir_sessao(SEGREDO, quem[pessoa])
            corpo = "" if campos is None else "&".join(f"{k}={tela.urlencode({'': v})[1:]}" for k, v in {"token": tela.token_do_formulario(SEGREDO, sessao), **campos}.items())
            return tela.tratar({"rawPath": BASE + rota, "rawQueryString": consulta, "cookies": [f"{tela.COOKIE}={sessao}"], "body": corpo,
                                "requestContext": {"http": {"method": "GET" if campos is None else "POST"}}}, fonte, SEGREDO, BASE)

        def pagina(self, pessoa, rota, consulta=""):
            r = self.abre(pessoa, rota, consulta)
            assert r["statusCode"] == 200, r["statusCode"]
            return html.unescape(r["body"])
    return Site()


@pytest.fixture
def com_o_exemplo(banco, monkeypatch):  # noqa: F811
    """O redator de exemplo escreve na mesma hora, na conexão do teste."""
    monkeypatch.setenv(doc.VARIAVEL_DO_EXEMPLO, "1")
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.setattr(redator_de_exemplo, "escrever_sem_esperar", lambda evento: redator_de_exemplo.escrever(evento, tela.fonte_direta(banco).chamar))


def test_a_pagina_mostra_as_9_etapas_com_quem_esta_a_vez_e_o_proximo_passo(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    dela, central = site.pagina("saude", "/compra", f"processo={compra}"), site.pagina("central", "/compra", f"processo={compra}")
    assert [nome for _, nome in etapas_da_compra.ETAPAS if f"<span>{nome}</span>" not in dela] == []
    assert "Etapa 1 de 9:" in dela and "Está com você." in dela and "Falta completar o pedido." in dela and "cadeira de rodas" in dela
    assert "A compra está com a secretaria." in central and "data-escolhe-o-modelo" not in central
    # o responsável e o prazo de cada etapa ficam no painel da lista Compras (Ramon, 02/01/2027). Preencher é de quem vê a compra, e a etapa que já acabou não tem mais o botão
    painel = lambda: site.pagina("saude", "/compras", f"processo={compra}&painel=etapas")  # noqa: E731
    assert ">Preencher</a>" not in dela and painel().count(">Preencher</a>") == 9 and f'id="campos-{compra}-pedido"' in painel()
    escolher(quem["saude"], compra)
    assert painel().count(">Preencher</a>") == 7 and f'id="campos-{compra}-pedido"' not in painel() and f'id="campos-{compra}-estudo-tecnico"' in painel()
    assert site.abre("obras", "/compra", f"processo={compra}")["statusCode"] == 404 and site.abre("saude", "/compra", "processo=999")["statusCode"] == 404
    assert "Nenhuma compra em andamento." in site.pagina("obras", "/compras")
    lista = site.pagina("saude", "/compras")          # a última em que ela mexeu fica no alto, e é a que espera por ela
    assert "Sua última compra" in lista and f'<li class="linha-compra minha" id="compra-{compra}">' in lista and lista.count('<li class="linha-compra') == 1


def test_o_responsavel_o_prazo_e_o_sei_entram_pela_pagina(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    envia = lambda **campos: site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", **campos})  # noqa: E731
    r = envia(etapa="edital", responsavel="Otto", prazo="30/12/2026")
    assert r["statusCode"] == 303 and r["headers"]["location"] == f"{BASE}/compras?processo={compra}&painel=etapas&feito=anotou#etapa-{compra}-edital"
    pagina = site.pagina("central", "/compras", f"processo={compra}&painel=etapas")
    assert "Otto" in pagina and "30/12/2026" in pagina
    # o número do SEI se escreve na página da requisição, sem obrigar, e o histórico da compra diz que ele entrou
    ate(quem["saude"], quem["central"], compra, "requisicao")
    escrever(quem["saude"], compra, "requisicao")
    onde = f"processo={compra}&tipo=requisicao"
    assert "Não é obrigatório agora." in site.pagina("saude", "/documento", onde)
    r = site.abre("saude", "/documento", campos={**do_sei(site.pagina("saude", "/documento", onde)), "processo_no_sei": "2026.0001-2"})
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith("&feito=sei#sei")
    assert do_sei(site.pagina("saude", "/documento", onde))["processo_no_sei"] == "2026.0001-2" and "Número do processo no SEI: 2026.0001-2" in site.pagina("central", "/compra", f"processo={compra}")
    ruim = envia(etapa="edital", responsavel="Otto", prazo="31/02/2026")
    assert ruim["statusCode"] == 400 and "Escreva o dia, o mês e o ano" in html.unescape(ruim["body"]) and "2026-02-31" not in ruim["body"]


def test_sem_redator_ligado_a_pagina_diz_o_que_ja_da_para_fazer(site, quem, monkeypatch):  # noqa: F811
    monkeypatch.delenv(doc.VARIAVEL_DO_REDATOR, raising=False)
    monkeypatch.delenv(doc.VARIAVEL_DO_EXEMPLO, raising=False)
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    onde = f"processo={compra}&tipo=estudo_tecnico"
    pagina = site.pagina("saude", "/documento", onde)
    assert pagina.count("data-de-volta") == 1 and "Voltar para a compra" in pagina      # a página que ainda não tem texto também tem a volta
    assert doc.SEM_REDATOR.format(oque="o estudo técnico") in pagina and "Escrever o estudo técnico</button>" not in pagina, "enquanto a escrita não está ligada, não há botão apagado"
    assert f'href="{BASE}/documento?processo={compra}&tipo=pedido&de=estudo_tecnico">Conferir o pedido</a>' in pagina
    r = site.abre("saude", "/documento", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "escrever"})
    assert r["statusCode"] == 400 and "Escrevendo" not in r["body"]
    # na nuvem, o texto de exemplo não vale nem com a variável ligada
    monkeypatch.setenv(doc.VARIAVEL_DO_EXEMPLO, "1")
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "carga-mapa-compras-tela")
    assert doc.redator_ligado() is False
    with pytest.raises(RuntimeError):
        redator_de_exemplo.escrever({"usuario_id": 1, "documento_id": 1, "processo_id": 1, "tipo": "estudo_tecnico"}, lambda *_: None)


def test_o_documento_e_escrito_corrigido_enviado_e_devolvido_pela_pagina(site, quem, com_o_exemplo):  # noqa: F811
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    comum, onde = {"processo": str(compra), "tipo": "estudo_tecnico", "de": "compra"}, f"processo={compra}&tipo=estudo_tecnico"
    envia = lambda pessoa, **campos: site.abre(pessoa, "/documento", campos={**comum, **campos})  # noqa: E731
    assert envia("saude", acao="escrever")["headers"]["location"] == f"{BASE}/documento?{onde}&de=compra"
    pagina = site.pagina("saude", "/documento", onde)
    assert "Escrito em" in pagina and "Falta 1 dado que só a prefeitura sabe" in pagina and pagina.count(">Corrigir</a>") == 5 and "Exigências aplicadas (5)" in pagina
    assert '<mark class="falta-dado">Falta a dotação orçamentária</mark>' in pagina and "Voltar para a compra" in pagina
    sobre = re.search(r'id="corrigir-4".*?name="sobre" value="(\d+)"', pagina, re.S)[1]
    r = envia("saude", acao="corrigir", ordem="4", sobre=sobre, texto_da_parte="A dotação é a\u00a010.302.\u200b\r\n\r\n\r\n- Fonte 1500 \r\n- Ficha 88")
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith("&feito=corrigiu#parte-4")
    corrigida = site.pagina("saude", "/documento", onde)                                                # os parágrafos e a lista continuam, e a marca invisível some
    assert "Não falta nenhum dado." in corrigida and "<p>A dotação é a 10.302.</p><ul><li>Fonte 1500</li><li>Ficha 88</li></ul>" in corrigida
    velha = envia("saude", acao="corrigir", ordem="4", sobre=sobre, texto_da_parte="Por cima da outra.")       # a página que ficou aberta noutra aba
    assert velha["statusCode"] == 400 and "Outra pessoa mudou esta parte" in html.unescape(velha["body"]) and "Por cima da outra." in velha["body"]
    # o setor de compras lê, e só vê os botões depois do envio
    assert 'value="aprovou"' not in site.pagina("central", "/documento", onde)
    assert envia("saude", acao="enviou", por="secretaria", etapa="estudo-tecnico")["headers"]["location"] == f"{BASE}/compra?processo={compra}&feito=enviou"
    para_aprovar = site.pagina("central", "/documento", onde)
    assert para_aprovar.count('value="aprovou"') == 2 and para_aprovar.count("Devolver com o motivo") == 2 and ">Corrigir</a>" not in para_aprovar      # no fim e na barra
    sem_motivo = envia("central", acao="devolveu", por="compras", etapa="estudo-tecnico", motivo=" ")
    assert sem_motivo["statusCode"] == 400 and "Escreva o que precisa mudar." in sem_motivo["body"]
    envia("central", acao="devolveu", por="compras", etapa="estudo-tecnico", motivo="Falta o prazo.")
    assert "Motivo: Falta o prazo." in site.pagina("saude", "/documento", onde) and ">Continuar</a>" in site.pagina("saude", "/compra", f"processo={compra}")
    # escrever tudo de novo abre a versão 2
    velha = envia("saude", acao="de_novo", sobre=sobre)                       # a página de antes da correção não apaga o que foi corrigido
    assert velha["statusCode"] == 400 and "Este documento foi corrigido depois que você abriu a página." in html.unescape(velha["body"]) and "Fonte 1500" in velha["body"]
    velha = envia("saude", acao="parte_de_novo", ordem="4", sobre=sobre)
    assert velha["statusCode"] == 400 and "Esta parte mudou depois que você abriu a página." in html.unescape(velha["body"]) and "Fonte 1500" in velha["body"] and "Corrigida por" in velha["body"]
    pagina = site.pagina("saude", "/documento", onde)
    vista = re.search(r'name="acao" value="de_novo".*?name="sobre" value="(\d+)"', pagina, re.S)[1]
    assert re.search(r'name="acao" value="parte_de_novo".*?name="sobre" value="(\d+)"', pagina, re.S)
    envia("saude", acao="de_novo", sobre=vista)
    assert "versão 2" in site.pagina("saude", "/documento", onde)


def test_a_pergunta_da_pagina_traz_so_o_que_mudou_e_chama_de_novo_a_escrita_que_parou(site, quem, monkeypatch):  # noqa: F811
    chamadas = []
    monkeypatch.setenv(doc.VARIAVEL_DO_REDATOR, "funcao-do-redator")
    monkeypatch.setattr(nuvem, "disparar", lambda funcao, evento, **_: chamadas.append((funcao, evento)))
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    envia = lambda: site.abre("saude", "/documento", campos={"processo": str(compra), "tipo": "estudo_tecnico", "acao": "escrever"})  # noqa: E731
    envia(), envia()                                                       # o segundo clique não chama outra vez
    assert len(chamadas) == 1 and chamadas[0][0] == "funcao-do-redator" and set(chamadas[0][1]) == {"op", "usuario_id", "processo_id", "documento_id", "tipo"}
    onde = f"processo={compra}&tipo=estudo_tecnico"
    assert "O sistema está escrevendo." in site.pagina("saude", "/documento", onde)
    pergunta = lambda depois_de=0: json.loads(site.abre("saude", "/documento", f"{onde}&pedaco=1&depois_de={depois_de}")["body"])  # noqa: E731
    assert pergunta() | {"segundos": 0} == {"terminou": False, "segundos": 0, "prontas": 0, "todas": 0, "ultima": 0, "partes": [], "demora": False, "teto": False}
    assert re.search(r"<p[^>]*data-demora hidden>", site.pagina("saude", "/documento", onde))
    monkeypatch.setattr(documentos_do_processo, "PARADO_DEPOIS_DE_S", 0)
    pergunta()
    assert len(chamadas) == 2 and chamadas[1][1] == {**chamadas[0][1], "voltas": 1}
    demorou = site.pagina("saude", "/documento", onde)                        # a página avisa que demora e não pede nada
    assert pergunta()["demora"] is True and re.search(r"<p[^>]*data-demora>Está demorando mais do que o normal", demorou) and "tente de novo" not in demorou.lower()


def test_o_que_e_montado_por_regra_volta_pronto_no_mesmo_clique(site, quem, banco, monkeypatch):  # noqa: F811
    monkeypatch.setattr(doc, "MONTADOS_POR_REGRA", {"requisicao": "contato.redator_de_exemplo"})
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "requisicao")
    r = site.abre("saude", "/documento", campos={"processo": str(compra), "tipo": "requisicao", "acao": "escrever"})
    assert r["statusCode"] == 303 and "Escrito em" in site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")


def test_das_liberacoes_cada_documento_volta_para_elas_e_o_aviso_segue_a_etapa(site, quem, monkeypatch):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    pagina = site.pagina("central", "/liberacoes", f"processo={compra}")
    assert "Registrar o parecer favorável" in pagina and pagina.count("&de=aprovacoes") >= 5
    do_pedido = site.abre("central", "/documento", f"processo={compra}&tipo=pedido&de=aprovacoes")          # o documento do pedido é a própria página do pedido
    assert do_pedido["statusCode"] == 303 and do_pedido["headers"]["location"] == f"{BASE}/completar?processo={compra}"
    for tipo in etapas_da_compra.ETAPA_DO_DOCUMENTO:
        aberto = site.pagina("central", "/documento", f"processo={compra}&tipo={tipo}&de=aprovacoes")
        assert "Voltar para as liberações" in aberto and f'href="{BASE}/liberacoes?processo={compra}"' in aberto and "Falta enviar" not in aberto
    assert "A compra está na etapa 8 de 9: Parecer e autorização." in site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    # o texto do edital com dado faltando não segue, e o botão fica apagado
    outra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], outra, "edital")
    for tipo in ("edital", "minuta_do_contrato"):
        escrever(quem["central"], outra, tipo, "Na sala [FALTA: o número da sala].")
    assert re.search(r'type="submit" disabled>Mandar para o parecer</button>', site.pagina("central", "/documento", f"processo={outra}&tipo=edital"))
    # sem preço nenhum, a pesquisa não se envia
    terceira = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], terceira, "pesquisa-de-precos")
    assert re.search(r'type="submit" disabled[^>]*>Enviar ao setor de compras</button>', site.pagina("saude", "/precos", f"processo={terceira}"))
    assert "recusado" in andar(quem["saude"], terceira, "pesquisa-de-precos", "enviou", "secretaria")       # nem por envio direto
    com_precos(quem["saude"], terceira)
    assert "Valor da compra: <strong>R$ 220,00</strong>" in site.pagina("saude", "/precos", f"processo={terceira}&procura=1")


def test_so_a_pessoa_nomeada_ve_aprovar_e_a_pagina_diz_o_nome_dela(site, quem):  # noqa: F811
    nomear(quem["central"], quem["saude"], "estudo_tecnico")
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico")
    andar(quem["saude"], compra, "estudo-tecnico", "enviou", "secretaria")
    central, dela = site.pagina("central", "/compra", f"processo={compra}"), site.pagina("saude", "/compra", f"processo={compra}")
    assert "A compra está com Sara Saúde." in central and 'value="aprovou"' not in central
    assert "espera a sua resposta" in dela and 'name="por" value="aprovador"' in dela
    r = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "aprovou", "por": "aprovador", "etapa": "estudo-tecnico"})
    assert r["statusCode"] == 303 and "Etapa 4 de 9:" in site.pagina("central", "/compra", f"processo={compra}")


def test_o_historico_diz_quem_fez_e_em_nome_de_quem(site, quem):  # noqa: F811
    compra = abrir(quem["central"])
    escolher(quem["central"], compra)
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Carla Central, do setor de compras, em nome da secretaria (Secretaria Municipal de Saúde)" in pagina and "A compra segue sem modelo" in pagina
    assert tela_da_compra.tempo_falado(112) == "1 minuto e 52 segundos" and tela_da_compra.tempo_falado(60) == "1 minuto" and tela_da_compra.quantidade_falada("1000.500") == "1.000,5"
    # o envio sem a confirmação da sessão não grava nada
    r = site.abre("central", "/compra", campos={"token": "de-outro-site", "processo": str(compra), "acao": "anotar", "etapa": "edital", "responsavel": "Fulano"})
    assert r["statusCode"] == 403 and "Fulano" not in site.pagina("central", "/compra", f"processo={compra}")


def test_escrever_sem_modelo_vem_depois_das_compras_que_existem(site, quem):  # noqa: F811
    """Ramon, 27/12/2026: "Escrever sem modelo vem depois da opção de compras que já existem.\""""
    compra = abrir(quem["saude"])
    pagina = site.pagina("saude", "/compras-parecidas", f"processo={compra}")
    assert pagina.index('id="lista"') < pagina.index("Nenhuma serve? O sistema também escreve") < pagina.index(">Escrever sem modelo</button>") and "Voltar para a compra" in pagina


# ---------- duas pessoas na mesma compra ----------

def da_etapa(pagina, qual):
    """O que o navegador manda se a pessoa salvar o formulário como ele veio."""
    return _do_formulario(re.search(rf'<form class="campos-da-etapa" id="campos-\d+-{qual}".*?</form>', pagina, re.DOTALL)[0])


def do_sei(pagina):
    """O mesmo, do número do SEI, que fica na página da requisição."""
    return _do_formulario(re.search(r'<section class="bloco" id="sei".*?</form>', pagina, re.DOTALL)[0])


def _do_formulario(dentro):
    campos = {re.search(r' name="([^"]*)"', c)[1]: html.unescape(re.search(r' value="([^"]*)"', c)[1]) for c in re.findall(r"<input [^>]*>", dentro)}
    del campos["token"]          # é de cada sessão, e o site de teste põe o de quem envia
    return campos


def dois(campos):
    return {c: campos[c] for c in ("responsavel", "prazo")}


def test_a_pagina_aberta_antes_nao_apaga_o_responsavel_nem_o_prazo(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    pagina = lambda pessoa, mais="": site.pagina(pessoa, "/compras", f"processo={compra}&painel=etapas{mais}")  # noqa: E731
    velha = da_etapa(pagina("central"), "edital")
    assert "feito=anotou#" in site.abre("saude", "/compra", campos={**velha, "responsavel": "Otto", "prazo": "30/12/2027"})["headers"]["location"]
    # a página velha salva sem mudar nada, e depois mudando só o prazo por cima do que ela mostrava
    assert f"feito=anotou_de_duas#etapa-{compra}-edital" in site.abre("central", "/compra", campos=velha)["headers"]["location"]
    assert dois(da_etapa(pagina("saude"), "edital")) == {"responsavel": "Otto", "prazo": "30/12/2027"}
    assert "O que mudou nesta compra enquanto você escrevia também está aqui." in pagina("central", "&feito=anotou_de_duas")
    outra = da_etapa(pagina("central"), "edital")
    assert site.abre("saude", "/compra", campos={**outra, "responsavel": "Olga"})["statusCode"] == 303
    assert "feito=anotou_de_duas" in site.abre("central", "/compra", campos={**outra, "prazo": "15/01/2028"})["headers"]["location"]
    assert dois(da_etapa(pagina("saude"), "edital")) == {"responsavel": "Olga", "prazo": "15/01/2028"}
    # quem está com a página em dia apaga, e isso vale. O segundo clique igual não diz que outra pessoa mexeu
    em_dia = da_etapa(pagina("saude"), "edital")
    for _ in range(2):
        assert "feito=anotou#" in site.abre("saude", "/compra", campos={**em_dia, "prazo": ""})["headers"]["location"]
    assert dois(da_etapa(pagina("central"), "edital")) == {"responsavel": "Olga", "prazo": ""}


def test_as_duas_mudaram_o_mesmo_campo_da_etapa_e_nada_se_perde(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    pagina = lambda pessoa: site.pagina(pessoa, "/compras", f"processo={compra}&painel=etapas")  # noqa: E731
    velha = da_etapa(pagina("central"), "edital")
    assert site.abre("saude", "/compra", campos={**velha, "responsavel": "Otto", "prazo": "30/12/2027"})["statusCode"] == 303
    volta = site.abre("central", "/compra", campos={**velha, "prazo": "15/01/2028"})
    corpo = html.unescape(volta["body"])
    assert volta["statusCode"] == 400 and "Outra pessoa mudou o mesmo campo enquanto você escrevia." in corpo
    assert 'data-ui-erro="Enquanto você escrevia, outra pessoa gravou 30/12/2027. Confira qual vale e salve."' in corpo and corpo.count(' data-ui-erro="') == 1
    assert dois(da_etapa(pagina("saude"), "edital")) == {"responsavel": "Otto", "prazo": "30/12/2027"}          # nada foi trocado ainda
    agora = da_etapa(volta["body"], "edital")
    assert dois(agora) == {"responsavel": "Otto", "prazo": "15/01/2028"} and dois(da_etapa(volta["body"], "requisicao")) == {"responsavel": "", "prazo": ""}
    assert site.abre("central", "/compra", campos=agora)["statusCode"] == 303
    assert dois(da_etapa(pagina("saude"), "edital")) == {"responsavel": "Otto", "prazo": "15/01/2028"}
    # o número do SEI segue a mesma regra, e a página que não diz a linha não apaga nada
    ate(quem["saude"], quem["central"], compra, "requisicao")
    escrever(quem["saude"], compra, "requisicao")
    requisicao = lambda pessoa: do_sei(site.pagina(pessoa, "/documento", f"processo={compra}&tipo=requisicao"))  # noqa: E731
    velho = requisicao("saude")
    assert site.abre("saude", "/documento", campos={**velho, "processo_no_sei": "2026.01.123"})["statusCode"] == 303
    volta = site.abre("saude", "/documento", campos={**velho, "processo_no_sei": "2026.09.999"})
    assert volta["statusCode"] == 400 and "outra pessoa gravou 2026.01.123." in html.unescape(volta["body"]) and do_sei(volta["body"])["processo_no_sei"] == "2026.09.999"
    sem_linha = {k: v for k, v in velho.items() if k != "sobre"}
    assert site.abre("saude", "/documento", campos=sem_linha)["statusCode"] == 303 and requisicao("saude")["processo_no_sei"] == "2026.01.123"


def test_o_dia_que_nao_existe_volta_com_o_que_a_pessoa_escreveu(site, quem):  # noqa: F811
    """O envio recusado perdia o nome e o dia que ela tinha escrito. A linha continua a de antes, porque outra pessoa pode gravar enquanto ela corrige."""
    compra = abrir(quem["saude"])
    painel = lambda pessoa: da_etapa(site.pagina(pessoa, "/compras", f"processo={compra}&painel=etapas"), "edital")  # noqa: E731
    velha = painel("central")
    assert site.abre("saude", "/compra", campos={**velha, "prazo": "30/12/2027"})["statusCode"] == 303
    volta = da_etapa(site.abre("central", "/compra", campos={**velha, "responsavel": "Olga", "prazo": "31/02/2028"})["body"], "edital")
    assert dois(volta) == {"responsavel": "Olga", "prazo": "31/02/2028"} and volta["sobre"] == velha["sobre"]
    assert site.abre("central", "/compra", campos={**volta, "prazo": ""})["statusCode"] == 303
    assert dois(painel("saude")) == {"responsavel": "Olga", "prazo": "30/12/2027"}
