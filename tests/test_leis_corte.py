"""O corte da lei por parágrafo e inciso e a leitura dos portais oficiais, com páginas de mentira (contato/leis_corte.py e contato/leis_fontes.py, 27/12/2026)."""
import datetime as dt
import json

import pytest

from contato import leis_corte as corte
from contato import leis_fontes as fontes
from contato.leis_fontes import Leitor, Norma

LEI = """CAPÍTULO I
DO BANHEIRO
Art. 1º Esta Lei trata do banheiro. (Artigo com redação dada pela Lei nº 2, de 1º/1/2020)
Art. 2º O evento tem banheiro acessível:
I - em número suficiente;
II - perto do palco: (Inciso acrescido pela Lei nº 3, de 1º/1/2021)
a) na área coberta;
b) na área aberta.
§ 1º O mínimo é de 10%.
§ 2º (VETADO).
Parágrafo único. Vale para todos.
Art. 3º-A (Revogado pela Lei nº 9, de 2/2/2022)
Brasília, 1 de janeiro de 2019.""".splitlines()


def _mapa(dispositivos):
    return {(d.artigo, d.dispositivo): d for d in dispositivos}


def test_cada_paragrafo_inciso_e_alinea_vira_uma_linha_com_o_capitulo_e_a_nota_fora_do_texto():
    d = _mapa(corte.cortar_lei(LEI))
    assert list(d)[:9] == [("1", "caput"), ("2", "caput"), ("2", "I"), ("2", "II"), ("2", "II, a"), ("2", "II, b"), ("2", "§ 1º"), ("2", "§ 2º"), ("2", "parágrafo único")]
    assert (d[("1", "caput")].texto, d[("1", "caput")].nota) == ("Esta Lei trata do banheiro.", "Artigo com redação dada pela Lei nº 2, de 1º/1/2020")
    assert d[("2", "II")].texto == "perto do palco:" and d[("2", "II, a")].rotulo == "a)" and d[("2", "I")].parte == "CAPÍTULO I - DO BANHEIRO"
    assert d[("2", "§ 2º")].situacao == "vetado" and not d[("2", "§ 2º")].em_vigor


def test_o_traco_depois_do_ordinal_nao_vira_letra_do_paragrafo():
    feitos = corte.dispositivos_do_artigo("5", ["Art. 5º O caput.", "§ 1º - A empresa paga.", "§ 1º-A O outro."])
    assert [(d.dispositivo, d.texto) for d in feitos] == [("caput", "O caput."), ("§ 1º", "A empresa paga."), ("§ 1º-A", "O outro.")]


def test_o_anexo_entra_e_a_assinatura_e_o_rodape_nao():
    linhas = ["Art. 1º Um.", "Art. 2º Dois.", "FULANO DE TAL", "Diretor-Presidente", "ANEXO I", "Rótulo do produto", "Lote", "Este texto não substitui a Publicação Oficial."]
    assert [(d.artigo, d.texto) for d in corte.cortar_lei(linhas)] == [("1", "Um."), ("2", "Dois."), ("Anexo I", "Rótulo do produto\nLote")]


def test_a_norma_de_itens_guarda_o_titulo_de_cima_e_nao_confunde_numero_de_tabela_com_item():
    linhas = ["24.1 Objetivo", "24.2 Instalações sanitárias", "24.2.1 Há um banheiro:", "a) limpo;", "b) com água.", "50 pessoas usam cada um.", "24.2.2 Há papel.", "Glossário", "Banheiro: o lugar.", "ANEXO I - TRABALHO EXTERNO", "1. Vale o anexo."]
    d = _mapa(corte.cortar_itens(linhas))
    assert d[("24.2.1", "b")].texto == "com água.\n50 pessoas usam cada um." and d[("24.2.2", "caput")].parte == "24.2 Instalações sanitárias"
    assert d[("Glossário", "texto")].texto == "Banheiro: o lugar." and d[("Anexo I, 1", "caput")].texto == "Vale o anexo."


def test_a_impressao_digital_so_ignora_o_espaco_e_a_quebra_de_linha():
    assert corte.impressao("a  lei\n vale") == corte.impressao("a lei vale") != corte.impressao("a lei, vale")
    comprido = "x" * 60_000 + " (" * 3000 + "fim)"         # o parêntese que nunca fecha não pode travar o corte
    assert corte.separa_nota(comprido) == (comprido, None)


def _no(tipo, sufixo, nome, texto, filhos=(), antigas=()):
    versao = {"name": nome, "text": texto, "legislationDate": "2025-01-01"}
    return {"legislationIdentifier": f"urn!{sufixo}", "@id": f"https://normas.leg.br/?urn=x!{sufixo}", "legislationType": {"@id": f"x:tipo.dispositivo:{tipo}"},
            "workExample": [*antigas, versao] if antigas else versao, "hasPart": list(filhos)}


ANTIGA = {"name": "I –", "text": "o texto velho;", "legislationDate": "2021-01-01", "legislationLegalForce": "NotInForce", "temporalCoverage": "2021-01-01/2024-12-31"}
JSON = {"@id": "https://normas.leg.br/?urn=x", "legislationIdentifier": "urn:lex:br:federal:lei:2021-01-01;77", "abstract": "Trata do teste.",
        "encoding": [{"version": "Current", "contentUrl": f"https://normas.leg.br/api/binario/{x}/texto"} for x in ("abc", "retificacao")],
        "hasPart": [_no("artigo", "art1", "Art. 1º", None, [_no("caput", "art1_cpt", None, 'A regra é <span xlink:href="urn:x">pré-qualificada</span>:', [_no("inciso", "art1_cpt_inc1", "I –", "o texto novo;", antigas=[ANTIGA])])])]}
PAGINA = "<p>Art. 1º A regra é préqualificada:</p><p>I - o texto novo;</p><p><strike>II - riscado</strike></p><p>Art. 2º Só a página tem este.</p>"


def _leitor(paginas, robots="", pedidos=None):
    def abre(endereco):
        if pedidos is not None:
            pedidos.append(endereco)
        if endereco.endswith("/robots.txt"):
            return (200, endereco, robots.encode()) if isinstance(robots, str) else (robots, endereco, b"")
        corpo = next((v for k, v in paginas.items() if k in endereco), None)
        return (404, endereco, b"") if corpo is None else (corpo, endereco, b"") if isinstance(corpo, int) else (200, endereco, corpo.encode())
    return Leitor(abre=abre, dorme=lambda s: None)


def test_o_texto_compilado_vale_e_a_arvore_da_a_pontuacao_o_endereco_e_a_redacao_que_saiu():
    lida = fontes.ler(Norma("lei", 77, 2021), _leitor({"/api/public/normas": json.dumps(JSON), "/api/public/binario/abc": PAGINA, "/api/public/binario/retificacao": "<p>Art. 1º Onde se lê x, leia-se y.</p>"}))
    d = [(x.artigo, x.dispositivo, x.texto, x.situacao, x.saiu_em) for x in lida.dispositivos]
    assert d == [("1", "caput", "A regra é pré-qualificada:", "em_vigor", None), ("1", "I", "o texto novo;", "em_vigor", None),
                 ("2", "caput", "Só a página tem este.", "em_vigor", None), ("1", "I", "o texto velho;", "alterado", "2024-12-31")]
    assert lida.dispositivos[1].endereco.endswith("art1_cpt_inc1") and lida.ementa == "Trata do teste." and lida.em_vigor


def test_a_norma_trocada_ou_so_com_o_texto_original_nao_entra():
    outra = {**JSON, "legislationIdentifier": "urn:lex:br:federal:lei:2021-01-01;78"}
    with pytest.raises(fontes.SemTextoDeHoje, match="outra norma"):
        fontes.ler(Norma("lei", 77, 2021), _leitor({"/api/public/normas": json.dumps(outra)}))
    so_original = {**JSON, "hasPart": [], "encoding": [{"version": "Original", "contentUrl": "https://x"}]}
    with pytest.raises(fontes.SemTextoDeHoje, match="publicação original"):
        fontes.ler(Norma("lei", 77, 2021), _leitor({"/api/public/normas": json.dumps(so_original)}))


def test_o_robots_txt_manda_e_a_primeira_recusa_fecha_o_portal():
    regra = fontes.RegraDoPortal("User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nCrawl-delay: 5\nDisallow: /privado/\nDisallow: /*.zip$\nAllow: /privado/lei\n")
    assert [regra.deixa(f"https://x.br{c}") for c in ("/lei", "/privado/a", "/privado/lei/1", "/b/a.zip", "/b/a.zip?x")] == [True, False, True, False, True] and regra.pausa == 5
    assert not fontes.RegraDoPortal("User-agent: leitor-de-normas\nDisallow: /").deixa("https://x.br/")
    pedidos: list[str] = []
    leitor = _leitor({"/lei": "texto", "/nega": 403}, "User-agent: *\nDisallow: /fechado", pedidos)
    with pytest.raises(fontes.PortalRecusou, match="fecha esta página"):
        leitor.le("https://x.br/fechado/1")
    assert leitor.le("https://x.br/lei").texto == "texto"
    for endereco in ("https://x.br/nega", "https://x.br/lei"):
        with pytest.raises(fontes.PortalRecusou):
            leitor.le(endereco)
    assert pedidos == ["https://x.br/robots.txt", "https://x.br/lei", "https://x.br/nega"]
    leitor.reabre("x.br")
    assert leitor.le("https://x.br/lei").codigo == 200
    with pytest.raises(fontes.PortalRecusou, match="respondeu 500"):
        _leitor({"/lei": "texto"}, 500).le("https://y.br/lei")


def test_a_nr_que_ainda_vai_valer_nao_passa_pela_que_vale():
    pagina = ('<a href="https://gov.br/nr-10-2019.pdf">NR-10 - ELETRICIDADE</a> (Portaria nº 915 - Vigente até 31/05/2027)'
              '<a href="https://gov.br/nr-10-2026.pdf">NR 10 - ELETRICIDADE</a> (Portaria nº 737 - Vigência em 01/06/2027)')
    assert fontes.pdf_da_nr(pagina, 10, dt.date(2026, 12, 27)).endswith("2019.pdf")
    assert fontes.pdf_da_nr(pagina, 10, dt.date(2027, 6, 1)).endswith("2026.pdf")
    with pytest.raises(fontes.SemTextoDeHoje):
        fontes.pdf_da_nr(pagina, 12, dt.date(2026, 12, 27))


def test_a_resolucao_revogada_entra_fora_de_vigor_e_a_lei_de_minas_le_o_traco():
    anvisa = "<p>RDC Nº 34, DE 11 DE JUNHO DE 2010</p><p>(Revogada pela RDC nº 99)</p><p>Dispõe sobre o sangue.</p><p>Art. 1º Fica aprovado.</p>"
    lida = fontes.ler(Norma("resolucao_anvisa", 34, 2010, portal="anvisa"), _leitor({"numeroAto=00000034": anvisa}))
    assert not lida.em_vigor and [d.situacao for d in lida.dispositivos] == ["revogado"] and lida.ementa == "Dispõe sobre o sangue."
    minas = "<p>LEI Nº 14.130, de 19/12/2001</p><p>Dispõe sobre a prevenção contra incêndio.</p><p>O Povo do Estado</p><p>Art. 1º - A prevenção é feita.</p><p>Art. 2º - O resto.</p>"
    lida = fontes.ler(Norma("lei", 14130, 2001, "estadual", "Minas Gerais", "assembleia"), _leitor({"/LEI/14130/2001": minas}))
    assert [(d.artigo, d.rotulo, d.texto) for d in lida.dispositivos] == [("1", "Art. 1º -", "A prevenção é feita."), ("2", "Art. 2º -", "O resto.")]
