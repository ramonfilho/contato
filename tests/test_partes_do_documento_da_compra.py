"""A separação do PDF de uma compra em partes (passo 0, item 0.1.3 do fluxo da compra, 19/12/2026).

Duas partes. A primeira usa trechos pequenos e inventados e prova cada regra. A segunda compara o código com a separação feita à mão,
lendo cada documento, de 9 PDFs com texto da cópia local da leitura de Contagem (os 6 escaneados da mesma comparação dependem do
tesseract e ficam fora do teste), e é pulada na máquina que não tem a pasta. Nenhum teste abre a internet, chama modelo ou toca a nuvem."""
from __future__ import annotations

import itertools
import shutil
import sys
from pathlib import Path

import pytest

from contato import partes_do_documento_da_compra as p

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import separa_partes_dos_pdfs as script

CAB = "PREFEITURA MUNICIPAL DE EXEMPLO\nSECRETARIA DE TESTE"
PALAVRAS = ["caderno", "mesa", "cadeira", "ponte", "praça", "escola", "lanterna", "janela", "parede", "telhado", "canteiro", "jardim", "martelo", "tinta",
            "pincel", "corda", "balde", "escada", "carrinho", "lona", "cimento", "areia", "brita", "tijolo", "porta", "fechadura", "lâmpada", "tomada", "fio"]
_VEZ = itertools.count()
# O edital prova pelo texto que é edital: a errata e a ratificação também trazem o número da compra no alto da página.
DO_EDITAL = ("O Município torna público o certame, cujo objeto está abaixo. Poderão participar os interessados que enviarem proposta.\n"
             "Na sessão pública vêm os lances, depois a habilitação e os recursos administrativos, e cabem impugnação e esclarecimentos.")


def _enche(linhas: int = 5) -> str:
    """Linhas de corpo que não se repetem entre as páginas (a que se repete vira cabeçalho), com letras bastantes para a parte não ser folha de rosto."""
    return "\n".join("o quadro mostra " + " e ".join(PALAVRAS[(n * k + k) % len(PALAVRAS)] for k in (1, 7, 11, 13, 17, 19, 23)) + f" na ordem {chr(97 + n % 26)}{chr(97 + n // 26 % 26)}"
                     for n in itertools.islice(_VEZ, linhas))


def _pagina(*linhas: str) -> str:
    return CAB + "\n" + "\n".join(linhas) + "\n" + _enche()


def _edital(*linhas: str) -> str:
    return _pagina(*linhas, DO_EDITAL)


def _texto(*paginas: str) -> str:
    return "\f".join(paginas)


def _resumo(partes):
    return [(x.tipo, x.pagina_inicial, x.pagina_final) for x in partes]


def test_edital_termo_anexos_e_minuta_cada_um_na_sua_pagina():
    texto = _texto(
        _edital("PREGÃO ELETRÔNICO NÚMERO 008/2026"), _pagina("1. DO OBJETO"), _pagina("2. DA PARTICIPAÇÃO"),
        _pagina("ANEXO I – TERMO DE REFERÊNCIA", "1. OBJETO"), _pagina("2. JUSTIFICATIVA"),
        _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"),
        _pagina("ANEXO III – MINUTA DE CONTRATO", "CLÁUSULA PRIMEIRA"), _pagina("CLÁUSULA SEGUNDA"))
    partes = p.separar_em_partes(texto)
    assert _resumo(partes) == [(p.EDITAL, 1, 3), (p.TERMO_DE_REFERENCIA, 4, 5), (p.ANEXO, 6, 6), (p.MINUTA_DE_CONTRATO, 7, 8)]
    assert [x.separacao for x in partes] == [p.SEGURA] * 4
    assert partes[1].titulo == "ANEXO I – TERMO DE REFERÊNCIA"
    assert partes[0].titulo == "PREGÃO ELETRÔNICO NÚMERO 008/2026"


def test_pagina_que_lista_os_anexos_nao_abre_parte():
    lista = _pagina("ANEXO I – TERMO DE REFERÊNCIA;", "ANEXO II – MODELO DE PROPOSTA;", "ANEXO III – MINUTA DO CONTRATO;")
    texto = _texto(_pagina("EDITAL 015/2026"), lista, _pagina("ANEXO I – TERMO DE REFERÊNCIA"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 2), (p.TERMO_DE_REFERENCIA, 3, 3)]


def test_sumario_nao_abre_parte():
    texto = _texto(_pagina("EDITAL 015/2026"), _pagina("SUMÁRIO", "ANEXO I – TERMO DE REFERÊNCIA"), _pagina("1. OBJETO"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 3)]


def test_frase_do_corpo_que_comeca_por_termo_de_referencia_nao_e_titulo():
    texto = _texto(_pagina("EDITAL 015/2026"), _pagina("Termo de Referência, que não possuam registro de sanção que impeça a", "contratação."))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 2)]


def test_anexo_com_virgula_depois_do_numeral_e_frase():
    texto = _texto(_pagina("EDITAL 015/2026"), _pagina("ANEXO III, integrante deste Edital, observadas as condições"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 2)]


def test_anexo_da_minuta_com_numeral_que_ja_abriu_parte_fica_dentro_da_minuta():
    texto = _texto(_pagina("EDITAL 015/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA"), _pagina("ANEXO IX – MINUTA DE CONTRATO"),
                   _pagina("CLÁUSULA PRIMEIRA"), _pagina("ANEXO I", "UNIDADES COM HORÁRIO ESTENDIDO"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.MINUTA_DE_CONTRATO, 3, 5)]


def test_titulo_do_mesmo_tipo_da_parte_aberta_nao_divide_estudo_tecnico():
    paginas = [_pagina("ESTUDO TÉCNICO PRELIMINAR", "1. INTRODUÇÃO")] + [_pagina(f"{n}. SEÇÃO") for n in range(2, 6)]
    paginas[3] = _pagina("ESTUDO TÉCNICO PRELIMINAR", "UNIDADE SOLICITANTE")
    partes = p.separar_em_partes(_texto(*paginas))
    assert _resumo(partes) == [(p.ESTUDO_TECNICO, 1, 5)]


def test_anexo_chamado_termo_de_referencia_ou_estudo_tem_o_tipo_do_titulo():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO II - TERMO DE REFERÊNCIA"), _pagina("ANEXO III – ESTUDO TÉCNICO PRELIMINAR"),
                   _pagina("ANEXO IV", "MINUTA DO CONTRATO"))
    assert [x.tipo for x in p.separar_em_partes(texto)] == [p.EDITAL, p.TERMO_DE_REFERENCIA, p.ESTUDO_TECNICO, p.MINUTA_DE_CONTRATO]


def test_titulo_do_anexo_na_linha_de_baixo_vira_titulo_inteiro():
    partes = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO I", "TERMO DE REFERÊNCIA")))
    assert partes[1].tipo == p.TERMO_DE_REFERENCIA and partes[1].titulo == "ANEXO I TERMO DE REFERÊNCIA"


def test_primeira_pagina_sem_titulo_fica_nao_identificada_e_duvidosa_sem_adivinhar_pelo_conteudo():
    texto = _texto(_pagina("1. OBJETO", "Contratação de empresa para fornecer uniformes, conforme edital e termo de referência"), _pagina("2. VALOR"))
    (parte,) = p.separar_em_partes(texto)
    assert (parte.tipo, parte.separacao, parte.titulo) == (p.NAO_IDENTIFICADA, p.DUVIDOSA, None)
    assert "primeira página" in parte.motivo


def test_titulo_que_se_repete_em_todas_as_paginas_e_o_titulo_do_documento():
    paginas = [_pagina("TERMO DE REFERÊNCIA", f"{n}. SEÇÃO") for n in range(1, 6)]
    assert _resumo(p.separar_em_partes(_texto(*paginas))) == [(p.TERMO_DE_REFERENCIA, 1, 5)]


def test_cabecalho_com_anexo_repetido_nao_abre_uma_parte_por_pagina():
    paginas = [_pagina("ANEXO I – PROJETO BÁSICO", f"{n}. SEÇÃO") for n in range(1, 6)]
    paginas[3] = _pagina("ANEXO I – PROJETO BÁSICO", "15.1 ANEXO I.I - MAPA DO MUNICÍPIO")
    assert _resumo(p.separar_em_partes(_texto(*paginas))) == [(p.TERMO_DE_REFERENCIA, 1, 5)]


def test_titulo_abaixo_das_tres_primeiras_linhas_e_duvidoso():
    texto = _texto(_pagina("EDITAL 1/2026"), "a primeira linha da página tem texto\na segunda também tem o seu\nlinha c\nlinha d\nANEXO V – DECLARAÇÃO DO PORTE\n" + _enche())
    segunda = p.separar_em_partes(texto)[1]
    assert (segunda.tipo, segunda.separacao) == (p.ANEXO, p.DUVIDOSA) and "linha 5" in segunda.motivo


def test_tipo_que_vem_de_frase_e_duvidoso():
    texto = _texto(_pagina("1. INTRODUÇÃO", "O presente Estudo Técnico Preliminar foi elaborado em conformidade com a Lei"), _pagina("2. NECESSIDADE"))
    (parte,) = p.separar_em_partes(texto)
    assert (parte.tipo, parte.separacao) == (p.ESTUDO_TECNICO, p.DUVIDOSA) and "frase" in parte.motivo


def test_titulo_colado_ao_logotipo_pela_leitura_por_imagem_e_duvidoso():
    texto = _texto(_pagina("EDITAL 1/2026"), "REFEITURA DE (()Transcon coNTAGEM ANEXO | - QUALIFICAÇÃO DO VISTORIADOR\n1. CONDIÇÕES com texto bastante para a página não ficar vazia")
    segunda = p.separar_em_partes(texto)[1]
    assert (segunda.tipo, segunda.separacao) == (p.ANEXO, p.DUVIDOSA)


def test_numero_de_secao_antes_de_anexo_nao_e_ruido_de_leitura():
    texto = _texto(_pagina("TERMO DE REFERÊNCIA"), _pagina("15.1 ANEXO I.I - MAPA DO MUNICÍPIO"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.TERMO_DE_REFERENCIA, 1, 2)]


def test_pagina_sem_texto_dentro_da_parte_deixa_a_separacao_duvidosa():
    texto = _texto(_pagina("EDITAL 1/2026"), "   ", _pagina("2. DO OBJETO"))
    (parte,) = p.separar_em_partes(texto)
    assert parte.separacao == p.DUVIDOSA and "sem texto" in parte.motivo


# Regra versão 2 (19/12/2026): os cinco tipos de erro que a medição em 15 PDFs novos achou.
def _corpo(n: int = 6) -> str:
    return "\n".join(f"{i}. cláusula com texto de corpo da página para não ficar vazia" for i in range(n))


def test_titulo_de_anexo_no_meio_da_pagina_abre_parte_duvidosa():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("2. DA PARTICIPAÇÃO"),
                   f"{CAB}\n{_corpo()}\nANEXO I - TERMO DE REFERÊNCIA\n1. OBJETO do termo com texto bastante\n", _pagina("2. JUSTIFICATIVA"))
    edital, termo = p.separar_em_partes(texto)
    # a página 3 é das duas partes: o edital vai até o título, e o termo começa nele (versão 4)
    assert (edital.tipo, edital.pagina_final, termo.tipo, termo.pagina_inicial) == (p.EDITAL, 3, p.TERMO_DE_REFERENCIA, 3)
    assert termo.separacao == p.DUVIDOSA and "linha" in termo.motivo


def test_dois_titulos_na_mesma_pagina_viram_duas_partes_duvidosas_que_dividem_a_pagina():
    # o ANEXO IV abre a página 2 e o ANEXO V fecha a mesma página: duas partes, as duas na página 2, as duas duvidosas
    texto = _texto(_edital("EDITAL 1/2026"), f"{CAB}\nANEXO IV - DECLARAÇÃO A\n{_corpo()}\nANEXO V - DECLARAÇÃO B\n", _pagina("3. texto do anexo cinco"))
    edital, quatro, cinco = p.separar_em_partes(texto)
    assert [x.tipo for x in (edital, quatro, cinco)] == [p.EDITAL, p.ANEXO, p.ANEXO]
    assert (edital.pagina_final, quatro.pagina_inicial, quatro.pagina_final, cinco.pagina_inicial, cinco.pagina_final) == (1, 2, 2, 2, 3)
    assert edital.separacao == p.SEGURA
    assert quatro.separacao == cinco.separacao == p.DUVIDOSA and "dividida" in quatro.motivo and "dividida" in cinco.motivo


def test_referencia_a_anexo_no_corpo_nao_abre_nem_estraga_parte():
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("2. conforme o Anexo I deste Edital."), _pagina("Anexo II - Termo de Referência, deste edital;"))
    (edital,) = p.separar_em_partes(texto)
    assert (edital.separacao, edital.pagina_final) == (p.SEGURA, 3)


def test_frase_do_corpo_que_comeca_com_termo_de_referencia_nao_abre_parte():
    texto = _texto(_pagina("TERMO DE REFERÊNCIA"), _pagina("9.7.1 nas condições estabelecidas neste", "Termo de Referência e no Contrato Administrativo.", "9.7.2 Exercer"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.TERMO_DE_REFERENCIA, 1, 2)]


def test_texto_ilegivel_do_pdf_e_pagina_sem_texto_e_deixa_a_parte_duvidosa():
    lixo = "\x01\x02ab\x03\x04 \x05\x06cd\x0e\x0f " * 10
    assert p.pagina_ilegivel(lixo) and p.pagina_ilegivel("texto (cid:12)(cid:13)(cid:14)(cid:15)(cid:16)(cid:17)(cid:18)(cid:19) " * 3)
    assert not p.pagina_ilegivel(_pagina("TERMO DE REFERÊNCIA", "1. OBJETO: aquisição de materiais conforme o edital."))
    (parte,) = p.separar_em_partes(_texto(lixo, lixo))
    assert (parte.tipo, parte.separacao) == (p.NAO_IDENTIFICADA, p.DUVIDOSA) and "sem texto legível" in parte.motivo


def test_titulo_de_tipo_colado_ao_logotipo_na_primeira_linha():
    texto = _texto("és CONTAGEM Sus TERMO DE REFERÊNCIA / PROJETO BÁSICO\nSIMPLIFICADO\n" + _corpo(), "és CONTAGEM Sus TERMO DE REFERÊNCIA / PROJETO BÁSICO\n" + _corpo())
    (parte,) = p.separar_em_partes(texto)
    assert (parte.tipo, parte.pagina_final, parte.separacao) == (p.TERMO_DE_REFERENCIA, 2, p.DUVIDOSA)


def test_frase_em_maiusculas_antes_do_titulo_nao_e_ruido_de_logotipo():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("CONFORME ESTABELECIDO NO TERMO DE REFERÊNCIA"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 2)]


def test_ata_de_registro_de_precos_tem_tipo_proprio():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO IX – MINUTA DA ATA DE REGISTRO DE PREÇOS", "1. texto"), _pagina("ATA DE REGISTRO DE PREÇOS Nº 3/2026"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 1), (p.ATA_DE_REGISTRO_DE_PRECOS, 2, 3)]
    assert p.ATA_DE_REGISTRO_DE_PRECOS in p.TIPOS and p.VERSAO_DA_REGRA == "4"


def test_texto_longo_sem_paginas_e_duvidoso():
    (parte,) = p.separar_em_partes("EDITAL 1/2026\n" + "palavra " * 2000)
    assert parte.separacao == p.DUVIDOSA and "sem separação de páginas" in parte.motivo


def test_aviso_de_dispensa_sem_o_de_e_minuta_do_edital_sao_edital_e_minuta_de_termo_de_coleta_e_anexo():
    assert p.separar_em_partes(_texto(_pagina("AVISO DISPENSA ELETRÔNICA N.º 038/2025")))[0].tipo == p.EDITAL
    assert p.separar_em_partes(_texto(_pagina("MINUTA DO EDITAL DE LICITAÇÃO NÚMERO 147/2025")))[0].tipo == p.EDITAL
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO XI Minuta De Termo De Coleta"))
    assert p.separar_em_partes(texto)[1].tipo == p.ANEXO


def test_titulo_sem_acento_e_em_minuscula_tambem_vale():
    texto = _texto(_pagina("edital 1/2026"), _pagina("Anexo II - Termo de Referencia"))
    assert [x.tipo for x in p.separar_em_partes(texto)] == [p.EDITAL, p.TERMO_DE_REFERENCIA]


def test_texto_vazio_nao_tem_partes_e_o_ff_final_nao_vira_pagina():
    assert p.separar_em_partes("") == [] and p.separar_em_partes("  \f ") == []
    assert len(p.paginas_do_texto("a\fb\f")) == 2


def test_texto_da_parte_devolve_so_as_paginas_dela_separadas_por_ff():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", "AAA"), _pagina("BBB"), _pagina("ANEXO II – PROPOSTA"))
    termo = p.separar_em_partes(texto)[1]
    recorte = p.texto_da_parte(texto, termo)
    assert recorte.count("\f") == 1 and "AAA" in recorte and "BBB" in recorte and "PROPOSTA" not in recorte


def test_parte_vira_dicionario_com_os_campos_do_pedido():
    parte = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026")))[0].como_dicionario()
    assert set(parte) == {"tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo"} and parte["tipo"] in p.TIPOS


def test_script_le_o_nome_do_arquivo_do_portal_e_recusa_o_que_nao_e_pdf(tmp_path):
    achou = script.NOME.search("https:__pncp.gov.br_api_pncp_v1_orgaos_08435854000102_compras_2025_11_arquivos_5.bin")
    assert achou.groups() == ("08435854000102", "2025", "11", "5")
    zip_ = tmp_path / "a.bin"
    zip_.write_bytes(b"PK\x03\x04qualquer coisa")
    assert script.texto_do_arquivo(zip_, False, None) is None


# ---------- a comparação com a separação feita à mão (cópia local de Contagem) ----------

PASTA_REAL = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18/arquivos_baixados"
COPIA_REAL = pytest.mark.skipif(not PASTA_REAL.exists() or not shutil.which("pdftotext"), reason="a cópia local da leitura de Contagem, ou o pdftotext, não está nesta máquina")
CNPJ_PREFEITURA, CNPJ_TRANSCON = "18715508000131", "08435854000102"
# (cnpj, ano, número da compra, sequencial do arquivo) -> partes lidas à mão ANTES de rodar o código: (tipo, página inicial, página final)
A_MAO = {
    (CNPJ_PREFEITURA, 2026, 37, 1): [("edital", 1, 30), ("termo_de_referencia", 31, 57), ("anexo", 58, 59), ("anexo", 60, 60), ("anexo", 61, 61),
                                     ("anexo", 62, 62), ("anexo", 63, 63), ("anexo", 64, 64), ("anexo", 65, 65), ("minuta_de_contrato", 66, 83)],
    (CNPJ_PREFEITURA, 2026, 99, 1): [("edital", 1, 34), ("termo_de_referencia", 35, 35), ("anexo", 36, 36), ("minuta_de_contrato", 37, 46),
                                     ("anexo", 47, 47), ("anexo", 48, 48), ("anexo", 49, 49)],
    (CNPJ_TRANSCON, 2025, 11, 5): [("edital", 1, 18), ("anexo", 19, 20), ("termo_de_referencia", 21, 21), ("anexo", 22, 22), ("minuta_de_contrato", 23, 33)],
    (CNPJ_PREFEITURA, 2026, 149, 2): [("termo_de_referencia", 1, 117)],
    (CNPJ_PREFEITURA, 2026, 54, 7): [("termo_de_referencia", 1, 18)],
    (CNPJ_PREFEITURA, 2026, 132, 8): [("estudo_tecnico", 1, 33)],
    (CNPJ_PREFEITURA, 2026, 16, 1): [("edital", 1, 13), ("anexo", 14, 16), ("termo_de_referencia", 17, 38), ("anexo", 39, 40), ("anexo", 41, 41),
                                     ("anexo", 42, 42), ("minuta_de_contrato", 43, 52)],
    (CNPJ_PREFEITURA, 2026, 166, 1): [("nao_identificada", 1, 1)],
    # os 15 PDFs da medição de 19/12/2026 (separados à mão antes de rodar o código) viraram caso de teste na regra versão 2. Os escaneados e o
    # de fonte Type 3 dependem do tesseract e ficam fora, e o 2026_104_1 tem teste próprio, porque dois anexos dividem página
    (CNPJ_PREFEITURA, 2026, 62, 1): [("edital", 1, 33), ("termo_de_referencia", 34, 34), ("anexo", 35, 35), ("anexo", 36, 36),
                                     ("minuta_de_contrato", 37, 48), ("anexo", 49, 49), ("anexo", 50, 50), ("anexo", 51, 51)],
    (CNPJ_PREFEITURA, 2026, 160, 2): [("termo_de_referencia", 1, 29)],
    (CNPJ_PREFEITURA, 2026, 64, 3): [("termo_de_referencia", 1, 71)],
    (CNPJ_TRANSCON, 2026, 3, 9): [("estudo_tecnico", 1, 53)],
    (CNPJ_TRANSCON, 2026, 3, 1): [("edital", 1, 29), ("termo_de_referencia", 30, 30), ("anexo", 31, 31), ("anexo", 32, 37), ("minuta_de_contrato", 38, 52)],
    (CNPJ_PREFEITURA, 2026, 44, 1): [("edital", 1, 13), ("anexo", 14, 15), ("termo_de_referencia", 16, 35), ("anexo", 36, 36), ("minuta_de_contrato", 37, 47)],
    (CNPJ_PREFEITURA, 2026, 79, 1): [("edital", 1, 13 + 4), ("anexo", 18, 19), ("termo_de_referencia", 20, 20), ("anexo", 21, 22), ("minuta_de_contrato", 23, 33)],
}


def _arquivo(cnpj, ano, numero, sequencial):
    return PASTA_REAL / f"https:__pncp.gov.br_api_pncp_v1_orgaos_{cnpj}_compras_{ano}_{numero}_arquivos_{sequencial}.bin"


@COPIA_REAL
@pytest.mark.parametrize("chave", sorted(A_MAO))
def test_separacao_igual_a_feita_a_mao_nos_pdfs_com_texto(chave):
    texto = script.texto_do_arquivo(_arquivo(*chave), False, None)
    assert _resumo(p.separar_em_partes(texto)) == [tuple(x) for x in A_MAO[chave]]


@COPIA_REAL
def test_no_edital_com_verificacao_de_assinaturas_a_folha_final_fica_na_ultima_parte():
    """Limite conhecido: a folha "VERIFICAÇÃO DAS ASSINATURAS" não tem título de parte, e o código a mantém na parte anterior (a mão separa)."""
    texto = script.texto_do_arquivo(_arquivo(CNPJ_PREFEITURA, 2026, 100, 1), False, None)
    assert _resumo(p.separar_em_partes(texto))[-1] == (p.ANEXO, 38, 39)


@COPIA_REAL
def test_104_1_titulo_no_meio_da_pagina_e_so_parte_segura_certa():
    """A tabela de itens do edital termina no alto da página 33, e o termo de referência começa no meio dela. Desde a versão 4 a página é cortada no
    título, e cada parte leva o seu pedaço. O ANEXO V acaba no alto da 66 (a alínea F e a assinatura), e o VI começa embaixo. Os anexos III e IV
    abrem na mesma página 63, e nesses casos a parte sai duvidosa. Nenhuma parte segura pode estar errada."""
    gabarito = {("edital", 1, 33), ("termo_de_referencia", 33, 44), ("anexo", 45, 60), ("anexo", 61, 62), ("anexo", 63, 63), ("anexo", 64, 64),
                ("anexo", 65, 66), ("anexo", 66, 66), ("anexo", 67, 67), ("anexo", 68, 68), ("minuta_de_contrato", 69, 83),
                ("termo_de_referencia", 33, 60)}
    texto = script.texto_do_arquivo(_arquivo(CNPJ_PREFEITURA, 2026, 104, 1), False, None)
    partes = p.separar_em_partes(texto)
    assert all((x.tipo, x.pagina_inicial, x.pagina_final) in gabarito for x in partes if x.separacao == p.SEGURA)
    assert all(x.separacao == p.DUVIDOSA for x in partes if x.pagina_inicial in (63, 66))
    edital, termo = partes[:2]
    assert (termo.tipo, termo.pagina_inicial, termo.separacao) == (p.TERMO_DE_REFERENCIA, 33, p.SEGURA)
    assert p.texto_da_parte(texto, termo).strip().startswith("ANEXO I – TERMO DE REFERENCIA")
    assert "TERMO DE REFERENCIA" not in p.texto_da_parte(texto, edital).split("\f")[-1]


@COPIA_REAL
@pytest.mark.parametrize("chave,paginas", [((CNPJ_PREFEITURA, 2026, 99, 1), (35, 35)), ((CNPJ_TRANSCON, 2025, 11, 5), (21, 21)), ((CNPJ_PREFEITURA, 2026, 62, 1), (34, 34)),
                                           ((CNPJ_TRANSCON, 2026, 3, 1), (30, 30)), ((CNPJ_PREFEITURA, 2026, 79, 1), (20, 20))])
def test_v4_nos_editais_separados_a_mao_a_folha_de_rosto_do_termo_e_duvidosa(chave, paginas):
    """Em 5 dos editais separados à mão o ANEXO I é só a folha de rosto do termo. A página e o tipo continuam certos, e ela não chega ao redator."""
    termo = next(x for x in p.separar_em_partes(script.texto_do_arquivo(_arquivo(*chave), False, None)) if x.tipo == p.TERMO_DE_REFERENCIA)
    assert (termo.pagina_inicial, termo.pagina_final) == paginas
    assert termo.separacao == p.DUVIDOSA and "folha de rosto" in termo.motivo


# Regra versão 3 (19/12/2026): os erros "segura" que a medição às cegas da versão 2 achou em 15 PDFs.
def _crua(*linhas: str) -> str:
    return CAB + "\n" + "\n".join(linhas)


def test_v3_lista_de_anexos_no_fim_do_edital_nao_abre_parte():
    lista = _crua(_corpo(), "26. ANEXOS", "ANEXO I - TERMO DE REFERÊNCIA E MEMORIAL DESCRITIVO")
    continuacao = _crua("ANEXO II – PLANILHA ORÇAMENTO", "ANEXO III - PROPOSTA DE DESCONTO", "ANEXO IV – MINUTA DO CONTRATO", "Contagem, 08 de outubro de 2026.")
    termo = _crua("ANEXO I", "TERMO DE REFERÊNCIA E MEMORIAL DESCRITIVO", _corpo())
    partes = p.separar_em_partes(_texto(_edital("CONCORRÊNCIA ELETRÔNICA N. 020/2026"), lista, continuacao, termo))
    assert _resumo(partes) == [(p.EDITAL, 1, 3), (p.TERMO_DE_REFERENCIA, 4, 4)]
    assert partes[0].separacao == p.SEGURA


def test_v3_titulo_na_ultima_linha_depois_de_rotulo_de_uma_palavra_e_visto():
    pe = _crua(_corpo(), "TESTEMUNHAS:", "ANEXO V – DECLARAÇÕES")
    partes = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026"), pe, _pagina("texto da declaração")))
    assert _resumo(partes) == [(p.EDITAL, 1, 2), (p.ANEXO, 2, 3)] and partes[1].separacao == p.DUVIDOSA


def test_v3_frase_que_anuncia_lista_continua_sem_abrir_parte():
    pe = _crua(_corpo(), "Integram este Edital os seguintes anexos:", "ANEXO V – DECLARAÇÕES")
    partes = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026"), pe))
    assert _resumo(partes) == [(p.EDITAL, 1, 2)]


def test_v3_anexo_do_termo_abre_depois_do_termo_e_a_segunda_minuta_abre_com_numeral_repetido():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA"), _pagina("2. JUSTIFICATIVA"),
                   _pagina("ANEXO I DO TERMO DE REFERÊNCIA - ESPECIFICAÇÃO DO GÊNERO"),
                   _pagina("ANEXO II – MINUTA DE CONTRATO – SECRETARIA A"), _pagina("ANEXO I DO CONTRATO ADMINISTRATIVO - TERMO DE GESTOR"),
                   _pagina("ANEXO III – MINUTA DE CONTRATO – FUNDAÇÃO B"), _pagina("ANEXO I DO CONTRATO ADMINISTRATIVO - TERMO DE GESTOR"))
    partes = p.separar_em_partes(texto)
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 3), (p.ANEXO, 4, 4), (p.MINUTA_DE_CONTRATO, 5, 5), (p.ANEXO, 6, 6),
                               (p.MINUTA_DE_CONTRATO, 7, 7), (p.ANEXO, 8, 8)]
    # "ANEXO I DO TERMO" diz de quem é, então não disputa o numeral com o ANEXO I do edital, e o termo acabou ali (versão 4)
    assert [x.separacao for x in partes[1:]] == [p.SEGURA] * 6


def test_v3_anexo_solto_com_numeral_repetido_continua_dentro_da_minuta():
    texto = _texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA"), _pagina("ANEXO IX – MINUTA DE CONTRATO"),
                   _pagina("ANEXO I", "UNIDADES COM HORÁRIO ESTENDIDO"))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.MINUTA_DE_CONTRATO, 3, 4)]


def test_v3_minuta_do_termo_de_credenciamento_e_minuta():
    partes = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026"), _pagina("ANEXO V – MINUTA DO TERMO DE CREDENCIAMENTO", "TERMO DE CREDENCIAMENTO Nº 1/2026")))
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.MINUTA_DE_CONTRATO, 2, 2)]


def test_v3_titulo_sozinho_no_pe_da_pagina_cede_a_parte_a_capa_da_pagina_seguinte():
    pe = _crua(_corpo(10), "ANEXO I - TERMO DE REFERÊNCIA")
    capa = _crua("TERMO DE REFERÊNCIA", _corpo())
    partes = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026"), pe, capa, _pagina("2. JUSTIFICATIVA")))
    assert _resumo(partes) == [(p.EDITAL, 1, 2), (p.TERMO_DE_REFERENCIA, 3, 4)]


def test_v3_titulo_do_anexo_quebrado_em_tres_linhas_tem_o_tipo_da_ata():
    partes = p.separar_em_partes(_texto(_pagina("EDITAL 1/2026"), _crua("ANEXO VIII", "MINUTA", "ATA DE REGISTRO DE PREÇO", _corpo())))
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.ATA_DE_REGISTRO_DE_PRECOS, 2, 2)]


def test_v3_titulo_que_repete_so_em_parte_das_paginas_abre_a_parte_e_nao_e_cabecalho():
    etp = [_crua("ESTUDO TÉCNICO PRELIMINAR", _corpo(3)) for _ in range(3)]
    termo = [_crua("TERMO DE REFERÊNCIA", _corpo(3)) for _ in range(3)]
    partes = p.separar_em_partes(_texto(*etp, _crua(_corpo(3)), *termo, _crua(_corpo(3)), _crua(_corpo(3)), _crua(_corpo(3))))
    assert [(x.tipo, x.pagina_inicial) for x in partes] == [(p.ESTUDO_TECNICO, 1), (p.TERMO_DE_REFERENCIA, 5)]


# Regra versão 4 (24/12/2026): os erros que a medida na base inteira achou nos dois sentidos, medidos em dados/conserto_capa_lida_como_termo_2026-12-24.txt.
# Cada caso é o desenho de um documento real, com palavras inventadas.
DO_TERMO = ("1. OBJETO\nAquisição de canecas\n2. JUSTIFICATIVA DA CONTRATAÇÃO\n3. OBRIGAÇÕES DA CONTRATADA\n4. FISCALIZAÇÃO DO CONTRATO\n5. PAGAMENTO\n"
            "6. SANÇÕES\n7. DOTAÇÃO ORÇAMENTÁRIA\n8. VIGÊNCIA\n9. RECEBIMENTO DEFINITIVO")
DO_ESTUDO = ("1. INTRODUÇÃO\n2. DESCRIÇÃO DA NECESSIDADE\n3. REQUISITOS DA CONTRATAÇÃO\n4. LEVANTAMENTO DE MERCADO\n5. DESCRIÇÃO DA SOLUÇÃO\n6. ESTIMATIVA DO VALOR\n"
             "7. PARCELAMENTO\n8. RESULTADOS PRETENDIDOS\n9. PROVIDÊNCIAS\n10. IMPACTOS AMBIENTAIS\n11. VIABILIDADE")


def _solta(*linhas: str) -> str:
    """Uma página sem o timbre dos testes."""
    return "\n".join(linhas)


def _por_tipo(partes, tipo):
    return [x for x in partes if x.tipo == tipo]


def test_v4_a_folha_de_rosto_do_termo_nao_e_termo_seguro():
    for titulo in ("ANEXO I\nPROJETO BÁSICO DE LICITAÇÃO, PROJETOS DE ENGENHARIA E MEMORIAL", "ANEXO I – TERMO DE REFERÊNCIA", "ANEXO Il - TERMO DE REFERÊNCIA"):
        partes = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), f"{CAB}\n{titulo}\nRua das Pontes, 10", _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL")))
        assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.ANEXO, 3, 3)]
        assert partes[1].separacao == p.DUVIDOSA and "folha de rosto" in partes[1].motivo


def test_v4_a_folha_de_rosto_da_minuta_da_ata_e_do_estudo_tambem_e_duvidosa_e_o_anexo_curto_nao():
    partes = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), f"{CAB}\nANEXO III – MINUTA DE CONTRATO", f"{CAB}\nANEXO IV – MINUTA DA ATA DE REGISTRO DE PREÇOS",
                                        f"{CAB}\nANEXO V – ESTUDO TÉCNICO PRELIMINAR", f"{CAB}\nANEXO VI – DECLARAÇÃO DE PORTE\nDeclaro que a empresa é microempresa."))
    assert [x.separacao for x in partes] == [p.SEGURA] + [p.DUVIDOSA] * 3 + [p.SEGURA]


def test_v4_a_folha_de_rosto_seguida_do_termo_e_uma_parte_so_e_segura():
    partes = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), f"{CAB}\nANEXO I – TERMO DE REFERÊNCIA", _pagina("TERMO DE REFERÊNCIA", DO_TERMO)))
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 3)] and partes[1].separacao == p.SEGURA


@pytest.mark.parametrize("antes,depois", [
    ("mercado com base em valores encontrados na internet, conforme especificado no item 4 e 7 do", "Estudo Técnico Preliminar- ETP."),
    ("Será recusado o produto cuja descrição não atenda às constantes no", "Termo de Referência."),
    ("A participação da empresa será considerada na medição, conforme o item 5.11 do", "Termo de Referência"),
    ("As condições são as definidas neste", "Termo de Referência pela CONTRATANTE."),
])
def test_v4_o_fim_de_uma_frase_nao_abre_parte_nem_na_mesma_pagina_nem_na_seguinte(antes, depois):
    na_pagina = _texto(_edital("EDITAL 1/2026"), _pagina(antes, depois), _pagina("3. DA ENTREGA"))
    na_seguinte = _texto(_edital("EDITAL 1/2026"), f"{_pagina('2. DO PRAZO')}\n{antes}", _pagina(depois, "3. DA ENTREGA"))
    for texto in (na_pagina, na_seguinte):
        (edital,) = p.separar_em_partes(texto)
        assert (edital.tipo, edital.pagina_final, edital.separacao) == (p.EDITAL, 3, p.SEGURA)


@pytest.mark.parametrize("antes,citacao", [
    ("será formalizado por documento denominado ATA, nos termos do", "Anexo X deste Edital."),
    ("será assinado pelo mesmo Responsável Técnico, conforme,", "ANEXO VI."),
    ("Nacional de Regulação, aprovada por meio do", "Anexo XXVI da Portaria de Consolidação nº 2 de 28/09/2017"),
    ("O licitante enviará a declaração do", "Anexo I-E (Declaração de Conhecimento das Condições), sob pena de"),
    ("conforme as especificações e quantitativos descritos no", "ANEXO I deste Termo de Referência."),
])
def test_v4_o_anexo_citado_numa_frase_nao_corta_o_edital_no_meio(antes, citacao):
    (edital,) = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), _pagina(antes, citacao), _pagina("3. DA ENTREGA")))
    assert (edital.tipo, edital.pagina_final, edital.separacao) == (p.EDITAL, 3, p.SEGURA)


def test_v4_o_titulo_em_maiusculas_no_topo_abre_mesmo_quando_a_pagina_anterior_parou_no_meio_da_frase():
    # o formulário repete o título no alto de cada página e corta a frase da anterior, e a leitura por imagem deixa restos do logotipo acima dele
    estudo = _texto(_solta("ESTUDO TÉCNICO PRELIMINAR (ETP)", DO_ESTUDO, _enche(), "é indispensável para as análises a utilização de"),
                    _solta("ESTUDO TÉCNICO PRELIMINAR (ETP)", "água em várias etapas", _enche()))
    assert _resumo(p.separar_em_partes(estudo)) == [(p.ESTUDO_TECNICO, 1, 2)]
    com_ruido = _texto(_edital("EDITAL 1/2026"), _solta("(E) TransCon Da", "ANEXO Il - TERMO DE REFERÊNCIA", DO_TERMO, _enche()))
    assert _resumo(p.separar_em_partes(com_ruido)) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2)]


def test_v4_o_timbre_nao_conta_como_linha_acima_do_titulo():
    timbre = ("PREFEITURA DE", "EXEMPLO", "Estado de Minas Gerais")
    partes = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), _solta(*timbre, "TERMO DE REFERÊNCIA", "COMPLETO", DO_TERMO, _enche()), _pagina("ANEXO II – MODELO DE PROPOSTA")))
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.ANEXO, 3, 3)] and partes[1].separacao == p.SEGURA


def test_v4_no_formulario_escaneado_a_segunda_pagina_nao_passa_por_comeco():
    """O título se repete em toda página, e a leitura por imagem perdeu o da primeira. A parte que abre na segunda página não traz a seção 1, e fica duvidosa."""
    timbre = ("* PREFEITURA DE EXEMPLO", "sus não", "e Minas Gerais")
    primeira = _solta("- PREFEITURA DE EXEMPLO sus E ESTUDO TÉCNICO pRELIMINAR ET?) N", DO_ESTUDO, _enche())
    segunda = _solta(*timbre, "ESTUDO TÉCNICO PRELIMINAR (ETP)", "1.4.5 Para confirmação da entrega", _enche())
    partes = p.separar_em_partes(_texto(primeira, segunda))
    assert _resumo(partes) == [(p.NAO_IDENTIFICADA, 1, 1), (p.ESTUDO_TECNICO, 2, 2)] and partes[1].separacao == p.DUVIDOSA


def test_v4_o_termo_que_comeca_no_meio_da_pagina_traz_so_o_texto_dele_e_o_resto_fica_com_o_edital():
    fim_do_edital = "Os casos omissos serão decididos pelo pregoeiro, na forma da lei, e o foro é o da comarca.\nExemplo, 10 de outubro de 2026, com a assinatura da autoridade."
    texto = _texto(_edital("EDITAL 1/2026"), f"{CAB}\n{fim_do_edital}\nANEXO I – TERMO DE REFERÊNCIA\n{DO_TERMO}\n{_enche()}", _pagina("10. ENTREGA"))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.pagina_inicial, termo.pagina_final, termo.separacao, edital.separacao) == (2, 2, 3, p.SEGURA, p.SEGURA)
    do_termo, do_edital = p.texto_da_parte(texto, termo), p.texto_da_parte(texto, edital)
    assert do_termo.startswith("ANEXO I – TERMO DE REFERÊNCIA\n1. OBJETO") and "comarca" not in do_termo and do_termo.count("\f") == 1
    assert do_edital.rstrip().endswith("com a assinatura da autoridade.") and "TERMO DE REFERÊNCIA" not in do_edital
    # nenhuma letra some nem se repete: a página dividida volta inteira juntando as duas partes
    assert do_edital + do_termo == texto


def test_v4_sem_a_prova_do_texto_o_termo_no_meio_da_pagina_continua_duvidoso():
    acima = "Os casos omissos serão decididos pelo pregoeiro, na forma da lei, e o foro é o da comarca.\nExemplo, 10 de outubro de 2026, com a assinatura da autoridade."
    for corpo in ("REQUERIMENTO DE CREDENCIAMENTO\nDADOS CADASTRAIS", DO_TERMO.replace("1. OBJETO\nAquisição de canecas\n", "")):   # sem os assuntos, e sem a seção 1
        termo = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), f"{CAB}\n{acima}\nANEXO I – TERMO DE REFERÊNCIA\n{corpo}\n{_enche()}"))[1]
        assert termo.tipo == p.TERMO_DE_REFERENCIA and termo.separacao == p.DUVIDOSA and "linha" in termo.motivo


def test_v4_o_titulo_no_pe_da_pagina_abre_o_termo_e_o_texto_vem_da_seguinte():
    pe = f"{CAB}\n{_enche(6)}\nANEXO I – TERMO DE REFERÊNCIA"
    texto = _texto(_edital("EDITAL 1/2026"), pe, _pagina(DO_TERMO))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.pagina_inicial, termo.pagina_final, termo.separacao) == (2, 2, 3, p.SEGURA)
    assert p.texto_da_parte(texto, termo).startswith("ANEXO I – TERMO DE REFERÊNCIA\f")


def test_v4_o_titulo_que_ficou_no_pe_nao_estraga_o_edital():
    texto = _texto(_edital("EDITAL 1/2026"), f"{CAB}\n{_enche(6)}\nANEXO I – TERMO DE REFERÊNCIA", _pagina("TERMO DE REFERÊNCIA", "COMPLETO", DO_TERMO))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, edital.separacao, termo.pagina_inicial, termo.separacao) == (2, p.SEGURA, 3, p.SEGURA)


def test_v4_o_anexo_do_proprio_termo_nao_deixa_o_fim_dele_incerto_nem_toma_o_numeral_do_edital():
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("ANEXO I DO TERMO DE REFERÊNCIA – PLANILHA"),
                   _pagina("ANEXO II DO TERMO DE REFERÊNCIA – DESIGNAÇÃO DE FISCAL"), _pagina("ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO),
                   _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"), _pagina("ANEXO III – DECLARAÇÃO DE PORTE"))
    partes = p.separar_em_partes(texto)
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.ANEXO, 3, 3), (p.ANEXO, 4, 4), (p.ESTUDO_TECNICO, 5, 5), (p.ANEXO, 6, 6), (p.ANEXO, 7, 7)]
    assert all(x.separacao == p.SEGURA for x in partes)


def test_v4_depois_do_estudo_o_anexo_do_edital_abre_mesmo_com_o_numeral_ja_usado():
    # os anexos do termo vêm sem dizer de quem são, e o ANEXO II do edital só aparece depois do estudo
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("ANEXO II – TERMO DE DESIGNAÇÃO DE GESTOR"),
                   _pagina("APENSO DO TERMO DE REFERÊNCIA – ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO), _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"))
    estudo = _por_tipo(p.separar_em_partes(texto), p.ESTUDO_TECNICO)
    assert _resumo(estudo) == [(p.ESTUDO_TECNICO, 4, 4)] and estudo[0].separacao == p.SEGURA


def test_v4_o_titulo_do_edital_ao_lado_do_titulo_do_formulario_e_o_mesmo_termo():
    texto = _texto(_edital("EDITAL 1/2026"), _solta("PREFEITURA DE", "EXEMPLO", "Estado de Minas Gerais", "TERMO DE REFERÊNCIA / PROJETO BÁSICO", "COMPLETO", DO_TERMO,
                                                      "ANEXO I – TERMO DE REFERENCIA", _enche()), _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"))
    termo = p.separar_em_partes(texto)[1]
    assert (termo.tipo, termo.separacao) == (p.TERMO_DE_REFERENCIA, p.SEGURA)


def test_v4_o_anexo_do_proprio_termo_no_meio_dele_nao_o_deixa_duvidoso_e_o_do_edital_deixa():
    def ultima(numeral, dentro):
        return p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – DOCUMENTAÇÃO EXIGIDA"), _pagina("ANEXO III – MODELO DE PROPOSTA"),
                                          _pagina(f"ANEXO {numeral} – TERMO DE REFERÊNCIA", DO_TERMO), f"{_pagina('10. ENTREGA')}\n{dentro}\n{_enche()}"))[-1]
    assert ultima("II", "ANEXO I – MAPA DE RISCO").separacao == p.SEGURA
    assert ultima("II", "ANEXO II – AUTORIZAÇÃO PARA IMPRESSÃO").separacao == p.SEGURA    # o edital não tem dois ANEXO II
    estranho = ultima("II", "ANEXO III – MODELO DE PROPOSTA")
    assert (estranho.tipo, estranho.separacao) == (p.TERMO_DE_REFERENCIA, p.DUVIDOSA) and "cara de título" in estranho.motivo


def test_v4_o_anexo_unico_do_termo_fica_dentro_dele_e_o_estudo_que_vem_como_anexo_dele_e_estudo():
    planilha = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("ANEXO ÚNICO – TERMO DE REFERÊNCIA", "LOTE ITEM VALOR", "1 CARRO DE SOM"),
                      _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"))
    partes = p.separar_em_partes(planilha)
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 3), (p.ANEXO, 4, 4)] and partes[1].separacao == p.SEGURA
    estudo = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO),
                    _pagina("ANEXO ÚNICO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO))
    assert _resumo(p.separar_em_partes(estudo)) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.ESTUDO_TECNICO, 3, 3)]


def test_v4_o_segundo_termo_do_mesmo_arquivo_continua_abrindo_a_sua_parte():
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("ANEXO II – TERMO DE REFERÊNCIA", DO_TERMO))
    assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.TERMO_DE_REFERENCIA, 3, 3)]


def _numa_linha(numero: int, resto: str) -> str:
    """O PDF que devolve a página inteira numa linha só, com o timbre antes do texto."""
    return f"PREFEITURA MUNICIPAL DE EXEMPLO SECRETARIA DE TESTE Página {numero} de 9 {resto} " + _enche(12).replace("\n", " ")


def test_v4_na_pagina_de_uma_linha_so_o_titulo_abre_o_termo_e_a_lista_de_anexos_nao():
    lista = "19.14.1. ANEXO I – TERMO DE REFERÊNCIA; 19.14.2. ANEXO II – MINUTA DO CONTRATO; 19.14.3. ANEXO III – DECLARAÇÃO"
    texto = _texto(_numa_linha(1, "AVISO DE DISPENSA " + DO_EDITAL.replace("\n", " ")), _numa_linha(2, "19. DISPOSIÇÕES FINAIS " + lista),
                   _numa_linha(3, "ANEXO I – TERMO DE REFERÊNCIA " + DO_TERMO.replace("\n", " ")), _numa_linha(4, "10. ENTREGA"), _numa_linha(5, "ANEXO III – DECLARAÇÃO À Prefeitura"))
    termo = _por_tipo(p.separar_em_partes(texto), p.TERMO_DE_REFERENCIA)
    assert _resumo(termo) == [(p.TERMO_DE_REFERENCIA, 3, 4)] and termo[0].separacao == p.SEGURA
    assert termo[0].titulo == "ANEXO I – TERMO DE REFERÊNCIA"


def test_v4_a_pagina_que_acaba_a_lista_de_anexos_e_abre_o_termo_no_pe():
    pagina = _solta(CAB, "ANEXO VII – DECLARAÇÃO DE IDONEIDADE;", "ANEXO VIII – MINUTA DO CONTRATO;", "ANEXO IX – MINUTA DA ATA.", _enche(8),
                    "1. CONDIÇÕES GERAIS DA CONTRATAÇÃO", "ANEXO I – TERMO DE REFERÊNCIA")
    texto = _texto(_edital("EDITAL 1/2026"), pagina, _pagina(DO_TERMO.partition("\n")[2]))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.pagina_inicial, termo.pagina_final, termo.separacao) == (2, 2, 3, p.SEGURA)
    assert p.texto_da_parte(texto, termo).startswith("1. CONDIÇÕES GERAIS DA CONTRATAÇÃO\nANEXO I – TERMO DE REFERÊNCIA")


@pytest.mark.parametrize("titulo", ["TERMO DE RATIFICAÇÃO - HOMOLOGAÇÃO\nPROCESSO ADMINISTRATIVO Nº 209/2024\nDISPENSA DE LICITAÇÃO Nº 042/2024",
                                    "ERRATA Nº 01\nPREGÃO ELETRÔNICO Nº 010/2026\nONDE SE LÊ:", "EDITAL DE INTIMAÇÃO DE INÍCIO DE AÇÃO FISCAL"])
def test_v4_o_documento_que_so_cita_o_numero_da_compra_nao_e_edital(titulo):
    (parte,) = p.separar_em_partes(_pagina(titulo))
    assert (parte.tipo, parte.separacao) == (p.EDITAL, p.DUVIDOSA) and "assuntos de um edital" in parte.motivo


def test_v4_no_word_sem_paginas_o_titulo_do_cabecalho_vem_no_fim_e_o_documento_e_o_termo():
    corpo = "\n".join([DO_TERMO, _enche(80)])
    texto = f"{corpo}\nPREFEITURA DE EXEMPLO\nEstado de Minas Gerais\nTERMO DE REFERÊNCIA\nCOMPLETO"
    assert len(texto) > p.CARACTERES_DE_TEXTO_SEM_PAGINAS
    (termo,) = p.separar_em_partes(texto)
    assert (termo.tipo, termo.separacao) == (p.TERMO_DE_REFERENCIA, p.SEGURA) and p.texto_da_parte(texto, termo) == texto
    (outro,) = p.separar_em_partes(texto.replace(corpo, corpo + "\nMINUTA DE CONTRATO\n" + _enche(5)))   # o arquivo traz mais de um documento
    assert outro.separacao == p.DUVIDOSA


def test_v4_a_folha_em_branco_do_fim_nao_tira_texto_do_termo_e_a_do_meio_tira():
    termo = _pagina("TERMO DE REFERÊNCIA", DO_TERMO)
    assert p.separar_em_partes(_texto(termo, _pagina("10. ENTREGA"), "  ") + "\f")[0].separacao == p.SEGURA
    assert p.separar_em_partes(_texto(termo, "  ", _pagina("10. ENTREGA")))[0].separacao == p.DUVIDOSA


def test_v4_quando_o_termo_seguinte_abre_no_meio_dele_o_fim_do_estudo_e_incerto():
    """A primeira página do termo não foi reconhecida e ficou no fim do estudo: o termo abre na segunda, que começa na seção 5."""
    timbre = ("PREFEITURA DE", "EXEMPLO", "Estado de Minas Gerais")
    texto = _texto(_edital("EDITAL 1/2026"), _solta(*timbre, "ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO, _enche()), _solta(*timbre, "TERM0 DE REFERENC1A", DO_TERMO, _enche()),
                   _solta(*timbre, "TERMO DE REFERÊNCIA", "5. PAGAMENTO", _enche()), _pagina("ANEXO II – MODELO DE PROPOSTA"), *(_pagina(f"ITEM {c}") for c in "ABCDEFGH"))
    estudo, termo = p.separar_em_partes(texto)[1:3]
    assert (estudo.pagina_final, estudo.separacao, termo.pagina_inicial, termo.separacao) == (3, p.DUVIDOSA, 4, p.DUVIDOSA)


def test_v4_no_texto_cortado_a_ultima_parte_e_duvidosa_e_as_outras_nao():
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"))
    assert [x.separacao for x in p.separar_em_partes(texto)] == [p.SEGURA] * 3
    cortadas = p.separar_em_partes(texto, cortado=True)
    assert [x.separacao for x in cortadas] == [p.SEGURA, p.SEGURA, p.DUVIDOSA] and "cortado" in cortadas[-1].motivo


def test_v4_o_texto_parou_no_teto_tambem_quando_o_corte_recuou_para_nao_partir_um_cpf():
    assert [p.parou_no_teto("x" * n, 1000) for n in (1000, 1000 - p.FOLGA_DO_TETO + 1, 1000 - p.FOLGA_DO_TETO, 10)] == [True, True, False, False]


def test_v4_o_corte_da_pagina_nao_vai_ao_banco():
    texto = _texto(_edital("EDITAL 1/2026"), f"{CAB}\n{_enche()}\nANEXO I – TERMO DE REFERÊNCIA\n{DO_TERMO}\n{_enche()}")
    for parte in p.separar_em_partes(texto):
        assert set(parte.como_dicionario()) == {"tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo"}


# ---------- os casos da leitura de todas as compras com termo ou estudo seguro (24/12/2026)

FIM_DO_TERMO = "10. ENTREGA E RECEBIMENTO\nO fiscal confere a quantidade e a marca de cada caneca, e o aceite sai em até dez dias depois da entrega no almoxarifado."


@pytest.mark.parametrize("no_meio_da_pagina", [False, True])
@pytest.mark.parametrize("titulo", [
    "APENDICE DO ANEXO I - ESTUDO TÉCNICO PRELIMINAR", "ANEXO ÚNICO TERMO DE REFERÊNCIA - ETP ESTUDO TÉCNICO PRELIMINAR",
    "APENSO DO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR", "ANEXO ÚNICO DO TERMO DE REFERÊNCIA – ESTUDO TÉCNICO PRELIMINAR",
    "ANEXO VII DO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR", "ANEXO I DO TERMO DE REFERÊNCIA - ETP – ESTUDO TÉCNICO PRELIMINAR",
    "ETP - ESTUDO TÉCNICO PRELIMINAR"])
def test_v4_o_estudo_que_vem_como_apenso_apendice_ou_anexo_do_termo_nao_fica_dentro_dele(titulo, no_meio_da_pagina):
    fim = f"{CAB}\n{FIM_DO_TERMO}"
    paginas = [f"{CAB}\n{_enche(p.LINHAS_DO_TOPO)}\n{FIM_DO_TERMO}\n{titulo}\n{DO_ESTUDO}\n{_enche()}"] if no_meio_da_pagina else [f"{fim}\n{_enche()}", _pagina(titulo, DO_ESTUDO)]
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), *paginas, _pagina("ANEXO II – MODELO DE PROPOSTA COMERCIAL"),
                   _pagina("ANEXO VII – DECLARAÇÃO DE PORTE"))
    _, termo, estudo, proposta, declaracao = p.separar_em_partes(texto)
    assert (termo.tipo, termo.pagina_final, estudo.tipo, estudo.separacao, termo.separacao) == (p.TERMO_DE_REFERENCIA, 3, p.ESTUDO_TECNICO, p.SEGURA, p.SEGURA)
    assert p.texto_da_parte(texto, estudo).removeprefix(CAB + "\n").startswith(titulo) and "ESTUDO TÉCNICO" not in p.texto_da_parte(texto, termo)
    assert "no almoxarifado." in p.texto_da_parte(texto, termo) and (proposta.tipo, declaracao.tipo) == (p.ANEXO, p.ANEXO)


def test_v4_a_frase_que_fala_do_estudo_apenso_ao_termo_nao_abre_o_estudo():
    for frase in ("Apenso do Termo de Referência, o Estudo Técnico Preliminar traz a memória de cálculo.", "Anexo ao Termo de Referência está o Estudo Técnico Preliminar."):
        texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _pagina("10. ENTREGA", frase))
        assert _resumo(p.separar_em_partes(texto)) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 3)]


def test_v4_a_pagina_que_abre_com_o_numeral_solto_e_o_titulo_de_outro_anexo_nao_e_indice():
    termo = _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO)
    proposta = _pagina("ANEXO I", "ANEXO II – MODELO DE PROPOSTA COMERCIAL", "À Prefeitura Municipal", "Apresentamos a nossa proposta para o fornecimento:", _enche(6))
    partes = p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), termo, proposta, _pagina("ANEXO III – DECLARAÇÃO DE PORTE")))
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 2), (p.ANEXO, 3, 3), (p.ANEXO, 4, 4)] and partes[1].separacao == p.SEGURA
    assert partes[2].titulo == "ANEXO II – MODELO DE PROPOSTA COMERCIAL"
    # sem corpo é a lista de anexos quebrada em duas linhas, e não abre parte
    lista = f"{CAB}\nANEXO I\nANEXO II – MODELO DE PROPOSTA COMERCIAL"
    assert _resumo(p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), lista, termo))) == [(p.EDITAL, 1, 2), (p.TERMO_DE_REFERENCIA, 3, 3)]


def test_v4_o_indice_de_avarias_do_termo_nao_e_o_indice_do_edital():
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ÍNDICE DE AVARIAS POR LOTE", "ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO))
    assert _resumo(p.separar_em_partes(texto))[1:] == [(p.TERMO_DE_REFERENCIA, 2, 2)]


@pytest.mark.parametrize("fim_da_anterior,resto", [
    ("as canecas do lote seguinte são de louça.", "LOTE 5 - 5º ANO, CADERNO DE DESENHO, 4.745"),
    ("a comissão de planejamento conferiu a conta.", "15. APROVAÇÃO DO ORDENADOR DE DESPESAS\nData: 10/10/2026"),
    ("Exemplo, 10 de outubro de 2026.\nMaria Aparecida Souza, Secretária de", "Defesa Social e Trânsito"),
    ("o prazo começa na data em que o órgão", "assinar a ordem de fornecimento. Matrícula 1234"),
])
def test_v4_o_pouco_texto_do_termo_que_sobra_no_alto_da_pagina_do_estudo_fica_com_o_termo(fim_da_anterior, resto):
    texto = _texto(_edital("EDITAL 1/2026"), f"{_pagina('ANEXO I – TERMO DE REFERÊNCIA', DO_TERMO)}\n{fim_da_anterior}",
                   _solta(CAB, resto, "ANEXO II – ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO, _enche()))
    _, termo, estudo = p.separar_em_partes(texto)
    assert (termo.pagina_final, termo.separacao, estudo.pagina_inicial, estudo.separacao) == (3, p.SEGURA, 3, p.SEGURA)
    assert p.texto_da_parte(texto, termo).rstrip().endswith(resto.split("\n")[-1]) and p.texto_da_parte(texto, estudo).startswith("ANEXO II – ESTUDO TÉCNICO PRELIMINAR")


@pytest.mark.parametrize("timbre", ["Superintendência de Compras\nDiretoria de Suprimentos", "2090027\n6)", "TransCon Exemplo\nAutarquia Municipal de Trânsito"])
def test_v4_o_timbre_acima_do_titulo_continua_com_a_parte_que_abre(timbre):
    texto = _texto(_edital("EDITAL 1/2026"), *(_solta(timbre, linha, _enche()) for linha in ("2. DO PRAZO", "3. DA ENTREGA")),
                   _solta(timbre, "ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO, _enche()), _solta(timbre, "10. ENTREGA", _enche()))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.pagina_inicial, termo.comeca_em, termo.separacao) == (3, 4, None, p.SEGURA)


def test_v4_o_destinatario_da_proposta_acima_do_titulo_vai_com_ela_e_o_fim_da_frase_fica_com_o_termo():
    def termo(linha):
        assinaturas = "Exemplo, 10 de outubro de 2026.\nRESPONSÁVEL PELA ELABORAÇÃO DO TERMO\nMaria Aparecida Souza, matrícula 1234\nAPROVAÇÃO DO ORDENADOR DE DESPESAS"
        texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO),
                       f"{CAB}\n{FIM_DO_TERMO}\n{assinaturas}\n{linha}\nANEXO II – MODELO DE PROPOSTA COMERCIAL\n{_enche()}")
        return p.texto_da_parte(texto, p.separar_em_partes(texto)[1]).rstrip()
    assert termo("À Prefeitura do Município de Exemplo").endswith("ORDENADOR DE DESPESAS")
    assert termo("ao município, na forma da lei").endswith("na forma da lei") and termo("Ao Município cabe pagar a nota.").endswith("a nota.")


def test_v4_o_titulo_do_termo_com_ponto_e_virgula_abre_quando_a_secao_1_esta_ao_lado():
    documentos = _pagina("ANEXO I – DOCUMENTAÇÃO EXIGIDA PARA HABILITAÇÃO")
    for abertura in (("ANEXO II - TERMO DE REFERÊNCIA;", DO_TERMO), ("1. OBJETO", "ANEXO II - TERMO DE REFERÊNCIA;", DO_TERMO.partition("\n")[2])):
        no_topo = _texto(_edital("EDITAL 1/2026"), documentos, _pagina(*abertura), _pagina("10. ENTREGA"))
        assert _resumo(p.separar_em_partes(no_topo)) == [(p.EDITAL, 1, 1), (p.ANEXO, 2, 2), (p.TERMO_DE_REFERENCIA, 3, 4)]
    no_meio = _texto(_edital("EDITAL 1/2026"), documentos, f"{_pagina('4. QUALIFICAÇÃO TÉCNICA')}\nANEXO II - TERMO DE REFERÊNCIA;\n{DO_TERMO}\n{_enche()}", _pagina("10. ENTREGA"))
    anexo, termo = p.separar_em_partes(no_meio)[1:]
    assert (anexo.pagina_final, termo.tipo, termo.pagina_inicial, termo.pagina_final, termo.separacao) == (3, p.TERMO_DE_REFERENCIA, 3, 4, p.SEGURA)
    # na lista de anexos a linha termina igual, e a vizinha é outro anexo
    lista = _pagina("Fazem parte deste edital:", "ANEXO I - DOCUMENTAÇÃO;", "ANEXO II - TERMO DE REFERÊNCIA;", "ANEXO III - PROPOSTA;", "1. OBJETO E PRAZO")
    assert _resumo(p.separar_em_partes(_texto(_edital("EDITAL 1/2026"), lista))) == [(p.EDITAL, 1, 2)]


def test_v4_o_item_c_da_lista_de_anexos_nao_abre_a_minuta_e_o_termo_abaixo_das_assinaturas_abre():
    pagina = _solta(CAB, "C) ANEXO III - MINUTA DO TERMO DE CREDENCIAMENTO", "Os casos omissos serão decididos pela comissão, na forma da lei, e o foro é o da comarca.",
                    _enche(p.LINHAS_DO_TOPO), "Exemplo, 10 de outubro de 2026.", "Presidente da Comissão", "TERMO DE REFERÊNCIA", "1- DEFINIÇÃO DO OBJETO", DO_TERMO.partition("\n")[2], _enche())
    texto = _texto(_edital("EDITAL DE CREDENCIAMENTO 1/2026"), pagina, _pagina("10. ENTREGA"), _pagina("ANEXO III – MINUTA DO TERMO DE CREDENCIAMENTO", "CLÁUSULA PRIMEIRA"))
    edital, termo, minuta = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.tipo, termo.pagina_inicial, termo.pagina_final, termo.separacao, minuta.pagina_inicial) == (2, p.TERMO_DE_REFERENCIA, 2, 3, p.SEGURA, 4)
    assert p.texto_da_parte(texto, termo).startswith("TERMO DE REFERÊNCIA\n1- DEFINIÇÃO DO OBJETO")


@pytest.mark.parametrize("linha", [
    "a contratada entrega os equipamentos (ANEXO II – RELAÇÃO DOS EQUIPAMENTOS) até o décimo dia",
    "os equipamentos seguem o ANEXO II – RELAÇÃO DOS EQUIPAMENTOS e são entregues até o décimo dia",
    "4. DA FACULDADE DE APRESENTAÇÃO D ESTUDO TÉCNICO PRELIMINAR"])   # a leitura por imagem perdeu uma letra
def test_v4_o_anexo_citado_e_a_secao_que_fala_do_estudo_nao_cortam_o_termo(linha):
    texto = _texto(_edital("EDITAL 1/2026"), _pagina("ANEXO I – TERMO DE REFERÊNCIA", DO_TERMO), _solta(linha, _enche()), _pagina("ANEXO II – RELAÇÃO DOS EQUIPAMENTOS"))
    partes = p.separar_em_partes(texto)
    assert _resumo(partes) == [(p.EDITAL, 1, 1), (p.TERMO_DE_REFERENCIA, 2, 3), (p.ANEXO, 4, 4)] and partes[1].separacao == p.SEGURA


def test_v4_a_ata_de_outro_orgao_na_lista_de_precos_do_estudo_nao_abre_uma_ata():
    precos = _pagina("4. LEVANTAMENTO DE MERCADO", "Contratos parecidos de outros órgãos:", "CONTRATO N° 023/2024 - PREFEITURA DE OUTRA CIDADE", "ATA DE REGISTRO DE PREÇO N°011/2025")
    partes = p.separar_em_partes(_texto(_pagina("ESTUDO TÉCNICO PRELIMINAR", DO_ESTUDO), precos, _pagina("5. DESCRIÇÃO DA SOLUÇÃO")))
    assert _resumo(partes) == [(p.ESTUDO_TECNICO, 1, 3)] and partes[0].separacao == p.SEGURA


def test_v4_o_cabecalho_do_termo_nas_paginas_do_edital_nao_faz_da_pagina_do_meio_o_comeco_dele():
    timbre = ("PREFEITURA DE", "EXEMPLO", "TERMO DE REFERÊNCIA", "COMPLETO")
    texto = _texto(_edital("CREDENCIAMENTO NÚMERO 1/2026"), _solta(*timbre, "11.1.2. A Comissão submeterá a documentação à autoridade.", DO_TERMO.partition("2. ")[2], _enche()),
                   _solta(*timbre, "12. DO DESCREDENCIAMENTO", _enche()))
    termo = p.separar_em_partes(texto)[1]
    assert (termo.tipo, termo.separacao) == (p.TERMO_DE_REFERENCIA, p.DUVIDOSA) and "meio da numeração" in termo.motivo


def test_v4_a_parte_inteira_trata_dos_assuntos_e_comeca_na_secao_1():
    assert p.esta_inteiro(p.TERMO_DE_REFERENCIA, _pagina("TERMO DE REFERÊNCIA", DO_TERMO)) and p.esta_inteiro(p.ESTUDO_TECNICO, _pagina(DO_ESTUDO))
    assert not p.esta_inteiro(p.TERMO_DE_REFERENCIA, _pagina("TERMO DE REFERÊNCIA", "1. OBJETO", "2. PAGAMENTO"))
    assert not p.esta_inteiro(p.TERMO_DE_REFERENCIA, _pagina("TERMO DE REFERÊNCIA", "4. FISCALIZAÇÃO DO CONTRATO", DO_TERMO))
