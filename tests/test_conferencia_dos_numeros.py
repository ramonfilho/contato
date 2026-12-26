"""A segunda leitura só dos números da página escaneada (Decisão 190, 23/12/2026, migração 0046).

Quatro partes. 1- A comparação das duas leituras (contato/conferencia_dos_numeros.py). 2- A imagem sem as bordas. 3- A leitura de imagem com
programas de mentira: a primeira leitura não muda, o giro é o mesmo, a página de dentro do ZIP, o tempo que acaba e a falha. 4- O banco, a
busca e a base de leitura. A prova com as páginas reais das compras 9, 107 e 175 de 2026 é pulada na máquina que não tem os PDFs."""
from __future__ import annotations

import hashlib
import re
import subprocess

import numpy as np
import pytest

from contato import busca_do_piloto, documentos_da_compra
from contato import conferencia_dos_numeros as c
from contato import leitura_de_imagem as li
from contato import numeros_em_duvida as no_banco
from contato.lambdas import EventoInvalido
from contato.numeros_em_duvida import numeros_da_pagina, numeros_em_duvida
from tests.test_documentos_da_compra import CNPJ, PortalDeDocumentos, chave, sem_espera
from tests.test_documentos_diarios_na_nuvem import (BOM, TEM_PROGRAMAS, Programas, Relogio, _real, _zip, con, documento, endereco,  # noqa: F401
                                                    linha_da_fila, linha_do_texto, nada, passa_o_tempo, pedir, portal_de_pdfs, recusados)


def pares(primeira: str, segunda: str) -> list[tuple]:
    return [(d["primeira"], d["segunda"]) for d in c.divergencias(primeira, segunda)]


# ---------- 1- a comparação

def test_o_digito_trocado_vem_com_as_duas_leituras_e_a_posicao_na_primeira():
    primeira = "Elemento da Despesa\n[24905207\nBase Legal: artigo 74 da Lei 14.133/2021"
    d = c.divergencias(primeira, "Elemento da Despesa\n44905207\nBase Legal: artigo 74 da Lei 14.133/2021")
    assert d == [{"primeira": "24905207", "segunda": "44905207", "inicio": 21, "fim": 29, "trecho": None}]
    assert primeira[21:29] == "24905207"


def test_o_numero_que_so_uma_leitura_achou_vem_com_a_outra_nula():
    so_a_segunda = c.divergencias("FULANO DE TAL", "FULANO DE TAL 132/2026")
    assert so_a_segunda == [{"primeira": None, "segunda": "132/2026", "inicio": None, "fim": None, "trecho": "FULANO DE TAL 132/2026"}]
    assert pares("matrícula 1594686 do servidor", "matrícula do servidor") == [("1594686", None)]


def test_o_que_nao_e_divergencia():
    assert pares("CNPJ 45.955.633/0001-91", "CNPJ 45.955 .633/0001-91") == []   # o mesmo número partido por um espaço
    assert pares("CNPJ 45.955 .633/0001-91", "CNPJ 45.955.633/0001-91") == []
    assert pares("a 10 b 20 c 30", "c 30 a 10 b 20") == []                      # as colunas em outra ordem
    assert pares("R$ 1.500,00", "R$ 1.500.00") == []                            # os mesmos algarismos
    assert pares("sem número", "nem aqui") == []


def test_o_numero_repetido_sinaliza_so_a_vez_que_saiu_errada():
    primeira = "Dotação 33904099 da Saúde. Dotação 53904099 da Educação."
    assert pares(primeira, "Dotação 33904099 da Saúde. Dotação 33904099 da Educação.") == [("53904099", "33904099")]
    # quando um lado tem uma vez a mais, sobra a de vizinhança que o outro não tem
    d = c.divergencias("prazo de 30 dias. multa de 30 por cento", "multa de 30 por cento")
    assert [(x["primeira"], x["inicio"]) for x in d] == [("30", 9)]


# ---------- 2- a imagem sem as bordas

def test_apagar_bordas_tira_a_linha_comprida_e_deixa_o_traco_curto():
    folha = np.full((400, 600), 255, dtype=np.uint8)
    folha[100:103, 50:550] = 0      # a borda deitada
    folha[50:350, 200:203] = 0      # a borda em pé
    folha[200:230, 210:214] = 0     # o traço de um dígito, de 30 pontos
    saida = c.apagar_bordas(b"P5\n600 400\n255\n" + folha.tobytes())
    lida = np.frombuffer(saida[-600 * 400:], dtype=np.uint8).reshape(400, 600)
    assert (lida[200:230, 210:214] == 0).all() and (lida == 0).sum() == 30 * 4
    with pytest.raises(ValueError):
        c.apagar_bordas(b"P6\n1 1\n255\nabc")


# ---------- 3- a leitura de imagem

class DuasLeituras(Programas):
    """Os programas de mentira com a segunda leitura (a que informa a resolução) devolvendo o texto de `segundas`, por página."""

    def __init__(self, paginas, segundas, **kw):
        super().__init__(paginas, **kw)
        self.segundas = segundas

    def __call__(self, comando):
        feito = super().__call__(comando)
        if comando[0] == "tesseract" and "--dpi" in comando and feito.stdout in self.paginas:
            return subprocess.CompletedProcess(comando, 0, self.segundas[self.paginas.index(feito.stdout)], "")
        return feito


UM, DOIS = BOM.strip() + "\nCódigo 24905207", BOM.strip() + "\nCódigo 33903900"
CERTO = BOM.strip() + "\nCódigo 44905207"


def test_o_texto_guardado_e_o_da_primeira_leitura_com_o_numero_sinalizado_ao_lado(con, pedir):  # noqa: F811
    documento(con, 1, 1, situacao="escaneado")
    programas = DuasLeituras([UM, DOIS], [CERTO, DOIS], giros=[180, 0])
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    texto = linha_do_texto(con, 1)["texto"]
    assert texto == UM + "\f" + DOIS and (r["lidos"], r["paginas_conferidas"], r["numeros_em_duvida"]) == (1, 2, 1)
    assert (programas.leituras(), programas.segundas_leituras()) == (3, 2)   # a página virada: a segunda leitura usa o giro que valeu
    conferencia = numeros_em_duvida(con, [(chave(1), 1)])[(chave(1), 1)]
    n = conferencia["numeros"][0]
    assert (n["pagina"], n["primeira"], n["segunda"]) == (1, "24905207", "44905207") and texto[n["inicio"]:n["fim"]] == "24905207"
    assert [texto[p["inicio"]:p["fim"]] for p in conferencia["paginas_conferidas"]] == [UM, DOIS]


def test_a_segunda_leitura_informa_a_resolucao_e_so_comeca_depois_da_primeira_do_arquivo_inteiro(con, pedir):  # noqa: F811
    documento(con, 1, 1, situacao="escaneado")
    programas = DuasLeituras([UM, DOIS], [UM, DOIS])
    li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    leituras = [cmd for cmd in programas.comandos if cmd[0] == "tesseract"]
    assert ["--dpi" in cmd for cmd in leituras] == [False, False, True, True] and leituras[2][-1] == "300"
    assert [cmd[2] for cmd in programas.comandos if cmd[0] == "pdftoppm"] == ["150", "150", "300", "300"]


def test_o_tempo_que_acaba_na_segunda_leitura_nao_perde_o_texto(tmp_path):
    chamadas = iter([None, li.TempoAcabou("fim")])

    def vigia():
        erro = next(chamadas)
        if erro:
            raise erro
    programas = DuasLeituras([UM, DOIS, UM], [CERTO, DOIS, CERTO])
    paginas = [li.PaginaDeImagem(n, tmp_path / "a.pdf", n, 0) for n in (1, 2, 3)]
    r = li.conferir_numeros("\f".join([UM, DOIS, UM]), paginas, tmp_path, programas, vigia)
    assert [p["pagina"] for p in r["paginas_conferidas"]] == [1] and len(r["numeros"]) == 1 and r["paginas_sem_conferencia"] == []
    assert [(p["pagina"], p["tentativas"]) for p in r["paginas_pendentes"]] == [(2, 0), (3, 0)]
    assert not list(tmp_path.glob("*.pgm"))


def test_a_segunda_leitura_que_falha_deixa_a_pagina_pendente_com_uma_tentativa(tmp_path):
    def demora(comando):
        raise subprocess.TimeoutExpired(comando, 300)
    pagina = [li.PaginaDeImagem(1, tmp_path / "a.pdf", 1, 0)]
    r = li.conferir_numeros(UM, pagina, tmp_path, demora, nada)
    assert r == {"arquivo_sha256": "", "paginas_conferidas": [], "paginas_sem_conferencia": [], "numeros": [],
                 "paginas_pendentes": [{"pagina": 1, "no_pdf": 1, "giro": 0, "dentro": [], "tentativas": 1}]}
    # a última página do texto cortado no teto não volta: a segunda leitura acharia nela os números que o corte tirou
    r = li.conferir_numeros(UM, pagina, tmp_path, DuasLeituras([UM], [CERTO]), nada, cortado=True)
    assert (r["paginas_sem_conferencia"], r["paginas_pendentes"]) == ([1], [])


def test_a_falha_na_comparacao_nao_derruba_o_texto(con, pedir, monkeypatch):  # noqa: F811
    documento(con, 1, 1, situacao="escaneado")
    monkeypatch.setattr(c, "divergencias", lambda *a: 1 / 0)
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    guardada = numeros_em_duvida(con, [(chave(1), 1)])[(chave(1), 1)]
    assert (r["lidos"], r["falhas"]) == (1, 0) and guardada["paginas_conferidas"] == [] and guardada["paginas_pendentes"][0]["tentativas"] == 1


def test_a_folha_grande_demais_nao_e_conferida(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "MAXIMO_DE_PONTOS", 3)
    assert li.segunda_leitura(li.PaginaDeImagem(1, tmp_path / "a.pdf", 1, 0), tmp_path, Programas([UM])) is None


def test_no_zip_a_pagina_conta_no_texto_juntado_e_a_imagem_sai_do_pdf_de_dentro(tmp_path):
    corpo = _zip(**{"a.pdf": b"%PDF-1.4 a", "b.pdf": b"%PDF-1.4 b"})
    lida = li.texto_do_arquivo(corpo, tmp_path, Programas([UM, DOIS]), 100, nada)
    assert [(p.pagina, p.no_pdf, p.pdf.parent.name) for p in lida.de_imagem] == [(1, 1, "z0"), (2, 2, "z0"), (3, 1, "z1"), (4, 2, "z1")]
    assert all(p.pdf.exists() for p in lida.de_imagem)


def test_o_pdf_digital_nao_tem_segunda_leitura(con, pedir):  # noqa: F811
    documento(con, 1, 1, situacao="escaneado")
    programas = Programas([BOM], pdftotext=[BOM])
    li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert programas.segundas_leituras() == 0 and numeros_em_duvida(con, [(chave(1), 1)]) == {}


# ---------- 3.1- a retomada nas noites seguintes

class Noite:
    """Uma noite com o relógio de mentira: cada leitura do tesseract leva um minuto."""

    def __init__(self, programas):
        self.programas, self.agora = programas, 0.0

    def roda(self, comando):
        self.agora += 60 if comando[0] == "tesseract" else 0
        return self.programas(comando)

    def rodar(self, pedir, portal, tempo_s=3300.0):  # noqa: F811
        return li.rodar(pedir, buscar=portal, roda=self.roda, dormir=sem_espera, relogio=lambda: self.agora, tempo_s=tempo_s, dono="teste")


def guardada_de(con, n=1):  # noqa: F811
    return numeros_em_duvida(con, [(chave(n), 1)])[(chave(n), 1)]


def noite_curta(con, pedir, portal, paginas, segundas):  # noqa: F811
    """A primeira noite acaba depois da primeira leitura de tudo e da segunda leitura de uma página."""
    documento(con, 1, 1, situacao="escaneado")
    return Noite(DuasLeituras(paginas, segundas)).rodar(pedir, portal, tempo_s=60.0 * len(paginas) + 60)


def test_a_pagina_que_ficou_sem_a_segunda_leitura_e_conferida_na_noite_seguinte(con, pedir):  # noqa: F811
    portal, paginas, segundas = portal_de_pdfs(1, 1), [DOIS, UM, UM.replace("24905207", "24905208")], [DOIS, CERTO, CERTO]
    noite_curta(con, pedir, portal, paginas, segundas)
    antes = linha_do_texto(con, 1)["texto"]
    assert len(guardada_de(con)["paginas_conferidas"]) == 1
    segunda = DuasLeituras(paginas, segundas)
    r = Noite(segunda).rodar(pedir, portal)
    depois = guardada_de(con)
    assert (segunda.leituras(), segunda.segundas_leituras(), r["retomadas"]) == (0, 2, 2)   # a primeira leitura não se repete
    assert [p["pagina"] for p in depois["paginas_conferidas"]] == [1, 2, 3] and depois["paginas_pendentes"] == []
    assert linha_do_texto(con, 1)["texto"] == antes
    assert [(n["pagina"], antes[n["inicio"]:n["fim"]], n["segunda"]) for n in depois["numeros"]] == [(2, "24905207", "44905207"), (3, "24905208", "44905207")]
    portal.urls.clear()                                       # na terceira noite não há o que retomar, e nada é baixado
    assert Noite(segunda).rodar(pedir, portal)["pedidos"] == 0 and portal.arquivos_pedidos() == []


def test_a_retomada_que_nao_cabe_na_noite_continua_na_outra(con, pedir, monkeypatch):  # noqa: F811
    monkeypatch.setattr(li, "MARGEM_DO_ARQUIVO_S", 0.0)
    portal, paginas = portal_de_pdfs(1, 1), [UM.replace("24905207", str(24905200 + n)) for n in range(5)]
    noite_curta(con, pedir, portal, paginas, [CERTO] * 5)
    pendentes = []
    for _ in range(3):
        pendentes.append([p["pagina"] for p in guardada_de(con)["paginas_pendentes"]])
        Noite(DuasLeituras(paginas, [CERTO] * 5)).rodar(pedir, portal, tempo_s=120.0)
    assert pendentes == [[2, 3, 4, 5], [4, 5], []] and all(p["tentativas"] == 0 for p in guardada_de(con)["paginas_pendentes"])


def test_a_pagina_antiga_nunca_e_retomada(con, pedir):  # noqa: F811
    # o texto de página escaneada de antes da migração 0046 tem a coluna nula: Decisão 186, "Não reler"
    documento(con, 1, 1)
    documentos_da_compra.gravar_texto(con, chave_compra=chave(1), sequencial_documento=1, texto=UM, metodo=li.METODO_OCR)
    portal = portal_de_pdfs(1, 1)
    programas = DuasLeituras([UM], [CERTO])
    r = Noite(programas).rodar(pedir, portal)
    assert (r["pedidos"], programas.comandos, no_banco.pendentes(con)) == (0, [], {"documentos": []})
    assert numeros_em_duvida(con, [(chave(1), 1)]) == {}


def test_a_retomada_acha_a_pagina_dentro_do_zip(con, pedir):  # noqa: F811
    portal = portal_de_pdfs(1, 1)
    portal.corpo(1, 1, _zip(**{"a.pdf": b"%PDF-1.4 a", "b.pdf": b"%PDF-1.4 b"}))
    documento(con, 1, 1, situacao="escaneado")
    primeira = DuasLeituras([UM], [CERTO])
    Noite(primeira).rodar(pedir, portal, tempo_s=180.0)
    assert [(p["pagina"], p["dentro"], p["no_pdf"]) for p in guardada_de(con)["paginas_pendentes"]] == [(2, ["b.pdf"], 1)]
    Noite(DuasLeituras([UM], [CERTO])).rodar(pedir, portal)
    assert guardada_de(con)["paginas_pendentes"] == [] and len(guardada_de(con)["numeros"]) == 2


def test_o_arquivo_trocado_no_portal_encerra_a_retomada_sem_misturar_as_imagens(con, pedir):  # noqa: F811
    noite_curta(con, pedir, portal_de_pdfs(1, 1), [UM, DOIS], [CERTO, DOIS])
    outro = portal_de_pdfs(1, 1)
    outro.corpo(1, 1, b"%PDF-1.4 outro")
    programas = DuasLeituras([UM, DOIS], [CERTO, DOIS])
    Noite(programas).rodar(pedir, outro)
    assert programas.segundas_leituras() == 0 and guardada_de(con)["paginas_sem_conferencia"] == [2]


def test_tres_falhas_encerram_a_retomada_da_pagina(con, pedir):  # noqa: F811
    portal = portal_de_pdfs(1, 1)
    noite_curta(con, pedir, portal, [UM, DOIS], [CERTO, DOIS])

    class Quebrado(DuasLeituras):
        def __call__(self, comando):
            feito = super().__call__(comando)
            return subprocess.CompletedProcess(comando, 1, "", "erro") if "--dpi" in comando else feito
    for tentativas in (1, 2):
        Noite(Quebrado([UM, DOIS], [CERTO, DOIS])).rodar(pedir, portal)
        assert guardada_de(con)["paginas_pendentes"][0]["tentativas"] == tentativas
    Noite(Quebrado([UM, DOIS], [CERTO, DOIS])).rodar(pedir, portal)
    assert (guardada_de(con)["paginas_pendentes"], guardada_de(con)["paginas_sem_conferencia"]) == ([], [2])


def tres_com_pagina_pendente(con, pedir) -> PortalDeDocumentos:  # noqa: F811
    """Três arquivos já lidos, cada um com a página 2 sem a segunda leitura, e o portal que recusa o primeiro."""
    portal = PortalDeDocumentos()
    for n in (1, 2, 3):
        corpo = b"%PDF-1.4 escaneado"
        portal.corpo(n, 1, corpo)
        documento(con, n, 1, situacao="escaneado")
        conferencia = {"arquivo_sha256": hashlib.sha256(corpo).hexdigest(), "paginas_conferidas": [{"pagina": 1, "inicio": 0, "fim": len(DOIS)}], "numeros": [],
                       "paginas_pendentes": [{"pagina": 2, "no_pdf": 2, "giro": 0, "dentro": [], "tentativas": 0}], "paginas_sem_conferencia": []}
        quem = {"chave_compra": chave(n), "sequencial_documento": 1}
        assert pedir("documentos_da_compra.gravar_texto", {**quem, "texto": DOIS + "\f" + UM, "metodo": li.METODO_OCR,
                                                           "conferencia_dos_numeros": conferencia})["gravado"]
        pedir("leitura_de_imagem.concluir", {**quem, "situacao": "lido", "resultado": "texto gravado"})
    portal.corpo(1, 1, b"", 500)
    return portal


def test_o_primeiro_da_retomada_recusado_em_tres_rodadas_vai_para_a_lista_e_os_de_tras_sao_conferidos(con, pedir):  # noqa: F811
    """A retomada tinha o mesmo jeito da fila (conferência de 24/12/2026): parava toda noite no mesmo arquivo."""
    portal = tres_com_pagina_pendente(con, pedir)

    def noite():
        portal.urls.clear()
        return Noite(DuasLeituras([DOIS, UM], [DOIS, CERTO])).rodar(pedir, portal)

    r = noite()
    assert r["parou_por"] == "recusa" and portal.urls == [endereco(1)] and recusados(pedir) == []
    assert (linha_da_fila(con, 1)["situacao"], linha_da_fila(con, 1)["resultado"]) == ("lido", "texto gravado")
    passa_o_tempo(con)
    r = noite()
    assert portal.urls == [endereco(2), endereco(3), endereco(1)] and (r["parou_por"], r["retomadas"]) == ("fila_vazia", 2)
    assert list(r["entraram_na_lista"]) == [f"{chave(1)}#1"] and [guardada_de(con, n)["paginas_pendentes"] for n in (2, 3)] == [[], []]
    assert recusados(pedir) == [(f"{chave(1)}#1", "o portal recusou 2 vezes: HTTP 500 ao pedir o arquivo 1 da compra, na segunda leitura dos números")]
    assert guardada_de(con, 1)["paginas_pendentes"][0]["tentativas"] == 0      # a recusa não gasta as três tentativas da página
    passa_o_tempo(con)
    assert noite()["pedidos"] == 0 and portal.urls == []                       # na terceira noite ele descansa
    # com 7 dias ele volta, e o portal entrega: a página é conferida e a marca sai
    passa_o_tempo(con, 7)
    portal.corpo(1, 1, b"%PDF-1.4 escaneado")
    r = noite()
    assert portal.urls == [endereco(1)] and r["retomadas"] == 1 and guardada_de(con, 1)["paginas_pendentes"] == []
    assert linha_da_fila(con, 1)["resultado"] == "texto gravado" and recusados(pedir) == []


def test_a_recusa_no_fim_da_fila_e_outra_no_comeco_da_retomada_param_a_rodada(con, pedir):  # noqa: F811
    portal = tres_com_pagina_pendente(con, pedir)
    documento(con, 4, situacao="escaneado")
    portal.corpo(4, 1, b"", 502)
    noite = Noite(DuasLeituras([DOIS, UM], [DOIS, CERTO]))
    for n in (2, 3):
        portal.corpo(n, 1, b"", 500)
    assert noite.rodar(pedir, portal)["parou_por"] == "recusa" and portal.urls == [endereco(4)]
    passa_o_tempo(con)
    portal.urls.clear()
    assert noite.rodar(pedir, portal)["parou_por"] == "recusa"                 # o 4 está na lista, e o seguinte do mesmo portal também recusou
    assert portal.urls == [endereco(4), endereco(1)]


def test_a_queda_da_rede_por_tres_noites_nao_gasta_as_tentativas_da_pagina(con, pedir):  # noqa: F811
    portal = tres_com_pagina_pendente(con, pedir)
    portal.corpo(1, 1, b"%PDF-1.4 escaneado")

    def sem_rede(url, maximo):
        raise OSError("sem rede")

    for _ in range(4):
        r = Noite(DuasLeituras([DOIS, UM], [DOIS, CERTO])).rodar(pedir, sem_rede)
        assert (r["pedidos"], r["falhas_na_retomada"], r["parou_por"]) == (3, 3, "fila_vazia")
    assert guardada_de(con, 1)["paginas_pendentes"][0]["tentativas"] == 0
    assert Noite(DuasLeituras([DOIS, UM], [DOIS, CERTO])).rodar(pedir, portal)["retomadas"] == 3


def test_completar_so_aceita_pagina_pendente_do_mesmo_texto(con, pedir):  # noqa: F811
    noite_curta(con, pedir, portal_de_pdfs(1, 1), [UM, DOIS], [CERTO, DOIS])
    quem = {"chave_compra": chave(1), "sequencial_documento": 1}
    falta = pedir("leitura_de_imagem.paginas_pendentes", quem)
    nada_novo = {"paginas_conferidas": [], "paginas_sem_conferencia": [], "paginas_que_falharam": [], "numeros": []}
    with pytest.raises(EventoInvalido):
        pedir("leitura_de_imagem.completar_numeros", {**quem, **nada_novo, "md5_do_texto": falta["md5_do_texto"], "paginas_sem_conferencia": [1]})
    antes = guardada_de(con)
    r = pedir("leitura_de_imagem.completar_numeros", {**quem, **nada_novo, "md5_do_texto": "0" * 32, "paginas_sem_conferencia": [2]})
    assert r["gravado"] is False and guardada_de(con) == antes


# ---------- 4- o banco, a busca e a base de leitura

def _conferencia(texto: str, *numeros: dict) -> dict:
    return {"arquivo_sha256": "0" * 64, "paginas_conferidas": [{"pagina": 1, "inicio": 0, "fim": len(texto)}], "paginas_pendentes": [],
            "paginas_sem_conferencia": [], "numeros": list(numeros)}


def _numero(texto: str, primeira: str, segunda: str | None) -> dict:
    i = texto.index(primeira)
    return {"pagina": 1, "primeira": primeira, "segunda": segunda, "inicio": i, "fim": i + len(primeira), "trecho": None}


def test_a_conferencia_fica_com_o_texto_dela(con):  # noqa: F811
    documento(con, 1, 1, situacao="escaneado")
    gravar = lambda texto, **k: documentos_da_compra.gravar_texto(con, chave_compra=chave(1), sequencial_documento=1, texto=texto, **k)  # noqa: E731
    conferencia = _conferencia(UM, _numero(UM, "24905207", "44905207"))
    assert gravar(UM)["gravado"] and numeros_em_duvida(con, [(chave(1), 1)]) == {}
    gravar(UM, conferencia_dos_numeros=conferencia)                      # o mesmo texto de novo, agora conferido
    assert numeros_em_duvida(con, [(chave(1), 1)]) == {(chave(1), 1): conferencia}
    gravar("xyz 123", conferencia_dos_numeros=_conferencia("xyz 123"))   # o texto recusado não troca a conferência do guardado
    assert numeros_em_duvida(con, [(chave(1), 1)]) == {(chave(1), 1): conferencia}
    assert gravar(UM + " " + BOM)["gravado"] and numeros_em_duvida(con, [(chave(1), 1)]) == {}   # o texto novo não herda a do antigo


@pytest.mark.parametrize("estraga", [
    lambda x: x.pop("numeros"), lambda x: x["numeros"][0].update(inicio=0), lambda x: x["numeros"][0].update(primeira=None),
    lambda x: x["paginas_conferidas"][0].update(fim=10**6), lambda x: x.update(numeros=x["numeros"] * 3001),
    lambda x: x.update(paginas_sem_conferencia=[1]), lambda x: x.update(arquivo_sha256="abc"),
    lambda x: x.update(paginas_pendentes=[{"pagina": 2, "no_pdf": 1, "giro": 45, "dentro": [], "tentativas": 0}]),
    lambda x: x["numeros"][0].update(primeira=None, segunda=None, inicio=None, fim=None)])
def test_a_conferencia_fora_do_formato_e_recusada(con, estraga):  # noqa: F811
    documento(con, 1, 1, situacao="escaneado")
    conferencia = _conferencia(UM, _numero(UM, "24905207", "44905207"))
    estraga(conferencia)
    with pytest.raises(documentos_da_compra.EntradaInvalida):
        documentos_da_compra.gravar_texto(con, chave_compra=chave(1), sequencial_documento=1, texto=UM, conferencia_dos_numeros=conferencia)
    assert no_banco.MAXIMO_DE_NUMEROS == c.MAXIMO_DE_NUMEROS


def test_pagina_sem_conferencia_nao_e_pagina_sem_erro():
    conferencia = _conferencia(UM, _numero(UM, "24905207", "44905207"))
    lida = {**conferencia, "numeros": no_banco.com_trecho(conferencia, UM)}
    [n] = numeros_da_pagina(lida, 1)
    assert (n["primeira"], n["segunda"]) == ("24905207", "44905207") and "24905207" in n["trecho"]
    assert numeros_da_pagina(_conferencia(UM), 1) == [] and numeros_da_pagina(conferencia, 2) is None and numeros_da_pagina(None, 1) is None


def test_a_busca_diz_os_numeros_da_pagina_do_trecho_e_quais_estao_nele():
    so_da_segunda = {"pagina": 1, "primeira": None, "segunda": "132/2026", "inicio": None, "fim": None, "trecho": "x"}
    conferencia = _conferencia(UM, _numero(UM, "24905207", "44905207"), so_da_segunda)
    i = UM.index("24905207")
    ler = lambda *a: busca_do_piloto._numeros_em_duvida(conferencia, UM, *a)  # noqa: E731
    volta = " ".join(UM[max(0, i - no_banco.TRECHO):i + 8 + no_banco.TRECHO].split())
    esperado = [{"pagina": 1, "primeira": "24905207", "segunda": "44905207", "trecho": volta, "no_trecho": True},
                {"pagina": 1, "primeira": None, "segunda": "132/2026", "trecho": "x", "no_trecho": False}]
    assert ler(i - 5, i + 20) == {"numeros_em_duvida": esperado, "numeros_em_duvida_fora_do_trecho": []}
    assert [n["no_trecho"] for n in ler(0, 5)["numeros_em_duvida"]] == [False, False]
    fora = ler(len(UM) + 1, len(UM) + 9)   # o trecho achado está em página que ninguém conferiu: os números da página 1 vêm mesmo assim
    assert fora["numeros_em_duvida"] is None and [n["trecho"] for n in fora["numeros_em_duvida_fora_do_trecho"]] == [volta, "x"]
    assert busca_do_piloto._numeros_em_duvida(None, None, 0, 5) == {"numeros_em_duvida": None, "numeros_em_duvida_fora_do_trecho": None}


def test_o_trecho_do_numero_nao_passa_da_pagina_dele():
    texto = "fim da um 7\f8 comeco da dois"
    conferencia = {"paginas_conferidas": [{"pagina": 1, "inicio": 0, "fim": 11}, {"pagina": 2, "inicio": 12, "fim": len(texto)}], "numeros": [
        {"pagina": 1, "primeira": "7", "segunda": None, "inicio": 10, "fim": 11, "trecho": None},
        {"pagina": 2, "primeira": "8", "segunda": "3", "inicio": 12, "fim": 13, "trecho": None}]}
    assert [n["trecho"] for n in no_banco.com_trecho(conferencia, texto)] == ["fim da um 7", "8 comeco da dois"]
    assert no_banco.TRECHO == c.TRECHO


# ---------- a prova com as páginas reais: os códigos que a primeira leitura troca e a coluna que ela perde

REAIS = {9: ["33904099", "33904099"], 175: ["33903900", "44905200"], 107: ["44905207", *(f"{n}/2026" for n in range(132, 141))]}


@pytest.mark.skipif(not (TEM_PROGRAMAS and all(_real(CNPJ, 2026, n, 1).exists() for n in REAIS)), reason="os PDFs ou o tesseract não estão nesta máquina")
@pytest.mark.parametrize("n, certos", REAIS.items())
def test_os_codigos_errados_e_a_coluna_perdida_saem_sinalizados(tmp_path, n, certos):
    giro: dict[str, int] = {}
    pdf = _real(CNPJ, 2026, n, 1)
    texto, _ = li.ocr_da_pagina(pdf, 2, tmp_path, li.roda_de_verdade, giro)
    r = li.conferir_numeros(texto, [li.PaginaDeImagem(1, pdf, 2, giro[texto])], tmp_path, li.roda_de_verdade, nada)
    segundas = [x["segunda"] for x in r["numeros"]]
    assert all(segundas.count(certo) >= certos.count(certo) for certo in certos) and not re.search(r"\b132/2026", texto)


@pytest.mark.skipif(not (TEM_PROGRAMAS and _real(CNPJ, 2026, 175, 1).exists()), reason="o PDF da compra 175/2026 ou o tesseract não estão nesta máquina")
def test_a_retomada_do_pdf_misto_de_verdade_sinaliza_os_codigos_na_noite_seguinte(con, pedir):  # noqa: F811
    # a noite 1 acaba depois da primeira leitura das páginas 2, 3 e 4, e a noite 2 confere as três na imagem certa
    documento(con, 1, 1, situacao="escaneado")
    portal = portal_de_pdfs(1, 1)
    portal.corpo(1, 1, _real(CNPJ, 2026, 175, 1).read_bytes())
    Noite(li.roda_de_verdade).rodar(pedir, portal, tempo_s=180.0)
    assert [p["pagina"] for p in guardada_de(con)["paginas_pendentes"]] == [2, 3, 4]
    Noite(li.roda_de_verdade).rodar(pedir, portal)
    r = guardada_de(con)
    assert r["paginas_pendentes"] == [] and {"33903900", "44905200"} <= {n["segunda"] for n in r["numeros"] if n["pagina"] == 2}
