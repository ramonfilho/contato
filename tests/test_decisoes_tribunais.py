"""Testes da leitura das decisoes do TCE-MG: blocos do DOC, resultado, causa, grupo, ranking, atas e noticias do MP."""
from __future__ import annotations

from pathlib import Path

import pytest

from contato import decisoes_tribunais as dt

AMOSTRA = (Path(__file__).parent / "fixtures" / "doc_tce_mg_amostra.txt").read_text(encoding="utf-8")


def decisoes():
    return {d["processo"]: d for d in dt.decisoes_da_edicao(AMOSTRA, 28000, "01/12/2026")}


def test_separa_um_bloco_por_processo_e_corta_o_edital_de_intimacao():
    blocos = dt.separa_blocos(AMOSTRA)
    assert [b["processo"] for b in blocos] == ["1000001", "1000002", "1000003", "986763"]
    assert blocos[0]["campos"]["Natureza"] == "DENÚNCIA"
    assert blocos[0]["campos"]["Denunciado"] == "Prefeitura Municipal de Contagem"
    assert blocos[3]["ementa"] == ""  # intimacao sem ementa: nao e decisao


def test_rodape_e_cabecalho_de_pagina_nao_entram_na_ementa():
    ementa = decisoes()["1000001"]["ementa"]
    assert "Documento assinado" not in ementa and "verificador" not in ementa
    assert "Belo Horizonte, segunda" not in decisoes()["1000002"]["ementa"]


def test_edital_de_intimacao_nao_vira_decisao():
    assert "986763" not in decisoes()


def test_veredito_confirma_a_frase_que_vem_antes_e_rejeita_a_improcedente():
    r = dt.resultado_e_causas(decisoes()["1000001"]["ementa"])
    assert r["resultado"] == "parcialmente procedente"
    assert any("IBAMA" in f for f in r["frases_confirmadas"])
    assert any("COORDENADA" in f for f in r["frases_rejeitadas"])
    assert not any("COORDENADA" in f for f in r["frases_confirmadas"])


def test_causa_por_regra_com_trecho_literal_artigo_e_documento():
    d = decisoes()["1000001"]
    assert d["grupo"] == "com_causa"
    assert d["causa_id"] == "documentos_de_habilitacao"
    assert d["documento"].startswith("edital")
    assert d["trecho"] in d["ementa"]
    assert "IBAMA" in d["trecho"]
    assert d["artigo"] == "art. 9º, I, da Lei n. 14.133/2021"
    assert d["como_causa"] == "regra"
    assert d["contagem"] is True and d["municipio"] == "Contagem"


def test_licitacao_desfeita_vai_para_o_grupo_sem_causa_escrita():
    d = decisoes()["1000002"]
    assert d["resultado"].startswith("extinto sem mérito")
    assert d["grupo"] == "sem_causa_escrita"
    assert d["causa_id"] == "" and d["municipio"] == "Cidade Exemplo"


def test_aposentadoria_fica_fora_de_compra():
    d = decisoes()["1000003"]
    assert d["grupo"] == "fora_de_compra" and d["e_compra"] is False


def test_improcedencia_nao_entra_no_ranking():
    ementa = "DENÚNCIA. PREGÃO ELETRÔNICO. EXIGÊNCIA DE ATESTADO DE CAPACIDADE TÉCNICA. IMPROCEDÊNCIA. ARQUIVAMENTO. Não há irregularidade."
    r = dt.resultado_e_causas(ementa)
    assert r["resultado"] == "improcedente" and r["frases_confirmadas"] == []
    assert dt.causa_da_decisao(r, ementa)["causa_id"] == ""


def test_regularidade_do_ibama_nao_vira_improcedencia():
    r = dt.resultado_e_causas("DENÚNCIA. EXIGÊNCIA DE CERTIFICADO DE REGULARIDADE DO IBAMA. RESTRIÇÃO INJUSTIFICADA. PROCEDÊNCIA. MULTA AFASTADA.")
    assert r["resultado"] == "procedente"


def test_cautelar_conta_como_irregularidade_apontada():
    ementa = ("DENÚNCIA. MEDIDA CAUTELAR. PREGÃO ELETRÔNICO. REGISTRO DE PREÇOS. AUSÊNCIA DE ESTUDO TÉCNICO PRELIMINAR. "
              "SUSPENSÃO DO CERTAME. DECISÃO MONOCRÁTICA REFERENDADA. 1. Presentes os requisitos.")
    r = dt.resultado_e_causas(ementa)
    assert r["resultado"].startswith("cautelar")
    assert dt.causa_da_decisao(r, ementa)["causa_id"] == "planejamento_termo_de_referencia"


def test_frase_sem_palavra_de_defeito_nao_e_causa():
    assert dt.acha_causa("CREDENCIAMENTO.") is None
    assert dt.acha_causa("EXIGÊNCIA DE ATESTADO DE CAPACIDADE TÉCNICA SEM JUSTIFICATIVA.")[0] == "qualificacao_tecnica"


def test_artigo_de_rito_nao_e_o_artigo_citado():
    texto = "nos termos do art. 258, III, do Regimento Interno, e do art. 37, XXI, da Constituição da República"
    assert dt.acha_artigo(texto) == "art. 37, XXI, da Constituição da República"
    assert dt.acha_artigo("nada citado aqui") == ""


def test_tipo_do_processo():
    assert dt.tipo_do_processo("DENÚNCIA") == "denuncia"
    assert dt.tipo_do_processo("Representação") == "representacao"
    assert dt.tipo_do_processo("RECURSO ORDINÁRIO") == "recurso"
    assert dt.tipo_do_processo("APOSENTADORIA") == "outro"


def test_junta_sem_repetir_fica_com_a_primeira_edicao():
    a = dict(decisoes()["1000001"])
    b = dict(a, edicao=29000)
    assert len(dt.junta_sem_repetir([b, a])) == 1
    assert dt.junta_sem_repetir([b, a])[0]["edicao"] == 28000


def test_ranking_conta_so_o_grupo_com_causa_e_traz_um_exemplo():
    ds = list(decisoes().values())
    r = dt.ranking(ds)
    assert [x["causa_id"] for x in r] == ["documentos_de_habilitacao"]
    assert r[0]["decisoes_com_esta_causa_principal"] == 1
    assert r[0]["exemplo_link"] == "https://doc.tce.mg.gov.br/Busca/ViewDiario/28000"


ATA = """Processo referente: 1188194, Representação, Instituto
1203985, Recurso Ordinário
Recorrentes: Fulano
Processo referente: 1188194, Representação, Instituto
de Previdência de Buritis
Procurador: Beltrano - OAB/MG 139385.
DECISÃO: Negado provimento ao recurso ordinário,
mantendo-se inalterada a decisão proferida na
Representação n. 1188194, por unanimidade.
CONSELHEIRO ALENCAR
Millena Cristina - OAB/MG
220098, Pedro Henrique Costa - OAB/MG 224174
1204155, Denúncia, Consórcio Intermunicipal
Denunciantes: Alfa
DECISÃO: Reconhecida a perda superveniente do
objeto da denúncia e determinada a extinção do processo.
"""


def test_item_de_ata_com_decisao_e_sem_nome_de_advogado_virando_item():
    itens = dt.separa_itens_de_ata(ATA)
    assert [i["processo"] for i in itens] == ["1203985", "1204155"]
    assert itens[0]["natureza"] == "Recurso Ordinário"
    assert "Negado provimento" in itens[0]["decisao"]
    assert itens[1]["natureza"] == "Denúncia" and itens[1]["orgao"].startswith("Consórcio")


MP = """Notícia de Irregularidade nº 349.2026.206
Jurisdicionado: Prefeitura Municipal de Contagem
Decisão nº 38/2026
NOTÍCIA DE IRREGULARIDADE. CONTAGEM. LICITAÇÃO.
EXIGÊNCIA DE CENTRO DE DISTRIBUIÇÃO NO MUNICÍPIO LICITANTE.
ARQUIVAMENTO.
1. Texto da tese.
Belo Horizonte, 4 de novembro de 2026.
FULANO
"""


def test_noticia_de_irregularidade_do_mpc():
    n = dt.separa_noticias_mp(MP)
    assert len(n) == 1 and n[0]["noticia"] == "349.2026.206"
    assert n[0]["jurisdicionado"] == "Prefeitura Municipal de Contagem"
    assert n[0]["ementa"].startswith("NOTÍCIA DE IRREGULARIDADE. CONTAGEM.")
    assert "Belo Horizonte" not in n[0]["ementa"]


# --- itens da rodada de 19/12/2026: seção EDITAL, "licitude", sanada, causa sem classe, leituras e linha de comando ---
def test_edital_solto_nao_corta_a_ementa():
    from contato import decisoes_tribunais as d
    assert d._CABECALHO_DE_SECAO.search("EDITAL DE CONCURSO") and d._CABECALHO_DE_SECAO.search("EDITAL DE LICITAÇÃO")
    assert not d._CABECALHO_DE_SECAO.search("EDITAL IRREGULAR. EXIGÊNCIA INDEVIDA.")


def test_licitude_nao_e_licitacao():
    from contato import decisoes_tribunais as d
    assert not d.e_compra("ACUMULAÇÃO DE CARGOS. LICITUDE DA ACUMULAÇÃO.", "Consulta")
    assert not d.e_compra("Edital de licitação para obra.", "Aposentadoria")
    assert d.e_compra("DENÚNCIA. LICITAÇÃO. EDITAL. EXIGÊNCIA INDEVIDA.", "Denúncia")


def test_aplica_leituras_exige_trecho_literal():
    from contato import decisoes_tribunais as d
    dec = [{"processo": "1", "numero": "1", "edicao": 5, "ementa": "DENÚNCIA. EXIGÊNCIA INDEVIDA. PROCEDENTE.", "grupo": "a_ler", "causa": "", "causa_id": "",
            "causas": [], "documento": "", "artigo": "", "trecho": "", "como_causa": "", "resultado": "a ler", "decisao": "", "contagem": True}]
    ok, n = d.aplica_leituras(dec, [{"processo": "1", "edicao": 5, "grupo": "com_causa", "causa": "c", "causa_id": "x", "documento": "edital", "trecho": "EXIGÊNCIA INDEVIDA."}])
    assert n == 1 and ok[0]["como_causa"] == "leitura" and ok[0]["grupo"] == "com_causa"
    with pytest.raises(Exception):
        d.aplica_leituras(dec, [{"processo": "1", "edicao": 5, "grupo": "com_causa", "causa": "c", "causa_id": "x", "documento": "edital", "trecho": "frase inventada"}])


def test_ranking_conta_so_com_causa():
    from contato import decisoes_tribunais as d
    base = {"grupo": "com_causa", "causa_id": "a", "causas": ["a", "b"], "numero": "1", "data": "2026-01-01", "link": "l", "orgao": "o", "municipio": "m",
            "decisao": "d", "causa": "c", "documento": "doc", "artigo": "art", "trecho": "t", "como_causa": "regra"}
    r = d.ranking_das_linhas([base, dict(base, numero="2"), dict(base, grupo="improcedente")])
    assert r[0]["causa_id"] == "a" and r[0]["decisoes_com_esta_causa_principal"] == 2 and r[0]["decisoes_que_citam_esta_causa"] == 2


def test_classe_achada_so_no_texto_da_tese_nao_vale():
    """Em 40 decisoes lidas por modelo, 9 de 11 com a classe vinda so da tese estavam erradas: a decisao vai para sem_causa_escrita."""
    ementa = ("DENÚNCIA. PREGÃO ELETRÔNICO. REGISTRO DE PREÇOS. PROCEDÊNCIA PARCIAL. RECOMENDAÇÃO. ARQUIVAMENTO. "
              "1. É irregular a exigência de atestado de capacidade técnica sem justificativa.")
    r = dt.resultado_e_causas(ementa)
    c = dt.causa_da_decisao(r, ementa)
    assert c["causa_id"] == "" and c["como_causa"] == "regra (texto da tese)"
    d = {"e_compra": True, "natureza": "Denúncia", "resultado": r["resultado"], **c}
    assert dt.grupo_da_decisao(d) == "sem_causa_escrita"


def test_item_de_ata_referendado_ou_procedente_nao_fica_para_ler():
    base = {"natureza": "Denúncia", "processo": "1", "edicao": 28285, "data": "2025-10-08", "orgao": "Prefeitura", "processo_referente": "", "texto": ""}
    cautelar = dt.linha_da_ata({**base, "decisao": "Referendada a decisão monocrática do Relator, pela suspensão do edital."})
    procedente = dt.linha_da_ata({**base, "decisao": "No mérito, pela procedência parcial da denúncia, sem aplicação de multa."})
    assert cautelar["grupo"] == "sem_causa_escrita" and "cautelar referendada" in cautelar["resultado"]
    assert procedente["grupo"] == "sem_causa_escrita" and procedente["resultado"].startswith("procedente")


# ---------------------------------------------------------------------------
# A ementa termina no começo do item seguinte do diário, mesmo sem a linha "Processo n." (separador, 20/12/2026)
# ---------------------------------------------------------------------------

def _edicao(ementa_linhas: list[str], depois: list[str]) -> str:
    cabeca = ["Processo nº: 1000010", "Natureza: DENÚNCIA", "Denunciante: Empresa X", "Denunciada: Prefeitura Municipal de Contagem",
              "MPTC: Fulano", "Relator: Conselheiro Beltrano", "Sessão: 01/02/2026", "Inteiro Teor", "EMENTA:"]
    return "\n".join(cabeca + ementa_linhas + depois) + "\n"


EMENTA_LIMPA = ["DENÚNCIA. PREGÃO ELETRÔNICO. EXIGÊNCIA DE MARCA. PROCEDÊNCIA. 1. A exigência de marca restringe a competitividade", "do certame, nos termos do art. 7º da Lei n. 8.666/1993."]
FIM = "restringe a competitividade do certame, nos termos do art. 7º da Lei n. 8.666/1993."


@pytest.mark.parametrize("cauda", [
    # os 3 casos de averbação de aposentadoria (1127107, 1120000, 1203929)
    ["DECISÃO MONOCRÁTICA - PUBLICAÇÃO DE", "AVERBAÇÃO", "(art. 245, §2º, I da Resolução n. 24/2023)", "O Tribunal de Contas intima as partes."],
    ["1180634, APOSENTADORIA, SECRETARIA DE ESTADO DE", "PLANEJAMENTO E GESTÃO, 2024.", "Aposentando(a): FLAVIA MARIA RIBEIRO", "Arquivo(s): DECISÃO MONOCRÁTICA"],
    ["Belo Horizonte, sexta-feira, 06 de novembro de 2026", "1175696, APOSENTADORIA, INSTITUTO DE", "PREVIDÊNCIA MUNICIPAL, 2024.", "Aposentando(a): DENIZE"],
    # cabeçalho do item seguinte (pelo menos 5 formas)
    ["Processo nº: 1177644 e 1177691", "Natureza: AGRAVO", "Agravante: Prefeitura Municipal de Ibirité"],
    ["Processos nº: 1144870 e 1144917", "Natureza: RECURSO ORDINÁRIO"],
    ["Processo: 1144805", "Natureza: DENÚNCIA", "Denunciante: Selt Engenharia Ltda."],
    ["ERRATA", "Processo nº: 1207961 *", "Natureza: CONSULTA"],
    ["Natureza: DENÚNCIA", "Denunciante: Telas Santo Antônio Ltda.", "Denunciada: Prefeitura Municipal de Bocaiúva", "Sessão: 27/05/2024", "Inteiro Teor", "EMENTA:"],
    ["Procuradores: Fulano, OAB/MG 1.000", "MPTC: Daniel", "Relator: Conselheiro X", "Sessão: 16/09/2025", "Inteiro Teor", "EMENTA:", "DENÚNCIA. OUTRA DECISÃO."],
    ["Relator: Conselheiro em exercício Adonias Monteiro", "Sessão: 06/08/2025", "Inteiro Teor", "EMENTA:", "ASSUNTO ADMINISTRATIVO."],
    ["PROCESSOS ADIADOS DA SESSÃO DE 14 DE MAIO DE 2024", "CONSELHEIRO AGOSTINHO PATRUS", "Relator: Cons. Subst. Telmo"],
])
def test_a_ementa_termina_no_comeco_do_item_seguinte(cauda):
    texto = _edicao(EMENTA_LIMPA, cauda + ["texto do item seguinte que nao e desta decisao"])
    b = [x for x in dt.separa_blocos(texto) if x["processo"] == "1000010"][0]
    ementa = dt.limpa_ementa(b["ementa"])
    assert ementa.endswith(FIM)
    assert "seguinte" not in ementa and "APOSENTADORIA" not in ementa and "Natureza" not in ementa


def test_texto_da_ementa_que_parece_cabecalho_nao_corta_a_ementa():
    # coluna do diário misturada ao texto: rótulo solto, número de processo no meio da frase e título de outro processo com letra minúscula
    meio = ["PROCEDÊNCIA. 1. A Administração deve responder, em", "Relator: Cons. em exercício Adonias Monteiro", "estrita observância à Lei n. 12.527/2011.",
            "revogado pela Consulta n.", "1076932, respondida na sessão plenária de 03/02/2021, que passou a admitir a terceirização.",
            "que define, Processo", "1141305 – Denúncia Inteiro teor do acórdão – inclusive, as parcelas."]
    b = [x for x in dt.separa_blocos(_edicao(EMENTA_LIMPA, meio)) if x["processo"] == "1000010"][0]
    assert "estrita observância" in b["ementa"] and "1076932, respondida" in b["ementa"] and "inclusive, as parcelas" in b["ementa"]


# ---------------------------------------------------------------------------
# A chave da decisão é fixa: limpar a ementa não troca a identidade dela
# ---------------------------------------------------------------------------

def _linha_de_teste(ementa: str, edicao: int = 27846, processo: str = "1110104") -> dict:
    d = {"tribunal": "TCE-MG", "processo": processo, "numero": "Denúncia " + processo, "natureza": "DENÚNCIA", "tipo": "denuncia", "data": "2024-03-01",
         "sessao": "", "edicao": edicao, "link": "x", "orgao": "o", "municipio": "m", "contagem": False, "decisao": "d", "resultado": "r",
         "ementa": ementa, "e_compra": True, "grupo": "sem_causa_escrita", "causa": "", "causa_id": "", "causas": [], "documento": "",
         "artigo": "", "trecho": "", "como_causa": ""}
    return dt.linha_da_decisao(d)


def test_decisao_com_chave_fixada_mantem_a_chave_de_antes(monkeypatch):
    monkeypatch.setattr(dt, "_CHAVES_FIXADAS", {("27846", "1110104"): [("DENÚNCIA. PREGÃO", "27846-0267ced6")]})
    assert _linha_de_teste("DENÚNCIA. PREGÃO ELETRÔNICO. texto limpo.")["chave"] == "27846-0267ced6"
    assert _linha_de_teste("DENÚNCIA. PREGÃO ELETRÔNICO. texto limpo.", processo="1110105")["chave"] != "27846-0267ced6"  # outro processo usa o hash
    assert _linha_de_teste("OUTRA EMENTA que nao comeca igual")["chave"] == dt._chave_da_publicacao(27846, "OUTRA EMENTA que nao comeca igual")


def test_decisao_com_numero_fixado_mantem_o_numero_de_antes(monkeypatch):
    monkeypatch.setattr(dt, "_CHAVES_FIXADAS", {("27846", "1110104"): [("DENÚNCIA. PREGÃO", "27846-0267ced6", "Denúncia Conselheiros: Fulano 1110104")]})
    assert _linha_de_teste("DENÚNCIA. PREGÃO ELETRÔNICO.")["numero"] == "Denúncia Conselheiros: Fulano 1110104"
    assert _linha_de_teste("DENÚNCIA. PREGÃO ELETRÔNICO.", processo="1110105")["numero"] == "Denúncia 1110105"


def test_arquivo_de_chaves_fixadas_esta_inteiro_e_sem_repeticao():
    import json
    linhas = [json.loads(l) for l in (Path(dt.__file__).parent / "dados" / "chaves_fixadas_das_decisoes.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(linhas) == 51
    assert len({(x["edicao"], x["processo"], x["comeca"]) for x in linhas}) == 51 and len({x["chave"] for x in linhas}) == 51
    for x in linhas:
        assert set(x) - {"numero"} == {"edicao", "processo", "comeca", "chave", "motivo"}
        assert x["chave"].startswith(f"{x['edicao']}-") and len(x["chave"].split("-")[1]) == 8 and x["comeca"] and x["motivo"]
    # as decisões do PR das exigências que dependem de ementa limpa continuam com a chave de antes
    assert {x["chave"] for x in linhas} >= {"28211-18dcbdf3", "28467-1af4e3dc"}


def test_nome_de_responsavel_antes_de_procuradores_sai_da_ementa_e_paragrafo_legitimo_fica():
    # 1192330: o nome do responsavel do item seguinte (2 linhas, fecha em ")") veio depois de um paragrafo em branco
    saiu = _edicao(EMENTA_LIMPA + [""], ["Pauline do Carmo (Assistentes de Compras e", "Licitação)", "Procuradores: Fulano, OAB/MG 1.000",
                                        "MPTC: Daniel", "Relator: Conselheiro X", "Sessão: 16/09/2025", "Inteiro Teor", "EMENTA:", "DENÚNCIA. OUTRA."])
    b = dt.separa_blocos(saiu)[0]
    assert dt.limpa_ementa(b["ementa"]).endswith(FIM)
    assert "Pauline" not in b["ementa"]
    # sem linha em branco antes, a linha final do paragrafo da ementa fica, mesmo fechando em ")"
    ficou = _edicao(EMENTA_LIMPA + ["Ver o processo (Assistentes de Compras e", "Licitação)"],
                    ["Procuradores: Fulano, OAB/MG 1.000", "MPTC: Daniel", "Relator: X", "Sessão: 16/09/2025", "Inteiro Teor", "EMENTA:", "OUTRA."])
    assert dt.limpa_ementa(dt.separa_blocos(ficou)[0]["ementa"]).endswith("Licitação)")


@pytest.mark.parametrize("campo,esperado,municipio", [
    ("Coordenadoria Estadual de Gestão de Trânsito (CET/MG) Apensos: Embargos de Declaração n. 1119931 e 1120026", "Coordenadoria Estadual de Gestão de Trânsito (CET/MG)", ""),
    ("Prefeitura Municipal de Itabirito Denunciados: Carlos Renato Clementino Rocha, Marina Pedrosa Niquini Apensos: Denúncias n. 1104798 e 1102119", "Prefeitura Municipal de Itabirito", "Itabirito"),
    ("Prefeitura Municipal de Ipatinga Apensos: Denúncias ns.1177480, 1182230, 1182135", "Prefeitura Municipal de Ipatinga", "Ipatinga"),
    ("Prefeitura Municipal de Sete Lagoas Denunciados: Fulano (Prefeito)", "Prefeitura Municipal de Sete Lagoas", "Sete Lagoas"),
])
def test_o_orgao_termina_antes_de_apensos_e_de_denunciados(campo, esperado, municipio):
    assert dt.orgao_e_municipio({"Denunciada": campo}) == (esperado, municipio)


# ---------------------------------------------------------------------------
# A ementa cortada na virada de coluna ou de página volta inteira (11 decisões de Minas estavam guardadas cortadas)
# ---------------------------------------------------------------------------

def _ementa(texto: str, processo: str = "1000010") -> str:
    return dt.limpa_ementa([b for b in dt.separa_blocos(texto) if b["processo"] == processo][0]["ementa"])


def test_frase_do_ministerio_publico_e_instrucao_normativa_ficam_na_ementa():
    frase = ["DENÚNCIA. PROCEDÊNCIA. 1. A retificação pode ser pedida por parte ou procurador do", "Ministério Público junto ao Tribunal. 2. Aplica-se a Instrução",
             "Normativa n. 10/2011."]
    assert _ementa(_edicao(frase, [])).endswith("procurador do Ministério Público junto ao Tribunal. 2. Aplica-se a Instrução Normativa n. 10/2011.")
    # o cabeçalho de seção e o rodapé continuam fora
    assert _ementa(_edicao(EMENTA_LIMPA, ["Normativa n.05/2013. Os normativos podem ser verificados", "Ministério Público junto ao Tribunal de Contas", "texto da seção"])).endswith(FIM)


QUADRO = ["SUMÁRIO", "Tribunal Pleno ........ 1", "Conselheiros: Fulano (Presidente), Beltrano", "n.05/2013. Os normativos mencionados"]


def test_quadro_da_primeira_pagina_no_meio_da_ementa_sai():
    texto = _edicao(["DENÚNCIA. REGISTRO DE PREÇOS PARA"], QUADRO + ["\fDiário Oficial de Contas / Tribunal de Contas do Estado de Minas Gerais", "FUTURA CONTRATAÇÃO. ANULAÇÃO."])
    assert _ementa(texto) == "DENÚNCIA. REGISTRO DE PREÇOS PARA FUTURA CONTRATAÇÃO. ANULAÇÃO."


def test_quadro_com_decisao_dentro_fica_e_nenhuma_decisao_se_perde():
    linhas = ["DENÚNCIA. UMA."] + QUADRO + ["Processo nº: 1000011", "EMENTA:", "DENÚNCIA. OUTRA.", "\fDiário Oficial de Contas", "FIM"]
    assert dt._sem_o_quadro_da_primeira_pagina(linhas) == linhas


def _bloco(ementa: str, processo: str = "1") -> dict:
    return {"processo": processo, "ementa": ementa}


@pytest.mark.parametrize("curta, no_pdf, esperada", [
    ("cabível recurso contra a inabilitação de", "cabível recurso contra a inabilitação de licitante.", "cabível recurso contra a inabilitação de licitante."),
    # as duas leituras do PDF divergem no hífen, e o que já estava escrito não muda
    ("do auxílioalimentação à contratada", "do auxílio- alimentação à contratada é do servidor.", "do auxílioalimentação à contratada é do servidor."),
    # a vírgula do corte não se repete, e o ponto que faltava entra sem espaço
    ("perda do objeto do processo,", "perda do objeto do processo, impondo a extinção.", "perda do objeto do processo, impondo a extinção."),
    ("perda do objeto", "perda do objeto.", "perda do objeto."),
    # a que acaba em pontuação e a que começa diferente ficam como estão
    ("ementa inteira.", "ementa inteira. Texto de outro item.", "ementa inteira."),
    ("inabilitação de", "habilitação de licitante.", "inabilitação de"),
])
def test_completa_so_a_ementa_sem_pontuacao_no_fim(curta, no_pdf, esperada):
    blocos = [_bloco(curta)]
    assert dt.completa_ementas(blocos, [_bloco(no_pdf)]) == int(curta != esperada)
    assert blocos[0]["ementa"] == esperada


def test_nao_completa_com_a_ementa_de_outro_processo():
    blocos = [_bloco("inabilitação de")]
    assert dt.completa_ementas(blocos, [_bloco("inabilitação de licitante.", "2")]) == 0 and blocos[0]["ementa"] == "inabilitação de"


def test_corrida_usa_o_raw_ao_lado_e_sem_ele_roda_como_antes(tmp_path):
    cortada = [EMENTA_LIMPA[0]]
    (tmp_path / "28000.txt").write_text(_edicao(cortada, []), encoding="utf-8")
    ementa = lambda: [l for l in dt.corrida(str(tmp_path), {28000: "01/12/2026"})["linhas"] if "1000010" in l["numero"]][0]["ementa"]  # noqa: E731
    assert ementa().endswith("restringe a competitividade")
    (tmp_path / "28000.raw").write_text(_edicao(EMENTA_LIMPA, []), encoding="utf-8")
    assert ementa().endswith(FIM)


# ---------------------------------------------------------------------------
# O resumo não diz "multa" quando a ementa a nega, e o artigo por extenso é reconhecido (23/12/2026)
# ---------------------------------------------------------------------------

def _resumo(ementa: str) -> str:
    return dt._decisao_em_palavras({"resultado": "procedente"}, ementa)


@pytest.mark.parametrize("frase", [
    "NÃO APLICAÇÃO DE MULTA.", "SEM APLICAÇÃO DE MULTA.", "MULTA AFASTADA.", "AFASTADA A APLICAÇÃO DE MULTA.", "AFASTADA A MULTA.",
    "AFASTAMENTO DA MULTA.", "AFASTAMENTO DA SANÇÃO DE MULTA.", "DISPENSÁVEL A APLICAÇÃO DE MULTA.", "SEM MULTA.", "SEM IMPOSIÇÃO DE MULTA.",
    "EXCLUSÃO DA APLICAÇÃO DE MULTA.", "APLICAÇÃO DE MULTA AFASTADA.", "1. Deixo de aplicar multa aos responsáveis.",
    "1. Deixa-se de aplicar multa.", "1. É incabível a aplicação de multa.", "1. O vício não enseja a aplicação de multa.",
    "MULTA AFASTADA. 1. A aplicação de multa aos agentes somente se legitima diante de erro grosseiro.",
    # a ameaça, a fixada como garantia, a prescrita, a do agente falecido e a explicação de quando ela cabe
    "1. Envie o edital em 5 dias, sob pena de cominação de multa, em caso de descumprimento.", "FIXAÇÃO DE MULTA DIÁRIA PARA ASSEGURAR A DECISÃO.",
    "1. Prescrição das irregularidades passíveis de multa.", "IRREGULARIDADE PASSÍVEL DE APLICAÇÃO DE MULTA. FALECIMENTO.",
    "1. A quebra da ordem é passível de aplicação de multa ao gestor.", "INAPLICABILIDADE DE MULTA.", "DÉBITO E MULTA AFASTADOS.",
    "MULTA. DESNECESSIDADE.", "1. O falecimento impõe a intransmissibilidade da multa aplicada por Tribunal de Contas.",
])
def test_multa_que_a_ementa_nega_nao_entra_no_resumo(frase):
    assert _resumo(f"DENÚNCIA. PROCEDÊNCIA. {frase} ARQUIVAMENTO.").startswith("procedente, arquivamento")


@pytest.mark.parametrize("frase", [
    "MULTA.", "APLICAÇÃO DE MULTA.", "MULTA AFASTADA. SOBREPREÇO. PROCEDÊNCIA. APLICAÇÃO DE MULTA.", "PROCEDÊNCIA. MULTA. FRAUDE. MULTA AFASTADA.",
    "APLICAÇÃO DE MULTA AO RESPONSÁVEL. RENOVAÇÃO DA DILIGÊNCIA SOB PENA DE APLICAÇÃO DE MULTA DIÁRIA.", "APLICAÇÃO DE MULTA-COERÇÃO.",
    "MULTA DANO AO ERÁRIO AFASTADO.",
    "MULTA POR DESCUMPRIMENTO DE ORDEM DO RELATOR.", "1. Impõe-se a aplicação de multa coercitiva a agentes públicos.",
])
def test_multa_aplicada_continua_no_resumo(frase):
    assert _resumo(f"DENÚNCIA. {frase} ARQUIVAMENTO.") == "procedente, multa, arquivamento"


@pytest.mark.parametrize("texto, artigo", [
    ("exigências não previstas no artigo 67 da Lei n. 14.133/2021 na fase", "artigo 67 da Lei n. 14.133/2021"),
    ("Nos termos do artigo 48, inciso I, da Lei Complementar n. 123/2006 o ente", "artigo 48, inciso I, da Lei Complementar n. 123/2006"),
    ("previstos nos artigos 47 e 48 da Lei Complementar n. 123/2006.", "artigos 47 e 48 da Lei Complementar n. 123/2006"),
    ("nos termos do art. 7º da Lei n. 8.666/1993.", "art. 7º da Lei n. 8.666/1993"),
])
def test_acha_o_artigo_abreviado_e_por_extenso(texto, artigo):
    assert dt.acha_artigo(texto) == artigo
