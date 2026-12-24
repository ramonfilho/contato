"""Os contratos do Tribunal de Contas de Minas na nuvem (contato/tce_mg.py, migração 0019, 12/12/2026).

A fixture em tests/fixtures/tce_mg/dt=2026-12-11/ é um recorte do download real de 11/12/2026: a cidade de Natércia
(3144409) com 6 linhas de contrato (5 contratos, um declarado duas vezes), 1 aditivo, 1 rescisão, 6 contratados (um
deles pessoa física, com o documento mascarado como o Tribunal publica) e os 2 órgãos. O signatário e o
representante foram apagados do recorte, e o orgaoResp.csv não entrou, porque dado de pessoa não entra no
repositório. Um objeto ganhou aspas duplas de propósito, para provar a leitura sem tratar aspas.
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from pathlib import Path

import pytest

from contato import db, tce_mg, termo_do_contrato
from contato.envio_de_fonte_fechada import S3PeloAws
from contato.fonte_fechada import ManifestoIncompleto
from contato.lambdas import EventoInvalido, banco
from tests.fonte_fechada_apoio import S3Falso, no_balde

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tce_mg" / "dt=2026-12-11"
PACOTE = FIXTURE / "SICOM.2026.todos_municipios.contrato.zip"
ORGAOS = FIXTURE / "SICOM.2026.todos_municipios.orgao.zip"
IBGE = "3144409"
CNPJ_PREFEITURA = "18188243000111"
CNPJ_CAMARA = "01642394000154"
MASCARA_DE_CPF = re.compile(r"\d{3}\*\*\*\d{3}\*\*")


def _linhas():
    orgaos = tce_mg.ler_orgaos(ORGAOS)
    cidades = list(tce_mg.ler_contratos(PACOTE, "2026-12-11", orgaos))
    assert len(cidades) == 1
    ibge, ano, linhas, no_csv = cidades[0]
    return ibge, ano, {linha["numero_sequencial_no_tribunal"]: linha for linha in linhas}, no_csv


def test_le_a_cidade_inteira_sem_aspas_sem_repetir_e_sem_dado_de_pessoa():
    ibge, ano, por_chave, no_csv = _linhas()
    assert (ibge, ano, no_csv) == (IBGE, 2026, 6)
    assert sorted(por_chave) == ["3822422", "3979694", "3980434", "4026477", "4026483"]
    # A aspa dupla dentro do objeto não emenda linhas nem some.
    assert por_chave["3980434"]["objeto"] == 'AQUISICAO DE "KITS" ESCOLARES, CONFORME EDITAL'
    # O contrato declarado duas vezes fica com a última linha.
    assert por_chave["4026483"]["objeto"].endswith("(DECLARADO DE NOVO)")
    # O órgão vem do arquivo de órgãos, e o tipo vira o vocabulário da tabela orgao.
    assert por_chave["3979694"]["tipo_do_orgao"] == "prefeitura"
    assert por_chave["3979694"]["nome_do_orgao"] == "PREFEITURA MUNICIPAL DE NATÉRCIA"
    assert por_chave["3979694"]["tipo_do_orgao_no_tribunal"] == "02 - PREFEITURA MUNICIPAL"
    assert por_chave["3822422"]["tipo_do_orgao"] == "camara"
    # Datas em AAAA-MM-DD, valor em número, o aditivo contado e a rescisão lida dos arquivos ao lado.
    assert por_chave["3979694"]["assinado_em"] == "2026-02-06"
    assert por_chave["3979694"]["vigencia_fim"] == "2026-12-31"
    assert por_chave["3979694"]["valor_do_contrato"] == 100000.0
    assert por_chave["3979694"]["tipo_do_instrumento"] is None  # o Tribunal escreve " - "
    assert sum(linha["quantidade_de_aditivos"] for linha in por_chave.values()) == 1
    assert por_chave["3822422"]["rescindido_em"] == "2026-09-15"
    # O fornecedor só entra quando o documento é CNPJ. A pessoa física do contContrato fica de fora.
    assert por_chave["3822422"]["cnpj_do_fornecedor"] == "19952313000178"
    assert por_chave["3822422"]["nome_do_fornecedor"] == "MINAS BRASIL TECNOLOGIA LTDA"
    assert por_chave["4026483"]["cnpj_do_fornecedor"] == "24736387000107"
    for linha in por_chave.values():
        assert set(linha) == set(tce_mg.CAMPOS)
        for valor in linha.values():
            assert not (isinstance(valor, str) and MASCARA_DE_CPF.search(valor))
            assert not (isinstance(valor, str) and "PESSOA FISICA DE TESTE" in valor)


def test_tipo_do_orgao_e_as_datas_do_tribunal():
    assert tce_mg.tipo_do_orgao("02 - PREFEITURA MUNICIPAL") == "prefeitura"
    assert tce_mg.tipo_do_orgao("01 - CÂMARA MUNICIPAL") == "camara"
    assert tce_mg.tipo_do_orgao("05 - FUNDO MUNICIPAL DE SAUDE") == "outro"
    assert tce_mg.tipo_do_orgao(None) == "outro"
    assert tce_mg._data("20260206") == "2026-02-06"
    assert tce_mg._data(" - ") is None
    assert tce_mg._data("20261332") is None
    assert tce_mg._valor("246312.5") == 246312.5
    assert tce_mg._valor("") is None


def _mapa(con, com_camara=True):
    with db.escrever(con):
        con.execute("INSERT INTO municipio (ibge, nome, uf) VALUES (%s, 'Natércia', 'MG')", (IBGE,))
        con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, 'prefeitura', 'MUNICIPIO DE NATERCIA')",
                    (CNPJ_PREFEITURA, IBGE))
        if com_camara:
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES (%s, %s, 'camara', 'CAMARA MUNICIPAL DE NATERCIA')",
                        (CNPJ_CAMARA, IBGE))


def test_carrega_pela_operacao_da_lambda_sem_repetir_linha_e_com_o_progresso_por_cidade(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        destino = tce_mg.DestinoBanco(con)
        total = tce_mg.carregar(str(FIXTURE), destino, lote=2, diz=lambda *_: None)
        assert total["contratos"] == 5 and total["cidades"] == 1 and total["chamadas"] == 4  # 1 de termos e 3 de contratos
        assert total["com_cnpj_do_orgao"] == 5
        linhas = con.execute(
            f"SELECT numero_sequencial_no_tribunal, cnpj_do_orgao, tipo_do_orgao, lido_em, atualizado_em FROM {tce_mg.TABELA} "
            "ORDER BY 1"
        ).fetchall()
        assert len(linhas) == 5
        assert {linha["cnpj_do_orgao"] for linha in linhas if linha["tipo_do_orgao"] == "prefeitura"} == {CNPJ_PREFEITURA}
        assert {linha["cnpj_do_orgao"] for linha in linhas if linha["tipo_do_orgao"] == "camara"} == {CNPJ_CAMARA}
        progresso = con.execute(
            "SELECT fonte, lista, pedaco, etapa, modalidade, dia, total_fonte, total_gravado FROM progresso_da_leitura_por_data_e_fonte"
        ).fetchall()
        assert [tuple(p) for p in progresso] == [("tce_mg", "contrato/2026", IBGE, "contrato", None, "2026-12-11", 6, 5)]
        # A carga repetida não cria linha, mantém o lido_em e troca o atualizado_em.
        lidos = {linha["numero_sequencial_no_tribunal"]: linha["lido_em"] for linha in linhas}
        total2 = tce_mg.carregar(str(FIXTURE), destino, diz=lambda *_: None)
        assert total2["contratos"] == 5 and total2["chamadas"] == 2  # 1 de termos e 1 de contratos
        depois = con.execute(
            f"SELECT numero_sequencial_no_tribunal, lido_em, atualizado_em FROM {tce_mg.TABELA} ORDER BY 1"
        ).fetchall()
        assert len(depois) == 5
        assert {linha["numero_sequencial_no_tribunal"]: linha["lido_em"] for linha in depois} == lidos
        assert all(linha["atualizado_em"] >= linha["lido_em"] for linha in depois)
        assert con.execute("SELECT COUNT(*) FROM progresso_da_leitura_por_data_e_fonte").fetchone()[0] == 1
    finally:
        con.close()


def test_o_arquivo_igual_com_outra_data_nao_regrava_nada_e_o_cnpj_novo_do_orgao_regrava_os_contratos_dele(banco_url, tmp_path):
    """A comparação que a carga da nuvem faz toda noite (so_o_que_mudou), com o recorte do arquivo real."""
    pasta = tmp_path / "dt=2026-12-20"
    shutil.copytree(FIXTURE, pasta)
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        with db.escrever(con):  # a cidade pode ter dois órgãos do mesmo tipo, e o contrato fica com o CNPJ de um deles
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('18188243000200', %s, 'prefeitura', 'FILIAL')", (IBGE,))
        destino = tce_mg.DestinoBanco(con)
        tce_mg.carregar(str(FIXTURE), destino, diz=lambda *_: None)
        total = tce_mg.carregar(str(pasta), destino, diz=lambda *_: None, so_o_que_mudou=True)
        assert {campo: total[campo] for campo in ("contratos", "contratos_iguais", "termos", "termos_iguais", "cidades")} == {
            "contratos": 0, "contratos_iguais": 5, "termos": 0, "termos_iguais": 2, "cidades": 1}
        assert {linha[0] for linha in con.execute(f"SELECT data_do_arquivo FROM {tce_mg.TABELA}").fetchall()} == {"2026-12-11"}
        assert tuple(con.execute("SELECT dia, total_fonte, total_gravado FROM progresso_da_leitura_por_data_e_fonte")
                     .fetchone()) == ("2026-12-20", 6, 5)
        _, _, por_chave, _ = _linhas()
        with db.escrever(con):
            con.execute("DELETE FROM orgao WHERE tipo = 'prefeitura'")
        contratos = list(por_chave.values())
        assert tce_mg.contratos_que_mudaram(con, IBGE, 2026, contratos, tce_mg.cnpjs_do_mapa(con)) == [], (
            "sem órgão no mapa, fica o gravado")
        with db.escrever(con):
            con.execute("INSERT INTO orgao (cnpj, ibge, tipo, razao) VALUES ('18188243000300', %s, 'prefeitura', 'NOVO')", (IBGE,))
        mudaram = tce_mg.contratos_que_mudaram(con, IBGE, 2026, contratos, tce_mg.cnpjs_do_mapa(con))
        assert {linha["tipo_do_orgao"] for linha in mudaram} == {"prefeitura"} and len(mudaram) == 4
    finally:
        con.close()


def test_recusa_a_linha_e_a_cidade_fora_da_regra(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        _, _, por_chave, _ = _linhas()
        boa = por_chave["3979694"]
        with pytest.raises(tce_mg.PedidoInvalido, match="tipo_do_orgao"):
            tce_mg.gravar(con, [{**boa, "tipo_do_orgao": "fundo"}])
        with pytest.raises(tce_mg.PedidoInvalido, match="campos desconhecidos"):
            tce_mg.gravar(con, [{**boa, "dsc_nome_signatario": "alguem"}])
        with pytest.raises(tce_mg.PedidoInvalido, match="assinado_em"):
            tce_mg.gravar(con, [{**boa, "assinado_em": "06/02/2026"}])
        with pytest.raises(tce_mg.PedidoInvalido, match="cidade 1"):
            tce_mg.gravar(con, [], [{"codigo_ibge_da_cidade": IBGE}])
        with pytest.raises(EventoInvalido):
            banco.executar(con, "contratos_do_tribunal.gravar", {"linhas": []})
        with pytest.raises(EventoInvalido):
            banco.executar(con, tce_mg.OPERACAO_DA_COMPARACAO, {"sql": "x"})
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA}").fetchone()[0] == 0
        # O fornecedor sem CNPJ válido perde o documento e o nome, como na publicacao.
        resultado = tce_mg.gravar(con, [{**boa, "cnpj_do_fornecedor": "123", "nome_do_fornecedor": "FULANO"}])
        assert resultado["gravadas"] == 1
        linha = con.execute(f"SELECT cnpj_do_fornecedor, nome_do_fornecedor FROM {tce_mg.TABELA}").fetchone()
        assert tuple(linha) == (None, None)
    finally:
        con.close()


def _publicacao(con, chave, cnpj, assinada_em, valor, objeto, fornecedor_cnpj="42562174000198"):
    """Um contrato do Portal. O fornecedor padrão é o do contrato 4026477 do arquivo de exemplo."""
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, fornecedor_cnpj, objeto, valor_final, "
        "assinada_em, cancelada, lido_em, atualizado_em) "
        "VALUES ('pncp', %s, 'contrato', %s, 'ORGAO', %s, %s, %s, %s, 0, %s, %s)",
        (chave, cnpj, fornecedor_cnpj, objeto, valor, assinada_em, db.agora_iso(), db.agora_iso()),
    )


def test_o_par_do_tribunal_com_o_portal_e_comparado_pela_peca_unica_e_a_tabela_do_arquivo_fica_como_estava(banco_url):
    """Desde 15/12/2026 quem compara é contato/comparacao_entre_fontes.py (os testes dela estão em
    tests/test_comparacao_entre_fontes.py). Aqui a prova é que o par deste leitor passa por ela, com o contrato lido na
    tabela comum, e que as quatro colunas da comparação na tabela do arquivo não são mais escritas."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con, com_camara=False)  # a Câmara fica fora do mapa: o contrato dela é procurado sem o CNPJ
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        with db.escrever(con):
            _publicacao(con, "A-valor", CNPJ_PREFEITURA, "2026-07-20", 71405.72 * 1.005, "OBRA DE COBERTURA")
            _publicacao(con, "B-objeto", CNPJ_PREFEITURA, "2026-04-30", 999.0,
                        "Aquisição de kits escolares conforme edital para os alunos da rede municipal",
                         "60720082000170")
            _publicacao(con, "longe", CNPJ_PREFEITURA, "2026-04-10", 100000.0, "SHOW", "44420116000155")
            _publicacao(con, "outro-orgao", "99999999000199", "2026-07-13", 246312.5, "MAO DE OBRA MECANICA",
                         "24736387000107")
        par = {"fonte": tce_mg.FONTE, "outra_fonte": tce_mg.FONTE_DO_PORTAL}
        # Nenhum contrato do recorte é suspeito de produto nosso, e sem pedir o resto nada é comparado.
        assert banco.executar(con, tce_mg.OPERACAO_DA_COMPARACAO, {**par, "limite": 10})["comparadas"] == 0
        resultado = banco.executar(con, tce_mg.OPERACAO_DA_COMPARACAO, {**par, "limite": 10, "so_suspeitos": False})
        assert {campo: resultado[campo] for campo in ("comparadas", "tem", "nao_tem", "orgao_sem_cnpj", "mesmo_valor",
                                                      "mesmo_objeto", "proxima")} == {
            "comparadas": 5, "tem": 2, "nao_tem": 3, "orgao_sem_cnpj": 0, "mesmo_valor": 1, "mesmo_objeto": 1,
            "proxima": None}
        ligacoes = _ligacoes(con)
        assert ligacoes["4026477"] == ("tce_mg", "pncp", "tem", "A-valor", "mesmo_valor")
        assert ligacoes["3980434"] == ("tce_mg", "pncp", "tem", "B-objeto", "mesmo_objeto")
        assert ligacoes["3979694"] == ligacoes["4026483"] == ("tce_mg", "pncp", "nao_tem", None, None)
        assert ligacoes["3822422"] == ("tce_mg", "pncp", "nao_tem", None, None)
        assert con.execute("SELECT cnpj_orgao FROM publicacao WHERE fonte = %s AND chave_origem = '3822422'",
                           (tce_mg.FONTE,)).fetchone()[0] is None  # sem CNPJ, e mesmo assim procurado
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA} WHERE comparado_em IS NOT NULL "
                           "OR resultado_da_comparacao_com_o_portal IS NOT NULL").fetchone()[0] == 0
        # A linha de comando: só os suspeitos por padrão, e o resto com com_o_resto, pela posição.
        assert tce_mg.comparar(tce_mg.DestinoBanco(con), diz=lambda *_: None)["comparadas"] == 0
        with db.escrever(con):
            con.execute("DELETE FROM comparacao_do_contrato_com_outra_fonte")
        resumo = tce_mg.comparar(tce_mg.DestinoBanco(con), diz=lambda *_: None, limite=2, com_o_resto=True)
        assert (resumo["comparadas"], resumo["chamadas"], resumo["proxima"], resumo["parou_por"]) == (5, 3, None, None)
    finally:
        con.close()


def test_a_linha_de_comando_refaz_so_os_suspeitos_que_sairam_como_orgao_sem_cnpj(banco_url, capsys):
    """Os contratos comparados antes da busca por cidade e fornecedor (15/12/2026) passam de novo com uma opção do comando,
    sem a fonte inteira. Aqui a Câmara está fora do mapa, e o Portal tem o contrato dela com o CNPJ."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con, com_camara=False)
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        hora = db.agora_iso()
        with db.escrever(con):
            for chave, resultado in (("3822422", "orgao_sem_cnpj"), ("3980434", "nao_tem")):
                con.execute("INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                            "VALUES ('tce_mg', %s, 'ouvidoria', 'termo', 'especifico', %s)", (chave, hora))
                con.execute("INSERT INTO comparacao_do_contrato_com_outra_fonte (fonte, chave_origem, outra_fonte, "
                            "resultado, comparado_em) VALUES ('tce_mg', %s, 'pncp', %s, %s)", (chave, resultado, hora))
            con.execute(
                "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, ibge, municipio, fornecedor_cnpj, "
                "objeto, valor_final, assinada_em, cancelada, lido_em, atualizado_em) SELECT 'pncp', 'da-camara', etapa, "
                "%s, 'CAMARA MUNICIPAL DE NATERCIA', ibge, municipio, fornecedor_cnpj, 'OUTRO TEXTO', valor_final, "
                "assinada_em, 0, lido_em, atualizado_em FROM publicacao WHERE fonte = 'tce_mg' "
                "AND chave_origem = '3822422'", (CNPJ_CAMARA,))
        for comparadas in (1, 0):  # repetir não compara ninguém de novo
            capsys.readouterr()
            assert tce_mg.main(["comparar", "--banco", banco_url, "--refazer-resultado", "orgao_sem_cnpj"]) == 0
            resumo = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
            assert (resumo["comparadas"], resumo["tem"], resumo["proxima"], resumo["parou_por"]) == (
                comparadas, comparadas, None, None)
            ligacoes = _ligacoes(con)
            assert ligacoes["3822422"] == ("tce_mg", "pncp", "tem", "da-camara", "mesmo_valor")
            assert ligacoes["3980434"] == ("tce_mg", "pncp", "nao_tem", None, None) and len(ligacoes) == 2
        with pytest.raises(tce_mg.PedidoInvalido):
            tce_mg.comparar(tce_mg.DestinoBanco(con), com_o_resto=True, refazer_resultado="tem")
        with pytest.raises(SystemExit):
            tce_mg.main(["comparar", "--banco", banco_url, "--refazer-resultado", "tem", "--com-o-resto"])
    finally:
        con.close()


def test_a_linha_de_comando_grava_direto_num_banco(banco_url, capsys):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
    finally:
        con.close()
    assert tce_mg.main(["carregar", str(FIXTURE), "--banco", banco_url, "--anos", "2026", "--cidades", IBGE]) == 0
    saida = capsys.readouterr().out.strip().splitlines()
    total = json.loads(saida[-1])
    assert total["contratos"] == 5 and total["cidades"] == 1
    assert tce_mg.main(["comparar", "--banco", banco_url]) == 0  # sem suspeito no recorte, nada a comparar
    resumo = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert resumo["comparadas"] == 0 and resumo["suspeitos_por_comparar"] == 0
    assert tce_mg.main(["comparar", "--banco", banco_url, "--com-o-resto"]) == 0
    resumo = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert resumo["comparadas"] == 5 and resumo["nao_tem"] == 5
    assert tce_mg.data_do_arquivo("s3://balde/bruto/tce_mg/dt=2026-12-11/") == "2026-12-11"
    with pytest.raises(tce_mg.ArquivoInvalido):
        tce_mg.data_do_arquivo("/tmp/sem_data")
    with pytest.raises(tce_mg.ArquivoInvalido):
        tce_mg.abrir_pacote(str(FIXTURE), "nao_existe.zip")


class _Relogio:
    """O relógio, o sono e a hora de parede dos testes da linha de comando, sem esperar de verdade."""

    def __init__(self, hora: str):
        import datetime as dt

        self.inicio, self.t, self.sonos = dt.datetime.fromisoformat(hora), 0.0, []

    def relogio(self) -> float:
        return self.t

    def agora(self):
        import datetime as dt

        return self.inicio + dt.timedelta(seconds=self.t)

    def dorme(self, segundos: float) -> None:
        self.sonos.append(round(segundos, 1))
        self.t += segundos


class _DestinoFalso:
    def __init__(self, relogio: _Relogio, respostas: list):
        self.relogio, self.respostas, self.pedidos = relogio, list(respostas), []

    def pedir(self, op: str, argumentos: dict) -> dict:
        self.pedidos.append(dict(argumentos))
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        segundos, comparadas, proxima = resposta
        self.relogio.t += segundos
        return {"comparadas": comparadas, "nao_tem": comparadas, "proxima": proxima,
                "suspeitos_por_comparar": proxima if isinstance(proxima, int) else 0}


def test_a_linha_de_comando_anda_uma_fatia_por_vez_e_para_na_rodada_da_coleta():
    """Fatias de 200, uma por vez, com a pausa entre elas. A fatia que cairia às 15:08:03 (a rodada da coleta das
    15:08) espera até as 15:11:00, e a fila que acaba encerra sem motivo de parada."""
    r = _Relogio("2026-12-12T15:07:56")
    destino = _DestinoFalso(r, [(1.5, 200, "100"), (1.5, 200, "200"), (1.5, 50, None)])
    total = tce_mg.comparar(destino, maximo=10_000, diz=lambda *_: None, limite=200, pausa=2.0, teto_da_fatia=8.0,
                            respeita_a_coleta=True, relogio=r.relogio, agora=r.agora, dorme=r.dorme, com_o_resto=True)
    assert [p["depois_de"] for p in destino.pedidos] == ["", "100", "200"]
    assert {p["limite"] for p in destino.pedidos} == {200}
    assert {(p["fonte"], p["outra_fonte"], p["so_suspeitos"]) for p in destino.pedidos} == {("tce_mg", "pncp", False)}
    assert r.sonos == [2.0, 2.0, 177.0]   # a terceira fatia cairia às 15:08:03 e espera a rodada acabar
    assert total["comparadas"] == 450 and total["chamadas"] == 3
    assert total["proxima"] is None and total["parou_por"] is None
    assert tce_mg.espera_da_coleta(r.inicio.replace(minute=23, second=0)) == 180.0
    assert tce_mg.espera_da_coleta(r.inicio.replace(minute=26, second=0)) == 0.0
    assert tce_mg.espera_da_coleta(r.inicio.replace(minute=22, second=59)) == 0.0
    assert tce_mg.espera_da_coleta(r.inicio.replace(minute=14, second=0), minuto_da_coleta=13) == 120.0


def test_a_linha_de_comando_para_na_fatia_lenta_e_no_primeiro_erro_sem_tentar_de_novo():
    r = _Relogio("2026-12-12T15:30:00")
    lenta = _DestinoFalso(r, [(1.5, 200, "100"), (9.0, 200, "200"), (1.0, 200, "300")])
    total = tce_mg.comparar(lenta, diz=lambda *_: None, limite=200, pausa=2.0, teto_da_fatia=8.0,
                            relogio=r.relogio, agora=r.agora, dorme=r.dorme, com_o_resto=True)
    assert len(lenta.pedidos) == 2 and total["proxima"] == "200"
    assert total["parou_por"].startswith("fatia lenta: 9.0 s")
    quebrada = _DestinoFalso(r, [(1.5, 200, "100"), RuntimeError("contratos_do_tribunal: QueryCanceled"), (1.0, 1, None)])
    total = tce_mg.comparar(quebrada, diz=lambda *_: None, limite=200, relogio=r.relogio, agora=r.agora, dorme=r.dorme,
                            com_o_resto=True)
    assert len(quebrada.pedidos) == 2 and total["comparadas"] == 200
    assert "QueryCanceled" in total["parou_por"] and total["proxima"] == "100"
    # Sem com_o_resto só os suspeitos andam: o pedido vai sem posição, e a rodada acaba quando nenhum suspeito falta.
    # No destino de mentira o terceiro campo, quando é número, é quantos suspeitos ainda faltam.
    suspeitos = _DestinoFalso(r, [(1.0, 200, 150), (1.0, 150, 0), (1.0, 1, 0)])
    total = tce_mg.comparar(suspeitos, diz=lambda *_: None, limite=200, relogio=r.relogio, agora=r.agora, dorme=r.dorme)
    assert suspeitos.pedidos == [{"fonte": "tce_mg", "outra_fonte": "pncp", "limite": 200}] * 2
    assert (total["comparadas"], total["suspeitos_por_comparar"], total["proxima"], total["parou_por"]) == (350, 0, None, None)
    parada = _DestinoFalso(r, [(1.0, 0, 7), (1.0, 1, 0)])
    total = tce_mg.comparar(parada, diz=lambda *_: None, limite=200, relogio=r.relogio, agora=r.agora, dorme=r.dorme)
    assert len(parada.pedidos) == 1 and "faltam 7 suspeitos" in total["parou_por"]
    with pytest.raises(tce_mg.PedidoInvalido):
        tce_mg.comparar(quebrada, limite=501)


def _ligacoes(con):
    return {linha["chave_origem"]: tuple(linha)[1:] for linha in con.execute(
        "SELECT chave_origem, fonte, outra_fonte, resultado, chave_origem_na_outra_fonte, regra_que_casou "
        "FROM comparacao_do_contrato_com_outra_fonte ORDER BY 1").fetchall()}


def test_o_contrato_gravado_vai_para_a_tabela_comum_com_a_fonte_na_linha(banco_url):
    """15/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte." O
    contrato do arquivo entra na publicacao com a fonte dele, a linha do Portal fica como estava, a tabela do arquivo
    continua inteira. Nenhum objeto do recorte casa com termo do catálogo, e por isso nenhuma marca sai aqui: a marca
    do contrato que casa está em test_o_contrato_do_tribunal_recebe_a_marca_de_produto_quando_chega_a_tabela_comum."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        with db.escrever(con):
            _publicacao(con, "A-valor", CNPJ_PREFEITURA, "2026-07-20", 71405.72 * 1.005, "OBRA DE COBERTURA")
        do_portal = [dict(linha) for linha in con.execute("SELECT * FROM publicacao")]
        destino = tce_mg.DestinoBanco(con)
        total = tce_mg.carregar(str(FIXTURE), destino, lote=2, diz=lambda *_: None)
        assert total["contratos"] == 5
        do_arquivo = {linha["numero_sequencial_no_tribunal"]: dict(linha)
                      for linha in con.execute(f"SELECT * FROM {tce_mg.TABELA}")}
        comuns = {linha["chave_origem"]: dict(linha)
                  for linha in con.execute("SELECT * FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,))}
        assert set(comuns) == set(do_arquivo) and len(comuns) == 5
        pares = (("cnpj_orgao", "cnpj_do_orgao"), ("orgao", "nome_do_orgao"), ("ibge", "codigo_ibge_da_cidade"),
                 ("objeto", "objeto"), ("valor_final", "valor_do_contrato"), ("fornecedor_cnpj", "cnpj_do_fornecedor"),
                 ("fornecedor", "nome_do_fornecedor"), ("assinada_em", "assinado_em"),
                 ("vigencia_inicio", "vigencia_inicio"), ("vigencia_fim", "vigencia_fim"), ("tipo", "tipo_do_instrumento"))
        for chave, linha in comuns.items():
            origem = do_arquivo[chave]
            assert (linha["etapa"], linha["cancelada"], linha["uf"], linha["municipio"]) == ("contrato", 0, "MG", "Natércia")
            assert [linha[comum] for comum, _ in pares] == [origem[arquivo] for _, arquivo in pares]
            # a coluna da publicacao sem par no arquivo fica vazia, e a data de publicação vai como veio, com o dia do arquivo
            assert [linha[c] for c in ("esfera", "poder", "modalidade", "processo", "conferida_em")] == [None] * 5
            assert linha["publicada_em"] == origem["publicado_em"] + "T00:00:00-03:00"
        assert {linha["cnpj_orgao"] for linha in comuns.values()} == {CNPJ_PREFEITURA, CNPJ_CAMARA}
        assert [dict(linha) for linha in con.execute("SELECT * FROM publicacao WHERE fonte = 'pncp'")] == do_portal
        assert con.execute("SELECT COUNT(*) FROM contrato_potencial").fetchone()[0] == 0  # nenhum objeto casa com termo

        # A carga repetida não repete linha na tabela comum, mantém o lido_em e troca o atualizado_em.
        tce_mg.carregar(str(FIXTURE), destino, diz=lambda *_: None)
        depois = {linha["chave_origem"]: dict(linha)
                  for linha in con.execute("SELECT * FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,))}
        assert set(depois) == set(comuns)
        assert all(depois[chave]["lido_em"] == comuns[chave]["lido_em"] for chave in comuns)
        assert all(depois[chave]["atualizado_em"] >= comuns[chave]["atualizado_em"] for chave in comuns)

        # A prova: a contagem por fonte mostra a fonte do tribunal ao lado da do Portal.
        contagem = banco.executar(con, "contratos.contar_por_fonte", {})
        assert contagem == {"publicacoes_por_fonte": [{"fonte": "pncp", "etapa": "contrato", "total": 1},
                                                      {"fonte": "tce_mg", "etapa": "contrato", "total": 5}],
                            "comparacoes_entre_fontes": [], "proxima": None}
        so_o_portal = banco.executar(con, "contratos.contar_por_fonte", {"fonte": "pncp"})
        assert so_o_portal["publicacoes_por_fonte"] == [{"fonte": "pncp", "etapa": "contrato", "total": 1}]
        with pytest.raises(EventoInvalido):
            banco.executar(con, "contratos.contar_por_fonte", {"etapa": "contrato"})

        # A comparação (a peça única, com o par deste leitor) grava a ligação entre as duas fontes.
        banco.executar(con, tce_mg.OPERACAO_DA_COMPARACAO, {"fonte": tce_mg.FONTE, "outra_fonte": tce_mg.FONTE_DO_PORTAL,
                                                            "limite": 10, "so_suspeitos": False})
        ligacoes = _ligacoes(con)
        assert len(ligacoes) == 5
        assert ligacoes["4026477"] == ("tce_mg", "pncp", "tem", "A-valor", "mesmo_valor")
        assert ligacoes["3979694"] == ("tce_mg", "pncp", "nao_tem", None, None)
        assert sorted(resultado[2] for resultado in ligacoes.values()) == ["nao_tem"] * 4 + ["tem"]
        # as duas linhas ficam: a do Portal e a do tribunal, ligadas pela tabela da comparação
        juntas = con.execute(
            "SELECT a.fonte, b.fonte FROM comparacao_do_contrato_com_outra_fonte c "
            "JOIN publicacao a ON a.fonte = c.fonte AND a.chave_origem = c.chave_origem "
            "JOIN publicacao b ON b.fonte = c.outra_fonte AND b.chave_origem = c.chave_origem_na_outra_fonte").fetchall()
        assert [tuple(linha) for linha in juntas] == [("tce_mg", "pncp")]
        assert banco.executar(con, "contratos.contar_por_fonte", {})["comparacoes_entre_fontes"] == [
            {"fonte": "tce_mg", "outra_fonte": "pncp", "resultado": "nao_tem", "total": 4},
            {"fonte": "tce_mg", "outra_fonte": "pncp", "resultado": "tem", "total": 1}]
    finally:
        con.close()


def test_leva_em_fatias_o_contrato_que_ja_estava_na_tabela_do_arquivo_com_a_comparacao_dele(banco_url, monkeypatch):
    """O contrato gravado antes de 15/12/2026 está só na tabela do arquivo. A operação leva em fatias, pela chave, sem
    reler arquivo, e leva junto o resultado da comparação que já estava na linha (o orgao_sem_cnpj incluído)."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con, com_camara=False)
        with monkeypatch.context() as antes:  # a gravação de antes da mudança: só a tabela do arquivo
            antes.setattr(tce_mg, "_levar", lambda *_: (0, 0, {"marcas": 0, "erro_marca": None}))
            tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
            with db.escrever(con):
                _publicacao(con, "A-valor", CNPJ_PREFEITURA, "2026-07-20", 71405.72 * 1.005, "OBRA DE COBERTURA")
                # O resultado de 12 e 13/12/2026, como o comparador antigo deixou na linha do arquivo.
                agora = db.agora_iso()
                con.execute(f"UPDATE {tce_mg.TABELA} SET resultado_da_comparacao_com_o_portal = 'portal_nao_tem', "
                            "comparado_em = %s", (agora,))
                con.execute(f"UPDATE {tce_mg.TABELA} SET resultado_da_comparacao_com_o_portal = 'portal_tem', "
                            "publicacao_do_portal_que_corresponde = 'A-valor', regra_que_casou = 'mesmo_valor' "
                            "WHERE numero_sequencial_no_tribunal = '4026477'")
                con.execute(f"UPDATE {tce_mg.TABELA} SET resultado_da_comparacao_com_o_portal = 'orgao_sem_cnpj' "
                            "WHERE numero_sequencial_no_tribunal = '3822422'")
        assert con.execute("SELECT COUNT(*) FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,)).fetchone()[0] == 0
        assert _ligacoes(con) == {}

        primeira = banco.executar(con, "contratos_do_tribunal.levar_para_a_tabela_comum", {"limite": 2})
        assert {campo: primeira[campo] for campo in ("levados", "comparacoes", "proxima")} == {
            "levados": 2, "comparacoes": 2, "proxima": "3979694"}
        assert primeira["marcas"] == 0  # nenhum objeto do recorte casa com termo do catálogo
        resumo = tce_mg.levar(tce_mg.DestinoBanco(con), limite=2, diz=lambda *_: None)
        # A rodada inteira recomeça do início: os dois resultados já levados ficam como estão e não contam de novo.
        assert (resumo["levados"], resumo["comparacoes"], resumo["chamadas"], resumo["parou_por"]) == (5, 3, 3, None)
        assert con.execute("SELECT COUNT(*) FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,)).fetchone()[0] == 5
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA}").fetchone()[0] == 5  # a tabela do arquivo fica inteira
        ligacoes = _ligacoes(con)
        assert ligacoes["4026477"] == ("tce_mg", "pncp", "tem", "A-valor", "mesmo_valor")
        assert ligacoes["3822422"] == ("tce_mg", "pncp", "orgao_sem_cnpj", None, None)
        assert con.execute("SELECT cnpj_orgao FROM publicacao WHERE fonte = %s AND chave_origem = '3822422'",
                           (tce_mg.FONTE,)).fetchone()[0] is None  # o órgão sem CNPJ entra na tabela comum assim mesmo
        assert con.execute("SELECT COUNT(*) FROM contrato_potencial").fetchone()[0] == 0
        for errado in ({"limite": 0}, {"limite": 501}, {"depois_de": 5}):
            with pytest.raises(tce_mg.PedidoInvalido):
                tce_mg.levar_para_a_tabela_comum(con, **errado)
        with pytest.raises(EventoInvalido):
            banco.executar(con, "contratos_do_tribunal.levar_para_a_tabela_comum", {"refazer": True})

        class Quebrado:
            def pedir(self, op, argumentos):
                raise RuntimeError("o banco nao respondeu")

        assert tce_mg.levar(Quebrado(), diz=lambda *_: None)["parou_por"].startswith("erro na fatia")
    finally:
        con.close()


def test_a_linha_de_comando_leva_e_conta_num_banco_de_teste(banco_url, capsys):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
    finally:
        con.close()
    assert tce_mg.main(["carregar", str(FIXTURE), "--banco", banco_url]) == 0
    assert tce_mg.main(["levar", "--banco", banco_url, "--pausa", "0"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["levados"] == 5
    assert tce_mg.main(["contar", "--banco", banco_url]) == 0
    contagem = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert contagem["publicacoes_por_fonte"] == [{"fonte": "tce_mg", "etapa": "contrato", "total": 5}]


def test_as_colunas_que_so_a_fonte_publica_vao_para_a_linha_do_contrato_na_tabela_comum(banco_url):
    """15/12/2026: "5.4- Ganham lugar." As seis colunas que só o arquivo do tribunal traz chegam à publicacao, na linha
    do contrato, com nome que serve a qualquer fonte (migração 0025). O contrato do Portal fica com as seis vazias, e
    levar de novo enche as do contrato que já estava na tabela comum sem elas."""
    pares = (("ano_do_exercicio", "ano_do_exercicio"), ("chave_do_orgao_na_fonte", "numero_sequencial_do_orgao"),
             ("natureza_do_objeto", "natureza_do_objeto"), ("veiculo_de_publicacao", "veiculo_de_publicacao"),
             ("valor_empenhado", "valor_empenhado"), ("valor_pago", "valor_pago"))
    assert [par for par in tce_mg._PARA_A_TABELA_COMUM if par[0] in dict(pares)] == [
        (comum, f"t.{arquivo}") for comum, arquivo in pares]
    ler = f"SELECT chave_origem, {', '.join(comum for comum, _ in pares)} FROM publicacao WHERE fonte = %s"
    con = db.conectar("venda", banco_url)

    def na_tabela_comum(fonte):
        return {linha["chave_origem"]: tuple(linha)[1:] for linha in con.execute(ler, (fonte,))}

    try:
        _mapa(con)
        with db.escrever(con):
            _publicacao(con, "A-valor", CNPJ_PREFEITURA, "2026-07-20", 71405.72, "OBRA DE COBERTURA")
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        no_arquivo = {linha["numero_sequencial_no_tribunal"]: tuple(linha[arquivo] for _, arquivo in pares)
                      for linha in con.execute(f"SELECT * FROM {tce_mg.TABELA}")}
        assert len(no_arquivo) == 5 and na_tabela_comum(tce_mg.FONTE) == no_arquivo
        assert all(linha[0] == 2026 and linha[1] for linha in no_arquivo.values())  # o ano e a chave do órgão em toda linha
        for posicao, (comum, _) in enumerate(pares):  # o recorte traz valor em cada uma das seis
            assert any(linha[posicao] is not None for linha in no_arquivo.values()), comum
        assert na_tabela_comum("pncp") == {"A-valor": (None,) * 6}

        # O contrato que já estava na tabela comum sem as seis: levar de novo enche, sem tocar no do Portal.
        with db.escrever(con):
            con.execute(f"UPDATE publicacao SET {', '.join(f'{comum} = NULL' for comum, _ in pares)} WHERE fonte = %s",
                        (tce_mg.FONTE,))
        assert set(na_tabela_comum(tce_mg.FONTE).values()) == {(None,) * 6}
        assert tce_mg.levar_para_a_tabela_comum(con)["levados"] == 5
        assert na_tabela_comum(tce_mg.FONTE) == no_arquivo
        assert na_tabela_comum("pncp") == {"A-valor": (None,) * 6}
    finally:
        con.close()


def _dos_termos(con, chave):
    linha = con.execute("SELECT fim_da_vigencia_nos_aditivos, aditivos, rescindido, rescindido_em FROM publicacao "
                        "WHERE fonte = %s AND chave_origem = %s", (tce_mg.FONTE, chave)).fetchone()
    return tuple(linha)


def test_os_termos_do_arquivo_vao_para_o_lugar_comum_e_o_termo_de_outro_ano_acha_o_contrato(banco_url, capsys):
    """15/12/2026: "O aditivo de qualquer fonte mora num lugar só, também com a fonte na linha." O leitor entrega os
    aditivos e as rescisões antes dos contratos da cidade, a ligação acontece quando o contrato chega, o termo de
    outro ano acha o contrato pela chave, a maior data vale e a data digitada errada fica como veio."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        destino = tce_mg.DestinoBanco(con)
        total = tce_mg.carregar(str(FIXTURE), destino, lote=2, diz=lambda *_: None)
        # os 2 termos da cidade foram antes dos contratos dela, e nenhum achou contrato na hora
        assert (total["contratos"], total["termos"], total["termos_sem_contrato_na_hora"]) == (5, 2, 2)
        termos = [dict(linha) for linha in con.execute(
            "SELECT fonte, tipo, chave_origem, chave_origem_do_contrato, novo_fim_da_vigencia, rescindido_em, "
            "ano_do_arquivo FROM termo_do_contrato ORDER BY tipo")]
        assert termos == [
            {"fonte": "tce_mg", "tipo": "aditivo", "chave_origem": "8152452", "chave_origem_do_contrato": "4026477",
             "novo_fim_da_vigencia": None, "rescindido_em": None, "ano_do_arquivo": 2026},
            {"fonte": "tce_mg", "tipo": "rescisao", "chave_origem": "3822422/1/2026-09-15",
             "chave_origem_do_contrato": "3822422", "novo_fim_da_vigencia": None, "rescindido_em": "2026-09-15",
             "ano_do_arquivo": 2026}]
        # a gravação do contrato ligou o termo que já estava lá
        assert _dos_termos(con, "4026477") == (None, 1, 0, None)
        assert _dos_termos(con, "3822422") == (None, 0, 1, "2026-09-15")
        assert _dos_termos(con, "3979694") == (None, None, None, None)  # o contrato sem termo fica como entrou

        # Os termos de um pacote de outro ano: dois aditivos do contrato 4026477 (o assinado por último traz a data
        # menor, e a outra data é a digitada errada), a rescisão de outro contrato e um aditivo sem contrato na base.
        def termo(tipo, chave, contrato, **campos):
            return {"fonte": tce_mg.FONTE, "tipo": tipo, "chave_origem": chave, "chave_origem_do_contrato": contrato,
                    "ano_do_arquivo": 2025, **campos}
        de_outro_ano = [
            termo("aditivo", "7000001", "4026477", assinado_em="2025-03-10", novo_fim_da_vigencia="2202-11-22"),
            termo("aditivo", "7000002", "4026477", assinado_em="2025-08-10", novo_fim_da_vigencia="2027-06-30"),
            termo("rescisao", "3979694/1/2025-11-01", "3979694", rescindido_em="2025-11-01"),
            termo("aditivo", "7000003", "1111111"),
        ]
        resultado = banco.executar(con, "termos_do_contrato.gravar", {"termos": de_outro_ano})
        assert resultado == {"gravados": 4, "iguais": 0, "aditivos": 3, "rescisoes": 1, "apostilas": 0, "com_data": 3,
                             "sem_contrato_na_hora": 1,
                             "contratos_ligados": 2, "linhas_de_aditivo_encerradas": 0}
        assert _dos_termos(con, "4026477") == ("2202-11-22", 3, 0, None)   # a maior data, sem teto
        assert _dos_termos(con, "3979694") == (None, 0, 1, "2025-11-01")   # rescindido, com a data da rescisão
        assert con.execute("SELECT COUNT(*) FROM publicacao WHERE chave_origem = '1111111'").fetchone()[0] == 0

        # A carga repetida do contrato não desfaz o que o termo de outro ano deu, e a tabela do arquivo fica com a
        # conta do pacote do mesmo ano.
        tce_mg.carregar(str(FIXTURE), destino, diz=lambda *_: None)
        assert _dos_termos(con, "4026477") == ("2202-11-22", 3, 0, None)
        do_arquivo = con.execute(f"SELECT fim_da_vigencia_pelos_aditivos, quantidade_de_aditivos FROM {tce_mg.TABELA} "
                                 "WHERE numero_sequencial_no_tribunal = '4026477'").fetchone()
        assert tuple(do_arquivo) == (None, 1)
        # Só os termos: nenhum contrato é regravado.
        so_termos = tce_mg.carregar(str(FIXTURE), destino, diz=lambda *_: None, so_termos=True)
        assert (so_termos["contratos"], so_termos["termos"], so_termos["termos_sem_contrato_na_hora"]) == (0, 2, 0)
        assert con.execute("SELECT COUNT(*) FROM termo_do_contrato").fetchone()[0] == 6

        # A prova: a contagem dos termos da fonte, com o aditivo que acha o contrato no mesmo ano e em outro ano.
        contagem = banco.executar(con, "contratos_do_tribunal.contar_termos", {"data_nova_depois_de": "2036-12-31"})
        assert contagem == {
            "termos_por_fonte_e_tipo": [
                {"fonte": "tce_mg", "tipo": "aditivo", "termos": 4, "com_contrato": 3, "sem_contrato": 1, "com_data": 2,
                 "sem_data": 2, "com_data_nova_depois_da_data_pedida": 1},
                {"fonte": "tce_mg", "tipo": "rescisao", "termos": 2, "com_contrato": 2, "sem_contrato": 0, "com_data": 2,
                 "sem_data": 0, "com_data_nova_depois_da_data_pedida": 0}],
            "data_nova_depois_de": "2036-12-31", "proxima": None,
            "aditivos_com_contrato_no_mesmo_ano": 1, "aditivos_com_contrato_em_outro_ano": 2}
        assert banco.executar(con, "termos_do_contrato.contar", {"fonte": "outra"})["termos_por_fonte_e_tipo"] == []
        capsys.readouterr()
        assert tce_mg.main(["termos", "--banco", banco_url]) == 0
        impresso = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert (impresso["aditivos_com_contrato_no_mesmo_ano"], impresso["aditivos_com_contrato_em_outro_ano"]) == (1, 2)

        # A conta em fatias: com um termo por lote e o tempo do pedido já gasto, cada pedido lê um lote só. O comando
        # soma as 6 fatias e imprime a mesma resposta da conta feita num pedido só, sem `proxima`.
        from contato import contagem_em_fatias
        with pytest.MonkeyPatch.context() as sem_tempo:
            sem_tempo.setattr(contagem_em_fatias, "TETO_DO_PEDIDO_S", -1.0)
            primeira = banco.executar(con, "contratos_do_tribunal.contar_termos", {"limite": 1})
            assert primeira["proxima"]["fonte"] == "tce_mg" and primeira["termos_por_fonte_e_tipo"][0]["termos"] == 1
            segunda = banco.executar(con, "contratos_do_tribunal.contar_termos",
                                     {"limite": 1, "depois_de": primeira["proxima"]})
            assert segunda["proxima"] != primeira["proxima"]
            assert tce_mg.main(["termos", "--banco", banco_url, "--lote", "1",
                                "--data-nova-depois-de", "2036-12-31"]) == 0
            saida = capsys.readouterr()
            assert json.loads(saida.out.strip().splitlines()[-1]) == {
                chave: valor for chave, valor in contagem.items() if chave != "proxima"}
            assert list(json.loads(saida.out.strip().splitlines()[-1])) == [
                chave for chave in contagem if chave != "proxima"]  # os campos na ordem de antes
            assert saida.err.count("fatia ") == 7  # 6 termos, um por pedido, e o pedido que acha o fim

        for errado in ({"termos": de_outro_ano, "refazer": True}, {}):
            with pytest.raises(EventoInvalido):
                banco.executar(con, "termos_do_contrato.gravar", errado)
        with pytest.raises(EventoInvalido):
            banco.executar(con, "contratos_do_tribunal.contar_termos", {"fonte": "tce_mg"})
        with pytest.raises(tce_mg.PedidoInvalido):
            tce_mg.contar_termos(con, "31/12/2036")
    finally:
        con.close()


# ---------------------------------------------------------------- o contrato que só veio em aditivo (16/12/2026)

OUVIDORIA = "LICENCA DE USO DE SOFTWARE DE OUVIDORIA"
PREFEITURA, CAMARA, SEM_NOME = "10", "20", "30"  # o número sequencial do órgão, e o terceiro não está no arquivo de órgãos


def _download_de_anos(raiz: Path, dia: str, contratos: dict[int, dict[str, list[dict]]],
                      anos_dos_orgaos: tuple[int, ...] = (2025, 2026), **do_manifesto) -> Path:
    """Um download inventado no formato do Tribunal, com a cidade do recorte e um pacote de contratos por ano: as linhas
    de cada CSV, pelo nome curto. Os órgãos estão em dois anos, e a Câmara só no mais velho. anos_dos_orgaos diz quais
    arquivos de órgãos vieram, e do_manifesto entra no manifesto.json."""
    prefeitura = {"seq_orgao": PREFEITURA, "tipo_orgao": "02 - PREFEITURA MUNICIPAL"}
    orgaos = {2025: {"orgao": [{**prefeitura, "nom_orgao": "NOME ANTIGO"},
                               {"seq_orgao": CAMARA, "tipo_orgao": "01 - CAMARA MUNICIPAL", "nom_orgao": "CAMARA DE NATERCIA"}]},
              2026: {"orgao": [{**prefeitura, "nom_orgao": "PREFEITURA DE NATERCIA"}]}}
    pasta = raiz / f"dt={dia}"
    pasta.mkdir(parents=True)
    arquivos = []
    for categoria, por_ano in (("contrato", contratos), ("orgao", {ano: orgaos[ano] for ano in anos_dos_orgaos})):
        for ano, csvs in por_ano.items():
            cidade, nome = io.BytesIO(), f"SICOM.{ano}.todos_municipios.{categoria}.zip"
            with zipfile.ZipFile(cidade, "w") as z:
                for curto, linhas in csvs.items():
                    colunas = list(dict.fromkeys(coluna for linha in linhas for coluna in linha))
                    z.writestr(f"{ano}.{IBGE}.{categoria}.{curto}.csv", "\n".join(
                        [";".join(colunas), *(";".join(linha.get(coluna, "") for coluna in colunas) for linha in linhas)]))
            with zipfile.ZipFile(pasta / nome, "w") as z:
                z.writestr(f"SICOM.{ano}.{IBGE}.{categoria}.zip", cidade.getvalue())
            dados = (pasta / nome).read_bytes()
            arquivos.append({"nome": nome, "ano": ano, "categoria": categoria, "membros": 1, "bytes": len(dados),
                             "sha256": hashlib.sha256(dados).hexdigest()})
    (pasta / "manifesto.json").write_text(json.dumps({"arquivos": arquivos, **do_manifesto}), encoding="utf-8")
    return pasta


def _quem(contrato: str, numero: str, assinatura: str, orgao: str = PREFEITURA) -> dict:
    """O que o CSV dos contratos e o dos aditivos trazem do mesmo contrato: a chave, o órgão, o número, o ano e o dia."""
    return {"seq_contrato": contrato, "seq_orgao": orgao, "num_contrato": numero, "num_ano_contrato": assinatura[:4],
            "dat_assinatura": assinatura}


def _original(contrato: str, numero: str, assinatura: str, orgao: str = PREFEITURA, objeto: str = "LIMPEZA URBANA") -> dict:
    return {**_quem(contrato, numero, assinatura, orgao), "dsc_objetocontrato": objeto, "dat_fimvigencia": "20251231",
            "tipo_instrumento": "CONTRATO"}


def _aditivo(chave: str, quem: dict, assinado: str, fim: str = " - ", texto: str = ".") -> dict:
    return {"seq_termo_aditivo": chave, **quem, "dat_ass_termo": assinado, "dat_novo_termino": fim, "dsc_alteracao": texto}


def _item(aditivo: str, contrato: str, texto: str) -> dict:
    return {"seq_termo_aditivo": aditivo, "seq_contrato": contrato, "dsc_item": texto}


DE_OUTRO_ANO = _original("100", "5", "20220110")          # o contrato está no pacote de 2022, e o aditivo no de 2025
COM_OUTRA_CHAVE = _original("900", "7", "20210301")       # os aditivos dele citam a chave 300, e o número vem com zeros
CITADO_COMO_300 = _quem("300", "0007", "20210301")
SO_EM_ADITIVO = _quem("500", "65", "20210611", CAMARA)    # o contrato não está em pacote nenhum
SEM_TEXTO = _quem("800", "12", "20200504", SEM_NOME)
RESCINDIDO = _quem("950", "13", "20200504")


def _de_dezembro() -> dict[int, dict[str, list[dict]]]:
    """Os pacotes de um download com cada caso: o aditivo com o contrato em outro ano, o contrato com outra chave, o que
    só veio em aditivo com texto e sem texto, o que já foi rescindido, o vencido e o sem data nova."""
    return {
        2022: {"contratos": [DE_OUTRO_ANO]},
        2025: {"contratos": [_original("101", "6", "20250110")],
               "termoContrato": [_aditivo("1", _quem("100", "5", "20220110"), "20250105", "20991231"),
                                 _aditivo("2", CITADO_COMO_300, "20250301", "20270301", "PRORROGA"),
                                 _aditivo("3", SO_EM_ADITIVO, "20250601", "20260611", "PRORROGACAO DO PRAZO")],
               "itemTrmContrato": [_item("3", "500", OUVIDORIA), _item("1", "100", "ITEM DE CONTRATO QUE ESTA NO ARQUIVO")]},
        2026: {"contratos": [COM_OUTRA_CHAVE],
               "termoContrato": [_aditivo("4", CITADO_COMO_300, "20260301", "20991231"),
                                 _aditivo("5", SO_EM_ADITIVO, "20260605", "20991231"),
                                 _aditivo("6", _quem("600", "14", "20190101"), "20190601", "20200101", OUVIDORIA),
                                 _aditivo("7", _quem("700", "15", "20190101"), "20190601", texto=OUVIDORIA),
                                 _aditivo("8", SEM_TEXTO, "20260504", "20991231", " - "),
                                 _aditivo("9", RESCINDIDO, "20260504", "20991231", OUVIDORIA)],
               "itemTrmContrato": [_item("5", "500", OUVIDORIA), _item("5", "500", "SUPORTE TECNICO"),
                                   _item("5", "500", "...")],
               "resContrato": [{"seq_rescisao_contrato": "1", "seq_contrato": "300", "dat_rescicao": "20991001"},
                               {"seq_rescisao_contrato": "1", "seq_contrato": "950", "dat_rescicao": "20260930"}]},
    }


SILENCIO = {"diz": lambda *_: None}


def _do_banco(avisos: list[str]) -> dict:
    """O que o banco respondeu dos contratos que só vieram em aditivo, na última vez em que a carga disse."""
    return json.loads([aviso for aviso in avisos if "so vieram em aditivo" in aviso][-1].partition("aditivo: ")[2])


def _da_base(con) -> tuple[list[dict], list[dict]]:
    """As linhas da fonte na tabela comum e na dos termos, sem as horas da gravação."""
    def linhas(tabela: str) -> list[dict]:
        return [{coluna: valor for coluna, valor in dict(linha).items() if coluna not in ("lido_em", "atualizado_em")}
                for linha in con.execute(f"SELECT * FROM {tabela} WHERE fonte = 'tce_mg' ORDER BY chave_origem")]
    return linhas("publicacao"), linhas("termo_do_contrato")


def _na_comum(con, chave: str):
    return con.execute("SELECT * FROM publicacao WHERE fonte = 'tce_mg' AND chave_origem = %s", (chave,)).fetchone()


def _achados(origem, copia: Path, cidades=None, hoje: str = "2026-12-16", cliente_s3=None) -> tce_mg.AditivosSemContrato:
    pacotes = tce_mg._copiar_os_pacotes(str(origem), copia, "agentes", "us-east-1", cliente_s3)
    return tce_mg.ler_aditivos_sem_contrato(pacotes.de_todos_os_anos, pacotes.orgaos_por_ano, cidades,
                                            dt.date.fromisoformat(hoje))


def test_le_os_aditivos_sem_contrato_com_os_pacotes_de_todos_os_anos(tmp_path):
    pasta = _download_de_anos(tmp_path, "2026-12-11", _de_dezembro())
    achados = _achados(pasta, tmp_path)
    # O contrato 900 é o que os aditivos citam como 300. A chave de cada termo fica, e só a ligação muda.
    assert achados.outra_chave == {"300": "900"}
    assert [(t["tipo"], t["chave_origem"], t["chave_origem_do_contrato"], t["ano_do_arquivo"]) for t in achados.termos] == [
        ("aditivo", "2", "900", 2025), ("aditivo", "4", "900", 2026), ("rescisao", "300/1/2099-10-01", "900", 2026)]
    # O aditivo 1 tem o contrato no pacote de 2022. O 600 já venceu e o 700 não tem data nova, e nenhum dos dois vai.
    assert achados.contratos == [
        # O texto vai do aditivo mais novo ao mais velho, sem o trecho repetido e sem o que só tem pontuação.
        {"fonte": "tce_mg", "chave_origem": "500", "ibge": IBGE, "orgao": "CAMARA DE NATERCIA", "tipo_do_orgao": "camara",
         "objeto": f"{OUVIDORIA} | SUPORTE TECNICO | PRORROGACAO DO PRAZO", "assinada_em": "2021-06-11"},
        {"fonte": "tce_mg", "chave_origem": "800", "ibge": IBGE, "orgao": None, "tipo_do_orgao": "outro", "objeto": None,
         "assinada_em": "2020-05-04"},
        {"fonte": "tce_mg", "chave_origem": "950", "ibge": IBGE, "orgao": "PREFEITURA DE NATERCIA",
         "tipo_do_orgao": "prefeitura", "objeto": OUVIDORIA, "assinada_em": "2020-05-04"}]
    for contrato in achados.contratos:
        assert set(contrato) <= set(termo_do_contrato.CAMPOS_DO_CONTRATO)
    # Na data em que o último aditivo do 500 acaba ele ainda vai, e no dia seguinte nenhum vai.
    ultimo, depois = (_achados(pasta, tmp_path, hoje=dia) for dia in ("2099-12-31", "2100-01-01"))
    assert [c["chave_origem"] for c in ultimo.contratos] == ["500", "800", "950"] and depois.contratos == []
    assert _achados(pasta, tmp_path, ["3100104"]) == ({}, [], [])  # a cidade pedida não tem


def test_a_identidade_so_troca_a_chave_quando_o_aditivo_diz_tudo_e_acha_um_contrato_so(tmp_path):
    quem = _quem("1", "0012", "20210301")
    assert tce_mg._identidade(quem) == (PREFEITURA, "12", "2021", "2021-03-01")
    for falta in ({"seq_orgao": ""}, {"num_contrato": "000"}, {"num_ano_contrato": ""}, {"dat_assinatura": " - "}):
        assert tce_mg._identidade({**quem, **falta}) is None
    dois = [_original("900", "7", "20210301"), _original("901", "8", "20210301")]
    repetido = [_original("902", "9", "20210301")]  # o arquivo traz o 9/2021 com uma chave em cada ano
    pasta = _download_de_anos(tmp_path, "2026-12-11", {
        2025: {"contratos": [*dois, _original("899", "9", "20210301")]},
        2026: {"contratos": repetido, "termoContrato": [
            _aditivo("1", _quem("300", "7", "20210301"), "20260101", "20991231"),
            _aditivo("2", _quem("300", "8", "20210301"), "20260201", "20991231"),        # o mesmo contrato com dois números
            _aditivo("3", _quem("310", "7", "20210301", CAMARA), "20260201", "20991231"),  # o número é de outro órgão
            _aditivo("4", _quem("320", "7", "20210302"), "20260201", "20991231"),        # assinado em outro dia
            _aditivo("5", _quem("330", "9", "20210301"), "20260201", "20991231")]}})
    achados = _achados(pasta, tmp_path)
    assert achados.outra_chave == {"330": "902"}  # o do pacote mais novo
    assert [contrato["chave_origem"] for contrato in achados.contratos] == ["300", "310", "320"]


def test_a_carga_faz_o_aditivo_sem_contrato_contar_e_o_original_que_chega_depois_toma_o_lugar(banco_url, tmp_path):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        destino = tce_mg.DestinoBanco(con)
        pasta = _download_de_anos(tmp_path, "2026-12-11", _de_dezembro())
        avisos: list[str] = []
        total = tce_mg.carregar(str(pasta), destino, diz=avisos.append)
        assert _do_banco(avisos) == {
            "recebidos": 3, "gravados": 2, "erro_da_busca": None, "com_texto": 1, "com_cnpj_do_orgao": 1, "sem_termo": 0,
            "ja_tinham_o_original": 0, "sem_data_de_hoje_em_diante": 0, "encerrados_pela_rescisao": 1, "achados_da_busca": 1}
        assert (total["contratos"], total["termos"], total["contratos_com_outra_chave"], total["termos_com_outra_chave"],
                total["contratos_sem_o_original"]) == (3, 11, 1, 3, 2)
        # 2 de termos, 3 de contratos, 1 dos termos com outra chave e 1 dos contratos que só vieram em aditivo.
        assert total["chamadas"] == 7
        # O job da nuvem soma o resumo de mais de uma pasta, e por isso só há número nele.
        assert Counter(total) + Counter(total) == Counter({campo: 2 * valor for campo, valor in total.items() if valor})
        contratos, termos = _da_base(con)
        assert [linha["chave_origem"] for linha in contratos] == ["100", "101", "500", "800", "900"]
        assert {linha["tipo"] for linha in contratos if linha["chave_origem"] in ("500", "800")} == {
            termo_do_contrato.SEM_O_ORIGINAL}
        so_em_aditivo = _na_comum(con, "500")
        assert (so_em_aditivo["cnpj_orgao"], so_em_aditivo["municipio"], so_em_aditivo["uf"], so_em_aditivo["vigencia_fim"],
                so_em_aditivo["objeto"]) == (CNPJ_CAMARA, "Natércia", "MG", None,
                                             f"{OUVIDORIA} | SUPORTE TECNICO | PRORROGACAO DO PRAZO")
        assert _dos_termos(con, "500") == ("2099-12-31", 2, 0, None)
        assert _dos_termos(con, "800") == ("2099-12-31", 1, 0, None)
        assert _dos_termos(con, "100") == ("2099-12-31", 1, 0, None)          # o contrato no pacote de outro ano
        assert _dos_termos(con, "900") == ("2099-12-31", 2, 1, "2099-10-01")  # os aditivos que citavam a chave 300
        assert len(termos) == 11 and {t["chave_origem_do_contrato"] for t in termos} == {
            "100", "500", "600", "700", "800", "900", "950"}
        # A carga repetida do mesmo arquivo deixa a base igual.
        assert tce_mg.carregar(str(pasta), destino, **SILENCIO)["contratos_sem_o_original"] == 2
        assert _da_base(con) == (contratos, termos)

        # No arquivo seguinte o original do 500 chega com a mesma chave, e o do 800 chega com a chave 850.
        de_janeiro = _de_dezembro()
        de_janeiro[2022]["contratos"] += [
            _original("500", "65", "20210611", CAMARA, "OUVIDORIA ELETRONICA"),
            _original("850", "12", "20200504", SEM_NOME, "MANUTENCAO DE VEICULOS")]
        outra = _download_de_anos(tmp_path, "2027-01-08", de_janeiro)
        total = tce_mg.carregar(str(outra), destino, diz=avisos.append)
        assert (total["contratos_com_outra_chave"], _do_banco(avisos)["recebidos"]) == (2, 1)  # sobra o 950
        do_500, do_850, do_800 = (_na_comum(con, chave) for chave in ("500", "850", "800"))
        assert (do_500["tipo"], do_500["objeto"], do_500["vigencia_fim"], do_500["cancelada"]) == (
            "CONTRATO", "OUVIDORIA ELETRONICA", "2025-12-31", 0)
        assert _dos_termos(con, "500") == ("2099-12-31", 2, 0, None)
        assert (do_850["tipo"], do_850["cancelada"]) == ("CONTRATO", 0) and _dos_termos(con, "850") == (
            "2099-12-31", 1, 0, None)
        assert (do_800["tipo"], do_800["cancelada"]) == (termo_do_contrato.SEM_O_ORIGINAL, 1)
        assert _dos_termos(con, "800") == (None, 0, 0, None)
        assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 6  # nenhuma linha foi apagada
    finally:
        con.close()


def test_so_o_passo_dos_aditivos_deixa_a_base_igual_a_da_carga_inteira(novo_banco_url, tmp_path, monkeypatch, capsys):
    """A nuvem já tem os contratos e os termos do arquivo, gravados pela carga de antes. O comando leve, em cima deles,
    chega ao mesmo lugar da carga inteira, sem regravar contrato e sem fechar cidade no progresso."""
    pasta = _download_de_anos(tmp_path, "2026-12-11", _de_dezembro())

    def base_nova() -> tuple[str, db.Conexao]:
        url = novo_banco_url()
        con = db.conectar("venda", url)
        _mapa(con)
        return url, con

    _, inteira = base_nova()
    url, de_antes = base_nova()
    try:
        tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(inteira), **SILENCIO)
        with monkeypatch.context() as antes:  # a carga de antes desta peça: o aditivo vai com a chave que ele cita
            antes.setattr(tce_mg, "ler_aditivos_sem_contrato", lambda *_: tce_mg.AditivosSemContrato({}, [], []))
            tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(de_antes), **SILENCIO)
        assert [linha["chave_origem"] for linha in _da_base(de_antes)[0]] == ["100", "101", "900"]
        assert _dos_termos(de_antes, "900") == (None, None, None, None)
        progresso = "SELECT pedaco, lista, lido_em FROM progresso_da_leitura_por_data_e_fonte ORDER BY 1, 2"
        fechadas = [tuple(linha) for linha in de_antes.execute(progresso)]
        assert tce_mg.main(["aditivos-sem-contrato", str(pasta), "--banco", url]) == 0
        avisos = capsys.readouterr().out.strip().splitlines()
        impresso = json.loads(avisos[-1])
        assert (impresso["chamadas"], impresso["termos_com_outra_chave"], impresso["contratos_com_outra_chave"]) == (2, 3, 1)
        assert (_do_banco(avisos)["recebidos"], impresso["contratos_sem_o_original"]) == (3, 2)
        assert _da_base(de_antes) == _da_base(inteira)
        assert [tuple(linha) for linha in de_antes.execute(progresso)] == fechadas
        # Uma cidade que não está no pedido fica fora, e repetir troca as mesmas linhas.
        assert tce_mg.main(["aditivos-sem-contrato", str(pasta), "--banco", url, "--cidades", "3100104"]) == 0
        assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["chamadas"] == 0
        tce_mg.gravar_aditivos_sem_contrato(str(pasta), tce_mg.DestinoBanco(de_antes), **SILENCIO)
        assert _da_base(de_antes) == _da_base(inteira)
    finally:
        inteira.close()
        de_antes.close()


def test_a_carga_de_um_ano_so_le_os_pacotes_dos_outros_para_saber_o_que_esta_sem_contrato(banco_url, tmp_path):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        destino = tce_mg.DestinoBanco(con)
        pasta, avisos = str(_download_de_anos(tmp_path, "2026-12-11", _de_dezembro())), []
        total = tce_mg.carregar(pasta, destino, anos=[2022], diz=avisos.append)
        # O contrato de 2022 entra com o nome e o tipo do órgão, que estão no arquivo de órgãos de outro ano.
        assert (total["contratos"], total["cidades"]) == (1, 1)
        assert (_na_comum(con, "100")["orgao"], _na_comum(con, "100")["cnpj_orgao"]) == (
            "PREFEITURA DE NATERCIA", CNPJ_PREFEITURA)
        # Os 3 termos do contrato com outra chave vão todos juntos, mesmo sem nenhum ano deles no pedido. Os contratos que
        # só vieram em aditivo ficam de fora, porque os termos deles ainda não entraram.
        assert (total["termos"], total["termos_com_outra_chave"], _do_banco(avisos)["sem_termo"]) == (0, 3, 3)
        assert con.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 1
        # Só os termos, de um ano por vez.
        total = tce_mg.carregar(pasta, destino, anos=[2025], so_termos=True, diz=avisos.append)
        assert (total["contratos"], total["termos"], _do_banco(avisos)["sem_data_de_hoje_em_diante"]) == (0, 3, 1)
        total = tce_mg.carregar(pasta, destino, anos=[2026], so_termos=True, **SILENCIO)
        assert (total["contratos"], total["contratos_sem_o_original"]) == (0, 2)
        assert [linha["chave_origem"] for linha in _da_base(con)[0]] == ["100", "500", "800"]
    finally:
        con.close()


# A pasta de um download pode ter só uma parte dos anos: o programa de download traz 2022 a 2024 uma vez só.

DO_ANO_QUE_NAO_VEIO = _original("901", "21", "20220301")  # está no pacote de 2022, e o aditivo novo cita a chave 301


def _duas_pastas(raiz: Path) -> tuple[Path, Path, Path]:
    """A pasta cheia de 11/12, a de 17/12 só com o pacote de 2026 e sem órgão nenhum, e, em outro lugar, a de 17/12 com
    os mesmos pacotes de 2026 e os dos outros anos. As duas de 17/12 têm de dar a mesma base."""
    antes = _de_dezembro()
    antes[2022]["contratos"] = [DE_OUTRO_ANO, DO_ANO_QUE_NAO_VEIO]
    depois = {ano: {curto: list(linhas) for curto, linhas in csvs.items()} for ano, csvs in antes.items()}
    depois[2026]["termoContrato"] += [
        _aditivo("10", _quem("100", "5", "20220110"), "20261210", "21001231"),
        _aditivo("11", _quem("301", "21", "20220301"), "20261210", "21001231"),
        _aditivo("12", SO_EM_ADITIVO, "20261210", "21001231")]
    return (_download_de_anos(raiz / "nuvem", "2026-12-11", antes),
            _download_de_anos(raiz / "nuvem", "2026-12-17", {2026: depois[2026]}, anos_dos_orgaos=(), completo=True),
            _download_de_anos(raiz / "cheia", "2026-12-17", depois))


def _quais(pacotes: list[tuple[int, Path]]) -> list[tuple[int, str]]:
    return sorted((ano, caminho.parent.name) for ano, caminho in pacotes)


def test_cada_ano_sai_da_pasta_mais_nova_que_o_tem(tmp_path):
    cheia, parcial, inteira = _duas_pastas(tmp_path)
    pacotes = tce_mg._copiar_os_pacotes(str(parcial) + "/", tmp_path, "", "", None)
    assert _quais(pacotes.da_pasta) == [(2026, "dt=2026-12-17")]  # a carga grava só o que a pasta pedida trouxe
    assert _quais(pacotes.de_todos_os_anos) == [
        (2022, "dt=2026-12-11"), (2025, "dt=2026-12-11"), (2026, "dt=2026-12-17")]
    assert sorted(pacotes.orgaos_por_ano) == [2025, 2026]
    achados = _achados(parcial, tmp_path)
    assert achados == _achados(inteira, tmp_path)
    assert achados.outra_chave == {"300": "900", "301": "901"}
    assert [(c["chave_origem"], c["orgao"], c["objeto"]) for c in achados.contratos][:1] == [
        ("500", "CAMARA DE NATERCIA", f"{OUVIDORIA} | SUPORTE TECNICO | PRORROGACAO DO PRAZO")]
    # A pasta antiga pedida depois da nova grava os anos dela, e o que está sem contrato sai dos pacotes mais novos.
    pacotes = tce_mg._copiar_os_pacotes(str(cheia), tmp_path, "", "", None)
    assert _quais(pacotes.da_pasta) == [(ano, "dt=2026-12-11") for ano in (2022, 2025, 2026)]
    assert _quais(pacotes.de_todos_os_anos)[-1] == (2026, "dt=2026-12-17")
    assert _achados(cheia, tmp_path) == achados


def test_a_pasta_que_nao_terminou_nao_empresta_ano_nenhum(tmp_path):
    """A pasta irmã sem o manifesto, com o manifesto que diz que faltou arquivo, com o manifesto que não se lê e a que
    não tem a data no nome ficam de fora. O manifesto ruim da própria pasta pedida é erro."""
    cheia, parcial, _ = _duas_pastas(tmp_path)
    nuvem = cheia.parent
    shutil.copytree(cheia, nuvem / "dt=2026-12-18")
    (nuvem / "dt=2026-12-18" / "manifesto.json").unlink()
    _download_de_anos(nuvem, "2026-12-19", _de_dezembro(), completo=False, falta=["contrato de 2025"])
    shutil.copytree(cheia, nuvem / "dt=2026-12-20")
    (nuvem / "dt=2026-12-20" / "manifesto.json").write_text('{"arquivos": [', encoding="utf-8")
    shutil.copytree(cheia, nuvem / "dt=2026-12-21-copia")
    pacotes = tce_mg._copiar_os_pacotes(str(parcial), tmp_path, "", "", None)
    assert _quais(pacotes.de_todos_os_anos) == [
        (2022, "dt=2026-12-11"), (2025, "dt=2026-12-11"), (2026, "dt=2026-12-17")]
    with pytest.raises(json.JSONDecodeError):
        tce_mg._copiar_os_pacotes(str(nuvem / "dt=2026-12-20"), tmp_path, "", "", None)
    # O pacote que o manifesto completo lista e que não está na pasta para a carga, em vez de sumir com o ano.
    (cheia / "SICOM.2022.todos_municipios.contrato.zip").unlink()
    with pytest.raises(tce_mg.ArquivoInvalido, match="2022"):
        tce_mg._copiar_os_pacotes(str(parcial), tmp_path, "", "", None)


def test_os_outros_anos_saem_do_s3_pelo_cliente_da_nuvem_e_pelo_programa_aws(tmp_path, monkeypatch):
    cheia, parcial, _ = _duas_pastas(tmp_path)
    s3 = S3Falso({**no_balde("tce_mg", cheia), **no_balde("tce_mg", parcial), "bruto/tce_mg/solto.txt": b"x",
                  "bruto/outra/dt=2026-12-18/manifesto.json": b"{}"}, por_pagina=2)
    origem = f"s3://{s3.balde}/bruto/tce_mg/{parcial.name}"
    do_mac = _achados(parcial, tmp_path)
    (tmp_path / "nuvem_por_cliente").mkdir()
    assert _achados(origem + "/", tmp_path / "nuvem_por_cliente", cliente_s3=s3) == do_mac
    # Cada arquivo é copiado uma vez só. O pacote de 2026 sai da pasta nova, e o da antiga nem é copiado.
    assert sorted(s3.copias) == sorted(f"bruto/tce_mg/{pasta}/{nome}" for pasta, nome in (
        ("dt=2026-12-11", "manifesto.json"), ("dt=2026-12-17", "manifesto.json"),
        ("dt=2026-12-11", "SICOM.2022.todos_municipios.contrato.zip"),
        ("dt=2026-12-11", "SICOM.2025.todos_municipios.contrato.zip"),
        ("dt=2026-12-17", "SICOM.2026.todos_municipios.contrato.zip"),
        ("dt=2026-12-11", "SICOM.2025.todos_municipios.orgao.zip"),
        ("dt=2026-12-11", "SICOM.2026.todos_municipios.orgao.zip")))

    def aws_de_mentira(comando, **_):
        assert comando[:3] == ["aws", "s3", "cp"] and comando[comando.index("--profile") + 1] == "agentes"
        balde, chave = tce_mg._balde_e_chave(comando[-2])
        s3.download_file(balde, chave, comando[-1])
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(S3PeloAws, "tamanhos", lambda aws, prefixo: s3.tamanhos(prefixo) if (
        aws.balde, aws.perfil, aws.regiao) == (s3.balde, "agentes", "us-east-1") else {})
    monkeypatch.setattr(tce_mg.subprocess, "run", aws_de_mentira)
    (tmp_path / "nuvem_pelo_aws").mkdir()
    assert _achados(origem, tmp_path / "nuvem_pelo_aws") == do_mac


def test_a_carga_da_pasta_com_um_ano_so_deixa_a_base_igual_a_da_pasta_cheia(novo_banco_url, tmp_path):
    """A base que recebeu a pasta cheia de 11/12 e depois a de 17/12, só com 2026, fica igual à que recebeu as duas
    cheias. E o contrato original que chega numa pasta só com o ano dele toma o lugar da linha do aditivo."""
    cheia, parcial, inteira = _duas_pastas(tmp_path)

    def base_nova() -> db.Conexao:
        con = db.conectar("venda", novo_banco_url())
        _mapa(con)
        return con

    pela_parcial, pela_inteira = base_nova(), base_nova()
    try:
        for con, pasta in ((pela_parcial, parcial), (pela_inteira, inteira)):
            tce_mg.carregar(str(cheia), tce_mg.DestinoBanco(con), **SILENCIO)
            total = tce_mg.carregar(str(pasta), tce_mg.DestinoBanco(con), **SILENCIO)
            assert (total["contratos_com_outra_chave"], total["contratos_sem_o_original"]) == (2, 2)
        assert _da_base(pela_parcial) == _da_base(pela_inteira)
        contratos, _ = _da_base(pela_parcial)
        assert {linha["chave_origem"]: linha["fim_da_vigencia_nos_aditivos"] for linha in contratos} == {
            "100": "2100-12-31", "101": None, "500": "2100-12-31", "800": "2099-12-31", "900": "2099-12-31",
            "901": "2100-12-31"}
        # A carga da mais nova para a mais antiga, como a do job, chega ao mesmo lugar.
        tce_mg.carregar(str(cheia), tce_mg.DestinoBanco(pela_parcial), **SILENCIO)
        assert [linha["chave_origem"] for linha in _da_base(pela_parcial)[0]] == ["100", "101", "500", "800", "900", "901"]
        assert _dos_termos(pela_parcial, "901") == ("2100-12-31", 1, 0, None)

        chegou = _download_de_anos(cheia.parent, "2026-12-18", {2022: {"contratos": [
            DE_OUTRO_ANO, DO_ANO_QUE_NAO_VEIO, _original("500", "65", "20210611", CAMARA, "OUVIDORIA ELETRONICA")]}},
            anos_dos_orgaos=())
        total = tce_mg.carregar(str(chegou), tce_mg.DestinoBanco(pela_parcial), **SILENCIO)
        assert (total["cidades"], total["contratos"], total["contratos_sem_o_original"]) == (1, 3, 1)  # sobra o 800
        do_500 = _na_comum(pela_parcial, "500")
        assert (do_500["tipo"], do_500["objeto"], do_500["vigencia_fim"], do_500["fim_da_vigencia_nos_aditivos"]) == (
            "CONTRATO", "OUVIDORIA ELETRONICA", "2025-12-31", "2100-12-31")
        assert pela_parcial.execute("SELECT COUNT(*) FROM publicacao").fetchone()[0] == 6
    finally:
        pela_parcial.close()
        pela_inteira.close()


def test_o_contrato_do_tribunal_recebe_a_marca_de_produto_quando_chega_a_tabela_comum(banco_url, monkeypatch):
    """15/12/2026: a marca de produto vale para contrato de qualquer fonte. O contrato que o leitor grava e o que a
    operação de levar traz passam pela mesma busca por termo de toda publicação, na mesma transação, e com a marca
    eles entram na fila da leitura pelo modelo e na conferência de vencimento."""
    from contato import marca
    from tests.test_marca import termos

    con = db.conectar("venda", banco_url)

    def marcados() -> set[str]:
        return {linha[0] for linha in con.execute("SELECT chave_origem FROM contrato_potencial WHERE fonte = %s",
                                                  (tce_mg.FONTE,))}

    try:
        _mapa(con)
        monkeypatch.setattr(marca, "termos", lambda caminho=None: ())
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        assert marcados() == set()  # sem termo no catálogo, nenhuma marca
        objetos = {linha["chave_origem"]: linha["objeto"] for linha in con.execute(
            "SELECT chave_origem, objeto FROM publicacao WHERE fonte = %s AND objeto IS NOT NULL", (tce_mg.FONTE,))}
        palavra = max(marca.normalizar(sorted(objetos.values())[0]).split(), key=len)
        lista = termos({"termo": palavra})
        esperados = {chave for chave, objeto in objetos.items() if marca.casar(objeto, lista)}
        assert esperados
        monkeypatch.setattr(marca, "termos", lambda caminho=None: lista)
        levada = banco.executar(con, "contratos_do_tribunal.levar_para_a_tabela_comum", {"limite": 500})
        assert (levada["levados"], levada["marcas"], levada["erro_marca"]) == (5, len(esperados), None)
        assert marcados() == esperados
        with db.escrever(con):
            con.execute("DELETE FROM contrato_potencial")
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)  # a gravação do leitor marca igual
        assert marcados() == esperados
    finally:
        con.close()


class _DestinoQueLeva:
    """A função do banco de mentira para o levar: cada resposta é (segundos, levados, proxima) ou um erro."""

    def __init__(self, relogio: _Relogio, respostas: list):
        self.relogio, self.respostas, self.pedidos = relogio, list(respostas), []

    def pedir(self, op: str, argumentos: dict) -> dict:
        assert op == "contratos_do_tribunal.levar_para_a_tabela_comum"
        self.pedidos.append(dict(argumentos))
        resposta = self.respostas.pop(0)
        if isinstance(resposta, BaseException):
            raise resposta
        segundos, levados, proxima = resposta
        self.relogio.t += segundos
        return {"levados": levados, "comparacoes": levados, "proxima": proxima}


def _levar_de_mentira(respostas: list, **opcoes):
    """Roda o levar contra a função de mentira, com o relógio dos testes, a partir de 15/12/2026 às 11:24:00."""
    r = _Relogio("2026-12-15T11:24:00")
    destino, linhas = _DestinoQueLeva(r, respostas), []
    total = tce_mg.levar(destino, diz=linhas.append, relogio=r.relogio, agora=r.agora, dorme=r.dorme, **opcoes)
    return total, destino, r, linhas


CORTADA = ("contratos_do_tribunal.levar_para_a_tabela_comum: a funcao nao respondeu: Sandbox.Timedout: "
           "Task timed out after 15.00 seconds")
RETOMADA = "python -m contato.tce_mg levar --depois-de {chave} --limite 500 --pausa 2 --teto-da-fatia {teto}"


def test_o_levar_retoma_da_chave_dada_e_cada_linha_do_registro_sai_com_a_hora():
    """--depois-de 2748951 (a posição em que a segunda tentativa de 15/12/2026 parou) começa dali, e não do início."""
    total, destino, _, linhas = _levar_de_mentira([(1.0, 500, "2749500"), (1.0, 120, None)], limite=500, pausa=2.0,
                                                  teto_da_fatia=12.0, depois_de="2748951")
    assert [p["depois_de"] for p in destino.pedidos] == ["2748951", "2749500"]
    assert (total["levados"], total["chamadas"], total["proxima"]) == (620, 2, None)
    assert (total["parou_por"], total["retomar_com"]) == (None, None)
    assert linhas[0] == "[tce_mg] 2026-12-15 11:24:01 fatia 1: 500 levados em 1.0 s, proxima 2749500"
    assert len(linhas) == 3 and all(re.match(r"\[tce_mg\] 2026-12-15 11:24:0\d ", linha) for linha in linhas)
    assert (total["comecou_em"], total["terminou_em"]) == ("2026-12-15T11:24:00", "2026-12-15T11:24:04")
    for errado in ({"depois_de": 5}, {"tentativas": 0}, {"espera": -1.0}, {"limite": 501}):
        with pytest.raises(tce_mg.PedidoInvalido):
            tce_mg.levar(destino, **errado)


def test_o_levar_espera_e_segue_na_fatia_lenta_e_repete_a_fatia_que_falhou_por_tempo():
    """A fatia de 14,1 s (acima do teto de 12 s) gravou: o comando espera 30 s e pede a seguinte. As duas chamadas
    que falham por tempo não gravaram: ele espera 60 s e 120 s e pede a mesma fatia. A fatia de 7 s zera a conta."""
    respostas = [(1.0, 500, "100"), (14.1, 500, "200"), RuntimeError(CORTADA), subprocess.TimeoutExpired("aws", 120),
                 (7.0, 500, "300"), (1.0, 500, "400"), (13.0, 500, "500"), (1.0, 7, None)]
    total, destino, r, linhas = _levar_de_mentira(respostas, limite=500, pausa=2.0, teto_da_fatia=12.0)
    assert [p["depois_de"] for p in destino.pedidos] == ["", "100", "200", "200", "200", "300", "400", "500"]
    assert r.sonos == [2.0, 30.0, 60.0, 120.0, 2.0, 2.0, 30.0]
    assert (total["levados"], total["chamadas"], total["proxima"], total["parou_por"]) == (2507, 6, None, None)
    assert sum("A fatia gravou. Espera de" in linha for linha in linhas) == 2
    assert sum("repete a mesma fatia" in linha for linha in linhas) == 2


def test_o_levar_para_com_a_posicao_e_o_comando_de_retomada_quando_as_tentativas_acabam():
    respostas = [(1.0, 500, "2748951"), RuntimeError("aws lambda invoke falhou: Read timeout on endpoint URL"),
                 (9.0, 500, "2749500"), RuntimeError("levar: QueryCanceled: canceling statement due to statement timeout"),
                 (1.0, 500, "nunca pedida")]
    total, destino, r, linhas = _levar_de_mentira(respostas, limite=500, pausa=2.0, teto_da_fatia=8.0, tentativas=3,
                                                  maximo=5000, opcoes_do_destino=["--perfil", "agentes"])
    assert [p["depois_de"] for p in destino.pedidos] == ["", "2748951", "2748951", "2749500"]
    assert r.sonos == [2.0, 30.0, 60.0]
    assert total["parou_por"].startswith("erro na fatia depois de 2749500: levar: QueryCanceled")
    assert (total["levados"], total["proxima"]) == (1000, "2749500")
    comando = RETOMADA.format(chave="2749500", teto="8") + " --tentativas 3 --espera 30 --maximo 4000 --perfil agentes"
    assert total["retomar_com"] == comando
    assert linhas[-3].endswith("posicao: depois da chave 2749500")
    assert linhas[-2] == f"[tce_mg] 2026-12-15 11:25:42 para retomar: {comando}"
    # Só fatias lentas, uma atrás da outra: a segunda esgota as duas tentativas, e a posição é a da fatia que gravou.
    total, destino, r, _ = _levar_de_mentira([(9.0, 500, "1"), (9.5, 500, "2"), (1.0, 500, "3")], limite=500,
                                             pausa=2.0, teto_da_fatia=8.0, tentativas=2)
    assert total["parou_por"].startswith("fatia lenta: 9.5 s, acima de 8.0 s") and r.sonos == [30.0]
    assert total["retomar_com"] == RETOMADA.format(chave="2", teto="8") + " --tentativas 2 --espera 30"
    # Com uma tentativa só, a primeira fatia lenta encerra, como era antes.
    total, destino, r, _ = _levar_de_mentira([(9.0, 500, "1"), (1.0, 500, "2")], teto_da_fatia=8.0, tentativas=1)
    assert len(destino.pedidos) == 1 and r.sonos == [] and total["proxima"] == "1"


def test_a_espera_do_levar_dobra_ate_o_teto_e_o_erro_que_nao_e_de_tempo_encerra_na_hora():
    """Oito falhas por tempo seguidas, do início da tabela: as sete esperas somam 1.350 s e o comando para sem
    --depois-de, porque nada andou."""
    total, destino, r, linhas = _levar_de_mentira([RuntimeError(CORTADA)] * 8, limite=500, pausa=2.0, teto_da_fatia=8.0)
    assert r.sonos == [30.0, 60.0, 120.0, 240.0, 300.0, 300.0, 300.0] and sum(r.sonos) == 1350.0
    assert len(destino.pedidos) == 8 and (total["chamadas"], total["proxima"]) == (0, None)
    assert total["retomar_com"] == ("python -m contato.tce_mg levar --limite 500 --pausa 2 --teto-da-fatia 8 "
                                    "--tentativas 8 --espera 30")
    assert linhas[-3].endswith("posicao: o inicio da tabela")
    recusado = RuntimeError("contratos_do_tribunal.levar_para_a_tabela_comum: PedidoInvalido: limite invalido")
    total, destino, r, _ = _levar_de_mentira([(1.0, 500, "100"), recusado, (1.0, 500, "200")], pausa=2.0)
    assert len(destino.pedidos) == 2 and r.sonos == [2.0]
    assert total["parou_por"].startswith("erro na fatia depois de 100") and "--depois-de 100 " in total["retomar_com"]
    assert not tce_mg.falhou_por_tempo(recusado) and tce_mg.falhou_por_tempo(TimeoutError())


def test_a_chamada_cortada_pelo_limite_da_funcao_vira_falha_por_tempo_e_o_comando_sai_com_erro(
        monkeypatch, tmp_path, capsys):
    """Quando a função morre no limite de 15 s, quem responde é o serviço da AWS, com errorMessage e sem "ok". O
    DestinoLambda diz o motivo, o levar repete a fatia, e com as tentativas esgotadas a linha de comando sai com
    código 1 e o comando de retomada. A trava da carga feita à mão usada aqui é a da pasta do teste."""
    monkeypatch.setenv("CONTATO_TRAVA_DA_CARGA_A_MAO", str(tmp_path / "trava"))
    pedidos = []

    def aws_de_mentira(comando, **_):
        pedidos.append(comando)
        Path(comando[-1]).write_text(json.dumps({
            "errorMessage": "2026-12-15T14:24:38.000Z 1f2e Task timed out after 15.00 seconds",
            "errorType": "Sandbox.Timedout"}), encoding="utf-8")
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(tce_mg.subprocess, "run", aws_de_mentira)
    with pytest.raises(RuntimeError) as cortada:
        tce_mg.DestinoLambda(pasta=tmp_path).pedir("contratos_do_tribunal.levar_para_a_tabela_comum",
                                                   {"depois_de": "", "limite": 500})
    assert "Task timed out after 15.00 seconds" in str(cortada.value) and tce_mg.falhou_por_tempo(cortada.value)
    codigo = tce_mg.main(["levar", "--depois-de", "2748951", "--tentativas", "2", "--espera", "0", "--pausa", "0",
                          "--teto-da-fatia", "12"])
    saida = capsys.readouterr().out
    retomada = ("python -m contato.tce_mg levar --depois-de 2748951 --limite 500 --pausa 0 --teto-da-fatia 12 "
                "--tentativas 2 --espera 0 --perfil agentes")
    assert codigo == 1 and len(pedidos) == 3
    assert f"para retomar: {retomada}" in saida
    assert json.loads(saida.splitlines()[-1])["retomar_com"] == retomada
    # A URL do banco de teste nunca sai no comando de retomada, porque pode trazer senha.
    com_banco = argparse.Namespace(banco="url-do-banco-com-segredo", perfil="agentes",
                                   regiao=tce_mg.REGIAO, funcao=tce_mg.FUNCAO)
    assert "segredo" not in " ".join(tce_mg._opcoes_do_destino(com_banco))
    outra = argparse.Namespace(banco=None, perfil="agentes", regiao="sa-east-1", funcao="outra-funcao")
    assert tce_mg._opcoes_do_destino(outra) == ["--perfil", "agentes", "--regiao", "sa-east-1", "--funcao", "outra-funcao"]


CABECALHO_DAS_UNIDADES = "seq_unidade;seq_orgao;cod_orgao;num_ano_referencia;num_mes_referencia;cod_unidade;dsc_unidade;cod_subunidade;dsc_subunidade\n"


def _orgaos_com_unidades(tmp_path):
    """O pacote de órgãos da fixture com o orgaoUnidade.csv dentro do zip da cidade, na forma do arquivo de 17/12/2026:
    uma linha por unidade e subunidade em cada mês, o código com 5 dígitos e o mesmo código repetido em outro mês."""
    unidades = (CABECALHO_DAS_UNIDADES
                + "1;1332;01;2026;1;02009;SECRETARIA ANTIGA;-9;NÃO INFORMADO\n"
                + "2;1332;01;2026;2;02009;SECRETARIA MUNICIPAL DE OBRAS;-9;NÃO INFORMADO\n"
                + "3;1332;01;2026;2;02005;SECRETARIA MUNICIPAL DE SAUDE;-9;NÃO INFORMADO\n"
                + "4;1333;02;2026;2;01002;CAMARA MUNICIPAL;-9;NÃO INFORMADO\n"
                + "5;9999;03;2026;2;02006;UNIDADE DE ORGAO QUE NAO EXISTE;-9;NÃO INFORMADO\n")
    dentro = io.BytesIO()
    with zipfile.ZipFile(ORGAOS) as origem, zipfile.ZipFile(dentro, "w") as novo:
        membro = origem.namelist()[0]
        cidade = zipfile.ZipFile(io.BytesIO(origem.read(membro)))
        com_unidades = io.BytesIO()
        with zipfile.ZipFile(com_unidades, "w") as z:
            for nome in cidade.namelist():
                z.writestr(nome, cidade.read(nome))
            z.writestr(f"2026.{IBGE}.orgao.orgaoUnidade.csv", unidades)
        novo.writestr(membro, com_unidades.getvalue())
    caminho = tmp_path / ORGAOS.name
    caminho.write_bytes(dentro.getvalue())
    return caminho


def _contratos_com_unidades(tmp_path):
    orgaos = tce_mg.ler_orgaos(_orgaos_com_unidades(tmp_path))
    (_, _, linhas, _), = tce_mg.ler_contratos(PACOTE, "2026-12-11", orgaos)
    return {linha["numero_sequencial_no_tribunal"]: linha for linha in linhas}


def test_o_contrato_traz_a_unidade_que_assinou_pelo_cadastro_de_unidades_do_orgao(tmp_path):
    """18/12/2026: o cod_unidade do contrato (4 dígitos) casa com o cadastro (5 dígitos) do mesmo órgão, e vale o nome da
    última linha do código. O código que o cadastro não tem fica sem nome, e o contrato fica com o código."""
    por_chave = _contratos_com_unidades(tmp_path)
    assert (por_chave["3979694"]["unidade_codigo"], por_chave["3979694"]["unidade"]) == ("02005", "SECRETARIA MUNICIPAL DE SAUDE")
    assert (por_chave["4026477"]["unidade_codigo"], por_chave["4026477"]["unidade"]) == ("02009", "SECRETARIA MUNICIPAL DE OBRAS")
    assert (por_chave["3822422"]["unidade_codigo"], por_chave["3822422"]["unidade"]) == ("01002", "CAMARA MUNICIPAL")
    assert (por_chave["3980434"]["unidade_codigo"], por_chave["3980434"]["unidade"]) == ("02006", None)  # o 02006 é de outro órgão
    assert tce_mg._codigo_da_unidade("1131") == "01131" and tce_mg._codigo_da_unidade("01131") == "01131"
    assert tce_mg._codigo_da_unidade("") is None and tce_mg._codigo_da_unidade(None) is None


def test_sem_o_cadastro_de_unidades_o_contrato_fica_com_o_codigo_e_sem_o_nome():
    por_chave = _linhas()[2]  # o pacote de órgãos da fixture não tem orgaoUnidade.csv
    assert {linha["unidade"] for linha in por_chave.values()} == {None}
    assert por_chave["3979694"]["unidade_codigo"] == "02005"


def test_a_unidade_chega_pelo_leitor_na_tabela_do_arquivo_e_na_publicacao(banco_url, tmp_path):
    """A unidade entra na tabela do arquivo e, na mesma gravação, na publicacao do contrato (18/12/2026)."""
    linhas = list(_contratos_com_unidades(tmp_path).values())
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        tce_mg.gravar(con, linhas)
        no_arquivo = {l["numero_sequencial_no_tribunal"]: (l["unidade_codigo"], l["unidade"])
                      for l in con.execute(f"SELECT * FROM {tce_mg.TABELA}")}
        assert no_arquivo == {l["numero_sequencial_no_tribunal"]: (l["unidade_codigo"], l["unidade"]) for l in linhas}
        assert ("02005", "SECRETARIA MUNICIPAL DE SAUDE") in no_arquivo.values()
        na_comum = {l["chave_origem"]: (l["unidade_codigo"], l["unidade"]) for l in con.execute(
            "SELECT chave_origem, unidade_codigo, unidade FROM publicacao WHERE fonte = %s", (tce_mg.FONTE,))}
        assert na_comum == no_arquivo  # desde 18/12/2026 o leitor leva a unidade para a publicacao junto com o contrato
    finally:
        con.close()


def test_a_unidade_fora_da_comparacao_nao_faz_o_contrato_antigo_voltar_na_carga_e_o_que_muda_por_outro_motivo_leva_a_unidade(
        banco_url, tmp_path):
    linhas = list(_contratos_com_unidades(tmp_path).values())
    cnpjs = {}
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        cnpjs = tce_mg.cnpjs_do_mapa(con)
        sem_unidade = [{**l, "unidade_codigo": None, "unidade": None} for l in linhas]
        tce_mg.gravar(con, sem_unidade)  # o contrato antigo, de antes da 0027
        assert tce_mg.contratos_que_mudaram(con, IBGE, 2026, linhas, cnpjs) == []  # a unidade não conta
        mudou = [{**l, "objeto": "OUTRO OBJETO"} if l["numero_sequencial_no_tribunal"] == "3979694" else l for l in linhas]
        assert [l["numero_sequencial_no_tribunal"] for l in tce_mg.contratos_que_mudaram(con, IBGE, 2026, mudou, cnpjs)] == ["3979694"]
        tce_mg.gravar(con, [l for l in mudou if l["numero_sequencial_no_tribunal"] == "3979694"])
        no_arquivo = {l["numero_sequencial_no_tribunal"]: l["unidade_codigo"]
                      for l in con.execute(f"SELECT * FROM {tce_mg.TABELA}")}
        assert no_arquivo["3979694"] == "02005" and [c for k, c in no_arquivo.items() if k != "3979694"] == [None] * 4
    finally:
        con.close()


class _DestinoDoPreenchimento:
    def __init__(self, destino=None, lento=False):
        self.destino, self.lentos, self.pedidos = destino, lento, []

    def pedir(self, op, argumentos):
        self.pedidos.append((op, len(argumentos["contratos"])))
        return self.destino.pedir(op, argumentos)


def _pasta_do_download(tmp_path):
    pasta = tmp_path / "bruto" / "dt=2026-12-11"
    pasta.mkdir(parents=True)
    shutil.copy(PACOTE, pasta / PACOTE.name)
    shutil.copy(_orgaos_com_unidades(tmp_path), pasta / ORGAOS.name)
    manifesto = json.loads((FIXTURE / "manifesto.json").read_text(encoding="utf-8"))
    for arquivo in manifesto["arquivos"]:
        dados = (pasta / arquivo["nome"]).read_bytes()
        arquivo["bytes"], arquivo["sha256"] = len(dados), hashlib.sha256(dados).hexdigest()
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta


def test_o_passo_a_parte_preenche_so_o_contrato_sem_unidade_em_lotes_e_repetir_nao_troca_nada(banco_url, tmp_path):
    linhas = list(_contratos_com_unidades(tmp_path).values())
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        tce_mg.gravar(con, [{**l, "unidade_codigo": None, "unidade": None} for l in linhas])
        destino = _DestinoDoPreenchimento(tce_mg.DestinoBanco(con))
        total = tce_mg.preencher_unidades(str(_pasta_do_download(tmp_path)), destino, [IBGE], lote=2, pausa=0, diz=lambda *_: None)
        assert total == {"lotes": 3, "enviados": 5, "preenchidos": 5, "parou_por": None}
        assert [pedido[1] for pedido in destino.pedidos] == [2, 2, 1]
        no_arquivo = {l["numero_sequencial_no_tribunal"]: (l["unidade_codigo"], l["unidade"], l["atualizado_em"])
                      for l in con.execute(f"SELECT * FROM {tce_mg.TABELA}")}
        esperado = {l["numero_sequencial_no_tribunal"]: (l["unidade_codigo"], l["unidade"]) for l in linhas}
        assert {k: v[:2] for k, v in no_arquivo.items()} == esperado
        outra = tce_mg.preencher_unidades(str(tmp_path / "bruto" / "dt=2026-12-11"),
                                          destino, [IBGE], lote=2, pausa=0, diz=lambda *_: None)
        assert (outra["enviados"], outra["preenchidos"]) == (5, 0)  # nada é trocado
        assert con.execute("SELECT COUNT(*) FROM publicacao WHERE fonte = %s AND unidade IS NOT NULL",
                           (tce_mg.FONTE,)).fetchone()[0] == 0
    finally:
        con.close()


def test_o_passo_a_parte_exige_as_cidades_so_manda_as_pedidas_e_para_no_lote_lento(banco_url, tmp_path):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        destino = _DestinoDoPreenchimento(tce_mg.DestinoBanco(con))
        pasta = str(_pasta_do_download(tmp_path))
        for ruim in (None, [], "3144409", ["123"]):
            with pytest.raises(tce_mg.PedidoInvalido, match="cidades"):
                tce_mg.preencher_unidades(pasta, destino, ruim, diz=lambda *_: None)
        outra = tce_mg.preencher_unidades(pasta, destino, ["3118601"], pausa=0, diz=lambda *_: None)
        assert outra["enviados"] == 0 and destino.pedidos == []  # a cidade do pedido não está no arquivo
        tempos = iter([0.0, 9.0, 9.0, 9.5])  # o primeiro lote leva 9 s, acima do teto de 8 s
        lento = tce_mg.preencher_unidades(pasta, destino, [IBGE], lote=2, pausa=0, diz=lambda *_: None,
                                          relogio=lambda: next(tempos))
        assert lento["lotes"] == 1 and "acima do teto" in lento["parou_por"]
    finally:
        con.close()


def test_a_operacao_da_unidade_recusa_pedido_fora_da_regra(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        boa = {"numero_sequencial_no_tribunal": "1", "unidade_codigo": "02005", "unidade": None}
        for ruim in ({**boa, "unidade_codigo": "2005"}, {**boa, "numero_sequencial_no_tribunal": "x"}, {**boa, "sobra": 1},
                     {"numero_sequencial_no_tribunal": "1"}):
            with pytest.raises(tce_mg.PedidoInvalido):
                tce_mg.preencher_unidade(con, [ruim])
        assert tce_mg.preencher_unidade(con, [boa]) == {"recebidos": 1, "preenchidos": 0}  # sem a linha, nada é criado
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA}").fetchone()[0] == 0
        assert tce_mg.preencher_unidade(con, []) == {"recebidos": 0, "preenchidos": 0}
        with pytest.raises(banco.EventoInvalido):
            banco.executar(con, "contratos_do_tribunal.preencher_unidade", {"contratos": [], "x": 1})
    finally:
        con.close()


def _fotos_das_outras_colunas(con):
    colunas = [c["column_name"] for c in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = 'publicacao' AND column_name NOT IN ('unidade_codigo', 'unidade') ORDER BY ordinal_position")]
    return [tuple(l) for l in con.execute(f"SELECT {', '.join(colunas)} FROM publicacao ORDER BY fonte, chave_origem")]


def test_a_operacao_da_unidade_muda_so_as_duas_colunas_da_cidade_pedida_e_repetir_muda_zero(banco_url, tmp_path):
    linhas = list(_contratos_com_unidades(tmp_path).values())
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        tce_mg.gravar(con, linhas)
        # a publicacao de antes da mudança: sem unidade, e a classificação feita por modelo ou pessoa já gravada
        con.execute("UPDATE publicacao SET unidade_codigo = NULL, unidade = NULL")
        con.execute("UPDATE publicacao SET unidade = 'NOME ANTIGO', unidade_codigo = '02005' WHERE chave_origem = '3979694'")
        # uma linha sem par no arquivo, da mesma cidade, e uma de outra cidade e outra fonte
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, ibge, objeto, lido_em, atualizado_em) "
                    "VALUES ('tce_mg', '999999999', 'contrato', %s, 'sem par', %s, %s)", (IBGE, db.agora_iso(), db.agora_iso()))
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, ibge, objeto, lido_em, atualizado_em) "
                    "VALUES ('pncp', 'P1', 'contrato', %s, 'outra fonte', %s, %s)", (IBGE, db.agora_iso(), db.agora_iso()))
        con.execute(f"UPDATE {tce_mg.TABELA} SET codigo_ibge_da_cidade = '3106200' WHERE numero_sequencial_no_tribunal = '3822422'")
        con.execute("UPDATE publicacao SET ibge = '3106200' WHERE chave_origem = '3822422' AND fonte = 'tce_mg'")
        con.commit() if con.in_transaction else None
        foto = _fotos_das_outras_colunas(con)
        tabelas = ("classificacao_do_contrato_potencial", "contrato_potencial", "termo_do_contrato")
        antes_das_tabelas = {t: [tuple(l) for l in con.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tabelas}

        primeira = banco.executar(con, "contratos_do_tribunal.preencher_a_unidade", {"ibge": IBGE, "limite": 2})
        assert (primeira["lidas"], primeira["completo"], primeira["sem_par_no_arquivo"]) == (2, False, None)
        resto = banco.executar(con, "contratos_do_tribunal.preencher_a_unidade", {"ibge": IBGE, "depois_de": primeira["proxima"]})
        assert resto["completo"] is True and resto["sem_par_no_arquivo"] == 1  # a 999999999 fica como está e é contada
        assert primeira["mudadas"] + resto["mudadas"] == 4  # 4 contratos da cidade, o 3979694 só tinha o nome antigo
        na_comum = {l["chave_origem"]: (l["unidade_codigo"], l["unidade"]) for l in con.execute(
            "SELECT chave_origem, unidade_codigo, unidade FROM publicacao WHERE fonte = 'tce_mg'")}
        assert na_comum["3979694"] == ("02005", "SECRETARIA MUNICIPAL DE SAUDE")
        assert na_comum["4026477"] == ("02009", "SECRETARIA MUNICIPAL DE OBRAS")
        assert na_comum["3822422"] == (None, None)  # a cidade é outra: o IBGE pedido não alcança
        assert na_comum["999999999"] == (None, None)
        assert con.execute("SELECT unidade FROM publicacao WHERE fonte = 'pncp'").fetchone()[0] is None
        assert _fotos_das_outras_colunas(con) == foto  # nenhuma outra coluna mudou, nem o atualizado_em
        for t in tabelas:
            assert [tuple(l) for l in con.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] == antes_das_tabelas[t]

        de_novo = banco.executar(con, "contratos_do_tribunal.preencher_a_unidade", {"ibge": IBGE})
        assert de_novo["mudadas"] == 0 and de_novo["completo"] is True
        # o arquivo sem unidade não apaga a que a publicacao já tem
        con.execute(f"UPDATE {tce_mg.TABELA} SET unidade_codigo = NULL, unidade = NULL WHERE codigo_ibge_da_cidade = %s", (IBGE,))
        assert banco.executar(con, "contratos_do_tribunal.preencher_a_unidade", {"ibge": IBGE})["mudadas"] == 0
        assert na_comum["3979694"] == tuple(con.execute(
            "SELECT unidade_codigo, unidade FROM publicacao WHERE chave_origem = '3979694' AND fonte = 'tce_mg'").fetchone())
    finally:
        con.close()


def test_levar_de_novo_com_a_unidade_vazia_no_arquivo_nao_apaga_a_da_publicacao(banco_url, tmp_path):
    linhas = list(_contratos_com_unidades(tmp_path).values())
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        tce_mg.gravar(con, linhas)
        con.execute(f"UPDATE {tce_mg.TABELA} SET unidade_codigo = NULL, unidade = NULL")
        tce_mg.levar_para_a_tabela_comum(con)
        assert con.execute("SELECT COUNT(*) FROM publicacao WHERE fonte = 'tce_mg' AND unidade_codigo IS NOT NULL").fetchone()[0] == 5
    finally:
        con.close()


def test_a_operacao_nova_da_unidade_recusa_pedido_fora_da_regra(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        for ruim in ({}, {"ibge": "311860"}, {"ibge": 3118601}, {"ibge": "3118601", "limite": 501}, {"ibge": "3118601", "depois_de": 1}):
            with pytest.raises(tce_mg.PedidoInvalido):
                tce_mg.preencher_a_unidade(con, ruim.get("ibge"), ruim.get("depois_de"), ruim.get("limite"))
        with pytest.raises(banco.EventoInvalido):
            banco.executar(con, "contratos_do_tribunal.preencher_a_unidade", {"ibge": "3118601", "x": 1})
        assert tce_mg.preencher_a_unidade(con, "3118601") == {"mudadas": 0, "lidas": 0, "proxima": None, "completo": True,
                                                            "sem_par_no_arquivo": 0}
    finally:
        con.close()


# ---------------------------------------------------------------- a apostila, o terceiro tipo de termo (23/12/2026)

REAJUSTE_NA_LEI_ANTIGA = "1 - VARIAÇÃO DO VALOR CONTRATUAL PARA FAZER FACE AO REAJUSTE OU À REPACTUAÇÃO DE PREÇOS PREVISTOS NO PRÓPRIO CONTRATO"
REAJUSTE_NA_LEI_NOVA = "1 - REAJUSTE DE PREÇO PREVISTO NO CONTRATO"
EMPENHO = "3 - EMPENHO DE DOTAÇÕES ORÇAMENTÁRIAS"


def _apostila(chave: str, contrato: str, dia: str, tipo: str = REAJUSTE_NA_LEI_NOVA, valor: str = "0", numero: str = "1") -> dict:
    """Uma linha do apostContrato.csv, com as colunas do arquivo real de 17/12/2026."""
    return {"seq_apostilamento": chave, "seq_contrato": contrato, "seq_orgao": PREFEITURA, "cod_orgao": "02",
            "num_ano_referencia": dia[:4], "num_mes_referencia": "1", "dsc_tipo_apost": tipo, "num_apostilamento": numero,
            "dat_apostilamento": dia, "dsc_tipo_alteracao": "1 - ACRÉSCIMO DE VALOR", "dsc_alteracao": 'REAJUSTE "IPCA"',
            "vlr_apostilamento": valor}


def _com_apostilas() -> dict[int, dict[str, list[dict]]]:
    """Os pacotes de _de_dezembro com 6 apostilas, em dois anos: a do contrato de outro ano, a do que tem outra chave (nos
    dois anos), a do contrato que só tem apostila, a de um contrato fora do arquivo, e uma linha sem chave, que não entra."""
    anos = _de_dezembro()
    anos[2025]["apostContrato"] = [
        _apostila("71", "100", "20250110", REAJUSTE_NA_LEI_ANTIGA, "1500.75"), _apostila("72", "300", "20250301"),
        _apostila("73", "101", "20250401")]
    anos[2026]["apostContrato"] = [
        _apostila("74", "100", "20260201", EMPENHO, numero="2"), _apostila("75", "300", "20260301", numero="2"),
        _apostila("76", "777", "20260401"), _apostila("", "100", "20260401")]
    return anos


def _apostilas_do_banco(con) -> dict[str, tuple]:
    return {linha["chave_origem"]: tuple(linha)[1:] for linha in con.execute(
        "SELECT chave_origem, chave_origem_do_contrato, assinado_em, ano_do_arquivo FROM termo_do_contrato "
        "WHERE tipo = 'apostila' ORDER BY chave_origem")}


AS_SEIS = {"71": ("100", "2025-01-10", 2025), "72": ("900", "2025-03-01", 2025), "73": ("101", "2025-04-01", 2025),
           "74": ("100", "2026-02-01", 2026), "75": ("900", "2026-03-01", 2026), "76": ("777", "2026-04-01", 2026)}


def test_a_apostila_entra_pelo_comando_a_parte_sem_mudar_contrato_e_a_segunda_rodada_grava_zero(banco_url, tmp_path, capsys):
    """O caminho da publicação: a base já tem o arquivo inteiro sem as apostilas, e o comando as grava em lotes."""
    sem = _download_de_anos(tmp_path / "sem", "2026-12-11", _de_dezembro())
    com = _download_de_anos(tmp_path / "com", "2026-12-11", _com_apostilas())
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        tce_mg.carregar(str(sem), tce_mg.DestinoBanco(con), **SILENCIO)

        def do_contrato() -> list[tuple]:
            return [tuple(linha) for linha in con.execute("SELECT * FROM publicacao ORDER BY fonte, chave_origem")]

        antes, outros_termos = do_contrato(), _da_base(con)[1]
        sonos: list[float] = []
        total = tce_mg.carregar_apostilas(str(com), tce_mg.DestinoBanco(con), [IBGE], lote=4, dorme=sonos.append, **SILENCIO)
        assert total == {"lotes": 2, "enviadas": 6, "gravadas": 6, "iguais": 0, "sem_contrato_na_hora": 1, "parou_por": None}
        assert sonos == [tce_mg.PAUSA_ENTRE_FATIAS_S]
        assert _apostilas_do_banco(con) == AS_SEIS
        assert dict(con.execute("SELECT numero, tipo_na_fonte, alteracao_de_valor, descricao, valor, novo_fim_da_vigencia, "
                                "rescindido_em FROM termo_do_contrato WHERE chave_origem = '71'").fetchone()) == {
            "numero": "1", "tipo_na_fonte": REAJUSTE_NA_LEI_ANTIGA, "alteracao_de_valor": "1 - ACRÉSCIMO DE VALOR",
            "descricao": 'REAJUSTE "IPCA"', "valor": 1500.75, "novo_fim_da_vigencia": None, "rescindido_em": None}
        # O fim, os aditivos e a rescisão de todo contrato, e a linha inteira dele, são os mesmos.
        assert do_contrato() == antes
        assert [t for t in _da_base(con)[1] if t["tipo"] != "apostila"] == outros_termos

        # A segunda rodada, pela linha de comando e com todas as cidades, grava 0.
        capsys.readouterr()
        assert tce_mg.main(["apostilas", str(com), "--banco", banco_url, "--pausa", "0"]) == 0
        impresso = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert (impresso["enviadas"], impresso["gravadas"], impresso["iguais"]) == (6, 0, 6)

        # A data do último reajuste de cada contrato (a consulta de docs/banco_de_dados.md): o empenho não conta.
        reajustes = con.execute(
            "SELECT chave_origem_do_contrato, MAX(assinado_em) FROM termo_do_contrato WHERE fonte = 'tce_mg' "
            "AND tipo = 'apostila' AND tipo_na_fonte LIKE '1 - %' GROUP BY 1 ORDER BY 1").fetchall()
        assert [tuple(linha) for linha in reajustes] == [
            ("100", "2025-01-10"), ("101", "2025-04-01"), ("777", "2026-04-01"), ("900", "2026-03-01")]
        assert tce_mg.contar_termos(con)["termos_por_fonte_e_tipo"][1] == {
            "fonte": "tce_mg", "tipo": "apostila", "termos": 6, "com_contrato": 5, "sem_contrato": 1, "com_data": 6,
            "sem_data": 0, "com_data_nova_depois_da_data_pedida": 0}
    finally:
        con.close()


def test_a_carga_da_noite_grava_a_apostila_nova_e_deixa_a_base_igual_a_do_comando_a_parte(banco_url, tmp_path):
    """A pasta nova que chega depois: com so_o_que_mudou só a apostila que falta é gravada, com a mesma chave de contrato
    que o comando à parte usa, e por isso nenhuma volta a mudar."""
    primeira = _download_de_anos(tmp_path / "a", "2026-12-11", _com_apostilas())
    nova = _com_apostilas()
    nova[2026]["apostContrato"].append(_apostila("77", "101", "20261215"))
    segunda = _download_de_anos(tmp_path / "b", "2026-12-20", nova)
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        destino = tce_mg.DestinoBanco(con)
        tce_mg.carregar(str(primeira), destino, **SILENCIO)
        assert _apostilas_do_banco(con) == AS_SEIS
        assert tce_mg.carregar_apostilas(str(primeira), destino, pausa=0, **SILENCIO)["gravadas"] == 0
        contratos = _da_base(con)[0]
        total = tce_mg.carregar(str(segunda), destino, so_o_que_mudou=True, **SILENCIO)
        assert (total["contratos"], total["termos"], total["termos_com_outra_chave"]) == (0, 1, 0)
        assert _apostilas_do_banco(con) == {**AS_SEIS, "77": ("101", "2026-12-15", 2026)}
        assert _da_base(con)[0] == contratos
    finally:
        con.close()


def test_o_comando_das_apostilas_para_no_lote_lento_e_na_falha_e_recusa_pedido_fora_da_regra(tmp_path):
    pasta = str(_download_de_anos(tmp_path, "2026-12-11", _com_apostilas()))
    relogio = _Relogio("2026-12-23T13:00:00")

    class Destino:
        def __init__(self, demora=0.0, erro=None):
            self.demora, self.erro, self.lotes = demora, erro, 0

        def pedir(self, op, argumentos):
            assert op == "termos_do_contrato.gravar" and argumentos["so_o_que_mudou"] is True
            self.lotes += 1
            relogio.t += self.demora
            if self.erro:
                raise self.erro
            return {"gravados": len(argumentos["termos"]), "iguais": 0, "sem_contrato_na_hora": 0}

    opcoes = {"lote": 2, "relogio": relogio.relogio, "dorme": relogio.dorme, **SILENCIO}
    lento, falho = Destino(demora=9.0), Destino(erro=RuntimeError("Task timed out"))
    total = tce_mg.carregar_apostilas(pasta, lento, **opcoes)
    assert (total["gravadas"], lento.lotes) == (2, 1) and "acima do teto" in total["parou_por"]
    total = tce_mg.carregar_apostilas(pasta, falho, **opcoes)
    assert (total["gravadas"], falho.lotes) == (0, 1) and "o lote 1 falhou" in total["parou_por"]
    assert tce_mg.carregar_apostilas(pasta, Destino(), ["3118601"], **opcoes)["enviadas"] == 0  # a cidade não está no arquivo
    for errado in ({"lote": 0}, {"lote": 501}):
        with pytest.raises(tce_mg.PedidoInvalido, match="lote"):
            tce_mg.carregar_apostilas(pasta, Destino(), **{**opcoes, **errado})
    for cidades in ([], IBGE, ["123"]):
        with pytest.raises(tce_mg.PedidoInvalido, match="cidades"):
            tce_mg.carregar_apostilas(pasta, Destino(), cidades, **opcoes)
