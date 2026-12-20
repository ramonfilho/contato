"""A busca de compra e contrato parecidos dentro do banco da captação (contato/compra_parecida_na_captacao.py) e a migração do índice de
palavras do objeto (0028, com a marca "-- sem_transacao" que contato/db.py aprendeu a rodar sem transação).

Cada teste ganha um esquema novo e vazio no Postgres de teste. As linhas da tabela publicacao são inventadas, e o que se confere é: a
migração roda e roda de novo sem mudar nada, o índice existe e é válido, a regra das palavras que bastam nunca perde uma linha que chegaria
ao limiar (contra a força bruta), a ordem pela semelhança, os três grupos (Minas, Brasil, federal), o contrato e a compra do mesmo pedido
juntados numa linha só, a chave para baixar os arquivos do portal e a recusa de entrada fora do formato."""
from __future__ import annotations

import itertools
import math
import random

import pytest

from contato import base_de_leitura as leitura
from contato import compra_parecida_na_captacao as parecida
from contato import db
from contato.lambdas import EventoInvalido, banco

AGORA = "2026-12-20T10:00:00-03:00"


@pytest.fixture
def con(banco_url):
    conexao = db.conectar("venda", banco_url)
    yield conexao
    conexao.close()


def _publicacao(con, chave, objeto, *, fonte="pncp", etapa="compra", esfera="M", uf="MG", municipio="Contagem", cancelada=0,
                data="2026-06-01", chave_compra=None, valor=1000.0, orgao="Prefeitura X", cnpj="18715508000131"):
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, valor_final, "
        "cancelada, publicada_em, chave_compra, situacao, lido_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "%s, %s, 'Divulgada', %s, %s)",
        (fonte, chave, etapa, cnpj, orgao, esfera, uf, municipio, objeto, valor, None, cancelada, data + "T10:00:00-03:00", chave_compra,
         AGORA, AGORA))


def test_a_migracao_roda_sem_transacao_cria_o_indice_valido_e_roda_de_novo_sem_mudar_nada(con):
    indice = con.execute(
        "SELECT i.indisvalid AS ok FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relname = 'idx_publicacao_palavras_do_objeto'"
    ).fetchone()
    assert indice["ok"] is True
    assert con.execute("SELECT normaliza_busca('Pregões e Hospitais Municipais') AS t").fetchone()["t"] == "pregao e hospital municipal"
    antes = db.versao_atual(con)
    assert db.migrar(con, db.PASTA_MIGRACOES) == []
    assert db.versao_atual(con) == antes


def test_a_marca_sem_transacao_roda_cada_declaracao_sozinha_e_deixa_o_indice_que_ficou_pela_metade_ser_refeito(banco_url, tmp_path):
    import shutil
    pasta = tmp_path / "migrations"
    pasta.mkdir()
    shutil.copy(db.PASTA_MIGRACOES / "0001_init.sql", pasta / "0001_init.sql")
    con = db.conectar("venda", banco_url, pasta_migracoes=pasta)
    (pasta / "0002_indice.sql").write_text(
        "-- sem_transacao\nCREATE TABLE coisa (id INTEGER PRIMARY KEY, t TEXT);\nCREATE INDEX CONCURRENTLY idx_coisa_t ON coisa (t);\n",
        encoding="utf-8")
    assert db.migrar(con, pasta) == [2]
    assert con.execute("SELECT indisvalid FROM pg_index WHERE indexrelid = 'idx_coisa_t'::regclass").fetchone()[0] is True
    assert db.versao_atual(con) == 2
    assert db.migrar(con, pasta) == []
    # a marca só vale na primeira linha: uma migração comum continua inteira dentro de uma transação, e a que falha não deixa metade
    (pasta / "0003_quebrada.sql").write_text(
        "CREATE TABLE metade (id INTEGER PRIMARY KEY);\nCREATE TABLE metade (id INTEGER PRIMARY KEY);\n", encoding="utf-8")
    with pytest.raises(db.Error):
        db.migrar(con, pasta)
    assert "metade" not in db.tabelas(con)
    con.close()


def test_a_operacao_esta_na_funcao_do_banco_da_captacao_e_recusa_o_que_nao_conhece(con):
    assert "compras_parecidas.buscar" in banco.OPERACOES
    with pytest.raises(EventoInvalido):
        banco.executar(con, "compras_parecidas.buscar", {"objeto": "ab"})
    with pytest.raises(EventoInvalido):
        banco.executar(con, "compras_parecidas.buscar", {"objeto": "limpeza de piscina", "limite": 0})
    with pytest.raises(EventoInvalido):
        banco.executar(con, "compras_parecidas.buscar", {"objeto": "limpeza de piscina", "outra": 1})


def test_entrada_fora_do_formato_e_recusada(con):
    for ruim in [None, 5, "", "  ", "x" * 5000]:
        with pytest.raises(parecida.EntradaInvalida):
            parecida.buscar(con, objeto=ruim)
    with pytest.raises(parecida.EntradaInvalida):
        parecida.buscar(con, objeto="limpeza de piscina", limite=True)
    with pytest.raises(parecida.EntradaInvalida):
        parecida.buscar(con, objeto="limpeza de piscina", primeiro_ano=1900)
    with pytest.raises(parecida.EntradaInvalida):
        parecida.buscar(con, objeto="123 456 78 9")   # só número e palavra curta


def test_acha_pelo_assunto_agrupa_por_minas_brasil_e_federal_e_ordena_pela_semelhanca(con):
    _publicacao(con, "11111111000111-1-000001/2026", "Contratação de empresa para limpeza e manutenção de piscina", uf="MG")
    _publicacao(con, "22222222000122-1-000002/2026", "Limpeza de piscina do clube", uf="SP", municipio="Santos")
    _publicacao(con, "33333333000133-1-000003/2026", "Limpeza de piscina e tratamento da água", uf="DF", esfera="F", municipio="Brasília")
    _publicacao(con, "44444444000144-1-000004/2026", "Aquisição de papel sulfite", uf="MG")                       # outro assunto
    _publicacao(con, "55555555000155-1-000005/2026", "Limpeza de piscina", uf="MG", cancelada=1)                  # cancelada
    _publicacao(con, "66666666000166-1-000006/2026", "Limpeza de piscina", uf="MG", esfera="E")                   # estadual fica fora
    _publicacao(con, "77777777000177-1-000007/2022", "Limpeza de piscina", uf="MG", data="2022-03-01")            # antes de 2024
    con.execute("ANALYZE publicacao")
    r = parecida.buscar(con, objeto="limpeza de piscina")
    chaves = [(c["grupo"], c["chave_origem"]) for c in r["compras"]]
    assert chaves == [("minas", "11111111000111-1-000001/2026"), ("brasil", "22222222000122-1-000002/2026"),
                      ("federal", "33333333000133-1-000003/2026")]
    assert all(c["semelhanca"] >= leitura.LIMIAR_DE_COMPRA_PARECIDA for c in r["compras"])
    assert set(r["tempos_ms"]) == {"montagem_do_pedido", "consulta_ao_banco", "radicais_e_formas", "nota_de_parecenca", "total"}
    assert r["limiar"] == leitura.LIMIAR_DE_COMPRA_PARECIDA and r["primeiro_ano"] == 2024


def test_o_primeiro_ano_e_o_limite_por_grupo_valem(con):
    for n in range(7):
        _publicacao(con, f"1111111100011{n}-1-00000{n}/2026", "limpeza de piscina", data=f"2026-0{n + 1}-01")
    _publicacao(con, "99999999000199-1-000009/2023", "limpeza de piscina", data="2023-05-01")
    r = parecida.buscar(con, objeto="limpeza de piscina", limite=3)
    assert len(r["compras"]) == 3
    assert [c["data"] for c in r["compras"]] == ["2026-07-01", "2026-06-01", "2026-05-01"]   # empate de semelhança: a mais nova primeiro
    antigo = parecida.buscar(con, objeto="limpeza de piscina", limite=20, primeiro_ano=2023)
    assert any(c["chave_origem"].endswith("/2023") for c in antigo["compras"])


def test_contratos_da_mesma_compra_viram_uma_linha_so_e_a_chave_para_baixar_vem_preenchida(con):
    compra = "01165729000180-1-000397/2026"
    _publicacao(con, compra, "Manutenção de chafariz da praça", cnpj="01165729000180")
    _publicacao(con, "01165729000180-2-000010/2026", "Manutenção de chafariz da praça e da fonte", etapa="contrato",
                chave_compra=compra, cnpj="01165729000180")
    _publicacao(con, "01165729000180-2-000011/2026", "Manutenção de chafariz", etapa="contrato", chave_compra=compra, cnpj="01165729000180")
    r = parecida.buscar(con, objeto="manutenção de chafariz")
    assert len(r["compras"]) == 1
    achada = r["compras"][0]
    assert achada["contratos_da_compra"] == 2
    assert achada["baixar"]["compra"] == {"chave": compra, "cnpj": "01165729000180", "ano": 2026, "sequencial": 397}
    if achada["etapa"] == "contrato":
        assert achada["baixar"]["contrato"]["sequencial"] in (10, 11)


def test_contrato_de_outra_fonte_sem_chave_de_portal_vem_sem_a_chave_para_baixar(con):
    _publicacao(con, "TCE-1", "Limpeza de piscina municipal", fonte="tce_mg", etapa="contrato", esfera=None, uf=None)
    r = parecida.buscar(con, objeto="limpeza de piscina")
    assert [(c["grupo"], c["baixar"]) for c in r["compras"]] == [("minas", None)]


def test_palavra_que_nenhuma_linha_tem_pesa_no_total_mas_nao_ajuda(con):
    _publicacao(con, "11111111000111-1-000001/2026", "Aquisição de café", uf="MG")
    r = parecida.buscar(con, objeto="aquisição de café gourmet")
    assert "gourmet" in r["palavras_do_pedido"]
    assert r["palavras_do_pedido"]["gourmet"] == max(r["palavras_do_pedido"].values())
    assert r["compras"] == [] or all(c["semelhanca"] >= leitura.LIMIAR_DE_COMPRA_PARECIDA for c in r["compras"])


def test_as_formas_em_python_batem_com_as_do_banco(con):
    textos = ["AQUISIÇÃO DE ÔNIBUS, PREGÕES E HOSPITAIS MUNICIPAIS (LOTE 12)", "Manutenção preventiva dos aparelhos e das máquinas",
              "serviços de relatórios gerenciais, cidadãos, lápis e armazéns", "pessoa jurídica, 500g de açúcar e os países vizinhos"]
    for texto in textos:
        em_python = parecida.formas_do_objeto(texto)
        no_banco = frozenset(p for p in con.execute(
            "SELECT tsvector_to_array(to_tsvector('simple', normaliza_busca(%s))) AS f", (texto,)).fetchone()["f"] if leitura._palavra_que_conta(p))
        assert em_python == no_banco, texto
        radicais = parecida.radicais_das_formas(con, set(em_python))
        esperado = frozenset(p for p in con.execute(
            "SELECT tsvector_to_array(to_tsvector('portuguese', normaliza_busca(%s))) AS p", (texto,)).fetchone()["p"]
            if leitura._palavra_que_conta(p))
        assert frozenset(r for r in (radicais.get(f) for f in em_python) if r and leitura._palavra_que_conta(r)) == esperado, texto


def _forca_bruta(con, objeto, primeiro_ano=2024):
    """Todas as linhas elegíveis, pontuadas uma a uma pelo mesmo cálculo, sem nenhum filtro de candidata: a verdade contra a qual a busca
    com as palavras que bastam é comparada."""
    pedido = leitura.palavras_do_pedido(con, objeto)
    formas_pedido = leitura.formas_do_pedido(con, objeto)
    n = con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"]
    df = parecida._frequencias(con, sorted(pedido), n)
    peso = {p: math.log((n + 1) / (df.get(p, 0) + 0.5)) for p in pedido}
    achadas = set()
    for linha in con.execute("SELECT chave_origem, objeto FROM publicacao WHERE cancelada = 0 AND esfera IN ('M', 'F') "
                             "AND publicada_em >= %s", (f"{primeiro_ano}-01-01",)).fetchall():
        formas = parecida.formas_do_objeto(linha["objeto"])
        radicais = parecida.radicais_das_formas(con, set(formas))
        palavras = frozenset(r for r in (radicais.get(f) for f in formas) if r and leitura._palavra_que_conta(r))
        nota = leitura.cobertura(pedido, palavras, lambda p: peso[p], formas_do_pedido=formas_pedido, formas_do_outro=formas)
        if nota >= leitura.LIMIAR_DE_COMPRA_PARECIDA:
            achadas.add(linha["chave_origem"])
    return achadas


def test_a_regra_das_palavras_que_bastam_nao_perde_nenhuma_linha_que_chegaria_ao_limiar(con, monkeypatch):
    monkeypatch.setattr(parecida, "LIMITE_MAXIMO_POR_GRUPO", 1000)
    sorteio = random.Random(20261220)
    vocabulario = ["limpeza", "piscina", "chafariz", "manutenção", "escolar", "transporte", "merenda", "hospital", "ônibus", "reforma",
                   "praça", "iluminação", "pública", "vigilância", "armada", "software", "licença", "computadores", "papel", "café"]
    for n in range(400):
        palavras = sorteio.sample(vocabulario, sorteio.randint(2, 7))
        _publicacao(con, f"{n:014d}-1-{n:06d}/2026", " ".join(palavras), uf=sorteio.choice(["MG", "SP"]))
    con.execute("ANALYZE publicacao")
    for objeto in ["limpeza e manutenção de piscina", "transporte escolar e merenda", "reforma da praça com iluminação pública",
                   "vigilância armada em hospital", "aquisição de computadores e licença de software", "café"]:
        esperado = _forca_bruta(con, objeto)
        r = parecida.buscar(con, objeto=objeto, limite=1000)
        assert not r["candidatas_cortadas"]
        assert {c["chave_origem"] for c in r["compras"]} == esperado, objeto


def test_os_conjuntos_que_bastam_cobrem_todo_subconjunto_que_chega_ao_limiar():
    sorteio = random.Random(7)
    for _ in range(60):
        pesos = {f"p{i}": sorteio.uniform(0.05, 7.0) for i in range(sorteio.randint(2, 9))}
        total = sum(pesos.values())
        conjuntos = parecida._conjuntos_que_bastam(pesos, total)
        if conjuntos is None:
            continue
        sets = [set(c) for c in conjuntos]
        palavras = list(pesos)
        for tamanho in range(1, len(palavras) + 1):
            for sub in itertools.combinations(palavras, tamanho):
                if sum(pesos[p] for p in sub) / total >= leitura.LIMIAR_DE_COMPRA_PARECIDA:
                    assert any(c <= set(sub) for c in sets), (pesos, sub)


def test_sem_palavra_possivel_o_total_nao_chega_ao_limiar_e_nada_e_lido(con):
    _publicacao(con, "11111111000111-1-000001/2026", "papel", uf="MG")
    r = parecida.buscar(con, objeto="astronautas lunares marcianos telescópios")
    assert r["compras"] == [] and r["candidatas_lidas"] == 0
