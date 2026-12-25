"""A separação do PDF de uma compra em partes (passo 0, item 0.1.3 do fluxo da compra, 19/12/2026).

Três partes. A primeira usa documentos inventados, com o desenho dos de verdade (tests/documentos_de_mentira.py), e cada caso é o desenho de um defeito que uma das medidas achou.
A segunda confere a forma da regra: a tabela dos assuntos, o objeto da compra e a parte inteira. A terceira compara o código com a separação feita à mão de PDFs da cópia local da
leitura de Contagem, e é pulada na máquina que não tem a pasta. A medida nas compras de verdade é o gabarito (scripts/gabarito_da_separacao.py).
Nenhum teste abre a internet, chama modelo ou toca a nuvem."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from contato import partes_do_documento_da_compra as p
from tests import documentos_de_mentira as d
from tests.documentos_de_mentira import CAB, arquivo, capa, enche

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import separa_partes_dos_pdfs as script

E, T, S, A, M, R, N = p.EDITAL, p.TERMO_DE_REFERENCIA, p.ESTUDO_TECNICO, p.ANEXO, p.MINUTA_DE_CONTRATO, p.ATA_DE_REGISTRO_DE_PRECOS, p.NAO_IDENTIFICADA


def _resumo(partes):
    return [(x.tipo, x.pagina_inicial, x.pagina_final) for x in partes]


def _seguras(partes):
    return [(x.tipo, x.pagina_inicial, x.pagina_final) for x in partes if x.separacao == p.SEGURA]


def _da(partes, tipo):
    return next(x for x in partes if x.tipo == tipo)


def _com_linhas(paginas, onde, *linhas):
    """As páginas do documento com linhas a mais logo abaixo do timbre da página `onde` (de 0)."""
    novas = list(paginas)
    novas[onde] = novas[onde].replace(CAB, "\n".join([CAB, *linhas]), 1)
    return novas


# ---------- a parte é reconhecida pelos assuntos

def test_cada_documento_do_arquivo_na_sua_pagina():
    partes = p.separar_em_partes(arquivo(d.edital(), d.termo(), d.proposta(), d.minuta(), d.ata(), d.declaracao()))
    assert _resumo(partes) == [(E, 1, 3), (T, 4, 7), (A, 8, 8), (M, 9, 10), (R, 11, 12), (A, 13, 13)]
    assert {x.separacao for x in partes} == {p.SEGURA} and {x.motivo for x in partes} == {None}
    assert [partes[0].titulo, partes[1].titulo] == ["PREGÃO ELETRÔNICO NÚMERO 008/2026", "ANEXO I – TERMO DE REFERÊNCIA"]


def test_sem_nenhum_titulo_os_documentos_saem_pelos_assuntos_e_pela_numeracao():
    partes = p.separar_em_partes(arquivo(d.edital(None), d.termo(None), d.estudo(None), d.minuta(None)))
    assert _seguras(partes) == [(E, 1, 3), (T, 4, 7), (S, 8, 12), (M, 13, 14)]


@pytest.mark.parametrize("titulo", [
    "ANEXO I – TERMO DE REFERÊNCIA", "ANEXO I\nTERMO DE REFERÊNCIA", "ANEXO I DO EDITAL - TERMO DE REFERÊNCIA", "Anexo I - Termo de Referencia", "ANEXO Il - TERMO DE REFERÊNCIA",
    "TERMO DE REFERÊNCIA / PROJETO BÁSICO", "ANEXO I - DO TERMO DE REFERÊNCIA", "és CONTAGEM Sus TERMO DE REFERÊNCIA / PROJETO BÁSICO", "ANEXO II - TERMO DE REFERÊNCIA;",
    "PREGÃO ELETRÔNICO Nº 8/2026\nTERMO DE REFERÊNCIA", "Termo de Referência 35/2026\nInformações Básicas\nNúmero do artefato\nEditado por\nAtualizado em",
    "ESPECIFICAÇÃO DO QUE SE COMPRA", "DOCUMENTO QUE NINGUÉM PREVIU", "[TR_canecas_v2.docx]"])
def test_o_termo_abre_com_qualquer_forma_de_titulo(titulo):
    partes = p.separar_em_partes(arquivo(d.edital(), d.termo(titulo), d.minuta()))
    assert _seguras(partes) == [(E, 1, 3), (T, 4, 7), (M, 8, 9)]


@pytest.mark.parametrize("titulo", [
    "PREGÃO ELETRÔNICO NÚMERO 008/2026", "EDITAL 015/2026", "edital 1/2026", "AVISO DISPENSA ELETRÔNICA N.º 038/2025", "MINUTA DO EDITAL DE LICITAÇÃO NÚMERO 147/2025",
    "PROCESSO N. 003/2025\nEDITAL N. 001/2025\nCONTRATO DE REPASSE Nº 925120/2021", "PREGÃO\nELETRÔNICO\nTRADICIONAL 90088/2025", "O Município de Exemplo publica o que segue"])
def test_o_edital_abre_com_qualquer_forma_de_titulo(titulo):
    assert _seguras(p.separar_em_partes(arquivo(d.edital(titulo), d.termo()))) == [(E, 1, 3), (T, 4, 7)]


@pytest.mark.parametrize("no_meio_da_pagina", [False, True])
@pytest.mark.parametrize("titulo", [
    "APENDICE DO ANEXO I - ESTUDO TÉCNICO PRELIMINAR", "ANEXO ÚNICO TERMO DE REFERÊNCIA - ETP ESTUDO TÉCNICO PRELIMINAR", "APENSO DO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR",
    "ANEXO ÚNICO DO TERMO DE REFERÊNCIA – ESTUDO TÉCNICO PRELIMINAR", "ANEXO VII DO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR", "ETP - ESTUDO TÉCNICO PRELIMINAR",
    "APENSO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR", "ANEXO I DO TERMO DE REFERÊNCIA - ETP – ESTUDO TÉCNICO PRELIMINAR"])
def test_o_estudo_que_vem_como_apenso_apendice_ou_anexo_do_termo_nao_fica_dentro_dele(titulo, no_meio_da_pagina):
    termo, estudo = d.termo(), d.estudo(titulo)
    if no_meio_da_pagina:
        termo[-1:], estudo = [f"{termo[-1]}\n{estudo[0].removeprefix(CAB).strip()}"], estudo[1:]
    texto = arquivo(d.edital(), termo, estudo, d.proposta())
    do_termo, do_estudo = _da(p.separar_em_partes(texto), T), _da(p.separar_em_partes(texto), S)
    assert (do_termo.pagina_final, do_termo.separacao, do_estudo.pagina_inicial, do_estudo.separacao) == (7, p.SEGURA, 7 if no_meio_da_pagina else 8, p.SEGURA)
    assert p.texto_da_parte(texto, do_estudo).removeprefix(CAB + "\n").startswith(titulo) and "ESTUDO TÉCNICO" not in p.texto_da_parte(texto, do_termo)


def test_a_primeira_pagina_do_arquivo_traz_o_orgao_o_processo_e_o_objeto_antes_do_titulo():
    termo = d.termo("Processo de compra da Secretaria, para as cantinas\nDispensa pelo valor, com pesquisa de preços anexada\nTERMO DE REFERÊNCIA")
    assert _seguras(p.separar_em_partes(arquivo(termo))) == [(T, 1, 4)]


def test_a_capa_e_o_sumario_do_edital_ficam_com_ele():
    sumario = "\n".join(["SUMÁRIO", *(f"{i}. {secao.split(chr(10))[0].partition('. ')[2]} ................ {i}" for i, secao in enumerate(d.DO_EDITAL, 1))])
    partes = p.separar_em_partes(arquivo(capa("CONCORRÊNCIA ELETRÔNICA Nº 9/2026", "OBJETO", d.OBJETO), capa(sumario), d.edital("PREÂMBULO"), d.termo()))
    assert _seguras(partes) == [(E, 1, 5), (T, 6, 9)]


def test_o_titulo_que_se_repete_em_todas_as_paginas_e_o_cabecalho_do_documento():
    assert _seguras(p.separar_em_partes(arquivo(d.termo(None, cab=f"{CAB}\nTERMO DE REFERÊNCIA")))) == [(T, 1, 4)]
    juntos = arquivo(d.estudo(None, cab=f"{CAB}\nESTUDO TÉCNICO PRELIMINAR"), d.termo(None, cab=f"{CAB}\nTERMO DE REFERÊNCIA"))
    assert _seguras(p.separar_em_partes(juntos)) == [(S, 1, 5), (T, 6, 9)]


# ---------- o que não abre parte

@pytest.mark.parametrize("linhas", [
    ("mercado com base em valores encontrados na internet, conforme especificado no item 4 e 7 do", "Estudo Técnico Preliminar- ETP."),
    ("Será recusado o produto cuja descrição não atenda às constantes no", "Termo de Referência."),
    ("será formalizado por documento denominado ATA, nos termos do", "Anexo X deste Edital."),
    ("será assinado pelo mesmo Responsável Técnico, conforme,", "ANEXO VI."),
    ("Nacional de Regulação, aprovada por meio do", "Anexo XXVI da Portaria de Consolidação nº 2 de 28/09/2017"),
    ("Termo de Referência, que não possuam registro de sanção que impeça a", "contratação."),
    ("ANEXO III, integrante deste Edital, observadas as condições",),
    ("CONFORME ESTABELECIDO NO TERMO DE REFERÊNCIA",),
    ("os equipamentos seguem o ANEXO II – RELAÇÃO DOS EQUIPAMENTOS e são entregues até o décimo dia",),
    ("15.1 ANEXO I.I - MAPA DO MUNICÍPIO",)])
@pytest.mark.parametrize("no_alto", [True, False])
def test_a_citacao_e_o_fim_de_uma_frase_nao_cortam_o_documento(linhas, no_alto):
    paginas = d.edital()
    paginas[1] = "\n".join([CAB, *linhas, paginas[1].removeprefix(CAB).strip()]) if no_alto else "\n".join([paginas[1], *linhas, enche()])
    assert _seguras(p.separar_em_partes(arquivo(paginas, d.termo()))) == [(E, 1, 3), (T, 4, 7)]


@pytest.mark.parametrize("lista", [
    "10. ANEXOS\nANEXO I – TERMO DE REFERÊNCIA;\nANEXO II – MODELO DE PROPOSTA;\nANEXO III – MINUTA DO CONTRATO;",
    "Integram este Edital os seguintes anexos:\nANEXO I – TERMO DE REFERÊNCIA",
    "19.1. ANEXO I – TERMO DE REFERÊNCIA; 19.2. ANEXO II – MINUTA DO CONTRATO; 19.3. ANEXO III – DECLARAÇÃO",
    "ANEXOS\n1\nANEXO I – TERMO DE REFERÊNCIA\n2\nANEXO II – MODELO DE DECLARAÇÃO DE CIÊNCIA DA VEDAÇÃO DO ART. 3º\nda resolução do conselho;\n3\nANEXO III – MINUTA DE CONTRATO"])
def test_a_lista_de_anexos_no_fim_do_edital_nao_abre_parte_e_o_anexo_de_verdade_abre(lista):
    edital = d.edital(fim=f"{lista}\n{d.ASSINADO}")
    assert _seguras(p.separar_em_partes(arquivo(edital, d.termo()))) == [(E, 1, 3), (T, 4, 7)]
    partida = d.edital(fim="10. ANEXOS\nANEXO I – TERMO DE REFERÊNCIA E MEMORIAL")          # a lista continua no alto da página seguinte
    continuacao = [f"{CAB}\nANEXO II – PLANILHA ORÇAMENTO\nANEXO III - PROPOSTA DE DESCONTO\nANEXO IV – MINUTA DO CONTRATO\n{d.ASSINADO}"]
    assert _seguras(p.separar_em_partes(arquivo(partida, continuacao, d.termo()))) == [(E, 1, 4), (T, 5, 8)]


def test_a_pagina_que_abre_com_o_numeral_solto_e_o_titulo_de_outro_anexo_nao_e_lista():
    proposta = d.proposta("ANEXO I\nANEXO II – MODELO DE PROPOSTA COMERCIAL")
    partes = p.separar_em_partes(arquivo(d.edital(), d.termo(), proposta, d.declaracao("ANEXO III – DECLARAÇÃO DE PORTE")))
    assert _seguras(partes)[:3] == [(E, 1, 3), (T, 4, 7), (A, 8, 8)] and partes[2].titulo == "ANEXO II – MODELO DE PROPOSTA COMERCIAL"


def test_o_ultimo_item_da_lista_acaba_em_ponto_mesmo_com_uma_numeracao_logo_abaixo():
    lista = ("Integram este Edital os seguintes anexos:\nANEXO I – TERMO DE REFERÊNCIA; 25894484\nANEXO II – UNIFORMES\nANEXO III – MINUTA DE CONTRATO E SEUS ANEXOS.\n"
             "ORIENTAÇÕES PARA BAIXAR OS ANEXOS\n1. Em Contratações;\n2. Em Pesquisa;")
    # e a página que abre com dois títulos de anexo, cada um com o nome embaixo, não é a lista que continua
    folha = [f"{CAB}\nANEXO I\nTERMO DE REFERÊNCIA DA CONTRATAÇÃO, NA PASTA AO LADO\nANEXO II\nUNIFORMES (Individual)\n{enche(6)}"]
    partes = p.separar_em_partes(arquivo(d.edital(fim=f"{lista}\n{d.ASSINADO}"), folha, d.minuta()))
    assert _seguras(partes) == [(E, 1, 3), (A, 4, 4), (M, 5, 6)] and partes[0].acaba_em is None


@pytest.mark.parametrize("nome", ["MODELO DE ARCADA DENTÁRIA", "PLANILHA MAGNÉTICA DE PAREDE", "DECLARAÇÃO DE NASCIDO VIVO"])
def test_o_nome_de_um_item_da_tabela_nao_e_o_titulo_de_um_anexo(nome):
    folhas = [f"{CAB}\nItem\nDescrição do objeto\nUnidade\nQuantidade\n{primeira}\n{enche(6)}" for primeira in ("CANECA DE LOUÇA ESMALTADA", nome)]
    assert _seguras(p.separar_em_partes(arquivo(d.edital(), folhas, d.termo()))) == [(E, 1, 5), (T, 6, 9)]


def test_a_quantidade_de_um_item_nao_e_a_secao_1():
    quadro = [f"{CAB}\nANEXO A – ÓRGÃOS PARTICIPANTES\n{enche(3)}", f"{CAB}\n14087\n1.0 QUILOGRAMAS\n2.0 LITROS\n3.0 PACOTES\n1.0 QUILOGRAMAS\n2.1 LITROS\n3.1 CAIXAS\n{enche(3)}"]
    assert _seguras(p.separar_em_partes(arquivo(d.edital(), d.termo(), quadro, d.proposta())))[1] == (T, 4, 9)


def test_o_contrato_e_a_ata_de_outros_orgaos_na_pesquisa_de_preco_nao_abrem_parte():
    estudo = d.estudo()
    estudo[1] += "\nContratos parecidos de outros órgãos:\nCONTRATO N° 023/2024 - PREFEITURA DE OUTRA CIDADE\nATA DE REGISTRO DE PREÇO N°011/2025\n" + enche()
    assert _seguras(p.separar_em_partes(arquivo(estudo))) == [(S, 1, 5)]


def test_a_lista_numerada_de_itens_nao_e_um_documento_novo():
    termo = d.termo()
    termo[1] += "\n" + "\n".join(f"{i} CADEIRA DE MADEIRA DO TIPO {chr(64 + i)}" for i in range(1, 9))
    assert _seguras(p.separar_em_partes(arquivo(d.edital(), termo, d.proposta())))[:2] == [(E, 1, 3), (T, 4, 7)]


def test_o_cabecalho_do_termo_nas_paginas_do_edital_nao_faz_da_pagina_do_meio_o_comeco_dele():
    edital = [d.edital()[0], *(pagina.replace(CAB, f"{CAB}\nTERMO DE REFERÊNCIA") for pagina in d.edital()[1:])]
    partes = p.separar_em_partes(arquivo(edital, d.termo(cab=f"{CAB}\nTERMO DE REFERÊNCIA")))
    assert _seguras(partes) == [(E, 1, 3), (T, 4, 7)]


# ---------- a página dividida

def test_o_documento_que_comeca_no_meio_da_pagina_traz_so_o_texto_dele_e_nenhuma_letra_some():
    edital, termo = d.edital(), d.termo()
    texto = arquivo(edital[:-1], [f"{edital[-1]}\n{termo[0].removeprefix(CAB).strip()}"], termo[1:])
    partes = p.separar_em_partes(texto)
    assert _seguras(partes) == [(E, 1, 3), (T, 3, 6)]
    do_edital, do_termo = (p.texto_da_parte(texto, x) for x in partes)
    assert do_termo.startswith("ANEXO I – TERMO DE REFERÊNCIA\n1. OBJETO") and do_edital.rstrip().endswith("Matrícula 1234") and do_edital + do_termo == texto


@pytest.mark.parametrize("fim_da_anterior,resto", [
    ("as canecas do lote seguinte são de louça.", "LOTE 5 - 5º ANO, CADERNO DE DESENHO, 4.745"),
    ("a comissão de planejamento conferiu a conta.", "15. APROVAÇÃO DO ORDENADOR DE DESPESAS\nData: 10/10/2026"),
    ("Exemplo, 10 de outubro de 2026.\nMaria Aparecida Souza, Secretária de", "Defesa Social e Trânsito"),
    ("o prazo começa na data em que o órgão", "assinar a ordem de fornecimento. Matrícula 1234")])
def test_o_pouco_texto_do_termo_que_sobra_no_alto_da_pagina_do_estudo_fica_com_o_termo(fim_da_anterior, resto):
    texto = arquivo(d.edital(), d.termo(fim=fim_da_anterior), _com_linhas(d.estudo(None), 0, resto, "ANEXO II – ESTUDO TÉCNICO PRELIMINAR"))
    termo, estudo = p.separar_em_partes(texto)[1:]
    assert (termo.pagina_final, termo.separacao, estudo.pagina_inicial, estudo.separacao) == (8, p.SEGURA, 8, p.SEGURA)
    assert p.texto_da_parte(texto, termo).rstrip().endswith(resto.split("\n")[-1]) and p.texto_da_parte(texto, estudo).startswith("ANEXO II – ESTUDO TÉCNICO PRELIMINAR")


@pytest.mark.parametrize("timbre", ["Superintendência de Compras\nDiretoria de Suprimentos", "TransCon Exemplo\nAutarquia Municipal de Trânsito", "Unidade Solicitante: Merenda\nTR nº 12/2026 – Canecas"])
def test_o_timbre_e_o_cabecalho_do_formulario_acima_do_titulo_ficam_com_a_parte_que_abre(timbre):
    outro = f"{CAB}\n{timbre}"
    partes = p.separar_em_partes(arquivo(d.edital(cab=outro), d.termo(cab=outro)))
    assert _seguras(partes) == [(E, 1, 3), (T, 4, 7)] and partes[1].comeca_em is None


@pytest.mark.parametrize("linhas", [
    ("________________________",),
    ("UNIDADE SOLICITANTE: Superintendência de Redes", "ETP n° 003/2026/SEMED", "IDENTIFICAÇÃO DO TERMO DE REFERÊNCIA: TR nº 12/2026", enche(3))])
def test_o_traco_do_timbre_e_o_numero_do_estudo_no_formulario_nao_cortam_a_primeira_pagina_do_termo(linhas):
    edital, termo = p.separar_em_partes(arquivo(d.edital(), _com_linhas(d.termo(), 0, *linhas)))
    assert (edital.pagina_final, edital.acaba_em, termo.pagina_inicial, termo.comeca_em, termo.pagina_final, termo.separacao) == (3, None, 4, None, 7, p.SEGURA)


def test_o_titulo_no_pe_da_pagina_abre_o_termo_e_o_texto_vem_da_seguinte():
    texto = arquivo(d.edital(fim=f"{d.ASSINADO}\nANEXO I – TERMO DE REFERÊNCIA"), d.termo(None))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.pagina_inicial, termo.pagina_final, termo.separacao) == (3, 3, 7, p.SEGURA)
    assert p.texto_da_parte(texto, termo).startswith("ANEXO I – TERMO DE REFERÊNCIA\f")
    # e também quando a página seguinte traz o título de novo: o do pé já é do termo, e não o fim do edital
    texto = arquivo(d.edital(fim=f"{d.ASSINADO}\nANEXO I – TERMO DE REFERÊNCIA"), d.termo("TERMO DE REFERÊNCIA"))
    edital, termo = p.separar_em_partes(texto)
    assert (edital.pagina_final, termo.pagina_inicial, termo.pagina_final, termo.separacao) == (3, 3, 7, p.SEGURA)
    assert p.texto_da_parte(texto, edital).rstrip().endswith("Matrícula 1234")
    # e quando a página do título só tem, acima dele, a última assinatura do documento de antes
    texto = arquivo(d.termo("TERMO DE REFERÊNCIA"), [f"{CAB}\nMarcos Fernandes\nSecretário Municipal de Urbanismo\nESTUDO TÉCNICO PRELIMINAR - ETP\nAnexo V"], d.estudo(None))
    termo, estudo = p.separar_em_partes(texto)
    assert (termo.pagina_final, estudo.pagina_inicial, estudo.pagina_final) == (5, 5, 10) and p.texto_da_parte(texto, estudo).startswith("ESTUDO TÉCNICO PRELIMINAR - ETP")


@pytest.mark.parametrize("de_antes,titulo,novo", [
    ("termo", "À Prefeitura do Município de Exemplo\nANEXO II – MODELO DE PROPOSTA COMERCIAL", "proposta"),
    ("edital", "OBJETO DE ESTUDO:\nANEXO I – ESTUDO TÉCNICO PRELIMINAR", "estudo"),
    ("edital", "1. OBJETO\nANEXO II - TERMO DE REFERÊNCIA", "termo"),
    ("edital", "Habilitação jurídica:\nANEXO I – DOCUMENTAÇÃO EXIGIDA PARA HABILITAÇÃO", "proposta")])
def test_a_linha_do_documento_novo_que_o_pdf_devolve_antes_do_titulo_vai_com_ele(de_antes, titulo, novo):
    antes, depois = getattr(d, de_antes)(), getattr(d, novo)(titulo) if novo == "proposta" else getattr(d, novo)(None)
    alto = depois[0].removeprefix(CAB).strip()
    if novo == "termo":
        alto = alto.removeprefix("1. OBJETO").strip()      # a seção 1 do termo veio antes do título
    texto = arquivo(antes[:-1], [f"{antes[-1]}\n{alto if novo == 'proposta' else f'{titulo}{chr(10)}{alto}'}"], depois[1:])
    primeira, segunda = p.separar_em_partes(texto)[:2]
    assert primeira.separacao == p.SEGURA and p.texto_da_parte(texto, primeira).rstrip().endswith("Matrícula 1234")
    assert p.texto_da_parte(texto, segunda).startswith(titulo.split("\n")[0])


def test_o_titulo_repetido_nas_paginas_seguintes_e_o_cabecalho_do_anexo_que_comecou_no_meio_da_pagina():
    """Sem isso o termo acabava no pé da página do meio, com o título e a primeira folha do anexo dentro dele."""
    titulo, termo = "Anexo I – Manutenção dos Bebedouros – 2026", d.termo()
    folha = lambda: f"{titulo}\nRazão social da empresa, validade da proposta e assinatura do representante legal, com carimbo.\n{enche(8)}"
    texto = arquivo(d.edital(), termo[:-1], [f"{termo[-1]}\n{folha()}"], [f"{CAB}\n{folha()}" for _ in range(2)], d.minuta())
    parte = _da(p.separar_em_partes(texto), T)
    assert (parte.pagina_inicial, parte.pagina_final, parte.separacao) == (4, 7, p.SEGURA) and p.texto_da_parte(texto, parte).rstrip().endswith("Matrícula 1234")


def test_a_cabeca_da_tabela_que_o_pdf_devolve_antes_do_titulo_do_anexo_nao_fica_com_o_termo():
    quadro = [f"{CAB}\nValor\nUnitário\nR$\nTotal R$\nANEXO I\nItem\nDescrição\n{enche(8)}"]
    parte = _da(p.separar_em_partes(arquivo(d.edital(), d.termo(), quadro, d.proposta())), T)
    assert (parte.pagina_final, parte.acaba_em) == (7, None)


def _numa_linha(paginas: list[str]) -> list[str]:
    """O PDF que devolve a página inteira numa linha só, com o timbre antes do texto."""
    return [f"PREFEITURA MUNICIPAL DE EXEMPLO SECRETARIA DE TESTE Página {i} de 9 {pagina.removeprefix(CAB)}".replace("\n", " ") for i, pagina in enumerate(paginas, 1)]


def test_na_pagina_de_uma_linha_so_o_titulo_abre_o_termo_e_a_lista_de_anexos_nao():
    lista = "10. ANEXOS 10.1. ANEXO I – TERMO DE REFERÊNCIA; 10.2. ANEXO II – MODELO DE PROPOSTA; 10.3. ANEXO III – DECLARAÇÃO"
    partes = p.separar_em_partes("\f".join(_numa_linha(d.edital(fim=lista) + d.termo() + d.proposta())))
    assert _seguras(partes)[:2] == [(E, 1, 3), (T, 4, 7)] and partes[1].titulo.startswith("ANEXO I – TERMO DE REFERÊNCIA")


def test_o_titulo_colado_na_palavra_de_antes_abre_o_termo_na_pagina_de_uma_linha_so():
    paginas = _numa_linha(d.edital() + d.termo(None))
    paginas[3] = paginas[3].replace("1. OBJETO", "SETOR ADMINISTRATIVOTERMO DE REFERÊNCIACONTRATAÇÃO DE FORNECEDOR 1. OBJETO", 1)
    partes = p.separar_em_partes("\f".join(paginas))
    assert [x[0] for x in _seguras(partes)] == [E, T] and _da(partes, T).pagina_inicial == 4 and _da(partes, T).titulo == "TERMO DE REFERÊNCIA"


def test_no_word_sem_paginas_os_documentos_dividem_a_pagina_unica():
    texto = "\n".join(pagina.removeprefix(CAB) for pagina in d.edital() + d.termo() + d.minuta())
    partes = p.separar_em_partes(texto)
    assert _seguras(partes) == [(E, 1, 1), (T, 1, 1), (M, 1, 1)] and "".join(p.texto_da_parte(texto, x) for x in partes) == texto
    # e o documento sozinho, com o título do cabeçalho no fim, é um só
    sozinho = "\n".join(pagina.removeprefix(CAB) for pagina in d.termo(None)) + "\nPREFEITURA DE EXEMPLO\nTERMO DE REFERÊNCIA\nCOMPLETO"
    assert _seguras(p.separar_em_partes(sozinho)) == [(T, 1, 1)]


# ---------- os anexos do próprio documento

def test_o_anexo_do_termo_nao_fica_com_o_edital_nem_toma_o_lugar_do_estudo():
    planilha = [f"{CAB}\nANEXO I DO TERMO DE REFERÊNCIA – PLANILHA\n{enche(9)}"]
    partes = p.separar_em_partes(arquivo(d.edital(), d.termo(), planilha, d.estudo("ANEXO II – ESTUDO TÉCNICO PRELIMINAR"), d.proposta("ANEXO III – MODELO DE PROPOSTA COMERCIAL")))
    termo, estudo = _da(partes, T), _da(partes, S)
    assert termo.pagina_final in (7, 8) and (estudo.pagina_inicial, estudo.pagina_final) == (9, 13) and {termo.separacao, estudo.separacao} == {p.SEGURA}


@pytest.mark.parametrize("titulo", ["COTAÇÃO DE PREÇOS", "MAPA COMPARATIVO DE PREÇOS", "ORÇAMENTO DE VENDA", "PREÇO MÉDIO", "NOTA TÉCNICA", "MATRIZ DE GERENCIAMENTO DE RISCOS"])
def test_o_papel_de_preco_e_a_nota_tecnica_depois_do_termo_nao_ficam_com_ele(titulo):
    folha = [f"{CAB}\n{titulo}\n{enche(9)}"]
    assert _seguras(p.separar_em_partes(arquivo(d.edital(), d.termo(), folha)))[1] == (T, 4, 7)


def test_o_anexo_com_o_numero_da_compra_no_titulo_tem_o_nome_na_linha_de_baixo():
    titulo = "ANEXO VI - CONCORRÊNCIA ELETRÔNICA Nº 00001/2026\nESTUDO TÉCNICO PRELIMINAR - ETP [divulgação conjunta com o edital]\nOBSERVAÇÃO: este anexo é o estudo que o órgão fez.\n" + enche(4)
    partes = p.separar_em_partes(arquivo(d.edital(), d.termo(), d.estudo(titulo)))
    assert _seguras(partes) == [(E, 1, 3), (T, 4, 7), (S, 8, 12)] and partes[2].comeca_em is None


def test_a_minuta_da_ata_com_o_titulo_em_minusculas_nao_fica_com_o_edital():
    partes = p.separar_em_partes(arquivo(d.edital(), d.ata("Minuta da Ata de Registro de Preços nº XXX/XXXX")))
    assert _seguras(partes) == [(E, 1, 3), (R, 4, 5)]


def test_a_proposta_do_edital_nao_fica_no_fim_do_termo():
    for titulo in ("ANEXO II – MODELO DE PROPOSTA COMERCIAL", "Anexo II - Planilha de Preços", "ANEXO II\nMODELO DE PROPOSTA"):
        assert _seguras(p.separar_em_partes(arquivo(d.edital(), d.termo(), d.proposta(titulo), d.minuta())))[1] == (T, 4, 7)


# ---------- o que faz a parte duvidosa

@pytest.mark.parametrize("titulo", ["ANEXO I\nPROJETO BÁSICO DE LICITAÇÃO, PROJETOS DE ENGENHARIA E MEMORIAL", "ANEXO I – TERMO DE REFERÊNCIA", "ANEXO Il - TERMO DE REFERÊNCIA",
                                    "ANEXO I\nTERMO DE REFERÊNCIA\nVide o arquivo específico em que se encontra o conteúdo deste Anexo."])
def test_a_folha_de_rosto_do_termo_nao_e_termo_seguro(titulo):
    partes = p.separar_em_partes(arquivo(d.edital(), capa(titulo), d.proposta()))
    assert _resumo(partes) == [(E, 1, 3), (T, 4, 4), (A, 5, 5)] and partes[1].separacao == p.DUVIDOSA and "folha de rosto" in partes[1].motivo


def test_a_folha_de_rosto_da_minuta_da_ata_e_do_estudo_tambem_e_duvidosa_e_a_declaracao_curta_nao():
    partes = p.separar_em_partes(arquivo(d.edital(), capa("ANEXO III – MINUTA DE CONTRATO"), capa("ANEXO IV – MINUTA DA ATA DE REGISTRO DE PREÇOS"), capa("ANEXO V – ESTUDO TÉCNICO PRELIMINAR"),
                                          d.declaracao("ANEXO VI – DECLARAÇÃO DE PORTE")))
    assert [(x.tipo, x.separacao) for x in partes] == [(E, p.SEGURA), (M, p.DUVIDOSA), (R, p.DUVIDOSA), (S, p.DUVIDOSA), (A, p.SEGURA)]


def test_a_folha_de_rosto_seguida_do_termo_e_uma_parte_so_e_segura():
    assert _seguras(p.separar_em_partes(arquivo(d.edital(), capa("ANEXO I – TERMO DE REFERÊNCIA"), d.termo("TERMO DE REFERÊNCIA"))))[1] == (T, 4, 8)


@pytest.mark.parametrize("titulo,corpo", [
    ("TERMO DE RATIFICAÇÃO - HOMOLOGAÇÃO\nPROCESSO ADMINISTRATIVO Nº 209/2024\nDISPENSA DE LICITAÇÃO Nº 042/2024", "Ratifico a dispensa e homologo o resultado."),
    ("ERRATA Nº 01\nPREGÃO ELETRÔNICO Nº 010/2026\nONDE SE LÊ:", "a sessão pública é no dia dez."),
    ("EDITAL DE INTIMAÇÃO DE INÍCIO DE AÇÃO FISCAL", "O contribuinte tem trinta dias para se apresentar."),
    ("ATA FINAL\nDispensa Eletrônica - 9/2026", "Fase de lances encerrada. Empate entre dois. Desclassificado o terceiro. Adjudicado ao pregoeiro o primeiro lugar. Dos recursos: nenhum. Poderão participar todos.")])
def test_o_documento_que_so_cita_o_numero_da_compra_nao_e_edital_seguro(titulo, corpo):
    partes = p.separar_em_partes(arquivo([f"{CAB}\n{titulo}\n{corpo}\n{enche(12)}" for _ in range(3)]))
    assert not any(x.tipo in p.PRINCIPAIS and x.separacao == p.SEGURA for x in partes)


def test_a_pagina_sem_texto_no_corpo_deixa_a_parte_duvidosa_e_a_do_fim_a_dos_anexos_e_a_folha_de_rosto_nao():
    termo = d.termo()
    def situacao(paginas):
        return _da(p.separar_em_partes(arquivo(paginas) + "\f"), T).separacao
    assert situacao([*termo, "   "]) == p.SEGURA
    assert situacao([*termo, "  ", f"{CAB}\nTABELA DE CANECAS POR ESCOLA\n{enche(9)}"]) == p.SEGURA      # as assinaturas já vieram, e a página é de um anexo
    assert situacao([f"{CAB}\nANEXO I – TERMO DE REFERÊNCIA", *d.termo("TERMO DE REFERÊNCIA")]) == p.SEGURA
    faltando = _da(p.separar_em_partes(arquivo([termo[0], "  ", *termo[2:]])), T)
    assert faltando.separacao == p.DUVIDOSA and "sem texto legível" in faltando.motivo and "a primeira é a 2" in faltando.motivo


def test_o_texto_ilegivel_do_pdf_e_pagina_sem_texto_e_a_ligadura_perdida_nao():
    lixo = "\x01\x02ab\x03\x04 \x05\x06cd\x0e\x0f " * 10
    assert p.pagina_ilegivel(lixo) and p.pagina_ilegivel("texto (cid:12)(cid:13)(cid:14)(cid:15)(cid:16)(cid:17)(cid:18)(cid:19) " * 3)
    assert not p.pagina_ilegivel(d.termo()[0]) and not p.pagina_ilegivel(d.termo()[0].replace("destinados", "des(cid:415)nados") + " des(cid:415)no" * 3 + enche(12))
    (parte,) = p.separar_em_partes(f"{lixo}\f{lixo}")
    assert (parte.tipo, parte.separacao) == (N, p.DUVIDOSA) and "sem texto legível" in parte.motivo


def _contadas(paginas: list[str], total: int, primeira: int = 1) -> list[str]:
    return [f"{pagina}\nPágina {i} de {total}" for i, pagina in enumerate(paginas, primeira)]


def test_o_arquivo_publicado_pela_metade_deixa_a_parte_duvidosa():
    metade = _da(p.separar_em_partes(arquivo(_contadas(d.estudo()[:4], 12))), S)
    assert metade.separacao == p.DUVIDOSA and "acaba na página 4 de 12" in metade.motivo
    assert _da(p.separar_em_partes(arquivo(_contadas(d.estudo(), 5))), S).separacao == p.SEGURA
    assert _da(p.separar_em_partes(arquivo(_contadas(d.estudo(), 12))), S).separacao == p.SEGURA       # o documento foi assinado, e o que falta são os anexos dele


def test_o_contador_que_volta_ao_1_separa_os_documentos_sem_titulo_e_sem_numeracao():
    def sem_numeros(secoes):
        return [secao.partition(". ")[2] for secao in secoes]
    termo, estudo = d.documento(sem_numeros(d.DO_TERMO), fim=""), d.documento(sem_numeros(d.DO_ESTUDO), fim="")
    assert _seguras(p.separar_em_partes(arquivo(_contadas(termo, 4), _contadas(estudo, 5)))) == [(T, 1, 4), (S, 5, 9)]


def test_a_segunda_copia_do_termo_no_mesmo_arquivo_e_duvidosa():
    termo = d.termo()
    partes = p.separar_em_partes(arquivo(d.edital(), termo, termo))
    assert _resumo(partes) == [(E, 1, 3), (T, 4, 7), (T, 8, 11)] and [x.separacao for x in partes] == [p.SEGURA, p.SEGURA, p.DUVIDOSA]
    assert "outra cópia da parte que começa na página 4" in partes[2].motivo


def test_no_word_sem_paginas_a_segunda_copia_comeca_no_titulo_dela():
    estudo = "\n".join(pagina.removeprefix(CAB) for pagina in d.estudo("ESTUDO TÉCNICO PRELIMINAR\nVERSÃO: VS.01", por_pagina=5))
    estudo += "\n" + enche(60)
    texto = f"{estudo}\n{estudo}"
    primeira, segunda = p.separar_em_partes(texto)
    assert (primeira.separacao, segunda.separacao) == (p.SEGURA, p.DUVIDOSA) and p.texto_da_parte(texto, segunda).lstrip().startswith("ESTUDO TÉCNICO PRELIMINAR\nVERSÃO")


def test_os_estudos_de_dois_orgaos_em_seguida_sao_duas_partes_e_o_edital_com_quadro_resumo_e_uma():
    so_dele = lambda n: "Só aqui: " + " ".join(f"motivo{chr(97 + n)}{chr(97 + i)}{chr(97 + k)}raro" for k in range(9) for i in range(26))      # duas cópias teriam as mesmas palavras
    outro = [f"{pagina.replace('louça', 'aço')}\n{so_dele(n)}" for n, pagina in enumerate(d.estudo())]
    partes = p.separar_em_partes(arquivo(d.termo("TERMO DE REFERÊNCIA"), d.estudo(), outro))
    assert _seguras(partes) == [(T, 1, 4), (S, 5, 9), (S, 10, 14)]
    # o edital de obras de Contagem abre com um quadro que resume todas as seções dele: as duas numerações são do mesmo documento
    resumo = d.documento(d.DO_EDITAL, 9, titulo="EDITAL NÚMERO 1/2026", fim=so_dele(7))
    assert _seguras(p.separar_em_partes(arquivo(resumo, d.edital("CONCORRÊNCIA ELETRÔNICA NÚMERO 1/2026")))) == [(E, 1, 4)]


def test_no_texto_cortado_a_ultima_parte_e_duvidosa_e_as_outras_nao():
    texto = arquivo(d.edital(), d.termo(), d.proposta())
    assert [x.separacao for x in p.separar_em_partes(texto)] == [p.SEGURA] * 3
    cortadas = p.separar_em_partes(texto, cortado=True)
    assert [x.separacao for x in cortadas] == [p.SEGURA, p.SEGURA, p.DUVIDOSA] and "cortado" in cortadas[-1].motivo


def test_o_arquivo_que_nao_fala_do_objeto_e_de_outra_compra():
    texto = arquivo(d.edital(), d.termo())
    partes = p.separar_em_partes(texto)
    assert p.confere_com_o_objeto(partes, d.OBJETO, texto) == partes == p.confere_com_o_objeto(partes, None, texto)
    assert p.confere_com_o_objeto(partes, "Registro de preços para futura e eventual contratação de empresa especializada", texto) == partes      # só palavras comuns: não há o que conferir
    assert p.confere_com_o_objeto(partes, "REGISTRO DE PREÇOS PARAAQUISIÇÃO DE CANECASDE LOUÇA", texto) == partes                                   # as palavras que a digitação colou
    outra = p.confere_com_o_objeto(partes, "Serviços de dedetização e desratização das unidades de saúde", texto)
    assert _resumo(outra) == _resumo(partes) and {x.separacao for x in outra} == {p.DUVIDOSA} and "parece ser de outra compra" in outra[0].motivo


def test_quem_chama_diz_quanto_do_objeto_o_arquivo_tem_de_trazer():
    """Um terço das palavras próprias em Contagem, e um quarto na compra de outro órgão. O objeto deste teste tem 10 palavras próprias, e o arquivo traz 3."""
    texto, objeto = arquivo(d.edital(), d.termo()), d.OBJETO_QUASE_DE_OUTRA_COMPRA
    partes = p.separar_em_partes(texto)
    assert p.de_outra_compra(objeto, texto) == p.de_outra_compra(objeto, texto, p.FRACAO_DO_OBJETO) == "o arquivo parece ser de outra compra: traz 3 das 10 palavras próprias do objeto desta"
    assert p.de_outra_compra(objeto, texto, p.FRACAO_DO_OBJETO_DE_FORA) is None and (p.FRACAO_DO_OBJETO, p.FRACAO_DO_OBJETO_DE_FORA) == (1 / 3, 1 / 4)
    assert {x.separacao for x in p.confere_com_o_objeto(partes, objeto, texto)} == {p.DUVIDOSA} and p.confere_com_o_objeto(partes, objeto, texto, p.FRACAO_DO_OBJETO_DE_FORA) == partes
    trocado = "Serviços de dedetização, desratização, descupinização e controle de pombos nas unidades de saúde"
    assert "traz 0 das" in p.de_outra_compra(trocado, texto, p.FRACAO_DO_OBJETO_DE_FORA)


# ---------- a forma do que sai

def test_texto_vazio_nao_tem_partes_e_o_ff_final_nao_vira_pagina():
    assert p.separar_em_partes("") == [] and p.separar_em_partes("  \f ") == []
    assert len(p.paginas_do_texto("a\fb\f")) == 2


def test_as_partes_cobrem_o_arquivo_inteiro_em_ordem():
    texto = arquivo(d.edital(), d.termo(), d.proposta(), d.estudo(), d.minuta(), d.ata())
    partes = p.separar_em_partes(texto)
    assert partes[0].pagina_inicial == 1 and partes[-1].pagina_final == len(p.paginas_do_texto(texto))
    assert all(b.pagina_inicial == a.pagina_final + (0 if b.comeca_em is not None else 1) and a.acaba_em == b.comeca_em for a, b in zip(partes, partes[1:]))


def test_a_parte_vira_dicionario_sem_o_corte_da_pagina():
    parte = p.separar_em_partes(arquivo(d.edital()))[0].como_dicionario()
    assert set(parte) == {"tipo", "pagina_inicial", "pagina_final", "titulo", "separacao", "motivo"} and parte["tipo"] in p.TIPOS and p.VERSAO_DA_REGRA == "4"


def test_o_texto_parou_no_teto_tambem_quando_o_corte_recuou_para_nao_partir_um_cpf():
    assert [p.parou_no_teto("x" * n, 1000) for n in (1000, 1000 - p.FOLGA_DO_TETO + 1, 1000 - p.FOLGA_DO_TETO, 10)] == [True, True, False, False]


def test_a_parte_inteira_trata_dos_assuntos_e_comeca_na_secao_1():
    assert p.esta_inteiro(T, arquivo(d.termo())) and p.esta_inteiro(S, arquivo(d.estudo())) and p.esta_inteiro(E, arquivo(d.edital()))
    assert not p.esta_inteiro(T, arquivo(d.documento(d.DO_TERMO[:2], titulo="TERMO DE REFERÊNCIA")))
    assert not p.esta_inteiro(T, arquivo(d.documento(d.DO_TERMO[3:], titulo="TERMO DE REFERÊNCIA")))


def test_script_le_o_nome_do_arquivo_do_portal_e_recusa_o_que_nao_e_pdf(tmp_path):
    achou = script.NOME.search("https:__pncp.gov.br_api_pncp_v1_orgaos_08435854000102_compras_2025_11_arquivos_5.bin")
    assert achou.groups() == ("08435854000102", "2025", "11", "5")
    zip_ = tmp_path / "a.bin"
    zip_.write_bytes(b"PK\x03\x04qualquer coisa")
    assert script.texto_do_arquivo(zip_, False, None) is None


# ---------- a comparação com a separação feita à mão (cópia local de Contagem)

PASTA_REAL = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18/arquivos_baixados"
COPIA_REAL = pytest.mark.skipif(not PASTA_REAL.exists() or not shutil.which("pdftotext"), reason="a cópia local da leitura de Contagem, ou o pdftotext, não está nesta máquina")
CNPJ_PREFEITURA, CNPJ_TRANSCON = "18715508000131", "08435854000102"
# (cnpj, ano, número da compra, sequencial do arquivo) -> o edital, o termo, o estudo e a minuta lidos à mão em 19/12/2026, ANTES de rodar o código: (tipo, página inicial, página
# final). O último número é a página em que o corpo acaba e começam os anexos do próprio documento: a parte pode parar ali ou levar os anexos.
A_MAO = {
    (CNPJ_PREFEITURA, 2026, 37, 1): [(E, 1, 30, 30), (T, 31, 57, 57), (M, 66, 83, 76)],
    (CNPJ_PREFEITURA, 2026, 99, 1): [(E, 1, 34, 34), (T, 35, 35, 35), (M, 37, 46, 46)],
    (CNPJ_TRANSCON, 2025, 11, 5): [(E, 1, 18, 18), (T, 21, 21, 21), (M, 23, 33, 33)],
    (CNPJ_PREFEITURA, 2026, 149, 2): [(T, 1, 117, 117)],
    (CNPJ_PREFEITURA, 2026, 54, 7): [(T, 1, 18, 18)],
    (CNPJ_PREFEITURA, 2026, 132, 8): [(S, 1, 33, 33)],
    (CNPJ_PREFEITURA, 2026, 16, 1): [(E, 1, 13, 13), (T, 17, 38, 38), (M, 43, 52, 52)],
    (CNPJ_PREFEITURA, 2026, 166, 1): [],
    (CNPJ_PREFEITURA, 2026, 62, 1): [(E, 1, 33, 33), (T, 34, 34, 34), (M, 37, 48, 48)],
    (CNPJ_PREFEITURA, 2026, 160, 2): [(T, 1, 29, 29)],
    (CNPJ_PREFEITURA, 2026, 64, 3): [(T, 1, 71, 71)],
    (CNPJ_TRANSCON, 2026, 3, 9): [(S, 1, 53, 53)],
    (CNPJ_TRANSCON, 2026, 3, 1): [(E, 1, 29, 29), (T, 30, 30, 30), (M, 38, 52, 52)],
    (CNPJ_PREFEITURA, 2026, 44, 1): [(E, 1, 13, 13), (T, 16, 35, 29), (M, 37, 47, 47)],
    (CNPJ_PREFEITURA, 2026, 79, 1): [(E, 1, 17, 17), (T, 20, 20, 20), (M, 23, 33, 33)],
    (CNPJ_PREFEITURA, 2026, 104, 1): [(E, 1, 33, 33), (T, 33, 60, 44), (M, 69, 83, 83)],
}
SO_A_FOLHA_DE_ROSTO = {(CNPJ_PREFEITURA, 2026, 99, 1), (CNPJ_TRANSCON, 2025, 11, 5), (CNPJ_PREFEITURA, 2026, 62, 1), (CNPJ_TRANSCON, 2026, 3, 1), (CNPJ_PREFEITURA, 2026, 79, 1)}


@COPIA_REAL
@pytest.mark.parametrize("chave", sorted(A_MAO))
def test_separacao_igual_a_feita_a_mao_nos_pdfs_com_texto(chave):
    cnpj, ano, numero, sequencial = chave
    texto = script.texto_do_arquivo(PASTA_REAL / f"https:__pncp.gov.br_api_pncp_v1_orgaos_{cnpj}_compras_{ano}_{numero}_arquivos_{sequencial}.bin", False, None)
    partes = [x for x in p.separar_em_partes(texto) if x.tipo in (E, T, S, M)]
    assert [(x.tipo, x.pagina_inicial) for x in partes] == [(tipo, inicial) for tipo, inicial, *_ in A_MAO[chave]]
    assert all(corpo <= x.pagina_final <= final for x, (_, _, final, corpo) in zip(partes, A_MAO[chave], strict=True))
    assert [x.separacao == p.DUVIDOSA for x in partes] == [x.tipo == T and chave in SO_A_FOLHA_DE_ROSTO for x in partes]
