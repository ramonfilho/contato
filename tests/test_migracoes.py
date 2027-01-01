"""Migrações e trava (roadmap 1.5): o esquema aplica do zero e só uma vez, dois processos escrevendo juntos
esperam a trava consultiva em vez de cair, e dois processos abrindo um banco novo ao mesmo tempo aplicam cada
migração uma vez só. Os processos são de verdade (subprocess), não threads, e desde 05/11/2026 (fase 1 do porte)
escrevem no mesmo esquema do Postgres de teste, pela URL que a fixture banco_url dá."""
import json
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from contato import comparacao_entre_fontes, db, tce_mg

ESCRITOR = r"""
import sys
from contato import db
instancia, url, prefixo, n = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
con = db.conectar(instancia, url)
for i in range(n):
    with db.escrever(con):
        con.execute(
            "INSERT INTO municipio (ibge, nome, uf) VALUES (%s, %s, 'MG')",
            (f"{prefixo}{i:06d}", f"cidade {prefixo} {i}"),
        )
con.close()
print("ok", prefixo, n)
"""



def _ate_a_27(aplicadas: list[int]) -> list[int]:
    """As migrações aplicadas até a 0027. Estes testes contam o que migrar aplica a partir de uma versão antiga, e as migrações novas (a 0028 em
    diante) não são o assunto deles: cada uma tem o seu teste."""
    return [numero for numero in aplicadas if numero <= 27]


TABELAS_DA_0028_EM_DIANTE = {"palavras_da_publicacao"}  # a 0029 tem o teste dela (tests/test_compra_parecida_na_captacao.py)


def _tabelas(con) -> list[str]:
    """As tabelas do esquema sem as das migrações novas, pelo mesmo motivo de _ate_a_27."""
    return [tabela for tabela in db.tabelas(con) if tabela not in TABELAS_DA_0028_EM_DIANTE]


def _escritores(url, linhas, quantos=2):
    """Lança `quantos` processos ao mesmo tempo, cada um gravando `linhas` municípios no mesmo banco."""
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", ESCRITOR, "venda", url, str(k), str(linhas)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for k in range(quantos)
    ]
    resultados = []
    for proc in procs:
        saida, erro = proc.communicate(timeout=300)
        resultados.append((proc.returncode, saida, erro))
    return resultados


def _conferir(url, resultados, esperado):
    for codigo, saida, erro in resultados:
        assert codigo == 0, erro
        assert "locked" not in erro.lower()
        assert "deadlock" not in erro.lower()
        assert saida.startswith("ok")
    con = db.conectar("venda", url)
    try:
        assert con.execute("SELECT COUNT(*) FROM municipio").fetchone()[0] == esperado
        total = len(db.listar_migracoes())
        assert db.versao_atual(con) == total
        assert con.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == total
        assert con.execute("SELECT COUNT(*) FROM meta WHERE chave = 'instancia'").fetchone()[0] == 1
    finally:
        con.close()


def test_dois_processos_escrevendo_juntos_nao_se_atropelam(banco_url):
    db.conectar("venda", banco_url).close()
    _conferir(banco_url, _escritores(banco_url, 300, quantos=2), 600)


def test_tres_processos_abrindo_um_banco_novo_ao_mesmo_tempo(banco_url):
    """A primeira rodada de todas: ninguém aplicou o esquema ainda, e a versão é relida sob a trava."""
    _conferir(banco_url, _escritores(banco_url, 60, quantos=3), 180)


def test_migracao_aplica_do_zero_e_so_uma_vez(banco_url):
    con = db.conectar("venda", banco_url)
    total = len(db.listar_migracoes())
    assert total >= 1
    assert db.versao_atual(con) == total
    assert _ate_a_27(db.migrar(con)) == []
    versoes = [linha[0] for linha in con.execute("SELECT versao FROM schema_version ORDER BY versao")]
    assert versoes == list(range(1, total + 1))
    assert not con.in_transaction
    con.close()


def test_declaracoes_separa_por_ponto_e_virgula_e_entende_funcao_e_texto():
    sql = (
        "-- cabecalho\n"
        "CREATE TABLE a (id INTEGER);  -- comentario no fim da linha; com ponto e virgula\n"
        "\n"
        "CREATE FUNCTION f() RETURNS TRIGGER LANGUAGE plpgsql AS $$\n"
        "BEGIN\n"
        "  RAISE EXCEPTION 'ponto;e;virgula no texto';\n"
        "END $$;\n"
        "-- fim\n"
    )
    itens = db.declaracoes(sql)
    assert len(itens) == 2
    assert "CREATE TABLE a" in itens[0]
    assert "CREATE FUNCTION f" in itens[1]
    assert itens[1].rstrip().endswith("END $$;")


def test_declaracoes_recusa_sql_sem_ponto_e_virgula_no_fim():
    with pytest.raises(db.MigracaoInvalida):
        db.declaracoes("CREATE TABLE sem_fim (id INTEGER)")
    assert db.declaracoes("-- so comentario\n\n") == []


def test_migracao_sem_ponto_e_virgula_no_fim_nao_entra(banco_url, tmp_path):
    pasta = tmp_path / "migrations"
    pasta.mkdir()
    (pasta / "0001_init.sql").write_text("CREATE TABLE a (id INTEGER)", encoding="utf-8")
    with pytest.raises(db.MigracaoInvalida):
        db.conectar("venda", banco_url, pasta_migracoes=pasta)


def _base(con):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        con.execute(
            "INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura')"
        )


def test_banco_do_zero_da_a_versao_9_e_pessoa_exige_um_lugar_so(banco_url):
    """O aceite da 2.5, no esquema revisto: pessoa sem lugar é recusada, e o lugar é o órgão, a cidade ou, desde a
    0002 (16/11/2026), o estado do candidato da eleição geral, um só. A 0003 (16/11/2026) cria a tabela compra, a
    0004 (16/11/2026) acrescenta a ação pausa_canal em bloqueio, a 0005 (17/11/2026) põe o produto em mensagem, e a
    0006 (08/12/2026) cria a tabela publicacao e o registro de leitura. A 0007 (08/12/2026) põe na publicacao as três
    colunas do contrato, e a 0008 (08/12/2026) cria a tabela publicacao_produto, a marca de produto. A 0009
    (09/12/2026) cria a conferência de prorrogação e os dois índices que a consulta da situação do órgão usa. A 0010
    (09/12/2026) copia para a publicacao as compras que só existem na tabela compra, e a 0011 (10/12/2026) apaga a
    tabela compra. A 0012 (11/12/2026) apaga as 10 tabelas vazias do envio, da venda e do Instagram, a 0014
    (11/12/2026) troca o nome de cinco tabelas, a 0015 (12/12/2026) põe em orgao a coluna da anotação "nome e
    registro da Receita discordam", a 0016 (12/12/2026) cria a tabela das cidades que compõem cada consórcio, a 0017
    (12/12/2026) põe o valor associacao_de_municipios na lista de orgao.tipo, a 0018 (12/12/2026) põe as duas fontes do
    Portal Nacional na lista de de_onde_veio dessa tabela, a 0019 (12/12/2026) cria a tabela dos contratos do Tribunal
    de Contas de Minas, a 0020 (12/12/2026) cria o índice dos contratos do Portal por órgão e assinatura, e a 0021
    (12/12/2026) cria a tabela classificacao_do_contrato_potencial, e a 0022 (13/12/2026) põe nela a versão do critério e a
    origem de cada resposta."""
    con = db.conectar("venda", banco_url)
    assert db.versao_atual(con) >= 27
    nomes = [linha[0] for linha in con.execute("SELECT nome FROM schema_version ORDER BY versao")]
    assert nomes[:27] == ["init", "pessoa_uf", "compra", "bloqueio_pausa_canal", "mensagem_produto", "publicacao",
                     "publicacao_contrato", "publicacao_produto", "situacao_do_orgao", "compra_para_publicacao", "apaga_compra",
                     "remove_tabelas_vazias", "conferencia_na_publicacao", "nomes_das_tabelas",
                     "nome_e_registro_da_receita_discordam", "cidades_que_compoem_cada_consorcio", "associacao_de_municipios",
                     "cidades_do_consorcio_pelo_portal", "contrato_do_tribunal_de_contas_de_minas",
                     "indice_dos_contratos_do_portal_por_orgao", "classificacao_do_contrato_potencial",
                     "versao_do_criterio_e_origem_da_classificacao",
                     "comparacao_do_contrato_com_outra_fonte", "termo_do_contrato",
                     "colunas_que_so_uma_fonte_publica", "indice_dos_contratos_por_cidade_e_fornecedor",
                     "unidade_do_contrato_do_tribunal"]
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (cnpj_orgao, nome, papel_publico, fonte) VALUES ('11111111000111', 'Ana', 'secretario', 'dom_amm')")
        con.execute("INSERT INTO pessoa (ibge, nome, papel_publico, fonte) VALUES ('3106200', 'Bento', 'nao_eleito', 'tse_2024')")
        con.execute("INSERT INTO pessoa (uf, nome, papel_publico, fonte) VALUES ('MG', 'Gil', 'governador', 'tse_2022')")
        con.execute("INSERT INTO pessoa (uf, nome, papel_publico, fonte) VALUES ('BR', 'Pedro', 'presidente', 'tse_2022')")
    recusadas = (
        "INSERT INTO pessoa (ibge, uf, nome, papel_publico, fonte) VALUES ('3106200', 'MG', 'Cidade e estado', 'vereador', 'sapl')",
        "INSERT INTO pessoa (uf, nome, papel_publico, fonte) VALUES ('XX', 'Estado que nao existe', 'senador', 'tse_2022')",
        "INSERT INTO pessoa (uf, nome, papel_publico, fonte) VALUES ('MG', 'Cargo errado', 'ministro', 'tse_2022')",
        "INSERT INTO pessoa (nome, papel_publico, fonte) VALUES ('Sem lugar', 'secretario', 'dom_amm')",
        (
            "INSERT INTO pessoa (cnpj_orgao, ibge, nome, papel_publico, fonte) "
            "VALUES ('11111111000111', '3106200', 'Os dois', 'secretario', 'dom_amm')"
        ),
        "INSERT INTO pessoa (ibge, nome, papel_publico, fonte) VALUES ('9999999', 'Cidade que nao existe', 'vereador', 'sapl')",
        "INSERT INTO pessoa (ibge, nome, papel_publico, fonte) VALUES ('3106200', 'Grafia errada', 'secretaria', 'sapl')",
        "INSERT INTO pessoa (ibge, nome, papel_publico, fonte, data_ato) VALUES ('3106200', 'Data torta', 'vereador', 'sapl', '2026-13-45')",
    )
    for sql in recusadas:
        with pytest.raises(db.IntegrityError), db.escrever(con):
            con.execute(sql)
    assert con.execute("SELECT COUNT(*) FROM pessoa").fetchone()[0] == 4
    assert not con.in_transaction
    con.close()


def test_banco_do_esquema_antigo_e_recusado(banco_url):
    """Um banco numa versão acima das migrações do código (como o esquema de 37 tabelas, que era a versão 2 quando o
    código tinha uma migração só) não roda com este código."""
    con = db.conectar("venda", banco_url)
    acima = len(db.listar_migracoes()) + 1
    with db.escrever(con):
        con.execute("INSERT INTO schema_version (versao, nome, aplicada_em) VALUES (%s, 'contato', '2026-10-22')", (acima,))
    with pytest.raises(db.MigracaoInvalida):
        db.migrar(con)
    con.close()
    with pytest.raises(db.MigracaoInvalida):
        db.conectar("venda", banco_url)


def test_a_mesma_porta_nao_entra_duas_vezes_e_toda_porta_tem_um_dono(banco_url):
    """A captura pode rodar de novo (levantamento.para_orgao, roadmap 3.6) sem duplicar porta."""
    con = db.conectar("venda", banco_url)
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) VALUES (1, '11111111000111', 'Ana', 'secretario', 'pncp')")
        con.execute("INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (1, 'email', 'ana@x.gov.br', 'pncp')")
        con.execute(
            "INSERT INTO porta (cnpj_orgao, canal, endereco, setor, origem, ordem) "
            "VALUES ('11111111000111', 'email', 'licitacao@x.gov.br', 'licitacao', 'pncp', 1)"
        )
    recusadas = (
        "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (1, 'email', 'ana@x.gov.br', 'portal')",
        "INSERT INTO porta (cnpj_orgao, canal, endereco, origem, ordem) VALUES ('11111111000111', 'email', 'licitacao@x.gov.br', 'portal', 2)",
        "INSERT INTO porta (canal, endereco, origem) VALUES ('email', 'sem.dono@x.gov.br', 'portal')",
        "INSERT INTO porta (cnpj_orgao, pessoa_id, canal, endereco, origem) VALUES ('11111111000111', 1, 'email', 'dois@x.gov.br', 'portal')",
        "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (1, 'e-mail', 'grafia@x.gov.br', 'portal')",
        "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (1, 'email', 'Maiuscula@x.gov.br', 'portal')",
        "INSERT INTO porta (pessoa_id, canal, endereco, origem) VALUES (1, 'whatsapp', '+5531999990000', 'portal')",
    )
    for sql in recusadas:
        with pytest.raises(db.IntegrityError), db.escrever(con):
            con.execute(sql)
    assert con.execute("SELECT COUNT(*) FROM porta").fetchone()[0] == 2
    destinos = con.execute("SELECT cnpj_orgao, cidade, uf FROM destino ORDER BY porta_id").fetchall()
    assert [tuple(linha) for linha in destinos] == [("11111111000111", "Belo Horizonte", "MG")] * 2
    con.close()


def test_nenhuma_coluna_de_cpf_titulo_ou_doacao(novo_banco_url):
    """A linha legal do desenho (seção 9 de 21/10), conferida em todas as tabelas dos dois bancos."""
    for instancia in ("venda", "partido"):
        con = db.conectar(instancia, novo_banco_url())
        for tabela in db.tabelas(con):
            for coluna in db.colunas(con, tabela):
                nome = coluna.lower()
                assert not any(proibido in nome for proibido in ("cpf", "titulo", "eleitor", "doacao")), (tabela, nome)
        con.close()


def test_visoes_de_batimento_e_calendario(banco_url):
    con = db.conectar("venda", banco_url)
    _base(con)
    with db.escrever(con):
        con.execute(
            "INSERT INTO meta (chave, valor) VALUES ('calendario.inicio_onda_1', '2026-11-30') "
            "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor"
        )
        con.execute("UPDATE municipio SET onda = 1, nota = 8.5 WHERE ibge = '3106200'")
        for i, estado in enumerate(["ok", "falhou", "falhou"]):
            con.execute(
                "INSERT INTO runs (job, run_id, inicio, fim, estado) VALUES ('vazio', %s, %s, %s, %s)",
                (f"{i:032x}", f"2026-10-2{i}T06:50:00-03:00", f"2026-10-2{i}T06:50:01-03:00", estado),
            )
    calendario = con.execute("SELECT semana_venda, fim_janela, liberado_partido_em FROM calendario_cidade").fetchone()
    assert tuple(calendario) == ("2026-11-30", "2027-01-29", "2027-04-29")
    batimento = con.execute("SELECT instancia, ultima_ok, ultima_falha, falhas_seguidas FROM heartbeat").fetchone()
    assert tuple(batimento) == ("venda", "2026-10-20T06:50:01-03:00", "2026-10-22T06:50:01-03:00", 2)
    con.close()


def _banco_ate_a_versao(banco_url, tmp_path, versao: int):
    """O banco com as migrações só até a versão pedida, como ele estava na nuvem antes da migração seguinte."""
    antigas = tmp_path / "migrations"
    antigas.mkdir()
    for _numero, _nome, arquivo in db.listar_migracoes()[:versao]:
        (antigas / arquivo.name).write_text(arquivo.read_text(encoding="utf-8"), encoding="utf-8")
    con = db.conectar("venda", banco_url, pasta_migracoes=antigas)
    assert db.versao_atual(con) == versao
    return con


def test_migracao_0011_apaga_a_tabela_compra_so_quando_toda_compra_dela_esta_na_publicacao(banco_url, tmp_path):
    """A 0011 recusa apagar enquanto uma compra da tabela antiga não está na publicacao, e a recusa deixa o banco como
    estava. Com tudo na publicacao ela apaga a tabela compra e não toca em nenhuma linha da publicacao."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 10)
    hora = "2026-12-07T10:00:00-03:00"
    numeros = ("11111111000111-1-000001/2026", "11111111000111-1-000002/2026")
    na_publicacao = ("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, lido_em, atualizado_em) "
                     "VALUES ('pncp', %s, 'compra', 'Compra de papel', %s, %s)")
    with db.escrever(con):
        for numero in numeros:
            con.execute("INSERT INTO compra (numero_controle, objeto, lido_em, atualizado_em) "
                        "VALUES (%s, 'Compra de papel', %s, %s)", (numero, hora, hora))
        con.execute(na_publicacao, (numeros[0], hora, hora))
    with pytest.raises(Exception, match="1 compras dela nao estao na publicacao"):
        db.migrar(con)
    if con.in_transaction:
        con.execute("ROLLBACK")
    assert db.versao_atual(con) == 10
    assert con.execute("SELECT COUNT(*) FROM compra").fetchone()[0] == 2  # a recusa não apagou nada
    with db.escrever(con):
        con.execute(na_publicacao, (numeros[1], hora, hora))
    antes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")]
    assert _ate_a_27(db.migrar(con)) == [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]  # da 0012 à 0019 vêm junto: migrar aplica todas as pendentes
    assert db.versao_atual(con) >= 27
    assert con.execute("SELECT to_regclass('compra')").fetchone()[0] is None  # a tabela antiga saiu
    depois = [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")]
    # a 0013 só acrescenta à publicacao as 5 colunas da conferência, vazias: o que já existia fica igual
    assert [{campo: linha[campo] for campo in antes[0]} for linha in depois] == antes
    assert len(antes) == 2
    con.close()


def test_migracao_0010_copia_para_a_publicacao_so_a_compra_que_falta_e_nao_mexe_na_tabela_compra(banco_url, tmp_path):
    """A 0010 copia a compra que só existe na tabela compra, com as colunas de mesmo nome, a fonte pncp e a etapa compra.

    A compra que a publicacao já tem fica como a releitura deixou, a compra com valor negativo fica de fora (a tabela
    nova recusa o valor), a tabela compra sai igual e rodar de novo não copia nada. O banco do teste para na versão
    10, porque a 0011 apaga a tabela compra."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 10)
    lida, relida = "2026-12-07T10:00:00-03:00", "2026-12-08T16:00:00-03:00"
    compras = [("11111111000111-1-000001/2026", "Compra de papel", 100.0),
               ("11111111000111-1-000002/2026", "Compra de caneta", 50.0),
               ("11111111000111-1-000003/2026", "Compra com valor errado", -1.0)]
    with db.escrever(con):
        for numero, objeto, valor in compras:
            con.execute(
                "INSERT INTO compra (numero_controle, cnpj_orgao, orgao, uf, ibge, municipio, modalidade, modo_disputa, "
                "objeto, valor_estimado, publicada_em, encerra_em, link_origem, lido_em, atualizado_em) "
                "VALUES (%s, '11111111000111', 'Prefeitura de Reduto', 'MG', '3154150', 'Reduto', 8, 'Dispensa', %s, %s, "
                "%s, '2026-12-20T18:00:00-03:00', 'https://exemplo.gov.br/compra', %s, %s)",
                (numero, objeto, valor, lida, lida, relida))
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, situacao, cancelada, lido_em, "
                    "atualizado_em) VALUES ('pncp', %s, 'compra', 'Compra de caneta, relida', 'Revogada', 1, %s, %s)",
                    (compras[1][0], relida, relida))
    antes = [dict(linha) for linha in con.execute("SELECT * FROM compra ORDER BY numero_controle")]
    copia = (Path(db.__file__).resolve().parent / "migrations" / "0010_compra_para_publicacao.sql").read_text(
        encoding="utf-8")
    for _ in range(2):  # a segunda passada não copia nada
        with db.escrever(con):
            con.execute(copia)
    publicacoes = {linha["chave_origem"]: linha
                   for linha in (dict(linha) for linha in con.execute("SELECT * FROM publicacao"))}
    assert sorted(publicacoes) == [compras[0][0], compras[1][0]]
    copiada = publicacoes[compras[0][0]]
    assert (copiada["fonte"], copiada["etapa"], copiada["cnpj_orgao"], copiada["orgao"], copiada["uf"],
            copiada["ibge"], copiada["municipio"], copiada["modalidade"], copiada["modo_disputa"], copiada["objeto"],
            copiada["valor_estimado"], copiada["publicada_em"], copiada["abre_em"], copiada["encerra_em"],
            copiada["link_origem"], copiada["lido_em"], copiada["atualizado_em"]) == (
        "pncp", "compra", "11111111000111", "Prefeitura de Reduto", "MG", "3154150", "Reduto", 8, "Dispensa",
        "Compra de papel", 100.0, lida, None, "2026-12-20T18:00:00-03:00", "https://exemplo.gov.br/compra", lida, relida)
    # a tabela antiga não guarda estas colunas, então a cópia não as preenche e cancelada fica no padrão da tabela
    assert (copiada["situacao"], copiada["esfera"], copiada["modalidade_nome"], copiada["valor_final"],
            copiada["cancelada"]) == (None, None, None, None, 0)
    ja_estava = publicacoes[compras[1][0]]
    assert (ja_estava["objeto"], ja_estava["situacao"], ja_estava["cancelada"]) == (
        "Compra de caneta, relida", "Revogada", 1)
    assert [dict(linha) for linha in con.execute("SELECT * FROM compra ORDER BY numero_controle")] == antes


def test_migracao_0012_apaga_as_dez_tabelas_so_quando_todas_estao_vazias(banco_url, tmp_path):
    """A 0012 recusa apagar enquanto uma das 10 tabelas tem linha, e a recusa deixa o banco como estava. Com as 10
    vazias ela apaga as tabelas, a visão gargalo e o gatilho da porta, e apagar uma porta continua funcionando."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 11)
    dez = ("varredura", "post_instagram", "oportunidade", "conta_envio", "mensagem", "resposta", "bloqueio",
           "nao_contatar", "interacao_instagram", "seguidores_dia")
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3106200', 'Belo Horizonte', 'MG')")
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('11111111000111', '3106200', 'prefeitura', 'Prefeitura')")
        con.execute("INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem) "
                    "VALUES (1, '11111111000111', 'email', 'atendimento@exemplo.mg.gov.br', 'atendimento', 'receita')")
        con.execute("INSERT INTO oportunidade (cnpj_orgao, produto, criada_em) VALUES ('11111111000111', 'camara', '2026-11-30T09:00:00-03:00')")
    with pytest.raises(Exception, match="a tabela oportunidade tem 1 linhas"):
        db.migrar(con)
    if con.in_transaction:
        con.execute("ROLLBACK")
    assert db.versao_atual(con) == 11
    assert set(dez) <= set(db.tabelas(con))  # a recusa não apagou nada
    with db.escrever(con):
        con.execute("DELETE FROM oportunidade")
    assert _ate_a_27(db.migrar(con)) == [12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]
    assert db.versao_atual(con) >= 27
    assert set(dez).isdisjoint(db.tabelas(con))
    assert "gargalo" not in db.visoes(con)
    assert con.execute("SELECT COUNT(*) FROM pg_trigger WHERE NOT tgisinternal AND tgrelid = 'forma_de_contato'::regclass").fetchone()[0] == 0
    with db.escrever(con):
        con.execute("DELETE FROM porta WHERE id = 1")  # sem o gatilho da resposta solta, o apagamento passa
    assert con.execute("SELECT COUNT(*) FROM porta").fetchone()[0] == 0
    con.close()


def test_migracao_0013_leva_a_conferencia_de_prorrogacao_para_a_publicacao_e_apaga_a_tabela(banco_url, tmp_path):
    """A 0013 cria as 5 colunas da conferência na publicacao, copia cada linha da tabela antiga para o contrato dela e
    apaga a tabela. A publicação sem conferência fica com as 5 vazias, nenhuma linha some, e a regra de formato vale
    para a gravação nova."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 12)
    hora = "2026-12-08T15:40:00-03:00"
    chaves = ("11111111000111-2-000046/2025", "11111111000111-2-000047/2025")
    with db.escrever(con):
        for chave in chaves:
            con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, vigencia_fim, lido_em, atualizado_em) "
                        "VALUES ('pncp', %s, 'contrato', 'Licença de software', '2026-12-31', %s, %s)", (chave, hora, hora))
        con.execute("INSERT INTO conferencia_de_prorrogacao (fonte, chave_origem, conferida_em, fim_da_vigencia_no_contrato, "
                    "fim_da_vigencia_nos_aditivos, aditivos, rescindido) "
                    "VALUES ('pncp', %s, '2026-12-09T09:10:00-03:00', '2026-12-31', '2027-12-31', 1, 0)", (chaves[0],))
    assert _ate_a_27(db.migrar(con)) == [13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]
    assert con.execute("SELECT to_regclass('conferencia_de_prorrogacao')").fetchone()[0] is None
    colunas = "conferida_em, fim_da_vigencia_no_contrato, fim_da_vigencia_nos_aditivos, aditivos, rescindido"
    linhas = {linha["chave_origem"]: tuple(linha)[1:]
              for linha in con.execute(f"SELECT chave_origem, {colunas} FROM publicacao")}
    assert linhas == {chaves[0]: ("2026-12-09T09:10:00-03:00", "2026-12-31", "2027-12-31", 1, 0), chaves[1]: (None,) * 5}
    with pytest.raises(Exception, match="publicacao_rescindido_check"), db.escrever(con):
        con.execute("UPDATE publicacao SET rescindido = 2 WHERE chave_origem = %s", (chaves[1],))
    if con.in_transaction:
        con.execute("ROLLBACK")
    con.close()


NOMES_DA_0014 = {
    "publicacao_produto": "contrato_potencial",
    "leitura_fonte": "progresso_da_leitura_por_data_e_fonte",
    "porta": "forma_de_contato",
    "runs": "historico_de_execucao_dos_programas_com_custo_e_erro",
    "meta": "identidade_do_banco_e_ponto_de_parada_de_cada_fonte",
}
VOLTA_DA_0014 = db.PASTA_MIGRACOES / "volta" / "0014_nomes_das_tabelas.sql"
VOLTA_DA_0019 = db.PASTA_MIGRACOES / "volta" / "0019_contrato_do_tribunal_de_contas_de_minas.sql"
TABELA_DA_0019 = "contrato_do_tribunal_de_contas_de_minas"
VOLTA_DA_0023 = db.PASTA_MIGRACOES / "volta" / "0023_comparacao_do_contrato_com_outra_fonte.sql"
TABELA_DA_0023 = "comparacao_do_contrato_com_outra_fonte"  # a 0023 (15/12/2026) vem junto em todo migrar
VOLTA_DA_0024 = db.PASTA_MIGRACOES / "volta" / "0024_termo_do_contrato.sql"
TABELA_DA_0024 = "termo_do_contrato"  # a 0024 (15/12/2026) vem junto em todo migrar
VOLTA_DA_0025 = db.PASTA_MIGRACOES / "volta" / "0025_colunas_que_so_uma_fonte_publica.sql"
VOLTA_DA_0026 = db.PASTA_MIGRACOES / "volta" / "0026_indice_dos_contratos_por_cidade_e_fornecedor.sql"
VOLTA_DA_0027 = db.PASTA_MIGRACOES / "volta" / "0027_unidade_do_contrato_do_tribunal.sql"
VOLTA_DAS_LINHAS_DA_RODADA = next((db.PASTA_MIGRACOES / "volta").glob("*_linhas_e_tentativas_de_cada_rodada.sql"))
VOLTA_DA_0036 = db.PASTA_MIGRACOES / "volta" / "0036_marca_do_item_recusado_pelo_portal.sql"


def _volta_da_0036_e_da_0030(con) -> None:
    _roda_o_arquivo(con, VOLTA_DA_0036)
    _roda_o_arquivo(con, VOLTA_DA_0030)


VOLTA_DA_0030 = db.PASTA_MIGRACOES / "volta" / "0030_numero_e_atualizacao_da_compra_na_publicacao.sql"
COLUNAS_DA_0030 = ["numero_da_compra", "atualizada_no_portal_em", "recusa_do_portal"]  # a 0030 (20/12/2026) e a 0036 (26/12/2026) vêm juntas em todo migrar
COLUNAS_DA_0025 = ["ano_do_exercicio", "chave_do_orgao_na_fonte", "natureza_do_objeto", "veiculo_de_publicacao",
                   "valor_empenhado", "valor_pago"]  # a 0025 (15/12/2026) vem junto em todo migrar


def _publicacoes_sem_as_colunas_da_0024_e_da_0025(con):
    """As linhas da publicacao sem a coluna rescindido_em, que a 0024 põe, e sem as seis colunas da 0025, todas vazias
    quando as duas vêm junto no migrar."""
    linhas = [dict(linha) for linha in con.execute("SELECT * FROM publicacao")]
    assert all(linha.pop(coluna, None) is None for linha in linhas for coluna in ("rescindido_em", *COLUNAS_DA_0025, *COLUNAS_DA_0030))
    return linhas


def _retrato(con, tabelas, papel):
    """O que tem nome ou permissão nas tabelas: as linhas, os índices, as restrições, as sequências e o que o papel pode."""
    tabelas = list(tabelas)
    indices = con.execute("SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                          "WHERE i.indrelid = ANY(%s::regclass[])", (tabelas,))
    restricoes = con.execute("SELECT conname FROM pg_constraint WHERE conrelid = ANY(%s::regclass[])", (tabelas,))
    sequencias = con.execute("SELECT c.relname FROM pg_class c JOIN pg_depend d ON d.objid = c.oid "
                             "WHERE c.relkind = 'S' AND d.refobjid = ANY(%s::regclass[])", (tabelas,))
    pode = {(tabela, privilegio): con.execute("SELECT has_table_privilege(%s, %s, %s)", (papel, tabela, privilegio)).fetchone()[0]
            for tabela in tabelas for privilegio in ("SELECT", "INSERT", "UPDATE", "DELETE")}
    return {"indices": sorted(linha[0] for linha in indices), "restricoes": sorted(linha[0] for linha in restricoes),
            "sequencias": sorted(linha[0] for linha in sequencias), "pode": pode,
            "linhas": {tabela: [dict(linha) for linha in con.execute(f"SELECT * FROM {tabela} ORDER BY 1, 2")] for tabela in tabelas}}


def _roda_o_arquivo(con, arquivo):
    with db.escrever(con):
        for declaracao in db.declaracoes(arquivo.read_text(encoding="utf-8")):
            con.execute(declaracao)


def test_migracao_0014_vai_e_volta_sem_tocar_em_nenhuma_linha_e_o_nome_antigo_continua_respondendo(banco_url, tmp_path):
    """A 0014 dá o nome novo a cinco tabelas, sem tocar em nenhuma linha. O nome antigo fica como visão de uma tabela só,
    que lê e grava na tabela de nome novo, com as mesmas permissões que a tabela já tinha. O arquivo de volta devolve os
    nomes, os índices, as restrições, as sequências e as permissões da versão 13, e a 0014 entra de novo depois dele."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 13)
    antigas, novas = tuple(NOMES_DA_0014), tuple(NOMES_DA_0014.values())
    hora = "2026-12-07T10:00:00-03:00"
    papel = "contato_teste_migracao_0014"
    chave = "11111111000111-1-000001/2026"
    colunas = "fonte, lista, pedaco, etapa, modalidade, dia, total_fonte, total_gravado, primeira_leitura_em, lido_em"
    # As gravações do código antigo, que ainda roda entre a migração e a troca do pacote da função do banco.
    grava_leitura = (f"INSERT INTO leitura_fonte ({colunas}) VALUES ('pncp', 'compra/8', %s, 'compra', 8, %s, 10, %s, %s, %s) "
                     "ON CONFLICT (fonte, lista, pedaco) DO UPDATE SET total_gravado = EXCLUDED.total_gravado")
    grava_rodada = "INSERT INTO runs (job, run_id, versao, inicio, estado) VALUES ('vazio', %s, 'v0', %s, 'rodando')"
    grava_chave = "INSERT INTO meta (chave, valor) VALUES (%s, %s) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor"
    grava_porta = "INSERT INTO porta (cnpj_orgao, canal, endereco, origem) VALUES ('11111111000111', 'email', %s, 'receita')"
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, lido_em, atualizado_em) "
                    "VALUES ('pncp', %s, 'compra', 'Sistema de ouvidoria', %s, %s)", (chave, hora, hora))
        con.execute("INSERT INTO publicacao_produto (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                    "VALUES ('pncp', %s, 'ouvidoria', 'ouvidoria', 'especifico', %s)", (chave, hora))
        con.execute(grava_leitura, ("2026-12-06", "2026-12-06", 7, hora, hora))
        con.execute(grava_rodada, ("a" * 32, hora))
        con.execute(grava_chave, ("tse_2024.marca", "MG"))
        con.execute(grava_porta, ("geral@prefeitura.mg.gov.br",))
        if con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone() is None:
            con.execute(f"CREATE ROLE {papel}")
        con.execute(f"GRANT SELECT, INSERT, UPDATE ON {', '.join(antigas)} TO {papel}")
    antes = _retrato(con, antigas, papel)
    assert all(len(linhas) >= 1 for linhas in antes["linhas"].values())
    publicacoes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao")]
    tabelas_antes, visoes_antes = _tabelas(con), db.visoes(con)

    # A ida.
    assert _ate_a_27(db.migrar(con)) == [14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]  # da 0015 à 0019 vêm junto: migrar aplica todas as pendentes
    _roda_o_arquivo(con, VOLTA_DAS_LINHAS_DA_RODADA)  # as três colunas da rodada (23/12/2026) vieram junto e voltam primeiro
    assert set(novas) <= set(_tabelas(con)) and set(antigas).isdisjoint(_tabelas(con))
    assert set(antigas) <= set(db.visoes(con))
    depois = _retrato(con, novas, papel)
    for antiga, nova in NOMES_DA_0014.items():
        assert depois["linhas"][nova] == antes["linhas"][antiga], nova  # as mesmas linhas, com o nome novo
        for privilegio in ("SELECT", "INSERT", "UPDATE"):
            assert depois["pode"][(nova, privilegio)] is True, (nova, privilegio)
            assert con.execute("SELECT has_table_privilege(%s, %s, %s)", (papel, antiga, privilegio)).fetchone()[0] is True
        assert depois["pode"][(nova, "DELETE")] is False
        assert con.execute("SELECT has_table_privilege(%s, %s, 'DELETE')", (papel, antiga)).fetchone()[0] is False
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes  # a publicacao não foi tocada
    assert {"contrato_potencial_pkey", "progresso_da_leitura_por_data_e_fonte_pkey", "forma_de_contato_pkey",
            "historico_de_execucao_dos_programas_com_custo_e_erro_pkey",
            "identidade_do_banco_e_ponto_de_parada_de_cada_fonte_pkey"} <= set(depois["restricoes"])
    assert {"idx_contrato_potencial_produto", "idx_forma_de_contato_estado",
            "idx_historico_de_execucao_dos_programas_com_custo_e_erro_job"} <= set(depois["indices"])
    assert "forma_de_contato_id_seq" in depois["sequencias"]
    assert all(len(nome) <= 63 for nome in depois["indices"] + depois["restricoes"] + depois["sequencias"])
    # O nome que passaria de 63 caracteres ficou como estava, e nenhum outro guarda o nome antigo.
    sobraram = [nome for nome in depois["indices"] + depois["restricoes"] + depois["sequencias"]
                if nome.startswith(tuple(f"{antiga}_" for antiga in antigas) + tuple(f"idx_{antiga}_" for antiga in antigas))]
    assert sorted(sobraram) == ["runs_estado_check", "runs_inicio_check", "runs_run_id_check"]

    # O código antigo grava pelo nome antigo e a linha chega à tabela de nome novo.
    with db.escrever(con):
        con.execute(grava_leitura, ("2026-12-06", "2026-12-06", 9, hora, hora))  # o dia que já tinha linha
        con.execute(grava_leitura, ("2026-12-07", "2026-12-07", 3, hora, hora))  # um dia novo
        con.execute(grava_rodada, ("b" * 32, hora))
        con.execute("UPDATE runs SET fim = %s, estado = 'ok' WHERE run_id = %s", (hora, "b" * 32))
        con.execute(grava_chave, ("tse_2024.marca", "SP"))
        con.execute(grava_porta, ("ouvidoria@prefeitura.mg.gov.br",))
        con.execute("CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)")  # o db.py antigo
    assert "meta" not in _tabelas(con)
    lidas = con.execute(f"SELECT pedaco, total_gravado FROM {novas[1]} ORDER BY pedaco")
    assert [tuple(linha) for linha in lidas] == [("2026-12-06", 9), ("2026-12-07", 3)]
    rodadas = con.execute(f"SELECT run_id, estado FROM {NOMES_DA_0014['runs']} ORDER BY id")
    assert [tuple(linha) for linha in rodadas] == [("a" * 32, "rodando"), ("b" * 32, "ok")]
    assert con.execute(f"SELECT valor FROM {NOMES_DA_0014['meta']} WHERE chave = 'tse_2024.marca'").fetchone()[0] == "SP"
    assert con.execute("SELECT count(*), count(DISTINCT id) FROM forma_de_contato").fetchone()[:] == (2, 2)
    assert con.execute("SELECT ultima_ok FROM heartbeat WHERE job = 'vazio'").fetchone()[0] == hora  # a visão seguiu a tabela
    assert db.instancia_do_banco(con) == "venda"
    com_as_gravacoes = _retrato(con, novas, papel)["linhas"]

    # A volta. A 0019 (a tabela do Tribunal) volta antes, porque o migrar a aplicou junto com a 0014.
    _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
    _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
    _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
    _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
    _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto e volta antes de todas
    _roda_o_arquivo(con, VOLTA_DA_0021)  # a 0021 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0019)
    assert "contrato_do_tribunal_de_contas_de_minas" not in _tabelas(con)
    _roda_o_arquivo(con, VOLTA_DA_0014)
    assert _tabelas(con) == sorted(tabelas_antes + [TABELA_DA_0016]) and db.visoes(con) == visoes_antes  # a 0016 veio junto
    voltou = _retrato(con, antigas, papel)
    for campo in ("indices", "restricoes", "sequencias", "pode"):
        assert voltou[campo] == antes[campo], campo
    for antiga, nova in NOMES_DA_0014.items():
        assert voltou["linhas"][antiga] == com_as_gravacoes[nova], antiga  # nenhuma linha perdida na volta
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes
    assert db.instancia_do_banco(con) == "venda"

    # E a ida de novo, depois da volta.
    _roda_o_arquivo(con, db.PASTA_MIGRACOES / "0014_nomes_das_tabelas.sql")
    de_novo = _retrato(con, novas, papel)
    assert {campo: de_novo[campo] for campo in ("indices", "restricoes", "sequencias", "pode")} == \
        {campo: depois[campo] for campo in ("indices", "restricoes", "sequencias", "pode")}
    assert de_novo["linhas"] == com_as_gravacoes
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes
    con.close()


def test_o_banco_novo_nasce_com_a_tabela_da_identidade_no_nome_novo_e_abre_de_novo_sem_recriar_a_antiga(banco_url):
    """O banco vazio é reivindicado antes das migrações, com a tabela ainda chamada meta, e a 0014 troca o nome dela. Na
    segunda abertura o db.py acha a tabela pelo nome novo e não cria outra."""
    con = db.conectar("venda", banco_url)
    nova = NOMES_DA_0014["meta"]
    assert nova in _tabelas(con) and "meta" not in _tabelas(con) and "meta" in db.visoes(con)
    assert con.execute(f"SELECT valor FROM {nova} WHERE chave = 'instancia'").fetchone()[0] == "venda"
    con.close()
    con = db.conectar("venda", banco_url)
    assert "meta" not in _tabelas(con) and db.instancia_do_banco(con) == "venda"
    with pytest.raises(db.BancoErrado):
        db.conectar("partido", banco_url)
    con.close()


VOLTA_DA_0015 = db.PASTA_MIGRACOES / "volta" / "0015_nome_e_registro_da_receita_discordam.sql"
TABELA_DA_0016 = "cidades_que_compoem_cada_consorcio"  # a 0016 viaja nesta branch só como arquivo: o leitor dela vem na PR 94
ANOTACAO_DA_0015 = "nome_e_registro_da_receita_discordam"


def _colunas_de_orgao(con):
    linhas = con.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() "
                         "AND table_name = 'orgao' ORDER BY ordinal_position")
    return [linha[0] for linha in linhas]


def test_migracao_0015_vai_e_volta_e_a_anotacao_nasce_vazia_sem_tocar_em_nenhuma_linha(banco_url, tmp_path):
    """A 0015 põe em orgao a coluna da anotação "nome e registro da Receita discordam". Ela nasce vazia em todas as
    linhas, aceita só 0, 1 ou nulo, e quem já podia gravar em orgao pode gravar nela. O arquivo de volta tira a coluna e
    deixa orgao como na versão 14, e a 0015 entra de novo depois dele. Nenhuma linha de orgao nem da publicacao muda."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 14)
    hora = "2026-12-07T10:00:00-03:00"
    papel = "contato_teste_migracao_0015"
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) VALUES ('22222222000122', '3106200', 'saae', "
                    "'SAAE', 'receita_2026-10')")
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, cnpj_orgao, lido_em, atualizado_em) "
                    "VALUES ('pncp', '22222222000122-2-000001/2026', 'contrato', 'Compra de papel', '22222222000122', "
                    "%s, %s)", (hora, hora))
        if con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone() is None:
            con.execute(f"CREATE ROLE {papel}")
        con.execute(f"GRANT SELECT, INSERT, UPDATE ON orgao TO {papel}")
    colunas = _colunas_de_orgao(con)
    orgaos = [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")]
    publicacoes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao")]
    tabelas, visoes = _tabelas(con), db.visoes(con)
    assert ANOTACAO_DA_0015 not in colunas and len(orgaos) == 2

    # A ida.
    # da 0016 à 0019 vêm junto: a 0016 cria a tabela das cidades, a 0019 a do Tribunal, e nenhuma muda coluna ou linha de orgao
    assert _ate_a_27(db.migrar(con)) == [15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]
    assert _colunas_de_orgao(con) == colunas + [ANOTACAO_DA_0015]
    depois = [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")]
    assert [linha.pop(ANOTACAO_DA_0015) for linha in depois] == [None, None]  # nasce vazia
    assert depois == orgaos                                                   # o resto de cada linha não mudou
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes
    assert (_tabelas(con), db.visoes(con)) == (sorted(tabelas + [TABELA_DA_0016, TABELA_DA_0019, TABELA_DA_0021, TABELA_DA_0023, TABELA_DA_0024]), visoes)  # a 0016, a 0019 e a 0021 vieram junto
    for privilegio in ("SELECT", "INSERT", "UPDATE"):
        assert con.execute("SELECT has_column_privilege(%s, 'orgao', %s, %s)",
                           (papel, ANOTACAO_DA_0015, privilegio)).fetchone()[0] is True
    with db.escrever(con):
        con.execute(f"UPDATE orgao SET {ANOTACAO_DA_0015} = 1 WHERE cnpj = '22222222000122'")
        con.execute(f"UPDATE orgao SET {ANOTACAO_DA_0015} = 0 WHERE cnpj = '11111111000111'")
    with pytest.raises(psycopg.errors.CheckViolation), db.escrever(con):
        con.execute(f"UPDATE orgao SET {ANOTACAO_DA_0015} = 2 WHERE cnpj = '11111111000111'")
    assert con.execute("SELECT count(*) FROM destino").fetchone()[0] >= 0     # a visão destino continua lendo orgao

    # A volta.
    _roda_o_arquivo(con, VOLTA_DA_0015)
    assert _colunas_de_orgao(con) == colunas
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes
    assert (_tabelas(con), db.visoes(con)) == (sorted(tabelas + [TABELA_DA_0016, TABELA_DA_0019, TABELA_DA_0021, TABELA_DA_0023, TABELA_DA_0024]), visoes)  # a 0019 e a 0021 vieram junto

    # E a ida de novo, depois da volta.
    _roda_o_arquivo(con, db.PASTA_MIGRACOES / "0015_nome_e_registro_da_receita_discordam.sql")
    assert _colunas_de_orgao(con) == colunas + [ANOTACAO_DA_0015]
    assert con.execute(f"SELECT count(*), count({ANOTACAO_DA_0015}) FROM orgao").fetchone()[:] == (2, 0)
    con.close()


VOLTA_DA_0016 = db.PASTA_MIGRACOES / "volta" / "0016_cidades_que_compoem_cada_consorcio.sql"
IDA_DA_0016 = db.PASTA_MIGRACOES / "0016_cidades_que_compoem_cada_consorcio.sql"
TABELA_DA_0016 = "cidades_que_compoem_cada_consorcio"
HORA_DA_0016 = "2026-12-12T09:00:00-03:00"


def test_migracao_0016_vai_e_volta_e_a_tabela_das_cidades_de_cada_consorcio_nasce_vazia(banco_url, tmp_path):
    """A 0016 cria a tabela cidades_que_compoem_cada_consorcio, vazia, com a chave para orgao e para municipio, a lista
    fechada de de_onde_veio, o formato da data e da hora e o índice pela cidade. O arquivo de volta tira a tabela e deixa
    o banco como na versão 15, e a 0016 entra de novo depois dele. Nenhuma linha de orgao nem de municipio muda."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 15)
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('44444444000144', '3106200', 'consorcio', "
                    "'Consórcio Intermunicipal de Exemplo')")
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3100203', 'Abaeté', 'MG')")
    orgaos = [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")]
    municipios = [dict(linha) for linha in con.execute("SELECT * FROM municipio ORDER BY ibge")]
    tabelas, visoes = _tabelas(con), db.visoes(con)
    assert TABELA_DA_0016 not in tabelas and len(orgaos) == 2

    # A ida.
    assert _ate_a_27(db.migrar(con)) == [16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]  # da 0017 à 0019 vêm junto: migrar aplica todas as pendentes
    assert (set(_tabelas(con)), db.visoes(con)) == (set(tabelas) | {TABELA_DA_0016, TABELA_DA_0019, TABELA_DA_0021, TABELA_DA_0023, TABELA_DA_0024}, visoes)  # a 0019 e a 0021 vieram junto
    assert db.colunas(con, TABELA_DA_0016) == ["cnpj_do_consorcio", "ibge_da_cidade", "de_onde_veio",
                                               "contrato_mais_recente_em", "lido_em"]
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0016}").fetchone()[0] == 0           # nasce vazia
    assert con.execute("SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND tablename = %s AND indexname = %s",
                       (TABELA_DA_0016, TABELA_DA_0016 + "_por_cidade")).fetchone() is not None
    with db.escrever(con):
        con.execute(f"INSERT INTO {TABELA_DA_0016} VALUES ('44444444000144', '3106200', 'contrato_de_rateio_no_tce_mg', "
                    "'2026-03-01', %s)", (HORA_DA_0016,))
        con.execute(f"INSERT INTO {TABELA_DA_0016} VALUES ('11111111000111', '3106200', 'outro_contrato_no_tce_mg', "
                    "NULL, %s)", (HORA_DA_0016,))                       # o banco não confere o tipo: o código confere
        # As duas fontes do Portal Nacional, os outros dois valores da lista fechada, que a 0018 (já aplicada) abriu.
        con.execute(f"INSERT INTO {TABELA_DA_0016} VALUES ('44444444000144', '3100203', 'contrato_de_rateio_no_portal', "
                    "'2026-02-01', %s)", (HORA_DA_0016,))
        con.execute(f"INSERT INTO {TABELA_DA_0016} VALUES ('11111111000111', '3100203', 'outro_contrato_no_portal', "
                    "NULL, %s)", (HORA_DA_0016,))
    recusados = (
        ("99999999000199", "3106200", "contrato_de_rateio_no_tce_mg", "2026-03-01", HORA_DA_0016),  # consórcio fora de orgao
        ("44444444000144", "9999999", "contrato_de_rateio_no_tce_mg", "2026-03-01", HORA_DA_0016),  # cidade fora do mapa
        ("44444444000144", "3106200", "contrato_de_rateio_no_tce_mg", "2026-03-01", HORA_DA_0016),  # par repetido
        ("44444444000144", "3106200", "site_do_consorcio", "2026-03-01", HORA_DA_0016),             # fonte fora da lista
        ("44444444000144", "3106200", "outro_contrato_no_tce_mg", "01/03/2026", HORA_DA_0016),      # data fora do formato
        ("44444444000144", "3106200", "outro_contrato_no_tce_mg", None, "2026-12-12T09:00:00+00:00"),  # hora sem -03:00
        ("44444444000144", "3106200", "outro_contrato_no_tce_mg", None, None),                     # sem hora
    )
    for valores in recusados:
        with pytest.raises(psycopg.errors.IntegrityError), db.escrever(con):
            con.execute(f"INSERT INTO {TABELA_DA_0016} VALUES (%s, %s, %s, %s, %s)", valores)
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0016}").fetchone()[0] == 4
    assert con.execute(f"SELECT COUNT(DISTINCT de_onde_veio) FROM {TABELA_DA_0016}").fetchone()[0] == 4
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert [dict(linha) for linha in con.execute("SELECT * FROM municipio ORDER BY ibge")] == municipios

    # A volta. A 0019 (a tabela do Tribunal) volta antes, porque o migrar a aplicou junto com a 0016.
    _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
    _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
    _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
    _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
    _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto e volta antes de todas
    _roda_o_arquivo(con, VOLTA_DA_0021)  # a 0021 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0019)
    _roda_o_arquivo(con, VOLTA_DA_0016)
    assert (set(_tabelas(con)), db.visoes(con)) == (set(tabelas), visoes)
    assert con.execute("SELECT to_regclass(%s)", (TABELA_DA_0016,)).fetchone()[0] is None
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert [dict(linha) for linha in con.execute("SELECT * FROM municipio ORDER BY ibge")] == municipios

    # A ida de novo.
    _roda_o_arquivo(con, IDA_DA_0016)
    assert set(_tabelas(con)) == set(tabelas) | {TABELA_DA_0016}
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0016}").fetchone()[0] == 0
    con.close()
VOLTA_DA_0017 = db.PASTA_MIGRACOES / "volta" / "0017_associacao_de_municipios.sql"
TIPO_DA_0017 = "associacao_de_municipios"


def _insere_orgao(con, cnpj: str, tipo: str) -> None:
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao, fonte) VALUES (%s, '3106200', %s, 'ASSOCIACAO DOS "
                    "MUNICIPIOS DO VALE', 'pncp')", (cnpj, tipo))


def test_migracao_0017_vai_e_volta_e_orgao_tipo_passa_a_aceitar_a_associacao_de_municipios(banco_url, tmp_path):
    """A 0017 refaz a conferência orgao_tipo_check com o valor associacao_de_municipios. Antes dela o valor é recusado,
    depois dela entra, o valor inventado continua recusado, e nenhuma linha de orgao nem da publicacao muda. O arquivo
    de volta regrava a associação como outro e refaz a conferência da versão 16, e a 0017 entra de novo depois dele."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 16)
    _base(con)
    with pytest.raises(psycopg.errors.CheckViolation):
        _insere_orgao(con, "12121212000112", TIPO_DA_0017)
    colunas = _colunas_de_orgao(con)
    orgaos = [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")]
    publicacoes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao")]
    tabelas, visoes = _tabelas(con), db.visoes(con)

    # A ida.
    assert _ate_a_27(db.migrar(con)) == [17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27]  # a 0018 e a 0019 vêm junto: migrar aplica todas as pendentes
    assert _colunas_de_orgao(con) == colunas
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes
    assert (_tabelas(con), db.visoes(con)) == (sorted(tabelas + [TABELA_DA_0019, TABELA_DA_0021, TABELA_DA_0023, TABELA_DA_0024]), visoes)  # a 0019 e a 0021 vieram junto
    _insere_orgao(con, "12121212000112", TIPO_DA_0017)
    with pytest.raises(psycopg.errors.CheckViolation):
        _insere_orgao(con, "13131313000113", "associacao")
    antigos = ("prefeitura", "camara", "fundo_saude", "fundo_assistencia", "saae", "rpps", "consorcio", "autarquia", "outro")
    for i, tipo in enumerate(antigos):                                        # os nove valores de antes continuam entrando
        _insere_orgao(con, f"2{i:013d}", tipo)
    assert con.execute("SELECT count(*) FROM orgao").fetchone()[0] == 11
    assert con.execute("SELECT count(*) FROM destino").fetchone()[0] >= 0     # a visão destino continua lendo orgao

    # A volta. A 0019 (a tabela do Tribunal) volta antes, porque o migrar a aplicou junto com a 0017.
    _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
    _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
    _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
    _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
    _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto e volta antes de todas
    _roda_o_arquivo(con, VOLTA_DA_0021)  # a 0021 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0019)
    _roda_o_arquivo(con, VOLTA_DA_0017)
    assert con.execute("SELECT tipo FROM orgao WHERE cnpj = '12121212000112'").fetchone()[0] == "outro"
    assert con.execute("SELECT count(*) FROM orgao").fetchone()[0] == 11       # nenhuma linha saiu
    with pytest.raises(psycopg.errors.CheckViolation):
        _insere_orgao(con, "14141414000114", TIPO_DA_0017)
    assert _publicacoes_sem_as_colunas_da_0024_e_da_0025(con) == publicacoes
    assert (_tabelas(con), db.visoes(con)) == (tabelas, visoes)

    # E a ida de novo, por cima da volta.
    _roda_o_arquivo(con, db.PASTA_MIGRACOES / "0017_associacao_de_municipios.sql")
    _insere_orgao(con, "14141414000114", TIPO_DA_0017)
    assert con.execute("SELECT count(*) FROM orgao WHERE tipo = %s", (TIPO_DA_0017,)).fetchone()[0] == 1


VOLTA_DA_0018 = db.PASTA_MIGRACOES / "volta" / "0018_cidades_do_consorcio_pelo_portal.sql"
IDA_DA_0018 = db.PASTA_MIGRACOES / "0018_cidades_do_consorcio_pelo_portal.sql"
FONTES_DO_PORTAL_NA_0018 = ("contrato_de_rateio_no_portal", "outro_contrato_no_portal")


def _insere_par(con, cnpj: str, ibge: str, fonte: str) -> None:
    with db.escrever(con):
        con.execute(f"INSERT INTO {TABELA_DA_0016} VALUES (%s, %s, %s, '2026-02-01', %s)", (cnpj, ibge, fonte, HORA_DA_0016))


def test_migracao_0018_vai_e_volta_e_de_onde_veio_passa_a_aceitar_as_duas_fontes_do_portal(banco_url, tmp_path):
    """A 0018 refaz a lista fechada de de_onde_veio com as duas fontes do Portal Nacional. Antes dela os dois valores são
    recusados, depois dela entram, os dois do TCE-MG continuam entrando, o valor inventado continua recusado, e nenhuma
    linha de orgao, de municipio nem da tabela das cidades muda. O arquivo de volta apaga só os pares do Portal e refaz a
    lista da versão 17, e a 0018 entra de novo depois dele."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 17)
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('44444444000144', '3106200', 'consorcio', "
                    "'Consórcio Intermunicipal de Exemplo')")
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES ('3100203', 'Abaeté', 'MG')")
    _insere_par(con, "44444444000144", "3106200", "contrato_de_rateio_no_tce_mg")
    for fonte in FONTES_DO_PORTAL_NA_0018:
        with pytest.raises(psycopg.errors.CheckViolation):
            _insere_par(con, "44444444000144", "3100203", fonte)
    orgaos = [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")]
    municipios = [dict(linha) for linha in con.execute("SELECT * FROM municipio ORDER BY ibge")]
    pares = [dict(linha) for linha in con.execute(f"SELECT * FROM {TABELA_DA_0016} ORDER BY 1, 2")]
    tabelas, visoes, colunas = _tabelas(con), db.visoes(con), db.colunas(con, TABELA_DA_0016)
    assert len(pares) == 1

    # A ida.
    assert _ate_a_27(db.migrar(con)) == [18, 19, 20, 21, 22, 23, 24, 25, 26, 27]  # a 0019 vem junto: migrar aplica todas as pendentes
    assert (_tabelas(con), db.visoes(con), db.colunas(con, TABELA_DA_0016)) == (sorted(tabelas + [TABELA_DA_0019, TABELA_DA_0021, TABELA_DA_0023, TABELA_DA_0024]), visoes,
                                                                                  colunas)
    assert [dict(linha) for linha in con.execute(f"SELECT * FROM {TABELA_DA_0016} ORDER BY 1, 2")] == pares
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert [dict(linha) for linha in con.execute("SELECT * FROM municipio ORDER BY ibge")] == municipios
    _insere_par(con, "44444444000144", "3100203", "contrato_de_rateio_no_portal")
    _insere_par(con, "11111111000111", "3100203", "outro_contrato_no_portal")
    _insere_par(con, "11111111000111", "3106200", "outro_contrato_no_tce_mg")   # os valores de antes continuam entrando
    with pytest.raises(psycopg.errors.CheckViolation):
        _insere_par(con, "22222222000122", "3106200", "site_do_consorcio")
    assert con.execute(f"SELECT COUNT(*), COUNT(DISTINCT de_onde_veio) FROM {TABELA_DA_0016}").fetchone()[:] == (4, 4)

    # A volta: a 0019 (a tabela do Tribunal) volta antes, porque o migrar a aplicou junto com a 0018, e da 0018 só os
    # pares do Portal saem.
    _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
    _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
    _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
    _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
    _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto e volta antes de todas
    _roda_o_arquivo(con, VOLTA_DA_0021)  # a 0021 veio junto e volta primeiro
    _roda_o_arquivo(con, VOLTA_DA_0019)
    _roda_o_arquivo(con, VOLTA_DA_0018)
    assert [tuple(linha) for linha in con.execute(f"SELECT cnpj_do_consorcio, ibge_da_cidade, de_onde_veio FROM "
                                                  f"{TABELA_DA_0016} ORDER BY 1, 2")] == [
        ("11111111000111", "3106200", "outro_contrato_no_tce_mg"), ("44444444000144", "3106200", "contrato_de_rateio_no_tce_mg")]
    for fonte in FONTES_DO_PORTAL_NA_0018:
        with pytest.raises(psycopg.errors.CheckViolation):
            _insere_par(con, "44444444000144", "3100203", fonte)
    assert [dict(linha) for linha in con.execute("SELECT * FROM orgao ORDER BY cnpj")] == orgaos
    assert [dict(linha) for linha in con.execute("SELECT * FROM municipio ORDER BY ibge")] == municipios
    assert (_tabelas(con), db.visoes(con)) == (tabelas, visoes)

    # E a ida de novo, por cima da volta.
    _roda_o_arquivo(con, IDA_DA_0018)
    _insere_par(con, "44444444000144", "3100203", "contrato_de_rateio_no_portal")
    assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0016}").fetchone()[0] == 3
    con.close()


VOLTA_DA_0020 = db.PASTA_MIGRACOES / "volta" / "0020_indice_dos_contratos_do_portal_por_orgao.sql"
VOLTA_DA_0021 = db.PASTA_MIGRACOES / "volta" / "0021_classificacao_do_contrato_potencial.sql"
TABELA_DA_0021 = "classificacao_do_contrato_potencial"
VOLTA_DA_0022 = db.PASTA_MIGRACOES / "volta" / "0022_versao_do_criterio_e_origem_da_classificacao.sql"
INDICE_DA_0020 = "idx_publicacao_contrato_do_portal_por_orgao_e_assinatura"


def _indices_da_publicacao(con) -> dict[str, str]:
    return {linha[0]: linha[1] for linha in con.execute(
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = 'publicacao' "
        "AND indexname NOT IN ('idx_publicacao_palavras_do_objeto', 'idx_publicacao_contrato_por_fornecedor_e_assinatura', "
        "'idx_publicacao_fila_da_prorrogacao', 'idx_publicacao_orgao_fora_da_chave', 'idx_publicacao_compra_em_aberto')"
        )}  # os índices da 0028, da 0035, da 0037 e da 0038 têm o teste deles


def test_migracao_0020_vai_e_volta_e_so_cria_o_indice_que_a_comparacao_do_tribunal_usa(banco_url, tmp_path):
    """A 0020 só cria o índice parcial (CNPJ e assinatura, só contrato do Portal) que a leitura dos candidatos da
    comparação do Tribunal usa: o plano dessa leitura passa por ele. Nenhuma tabela, visão ou coluna muda, e o arquivo de
    volta apaga só o índice."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 19)
    try:
        tabelas, visoes, colunas = _tabelas(con), db.visoes(con), db.colunas(con, "publicacao")
        antes = _indices_da_publicacao(con)
        assert INDICE_DA_0020 not in antes

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [20, 21, 22, 23, 24, 25, 26, 27]
        _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
        _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
        _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
        _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
        _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
        _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto, e volta antes da conferência da 0020
        _roda_o_arquivo(con, VOLTA_DA_0021)  # a 0021 veio junto, e volta antes da conferência da 0020
        depois = _indices_da_publicacao(con)
        assert set(depois) - set(antes) == {INDICE_DA_0020}
        assert "(cnpj_orgao, assinada_em)" in depois[INDICE_DA_0020]
        assert "fonte = 'pncp'" in depois[INDICE_DA_0020] and "etapa = 'contrato'" in depois[INDICE_DA_0020]
        assert (_tabelas(con), db.visoes(con), db.colunas(con, "publicacao")) == (tabelas, visoes, colunas)
        con.execute("SET enable_seqscan = off")
        # A busca dos candidatos da peça única, com o Portal como a outra fonte, anda por este índice.
        plano = con.execute("EXPLAIN (FORMAT JSON) " + comparacao_entre_fontes.consulta_dos_candidatos("pncp"),
                            {"cnpjs": ["18188243000111"], "de": ["2026-01-01"], "ate": ["2026-12-31"]}).fetchone()[0]
        con.execute("RESET enable_seqscan")
        assert INDICE_DA_0020 in json.dumps(plano)

        # A volta.
        _roda_o_arquivo(con, VOLTA_DA_0020)
        assert _indices_da_publicacao(con) == antes
    finally:
        con.close()


def test_migracao_0021_vai_e_volta_e_a_tabela_da_classificacao_nasce_vazia_sem_tocar_em_outra(banco_url, tmp_path):
    """A 0021 só cria a tabela classificacao_do_contrato_potencial, vazia, com a lista fechada de classificacao e a
    chave estrangeira para a publicacao. Nenhuma outra tabela, visão ou coluna muda, e o arquivo de volta apaga só a
    tabela."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 20)
    try:
        tabelas, visoes, colunas = _tabelas(con), db.visoes(con), db.colunas(con, "publicacao")
        assert TABELA_DA_0021 not in tabelas

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [21, 22, 23, 24, 25, 26, 27]
        _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
        _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
        _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
        _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
        _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
        _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto, e volta antes da conferência da 0021
        _roda_o_arquivo(con, VOLTA_DA_0022)  # a 0022 veio junto, e volta antes da conferência da 0021
        assert set(_tabelas(con)) - set(tabelas) == {TABELA_DA_0021}
        assert (db.visoes(con), db.colunas(con, "publicacao")) == (visoes, colunas)
        assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0021}").fetchone()[0] == 0
        hora = "2026-12-12T16:30:00-03:00"
        with db.escrever(con):
            con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, lido_em, atualizado_em) "
                        "VALUES ('pncp', '11111111000111-2-000321/2026', 'contrato', %s, %s)", (hora, hora))
            con.execute(f"INSERT INTO {TABELA_DA_0021} VALUES ('pncp', '11111111000111-2-000321/2026', 'rpps', "
                        "'gestão previdenciária', 'modulo', 0, NULL, 'agente-haiku', %s)", (hora,))
        for chave, classificacao in (("11111111000111-2-000321/2026", "talvez"), ("nao-existe", "fora")):
            with pytest.raises(Exception), db.escrever(con):  # noqa: B017 - o banco recusa a linha fora da regra
                con.execute(f"INSERT INTO {TABELA_DA_0021} VALUES ('pncp', %s, 'rpps', 'outro termo', %s, 0, "
                            "NULL, 'agente-haiku', %s)", (chave, classificacao, hora))

        # A volta.
        _roda_o_arquivo(con, VOLTA_DA_0021)
        assert (_tabelas(con), db.visoes(con), db.colunas(con, "publicacao")) == (tabelas, visoes, colunas)
    finally:
        con.close()


def test_migracao_0022_vai_e_volta_e_a_classificacao_passa_a_exigir_a_versao_do_criterio_e_a_origem(banco_url, tmp_path):
    """A 0022 só põe as colunas versao_do_criterio e origem na tabela da classificação, as duas obrigatórias. Nenhuma
    outra tabela, visão ou coluna muda, e o arquivo de volta tira só as duas colunas. Com linha já gravada a ida falha
    inteira, em vez de inventar a versão da linha antiga."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 21)
    try:
        tabelas, visoes, colunas = _tabelas(con), db.visoes(con), db.colunas(con, TABELA_DA_0021)
        hora = "2026-12-13T11:30:00-03:00"
        antiga = (f"INSERT INTO {TABELA_DA_0021} VALUES ('pncp', '11111111000111-2-000321/2026', 'rpps', "
                  "'gestão previdenciária', 'modulo', 0, NULL, 'agente-haiku', %s)")
        with db.escrever(con):
            con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, lido_em, atualizado_em) "
                        "VALUES ('pncp', '11111111000111-2-000321/2026', 'contrato', %s, %s)", (hora, hora))
            con.execute(antiga, (hora,))
        with pytest.raises(Exception):  # noqa: B017 - a linha sem versão segura a migração inteira
            db.migrar(con)
        assert (db.versao_atual(con), db.colunas(con, TABELA_DA_0021)) == (21, colunas)
        with db.escrever(con):
            con.execute(f"DELETE FROM {TABELA_DA_0021}")

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [22, 23, 24, 25, 26, 27]
        _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
        _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
        _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
        _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
        _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto e volta antes da 0023
        _roda_o_arquivo(con, VOLTA_DA_0023)  # a 0023 veio junto, e volta antes da conferência da 0022
        assert set(db.colunas(con, TABELA_DA_0021)) - set(colunas) == {"versao_do_criterio", "origem"}
        assert (_tabelas(con), db.visoes(con)) == (tabelas, visoes)
        nova = (f"INSERT INTO {TABELA_DA_0021} VALUES ('pncp', '11111111000111-2-000321/2026', 'rpps', %s, 'modulo', 0, "
                "NULL, 'agente-haiku', %s, %s, %s)")
        with db.escrever(con):
            con.execute(nova, ("gestão previdenciária", hora, "2026-12-13", "passada_grande"))
        for termo, versao, origem in (("termo a", None, "passada_grande"), ("termo b", "2026-12-13", None),
                                      ("termo c", "versao um", "passada_grande"), ("termo d", "2026-12-13", "Passada")):
            with pytest.raises(Exception), db.escrever(con):  # noqa: B017 - o banco recusa a linha fora da regra
                con.execute(nova, (termo, hora, versao, origem))

        # A volta.
        _roda_o_arquivo(con, VOLTA_DA_0022)
        assert (_tabelas(con), db.visoes(con), db.colunas(con, TABELA_DA_0021)) == (tabelas, visoes, colunas)
        assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0021}").fetchone()[0] == 1
    finally:
        con.close()


def test_migracao_0023_vai_e_volta_e_a_tabela_da_comparacao_entre_fontes_nasce_vazia_sem_tocar_na_publicacao(banco_url, tmp_path):
    """A 0023 só cria a tabela que liga o mesmo contrato lido em duas fontes, vazia, com a chave (fonte, chave_origem,
    outra_fonte) e sem chave estrangeira. Nenhuma outra tabela, visão ou coluna muda, nem as colunas da publicacao nem
    as da tabela do arquivo do tribunal, e o arquivo de volta apaga só a tabela."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 22)
    try:
        tabelas, visoes = _tabelas(con), db.visoes(con)
        colunas = (db.colunas(con, "publicacao"), db.colunas(con, TABELA_DA_0019))
        assert TABELA_DA_0023 not in tabelas

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [23, 24, 25, 26, 27]
        _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
        _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
        _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
        _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
        _roda_o_arquivo(con, VOLTA_DA_0024)  # a 0024 veio junto, e volta antes da conferência da 0023
        assert set(_tabelas(con)) - set(tabelas) == {TABELA_DA_0023}
        assert (db.visoes(con), (db.colunas(con, "publicacao"), db.colunas(con, TABELA_DA_0019))) == (visoes, colunas)
        assert db.colunas(con, TABELA_DA_0023) == ["fonte", "chave_origem", "outra_fonte", "resultado",
                                                   "chave_origem_na_outra_fonte", "regra_que_casou", "comparado_em"]
        assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0023}").fetchone()[0] == 0
        hora = "2026-12-15T10:00:00-03:00"
        nova = f"INSERT INTO {TABELA_DA_0023} VALUES (%s, %s, %s, %s, %s, %s, %s)"
        with db.escrever(con):  # nenhum dos dois contratos está na publicacao, e a comparação entra mesmo assim
            con.execute(nova, ("fonte_a", "9000001", "fonte_b", "tem", "B-1", "mesmo_valor", hora))
            con.execute(nova, ("fonte_a", "9000002", "fonte_b", "nao_tem", None, None, hora))
            con.execute(nova, ("fonte_a", "9000001", "fonte_c", "orgao_sem_cnpj", None, None, hora))  # outra fonte, outra linha
        for linha in (("fonte_a", "9000001", "fonte_b", "tem", "B-2", None, hora),          # a mesma chave duas vezes
                      ("fonte_a", "9000003", "fonte_a", "nao_tem", None, None, hora),        # comparada com ela mesma
                      ("fonte_a", "9000004", "fonte_b", "talvez", None, None, hora),         # resultado fora da lista
                      ("fonte_a", "9000005", "fonte_b", "nao_tem", "B-3", None, hora),       # ligação sem o resultado tem
                      ("fonte_a", "9000006", "fonte_b", "tem", "B-4", "mesmo_nome", hora),   # régua fora da lista
                      ("Fonte A", "9000007", "fonte_b", "nao_tem", None, None, hora),        # fonte fora do formato
                      ("fonte_a", "9000008", "fonte_b", "nao_tem", None, None, "15/12/2026")):
            with pytest.raises(Exception), db.escrever(con):  # noqa: B017 - o banco recusa a linha fora da regra
                con.execute(nova, linha)
        assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0023}").fetchone()[0] == 3

        # A volta.
        _roda_o_arquivo(con, VOLTA_DA_0023)
        assert (_tabelas(con), db.visoes(con)) == (tabelas, visoes)
        assert (db.colunas(con, "publicacao"), db.colunas(con, TABELA_DA_0019)) == colunas
    finally:
        con.close()


def test_migracao_0024_vai_e_volta_e_a_tabela_dos_termos_nasce_vazia_e_a_publicacao_ganha_a_data_da_rescisao(banco_url, tmp_path):
    """A 0024 cria a tabela dos aditivos e das rescisões de qualquer fonte, vazia, com a chave (fonte, tipo,
    chave_origem) e sem chave estrangeira, e põe na publicacao a coluna rescindido_em, vazia. Nenhuma linha da
    publicacao muda, e o arquivo de volta tira a coluna e a tabela."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 23)
    try:
        tabelas, visoes = _tabelas(con), db.visoes(con)
        colunas = (db.colunas(con, "publicacao"), db.colunas(con, TABELA_DA_0019), db.colunas(con, TABELA_DA_0023))
        hora = "2026-12-15T10:00:00-03:00"
        with db.escrever(con):
            con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, cancelada, lido_em, atualizado_em) "
                        "VALUES ('fonte_a', '9000001', 'contrato', 0, %s, %s)", (hora, hora))

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [24, 25, 26, 27]  # a 0025 vem junto
        assert set(_tabelas(con)) - set(tabelas) == {TABELA_DA_0024}
        assert db.visoes(con) == visoes
        assert db.colunas(con, "publicacao") == [*colunas[0], "rescindido_em", *COLUNAS_DA_0025, *COLUNAS_DA_0030]
        # a 0027 veio junto e pôs as duas colunas da unidade no fim da tabela do Tribunal
        assert (db.colunas(con, TABELA_DA_0019), db.colunas(con, TABELA_DA_0023)) == (
            [*colunas[1], "unidade_codigo", "unidade"], colunas[2])
        assert db.colunas(con, TABELA_DA_0024) == [
            "fonte", "tipo", "chave_origem", "chave_origem_do_contrato", "numero", "tipo_na_fonte", "alteracao_de_valor",
            "valor", "assinado_em", "novo_fim_da_vigencia", "rescindido_em", "ano_do_arquivo", "lido_em", "atualizado_em",
            "descricao"]  # a 0033 veio junto e pôs a descricao no fim
        assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0024}").fetchone()[0] == 0
        assert con.execute("SELECT rescindido_em FROM publicacao WHERE chave_origem = '9000001'").fetchone()[0] is None
        nova = (f"INSERT INTO {TABELA_DA_0024} (fonte, tipo, chave_origem, chave_origem_do_contrato, novo_fim_da_vigencia, "
                "rescindido_em, lido_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)")
        with db.escrever(con):  # o contrato 9000002 não está na publicacao, e o termo dele entra mesmo assim
            con.execute(nova, ("fonte_a", "aditivo", "1", "9000001", "2202-11-22", None, hora, hora))  # a data sem teto
            con.execute(nova, ("fonte_a", "aditivo", "2", "9000002", None, None, hora, hora))
            con.execute(nova, ("fonte_a", "rescisao", "1", "9000001", None, "2026-09-15", hora, hora))  # a mesma chave, outro tipo
            con.execute(nova, ("fonte_b", "aditivo", "1", "9000001", "2027-01-31", None, hora, hora))   # a mesma chave, outra fonte
        for linha in (("fonte_a", "aditivo", "1", "9000001", None, None, hora, hora),             # a mesma chave duas vezes
                      ("fonte_a", "outro", "3", "9000001", None, None, hora, hora),               # tipo fora da lista
                      ("fonte_a", "aditivo", "4", "", None, None, hora, hora),                    # sem a chave do contrato
                      ("fonte_a", "aditivo", "5", "9000001", None, "2026-09-15", hora, hora),     # data de rescisão no aditivo
                      ("fonte_a", "rescisao", "6", "9000001", "2027-01-31", None, hora, hora),    # data nova na rescisão
                      ("fonte_a", "aditivo", "7", "9000001", "31/01/2027", None, hora, hora),     # data fora do formato
                      ("fonte_a", "aditivo", "8", "9000001", None, None, "15/12/2026", hora)):
            with pytest.raises(Exception), db.escrever(con):  # noqa: B017 - o banco recusa a linha fora da regra
                con.execute(nova, linha)
        assert con.execute(f"SELECT COUNT(*) FROM {TABELA_DA_0024}").fetchone()[0] == 4
        with pytest.raises(Exception), db.escrever(con):  # noqa: B017 - a data da rescisão na publicacao também é conferida
            con.execute("UPDATE publicacao SET rescindido_em = '15/09/2026' WHERE chave_origem = '9000001'")

        # A volta.
        _volta_da_0036_e_da_0030(con)  # a 0030 veio junto e volta primeiro
        _roda_o_arquivo(con, VOLTA_DA_0027)  # a 0027 veio junto e volta antes da 0026
        _roda_o_arquivo(con, VOLTA_DA_0026)  # a 0026 veio junto e volta antes da 0025
        _roda_o_arquivo(con, VOLTA_DA_0025)  # a 0025 veio junto e volta antes da 0024
        _roda_o_arquivo(con, VOLTA_DA_0024)
        assert (_tabelas(con), db.visoes(con)) == (tabelas, visoes)
        assert (db.colunas(con, "publicacao"), db.colunas(con, TABELA_DA_0019), db.colunas(con, TABELA_DA_0023)) == colunas
        assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 1
    finally:
        con.close()


def test_migracao_0025_vai_e_volta_e_a_publicacao_ganha_seis_colunas_vazias_que_servem_a_qualquer_fonte(banco_url, tmp_path):
    """A 0025 põe na publicacao as seis colunas que só uma fonte publica (o ano do exercício, a chave do órgão na fonte,
    a natureza do objeto, o veículo, o valor empenhado e o valor pago), vazias na linha que já existia. Nenhuma tabela
    nasce, nenhuma outra coluna da linha muda, o banco recusa o valor fora da regra, e o arquivo de volta tira as seis."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 24)
    try:
        tabelas, visoes, colunas = _tabelas(con), db.visoes(con), db.colunas(con, "publicacao")
        hora = "2026-12-15T12:00:00-03:00"
        with db.escrever(con):
            con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, cancelada, lido_em, atualizado_em) "
                        "VALUES ('fonte_a', '9000001', 'contrato', 0, %s, %s)", (hora, hora))
        antes = dict(con.execute("SELECT * FROM publicacao").fetchone())

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [25, 26, 27]  # a 0026 vem junto
        assert (_tabelas(con), db.visoes(con)) == (tabelas, visoes)
        assert db.colunas(con, "publicacao") == [*colunas, *COLUNAS_DA_0025, *COLUNAS_DA_0030]
        linha = dict(con.execute("SELECT * FROM publicacao").fetchone())
        assert [linha.pop(coluna) for coluna in COLUNAS_DA_0025] == [None] * 6  # vazias na linha que já existia
        assert [linha.pop(coluna) for coluna in COLUNAS_DA_0030] == [None] * 3  # as da 0030 e a da 0036 também
        assert linha == antes                                                    # e o resto da linha não mudou
        with db.escrever(con):  # a fonte de nome qualquer grava as seis
            con.execute("UPDATE publicacao SET ano_do_exercicio = 2026, chave_do_orgao_na_fonte = '4321', "
                        "natureza_do_objeto = '2 - COMPRAS E SERVIÇOS', veiculo_de_publicacao = 'DIÁRIO OFICIAL', "
                        "valor_empenhado = 60000, valor_pago = 0 WHERE chave_origem = '9000001'")
        for errado in ("ano_do_exercicio = 1999", "ano_do_exercicio = 2101", "chave_do_orgao_na_fonte = ''",
                       "valor_empenhado = -1", "valor_pago = -0.01"):
            with pytest.raises(Exception), db.escrever(con):  # noqa: B017 - o banco recusa o valor fora da regra
                con.execute(f"UPDATE publicacao SET {errado} WHERE chave_origem = '9000001'")
        gravada = con.execute(f"SELECT {', '.join(COLUNAS_DA_0025)} FROM publicacao WHERE chave_origem = '9000001'").fetchone()
        assert tuple(gravada) == (2026, "4321", "2 - COMPRAS E SERVIÇOS", "DIÁRIO OFICIAL", 60000.0, 0.0)

        # A volta.
        _roda_o_arquivo(con, VOLTA_DA_0026)
        _roda_o_arquivo(con, VOLTA_DA_0025)
        assert (_tabelas(con), db.visoes(con), db.colunas(con, "publicacao")) == (tabelas, visoes, [*colunas, *COLUNAS_DA_0030])
        depois_da_volta = dict(con.execute("SELECT * FROM publicacao").fetchone())
        assert [depois_da_volta.pop(coluna) for coluna in COLUNAS_DA_0030] == [None] * 3
        assert depois_da_volta == antes
    finally:
        con.close()


INDICE_DA_0026 = "idx_publicacao_contrato_por_cidade_fornecedor_e_assinatura"


def test_migracao_0026_vai_e_volta_e_so_cria_o_indice_da_busca_por_cidade_e_fornecedor(banco_url, tmp_path):
    """A 0026 só cria o índice (fonte, cidade, fornecedor e assinatura, só contrato) que a busca do contrato de órgão sem
    CNPJ usa, para qualquer fonte procurada. Nenhuma tabela, visão ou coluna muda, e a volta apaga só o índice."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 25)
    try:
        tabelas, visoes, colunas = _tabelas(con), db.visoes(con), db.colunas(con, "publicacao")
        antes = _indices_da_publicacao(con)
        assert INDICE_DA_0026 not in antes

        # A ida.
        assert _ate_a_27(db.migrar(con)) == [26, 27]
        depois = _indices_da_publicacao(con)
        assert set(depois) - set(antes) == {INDICE_DA_0026}
        assert "(fonte, ibge, fornecedor_cnpj, assinada_em)" in depois[INDICE_DA_0026]
        assert "etapa = 'contrato'" in depois[INDICE_DA_0026] and "pncp" not in depois[INDICE_DA_0026]
        assert (_tabelas(con), db.visoes(con), db.colunas(con, "publicacao")) == (tabelas, visoes, [*colunas, *COLUNAS_DA_0030])
        con.execute("SET enable_seqscan = off")
        for outra_fonte in ("pncp", "fonte_c"):  # o mesmo índice serve a fonte procurada de qualquer nome
            plano = con.execute(
                "EXPLAIN (FORMAT JSON) " + comparacao_entre_fontes.consulta_dos_candidatos_sem_cnpj(outra_fonte),
                {"cidades": ["3123601"], "fornecedores": ["11222333000181"], "de": ["2026-01-01"],
                 "ate": ["2026-12-31"]}).fetchone()[0]
            assert INDICE_DA_0026 in json.dumps(plano), outra_fonte
        con.execute("RESET enable_seqscan")

        # A volta.
        _roda_o_arquivo(con, VOLTA_DA_0026)
        assert _indices_da_publicacao(con) == antes
    finally:
        con.close()


def test_migracao_0032_grava_no_banco_o_registro_das_consultas_lentas(banco_url):
    """A 0032 grava no próprio banco o registro de toda consulta acima de 1 s e de toda espera longa por trava, e a conexão
    aberta depois dela já nasce com os dois valores, sem reiniciar o Postgres. A volta não roda aqui, porque o valor vale
    para o banco contato_teste inteiro e os outros trabalhadores do pytest o leem ao mesmo tempo."""
    con = db.conectar("venda", banco_url)
    try:
        valores = con.execute(
            "SELECT s.setconfig FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase "
            "WHERE d.datname = current_database() AND s.setrole = 0").fetchone()[0]
        assert {"log_min_duration_statement=1000", "log_lock_waits=on"} <= set(valores)
    finally:
        con.close()
    with psycopg.connect(banco_url) as nova:
        assert nova.execute("SHOW log_min_duration_statement").fetchone()[0] == "1s"
        assert nova.execute("SHOW log_lock_waits").fetchone()[0] == "on"


def test_migracao_0033_aceita_a_apostila_e_a_volta_so_apaga_as_apostilas(banco_url):
    """A 0033 alarga a regra do tipo de termo_do_contrato e cria a descricao. A volta tira as apostilas e a coluna, deixa o
    aditivo como estava, e a ida de novo passa."""
    ida = db.PASTA_MIGRACOES / "0033_apostila_como_terceiro_tipo_de_termo.sql"
    con = db.conectar("venda", banco_url)
    grava = ("INSERT INTO termo_do_contrato (fonte, tipo, chave_origem, chave_origem_do_contrato, lido_em, atualizado_em) "
             "VALUES ('tce_mg', %s, '1', '10', %s, %s)")
    hora = "2026-12-23T13:00:00-03:00"
    try:
        with db.escrever(con):
            con.execute(grava, ("aditivo", hora, hora))
            con.execute(grava, ("apostila", hora, hora))
        with pytest.raises(psycopg.errors.CheckViolation), db.escrever(con):
            con.execute(grava, ("outro", hora, hora))
        _roda_o_arquivo(con, ida.parent / "volta" / ida.name)
        assert [linha[0] for linha in con.execute("SELECT tipo FROM termo_do_contrato")] == ["aditivo"]
        with pytest.raises(psycopg.errors.CheckViolation), db.escrever(con):
            con.execute(grava, ("apostila", hora, hora))
        _roda_o_arquivo(con, ida)
        with db.escrever(con):
            con.execute(grava, ("apostila", hora, hora))
        assert {linha[0] for linha in con.execute("SELECT descricao FROM termo_do_contrato")} == {None}
    finally:
        con.close()
