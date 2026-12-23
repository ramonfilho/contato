"""A nota do texto e a guarda que nunca troca um texto por outro pior (contato/qualidade_do_texto.py, 19/12/2026).

Três partes. A primeira prova cada regra com textos inventados. A segunda prova que o script do Mac (scripts/texto_do_portal.py, PR
194) usa as mesmas funções deste módulo. A terceira usa os textos e os PDFs reais de Contagem que estão no Mac
(leitura_do_piloto_2026-12-18) e é pulada na máquina que não tem a pasta. Nenhum teste abre a internet nem o banco."""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from contato import qualidade_do_texto as q

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT_DO_MAC = RAIZ / "scripts" / "texto_do_portal.py"
PASTA_REAL = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18"
TEXTOS_REAIS = sorted(PASTA_REAL.glob("textos_para_a_nuvem_2026-12-19*.jsonl"))          # os que subiram para a nuvem em 19/12/2026
TEXTOS_MEDIDOS = PASTA_REAL / "textos_dos_documentos_com_legibilidade_2026-12-19.jsonl"   # os 376 que o Mac mediu depois de refazer

EDITAL = ("OBJETO. Aquisição de material de consumo para as unidades da rede municipal de saúde, conforme as especificações do "
          "termo de referência. O fornecedor deve entregar os itens no prazo de dez dias, com a nota fiscal e a garantia. ") * 8
TABELA = "\n".join(f" {i:04d}   ÁCIDO TRICLOROACÉTICO   AQ PHARMA   FRASCO DE 10 ML   26,3700   144   3.797,2800" for i in range(40))
# o extremo sintético da página de cabeça para baixo, sem nenhuma palavra curta. A página real da compra 184/2026 mede uns 0,09
# sem o giro e passa do piso (tests/test_documentos_diarios_na_nuvem.py): ela é consertada pelo giro, e não pela guarda
DE_PONTA_CABECA = "ejed sopiqsoas sogãeojadso soageyjuenb sop Jjued ejusuipusje eJed epenbape sieuw sjusueoltouods jeuojoeJsdo " * 5
CID = " ".join(f"(cid:{n})" for n in range(3, 400))
TYPE3 = "".join("ab\x01\x02c\x03 " for _ in range(300))   # o pdftotext da fonte Type 3: letra solta e caractere de controle


# ---------------------------------------------------------------------------------------------------------
# 1- As regras

def test_legibilidade_separa_o_edital_do_lixo_e_vai_de_zero_a_um():
    assert 0.25 <= q.legibilidade(EDITAL) <= 1 and 0.10 <= q.legibilidade(TABELA) < q.LEGIBILIDADE_MINIMA
    assert q.legibilidade("") == 0.0 and q.legibilidade(CID) < 0.05 and q.legibilidade(TYPE3) < 0.05
    assert q.lixo(TYPE3) > q.LIXO_MAXIMO and q.lixo(EDITAL) < 0.01 and q.lixo("") == 1.0


def test_a_fonte_quebrada_pega_o_cid_da_pdfminer_e_o_controle_do_pdftotext():
    assert q.fonte_quebrada(CID) and q.fonte_quebrada(TYPE3)
    assert not q.fonte_quebrada(EDITAL) and not q.fonte_quebrada(TABELA)
    # um "(cid:N)" solto num edital longo (o documento 1 da compra 135/2026 tem 25) não derruba o texto
    assert not q.fonte_quebrada(EDITAL * 5 + " (cid:3)" * 5)


@pytest.mark.parametrize("texto, motivo", [
    ("", "vazio"), ("   \n\f 123 456 ", "vazio"), (CID, "fonte_quebrada"), (TYPE3, "fonte_quebrada"),
    ("kxq zzv wpt rrm " * 50, "ilegivel"), ("##@@!! ab ##@@!! cd " * 60, "ilegivel"), (DE_PONTA_CABECA, "ilegivel"),
    (EDITAL, None), (TABELA, None), ("Aviso de pregão 12", None),
])
def test_a_nota_diz_por_que_o_texto_nao_e_bom(texto, motivo):
    n = q.nota(texto)
    assert n.motivo == motivo and n.bom is (motivo is None)
    assert n.caracteres == len(texto)
    assert set(n.como_dicionario()) == {"legibilidade", "lixo", "paginas", "paginas_ruins", "ilegivel", "fonte_quebrada", "caracteres", "bom",
                                        "motivo"}


def test_a_nota_tem_a_medida_do_mac_e_dois_sinais_a_mais():
    # a medida do Mac está dentro da nota, igual
    for texto in (EDITAL, TABELA, CID, TYPE3, DE_PONTA_CABECA, EDITAL + "\f" + TYPE3):
        n, m = q.nota(texto), q.medida(texto)
        assert (n.legibilidade, n.lixo, n.paginas, n.paginas_ruins, n.ilegivel) == (m["legibilidade"], m["lixo"], m["paginas"],
                                                                                      m["paginas_ruins"], m["ilegivel"])
    # os dois casos que a medida do Mac não chama de ilegível, porque têm lixo zero: o "(cid:N)" da pdfminer e o OCR de cabeça para
    # baixo. A nuvem recusa os dois.
    assert not q.medida(CID)["ilegivel"] and not q.nota(CID).bom
    assert not q.medida(DE_PONTA_CABECA)["ilegivel"] and not q.nota(DE_PONTA_CABECA).bom


def test_a_tabela_de_precos_e_boa_mesmo_com_pouca_palavra_comum():
    # o documento 4 da compra 91/2026 (lances de farmácia) tem legibilidade 0,124 e lixo zero: é texto de verdade e entra na busca
    n = q.nota(TABELA)
    assert q.LEGIBILIDADE_DO_PISO < n.legibilidade < q.LEGIBILIDADE_MINIMA and n.lixo == 0 and n.bom


def test_a_guarda_nao_troca_texto_bom_por_pior_e_troca_lixo_por_texto_bom():
    bom_maior = EDITAL + " Cláusula nova com o prazo de entrega e a forma de pagamento da nota."
    assert q.deve_trocar(None, EDITAL) == (True, "sem texto antigo")
    assert q.deve_trocar(EDITAL, EDITAL)[0] is False                       # o mesmo texto não é regravado
    assert q.deve_trocar(EDITAL, CID)[0] is False                          # lixo nunca entra
    assert q.deve_trocar(None, TYPE3)[0] is False                          # nem no lugar de nada
    assert q.deve_trocar(EDITAL, EDITAL[: len(EDITAL) // 2])[0] is False   # encolher mais de 10% não entra
    assert q.deve_trocar(EDITAL, bom_maior)[0] is True                     # maior e tão legível entra
    assert q.deve_trocar(EDITAL, TABELA * 3)[0] is False                   # bem menos legível e não maior que o edital não entra
    # o texto de fonte quebrada que já está no banco sai pelo texto bom do OCR, mesmo menor que ele
    assert q.deve_trocar(CID * 4, EDITAL[:500])[0] is True
    assert q.deve_trocar(TYPE3, EDITAL[:500])[0] is True


def test_melhor_fica_com_o_bom_e_depois_com_o_mais_legivel():
    assert q.melhor(CID, EDITAL) == EDITAL
    assert q.melhor(TABELA, EDITAL) == EDITAL
    assert q.melhor("", TYPE3, TABELA) == TABELA


# ---------------------------------------------------------------------------------------------------------
# 2- O mesmo código do Mac

def _script_do_mac():
    spec = importlib.util.spec_from_file_location("texto_do_portal_para_o_teste", SCRIPT_DO_MAC)
    mac = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mac)
    return mac


def test_o_script_do_mac_usa_as_funcoes_deste_modulo():
    # o PR 194 trouxe a medida e o comparador no script do Mac. Desde este PR elas moram aqui e o script as importa: o Mac e a nuvem
    # rodam o mesmo código, e não uma cópia que pode se afastar
    mac = _script_do_mac()
    for nome in ("legibilidade", "lixo", "pagina_ruim", "medida", "deve_enviar", "PALAVRAS_COMUNS", "LEGIBILIDADE_MINIMA", "QUEDA_ACEITA",
                 "ENCOLHIMENTO_ACEITO", "LIXO_MAXIMO", "GIROS", "GANHO_MINIMO_DO_GIRO"):
        assert getattr(mac, nome) is getattr(q, nome), nome
    assert "def legibilidade" not in SCRIPT_DO_MAC.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------
# 3- Os textos e os PDFs reais de Contagem

def _textos_reais():
    for arquivo in TEXTOS_REAIS:
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            d = json.loads(linha)
            if d.get("texto"):
                yield d


@pytest.mark.skipif(not TEXTOS_REAIS, reason="os textos reais de Contagem não estão nesta máquina")
def test_nos_textos_que_subiram_do_mac_so_os_de_fonte_quebrada_nao_sao_bons():
    # 19/12/2026: 377 textos subiram do Mac. Os 7 do pdftotext de fonte quebrada (compras 121, 125, 136 duas vezes, 156 e 163 de 2026
    # e 260 de 2025) são lixo e vão para a fila. A tabela de preços (91/2026), o ofício mal escaneado (77/2026) e os 57 OCR antigos
    # continuam bons.
    ruins = sorted((d["chave_compra"][-8:], d["sequencial_documento"], q.nota(d["texto"]).motivo)
                   for d in _textos_reais() if not q.nota(d["texto"]).bom)
    assert ruins == [("121/2026", 1, "fonte_quebrada"), ("125/2026", 1, "fonte_quebrada"), ("136/2026", 1, "fonte_quebrada"),
                     ("136/2026", 2, "fonte_quebrada"), ("156/2026", 1, "fonte_quebrada"), ("163/2026", 1, "fonte_quebrada"),
                     ("260/2025", 2, "fonte_quebrada")]


@pytest.mark.skipif(not TEXTOS_MEDIDOS.exists(), reason="o arquivo de medidas do Mac não está nesta máquina")
def test_nos_376_textos_que_o_mac_mediu_a_nota_concorda_com_a_medida_do_mac():
    linhas = [json.loads(linha) for linha in TEXTOS_MEDIDOS.read_text(encoding="utf-8").splitlines()]
    assert len(linhas) == 376
    for d in linhas:
        n = q.nota(d["texto"])
        assert n.bom is not n.ilegivel, (d["chave_compra"], d["sequencial_documento"])
        # a medida do arquivo foi feita com a lista de caracteres do lixo de antes: só o lixo muda, e no máximo 0,002
        assert (n.legibilidade, n.paginas, n.paginas_ruins, n.ilegivel) == (d["legibilidade"], d["paginas"], d["paginas_ruins"], d["ilegivel"])
        assert abs(n.lixo - d["lixo"]) <= 0.0021
    assert all(q.nota(d["texto"]).bom for d in linhas)   # o Mac refez os 7 de fonte quebrada por OCR


def _arquivo_real(cnpj: str, ano: int, seq: int, n: int) -> Path:
    nome = f"https:__pncp.gov.br_api_pncp_v1_orgaos_{cnpj}_compras_{ano}_{seq}_arquivos_{n}.bin"
    completo = PASTA_REAL / "arquivos_baixados_completos" / nome
    return completo if completo.exists() else PASTA_REAL / "arquivos_baixados" / nome


TYPE3_REAL = _arquivo_real("18715508000131", 2026, 156, 1)


@pytest.mark.skipif(not TYPE3_REAL.exists() or shutil.which("pdftotext") is None,
                    reason="o PDF da compra 156/2026 ou o pdftotext não estão nesta máquina")
def test_o_pdftotext_do_pdf_de_fonte_type3_nao_entra_como_bom():
    # o caso que a coordenação mediu em 19/12/2026: o pdftotext devolve lixo que não está vazio
    texto = subprocess.run(["pdftotext", "-layout", str(TYPE3_REAL), "-"], capture_output=True, text=True, check=True).stdout
    n = q.nota(texto)
    assert n.caracteres > 10_000 and not n.bom and n.motivo == "fonte_quebrada"
    assert q.deve_trocar(None, texto)[0] is False
