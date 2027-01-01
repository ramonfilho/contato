"""A busca de compra e contrato parecidos dentro do banco da captação (contato/compra_parecida_na_captacao.py) e a migração do índice de
palavras do objeto (0028, com a marca "-- sem_transacao" que contato/db.py aprendeu a rodar sem transação), mais a tabela das palavras
guardadas para a busca (0029, mantida por gatilhos e preenchida na ordem da data) e as voltas das duas.

Cada teste ganha um esquema novo e vazio no Postgres de teste. As linhas da tabela publicacao são inventadas, e o que se confere é: a
migração roda e roda de novo sem mudar nada, o índice existe e é válido, a regra das palavras que bastam nunca perde uma linha que chegaria
ao limiar (contra a força bruta), a ordem pela semelhança, os três grupos (Minas, Brasil, federal), o contrato e a compra do mesmo pedido
juntados numa linha só, a chave para baixar os arquivos do portal, a recusa de entrada fora do formato, os gatilhos e o preenchimento da
0029, o teto de candidatas, o tempo único das duas consultas e o cancelamento com a conexão boa depois."""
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


def _desfaz_as_versoes_29_a_31(con):
    """O migrar só aplica o que passa da versão atual, e desde o PR 229 a 0030 vem logo depois da 0029 (e desde o PR 251 a 0031 logo
    depois dela): para refazer a 0029 o teste tira a 0031 e a 0030 também, pelas voltas (a da 0031 tira a função da raridade, a da 0030
    tira as duas colunas), e as três versões do registro. Desde 22/12/2026 sai também o registro da 0032, sem a volta dela: a 0032 só
    grava no banco o registro das consultas lentas, o migrar a aplica de novo com os mesmos valores, e a volta mexeria no banco
    contato_teste inteiro, que os outros trabalhadores do pytest leem ao mesmo tempo. Desde
    23/12/2026 saem também o registro da 0038, cujos dois índices ficam no lugar, a 0037, a do índice da fila da prorrogação, que cai com a coluna da 0036, a 0036, a da marca do item recusado, a 0035, a do índice por fornecedor, a 0034, a das três colunas da rodada de cada programa, e a 0033, a da apostila, pelas
    voltas delas."""
    con.execute((db.PASTA_MIGRACOES / "volta" / "0036_marca_do_item_recusado_pelo_portal.sql").read_text())
    con.execute((db.PASTA_MIGRACOES / "volta" / "0035_indice_dos_contratos_por_fornecedor.sql").read_text())
    con.execute((db.PASTA_MIGRACOES / "volta" / "0034_linhas_e_tentativas_de_cada_rodada.sql").read_text())
    con.execute((db.PASTA_MIGRACOES / "volta" / "0033_apostila_como_terceiro_tipo_de_termo.sql").read_text())
    con.execute((db.PASTA_MIGRACOES / "volta" / "0031_frequencias_das_palavras_para_o_usuario_restrito.sql").read_text())
    con.execute((db.PASTA_MIGRACOES / "volta" / "0030_numero_e_atualizacao_da_compra_na_publicacao.sql").read_text())
    con.execute("DELETE FROM schema_version WHERE versao >= 29")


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
        "SELECT indisvalid AS ok FROM pg_index WHERE indexrelid = 'idx_publicacao_palavras_do_objeto'::regclass"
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


# A tabela das palavras guardadas para a busca (migração 0029), o teto de candidatas, o tempo da busca inteira e a conta das formas.

def _linha_das_palavras(con, chave, fonte="pncp"):
    return con.execute("SELECT data, vetor::text AS vetor FROM palavras_da_publicacao WHERE fonte = %s AND chave_origem = %s",
                       (fonte, chave)).fetchone()


def _vetor_esperado(con, objeto):
    return con.execute("SELECT strip(to_tsvector('portuguese', normaliza_busca(%s)))::text AS v", (objeto,)).fetchone()["v"]


def test_os_gatilhos_da_0029_mantem_uma_linha_por_publicacao_com_o_vetor_so_na_que_a_busca_pode_devolver(con):
    from contato import publicacao
    _publicacao(con, "a", "Limpeza de piscinas municipais", data="2026-03-01")
    _publicacao(con, "b", "Limpeza de piscinas do estado", esfera="E")
    _publicacao(con, "c", "Limpeza de piscinas canceladas", cancelada=1)
    _publicacao(con, "d", "Contrato de piscinas do tribunal", fonte="tce_mg", esfera=None, uf=None)
    assert _linha_das_palavras(con, "a") == ("2026-03-01T10:00:00-03:00", _vetor_esperado(con, "Limpeza de piscinas municipais"))
    assert _linha_das_palavras(con, "a")["vetor"] == "'limpez' 'municipal' 'piscin'"   # sem as posições (strip)
    assert _linha_das_palavras(con, "b") == (None, None) and _linha_das_palavras(con, "c") == (None, None)
    assert _linha_das_palavras(con, "d", fonte="tce_mg")["vetor"] == _vetor_esperado(con, "Contrato de piscinas do tribunal")
    con.execute("UPDATE publicacao SET objeto = 'Reforma de praças' WHERE chave_origem = 'a'")
    assert _linha_das_palavras(con, "a")["vetor"] == _vetor_esperado(con, "Reforma de praças")
    con.execute("UPDATE publicacao SET cancelada = 1 WHERE chave_origem = 'a'")
    assert _linha_das_palavras(con, "a") == (None, None)
    con.execute("UPDATE publicacao SET cancelada = 0, esfera = 'F' WHERE chave_origem IN ('a', 'b')")
    assert _linha_das_palavras(con, "b")["vetor"] == _vetor_esperado(con, "Limpeza de piscinas do estado")
    con.execute("UPDATE publicacao SET publicada_em = NULL, assinada_em = '2025-05-05' WHERE chave_origem = 'a'")
    assert _linha_das_palavras(con, "a")["data"] == "2025-05-05"
    con.execute("UPDATE publicacao SET chave_origem = 'a2' WHERE chave_origem = 'a'")
    assert _linha_das_palavras(con, "a") is None and _linha_das_palavras(con, "a2")["vetor"] == _vetor_esperado(con, "Reforma de praças")
    con.execute("DELETE FROM publicacao WHERE chave_origem = 'a2'")
    assert _linha_das_palavras(con, "a2") is None
    # O reenvio do dia com os mesmos valores passa pelo ON CONFLICT DO UPDATE da carga, mas o WHEN do gatilho não chama a função: a linha
    # das palavras continua a mesma versão (o xmin não muda).
    linha = con.execute(f"SELECT {', '.join(publicacao.CAMPOS)} FROM publicacao WHERE chave_origem = 'b'").fetchone()
    item = {c: (float(linha[c]) if c in publicacao.CAMPOS_VALOR and linha[c] is not None else linha[c]) for c in publicacao.CAMPOS}
    versao = con.execute("SELECT xmin::text AS x FROM palavras_da_publicacao WHERE chave_origem = 'b'").fetchone()["x"]
    publicacao.gravar_com_marca(con, [item], marcar=False)
    assert con.execute("SELECT xmin::text AS x FROM palavras_da_publicacao WHERE chave_origem = 'b'").fetchone()["x"] == versao
    publicacao.gravar_com_marca(con, [{**item, "objeto": "Limpeza de piscinas e chafarizes"}], marcar=False)
    assert _linha_das_palavras(con, "b")["vetor"] == _vetor_esperado(con, "Limpeza de piscinas e chafarizes")
    assert con.execute("SELECT count(*) AS n FROM palavras_da_publicacao").fetchone()["n"] == \
        con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"] == 3
    con.execute("TRUNCATE publicacao CASCADE")
    assert con.execute("SELECT count(*) AS n FROM palavras_da_publicacao").fetchone()["n"] == 0


def test_o_preenchimento_da_0029_grava_na_ordem_da_data_e_a_rodada_que_caiu_retoma_sem_desfazer_o_gatilho(banco_url, tmp_path):
    import shutil
    pasta = tmp_path / "ate_a_28"
    pasta.mkdir()
    for arquivo in db.PASTA_MIGRACOES.glob("*.sql"):
        if int(arquivo.name[:4]) <= 28:
            shutil.copy(arquivo, pasta / arquivo.name)
    con = db.conectar("venda", banco_url, pasta_migracoes=pasta)
    sorteio = random.Random(29)
    dias = [f"20{sorteio.randint(22, 26)}-{sorteio.randint(1, 12):02d}-{sorteio.randint(1, 28):02d}" for _ in range(300)]
    for n, dia in enumerate(dias):
        _publicacao(con, f"k{n:03d}", f"Aquisição de pneus lote {n % 7} e câmaras", data=dia, esfera="ME"[n % 2], cancelada=int(n % 11 == 0))
    assert db.migrar(con, db.PASTA_MIGRACOES) == [29, 30, 31, 32, 33, 34, 35, 36, 37, 38]
    assert con.execute("SELECT obj_description('palavras_da_publicacao'::regclass, 'pg_class') AS c").fetchone()["c"] == \
        parecida.PALAVRAS_PRONTAS
    assert con.execute("SELECT to_regclass('palavras_da_publicacao_ordenada') AS r").fetchone()["r"] is None
    na_ordem_do_disco = [linha["data"] for linha in con.execute(
        "SELECT data FROM palavras_da_publicacao WHERE data IS NOT NULL ORDER BY ctid").fetchall()]
    assert na_ordem_do_disco == sorted(na_ordem_do_disco) and len(na_ordem_do_disco) == sum(
        1 for n in range(300) if n % 2 == 0 and n % 11 != 0)
    diferentes = ("SELECT count(*) AS n FROM publicacao p LEFT JOIN palavras_da_publicacao s USING (fonte, chave_origem) "
                  "WHERE s.fonte IS NULL OR s.vetor IS DISTINCT FROM CASE WHEN p.cancelada = 0 AND p.esfera IN ('M', 'F') "
                  "THEN strip(to_tsvector('portuguese', normaliza_busca(p.objeto))) END")
    assert con.execute(diferentes).fetchone()["n"] == 0
    # A rodada que caiu no meio do passo 2: a cópia de trabalho existe, o comentário ainda não, metade das linhas falta, e uma linha foi
    # refeita pelo gatilho depois da cópia (o objeto mudou). A rodada seguinte completa pela cópia e fica com a versão do gatilho.
    con.execute("COMMENT ON TABLE palavras_da_publicacao IS NULL")
    con.execute("CREATE TABLE palavras_da_publicacao_ordenada AS SELECT fonte, chave_origem, data, vetor FROM palavras_da_publicacao "
                "ORDER BY data NULLS FIRST, fonte, chave_origem")
    con.execute("DELETE FROM palavras_da_publicacao WHERE chave_origem > 'k150'")
    con.execute("UPDATE publicacao SET objeto = 'Recapagem de pneus' WHERE chave_origem = 'k002'")
    _desfaz_as_versoes_29_a_31(con)
    assert db.migrar(con, db.PASTA_MIGRACOES) == [29, 30, 31, 32, 33, 34, 35, 36, 37, 38]
    assert con.execute(diferentes).fetchone()["n"] == 0
    assert _linha_das_palavras(con, "k002")["vetor"] == _vetor_esperado(con, "Recapagem de pneus")
    assert con.execute("SELECT to_regclass('palavras_da_publicacao_ordenada') AS r").fetchone()["r"] is None
    # Terminado, rodar de novo não refaz o preenchimento: a cópia de trabalho nasce vazia e some.
    _desfaz_as_versoes_29_a_31(con)
    con.execute("DELETE FROM palavras_da_publicacao WHERE chave_origem = 'k004'")
    assert db.migrar(con, db.PASTA_MIGRACOES) == [29, 30, 31, 32, 33, 34, 35, 36, 37, 38]
    assert _linha_das_palavras(con, "k004") is None
    con.close()


def test_o_teto_de_candidatas_le_as_mais_novas_e_marca_a_busca_cortada(con, monkeypatch):
    for n in range(12):
        _publicacao(con, f"{n:014d}-1-{n:06d}/2026", "Limpeza e manutenção de piscina", data=f"2026-{n + 1:02d}-01")
    con.execute("ANALYZE publicacao")
    monkeypatch.setattr(parecida, "MAXIMO_DE_CANDIDATAS", 5)
    r = parecida.buscar(con, objeto="limpeza de piscina", limite=20)
    assert r["candidatas_cortadas"] is True and r["candidatas_lidas"] == 5
    assert sorted(c["data"] for c in r["compras"]) == [f"2026-{m:02d}-01" for m in range(8, 13)]   # as 5 mais novas
    monkeypatch.setattr(parecida, "MAXIMO_DE_CANDIDATAS", 12)
    r = parecida.buscar(con, objeto="limpeza de piscina", limite=20)
    assert r["candidatas_cortadas"] is False and r["candidatas_lidas"] == 12 and len(r["compras"]) == 12


def test_a_consulta_que_passa_do_tempo_vira_busca_muito_longa_e_a_conexao_continua_boa(con, monkeypatch):
    _publicacao(con, "11111111000111-1-000001/2026", "Limpeza e manutenção de piscina")
    monkeypatch.setattr(parecida, "TEMPO_MAXIMO_DA_CONSULTA_MS", 100)
    padrao = con.execute("SHOW statement_timeout").fetchone()[0]
    with pytest.raises(parecida.BuscaMuitoLonga):
        with parecida._so_pelo_indice(con):
            con.execute("SELECT pg_sleep(2)")
    assert con.execute("SELECT 1 AS um").fetchone()["um"] == 1
    assert con.execute("SHOW statement_timeout").fetchone()[0] == padrao   # o SET LOCAL morreu com a transação
    monkeypatch.setattr(parecida, "TEMPO_MAXIMO_DA_CONSULTA_MS", 8000)
    assert len(parecida.buscar(con, objeto="limpeza de piscina")["compras"]) == 1


def test_o_tempo_vale_para_a_busca_inteira_e_nao_para_cada_consulta(con, monkeypatch):
    """A contagem das palavras raras e a leitura das candidatas dividem os mesmos TEMPO_MAXIMO_DA_CONSULTA_MS: o que a primeira gastou
    falta para a segunda, e a soma não passa do teto (antes cada bloco tinha 8 s, e a busca podia chegar a 16 s)."""
    import time
    _publicacao(con, "11111111000111-1-000001/2026", "Limpeza e manutenção de piscina")
    monkeypatch.setattr(parecida, "TEMPO_MAXIMO_DA_CONSULTA_MS", 300)
    original = parecida._frequencias

    def demorada(*args, **kwargs):
        resposta = original(*args, **kwargs)
        time.sleep(0.35)
        return resposta

    monkeypatch.setattr(parecida, "_frequencias", demorada)
    with pytest.raises(parecida.BuscaMuitoLonga):
        parecida.buscar(con, objeto="limpeza de piscina")
    assert con.execute("SELECT 1 AS um").fetchone()["um"] == 1
    prazo = time.monotonic() + 0.2
    with parecida._so_pelo_indice(con, prazo):
        resta = int(con.execute("SHOW statement_timeout").fetchone()[0].removesuffix("ms"))
    assert 0 < resta <= 200


def test_o_usuario_restrito_le_a_raridade_das_palavras_pela_funcao_da_0031_e_nao_conta_nenhuma_palavra_comum(con, monkeypatch):
    """No ar a busca roda com o usuário restrito, e a pg_stats só mostra a estatística do índice da 0028 ao dono dele. Em 21/12/2026 o
    restrito lia zero linhas, contava cada palavra pela publicacao inteira e a busca caía no teto de 8 s. Pela função da 0031 ele lê as
    mesmas palavras e frações que o dono, e a palavra comum sai da estatística sem nenhuma contagem."""
    import uuid

    from psycopg import sql
    for n in range(300):
        _publicacao(con, f"{n:014d}-1-{n:06d}/2026", "Limpeza de piscina" if n % 3 == 0 else "Limpeza da praça")
    con.execute("ANALYZE publicacao")
    pedido = sorted(leitura.palavras_do_pedido(con, "limpeza de piscina e da praça"))
    n = con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"]
    do_dono = parecida._frequencias(con, pedido, n)
    assert do_dono == {"limpez": 300, "piscin": 100, "prac": 200}
    funcao = con.execute("SELECT prosecdef, proconfig FROM pg_proc WHERE proname = 'palavras_comuns_do_objeto' "
                         "AND pronamespace = current_schema()::regnamespace").fetchone()
    esquema = con.execute("SELECT current_schema() AS e").fetchone()["e"]
    assert funcao["prosecdef"] is True and funcao["proconfig"] == [f"search_path={esquema}, pg_temp"]
    restrito = f"t_restrito_{uuid.uuid4().hex[:12]}"
    con.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(restrito)))
    try:
        con.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(restrito)))
        con.execute(sql.SQL("GRANT SELECT ON publicacao TO {}").format(sql.Identifier(restrito)))
        con.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(restrito)))
        try:
            # A armadilha: a leitura direta, a de antes, não acha a estatística do índice.
            assert con.execute("SELECT count(*) AS n FROM pg_stats WHERE schemaname = current_schema() "
                               "AND tablename = 'idx_publicacao_palavras_do_objeto'").fetchone()["n"] == 0

            def sem_contagem(*args, **kwargs):
                raise AssertionError("o restrito contou palavra que a estatística já tinha")

            monkeypatch.setattr(parecida, "_so_pelo_indice", sem_contagem)
            assert parecida._frequencias(con, pedido, n) == do_dono
        finally:
            con.execute("RESET ROLE")
    finally:
        con.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(restrito)))
        con.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(restrito)))


def test_a_volta_da_0031_tira_a_funcao_e_deixa_o_resto(con):
    volta = next((db.PASTA_MIGRACOES / "volta").glob("0031_*.sql"))
    con.execute(volta.read_text(encoding="utf-8"))
    assert con.execute("SELECT to_regprocedure('palavras_comuns_do_objeto()') AS f").fetchone()["f"] is None
    assert con.execute("SELECT to_regclass('idx_publicacao_palavras_do_objeto') AS r").fetchone()["r"] is not None


def test_a_passada_unica_das_formas_da_o_mesmo_que_as_seis_expressoes_uma_a_uma():
    sorteio = random.Random(1220)
    pedacos = ["pregões", "hospitais", "papéis", "armazéns", "relatórios", "ônibus", "lápis", "países", "AÇÚCAR", "Ñandu", "İzmir",
               "pães", "mães", "anéis", "jornais", "fuzis", "500g", "lote12", "a1b", "nº", "1ª", "ar-condicionado", "www.site.gov.br",
               "e-mail", "cidadãos", "flores", "cores", "mares", "gás", "mês", "x", "de", "\u00a0", "_", "o\u0301nibus", "ºC", "µg"]
    textos = ["", "AQUISIÇÃO DE ÔNIBUS, PREGÕES E HOSPITAIS MUNICIPAIS (LOTE 12)", "Ar-condicionado em www.prefeitura.mg.gov.br"]
    textos += [" ".join(sorteio.choices(pedacos, k=sorteio.randint(1, 12))) for _ in range(3000)]
    textos += ["".join(sorteio.choices([*pedacos, " ", ",", "-", "/"], k=sorteio.randint(1, 20))) for _ in range(3000)]
    assert parecida._formas_de_varios(textos) == [parecida.formas_do_objeto_uma_a_uma(t) for t in textos]


def test_os_pedacos_da_consulta_pedem_o_mesmo_que_os_conjuntos(con):
    """Linha que tem algum conjunto inteiro satisfaz algum pedaço, e o contrário também: os pedaços são a mesma condição reescrita."""
    sorteio = random.Random(31)
    vocabulario = [f"w{i}" for i in range(12)]
    linhas = [sorteio.sample(vocabulario, sorteio.randint(1, 8)) for _ in range(150)]
    for _ in range(40):
        conjuntos = [sorteio.sample(vocabulario, sorteio.randint(1, 4)) for _ in range(sorteio.randint(1, 8))]
        df = {p: sorteio.randint(1, 1000) for p in vocabulario}
        pedacos = parecida._pedacos_da_consulta(conjuntos, [], df)
        dnf = " | ".join("(" + " & ".join(c) + ")" for c in conjuntos)
        conferidas = con.execute(
            "SELECT bool_and((v @@ %s::tsquery) = (SELECT bool_or(v @@ q::tsquery) FROM unnest(%s::text[]) AS q)) AS ok "
            "FROM (SELECT array_to_tsvector(string_to_array(x, ' ')) AS v FROM unnest(%s::text[]) AS x) AS t",
            (dnf, pedacos, [" ".join(linha) for linha in linhas])).fetchone()
        assert conferidas["ok"] is True, (conjuntos, pedacos)


def test_as_voltas_da_0029_e_da_0028_tiram_o_que_as_duas_criaram(con):
    for numero in ("0029", "0028"):
        volta = next((db.PASTA_MIGRACOES / "volta").glob(f"{numero}_*.sql"))
        con.execute(volta.read_text(encoding="utf-8"))
    assert con.execute("SELECT count(*) AS n FROM pg_trigger WHERE tgrelid = 'publicacao'::regclass AND tgname LIKE 'palavras%%'"
                       ).fetchone()["n"] == 0
    assert "palavras_da_publicacao" not in db.tabelas(con)
    assert con.execute("SELECT to_regclass('idx_publicacao_palavras_do_objeto') AS r").fetchone()["r"] is None
    assert con.execute("SELECT count(*) AS n FROM pg_proc WHERE proname IN ('guarda_palavras_da_publicacao', 'normaliza_busca', 'dobra_texto') "
                       "AND pronamespace = current_schema()::regnamespace").fetchone()["n"] == 0
    _publicacao(con, "a", "Limpeza de piscinas")   # a publicacao segue gravando sem os gatilhos
    assert con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"] == 1


def _ate_a(pasta, ultima):
    import shutil
    pasta.mkdir()
    for arquivo in db.PASTA_MIGRACOES.glob("*.sql"):
        if int(arquivo.name[:4]) <= ultima:
            shutil.copy(arquivo, pasta / arquivo.name)
    return pasta


def test_a_0029_confere_a_cobertura_e_para_sem_gravar_a_versao_quando_a_copia_de_trabalho_esvaziou(banco_url, tmp_path):
    """O banco que reinicia entre duas rodadas esvaziava a cópia de trabalho sem diário (UNLOGGED), e a rodada seguinte gravava o
    comentário e a versão 29 com a tabela das palavras sem as linhas antigas. Agora a cópia tem diário, e a migração confere que toda
    linha da publicacao tem a sua linha na tabela das palavras antes do comentário. Faltando, ela para com o número das que faltam, sem
    a versão e sem o sinal da busca, e apaga a cópia, para a rodada seguinte refazer tudo."""
    import psycopg
    con = db.conectar("venda", banco_url, pasta_migracoes=_ate_a(tmp_path / "ate_a_28", 28))
    for n in range(200):
        _publicacao(con, f"k{n:03d}", f"Aquisição de pneus lote {n % 7}", data=f"2025-{n % 12 + 1:02d}-{n % 28 + 1:02d}")
    assert db.migrar(con, db.PASTA_MIGRACOES) == [29, 30, 31, 32, 33, 34, 35, 36, 37, 38]
    assert parecida._palavras_guardadas_prontas(con) is True
    assert "CREATE UNLOGGED" not in (db.PASTA_MIGRACOES / "0029_palavras_da_publicacao_guardadas_para_a_busca.sql").read_text()
    # A rodada que caiu depois do passo 1, e o banco reiniciou: a cópia existe e está vazia, a tabela das palavras tem só metade das
    # linhas antigas, e nem o comentário nem a versão foram gravados.
    con.execute("COMMENT ON TABLE palavras_da_publicacao IS NULL")
    con.execute("DELETE FROM palavras_da_publicacao WHERE chave_origem >= 'k100'")
    con.execute("CREATE TABLE palavras_da_publicacao_ordenada AS SELECT fonte, chave_origem, data, vetor FROM palavras_da_publicacao WHERE false")
    _desfaz_as_versoes_29_a_31(con)
    with pytest.raises(psycopg.errors.RaiseException, match="faltam 100 linhas da publicacao"):
        db.migrar(con, db.PASTA_MIGRACOES)
    assert db.versao_atual(con) == 28
    assert con.execute("SELECT obj_description('palavras_da_publicacao'::regclass, 'pg_class') AS c").fetchone()["c"] is None
    assert con.execute("SELECT to_regclass('palavras_da_publicacao_ordenada') AS r").fetchone()["r"] is None
    assert parecida._palavras_guardadas_prontas(con) is False
    # A rodada seguinte refaz a cópia e completa a tabela.
    assert db.migrar(con, db.PASTA_MIGRACOES) == [29, 30, 31, 32, 33, 34, 35, 36, 37, 38]
    faltam = con.execute("SELECT count(*) AS n FROM publicacao p LEFT JOIN palavras_da_publicacao s USING (fonte, chave_origem) "
                         "WHERE s.fonte IS NULL").fetchone()["n"]
    assert faltam == 0 and parecida._palavras_guardadas_prontas(con) is True
    con.close()


def test_sem_o_sinal_da_0029_a_busca_le_a_publicacao_pelo_indice_da_0028_com_o_mesmo_resultado(con):
    objetos = ["Limpeza e manutenção de piscina", "Manutenção de piscina pública", "Limpeza de caixa d'água",
               "Aquisição de cloro para piscina", "Serviço de limpeza urbana", "Reforma da piscina municipal"]
    for n in range(36):
        _publicacao(con, f"{n:014d}-1-{n:06d}/2026", objetos[n % 6] + f" lote {n}", data=f"2025-{n % 12 + 1:02d}-{n % 27 + 1:02d}",
                    esfera="MF"[n % 2])
    con.execute("ANALYZE publicacao")
    sem_tempo = lambda r: {k: v for k, v in r.items() if k not in ("tempos_ms", "palavras_guardadas")}  # noqa: E731
    nova = parecida.buscar(con, objeto="limpeza e manutenção de piscina", limite=20)
    assert nova["palavras_guardadas"] is True and len(nova["compras"]) >= 6
    # O preenchimento terminou, mas os índices ainda não (o comentário do meio da migração): o caminho de antes.
    con.execute("COMMENT ON TABLE palavras_da_publicacao IS 'preenchida e conferida pela migração 0029'")
    antiga = parecida.buscar(con, objeto="limpeza e manutenção de piscina", limite=20)
    assert antiga["palavras_guardadas"] is False and sem_tempo(antiga) == sem_tempo(nova)
    # A tabela pela metade, sem o comentário: a busca não lê dela, e o resultado continua inteiro.
    con.execute("COMMENT ON TABLE palavras_da_publicacao IS NULL")
    con.execute("DELETE FROM palavras_da_publicacao WHERE chave_origem LIKE '%1/2026'")
    pela_metade = parecida.buscar(con, objeto="limpeza e manutenção de piscina", limite=20)
    assert pela_metade["palavras_guardadas"] is False and sem_tempo(pela_metade) == sem_tempo(nova)
    # Sem a tabela (antes da 0029, ou depois da volta dela): o mesmo caminho de antes.
    con.execute("DROP TABLE palavras_da_publicacao CASCADE")
    assert parecida._palavras_guardadas_prontas(con) is False
    sem_tabela = parecida.buscar(con, objeto="limpeza e manutenção de piscina", limite=20)
    assert sem_tabela["palavras_guardadas"] is False and sem_tempo(sem_tabela) == sem_tempo(nova)


def test_o_preenchimento_da_0029_aguenta_gravacao_ao_mesmo_tempo_sem_impasse(banco_url, tmp_path):
    """O cenário em que a conferência derrubou a migração: transações que refazem 40 linhas antigas cada uma, sorteadas na tabela
    inteira e em ordem qualquer, durante o preenchimento. Sem a trava por lote, a migração caía com DeadlockDetected e a gravação perdia
    transações. Com ela, nenhuma das duas cai, e a tabela sai igual à conta refeita."""
    import threading

    import psycopg
    con = db.conectar("venda", banco_url, pasta_migracoes=_ate_a(tmp_path / "ate_a_28", 28))
    _publicacao(con, "modelo", "Aquisição de pneus e câmaras de ar")
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, valor_final, "
        "cancelada, publicada_em, chave_compra, situacao, lido_em, atualizado_em) "
        "SELECT fonte, 'k' || lpad(g::text, 6, '0'), etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto || ' lote ' || (g % 97), "
        "valor_estimado, valor_final, cancelada, to_char(date '2022-01-01' + (g % 1700), 'YYYY-MM-DD') || 'T10:00:00-03:00', "
        "chave_compra, situacao, lido_em, atualizado_em FROM publicacao, generate_series(1, 120000) g WHERE chave_origem = 'modelo'")
    con.execute("ANALYZE publicacao")
    chaves = [linha["chave_origem"] for linha in con.execute(
        "SELECT chave_origem FROM publicacao WHERE chave_origem <> 'modelo' ORDER BY publicada_em, chave_origem").fetchall()]
    parar, contas = threading.Event(), {"feitas": 0, "impasses": 0, "outros": []}

    def grava():
        gravador = db.conectar("venda", banco_url, migrar_ao_abrir=False)
        sorteio = random.Random(40)
        while not parar.is_set():
            try:
                gravador.execute("BEGIN")
                for chave in sorteio.sample(chaves, 40):
                    gravador.execute("UPDATE publicacao SET objeto = objeto || ' x' WHERE fonte = 'pncp' AND chave_origem = %s", (chave,))
                gravador.execute("COMMIT")
                contas["feitas"] += 1
            except psycopg.errors.DeadlockDetected:
                gravador.execute("ROLLBACK")
                contas["impasses"] += 1
            except Exception as erro:  # noqa: BLE001
                contas["outros"].append(repr(erro))
                break
        gravador.close()

    gravadores = [threading.Thread(target=grava) for _ in range(2)]
    for gravador in gravadores:
        gravador.start()
    try:
        assert db.migrar(con, db.PASTA_MIGRACOES) == [29, 30, 31, 32, 33, 34, 35, 36, 37, 38]
    finally:
        parar.set()
        for gravador in gravadores:
            gravador.join(timeout=30)
    assert contas["outros"] == [] and contas["impasses"] == 0 and contas["feitas"] >= 10
    diferentes = ("SELECT count(*) AS n FROM publicacao p LEFT JOIN palavras_da_publicacao s USING (fonte, chave_origem) "
                  "WHERE s.fonte IS NULL OR s.vetor IS DISTINCT FROM CASE WHEN p.cancelada = 0 AND p.esfera IN ('M', 'F') "
                  "THEN strip(to_tsvector('portuguese', normaliza_busca(p.objeto))) END")
    assert con.execute(diferentes).fetchone()["n"] == 0
    assert parecida._palavras_guardadas_prontas(con) is True
    con.close()



def test_o_registro_pedido_e_o_unico_que_sai_e_a_compra_traz_a_modalidade(con):
    _publicacao(con, "01165729000180-1-000397/2026", "chafariz de granito para a praca")
    con.execute("UPDATE publicacao SET modalidade = 6, registro_preco = 1")
    _publicacao(con, "01165729000180-2-000010/2026", "chafariz de granito para a praca", etapa="contrato", chave_compra="01165729000180-1-000397/2026")
    _publicacao(con, "01165729000180-2-000011/2026", "chafariz de granito para a praca", etapa="contrato", chave_compra="01165729000180-1-000398/2026")

    def achadas(**mais):
        return [(c["chave_origem"][15:], c["modalidade"], c["registro_preco"]) for c in parecida.buscar(con, objeto="chafariz de granito", **mais)["compras"]]
    assert achadas(registro="compra") == [("1-000397/2026", 6, 1)]
    assert sorted(achadas(registro="contrato")) == [("2-000010/2026", None, None), ("2-000011/2026", None, None)]
    assert len(achadas()) == 2
    with pytest.raises(parecida.EntradaInvalida, match="registro"):
        achadas(registro="ata")
