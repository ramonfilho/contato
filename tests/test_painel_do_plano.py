"""O painel do plano por secretaria e a planilha dele (itens 10 e 11 do cartão do sistema 1), sobre um banco de teste com dados
inventados: três secretarias (Saúde, Educação e uma linha sem secretaria), ligações certas e em dúvida de regras diferentes, e dois
usuários (o setor central e a Saúde). Nenhuma chamada de modelo, de internet nem de relógio: o dia de hoje é um argumento."""
import base64
import io
import json
import zipfile
from datetime import date

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, db, painel_do_plano as pp, planilha_xlsx
from contato import tela_do_piloto as tela
from contato.lambdas import EventoInvalido, compras_banco
from tests.test_busca_e_custo_do_piloto import AGORA, ORGAO, SAUDE, EDUCACAO, _compra, _contrato, _plano
from tests.test_tela_do_piloto import BASE, CHAVE_CENTRAL, CHAVE_SAUDE, SEGREDO, consultar, entrar, pedido, tratar

HOJE = "2026-12-18"
PCA = "PCA-TESTE/2026"


def _linha(con, item, descricao, valor, slug, nome, desejada):
    _plano(con, item, PCA, descricao, valor, slug, nome)
    con.execute("UPDATE item_do_plano_anual SET data_desejada = %s WHERE id_pca = %s AND numero_item = %s", (desejada, PCA, item))


def _liga(con, item, tipo, chave, fonte, situacao, como, prova=None):
    con.execute(
        "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, motivo, "
        "calculada_em, prova) VALUES (%s, %s, %s, %s, %s, %s, %s, 4, '{}', %s, %s)",
        (PCA, item, tipo, chave, fonte, situacao, como, AGORA, json.dumps(prova) if prova else None))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central de teste", papel="central",
                         senha_clara=CHAVE_CENTRAL)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude de teste", papel="secretaria",
                         secretaria="saude", senha_clara=CHAVE_SAUDE)
    acesso.registrar_processo(conexao, sistema="plano-anual", secretaria="saude", referencia="s-1", titulo="Item da saude")
    with db.escrever(conexao):
        conexao.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                        "VALUES (%s, %s, 2026, 7, 0, %s, %s)", (PCA, ORGAO, AGORA, AGORA))
        _linha(conexao, 1, "Medicamentos da atenção básica", 900000, "saude", SAUDE, "2026-03-10")        # contrato e compra
        _linha(conexao, 2, "Merenda escolar", 500000, "educacao", EDUCACAO, "2026-04-01")                 # só compra
        _linha(conexao, 3, "Material odontológico", 70000, "saude", SAUDE, "2026-05-01")                  # só candidato em dúvida (por palavras e valor), passou da data
        _linha(conexao, 4, "Oxigênio medicinal", 40000, "saude", SAUDE, "2026-06-01")                     # sem ligação e passou da data
        _linha(conexao, 5, "Seringas descartáveis", 20000, "saude", SAUDE, "2027-02-01")                  # sem ligação, data no futuro
        _linha(conexao, 6, "Item que o PDF não casou", 10000, None, None, "2026-02-01")                   # sem secretaria
        _linha(conexao, 7, "Luvas de procedimento", 8000, "saude", SAUDE, "2026-01-15")                   # compra pela regra de comparação
        _compra(conexao, "CTRL-1", "Registro de preços de medicamentos", "90012", SAUDE, 800000)
        _compra(conexao, "CTRL-2", "Registro de preços de merenda", "90013", EDUCACAO, 450000)
        _compra(conexao, "CTRL-3", "Material odontológico", "90014", SAUDE, 60000)
        _compra(conexao, "CTRL-7", "Luvas", "90017", SAUDE, 7000)
        _contrato(conexao, "CT-1", "Medicamentos", SAUDE, "Farmácia Teste", "11222333000181", 790000)
        _liga(conexao, 1, "compra", "CTRL-1", "pncp", "certa", "edital", {"frase_do_edital": "ID PCA: PCA-TESTE/2026 | item 1"})
        _liga(conexao, 1, "contrato", "CT-1", "tce_mg", "certa", "identificador", {"chave_da_compra": "CTRL-1"})
        _liga(conexao, 2, "compra", "CTRL-2", "pncp", "certa", "grupo", {"frase_do_edital": "Grupo 24-2026"})
        _liga(conexao, 3, "compra", "CTRL-3", "pncp", "duvida", "edital", {"frase_do_edital": "item 3, classe diferente"})
        _liga(conexao, 7, "compra", "CTRL-7", "pncp", "certa", "comparacao")   # uma regra que o painel não conhece pelo nome
    yield conexao
    conexao.close()


@pytest.fixture
def fonte(con):
    """A fonte como Contagem a tem: avisa_atraso_do_plano = false em instancias/compras.toml."""
    return tela.fonte_direta(con)


@pytest.fixture
def fonte_com_atraso(con, monkeypatch):
    """A fonte de uma prefeitura que segue o plano à risca: a chave avisa_atraso_do_plano ligada."""
    monkeypatch.setattr(compras_banco, "_avisa_atraso", lambda: True)
    return tela.fonte_direta(con)


def _uid(con, email):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"]


def _linhas(con, email, avisa=True):
    return {i["numero_item"]: i for i in pp.ler(con, _uid(con, email), HOJE, avisa)["itens"]}


def test_a_situacao_vem_so_da_prova_e_linha_sem_ligacao_e_sem_compra_encontrada(con):
    c = _linhas(con, "central@teste.invalid")
    assert {n: (i["situacao"], i["atrasada"]) for n, i in c.items()} == {
        1: ("contrato", False), 2: ("compra", False), 3: ("sem_compra", True), 4: ("sem_compra", True), 5: ("sem_compra", False),
        6: ("sem_compra", True), 7: ("compra", False)}
    assert pp.SITUACOES["sem_compra"][0] == "Sem compra encontrada"
    assert not any("não comprad" in r[0].lower() for r in pp.SITUACOES.values())


def test_ligacao_de_regra_nova_aparece_sem_mudar_a_tela_e_a_ligacao_aposentada_some(con, fonte):
    assert _linhas(con, "central@teste.invalid")[7]["compras"][0]["como"] == "comparacao"
    with db.escrever(con):
        con.execute("UPDATE ligacao_do_plano_anual SET vigente = FALSE WHERE numero_item = 7")
    assert _linhas(con, "central@teste.invalid")[7]["situacao"] == "sem_compra"


def test_so_a_saude_ve_as_linhas_da_saude_e_so_o_central_ve_a_sem_secretaria(con):
    saude = _linhas(con, "saude@teste.invalid")
    assert sorted(saude) == [1, 3, 4, 5, 7] and {i["secretaria_slug"] for i in saude.values()} == {"saude"}
    c = _linhas(con, "central@teste.invalid")
    assert c[6]["secretaria"] == pp.ROTULO_SEM_SECRETARIA and sorted(c) == [1, 2, 3, 4, 5, 6, 7]
    json.dumps(pp.ler(con, _uid(con, "central@teste.invalid"), HOJE))  # a função do banco devolve JSON puro


def test_detalhe_do_banco_traz_a_prova_e_o_de_outra_secretaria_e_igual_ao_que_nao_existe(con):
    central, saude = _uid(con, "central@teste.invalid"), _uid(con, "saude@teste.invalid")
    d = pp.detalhe(con, central, busca_do_piloto.chave_do_item(PCA, 1), HOJE)
    assert [(x["tipo"], x["situacao"], x["como"]) for x in d["ligacoes"]] == [("compra", "certa", "edital"), ("contrato", "certa", "identificador")]
    assert "ID PCA" in d["ligacoes"][0]["prova"] and d["ligacoes"][0]["alvo"]["numero"] == "90012/2026"
    assert pp.detalhe(con, saude, busca_do_piloto.chave_do_item(PCA, 2), HOJE) is None
    assert pp.detalhe(con, saude, "zzzzzzzz-99", HOJE) is None


def test_operacoes_da_funcao_do_banco_recusam_campo_de_mais(con):
    uid = _uid(con, "central@teste.invalid")
    assert len(compras_banco.executar(con, "painel.plano", {"usuario_id": uid})["itens"]) == 7
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "painel.plano", {"usuario_id": uid, "secretaria": "educacao"})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "painel.detalhe", {"usuario_id": uid})


def test_a_tela_mostra_o_painel_por_secretaria_sem_dizer_nao_comprada(fonte_com_atraso):
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte_com_atraso, "saude@teste.invalid", CHAVE_SAUDE)
    c = consultar(fonte_com_atraso, "/plano-anual", "ano=2026", central)["body"]
    assert "Por secretaria" in c and "Sem compra encontrada" in c and "Sem secretaria" in c and "Atrasada" in c
    assert "não comprada" not in c.lower() and "nao comprada" not in c.lower()
    s = consultar(fonte_com_atraso, "/plano-anual", "ano=2026&secretaria=educacao", saude)["body"]
    assert "Merenda" not in s and "Por secretaria" not in s and "Medicamentos da atenção básica" in s
    assert "Merenda" in consultar(fonte_com_atraso, "/plano-anual", "ano=2026&secretaria=educacao", central)["body"]


def test_detalhe_pela_tela_usa_o_banco_e_o_404_de_outra_secretaria_e_igual(fonte):
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    chave = busca_do_piloto.chave_do_item(PCA, 1)
    d = tratar(fonte, f"/plano-anual/{chave}", sessao=saude)
    assert d["statusCode"] == 200 and "Medicamentos da atenção básica" in d["body"] and "ID PCA: PCA-TESTE/2026" in d["body"]
    assert "Compra 90012/2026" in d["body"] and "Contrato CT-1" in d["body"] and "Dados de exemplo" not in d["body"]
    de_outra = tratar(fonte, f"/plano-anual/{busca_do_piloto.chave_do_item(PCA, 2)}", sessao=saude)
    inexistente = tratar(fonte, "/plano-anual/aaaaaaaa-9", sessao=saude)
    assert de_outra["statusCode"] == inexistente["statusCode"] == 404 and de_outra["body"] == inexistente["body"]
    assert tratar(fonte, f"/plano-anual/{chave}", sessao=central)["statusCode"] == 200


def test_a_busca_leva_ao_detalhe_do_plano(fonte):
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    corpo = consultar(fonte, "/busca", "q=odontol", saude)["body"]
    destino = f'{BASE}/plano-anual/{busca_do_piloto.chave_do_item(PCA, 3)}'
    assert f'href="{destino}"' in corpo
    assert tratar(fonte, destino.removeprefix(BASE), sessao=saude)["statusCode"] == 200


def _csv(fonte, sessao, consulta=""):
    r = consultar(fonte, "/plano-anual/exportar", consulta, sessao)
    assert r["statusCode"] == 200 and r["headers"]["content-type"].startswith("text/csv")
    return r["body"].lstrip("\ufeff").split("\r\n\r\n")[0].split("\r\n")


def _totais_do_csv(fonte, sessao, consulta=""):
    """O bloco "Total por secretaria" do fim do CSV: o cabeçalho, uma linha por secretaria e o total geral."""
    corpo = consultar(fonte, "/plano-anual/exportar", consulta, sessao)["body"]
    bloco = corpo.split("\r\n\r\n")[1].strip().split("\r\n")
    assert bloco[0] == "Total por secretaria"
    return [l.split(";") for l in bloco[2:]]


def test_planilha_respeita_o_filtro_da_tela_e_a_regra_de_secretaria(fonte_com_atraso):
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte_com_atraso, "saude@teste.invalid", CHAVE_SAUDE)
    todas = _csv(fonte_com_atraso, central, "ano=2026")
    assert todas[0] == "Objeto;Secretaria;Valor (R$);Situação;Atrasada;Data desejada;Compra;Contrato;Link da compra" and len(todas) == 1 + 7
    atrasadas = _csv(fonte_com_atraso, central, "ano=2026&situacao=atrasada")
    assert len(atrasadas) == 1 + 3 and all(";Sim;" in l for l in atrasadas[1:])
    assert len(_csv(fonte_com_atraso, central, "ano=2026&secretaria=educacao")) == 2
    assert len(_csv(fonte_com_atraso, central, "ano=2026&q=luvas&vmin=1.000,00")) == 2
    da_saude = _csv(fonte_com_atraso, saude, "ano=2026&secretaria=educacao")
    assert da_saude[0].startswith("Objeto;Valor (R$)") and len(da_saude) == 1 + 5 and not any("Merenda" in l for l in da_saude)
    ordenada = _csv(fonte_com_atraso, central, "ano=2026&ordem=valor&dir=desc")
    assert ordenada[1].startswith("Medicamentos") and "90012/2026" in ordenada[1] and "CT-1" in ordenada[1]


def test_candidato_em_duvida_nao_conta_e_a_linha_so_com_ele_e_sem_compra_encontrada(con, fonte_com_atraso):
    central_id = _uid(con, "central@teste.invalid")
    linha = _linhas(con, "central@teste.invalid")[3]
    assert (linha["situacao"], linha["atrasada"], linha["compras"], linha["contratos"]) == ("sem_compra", True, [], [])
    r = pp.resumo([pp.item_do_dicionario(i, True) for i in pp.ler(con, central_id, HOJE, True)["itens"]])
    assert r["por_situacao"]["compra"] == 2 and r["por_situacao"]["contrato"] == 1 and r["por_situacao"]["sem_compra"] == 4
    assert "duvida" not in r["por_situacao"]
    d = pp.detalhe(con, central_id, busca_do_piloto.chave_do_item(PCA, 3), HOJE)
    assert d["situacao"] == "sem_compra" and d["ligacoes"] == [] and not any("dúvida" in h["texto"] for h in d["historico"])
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    corpo = consultar(fonte_com_atraso, "/plano-anual", "ano=2026", central)["body"]
    assert "em dúvida" not in corpo.lower() and "CTRL-3" not in corpo and "90014" not in corpo
    assert "Material odontológico" not in consultar(fonte_com_atraso, "/plano-anual", "ano=2026&situacao=compra", central)["body"]
    planilha = [l for l in _csv(fonte_com_atraso, central, "ano=2026") if l.startswith("Material odontológico")]
    assert len(planilha) == 1 and "Sem compra encontrada" in planilha[0] and "90014" not in planilha[0] and "dúvida" not in planilha[0]
    assert not any(l.startswith("Material odontológico") for l in _csv(fonte_com_atraso, central, "ano=2026&situacao=compra"))


def test_planilha_neutraliza_formula_nas_quatro_formas_e_abre_com_acento_no_excel(con, fonte):
    """Objeto que começa com = + - ou @ sai com aspa antes. O arquivo leva o BOM do UTF-8 e o cabeçalho diz o charset, para o Excel ler os acentos."""
    with db.escrever(con):
        for n, texto in enumerate(("=HYPERLINK(\"http://x.invalid\";\"clique\")", "+1+1", "-2+3", "@SUM(1;1)"), start=20):
            _linha(con, n, texto, 1000, "saude", SAUDE, "2026-08-01")
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    r = consultar(fonte, "/plano-anual/exportar", "ano=2026", central)
    assert r["body"].startswith("\ufeff") and "charset=utf-8" in r["headers"]["content-type"]
    linhas = _csv(fonte, central, "ano=2026")
    for texto in ("=HYPERLINK", "+1+1", "-2+3", "@SUM"):
        assert any(l.startswith(f"'{texto}") or l.startswith(f"\"'{texto}") for l in linhas), texto
    assert not any(l[:1] in "=+-@" for l in linhas[1:])
    assert any(l.startswith("Medicamentos da atenção básica") for l in linhas)


def test_secretaria_nao_baixa_nem_abre_linha_de_outra_por_nenhum_caminho(fonte):
    _, saude = entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)
    for consulta in ("ano=2026", "ano=2026&secretaria=educacao", "ano=2026&secretaria=sem-secretaria", "ano=2026&q=merenda",
                     "ano=2026&q=pdf&situacao=atrasada", "ano=2026&ordem=secretaria", "ano=2026&vmin=1&vmax=9999999"):
        for rota in ("/plano-anual/exportar", "/plano-anual"):
            corpo = consultar(fonte, rota, consulta, saude)["body"]
            assert "Merenda" not in corpo and "Item que o PDF" not in corpo and "90013" not in corpo, (rota, consulta)
    assert tratar(fonte, "/plano-anual/exportar/x", sessao=saude)["statusCode"] == 404


def test_o_custo_de_ia_diz_uma_chamada_no_singular(con, fonte):
    from contato import chamadas_de_ia
    with db.escrever(con):
        chamadas_de_ia.gravar(con, dict(tarefa="ler_plano", modelo="m", uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0},
                                        custo=0.1, lote=False, itens=1, inicio=db.agora_iso(), passo="ler_plano", documento="d.pdf", tipo="leitura"))
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    corpo = consultar(fonte, "/custo-ia", "", central)["body"]
    assert "1 chamada<" in corpo and "1 chamadas" not in corpo


def test_csv_traz_o_total_por_secretaria_do_filtro_e_so_o_que_a_secretaria_ve(fonte_com_atraso):
    _, central = entrar(fonte_com_atraso, "central@teste.invalid", CHAVE_CENTRAL)
    _, saude = entrar(fonte_com_atraso, "saude@teste.invalid", CHAVE_SAUDE)
    c = _totais_do_csv(fonte_com_atraso, central, "ano=2026")
    assert [l[0] for l in c] == ["Secretaria Municipal de Educação", "Secretaria Municipal de Saúde", "Sem secretaria", "Total geral"]
    assert c[-1][1:3] == ["7", "1548000,00"] and c[0][1:] == ["1", "500000,00", "0", "1", "0", "0"]
    assert c[1][1:] == ["5", "1038000,00", "1", "1", "3", "2"]  # contrato, compra, sem compra, atrasada
    filtrado = _totais_do_csv(fonte_com_atraso, central, "ano=2026&situacao=atrasada")
    assert filtrado[-1][1] == "3" and [l[0] for l in filtrado] == ["Secretaria Municipal de Saúde", "Sem secretaria", "Total geral"]
    da_saude = _totais_do_csv(fonte_com_atraso, saude, "ano=2026&secretaria=educacao")
    assert [l[0] for l in da_saude] == ["Secretaria Municipal de Saúde", "Total geral"] and da_saude[-1][1] == "5"


def _xlsx(fonte, sessao, consulta=""):
    r = consultar(fonte, "/plano-anual/exportar", (consulta + "&" if consulta else "") + "formato=xlsx", sessao)
    assert r["statusCode"] == 200 and r["isBase64Encoded"] and r["headers"]["content-type"] == planilha_xlsx.TIPO
    assert r["headers"]["content-disposition"].endswith('.xlsx"')
    return zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"])))


def test_xlsx_tem_cabecalho_fixo_datas_e_valores_em_formato_proprio_e_totais_em_aba_propria(con, fonte):
    with db.escrever(con):
        _linha(con, 30, "=HYPERLINK(\"http://x.invalid\")", 1000, "saude", SAUDE, "2026-08-01")
    _, central = entrar(fonte, "central@teste.invalid", CHAVE_CENTRAL)
    z = _xlsx(fonte, central, "ano=2026")
    assert z.testzip() is None
    assert 'name="Itens"' in z.read("xl/workbook.xml").decode() and 'name="Totais"' in z.read("xl/workbook.xml").decode()
    itens = z.read("xl/worksheets/sheet1.xml").decode()
    assert 'state="frozen"' in itens and 'ySplit="1"' in itens
    assert "<f>" not in itens and "'=HYPERLINK" in itens and ">=HYPERLINK" not in itens   # texto em linha, com a mesma aspa do CSV
    assert "Medicamentos da atenção básica" in itens and "Situação" in itens
    assert 'formatCode="dd/mm/yyyy"' in z.read("xl/styles.xml").decode()
    assert f'<v>{(date(2026, 3, 10) - date(1899, 12, 30)).days}</v>' in itens   # a data é número de série, não texto
    assert "<v>900000.00</v>" in itens
    totais = z.read("xl/worksheets/sheet2.xml").decode()
    assert "Total geral" in totais and "Secretaria Municipal de Saúde" in totais and 'state="frozen"' in totais
    da_saude = _xlsx(fonte, _entrar_saude(fonte)).read("xl/worksheets/sheet1.xml").decode()
    assert "Secretaria Municipal de Educação" not in da_saude and "Merenda" not in da_saude
    assert "Merenda" not in _xlsx(fonte, _entrar_saude(fonte)).read("xl/worksheets/sheet2.xml").decode()


def _entrar_saude(fonte):
    return entrar(fonte, "saude@teste.invalid", CHAVE_SAUDE)[1]
