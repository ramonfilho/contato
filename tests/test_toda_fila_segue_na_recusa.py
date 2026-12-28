"""Um teste só que passa por todas as filas dos leitores de portal (26/12/2026, Decisão 236).

O defeito que ele barra: o portal recusa o primeiro item da fila, a rodada para nele, a seguinte recomeça por ele, e os de trás nunca são lidos.
Entrada: LUGARES, com cada fila, o arquivo dela, quantas chamadas da função comum (Recusas.recusou, de carga_mapa/recusa_do_portal.py) ela tem e um
roteiro. O roteiro roda o leitor de verdade três vezes contra um portal de mentira que recusa sempre o primeiro item.
O que o teste cobra de todas, igual: os de trás são lidos até a terceira rodada, o primeiro entra na lista dos recusados com as duas recusas contadas,
e ele nunca sai como lido. O segundo teste conta as chamadas no código: a fila nova que não estiver aqui reprova.
As outras provas de cada fila (a volta em 7 dias, o 429, a queda curta) moram no arquivo de teste dela."""
from __future__ import annotations

import collections
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from carga_mapa import armazem as arm
from carga_mapa import evento, laco, pncp, recusa_do_portal as regra
from carga_mapa import leitor_lento as lento
from contato import compras_leitor, db, decisoes_atualizacao, decisoes_doc_tce_mg, documentos_da_compra_leitor, leis_conferencia, leis_fontes, leitor_da_noite, recusas_no_banco
from contato.lambdas import compras_banco
from tests import (
    test_carga_mapa as t_laco,
    test_compra_aberta as t_abertas,
    test_compras_leitor as t_plano,
    test_conferencia_dos_numeros as t_numeros,
    test_contratos_pncp as t_contratos,
    test_decisoes_doc_tce_mg as t_diario,
    test_documentos_da_compra as t_documentos,
    test_documentos_diarios_na_nuvem as t_imagem,
    test_leis_federais_da_camara as t_federais,
    test_leitor_lento as t_lento,
    test_normas_atualizacao as t_normas,
    test_pagamentos_do_municipio as t_pagamentos,
    test_pncp_assinatura as t_assinatura,
    test_prorrogacao as t_prorrogacao,
)
from tests.test_recusas_no_banco import BancoDasMarcas, dias_antes, passam_os_dias

RAIZ = Path(__file__).resolve().parent.parent
RECUSA = (403, b"")


class Mundo:
    """O que os roteiros usam. Cada banco só é aberto quando um roteiro pede."""

    def __init__(self, tmp_path, monkeypatch, novo_banco_url) -> None:
        self.pasta, self.monkeypatch, self._url, self._abertos = tmp_path, monkeypatch, novo_banco_url, []

    def captacao(self):
        self._abertos.append(db.conectar("venda", self._url()))
        with db.escrever(self._abertos[-1]):
            self._abertos[-1].execute("DELETE FROM publicacao")
        return self._abertos[-1]

    def compras(self):
        con = db.conectar("compras", self._url(), pasta_migracoes=compras_banco.PASTA)
        self._abertos.append(con)
        return con, lambda op, argumentos: json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))

    def fecha(self) -> None:
        for con in self._abertos:
            con.close()


@pytest.fixture
def mundo(tmp_path, monkeypatch, novo_banco_url):
    m = Mundo(tmp_path, monkeypatch, novo_banco_url)
    yield m
    m.fecha()


def lista_visivel(pedir) -> dict[str, str]:
    return {i["chave_do_item"]: i["marca"] for i in pedir("recusas_do_portal.lista", {})["itens"]}


# ---------- os roteiros. Cada um devolve os itens que o portal entregou em cada rodada, os de trás, o primeiro e as marcas ----------

def dias_abertos(m: Mundo):
    armazem = arm.ArmazemPasta(m.pasta)
    do_dia = lambda n, dia: {**t_laco.compra(n), "dataPublicacaoPncp": f"{dia}T08:00:00", "dataAtualizacao": f"{dia}T08:00:00"}  # noqa: E731
    fonte = t_contratos.FonteComDiaRuim([do_dia(n, f"2026-11-{13 - n}") for n in range(3)], {"20261113": 403})
    lidos = []
    for horas in (0, 0.25, 21):
        try:
            laco.rodar_modalidade(laco.Config(), 8, t_laco.cliente_de(fonte), armazem, evento.PublicadorMemoria(), dt.datetime(2026, 11, 13, 1) + dt.timedelta(hours=horas))
        except pncp.FonteFora:
            pass
        lidos.append([dia for dia in fonte.dias() if dia != "20261113"])
    return lidos, ["20261112", "20261111"], "20261113", arm.ler_json(armazem, arm.chave_estado("publicacao", 8))["recusados"]


def dias_fechados(m: Mundo):
    dias = ("2026-12-02", "2026-12-03", "2026-12-04")
    cfg, memoria = laco.Config(grava_publicacao=True, grava_contratos=True, paginas_contratos=60), t_contratos.leitor.BancoMemoria()
    armazem, publicador = t_contratos.pecas(m.pasta)
    for amanha in (0, 1):
        t_contratos.marcar_contratos_completos(memoria, t_contratos.AGORA + dt.timedelta(days=amanha), *dias)
    fonte = t_contratos.FonteComDiaRuim([t_contratos.contrato(10 * n, dia) for n, dia in enumerate(dias)], {"20261204": 403})
    lidos = []
    for horas in (0, 0.25, 21):
        t_contratos.ler_contratos(cfg, fonte, armazem, publicador, t_contratos.AGORA + dt.timedelta(hours=horas), memoria)
        lidos.append([dia for dia in fonte.dias() if dia != "20261204"])
    return lidos, ["20261203", "20261202"], "2026-12-04", arm.ler_json(armazem, arm.chave_releitura(pncp.ROTA_CONTRATOS, 0))["recusados"]


def dias_antigos(m: Mundo):
    armazem, banco = arm.ArmazemPasta(str(m.pasta)), t_lento.BancoDoTeste()
    portal = t_lento.PortalComDiaRuim(t_lento.dias_de(3), {t_lento.DIA_1: RECUSA})
    t_lento.periodo_curto(armazem)
    lidos = []
    for n in range(3):
        t_lento.rodar(portal, armazem, banco, lento.Opcoes(ligado=True, paginas=20, horas_paradas=None), agora=t_lento.INICIO + dt.timedelta(days=n))
        lidos.append([dia for dia in portal.pedidos() if dia != t_lento.DIA_1])
    return lidos, [t_lento.DIA_2, t_lento.DIA_3], t_lento.DIA_1, t_lento.estado_de(armazem)["recusados"]


def _marcas_da_publicacao(con) -> dict[str, str]:
    return {l["chave_origem"]: l["recusa_do_portal"] for l in con.execute("SELECT chave_origem, recusa_do_portal FROM publicacao WHERE recusa_do_portal IS NOT NULL").fetchall()}


def contratos_perto_do_fim(m: Mundo):
    con = m.captacao()
    t_prorrogacao.publicacao.gravar(con, [t_prorrogacao.contrato(n, vigencia_fim=f"2026-10-0{4 - n}") for n in (1, 2, 3)])
    respostas = t_prorrogacao.contratos_do_portal(1, 2, 3, ruins={1: (403, None)})
    lidos = [[n for n in t_prorrogacao.rodada_do_dia(con, m.monkeypatch, dia, respostas)[1] if n != 1] for dia in range(3)]
    return lidos, [2, 3], t_prorrogacao.chave(1), _marcas_da_publicacao(con)


def compras_abertas(m: Mundo):
    con = m.captacao()
    m.monkeypatch.setattr(db, "agora_iso", lambda: "2026-12-08T10:00:00-03:00")
    t_abertas.publicacao.gravar(con, [t_abertas.compra(n, encerra_em=f"2027-01-0{n}T18:00:00-03:00", situacao="Divulgada no PNCP") for n in (1, 2, 3)])
    lidos = [[n for n in t_abertas.rodada_do_dia(con, m.monkeypatch, dia, {1: (403, None)})[1] if n != 1] for dia in range(3)]
    return lidos, [2, 3], t_abertas.chave(1), _marcas_da_publicacao(con)


def janelas_das_assinaturas(m: Mundo):
    con, rede, uma = m.captacao(), t_assinatura._rede, dt.date(2026, 10, 18)
    fila, lidos, recusados = [(uma, uma, modalidade) for modalidade in (6, 4, 7)], [], {}
    for n in range(3):
        m.monkeypatch.setattr(db, "agora_iso", lambda n=n: f"2026-10-{20 + n}T06:00:00-03:00")
        abrir, pedidos = t_assinatura._recusando(t_assinatura._api_de_editais(), t_assinatura._da_modalidade(6), codigo=403)
        coleta = t_assinatura.p.Coleta(recusados=recusados)
        em_ordem = sorted(fila, key=lambda j: max(regra.quantas(recusados.get(dia)) for dia in t_assinatura.p.dias_da_janela(j)))
        t_assinatura.p.consultar_janelas(rede(abrir, tentativas=2)[0], em_ordem, "MG", coleta)
        recusados = coleta.recusados
        lidos.append([j[2] for j in fila if any(f"codigoModalidadeContratacao={j[2]}&" in f"{u}&" for u in pedidos) and j[2] != 6])
    del con
    return lidos, [4, 7], "2026-10-18 6", recusados


def plano_anual(m: Mundo):
    con, pedir = m.compras()
    dias = [t_plano.dia_do_plano(con, pedir, RECUSA, t_plano.OUTRO_CNPJ) for _ in range(3)]
    return [t_plano.lidos(r) for r, _ in dias], [t_plano.SEM_PLANO, t_plano.CNPJ], f"{t_plano.OUTRO_CNPJ}/2026", lista_visivel(pedir)


def pdf_do_plano(m: Mundo):
    marcas, lidos = BancoDasMarcas(), []
    de_2026 = compras_leitor.pdfs_publicados(t_plano.PAGINA_DA_PREFEITURA)[0]["endereco"]
    planos = [{"id_pca": f"{t_plano.CNPJ}-0-1/{ano}", "ano": ano, "cnpj": t_plano.CNPJ} for ano in (2026, 2027)]
    for _ in range(3):
        marcas.passam_os_dias()
        gravados: list[str] = []
        pedir = lambda op, a: marcas(op, a) if op.startswith("recusas_do_portal.") else gravados.append(a["id_pca"][-4:]) or {}  # noqa: B023, E731
        try:
            compras_leitor.ler_secretarias(pedir, t_plano.CLIENTE, planos, t_plano.SEM_LIMITE, dormir=lambda s: None, buscar=t_plano.Prefeitura(
                m.pasta, pagina=t_plano.PAGINA_DA_PREFEITURA + t_plano.PDF_DE_2027, respostas={de_2026: RECUSA}))
        except compras_leitor.FonteRecusou:
            pass
        lidos.append(gravados)
    return lidos, ["2027"], "2026", marcas.filas[recusas_no_banco.PDF_DO_PLANO]


def _tres_noites(rodada):
    """As filas que guardam a marca num dicionário: três rodadas, um dia depois da outra."""
    marcas: dict[str, str] = {}
    lidos = []
    for n in range(3):
        marcas.update({item: dias_antes(marca, 1) for item, marca in marcas.items()})
        lidos.append(rodada(n, marcas))
    return lidos, marcas


def edicoes_do_diario(m: Mundo):
    def noite(n: int, marcas: dict) -> list[str]:
        falso = t_diario.Falso(bloquear_em="ViewDiario/28001", codigo=403)
        decisoes_doc_tce_mg.baixa_edicoes(t_diario.cliente(falso), [28001, 28002, 28004], str(m.pasta / str(n)), recusas=recusas_no_banco.Fila(marcas))
        return [u.rsplit("/", 1)[1] for u, _ in falso.chamadas if not u.endswith("28001")]
    lidos, marcas = _tres_noites(noite)
    return lidos, ["28002", "28004"], "28001", marcas


def buscas_do_diario(m: Mundo):
    primeira, *outras = (*decisoes_atualizacao.TERMOS_DE_CONTAGEM, *decisoes_atualizacao.TERMOS_DO_RESTO_DE_MINAS)

    class Diario:
        def busca(self, termo, inicio, fim):
            if termo == primeira:
                raise decisoes_doc_tce_mg.Bloqueio("HTTP 403 em https://doc.tce.mg.gov.br/Busca")
            yield 1, 1, 1, [{"secao": "Coordenadoria de Registro", "edicao": 28000 + len(termo), "data": "22/12/2026"}]

    def noite(n: int, marcas: dict) -> list[str]:
        achadas, busca = decisoes_atualizacao.edicoes_da_janela(Diario(), "15/12/2026", "22/12/2026", recusas_no_banco.Fila(marcas))
        assert (busca["bloqueio"] is None) is (n > 0) and primeira in busca["buscas_que_faltaram"] and len(achadas) == len(busca["por_termo"])
        return list(busca["por_termo"])
    lidos, marcas = _tres_noites(noite)
    return lidos, outras, decisoes_atualizacao.item_da_busca(primeira), marcas


def _da_noite(con, pedir, portal, recusado: str) -> list[list[str]]:
    lidos = []
    for _ in range(3):
        passam_os_dias(con)
        antes = len(portal.urls)
        leitor_da_noite.rodar(pedir, t_documentos.CLIENTE, buscar=portal, dormir=t_documentos.sem_espera, relogio=lambda: 0.0, com_imagem=False)
        lidos.append([u for u in portal.urls[antes:] if u != recusado])
    return lidos


def compras_da_noite(m: Mundo):
    con, pedir = m.compras()
    portal = t_documentos.PortalDeDocumentos()
    for n in (1, 2, 3):
        t_documentos.compra(con, n)
        portal.lista(n, **({"codigo": 500} if n == 1 else {}))
    lidos = _da_noite(con, pedir, portal, t_documentos.endereco_da_lista(1))
    return lidos, [t_documentos.endereco_da_lista(n) for n in (2, 3)], t_documentos.chave(1), lista_visivel(pedir)


def arquivos_da_compra(m: Mundo):
    con, pedir = m.compras()
    t_documentos.compra(con, 1)
    portal = t_documentos.PortalDeDocumentos()
    portal.lista(1, t_documentos.arquivo(1), t_documentos.arquivo(2, 4, "Termo de Referência"), t_documentos.arquivo(3, 7, "ETP"))
    portal.corpo(1, 1, b"", codigo=500)
    for n in (2, 3):
        portal.corpo(1, n, t_documentos.edital(m.pasta, None, f"arquivo{n}"))
    endereco = lambda n: t_documentos.url_arquivo(t_documentos.CNPJ, 2026, 1, n)  # noqa: E731
    # a lista de arquivos vem sempre, e a fila daqui é a dos arquivos
    lidos = [[u for u in rodada if u != t_documentos.endereco_da_lista(1)] for rodada in _da_noite(con, pedir, portal, endereco(1))]
    return lidos, [endereco(2), endereco(3)], documentos_da_compra_leitor.item_do_arquivo(t_documentos.chave(1), 1), lista_visivel(pedir)


def arquivos_escaneados(m: Mundo):
    con, pedir = m.compras()
    portal, lidos = t_imagem.tres_escaneados(con), []
    for _ in range(3):
        t_imagem.passa_o_tempo(con)
        lidos.append([u for u in t_imagem.rodada_da_imagem(pedir, portal)[1] if u != t_imagem.endereco(1)])
    return lidos, [t_imagem.endereco(n) for n in (2, 3)], f"{t_imagem.chave(1)}#1", lista_visivel(pedir)


def segunda_leitura_dos_numeros(m: Mundo):
    con, pedir = m.compras()
    portal, lidos = t_numeros.tres_com_pagina_pendente(con, pedir), []
    for _ in range(3):
        t_numeros.passa_o_tempo(con)
        portal.urls.clear()
        t_numeros.Noite(t_numeros.DuasLeituras([t_numeros.DOIS, t_numeros.UM], [t_numeros.DOIS, t_numeros.CERTO])).rodar(pedir, portal)
        lidos.append([u for u in portal.urls if u != t_numeros.endereco(1)])
    return lidos, [t_numeros.endereco(n) for n in (2, 3)], f"{t_numeros.chave(1)}#1", lista_visivel(pedir)


def normas_de_contagem(m: Mundo):
    raiz, paginas = t_normas.portfolio(m.pasta), t_normas.paginas_do_portal()
    paginas[t_normas.na.NORMA.format(id=206)] = t_normas.pagina_da_norma(12, 206, t_normas.INTEGRA_12)
    t_normas.na.varrer(raiz, t_normas.cliente(paginas), hoje="2026-12-22")
    lidos, marcas = _tres_noites(lambda n, marcas: [
        p for p in t_normas.varredura(raiz, paginas, marcas, f"2027-01-{21 + n}", dias=0, erro_em="/view/100", codigo=403)[1] if p != "100"])
    return lidos, ["205", "206"], "decreto_10_2026.md", marcas


def lista_publica_das_normas(m: Mundo):
    raiz, paginas = t_normas.portfolio(m.pasta), t_normas.paginas_do_portal(obs_10="")
    lidos, marcas = _tres_noites(lambda n, marcas: t_normas.varredura(raiz, paginas, marcas, f"2026-12-{22 + n}", dias=0, erro_em="legislacaop?page=", codigo=403)[1])
    return lidos, ["100"], t_normas.na.ITEM_DA_LISTA, marcas


def normas_federais(m: Mundo):
    raiz, paginas = t_federais.pasta_com_as_federais(m.pasta), {**t_federais.paginas_do_portal(), **t_federais.paginas_da_camara()}
    primeira, *outras = sorted(p.name for p in t_federais.normas_corte.arquivos_federais(raiz))
    norma = lambda nome: (lambda a: (a.group(1), int(a.group(2)), int(a.group(3))))(t_federais.normas_corte.ARQUIVO_DA_NORMA.match(nome))  # noqa: E731
    endereco = t_federais.normas_da_camara.PAGINAS[norma(primeira)][0]

    def varre(n: int, marcas: dict) -> list[tuple]:
        rel = t_federais.na.varrer(raiz, t_federais.cliente(paginas, erro_em=endereco, codigo=403), hoje=f"2027-01-{21 + n}", recusas_da_camara=recusas_no_banco.Fila(marcas))
        return [(x["tipo"], x["numero"], x["ano"]) for x in rel["lidas_no_portal"] if x["esfera"] == "federal"]
    lidos, marcas = _tres_noites(varre)
    return lidos, [norma(nome) for nome in outras], primeira, marcas


def leis_por_paragrafo(m: Mundo):
    con, pedir = m.compras()
    normas = [leis_fontes.Norma("resolucao_anvisa", n, 2020, portal="anvisa") for n in (5, 6, 7)]

    def abre(endereco: str) -> tuple[int, str, bytes]:
        if endereco.endswith("/robots.txt"):
            return 404, endereco, b""
        numero = int(re.search(r"numeroAto=0*(\d+)", endereco).group(1))
        return (403, endereco, b"") if numero == 5 else (200, endereco, f"<p>RDC Nº {numero}, de 2020</p><p>Art. 1º Vale.</p>".encode())
    lidos = []
    for n in range(3):
        passam_os_dias(con)
        leitor = leis_fontes.Leitor(abre=abre, dorme=lambda s: None)
        lidos.append(leis_conferencia.conferir(pedir, dt.date(2027, 1, 4 + n), leitor=leitor, normas=normas)["entraram"])
    return lidos, ["RDC 6/2020", "RDC 7/2020"], "resolucao-anvisa-5-2020", lista_visivel(pedir)


def pagamentos_do_municipio(m: Mundo):
    con, pedir = m.compras()
    lidos = []
    for _ in range(3):
        passam_os_dias(con)
        portal = t_pagamentos.PortalQueCai({(2026, 11): 99}, erro=t_pagamentos.pm.PortalRecusou)
        lidos.append([mes["mes"] for mes in t_pagamentos._rodar(portal, pedir)["meses"]])
    return lidos, ["2026-12"], "2026-11", lista_visivel(pedir)


LUGARES = {  # a fila: o arquivo dela, quantas chamadas da função comum são dela, e o roteiro
    "os dias abertos das listas de compras": ("carga_mapa/laco.py", 1, dias_abertos),
    "a releitura dos dias fechados": ("carga_mapa/laco.py", 2, dias_fechados),
    "os dias dos contratos antigos": ("carga_mapa/leitor_lento.py", 1, dias_antigos),
    "os contratos perto do fim": ("carga_mapa/prorrogacao.py", 1, contratos_perto_do_fim),
    "as compras abertas": ("carga_mapa/prorrogacao.py", 1, compras_abertas),
    "as janelas da consulta das assinaturas": ("contato/fontes/pncp_assinatura.py", 2, janelas_das_assinaturas),
    "o plano anual de cada órgão": ("contato/compras_leitor.py", 1, plano_anual),
    "o PDF do plano de cada ano": ("contato/compras_leitor.py", 1, pdf_do_plano),
    "as edições do diário do Tribunal de Contas": ("contato/decisoes_doc_tce_mg.py", 1, edicoes_do_diario),
    "as buscas do diário do Tribunal de Contas": ("contato/decisoes_atualizacao.py", 1, buscas_do_diario),
    "as compras da noite": ("contato/documentos_da_compra_leitor.py", 1, compras_da_noite),
    "os arquivos de uma compra": ("contato/documentos_da_compra_leitor.py", 1, arquivos_da_compra),
    "os arquivos escaneados": ("contato/leitura_de_imagem.py", 1, arquivos_escaneados),
    "a segunda leitura dos números": ("contato/leitura_de_imagem.py", 1, segunda_leitura_dos_numeros),
    "as normas de Contagem": ("contato/normas_atualizacao.py", 1, normas_de_contagem),
    "a lista pública das normas": ("contato/normas_atualizacao.py", 0, lista_publica_das_normas),  # a mesma chamada das normas de Contagem
    "as normas federais": ("contato/normas_atualizacao.py", 1, normas_federais),
    "as leis por parágrafo": ("contato/leis_conferencia.py", 2, leis_por_paragrafo),                 # a norma e o portal que não entregou nenhuma página
    "os meses dos pagamentos": ("contato/pagamentos_do_municipio.py", 1, pagamentos_do_municipio),
}


@pytest.mark.parametrize("lugar", LUGARES)
def test_o_primeiro_recusado_em_tres_rodadas_vai_para_a_lista_e_os_de_tras_sao_lidos(mundo, lugar):
    lidos, de_tras, primeiro, marcas = LUGARES[lugar][2](mundo)
    assert len(lidos) == 3 and lidos[0] == [], f"a primeira recusa para a rodada: {lidos}"
    assert set(de_tras) <= {item for rodada in lidos for item in rodada}, f"os de trás ficaram sem leitura: {lidos}"
    assert regra.na_lista(marcas.get(primeiro)), f"o primeiro não entrou na lista: {marcas}"


def test_toda_chamada_da_funcao_comum_tem_a_fila_dela_neste_teste():
    no_codigo = {arquivo.relative_to(RAIZ).as_posix(): len(re.findall(r"\brecusas\.recusou\(", arquivo.read_text(encoding="utf-8")))
                 for pasta in ("carga_mapa", "contato", "scripts") for arquivo in sorted((RAIZ / pasta).rglob("*.py"))}
    daqui = collections.Counter()
    for arquivo, chamadas, _ in LUGARES.values():
        daqui[arquivo] += chamadas
    assert {arquivo: n for arquivo, n in no_codigo.items() if n} == dict(daqui), "ponha a fila nova em LUGARES, com o roteiro das três rodadas"
