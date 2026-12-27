"""A busca geral responde em menos de 3 segundos (26/12/2026, migração 0052): o trabalho dela não cresce com o que o banco guarda.

No ar, 6 de 16 buscas passaram de 3 s, e "Secretaria de Saúde" levou até 11. Cada busca refazia as palavras de cada título e lia do disco a lista de palavras
de cada documento achado. Tempo de teste varia com a máquina, e por isso aqui se conta o trabalho: quantas vezes o banco refaz as palavras de um texto e
quantas páginas do disco ele abre, com um tanto de linhas e com o dobro. O último teste confere que ela acha o mesmo que a conta feita linha por linha."""
from __future__ import annotations

import random

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto as busca
from contato import db, documentos_da_compra
from contato.lambdas import compras_banco

ORGAO = "00000000000191"
SAUDE, EDUCACAO = "Secretaria Municipal de Saúde", "Secretaria Municipal de Educação"
AGORA = "2026-12-26T10:00:00-03:00"
OBJETOS = ("Aquisição de medicamentos da atenção básica", "Contratação de transporte escolar", "Locação de imóvel para o CAPS", "Reforma do HOSPITAL Municipal",
           "Serviço de manutenção dos ônibus escolares", "Registro de preços de oxigênio medicinal", "Compra de pneus e câmaras de ar", "Cañón e ŠKODA: peça 100% original_A")
FORNECEDORES = ("LS Distribuidora Ltda", "Farmácia São João & Cia", "Construtora Ápice S/A", None)


def _cpf(numero):
    """O número inventado escrito como CPF. O repositório não aceita um escrito à mão."""
    return f"{numero[:3]}.{numero[3:6]}.{numero[6:9]}-{numero[9:]}"


def _compra(con, n, objeto, unidade, numero=None):
    con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, unidade, ano_da_compra, numero_da_compra, processo, objeto, publicada_em, lido_em, atualizado_em) "
                "VALUES (%s, %s, %s, 2026, %s, %s, %s, %s, %s, %s)",
                (f"{ORGAO}-1-{n:06d}/2026", ORGAO, unidade, numero or str(n), f"PAC {n}/2026", objeto, f"2026-06-{n % 28 + 1:02d}", AGORA, AGORA))


def _contrato(con, n, objeto, secretaria, fornecedor, cnpj="11222333000181"):
    con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, fornecedor_cnpj, fornecedor, assinada_em, copiado_em, atualizado_em) "
                "VALUES ('tce_mg', %s, %s, %s, %s, %s, %s, %s, %s, %s)", (f"CT-{n}/2026", ORGAO, secretaria, objeto, cnpj, fornecedor, f"2026-05-{n % 28 + 1:02d}", AGORA, AGORA))
    con.execute("INSERT INTO copia_do_contrato_do_cliente (fonte, chave_origem, contrato_fonte, contrato_chave, link, copiado_em, atualizado_em) "
                "VALUES ('tce_mg', %s, 'tce_mg', %s, %s, %s, %s)", (f"CT-{n}/2026", f"CT-{n}/2026", f"https://tribunal.invalid/{n}", AGORA, AGORA))


def _item(con, n, descricao, nome_lido):
    con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, categoria, classe_nome, valor_total, lido_em) "
                "VALUES ('PCA-TESTE/2026', %s, %s, 2026, %s, 'Serviço', 'LOCAÇÕES E REPAROS', %s, %s)", (n, ORGAO, descricao, n * 10, AGORA))
    con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                "VALUES ('PCA-TESTE/2026', %s, (SELECT id FROM secretaria WHERE nome = %s), %s, %s, %s, %s)",
                (n, nome_lido, nome_lido, "pdf" if nome_lido else "nenhuma", "pdf_unico" if nome_lido else "nao_casou", AGORA))


def _linhas(con, de, ate):
    """De `de` até `ate`, uma compra, um contrato e um item do plano por número."""
    with db.escrever(con):
        for n in range(de, ate):
            objeto, unidade = OBJETOS[n % len(OBJETOS)], (SAUDE, EDUCACAO)[n % 2]
            _compra(con, n, f"{objeto} {n}", unidade)
            _contrato(con, n, f"{objeto} {n}", unidade, FORNECEDORES[n % len(FORNECEDORES)])
            _item(con, n, objeto, unidade if n % 3 else None)


def _documentos(con, de, ate, comum="hospitalar"):
    """Um documento por compra, com umas 2.500 palavras só dele e a palavra `comum`: a lista de palavras de cada um passa de uma página do disco."""
    for n in range(de, ate):
        sorteio = random.Random(n)
        proprias = ["".join(sorteio.choices("abcdefghilmnoprstuvz", k=9)) for _ in range(2500)]
        with db.escrever(con):
            documentos_da_compra.gravar(con, chave_compra=f"{ORGAO}-1-{n:06d}/2026", atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
                {"sequencial_documento": 1, "tipo_id": 2, "tipo_nome": "Edital", "titulo": f"Edital {n}.pdf", "situacao": "nao_citou"}])
            texto = f"Objeto: material {comum} para o município de Contagem. " * (1 + n % 3) + " ".join(proprias)
            con.execute("INSERT INTO texto_do_documento_da_compra (chave_compra, sequencial_documento, texto, caracteres, gravado_em) VALUES (%s, 1, %s, %s, %s)",
                        (f"{ORGAO}-1-{n:06d}/2026", texto, len(texto), AGORA))


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 40)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria", secretaria="saude", senha_clara="s" * 40)
    conexao.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                    "VALUES ('PCA-TESTE/2026', %s, 2026, 1, 0, %s, %s)", (ORGAO, AGORA, AGORA))
    yield conexao
    conexao.close()


def _buscar(con, termo, email="central@teste.invalid"):
    return busca.buscar(con, con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"], termo, limite=25)


def _total(resposta, tipo):
    return next(g["total"] for g in resposta["grupos"] if g["tipo"] == tipo)


# ------------------------------------------------------------------------------------------------------------------------- o processador

def test_com_o_dobro_das_linhas_a_busca_refaz_as_palavras_o_mesmo_numero_de_vezes(con):
    """A função que põe um texto no singular é a conta mais cara da busca. No lugar dela entra uma igual, que conta quantas vezes foi chamada."""
    corpo = con.execute("SELECT prosrc FROM pg_proc WHERE proname = 'normaliza_busca' AND pronamespace = current_schema()::regnamespace").fetchone()["prosrc"]
    con.execute("CREATE SEQUENCE vezes")
    con.execute("CREATE OR REPLACE FUNCTION normaliza_busca(t TEXT) RETURNS TEXT LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS "
                f"$c$ BEGIN PERFORM nextval('vezes'); RETURN ({corpo.strip().rstrip(';')}); END $c$")

    def vezes(termo):
        antes = con.execute("SELECT nextval('vezes') AS n").fetchone()["n"]
        assert _total(_buscar(con, termo), "contrato")
        return con.execute("SELECT nextval('vezes') AS n").fetchone()["n"] - antes

    _linhas(con, 1, 41)
    com_40 = {t: vezes(t) for t in ("transporte escolar", "Secretaria de Saúde", "medicametos")}
    _linhas(con, 41, 81)
    assert {t: vezes(t) for t in com_40} == com_40 and max(com_40.values()) < 40


# ------------------------------------------------------------------------------------------------------------------------------ o disco

def _paginas_abertas(con, termo):
    """Quantas páginas a busca abriu do lugar onde ficam o texto e as duas listas inteiras de palavras de cada documento."""
    def conta():
        con.execute("SELECT pg_stat_force_next_flush()")
        con.execute("SELECT pg_stat_clear_snapshot()")
        return con.execute("SELECT toast_blks_read + toast_blks_hit AS n FROM pg_statio_user_tables WHERE relid = 'texto_do_documento_da_compra'::regclass").fetchone()["n"]
    antes = conta()
    resposta = _buscar(con, termo)
    return conta() - antes, _total(resposta, "documento")


def test_com_o_dobro_dos_documentos_achados_a_busca_abre_as_mesmas_paginas(con):
    """A tela mostra 25 documentos, e só o texto deles é aberto. A nota dos outros sai dos baldes, e quem tem a palavra sai do índice."""
    # a limpeza automática do Postgres lê a tabela inteira, e a conta das páginas soma a leitura dela: em 27/12/2026 ela passou no meio, e deu 1.844 no lugar de 100
    con.execute("ALTER TABLE texto_do_documento_da_compra SET (autovacuum_enabled = false, toast.autovacuum_enabled = false)")
    _linhas(con, 1, 61)
    _documentos(con, 1, 31)
    con.execute("ANALYZE")
    com_30, total = _paginas_abertas(con, "hospitalar")
    assert total == 30
    _documentos(con, 31, 61)
    con.execute("ANALYZE")
    com_60, total = _paginas_abertas(con, "hospitalar")
    assert total == 60 and com_60 <= com_30 * 1.15, (com_30, com_60)


def test_o_indice_das_palavras_como_foram_escritas_nao_guarda_documento_na_fila(con):
    """A busca passou a perguntar a este índice, e a fila dele seria lida inteira a cada palavra (a mesma lição da migração 0050)."""
    opcoes = con.execute("SELECT reloptions FROM pg_class WHERE oid = 'texto_do_documento_da_compra_palavras'::regclass").fetchone()["reloptions"]
    assert opcoes == ["fastupdate=off"]


# ------------------------------------------------------------------------------------------------------------ o que fica guardado é o mesmo

def test_a_nota_pelos_baldes_e_a_da_lista_inteira(con):
    """A nota do documento é o ts_rank com a norma 1, que divide pelo tamanho dele. Repartir a lista não pode mudar nem a última casa."""
    _linhas(con, 1, 13)
    _documentos(con, 1, 13, comum="hospitalar da rede de saúde, com o hospital e a saúde do município")
    for palavras in ("hospitais", "hospital & saúde", "saúde & município & contagem", "hospital | saúde", "materiais & rede"):
        diferentes = con.execute(
            "SELECT count(*) AS n, count(*) FILTER (WHERE inteira IS DISTINCT FROM repartida) AS diferentes FROM (SELECT ts_rank(t.busca, q.q, 1) AS inteira, "
            "(SELECT (ts_rank(string_agg(b.palavras::text, ' ')::tsvector, q.q) / (ln((min(b.posicoes) + 1)::float8) / ln(2::float8)))::real "
            " FROM palavras_do_documento_por_balde b WHERE b.chave_compra = t.chave_compra AND b.sequencial_documento = t.sequencial_documento) AS repartida "
            "FROM texto_do_documento_da_compra t CROSS JOIN (SELECT to_tsquery('portuguese', normaliza_busca(%s)) AS q) q WHERE t.busca @@ q.q) x", (palavras,)).fetchone()
        assert diferentes["n"] == 12 and diferentes["diferentes"] == 0, palavras


def test_cada_documento_fica_repartido_inteiro_e_a_palavra_estranha_tambem(con):
    _linhas(con, 1, 2)
    _documentos(con, 1, 2, comum="d'água c:\\pasta\\x http://www.exemplo.invalid/a:1?b=2 e-mail")
    linha = con.execute("SELECT count(*) AS baldes, count(DISTINCT b.posicoes) AS tamanhos, string_agg(b.palavras::text, ' ')::tsvector = min(t.busca::text)::tsvector AS inteira "
                        "FROM palavras_do_documento_por_balde b JOIN texto_do_documento_da_compra t USING (chave_compra, sequencial_documento)").fetchone()
    assert (linha["baldes"], linha["tamanhos"], linha["inteira"]) == (128, 1, True)


def test_o_documento_relido_troca_os_baldes_e_o_apagado_leva_os_dele(con):
    _linhas(con, 1, 2)
    _documentos(con, 1, 2, comum="hospitalar")
    assert _total(_buscar(con, "hospitalar"), "documento") == 1
    con.execute("UPDATE texto_do_documento_da_compra SET texto = 'Objeto: gêneros da merenda. A merenda chega cedo.'")
    achado = next(g for g in _buscar(con, "merenda")["grupos"] if g["tipo"] == "documento")["itens"][0]
    assert achado["trecho"] == "Objeto: gêneros da merenda. A merenda chega cedo." and achado["destaque"] == [19, 26]
    assert _total(_buscar(con, "hospitalar"), "documento") == 0
    soma = con.execute("SELECT count(*) AS n, sum(length(palavras)) AS palavras, min(posicoes) AS posicoes FROM palavras_do_documento_por_balde").fetchone()
    assert (soma["n"], soma["palavras"], soma["posicoes"]) == (128, 5, 6)      # objet, gener, merend (duas vezes), cheg e ced
    con.execute("DELETE FROM texto_do_documento_da_compra")
    assert con.execute("SELECT count(*) AS n FROM palavras_do_documento_por_balde").fetchone()["n"] == 0


def test_os_textos_guardados_sao_os_que_a_busca_comparava(con):
    """A ordem dos campos da migração é a de CAMPOS, e a conta é a mesma de antes, também com letra de outra língua, sinal, campo vazio e nulo."""
    _linhas(con, 1, 25)
    con.execute("UPDATE compra_publicada_do_orgao SET unidade = NULL, processo = '' WHERE numero_da_compra = '3'")
    con.execute("UPDATE contrato_do_cliente SET objeto = NULL, secretaria = NULL WHERE chave_origem = 'CT-4/2026'")
    for tabela, campos in busca.CAMPOS.items():
        prontos = con.execute(f"SELECT cardinality(textos_da_busca) AS textos, cardinality(palavras_da_busca) AS palavras FROM {tabela}").fetchall()
        assert {l["textos"] for l in prontos} == {len(campos)}, tabela
        for n, campo in enumerate(campos, 1):
            palavras = f"palavras_da_busca[{n}] IS DISTINCT FROM to_tsvector('portuguese', normaliza_busca(COALESCE({campo}, '')))" if n <= prontos[0]["palavras"] else "FALSE"
            errados = con.execute(f"SELECT count(*) AS n FROM {tabela} WHERE textos_da_busca[{n}] IS DISTINCT FROM {busca._plano(campo)} OR {palavras}").fetchone()["n"]
            assert errados == 0, (tabela, campo)


def test_o_corte_do_indice_dos_parecidos_e_o_da_busca(con):
    _buscar(con, "transporte")
    assert float(con.execute("SHOW pg_trgm.word_similarity_threshold").fetchone()[0]) == busca.SEMELHANCA_DO_TITULO


# ---------------------------------------------------------------------------------------------------------------------- acha o mesmo, na mesma ordem

def _linha_por_linha(con, termo, tabela, texto_livre, outros, ordem):
    """Os acertos como a busca os achava antes da migração 0052: as três contas feitas em cada linha, no texto da fonte."""
    chao = busca._dobrar(termo)
    q = " & ".join(busca._tokens(chao)) or None
    exato = " OR ".join(f"{busca._plano(c)} LIKE %(p)s ESCAPE '\\'" for c in (*texto_livre, *outros))
    forma = " OR ".join(f"to_tsvector('portuguese', normaliza_busca(COALESCE({c}, ''))) @@ to_tsquery('portuguese', normaliza_busca(%(q)s))" for c in texto_livre)
    erro = " OR ".join(f"public.word_similarity(%(chao)s, {busca._plano(c)}) >= 0.6" for c in texto_livre)
    vale_o_erro = len(chao) >= busca.TAMANHO_MINIMO_DO_ERRO and not any(ch.isdigit() for ch in chao)
    return [(l["chave_origem"], busca.ACERTOS[l["nivel"]]) for l in con.execute(
        f"SELECT * FROM (SELECT *, CASE WHEN {exato} THEN 0 WHEN %(q)s::text IS NOT NULL AND ({forma}) THEN 1 WHEN %(vale)s AND ({erro}) THEN 2 END AS nivel FROM {tabela}) x "
        f"WHERE nivel IS NOT NULL ORDER BY nivel, {ordem} DESC NULLS LAST, chave_origem", {"p": busca._padrao(termo), "q": q, "chao": chao, "vale": vale_o_erro}).fetchall()]


@pytest.mark.parametrize("termo", ["transporte escolar", "Secretaria de Saúde", "ESCOLARES", "ônibus", "medicametos", "transprote escolar", "locaçao de imovel", "hospitais", "ls distribuidora",
                                   "farmacia são joao", "ar", "de", "100%", "original_a", "o_iginal", "\\\\", "cañón", "škoda", "peças", "distribuidora & cia", "educacão", "ápice"])
def test_acha_o_mesmo_que_a_conta_feita_linha_por_linha(con, termo):
    _linhas(con, 1, 25)
    _contrato(con, 90, "Aula de canto", SAUDE, f"MARIA DO TRANSPORTE {_cpf('11144477735')}", cnpj="11144477735")
    grupos = {g["tipo"]: g for g in _buscar(con, termo)["grupos"]}
    compras = _linha_por_linha(con, termo, "compra_publicada_do_orgao", ("objeto", "unidade"), ("numero_da_compra", "numero_da_compra || '/' || ano_da_compra::text", "processo", "chave_origem"), "publicada_em")
    numeros = {l["chave_origem"]: f"{l['numero_da_compra']}/2026" for l in con.execute("SELECT chave_origem, numero_da_compra FROM compra_publicada_do_orgao").fetchall()}
    assert [(i["numero"], i["acerto"]) for i in grupos["compra"]["itens"]] == [(numeros[k], a) for k, a in compras]
    contratos = _linha_por_linha(con, termo, "contrato_do_cliente", ("objeto", "fornecedor", "secretaria"), ("chave_origem",), "assinada_em")
    assert [(i["numero"], i["acerto"]) for i in grupos["contrato"]["itens"]] == contratos and all(i["link"] for i in grupos["contrato"]["itens"])


def test_o_nome_com_cpf_e_comparado_ja_limpo_e_a_secretaria_so_ve_o_dela(con):
    """O nome guardado é o da fonte, e a busca compara o que a tela mostra: quem digita o número da pessoa não acha o contrato."""
    _linhas(con, 1, 9)
    _contrato(con, 90, "Aula de canto", SAUDE, f"MARIA DO CARMO CANTORA {_cpf('11144477735')}", cnpj="11144477735")
    _contrato(con, 91, "Aula de dança", EDUCACAO, f"JOAO VIOLINO {_cpf('22255588846')}", cnpj="22255588846")
    achados = lambda termo, email: [i["fornecedor"] for i in next(g for g in _buscar(con, termo, email)["grupos"] if g["tipo"] == "contrato")["itens"]]  # noqa: E731
    assert achados("carmo cantora", "central@teste.invalid") == ["MARIA DO CARMO CANTORA"]
    assert achados("violinos", "central@teste.invalid") == ["JOAO VIOLINO"] and achados("violinos", "saude@teste.invalid") == []
    _contrato(con, 92, "Conserto de cadeiras", SAUDE, f"OFICINA DO BAIRRO {_cpf('33366699957')}")     # o número está só no nome
    assert achados("oficinas", "central@teste.invalid") == ["OFICINA DO BAIRRO"] and achados("bairro 333.666", "central@teste.invalid") == []
