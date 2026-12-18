"""A secretaria de cada linha do plano anual, lida do PDF (contato/plano_pdf.py e contato/secretaria_do_plano.py).

O texto de teste (tests/fixtures/plano_pdf/layout_sintetico.txt) tem o formato do `pdftotext -layout` do PDF real, com nomes de
secretaria inventados e as formas de quebra que o PDF real tem. Os itens do plano de teste são os do portal gravado em
tests/fixtures/portal_orgao/ ou montados à mão. Nenhuma rede, nenhum modelo. O teste do PDF real roda só quando o arquivo existe
na máquina do Ramon e é pulado na CI."""
import gzip
import json
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import banco_do_piloto, db, plano_anual, plano_pdf, secretaria_do_plano
from contato.lambdas import EventoInvalido, compras_banco
from tests.pdf_apoio import pdf_de_teste

RAIZ = Path(__file__).resolve().parents[1]
TEXTO = (RAIZ / "tests" / "fixtures" / "plano_pdf" / "layout_sintetico.txt").read_text(encoding="utf-8")
PDF_REAL = Path.home() / "Desktop/empregabilidade/estrategia/escritorio_2026-10/portfolio/prefeituras_2026-12-03/pca_contagem/pca_2026_atualizacao_11_2026.pdf"
CADASTRO = {
    "prefeitura": {"slug": "teste", "nome": "Prefeitura de teste"},
    "setor": {"slug": "compras", "nome": "Setor de compras"},
    "sistemas": [{"slug": "plano-anual", "nome": "Plano anual"}],
    "secretarias": [
        {"slug": "educacao", "nome": "Secretaria Municipal de Educação", "administracao": "direta"},
        {"slug": "saude", "nome": "Secretaria Municipal de Saúde", "administracao": "direta"},
        {"slug": "transito", "nome": "Transito", "administracao": "indireta",
         "apelidos": ["Autarquia Municipal de Trânsito e Transportes"]},
        {"slug": "geral", "nome": "Secretaria Geral", "administracao": "direta"},
        {"slug": "cultura", "nome": "Secretaria Municipal de Cultura", "administracao": "direta"},
    ],
}


def item(numero, descricao, quantidade, unitario, total, unidade=None):
    return {"numero_item": numero, "descricao": descricao, "quantidade": quantidade, "valor_unitario": unitario,
            "valor_total": total, "unidade_requisitante": unidade}


def itens_de_teste():
    """Os 8 itens do texto de teste, como o portal os trouxe: só o 2 e o 6 trazem a unidade requisitante."""
    return [
        item(1, "CADEIRAS", 1, 100.0, 100.0), item(2, "MESAS", 1, 50.0, 50.0, " Secretaria Municipal de Saúde"),
        item(3, "ARMARIOS", 1, 50.0, 50.0), item(4, "PAPEL", 1, 10.0, 10.0), item(5, "PAPEL", 1, 10.0, 10.0),
        item(6, "CANETAS", 2, 20.0, 40.0, "Procuradoria-Geral do Município"), item(7, "LAPIS", 1, 30.0, 30.0),
        item(8, "TINTA", 1, 20.0, 20.0),
    ]


# ---------- a leitura do texto do PDF ----------

def test_a_leitura_junta_o_nome_quebrado_em_varias_linhas_e_o_que_passa_para_a_pagina_seguinte():
    linhas = plano_pdf.ler_linhas(TEXTO)
    assert [l.unidade for l in linhas] == [
        "Secretaria Municipal de Educação", "Secretaria Municipal de Saúde", "Autarquia Municipal de Trânsito e Transportes",
        "Secretaria Geral", "Secretaria Municipal de Cultura", "Procuradoria-Geral do Município",
        "Secretaria Municipal de Obras Públicas", "Secretaria Municipal de Esportes"]
    assert [l.numero_pdf for l in linhas] == list(range(1, 9))
    sexta = linhas[5]
    assert (sexta.quantidade, sexta.valor_unitario, sexta.valor_total, sexta.descricao) == (2.0, 20.0, 40.0, "CANETAS")


def test_o_pdf_cujo_resumo_nao_bate_com_as_linhas_e_recusado():
    with pytest.raises(plano_pdf.PdfIlegivel, match="resumo"):
        plano_pdf.ler_linhas(TEXTO.replace("Total Geral           8 ", "Total Geral           9 "))
    with pytest.raises(plano_pdf.PdfIlegivel, match="Detalhamento"):
        plano_pdf.ler_linhas("um PDF escaneado, sem texto\n")


# ---------- o casamento ----------

def test_cada_item_casa_pelo_valor_e_o_empate_se_desfaz_pelo_numero_pncp_e_pela_descricao():
    r = plano_pdf.casar(itens_de_teste(), plano_pdf.ler_linhas(TEXTO))
    por_item = {c.numero_item: c for c in r.casamentos}
    assert por_item[1].como == "pdf_unico" and por_item[1].secretaria == "Secretaria Municipal de Educação"
    assert por_item[2].como == "portal" and por_item[2].secretaria == "Secretaria Municipal de Saúde"  # o portal vale como veio, sem espaço sobrando
    assert por_item[3].como == "pdf_unico" and por_item[3].secretaria == "Autarquia Municipal de Trânsito e Transportes"
    assert (por_item[4].como, por_item[4].secretaria) == ("pdf_numero", "Secretaria Geral")  # mesmo valor e descrição: só o número separa
    assert (por_item[5].como, por_item[5].secretaria) == ("pdf_numero", "Secretaria Municipal de Cultura")
    assert por_item[6].como == "portal"
    assert r.com_secretaria() == 8 and r.conflitos_com_o_portal == []


def test_sem_numero_pncp_o_empate_de_mesma_descricao_e_de_unidades_diferentes_fica_sem_casar_com_o_motivo():
    linhas = plano_pdf.ler_linhas(TEXTO)
    for l in linhas:
        l.numero_pdf = None
    r = plano_pdf.casar(itens_de_teste(), linhas)
    sem = [c for c in r.casamentos if c.como == "nao_casou"]
    assert sorted(c.numero_item for c in sem) == [4, 5]
    assert all(c.secretaria is None and "2 secretarias" in c.motivo for c in sem)


def test_unidades_iguais_no_empate_valem_sem_numero_e_sem_descricao():
    mesmas = [plano_pdf.LinhaDoPdf(1, "1/2026", "Secretaria X", "A", 1.0, 5.0, 5.0), plano_pdf.LinhaDoPdf(2, "2/2026", "Secretaria X", "B", 1.0, 5.0, 5.0)]
    r = plano_pdf.casar([item(1, "ZZZ", 1, 5.0, 5.0), item(2, "WWW", 1, 5.0, 5.0)], mesmas)
    assert [(c.como, c.secretaria) for c in r.casamentos] == [("pdf_unidade_unica", "Secretaria X")] * 2


def test_contagem_diferente_de_linhas_nao_casa_e_diz_quantas_o_pdf_tem():
    r = plano_pdf.casar([item(1, "CADEIRAS", 1, 100.0, 100.0)], [])
    assert r.casamentos[0].como == "nao_casou" and "0 linha(s)" in r.casamentos[0].motivo


def test_a_unidade_do_portal_que_o_pdf_nao_confirma_vira_conflito_e_nao_some():
    its = [item(1, "CADEIRAS", 1, 100.0, 100.0, "Secretaria Municipal de Cultura")]
    r = plano_pdf.casar(its, plano_pdf.ler_linhas(TEXTO))
    assert r.casamentos[0].secretaria == "Secretaria Municipal de Cultura" and len(r.conflitos_com_o_portal) == 1


def test_a_medida_esconde_o_portal_e_confere_o_casamento_contra_ele():
    m = plano_pdf.medir(itens_de_teste(), plano_pdf.ler_linhas(TEXTO))
    assert m["com_secretaria"] == 8
    assert m["prova_contra_o_portal"] == {"conferidas": 2, "certas": 2, "erradas": 0, "sem_resposta": 0, "erros": []}


def test_o_nome_do_cadastro_e_exato_ou_apelido_e_o_que_falta_vira_lista_sem_nome_inventado():
    cad = [{"id": 1, "nome": "Secretaria Municipal de Saúde", "apelidos": []},
           {"id": 2, "nome": "Transito", "apelidos": ["Autarquia Municipal de Trânsito e Transportes"]}]
    assert plano_pdf.no_cadastro("  SECRETARIA MUNICIPAL DE SAUDE ", cad)["id"] == 1
    assert plano_pdf.no_cadastro("Autarquia Municipal de Trânsito e Transportes", cad)["id"] == 2
    assert plano_pdf.no_cadastro("Secretaria Municipal de Saúde Bucal", cad) is None  # nada aproximado
    r = plano_pdf.casar(itens_de_teste(), plano_pdf.ler_linhas(TEXTO))
    assert plano_pdf.faltantes(r, cad) == {"Procuradoria-Geral do Município": 1, "Secretaria Geral": 1, "Secretaria Municipal de Cultura": 1,
                                           "Secretaria Municipal de Educação": 1, "Secretaria Municipal de Esportes": 1,
                                           "Secretaria Municipal de Obras Públicas": 1}


# ---------- o banco do piloto ----------

@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, CADASTRO)
    yield conexao
    conexao.close()


ID_PCA = "00000000000000-0-000001/2026"
CAB = {"unidade_codigo": None, "unidade": None, "publicado_em": None, "atualizado_no_portal_em": None}


def gravar_plano_de_teste(con, itens):
    cheios = [{**i, "unidade_de_fornecimento": None, "codigo_item": None, "categoria": None, "classe_codigo": None,
               "classe_nome": None, "grupo_contratacao": None, "grupo_contratacao_codigo": None, "data_desejada": None, "incluido_em": None,
               "atualizado_no_portal_em": None} for i in itens]
    banco_do_piloto.gravar_plano(con, plano_anual.PlanoLido(ID_PCA, "00000000000000", 2026, CAB, cheios))


def pedir(con, **argumentos):
    return json.loads(json.dumps(compras_banco.executar(con, "secretaria_do_plano.gravar", json.loads(json.dumps(argumentos)))))


def gravadas(con):
    return [tuple(l) for l in con.execute(
        "SELECT numero_item, secretaria_id, nome_lido, origem, como, motivo, calculada_em FROM secretaria_do_item_do_plano ORDER BY numero_item").fetchall()]


def test_a_gravacao_liga_ao_cadastro_lista_o_que_falta_e_a_segunda_rodada_nao_muda_linha(con):
    gravar_plano_de_teste(con, itens_de_teste())
    linhas = secretaria_do_plano.linhas_como_dicionarios(plano_pdf.ler_linhas(TEXTO))
    r1 = pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=linhas)
    assert (r1["itens"], r1["com_secretaria"], r1["no_cadastro"], r1["novas"], r1["alteradas"]) == (8, 8, 5, 8, 0)
    assert r1["fora_do_cadastro"] == {"Procuradoria-Geral do Município": 1, "Secretaria Municipal de Esportes": 1,
                                      "Secretaria Municipal de Obras Públicas": 1}
    assert r1["por_como"] == {"pdf_unico": 4, "portal": 2, "pdf_numero": 2}
    antes = gravadas(con)
    assert len(antes) == 8
    ids = {l[0]: l[1] for l in antes}
    transito = con.execute("SELECT id FROM secretaria WHERE slug = 'transito'").fetchone()["id"]
    assert ids[3] == transito and ids[6] is None  # o apelido casa a autarquia, a procuradoria não está no cadastro
    assert [l[5] for l in antes if l[0] == 6] == ["o nome lido nao esta no cadastro de secretarias"]
    r2 = pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=linhas)
    assert (r2["novas"], r2["alteradas"], r2["iguais"]) == (0, 0, 8)
    assert gravadas(con) == antes  # nem calculada_em muda


def test_reler_o_plano_do_portal_nao_apaga_nem_muda_a_secretaria_lida_do_pdf(con):
    gravar_plano_de_teste(con, itens_de_teste())
    pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=secretaria_do_plano.linhas_como_dicionarios(plano_pdf.ler_linhas(TEXTO)))
    antes = gravadas(con)
    gravar_plano_de_teste(con, itens_de_teste())
    gravar_plano_de_teste(con, [i for i in itens_de_teste() if i["numero_item"] != 8])  # o item 8 sai do portal
    assert gravadas(con) == antes


def test_o_plano_que_o_portal_mudou_muda_so_a_linha_afetada(con):
    gravar_plano_de_teste(con, itens_de_teste())
    linhas = secretaria_do_plano.linhas_como_dicionarios(plano_pdf.ler_linhas(TEXTO))
    pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=linhas)
    antes = gravadas(con)
    trocados = [dict(i) for i in itens_de_teste()]
    trocados[0]["unidade_requisitante"] = "Secretaria Municipal de Cultura"  # o portal passou a dizer outra, e o PDF diz Educação
    gravar_plano_de_teste(con, trocados)
    r = pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=linhas)
    assert (r["novas"], r["alteradas"], r["iguais"]) == (0, 1, 7) and len(r["conflitos_com_o_portal"]) == 1
    depois = gravadas(con)
    assert [a for a, b in zip(antes, depois) if a != b][0][0] == 1


def test_plano_ou_prefeitura_que_nao_existem_sao_recusados_com_a_causa(con):
    linhas = secretaria_do_plano.linhas_como_dicionarios(plano_pdf.ler_linhas(TEXTO))
    with pytest.raises(EventoInvalido, match="nao tem itens"):
        pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=linhas)
    gravar_plano_de_teste(con, itens_de_teste())
    with pytest.raises(EventoInvalido, match="fora do cadastro"):
        pedir(con, prefeitura="outra", id_pca=ID_PCA, linhas=linhas)
    with pytest.raises(EventoInvalido, match="recebe so"):
        pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=linhas, extra=1)
    with pytest.raises(EventoInvalido, match="toda linha"):
        pedir(con, prefeitura="teste", id_pca=ID_PCA, linhas=[{"dfd": "1/2026"}])
    assert gravadas(con) == []


def test_a_regra_de_acesso_deixa_a_carga_ler_o_cadastro_e_continua_fechada_sem_usuario_nem_carga(con):
    def ler(papel):
        with con.transaction():
            con.execute("SET LOCAL ROLE compras_acesso")
            if papel:
                con.execute("SELECT set_config('app.papel', %s, true)", (papel,))
            return con.execute("SELECT count(*) AS n FROM secretaria").fetchone()["n"], con.execute("SELECT count(*) AS n FROM prefeitura").fetchone()["n"]
    assert ler(None) == (0, 0)
    assert ler("carga") == (5, 1)


# ---------- o PDF real (só na máquina do Ramon) ----------

@pytest.mark.skipif(not PDF_REAL.exists(), reason="o PDF do plano anual so existe na maquina do Ramon")
def test_o_pdf_real_de_580_linhas_casa_todas_e_acerta_as_153_que_o_portal_ja_trazia():
    linhas = plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(PDF_REAL))
    itens = {}
    for n in (1, 2):
        pagina = json.load(gzip.open(RAIZ / "tests" / "fixtures" / "portal_orgao" / f"pca_pagina{n}.json.gz"))
        for plano in pagina["data"]:
            if plano["anoPca"] == 2026:
                for i in plano["itens"]:
                    itens[i["numeroItem"]] = plano_anual.linha_do_item(i)
    m = plano_pdf.medir(list(itens.values()), linhas)
    assert (m["itens"], m["linhas_do_pdf"], m["do_portal"], m["com_secretaria"]) == (580, 580, 153, 580)
    assert m["prova_contra_o_portal"]["certas"] == 153 and m["prova_contra_o_portal"]["erradas"] == 0
    assert m["conflitos_com_o_portal"] == []


# ---------- a leitura do PDF em Python puro (pdfminer.six, sem poppler) ----------

def campos(linhas):
    return [(l.unidade, l.dfd, l.descricao, l.quantidade, l.valor_unitario, l.valor_total, l.numero_pdf) for l in linhas]


def test_o_texto_tirado_de_um_pdf_com_a_pdfminer_da_as_mesmas_linhas_que_o_texto_de_layout(tmp_path):
    pdf = pdf_de_teste(TEXTO, tmp_path / "plano.pdf")
    lidas = plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(pdf))
    assert len(lidas) == 8 and campos(lidas) == campos(plano_pdf.ler_linhas(TEXTO))


def test_arquivo_que_nao_e_pdf_ou_pdf_sem_texto_e_recusado_com_a_causa(tmp_path):
    ruim = tmp_path / "ruim.pdf"
    ruim.write_bytes(b"isto nao e um PDF")
    with pytest.raises(plano_pdf.PdfIlegivel, match="pdfminer"):
        plano_pdf.texto_do_pdf(ruim)
    vazio = pdf_de_teste("so uma linha sem tabela", tmp_path / "vazio.pdf")
    with pytest.raises(plano_pdf.PdfIlegivel, match="Detalhamento"):
        plano_pdf.ler_linhas(plano_pdf.texto_do_pdf(vazio))
