"""Migrações e trava (roadmap 1.5): o esquema aplica do zero e só uma vez, dois processos escrevendo juntos
esperam a trava consultiva em vez de cair, e dois processos abrindo um banco novo ao mesmo tempo aplicam cada
migração uma vez só. Os processos são de verdade (subprocess), não threads, e desde 05/11/2026 (fase 1 do porte)
escrevem no mesmo esquema do Postgres de teste, pela URL que a fixture banco_url dá."""
from pathlib import Path
import subprocess
import sys

import pytest

from contato import db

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
    assert db.migrar(con) == []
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
    tabela compra. A 0012 (11/12/2026) troca o nome de duas tabelas: publicacao_produto vira contrato_potencial e
    leitura_fonte vira progresso_da_leitura_por_data_e_fonte."""
    con = db.conectar("venda", banco_url)
    assert db.versao_atual(con) == 12
    nomes = [linha[0] for linha in con.execute("SELECT nome FROM schema_version ORDER BY versao")]
    assert nomes == ["init", "pessoa_uf", "compra", "bloqueio_pausa_canal", "mensagem_produto", "publicacao",
                     "publicacao_contrato", "publicacao_produto", "situacao_do_orgao", "compra_para_publicacao", "apaga_compra",
                     "nomes_das_tabelas"]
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


def test_a_0005_poe_o_produto_na_mensagem_que_ja_existe_sem_mudar_a_linha(banco_url, tmp_path):
    """A mensagem gravada até a 0004 ganha a coluna produto nula, e o banco só aceita o produto na grafia do catálogo
    (minúsculas, dígitos e sublinhado, com 2 caracteres ou mais), a mesma regra de oportunidade.produto."""
    antigas = tmp_path / "migrations"
    antigas.mkdir()
    for _numero, _nome, arquivo in db.listar_migracoes()[:4]:
        (antigas / arquivo.name).write_text(arquivo.read_text(encoding="utf-8"), encoding="utf-8")
    con = db.conectar("venda", banco_url, pasta_migracoes=antigas)
    assert db.versao_atual(con) == 4
    assert "produto" not in db.colunas(con, "mensagem")
    _base(con)
    insere = (
        "INSERT INTO mensagem (id, chave_envio, porta_id, passo, texto, gerado_por, criada_em{coluna}) "
        "VALUES (%s, %s, 1, 'primeira', 'Bom dia.', 'molde', '2026-11-17T09:00:00-03:00'{valor})"
    )
    with db.escrever(con):
        con.execute(
            "INSERT INTO porta (id, cnpj_orgao, canal, endereco, setor, origem) "
            "VALUES (1, '11111111000111', 'email', 'atendimento@exemplo.mg.gov.br', 'atendimento', 'receita')"
        )
        con.execute(insere.format(coluna="", valor=""), (1, "a" * 64))
    assert db.migrar(con) == [5, 6, 7, 8, 9, 10, 11, 12]  # da 0006 à 0012 vêm junto: migrar aplica todas as pendentes
    assert db.versao_atual(con) == 12
    assert tuple(con.execute("SELECT produto, texto, estado FROM mensagem WHERE id = 1").fetchone()) == (None, "Bom dia.", "fila")
    with db.escrever(con):
        con.execute(insere.format(coluna=", produto", valor=", 'camara'"), (2, "b" * 64))
        con.execute(insere.format(coluna=", produto", valor=", NULL"), (3, "c" * 64))
    for numero, errado in enumerate(("Atendimento Novo", "câmara", "a", "", "camara-municipal"), start=4):
        with pytest.raises(db.IntegrityError), db.escrever(con):
            con.execute(insere.format(coluna=", produto", valor=", %s"), (numero, f"{numero:x}" * 64, errado))
    produtos = [linha[0] for linha in con.execute("SELECT produto FROM mensagem ORDER BY id")]
    assert produtos == [None, "camara", None]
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


def test_apagar_a_pessoa_apaga_portas_mensagens_e_respostas(banco_url):
    """O prazo de guarda do partido (pessoa.eliminar_em): um DELETE em pessoa leva tudo o que é dela."""
    con = db.conectar("partido", banco_url)
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, ibge, nome, papel_publico, fonte, eliminar_em) VALUES (5, '3106200', 'Caio', 'nao_eleito', 'tse_2024', '2026-12-01')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (9, 5, 'instagram', 'caio.exemplo', 'tse_2024')")
        con.execute(
            "INSERT INTO mensagem (id, chave_envio, porta_id, passo, texto, gerado_por, criada_em) "
            "VALUES (3, %s, 9, 'primeira', 'Oi', 'modelo', '2026-10-23T10:00:00-03:00')",
            ("a" * 64,),
        )
        con.execute("INSERT INTO resposta (mensagem_id, porta_id, texto, recebida_em, classe) VALUES (3, 9, 'nao', '2026-10-24T10:00:00-03:00', 'nao')")
    with db.escrever(con):
        con.execute("DELETE FROM pessoa WHERE eliminar_em <= '2026-12-01'")
    for tabela in ("pessoa", "porta", "mensagem", "resposta"):
        assert con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0] == 0, tabela
    con.close()


def test_o_gatilho_da_resposta_recusa_a_porta_de_outro_dono(banco_url):
    """Os gatilhos em plpgsql: a resposta casada só entra pela porta da mensagem ou por outra porta da mesma pessoa."""
    con = db.conectar("venda", banco_url)
    _base(con)
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) VALUES (1, '11111111000111', 'Ana', 'secretario', 'pncp')")
        con.execute("INSERT INTO pessoa (id, cnpj_orgao, nome, papel_publico, fonte) VALUES (2, '11111111000111', 'Bia', 'diretor', 'pncp')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (1, 1, 'email', 'ana@x.gov.br', 'pncp')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (2, 1, 'email', 'ana.outra@x.gov.br', 'pncp')")
        con.execute("INSERT INTO porta (id, pessoa_id, canal, endereco, origem) VALUES (3, 2, 'email', 'bia@x.gov.br', 'pncp')")
        con.execute(
            "INSERT INTO mensagem (id, chave_envio, porta_id, passo, texto, gerado_por, criada_em) "
            "VALUES (1, %s, 1, 'primeira', 'Oi', 'modelo', '2026-10-23T10:00:00-03:00')",
            ("b" * 64,),
        )
        con.execute("INSERT INTO resposta (mensagem_id, porta_id, texto, recebida_em) VALUES (1, 2, 'da outra porta dela', '2026-10-24T10:00:00-03:00')")
    with pytest.raises(db.IntegrityError), db.escrever(con):
        con.execute("INSERT INTO resposta (mensagem_id, porta_id, texto, recebida_em) VALUES (1, 3, 'de outra pessoa', '2026-10-24T10:00:00-03:00')")
    with pytest.raises(db.IntegrityError), db.escrever(con):
        con.execute("UPDATE resposta SET porta_id = 3 WHERE mensagem_id = 1")
    assert con.execute("SELECT COUNT(*) FROM resposta").fetchone()[0] == 1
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


def test_visoes_de_batimento_calendario_e_gargalo(banco_url):
    con = db.conectar("venda", banco_url)
    _base(con)
    with db.escrever(con):
        con.execute(
            "INSERT INTO meta (chave, valor) VALUES ('calendario.inicio_onda_1', '2026-11-30') "
            "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor"
        )
        con.execute("UPDATE municipio SET onda = 1, nota = 8.5 WHERE ibge = '3106200'")
        for produto in ("atendimento", "ouvidoria"):
            con.execute(
                "INSERT INTO oportunidade (cnpj_orgao, produto, etapa, reuniao_pedida_em, criada_em) "
                "VALUES ('11111111000111', %s, 'reuniao', '2026-12-02T15:00:00-03:00', '2026-11-30T09:00:00-03:00')",
                (produto,),
            )
        for i, estado in enumerate(["ok", "falhou", "falhou"]):
            con.execute(
                "INSERT INTO runs (job, run_id, inicio, fim, estado) VALUES ('vazio', %s, %s, %s, %s)",
                (f"{i:032x}", f"2026-10-2{i}T06:50:00-03:00", f"2026-10-2{i}T06:50:01-03:00", estado),
            )
    calendario = con.execute("SELECT semana_venda, fim_janela, liberado_partido_em FROM calendario_cidade").fetchone()
    assert tuple(calendario) == ("2026-11-30", "2027-01-29", "2027-04-29")
    # o mesmo órgão pediu reunião para dois produtos: o gargalo conta uma visita, não duas
    assert tuple(con.execute("SELECT semana, oportunidades_quentes FROM gargalo").fetchone()) == ("2026-11-30", 1)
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
    assert db.migrar(con) == [11, 12]  # a 0012, que troca o nome de duas tabelas, vem junto
    assert db.versao_atual(con) == 12
    assert con.execute("SELECT to_regclass('compra')").fetchone()[0] is None  # a tabela antiga saiu
    assert [dict(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY chave_origem")] == antes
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


def test_migracao_0012_troca_o_nome_de_duas_tabelas_e_o_nome_antigo_continua_respondendo(banco_url, tmp_path):
    """A 0012 dá às tabelas publicacao_produto e leitura_fonte os nomes contrato_potencial e
    progresso_da_leitura_por_data_e_fonte, sem tocar em nenhuma linha. O nome antigo fica como visão de uma tabela só,
    que lê e grava na tabela de nome novo, com as mesmas permissões que a tabela já tinha."""
    con = _banco_ate_a_versao(banco_url, tmp_path, 11)
    hora = "2026-12-07T10:00:00-03:00"
    papel = "contato_teste_migracao_0012"
    chave = "11111111000111-1-000001/2026"
    colunas = "fonte, lista, pedaco, etapa, modalidade, dia, total_fonte, total_gravado, primeira_leitura_em, lido_em"
    # A gravação do código antigo, que ainda roda entre a migração e a troca do pacote da função do banco.
    grava_leitura = (f"INSERT INTO leitura_fonte ({colunas}) VALUES ('pncp', 'compra/8', %s, 'compra', 8, %s, 10, %s, %s, %s) "
                     "ON CONFLICT (fonte, lista, pedaco) DO UPDATE SET total_gravado = EXCLUDED.total_gravado")
    with db.escrever(con):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, objeto, lido_em, atualizado_em) "
                    "VALUES ('pncp', %s, 'compra', 'Sistema de ouvidoria', %s, %s)", (chave, hora, hora))
        con.execute("INSERT INTO publicacao_produto (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                    "VALUES ('pncp', %s, 'ouvidoria', 'ouvidoria', 'especifico', %s)", (chave, hora))
        con.execute(grava_leitura, ("2026-12-06", "2026-12-06", 7, hora, hora))
        if con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone() is None:
            con.execute(f"CREATE ROLE {papel}")
        con.execute(f"GRANT SELECT, INSERT, UPDATE ON leitura_fonte, publicacao_produto TO {papel}")
    marcas = [dict(linha) for linha in con.execute("SELECT * FROM publicacao_produto")]
    leituras = [dict(linha) for linha in con.execute("SELECT * FROM leitura_fonte")]
    publicacoes = [dict(linha) for linha in con.execute("SELECT * FROM publicacao")]
    assert db.migrar(con) == [12]
    novas = ("contrato_potencial", "progresso_da_leitura_por_data_e_fonte")
    antigas = ("publicacao_produto", "leitura_fonte")
    assert set(novas) <= set(db.tabelas(con))
    assert set(antigas).isdisjoint(db.tabelas(con))
    assert set(antigas) <= set(db.visoes(con))
    assert [dict(linha) for linha in con.execute("SELECT * FROM contrato_potencial")] == marcas
    assert [dict(linha) for linha in con.execute(f"SELECT * FROM {novas[1]}")] == leituras
    assert (len(marcas), len(leituras)) == (1, 1)
    assert [dict(linha) for linha in con.execute("SELECT * FROM publicacao")] == publicacoes  # a publicacao não foi tocada
    with db.escrever(con):
        con.execute(grava_leitura, ("2026-12-06", "2026-12-06", 9, hora, hora))  # o dia que já tinha linha
        con.execute(grava_leitura, ("2026-12-07", "2026-12-07", 3, hora, hora))  # um dia novo
    lidas = con.execute(f"SELECT pedaco, total_gravado FROM {novas[1]} ORDER BY pedaco")
    assert [tuple(linha) for linha in lidas] == [("2026-12-06", 9), ("2026-12-07", 3)]
    restricoes = {linha[0] for linha in con.execute(
        "SELECT conname FROM pg_constraint WHERE conrelid IN (%s::regclass, %s::regclass)", novas)}
    assert {"contrato_potencial_pkey", "progresso_da_leitura_por_data_e_fonte_pkey"} <= restricoes
    assert [nome for nome in restricoes if nome.startswith(antigas)] == []
    assert con.execute("SELECT to_regclass('idx_contrato_potencial_produto')").fetchone()[0] is not None
    assert con.execute("SELECT to_regclass('idx_publicacao_produto_produto')").fetchone()[0] is None
    for nome in novas + antigas:
        for privilegio in ("SELECT", "INSERT", "UPDATE"):
            pode = con.execute("SELECT has_table_privilege(%s, %s, %s)", (papel, nome, privilegio)).fetchone()[0]
            assert pode is True, (nome, privilegio)
    assert con.execute("SELECT has_table_privilege(%s, 'leitura_fonte', 'DELETE')", (papel,)).fetchone()[0] is False
    con.close()
