"""A data de publicação da fonte que só diz o dia entra na coluna comum publicada_em (15/12/2026).

O arquivo de tribunal traz o dia em que o órgão publicou o contrato no diário dele (dat_publicacao, coluna publicado_em
da tabela do arquivo). Até aqui esse dia ficava só na tabela do arquivo, e o contrato de tribunal chegava à publicacao
sem data de publicação. A fixture é a mesma de tests/test_tce_mg.py: a cidade de Natércia, com 5 contratos.
"""
from pathlib import Path

from contato import classificacao_do_contrato, db, medicao, tce_mg
from contato.lambdas import banco

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tce_mg" / "dt=2026-12-11"
IBGE = "3144409"
CHAVES = ["3822422", "3979694", "3980434", "4026477", "4026483"]


def _carregado(con):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, 'Natércia', 'MG')", (IBGE,))
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('18188243000111', %s, 'prefeitura', 'MUNICIPIO DE NATERCIA')",
                    (IBGE,))
    tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)


def _do_arquivo(con):
    return {linha[0]: linha[1] for linha in con.execute(
        f"SELECT numero_sequencial_no_tribunal, publicado_em FROM {tce_mg.TABELA}").fetchall()}


def _da_tabela_comum(con):
    return {linha[0]: linha[1] for linha in con.execute(
        "SELECT chave_origem, publicada_em FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,)).fetchall()}


def test_o_dia_entra_no_formato_da_coluna_de_hora_sem_mudar_o_dia_e_o_vazio_fica_vazio(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        linhas = con.execute(
            f"SELECT d, {db.dia_em_coluna_de_hora('d')} AS hora, contato_hora_valida({db.dia_em_coluna_de_hora('d')}) AS cabe "
            "FROM (VALUES ('2026-03-05'), ('1999-12-31'), ('2031-01-01'), (NULL)) v(d) ORDER BY d NULLS LAST").fetchall()
        assert [tuple(linha) for linha in linhas] == [
            ("1999-12-31", "1999-12-31T00:00:00-03:00", True),
            ("2026-03-05", "2026-03-05T00:00:00-03:00", True),
            ("2031-01-01", "2031-01-01T00:00:00-03:00", True),
            (None, None, False)]
        assert all(linha[1] is None or linha[1][:10] == linha[0] for linha in linhas)  # o dia é substr(coluna, 1, 10)
    finally:
        con.close()


def test_o_contrato_gravado_chega_a_tabela_comum_com_o_dia_de_publicacao_do_arquivo(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        _carregado(con)
        do_arquivo, comuns = _do_arquivo(con), _da_tabela_comum(con)
        assert sorted(do_arquivo) == sorted(comuns) == CHAVES
        assert all(dia is not None for dia in do_arquivo.values())  # o recorte traz a data nos 5 contratos
        assert comuns == {chave: dia + "T00:00:00-03:00" for chave, dia in do_arquivo.items()}
        # o banco aceita a coluna inteira: a regra de formato da publicada_em vale para a linha de qualquer fonte
        assert con.execute("SELECT bool_and(contato_hora_valida(publicada_em)) FROM publicacao WHERE fonte = %s",
                           (tce_mg.FONTE,)).fetchone()[0] is True
        # a tabela do arquivo fica como estava, só com o dia
        assert all(len(dia) == 10 for dia in do_arquivo.values())
    finally:
        con.close()


def test_o_levar_de_novo_enche_a_data_de_quem_ja_estava_na_tabela_comum_sem_ela_e_leva_a_data_como_veio(banco_url):
    """Na nuvem os contratos de tribunal já estão na publicacao sem data de publicação, levados antes desta mudança.
    O levar de novo troca a linha e enche a data. A data vai como veio: a futura, a antiga e a vazia não são mexidas."""
    con = db.conectar("venda", banco_url)
    try:
        _carregado(con)
        vazia, futura, antiga, antes_do_corte, recente = CHAVES
        with db.escrever(con):
            # como está na nuvem hoje: a linha na tabela comum sem a data
            con.execute("UPDATE publicacao SET publicada_em = NULL WHERE fonte = %s", (tce_mg.FONTE,))
            for chave, dia in ((vazia, None), (futura, "2031-01-01"), (antiga, "1999-12-31"),
                               (antes_do_corte, "2025-12-09"), (recente, "2025-12-10")):
                con.execute(f"UPDATE {tce_mg.TABELA} SET publicado_em = %s WHERE numero_sequencial_no_tribunal = %s",
                            (dia, chave))
        assert set(_da_tabela_comum(con).values()) == {None}
        resposta = banco.executar(con, "contratos_do_tribunal.levar_para_a_tabela_comum", {})
        assert (resposta["levados"], resposta["proxima"]) == (5, None)
        assert _da_tabela_comum(con) == {
            vazia: None, futura: "2031-01-01T00:00:00-03:00", antiga: "1999-12-31T00:00:00-03:00",
            antes_do_corte: "2025-12-09T00:00:00-03:00", recente: "2025-12-10T00:00:00-03:00"}
        assert con.execute("SELECT COUNT(*) FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,)).fetchone()[0] == 5

        # Quem lê a coluna comum lê a data da fonte nova sem mudança no leitor.
        # 1- a medição de atraso por fonte (a prova na nuvem): só o contrato sem data no arquivo fica sem data na base
        atraso = medicao.atraso_de_publicacao(con, fonte=tce_mg.FONTE)
        assert atraso["sem_data_de_publicacao_na_base_inteira"] == 1
        assert sum(atraso["histograma"].values()) + atraso["sem_data_de_assinatura"] == 4
        fatia = medicao.atraso_de_publicacao(con, fonte=tce_mg.FONTE, publicada_de="2025-12-10", publicada_ate="2025-12-11")
        assert sum(fatia["histograma"].values()) + fatia["sem_data_de_assinatura"] == 1  # o dia inteiro cabe na fatia do dia
        # 2- a condição da fila do modelo forte, como o código a tem hoje (publicada antes de 10/12/2025 fica fora, e a
        #    linha sem data fica dentro). Se o corte vale para o contrato de tribunal é pergunta aberta, e este teste só
        #    mostra que a data levada é lida pela mesma condição que lê a do Portal.
        fora = con.execute("SELECT p.chave_origem FROM publicacao p WHERE p.fonte = %s AND NOT "
                           + classificacao_do_contrato.O_MODELO_FORTE_LE + " ORDER BY 1", (tce_mg.FONTE,)).fetchall()
        assert sorted(linha[0] for linha in fora) == sorted([antiga, antes_do_corte])
    finally:
        con.close()


def test_a_linha_do_portal_fica_com_a_hora_que_a_fonte_dela_disse(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        with db.escrever(con):
            con.execute(
                "INSERT INTO publicacao (fonte, chave_origem, etapa, publicada_em, lido_em, atualizado_em) "
                "VALUES ('pncp', 'A', 'contrato', '2026-07-21T14:32:10-03:00', %s, %s)", (db.agora_iso(), db.agora_iso()))
        _carregado(con)
        banco.executar(con, "contratos_do_tribunal.levar_para_a_tabela_comum", {})
        assert con.execute("SELECT publicada_em FROM publicacao WHERE fonte = 'pncp'").fetchone()[0] == "2026-07-21T14:32:10-03:00"
    finally:
        con.close()
