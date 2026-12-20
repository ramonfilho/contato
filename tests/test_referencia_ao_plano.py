"""A regra de texto que acha a linha do plano anual num edital (pacote 1 do item 9, 18/12/2026).

Tudo com trechos escritos à mão, sem nome de pessoa e sem documento de ninguém: nenhum edital entra no repositório. Nenhum teste
abre a internet."""
from __future__ import annotations

import io
import zipfile

import pytest

from contato import referencia_ao_plano as regra
from tests.pdf_apoio import pdf_de_teste

PLANO_26 = "18715508000131-0-000001/2026"
PLANO_25 = "18715508000131-0-000001/2025"
CABECALHO = "PREFEITURA MUNICIPAL DE EXEMPLO CNPJ 00.000.000/0001-00 Página 38 de 70 Edital 018/2026 "
CAFE = (f"{CABECALHO}3.2. Dados da contratação: 1. ID PCA no PNCP: {PLANO_26}; 2. ID do item no PCA: 208; "
        "3. Classe/Grupo: 2992734560 – CAFÉ, CHÁ E CHOCOLATE; 4. Identificador da Futura Contratação: sem número. "
        "Assinado por Fulano de Tal em 01/01/2026 12:00")


def uma(texto: str) -> regra.Referencia:
    achadas = regra.achar_referencias(texto)
    assert len(achadas) == 1, achadas
    return achadas[0]


def test_as_quatro_frases_do_edital_dao_o_plano_o_item_e_a_classe():
    r = uma(CAFE)
    assert (r.id_pca, r.ano_do_plano, r.itens, r.classe_codigo, r.grupo_codigo) == (PLANO_26, 2026, (208,), "2992734560", None)


def test_a_linha_guardada_so_tem_as_frases_da_citacao_sem_cabecalho_nem_assinatura():
    linha = uma(CAFE).linha
    assert "ID do item no PCA: 208" in linha and PLANO_26 in linha
    assert "PREFEITURA" not in linha and "Página" not in linha and "Assinado" not in linha and "Fulano" not in linha
    assert len(linha) <= regra.MAXIMO_DA_LINHA


def test_o_numero_da_frase_seguinte_nao_vira_item():
    r = uma(f"ID PCA no PNCP: {PLANO_26}; ID do item no PCA: 125. 4. Classe/Grupo: 1315408635 - PAPEL")
    assert r.itens == (125,)


def test_faixa_e_lista_de_itens():
    assert uma(f"ID PCA no PNCP: {PLANO_25} ID do item no PCA: 62 a 67").itens == (62, 63, 64, 65, 66, 67)
    assert uma(f"ID PCA no PNCP: {PLANO_25} ID do item no PCA: 62-64").itens == (62, 63, 64)
    assert uma(f"ID PCA no PNCP: {PLANO_25} ID do item no PCA: 10, 12 e 15 Objeto").itens == (10, 12, 15)


def test_classe_com_hifen_e_ano_e_o_grupo():
    r = uma(f"ID PCA no PNCP: {PLANO_26} ID do item no PCA: 549 Classe/Grupo: 160-2026")
    assert (r.grupo_codigo, r.classe_codigo, r.itens) == ("160-2026", None, (549,))


def test_a_futura_contratacao_traz_o_grupo():
    r = uma(f"ID PCA no PNCP: {PLANO_25} ID do item no PCA: 76 Classe/Grupo: 825893821 Identificador da Futura Contratação: 24-2025")
    assert (r.grupo_codigo, r.classe_codigo) == ("24-2025", "825893821")


def test_classe_grupo_sozinha_nao_diz_qual_linha_do_plano():
    assert regra.achar_referencias("Classe/Grupo: 2992734560 – CAFÉ") == []


def test_dois_planos_citados_no_mesmo_texto_sao_duas_citacoes_e_a_repeticao_vale_uma_vez():
    texto = (f"ID PCA no PNCP: {PLANO_26} ID do item no PCA: 5 \n\n ID PCA no PNCP: {PLANO_25} ID do item no PCA: 6 \n\n"
             f"ID PCA no PNCP: {PLANO_26} ID do item no PCA: 5")
    achadas = regra.achar_referencias(texto)
    assert [(a.id_pca, a.itens) for a in achadas] == [(PLANO_26, (5,)), (PLANO_25, (6,))]


def test_texto_sem_citacao_nao_acha_nada_e_acento_e_caixa_nao_atrapalham():
    assert regra.achar_referencias("Objeto: aquisição de café. Valor estimado R$ 10,00. Item 208 do lote 1.") == []
    assert uma(f"id pca no pncp: {PLANO_26} ID DO ITEM NO PCA: 7").itens == (7,)


def test_a_citacao_vai_para_o_dicionario_que_a_funcao_do_banco_recebe():
    d = uma(CAFE).como_dicionario()
    assert d["id_pca"] == PLANO_26 and d["itens"] == [208] and d["classe_codigo"] == "2992734560" and "linha" in d


# ---------- do arquivo para a situação ----------

def test_pdf_de_verdade_com_a_citacao_vira_citou(tmp_path):
    arquivo = pdf_de_teste(f"EDITAL 018/2026\nID PCA no PNCP: {PLANO_26}\nID do item no PCA: 208\nClasse/Grupo: 2992734560 - CAFE", tmp_path / "e.pdf")
    situacao, achadas = regra.situacao_e_referencias(arquivo.read_bytes())
    assert situacao == regra.CITOU and achadas[0].itens == (208,)


def test_pdf_com_texto_e_sem_citacao_vira_nao_citou(tmp_path):
    arquivo = pdf_de_teste("EDITAL 019/2026\nObjeto: compra de livros para a rede de ensino do municipio", tmp_path / "e.pdf")
    assert regra.situacao_e_referencias(arquivo.read_bytes()) == (regra.NAO_CITOU, [])


def test_pdf_de_imagem_vira_escaneado_sem_ocr():
    situacao, achadas = regra.situacao_e_referencias(b"%PDF-1.4 imagem", pdf=lambda corpo: "\f".join([" "] * 5))
    assert (situacao, achadas) == (regra.ESCANEADO, [])


def test_formato_desconhecido_vira_formato_nao_lido_e_pdf_quebrado_levanta():
    assert regra.situacao_e_referencias(b"GIF89a....") == (regra.FORMATO_NAO_LIDO, [])
    with pytest.raises(regra.ArquivoIlegivel):
        regra.situacao_e_referencias(b"%PDF-1.4 isto nao e um pdf")


def _zip(**arquivos: bytes) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for nome, corpo in arquivos.items():
            z.writestr(nome.replace("__", "/"), corpo)
    return saida.getvalue()


def test_docx_e_zip_com_pdf_dentro_sao_lidos(tmp_path):
    docx = _zip(**{"word__document.xml": f"<w:document><w:p><w:r><w:t>ID PCA no PNCP: {PLANO_26} ID do item no PCA: 3</w:t></w:r></w:p></w:document>".encode()})
    assert regra.situacao_e_referencias(docx)[0] == regra.CITOU
    pdf = pdf_de_teste(f"ID PCA no PNCP: {PLANO_26}\nID do item no PCA: 4", tmp_path / "e.pdf").read_bytes()
    situacao, achadas = regra.situacao_e_referencias(_zip(**{"edital.pdf": pdf, "foto.png": b"x"}))
    assert situacao == regra.CITOU and achadas[0].itens == (4,)
    assert regra.situacao_e_referencias(_zip(**{"foto.png": b"x"})) == (regra.FORMATO_NAO_LIDO, [])


def test_zip_com_mais_de_60_mib_declarados_nao_e_aberto():
    zeros = bytes(16 * 1024 * 1024)   # comprime a quase nada, mas declara 16 MiB cada um
    assert regra.situacao_e_referencias(_zip(**{f"p{n}.pdf": zeros for n in range(4)})) == (regra.FORMATO_NAO_LIDO, [])


def test_zip_com_dois_pdfs_nao_cria_pagina_vazia_entre_eles_nem_no_fim(tmp_path):
    # 20/12/2026: o pdfminer termina cada PDF com \f, e juntar os PDFs de dentro do ZIP deixava uma página vazia entre eles (35 páginas em vez de 34)
    from contato import partes_do_documento_da_compra as partes
    corpo = " ".join(f"palavra{n} do edital de exemplo com texto suficiente para a pagina nao ser vazia" for n in range(8))
    um = pdf_de_teste("\f".join(f"EDITAL {n}\n{corpo}" for n in range(3)), tmp_path / "a.pdf").read_bytes()
    dois = pdf_de_teste("\f".join(f"TERMO DE REFERENCIA {n}\n{corpo}" for n in range(2)), tmp_path / "b.pdf").read_bytes()
    soma = sum(len(partes.paginas_do_texto(regra.texto_do_arquivo(pdf).texto)) for pdf in (um, dois))
    assert soma == 5
    lido = regra.texto_do_arquivo(_zip(**{"a.pdf": um, "b.pdf": dois}))
    assert lido.situacao is None
    assert len(partes.paginas_do_texto(lido.texto)) == soma
    assert all(p.strip() for p in partes.paginas_do_texto(lido.texto))
    assert len(partes.paginas_do_texto(lido.texto)) == soma
    assert not any("sem texto legível" in (x.motivo or "") for x in partes.separar_em_partes(lido.texto))


def test_pdf_sozinho_continua_com_o_texto_do_pdfminer_sem_mudar():
    texto = "pagina um\fpagina dois\f"
    assert regra.texto_do_arquivo(b"%PDF-1.4 x", pdf=lambda _: texto).texto == texto


def test_zip_guarda_a_pagina_vazia_de_verdade_de_um_pdf_no_meio_e_no_fim(tmp_path):
    from contato import partes_do_documento_da_compra as partes
    corpo = " ".join(f"palavra{n} do edital de exemplo com texto suficiente para a pagina nao ser vazia" for n in range(8))
    com_folha_vazia = pdf_de_teste(f"EDITAL A\n{corpo}\f ", tmp_path / "a.pdf").read_bytes()
    normal = pdf_de_teste(f"TERMO B\n{corpo}", tmp_path / "b.pdf").read_bytes()
    n_vazio = len(partes.paginas_do_texto(regra.texto_do_arquivo(com_folha_vazia).texto))
    n_normal = len(partes.paginas_do_texto(regra.texto_do_arquivo(normal).texto))
    assert n_vazio == 2 and n_normal == 1
    no_meio = regra.texto_do_arquivo(_zip(**{"a.pdf": com_folha_vazia, "b.pdf": normal})).texto
    no_fim = regra.texto_do_arquivo(_zip(**{"a.pdf": normal, "b.pdf": com_folha_vazia})).texto
    for texto in (no_meio, no_fim):
        assert len(partes.paginas_do_texto(texto)) == n_vazio + n_normal
        achadas = partes.separar_em_partes(texto)
        assert any("sem texto legível" in (x.motivo or "") for x in achadas)
