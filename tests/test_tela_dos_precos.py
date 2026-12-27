"""A página da pesquisa de preços (contato/tela_dos_precos.py), pela mesma porta da nuvem e em cima do banco de teste: a pesquisa, a conta e as travas são as de verdade."""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import json
import re
import threading
import zipfile
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

import pytest

from contato import busca_de_precos, juiz_da_base_de_leitura, juiz_dos_precos, pesquisa_de_precos, tabela_dos_precos, tela_dos_precos
from contato import tela_do_piloto as tela
from tests.test_compra_em_andamento import ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import carregar, preco

BASE, SEGREDO = "/compras-teste", "s" * 40
RAIZ = Path(__file__).resolve().parents[1]
UMA_POR_VEZ = threading.Lock()


class Pessoa:
    def __init__(self, usuario_id: int):
        self.id, self.sessao = usuario_id, tela.abrir_sessao(SEGREDO, usuario_id)
        self.fonte = tela.Fonte(self.chama)

    def chama(self, op: str, argumentos: dict, leitura_s: float | None = None) -> object:
        with UMA_POR_VEZ:       # o teste tem uma conexão só. Na nuvem cada chamada é uma função, e o preparo faz várias ao mesmo tempo
            return json.loads(json.dumps(certo(op, **argumentos), default=str))

    def pede(self, metodo: str, caminho: str, corpo: str = "", **cabecalhos: str) -> dict:
        partes = urlsplit(caminho)
        return tela.tratar({"rawPath": BASE + partes.path, "rawQueryString": partes.query, "cookies": [f"{tela.COOKIE}={self.sessao}"], "body": corpo,
                            "headers": {"content-type": "application/x-www-form-urlencoded", **cabecalhos}, "requestContext": {"http": {"method": metodo}}}, self.fonte, SEGREDO, BASE)

    def abre(self, compra: int, **consulta: object) -> str:
        r = self.pede("GET", "/precos?" + urlencode({"processo": compra, "procura": 1, **consulta}))
        assert r["statusCode"] == 200, r["body"][:300]
        return r["body"]

    def manda(self, compra: int, **campos: object) -> dict:
        return self.pede("POST", "/precos", urlencode({"token": tela.token_do_formulario(SEGREDO, self.sessao), "processo": compra, "de": "compra", **campos}))


    def responde(self, compra: int, arquivo: tuple[str, bytes] | None = ("proposta.pdf", b"%PDF-1.4 proposta"), **campos: object) -> dict:
        """A resposta da empresa, com o arquivo, como o navegador manda: multipart, que a AWS entrega em base64."""
        limite, todos = "----Teste123", {"token": tela.token_do_formulario(SEGREDO, self.sessao), "processo": compra, "de": "compra", "acao": "cotou", **campos}
        corpo = b"".join(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in todos.items())
        nome, dados = arquivo or ("", b"")
        corpo += f'--{limite}\r\nContent-Disposition: form-data; name="arquivo"; filename="{nome}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + dados + f"\r\n--{limite}--\r\n".encode()
        return tela.tratar({"rawPath": BASE + "/precos", "rawQueryString": "", "cookies": [f"{tela.COOKIE}={self.sessao}"], "body": base64.b64encode(corpo).decode(), "isBase64Encoded": True,
                            "headers": {"content-type": f"multipart/form-data; boundary={limite}"}, "requestContext": {"http": {"method": "POST"}}}, self.fonte, SEGREDO, BASE)


def texto(pagina: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pagina)))


def item(pagina: str, nome: str) -> str:
    """O pedaço da página que é de um item."""
    return next(p for p in re.split(r'(?=<details class="item-preco")', pagina)[1:] if f'<span class="nome">{nome}</span>' in p)


@pytest.fixture
def compra(banco, quem):  # noqa: F811
    """Uma compra na etapa dos preços: a cadeira com quatro preços, a muleta com dois, e o andador que ninguém vendeu."""
    carregar(banco, *(preco(n, v) for n, v in ((1, 500.0), (2, 600.0), (3, 700.0), (4, 610.0))),
             *(preco(n, v, descricao="MULETA AXILAR DE ALUMINIO") for n, v in ((11, 80.0), (12, 90.0))))
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[
        {"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": "unidade"} for t, q in (("cadeira de rodas", "2"), ("muleta axilar", "10"), ("andador articulado", "3"))])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    return r["id"]


@pytest.fixture
def dela(quem):  # noqa: F811
    return Pessoa(quem["saude"])


@pytest.fixture
def central(quem):  # noqa: F811
    return Pessoa(quem["central"])


def test_a_primeira_abertura_mostra_a_moldura_e_pede_a_pesquisa_em_seguida(compra, dela):
    r = dela.pede("GET", f"/precos?processo={compra}&de=compras")
    assert "Estamos procurando os preços desta compra. São 3 itens." in texto(r["body"]) and "procura=1" in r["body"] and 'class="item-preco"' not in r["body"]
    dela.abre(compra)
    depois = dela.pede("GET", f"/precos?processo={compra}&de=compras")["body"]
    assert "data-procura-os-precos" not in depois and depois.count('class="item-preco"') == 3


def test_a_lista_mostra_o_preco_o_total_quantos_valem_e_o_que_falta(compra, dela):
    pagina = dela.abre(compra)
    cadeira, muleta, andador = (item(pagina, n) for n in ("cadeira de rodas", "muleta axilar", "andador articulado"))
    assert all(t in texto(cadeira) for t in ("R$ 605,00", "R$ 1.210,00", "Resolvido")) and 'data-rotulo="Preços que valem">4<' in cadeira
    assert all(t in texto(muleta) for t in ("R$ 85,00", "R$ 850,00", "Falta justificar")) and 'data-rotulo="Preços que valem">2<' in muleta
    assert "Sem preço" in texto(andador) and 'data-rotulo="Preços que valem">0<' in andador
    assert "Faltam resolver 2 itens para enviar." in texto(pagina) and "Valor da compra: R$ 2.060,00" in texto(pagina)
    assert " open>" in muleta and " open>" not in cadeira.split("<summary>")[0] + andador.split("<summary>")[0]       # o primeiro que falta já vem aberto


def test_o_filtro_deixa_so_o_que_pede_atencao_e_apaga_quando_nao_ha_nada(compra, dela, banco, quem):  # noqa: F811
    pagina = dela.abre(compra, atencao=1)
    assert "Só o que pede atenção (2)" in texto(pagina) and 'class="lista-precos so-atencao"' in pagina
    assert " data-atencao" in item(pagina, "muleta axilar").split("<summary>")[0] and " data-atencao" not in item(pagina, "cadeira de rodas").split("<summary>")[0]
    assert "atencao=1" not in re.search(r'<a [^>]*data-so-atencao[^>]*>', pagina)[0]          # ligado, o botão leva de volta à lista inteira
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    assert re.search(r'<button[^>]* disabled title="Nenhum item pede atenção."', dela.abre(r["id"]))


def test_a_pagina_e_so_de_quem_ve_a_compra_e_a_etapa_que_nao_comecou_nao_pesquisa(compra, quem, banco):  # noqa: F811
    assert "não" in texto(Pessoa(quem["obras"]).pede("GET", f"/precos?processo={compra}&procura=1")["body"]).lower()
    nova = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])["id"]
    assert "ainda não começou" in texto(Pessoa(quem["saude"]).abre(nova))
    assert banco.execute("SELECT count(*) AS n FROM precos_achados_do_item WHERE processo_id = %s", (nova,)).fetchone()["n"] == 0


def aviso_e_volta(r: dict) -> str:
    assert r["statusCode"] in (302, 303), texto(r["body"])[:600]
    return r["headers"].get("location") or r["headers"]["Location"]


def test_o_item_mostra_de_que_compra_veio_cada_preco_e_por_que_o_resto_nao_vale(compra, dela, quem, banco):  # noqa: F811
    carregar(banco, preco(5, 5000.0), preco(6, 610.0, unidade="CAIXA"))
    r = certo("pedido.abrir", usuario_id=dela.id, secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    cadeira = item(dela.abre(r["id"]), "cadeira de rodas")
    dito = texto(cadeira)
    assert "4 preços que valem" in dito and "PREFEITURA DE BETIM 1 (Betim, MG)" in dito and "contrato 1/2026" in dito and "Comprou 10 UNIDADE" in dito
    assert "EMPRESA 1" in dito and "00.000.000/0000-01" in dito and "Tribunal de Contas de Minas" in dito and re.search(r"\d{2}/\d{2}/\d{4}", dito)
    assert "2 preços ficaram de fora da conta" in dito and "Preço excessivamente elevado: passa de R$" in dito and "unidade é outra" in dito, dito[-900:]


def test_tirar_pede_o_motivo_refaz_a_conta_e_por_de_volta_desfaz(compra, dela):
    muleta = item(dela.abre(compra), "muleta axilar")
    numero = re.search(r'id="item-(\d+)"', muleta)[1]
    qual = re.search(r'name="preco_id" value="(\d+)"', muleta)[1]
    sem = dela.manda(compra, acao="tirou", item=numero, preco_id=qual, texto="")
    assert sem["statusCode"] == 400 and "Escreva por que esse preço saiu." in texto(sem["body"])
    volta = aviso_e_volta(dela.manda(compra, acao="tirou", item=numero, preco_id=qual, texto="O produto é outro.", de="compras"))
    assert volta.endswith(f"/precos?processo={compra}&de=compras&item={numero}&feito=tirou#item-{numero}")
    pagina = dela.abre(compra, item=numero, feito="tirou", de="compras")
    muleta = item(pagina, "muleta axilar")
    assert "Preço tirado da conta." in texto(pagina) and " open>" in muleta.split("<summary>")[0] and "O produto é outro." in texto(muleta) and 'data-rotulo="Preços que valem">1<' in muleta
    aviso_e_volta(dela.manda(compra, acao="pos", item=numero, preco_id=qual))
    assert 'data-rotulo="Preços que valem">2<' in item(dela.abre(compra), "muleta axilar")


def test_o_preco_que_foi_ao_setor_de_compras_nao_muda_por_envio_direto(compra, dela, central):
    muleta = item(dela.abre(compra), "muleta axilar")
    numero, qual = re.search(r'id="item-(\d+)"', muleta)[1], re.search(r'name="preco_id" value="(\d+)"', muleta)[1]
    fora = central.manda(compra, acao="tirou", item=numero, preco_id=qual, texto="Não quero este.")
    assert fora["statusCode"] == 400 and "não está com você agora" in texto(fora["body"]) and 'name="preco_id"' not in fora["body"]
    assert 'data-rotulo="Preços que valem">2<' in item(dela.abre(compra), "muleta axilar")


def test_a_justificativa_ja_vem_escrita_e_resolve_o_item_com_menos_de_tres_precos(compra, dela, central):
    pagina = dela.abre(compra)
    muleta, andador = item(pagina, "muleta axilar"), item(pagina, "andador articulado")
    numero = re.search(r'id="item-(\d+)"', muleta)[1]
    escrita = html.unescape(re.search(r"<textarea[^>]*>([^<]+)</textarea>", muleta)[1])
    assert "achou só 2 preços" in escrita and "decreto 826/2023" in escrita and "Usar esta justificativa" in texto(muleta)
    assert 'id="justificativa-' not in andador and "Usar as" not in texto(pagina)          # sem preço nenhum, justificar não resolve. Com uma só, não há botão para todas
    assert "Escreva a justificativa." in texto(dela.manda(compra, acao="justificou", item=numero, texto="  ")["body"])
    aviso_e_volta(dela.manda(compra, acao="justificou", item=numero, texto=escrita))
    pagina = dela.abre(compra)
    assert "Com justificativa" in texto(item(pagina, "muleta axilar")) and "Falta resolver 1 item para enviar." in texto(pagina) and "Gravar a mudança" in texto(item(pagina, "muleta axilar"))
    do_central = item(central.abre(compra), "muleta axilar")
    assert "achou só 2 preços" in texto(do_central) and "<textarea" not in do_central       # o setor de compras lê, e não muda


def test_um_botao_usa_todas_as_justificativas_que_ja_estao_escritas(compra, dela, quem, banco):  # noqa: F811
    carregar(banco, *(preco(n, v, descricao="BENGALA DE ALUMINIO REGULAVEL") for n, v in ((21, 30.0), (22, 34.0))))
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[
        {"tipo": None, "codigo": None, "quantidade": "5", "texto": t, "unidade": "unidade"} for t in ("muleta axilar", "bengala de alumínio")])["id"]
    ate(quem["saude"], quem["central"], r, "pesquisa-de-precos")
    assert "Usar as 2 justificativas" in texto(dela.abre(r))
    assert aviso_e_volta(dela.manda(r, acao="justificou_todas")).endswith("&feito=justificou_todas#h-precos")
    pagina = dela.abre(r, feito="justificou_todas")
    assert "Todos os itens têm preço." in texto(pagina) and "Usar as" not in texto(pagina) and not re.search(r"<button[^>]*disabled[^>]*>Enviar ao setor de compras", pagina)


def test_o_pedido_de_preco_vem_pronto_com_quem_ja_vendeu_e_a_resposta_entra_na_conta(compra, dela):
    muleta = item(dela.abre(compra), "muleta axilar")
    numero = re.search(r'id="item-(\d+)"', muleta)[1]
    pedido = html.unescape(re.search(r'<textarea id="pedido-[^>]*>([^<]+)</textarea>', muleta)[1])
    assert all(t in pedido for t in ("Assunto: Pedido de preço de muleta axilar", "Quantidade: 10 unidade", "Contagem", "CNPJ", "A data da proposta", "Sara Saúde"))
    assert not re.search(r"[;\u2014]|marca", pedido, re.IGNORECASE) and re.search(r"até \d{2}/\d{2}/\d{4}\.", pedido)
    assert "Empresas que já venderam este item" in texto(muleta) and "EMPRESA 11" in texto(muleta) and "Nenhuma empresa foi consultada para este item." in texto(muleta)
    hoje = dt.date.today().strftime("%d/%m/%Y")
    aviso_e_volta(dela.manda(compra, acao="consultou", item=numero, empresa="EMPRESA 11", cnpj="00.000.000/0000-11", dia=hoje))
    aviso_e_volta(dela.manda(compra, acao="consultou", item=numero, empresa="Ortopedia Betim", dia=hoje))
    muleta = item(dela.abre(compra), "muleta axilar")
    assert "Empresas consultadas (2)" in texto(muleta) and texto(muleta).count("Não respondeu") == 2 and "Consultada" in texto(muleta)
    aviso_e_volta(dela.responde(compra, item=numero, empresa="Ortopedia Betim", valor="1.095,50", dia=hoje))
    muleta = item(dela.abre(compra), "muleta axilar")
    assert texto(muleta).count("Não respondeu") == 1 and f"Respondeu em {hoje}" in texto(muleta) and "R$ 1.095,50" in texto(muleta) and 'data-rotulo="Preços que valem">3<' in muleta
    assert "Resposta ao pedido de preço da prefeitura" in texto(muleta) and "Resolvido" in texto(muleta)
    cotacao = re.search(r'value="desfez_a_cotacao".*?name="preco_id" value="(\d+)"', muleta)[1]
    aviso_e_volta(dela.manda(compra, acao="desfez_a_cotacao", item=numero, preco_id=cotacao))
    assert texto(item(dela.abre(compra), "muleta axilar")).count("Não respondeu") == 2


def test_a_resposta_recusada_volta_com_o_que_foi_escrito(compra, dela, central):
    andador = item(dela.abre(compra), "andador articulado")
    numero = re.search(r'id="item-(\d+)"', andador)[1]
    assert "Peça o preço às empresas" in texto(andador)
    for campos, frase in (({"valor": "12,50", "dia": "amanhã"}, "Escreva o dia, o mês e o ano"), ({"valor": "doze", "dia": "01/12/2026"}, "Escreva o preço de uma unidade"),
                          ({"valor": "12,50", "dia": "01/12/2999"}, "não pode ser depois de hoje")):
        r = dela.responde(compra, item=numero, empresa="Ortopedia Betim", **campos)
        voltou = item(r["body"], "andador articulado")
        assert r["statusCode"] == 400 and frase in texto(r["body"]) and 'value="Ortopedia Betim"' in voltou and " open>" in voltou.split("<summary>")[0]
    escolhida = item(dela.abre(compra, item=numero, empresa="Casa do Andador"), "andador articulado")
    assert re.search(rf'id="empresa-{numero}"[^>]*value="Casa do Andador"', escolhida)
    do_central = item(central.abre(compra), "andador articulado")
    assert "Empresas consultadas" in texto(do_central) and "<form" not in do_central


def test_a_proposta_anexada_volta_igual_e_o_que_nao_serve_diz_por_que(compra, dela, quem):  # noqa: F811
    numero = re.search(r'id="item-(\d+)"', item(dela.abre(compra), "andador articulado"))[1]
    hoje, dados = dt.date.today().strftime("%d/%m/%Y"), b"%PDF-1.4\r\n--\r\n\x00\xff\r\n\r\nfim\r\n"
    for arquivo, frase in ((None, "Anexe a proposta da empresa"), (("x.pdf", b"%PDF" + b"0" * 4_000_000), "O arquivo passa de 4 MB"), (("x.docx", b"PK\x03\x04"), "precisa ser um PDF ou uma foto")):
        r = dela.responde(compra, arquivo, item=numero, empresa="Casa do Andador", valor="250", dia=hoje)
        assert r["statusCode"] == 400 and frase in texto(r["body"]) and 'value="Casa do Andador"' in r["body"]
    aviso_e_volta(dela.responde(compra, ("C:\\\\pasta\\\\Orçamento nº 12.pdf", dados), item=numero, empresa="Casa do Andador", valor="250", dia=hoje))
    pagina = item(dela.abre(compra), "andador articulado")
    assert "Orçamento nº 12.pdf" in texto(pagina) and "Falta justificar" in texto(pagina)
    baixa = re.search(r'href="[^"]*?(/precos\?[^"]*anexo=\d+)"', pagina)[1].replace("&amp;", "&")
    r = dela.pede("GET", baixa)
    assert r["statusCode"] == 200 and base64.b64decode(r["body"]) == dados and r["headers"]["content-type"] == "application/pdf" and "Or%C3%A7amento" in r["headers"]["content-disposition"]
    assert Pessoa(quem["obras"]).pede("GET", baixa)["statusCode"] == 404                       # a outra secretaria não baixa
    assert dela.pede("POST", "/compra", "x", **{"content-type": "multipart/form-data; boundary=a"})["statusCode"] in (400, 403)      # só a página dos preços recebe arquivo


def pagina_da_compra(pessoa: Pessoa, compra: int) -> str:
    return texto(pessoa.pede("GET", f"/compra?processo={compra}")["body"])


def test_enviar_fechar_e_devolver_levam_o_total_e_a_situacao_para_a_compra(compra, dela, central):
    def botao_de_enviar() -> str:
        return re.search(r"<button[^>]*>Enviar ao setor de compras</button>", dela.abre(compra))[0]

    assert "disabled" in botao_de_enviar() and "Falta resolver: muleta axilar, andador articulado." in botao_de_enviar()
    cedo = dela.manda(compra, acao="enviou", por="secretaria", etapa="pesquisa-de-precos")
    assert cedo["statusCode"] == 400 and "Faltam 2 itens na pesquisa de preços" in texto(cedo["body"])          # o envio direto também é recusado
    hoje = dt.date.today().strftime("%d/%m/%Y")
    por_nome = {n: re.search(r'id="item-(\d+)"', item(dela.abre(compra), n))[1] for n in ("muleta axilar", "andador articulado")}
    aviso_e_volta(dela.responde(compra, item=por_nome["andador articulado"], empresa="Casa do Andador", valor="250,00", dia=hoje))
    for numero in por_nome.values():
        aviso_e_volta(dela.manda(compra, acao="justificou", item=numero, texto="A pesquisa achou menos de três preços."))
    assert "disabled" not in botao_de_enviar() and "Valor da compra: R$ 2.810,00" in texto(dela.abre(compra))
    assert aviso_e_volta(dela.manda(compra, acao="enviou", por="secretaria", etapa="pesquisa-de-precos")).endswith(f"/compra?processo={compra}&feito=enviou")
    assert "R$ 2.810,00" in pagina_da_compra(dela, compra) and "Está com o setor de compras" in pagina_da_compra(dela, compra)
    assert "Enviar ao setor de compras" not in texto(dela.abre(compra)) and "Tirar da conta" not in texto(dela.abre(compra))
    # o setor de compras devolve com o motivo, e a secretaria volta a mexer
    sem = central.manda(compra, acao="devolveu", por="compras", etapa="pesquisa-de-precos", motivo=" ")
    assert sem["statusCode"] == 400 and "Escreva o que precisa mudar." in texto(sem["body"]) and 'id="devolver" method="post"' in sem["body"] and not re.search(r'id="devolver"[^>]* hidden', sem["body"])
    aviso_e_volta(central.manda(compra, acao="devolveu", por="compras", etapa="pesquisa-de-precos", motivo="Falta o frete do andador."))
    devolvida = texto(dela.abre(compra))
    assert "A pesquisa de preços foi devolvida para corrigir. Motivo: Falta o frete do andador." in devolvida and "Tirar da conta" in devolvida
    aviso_e_volta(dela.manda(compra, acao="enviou", por="secretaria", etapa="pesquisa-de-precos"))
    # e fecha o valor
    assert "Fechar o valor" in texto(central.abre(compra)) and "Confira o preço de cada item." in texto(central.abre(compra))
    assert aviso_e_volta(central.manda(compra, acao="aprovou", por="compras", etapa="pesquisa-de-precos")).endswith(f"/compra?processo={compra}&feito=aprovou")
    fechada = texto(dela.abre(compra))
    assert "A pesquisa de preços está fechada. A compra está na etapa 5 de 9" in fechada and "Fechar o valor" not in fechada and "R$ 2.810,00" in pagina_da_compra(dela, compra)
    segunda = central.manda(compra, acao="aprovou", por="compras", etapa="pesquisa-de-precos")
    assert aviso_e_volta(segunda).endswith("feito=andou")                                       # o segundo clique não anda duas vezes


@pytest.mark.parametrize("de, frase, rota", [("compras", "Voltar para Compras", "/compras"), ("compra", "Voltar para a compra", "/compra?processo="), ("termo_de_referencia", "Voltar para o termo", "/documento?processo=")])
def test_voltar_leva_a_pagina_de_onde_a_pessoa_veio_tambem_depois_de_gravar(compra, dela, de, frase, rota):
    numero = re.search(r'id="item-(\d+)"', item(dela.abre(compra, de=de), "muleta axilar"))[1]
    volta = aviso_e_volta(dela.manda(compra, acao="justificou", item=numero, texto="A pesquisa achou dois preços.", de=de))
    pagina = dela.pede("GET", volta.removeprefix(BASE).split("#")[0])["body"]
    botao = re.search(r'<a class="br-button" href="([^"]*)" data-de-volta>.*?<span>([^<]*)</span>', pagina)
    assert botao[1].startswith(BASE + rota) and botao[2].startswith(frase)


def test_a_tabela_do_processo_traz_os_oito_conteudos_do_decreto_na_tela_e_na_planilha(compra, dela):
    hoje = dt.date.today()
    dito = hoje.strftime("%d/%m/%Y")
    muleta = item(dela.abre(compra, de="compras"), "muleta axilar")
    numero = re.search(r'id="item-(\d+)"', muleta)[1]
    aviso_e_volta(dela.manda(compra, acao="consultou", item=numero, empresa="EMPRESA 11", cnpj="00000000000011", dia=dito))
    aviso_e_volta(dela.responde(compra, item=numero, empresa="Ortopedia Betim", valor="95,00", dia=dito))
    pagina = dela.abre(compra, tabela=1, de="compras")
    quadro = texto(re.search(r'<section class="tabela-do-processo".*?</section>', pagina, re.DOTALL)[0])
    for titulo in ("1. Objeto e valor estimado", "2. Quem fez a pesquisa", "3. Fontes consultadas", "4. Preços coletados", "5. Como o valor foi calculado", "6. Justificativas", "7. Memória de cálculo", "8. Empresas consultadas"):
        assert titulo in quadro
    assert "Sara Saúde" in quadro and "a mediana dos preços que valem" in quadro and "R$ 80,00, R$ 90,00, R$ 95,00" in quadro and "Não respondeu" in quadro and "Já vendeu o mesmo produto" in quadro
    assert "arquivo proposta.pdf" in quadro and "1 item ainda não está resolvido." in texto(pagina) and not re.search(r"[;\u2014]|\bmarca\b", quadro)
    assert re.search(r'<a class="br-button" href="[^"]*/precos\?processo=\d+&amp;de=compras"[^>]*data-de-volta', pagina)          # volta aos preços, que ainda sabem voltar para Compras
    r = dela.pede("GET", f"/precos?processo={compra}&planilha=1&procura=1")
    assert r["statusCode"] == 200 and r["headers"]["content-type"].endswith("spreadsheetml.sheet") and ".xlsx" in r["headers"]["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"]))) as z:
        assert z.testzip() is None
        abas = [ElementTree.fromstring(z.read(f"xl/worksheets/sheet{n}.xml")) for n in range(1, 9)]
        nomes = [s.get("name") for s in ElementTree.fromstring(z.read("xl/workbook.xml")).iter() if s.tag.endswith("}sheet")]
    assert nomes[0] == "Objeto e valor estimado" and nomes[-1] == "Empresas consultadas"
    celulas = {c.get("r"): c for c in abas[0].iter() if c.tag.endswith("}c")}
    da_muleta = next(int(k[1:]) for k, c in celulas.items() if k[0] == "B" and "".join(c.itertext()) == "muleta axilar")
    assert "".join(celulas[f"H{da_muleta}"].itertext()) == "900.00" and celulas[f"H{da_muleta}"].get("t") is None      # o total entra como número, e a pessoa pode somar


def test_a_planilha_tira_o_caractere_que_a_estraga_e_nao_vira_formula():
    aba = tabela_dos_precos._aba("Título", [], ["Nome"], [["=1+1 <b>&\x0b"]])
    assert "=1+1 &lt;b&gt;&amp;</t>" in aba and "<f>" not in aba and ElementTree.fromstring(aba.split("\n", 1)[1]) is not None


# ---- o preparo antes da página, o motivo de cada preço e o serviço feito para um contrato só (contato/preparo_dos_precos.py)

@pytest.fixture
def modelo(monkeypatch):
    """O modelo pequeno, falso: a manutenção é serviço de um contrato só, a muleta 12 é outro item, a caixa de luvas traz 100, e o resto é o mesmo item."""
    pedidos: list[str] = []

    def do_item(pedido, chave, chamada=None):
        pedidos.append(pedido["texto"])
        so = "manutenção" in pedido["texto"]
        return {"so_deste_contrato": so, "depende_de": "O número de elevadores" if so else "", "nomes": [], "custo_usd": 0.001}

    def conferir(pedido, compras, chave, chamada=None):
        def uma(c):
            if c["descricao"].startswith("MULETA INFANTIL"):
                return {"id": c["id"], "veredito": "outro", "cabem": None, "porque": "tamanho infantil"}
            if c["unidade"] == "CAIXA":
                return {"id": c["id"], "veredito": "outra_unidade", "cabem": 100, "porque": "uma unidade do item tem 1 luva, e uma da compra tem 100 luvas"}
            return {"id": c["id"], "veredito": "mesmo", "cabem": None, "porque": ""}
        return {"respostas": [uma(c) for c in compras], "custo_usd": 0.002}
    monkeypatch.setenv(juiz_da_base_de_leitura.VARIAVEL_DO_PARAMETRO, "/teste/chave")
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz_dos_precos, "do_item", do_item)
    monkeypatch.setattr(juiz_dos_precos, "conferir", conferir)
    return pedidos


@pytest.fixture
def com_servico(banco, quem):  # noqa: F811
    carregar(banco, *(preco(n, v, descricao="MULETA AXILAR DE ALUMINIO") for n, v in ((11, 80.0), (12, 90.0), (13, 85.0))), preco(14, 40.0, descricao="MULETA INFANTIL DE ALUMINIO"),
             *(preco(n, v, descricao="LUVA DE PROCEDIMENTO", unidade="CAIXA") for n, v in ((21, 4.0), (22, 4.5), (23, 4.56))))
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[
        {"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": "unidade"} for t, q in (("muleta de aluminio", "10"), ("luva de procedimento", "1000"), ("manutenção dos elevadores", "12"))])
    return r["id"]


def test_a_compra_recem_aberta_manda_preparar_os_precos_e_a_pagina_deles_ja_abre_pronta(com_servico, modelo, dela, quem):  # noqa: F811
    aberta = dela.pede("GET", f"/compra?processo={com_servico}")["body"]
    manda = html.unescape(re.search(r'data-adianta-os-precos="([^"]+)"', aberta)[1])
    r = dela.pede("GET", manda.removeprefix(BASE))
    assert r["statusCode"] == 200 and json.loads(r["body"]) == {"prontos": 3, "faltam": 0} and len(modelo) == 3
    ate(quem["saude"], quem["central"], com_servico, "pesquisa-de-precos")
    pagina = dela.pede("GET", f"/precos?processo={com_servico}&de=compra")["body"]
    assert "data-procura-os-precos" not in pagina and pagina.count('class="item-preco"') == 3 and len(modelo) == 3          # nada é conferido duas vezes


def test_a_abertura_espera_so_enquanto_falta_conferir_e_o_modelo_fora_do_ar_nao_prende_ninguem(compra, dela, modelo, monkeypatch):
    dela.abre(compra)                                                              # alguém já pesquisou sem a conferência
    espera = dela.pede("GET", f"/precos?processo={compra}&de=compra")["body"]
    assert "data-procura-os-precos" in espera and re.search(r'data-prepara="[^"]*prepara=1"', espera) and "<noscript>" in espera
    for depois_de in ("feito=tirou&item=1", "atencao=1", "tabela=1", "procura=1"):       # quem volta de um envio ou de um filtro nunca espera de novo
        assert "data-procura-os-precos" not in dela.pede("GET", f"/precos?processo={compra}&{depois_de}")["body"], depois_de

    def caiu(*_a, **_k):
        raise juiz_da_base_de_leitura.ErroDoJuiz("fora do ar")
    monkeypatch.setattr(juiz_dos_precos, "do_item", caiu)
    assert json.loads(dela.pede("GET", f"/precos?processo={compra}&prepara=1")["body"]) == {"prontos": 0, "faltam": 3}
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", caiu)
    assert json.loads(dela.pede("GET", f"/precos?processo={compra}&prepara=1")["body"]) == {"prontos": 0, "faltam": 0}


def test_outra_secretaria_nao_prepara_os_precos_da_compra(compra, quem, modelo, banco):  # noqa: F811
    assert json.loads(Pessoa(quem["obras"]).pede("GET", f"/precos?processo={compra}&prepara=1")["body"]) == {"prontos": 0, "faltam": 0} and modelo == []


def test_o_servico_de_um_contrato_so_mostra_a_frase_e_vai_direto_ao_pedido_as_empresas(com_servico, modelo, dela, quem):  # noqa: F811
    ate(quem["saude"], quem["central"], com_servico, "pesquisa-de-precos")
    dela.pede("GET", f"/precos?processo={com_servico}&prepara=1")
    pagina = dela.abre(com_servico)
    servico = item(pagina, "manutenção dos elevadores")
    dito = texto(servico)
    assert "Este serviço é feito para um contrato só: o preço muda com o tamanho do trabalho (o número de elevadores)." in dito and "Peça às empresas" in dito
    assert "Compra de origem" not in dito and "Nenhuma compra pública parecida" not in dito and " open>" in servico.split("<summary>")[0]
    assert '<details class="mais-precos pedir" open>' in servico and "Texto do pedido" in dito
    assert "O serviço feito só para este contrato precisa do preço de empresas." in texto(pagina)
    numero = re.search(r'id="item-(\d+)"', servico)[1]
    for n, valor in enumerate(("900,00", "1.000,00", "1.100,00")):
        r = dela.responde(com_servico, item=numero, empresa=f"Elevadores {n}", valor=valor, dia=dt.date.today().strftime("%d/%m/%Y"))
        aviso_e_volta(r)
    servico = item(dela.abre(com_servico), "manutenção dos elevadores")
    assert "3 respostas de empresas" in texto(servico) and "Resolvido" in texto(servico) and "R$ 1.000,00" in texto(servico)


def test_cada_preco_que_nao_entrou_diz_o_motivo_e_a_outra_unidade_mostra_a_conta(com_servico, modelo, dela, quem):  # noqa: F811
    ate(quem["saude"], quem["central"], com_servico, "pesquisa-de-precos")
    dela.pede("GET", f"/precos?processo={com_servico}&prepara=1")
    pagina = dela.abre(com_servico)
    muleta, luva = texto(item(pagina, "muleta de aluminio")), texto(item(pagina, "luva de procedimento"))
    assert "1 preço ficou de fora da conta. Veja o motivo de cada um." in muleta and "É outro item: tamanho infantil." in muleta
    assert "R$ 4,56 Vale R$ 0,0456 na unidade deste item: uma unidade do item tem 1 luva, e uma da compra tem 100 luvas" in luva
    tabela = texto(dela.pede("GET", f"/precos?processo={com_servico}&tabela=1")["body"])
    assert "É outro item: tamanho infantil." in tabela and "Vale R$ 0,0456 na unidade do item" in tabela and busca_de_precos.REGRA_DO_DESCARTE in tabela and "o dobro do preço do meio" not in tabela


def test_o_envio_que_o_banco_recusa_volta_com_a_frase_inteira(compra, dela):
    """O botão fica apagado enquanto falta item. Quem envia de outra aba, ou antes de a pesquisa existir, vê por que não foi."""
    envio = {"acao": "enviou", "por": "secretaria", "etapa": "pesquisa-de-precos"}
    ninguem_pesquisou = dela.manda(compra, **envio)
    assert ninguem_pesquisou["statusCode"] == 400 and "Nada foi gravado. Os preços desta compra ainda não foram pesquisados. Abra a pesquisa de preços." in texto(ninguem_pesquisou["body"])
    dela.abre(compra)
    r = dela.manda(compra, **envio)
    dito = texto(r["body"])
    assert r["statusCode"] == 400 and ("Nada foi gravado. Faltam 2 itens na pesquisa de preços: muleta axilar, andador articulado. "
                                       "Anote o preço de uma empresa ou escreva a justificativa.") in dito and ".." not in dito.replace("...", "")
    assert " open>" in item(r["body"], "muleta axilar").split("<summary>")[0] and dela.fonte.compra(dela.id, compra)["andamentos"][-1]["etapa"] != "pesquisa-de-precos"


# ---- o prazo, o arquivo e o tamanho dele

def test_o_pedido_ja_vem_com_o_prazo_e_a_pessoa_troca_o_dia_em_um_campo(compra, dela):
    muleta = item(dela.abre(compra), "muleta axilar")
    campo = re.search(r'<input id="prazo-\d+"[^>]*>', muleta)[0]
    dia = re.search(r'value="(\d{2}/\d{2}/\d{4})"', campo)[1]
    assert f'data-no-texto="{dia}"' in campo and f"até {dia}." in muleta and re.search(r'data-prazo-do-pedido="(pedido-\d+)"', campo)[1] in muleta


def test_os_cinco_dias_uteis_pulam_o_fim_de_semana_e_o_feriado_nacional():
    assert tela_dos_precos.dia_util_depois(dt.date(2026, 12, 27), 5) == dt.date(2027, 1, 4) and tela_dos_precos.dia_util_depois(dt.date(2027, 1, 4), 5) == dt.date(2027, 1, 11)


def test_o_arquivo_e_obrigatorio_e_a_tela_diz_o_artigo_do_decreto(compra, dela):
    muleta = item(dela.abre(compra), "muleta axilar")
    assert re.search(r'name="arquivo" type="file"[^>]* required', muleta) and "O decreto 826/2023 pede este arquivo no processo (art. 3º, VII)." in texto(muleta)
    decreto = (RAIZ / "contato/dados/base_dos_decretos/decretos_contagem/decreto_826_2023.md").read_text(encoding="utf-8")
    assert "VII - memória de cálculo do valor estimado e documentos que lhe dão suporte" in decreto and "II - obtenção de propostas formais" in decreto
    assert "I - prazo de resposta conferido ao fornecedor compatível com a complexidade do objeto a ser licitado;" in decreto          # sem número de dias


def test_o_botao_de_escolher_o_arquivo_aponta_para_o_campo_do_mesmo_item(compra, dela):
    """O botão que a pessoa vê é o rótulo do campo. Se o endereço dos dois não for o mesmo, ele não abre nada."""
    pagina = dela.abre(compra)
    for nome in ("cadeira de rodas", "muleta axilar", "andador articulado"):
        pedaco = item(pagina, nome)
        campo = re.search(r'<input class="sr-only" id="(arquivo-\d+)" name="arquivo" type="file" accept="([^"]+)"', pedaco)
        assert campo and re.search(rf'<label class="br-button secondary" for="{campo[1]}">Escolher o arquivo</label>', pedaco) and campo[2] == ".pdf,.png,.jpg,.jpeg", nome
    assert not re.search(r"\{[a-z_]+\}|\{\{", re.sub(r'data-(?:grande|andou)="[^"]*"', "", re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", pagina)))          # nenhum molde escapa para a página


def test_o_maior_arquivo_que_a_tela_aceita_cabe_em_cada_chamada_da_aws(compra, dela, monkeypatch):
    """A AWS recusa envio e resposta de mais de 6 MB (6.291.456 bytes), contados com o arquivo já em base64. São quatro viagens: o envio, a gravação, a leitura e o arquivo baixado."""
    assert tela_dos_precos.ARQUIVO_MAXIMO == tela.ARQUIVO_MAXIMO == pesquisa_de_precos.ANEXO_MAXIMO
    pagina = dela.abre(compra)
    assert f'data-limite="{tela_dos_precos.ARQUIVO_MAXIMO}"' in pagina and "de até 4 MB" in pagina
    viagens: dict[str, int] = {}
    chamar = dela.fonte._chamar

    def mede(op, argumentos, *a, **k):
        r = chamar(op, argumentos, *a, **k)
        viagens[op] = max(viagens.get(op, 0), len(json.dumps({"op": op, **argumentos}, default=str)), len(json.dumps(r, default=str)))
        return r
    monkeypatch.setattr(dela.fonte, "_chamar", mede)
    pede = tela.tratar
    monkeypatch.setattr(tela, "tratar", lambda evento, *a: viagens.update(envio=max(viagens.get("envio", 0), len(json.dumps(evento)))) or pede(evento, *a))
    numero = re.search(r'id="item-(\d+)"', item(pagina, "muleta axilar"))[1]
    volta = dela.responde(compra, arquivo=("proposta.pdf", b"%PDF" + b"0" * (tela_dos_precos.ARQUIVO_MAXIMO - 4)), item=numero, empresa="Empresa grande", valor="85,00",
                       dia=dt.date.today().strftime("%d/%m/%Y"))
    aviso_e_volta(volta)
    baixa = html.unescape(re.search(r'href="([^"]*anexo=\d+)"', dela.abre(compra))[1])
    viagens["arquivo baixado"] = len(json.dumps(dela.pede("GET", baixa.removeprefix(BASE))))
    assert {"envio", "precos.anotar", "precos.anexo", "arquivo baixado"} <= set(viagens) and all(n < 6_291_456 for n in viagens.values()), viagens
    assert viagens["envio"] > 5_300_000                                              # a conta é a do arquivo inteiro, em base64
