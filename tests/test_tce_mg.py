"""Os contratos do Tribunal de Contas de Minas na nuvem (contato/tce_mg.py, migração 0019, 12/12/2026).

A fixture em tests/fixtures/tce_mg/dt=2026-12-11/ é um recorte do download real de 11/12/2026: a cidade de Natércia
(3144409) com 6 linhas de contrato (5 contratos, um declarado duas vezes), 1 aditivo, 1 rescisão, 6 contratados (um
deles pessoa física, com o documento mascarado como o Tribunal publica) e os 2 órgãos. O signatário e o
representante foram apagados do recorte, e o orgaoResp.csv não entrou, porque dado de pessoa não entra no
repositório. Um objeto ganhou aspas duplas de propósito, para provar a leitura sem tratar aspas.
"""
import json
import re
from pathlib import Path

import pytest

from contato import db, tce_mg
from contato.lambdas import EventoInvalido, banco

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
    # Datas em AAAA-MM-DD, valor em número e a rescisão lida do arquivo ao lado.
    assert por_chave["3979694"]["assinado_em"] == "2026-02-06"
    assert por_chave["3979694"]["vigencia_fim"] == "2026-12-31"
    assert por_chave["3979694"]["valor_do_contrato"] == 100000.0
    assert por_chave["3979694"]["tipo_do_instrumento"] is None  # o Tribunal escreve " - "
    # Os aditivos não entram mais na linha do contrato: saem de montar_aditivos, e o banco calcula as duas colunas.
    assert set(tce_mg.CAMPOS_QUE_O_BANCO_CALCULA).isdisjoint(tce_mg.CAMPOS)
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
        assert total["contratos"] == 5 and total["cidades"] == 1
        assert total["chamadas"] == 4  # 1 chamada de aditivo e 3 de contrato
        assert total["com_cnpj_do_orgao"] == 5
        # O aditivo do recorte vai antes do contrato dele, fica na tabela dos aditivos e, por não trazer data nova,
        # só conta no contrato.
        assert (total["aditivos"], total["aditivos_sem_contrato_na_hora"]) == (1, 1)
        assert _no_contrato(con, "4026477") == (None, 1)
        contagem = tce_mg.contar_aditivos(con)
        assert (contagem["aditivos"], contagem["com_contrato_no_mesmo_ano"], contagem["sem_data_nova"]) == (1, 1, 1)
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
        assert total2["contratos"] == 5 and total2["chamadas"] == 2
        assert (total2["aditivos"], total2["aditivos_sem_contrato_na_hora"]) == (1, 0)
        assert tce_mg.contar_aditivos(con)["aditivos"] == 1 and _no_contrato(con, "4026477") == (None, 1)
        depois = con.execute(
            f"SELECT numero_sequencial_no_tribunal, lido_em, atualizado_em FROM {tce_mg.TABELA} ORDER BY 1"
        ).fetchall()
        assert len(depois) == 5
        assert {linha["numero_sequencial_no_tribunal"]: linha["lido_em"] for linha in depois} == lidos
        assert all(linha["atualizado_em"] >= linha["lido_em"] for linha in depois)
        assert con.execute("SELECT COUNT(*) FROM progresso_da_leitura_por_data_e_fonte").fetchone()[0] == 1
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
            banco.executar(con, "contratos_do_tribunal.comparar_com_o_portal", {"sql": "x"})
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA}").fetchone()[0] == 0
        # O fornecedor sem CNPJ válido perde o documento e o nome, como na publicacao.
        resultado = tce_mg.gravar(con, [{**boa, "cnpj_do_fornecedor": "123", "nome_do_fornecedor": "FULANO"}])
        assert resultado["gravadas"] == 1
        linha = con.execute(f"SELECT cnpj_do_fornecedor, nome_do_fornecedor FROM {tce_mg.TABELA}").fetchone()
        assert tuple(linha) == (None, None)
    finally:
        con.close()


def _publicacao(con, chave, cnpj, assinada_em, valor, objeto):
    con.execute(
        "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, objeto, valor_final, assinada_em, cancelada, "
        "lido_em, atualizado_em) VALUES ('pncp', %s, 'contrato', %s, 'ORGAO', %s, %s, %s, 0, %s, %s)",
        (chave, cnpj, objeto, valor, assinada_em, db.agora_iso(), db.agora_iso()),
    )


def test_compara_com_o_portal_pelas_duas_reguas_e_grava_o_resultado_na_linha(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con, com_camara=False)  # a Câmara fica fora do mapa: o contrato dela sai como orgao_sem_cnpj
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        with db.escrever(con):
            # Régua A: mesmo CNPJ, 3 dias de diferença, valor igual até 1%.
            _publicacao(con, "A-valor", CNPJ_PREFEITURA, "2026-07-20", 71405.72 * 1.005, "OBRA DE COBERTURA")
            # Régua B: mesmo CNPJ, 2 dias, valor diferente, 5 palavras em comum e metade do texto mais curto.
            _publicacao(con, "B-objeto", CNPJ_PREFEITURA, "2026-04-30", 999.0,
                        "Aquisição de kits escolares conforme edital para os alunos da rede municipal")
            # Fora da janela de 31 dias, mesmo com o valor igual: não casa.
            _publicacao(con, "longe", CNPJ_PREFEITURA, "2026-04-10", 100000.0, "SHOW")
            # Outro CNPJ, mesmo valor e data: não casa.
            _publicacao(con, "outro-orgao", "99999999000199", "2026-07-13", 246312.5, "MAO DE OBRA MECANICA")
        resultado = banco.executar(con, "contratos_do_tribunal.comparar_com_o_portal", {"limite": 10})
        assert resultado == {"comparadas": 5, "portal_tem": 2, "portal_nao_tem": 2, "orgao_sem_cnpj": 1,
                             "mesmo_valor": 1, "mesmo_objeto": 1, "proxima": None}
        linhas = {
            linha["numero_sequencial_no_tribunal"]: tuple(linha)[1:]
            for linha in con.execute(
                f"SELECT numero_sequencial_no_tribunal, {', '.join(tce_mg.COLUNAS_DA_COMPARACAO[:3])} FROM {tce_mg.TABELA}"
            ).fetchall()
        }
        assert linhas["4026477"] == ("A-valor", "portal_tem", "mesmo_valor")
        assert linhas["3980434"] == ("B-objeto", "portal_tem", "mesmo_objeto")
        assert linhas["3979694"] == (None, "portal_nao_tem", None)
        assert linhas["4026483"] == (None, "portal_nao_tem", None)
        assert linhas["3822422"] == (None, "orgao_sem_cnpj", None)
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA} WHERE comparado_em IS NULL").fetchone()[0] == 0
        # A segunda chamada não tem fila. Com refazer, tudo entra de novo.
        assert tce_mg.comparar_com_o_portal(con)["comparadas"] == 0
        assert tce_mg.comparar_com_o_portal(con, refazer=True)["comparadas"] == 5
        # Em fatias de 2, a proxima encadeia as chamadas.
        primeira = tce_mg.comparar_com_o_portal(con, limite=2, refazer=True)
        assert primeira["comparadas"] == 2 and primeira["proxima"] == "3979694"
        segunda = tce_mg.comparar_com_o_portal(con, depois_de=primeira["proxima"], limite=2, refazer=True)
        assert segunda["comparadas"] == 2 and segunda["proxima"] == "4026477"
        assert tce_mg.comparar(tce_mg.DestinoBanco(con), diz=lambda *_: None)["comparadas"] == 0
    finally:
        con.close()


def test_as_reguas_de_casamento():
    assert tce_mg.valores_parecidos(100.0, 100.9)
    assert not tce_mg.valores_parecidos(100.0, 102.0)
    assert not tce_mg.valores_parecidos(None, 1.0)
    assert tce_mg.objetos_parecidos("aquisição de kits escolares conforme edital",
                                    "AQUISICAO DE KITS ESCOLARES CONFORME EDITAL PARA ALUNOS")
    assert not tce_mg.objetos_parecidos("aquisição de kits", "AQUISICAO DE KITS")  # só 2 palavras em comum
    assert tce_mg.palavras("Prestação de serviço, URA 2026") == {"prestacao", "servico", "ura", "2026"}
    contrato = {"assinado_em": "2026-07-17", "valor_do_contrato": 1000.0, "objeto": "x"}
    perto = {"chave_origem": "perto", "assinada_em": "2026-07-18", "valor_final": 1000.0, "objeto": "y"}
    longe = {"chave_origem": "longe", "assinada_em": "2026-08-10", "valor_final": 1000.0, "objeto": "y"}
    assert tce_mg.casar(contrato, [longe, perto]) == ("perto", "mesmo_valor")
    assert tce_mg.casar({**contrato, "assinado_em": None}, [perto]) is None
    with pytest.raises(tce_mg.PedidoInvalido):
        tce_mg.comparar_com_o_portal(None, limite=0)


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
    assert tce_mg.main(["comparar", "--banco", banco_url]) == 0
    resumo = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert resumo["comparadas"] == 5 and resumo["portal_nao_tem"] == 5
    assert tce_mg.data_do_arquivo("s3://balde/bruto/tce_mg/dt=2026-12-11/") == "2026-12-11"
    with pytest.raises(tce_mg.ArquivoInvalido):
        tce_mg.data_do_arquivo("/tmp/sem_data")
    with pytest.raises(tce_mg.ArquivoInvalido):
        tce_mg.abrir_pacote(str(FIXTURE), "nao_existe.zip")


def test_a_comparacao_poe_os_tetos_no_banco_e_volta_ao_padrao_mesmo_com_erro(banco_url, monkeypatch):
    """O incidente de 12/12/2026: sem statement_timeout, a leitura cortada pelos 15 s da função continuava no banco.
    Durante a comparação cada comando tem o teto de 10 s, a transação que grava tem o teto de 3 s parada, e depois os
    dois voltam ao padrão da sessão, também quando a fatia termina em erro (e aí nada é gravado)."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con, com_camara=False)
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        padrao = tuple(con.execute(f"SHOW {nome}").fetchone()[0]
                       for nome in ("statement_timeout", "idle_in_transaction_session_timeout"))
        vistos = []
        casar = tce_mg.casar

        def casar_que_olha(contrato, candidatos):
            vistos.append(tuple(con.execute(f"SHOW {nome}").fetchone()[0]
                                for nome in ("statement_timeout", "idle_in_transaction_session_timeout")))
            return casar(contrato, candidatos)

        monkeypatch.setattr(tce_mg, "casar", casar_que_olha)
        assert tce_mg.comparar_com_o_portal(con, limite=10)["comparadas"] == 5
        assert set(vistos) == {("10s", "3s")}
        assert tuple(con.execute(f"SHOW {nome}").fetchone()[0]
                     for nome in ("statement_timeout", "idle_in_transaction_session_timeout")) == padrao

        def casar_que_quebra(contrato, candidatos):
            raise RuntimeError("quebrou no meio da fatia")

        monkeypatch.setattr(tce_mg, "casar", casar_que_quebra)
        antes = con.execute(f"SELECT max(comparado_em) FROM {tce_mg.TABELA}").fetchone()[0]
        with pytest.raises(RuntimeError):
            tce_mg.comparar_com_o_portal(con, limite=10, refazer=True)
        assert con.execute(f"SELECT max(comparado_em) FROM {tce_mg.TABELA}").fetchone()[0] == antes
        assert con.execute("SHOW statement_timeout").fetchone()[0] == padrao[0]
    finally:
        con.close()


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
        return {"comparadas": comparadas, "portal_nao_tem": comparadas, "proxima": proxima}


def test_a_linha_de_comando_anda_uma_fatia_por_vez_e_para_na_rodada_da_coleta():
    """Fatias de 200, uma por vez, com a pausa entre elas. A fatia que cairia às 15:08:03 (a rodada da coleta das
    15:08) espera até as 15:11:00, e a fila que acaba encerra sem motivo de parada."""
    r = _Relogio("2026-12-12T15:07:56")
    destino = _DestinoFalso(r, [(1.5, 200, "100"), (1.5, 200, "200"), (1.5, 50, None)])
    total = tce_mg.comparar(destino, maximo=10_000, diz=lambda *_: None, limite=200, pausa=2.0, teto_da_fatia=8.0,
                            respeita_a_coleta=True, relogio=r.relogio, agora=r.agora, dorme=r.dorme)
    assert [p["depois_de"] for p in destino.pedidos] == ["", "100", "200"]
    assert {p["limite"] for p in destino.pedidos} == {200}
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
                            relogio=r.relogio, agora=r.agora, dorme=r.dorme)
    assert len(lenta.pedidos) == 2 and total["proxima"] == "200"
    assert total["parou_por"].startswith("fatia lenta: 9.0 s")
    quebrada = _DestinoFalso(r, [(1.5, 200, "100"), RuntimeError("contratos_do_tribunal: QueryCanceled"), (1.0, 1, None)])
    total = tce_mg.comparar(quebrada, diz=lambda *_: None, limite=200, relogio=r.relogio, agora=r.agora, dorme=r.dorme)
    assert len(quebrada.pedidos) == 2 and total["comparadas"] == 200
    assert "QueryCanceled" in total["parou_por"] and total["proxima"] == "100"
    with pytest.raises(tce_mg.PedidoInvalido):
        tce_mg.comparar(quebrada, limite=501)


# ---------------------------------------------------------------------------------------------------------
# Os aditivos de qualquer ano (migração 0023, 14/12/2026). As linhas daqui são de teste, escritas à mão.


def _contrato(chave, ano, fim="2022-12-31", **outros):
    return {"numero_sequencial_no_tribunal": chave, "ano_do_exercicio": ano, "codigo_ibge_da_cidade": IBGE,
            "numero_sequencial_do_orgao": "1332", "tipo_do_orgao": "prefeitura",
            "objeto": "LICENCA DE USO DE SOFTWARE DE TESTE", "data_do_arquivo": "2026-12-11", "vigencia_fim": fim, **outros}


def _aditivo(chave, contrato, ano, novo_fim, assinado_em=None):
    return {"numero_sequencial_do_aditivo_no_tribunal": chave, "numero_sequencial_do_contrato_no_tribunal": contrato,
            "ano_do_exercicio": ano, "codigo_ibge_da_cidade": IBGE, "data_do_arquivo": "2026-12-11",
            "novo_fim_da_vigencia": novo_fim, "assinado_em": assinado_em,
            "tipo_do_aditivo": "7 - ALTERAÇÃO DE PRAZO DE VIGENCIA"}


def _no_contrato(con, chave):
    """(fim_da_vigencia_pelos_aditivos, quantidade_de_aditivos) da linha do contrato."""
    linha = con.execute(f"SELECT fim_da_vigencia_pelos_aditivos, quantidade_de_aditivos FROM {tce_mg.TABELA} "
                        "WHERE numero_sequencial_no_tribunal = %s", (chave,)).fetchone()
    return linha["fim_da_vigencia_pelos_aditivos"], linha["quantidade_de_aditivos"]


def _total(con, tabela):
    return con.execute(f"SELECT COUNT(*) AS total FROM {tabela}").fetchone()["total"]


def test_monta_todo_aditivo_do_csv_com_ou_sem_contrato_e_com_ou_sem_data():
    csvs = {
        "contratos": [{"seq_contrato": "900001"}],
        "termoContrato": [
            {"seq_termo_aditivo": "800001", "seq_contrato": "900001", "seq_orgao": "1332", "num_termo_aditivo": "1",
             "dat_ass_termo": "20221220", "dsc_tipo_termo": "7 - ALTERAÇÃO DE PRAZO DE VIGENCIA",
             "dsc_tipo_alteracao": "3 - NÃO HOUVE ALTERAÇÃO DE VALOR", "dsc_alteracao": "TEXTO LIVRE QUE NAO ENTRA",
             "dat_novo_termino": "20231231", "vlr_termo_aditivo": "0"},
            {"seq_termo_aditivo": "800002", "seq_contrato": "700009", "dat_ass_termo": "20221221",
             "dsc_tipo_termo": "4 - REAJUSTE", "dat_novo_termino": " - ", "vlr_termo_aditivo": "1500.5"},
            {"seq_termo_aditivo": "", "seq_contrato": "900001", "dat_novo_termino": "20241231"},
            {"seq_termo_aditivo": "800003", "seq_contrato": "", "dat_novo_termino": "20241231"},
        ],
    }
    montados = tce_mg.montar_aditivos(csvs, 2022, IBGE, "2026-12-11")
    aditivos = {a["numero_sequencial_do_aditivo_no_tribunal"]: a for a in montados}
    assert sorted(aditivos) == ["800001", "800002"]  # a linha sem a chave do aditivo ou do contrato fica de fora
    assert all(set(a) == set(tce_mg.CAMPOS_DO_ADITIVO) for a in montados)
    assert aditivos["800001"]["numero_sequencial_do_contrato_no_tribunal"] == "900001"
    assert (aditivos["800001"]["assinado_em"], aditivos["800001"]["novo_fim_da_vigencia"]) == ("2022-12-20", "2023-12-31")
    # O aditivo do contrato que não está no zip entra do mesmo jeito, e o que não traz data nova entra sem data.
    assert aditivos["800002"]["numero_sequencial_do_contrato_no_tribunal"] == "700009"
    assert (aditivos["800002"]["novo_fim_da_vigencia"], aditivos["800002"]["valor_do_aditivo"]) == (None, 1500.5)
    assert "TEXTO LIVRE" not in json.dumps(montados, ensure_ascii=False)
    # O aditivo do recorte de Natércia sai inteiro do leitor, com a chave do contrato dele.
    (cidade,) = tce_mg.ler_cidades(PACOTE, "2026-12-11", tce_mg.ler_orgaos(ORGAOS))
    assert [(a["numero_sequencial_do_aditivo_no_tribunal"], a["numero_sequencial_do_contrato_no_tribunal"],
             a["novo_fim_da_vigencia"]) for a in cidade[4]] == [("8152452", "4026477", None)]


def test_o_aditivo_do_mesmo_ano_e_o_de_outro_ano_mudam_a_data_do_contrato(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        banco.executar(con, "contratos_do_tribunal.gravar", {"contratos": [_contrato("900001", 2022)]})
        assert _no_contrato(con, "900001") == (None, 0)
        # O aditivo do pacote do mesmo ano.
        r = banco.executar(con, "aditivos_do_tribunal.gravar", {"aditivos": [_aditivo("800001", "900001", 2022, "2023-12-31")]})
        assert r == {"gravados": 1, "com_data_nova": 1, "sem_contrato_na_hora": 0, "contratos_refeitos": 1}
        assert _no_contrato(con, "900001") == ("2023-12-31", 1)
        # O aditivo do pacote de 2026 acha o contrato de 2022: era o que se perdia até 14/12/2026.
        r = banco.executar(con, "aditivos_do_tribunal.gravar", {"aditivos": [_aditivo("800002", "900001", 2026, "2027-12-31")]})
        assert r["contratos_refeitos"] == 1
        assert _no_contrato(con, "900001") == ("2027-12-31", 2)
        # A data original do contrato fica como veio.
        assert con.execute(f"SELECT vigencia_fim FROM {tce_mg.TABELA}").fetchone()["vigencia_fim"] == "2022-12-31"
        contagem = banco.executar(con, "aditivos_do_tribunal.contar", {})
        assert (contagem["aditivos"], contagem["com_contrato"], contagem["com_contrato_no_mesmo_ano"],
                contagem["com_contrato_em_outro_ano"], contagem["sem_contrato"]) == (2, 2, 1, 1, 0)
    finally:
        con.close()


def test_o_aditivo_sem_contrato_fica_guardado_e_contado_e_vale_quando_o_contrato_chega(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        r = tce_mg.gravar_aditivos(con, [_aditivo("800003", "900002", 2025, "2026-12-31")])
        assert r == {"gravados": 1, "com_data_nova": 1, "sem_contrato_na_hora": 1, "contratos_refeitos": 0}
        # O aditivo fica guardado, e nenhum contrato é inventado.
        assert (_total(con, tce_mg.TABELA_DOS_ADITIVOS), _total(con, tce_mg.TABELA)) == (1, 0)
        contagem = tce_mg.contar_aditivos(con)
        assert (contagem["aditivos"], contagem["com_contrato"], contagem["sem_contrato"], contagem["com_data_nova"]) == (1, 0, 1, 1)
        # O contrato chega depois (outro pacote, outra carga), e a gravação dele acha o aditivo que já estava guardado.
        tce_mg.gravar(con, [_contrato("900002", 2022)])
        assert _no_contrato(con, "900002") == ("2026-12-31", 1)
        contagem = tce_mg.contar_aditivos(con)
        assert (contagem["com_contrato"], contagem["com_contrato_em_outro_ano"], contagem["sem_contrato"]) == (1, 1, 0)
    finally:
        con.close()


def test_o_aditivo_sem_data_nova_conta_e_nao_muda_a_data(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        tce_mg.gravar(con, [_contrato("900003", 2023, fim="2023-12-31")])
        r = tce_mg.gravar_aditivos(con, [_aditivo("800004", "900003", 2024, None)])  # reajuste, sem data nova
        assert (r["com_data_nova"], r["contratos_refeitos"]) == (0, 1)
        assert _no_contrato(con, "900003") == (None, 1)
        tce_mg.gravar_aditivos(con, [_aditivo("800005", "900003", 2024, "2025-12-31")])
        tce_mg.gravar_aditivos(con, [_aditivo("800006", "900003", 2025, None)])  # outro sem data, depois do que tem
        assert _no_contrato(con, "900003") == ("2025-12-31", 3)
        contagem = tce_mg.contar_aditivos(con)
        assert (contagem["com_data_nova"], contagem["sem_data_nova"]) == (1, 2)
    finally:
        con.close()


def test_dois_aditivos_do_mesmo_contrato_vale_a_maior_data_e_a_regra_mora_num_lugar_so(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        tce_mg.gravar(con, [_contrato("900004", 2022)])
        # Dois aditivos assinados no mesmo dia, o de chave maior com a data menor.
        tce_mg.gravar_aditivos(con, [_aditivo("800007", "900004", 2026, "2027-02-28", assinado_em="2026-02-28"),
                                     _aditivo("800008", "900004", 2026, "2026-02-28", assinado_em="2026-02-28")])
        assert _no_contrato(con, "900004") == ("2027-02-28", 2)
        # A regra é a que o leitor já usava (a maior data nova), escrita num lugar só, que a conta do banco usa.
        assert tce_mg.DATA_QUE_VALE_ENTRE_OS_ADITIVOS == "MAX(a.novo_fim_da_vigencia)"
        assert tce_mg.DATA_QUE_VALE_ENTRE_OS_ADITIVOS in tce_mg._REFAZER_NO_CONTRATO
        # Não há teto: a data absurda vale como veio, como antes, e a contagem diz quantas existem depois de uma data.
        tce_mg.gravar_aditivos(con, [_aditivo("800009", "900004", 2022, "2202-11-22")])
        assert _no_contrato(con, "900004") == ("2202-11-22", 3)
        assert tce_mg.contar_aditivos(con, "2036-12-31")["com_data_nova_depois_da_data_pedida"] == 1
        assert tce_mg.contar_aditivos(con)["com_data_nova_depois_da_data_pedida"] == 0
    finally:
        con.close()


def test_a_carga_repetida_nao_repete_aditivo_e_o_contrato_regravado_nao_perde_a_data(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        tce_mg.gravar(con, [_contrato("900005", 2022)])
        aditivos = [_aditivo("800010", "900005", 2025, "2026-12-31"), _aditivo("800011", "900005", 2026, "2027-12-31")]
        tce_mg.gravar_aditivos(con, aditivos)
        r = tce_mg.gravar_aditivos(con, aditivos)  # a mesma carga de novo
        assert (r["gravados"], r["contratos_refeitos"]) == (2, 0)
        assert _total(con, tce_mg.TABELA_DOS_ADITIVOS) == 2
        # A carga mensal regrava o contrato, e o pedido de um programa antigo ainda traz as duas colunas: o valor dele
        # não é gravado, e o contrato continua com a data dos aditivos de todos os anos.
        tce_mg.gravar(con, [_contrato("900005", 2022)])
        tce_mg.gravar(con, [_contrato("900005", 2022, fim_da_vigencia_pelos_aditivos=None, quantidade_de_aditivos=0)])
        assert _no_contrato(con, "900005") == ("2027-12-31", 2)
    finally:
        con.close()


def test_a_carga_so_dos_aditivos_nao_regrava_contrato_nem_fecha_cidade(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        total = tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), so_aditivos=True, diz=lambda *_: None)
        assert (total["aditivos"], total["contratos"], total["cidades"], total["chamadas"]) == (1, 0, 1, 1)
        assert (_total(con, tce_mg.TABELA_DOS_ADITIVOS), _total(con, tce_mg.TABELA)) == (1, 0)
        assert _total(con, "progresso_da_leitura_por_data_e_fonte") == 0
    finally:
        con.close()


def test_recusa_o_aditivo_fora_da_regra_e_a_linha_de_comando_conta(banco_url, capsys):
    con = db.conectar("venda", banco_url)
    try:
        bom = _aditivo("800012", "900006", 2026, None)
        for ruim in ({"numero_sequencial_do_aditivo_no_tribunal": "x"}, {**bom, "a_mais": 1},
                     {**bom, "numero_sequencial_do_contrato_no_tribunal": ""}, {**bom, "novo_fim_da_vigencia": "31/12/2027"},
                     {**bom, "valor_do_aditivo": -1}, {**bom, "ano_do_exercicio": 1999}):
            with pytest.raises(tce_mg.PedidoInvalido, match="aditivo 1"):
                tce_mg.gravar_aditivos(con, [ruim])
        with pytest.raises(tce_mg.PedidoInvalido, match="data_nova_depois_de"):
            tce_mg.contar_aditivos(con, "2036")
        with pytest.raises(EventoInvalido):
            banco.executar(con, "aditivos_do_tribunal.gravar", {"linhas": []})
        with pytest.raises(EventoInvalido):
            banco.executar(con, "aditivos_do_tribunal.contar", {"outra": 1})
        assert _total(con, tce_mg.TABELA_DOS_ADITIVOS) == 0
        assert {"aditivos_do_tribunal.gravar", "aditivos_do_tribunal.contar"} <= set(banco.OPERACOES)
    finally:
        con.close()
    # A linha de comando conta os aditivos pelo mesmo caminho.
    assert tce_mg.main(["aditivos", "--banco", banco_url, "--data-nova-depois-de", "2036-12-31"]) == 0
    saida = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (saida["aditivos"], saida["data_nova_depois_de"]) == (0, "2036-12-31")
