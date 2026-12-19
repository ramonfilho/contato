"""O corte por artigo (contato/normas_corte.py), com amostras pequenas escritas aqui, sem os arquivos grandes do portfólio."""
import json

from contato import normas_corte as nc


def _tipos(excecoes):
    return [e["tipo"] for e in excecoes]


def test_corta_artigos_em_sequencia_com_capitulo():
    linhas = ["CAPÍTULO I Disposições", "Art. 1º Texto um.", "Parágrafo único. Mais.", "Art. 2º Texto dois."]
    registros, excecoes = nc.cortar(linhas)
    assert [r["artigo"] for r in registros] == ["1", "2"]
    assert "Parágrafo único" in "\n".join(registros[0]["linhas"])
    assert excecoes == []


def test_artigo_citado_fora_da_sequencia_vai_para_excecao_e_fica_no_texto():
    linhas = ["Art. 1º Um.", "Art. 2º Dois.", "Art. 7º Citado de outra lei.", "Art. 3º Três."]
    registros, excecoes = nc.cortar(linhas)
    assert [r["artigo"] for r in registros] == ["1", "2", "3"]
    assert _tipos(excecoes) == ["artigo_fora_da_sequencia"]
    assert "Citado de outra lei" in "\n".join(registros[1]["linhas"])


def test_salto_de_numeracao_so_vale_em_norma_sem_trecho_de_alteracao():
    # sem tolerância (norma que altera outras) o Art. 4 seria citação anexada ao 2
    registros, excecoes = nc.cortar(["Art. 1º A.", "Art. 2º B.", "Art. 4º D."])
    assert [r["artigo"] for r in registros] == ["1", "2"]
    assert _tipos(excecoes) == ["artigo_fora_da_sequencia"]


def test_salto_de_numeracao_vira_excecao():
    registros, excecoes = nc.cortar(["Art. 1º A.", "Art. 2º B.", "Art. 4º D."], tolerante=True)
    assert [r["artigo"] for r in registros] == ["1", "2", "4"]
    assert _tipos(excecoes) == ["salto_de_numeracao"]


def test_numero_repetido_vira_excecao():
    registros, excecoes = nc.cortar(["Art. 1º A.", "Art. 2º B.", "Art. 2º B de novo."])
    assert "artigo_repetido" in _tipos(excecoes)


def test_sem_artigo_1_nao_gera_registro():
    registros, _ = nc.cortar(["Considerando X.", "Texto solto."])
    assert registros == []


def test_decreto_md_com_integra_e_sem_integra(tmp_path):
    pasta = tmp_path / "decretos_contagem"
    pasta.mkdir()
    (pasta / "decreto_10_2020.md").write_text(
        "Ementa: X\nObservações: nada\nIntegra:\nArt. 1º Um.\nArt. 2º Dois.\n", encoding="utf-8")
    (pasta / "decreto_11_2020.md").write_text("Ementa: Y\nArt. 1º Um.\n", encoding="utf-8")
    (tmp_path / "modelos_contagem" / "lei").mkdir(parents=True)
    (tmp_path / "modelos_contagem" / "lei" / "l14133.htm").write_bytes(
        "<html><body><p>Art. 1º Lei um.</p><p>Art. 2º Lei dois.</p></body></html>".encode("cp1252"))
    registros, excecoes = nc.cortar_a_pasta(tmp_path)
    por_norma = {(r["norma"], r["numero"], r["artigo"]) for r in registros}
    assert ("lei", 14133, "2") in por_norma
    assert ("decreto", 10, "2") in por_norma
    assert ("decreto", 11, "1") in por_norma
    assert [e["tipo"] for e in excecoes if e["numero"] == 11] == ["sem_integra"]
    assert nc.conferir_contra_original(registros, tmp_path) == []


def test_decreto_revogado_marca_situacao(tmp_path):
    pasta = tmp_path / "decretos_contagem"
    pasta.mkdir()
    (pasta / "decreto_12_2020.md").write_text(
        "Observações:\nRevogado pelo Decreto 99\nEmenta: Z\nIntegra:\nArt. 1º Um.\n", encoding="utf-8")
    (tmp_path / "modelos_contagem" / "lei").mkdir(parents=True)
    (tmp_path / "modelos_contagem" / "lei" / "l14133.htm").write_bytes(b"<p>Art. 1 Lei.</p>")
    registros, _ = nc.cortar_a_pasta(tmp_path)
    assert [r["situacao"] for r in registros if r["norma"] == "decreto"] == ["revogado"]


def test_pdf_sem_extrator_vira_excecao(tmp_path, monkeypatch):
    pasta = tmp_path / "decretos_contagem"
    pasta.mkdir()
    (pasta / "decreto_13_2020.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "modelos_contagem" / "lei").mkdir(parents=True)
    (tmp_path / "modelos_contagem" / "lei" / "l14133.htm").write_bytes(b"<p>Art. 1 Lei.</p>")
    monkeypatch.setattr(nc, "texto_do_pdf", lambda caminho: None)
    registros, excecoes = nc.cortar_a_pasta(tmp_path)
    assert "pdf_sem_extrator" in _tipos(excecoes)
    assert not [r for r in registros if r["norma"] == "decreto"]


def test_conferencia_acusa_texto_que_nao_esta_no_original(tmp_path):
    (tmp_path / "a.md").write_text("Art. 1 texto verdadeiro", encoding="utf-8")
    ok = {"arquivo_origem": "a.md", "texto": "Art. 1  texto\nverdadeiro"}
    ruim = {"arquivo_origem": "a.md", "texto": "texto inventado"}
    assert nc.conferir_contra_original([ok, ruim], tmp_path) == [ruim]


def test_principal_grava_jsonl_e_excecoes(tmp_path):
    (tmp_path / "decretos_contagem").mkdir()
    (tmp_path / "modelos_contagem" / "lei").mkdir(parents=True)
    (tmp_path / "modelos_contagem" / "lei" / "l14133.htm").write_bytes(b"<p>Art. 1 Lei um.</p><p>Art. 2 Lei dois.</p>")
    saida, exc = tmp_path / "s.jsonl", tmp_path / "e.json"
    assert nc.principal([str(tmp_path), "--saida", str(saida), "--excecoes", str(exc)]) == 0
    linhas = [json.loads(x) for x in saida.read_text(encoding="utf-8").splitlines()]
    assert [x["artigo"] for x in linhas] == ["1", "2"]
    assert json.loads(exc.read_text(encoding="utf-8")) == []
