"""A atualização diária, na nuvem, dos documentos e do texto das compras novas (19/12/2026, migração 0023).

Seis partes. 1- A guarda do texto no banco: o texto ruim nunca entra nem apaga o bom, e a medida fica na linha do texto. 2- A carga
das medidas que o Mac mediu (scripts/carga_das_medidas_do_texto.py). 3- O leitor da função (a pdfminer) mandando o método, recusando o
"(cid:N)" e chamando o passo depois do texto. 4- A leitura de imagem (contato/leitura_de_imagem.py) com programas de mentira: o giro
da página, o caminho do PDF, o ZIP, a rodada, a recusa, o tempo e a chave desligada. 5- O Terraform e a imagem. 6- A prova de ponta a
ponta com um PDF escaneado de verdade de Contagem e o tesseract do Mac, pulada na máquina que não tem a pasta ou os programas.

O banco é o Postgres de teste e a função do banco é a de verdade (compras_banco.executar). Nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

import pytest

from contato import db, depois_do_texto_novo, documentos_da_compra
from contato import documentos_da_compra_leitor as leitor
from contato import leitura_de_imagem as li
from contato import qualidade_do_texto as q
from contato.lambdas import EventoInvalido, compras_banco
from tests.pdf_apoio import pdf_de_teste
from tests.test_compras_leitor import CLIENTE, SEM_LIMITE
from tests.test_documentos_da_compra import CNPJ, PortalDeDocumentos, arquivo, chave, compra, sem_espera
from tests.test_qualidade_do_texto import CID, DE_PONTA_CABECA, TYPE3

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


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet ou esperar relógio")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)
    monkeypatch.setattr(leitor.time, "sleep", proibido)
    monkeypatch.setattr(li.time, "sleep", proibido)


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
        assert db.migrar(conexao, compras_banco.PASTA) == [23]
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
    """pdfinfo, pdftotext, pdftoppm e tesseract de mentira. Cada página tem um texto e um giro: a página girada em g graus só sai
    legível no tesseract quando a imagem é girada de volta."""

    def __init__(self, paginas: list[str], giros: list[int] | None = None, pdftotext: list[str] | None = None):
        self.paginas, self.giros = paginas, giros or [0] * len(paginas)
        self.pdftotext = pdftotext if pdftotext is not None else [""] * len(paginas)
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
        return subprocess.CompletedProcess(comando, 0, saida, "")

    def leituras(self) -> int:
        return sum(c[0] == "tesseract" for c in self.comandos)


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


@pytest.mark.parametrize("corpo", [b"\xd0\xcf\x11\xe0 doc antigo", b"Rar!\x1a\x07", b"GIF89a"])
def test_formato_sem_leitor_na_nuvem(tmp_path, corpo):
    with pytest.raises(li.SemLeitor):
        li.texto_do_arquivo(corpo, tmp_path, Programas([BOM]), 100, nada)


def test_os_nomes_e_o_teto_do_texto_combinam_com_o_banco():
    assert li.MAXIMO_DO_TEXTO == documentos_da_compra.MAXIMO_DO_TEXTO
    for metodo in (li.METODO_OCR, li.METODO_PDFTOTEXT_COM_OCR, li.METODO_ZIP, "pdftotext", "docx", leitor.METODO):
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


def test_o_ocr_ilegivel_nao_entra_e_o_404_vira_falha_que_volta_depois(con, pedir):
    documento(con, 1, 1, 2, situacao="escaneado")
    programas = Programas([DE_PONTA_CABECA])
    r = li.rodar(pedir, buscar=portal_de_pdfs(1, 1), roda=programas, dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert (r["ilegiveis"], r["falhas"], r["parou_por"]) == (1, 1, "fila_vazia")
    assert linha_do_texto(con, 1, 1) is None and linha_da_fila(con, 1, 1)["situacao"] == "ilegivel"
    f = linha_da_fila(con, 1, 2)
    assert (f["situacao"], f["tentativas"], f["resultado"]) == ("falhou", 1, "HTTP 404")


def test_a_recusa_do_portal_para_a_rodada_e_deixa_o_arquivo_na_fila(con, pedir):
    documento(con, 1, 1, 2, situacao="escaneado")
    portal = portal_de_pdfs(1, 1, 2, codigo=429)
    r = li.rodar(pedir, buscar=portal, roda=Programas([BOM]), dormir=sem_espera, relogio=Relogio(), dono="teste")
    assert r["parou_por"] == "recusa" and r["pedidos"] == 1 and len(portal.urls) == 1
    assert linha_da_fila(con, 1, 1)["situacao"] == "esperando" and linha_da_fila(con, 1, 1)["tentativas"] == 0
    assert pedir("trava_do_leitor.pegar", {"nome": li.NOME_DA_TRAVA, "dono": "outro", "segundos": 60})["pegou"] is True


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


def test_o_relogio_dos_documentos_roda_depois_das_compras_e_dos_pagamentos():
    bloco = LEITOR_TF.split('resource "aws_scheduler_schedule" "compras_leitor_documentos"')[1].split("\n}\n")[0]
    assert 'jsonencode({ op = "compras.documentos" })' in bloco and "var.horario_leitor_documentos" in bloco
    assert 'default     = "cron(30 5 * * ? *)"' in LEITOR_TF.split('variable "horario_leitor_documentos"')[1].split("\n}\n")[0]
    assert "maximum_retry_attempts = 0" in bloco and 'schedule_expression_timezone = "America/Sao_Paulo"' in bloco
    assert "var.leitor_compras_ligado" in bloco


def test_a_leitura_de_imagem_nasce_desligada_e_so_reusa_o_que_ja_existe():
    ligada = LEITURA_TF.split('variable "leitura_de_imagem_ligada"')[1].split("\n}\n")[0]
    assert "default     = false" in ligada
    agenda = LEITURA_TF.split('resource "aws_scheduler_schedule" "compras_leitura_de_imagem"')[1].split("\n}\n")[0]
    assert 'var.leitura_de_imagem_ligada ? "ENABLED" : "DISABLED"' in agenda and "maximum_retry_attempts = 0" in agenda
    assert "aws_security_group.fontes.id" in agenda and "aws_ecs_cluster.carga.arn" in agenda
    assert 'var.leitura_de_imagem_ligada ? "1" : "0"' in LEITURA_TF
    assert 'default     = "cron(30 6 * * ? *)"' in LEITURA_TF
    assert '"python", "-m", "contato.leitura_de_imagem"' in LEITURA_TF
    # nada novo de rede, nada pago além do Fargate e do log, e o papel da tarefa só chama a função do banco
    for proibido in ('resource "aws_security_group"', "aws_nat_gateway", "aws_vpc_endpoint", 'resource "aws_ecr_repository"'):
        assert proibido not in LEITURA_TF
    assert "textract" not in LEITURA_TF.lower()
    papel = LEITURA_TF.split('data "aws_iam_policy_document" "leitura_de_imagem"')[1].split("\n}\n")[0]
    assert papel.count('"lambda:InvokeFunction"') == 1 and "local.nome_compras_banco" in papel
    assert LEITURA_TF.count("permissions_boundary = local.teto_dos_servicos") == 1


def test_a_imagem_das_fontes_traz_o_tesseract_com_o_portugues():
    dockerfile = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"apt-get install[^\n]*poppler-utils tesseract-ocr tesseract-ocr-por", dockerfile)


# ---------------------------------------------------------------------------------------------------------
# 6- A prova de ponta a ponta, com o PDF escaneado de verdade e o tesseract do Mac

def _real(cnpj: str, ano: int, seq: int, n: int) -> Path:
    nome = f"https:__pncp.gov.br_api_pncp_v1_orgaos_{cnpj}_compras_{ano}_{seq}_arquivos_{n}.bin"
    completo = PASTA_REAL / "arquivos_baixados_completos" / nome
    return completo if completo.exists() else PASTA_REAL / "arquivos_baixados" / nome


ESCANEADO_REAL = _real(CNPJ, 2026, 69, 1)   # 1 página, 45 KB, escaneado: a pdfminer não tira texto dele
GIRADO_REAL = _real(CNPJ, 2026, 184, 1)     # 42 páginas, a página 11 vem de cabeça para baixo
TEM_PROGRAMAS = all(shutil.which(p) for p in li.PROGRAMAS)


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
    # 05:30: a função dos leitores lê a compra nova, a pdfminer acha o PDF escaneado e o banco o põe na fila
    r = leitor.ler_documentos(pedir, CLIENTE, SEM_LIMITE, buscar=portal, dormir=sem_espera, relogio=lambda: 0.0)
    assert r["por_situacao"] == {"escaneado": 1} and linha_da_fila(con, 69)["motivo"] == "escaneado"
    # 06:30: a leitura de imagem baixa o mesmo arquivo, faz o OCR com o tesseract de verdade e grava o texto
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
