"""A atualização diária, na nuvem, dos documentos e do texto das compras novas (19/12/2026, migração 0023).

Sete partes. 1- A guarda do texto no banco: o texto ruim nunca entra nem apaga o bom, e a medida fica na linha do texto. 2- A carga
das medidas que o Mac mediu (scripts/carga_das_medidas_do_texto.py). 3- O leitor da função (a pdfminer) mandando o método, recusando o
"(cid:N)" e chamando o passo depois do texto. 4- A leitura de imagem (contato/leitura_de_imagem.py) com programas de mentira: o giro
da página, o caminho do PDF, o ZIP, o .doc, o .rar, a rodada, a recusa, o tempo e a chave desligada. 5- O Terraform e a imagem. 6- A
prova de ponta a ponta com um PDF escaneado de verdade de Contagem e o tesseract do Mac, pulada na máquina que não tem a pasta ou os
programas. 7- Os .doc e os .rar de verdade de Contagem comparados com o texto que o Mac tirou, pulada do mesmo jeito.

O banco é o Postgres de teste e a função do banco é a de verdade (compras_banco.executar). Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import collections
import hashlib
import importlib.util
import io
import json
import re
import shutil
import signal
import subprocess
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest

from contato import db, depois_do_texto_novo, documentos_da_compra, fila_da_leitura_de_imagem
from contato import documentos_da_compra_leitor as leitor
from contato import leitura_de_imagem as li
from contato import partes_do_documento_da_compra as partes
from contato import partes_no_banco
from contato import qualidade_do_texto as q
from contato.lambdas import EventoInvalido, compras_banco
from tests.pdf_apoio import pdf_de_teste
from tests.test_compras_leitor import CLIENTE, SEM_LIMITE
from tests.test_documentos_da_compra import CNPJ, PortalDeDocumentos, arquivo, chave, compra, sem_espera
from tests import documentos_de_mentira as mentira
from tests.test_qualidade_do_texto import CID, DE_PONTA_CABECA, TYPE3
from tests.test_referencia_ao_plano import _zip, pdf_de_paginas

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
PASTA_REAL = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18"

@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


@pytest.fixture
def pedir(con):
    """A função do banco de verdade, com o pedido e a resposta passando por JSON como na Lambda."""
    def _pedir(op: str, argumentos: dict):
        return json.loads(json.dumps(compras_banco.executar(con, op, json.loads(json.dumps(argumentos)))))
    return _pedir


class TempoSemEspera:
    """O módulo time visto pelos dois leitores, sem o sleep. Trocar o time.sleep do próprio módulo time quebrava a prova com os
    programas de verdade: o subprocess chama o time.sleep enquanto espera o programa que já fechou a saída terminar."""

    def __init__(self, proibido) -> None:
        self.sleep = proibido

    def __getattr__(self, nome: str):
        return getattr(time, nome)


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet ou esperar relógio")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)
    monkeypatch.setattr(leitor, "time", TempoSemEspera(proibido))
    monkeypatch.setattr(li, "time", TempoSemEspera(proibido))


BOM = "O prazo de entrega da proposta para a compra de material de limpeza é de cinco dias com o aviso da prefeitura. " * 5


def documento(con, n: int, *sequenciais: int, situacao: str = "nao_citou") -> None:
    """A compra n já lida pela função dos leitores, com os arquivos dados (o 1 quando nenhum é dado) na situação dada."""
    compra(con, n)
    documentos_da_compra.gravar(con, chave_compra=chave(n), atualizada_no_portal_em="2026-12-01T10:00:00",
                                arquivos_na_lista=len(sequenciais or (1,)), completa=True,
                                arquivos=[{"sequencial_documento": seq, "tipo_id": 2, "tipo_nome": "Edital", "titulo": f"arquivo{seq}.pdf",
                                           "situacao": situacao} for seq in sequenciais or (1,)])


def texto_antigo(con, n: int, seq: int, texto: str) -> None:
    """O texto como a carga do Mac de 19/12/2026 deixou no banco: sem medida nem método."""
    with db.escrever(con):
        con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, truncado, gravado_em) "
                    "VALUES (%s, %s, %s, %s, FALSE, '2026-12-19T10:00:00-03:00')", (chave(n), seq, texto, len(texto)))


def linha_do_texto(con, n: int, seq: int = 1):
    return con.execute("SELECT * FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                       (chave(n), seq)).fetchone()


def linha_da_fila(con, n: int, seq: int = 1):
    return con.execute("SELECT * FROM leitura_de_imagem_do_documento WHERE chave_compra = %s AND sequencial_documento = %s",
                       (chave(n), seq)).fetchone()


def gravar(con, n: int, texto: str, metodo: str | None = None, seq: int = 1) -> dict:
    return documentos_da_compra.gravar_texto(con, chave_compra=chave(n), sequencial_documento=seq, texto=texto, metodo=metodo)


# ---------------------------------------------------------------------------------------------------------
# 1- A guarda do texto no banco

def test_o_texto_bom_entra_com_o_metodo_e_a_medida_na_propria_linha(con):
    documento(con, 1)
    r = gravar(con, 1, BOM, "pdfminer")
    assert r["gravado"] is True and r["bom"] is True and r["motivo"] is None and r["na_fila"] is False
    linha, nota = linha_do_texto(con, 1), q.nota(BOM)
    assert linha["metodo"] == "pdfminer" and linha["medido_em"] is not None
    assert (linha["legibilidade"], linha["lixo"], linha["paginas"], linha["paginas_ruins"], linha["ilegivel"], linha["fonte_quebrada"]) == \
        pytest.approx((nota.legibilidade, nota.lixo, nota.paginas, nota.paginas_ruins, False, False))


@pytest.mark.parametrize("texto, motivo", [(CID, "fonte_quebrada"), (TYPE3, "fonte_quebrada"), (DE_PONTA_CABECA, "ilegivel")])
def test_o_texto_ruim_nao_entra_e_poe_o_arquivo_na_fila_sem_voltar_para_o_leitor(con, texto, motivo):
    documento(con, 1)
    r = gravar(con, 1, texto, "pdfminer")
    assert r["gravado"] is False and r["bom"] is False and r["motivo"] == motivo and r["na_fila"] is True
    assert linha_do_texto(con, 1) is None
    f = linha_da_fila(con, 1)
    assert (f["motivo"], f["situacao"], f["tentativas"]) == (motivo, "esperando", 0)
    # o arquivo da fila conta como lido para o leitor: a compra não volta e o arquivo não é baixado de novo pela pdfminer
    assert documentos_da_compra.pendentes(con, 50)["total_pendentes"] == 0
    # repetir não duplica a fila
    gravar(con, 1, texto, "pdfminer")
    assert con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento").fetchone()["n"] == 1


def test_o_texto_ruim_ou_pior_nunca_apaga_o_texto_bom(con):
    documento(con, 1)
    assert gravar(con, 1, BOM, "pdftotext")["gravado"] is True
    for pior in (CID, TYPE3, DE_PONTA_CABECA, BOM[:200]):
        r = gravar(con, 1, pior, "pdfminer")
        assert r["gravado"] is False and r["na_fila"] is False, r["motivo_da_guarda"]
    assert "novo menor" in gravar(con, 1, BOM[:200], "pdfminer")["motivo_da_guarda"]
    assert linha_do_texto(con, 1)["texto"] == BOM and linha_do_texto(con, 1)["metodo"] == "pdftotext"
    assert linha_da_fila(con, 1) is None
    # o texto maior e tão legível entra, com o método dele
    maior = BOM + " A nota fiscal acompanha a entrega e o pagamento sai em trinta dias."
    assert gravar(con, 1, maior, "tesseract_por_0_90_180_270")["gravado"] is True
    assert linha_do_texto(con, 1)["metodo"] == "tesseract_por_0_90_180_270"


def test_o_mesmo_texto_de_novo_nao_regrava_e_guarda_o_metodo(con):
    documento(con, 1)
    texto_antigo(con, 1, 1, BOM)
    r = gravar(con, 1, BOM, "pdftotext")
    assert r["gravado"] is False and "igual" in r["motivo_da_guarda"]
    linha = linha_do_texto(con, 1)
    assert linha["gravado_em"] == "2026-12-19T10:00:00-03:00" and linha["metodo"] == "pdftotext" and linha["medido_em"] is not None
    gravar(con, 1, BOM)   # sem método: o que estava fica
    assert linha_do_texto(con, 1)["metodo"] == "pdftotext"


def test_o_texto_cortado_por_quem_leu_fica_registrado_como_truncado(con, pedir):
    # 20/12/2026: a leitura de imagem corta o texto no teto antes de mandar, e a linha gravava truncado falso, sem rastro do corte
    documento(con, 1, 1, 2)
    r = pedir("documentos_da_compra.gravar_texto", {"chave_compra": chave(1), "sequencial_documento": 1, "texto": BOM,
                                                    "metodo": li.METODO_ZIP, "cortado_na_leitura": True})
    assert (r["gravado"], r["truncado"], r["caracteres"]) == (True, True, len(BOM))
    assert (linha_do_texto(con, 1)["truncado"], linha_do_texto(con, 1)["caracteres"]) == (True, len(BOM))
    gravar(con, 1, BOM, seq=2)   # sem o aviso, o texto que cabe no teto não é truncado
    assert linha_do_texto(con, 1, 2)["truncado"] is False
    assert pedir("documentos_da_compra.contar", {})["textos_truncados"] == 1
    # o mesmo texto de novo, agora com o aviso: a linha que já existe passa a truncado, sem regravar o texto
    gravado_em = linha_do_texto(con, 1, 2)["gravado_em"]
    r = pedir("documentos_da_compra.gravar_texto", {"chave_compra": chave(1), "sequencial_documento": 2, "texto": BOM,
                                                    "cortado_na_leitura": True})
    assert (r["gravado"], r["truncado"]) == (False, True)
    assert (linha_do_texto(con, 1, 2)["truncado"], linha_do_texto(con, 1, 2)["gravado_em"]) == (True, gravado_em)
    assert pedir("documentos_da_compra.contar", {})["textos_truncados"] == 2


def test_o_texto_antigo_de_fonte_quebrada_e_medido_vai_para_a_fila_e_sai_pelo_ocr(con):
    documento(con, 1)
    documento(con, 2)
    texto_antigo(con, 1, 1, TYPE3)   # o pdftotext da fonte Type 3 que subiu do Mac antes da guarda (compra 156/2026)
    texto_antigo(con, 2, 1, BOM)
    m = documentos_da_compra.medir_textos(con)
    assert (m["medidos"], m["ruins"], m["enfileirados"], m["faltam"]) == (2, 1, 1, 0)
    assert linha_do_texto(con, 1)["fonte_quebrada"] is True and linha_do_texto(con, 1)["metodo"] is None
    assert linha_do_texto(con, 2)["fonte_quebrada"] is False and linha_do_texto(con, 2)["ilegivel"] is False
    assert linha_da_fila(con, 1)["motivo"] == "fonte_quebrada" and linha_da_fila(con, 2) is None
    assert documentos_da_compra.medir_textos(con)["medidos"] == 0   # repetir não refaz
    # o OCR, menor que o lixo, entra no lugar dele e tira o arquivo da fila
    r = gravar(con, 1, BOM, li.METODO_OCR)
    assert r["gravado"] is True and "não era bom" in r["motivo_da_guarda"]
    f = linha_da_fila(con, 1)
    assert (f["situacao"], f["metodo"]) == ("lido", li.METODO_OCR)


def test_o_escaneado_entra_na_fila_e_so_o_texto_de_outro_metodo_o_tira_dela(con):
    documento(con, 1, situacao="escaneado")
    documento(con, 1, situacao="escaneado")   # a releitura do mesmo arquivo não duplica a fila
    assert linha_da_fila(con, 1)["motivo"] == "escaneado"
    assert con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento").fetchone()["n"] == 1
    capa = "Prefeitura de Contagem. Edital do pregão eletrônico para a compra de material."
    assert gravar(con, 1, capa, "pdfminer")["gravado"] is True   # a capa digitada de um PDF escaneado
    assert linha_da_fila(con, 1)["situacao"] == "esperando"   # a pdfminer leu só a capa: o OCR continua devendo o resto
    assert gravar(con, 1, BOM * 3, li.METODO_OCR)["gravado"] is True
    assert linha_da_fila(con, 1)["situacao"] == "lido"


def test_a_medida_em_lote_para_no_teto_de_caracteres_e_continua_na_chamada_seguinte(con, monkeypatch):
    for n in (1, 2, 3):
        documento(con, n)
        texto_antigo(con, n, 1, BOM)
    monkeypatch.setattr(documentos_da_compra, "CARACTERES_POR_MEDIDA", len(BOM) + 10)
    assert [documentos_da_compra.medir_textos(con)["faltam"] for _ in range(4)] == [2, 1, 0, 0]


@pytest.mark.parametrize("op, argumentos", [
    ("documentos_da_compra.gravar_texto", {"chave_compra": "x", "sequencial_documento": 1, "texto": "abc", "metodo": "PDF Miner"}),
    ("documentos_da_compra.gravar_texto", {"chave_compra": "x", "sequencial_documento": 1, "texto": "abc", "cortado_na_leitura": 1}),
    ("documentos_da_compra.gravar_texto", {"chave_compra": "x", "sequencial_documento": 1, "texto": "abc", "outro": 1}),
    ("documentos_da_compra.medir_textos", {"limite": 0}),
    ("documentos_da_compra.medir_textos", {"limite": 201}),
    ("documentos_da_compra.medir_textos", {"outro": 1}),
    ("documentos_da_compra.gravar_medidas", {"medidas": []}),
    ("documentos_da_compra.gravar_medidas", {"medidas": [{"chave_compra": "x", "sequencial_documento": 1, "md5": "x" * 32}]}),
    ("documentos_da_compra.gravar_medidas", {"medidas": [], "outro": 1}),
    ("leitura_de_imagem.pendentes", {"limite": 0}),
    ("leitura_de_imagem.concluir", {"chave_compra": "x", "sequencial_documento": 1, "situacao": "esperando"}),
    ("leitura_de_imagem.concluir", {"chave_compra": "x", "sequencial_documento": 1, "situacao": "lido"}),   # fora da fila
    ("leitura_de_imagem.concluir", {"chave_compra": "x", "sequencial_documento": 1, "situacao": "lido", "outro": 1}),
    ("leitura_de_imagem.contar", {"limite": 1}),
    ("leitura_de_imagem.saidas", {"limite": 0}),
    ("leitura_de_imagem.saidas", {"limite": 501}),
    ("leitura_de_imagem.saidas", {"desde": "ontem"}),
    ("leitura_de_imagem.saidas", {"desde": 20261220}),
    ("leitura_de_imagem.saidas", {"outro": 1}),
])
def test_as_operacoes_novas_recusam_pedido_fora_da_regra(con, op, argumentos):
    assert op in compras_banco.OPERACOES
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, op, argumentos)


def test_a_fila_tenta_de_novo_o_que_falhou_depois_de_um_dia_e_desiste_na_terceira(con, pedir):
    documento(con, 1, situacao="escaneado")
    alvo = {"chave_compra": chave(1), "sequencial_documento": 1}
    assert [d["chave_compra"] for d in pedir("leitura_de_imagem.pendentes", {})["documentos"]] == [chave(1)]
    for tentativa in (1, 2, 3):
        r = pedir("leitura_de_imagem.concluir", {**alvo, "situacao": "falhou", "resultado": "HTTP 500"})
        assert r["tentativas"] == tentativa
        assert pedir("leitura_de_imagem.pendentes", {})["total_pendentes"] == 0   # espera um dia
        with db.escrever(con):
            con.execute("UPDATE leitura_de_imagem_do_documento SET tentada_em = '2026-01-01T00:00:00-03:00'")
        assert pedir("leitura_de_imagem.pendentes", {})["total_pendentes"] == (1 if tentativa < 3 else 0)
    c = pedir("leitura_de_imagem.contar", {})
    assert c["por_situacao"] == {"falhou": 1} and c["por_motivo"] == {"escaneado": 1}


def test_a_migracao_poe_na_fila_os_escaneados_sem_texto_que_ja_estavam_no_banco(novo_banco_url, tmp_path):
    pasta = tmp_path / "migracoes"
    pasta.mkdir()
    for sql in sorted(compras_banco.PASTA.glob("*.sql")):
        if sql.name < "0023":
            shutil.copy2(sql, pasta / sql.name)
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=pasta)
    try:
        agora = db.agora_iso()
        with db.escrever(conexao):
            for n, situacao in ((1, "escaneado"), (2, "escaneado"), (3, "grande_demais"), (4, "nao_citou")):
                conexao.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, "
                                "modalidade_nome, objeto, lido_em, atualizado_em) VALUES (%s, %s, 2026, %s, 'Pregão', 'X', %s, %s)",
                                (chave(n), CNPJ, f"{n}/2026", agora, agora))
                conexao.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) "
                                "VALUES (%s, 1, %s, 'nao_citou')", (chave(n), agora))
                conexao.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, situacao, lido_em) "
                                "VALUES (%s, 1, %s, %s)", (chave(n), situacao, agora))
            conexao.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) "
                            "VALUES (%s, 1, 'texto do OCR do Mac', 19, %s)", (chave(2), agora))
        assert db.migrar(conexao, compras_banco.PASTA)[0] == 23  # as migrações seguintes da pasta entram junto
        fila_nova = conexao.execute("SELECT chave_compra, motivo, situacao FROM leitura_de_imagem_do_documento ORDER BY 1").fetchall()
        assert [(l["chave_compra"], l["motivo"], l["situacao"]) for l in fila_nova] == [(chave(1), "escaneado", "esperando"),
                                                                                       (chave(3), "grande_demais", "esperando")]
        velho = conexao.execute("SELECT metodo, legibilidade, medido_em FROM texto_do_documento_da_compra").fetchone()
        assert (velho["metodo"], velho["legibilidade"], velho["medido_em"]) == (None, None, None)   # a coluna nova nasce nula
    finally:
        conexao.close()


# ---------------------------------------------------------------------------------------------------------
# 2- A carga das medidas que o Mac mediu

def _script_da_carga():
    spec = importlib.util.spec_from_file_location("carga_das_medidas_do_texto", RAIZ / "scripts" / "carga_das_medidas_do_texto.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_a_carga_das_medidas_confere_o_md5_grava_o_metodo_e_nao_manda_o_texto(con, pedir, tmp_path):
    carga = _script_da_carga()
    com_acento = "Licitação para a aquisição de pães e café da manhã das unidades de saúde.\f" + BOM + "\x00"
    for n in (1, 2, 3, 4):
        documento(con, n)
    texto_antigo(con, 1, 1, com_acento.replace("\x00", ""))   # o banco guarda sem o nulo, e o md5 confere assim mesmo
    texto_antigo(con, 2, 1, BOM)                              # o Mac melhorou o texto depois de subir: o md5 não confere
    texto_antigo(con, 4, 1, TYPE3)
    linhas = [{"chave_compra": chave(1), "sequencial_documento": 1, "metodo": "tesseract_por_0_180", "texto": com_acento, "lixo": 0.5},
              {"chave_compra": chave(2), "sequencial_documento": 1, "metodo": "pdftotext", "texto": BOM + " Texto refeito."},
              {"chave_compra": chave(3), "sequencial_documento": 1, "metodo": "pdftotext", "texto": BOM},
              {"chave_compra": chave(4), "sequencial_documento": 1, "metodo": "pdftotext", "texto": TYPE3}]
    arquivo_do_mac = tmp_path / "medidas.jsonl"
    arquivo_do_mac.write_text("\n".join(json.dumps(linha) for linha in linhas), encoding="utf-8")
    itens, resumo = carga.itens_do_arquivo(arquivo_do_mac)
    assert resumo["linhas_com_texto"] == 4 and resumo["medida_do_arquivo_diferente_da_de_hoje"] == 1 and resumo["textos_que_nao_sao_bons"] == 1
    assert all("texto" not in i for i in itens)
    assert itens[0]["md5"] == hashlib.md5(com_acento.replace("\x00", "").encode()).hexdigest()

    def roda(comando):   # o aws lambda invoke de mentira: entrega o pedido à função do banco de verdade
        pedido = json.loads(Path(comando[comando.index("--payload") + 1].removeprefix("fileb://")).read_text())
        Path(comando[-1]).write_text(json.dumps({"ok": True, "resultado": pedir(pedido.pop("op"), pedido)}))

    r = carga.envia(itens, roda=roda, lote=3)
    assert r["ok"] and (r["gravadas"], r["texto_diferente"], r["sem_texto"], r["enfileirados"]) == (2, 1, 1, 1)
    assert r["diferentes"] == [f"{chave(2)}#1"] and r["ausentes"] == [f"{chave(3)}#1"]
    linha = linha_do_texto(con, 1)
    assert linha["metodo"] == "tesseract_por_0_180" and linha["legibilidade"] == pytest.approx(q.nota(com_acento).legibilidade)
    assert linha["paginas"] == 2 and linha["lixo"] == pytest.approx(q.nota(com_acento).lixo)   # a medida de hoje, não a do arquivo
    assert linha_do_texto(con, 2)["medido_em"] is None and linha_da_fila(con, 4)["motivo"] == "fonte_quebrada"
    assert carga.envia(itens, roda=roda)["gravadas"] == 2   # repetir regrava a mesma medida
    assert con.execute("SELECT count(*) AS n FROM leitura_de_imagem_do_documento").fetchone()["n"] == 1
    # o que a carga não mediu, a medida da nuvem mede, com o método nulo
    m = documentos_da_compra.medir_textos(con)
    assert (m["medidos"], m["faltam"]) == (1, 0) and linha_do_texto(con, 2)["metodo"] is None


def test_a_carga_para_no_primeiro_erro_da_funcao_e_diz_onde_parou():
    carga = _script_da_carga()

    def roda(comando):
        Path(comando[-1]).write_text(json.dumps({"ok": False, "erro": "a funcao recusou"}))

    r = carga.envia([{"x": 1}] * 5, roda=roda, lote=2)
    assert r == {"ok": False, "parou_no_item": 0, "erro": "a funcao recusou"}


# ---------------------------------------------------------------------------------------------------------
# 3- O leitor da função (pdfminer)

def test_o_leitor_manda_o_metodo_recusa_o_cid_e_roda_o_passo_depois_do_texto_novo(con, pedir, tmp_path, monkeypatch):
    for n in (1, 2):
        compra(con, n)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1))
    portal.lista(2, arquivo(1))
    portal.corpo(1, 1, pdf_de_teste("EDITAL\n" + BOM[:110] + "\n" + BOM[110:220], tmp_path / "bom.pdf").read_bytes())
    # o PDF cujo texto é "(cid:N)": é o que a pdfminer devolve da fonte sem mapa de letras
    portal.corpo(2, 1, pdf_de_teste("\n".join(" ".join(f"(cid:{n})" for n in range(i, i + 12)) for i in range(3, 150, 12)),
                                    tmp_path / "cid.pdf").read_bytes())
    chamadas = []

    def anota(pedir_, chave_compra, seq, texto):
        chamadas.append((chave_compra, seq, "prazo de entrega" in texto))

    def quebra(*_):
        raise RuntimeError("o passo quebrou")

    monkeypatch.setattr(depois_do_texto_novo, "PASSOS", [("anota", anota), ("quebra", quebra)])
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert (r["textos_gravados"], r["textos_recusados"], r["para_a_leitura_de_imagem"], r["falhas_depois_do_texto"]) == (1, 1, 1, 1)
    assert chamadas == [(chave(1), 1, True)]
    assert linha_do_texto(con, 1)["metodo"] == "pdfminer" and linha_do_texto(con, 2) is None
    assert linha_da_fila(con, 2)["motivo"] == "fonte_quebrada"
    assert r["textos_sem_medida"] == 0
    # a segunda rodada não baixa nada: o arquivo da fila é da leitura de imagem
    portal.urls.clear()
    leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert portal.arquivos_pedidos() == []


def test_o_leitor_mede_os_textos_antigos_com_o_tempo_que_sobra(con, pedir):
    documento(con, 1)
    texto_antigo(con, 1, 1, CID)
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=PortalDeDocumentos(), dormir=sem_espera, relogio=lambda: 0.0)
    assert (r["textos_medidos"], r["textos_ruins"], r["textos_sem_medida"]) == (1, 1, 0)
    assert linha_da_fila(con, 1)["motivo"] == "fonte_quebrada"


# a compra com edital e termo de referência em páginas separadas, como a separação do PR 190 a reconhece
EDITAL_E_TERMO = ("EDITAL DE PREGAO ELETRONICO N 10/2026\n" + BOM[:110] + "\n" + BOM[110:220] + "\f"
                  "ANEXO I - TERMO DE REFERENCIA\n" + BOM[:110] + "\n" + BOM[110:220])


def partes_vigentes(con, n: int, seq: int = 1) -> list[dict]:
    return [dict(l) for l in con.execute(
        "SELECT ordem, tipo, pagina_inicial, pagina_final, separacao, versao_da_regra, gravado_em, md5(texto) AS md5 "
        "FROM parte_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s AND vigente ORDER BY ordem",
        (chave(n), seq)).fetchall()]


def test_o_documento_novo_do_leitor_ganha_as_partes_no_mesmo_passo_do_texto(con, pedir, tmp_path):
    compra(con, 1)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1))
    portal.corpo(1, 1, pdf_de_teste(EDITAL_E_TERMO, tmp_path / "edital.pdf").read_bytes())
    assert depois_do_texto_novo.PASSOS == [("partes", depois_do_texto_novo.separar_em_partes)]
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert (r["textos_gravados"], r["falhas_depois_do_texto"]) == (1, 0)
    assert [(p["tipo"], p["pagina_inicial"], p["pagina_final"], p["versao_da_regra"]) for p in partes_vigentes(con, 1)] == [
        ("edital", 1, 1, partes.VERSAO_DA_REGRA), ("termo_de_referencia", 2, 2, partes.VERSAO_DA_REGRA)]
    # a segunda rodada não baixa nem separa nada de novo
    antes = partes_vigentes(con, 1)
    leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert partes_vigentes(con, 1) == antes


def linhas_das_partes(con, n: int, seq: int = 1) -> list[dict]:
    """Todas as linhas das partes do documento, vigentes ou não, com todas as colunas (o md5_do_texto da migração 0028 junto)."""
    return [dict(l) for l in con.execute(
        "SELECT * FROM parte_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s ORDER BY ordem",
        (chave(n), seq)).fetchall()]


def substituidas(con, n: int, seq: int = 1) -> list[dict]:
    return [dict(l) for l in con.execute(
        "SELECT * FROM parte_do_documento_da_compra_substituida WHERE chave_compra = %s AND sequencial_documento = %s ORDER BY id",
        (chave(n), seq)).fetchall()]


def md5_de(texto: str) -> str:
    return hashlib.md5(documentos_da_compra.texto_guardado(texto).encode("utf-8")).hexdigest()


def carga_do_mac(con, n: int, seq: int, versao: str = "2") -> None:
    """As partes como a carga do Mac de 19/12/2026 deixou: sem o md5 no pedido, separadas de outro texto do mesmo documento."""
    partes_no_banco.gravar(con, chave_compra=chave(n), documentos=[{"sequencial_documento": seq, "versao_da_regra": versao, "partes": [
        {"tipo": "edital", "pagina_inicial": 1, "pagina_final": 2, "titulo": "EDITAL", "separacao": "segura", "motivo": None,
         "texto": "a separação que a carga do Mac deixou"}]}])


def test_a_leitura_de_imagem_separa_o_documento_sem_partes_e_refaz_o_que_teve_o_texto_trocado(con, pedir):
    documento(con, 1, 1, 2, situacao="escaneado")
    texto_antigo(con, 1, 1, TYPE3)   # o documento 1 tinha o texto de fonte quebrada, e a carga do Mac separou as partes com ele
    carga_do_mac(con, 1, 1)
    antiga = linhas_das_partes(con, 1, 1)
    assert [l["md5_do_texto"] for l in antiga] == [md5_de(TYPE3)]
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1, 2), roda=Programas(EDITAL_E_TERMO.split("\f")), dormir=sem_espera,
                 relogio=Relogio(), dono="teste")
    assert (r["lidos"], r["falhas_depois_do_texto"]) == (2, 0)
    assert linha_do_texto(con, 1, 1)["metodo"] == linha_do_texto(con, 1, 2)["metodo"] == li.METODO_OCR
    md5_do_ocr = con.execute("SELECT md5(texto) AS m FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = 1",
                             (chave(1),)).fetchone()["m"]
    assert md5_do_ocr != md5_de(TYPE3)
    for seq in (1, 2):   # o 1 teve o texto trocado pelo do OCR e foi refeito, o 2 não tinha partes e foi separado
        assert [(p["tipo"], p["pagina_inicial"], p["versao_da_regra"]) for p in partes_vigentes(con, 1, seq)] == [
            ("edital", 1, partes.VERSAO_DA_REGRA), ("termo_de_referencia", 2, partes.VERSAO_DA_REGRA)]
        assert {l["md5_do_texto"] for l in linhas_das_partes(con, 1, seq) if l["vigente"]} == {
            con.execute("SELECT md5(texto) AS m FROM texto_do_documento_da_compra WHERE chave_compra = %s AND sequencial_documento = %s",
                        (chave(1), seq)).fetchone()["m"]}
    # a separação antiga do documento 1 ficou inteira nas substituídas, com o md5 do texto novo que a trocou
    guardadas = substituidas(con, 1, 1)
    assert [{k: v for k, v in s.items() if k not in ("id", "substituida_em", "md5_do_texto_novo")} for s in guardadas] == antiga
    assert [s["md5_do_texto_novo"] for s in guardadas] == [md5_do_ocr]
    assert substituidas(con, 1, 2) == []


def test_o_passo_com_o_mesmo_texto_deixa_intacto_o_documento_com_partes(con, pedir, monkeypatch):
    documento(con, 1)
    texto_antigo(con, 1, 1, EDITAL_E_TERMO)
    carga_do_mac(con, 1, 1, versao="2")
    antes = linhas_das_partes(con, 1, 1)
    monkeypatch.setattr(db, "agora_iso", lambda: "2026-12-21T06:40:00-03:00")
    for _ in range(2):
        assert depois_do_texto_novo.rodar(pedir, chave(1), 1, EDITAL_E_TERMO) == {"passos": 1, "falhas": []}
    depois = linhas_das_partes(con, 1, 1)
    assert depois == antes   # as mesmas linhas, com a mesma versão, a mesma hora e o mesmo md5
    assert [(l["versao_da_regra"], l["gravado_em"], l["md5_do_texto"]) for l in depois] == [
        ("2", antes[0]["gravado_em"], md5_de(EDITAL_E_TERMO))]
    assert antes[0]["gravado_em"] != "2026-12-21T06:40:00-03:00"
    assert substituidas(con, 1, 1) == []
    # o banco responde intacto ao passo
    r = pedir("partes_do_documento_da_compra.gravar", {"chave_compra": chave(1), "documentos": [{
        "sequencial_documento": 1, "versao_da_regra": partes.VERSAO_DA_REGRA, "md5_do_texto": md5_de(EDITAL_E_TERMO), "partes": []}]})
    assert (r["documentos"], r["intactos"], r["refeitos"]) == (0, [1], [])


def test_o_texto_que_parou_no_teto_deixa_a_ultima_parte_duvidosa_e_as_outras_seguras(con, pedir, monkeypatch):
    # 24/12/2026: o edital federal que parou no teto do banco entrava com a última parte segura, como se o fim estivesse ali
    cabe = mentira.arquivo(mentira.edital("EDITAL DE PREGAO ELETRONICO N 10/2026"), mentira.termo("ANEXO I - TERMO DE REFERENCIA")).replace("canecas", "café")      # o objeto da compra de teste
    for modulo in (documentos_da_compra, depois_do_texto_novo, partes_no_banco):
        monkeypatch.setattr(modulo, "MAXIMO_DO_TEXTO", len(cabe))
    documento(con, 1, 1, 2)
    for seq, texto in ((1, cabe + "\n" + BOM), (2, cabe[:-partes.FOLGA_DO_TETO])):
        assert gravar(con, 1, texto, "pdfminer", seq)["gravado"] is True
        assert depois_do_texto_novo.rodar(pedir, chave(1), seq, texto) == {"passos": 1, "falhas": []}
    assert [(p["tipo"], p["separacao"]) for p in partes_vigentes(con, 1, 1)] == [("edital", "segura"), ("termo_de_referencia", "duvidosa")]
    assert "cortado no teto" in linhas_das_partes(con, 1, 1)[1]["motivo"] and linha_do_texto(con, 1, 1)["truncado"] is True
    assert [(p["tipo"], p["separacao"]) for p in partes_vigentes(con, 1, 2)] == [("edital", "segura"), ("termo_de_referencia", "segura")]


def test_a_contagem_mostra_as_partes_com_e_sem_md5_as_substituidas_e_os_textos_sem_partes(con, pedir):
    # 20/12/2026: a conferência sem o CloudWatch prova pela contagem que o passo grava o md5 e acha o texto que ficou sem partes
    documento(con, 1, 1, 2, 3, 4)
    texto_antigo(con, 1, 1, "o texto velho do documento 1, de antes do OCR")
    carga_do_mac(con, 1, 1)                 # 1 parte, do texto velho
    texto_antigo(con, 1, 2, BOM)            # texto sem partes: a leitura de antes do passo
    carga_do_mac(con, 1, 3)                 # partes sem texto gravado: md5 nulo
    texto_antigo(con, 1, 4, BOM + " quatro")
    carga_do_mac(con, 1, 4)
    with db.escrever(con):                  # o texto do 1 muda e o passo refaz, o do 4 muda sem o passo
        for seq, novo in ((1, EDITAL_E_TERMO), (4, BOM + " quatro, trocado")):
            con.execute("UPDATE texto_do_documento_da_compra SET texto = %s, caracteres = %s WHERE chave_compra = %s AND sequencial_documento = %s",
                        (novo, len(novo), chave(1), seq))
    assert depois_do_texto_novo.rodar(pedir, chave(1), 1, EDITAL_E_TERMO) == {"passos": 1, "falhas": []}
    antes = (linhas_das_partes(con, 1, 1), substituidas(con, 1, 1))

    c = pedir("documentos_da_compra.contar", {})
    assert {k: c[k] for k in ("textos", "textos_sem_partes", "partes_vigentes", "partes_vigentes_sem_md5", "documentos_com_partes",
                              "documentos_com_partes_do_texto_gravado", "partes_substituidas")} == {
        "textos": 3, "textos_sem_partes": 1, "partes_vigentes": 4, "partes_vigentes_sem_md5": 1, "documentos_com_partes": 3,
        "documentos_com_partes_do_texto_gravado": 1, "partes_substituidas": 1}
    assert (linhas_das_partes(con, 1, 1), substituidas(con, 1, 1)) == antes   # contar não muda nada


def test_textos_sem_partes_lista_os_mesmos_textos_que_a_contagem_sem_nenhum_trecho(con, pedir):
    documento(con, 1, 1, 2, 3)
    texto_antigo(con, 1, 1, BOM)                 # tem parte vigente: fica fora
    carga_do_mac(con, 1, 1)
    texto_antigo(con, 1, 2, BOM + " dois")       # sem partes, sem método
    texto_antigo(con, 1, 3, "x" * 40)            # sem partes, cortado no teto, lido por imagem
    with db.escrever(con):
        con.execute("UPDATE texto_do_documento_da_compra SET truncado = TRUE, metodo = 'tesseract_por_0_90_180_270' "
                    "WHERE chave_compra = %s AND sequencial_documento = 3", (chave(1),))
        con.execute("UPDATE compra_publicada_do_orgao SET orgao = 'PREFEITURA DE TESTE' WHERE chave_origem = %s", (chave(1),))
        con.execute("UPDATE orgao_do_cliente SET nome = 'Prefeitura incluida' WHERE cnpj = %s", (CNPJ,))
    antes = pedir("documentos_da_compra.contar", {})["textos_sem_partes"]
    r = pedir("documentos_da_compra.textos_sem_partes", {})
    assert r["total"] == r["devolvidos"] == len(r["textos"]) == antes == 2
    dois, tres = r["textos"]
    assert (dois["sequencial_documento"], dois["caracteres"], dois["leitura"], dois["truncado"]) == (2, len(BOM + " dois"), "desconhecida", False)
    assert (tres["sequencial_documento"], tres["caracteres"], tres["leitura"], tres["truncado"], tres["metodo"]) == (
        3, 40, "imagem", True, "tesseract_por_0_90_180_270")
    assert {t["situacao_do_orgao"] for t in r["textos"]} == {"incluido"} and dois["cnpj_orgao"] == CNPJ and dois["orgao"] == "Prefeitura incluida"
    assert "texto" not in dois and "xxxx" not in json.dumps(r) and "prazo de entrega" not in json.dumps(r)
    # sem linha na lista de órgãos, o órgão é fora_da_lista
    with db.escrever(con):
        con.execute("UPDATE compra_publicada_do_orgao SET cnpj_orgao = '99999999999999' WHERE chave_origem = %s", (chave(1),))
    assert {t["situacao_do_orgao"] for t in pedir("documentos_da_compra.textos_sem_partes", {})["textos"]} == {"fora_da_lista"}
    for ruim in ({"limite": 1}, {"sql": "1; DROP TABLE texto_do_documento_da_compra"}):
        with pytest.raises(compras_banco.EventoInvalido):
            pedir("documentos_da_compra.textos_sem_partes", ruim)


def test_a_migracao_0028_da_as_partes_de_hoje_o_md5_do_texto_gravado_e_o_passo_nao_as_refaz(novo_banco_url, tmp_path):
    pasta = tmp_path / "migracoes"
    pasta.mkdir()
    for sql in sorted(compras_banco.PASTA.glob("*.sql")):
        if sql.name < "0028":
            shutil.copy2(sql, pasta / sql.name)
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=pasta)
    try:
        agora = "2026-12-19T10:00:00-03:00"
        with db.escrever(conexao):
            conexao.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, "
                            "modalidade_nome, objeto, lido_em, atualizado_em) VALUES (%s, %s, 2026, '1/2026', 'Pregão', 'X', %s, %s)",
                            (chave(1), CNPJ, agora, agora))
            conexao.execute("INSERT INTO leitura_de_documentos_da_compra (chave_compra, arquivos_na_lista, lista_lida_em, situacao) "
                            "VALUES (%s, 2, %s, 'nao_citou')", (chave(1), agora))
            for seq in (1, 2):
                conexao.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, situacao, lido_em) "
                                "VALUES (%s, %s, 'nao_citou', %s)", (chave(1), seq, agora))
            conexao.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) "
                            "VALUES (%s, 1, %s, %s, %s)", (chave(1), EDITAL_E_TERMO, len(EDITAL_E_TERMO), agora))
            for seq, ordem, vigente in ((1, 1, True), (1, 2, False), (2, 1, True)):   # o documento 2 tem partes e nenhum texto
                conexao.execute("INSERT INTO parte_do_documento_da_compra (chave_compra, sequencial_documento, ordem, tipo, pagina_inicial, "
                                "pagina_final, separacao, texto, versao_da_regra, vigente, gravado_em) "
                                "VALUES (%s, %s, %s, 'edital', 1, 1, 'segura', 'parte', '3', %s, %s)", (chave(1), seq, ordem, vigente, agora))
        assert db.migrar(conexao, compras_banco.PASTA)[0] == 28   # as migrações seguintes da pasta entram junto
        md5s = [(l["sequencial_documento"], l["ordem"], l["md5_do_texto"]) for l in conexao.execute(
            "SELECT sequencial_documento, ordem, md5_do_texto FROM parte_do_documento_da_compra ORDER BY 1, 2").fetchall()]
        assert md5s == [(1, 1, md5_de(EDITAL_E_TERMO)), (1, 2, None), (2, 1, None)]
        assert conexao.execute("SELECT count(*) AS n FROM parte_do_documento_da_compra_substituida").fetchone()["n"] == 0
        # a leitura diária que passar pelo documento 1 com o mesmo texto não refaz as partes que a carga do Mac deixou
        antes = [dict(l) for l in conexao.execute("SELECT * FROM parte_do_documento_da_compra ORDER BY 1, 2, 3").fetchall()]

        def pedir_migrado(op: str, argumentos: dict):
            return json.loads(json.dumps(compras_banco.executar(conexao, op, json.loads(json.dumps(argumentos)))))
        assert depois_do_texto_novo.rodar(pedir_migrado, chave(1), 1, EDITAL_E_TERMO) == {"passos": 1, "falhas": []}
        assert [dict(l) for l in conexao.execute("SELECT * FROM parte_do_documento_da_compra ORDER BY 1, 2, 3").fetchall()] == antes
    finally:
        conexao.close()


def test_a_separacao_que_o_banco_recusa_nao_derruba_o_texto_nem_a_rodada(con, pedir, tmp_path, monkeypatch):
    compra(con, 1)
    portal = PortalDeDocumentos()
    portal.lista(1, arquivo(1))
    portal.corpo(1, 1, pdf_de_teste(EDITAL_E_TERMO, tmp_path / "edital.pdf").read_bytes())
    monkeypatch.setattr(partes, "VERSAO_DA_REGRA", "")   # o banco recusa a versão vazia
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert (r["textos_gravados"], r["falhas_depois_do_texto"]) == (1, 1)
    assert linha_do_texto(con, 1) is not None and partes_vigentes(con, 1) == []


# ---------------------------------------------------------------------------------------------------------
# 4- A leitura de imagem, com programas de mentira

def pgm(largura: int, altura: int, dados: bytes) -> bytes:
    return b"P5\n%d %d\n255\n" % (largura, altura) + dados


def test_o_giro_da_imagem_em_python_puro():
    imagem = pgm(3, 2, b"abcdef")          # abc / def
    assert li.girar(imagem, 180) == pgm(3, 2, b"fedcba")
    assert li.girar(imagem, 90) == pgm(2, 3, b"daebfc")    # no sentido do relógio: da / eb / fc
    assert li.girar(imagem, 270) == pgm(2, 3, b"cfbead")   # contra: cf / be / ad
    assert li.girar(li.girar(imagem, 90), 270) == imagem
    quatro = imagem
    for _ in range(4):
        quatro = li.girar(quatro, 90)
    assert quatro == imagem
    with pytest.raises(ValueError):
        li.girar(b"P6\n3 2\n255\nabcdefabcdefabcdef", 90)
    with pytest.raises(ValueError):
        li.girar(imagem, 45)
    with pytest.raises(ValueError):
        li.girar(pgm(3, 2, b"abc"), 90)


class Programas:
    """pdfinfo, pdftotext, pdftoppm, tesseract, catdoc e bsdtar de mentira. Cada página tem um texto e um giro: a página girada em g
    graus só sai legível no tesseract quando a imagem é girada de volta."""

    def __init__(self, paginas: list[str], giros: list[int] | None = None, pdftotext: list[str] | None = None,
                 codigo_do_bsdtar: int = 0):
        self.paginas, self.giros = paginas, giros or [0] * len(paginas)
        self.pdftotext = pdftotext if pdftotext is not None else [""] * len(paginas)
        self.codigo_do_bsdtar = codigo_do_bsdtar
        self.comandos: list[list[str]] = []

    def __call__(self, comando: list[str]) -> subprocess.CompletedProcess:
        self.comandos.append(comando)
        nome, saida = comando[0], ""
        if nome == "pdfinfo":
            saida = f"Producer: teste\nPages:          {len(self.paginas)}\n"
        elif nome == "pdftotext":
            saida = "\f".join(self.pdftotext) + "\f"
        elif nome == "pdftoppm":
            p = int(comando[comando.index("-f") + 1])
            # a imagem guarda o número da página e o giro dela, e o tesseract de mentira lê o que estiver de pé
            imagem = pgm(4, 1, bytes([p, 0, 0, 0]))
            for _ in range(self.giros[p - 1] // 90):
                imagem = li.girar(imagem, 90)
            Path(comando[-1] + ".pgm").write_bytes(imagem)
        elif nome == "tesseract":
            dados = Path(comando[1]).read_bytes()
            cabeca = li.CABECALHO_PGM.match(dados)
            corpo = dados[cabeca.end():]
            de_pe = cabeca.group(1) == b"4" and corpo[1:] == b"\x00\x00\x00"
            saida = self.paginas[corpo[0] - 1] if de_pe else DE_PONTA_CABECA
        elif nome == "catdoc":
            # o .doc de mentira é o começo do Word antigo e o texto em UTF-8, e o Word com senha sai com o código 69 do catdoc
            dados = Path(comando[-1]).read_bytes()[len(li.OLE2):]
            if dados.startswith(b"SENHA"):
                return subprocess.CompletedProcess(comando, 69, "", "[File is encrypted. Encryption key = 0000]")
            saida = dados.decode("utf-8")
        elif nome == "bsdtar":
            # o .rar de mentira é o começo do RAR 5 e um ZIP com os arquivos de dentro: o bsdtar de mentira escreve o .tar com eles
            if self.codigo_do_bsdtar:
                return subprocess.CompletedProcess(comando, self.codigo_do_bsdtar, "", "bsdtar: erro de mentira")
            dados = Path(comando[-1].removeprefix("@")).read_bytes()[len(RAR5):]
            with zipfile.ZipFile(io.BytesIO(dados)) as z, tarfile.open(comando[comando.index("-cf") + 1], "w", format=tarfile.PAX_FORMAT) as t:
                for info in z.infolist():
                    membro = tarfile.TarInfo(info.filename)
                    membro.size = info.file_size
                    t.addfile(membro, io.BytesIO(z.read(info)))
        return subprocess.CompletedProcess(comando, 0, saida, "")

    def leituras(self) -> int:
        """As da primeira leitura. A segunda, a dos números, é a única que informa a resolução."""
        return sum(c[0] == "tesseract" and "--dpi" not in c for c in self.comandos)

    def segundas_leituras(self) -> int:
        return sum(c[0] == "tesseract" and "--dpi" in c for c in self.comandos)


def nada():
    return None


@pytest.mark.parametrize("giro, giros_tentados", [(0, 0), (180, 1), (270, 2), (90, 3)])
def test_a_pagina_girada_e_lida_de_novo_ate_ficar_legivel(tmp_path, giro, giros_tentados):
    # a página girada em 180 graus volta na primeira tentativa (180), a de 270 na segunda (90) e a de 90 na terceira (270)
    programas = Programas([BOM], [giro])
    texto, giros = li.ocr_da_pagina(tmp_path / "a.pdf", 1, tmp_path, programas)
    assert texto == BOM.strip() and giros == giros_tentados and programas.leituras() == 1 + giros_tentados
    assert not list(tmp_path.glob("*.pgm"))   # as imagens não ficam no disco


def test_a_pagina_que_nao_fica_legivel_em_giro_nenhum_fica_com_a_mais_legivel(tmp_path):
    programas = Programas([DE_PONTA_CABECA])
    texto, giros = li.ocr_da_pagina(tmp_path / "a.pdf", 1, tmp_path, programas)
    assert giros == 3 and q.legibilidade(texto) < q.LEGIBILIDADE_DO_GIRO


def _com_nota(centesimos: int, marca: str) -> str:
    """Um texto de 95 palavras com a legibilidade pedida, em centésimos, e uma marca que diz qual leitura é."""
    return " ".join(["de"] * centesimos + [marca] * (95 - centesimos))


@pytest.mark.parametrize("notas, fica, giros_tentados", [
    ((23, 10, 26, 10), "empe", 3),        # o caso das duas páginas reais: em pé 0,232, a 90 graus 0,259. O ganho de 0,03 não troca
    ((20, 23, 10, 23), "empe", 3),        # dois ganhos de 0,03 também não: a conta sai sempre da leitura em pé
    ((10, 13, 15, 12), "noventa", 3),     # ganho de 0,05, mesmo abaixo de 0,25: troca
    ((10, 15, 16, 17), "duzentos", 3),    # entre as giradas que passam, fica a mais legível
    ((22, 24, 30, 10), "noventa", 2),     # a de 180 não alcança o ganho, a de 90 alcança e encerra
])
def test_a_leitura_girada_so_troca_a_em_pe_com_ganho_de_4_centesimos(tmp_path, notas, fica, giros_tentados):
    leituras = iter([_com_nota(n, m) for n, m in zip(notas, ("empe", "oitenta", "noventa", "duzentos"))])
    programas = Programas([BOM])

    def roda(comando):
        saida = programas(comando)
        return subprocess.CompletedProcess(comando, 0, next(leituras), "") if comando[0] == "tesseract" else saida

    texto, giros = li.ocr_da_pagina(tmp_path / "a.pdf", 1, tmp_path, roda)
    assert fica in texto.split() and giros == giros_tentados


def test_o_pdf_com_texto_vai_pelo_pdftotext_e_so_a_pagina_ruim_vai_ao_ocr(tmp_path):
    pdf = tmp_path / "a.pdf"
    limpo = Programas([BOM, BOM, BOM], pdftotext=[BOM, BOM, BOM])
    lida = li.texto_do_pdf(pdf, tmp_path, limpo, 100, nada)
    assert (lida.metodo, lida.paginas, lida.paginas_com_ocr, limpo.leituras()) == ("pdftotext", 3, 0, 0)
    # a página 2 é a fonte Type 3 (lixo) e a 3 é o anexo escaneado no fim (quase vazia): só as duas vão ao OCR
    misto = Programas([BOM, BOM, BOM], [0, 180, 0], pdftotext=[BOM, TYPE3, "  "])
    lida = li.texto_do_pdf(pdf, tmp_path, misto, 100, nada)
    assert (lida.metodo, lida.paginas_com_ocr, lida.giros) == (li.METODO_PDFTOTEXT_COM_OCR, 2, 1)
    assert lida.texto.split("\f") == [BOM, BOM.strip(), BOM.strip()] and q.nota(lida.texto).bom


def test_o_pdf_escaneado_vai_inteiro_ao_ocr_e_os_tetos_valem(tmp_path, monkeypatch):
    pdf = tmp_path / "a.pdf"
    escaneado = Programas([BOM, BOM, BOM], [0, 90, 180])
    lida = li.texto_do_pdf(pdf, tmp_path, escaneado, 100, nada)
    assert (lida.metodo, lida.paginas, lida.paginas_com_ocr) == (li.METODO_OCR, 3, 3) and lida.texto.count("\f") == 2
    with pytest.raises(li.TetoDePaginas):
        li.texto_do_pdf(pdf, tmp_path, Programas([BOM] * 3), 2, nada)
    monkeypatch.setattr(li, "MAXIMO_DE_PAGINAS_POR_ARQUIVO", 2)
    with pytest.raises(li.SemLeitor):
        li.texto_do_pdf(pdf, tmp_path, Programas([BOM] * 3), 100, nada)


def test_o_zip_le_os_pdfs_de_dentro_sem_usar_o_nome_de_dentro_como_caminho(tmp_path):
    corpo = io.BytesIO()
    with zipfile.ZipFile(corpo, "w") as z:
        z.writestr("../../fora.pdf", b"%PDF-1.4 um")
        z.writestr("pasta/b.pdf", b"%PDF-1.4 dois")
        z.writestr("leia-me.txt", b"nada")
    lida = li.texto_do_arquivo(corpo.getvalue(), tmp_path, Programas([BOM], pdftotext=[BOM]), 100, nada)
    assert lida.metodo == li.METODO_ZIP and lida.texto.count(BOM) == 2
    assert not (tmp_path.parent / "fora.pdf").exists() and not list(tmp_path.rglob("*.pdf"))


def test_o_ocr_para_quando_o_texto_chega_no_teto(tmp_path):
    # 20/12/2026: a página que começa depois do teto do texto seria cortada antes de ir ao banco, e não vai mais ao OCR
    pdf = tmp_path / "a.pdf"
    pagina = len(BOM.strip())   # o tamanho de uma página que sai do OCR de mentira
    # o escaneado inteiro: com o teto no fim da página 2, a página 3 em diante não é lida
    escaneado = Programas([BOM] * 5)
    lida = li.texto_do_pdf(pdf, tmp_path, escaneado, 100, nada, 2 * pagina + 1)
    assert (lida.paginas, lida.paginas_com_ocr, lida.cortado, escaneado.leituras()) == (2, 2, True, 2)
    assert lida.texto == BOM.strip() + "\f" + BOM.strip()
    inteiro = Programas([BOM] * 5)   # com o teto de verdade, o mesmo PDF sai inteiro e sem corte
    lida = li.texto_do_pdf(pdf, tmp_path, inteiro, 100, nada)
    assert (lida.paginas, lida.paginas_com_ocr, lida.cortado, inteiro.leituras()) == (5, 5, False, 5)
    # o PDF com texto: a página quase vazia 2 começa antes do teto e vai ao OCR, a 4 começa no teto e fica como o pdftotext a deu
    misto = Programas([BOM] * 4, pdftotext=[BOM, "  ", BOM, "  "])
    lida = li.texto_do_pdf(pdf, tmp_path, misto, 100, nada, 2 * len(BOM) + pagina + 3)
    assert (lida.metodo, lida.paginas, lida.paginas_com_ocr, lida.cortado, misto.leituras()) == (
        li.METODO_PDFTOTEXT_COM_OCR, 4, 1, True, 1)
    assert lida.texto.split("\f") == [BOM, BOM.strip(), BOM, "  "]


def test_o_zip_para_de_abrir_os_de_dentro_quando_o_texto_chega_no_teto(tmp_path):
    pagina = len(BOM.strip())
    corpo = io.BytesIO()
    with zipfile.ZipFile(corpo, "w") as z:
        for nome in ("a.pdf", "b.pdf", "c.pdf"):
            z.writestr(nome, b"%PDF-1.4 escaneado")
    # cada PDF de dentro tem 2 páginas escaneadas: o teto cabe o a.pdf inteiro e a primeira página do b.pdf, e o c.pdf nem abre
    programas = Programas([BOM] * 2)
    lida = li.texto_do_arquivo(corpo.getvalue(), tmp_path, programas, 100, nada, 3 * pagina + 2)
    assert (lida.metodo, lida.paginas, lida.paginas_com_ocr, lida.cortado, programas.leituras()) == (li.METODO_ZIP, 3, 3, True, 3)
    assert sum(c[0] == "pdfinfo" for c in programas.comandos) == 2 and lida.texto.split("\f") == [BOM.strip()] * 3


@pytest.mark.parametrize("corpo", [b"GIF89a", b"\x89PNG\r\n\x1a\n", b"texto solto"])
def test_formato_sem_leitor_na_nuvem(tmp_path, corpo):
    with pytest.raises(li.SemLeitor):
        li.texto_do_arquivo(corpo, tmp_path, Programas([BOM]), 100, nada)


RAR5 = b"Rar!\x1a\x07\x01\x00"


def doc_antigo(texto: str) -> bytes:
    return li.OLE2 + texto.encode("utf-8")


def rar_de_mentira(arquivos: dict[str, bytes]) -> bytes:
    corpo = io.BytesIO()
    with zipfile.ZipFile(corpo, "w") as z:
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)
    return RAR5 + corpo.getvalue()


def test_o_doc_antigo_vai_pelo_catdoc_em_utf8_e_nao_fica_no_disco(tmp_path):
    programas = Programas([BOM])
    lida = li.texto_do_arquivo(doc_antigo("Termo de referência: aquisição de café\n"), tmp_path, programas, 100, nada)
    assert (lida.texto, lida.metodo, lida.paginas, lida.paginas_com_ocr) == ("Termo de referência: aquisição de café\n", li.METODO_DOC, 1, 0)
    assert programas.comandos[0][:6] == ["catdoc", "-s", "cp1252", "-d", "utf-8", "-w"] and not list(tmp_path.iterdir())
    with pytest.raises(li.SemLeitor, match="codigo 69"):
        li.texto_do_arquivo(doc_antigo("SENHA"), tmp_path, programas, 100, nada)
    assert not list(tmp_path.iterdir())


def test_o_rar_le_os_de_dentro_como_o_zip_e_o_nome_de_dentro_nunca_vira_caminho(tmp_path):
    corpo = rar_de_mentira({
        "../../fora.pdf": b"%PDF-1.4 um",
        "ETP/b.pdf": b"%PDF-1.4 dois",
        "ETP/b.docx": b"PK\x03\x04 o mesmo documento em Word",   # tem o PDF de mesmo nome ao lado: fica de fora
        "ETP/c.doc": doc_antigo("Estudo técnico preliminar da contratação\n"),
        "ETP/~$trava.docx": b"\x05trava do Word",                # o arquivo de trava do Word não derruba o RAR
        "leia-me.txt": b"nada",
    })
    programas = Programas([BOM], pdftotext=[BOM])
    lida = li.texto_do_arquivo(corpo, tmp_path, programas, 100, nada)
    assert lida.metodo == li.METODO_ZIP and lida.texto.count(BOM) == 2 and "Estudo técnico preliminar" in lida.texto
    assert [c[0] for c in programas.comandos].count("catdoc") == 1 and "Word" not in lida.texto
    assert not (tmp_path.parent / "fora.pdf").exists() and not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_o_zip_tambem_le_o_doc_e_pula_a_trava_do_word(tmp_path):
    corpo = io.BytesIO()
    with zipfile.ZipFile(corpo, "w") as z:
        z.writestr("tr.doc", doc_antigo("Termo de referência\n"))
        z.writestr("~$tr.docx", b"\x05trava")
    lida = li.texto_do_arquivo(corpo.getvalue(), tmp_path, Programas([BOM]), 100, nada)
    assert (lida.metodo, lida.texto) == (li.METODO_ZIP, "Termo de referência\n")


@pytest.mark.parametrize("codigo, motivo", [(1, "o RAR nao abre"), (-signal.SIGXFSZ, "o RAR aberto passa do teto")])
def test_o_rar_que_nao_abre_ou_abre_demais_fica_sem_leitor(tmp_path, codigo, motivo):
    with pytest.raises(li.SemLeitor, match=motivo):
        li.texto_do_arquivo(rar_de_mentira({"a.pdf": b"%PDF-1.4"}), tmp_path, Programas([BOM], codigo_do_bsdtar=codigo), 100, nada)
    assert not list(tmp_path.iterdir())
    with pytest.raises(li.SemLeitor, match="nao tem PDF, DOCX nem DOC"):
        li.texto_do_arquivo(rar_de_mentira({"planilha.xlsx": b"PK\x03\x04"}), tmp_path, Programas([BOM]), 100, nada)


def test_o_teto_de_escrita_vale_para_todo_programa_da_roda_de_verdade(tmp_path, monkeypatch):
    # o sistema para o programa que escreve arquivo maior que o teto (aqui 1 KB): é o que segura o RAR que abre demais
    monkeypatch.setattr(li, "LIMITE_DE_ESCRITA_BYTES", 1024)
    feito = li.roda_de_verdade(["dd", "if=/dev/zero", f"of={tmp_path / 'grande'}", "bs=4096", "count=1"])
    assert feito.returncode != 0 and (tmp_path / "grande").stat().st_size <= 1024
    assert li.roda_de_verdade(["dd", "if=/dev/zero", f"of={tmp_path / 'pequeno'}", "bs=512", "count=1"]).returncode == 0


def test_os_nomes_e_o_teto_do_texto_combinam_com_o_banco():
    assert li.MAXIMO_DO_TEXTO == depois_do_texto_novo.MAXIMO_DO_TEXTO == documentos_da_compra.MAXIMO_DO_TEXTO
    for metodo in (li.METODO_OCR, li.METODO_PDFTOTEXT_COM_OCR, li.METODO_ZIP, li.METODO_DOC, "pdftotext", "docx", leitor.METODO):
        assert documentos_da_compra.METODO.match(metodo), metodo


class Relogio:
    def __init__(self) -> None:
        self.agora = 0.0

    def __call__(self) -> float:
        self.agora += 1.0
        return self.agora


def portal_de_pdfs(n: int, *sequenciais: int, codigo: int = 200) -> PortalDeDocumentos:
    portal = PortalDeDocumentos()
    for seq in sequenciais:
        portal.corpo(n, seq, b"%PDF-1.4 escaneado", codigo)
    return portal


def test_a_rodada_le_a_fila_grava_o_texto_conclui_e_solta_a_trava(con, pedir):
    documento(con, 1, 1, 2, situacao="escaneado")
    programas = Programas([BOM, BOM], [0, 180])
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1, 2), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["lidos"], r["documentos"], r["pedidos"], r["paginas_com_ocr"], r["giros"], r["parou_por"]) == (2, 2, 2, 4, 2, "fila_vazia")
    for seq in (1, 2):
        assert linha_do_texto(con, 1, seq)["metodo"] == li.METODO_OCR and q.nota(linha_do_texto(con, 1, seq)["texto"]).bom
        f = linha_da_fila(con, 1, seq)
        assert (f["situacao"], f["paginas"], f["paginas_com_ocr"], f["tentativas"]) == ("lido", 2, 2, 1)
    assert pedir("trava_do_leitor.pegar", {"nome": li.NOME_DA_TRAVA, "dono": "outro", "segundos": 60})["pegou"] is True


CHAVE_DE_TESTE = "TESTE-" + chave(1).replace("/", "-")
TABELAS_DA_COMPRA = {"compra_publicada_do_orgao": "chave_origem", "leitura_de_documentos_da_compra": "chave_compra",
                     "documento_da_compra": "chave_compra", "leitura_de_imagem_do_documento": "chave_compra",
                     "texto_do_documento_da_compra": "chave_compra", "parte_do_documento_da_compra": "chave_compra",
                     "parte_do_documento_da_compra_substituida": "chave_compra"}


def linhas_da_compra(con, de_teste: bool) -> dict[str, list[tuple]]:
    """Tudo o que as tabelas da compra guardam, linha por linha, só das compras de teste ou só das reais."""
    return {t: [tuple(l) for l in con.execute(f"SELECT * FROM {t} WHERE starts_with({c}, 'TESTE-') = %s ORDER BY 1, 2", (de_teste,)).fetchall()]
            for t, c in TABELAS_DA_COMPRA.items()}


def test_a_compra_de_teste_le_o_arquivo_real_que_ela_aponta_e_a_limpeza_leva_tudo(con, pedir):
    # a compra real 2 e a de teste, que aponta a real 1, estão na fila da mesma rodada
    documento(con, 2, 1, situacao="escaneado")
    assert pedir("dado_de_teste.gravar_compra", {"chave_origem": CHAVE_DE_TESTE})["gravada"] is True
    pedir("documentos_da_compra.gravar", {"chave_compra": CHAVE_DE_TESTE, "atualizada_no_portal_em": None, "arquivos_na_lista": 1,
                                          "completa": True, "arquivos": [{"sequencial_documento": 3, "tipo_id": 4, "situacao": "escaneado"}]})
    baixados = []

    def buscar(url, maximo):
        baixados.append(url)
        return 200, b"%PDF-1.4 escaneado", False

    edital = "1. DO OBJETO\n" + BOM + "\n2. DO PRAZO\n" + BOM
    r = li.rodar(pedir, buscar=buscar, roda=Programas([edital]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["lidos"], r["sem_leitor"], r["falhas"], r["falhas_depois_do_texto"], r["parou_por"]) == (2, 0, 0, 0, "fila_vazia")
    real_2 = li.url_arquivo(CNPJ, 2026, 2, 1)
    assert sorted(baixados) == sorted([li.url_arquivo(CNPJ, 2026, 1, 3), real_2])   # o endereço da compra real não muda
    gravado = linhas_da_compra(con, de_teste=True)
    assert all(len(gravado[t]) == 1 for t in list(TABELAS_DA_COMPRA)[:5]) and gravado["parte_do_documento_da_compra"]
    saida = next(d for d in pedir("leitura_de_imagem.saidas", {})["documentos"] if d["chave_compra"] == CHAVE_DE_TESTE)
    assert (saida["situacao"], saida["paginas_com_ocr"], saida["texto"]["metodo"]) == ("lido", 1, li.METODO_OCR)

    reais = linhas_da_compra(con, de_teste=False)
    assert pedir("dado_de_teste.apagar", {})["compra_publicada_do_orgao"] == 1
    assert not any(linhas_da_compra(con, de_teste=True).values()), "sobrou linha da compra de teste"
    assert linhas_da_compra(con, de_teste=False) == reais


@pytest.mark.parametrize("ruim", ["TESTE-PROVA-9", "TESTE-18715508000131-1-1", "TESTE-18715508000131-2-1-2026", "XTESTE-18715508000131-1-1-2026",
                                  "18715508000131-1-000001-2026", "TESTE-18715508000131-1-1/2026"])
def test_a_chave_que_nao_aponta_compra_do_portal_continua_sem_leitor(ruim):
    assert li.compra_no_portal(ruim) is None
    assert li.compra_no_portal(chave(1)) == li.compra_no_portal(CHAVE_DE_TESTE) == (CNPJ, 1, 2026)


def test_o_texto_cortado_na_leitura_de_imagem_chega_ao_banco_como_truncado(con, pedir, monkeypatch):
    # o teto da leitura de imagem no fim da página 2 de um escaneado de 4 páginas: o OCR para ali e a linha do texto diz truncado
    pagina = len(BOM.strip())
    monkeypatch.setattr(li, "MAXIMO_DO_TEXTO", 2 * pagina + 1)
    documento(con, 1, 1, situacao="escaneado")
    programas = Programas([BOM] * 4)
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["lidos"], r["paginas"], r["paginas_com_ocr"], programas.leituras()) == (1, 2, 2, 2)
    t = linha_do_texto(con, 1)
    assert (t["truncado"], t["caracteres"], t["metodo"]) == (True, 2 * pagina + 1, li.METODO_OCR)
    f = linha_da_fila(con, 1)
    assert (f["situacao"], f["resultado"], f["paginas_com_ocr"]) == (
        "lido", f"texto gravado, cortado no teto de {2 * pagina + 1} caracteres", 2)
    assert pedir("documentos_da_compra.contar", {})["textos_truncados"] == 1


def test_o_ocr_ilegivel_nao_entra_e_o_404_vira_falha_que_volta_depois(con, pedir):
    documento(con, 1, 1, 2, situacao="escaneado")
    programas = Programas([DE_PONTA_CABECA])
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["ilegiveis"], r["falhas"], r["parou_por"]) == (1, 1, "fila_vazia")
    assert linha_do_texto(con, 1, 1) is None and linha_da_fila(con, 1, 1)["situacao"] == "ilegivel"
    f = linha_da_fila(con, 1, 2)
    assert (f["situacao"], f["tentativas"], f["resultado"]) == ("falhou", 1, "HTTP 404")


def test_o_arquivo_sem_resposta_na_leitura_de_imagem_guarda_a_razao_da_falha(con, pedir):
    # 19/12/2026: o motivo trazia só "URLError", e a causa (nome do host, conexão, TLS ou tempo) se perdia
    import socket
    import urllib.error

    documento(con, 1, 1, situacao="escaneado")

    def sem_nome(url, maximo):
        raise urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution"))

    r = li.rodar(pedir, buscar=sem_nome, roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["falhas"], r["parou_por"]) == (1, "fila_vazia")
    f = linha_da_fila(con, 1, 1)
    assert (f["situacao"], f["tentativas"], f["resultado"]) == (
        "falhou", 1, "o pedido falhou (URLError/gaierror: [Errno -3] Temporary failure in name resolution)")


def _foto(con) -> tuple:
    """O que a conferência não pode mudar: a fila inteira e a medida de cada texto."""
    fila = con.execute("SELECT * FROM leitura_de_imagem_do_documento ORDER BY chave_compra, sequencial_documento").fetchall()
    textos = con.execute("SELECT chave_compra, sequencial_documento, md5(texto) AS md5, metodo, medido_em FROM texto_do_documento_da_compra "
                         "ORDER BY chave_compra, sequencial_documento").fetchall()
    return [dict(l) for l in fila], [dict(l) for l in textos]


def test_a_conferencia_le_as_saidas_da_fila_e_os_textos_sem_medida_sem_mudar_nada(con, pedir):
    # 19/12/2026: a conferência independente fecha o item sem o CloudWatch, só com o que estas duas operações devolvem
    documento(con, 1, 1, 2, situacao="escaneado")
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=Programas([BOM, BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["lidos"], r["falhas"]) == (1, 1)
    documento(con, 2, situacao="escaneado")   # entrou depois da rodada: esperando, sem tentativa
    documento(con, 3)
    texto_antigo(con, 3, 1, BOM)               # o texto da carga do Mac, ainda sem medida
    antes = _foto(con)

    c = pedir("documentos_da_compra.contar", {})
    assert (c["textos"], c["textos_sem_medida"]) == (2, 1)
    s = pedir("leitura_de_imagem.saidas", {})
    assert s["total"] == 2 and s["desde"] is None
    lido, falhou = s["documentos"]
    guardado = linha_do_texto(con, 1, 1)["texto"]
    assert (lido["chave_compra"], lido["sequencial_documento"], lido["motivo_de_entrada"], lido["situacao"], lido["saiu_da_fila"],
            lido["motivo_da_saida"], lido["paginas"], lido["paginas_com_ocr"], lido["tentativas"]) == (
        chave(1), 1, "escaneado", "lido", True, "texto gravado", 2, 2, 1)
    assert lido["texto"] == {"md5": hashlib.md5(documentos_da_compra.texto_guardado(guardado).encode("utf-8")).hexdigest(),
                             "caracteres": len(guardado), "metodo": li.METODO_OCR, "gravado_em": linha_do_texto(con, 1, 1)["gravado_em"]}
    assert (falhou["sequencial_documento"], falhou["situacao"], falhou["saiu_da_fila"], falhou["motivo_da_saida"], falhou["texto"]) == (
        2, "falhou", False, "HTTP 404", None)

    # desde corta pela última tentativa, em qualquer fuso, e limite corta a lista sem mudar o total
    assert pedir("leitura_de_imagem.saidas", {"desde": "2999-01-01T00:00:00-03:00"}) == {
        "desde": "2999-01-01T00:00:00-03:00", "total": 0, "documentos": []}
    assert pedir("leitura_de_imagem.saidas", {"desde": "2026-01-01T03:00:00+00:00"})["desde"] == "2026-01-01T00:00:00-03:00"
    assert pedir("leitura_de_imagem.saidas", {"desde": "2026-01-01"})["total"] == 2
    um = pedir("leitura_de_imagem.saidas", {"limite": 1})
    assert um["total"] == 2 and [d["sequencial_documento"] for d in um["documentos"]] == [1]
    assert _foto(con) == antes

    # textos_sem_medida é o mesmo número que medir_textos devolve em faltam, e cai depois que ela mede
    assert documentos_da_compra.medir_textos(con)["faltam"] == 0
    assert pedir("documentos_da_compra.contar", {})["textos_sem_medida"] == 0


def test_a_contagem_e_as_saidas_rodam_numa_transacao_em_que_o_banco_recusa_escrita(con, monkeypatch):
    import psycopg

    def tenta_escrever(conexao, *a, **k):
        assert conexao.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on"
        conexao.execute("INSERT INTO registro_de_prova_da_ligacao (texto, gravado_em) VALUES ('escrita', '2026-12-19T00:00:00-03:00')")

    antes = con.execute("SELECT count(*) AS n FROM registro_de_prova_da_ligacao").fetchone()["n"]
    monkeypatch.setattr(fila_da_leitura_de_imagem, "saidas", tenta_escrever)
    monkeypatch.setattr(documentos_da_compra, "contar", tenta_escrever)
    for op in ("leitura_de_imagem.saidas", "documentos_da_compra.contar"):
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            compras_banco.executar(con, op, {})
    assert con.execute("SELECT count(*) AS n FROM registro_de_prova_da_ligacao").fetchone()["n"] == antes


def test_a_recusa_do_portal_para_a_rodada_e_deixa_o_arquivo_na_fila(con, pedir):
    documento(con, 1, 1, 2, situacao="escaneado")
    portal = portal_de_pdfs(1, 1, 2, codigo=429)
    r = li.rodar(pedir, buscar=portal, roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert r["parou_por"] == "recusa" and r["pedidos"] == 1 and len(portal.urls) == 1
    assert linha_da_fila(con, 1, 1)["situacao"] == "esperando" and linha_da_fila(con, 1, 1)["tentativas"] == 0
    assert pedir("trava_do_leitor.pegar", {"nome": li.NOME_DA_TRAVA, "dono": "outro", "segundos": 60})["pegou"] is True


# ---------- o arquivo escaneado que o portal recusa sempre não segura a fila (25/12/2026) ----------

def endereco(n: int, seq: int = 1) -> str:
    return li.url_arquivo(CNPJ, 2026, n, seq)


def tres_escaneados(con, primeiro: tuple[int, bytes] = (500, b"")) -> PortalDeDocumentos:
    """Três arquivos na fila de imagem, e o portal que recusa sempre o primeiro."""
    portal = PortalDeDocumentos()
    for n in (1, 2, 3):
        documento(con, n, situacao="escaneado")
        portal.corpo(n, 1, b"%PDF-1.4 escaneado")
    portal.respostas[endereco(1)] = primeiro
    return portal


def rodada_da_imagem(pedir, portal, **extra) -> tuple[dict, list[str]]:
    """Uma rodada. Devolve o que ela contou e os endereços que ela pediu ao portal."""
    antes = len(portal.urls)
    r = li.rodar(pedir, buscar=portal, roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste", **extra)
    return r, portal.urls[antes:]


def recusados(pedir) -> list[tuple]:
    lista = pedir("leitura_de_imagem.contar", {})["recusados_pelo_portal"]
    assert lista["total"] == len(lista["arquivos"])
    return [(a["chave_compra"], a["sequencial_documento"], a["situacao"], a["motivo"]) for a in lista["arquivos"]]


def na_fila_de_imagem(pedir) -> list[str]:
    fila = pedir("leitura_de_imagem.pendentes", {})
    assert fila["total_pendentes"] == len(fila["documentos"])
    return [d["chave_compra"] for d in fila["documentos"]]


def passa_o_tempo(con) -> None:
    with db.escrever(con):
        con.execute("UPDATE leitura_de_imagem_do_documento SET tentada_em = '2026-01-01T00:00:00-03:00' WHERE tentada_em IS NOT NULL")


def test_o_primeiro_da_fila_recusado_em_tres_rodadas_vai_para_a_lista_e_os_de_tras_sao_lidos(con, pedir):
    """A conferência de 24/12/2026: a leitura de imagem parava toda noite no mesmo arquivo, e os escaneados de trás nunca eram lidos."""
    portal = tres_escaneados(con)
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert r["parou_por"] == "recusa" and pedidos == [endereco(1)] and recusados(pedir) == []
    assert na_fila_de_imagem(pedir) == [chave(2), chave(3), chave(1)]      # o recusado volta na rodada seguinte, no fim da fila
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert pedidos == [endereco(2), endereco(3), endereco(1)] and (r["parou_por"], r["lidos"], r["documentos"]) == ("fila_vazia", 2, 2)
    assert r["foram_para_a_lista_dos_recusados"] == 1
    assert r["arquivos_recusados"] == [{"chave_compra": chave(1), "sequencial_documento": 1, "recusas": 2, "motivo": "HTTP 500 ao pedir o arquivo 1 da compra"}]
    assert recusados(pedir) == [(chave(1), 1, "esperando", "o portal recusou 2 vezes: HTTP 500 ao pedir o arquivo 1 da compra")]
    assert [linha_da_fila(con, n)["situacao"] for n in (2, 3)] == ["lido", "lido"] and linha_do_texto(con, 1) is None
    # a terceira rodada não pede o arquivo antes da espera, e depois dela a recusa também não para ninguém
    assert rodada_da_imagem(pedir, portal)[1] == []
    passa_o_tempo(con)
    documento(con, 4, situacao="escaneado")
    portal.corpo(4, 1, b"%PDF-1.4 escaneado")
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert pedidos == [endereco(4), endereco(1)] and (r["parou_por"], r["lidos"]) == ("fila_vazia", 1)
    assert recusados(pedir)[0][3].startswith("o portal recusou 3 vezes: ") and linha_da_fila(con, 1)["tentativas"] == 0


def test_o_arquivo_que_o_portal_volta_a_entregar_sai_da_lista_com_as_tres_tentativas_inteiras(con, pedir):
    portal = tres_escaneados(con, (403, b""))
    rodada_da_imagem(pedir, portal)
    rodada_da_imagem(pedir, portal)
    saida = next(d for d in pedir("leitura_de_imagem.saidas", {})["documentos"] if d["chave_compra"] == chave(1))
    assert (saida["situacao"], saida["saiu_da_fila"], saida["tentativas"]) == ("esperando", False, 0)
    assert saida["motivo_da_saida"] == "o portal recusou 2 vezes: HTTP 403 ao pedir o arquivo 1 da compra"
    passa_o_tempo(con)
    portal.corpo(1, 1, b"%PDF-1.4 escaneado")
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert pedidos == [endereco(1)] and r["lidos"] == 1 and recusados(pedir) == []
    f = linha_da_fila(con, 1)
    assert (f["situacao"], f["resultado"], f["tentativas"]) == ("lido", "texto gravado", 1)


def test_o_arquivo_que_ja_tinha_falhado_e_foi_recusado_volta_na_rodada_seguinte(con, pedir):
    portal = tres_escaneados(con, (404, b""))
    rodada_da_imagem(pedir, portal)
    assert (linha_da_fila(con, 1)["situacao"], linha_da_fila(con, 1)["tentativas"]) == ("falhou", 1)
    passa_o_tempo(con)
    portal.respostas[endereco(1)] = (503, b"")
    assert rodada_da_imagem(pedir, portal)[0]["parou_por"] == "recusa"
    assert na_fila_de_imagem(pedir) == [chave(1)] and linha_da_fila(con, 1)["tentativas"] == 1


@pytest.mark.parametrize("resposta", [(429, b""), (200, b"<!DOCTYPE html><html><script src='https://exemplo/g-recaptcha'></script></html>")])
def test_a_recusa_que_fala_do_robo_para_sempre_a_leitura_de_imagem_mas_nao_segura_as_seguintes(con, pedir, resposta):
    portal = tres_escaneados(con, resposta)
    assert rodada_da_imagem(pedir, portal)[1] == [endereco(1)]
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert r["parou_por"] == "recusa" and pedidos == [endereco(2), endereco(3), endereco(1)] and len(recusados(pedir)) == 1
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert (r["parou_por"], pedidos) == ("fila_vazia", [])


def test_dois_arquivos_recusados_um_depois_do_outro_param_a_leitura_de_imagem(con, pedir):
    portal = tres_escaneados(con)
    for n in (2, 3):
        portal.corpo(n, 1, b"", 502)
    assert [rodada_da_imagem(pedir, portal)[1] for _ in range(3)] == [[endereco(1)], [endereco(2)], [endereco(3)]]   # cada noite para numa recusa nova
    r, pedidos = rodada_da_imagem(pedir, portal)
    assert r["parou_por"] == "recusa" and pedidos == [endereco(1), endereco(2)] and r["foram_para_a_lista_dos_recusados"] == 2


def test_a_recusa_no_fim_da_etapa_dos_arquivos_conta_como_a_anterior_da_leitura_de_imagem(con, pedir):
    portal = tres_escaneados(con)
    rodada_da_imagem(pedir, portal)
    for n in (2, 3):
        portal.corpo(n, 1, b"", 404)
    r, pedidos = rodada_da_imagem(pedir, portal, recusou_o_anterior=True)
    assert pedidos == [endereco(2), endereco(3), endereco(1)] and r["parou_por"] == "fila_vazia"      # os dois do meio responderam
    passa_o_tempo(con)
    with db.escrever(con):
        con.execute("DELETE FROM leitura_de_imagem_do_documento WHERE chave_compra <> %s", (chave(1),))
    r, pedidos = rodada_da_imagem(pedir, portal, recusou_o_anterior=True)
    assert pedidos == [endereco(1)] and r["parou_por"] == "recusa"


def test_sem_a_conta_no_banco_a_recusa_do_arquivo_para_a_rodada_como_antes(con, pedir, capsys):
    """A função do banco de antes da publicação não conhece a operação."""
    def banco_antigo(op, argumentos):
        if op == li.OP_ANOTAR_RECUSA:
            raise RuntimeError("EventoInvalido: operacao desconhecida")
        return pedir(op, argumentos)

    portal = tres_escaneados(con)
    for _ in range(3):
        r, pedidos = rodada_da_imagem(banco_antigo, portal)
        assert r["parou_por"] == "recusa" and pedidos == [endereco(1)] and r["arquivos_recusados"][0]["recusas"] is None
    assert "a recusa nao foi anotada" in capsys.readouterr().err and linha_da_fila(con, 1)["resultado"] is None


@pytest.mark.parametrize("campos", [{"motivo": ""}, {"motivo": 500}, {"motivo": "x" * 201}, {"vezes": 2}, {"chave_compra": chave(99)}, {"sequencial_documento": "1"}])
def test_a_recusa_do_arquivo_so_e_anotada_com_o_arquivo_e_o_motivo(con, campos):
    documento(con, 1, situacao="escaneado")
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "leitura_de_imagem.anotar_recusa", {"chave_compra": chave(1), "sequencial_documento": 1, "motivo": "HTTP 500", **campos})
    assert linha_da_fila(con, 1)["resultado"] is None


@pytest.mark.parametrize("conta, saida", [({"parou_por": "recusa", "foram_para_a_lista_dos_recusados": 1}, 1),
                                          ({"parou_por": "fila_vazia", "foram_para_a_lista_dos_recusados": 1}, 3),
                                          ({"parou_por": "fila_vazia", "foram_para_a_lista_dos_recusados": 0}, 0)])
def test_o_arquivo_que_foi_para_a_lista_sai_com_o_aviso(monkeypatch, conta, saida):
    monkeypatch.setattr(li.shutil, "which", lambda programa: programa)
    monkeypatch.setattr(li, "rodar", lambda pedir, **k: conta)
    assert li.main([], {li.CHAVE_LIGADA: "1"}) == saida


def test_sem_tempo_o_arquivo_fica_na_fila_e_com_a_trava_presa_nada_roda(con, pedir):
    documento(con, 1, situacao="escaneado")
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), tempo_s=10, dono="teste")
    assert r["parou_por"] == "tempo" and r["documentos"] == 0 and linha_da_fila(con, 1)["situacao"] == "esperando"
    pedir("trava_do_leitor.pegar", {"nome": li.NOME_DA_TRAVA, "dono": "outra-rodada", "segundos": 600})
    portal = portal_de_pdfs(1, 1)
    r = li.rodar(pedir, buscar=portal, roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert r["parou_por"] == "trava" and portal.urls == []


def test_com_a_chave_desligada_o_programa_sai_sem_ler_configuracao_nem_chamar_nada(monkeypatch, capsys):
    def proibido(*a, **k):
        raise AssertionError("a chave desligada não pode rodar nada")
    monkeypatch.setattr(li, "rodar", proibido)
    monkeypatch.setattr(li.shutil, "which", proibido)
    assert li.main([], {}) == 0 and li.main([], {li.CHAVE_LIGADA: "0"}) == 0 and li.main([], {li.CHAVE_LIGADA: "sim"}) == 0
    assert "desligada" in capsys.readouterr().out
    monkeypatch.setattr(li.shutil, "which", lambda programa: None)
    assert li.main([], {li.CHAVE_LIGADA: "1"}) == 2


# ---------------------------------------------------------------------------------------------------------
# 5- O Terraform e a imagem

LEITURA_TF = (TERRAFORM / "compras_leitura_de_imagem.tf").read_text(encoding="utf-8")
LEITOR_TF = (TERRAFORM / "compras_leitor.tf").read_text(encoding="utf-8")


def test_o_relogio_dos_documentos_das_05_30_saiu_e_o_leitor_unico_das_00_30_o_substituiu():
    # item 0.1.15 (20/12/2026): a função dos leitores perdeu o relógio, e o contêiner das 00:30 lê os arquivos antes da imagem
    assert "compras_leitor_documentos" not in LEITOR_TF and "horario_leitor_documentos" not in LEITOR_TF
    assert "contato.leitor_da_noite" in LEITURA_TF and 'default     = "cron(30 0 * * ? *)"' in LEITURA_TF


def test_a_leitura_de_imagem_esta_ligada_e_so_reusa_o_que_ja_existe():
    ligada = LEITURA_TF.split('variable "leitura_de_imagem_ligada"')[1].split("\n}\n")[0]
    assert "default     = true" in ligada
    agenda = LEITURA_TF.split('resource "aws_scheduler_schedule" "compras_leitura_de_imagem"')[1].split("\n}\n")[0]
    assert 'var.leitor_da_noite_ligado ? "ENABLED" : "DISABLED"' in agenda and "maximum_retry_attempts = 0" in agenda
    assert "aws_security_group.fontes.id" in agenda and "aws_ecs_cluster.carga.arn" in agenda
    assert 'var.leitura_de_imagem_ligada ? "1" : "0"' in LEITURA_TF
    assert 'default     = "cron(30 0 * * ? *)"' in LEITURA_TF
    assert '"python", "-m", "contato.leitor_da_noite"' in LEITURA_TF
    # nada novo de rede, nada pago além do Fargate e do log, e o papel da tarefa só chama a função do banco
    # e, desde 23/12/2026, a que repassa o pedido ao diário do TCE-MG por São Paulo (Decisão 174)
    for proibido in ('resource "aws_security_group"', "aws_nat_gateway", "aws_vpc_endpoint", 'resource "aws_ecr_repository"'):
        assert proibido not in LEITURA_TF
    assert "textract" not in LEITURA_TF.lower()
    papel = LEITURA_TF.split('data "aws_iam_policy_document" "leitura_de_imagem"')[1].split("\n}\n")[0]
    # a terceira é a função do banco da captação, que guarda a linha de cada rodada (item 0.1.18)
    assert papel.count('"lambda:InvokeFunction"') == 3 and "RegistraARodadaNaCaptacao" in papel and "local.nome_compras_banco" in papel and "[local.arn_diario_de_minas]" in papel
    assert LEITURA_TF.count("permissions_boundary = local.teto_dos_servicos") == 1


def test_a_imagem_das_fontes_traz_o_tesseract_com_o_portugues_e_os_leitores_do_doc_e_do_rar():
    dockerfile = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"apt-get install[^\n]*poppler-utils tesseract-ocr tesseract-ocr-por catdoc libarchive-tools", dockerfile)
    # o catdoc vem do pacote catdoc e o bsdtar do libarchive-tools: todo programa que a leitura confere está na imagem
    assert set(li.PROGRAMAS) == {"pdfinfo", "pdftotext", "pdftoppm", "tesseract", "catdoc", "bsdtar"}
    assert "libreoffice" not in dockerfile.lower()


# ---------------------------------------------------------------------------------------------------------
# 5.1- O arquivo misto: páginas de texto e páginas escaneadas no mesmo arquivo (23/12/2026)

def noite(pedir, portal, roda):
    """As duas etapas das 00:30: a leitura dos arquivos e a leitura de imagem."""
    lida = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    return lida, li.rodar(pedir, buscar=portal, roda=roda, dormir=sem_espera, dono="prova")


def portal_com(con, n: int, corpo: bytes) -> PortalDeDocumentos:
    compra(con, n)
    portal = PortalDeDocumentos()
    portal.lista(n, arquivo(1))
    portal.corpo(n, 1, corpo)
    return portal


def test_o_pdf_misto_entra_na_fila_e_so_a_pagina_escaneada_vai_ao_ocr(con, pedir):
    corpo = pdf_de_paginas("texto", "imagem", "texto")
    portal = portal_com(con, 1, corpo)
    lida = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert (lida["textos_gravados"], lida["textos_recusados"], lida["para_a_leitura_de_imagem"]) == (1, 0, 1)
    antes = linha_do_texto(con, 1)["texto"].split("\f")
    assert (linha_da_fila(con, 1)["motivo"], linha_da_fila(con, 1)["situacao"]) == ("escaneado", "esperando") and not antes[1].strip()
    programas = Programas(["LIDA DE NOVO", BOM, "LIDA DE NOVO"])
    r = li.rodar(pedir, buscar=portal, roda=programas, dormir=sem_espera, dono="prova")
    assert (r["lidos"], r["paginas"], r["paginas_com_ocr"], programas.leituras()) == (1, 3, 1, 1)
    linha = linha_do_texto(con, 1)
    depois = linha["texto"].split("\f")
    assert depois[1] == BOM.strip() and [depois[0], *depois[2:]] == [antes[0], *antes[2:]]
    assert linha["metodo"] == li.METODO_MISTO and linha_da_fila(con, 1)["situacao"] == "lido"
    # a noite seguinte não baixa nem lê nada de novo
    portal.urls.clear()
    assert noite(pedir, portal, programas)[1]["documentos"] == 0 and portal.arquivos_pedidos() == []


def test_o_zip_misto_le_so_as_paginas_escaneadas_dos_pdfs_de_dentro(con, pedir):
    corpo = _zip(**{"a.pdf": pdf_de_paginas("imagem", "imagem"), "b.pdf": pdf_de_paginas("texto", "imagem")})
    programas = Programas([BOM + " um", BOM + " dois"])
    lida, r = noite(pedir, portal_com(con, 1, corpo), programas)
    assert lida["para_a_leitura_de_imagem"] == 1 and (r["lidos"], r["paginas"], r["paginas_com_ocr"]) == (1, 4, 3)
    paginas = linha_do_texto(con, 1)["texto"].split("\f")
    assert [p.split()[-1] for p in (paginas[0], paginas[1], paginas[3])] == ["um", "dois", "dois"] and "palavra7" in paginas[2]
    assert not any("a.pdf" in x or "b.pdf" in x for c in programas.comandos for x in c)


# O ZIP ou o RAR com mais documentos do que a leitura abre (24/12/2026): o texto entra marcado como cortado, e o motivo diz quantos ficaram de fora

DE_FORA = "2 documento(s) de dentro do arquivo compactado ficaram sem ler"


def test_o_leitor_marca_como_cortado_o_zip_com_documentos_que_nao_abriu(con, pedir):
    texto = pdf_de_paginas("texto")
    portal = portal_com(con, 1, _zip(**{f"p{n:02d}.pdf": texto for n in range(li.MAXIMO_NO_ZIP + 2)}))
    compra(con, 2)
    portal.lista(2, arquivo(1))
    portal.corpo(2, 1, _zip(**{"a.pdf": texto, "b.pdf": texto, "orcamento.xlsx": b"x"}))
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert (r["textos_gravados"], r["falhas_depois_do_texto"]) == (2, 0)
    motivos = {l["chave_compra"]: l["motivo"] for l in con.execute("SELECT chave_compra, motivo FROM documento_da_compra").fetchall()}
    assert (linha_do_texto(con, 1)["truncado"], motivos[chave(1)]) == (True, DE_FORA)
    assert (linha_do_texto(con, 2)["truncado"], motivos[chave(2)]) == (False, None)
    assert pedir("documentos_da_compra.contar", {})["textos_truncados"] == 1


@pytest.mark.parametrize("compactar", [lambda dentro: _zip(**dentro), lambda dentro: rar_de_mentira(dentro)])
def test_a_leitura_de_imagem_marca_como_cortado_o_compactado_com_documentos_que_nao_abriu(con, pedir, compactar):
    corpo = compactar({f"p{n:02d}.pdf": b"%PDF-1.4 " + str(n).encode() for n in range(li.MAXIMO_NO_ZIP + 2)})
    documento(con, 1, situacao="escaneado")
    r = li.rodar(pedir, buscar=portal_com(con, 1, corpo), roda=Programas([BOM], pdftotext=[BOM]), dormir=sem_espera, dono="prova")
    assert (r["lidos"], linha_do_texto(con, 1)["truncado"]) == (1, True)
    f = linha_da_fila(con, 1)
    assert (f["situacao"], f["resultado"]) == ("lido", f"texto gravado, {DE_FORA}")


def test_a_leitura_de_imagem_conta_tambem_o_compactado_de_dentro(tmp_path):
    dentro = {"a.pdf": b"%PDF-1.4 um", "a.docx": b"PK\x03\x04 o mesmo em Word", "b.zip": b"PK\x03\x04 outro ZIP", "c.odt": b"x", "planilha.xlsx": b"x"}
    lida = li.texto_do_arquivo(_zip(**dentro), tmp_path, Programas([BOM], pdftotext=[BOM]), 100, nada)
    assert lida.documentos_de_fora == 2 and lida.cortado is False     # o b.zip e o c.odt


def test_a_leitura_de_imagem_abre_o_zip_que_esta_dentro_de_outro(tmp_path):
    """25/12/2026 (Decisão 236): o mesmo conserto do leitor do dia, com os mesmos limites: 3 ZIPs, um dentro do outro, 20 arquivos e 60 MB."""
    le = lambda corpo, pasta: li.texto_do_arquivo(corpo, (tmp_path / pasta).mkdir() or tmp_path / pasta, Programas([BOM]), 100, nada)  # noqa: E731
    dentro = _zip(**{"x.pdf": b"%PDF-1.4 x", "y.zip": _zip(**{"z.pdf": b"%PDF-1.4 z"})})
    lida = le(_zip(**{"c.pdf": b"%PDF-1.4 c", "b.zip": dentro, "a.pdf": b"%PDF-1.4 a"}), "um")
    # na ordem dos nomes, e com o caminho até cada PDF, para a segunda leitura achar a imagem
    assert [(x.pagina, x.dentro) for x in lida.de_imagem] == [(1, ("a.pdf",)), (2, ("b.zip", "x.pdf")), (3, ("b.zip", "y.zip", "z.pdf")), (4, ("c.pdf",))]
    assert (lida.metodo, lida.paginas, lida.documentos_de_fora, lida.texto.split("\f")) == (li.METODO_ZIP, 4, 0, [BOM.strip()] * 4)
    assert li._pdf_de_dentro(_zip(**{"b.zip": dentro}), ["b.zip", "y.zip", "z.pdf"], tmp_path, Programas([BOM])) == b"%PDF-1.4 z"
    # o ZIP dentro do RAR também, e o quarto nível não
    assert le(rar_de_mentira({"b.zip": dentro}), "dois").paginas == 2
    with pytest.raises(li.SemLeitor):
        le(_zip(**{"a.zip": _zip(**{"b.zip": _zip(**{"c.zip": dentro})})}), "tres")


def test_o_zip_de_dentro_gasta_so_o_que_sobra_e_nao_derruba_os_outros(tmp_path):
    trinta = {f"p{n:02d}.pdf": f"%PDF-1.4 {n}".encode() for n in range(30)}
    lida = li.texto_do_arquivo(_zip(**{"a.zip": _zip(**trinta), "z.pdf": b"%PDF-1.4 z"}), tmp_path, Programas([BOM], pdftotext=[BOM]), 100, nada)
    assert (lida.paginas, lida.documentos_de_fora) == (1 + 19, 11)                       # o solto, e 20 ao todo no de dentro, contando o próprio ZIP
    lida = li.texto_do_arquivo(_zip(**{"a.zip": b"PK\x03\x04 quebrado", "b.zip": _zip(**{"foto.png": b"x"}), "z.pdf": b"%PDF-1.4 z"}), tmp_path / "b", Programas([BOM], pdftotext=[BOM]), 100, nada) \
        if (tmp_path / "b").mkdir() is None else None
    assert (lida.paginas, lida.documentos_de_fora) == (1, 2)


def test_a_pagina_escaneada_de_um_zip_de_dentro_vai_para_a_leitura_de_imagem(con, pedir):
    corpo = _zip(**{"a.zip": _zip(**{"x.pdf": pdf_de_paginas("texto", "imagem")}), "b.pdf": pdf_de_paginas("texto")})
    lida, r = noite(pedir, portal_com(con, 1, corpo), Programas([BOM + " um", BOM + " dois"]))
    assert lida["para_a_leitura_de_imagem"] == 1 and (r["lidos"], r["paginas"], r["paginas_com_ocr"]) == (1, 3, 1)
    linha = linha_do_texto(con, 1)
    paginas = linha["texto"].split("\f")
    assert linha["metodo"] == li.METODO_MISTO and linha["truncado"] is False
    assert "palavra7" in paginas[0] and paginas[1].split()[-1] == "dois" and "palavra7" in paginas[2]


def test_o_misto_dentro_do_zip_guarda_a_conta_dos_que_ficaram_de_fora(con, pedir):
    corpo = _zip(**{"a.pdf": pdf_de_paginas("texto", "imagem"), "b.doc": li.OLE2 + b"x", "c.rtf": b"{\\rtf1 x}"})
    lida, r = noite(pedir, portal_com(con, 1, corpo), Programas([BOM, BOM]))
    assert lida["para_a_leitura_de_imagem"] == 1 and r["lidos"] == 1 and linha_do_texto(con, 1)["metodo"] == li.METODO_MISTO
    assert linha_do_texto(con, 1)["truncado"] is True and linha_da_fila(con, 1)["resultado"] == f"texto gravado, {DE_FORA}"


def test_o_misto_de_fonte_quebrada_segue_pelo_caminho_do_pdftotext(tmp_path, monkeypatch):
    monkeypatch.setattr(li.regra, "texto_do_arquivo", lambda _: li.regra.TextoLido(None, CID + "\f\f", (li.regra.PaginaSemTexto(2),)))
    assert li.texto_do_misto(b"%PDF-1.4", tmp_path, Programas([BOM, BOM]), 100, nada) is None


def test_o_ocr_que_nao_acha_nada_deixa_o_texto_como_estava_e_o_teto_de_paginas_vale(con, pedir, tmp_path):
    corpo = pdf_de_paginas("texto", "imagem")
    with pytest.raises(li.TetoDePaginas):
        li.texto_do_misto(corpo, tmp_path, Programas(["", ""]), 0, nada)
    portal = portal_com(con, 1, corpo)
    leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    antes = linha_do_texto(con, 1)["texto"]
    assert li.rodar(pedir, buscar=portal, roda=Programas(["", ""]), dormir=sem_espera, dono="prova")["lidos"] == 1
    assert linha_do_texto(con, 1)["texto"] == antes and linha_da_fila(con, 1)["situacao"] == "lido"


def test_a_compra_ja_gravada_com_a_pagina_vazia_entra_na_fila_quando_e_relida(con, pedir):
    # o caso das compras lidas antes do conserto: o texto já está no banco, com a página escaneada vazia, e a releitura a põe na fila
    portal = portal_com(con, 1, pdf_de_paginas("texto", "imagem"))
    documento(con, 1)
    texto_antigo(con, 1, 1, BOM + "\f\f")
    lote = pedir(leitor.OP_PENDENTES, {"limite": 50})
    assert lote["total_pendentes"] == 0 and linha_da_fila(con, 1) is None
    r = collections.defaultdict(int, por_situacao={}, pendentes=[])
    leitor._ler_compra(chave(1), {"atualizada_no_portal_em": "2026-12-01T10:00:00", "arquivos_lidos": []}, pedir, portal,
                       leitor.Ritmo(sem_espera, lambda: 0.0), SEM_LIMITE, r)
    assert r["para_a_leitura_de_imagem"] == 1 and linha_da_fila(con, 1)["situacao"] == "esperando"
    # com a página já lida no texto guardado, a releitura não põe nada na fila
    documento(con, 2)
    completo = BOM + "\f" + BOM + "\f"
    texto_antigo(con, 2, 1, completo)
    g = documentos_da_compra.gravar_texto(con, chave_compra=chave(2), sequencial_documento=1, texto=completo, metodo="pdfminer", paginas_sem_texto=[2])
    assert g["na_fila"] is False and linha_da_fila(con, 2) is None


@pytest.mark.parametrize("ruim", ["2", [0], [True], [1.5]])
def test_a_lista_de_paginas_sem_texto_fora_do_formato_e_recusada(con, ruim):
    documento(con, 1)
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "documentos_da_compra.gravar_texto",
                               {"chave_compra": chave(1), "sequencial_documento": 1, "texto": BOM, "paginas_sem_texto": ruim})


# ---------------------------------------------------------------------------------------------------------
# 6- A prova de ponta a ponta, com o PDF escaneado de verdade e o tesseract do Mac

def _real(cnpj: str, ano: int, seq: int, n: int) -> Path:
    nome = f"https:__pncp.gov.br_api_pncp_v1_orgaos_{cnpj}_compras_{ano}_{seq}_arquivos_{n}.bin"
    completo = PASTA_REAL / "arquivos_baixados_completos" / nome
    return completo if completo.exists() else PASTA_REAL / "arquivos_baixados" / nome


ESCANEADO_REAL = _real(CNPJ, 2026, 69, 1)   # 1 página, 45 KB, escaneado: a pdfminer não tira texto dele
GIRADO_REAL = _real(CNPJ, 2026, 184, 1)     # 42 páginas, a página 11 vem de cabeça para baixo
TEM_PROGRAMAS = all(shutil.which(p) for p in li.PROGRAMAS_DO_OCR)


@pytest.mark.skipif(not (GIRADO_REAL.exists() and TEM_PROGRAMAS), reason="o PDF da compra 184/2026 ou o tesseract não estão nesta máquina")
def test_a_pagina_de_cabeca_para_baixo_da_compra_184_so_sai_legivel_com_o_giro(tmp_path):
    li.roda_de_verdade(["pdftoppm", "-r", li.RESOLUCAO, "-gray", "-f", "11", "-l", "11", "-singlefile", str(GIRADO_REAL), str(tmp_path / "sem")])
    sem_giro = li.roda_de_verdade(["tesseract", str(tmp_path / "sem.pgm"), "-", "-l", "por", "--psm", "3"]).stdout
    texto, giros = li.ocr_da_pagina(GIRADO_REAL, 11, tmp_path, li.roda_de_verdade)
    assert q.legibilidade(sem_giro) < q.LEGIBILIDADE_DO_GIRO <= q.legibilidade(texto) and giros == 1
    # a página sem o giro é ruim pela regra de página do Mac (legibilidade abaixo de 0,12), mas o piso de 0,05 do texto inteiro
    # não a pega (ela mede uns 0,09): quem conserta a página de cabeça para baixo é o giro, e não a guarda do banco
    assert q.pagina_ruim(sem_giro) and not q.pagina_ruim(texto) and q.nota(texto).bom


@pytest.mark.skipif(not (ESCANEADO_REAL.exists() and TEM_PROGRAMAS), reason="o PDF da compra 69/2026 ou o tesseract não estão nesta máquina")
def test_o_documento_escaneado_novo_faz_o_caminho_inteiro_ate_a_busca(con, pedir):
    corpo = ESCANEADO_REAL.read_bytes()
    compra(con, 69, numero="69/2026")
    portal = PortalDeDocumentos()
    portal.lista(69, arquivo(1))
    portal.corpo(69, 1, corpo)
    # 00:30, primeira etapa do leitor único da noite: a leitura dos arquivos lê a compra nova, a pdfminer acha o PDF escaneado e o banco o põe na fila
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert r["por_situacao"] == {"escaneado": 1} and linha_da_fila(con, 69)["motivo"] == "escaneado"
    # 00:30, última etapa da mesma rodada: a leitura de imagem baixa o mesmo arquivo, faz o OCR com o tesseract de verdade e grava o texto
    r = li.rodar(pedir, buscar=portal, roda=li.roda_de_verdade, dormir=sem_espera, dono="prova")
    assert (r["lidos"], r["parou_por"]) == (1, "fila_vazia")
    texto = linha_do_texto(con, 69)
    assert texto["metodo"] == li.METODO_OCR and texto["legibilidade"] >= 0.25 and texto["ilegivel"] is False
    assert linha_da_fila(con, 69)["situacao"] == "lido"
    # a palavra mais comum de 6 letras ou mais do texto lido é achada pela busca do Postgres (a coluna palavras)
    palavras = re.findall(r"[a-z]{6,}", texto["texto"].lower())
    palavra = max(set(palavras), key=palavras.count)
    achou = con.execute("SELECT count(*) AS n FROM texto_do_documento_da_compra WHERE palavras @@ to_tsquery('simple', dobra_texto(%s))",
                        (palavra,)).fetchone()["n"]
    assert achou == 1
    # o dia seguinte não baixa nada de novo: nem a função dos leitores nem a leitura de imagem
    portal.urls.clear()
    leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert li.rodar(pedir, buscar=portal, roda=li.roda_de_verdade, dormir=sem_espera, dono="prova")["documentos"] == 0
    assert portal.arquivos_pedidos() == []


MISTOS_REAIS = {9: [2], 107: [2], 175: [2, 3, 4]}   # as compras da Prefeitura de 2026 com páginas escaneadas no meio do texto


@pytest.mark.skipif(not (TEM_PROGRAMAS and all(_real(CNPJ, 2026, n, 1).exists() for n in MISTOS_REAIS)),
                    reason="os PDFs mistos ou o tesseract não estão nesta máquina")
@pytest.mark.parametrize("n, faltavam", MISTOS_REAIS.items())
def test_o_pdf_misto_de_verdade_recupera_as_paginas_escaneadas_na_mesma_noite(con, pedir, n, faltavam):
    lida, r = noite(pedir, portal_com(con, n, _real(CNPJ, 2026, n, 1).read_bytes()), li.roda_de_verdade)
    assert (lida["para_a_leitura_de_imagem"], r["lidos"], r["paginas_com_ocr"]) == (1, 1, len(faltavam))
    linha = linha_do_texto(con, n)
    paginas = linha["texto"].split("\f")
    assert linha["metodo"] == li.METODO_MISTO and all(len(re.sub(r"\s", "", paginas[p - 1])) > 800 for p in faltavam)


# ---------------------------------------------------------------------------------------------------------
# 7- O .doc e o .rar de verdade de Contagem contra o texto que o Mac tirou em 19/12/2026 (o textutil no .doc, o bsdtar e o pdftotext
# no .rar). Pulada na máquina que não tem a pasta, os textos do Mac ou o programa (o catdoc não vem no macOS: a prova roda com ele
# compilado do código do Debian, o mesmo pacote da imagem).

TEXTOS_DO_MAC = PASTA_REAL / "textos_dos_documentos_com_legibilidade_2026-12-19.jsonl"
DOCS_REAIS = [(139, 1), (139, 2), (27, 1)]   # os três .doc de 2026 que a função dos leitores marcou como formato_nao_lido
RAR_43, RAR_117 = _real(CNPJ, 2026, 43, 2), _real(CNPJ, 2026, 117, 14)   # PROJETO_BASICO.rar e ETP.rar
TEM_CATDOC = shutil.which("catdoc") is not None
TEM_BSDTAR = TEM_PROGRAMAS and shutil.which("bsdtar") is not None


def texto_do_mac(seq: int, n: int) -> str:
    for linha in TEXTOS_DO_MAC.read_text(encoding="utf-8").splitlines():
        d = json.loads(linha)
        if (d["chave_compra"], d["sequencial_documento"]) == (chave(seq), n):
            return d["texto"]
    raise KeyError((seq, n))


def contagem_de_palavras(texto: str) -> collections.Counter:
    return collections.Counter(re.findall(r"[a-zà-ÿ0-9]{3,}", texto.lower()))


def em_comum(mac: str, nuvem: str) -> tuple[float, float]:
    """A parte das palavras do Mac que a nuvem tirou e a parte das palavras da nuvem que estão no Mac, contando as repetições."""
    a, b = contagem_de_palavras(mac), contagem_de_palavras(nuvem)
    comum = sum((a & b).values())
    return comum / sum(a.values()), comum / sum(b.values())


@pytest.mark.skipif(not (TEM_CATDOC and TEXTOS_DO_MAC.exists()), reason="o catdoc ou os textos do Mac não estão nesta máquina")
@pytest.mark.parametrize("seq, n", DOCS_REAIS)
def test_o_doc_de_verdade_sai_com_o_texto_do_textutil_do_mac(tmp_path, seq, n):
    real = _real(CNPJ, 2026, seq, n)
    if not real.exists():
        pytest.skip(f"o .doc da compra {seq}/2026 não está nesta máquina")
    lida = li.texto_do_arquivo(real.read_bytes(), tmp_path, li.roda_de_verdade, 100, nada)
    achadas, a_mais = em_comum(texto_do_mac(seq, n), lida.texto)
    # medido em 19/12/2026: 100%, 100% e 99,9% das palavras do Mac, e nenhuma palavra que o Mac não tirou
    assert lida.metodo == li.METODO_DOC and q.nota(lida.texto).bom and achadas >= 0.99 and a_mais >= 0.99
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not (TEM_BSDTAR and TEXTOS_DO_MAC.exists() and RAR_43.exists()), reason="o bsdtar ou o RAR da compra 43/2026 não estão aqui")
def test_o_rar_de_verdade_da_compra_43_sai_com_o_texto_do_mac(tmp_path):
    lida = li.texto_do_arquivo(RAR_43.read_bytes(), tmp_path, li.roda_de_verdade, 100, nada)
    achadas, a_mais = em_comum(texto_do_mac(43, 2), lida.texto)
    assert (lida.metodo, lida.paginas_com_ocr) == (li.METODO_ZIP, 0) and q.nota(lida.texto).bom
    assert achadas >= 0.99 and a_mais >= 0.99
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


@pytest.mark.skipif(not (TEM_BSDTAR and TEXTOS_DO_MAC.exists() and RAR_117.exists()), reason="o bsdtar ou o RAR da compra 117/2026 não estão aqui")
def test_o_rar_de_verdade_da_compra_117_le_os_quatro_pdfs_e_deixa_as_copias_em_word(tmp_path):
    comandos: list[list[str]] = []

    def roda(comando: list[str]) -> subprocess.CompletedProcess:
        comandos.append(comando)
        return li.roda_de_verdade(comando)

    lida = li.texto_do_arquivo(RAR_117.read_bytes(), tmp_path, roda, 100, nada)
    # o RAR traz 4 PDFs assinados, o Word de 3 deles (2 .docx e 1 .doc), uma planilha e a trava "~$" do Word: só os PDFs são lidos
    assert (lida.paginas, lida.paginas_com_ocr) == (18, 0) and sum(c[0] == "pdfinfo" for c in comandos) == 4
    assert not any(c[0] == "catdoc" for c in comandos)
    # o Mac juntou também o Word, e o .doc do ETP repete o PDF do ETP: contando cada palavra uma vez, a nuvem tira 99% das palavras
    # do Mac (faltam os rótulos de arquivo que o Mac escreveu, como "docx", e uma palavra do rascunho em Word), e tudo o que a
    # nuvem tirou está no texto do Mac
    mac, nuvem = set(contagem_de_palavras(texto_do_mac(117, 14))), set(contagem_de_palavras(lida.texto))
    assert len(mac & nuvem) / len(mac) >= 0.99 and nuvem <= mac


@pytest.mark.skipif(not (shutil.which("bsdtar") and RAR_43.exists()), reason="o bsdtar ou o RAR da compra 43/2026 não estão aqui")
def test_o_rar_de_verdade_que_abre_mais_que_o_teto_para_no_meio(tmp_path, monkeypatch):
    monkeypatch.setattr(li, "LIMITE_DE_ESCRITA_BYTES", 100_000)   # o PDF de dentro tem 475 KB
    with pytest.raises(li.SemLeitor, match="passa do teto"):
        li.texto_do_arquivo(RAR_43.read_bytes(), tmp_path, li.roda_de_verdade, 100, nada)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(not (TEM_CATDOC and TEM_BSDTAR and _real(CNPJ, 2026, 27, 1).exists() and RAR_43.exists()),
                    reason="o catdoc, o bsdtar ou os arquivos de verdade não estão nesta máquina")
def test_o_doc_e_o_rar_de_verdade_saem_da_fila_lidos_em_vez_de_sem_leitor(con, pedir):
    compra(con, 27, numero="27/2026")
    compra(con, 43, numero="43/2026")
    portal = PortalDeDocumentos()
    portal.lista(27, arquivo(1))
    portal.corpo(27, 1, _real(CNPJ, 2026, 27, 1).read_bytes())
    portal.lista(43, arquivo(1))
    portal.corpo(43, 1, RAR_43.read_bytes())
    # 00:30, primeira etapa do leitor único da noite: a leitura dos arquivos (a pdfminer) não lê nenhum dos dois (as duas compras ficam nao_lido), e o banco põe os dois
    # arquivos na fila do contêiner com o motivo formato_nao_lido
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert r["por_situacao"] == {"nao_lido": 2}
    assert linha_da_fila(con, 27)["motivo"] == linha_da_fila(con, 43)["motivo"] == "formato_nao_lido"
    # 00:30, última etapa da mesma rodada: o contêiner lê o .doc pelo catdoc e o .rar pelo bsdtar, e os dois saem lidos, onde antes saíam sem_leitor
    r = li.rodar(pedir, buscar=portal, roda=li.roda_de_verdade, dormir=sem_espera, dono="prova")
    assert (r["lidos"], r["sem_leitor"], r["paginas_com_ocr"], r["parou_por"]) == (2, 0, 0, "fila_vazia")
    assert (linha_do_texto(con, 27)["metodo"], linha_do_texto(con, 43)["metodo"]) == (li.METODO_DOC, li.METODO_ZIP)
    assert linha_da_fila(con, 27)["situacao"] == linha_da_fila(con, 43)["situacao"] == "lido"
