"""A ligação "certa" só com prova e o estado "a confirmar" (item 9 do sistema 1, 18/12/2026).

Os casos são os que a conferência às cegas de 18/12/2026 achou, com os valores e os trechos de texto dos dados reais de Contagem (as linhas do plano de
2026 e as compras e contratos do portal, copiados à mão para cá, com o objeto cortado). Cada caso nomeia a linha ou a chave real. Nenhum teste chama modelo,
abre a internet ou espera relógio."""
from __future__ import annotations

import json
import urllib.request

import psycopg
import pytest

from contato import db, ligacao_pela_prova, textos_de_editais
from contato import ligacao_conferida as lc
from contato.lambdas import EventoInvalido, compras_banco

CNPJ = "18715508000131"
PLANO = f"{CNPJ}-0-000001/2026"
AGORA = "2026-12-18T20:00:00-03:00"


@pytest.fixture(autouse=True)
def sem_internet(monkeypatch):
    def proibido(*a, **k):
        raise AssertionError("o teste tentou abrir a internet")
    monkeypatch.setattr(urllib.request, "urlopen", proibido)


# ---------- a regra pura, com os valores reais ----------

L187 = lc.Linha(PLANO, 187, 2026, "Controladoria Geral", "OUTROS SERVIÇOS DE EDUCAÇÃO E TREINAMENTO", 8000.0)
L188 = lc.Linha(PLANO, 188, 2026, "Secretaria Municipal de Administração", "OUTROS SERVIÇOS DE EDUCAÇÃO E TREINAMENTO", 50000.0)
OBJETO_CONGRESSO = "Contratação direta, por inexigibilidade de licitação, de inscrição de servidores no congresso IMDA de treinamento e capacitação"


def alvo(tipo="compra", chave="K", secretaria="Unidade Única", objeto=OBJETO_CONGRESSO, valor=8000.0, **resto):
    return lc.Alvo(tipo, chave, "pncp", secretaria, objeto, valor, data="2026-03-01", **resto)


def test_a_compra_061_de_8_mil_acha_a_linha_187_de_8_mil_mas_fica_a_confirmar_porque_a_secretaria_e_unidade_unica():
    """Compra 061/2026 (R$ 8.000, secretaria "Unidade Única") e a linha 187 (Controladoria Geral, R$ 8.000): o valor fecha, e a secretaria do alvo é genérica."""
    v = lc.avaliar_da_carga(L187, alvo(chave="18715508000131-1-000061/2026"), "congresso de treinamento", "leitura")
    assert v.linha.numero_item == 187 and v.situacao == "a_confirmar"
    assert v.falhas == ["secretaria_do_alvo_desconhecida"] and v.conferencias["valor"]["fecha"] is True
    assert "não traz secretaria" in v.prova()["por_que_a_confirmar"]


def test_compra_ou_ata_sem_secretaria_nunca_e_certa_nem_com_valor_exato():
    assert lc.avaliar_da_carga(L187, alvo(), "treinamento", "leitura").situacao != "certa"
    ata = lc.Alvo("ata", "A1", "pncp", None, OBJETO_CONGRESSO, 8000.0, data="2026-03-01")
    assert lc.avaliar_da_carga(L187, ata, "treinamento", "leitura").situacao == "a_confirmar"


def test_com_objeto_secretaria_e_valor_fechando_a_ligacao_e_certa_e_a_prova_diz_os_tres():
    contrato = alvo("contrato", "C1", secretaria="Controladoria Geral", valor=8100.0, inicio="2026-03-01", fim="2027-03-01", meses=12)
    ve = lc.avaliar(L187, contrato, lc.ObjetoLido(True, "leitura", {"nota": "treinamento"}), "carga")
    assert ve.situacao == "certa" and ve.falhas == [] and ve.pontos == 3
    prova = ve.prova()
    assert prova["secretaria"]["fecha"] and prova["valor"]["fecha"] and prova["objeto"]["fecha"]


def test_o_valor_do_contrato_plurianual_e_comparado_por_ano_da_duracao_original():
    linha = lc.Linha(PLANO, 90, 2026, "Secretaria Municipal de Tecnologia da Informação", "SERVIÇOS DE TI", 5_340_000.0)
    contrato = alvo("contrato", "C2", secretaria="Secretaria Municipal de Tecnologia da Informação", valor=15_210_000.0, meses=36, inicio="2025-01-01", fim="2028-01-01")
    ve = lc.avaliar(linha, contrato, lc.ObjetoLido(True, "leitura"), "carga")
    assert ve.conferencias["valor"]["base_do_alvo"] == "por_ano" and ve.conferencias["valor"]["fecha"] is True and ve.situacao == "certa"


def test_valor_fora_da_tolerancia_deixa_a_confirmar_com_o_motivo():
    """Linha 188 (R$ 50 mil) e o contrato 2-000160/2026 (R$ 28.764): 42% de diferença."""
    contrato = lc.Alvo("contrato", "18715508000131-2-000160/2026", "pncp", "Secretaria Municipal de Administração", OBJETO_CONGRESSO, 28764.0, 12, "2026-06-03")
    ve = lc.avaliar(L188, contrato, lc.ObjetoLido(True, "leitura"), "carga")
    assert ve.situacao == "a_confirmar" and ve.falhas == ["valor_fora"] and ve.conferencias["valor"]["diferenca"] == pytest.approx(0.4247, abs=1e-3)


def test_duas_linhas_que_cabem_igualmente_viram_as_duas_a_confirmar():
    a = lc.Linha(PLANO, 1, 2026, "Secretaria Municipal de Saúde", "CURSOS DE EDUCAÇÃO E TREINAMENTO", 10_000.0)
    b = lc.Linha(PLANO, 2, 2026, "Secretaria Municipal de Saúde", "CURSOS DE EDUCAÇÃO E TREINAMENTO", 10_000.0)
    contrato = alvo("contrato", "C3", secretaria="Secretaria Municipal de Saúde", valor=10_000.0, meses=12, inicio="2026-02-01", fim="2027-02-01")
    achados = lc.ligar_alvo(contrato, [a, b], None)
    assert [x.situacao for x in achados] == ["a_confirmar", "a_confirmar"] and all("duas_linhas_cabem" in x.falhas for x in achados)


def test_a_classe_generica_nao_fecha_o_objeto_pelo_vocabulario():
    generica = lc.Linha(PLANO, 158, 2026, "Autarquia Municipal de Trânsito e Transportes", "OUTROS SERVIÇOS DIVERSOS/MISCELÂNEA N.C.", 735_000.0)
    banco = alvo("contrato", "3560823", secretaria="TRANSCON Autarquia Municipal de Trânsito e Transportes", valor=700_000.0, meses=12, inicio="2026-01-01", fim="2027-01-01",
                 objeto="CONTRATACAO DE INSTITUICOES FINANCEIRAS PARA ARRECADACAO DE MULTAS DE TRANSITO")
    assert lc.ligar_alvo(banco, [generica], None) == []


def test_objeto_so_pelo_vocabulario_sem_palavra_em_comum_nao_chega_a_certa():
    linha = lc.Linha(PLANO, 626, 2026, "Autarquia Municipal de Trânsito e Transportes", "SERVIÇOS DE ENGENHARIA", 258_484.84)
    compra = alvo(secretaria="AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANSPORTE DE CONTAGEM", valor=251_992.4, objeto="Aquisicao de material de sinalizacao viaria")
    achados = lc.ligar_alvo(compra, [linha], None)
    assert all(x.situacao == "a_confirmar" for x in achados)


# ---------- o banco ----------

@pytest.fixture
def con(banco_url):
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    yield con
    con.close()


def _linha(con, item, secretaria, classe, valor):
    con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, unidade_requisitante, descricao, classe_codigo, classe_nome, valor_total, "
                "data_desejada, lido_em) VALUES (%s, %s, %s, 2026, %s, %s, %s, %s, %s, '2026-06-01', %s)",
                (PLANO, item, CNPJ, secretaria, classe, f"C{item}", classe, valor, AGORA))


def _compra(con, chave, unidade, objeto, valor):
    con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade, ano_da_compra, objeto, valor_estimado, cancelada, publicada_em, "
                "lido_em, atualizado_em) VALUES (%s, %s, 'MUNICIPIO DE CONTAGEM', %s, 2026, %s, %s, 0, '2026-05-27T16:06:52-03:00', %s, %s)",
                (chave, CNPJ, unidade, objeto, valor, AGORA, AGORA))


def _contrato(con, fonte, chave, secretaria, objeto, valor, inicio, fim, cnpj=CNPJ):
    con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, orgao, secretaria, objeto, valor, assinada_em, vigencia_inicio, vigencia_fim, "
                "fim_da_vigencia_corrigido, cancelada, copiado_em, atualizado_em) VALUES (%s, %s, %s, 'MUNICIPIO DE CONTAGEM', %s, %s, %s, %s, %s, %s, %s, 0, %s, %s)",
                (fonte, chave, cnpj, secretaria, objeto, valor, inicio, inicio, fim, fim, AGORA, AGORA))


@pytest.fixture
def dados(con):
    with db.escrever(con):
        con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) VALUES (%s, %s, 2026, 8, 1, %s, %s)",
                    (PLANO, CNPJ, AGORA, AGORA))
        _linha(con, 15, "Secretaria Municipal de Educação", "PRESTAÇÃO DE SERVIÇOS DE PESSOAL", 45_570_778.0)
        _linha(con, 187, "Controladoria Geral", "OUTROS SERVIÇOS DE EDUCAÇÃO E TREINAMENTO", 8000.0)
        _linha(con, 188, "Secretaria Municipal de Administração", "OUTROS SERVIÇOS DE EDUCAÇÃO E TREINAMENTO", 50000.0)
        _linha(con, 232, "Secretaria Municipal de Administração", "SERVIÇOS DE MANUTENÇÃO PREDIAL", 66000.0)
        _linha(con, 334, "Secretaria Municipal de Tecnologia da Informação", "LICENCIAMENTO DE SOFTWARE POR ASSINATURA SAAS", 5_335_665.69)
        _linha(con, 351, "Secretaria Municipal de Obras", "SERVIÇOS DE ENGENHARIA E OBRAS", 35_403.55)
        _compra(con, f"{CNPJ}-1-000042/2026", "Unidade Única", "SaaS de gestão de consignação", 2.34)
        _compra(con, f"{CNPJ}-1-000061/2026", "Unidade Única", OBJETO_CONGRESSO, 8000.0)
        _compra(con, f"{CNPJ}-1-000063/2026", "Unidade Única", "Contratação direta de curso de capacitação da Academia de Reforma Tributária", 28764.0)
        _contrato(con, "pncp", f"{CNPJ}-2-000160/2026", "Unidade Única", "Contratação direta de curso de capacitação da Academia de Reforma Tributária", 28764.0, "2026-06-03", "2027-06-03")
        _contrato(con, "pncp", f"{CNPJ}-2-000153/2026", "Unidade Única", "Contratação de serviços comuns de engenharia para reforma de obras", 35_258.82, "2026-04-01", "2027-04-01")
        _contrato(con, "tce_mg", "3560985", "FME Fundo Municipal de Educação", "PRESTACAO DE SERVICOS DE PESSOAL DE APOIO ADMINISTRATIVO E LIMPEZA DAS ESCOLAS", 60_099_511.11, "2022-08-11", "2023-08-11")
        con.execute("INSERT INTO documento_da_compra (chave_compra, sequencial_documento, situacao, lido_em) SELECT %s, 1, 'citou', %s WHERE FALSE", (f"{CNPJ}-1-000042/2026", AGORA)) \
            if False else None
    return con


def _estado(con, item, chave):
    return [tuple(r) for r in con.execute(
        "SELECT situacao, como, vigente, prova FROM ligacao_do_plano_anual WHERE numero_item = %s AND chave_alvo = %s ORDER BY 1, 2", (item, chave)).fetchall()]


def _carga(item, tipo, chave, fonte="pncp", nota="lido", origem="teste"):
    return {"id_pca": PLANO, "numero_item": item, "tipo": tipo, "fonte": fonte, "chave": chave, "nota": nota, "origem": origem}


def test_a_lista_de_orgaos_vem_do_banco_e_os_alvos_de_outro_orgao_da_lista_entram(dados):
    con = dados
    com_fundo = "14237130000157"   # o Fundo Municipal de Saúde, da lista semeada na migração 0011
    with db.escrever(con):
        _contrato(con, "pncp", f"{com_fundo}-2-000001/2026", "Secretaria Municipal de Saúde", "Aquisição de medicamentos", 10_000.0, "2026-01-01", "2027-01-01", cnpj=com_fundo)
        _contrato(con, "pncp", "99999999000199-2-000001/2026", "Qualquer", "Aquisição de medicamentos", 10_000.0, "2026-01-01", "2027-01-01", cnpj="99999999000199")
    chaves = {a.chave for a in lc.ler_alvos(con)}
    assert f"{com_fundo}-2-000001/2026" in chaves and "99999999000199-2-000001/2026" not in chaves
    with db.escrever(con):
        con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES ('99999999000199', 'NOVO', 'incluido', 'teste', 'pessoa', '2026-12-18')")
    assert "99999999000199-2-000001/2026" in {a.chave for a in lc.ler_alvos(con)}   # o órgão novo entra sem mexer no código


def test_a_carga_confere_de_novo_e_grava_a_prova_dos_casos_351_232_15_e_063(dados):
    con = dados
    entradas = [_carga(351, "contrato", f"{CNPJ}-2-000153/2026"),
                _carga(232, "contrato", f"{CNPJ}-2-000153/2026"),
                _carga(15, "contrato", "3560985", "tce_mg"),
                _carga(188, "contrato", f"{CNPJ}-2-000160/2026"),
                _carga(187, "compra", f"{CNPJ}-1-000061/2026")]
    r = lc.carregar(con, CNPJ, entradas, AGORA)
    assert r["gravadas"] == 5 and r["certas"] == 0 and r["a_confirmar"] == 5 and r["sem_alvo_no_banco"] == 0
    # linha 351: "forte" na leitura, mas a secretaria do contrato é Unidade Única e não há prova escrita
    (s351,) = _estado(dados, 351, f"{CNPJ}-2-000153/2026")
    assert s351[0] == "a_confirmar" and s351[1] == "carga" and json.loads(s351[3])["falhas"] == ["secretaria_do_alvo_desconhecida"]
    # linha 232 (R$ 66 mil) contra um contrato de R$ 35 mil: valor fora
    (s232,) = _estado(dados, 232, f"{CNPJ}-2-000153/2026")
    assert "valor_fora" in json.loads(s232[3])["falhas"]
    # linha 15: a leitura "parada" não vale, o contrato 3560985 do FME está ligado à linha 15, a confirmar (o valor do contrato é 32% maior)
    (s15,) = _estado(dados, 15, "3560985")
    assert s15[0] == "a_confirmar" and s15[2] is True and json.loads(s15[3])["secretaria"]["resultado"] == "mesma"
    assert "valor_fora" in json.loads(s15[3])["falhas"]
    # toda ligação grava a prova
    assert all(json.loads(x[3])["objeto"]["como"] == "leitura" for x in (s351, s232, s15))


def test_a_compra_063_herda_a_ligacao_do_contrato_de_mesmo_objeto_e_valor_a_confirmar(dados):
    con = dados
    lc.carregar(con, CNPJ, [_carga(188, "contrato", f"{CNPJ}-2-000160/2026")], AGORA)
    lc.ligar_o_orgao(con, CNPJ, AGORA)
    estados = _estado(con, 188, f"{CNPJ}-1-000063/2026")
    assert estados and estados[0][0] == "a_confirmar" and estados[0][1] == "regra"
    assert "ligada_por_contrato_de_mesmo_objeto_e_valor" in json.loads(estados[0][3])["falhas"]


def test_a_compra_042_cita_o_item_334_e_fica_certa_pelo_edital(dados):
    con = dados
    chave = f"{CNPJ}-1-000042/2026"
    r = textos_de_editais.gravar_texto(con, chave, 1, f"Id PCA PNCP: {PLANO}\nId do item no PCA: 334\n")
    assert r == "gravado"
    ligacao_pela_prova.ligar_e_gravar(con, CNPJ, AGORA)
    (s,) = _estado(con, 334, chave)
    assert s[0] == "certa" and s[1] == "edital" and "frase_do_edital" in json.loads(s[3])
    lc.ligar_o_orgao(con, CNPJ, AGORA)      # a rotina não toca a ligação de prova escrita
    assert _estado(con, 334, chave) == [s]


def test_a_rotina_da_noite_marca_o_que_ficou_sem_linha_e_repetir_muda_zero(dados):
    con = dados
    lc.carregar(con, CNPJ, [_carga(188, "contrato", f"{CNPJ}-2-000160/2026")], AGORA)
    primeira = lc.ligar_o_orgao(con, CNPJ, AGORA)
    assert primeira["alvos_novos"] > 0 and primeira["mudadas"] > 0
    segunda = lc.ligar_o_orgao(con, CNPJ, AGORA)
    assert segunda["mudadas"] == 0 and segunda["aposentadas"] == 0 and segunda["ligacoes"] == primeira["ligacoes"]
    foto = con.execute("SELECT * FROM ligacao_do_plano_anual ORDER BY 1, 2, 3, 4, 5").fetchall()
    sem = con.execute("SELECT * FROM alvo_sem_ligacao ORDER BY 1, 2, 3").fetchall()
    lc.ligar_o_orgao(con, CNPJ, "2026-12-19T03:00:00-03:00")
    assert con.execute("SELECT * FROM ligacao_do_plano_anual ORDER BY 1, 2, 3, 4, 5").fetchall() == foto
    assert con.execute("SELECT * FROM alvo_sem_ligacao ORDER BY 1, 2, 3").fetchall() == sem


def test_a_carga_pode_ser_repetida_em_partes_sem_duplicar(dados):
    con = dados
    entradas = [_carga(187, "compra", f"{CNPJ}-1-000061/2026"), _carga(188, "contrato", f"{CNPJ}-2-000160/2026")]
    lc.carregar(con, CNPJ, entradas[:1], AGORA)
    lc.carregar(con, CNPJ, entradas[1:], AGORA)
    r = lc.carregar(con, CNPJ, entradas, AGORA)
    assert r["mudadas"] == 0
    assert con.execute("SELECT count(*) FROM ligacao_do_plano_anual WHERE como = 'carga'").fetchone()[0] == 2


def test_a_carga_que_sumiu_do_arquivo_fica_vigente_falso_sem_apagar(dados):
    con = dados
    e1, e2 = _carga(187, "compra", f"{CNPJ}-1-000061/2026"), _carga(188, "contrato", f"{CNPJ}-2-000160/2026")
    lc.carregar(con, CNPJ, [e1, e2], AGORA)
    n = lc.aposentar_a_carga_que_sumiu(con, CNPJ, [[e1["id_pca"], e1["numero_item"], e1["tipo"], e1["chave"], e1["fonte"]]], AGORA)
    assert n == 1
    assert con.execute("SELECT count(*) FROM ligacao_do_plano_anual WHERE como = 'carga'").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM ligacao_do_plano_anual WHERE como = 'carga' AND vigente").fetchone()[0] == 1


def test_a_carga_recusa_entrada_mal_formada(dados):
    with pytest.raises(lc.CargaInvalida):
        lc.carregar(dados, CNPJ, [{"id_pca": PLANO}], AGORA)
    with pytest.raises(lc.CargaInvalida):
        lc.carregar(dados, CNPJ, [{**_carga(1, "compra", "K"), "tipo": "outro"}], AGORA)


def test_as_operacoes_da_funcao_do_banco_aceitam_so_os_campos_da_lista(dados):
    con = dados
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "ligacao_conferida.ligar", {"cnpj": CNPJ, "outro": 1})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "ligacao_conferida.carregar", {"cnpj": CNPJ})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "ligacao_conferida.carregar", {"cnpj": CNPJ, "entradas": [{"x": 1}]})
    r = compras_banco.executar(con, "ligacao_conferida.carregar", {"cnpj": CNPJ, "entradas": [_carga(187, "compra", f"{CNPJ}-1-000061/2026")]})
    assert r["gravadas"] == 1
    assert compras_banco.executar(con, "ligacao_conferida.linha", {"id_pca": PLANO, "numero_item": 187})["ligacoes"][0]["situacao"] == "a_confirmar"
    assert compras_banco.executar(con, "ligacao_conferida.contar", {"cnpj": CNPJ})["linhas_por_ano"]["2026"]["so_a_confirmar"] == 1


def test_o_banco_recusa_ligacao_de_regra_ou_carga_sem_prova(dados):
    con = dados
    with pytest.raises(psycopg.errors.CheckViolation), db.escrever(con):
        con.execute("INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, motivo, calculada_em) "
                    "VALUES (%s, 1, 'compra', 'K', 'pncp', 'a_confirmar', 'regra', 1, '{}', %s)", (PLANO, AGORA))


# ---------- os textos de edital que chegam depois ----------

def test_o_texto_de_edital_grava_so_a_citacao_e_repetir_a_pasta_muda_zero(dados, tmp_path):
    con = dados
    chave = f"{CNPJ}-1-000042/2026"
    (tmp_path / "18715508000131-1-000042_2026__1.txt").write_text(f"Edital. Id PCA PNCP: {PLANO} | Id do item no PCA: 334\nAssinado por Fulano de Tal, servidor.", encoding="utf-8")
    (tmp_path / "leiame.txt").write_text("nao e edital", encoding="utf-8")
    textos = textos_de_editais.ler_pasta(tmp_path)
    assert [(c, s) for c, s, _ in textos] == [(chave, 1)]
    assert textos_de_editais.gravar_textos(con, textos) == {"gravado": 1, "igual": 0, "sem_compra": 0}
    assert textos_de_editais.gravar_textos(con, textos) == {"gravado": 0, "igual": 1, "sem_compra": 0}
    linhas = con.execute("SELECT linha FROM referencia_ao_plano_na_compra WHERE chave_compra = %s AND vigente", (chave,)).fetchall()
    assert len(linhas) == 1 and "Fulano" not in linhas[0][0]
    assert textos_de_editais.chave_do_nome("18715508000131-1-000019_2026__2.txt") == ("18715508000131-1-000019/2026", 2)
    assert textos_de_editais.gravar_textos(con, [("18715508000131-1-999999/2026", 1, "x")]) == {"gravado": 0, "igual": 0, "sem_compra": 1}


def test_texto_novo_do_mesmo_arquivo_troca_so_as_citacoes_dele(dados):
    con = dados
    chave = f"{CNPJ}-1-000042/2026"
    textos_de_editais.gravar_texto(con, chave, 1, f"Id PCA PNCP: {PLANO} | Id do item no PCA: 334")
    textos_de_editais.gravar_texto(con, chave, 2, f"Id PCA PNCP: {PLANO} | Id do item no PCA: 187")
    assert textos_de_editais.gravar_texto(con, chave, 1, "nada citado aqui") == "gravado"
    vigentes = sorted(tuple(r) for r in con.execute("SELECT sequencial_documento, itens FROM referencia_ao_plano_na_compra WHERE chave_compra = %s AND vigente", (chave,)).fetchall())
    assert vigentes == [(2, [187])]
