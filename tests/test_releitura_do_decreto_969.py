"""O Decreto 969/2023 sai do PDF e entra em texto, com a página do portal, para a varredura reler todas as normas de Contagem (Decisão 105)."""
import json

from contato import atualizacao_da_noite as an
from contato import normas_atualizacao as na
from contato import normas_corte, normas_por_artigo

PDF = "decreto_969_2023_pdf_do_portal.pdf"
MD = "decreto_969_2023.md"


def test_todo_arquivo_da_semente_tem_o_link_que_a_varredura_relê():
    pasta = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS
    for p in normas_corte.arquivos_das_normas(pasta):
        assert p.suffix == ".md" and "/legislacao/view/" in p.read_text(encoding="utf-8"), p.name


def test_o_pdf_do_estado_vai_para_anteriores_quando_o_texto_chega(tmp_path):
    estado = tmp_path / "estado"
    an.semeia(estado)
    pasta = estado / an.PASTA_DOS_DECRETOS / na.PASTA_DOS_DECRETOS
    (pasta / MD).unlink()
    (pasta / PDF).write_bytes(b"%PDF-1.4")
    assert an.semeia_o_que_falta(estado) == [MD]
    assert not (pasta / PDF).exists()
    assert (pasta / na.PASTA_DOS_ANTERIORES / PDF).read_bytes() == b"%PDF-1.4"
    assert [p.name for p in normas_corte.arquivos_das_normas(pasta) if "_969_" in p.name] == [MD]
    assert an.semeia_o_que_falta(estado) == []


def test_o_16_tem_as_duas_redacoes_e_o_17_e_o_19_ficam_revogados():
    arquivo = an.SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DOS_REGISTROS
    linhas = [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]
    linhas = [normas_por_artigo.conferir_linha(x, "linha") for x in linhas if (x["norma"], x["numero"], x["ano"]) == ("decreto", 969, 2023)]
    situacoes = [(x["artigo"], x["decisao"].situacao, x["decisao"].por_norma) for x in normas_por_artigo.classificar(linhas)]
    assert len(situacoes) == 25
    assert [s for s in situacoes if s[1] != "vigente"] == [
        ("16", "substituida", "Decreto 1.797/2025, art. 1º"), ("17", "revogada", "Decreto 1.797/2025, art. 2º"),
        ("19", "revogada", "Decreto 1.797/2025, art. 2º")]
