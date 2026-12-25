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


PAGINA = "documento de exemplo com texto suficiente para a pagina nao ser vazia " * 3


def _pdf(nome: str, tamanho: int = 0) -> bytes:
    return f"%PDF{nome} {PAGINA}".encode() + b" " * tamanho


def _le(corpo: bytes) -> regra.TextoLido:
    return regra.texto_do_arquivo(corpo, pdf=lambda c: c[4:].decode())


def test_o_documento_que_vem_num_zip_dentro_de_outro_zip_e_lido():
    """24/12/2026: há órgão que publica um ZIP com o ZIP do edital dentro. A leitura abre até 3 ZIPs, um dentro do outro."""
    edital = _pdf("EDITAL")
    dois = _zip(**{"anexos.ZIP": _zip(**{"edital.pdf": edital}), "termo.pdf": _pdf("TERMO")})
    assert _le(dois).situacao is None and "EDITAL" in _le(dois).texto and "TERMO" in _le(dois).texto
    fundo = edital
    for nivel in range(1, regra.NIVEIS_DE_ZIP + 2):
        fundo = _zip(**{"edital.pdf" if nivel == 1 else "dentro.zip": fundo})
        lido = _le(fundo)
        assert (lido.situacao, "EDITAL" in lido.texto) == ((None, True) if nivel <= regra.NIVEIS_DE_ZIP else (regra.FORMATO_NAO_LIDO, False)), nivel


def test_os_limites_valem_para_a_soma_e_o_que_esta_solto_e_lido_primeiro(monkeypatch):
    monkeypatch.setattr(regra.LimiteDoZip, "__init__", lambda self, arquivos=4, bytes=10_000, nivel=1: self.__dict__.update(arquivos=arquivos, bytes=bytes, nivel=nivel))
    # 4 arquivos ao todo: os 2 soltos primeiro, o ZIP de dentro conta 1, e sobra lugar para um dos dois dele
    lido = _le(_zip(**{"a.zip": _zip(**{"a1.pdf": _pdf("PRIMEIRO"), "a2.pdf": _pdf("SEGUNDO")}), "b.pdf": _pdf("TERCEIRO"), "c.pdf": _pdf("QUARTO")}))
    assert [nome in lido.texto for nome in ("PRIMEIRO", "SEGUNDO", "TERCEIRO", "QUARTO")] == [True, False, True, True] and lido.documentos_de_fora == 1
    assert lido.texto.index("PRIMEIRO") < lido.texto.index("TERCEIRO")                   # o texto sai na ordem dos nomes
    # o ZIP de dentro comprime a quase nada e declara mais do que sobrou: ele não é aberto, e o que está ao lado dele é
    pesado = io.BytesIO()
    with zipfile.ZipFile(pesado, "w", zipfile.ZIP_DEFLATED) as z:
        for nome in ("a1.pdf", "a2.pdf"):
            z.writestr(nome, _pdf("PRIMEIRO", 12_000))
    lido = _le(_zip(**{"a.zip": pesado.getvalue(), "b.pdf": _pdf("TERCEIRO")}))
    assert "PRIMEIRO" not in lido.texto and "TERCEIRO" in lido.texto and lido.documentos_de_fora == 1


def test_o_zip_grande_de_dentro_nao_impede_a_leitura_do_que_esta_solto():
    """O ZIP publicado com mais de 60 MB de documentos soltos não é aberto. O de dentro não entra nessa conta, senão um arquivo lido hoje deixaria de ser."""
    lido = _le(_zip(**{"edital.pdf": _pdf("EDITAL"), "fotos.zip": bytes(61 * 1024 * 1024)}))
    assert lido.situacao is None and "EDITAL" in lido.texto and lido.documentos_de_fora == 1


def test_o_que_ficou_sem_ler_num_zip_de_dentro_e_contado():
    """Quem grava o texto marca como cortado o arquivo que tem documento sem ler, e o ZIP de dentro não é exceção."""
    sem_ler = lambda **dentro: _le(_zip(**{"termo.pdf": _pdf("TERMO"), "a.zip": _zip(**dentro)})).documentos_de_fora  # noqa: E731
    assert sem_ler(**{"a1.pdf": _pdf("LIDO")}) == 0
    assert sem_ler(**{"a1.pdf": _pdf("LIDO"), "a2.rar": b"x", "a3.doc": b"x"}) == 2
    assert sem_ler(**{"a1.pdf": b"%PDF"}) == 1                                # só imagem: a leitura de imagem não alcança o ZIP de dentro
    assert sem_ler(**{"foto.png": b"x"}) == 1 and sem_ler(**{"a1.pdf": _pdf("LIDO") + b"\f"}) == 0


def test_o_zip_de_dentro_que_nao_abre_nao_derruba_o_documento_do_lado():
    lido = _le(_zip(**{"a.zip": b"PK quebrado", "b.zip": b"nem zip e", "termo.pdf": _pdf("TERMO")}))
    assert lido.situacao is None and "TERMO" in lido.texto and lido.documentos_de_fora == 2
    assert _le(_zip(**{"a.zip": b"PK quebrado"})).situacao == regra.FORMATO_NAO_LIDO


@pytest.mark.parametrize("estrago", ["senha", "compressão que o Python não abre", "conteúdo trocado"])
def test_o_zip_de_dentro_com_senha_nao_derruba_a_rodada(estrago):
    """25/12/2026: o ZIP com o edital solto e um ZIP com senha ao lado é lido hoje pelo leitor da noite. A senha levantava um erro que ele não esperava, e a rodada
    daquela noite e as seguintes paravam ali."""
    dentro = bytearray(_zip(**{"x.pdf": _pdf("SEGREDO")}))
    central = dentro.rindex(b"PK\x01\x02")
    if estrago == "senha":
        dentro[6] |= 1
        dentro[central + 8] |= 1
    elif estrago == "conteúdo trocado":
        dentro[dentro.index(b"SEGREDO")] ^= 1
    else:
        dentro[8] = dentro[central + 10] = 97
    lido = _le(_zip(**{"edital.pdf": _pdf("EDITAL"), "fechado.zip": bytes(dentro)}))
    assert lido.situacao is None and "EDITAL" in lido.texto and "SEGREDO" not in lido.texto and lido.documentos_de_fora == 1


def test_o_zip_que_se_diz_pdf_nao_abre_sem_fim():
    """O nome é dado de terceiro: um ZIP chamado de .pdf conta como mais um nível."""
    fundo = _pdf("EDITAL")
    for nivel in range(1, 8):
        fundo = _zip(**{"edital.pdf": fundo})
        assert ("EDITAL" in _le(fundo).texto) == (nivel <= regra.NIVEIS_DE_ZIP), nivel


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
    # no meio, a separação avisa que falta uma página. No fim, a folha em branco não tira texto de ninguém
    assert any("sem texto legível" in (x.motivo or "") for x in partes.separar_em_partes(no_meio))


# ---------- o arquivo misto: páginas de texto e páginas escaneadas no mesmo arquivo (23/12/2026) ----------

FRASES = " ".join(f"palavra{n} do edital de exemplo com texto suficiente" for n in range(8))


def pdf_de_paginas(*paginas: str) -> bytes:
    """Um PDF com uma página por item: "texto", "vazia", "imagem" (escaneada, com conteúdo), "branca" (folha em branco escaneada),
    "mascara" e "mascara_branca" (o escâner que guarda as letras no Mask), "brasao" (imagem em 1% da página) e "curvas"."""
    objetos: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]

    def novo(corpo: bytes) -> int:
        objetos.append(corpo)
        return len(objetos)

    def fluxo(campos: str, dados: bytes) -> int:
        return novo(f"<< {campos} /Length {len(dados)} >>\nstream\n".encode() + dados + b"\nendstream")

    def imagem(peso: int, resto: str = "") -> int:   # 1000 x 1400 pontos, com `peso` bytes no arquivo
        return fluxo(f"/Type /XObject /Subtype /Image /Width 1000 /Height 1400 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /DCTDecode {resto}", b"x" * peso)

    filhos = []
    for tipo in paginas:
        xobjeto, desenho = "", b""
        if tipo == "texto":
            linhas = [FRASES[i:i + 80] for i in range(0, len(FRASES), 80)]
            desenho = b"BT /F1 10 Tf 40 800 Td 14 TL " + b" ".join(f"({l}) Tj T*".encode() for l in linhas) + b" ET"
        elif tipo == "curvas":
            desenho = b" ".join(b"%d 100 m %d 110 %d 120 %d 100 c S" % (x, x, x + 3, x + 5) for x in range(10, 210))
        elif tipo != "vazia":
            mascara = {"mascara": 5000, "mascara_branca": 90}.get(tipo)
            resto = "" if mascara is None else "/Mask %d 0 R" % fluxo(
                "/Type /XObject /Subtype /Image /Width 1600 /Height 2300 /ImageMask true /BitsPerComponent 1 /Filter /JBIG2Decode", b"m" * mascara)
            numero = imagem({"branca": 2000, "mascara": 2000, "mascara_branca": 7000}.get(tipo, 100_000), resto)
            xobjeto = f"/XObject << /Im1 {numero} 0 R >>"
            desenho = b"q 60 0 0 80 0 0 cm /Im1 Do Q" if tipo == "brasao" else b"q 595 0 0 842 0 0 cm /Im1 Do Q"
        conteudo = fluxo("", desenho)
        filhos.append(novo(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> {xobjeto} >> "
                           f"/Contents {conteudo} 0 R >>".encode()))
    objetos[1] = f"<< /Type /Pages /Kids [{' '.join(f'{n} 0 R' for n in filhos)}] /Count {len(filhos)} >>".encode()
    saida, posicoes = b"%PDF-1.4\n", []
    for n, corpo in enumerate(objetos, 1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n" % n + corpo + b"\nendobj\n"
    xref = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1) + b"".join(b"%010d 00000 n \n" % p for p in posicoes)
    return saida + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, xref)


def paginas_a_ler(corpo: bytes) -> list[tuple]:
    return [(p.pagina, p.de_dentro, p.pagina_de_dentro) for p in regra.texto_do_arquivo(corpo).paginas_sem_texto]


def test_o_pdf_misto_guarda_o_texto_e_diz_quais_paginas_faltam_ler():
    corpo = pdf_de_paginas("texto", "imagem", "texto", "curvas", "mascara")
    lido = regra.texto_do_arquivo(corpo)
    assert lido.situacao is None and lido.texto == regra.texto_do_pdf(corpo) and "palavra7" in lido.texto
    assert paginas_a_ler(corpo) == [(2, None, 0), (4, None, 0), (5, None, 0)]
    assert regra.situacao_e_referencias(corpo) == (regra.NAO_CITOU, [])


def test_a_pagina_vazia_a_folha_em_branco_escaneada_e_o_brasao_nao_vao_para_a_leitura_de_imagem():
    assert paginas_a_ler(pdf_de_paginas("texto", "vazia", "branca", "mascara_branca", "brasao")) == []


def test_uma_pagina_de_texto_no_meio_de_muitas_escaneadas_nao_se_perde_na_media():
    # pela média do arquivo (menos de 50 caracteres por página) este PDF era "escaneado", e o texto da primeira página saía fora
    corpo = pdf_de_paginas("texto", *["imagem"] * 11)
    lido = regra.texto_do_arquivo(corpo)
    assert lido.situacao is None and "palavra7" in lido.texto and len(lido.paginas_sem_texto) == 11
    inteiro = regra.texto_do_arquivo(pdf_de_paginas("imagem", "imagem", "vazia"))
    assert inteiro.situacao == regra.ESCANEADO and inteiro.paginas_sem_texto == ()


def test_o_zip_segue_a_mesma_regra_e_aponta_a_pagina_do_pdf_de_dentro():
    corpo = _zip(**{"a.pdf": pdf_de_paginas("imagem", "imagem"), "b.pdf": pdf_de_paginas("texto", "imagem"), "c.pdf": pdf_de_paginas("texto")})
    lido = regra.texto_do_arquivo(corpo)
    assert lido.situacao is None and len(regra.paginas_do_texto(lido.texto)) == 5
    assert paginas_a_ler(corpo) == [(1, "a.pdf", 1), (2, "a.pdf", 2), (4, "b.pdf", 2)]
    # a leitura de imagem não alcança o ZIP de dentro: a página escaneada dele fica vazia no lugar dela, e os dois documentos contam como sem ler
    aninhado = _zip(**{"a.zip": _zip(**{"x.pdf": pdf_de_paginas("texto", "imagem"), "y.zip": _zip(**{"z.pdf": pdf_de_paginas("imagem")})}), "b.pdf": pdf_de_paginas("texto", "imagem")})
    lido_aninhado = regra.texto_do_arquivo(aninhado)
    assert paginas_a_ler(aninhado) == [(4, "b.pdf", 2)] and lido_aninhado.documentos_de_fora == 2 and len(regra.paginas_do_texto(lido_aninhado.texto)) == 4
    assert regra.texto_do_arquivo(_zip(**{"a.zip": _zip(**{"z.pdf": pdf_de_paginas("imagem")})})).situacao == regra.FORMATO_NAO_LIDO
    assert [regra.pagina_tem_texto(p) for p in regra.paginas_do_texto(lido.texto)] == [False, False, True, False, True]
    assert regra.texto_do_arquivo(_zip(**{"a.pdf": pdf_de_paginas("imagem")})).situacao == regra.ESCANEADO


def test_a_pagina_que_nao_da_para_conferir_conta_como_escaneada():
    lido = regra.texto_do_arquivo(b"%PDF-1.4 quebrado", pdf=lambda _: FRASES + "\f\f")
    assert [p.pagina for p in lido.paginas_sem_texto] == [2]


# ---------- o ZIP com documentos que a leitura não abre (24/12/2026) ----------

def test_o_zip_com_mais_documentos_do_que_a_leitura_abre_diz_quantos_ficaram_de_fora():
    # antes disso o ZIP de 23 documentos entrava com 20, e nada dizia que o texto não estava inteiro
    pdf = pdf_de_paginas("texto")
    inteiro = regra.texto_do_arquivo(_zip(**{f"p{n:02d}.pdf": pdf for n in range(regra.MAXIMO_NO_ZIP)}))
    assert inteiro.documentos_de_fora == 0 and regra.aviso_dos_de_fora(inteiro.documentos_de_fora) is None
    lido = regra.texto_do_arquivo(_zip(**{f"p{n:02d}.pdf": pdf for n in range(regra.MAXIMO_NO_ZIP + 3)}))
    assert len(regra.paginas_do_texto(lido.texto)) == regra.MAXIMO_NO_ZIP and lido.documentos_de_fora == 3
    assert regra.aviso_dos_de_fora(3) == "3 documento(s) de dentro do arquivo compactado ficaram sem ler"
    assert regra.texto_do_arquivo(pdf).documentos_de_fora == 0


@pytest.mark.parametrize("nomes, lidos, de_fora", [
    (["a.pdf", "b.docx"], ["a.pdf", "b.docx"], 0),
    (["a.pdf", "planta.dwg", "foto.png", "orcamento.xlsx", "leia.txt"], ["a.pdf"], 0),        # a planilha e o desenho não têm texto a separar
    (["a.pdf", "anexo.doc", "minuta.rtf", "projetos.zip", "mapas.rar"], ["a.pdf"], 4),
    (["TR/termo.pdf", "TR/termo.docx", "TR/Termo.DOC"], ["TR/termo.pdf"], 0),                  # o Word do PDF que já foi lido é o mesmo documento
    (["TR/termo.pdf", "ETP/termo.docx"], ["TR/termo.pdf"], 1),                                 # o mesmo nome em outra pasta é outro documento
    (["a.pdf", "~$a.docx", "TR/~$b.docx", "__MACOSX/._a.pdf", ".oculto.pdf"], ["a.pdf"], 0)])  # as sobras do Word e do macOS
def test_so_o_documento_com_texto_conta_como_deixado_de_fora(nomes, lidos, de_fora):
    assert regra.documentos_sem_ler(nomes, lidos) == de_fora
