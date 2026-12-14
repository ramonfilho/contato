"""Os vereadores do SAPL das câmaras (contato/fontes/sapl.py): a coleta página a página, o casamento com o TSE e a carga."""
import urllib.error

import pytest

from contato import db
from contato.fontes import sapl, tse

BASE = "https://sapl.exemplo.mg.leg.br/api/parlamentares"


def _pagina(itens, proxima=None):
    return {"results": itens, "pagination": {"links": {"next": proxima}}}


def _api(legislaturas, mandatos_pagina_1, mandatos_pagina_2, parlamentares):
    """Um buscar falso que responde as quatro chamadas da coleta, com a lista de mandatos em duas páginas."""
    segunda = f"{BASE}/mandato/?page=2"
    respostas = {
        f"{BASE}/legislatura/?page_size=50": _pagina(legislaturas),
        f"{BASE}/mandato/?legislatura=2&page_size=100": _pagina(mandatos_pagina_1, segunda),
        segunda: _pagina(mandatos_pagina_2),
        f"{BASE}/parlamentar/?page_size=100": _pagina(parlamentares),
    }

    def buscar(url):
        return respostas[url]

    return buscar


def test_slug_e_endereco_da_camara():
    assert sapl.slug_da_cidade("Águas Formosas") == "aguasformosas"
    assert sapl.slug_da_cidade("São João d'Aliança") == "saojoaodalianca"
    assert sapl.base_url("exemplo", "MG") == BASE


def test_coletar_camara_pega_so_a_legislatura_atual_em_todas_as_paginas():
    legislaturas = [{"id": 1, "data_inicio": "2021-01-01"}, {"id": 2, "data_inicio": "2025-01-02"}]  # 02 e não 01: a câmara cadastrou assim
    parlamentares = [
        {"id": 10, "nome_parlamentar": " Carlos ", "telefone": "", "telefone_celular": "36981234", "email": "c@exemplo.mg.leg.br"},
        {"id": 11, "nome_parlamentar": "Zeca", "telefone": None, "telefone_celular": None, "email": None},
        {"id": 12, "nome_parlamentar": "Do mandato antigo", "telefone": "", "telefone_celular": "", "email": ""},
    ]
    buscar = _api(legislaturas, [{"parlamentar": 10}], [{"parlamentar": 11}], parlamentares)
    resultado = sapl.coletar_camara("exemplo", "MG", buscar)
    assert resultado["status"] == "ok"
    assert [v["id"] for v in resultado["vereadores"]] == [10, 11]
    assert resultado["vereadores"][0] == {"slug": "exemplo", "id": 10, "nome_parlamentar": "Carlos", "telefone": "",
                                          "celular": "36981234", "email": "c@exemplo.mg.leg.br"}
    assert resultado["vereadores"][1]["email"] == ""


def test_coletar_camara_sem_a_legislatura_atual_e_camara_fora_do_ar():
    sem = _api([{"id": 1, "data_inicio": "2021-01-01"}], [], [], [])
    assert sapl.coletar_camara("exemplo", "MG", sem) == {"status": "sem_legislatura", "vereadores": []}

    def cai(url):
        raise urllib.error.URLError("sem rota")

    assert sapl.coletar_camara("exemplo", "MG", cai) == {"status": "fora_do_ar", "vereadores": []}

    def formato_novo(url):
        return {"outra_chave": []}

    assert sapl.coletar_camara("exemplo", "MG", formato_novo)["status"] == "sem_legislatura"


def test_coletar_retoma_do_arquivo_e_grava_o_csv(tmp_path, monkeypatch):
    chamadas = []

    def falsa(slug, uf, buscar=None):
        chamadas.append(slug)
        return {"status": "ok", "vereadores": [{"slug": slug, "id": 1, "nome_parlamentar": slug.upper(), "telefone": "", "celular": "",
                                                 "email": f"{slug}@x.mg.leg.br"}]}

    monkeypatch.setattr(sapl, "coletar_camara", falsa)
    primeira = sapl.coletar(["a", "b"], "MG", tmp_path)
    assert primeira == {"camaras": 2, "ja_chamadas": 2, "faltam": 0, "estados": {"ok": 2}, "vereadores": 2}
    chamadas.clear()
    segunda = sapl.coletar(["a", "b", "c"], "MG", tmp_path)
    assert chamadas == ["c"]  # a e b já estavam no arquivo
    assert segunda["vereadores"] == 3
    linhas = sapl.ler_csv(tmp_path / "sapl" / "vereadores_MG.csv")
    assert [l["slug"] for l in linhas] == ["a", "b", "c"]
    assert list(linhas[0]) == sapl.CAMPOS_CSV


def test_coletar_respeita_o_limite_de_tempo(tmp_path, monkeypatch):
    monkeypatch.setattr(sapl, "coletar_camara", lambda *a, **k: {"status": "ok", "vereadores": []})
    resultado = sapl.coletar(["a", "b"], "MG", tmp_path, limite_s=-1)
    assert resultado["faltam"] == 2  # nada chamado, e uma próxima rodada continua


@pytest.fixture
def venda_com_tse(pasta_dados, abrir_banco):
    con = abrir_banco("venda")
    tse.carregar(con, "venda", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    return con


def test_vereador_que_casa_pelo_nome_com_o_tse_recebe_as_portas_na_mesma_pessoa(pasta_dados, venda_com_tse):
    con = venda_com_tse
    contagem = sapl.carregar(con, "venda", sapl.ler_csv(pasta_dados / "sapl" / "vereadores_MG.csv"))
    assert contagem["vereadores_lidos"] == 2 and contagem["slug_sem_cidade"] == 1
    assert contagem["casados_com_tse"] == 1 and contagem["pessoa_nova"] == 1
    carlos = con.execute("SELECT id FROM pessoa WHERE fonte = 'tse_2024' AND id_fonte = '3'").fetchone()[0]
    portas = con.execute("SELECT canal, endereco, origem FROM forma_de_contato WHERE pessoa_id = %s AND origem = 'sapl' ORDER BY canal", (carlos,)).fetchall()
    # o celular de 8 dígitos ganha o DDD 34 da prefeitura da cidade
    assert [tuple(p) for p in portas] == [("email", "carlos@camara.mg.leg.br", "sapl"), ("telefone", "3436981234", "sapl")]


def test_vereador_sem_par_no_tse_vira_pessoa_do_sapl_e_email_quebrado_e_contado(pasta_dados, venda_com_tse):
    con = venda_com_tse
    contagem = sapl.carregar(con, "venda", sapl.ler_csv(pasta_dados / "sapl" / "vereadores_MG.csv"))
    zeca = con.execute("SELECT id, papel_publico, cnpj_orgao, base_legal, id_fonte FROM pessoa WHERE fonte = 'sapl'").fetchone()
    assert tuple(zeca)[1:] == ("vereador", "18000011000111", "legitimo_interesse_LIA_v1", "abadiadosdourados:11")
    assert contagem["email_invalido"] == 1
    portas = con.execute("SELECT canal, endereco FROM forma_de_contato WHERE pessoa_id = %s", (zeca[0],)).fetchall()
    assert [tuple(p) for p in portas] == [("telefone", "34999990002")]


def test_nome_repetido_na_cidade_nao_casa_por_adivinhacao(pasta_dados, venda_com_tse):
    con = venda_com_tse
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (cnpj_orgao, nome, papel_publico, fonte, id_fonte) "
                    "VALUES ('18000011000111', 'Carlos da Câmara', 'vereador', 'tse_2024', 'homonimo')")
    contagem = sapl.carregar(con, "venda", sapl.ler_csv(pasta_dados / "sapl" / "vereadores_MG.csv"))
    assert contagem.get("casados_com_tse", 0) == 0 and contagem["pessoa_nova"] == 2


def test_carga_do_sapl_no_partido_sem_prefeitura_nao_inventa_ddd(pasta_dados, abrir_banco):
    con = abrir_banco("partido")
    tse.carregar(con, "partido", tse.ler_candidatos(pasta_dados), tse.ler_links(pasta_dados))
    contagem = sapl.carregar(con, "partido", sapl.ler_csv(pasta_dados / "sapl" / "vereadores_MG.csv"))
    assert contagem["telefone_sem_ddd_ou_invalido"] == 1  # o 36981234 sem DDD e sem prefeitura para emprestar o DDD
    assert con.execute("SELECT base_legal FROM pessoa WHERE fonte = 'sapl'").fetchone()[0] is None


def test_carregar_de_novo_nao_duplica(pasta_dados, venda_com_tse):
    con = venda_com_tse
    vereadores = sapl.ler_csv(pasta_dados / "sapl" / "vereadores_MG.csv")
    primeira = sapl.carregar(con, "venda", vereadores)
    antes = [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "forma_de_contato")]
    assert sapl.carregar(con, "venda", vereadores) == primeira
    assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "forma_de_contato")] == antes
    assert con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = 'sapl.vereadores_casados_com_tse'").fetchone()[0] == "1"


def test_a_carga_grava_em_transacoes_curtas_e_da_o_mesmo_resultado(pasta_dados, venda_com_tse, monkeypatch):
    from contextlib import contextmanager

    con = venda_com_tse
    vereadores = sapl.ler_csv(pasta_dados / "sapl" / "vereadores_MG.csv")
    de_uma_vez = sapl.carregar(con, "venda", vereadores)
    antes = [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "forma_de_contato")]
    abertas: list[int] = []
    original = sapl.db.escrever

    @contextmanager
    def contando(conexao):
        abertas.append(1)
        with original(conexao) as valor:
            yield valor

    monkeypatch.setattr(sapl.db, "escrever", contando)
    monkeypatch.setattr(sapl, "LOTE_DA_TRANSACAO", 1)
    assert sapl.carregar(con, "venda", vereadores) == de_uma_vez
    # uma transação por lote e mais a da marca: a trava de escrita é solta entre um lote e o outro
    assert len(vereadores) >= 2 and len(abertas) > len(vereadores)
    assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pessoa", "forma_de_contato")] == antes
    assert sapl.LOTE_DA_TRANSACAO == 1


# ---------- os nomes dos municípios: o IBGE do dia, e o banco quando o IBGE está fora (14/12/2026) ----------

def test_nomes_dos_municipios_vem_do_ibge_baixado_sem_abrir_o_banco(pasta_dados):
    nomes = sapl.nomes_dos_municipios("MG", pasta_dados, "venda", url="postgresql://ninguem@127.0.0.1:1/nada")
    assert "Abadia dos Dourados" in nomes and len(nomes) == 4


def test_sem_o_ibge_do_dia_os_nomes_vem_da_tabela_municipio_e_o_coletar_roda(novo_banco_url, pasta_dados, tmp_path,
                                                                             monkeypatch, capsys):
    from contato import db
    from contato.fontes import ibge

    url = novo_banco_url()
    con = db.conectar("venda", url)
    ibge.carregar(con, ibge.ler_municipios("MG", pasta_dados))
    con.close()
    vazia = tmp_path / "dados"  # a pasta do contêiner em que o download do IBGE falhou: nenhum arquivo
    assert sorted(sapl.nomes_dos_municipios("MG", vazia, "venda", url=url)) == sorted(
        m["nome"] for m in ibge.ler_municipios("MG", pasta_dados))
    assert "lidos do banco" in capsys.readouterr().err
    with pytest.raises(FileNotFoundError, match="sem municipio de AC no banco"):
        sapl.nomes_dos_municipios("AC", vazia, "venda", url=url)

    # o comando inteiro, com a URL do banco na variável do contêiner: o coletar recebe os endereços das 4 câmaras
    vistos: dict = {}

    def coletar(slugs, uf, pasta, limite_s):
        vistos.update(slugs=slugs, uf=uf)
        return {"camaras": len(slugs)}

    monkeypatch.setenv("CONTATO_VENDA_BANCO_URL", url)
    monkeypatch.setattr(sapl, "coletar", coletar)
    assert sapl.main(["coletar", "--uf", "MG", "--pasta-dados", str(vazia)]) == 0
    assert vistos["uf"] == "MG" and len(vistos["slugs"]) == 4 and sapl.slug_da_cidade("Abadia dos Dourados") in vistos["slugs"]
