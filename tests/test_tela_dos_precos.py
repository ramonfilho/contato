"""A página da pesquisa de preços (contato/tela_dos_precos.py), pela mesma porta da nuvem e em cima do banco de teste: a pesquisa, a conta e as travas são as de verdade."""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import json
import re
import shutil
import subprocess
import threading
import zipfile
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

import pytest

from contato import (
    busca_de_precos,
    juiz_da_base_de_leitura,
    juiz_dos_precos,
    pesquisa_de_precos,
    tabela_dos_precos,
    tela_dos_precos,
)
from contato import tela_do_piloto as tela
from contato.compras_leitor import hoje_em_brasilia
from contato.precos_do_tribunal import Preco
from tests.test_compra_em_andamento import ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_pesquisa_de_precos import abrir, carregar, preco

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

    def abre(self, compra: int, clica: bool = True, **consulta: object) -> str:
        """A página como a pessoa a vê depois de abrir todos os itens. Com `clica` falso, como ela chega: só um item com os preços dentro, e os outros com o endereço deles."""
        r = self.pede("GET", "/precos?" + urlencode({"processo": compra, "procura": 1, **consulta}))
        assert r["statusCode"] == 200, r["body"][:300]
        return re.sub(r'<div class="dentro-do-item" data-dentro="([^"]+)".*?</div>', lambda m: f'<div class="dentro-do-item">{self.dentro(m[1])}</div>', r["body"]) if clica else r["body"]

    def dentro(self, endereco: str) -> str:
        """O que chega quando a pessoa clica num item."""
        r = self.pede("GET", html.unescape(endereco).removeprefix(BASE))
        assert r["statusCode"] == 200 and "<html" not in r["body"], r["body"][:300]
        return r["body"]

    def manda(self, compra: int, **campos: object) -> dict:
        return self.pede("POST", "/precos", urlencode({"token": tela.token_do_formulario(SEGREDO, self.sessao), "processo": compra, "de": "compra", **campos}))


    def responde(self, compra: int, arquivo: tuple[str, bytes] | None = ("proposta.pdf", b"%PDF-1.4 proposta"), sem_sair: bool = False, **campos: object) -> dict:
        """A resposta da empresa, com o arquivo, como o navegador manda: multipart, que a AWS entrega em base64. Com `sem_sair`, como a página manda, sem trocar de página."""
        limite, todos = "----Teste123", {"token": tela.token_do_formulario(SEGREDO, self.sessao), "processo": compra, "de": "compra", "acao": "cotou", **campos}
        corpo = b"".join(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in todos.items())
        nome, dados = arquivo or ("", b"")
        corpo += f'--{limite}\r\nContent-Disposition: form-data; name="arquivo"; filename="{nome}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + dados + f"\r\n--{limite}--\r\n".encode()
        return tela.tratar({"rawPath": BASE + "/precos", "rawQueryString": "", "cookies": [f"{tela.COOKIE}={self.sessao}"], "body": base64.b64encode(corpo).decode(), "isBase64Encoded": True,
                            "headers": {"content-type": f"multipart/form-data; boundary={limite}", **({"x-requested-with": "interface"} if sem_sair else {})},
                            "requestContext": {"http": {"method": "POST"}}}, self.fonte, SEGREDO, BASE)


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


def esperando(pagina: str) -> list[str]:
    """Os itens que a página ainda mostra com a etiqueta Procurando."""
    return re.findall(r'id="item-(\d+)" data-procurando', pagina)


def chega(dela, compra: int, itens: list[str], **mais: object) -> dict:
    """O que o compra.js pede a cada segundo, com a página aberta. `mostra` são os itens que ainda estão sem preço nenhum nela."""
    r = dela.pede("GET", "/precos?" + urlencode({"processo": compra, "chegaram": 1, "esperam": "-".join(itens), **mais}))
    assert r["statusCode"] == 200, r["body"][:300]
    return json.loads(r["body"])


def test_a_primeira_abertura_mostra_a_lista_inteira_e_os_precos_chegam_nela(compra, dela, banco):  # noqa: F811
    r = dela.pede("GET", f"/precos?processo={compra}&de=compras")["body"]
    itens = esperando(r)
    assert len(itens) == 3 and r.count(">Procurando</span>") == 3 and "Estamos procurando os preços desta compra." in texto(r) and "Valor da compra: procurando os preços" in texto(r)
    assert re.search(r'<button[^>]*type="submit" disabled title="Estamos procurando[^>]*>Enviar ao setor de compras', r) and '" open>' not in r and "<noscript>" in r
    # quem acompanha não pesquisa nem grava nada
    assert chega(dela, compra, itens) == {"itens": [], "partes": {"conta": "Procurando os preços. 0 de 3 itens já estão prontos."}, "faltam": 3}
    assert banco.execute("SELECT count(*) AS n FROM precos_achados_do_item").fetchone()["n"] == 0
    # o fim da espera: o banco pesquisa o que falta, e a página recebe só o que ainda esperava, com o aviso, os botões da lista, o total e o envio
    fim = chega(dela, compra, itens[1:], procura=1)
    assert len(fim["itens"]) == 2 and fim["faltam"] == 0 and fim["abre"] == int(itens[1]) and set(fim["partes"]) == {"alto", "barra", "fim"} and "Faltam resolver 2 itens para enviar." in texto(fim["partes"]["alto"])
    assert "Só o que pede atenção (2)" in fim["partes"]["barra"] and "R$ 2.060,00" in texto(fim["partes"]["fim"]) and "Falta resolver:" in fim["partes"]["fim"]
    depois = dela.pede("GET", f"/precos?processo={compra}&de=compras")["body"]
    assert "data-prepara" not in depois and not esperando(depois) and depois.count('class="item-preco"') == 3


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
    assert "2 preços ficaram de fora da conta" in dito and "Preço excessivamente elevado: passa de R$" in dito and "A compra é por caixa, e o texto não diz quantas unidades vêm nela." in dito, dito[-900:]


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
    hoje = hoje_em_brasilia().strftime("%d/%m/%Y")
    # o CNPJ que veio errado da fonte não vai no botão, e a empresa entra na lista pelo nome
    assert 'name="empresa" value="EMPRESA 11"' in muleta and 'value="00000000000011"' not in muleta
    aviso_e_volta(dela.manda(compra, acao="consultou", item=numero, empresa="EMPRESA 11", cnpj="", dia=hoje))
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
    assert "Peça o preço a pelo menos três empresas." in texto(andador)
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
    hoje, dados = hoje_em_brasilia().strftime("%d/%m/%Y"), b"%PDF-1.4\r\n--\r\n\x00\xff\r\n\r\nfim\r\n"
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
    hoje = hoje_em_brasilia().strftime("%d/%m/%Y")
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
    hoje = hoje_em_brasilia()
    dito = hoje.strftime("%d/%m/%Y")
    muleta = item(dela.abre(compra, de="compras"), "muleta axilar")
    numero = re.search(r'id="item-(\d+)"', muleta)[1]
    aviso_e_volta(dela.manda(compra, acao="consultou", item=numero, empresa="EMPRESA 11", cnpj="", dia=dito))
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

    def conferir(pedido, compras, chave, *_resto):
        def uma(c):
            if c["descricao"].startswith("MULETA INFANTIL"):
                return {"id": c["id"], "veredito": "outro", "cabem": None, "porque": "tamanho infantil"}
            if c["unidade"] == "CAIXA":
                return {"id": c["id"], "veredito": "outra_unidade", "cabem": 100, "porque": "uma unidade do item tem 1 luva, e uma da compra tem 100 luvas"}
            return {"id": c["id"], "veredito": "mesmo", "cabem": None, "porque": ""}
        return {"respostas": [{"por": None, "falta": "", "a_mais": "", **uma(c)} for c in compras], "do_modelo": {c["id"] for c in compras}, "custo_usd": 0.002}

    monkeypatch.setenv(juiz_da_base_de_leitura.VARIAVEL_DO_PARAMETRO, "/teste/chave")
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", lambda nome: "chave-falsa")
    monkeypatch.setattr(juiz_dos_precos, "do_item", do_item)
    monkeypatch.setattr(juiz_dos_precos, "conferir", conferir)
    return pedidos


@pytest.fixture
def com_servico(banco, quem):  # noqa: F811
    carregar(banco, *(preco(n, v, descricao="MULETA AXILAR DE ALUMINIO") for n, v in ((11, 80.0), (12, 90.0), (13, 85.0))), preco(14, 40.0, descricao="MULETA INFANTIL DE ALUMINIO"),
             *(preco(n, v, descricao="LUVA DE PROCEDIMENTO", unidade="CAIXA") for n, v in ((21, 4.0), (22, 4.5), (23, 4.56))),
             *(preco(n, v, descricao="LUVA DE PROCEDIMENTO AVULSA") for n, v in ((24, 0.05), (25, 0.05), (26, 0.05))))      # a caixa de 100 só se divide quando combina com o que outros pagaram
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
    assert "data-prepara" not in pagina and pagina.count('class="item-preco"') == 3 and len(modelo) == 3          # nada é conferido duas vezes


NADA = {"respostas": [], "do_modelo": set(), "custo_usd": 0.0, "falhou": True}      # o modelo fora do ar, e o programa sem três compras claras


def test_cada_preco_aparece_quando_o_modelo_confere_e_quem_ja_mexe_num_item_continua_vendo_os_prontos(compra, dela, modelo, monkeypatch):
    dela.abre(compra)                                                              # alguém já pesquisou sem a conferência, e esse preço ainda pode mudar
    itens = esperando(dela.pede("GET", f"/precos?processo={compra}&de=compra")["body"])
    assert len(itens) == 3
    do_item = juiz_dos_precos.do_item

    def cai_na_muleta(pedido, *resto, **mais):
        if "muleta" in pedido["texto"]:
            raise juiz_da_base_de_leitura.ErroDoJuiz("fora do ar")
        return do_item(pedido, *resto, **mais)
    monkeypatch.setattr(juiz_dos_precos, "do_item", cai_na_muleta)
    conferir = juiz_dos_precos.conferir
    monkeypatch.setattr(juiz_dos_precos, "conferir", lambda pedido, *resto: NADA if "muleta" in pedido["texto"] else conferir(pedido, *resto))
    assert json.loads(dela.pede("GET", f"/precos?processo={compra}&prepara=1")["body"]) == {"prontos": 2, "faltam": 1}
    d = chega(dela, compra, itens)
    assert len(d["itens"]) == 2 and d["faltam"] == 1 and d["partes"] == {"conta": "Procurando os preços. 2 de 3 itens já estão prontos."}
    assert chega(dela, compra, itens[1:2])["itens"] == [] and chega(dela, compra, [])["itens"] == []       # o que a página já tem não vai de novo, e o que não ficou pronto não vai
    # quem grava alguma coisa num item pronto volta para a mesma lista, e só o que falta continua chegando
    volta = dela.pede("GET", f"/precos?processo={compra}&feito=justificou&item={itens[2]}")["body"]
    assert esperando(volta) == itens[1:2] and re.search(rf'id="item-{itens[2]}" data-atencao open', volta) and "Justificativa gravada." in volta


def test_enquanto_o_modelo_confere_a_linha_mostra_o_preco_do_banco_como_provisorio_e_nada_fica_guardado(compra, dela, modelo, banco, monkeypatch):  # noqa: F811
    """O primeiro preço esperava as três perguntas ao modelo, 4,8 s com 1,5 s cada uma. O que o banco já achou entra na linha, escrito como provisório, e a conferência o troca."""
    itens = esperando(dela.pede("GET", f"/precos?processo={compra}")["body"])
    todos, na_base = "-".join(itens), lambda: banco.execute("SELECT count(*) AS n FROM precos_achados_do_item").fetchone()["n"]
    d = chega(dela, compra, itens, mostra=todos)
    assert (d["itens"], d["faltam"], d["mostrados"]) == ([], 3, [int(n) for n in itens]) and d["partes"] == {"conta": "Procurando os preços. 0 de 3 itens já estão prontos."}
    cadeira = next(h for h in d["provisorios"] if "cadeira de rodas" in h)
    assert re.search(r"R\$ [\d.]+,\d\d provisório", " ".join(texto(cadeira).split())) and " data-procurando" in cadeira and ">Procurando</span>" in cadeira
    # dentro do item não há o que mexer antes da conferência, e o item sem preço no banco não aparece como sem preço antes da hora
    assert tela_dos_precos.AINDA_PROCURA in cadeira and "<form" not in cadeira and not any("Sem preço" in h for h in d["provisorios"])
    # nada se gravou: a leitura do banco e o envio não veem esse preço
    assert na_base() == 0 and {i["falta"] for i in dela.fonte.precos(dela.id, compra, procura=False)["itens"]} == {"sem_pesquisa"}
    dela.manda(compra, acao="enviou")
    assert dela.fonte.compra(dela.id, compra)["andamentos"][-1]["acao"] != "enviou" or dela.fonte.compra(dela.id, compra)["andamentos"][-1]["etapa"] != "pesquisa-de-precos"
    # o primeiro item não espera o último: o que não coube nesta chamada vem na seguinte
    monkeypatch.setattr(pesquisa_de_precos, "MOSTRA_POR_VEZ_S", 0.0)
    assert [chega(dela, compra, itens, mostra="-".join(itens[k:]))["mostrados"] for k in range(3)] == [[int(n)] for n in itens]
    # com a conferência o preço é o dela, sem "provisório" nem "antes", e a página não conta a troca como notícia
    assert _prepara(dela, compra)["faltam"] == 0
    pronta = chega(dela, compra, itens, mostra=todos)
    assert len(pronta["itens"]) == 3 and pronta["faltam"] == 0 and "provisorios" not in pronta
    assert not any(x in texto(h) for h in (*pronta["itens"], *pronta["partes"].values()) for x in ("provisório", "Provisório", "antes R$", "se completou", "se completaram"))


def test_sem_um_modelo_que_confira_a_pagina_nao_mostra_preco_que_nao_esta_guardado(compra, dela):
    itens = esperando(dela.pede("GET", f"/precos?processo={compra}")["body"])
    assert chega(dela, compra, itens, mostra="-".join(itens)) == chega(dela, compra, itens) and "mostrados" not in chega(dela, compra, itens, mostra="x-0-")


def test_o_modelo_fora_do_ar_nao_prende_ninguem(compra, dela, modelo, monkeypatch):
    dela.abre(compra)
    espera = dela.pede("GET", f"/precos?processo={compra}&de=compra")["body"]
    assert re.search(r'data-prepara="[^"]*prepara=1"', espera) and re.search(r'data-chegaram="[^"]*chegaram=1"', espera)
    n = esperando(espera)[2]
    for pronta in ("procura=1", "tabela=1", f"procura=1&feito=justificou&item={n}"):       # a espera que acabou sem o modelo não recomeça
        assert "data-prepara" not in dela.pede("GET", f"/precos?processo={compra}&{pronta}")["body"], pronta
    assert chega(dela, compra, esperando(espera), procura=1)["faltam"] == 0
    # quem grava alguma coisa depois dela leva isso junto, e volta para os mesmos preços
    r = dela.manda(compra, acao="justificou", item=n, texto="Só há um fabricante no estado.", procura="1")
    assert "procura=1" in r["headers"]["location"]

    def caiu(*_a, **_k):
        raise juiz_da_base_de_leitura.ErroDoJuiz("fora do ar")
    monkeypatch.setattr(juiz_dos_precos, "do_item", caiu)
    monkeypatch.setattr(juiz_dos_precos, "conferir", lambda *_resto: NADA)
    # o item que ela justificou está confirmado, e só os outros dois ainda esperam o modelo
    assert json.loads(dela.pede("GET", f"/precos?processo={compra}&prepara=1")["body"]) == {"prontos": 0, "faltam": 2}
    monkeypatch.setattr(juiz_da_base_de_leitura, "chave_do_parametro", caiu)
    assert json.loads(dela.pede("GET", f"/precos?processo={compra}&prepara=1")["body"]) == {"prontos": 0, "faltam": 0}


def _prepara(dela, compra) -> dict:
    return json.loads(dela.pede("GET", f"/precos?processo={compra}&prepara=1")["body"])


def _da_cadeira(dela, compra) -> dict:
    return next(i for i in dela.fonte.precos(dela.id, compra)["itens"] if i["texto"] == "cadeira de rodas")


def test_o_botao_pede_a_pesquisa_nova_e_a_pagina_mostra_o_que_mudou(compra, dela, central, modelo, banco):  # noqa: F811
    assert "Pesquisar os preços de novo" not in dela.pede("GET", f"/precos?processo={compra}")["body"] and _prepara(dela, compra)["faltam"] == 0
    pronta, antes = dela.pede("GET", f"/precos?processo={compra}")["body"], _da_cadeira(dela, compra)
    assert "Pesquisar os preços de novo" in pronta and "Pesquisar os preços de novo" not in central.pede("GET", f"/precos?processo={compra}")["body"]
    carregar(banco, preco(5, 640.0), preco(6, 645.0))
    assert _prepara(dela, compra) == {"prontos": 0, "faltam": 0} and _da_cadeira(dela, compra) == antes                      # abrir a página não muda o preço
    volta = dela.manda(compra, acao="pediu_de_novo", procura="1")["headers"]["location"]
    assert "procura=1" not in volta and "feito=pediu_de_novo" in volta
    andando = dela.pede("GET", volta.removeprefix(BASE))["body"]
    itens = esperando(andando)
    era = tela_dos_precos.dinheiro(antes["unitario"])
    assert len(itens) == 3 and "Estamos fazendo a pesquisa nova." in andando and era in texto(item(andando, "cadeira de rodas")) and "Pesquisar os preços de novo" not in andando
    assert _prepara(dela, compra) == {"prontos": 3, "faltam": 0}
    d, depois = chega(dela, compra, itens), _da_cadeira(dela, compra)
    ficou = tela_dos_precos.dinheiro(depois["unitario"])
    assert era != ficou and d["faltam"] == 0 and len(d["itens"]) == 3
    assert f"antes {era}" in texto(next(l for l in d["itens"] if "cadeira de rodas" in l)) and "antes R$" not in texto(next(l for l in d["itens"] if "muleta" in l))
    aviso = texto(d["partes"]["barra"])
    assert "A pesquisa nova terminou em" in aviso and "1 item mudou. O valor da compra foi de R$" in aviso
    dentro = texto(item(dela.abre(compra, item=itens[0]), "cadeira de rodas"))
    assert f"O preço de cada um foi de {era} para {ficou}" in dentro and "O que mudou na pesquisa nova de" in dentro and "entraram na conta" in dentro and "R$ 640,00" in dentro
    # a segunda pesquisa com a mesma base diz que nada mudou
    dela.manda(compra, acao="pediu_de_novo")
    assert _prepara(dela, compra)["faltam"] == 0 and "Nenhum preço mudou." in texto(dela.pede("GET", f"/precos?processo={compra}")["body"])
    assert "Pesquisa nova pedida." not in dela.manda(compra, acao="enviou", etapa="pesquisa-de-precos", por="secretaria")["body"]


def test_o_preco_provisorio_sai_escrito_na_lista_no_item_na_tabela_e_na_planilha_e_se_completa_avisando(compra, dela, modelo, monkeypatch):
    def caiu(*_a, **_k):
        raise juiz_da_base_de_leitura.ErroDoJuiz("fora do ar")
    de_pe = juiz_dos_precos.do_item, juiz_dos_precos.conferir
    monkeypatch.setattr(juiz_dos_precos, "do_item", caiu)
    monkeypatch.setattr(juiz_dos_precos, "conferir", lambda *_resto: NADA)
    assert _prepara(dela, compra) == {"prontos": 0, "faltam": 3}
    pagina = dela.abre(compra)
    escrito, itens = texto(pagina), re.findall(r'id="item-(\d+)"[^>]* data-provisorio', pagina)
    assert len(itens) == 3 and "2 itens estão com o preço provisório. A conferência das compras não respondeu. Quando ela voltar, o preço se completa sozinho, uma vez só, e esta página avisa." in escrito
    assert "com 2 preços provisórios" in escrito and "Este preço é provisório: a conferência das compras não respondeu" in texto(item(pagina, "cadeira de rodas"))
    assert re.search(r'data-completa="[^"]*prepara=1" data-completa-em="60000" data-chegaram="', pagina) and "data-prepara" not in pagina
    tabela = texto(dela.pede("GET", f"/precos?processo={compra}&tabela=1")["body"])
    assert "2 itens estão com o preço provisório." in tabela and "Preço provisório, porque as compras achadas ainda não foram conferidas: itens 1 (cadeira de rodas), 2 (muleta axilar)." in tabela
    # ela justifica a muleta: aquele preço está confirmado, e o modelo que volta não o muda
    muleta = next(i for i in dela.fonte.precos(dela.id, compra)["itens"] if "muleta" in i["texto"])
    dela.manda(compra, acao="justificou", item=muleta["item_id"], texto="Só há dois fabricantes.", procura="1")
    monkeypatch.setattr(juiz_dos_precos, "do_item", de_pe[0])
    monkeypatch.setattr(juiz_dos_precos, "conferir", de_pe[1])
    assert _prepara(dela, compra) == {"prontos": 2, "faltam": 0}
    d = chega(dela, compra, itens, procura=1)
    assert d["faltam"] == 0 and "Os preços provisórios se completaram em" in texto(d["partes"]["barra"]) and "1 item está com o preço provisório." in texto(d["partes"]["barra"])
    assert "O item em que você já mexeu só muda se você pedir uma pesquisa nova." in texto(d["partes"]["barra"])
    assert [("provisório" in texto(l), "data-provisorio" in l) for l in d["itens"]] == [(False, False), (True, False), (False, False)]


def test_sem_um_modelo_no_ambiente_nada_e_provisorio(compra, dela):
    pagina = dela.abre(compra)
    assert "provisóri" not in pagina and "Pesquisar os preços de novo" not in pagina and "data-completa" not in pagina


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
        r = dela.responde(com_servico, item=numero, empresa=f"Elevadores {n}", valor=valor, dia=hoje_em_brasilia().strftime("%d/%m/%Y"))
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


def test_a_resposta_sai_sem_trocar_de_pagina_e_o_envio_repetido_entra_uma_vez_so(compra, dela):
    """Trocar de página esvazia o campo do arquivo, e a pessoa escolhia de novo a proposta que já tinha escolhido, a cada recusa e a cada queda."""
    andador = item(dela.abre(compra), "andador articulado")
    numero = re.search(r'id="item-(\d+)"', andador)[1]
    [forma] = [f for f in re.findall(r"<form[^>]*>", andador) if "multipart/form-data" in f]
    assert "data-ui-envia" in forma
    certa = {"item": numero, "empresa": "Ortopedia Um", "valor": "190,00", "dia": hoje_em_brasilia().strftime("%d/%m/%Y")}

    def manda(**muda):
        r = dela.responde(compra, sem_sair=True, **{**certa, **muda})
        assert r["headers"]["content-type"].startswith("application/json")
        return r["statusCode"], json.loads(r["body"])
    assert manda(valor="zero") == (400, {"aviso": "Escreva o preço de uma unidade, como 1.234,56. Nada foi gravado ainda."})
    assert manda(token="outra") == (403, {"aviso": "O formulário veio sem a confirmação da sua sessão, e nada foi gravado."})
    codigo, dito = manda()
    assert codigo == 200 and dito["ir"].startswith(f"{BASE}/precos?") and "feito=cotou" in dito["ir"] and dito["ir"].endswith(f"#item-{numero}")
    assert manda() == (200, dito)
    assert item(dela.abre(compra), "andador articulado").count('value="desfez_a_cotacao"') == 1
    assert manda(valor="191,00")[0] == 200 and item(dela.abre(compra), "andador articulado").count('value="desfez_a_cotacao"') == 2      # outro preço é outra resposta
    sessao, dela.sessao = dela.sessao, "vencida"
    assert manda() == (401, {})
    dela.sessao = sessao


def test_o_arquivo_que_chega_quebrado_manda_apertar_de_novo_e_nao_escolher_de_novo():
    with pytest.raises(pesquisa_de_precos.PesquisaInvalida, match="não chegou inteiro, e nada foi gravado. Aperte Anotar a resposta de novo."):
        pesquisa_de_precos._anexo({"nome": "proposta.pdf", "base64": "JVBERi0*"})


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
                       dia=hoje_em_brasilia().strftime("%d/%m/%Y"))
    aviso_e_volta(volta)
    baixa = html.unescape(re.search(r'href="([^"]*anexo=\d+)"', dela.abre(compra))[1])
    viagens["arquivo baixado"] = len(json.dumps(dela.pede("GET", baixa.removeprefix(BASE))))
    assert {"envio", "precos.anotar", "precos.anexo", "arquivo baixado"} <= set(viagens) and all(n < 6_291_456 for n in viagens.values()), viagens
    assert viagens["envio"] > 5_300_000                                              # a conta é a do arquivo inteiro, em base64


# ---- o que a conferência de 27/12/2026 achou, e o que nenhum teste pegava

HOJE_BR = hoje_em_brasilia().strftime("%d/%m/%Y")


def numero_do_item(pagina: str, nome: str) -> str:
    return re.search(r'id="item-(\d+)"', item(pagina, nome))[1]


def planilha(dela: Pessoa, compra: int) -> dict[str, dict[str, tuple[str, int]]]:
    """Cada aba pelo nome, com o texto e o estilo de cada célula."""
    r = dela.pede("GET", f"/precos?processo={compra}&planilha=1&procura=1")
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"]))) as z:
        nomes = [s.get("name") for s in ElementTree.fromstring(z.read("xl/workbook.xml")).iter() if s.tag.endswith("}sheet")]
        return {nome: {c.get("r"): ("".join(c.itertext()), int(c.get("s"))) for c in ElementTree.fromstring(z.read(f"xl/worksheets/sheet{n}.xml")).iter() if c.tag.endswith("}c")}
                for n, nome in enumerate(nomes, 1)}


def linhas_da_aba(aba: dict[str, tuple[str, int]], coluna: str) -> list[dict[str, tuple[str, int]]]:
    """As linhas de uma aba, cada célula pelo nome da coluna. A cabeça da tabela é a linha que tem `coluna`."""
    cabeca = next(int(k[1:]) for k, (v, _) in aba.items() if v == coluna)
    nomes = {k[0]: v for k, (v, _) in aba.items() if int(k[1:]) == cabeca}
    return [{nomes[k[0]]: c for k, c in aba.items() if int(k[1:]) == n} for n in range(cabeca + 1, max(int(k[1:]) for k in aba) + 1)]


def abrir_na_etapa(quem, *itens) -> int:  # noqa: F811
    r = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": q, "texto": t, "unidade": "unidade"} for t, q in itens])
    ate(quem["saude"], quem["central"], r["id"], "pesquisa-de-precos")
    return r["id"]


def test_o_preco_do_portal_nacional_sai_e_volta_para_a_conta(banco, quem, dela):  # noqa: F811
    """O número do Portal é negativo e tem até 17 algarismos. Com o limite antigo, de 15, os dois botões recusavam."""
    dia = (hoje_em_brasilia() - dt.timedelta(days=30)).isoformat()
    carregar(banco, *(Preco("portal", f"chave-{n}", dia, f"PREFEITURA {n}", "Betim", "MG", f"{n:014d}", f"EMPRESA {n}", f"compra {n}/2026", "CADEIRA DE RODAS DOBRAVEL EM ACO", "UNIDADE", 10.0, v)
                      for n, v in ((1, 500.0), (2, 600.0), (3, 700.0), (4, 610.0))))
    compra = abrir_na_etapa(quem, ("cadeira de rodas", "2"))
    pagina = dela.abre(compra)
    numeros = re.findall(r'name="preco_id" value="(-\d+)"', pagina)
    assert len(numeros) == 4 and max(len(n) for n in numeros) > 16
    n = numero_do_item(pagina, "cadeira de rodas")
    aviso_e_volta(dela.manda(compra, acao="tirou", item=n, preco_id=numeros[0], texto="Outro modelo."))
    assert "3 preços que valem" in texto(dela.abre(compra, item=n))
    aviso_e_volta(dela.manda(compra, acao="pos", item=n, preco_id=numeros[0]))
    assert "4 preços que valem" in texto(dela.abre(compra, item=n))


def test_o_item_fora_do_catalogo_nao_escreve_none_em_lugar_nenhum(compra, dela):
    paginas = [texto(dela.abre(compra)), texto(dela.abre(compra, tabela=1)), " ".join(v for aba in planilha(dela, compra).values() for v, _ in aba.values())]
    assert not any(re.search(r"\bNone\b", p) for p in paginas)
    assert tabela_dos_precos._escrito(None) == "" and "None" not in tabela_dos_precos._celula("A1", None)


def test_o_preco_de_menos_de_um_real_mostra_as_quatro_casas_e_cada_linha_fecha_com_o_total(banco, quem, dela):  # noqa: F811
    carregar(banco, *(preco(n, v, descricao="COMPRIMIDO DE LOSARTANA 50 MG") for n, v in ((1, 0.0230), (2, 0.0240), (3, 0.0255))), *(preco(n, v) for n, v in ((4, 500.0), (5, 600.0), (6, 610.0))))
    compra = abrir_na_etapa(quem, ("comprimido de losartana 50 mg", "500000"), ("cadeira de rodas", "3"))
    pagina = dela.abre(compra)
    linha = texto(item(pagina, "comprimido de losartana 50 mg"))
    assert "R$ 0,0240" in linha and "R$ 12.000,00" in linha and "R$ 0,0230" in linha and "R$ 0,02 " not in linha and "Valor da compra: R$ 13.800,00" in texto(pagina)
    quadro = texto(dela.abre(compra, tabela=1))
    assert "R$ 0,0230, R$ 0,0240, R$ 0,0255" in quadro and quadro.count("R$ 12.000,00") == 2 and "R$ 0,02 " not in quadro and "Valor estimado da compra: R$ 13.800,00" in quadro
    abas, somas = planilha(dela, compra), []
    for nome, unitario in (("Objeto e valor estimado", "Preço de cada um"), ("Memória de cálculo", "Preço do meio")):
        linhas = linhas_da_aba(abas[nome], unitario)
        assert len(linhas) == 2 and all((Decimal(li[unitario][0]) * Decimal(li["Quantidade"][0])).quantize(Decimal("0.01")) == Decimal(li["Total"][0]) for li in linhas), (nome, linhas)
        assert [li[unitario] for li in linhas] == [("0.0240", tabela_dos_precos._REAIS_COM_QUATRO_CASAS), ("600.00", tabela_dos_precos._REAIS)]
        somas.append(sum(Decimal(li["Total"][0]) for li in linhas))
    total = certo("consultadas.pesquisa", usuario_id=quem["saude"], processo_id=compra)["total"]
    assert [*somas, Decimal(str(total))] == [Decimal("13800.00")] * 3
    assert '"R$"\\ #,##0.0000' in html.unescape(tabela_dos_precos._ESTILOS)      # a planilha mostra R$ 0,0240, e não R$ 0,024


def test_as_datas_da_tabela_e_da_planilha_saem_no_dia_certo_e_no_formato_daqui(compra, dela):
    n = numero_do_item(dela.abre(compra), "muleta axilar")
    aviso_e_volta(dela.manda(compra, acao="consultou", item=n, empresa="Empresa que calou", dia="05/01/2026"))
    aviso_e_volta(dela.responde(compra, item=n, empresa="Ortopedia Betim", valor="95,00", dia="02/02/2026"))
    quadro = texto(dela.abre(compra, tabela=1))
    do_preco = hoje_em_brasilia() - dt.timedelta(days=30)
    assert "05/01/2026 Não respondeu" in quadro and "02/02/2026" in quadro and f"{do_preco:%d/%m/%Y}" in quadro and f"Pesquisa feita em {HOJE_BR}." in quadro
    assert not re.search(r"\d{4}-\d{2}-\d{2}", quadro)
    abas = planilha(dela, compra)
    dias = {li["Data"] for li in linhas_da_aba(abas["Preços coletados"], "Data")} | {li["Pedido mandado em"] for li in linhas_da_aba(abas["Empresas consultadas"], "Pedido mandado em")}
    # a planilha guarda o dia como a conta de dias desde 30/12/1899: 02/02/2026 é o 46055
    certos = {"46055", "46027", str(do_preco.toordinal() - dt.date(1899, 12, 30).toordinal())}
    assert {(d, tabela_dos_precos._DATA) for d in certos} <= dias


def test_enquanto_procura_a_pagina_nao_diz_que_todos_os_itens_tem_preco(compra, dela):
    r = texto(dela.pede("GET", f"/precos?processo={compra}")["body"])
    assert "Estamos procurando os preços desta compra. Eles aparecem na lista sozinhos." in r and "Todos os itens têm preço" not in r


def test_a_mesma_empresa_que_responde_tres_vezes_conta_uma_vez_com_a_ultima_resposta(compra, dela):
    n = numero_do_item(dela.abre(compra), "andador articulado")
    dias = [(hoje_em_brasilia() - dt.timedelta(days=d)).strftime("%d/%m/%Y") for d in (10, 2, 5)]
    for dia, nome, valor in zip(dias, ("Papelaria Silva", "PAPELARIA SILVA LTDA", "Papelaria Silva ME"), ("100,00", "300,00", "200,00"), strict=True):
        aviso_e_volta(dela.responde(compra, item=n, da_lista="-", empresa=nome, valor=valor, dia=dia))
    andador = texto(item(dela.abre(compra, item=n), "andador articulado"))
    assert "1 preço que vale" in andador and "R$ 900,00" in andador and "Falta justificar" in andador      # vale a de R$ 300,00, que é a mais nova, para 3 andadores
    assert andador.count(f"A mesma empresa tem outra resposta, de {dias[1]}, e cada empresa conta uma vez.") == 2 and "passou de seis meses" not in andador
    aviso_e_volta(dela.responde(compra, item=n, da_lista="-", empresa="Papelaria Souza", valor="500,00", dia=dias[0]))
    assert "2 preços que valem" in texto(item(dela.abre(compra, item=n), "andador articulado"))


def test_quem_respondeu_se_escolhe_na_lista_das_consultadas(compra, dela):
    n = numero_do_item(dela.abre(compra), "andador articulado")
    assert 'name="da_lista"' not in item(dela.abre(compra, item=n), "andador articulado")      # sem ninguém na lista, só o nome para escrever
    for nome in ("Ortopedia Betim Comércio Ltda", "Casa do Andador"):
        aviso_e_volta(dela.manda(compra, acao="consultou", item=n, empresa=nome, dia=HOJE_BR))
    andador = item(dela.abre(compra, item=n), "andador articulado")
    lista = re.search(r'<select id="quem-.*?</select>', andador)[0]
    assert re.findall(r"<option[^>]*>([^<]+)</option>", lista) == ["Escolha a empresa", "Ortopedia Betim Comércio Ltda", "Casa do Andador", "Outra empresa"]
    recusa = dela.responde(compra, item=n, da_lista="", valor="300,00", dia=HOJE_BR)
    assert recusa["statusCode"] == 400 and "Escolha a empresa que respondeu. Nada foi gravado ainda." in texto(recusa["body"])
    # a recusa por outro motivo não perde a escolha, e o que ficou escrito no campo escondido não vale
    recusa = dela.responde(compra, item=n, da_lista="Casa do Andador", empresa="nome velho", valor="zero", dia=HOJE_BR)
    assert recusa["statusCode"] == 400 and '<option value="Casa do Andador" selected>' in recusa["body"]
    aviso_e_volta(dela.responde(compra, item=n, da_lista="Casa do Andador", empresa="nome velho", valor="300,00", dia=HOJE_BR))
    depois = item(dela.abre(compra, item=n), "andador articulado")
    assert re.search(rf"Casa do Andador {HOJE_BR} Respondeu em {HOJE_BR}", texto(depois)) and "nome velho" not in depois and "Casa do Andador, que já respondeu" in depois
    assert '<option value="Ortopedia Betim Comércio Ltda" selected>' in depois       # só falta ela, e a lista já vem nela


@pytest.mark.parametrize("valor", ["0,00001", "0,00004", "10.000.000.000", "9.999.999.999,99999"])
def test_o_preco_absurdo_volta_com_a_frase_e_nada_se_grava(compra, dela, banco, valor):  # noqa: F811
    n = numero_do_item(dela.abre(compra), "andador articulado")
    r = dela.responde(compra, item=n, empresa="Empresa A", valor=valor, dia=HOJE_BR)
    assert r["statusCode"] == 400 and "Confira o preço de uma unidade: ele vai de R$ 0,0001 até menos de R$ 10 bilhões." in texto(r["body"]) and f'value="{valor}"' in r["body"]
    assert banco.execute("SELECT count(*) AS n FROM acao_na_pesquisa_de_precos").fetchone()["n"] == 0


def test_a_tela_recusa_antes_do_banco_o_valor_zero_a_falta_do_arquivo_e_quem_nao_esta_com_a_vez(compra, dela, central, monkeypatch):
    n = numero_do_item(dela.abre(compra), "andador articulado")
    foi = []
    for nome in ("anotar_preco", "anotar_consulta", "justificar_todas"):
        monkeypatch.setattr(tela.Fonte, nome, lambda *a, **k: foi.append(a) or {"feito": True})
    assert "Escreva o preço de uma unidade" in texto(dela.responde(compra, item=n, empresa="Empresa A", valor="0,00", dia=HOJE_BR)["body"])
    assert "Anexe a proposta da empresa" in texto(dela.responde(compra, None, item=n, empresa="Empresa A", valor="10,00", dia=HOJE_BR)["body"])
    for campos in ({"acao": "consultou", "item": n, "empresa": "Empresa A", "dia": HOJE_BR}, {"acao": "justificou", "item": n, "texto": "x"}, {"acao": "justificou_todas"}):
        r = central.manda(compra, **campos)
        assert r["statusCode"] == 400 and tela_dos_precos.NAO_E_A_VEZ in html.unescape(r["body"])
    assert foi == []


def test_usar_todas_as_justificativas_e_uma_chamada_so_ao_banco(banco, quem, dela, monkeypatch):  # noqa: F811
    nomes = ("muleta axilar", "bengala de aluminio", "colar cervical")
    carregar(banco, *(preco(10 * k + n, 80.0 + n, descricao=nome.upper()) for k, nome in enumerate(nomes, 1) for n in (1, 2)))
    compra = abrir_na_etapa(quem, *((nome, "10") for nome in nomes))
    assert "Usar as 3 justificativas" in dela.abre(compra)
    ops, de_verdade = [], dela.fonte._chamar
    monkeypatch.setattr(dela.fonte, "_chamar", lambda op, *a, **k: ops.append(op) or de_verdade(op, *a, **k))
    aviso_e_volta(dela.manda(compra, acao="justificou_todas"))
    assert ops.count("precos.justificar_todas") == 1 and "precos.anotar" not in ops and "consultadas.pesquisa" not in ops
    pagina = dela.abre(compra)
    assert texto(pagina).count("Com justificativa") == 3 and "Usar as" not in pagina and banco.execute("SELECT count(*) AS n FROM acao_na_pesquisa_de_precos").fetchone()["n"] == 3
    aviso_e_volta(dela.manda(compra, acao="justificou_todas"))       # a segunda vez, de outra aba, não repete nada
    assert banco.execute("SELECT count(*) AS n FROM acao_na_pesquisa_de_precos").fetchone()["n"] == 3


def test_a_pagina_traz_so_um_item_por_dentro_e_os_outros_no_clique(compra, dela, quem, banco):  # noqa: F811
    pagina = dela.abre(compra, clica=False)
    abertos = re.findall(r'<details class="item-preco" id="item-(\d+)"[^>]* open>', pagina)
    enderecos = [html.unescape(e) for e in re.findall(r'data-dentro="([^"]+)"', pagina)]
    assert abertos == [numero_do_item(pagina, "muleta axilar")] and len(enderecos) == 2 and pagina.count("Preços que valem: ") == 1      # a muleta é o primeiro que falta resolver
    pedaco = dela.dentro(enderecos[0])
    assert "4 preços que valem" in texto(pedaco) and "Tirar da conta" in pedaco and "Texto do pedido" in pedaco
    # o pedaço é o mesmo item da leitura inteira, e o que mudou de texto depois da abertura é pesquisado no clique
    inteiro = next(i for i in certo("consultadas.pesquisa", usuario_id=quem["saude"], processo_id=compra)["itens"] if i["texto"] == "cadeira de rodas")
    assert certo("consultadas.um_item", usuario_id=quem["saude"], processo_id=compra, item_id=inteiro["item_id"]) == inteiro
    banco.execute("UPDATE item_do_pedido SET texto = 'cadeira de rodas dobravel' WHERE id = %s", (inteiro["item_id"],))
    assert "4 preços que valem" in texto(dela.dentro(enderecos[0]))
    # o formulário que chegou no clique leva a sessão, a compra e o preço, e grava como os outros
    forma = next(f for f in re.findall(r"<form.*?</form>", pedaco, re.DOTALL) if 'value="tirou"' in f)
    campos = {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', forma)}
    aviso_e_volta(dela.pede("POST", "/precos", urlencode({**campos, "texto": "Outro modelo."})))
    assert "3 preços que valem" in texto(dela.dentro(enderecos[0]))
    # quem não vê a compra não vê o pedaço, e o item que não existe também não
    obras, sem_item = Pessoa(quem["obras"]), re.sub(r"dentro=\d+", "dentro=999999", enderecos[0])
    assert [obras.pede("GET", enderecos[0].removeprefix(BASE))["statusCode"], dela.pede("GET", sem_item.removeprefix(BASE))["statusCode"]] == [404, 404]


def test_a_pagina_de_100_itens_com_60_precos_cada_um_fica_longe_do_teto_da_aws(compra, dela, monkeypatch):
    """A resposta da nuvem cabe em 6 MB. Com tudo dentro, 50 itens davam 5,4 MB."""
    de_verdade = dela.fonte._chamar

    def cem_itens(op, argumentos, *a):
        r = de_verdade(op, argumentos, *a)
        if op != "consultadas.pesquisa":
            return r
        assert argumentos.get("so_item") == 0
        cheio, leve = next(i for i in r["itens"] if "precos" in i), next(i for i in r["itens"] if "precos" not in i)
        cheio["precos"] = [{**cheio["precos"][0], "id": -n} for n in range(1, 61)]
        return {**r, "itens": [cheio, *({**leve, "item_id": 1000 + n, "texto": "Item de nome comprido, com a descrição inteira que a secretaria escreveu " * 3} for n in range(99))]}
    monkeypatch.setattr(dela.fonte, "_chamar", cem_itens)
    pagina = dela.abre(compra, clica=False)
    assert pagina.count('class="item-preco"') == 100 and len(pagina.encode()) < 600_000


def test_o_que_a_pessoa_faz_aparece_na_tela_e_nunca_no_processo(com_servico, modelo, dela, quem):  # noqa: F811
    ate(quem["saude"], quem["central"], com_servico, "pesquisa-de-precos")
    assert dela.fonte.preparar_precos(quem["saude"], com_servico)["faltam"] == 0
    pagina = dela.abre(com_servico)
    assert '<p class="o-que-fazer">' in pagina and "Peça o preço a pelo menos três empresas." in texto(re.search(r'<p class="o-que-fazer">.*?</p>', pagina)[0])
    no_processo = texto(re.search(r'<section class="tabela-do-processo".*?</section>', dela.abre(com_servico, tabela=1), re.DOTALL)[0])
    no_processo += " ".join(v for aba in planilha(dela, com_servico).values() for v, _ in aba.values())
    assert "Peça o preço" not in no_processo


def test_a_resposta_que_venceu_pede_o_preco_de_novo_e_o_valor_enviado_nao_muda(compra, dela, central, monkeypatch):
    n, hoje = numero_do_item(dela.abre(compra), "andador articulado"), hoje_em_brasilia()
    for k, dias in enumerate((170, 175, 178)):
        aviso_e_volta(dela.responde(compra, item=n, empresa=f"Empresa {k}", valor=f"{100 + k},00", dia=(hoje - dt.timedelta(days=dias)).strftime("%d/%m/%Y")))
    monkeypatch.setattr(pesquisa_de_precos, "_hoje", lambda: hoje + dt.timedelta(days=20))
    assert "Uma resposta de empresa passou de seis meses e saiu da conta. Peça o preço de novo." in texto(item(dela.abre(compra, item=n), "andador articulado"))
    monkeypatch.setattr(pesquisa_de_precos, "_hoje", lambda: hoje)
    aviso_e_volta(dela.manda(compra, acao="justificou", item=numero_do_item(dela.abre(compra), "muleta axilar"), texto="Só duas prefeituras compraram."))
    total = re.search(r"Valor da compra: (R\$ [\d.,]+)", texto(dela.abre(compra)))[1]
    assert dela.manda(compra, acao="enviou", por="secretaria", etapa="pesquisa-de-precos")["statusCode"] == 303
    monkeypatch.setattr(pesquisa_de_precos, "_hoje", lambda: hoje + dt.timedelta(days=200))
    assert f"Valor da compra: {total}" in texto(central.abre(compra))
    assert central.manda(compra, acao="aprovou", por="compras", etapa="pesquisa-de-precos")["statusCode"] == 303
    assert f"Valor da compra: {total}" in texto(dela.abre(compra)) and f"Valor estimado da compra: {total}" in texto(dela.abre(compra, tabela=1))


def test_gravar_a_mudanca_so_acende_com_o_texto_mudado(compra, dela):
    n = numero_do_item(dela.abre(compra), "muleta axilar")
    assert "data-so-se-mudar" not in item(dela.abre(compra, item=n), "muleta axilar")           # o texto pronto ainda não foi gravado
    aviso_e_volta(dela.manda(compra, acao="justificou", item=n, texto="Só duas prefeituras compraram."))
    muleta = item(dela.abre(compra, item=n), "muleta axilar")
    assert re.search(r'<form[^>]* data-so-se-mudar="Mude o texto para gravar\."', muleta) and "Gravar a mudança" in muleta


def test_o_arquivo_baixado_guarda_o_acento_do_nome(compra, dela):
    """A página pega o primeiro nome do cabeçalho (guardaArquivo, no interface.js), e por isso o que tem acento vai na frente."""
    cabecalho = dela.pede("GET", f"/precos?processo={compra}&planilha=1&procura=1")["headers"]["content-disposition"]
    assert cabecalho.startswith("attachment; filename*=UTF-8''Pesquisa%20de%20pre%C3%A7os%20") and 'filename="Pesquisa de pre_os' in cabecalho
    n = numero_do_item(dela.abre(compra), "andador articulado")
    aviso_e_volta(dela.responde(compra, ("Proposta da Ortopedia São João.pdf", b"%PDF-1.4 x"), item=n, empresa="Ortopedia", valor="10,00", dia=HOJE_BR))
    baixa = html.unescape(re.search(r'href="([^"]*anexo=\d+)"', dela.abre(compra, item=n))[1])
    assert dela.pede("GET", baixa.removeprefix(BASE))["headers"]["content-disposition"].startswith("attachment; filename*=UTF-8''Proposta%20da%20Ortopedia%20S%C3%A3o%20Jo%C3%A3o.pdf")

ESPERA = """
const fs = require('fs'), vm = require('vm'), respostas = JSON.parse(process.argv[2]), nada = () => {};
let chamadas = 0, fins = 0, esperou = 0, marcou = 0, caiNoFim = Number(process.argv[3]);
const procura = { getAttribute: (a) => a }, conta = { getAttribute: () => 'demora' };
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {
  document: { querySelector: (s) => s === '[data-prepara]' ? procura : s === '[data-muda=conta]' ? conta : null, querySelectorAll: () => [], getElementById: () => null, addEventListener: nada, activeElement: null },
  window: { addEventListener: nada }, location: { search: '', href: 'https://exemplo.invalid/precos?processo=1' }, URL, history: { state: null, replaceState: (_e, _t, u) => { marcou += u.searchParams.get('procura') === '1'; } },
  scrollY: 0, innerHeight: 800, scrollBy: nada, clearTimeout: nada,
  setTimeout: (faz, ms) => { if (ms === 1000 && String(faz).includes('trazOsPrecos')) return; esperou += ms || 0; setImmediate(faz); },      // a que só pergunta o que já chegou não conta aqui
  fetch: (url) => {
    let r = { itens: [], partes: {}, faltam: 1 };
    if (url === 'data-prepara') { r = respostas[chamadas]; chamadas += 1; }
    else if (url.includes('procura=1')) { fins += 1; r = caiNoFim-- > 0 ? 'cai' : { itens: [], partes: {}, faltam: 0 }; }
    return Promise.resolve({ ok: r !== 'cai', redirected: false, json: () => Promise.resolve(r) });
  },
});
setTimeout(() => console.log(JSON.stringify([chamadas, fins, esperou, marcou])), 150);
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="sem o node para rodar o compra.js")
@pytest.mark.parametrize(("respostas", "cai_no_fim", "certo_"), [
    (["cai", "cai", {"prontos": 2, "faltam": 0}], 0, [3, 1, 6000, 0]),                      # duas quedas, e a terceira chamada sai sozinha
    (["cai", "cai", "cai"], 0, [3, 1, 6000, 1]),                                             # na terceira queda entra a pesquisa do próprio banco, e o endereço guarda que a espera acabou
    ([{"prontos": 1, "faltam": 1}, {"prontos": 1, "faltam": 0}], 0, [2, 1, 0, 0]),            # enquanto anda, uma chamada atrás da outra
    ([{"prontos": 0, "faltam": 2}, {"prontos": 0, "faltam": 2}], 0, [2, 1, 1000, 1]),         # o modelo fora do ar: a espera antiga, de 3 segundos, passava do limite de uma consulta
    ([{"prontos": 3, "faltam": 0}], 2, [1, 3, 6000, 0]),                                     # a última leitura que cai é feita de novo, até os preços entrarem
])
def test_a_espera_dos_precos_chama_de_novo_sozinha_e_sempre_termina(respostas, cai_no_fim, certo_):
    r = subprocess.run(["node", "-e", ESPERA, str(RAIZ / "contato/tela_estatica/compra.js"), json.dumps(respostas), str(cai_no_fim)], capture_output=True, text=True, timeout=20, check=False)
    assert r.stdout and json.loads(r.stdout) == certo_, r.stderr[-600:]


def test_o_pedido_mandado_a_uma_empresa_nao_marca_a_outra_de_nome_parecido(banco, quem, dela):  # noqa: F811
    um, outro = "11222333000181", "44555666000181"       # inventados
    carregar(banco, preco(1, 500.0, cnpj=um)._replace(empresa="SILVA ME"), preco(2, 510.0, cnpj=outro)._replace(empresa="SILVA LTDA"))
    compra = abrir(quem)
    n = numero_do_item(dela.abre(compra), "cadeira de rodas")
    aviso_e_volta(dela.manda(compra, acao="consultou", item=n, empresa="SILVA LTDA", cnpj=outro, dia=HOJE_BR))
    cadeira = item(dela.abre(compra, item=n), "cadeira de rodas")
    assert cadeira.count("Mandei o pedido hoje") == 1 and 'name="empresa" value="SILVA ME"' in cadeira and "Empresas consultadas (1)" in cadeira
    aviso_e_volta(dela.manda(compra, acao="consultou", item=n, empresa="SILVA ME", cnpj=um, dia=HOJE_BR))
    cadeira = item(dela.abre(compra, item=n), "cadeira de rodas")
    assert "Mandei o pedido hoje" not in cadeira and "Empresas consultadas (2)" in cadeira


def test_duas_consultadas_com_o_mesmo_nome_se_escolhem_pelo_cnpj(compra, dela):
    n = numero_do_item(dela.abre(compra), "andador articulado")
    for cnpj in ("11222333000181", "44555666000181"):
        aviso_e_volta(dela.manda(compra, acao="consultou", item=n, empresa="Papelaria Central", cnpj=cnpj, dia=HOJE_BR))
    andador = item(dela.abre(compra, item=n), "andador articulado")
    escolhas = [e for e in re.findall(r'<option value="([^"]*)"', re.search(r'<select id="quem-.*?</select>', andador)[0]) if "Central" in e]
    assert len(set(escolhas)) == 2 and set(re.findall(r'data-responde="([^"]*)"', andador)) == set(escolhas)       # o botão da linha escolhe a empresa certa na lista
    aviso_e_volta(dela.responde(compra, item=n, da_lista=escolhas[1], valor="300,00", dia=HOJE_BR))
    depois = item(dela.abre(compra, item=n), "andador articulado")
    assert depois.count("Não respondeu") == 1 and set(re.findall(r'data-responde="([^"]*)"', depois)) == {escolhas[0]} and "1 preço que vale" in texto(depois)


def test_o_cnpj_da_resposta_e_opcional_e_o_errado_volta_com_o_que_foi_escrito(compra, dela):
    n = numero_do_item(dela.abre(compra), "andador articulado")
    recusa = dela.responde(compra, item=n, da_lista="-", empresa="Silva ME", cnpj="11.222.333/0001-82", valor="300,00", dia=HOJE_BR)
    assert recusa["statusCode"] == 400 and "Confira o CNPJ" in texto(recusa["body"]) and 'name="cnpj" type="text" value="11.222.333/0001-82"' in recusa["body"]
    for nome, mais in (("Silva ME", {"cnpj": "11.222.333/0001-81"}), ("Silva Ltda", {"cnpj": "44555666000181"}), ("João da Silva", {"cnpj": ""})):
        aviso_e_volta(dela.responde(compra, item=n, da_lista="-", empresa=nome, valor="300,00", dia=HOJE_BR, **mais))
    assert "3 preços que valem" in texto(item(dela.abre(compra, item=n), "andador articulado"))
