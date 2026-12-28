"""A carga das fontes fechadas na nuvem, toda noite, e o relógio da comparação do Tribunal de Contas de Minas.

O job contato/jobs/carga_fonte_fechada.py (16/12/2026, antes carga_tce_mg.py, de 12/12/2026) roda aqui contra o banco de
teste, com o S3 de mentira de tests/fonte_fechada_apoio.py, e o arquivo chega a ele pelo mesmo envio que o Mac usa. O
arquivo é o recorte de tests/fixtures/tce_mg/dt=2026-12-11/ ou um pacote pequeno montado no próprio teste, na forma do
Tribunal, para ter mais de uma cidade e mais de um ano. A segunda fonte fechada é inventada, com o leitor dela feito no
próprio teste. O Terraform e o YAML do fluxo são lidos como texto. Nada fala com a nuvem.
"""
import datetime as dt
import io
import json
import plistlib
import re
import sys
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from carga_mapa import evento
from contato import db, envio_de_fonte_fechada, fonte_fechada, marca, tce_mg, termo_do_contrato
from contato.jobs import carga_fonte_fechada as job
from contato.lambdas import banco
from tests.fonte_fechada_apoio import BALDE, S3Falso, pasta_de_download
from tests.test_tce_mg import CNPJ_PREFEITURA, FIXTURE, _de_dezembro, _download_de_anos, _mapa

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "carga_mapa"
ORIGEM = f"s3://{BALDE}/bruto/tce_mg/dt=2026-12-11"
INVENTADA = "tribunal_inventado"
NATERCIA, ABADIA = "3144409", "3100104"


@pytest.fixture
def nuvem(monkeypatch, tmp_path):
    """O S3 com o download de 11/12/2026 que o Mac enviou, o barramento de mentira e o dia da rodada, que o teste troca.
    visita(dia, motivo) manda a data da última visita ao site, como o Mac faz."""
    tudo = SimpleNamespace(s3=S3Falso(), barramento=evento.PublicadorMemoria(), dia=dt.date(2026, 12, 18))

    def visita(dia: str | None, motivo: str = "", fonte: str = "tce_mg") -> None:
        arquivo = tmp_path / "visita.json"
        arquivo.write_text(json.dumps({"fonte": fonte, "ultima_visita": dia, "motivo": motivo}), encoding="utf-8")
        envio_de_fonte_fechada.envia_visita(fonte, arquivo, tudo.s3)

    tudo.visita = visita
    envio_de_fonte_fechada.envia("tce_mg", FIXTURE, tudo.s3, diz=lambda *_: None)
    visita("2026-12-18")
    monkeypatch.setattr(job, "cliente_s3", lambda: tudo.s3)
    monkeypatch.setattr(job, "cliente_eventos", lambda: tudo.barramento)
    monkeypatch.setattr(job, "hoje", lambda: tudo.dia)
    for variavel in ("CONTATO_BANCO_RESTRITO", "CARGA_BALDE", "CARGA_BARRAMENTO"):
        monkeypatch.delenv(variavel, raising=False)
    return tudo


@pytest.fixture
def banco_com_mapa(banco_url):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
    finally:
        con.close()
    return banco_url


@pytest.fixture
def segunda_fonte(monkeypatch):
    """Uma fonte fechada inventada: a linha dela no registro e o leitor dela, e nenhuma linha trocada no envio, no job nem
    na prova. O arquivo dela tem um contrato por linha, com a chave, o CNPJ do órgão, o objeto e o fim da vigência."""
    leitor = ModuleType("leitor_inventado")

    def carregar(origem, destino, cliente_s3=None, so_o_que_mudou=False):
        balde, _, pasta = origem.removeprefix("s3://").partition("/")
        corpo = cliente_s3.get_object(Bucket=balde, Key=f"{pasta}/contratos.txt")["Body"].read().decode()
        linhas, agora = [linha.split("|") for linha in corpo.splitlines()], db.agora_iso()
        with db.escrever(destino.con), destino.con.cursor() as cursor:
            for chave, cnpj, objeto, vence in linhas:
                destino.con.execute(
                    "INSERT INTO publicacao (fonte, chave_origem, etapa, cnpj_orgao, objeto, vigencia_fim, lido_em, "
                    "atualizado_em) VALUES (%s, %s, 'contrato', %s, %s, %s, %s, %s)",
                    (INVENTADA, chave, cnpj, objeto, vence or None, agora, agora))
            marca.marcar_as_gravadas(destino.con, cursor, INVENTADA, [linha[0] for linha in linhas], agora)
            destino.con.execute(
                "INSERT INTO progresso_da_leitura_por_data_e_fonte (fonte, lista, pedaco, etapa, dia, total_fonte, "
                "total_gravado, primeira_leitura_em, lido_em) VALUES (%s, 'contratos', %s, 'contrato', %s, %s, %s, %s, %s)",
                (INVENTADA, *[fonte_fechada.dia_da_pasta(origem)] * 2, len(linhas), len(linhas), agora, agora))
        return {"contratos": len(linhas)}

    def ja_carregado(con, dia, manifesto):
        return con.execute("SELECT 1 FROM progresso_da_leitura_por_data_e_fonte WHERE fonte = %s AND dia = %s",
                           (INVENTADA, dia)).fetchone() is not None

    def contrato_no_arquivo(origem, linha):
        for chave, _, objeto, vence in (texto.split("|") for texto in (Path(origem) / "contratos.txt").read_text().splitlines()):
            if chave == linha["chave_origem"]:
                return {"objeto": objeto, "vigencia_fim": vence or None}
        return None

    leitor.DestinoBanco = tce_mg.DestinoBanco
    leitor.ja_carregado, leitor.carregar, leitor.contrato_no_arquivo = ja_carregado, carregar, contrato_no_arquivo
    monkeypatch.setitem(sys.modules, "leitor_inventado", leitor)
    monkeypatch.setitem(fonte_fechada.FONTES, INVENTADA,
                        fonte_fechada.FonteFechada(INVENTADA, "Tribunal Inventado", "leitor_inventado"))
    return leitor


def _rodada(url: str, *extras: str, fonte: str = "tce_mg") -> list[str]:
    return ["--instancia", "venda", "--banco", url, "--balde", BALDE, "--fonte", fonte, *extras]


def _da_noite(url: str) -> list[str]:
    """A rodada como o fluxo das 21:00 chama."""
    return _rodada(url, "--avisa-atraso", "--barramento", "carga-mapa", fonte="todas")


def _resumos(capsys) -> dict[str, dict]:
    """{fonte: resumo}. O molde de contato/jobs/base.py escreve a linha dele com o mesmo prefixo, e o resumo de cada
    fonte é a linha com o JSON."""
    prefixo = f"[{job.NOME}] venda: "
    linhas = [json.loads(linha.removeprefix(prefixo)) for linha in capsys.readouterr().out.splitlines()
              if linha.startswith(prefixo + "{")]
    assert len({linha["fonte"] for linha in linhas}) == len(linhas)
    return {linha["fonte"]: linha for linha in linhas}


def _consulta(url: str, sql: str, *valores) -> list[tuple]:
    con = db.conectar("venda", url)
    try:
        return [tuple(linha) for linha in con.execute(sql, valores).fetchall()]
    finally:
        con.close()


def _muda(url: str, sql: str, *valores) -> None:
    con = db.conectar("venda", url)
    try:
        with db.escrever(con):
            con.execute(sql, valores)
    finally:
        con.close()


# ---------------------------------------------------------------- um download do Tribunal montado no teste

def _csv(linhas: list[dict[str, str]]) -> str:
    """Um CSV na forma do Tribunal: ponto e vírgula, com o cabeçalho na primeira linha."""
    return "".join(";".join(valores) + "\n" for valores in ([*linhas[0]], *(linha.values() for linha in linhas))) if linhas else ""


def _zip(arquivos: dict[str, str | bytes]) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, corpo in arquivos.items():
            z.writestr(nome, corpo)
    return saida.getvalue()


def _do_tribunal(raiz: Path, dia: str, anos: dict[int, dict[str, dict[str, str]]],
                 aditivos: tuple[tuple[int, str, str, str, str], ...] = ()) -> Path:
    """Uma pasta dt= do Tribunal, com o pacote de Contratos e o de Órgão de cada ano. anos é {ano: {ibge: {chave do
    contrato: objeto}}}, com todo contrato na prefeitura, e cada aditivo é (ano do pacote, ibge, chave do aditivo, chave
    do contrato, novo fim em AAAAMMDD)."""
    arquivos = {}
    for ano, cidades in anos.items():
        contratos, orgaos = {}, {}
        for ibge, objetos in cidades.items():
            contratos[f"SICOM.{ano}.{ibge}.contrato.zip"] = _zip({
                f"{ano}.{ibge}.contrato.contratos.csv": _csv([
                    {"seq_contrato": chave, "seq_orgao": "1", "dsc_objetocontrato": objeto, "dat_assinatura": f"{ano}0105"}
                    for chave, objeto in objetos.items()]),
                f"{ano}.{ibge}.contrato.termoContrato.csv": _csv([
                    {"seq_termo_aditivo": termo, "seq_contrato": contrato, "dat_novo_termino": fim}
                    for do_ano, da_cidade, termo, contrato, fim in aditivos if (do_ano, da_cidade) == (ano, ibge)])})
            orgaos[f"SICOM.{ano}.{ibge}.orgao.zip"] = _zip({f"{ano}.{ibge}.orgao.orgao.csv": _csv([
                {"seq_orgao": "1", "nom_orgao": "PREFEITURA MUNICIPAL", "tipo_orgao": "02 - PREFEITURA MUNICIPAL"}])})
        arquivos[f"SICOM.{ano}.todos_municipios.contrato.zip"] = _zip(contratos)
        arquivos[f"SICOM.{ano}.todos_municipios.orgao.zip"] = _zip(orgaos)
    pasta = pasta_de_download(raiz / "tce_mg", dia, arquivos)
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    for arquivo in manifesto["arquivos"]:
        _, ano, _, categoria, _ = arquivo["nome"].split(".")
        arquivo.update(ano=int(ano), categoria=categoria, membros=len(anos[int(ano)]))
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta


def _manda(nuvem, pasta: Path, fonte: str = "tce_mg") -> None:
    envio_de_fonte_fechada.envia(fonte, pasta, nuvem.s3, diz=lambda *_: None)


def _contratos(url: str) -> dict[str, tuple[str, str]]:
    """{chave: (objeto, data do download que gravou a linha)}, da tabela do arquivo do Tribunal."""
    return {chave: (objeto, dia) for chave, objeto, dia in _consulta(
        url, f"SELECT numero_sequencial_no_tribunal, objeto, data_do_arquivo FROM {tce_mg.TABELA}")}


def _progresso(url: str) -> dict[tuple[str, str], str]:
    """{(lista, cidade): data do último download conferido}."""
    return {(lista, cidade): dia for lista, cidade, dia in _consulta(
        url, "SELECT lista, pedaco, dia FROM progresso_da_leitura_por_data_e_fonte WHERE fonte = 'tce_mg'")}


# ---------------------------------------------------------------- a carga

def test_o_arquivo_sai_do_s3_pelo_cliente_da_nuvem(tmp_path, nuvem):
    manifesto = tce_mg.ler_manifesto(ORIGEM, cliente_s3=nuvem.s3)
    assert [a["categoria"] for a in manifesto["arquivos"]] == ["contrato", "orgao"]
    assert nuvem.s3.copias == ["bruto/tce_mg/dt=2026-12-11/manifesto.json"]
    with pytest.raises(tce_mg.ArquivoInvalido, match="nao deu para copiar"):
        tce_mg.abrir_pacote(ORIGEM, "nao_existe.zip", pasta_temporaria=tmp_path, cliente_s3=nuvem.s3)


def test_o_job_carrega_o_que_o_mac_enviou_e_na_segunda_rodada_nao_grava_nada(banco_com_mapa, nuvem, capsys):
    # Um envio pela metade, mais novo e sem o manifesto, que sobe por último, e um arquivo solto fora de pasta dt=.
    nuvem.s3.objetos["bruto/tce_mg/dt=2027-01-05/SICOM.2026.todos_municipios.contrato.zip"] = b"metade"
    nuvem.s3.objetos["bruto/tce_mg/leia_me.txt"] = b"x"
    argv = _rodada(banco_com_mapa)
    assert job.main(argv) == 0
    primeira = _resumos(capsys)["tce_mg"]
    assert (primeira["carga"], primeira["origens"], primeira["ultimo_download"]) == ("gravada", [ORIGEM], "2026-12-11")
    assert (primeira["contratos"], primeira["contratos_iguais"], primeira["cidades"]) == (5, 0, 1)
    assert [r["dia"] for r in primeira["recusados"]] == ["2027-01-05"]
    assert "bruto/tce_mg/dt=2026-12-11/SICOM.2026.todos_municipios.contrato.zip" in nuvem.s3.copias
    # A segunda rodada acha a mesma data inteira no progresso e não grava contrato nenhum. Ela só roda o passo dos
    # aditivos sem contrato, que lê os pacotes de todos os anos e não acha nada novo.
    copias = len(nuvem.s3.copias)
    assert job.main(argv) == 0
    segunda = _resumos(capsys)["tce_mg"]
    assert (segunda["carga"], segunda["ultimo_download"]) == ("nada_novo", "2026-12-11")
    assert "origens" not in segunda and segunda["aditivos_sem_contrato"]["contratos_sem_o_original"] == 0
    assert job.main([*argv, "--de-novo"]) == 0  # o pedido à mão grava tudo outra vez
    assert (_resumos(capsys)["tce_mg"]["contratos"], len(nuvem.s3.copias) > copias) == (5, True)
    # Os contratos estão na tabela comum, com a fonte na linha, e o histórico tem uma linha por rodada.
    assert _consulta(banco_com_mapa, "SELECT fonte, COUNT(*) FROM publicacao GROUP BY fonte") == [("tce_mg", 5)]
    assert _consulta(banco_com_mapa, "SELECT estado, itens FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                                     "WHERE job = %s ORDER BY inicio", job.NOME) == [("ok", 5), ("ok", 0), ("ok", 5)]
    # As contagens da rodada (item 0.1.18): os 5 contratos e os termos deles, e nada na noite sem arquivo novo.
    linhas = _consulta(banco_com_mapa, "SELECT lidas, gravadas FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                                       "WHERE job = %s ORDER BY inicio", job.NOME)
    assert linhas[1] == (0, 0) and linhas[0] == linhas[2] == (5 + primeira["termos"],) * 2


def test_as_linhas_da_rodada_somam_contratos_termos_e_o_passo_dos_aditivos():
    com_arquivo = {"contratos": 2, "contratos_iguais": 7, "termos": 1, "termos_iguais": 3, "termos_com_outra_chave": 1, "contratos_sem_o_original": 4}
    assert job._linhas(com_arquivo) == (18, 8)
    assert job._linhas({"carga": "nada_novo", "aditivos_sem_contrato": {"termos_com_outra_chave": 0, "contratos_sem_o_original": 4}}) == (4, 4)
    assert job._linhas({"carga": "outra_rodada"}) == (0, 0)


def test_ja_carregado_confere_cada_ano_pela_data_do_progresso(banco_com_mapa, nuvem):
    assert job.main(_rodada(banco_com_mapa)) == 0  # 2026, com uma cidade, na data de 11/12/2026
    contrato, orgao = ({"categoria": categoria, "ano": 2026, "membros": 1} for categoria in ("contrato", "orgao"))
    con = db.conectar("venda", banco_com_mapa)
    try:
        for esperado, dia, arquivos in (
                (True, "2026-12-11", [contrato, orgao]),
                (True, "2026-12-01", [contrato]),                          # a pasta antiga, que a mais nova já cobriu
                (False, "2026-12-12", [contrato]),                         # a pasta mais nova ainda não entrou
                (False, "2026-12-11", [{**contrato, "membros": 2}]),       # falta uma cidade
                (False, "2026-12-11", [contrato, {**contrato, "ano": 2025}]),
                (False, "2026-12-11", [{**contrato, "membros": 0}]),
                (False, "2026-12-11", [orgao])):
            assert tce_mg.ja_carregado(con, dia, {"arquivos": arquivos}) is esperado, (dia, arquivos)
    finally:
        con.close()


def test_o_pacote_novo_grava_so_o_contrato_novo_ou_diferente(banco_com_mapa, nuvem, tmp_path, capsys):
    """Duas cidades em dois anos. No pacote seguinte, só de 2026, um contrato mudou, um entrou e os outros vieram iguais,
    e um aditivo chegou para um contrato de 2025, que não está no pacote."""
    nuvem.s3 = S3Falso()
    cidades = {NATERCIA: {"1": "papel", "2": "caneta"}, ABADIA: {"3": "tijolo"}}
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-11", {2026: cidades, 2025: {NATERCIA: {"9": "software de ouvidoria"}}}))
    assert job.main(_rodada(banco_com_mapa)) == 0
    _muda(banco_com_mapa, "UPDATE publicacao SET atualizado_em = '2026-12-11T21:00:00-03:00'")
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-29", {2026: {**cidades, NATERCIA: {"1": "papel", "2": "lápis", "4": "cola"}}},
                               aditivos=((2026, NATERCIA, "70", "9", "20271231"),)))
    capsys.readouterr()
    assert job.main(_rodada(banco_com_mapa)) == 0
    resumo = _resumos(capsys)["tce_mg"]
    assert resumo["origens"] == [f"s3://{BALDE}/bruto/tce_mg/dt=2026-12-29"]
    assert {campo: resumo[campo] for campo in ("cidades", "contratos", "contratos_iguais", "termos", "termos_iguais")} == {
        "cidades": 2, "contratos": 2, "contratos_iguais": 2, "termos": 1, "termos_iguais": 0}
    assert _contratos(banco_com_mapa) == {
        "1": ("papel", "2026-12-11"), "2": ("lápis", "2026-12-29"), "3": ("tijolo", "2026-12-11"),
        "4": ("cola", "2026-12-29"), "9": ("software de ouvidoria", "2026-12-11")}
    depois = _consulta(banco_com_mapa, "SELECT chave_origem, objeto, atualizado_em, aditivos, fim_da_vigencia_nos_aditivos "
                                       "FROM publicacao ORDER BY chave_origem")
    assert [chave for chave, _, quando, _, _ in depois if quando.startswith("2026-12-11")] == ["1", "3"]
    assert [linha[1:2] + linha[3:] for linha in depois if linha[0] in "29"] == [
        ("lápis", None, None), ("software de ouvidoria", 1, "2027-12-31")], "o aditivo chega ao contrato de outro ano"
    # A cidade sem diferença também anda no progresso, e 2025, que não veio na pasta, fica com a data dele.
    assert _progresso(banco_com_mapa) == {("contrato/2026", NATERCIA): "2026-12-29", ("contrato/2026", ABADIA): "2026-12-29",
                                          ("contrato/2025", NATERCIA): "2026-12-11"}


def test_com_varias_pastas_por_carregar_a_mais_nova_vale_e_a_antiga_so_completa_os_anos_que_faltam(banco_com_mapa, nuvem,
                                                                                               tmp_path, capsys):
    nuvem.s3 = S3Falso()
    for dia, anos in (("2026-12-11", {2026: {NATERCIA: {"1": "velho"}}, 2025: {NATERCIA: {"2": "velho"}},
                                      2024: {NATERCIA: {"3": "papel"}}}),
                      ("2026-12-15", {2026: {NATERCIA: {"1": "novo"}}}),
                      ("2026-12-17", {2025: {NATERCIA: {"2": "novo"}}})):
        _manda(nuvem, _do_tribunal(tmp_path, dia, anos))
    assert job.main(_rodada(banco_com_mapa)) == 0
    resumo = _resumos(capsys)["tce_mg"]
    assert [origem[-10:] for origem in resumo["origens"]] == ["2026-12-17", "2026-12-15", "2026-12-11"]
    assert (resumo["contratos"], resumo["ultimo_download"]) == (3, "2026-12-17")
    assert _contratos(banco_com_mapa) == {"1": ("novo", "2026-12-15"), "2": ("novo", "2026-12-17"), "3": ("papel", "2026-12-11")}
    # Cada ano sai da pasta mais nova que o tem. Os anos em dia também são copiados (o passo dos aditivos sem contrato lê
    # todos), e o contrato deles não é gravado de novo, porque a rodada gravou só 3.
    copiados = {tuple(chave.split("/")[-2:]) for chave in nuvem.s3.copias if chave.endswith("contrato.zip")}
    assert {("dt=2026-12-17", "SICOM.2025.todos_municipios.contrato.zip"),
            ("dt=2026-12-15", "SICOM.2026.todos_municipios.contrato.zip"),
            ("dt=2026-12-11", "SICOM.2024.todos_municipios.contrato.zip")} <= copiados
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert _resumos(capsys)["tce_mg"]["carga"] == "nada_novo"
    # A pasta antiga gravada à mão troca o dado, e a rodada seguinte devolve o mais novo sozinha.
    antiga = f"s3://{BALDE}/bruto/tce_mg/dt=2026-12-11"
    assert job.main(_rodada(banco_com_mapa, "--origem", antiga, "--de-novo")) == 0
    assert _contratos(banco_com_mapa)["1"] == ("velho", "2026-12-11")
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert _contratos(banco_com_mapa) == {"1": ("novo", "2026-12-15"), "2": ("novo", "2026-12-17"), "3": ("papel", "2026-12-11")}


def test_a_carga_que_parou_no_meio_continua_da_cidade_que_falta(banco_com_mapa, nuvem, tmp_path, monkeypatch, capsys):
    nuvem.s3 = S3Falso()
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-15", {2026: {ABADIA: {"3": "tijolo"}, NATERCIA: {"1": "papel"}}}))
    compara, comparadas = tce_mg.contratos_que_mudaram, []

    def para_na_segunda(con, ibge, *resto):
        comparadas.append(ibge)
        if len(comparadas) == 2:
            raise db.OperationalError("o banco caiu")
        return compara(con, ibge, *resto)

    monkeypatch.setattr(tce_mg, "contratos_que_mudaram", para_na_segunda)
    assert job.main(_rodada(banco_com_mapa)) == 1
    assert _progresso(banco_com_mapa) == {("contrato/2026", ABADIA): "2026-12-15"}
    capsys.readouterr()
    assert job.main(_rodada(banco_com_mapa)) == 0
    resumo = _resumos(capsys)["tce_mg"]
    assert (resumo["cidades"], resumo["contratos"]) == (1, 1)
    assert comparadas == [ABADIA, NATERCIA, NATERCIA], "a cidade que já entrou nem é comparada outra vez"
    assert sorted(_contratos(banco_com_mapa)) == ["1", "3"]


def test_duas_rodadas_ao_mesmo_tempo_nao_gravam_em_dobro(banco_com_mapa, nuvem, segunda_fonte, tmp_path, capsys):
    """A outra rodada é uma segunda conexão com a trava da fonte na mão."""
    _manda(nuvem, pasta_de_download(tmp_path / INVENTADA, "2026-12-15",
                                    {"contratos.txt": f"77|{CNPJ_PREFEITURA}|papel|\n".encode()}), INVENTADA)
    outra = db.conectar("venda", banco_com_mapa)
    try:
        with job.a_vez(outra, "tce_mg") as minha:
            assert minha
            assert job.main(_rodada(banco_com_mapa, fonte="todas")) == 0
            resumos = _resumos(capsys)
            assert resumos["tce_mg"] == {"fonte": "tce_mg", "carga": "outra_rodada"}
            assert resumos[INVENTADA]["carga"] == "gravada", "a trava é de cada fonte"
            assert nuvem.s3.copias == [] and _contratos(banco_com_mapa) == {}
        # A conexão continua aberta, e a trava já saiu dela.
        assert job.main(_rodada(banco_com_mapa)) == 0
        assert _resumos(capsys)["tce_mg"]["carga"] == "gravada"
    finally:
        outra.close()


def test_o_envio_incompleto_nunca_e_lido(banco_com_mapa, nuvem, capsys):
    """Só há uma pasta no balde, e ela não está inteira: primeiro falta o manifesto, depois falta um pacote."""
    pacote = "bruto/tce_mg/dt=2026-12-11/SICOM.2026.todos_municipios.orgao.zip"
    manifesto = "bruto/tce_mg/dt=2026-12-11/manifesto.json"
    for falta, motivo in ((manifesto, "o envio não terminou"), (pacote, "orgao.zip não está na pasta")):
        guardado = nuvem.s3.objetos.pop(falta)
        assert job.main(_rodada(banco_com_mapa)) == 0
        resumo = _resumos(capsys)["tce_mg"]
        assert (resumo["carga"], resumo["ultimo_download"]) == ("manifesto_incompleto", None)
        assert motivo in resumo["recusados"][0]["motivo"]
        # A data pedida à mão passa pela mesma porta, e aí a rodada falha, porque alguém pediu aquela pasta.
        assert job.main(_rodada(banco_com_mapa, "--origem", ORIGEM)) == 1
        nuvem.s3.objetos[falta] = guardado
    assert nuvem.s3.copias == []
    assert _consulta(banco_com_mapa, "SELECT COUNT(*) FROM publicacao") == [(0,)]
    capsys.readouterr()
    assert job.main(_rodada(banco_com_mapa, "--origem", ORIGEM)) == 0
    assert _resumos(capsys)["tce_mg"]["carga"] == "gravada"


def test_o_balde_vazio_termina_sem_erro_e_o_pedido_mal_escrito_e_recusado(banco_com_mapa, nuvem, capsys):
    nuvem.s3 = S3Falso()
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert _resumos(capsys)["tce_mg"] == {"carga": "sem_download", "fonte": "tce_mg", "ultimo_download": None,
                                          "resultado_no_s3": "gravado"}
    for argv in (["--instancia", "venda", "--fonte", "tce_mg"],                     # sem balde e sem CARGA_BALDE
                 ["--instancia", "venda", "--balde", BALDE],                        # sem a fonte
                 _rodada(banco_com_mapa, fonte="tce_sp"),                           # fonte que não existe
                 _rodada(banco_com_mapa, "--avisa-atraso"),                         # sem barramento
                 ["--instancia", "venda", "--fonte", "tce_mg", "--origem", ORIGEM,  # o aviso lê a visita no balde
                  "--avisa-atraso", "--barramento", "carga-mapa"],
                 _rodada(banco_com_mapa, "--origem", ORIGEM, fonte="todas"),        # a data certa é de uma fonte só
                 _rodada(banco_com_mapa, "--origem", "s3://b/bruto/outra/dt=2026-12-11")):
        with pytest.raises(SystemExit):
            job.main(argv)


# ---------------------------------------------------------------- o Mac há dias sem visitar o site

def _detalhes(nuvem) -> list[dict]:
    assert all(e["DetailType"] == "arquivo.atrasado" and e["EventBusName"] == "carga-mapa" for e in nuvem.barramento.entradas)
    return [json.loads(e["Detail"]) for e in nuvem.barramento.entradas]


def _noite(url: str, nuvem, capsys, dia: str) -> dict:
    nuvem.dia = dt.date.fromisoformat(dia)
    assert job.main(_da_noite(url)) == 0
    return _resumos(capsys)["tce_mg"]


def test_a_visita_atrasada_manda_um_email_por_atraso_e_o_pacote_velho_nao_manda_nenhum(banco_com_mapa, nuvem, capsys):
    """A última visita é da sexta, 18/12/2026, e o arquivo é o de 11/12. O fim de semana com o Mac desligado não avisa."""
    avisos = {dia: _noite(banco_com_mapa, nuvem, capsys, f"2026-12-{dia}")["aviso"] for dia in range(18, 24)}
    assert avisos == {18: "no_prazo", 19: "no_prazo", 20: "no_prazo", 21: "avisado", 22: "ja_avisado", 23: "ja_avisado"}
    (detalhe,) = _detalhes(nuvem)
    assert detalhe.pop("o_que_fazer").startswith("quando o motivo é o teste de robô do site")
    assert detalhe == {
        "fonte": "tce_mg", "descricao": "Tribunal de Contas de Minas Gerais", "visita": "18/12/2026", "ultimo": "11/12/2026",
        "assunto": "o Mac está há dias sem entrar no site.", "motivo": "o Mac não entrou no site depois dessa data"}
    # A visita voltou e parou de novo: é outro atraso, com outro e-mail.
    nuvem.visita("2026-12-24")
    resumo = _noite(banco_com_mapa, nuvem, capsys, "2026-12-24")
    assert (resumo["aviso"], resumo["ultima_visita"], resumo["carga"]) == ("no_prazo", "2026-12-24", "nada_novo")
    assert _noite(banco_com_mapa, nuvem, capsys, "2026-12-27")["aviso"] == "avisado"
    assert [d["visita"] for d in _detalhes(nuvem)] == ["18/12/2026", "24/12/2026"]
    # Com a visita em dia, o pacote que o Tribunal não troca há meses não é atraso.
    nuvem.visita("2027-06-01")
    assert _noite(banco_com_mapa, nuvem, capsys, "2027-06-02")["aviso"] == "no_prazo"
    # Sem --avisa-atraso (a rodada à mão) nada é conferido nem mandado.
    nuvem.dia = dt.date(2027, 8, 1)
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert "aviso" not in _resumos(capsys)["tce_mg"] and len(nuvem.barramento.entradas) == 2


def test_o_email_do_atraso_diz_o_motivo_que_chegou_a_nuvem(banco_com_mapa, nuvem, capsys):
    """O motivo vem da visita que parou ou da pasta que chegou pela metade, e sai sem aspas, que quebram o e-mail."""
    nuvem.visita("2026-12-18", motivo='o quadro "AUTENTICANDO"\nnão sumiu em 60 segundos')
    assert _noite(banco_com_mapa, nuvem, capsys, "2026-12-21")["aviso"] == "avisado"
    assert _detalhes(nuvem)[-1]["motivo"] == "o quadro AUTENTICANDO não sumiu em 60 segundos"
    nuvem.visita("2026-12-22", motivo="o quadro não sumiu")
    nuvem.s3.objetos["bruto/tce_mg/dt=2026-12-23/SICOM.2026.todos_municipios.contrato.zip"] = b"metade"
    assert _noite(banco_com_mapa, nuvem, capsys, "2026-12-25")["aviso"] == "avisado"
    assert _detalhes(nuvem)[-1]["motivo"].startswith("a pasta de 2026-12-23 está incompleta: o envio não terminou")
    nuvem.s3 = S3Falso()  # nenhum download e nenhuma visita, nunca
    assert [_noite(banco_com_mapa, nuvem, capsys, f"2026-12-{dia}")["aviso"] for dia in (26, 27)] == ["avisado", "ja_avisado"]
    assert {campo: _detalhes(nuvem)[-1][campo] for campo in ("visita", "ultimo", "motivo")} == {
        "visita": "nenhuma", "ultimo": "nenhum", "motivo": "nenhuma visita do Mac chegou à nuvem"}


def test_o_aviso_recusado_pelo_barramento_faz_a_rodada_falhar_e_a_seguinte_tenta_de_novo(banco_com_mapa, nuvem):
    class Recusa:
        def put_events(self, Entries):
            return {"FailedEntryCount": len(Entries)}

    nuvem.dia = dt.date(2026, 12, 21)
    bom, nuvem.barramento = nuvem.barramento, Recusa()
    assert job.main(_da_noite(banco_com_mapa)) == 1
    nuvem.barramento = bom
    assert job.main(_da_noite(banco_com_mapa)) == 0
    assert [d["visita"] for d in _detalhes(nuvem)] == ["18/12/2026"]


# ---------------------------------------------------------------- o aditivo sem contrato na noite sem pasta nova

def test_a_noite_sem_pasta_nova_roda_so_o_passo_dos_aditivos_e_repetir_nao_conta_duas_vezes(banco_com_mapa, nuvem,
                                                                                         tmp_path, monkeypatch, capsys):
    """Ramon, 16/12/2026: "Então precisa contar. Precisamos ter aditivos contando como contratos ativos." A pasta que
    entrou inteira antes do passo dos aditivos existir ganha, na noite seguinte e sem pasta nova, os contratos que só
    vieram em aditivo (o 500 e o 800 de tests/test_tce_mg.py, e o 950, rescindido, fica fora)."""
    nuvem.s3 = S3Falso()
    _manda(nuvem, _download_de_anos(tmp_path, "2026-12-11", _de_dezembro()))
    with monkeypatch.context() as antes:  # a carga de antes desta peça
        antes.setattr(tce_mg, "ler_aditivos_sem_contrato", lambda *_: tce_mg.AditivosSemContrato({}, [], []))
        assert job.main(_rodada(banco_com_mapa)) == 0
    assert _resumos(capsys)["tce_mg"]["carga"] == "gravada"
    do_aditivo = "SELECT chave_origem FROM publicacao WHERE fonte = 'tce_mg' AND tipo = %s ORDER BY 1"
    assert _consulta(banco_com_mapa, do_aditivo, termo_do_contrato.SEM_O_ORIGINAL) == []
    assert job.main(_rodada(banco_com_mapa)) == 0
    resumo = _resumos(capsys)["tce_mg"]
    assert (resumo["carga"], resumo["aditivos_sem_contrato"]["contratos_sem_o_original"]) == ("nada_novo", 2)
    assert "segundos" not in resumo["aditivos_sem_contrato"]
    assert _consulta(banco_com_mapa, do_aditivo, termo_do_contrato.SEM_O_ORIGINAL) == [("500",), ("800",)]
    # Repetir troca as mesmas linhas: nenhuma linha nova e nenhum contrato contado duas vezes.
    linhas = _consulta(banco_com_mapa, "SELECT COUNT(*) FROM publicacao")
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert _resumos(capsys)["tce_mg"]["aditivos_sem_contrato"]["contratos_sem_o_original"] == 2
    assert _consulta(banco_com_mapa, "SELECT COUNT(*) FROM publicacao") == linhas
    assert _consulta(banco_com_mapa, "SELECT chave_origem FROM publicacao GROUP BY fonte, chave_origem "
                                     "HAVING COUNT(*) > 1") == []


# ---------------------------------------------------------------- o resultado da carga, que o aviso do Mac lê

def _carga_json(nuvem) -> dict:
    return json.loads(nuvem.s3.objetos["bruto/tce_mg/" + fonte_fechada.CARGA])


def _quebra(*_, **__):
    raise tce_mg.ArquivoInvalido("o pacote de 2026 veio cortado")


def test_o_resultado_de_cada_pasta_vai_para_o_carga_json_que_o_mac_le(banco_com_mapa, nuvem, tmp_path, monkeypatch,
                                                                       capsys):
    nuvem.s3 = S3Falso()
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-11", {2026: {NATERCIA: {"1": "papel", "2": "caneta"}}}))
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert _resumos(capsys)["tce_mg"]["resultado_no_s3"] == "gravado"
    pasta = _carga_json(nuvem)["pastas"]["2026-12-11"]
    assert {campo: pasta[campo] for campo in ("carga", "contratos", "contratos_novos", "contratos_mudados",
                                              "pastas_na_mesma_carga")} == {
        "carga": "gravada", "contratos": 2, "contratos_novos": 2, "contratos_mudados": 0, "pastas_na_mesma_carga": 1}
    # Na pasta seguinte um contrato entrou e outro mudou, e a pasta de antes continua no resultado.
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-15", {2026: {NATERCIA: {"1": "papel", "2": "lápis", "4": "cola"}}}))
    assert job.main(_rodada(banco_com_mapa)) == 0
    capsys.readouterr()
    carga = _carga_json(nuvem)
    assert sorted(carga["pastas"]) == ["2026-12-11", "2026-12-15"]
    assert (carga["pastas"]["2026-12-15"]["contratos_novos"], carga["pastas"]["2026-12-15"]["contratos_mudados"]) == (1, 1)
    assert (carga["fonte"], carga["carga"], carga["ultimo_download"], carga["erro"]) == (
        "tce_mg", "gravada", "2026-12-15", None)
    # A noite sem pasta nova regrava o carga.json com a hora dela, e as pastas ficam como estavam.
    assert job.main(_rodada(banco_com_mapa)) == 0
    capsys.readouterr()
    assert (_carga_json(nuvem)["carga"], _carga_json(nuvem)["pastas"]) == ("nada_novo", carga["pastas"])
    # A carga que falha grava a falha da pasta nova, e a rodada termina com erro.
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-17", {2026: {NATERCIA: {"1": "papel"}}}))
    with monkeypatch.context() as falha:
        falha.setattr(tce_mg, "carregar", _quebra)
        assert job.main(_rodada(banco_com_mapa)) == 1
    capsys.readouterr()
    carga = _carga_json(nuvem)
    assert (carga["carga"], carga["pastas"]["2026-12-17"]["carga"]) == ("falhou", "falhou")
    assert "ArquivoInvalido: o pacote de 2026 veio cortado" in carga["pastas"]["2026-12-17"]["erro"]
    assert carga["pastas"]["2026-12-15"]["carga"] == "gravada"
    # O carga.json que não sobe não derruba a carga. O aviso do Mac, sem a pasta no resultado, diz que a carga não rodou.
    nuvem.s3.cai_no = "put_object"
    assert job.main(_rodada(banco_com_mapa)) == 0
    resumo = _resumos(capsys)["tce_mg"]
    assert resumo["carga"] == "gravada" and resumo["resultado_no_s3"].startswith("falhou")
    assert _carga_json(nuvem)["pastas"]["2026-12-17"]["carga"] == "falhou"


def test_a_carga_que_falha_ou_atrasa_manda_um_email_por_pasta_e_por_caso(banco_com_mapa, nuvem, tmp_path, monkeypatch,
                                                                         capsys):
    """A pasta chega inteira às 10:30 de 18/12/2026, a carga falha nas noites de 18 e 19 e entra na de 20. A pasta que
    chega às 22:00 de 22/12 entra na noite de 23, que é a primeira depois dela, e não manda nada."""
    nuvem.s3 = S3Falso()
    nuvem.s3.agora = dt.datetime(2026, 12, 18, 10, 30, tzinfo=db.FUSO)
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-18", {2026: {NATERCIA: {"1": "papel"}}}))
    nuvem.visita("2026-12-18")
    with monkeypatch.context() as falha:
        falha.setattr(tce_mg, "carregar", _quebra)
        for dia in (18, 19):
            nuvem.dia = dt.date(2026, 12, dia)
            assert job.main(_da_noite(banco_com_mapa)) == 1
    capsys.readouterr()
    (falhou,) = _detalhes(nuvem)
    assert (falhou["assunto"], falhou["visita"], falhou["ultimo"]) == (
        "a carga do arquivo novo falhou.", "18/12/2026", "18/12/2026")
    assert falhou["motivo"] == "a pasta de 18/12/2026 não entrou: ArquivoInvalido: o pacote de 2026 veio cortado"
    assert falhou["o_que_fazer"].startswith("ler o log da tarefa carga-mapa-fontes")
    resumo = _noite(banco_com_mapa, nuvem, capsys, "2026-12-20")
    assert (resumo["carga"], resumo["aviso"], resumo["aviso_da_carga"]) == ("gravada", "no_prazo", "avisado")
    atrasou = _detalhes(nuvem)[-1]
    assert atrasou["assunto"] == "o arquivo novo não entrou na carga da noite em que chegou."
    assert atrasou["motivo"] == ("a pasta de 18/12/2026 estava inteira no S3 antes da carga de 18/12/2026, e só entrou na "
                                 "carga de hoje, 20/12/2026: a carga das noites do meio não rodou ou falhou.")
    assert len(_detalhes(nuvem)) == 2
    # A pasta que chega depois das 21:00 entra na noite seguinte, que é a primeira dela.
    nuvem.s3.agora = dt.datetime(2026, 12, 22, 22, 0, tzinfo=db.FUSO)
    _manda(nuvem, _do_tribunal(tmp_path, "2026-12-22", {2026: {NATERCIA: {"1": "caneta"}}}))
    nuvem.visita("2026-12-22")
    resumo = _noite(banco_com_mapa, nuvem, capsys, "2026-12-23")
    assert resumo["carga"] == "gravada" and "aviso_da_carga" not in resumo and len(_detalhes(nuvem)) == 2


# ---------------------------------------------------------------- uma segunda fonte fechada, inventada

def _manda_a_segunda(nuvem, tmp_path, dia: str, corpo: str) -> None:
    _manda(nuvem, pasta_de_download(tmp_path / INVENTADA, dia, {"contratos.txt": corpo.encode()}), INVENTADA)
    nuvem.visita(dia, fonte=INVENTADA)


def test_uma_segunda_fonte_fechada_entra_so_com_o_registro_e_o_leitor_dela(banco_com_mapa, nuvem, segunda_fonte, tmp_path, capsys):
    _manda_a_segunda(nuvem, tmp_path, "2026-12-18", f"77|{CNPJ_PREFEITURA}|software de ouvidoria|\n78|{CNPJ_PREFEITURA}|papel|\n")
    assert nuvem.s3.mandados[-2:] == [f"bruto/{INVENTADA}/dt=2026-12-18/manifesto.json", f"bruto/{INVENTADA}/visita.json"]
    argv = _da_noite(banco_com_mapa)
    assert job.main(argv) == 0
    resumos = _resumos(capsys)
    assert {nome: (r["carga"], r["contratos"], r["aviso"]) for nome, r in resumos.items()} == {
        "tce_mg": ("gravada", 5, "no_prazo"), INVENTADA: ("gravada", 2, "no_prazo")}
    # As duas fontes estão na mesma tabela, e o nome da fonte na linha diz de onde cada contrato veio.
    assert _consulta(banco_com_mapa, "SELECT fonte, COUNT(*) FROM publicacao GROUP BY fonte ORDER BY fonte") == [
        ("tce_mg", 5), (INVENTADA, 2)]
    # O atraso e o aviso são de cada fonte: em 22/12/2026 só a inventada recebeu visita e arquivo novo.
    _manda_a_segunda(nuvem, tmp_path, "2026-12-22", f"79|{CNPJ_PREFEITURA}|caneta|\n")
    nuvem.dia = dt.date(2026, 12, 22)
    assert job.main(argv) == 0
    assert {nome: (r["carga"], r["aviso"]) for nome, r in _resumos(capsys).items()} == {
        "tce_mg": ("nada_novo", "avisado"), INVENTADA: ("gravada", "no_prazo")}
    nuvem.dia = dt.date(2026, 12, 25)
    assert job.main(argv) == 0
    assert [(d["fonte"], d["descricao"], d["visita"]) for d in _detalhes(nuvem)] == [
        ("tce_mg", "Tribunal de Contas de Minas Gerais", "18/12/2026"), (INVENTADA, "Tribunal Inventado", "22/12/2026")]


def test_a_fonte_que_falha_nao_para_a_seguinte_e_a_rodada_termina_com_erro(banco_com_mapa, nuvem, segunda_fonte, tmp_path,
                                                                       capsys, monkeypatch):
    _manda_a_segunda(nuvem, tmp_path, "2026-12-15", f"77|{CNPJ_PREFEITURA}|papel|\n")

    def quebra(*_, **__):
        raise tce_mg.ArquivoInvalido("o pacote veio com outra forma")

    monkeypatch.setattr(tce_mg, "carregar", quebra)
    assert job.main(_da_noite(banco_com_mapa)) == 1
    assert {nome: r["carga"] for nome, r in _resumos(capsys).items()} == {INVENTADA: "gravada"}
    ((estado, erro),) = _consulta(banco_com_mapa, "SELECT estado, erro FROM "
                                  "historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = %s", job.NOME)
    assert estado == "falhou" and "tce_mg (ArquivoInvalido: o pacote veio com outra forma)" in erro


# ---------------------------------------------------------------- o relógio da comparação do Tribunal

def test_a_chamada_do_relogio_anda_pelos_suspeitos_sem_posicao_e_devolve_o_teto_da_sessao(banco_url):
    """O relógio manda só op e limite. A operação é a da peça única (contato/comparacao_entre_fontes.py): pega os
    suspeitos de produto nosso que continuam sem resultado, proxima volta nula, e o resto do arquivo não entra."""
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
        tce_mg.carregar(str(FIXTURE), tce_mg.DestinoBanco(con), diz=lambda *_: None)
        with db.escrever(con):  # três dos cinco contratos do recorte viram suspeitos
            con.execute("INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
                        "SELECT fonte, chave_origem, 'ouvidoria', 'termo', 'especifico', %s FROM publicacao "
                        "WHERE fonte = %s AND chave_origem IN ('3822422', '3980434', '4026483')",
                        (db.agora_iso(), tce_mg.FONTE))
        antes = con.execute("SHOW statement_timeout").fetchone()[0]
        fatias = [banco.executar(con, tce_mg.OPERACAO_DA_COMPARACAO, {"limite": 2}) for _ in range(3)]
        assert [f["comparadas"] for f in fatias] == [2, 1, 0]
        assert [f["suspeitos_por_comparar"] for f in fatias] == [1, 0, 0]
        assert {f["proxima"] for f in fatias} == {None}
        comparados = [linha[0] for linha in con.execute(
            "SELECT chave_origem FROM comparacao_do_contrato_com_outra_fonte ORDER BY 1").fetchall()]
        assert comparados == ["3822422", "3980434", "4026483"]
        assert con.execute("SHOW statement_timeout").fetchone()[0] == antes
    finally:
        con.close()


def _bloco(texto: str, cabeca: str) -> str:
    return re.search(re.escape(cabeca) + r" \{(.+?)\n\}", texto, re.DOTALL).group(1)


def test_o_relogio_chama_a_lambda_banco_e_o_papel_do_relogio_pode_chamar_a_funcao_banco():
    tf = (PASTA / "terraform" / "tce_mg.tf").read_text(encoding="utf-8")
    relogio = _bloco(tf, 'resource "aws_scheduler_schedule" "comparacao_tce_mg"')
    assert re.search(r"count\s*=\s*local\.com_comparacao_tce_mg \? 1 : 0", relogio)
    assert 'com_comparacao_tce_mg = local.com_laco && var.funcao_banco != ""' in tf  # sem função banco, sem relógio
    assert re.search(r"schedule_expression\s*=\s*var\.ritmo_comparacao_tce_mg", relogio)
    assert re.search(r'state\s*=\s*var\.comparacao_tce_mg_ligada \? "ENABLED" : "DISABLED"', relogio)
    assert re.search(r"arn\s*=\s*local\.arn_da_funcao_banco", relogio)
    assert re.search(r"role_arn\s*=\s*aws_iam_role\.relogio\[0\]\.arn", relogio)
    assert re.search(r'op\s*=\s*"contratos\.comparar_entre_fontes"', relogio)
    assert tce_mg.OPERACAO_DA_COMPARACAO == "contratos.comparar_entre_fontes" in banco.OPERACOES
    pedido = re.search(r"jsonencode\(\{(.+?)\}\)", relogio, re.DOTALL).group(1)
    assert re.findall(r"^\s*(\w+)\s*=", pedido, re.MULTILINE) == ["op", "limite"]  # sem par: todos os pares da lista
    assert re.search(r"limite\s*=\s*var\.limite_comparacao_tce_mg", relogio)
    assert "depois_de" not in relogio and "refazer" not in relogio  # sem posição: só os suspeitos sem resultado
    assert "so_suspeitos" not in relogio  # o resto do arquivo não entra pelo relógio
    assert "maximum_retry_attempts = 0" in relogio
    assert '"arn:aws:lambda:${var.regiao}:${local.conta}:function:${var.funcao_banco}"' in tf
    laco = (PASTA / "terraform" / "laco.tf").read_text(encoding="utf-8")
    politica = _bloco(laco, 'resource "aws_iam_role_policy" "relogio"')
    assert 'Action = "lambda:InvokeFunction"' in politica
    assert 'var.funcao_banco == "" ? [] : [local.arn_da_funcao_banco]' in politica
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    for nome, padrao in (("comparacao_tce_mg_ligada", "true"),
                         ("ritmo_comparacao_tce_mg", '"cron(44 23 * * ? *)"'),
                         ("limite_comparacao_tce_mg", "500"), ("hora_fontes_fechadas_utc", "0"),
                         ("teto_fontes_fechadas_horas", "3")):
        bloco = _bloco(variaveis, f'variable "{nome}"')
        assert re.search(r"default\s*=\s*" + re.escape(padrao) + r"[ \t]*(\n|$)", bloco), nome
    assert 500 <= tce_mg.MAXIMO_DA_COMPARACAO  # o limite do relógio cabe na operação


def test_a_comparacao_roda_uma_vez_por_noite_antes_da_copia_e_longe_do_leitor_e_da_leitura_do_modelo():
    """Uma vez por noite desde 23/12/2026, antes da cópia do piloto, que copia as ligações. O leitor de 15 minutos começa aos 08, 23, 38 e 53 minutos e a comparação não roda nos
    PAUSA_NA_COLETA_S segundos dele. A leitura do modelo começa perto do minuto 05 e para no teto da função dela."""
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    uma_vez = r'default\s*=\s*"cron\((\d+) (\d+) \* \* \? \*\)"'
    minuto, hora = map(int, re.search(uma_vez, _bloco(variaveis, 'variable "ritmo_comparacao_tce_mg"')).groups())
    funcoes = (PASTA / "terraform" / "compras_funcoes.tf").read_text(encoding="utf-8")
    da_copia = re.search(uma_vez, _bloco(funcoes, 'variable "horario_rotinas_compras"'))
    assert hora == int(da_copia.group(2)) and 1 <= int(da_copia.group(1)) - minuto <= 15  # a função do banco tem 15 s
    ocupados = {minuto for comeco in (8, 23, 38, 53)
                for minuto in range(comeco, comeco + tce_mg.PAUSA_NA_COLETA_S // 60 + 1)}
    leitura = (PASTA / "terraform" / "leitura_do_modelo.tf").read_text(encoding="utf-8")
    teto_s = int(re.search(r"^\s*timeout\s*=\s*(\d+)", leitura, re.MULTILINE).group(1))
    ocupados |= set(range(5, 5 + teto_s // 60 + 1))
    assert minuto not in ocupados
    utc = re.search(r"default\s*=\s*(\d+)", _bloco(variaveis, 'variable "hora_diaria_utc"')).group(1)
    assert int(utc) - 3 == 6  # o fluxo diário continua às 06:00 de Brasília


# ---------------------------------------------------------------- o fluxo diário e a permissão dele

def test_a_agenda_diaria_sobe_o_job_das_fontes_fechadas_no_conteiner_sem_esperar():
    yaml = pytest.importorskip("yaml")
    texto = (PASTA / "fluxos" / "carga_tce_mg.yaml.tftpl").read_text(encoding="utf-8")
    assert "schedule: cron(0 ${hora_fechadas} * * ? *)" in texto
    preenchido = re.sub(r"\$\{subredes_json\}", '["subnet-x"]', texto)
    preenchido = re.sub(r"\$\{[a-z_]+\}", "x", preenchido)
    (dag,) = yaml.safe_load(preenchido).values()
    (tarefa,) = dag["tasks"].values()
    assert tarefa["wait_for_completion"] is False and tarefa["launch_type"] == "FARGATE" and tarefa["retries"] == 1
    (sobrescrita,) = tarefa["overrides"]["containerOverrides"]
    assert sobrescrita["command"][-1] == (
        "timeout -k 60 x python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte todas --avisa-atraso; a=$?; "
        "timeout -k 60 1h python -m contato.jobs.chegada_dos_precos --instancia venda --funcao x; b=$?; [ $a -eq 0 ] && exit $b; exit $a")
    fontes = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    assert re.search(r'tcemg\s+=\s+"carga_tce_mg\.yaml\.tftpl"', fontes)
    assert re.search(r'teto_fechadas\s+=\s+"\$\{var\.teto_fontes_fechadas_horas\}h"', fontes)
    assert re.search(r"hora_fechadas\s+=\s+var\.hora_fontes_fechadas_utc\b", fontes)
    # O papel da tarefa já lê bruto/* no balde. O que entrou foi publicar no barramento da captação, que leva o aviso.
    assert "/bruto/*" in fontes
    papel = _bloco(fontes, 'resource "aws_iam_role_policy" "fontes_tarefa"')
    assert re.search(r'Action\s*=\s*"events:PutEvents"\s*\n\s*Resource\s*=\s*aws_cloudwatch_event_bus\.captacao\.arn', papel)
    tarefa_ecs = _bloco(fontes, 'resource "aws_ecs_task_definition" "fontes"')
    assert '{ name = "CARGA_BARRAMENTO", value = aws_cloudwatch_event_bus.captacao.name }' in tarefa_ecs
    assert '{ name = "CARGA_BALDE", value = aws_s3_bucket.dados.bucket }' in tarefa_ecs


def test_a_nuvem_confere_a_pasta_depois_da_ultima_rodada_do_mac_no_mesmo_dia():
    """O que o Mac manda entra na mesma noite, mesmo quando a última rodada do dia gasta o limite de tempo inteiro."""
    (tarefa,) = RAIZ.glob("launchd/**/com.bringdata.venda-tce-download.plist")
    agenda = plistlib.loads(tarefa.read_bytes())
    ultima = max(hora["Hour"] * 60 + hora["Minute"] for hora in agenda["StartCalendarInterval"])
    fim_do_mac = ultima + int(agenda["EnvironmentVariables"]["CONTATO_LIMITE_S"]) // 60
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    utc = int(re.search(r"default\s*=\s*(\d+)", _bloco(variaveis, 'variable "hora_fontes_fechadas_utc"')).group(1))
    assert fim_do_mac < (utc - 3) % 24 * 60  # em minutos do dia de Brasília


def test_o_evento_do_atraso_vira_um_email_pela_regra_do_barramento():
    alerta = (PASTA / "terraform" / "alerta.tf").read_text(encoding="utf-8")
    regra = _bloco(alerta, 'resource "aws_cloudwatch_event_rule" "arquivo_atrasado"')
    assert f'detail-type = ["{evento.TIPO_ARQUIVO_ATRASADO}"]' in regra and f'"{evento.FONTE}"' in regra
    assert "event_bus_name = aws_cloudwatch_event_bus.captacao.name" in regra
    alvo = _bloco(alerta, 'resource "aws_cloudwatch_event_target" "arquivo_atrasado"')
    assert re.search(r"arn\s*=\s*aws_sns_topic\.alerta\.arn", alvo)
    # Todo campo que o texto do e-mail usa existe no evento que o job publica.
    usados = set(re.findall(r'"\$\.detail\.(\w+)"', alvo))
    assert usados == {"descricao", "assunto", "visita", "ultimo", "motivo", "o_que_fazer"}
    assert set(re.findall(r"<(\w+)>", alvo)) == usados
    assert "aws_cloudwatch_event_rule.arquivo_atrasado.arn" in _bloco(alerta, 'data "aws_iam_policy_document" "alerta"')


def test_o_fluxo_das_fontes_fechadas_so_nasce_com_a_variavel_ligada_e_o_yaml_e_o_relogio_continuam():
    fontes = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    fluxo = _bloco(fontes, 'resource "awscc_mwaaserverless_workflow" "fluxo"')
    assert re.search(r'for_each\s*=\s*local\.com_fontes \? \{ for nome, arquivo in local\.fluxos : nome => arquivo '
                     r'if nome != "tcemg" \|\| var\.fluxo_fontes_fechadas_ligado \} : \{\}', fluxo)
    assert 'each.key == "tcemg" ? "fontes-fechadas" : each.key' in fluxo
    # O YAML no S3 já está no estado: sair do for_each dele seria uma destruição, que a trava da publicação barra.
    yaml_no_s3 = _bloco(fontes, 'resource "aws_s3_object" "fluxo"')
    assert re.search(r"for_each\s*=\s*local\.com_fontes \? local\.fluxos : \{\}", yaml_no_s3)
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    bloco = _bloco(variaveis, 'variable "fluxo_fontes_fechadas_ligado"')
    assert re.search(r"type\s*=\s*bool", bloco)
    assert re.search(r"default\s*=\s*true[ \t]*(\n|$)", bloco)
    # O relógio da comparação, que já roda, não depende da variável do fluxo.
    assert "fluxo_fontes_fechadas_ligado" not in (PASTA / "terraform" / "tce_mg.tf").read_text(encoding="utf-8")


def test_nem_o_envio_nem_a_carga_nem_a_prova_nem_o_relogio_chamam_modelo_de_linguagem():
    for caminho in (RAIZ / "contato" / "tce_mg.py", RAIZ / "contato" / "fonte_fechada.py",
                    RAIZ / "contato" / "envio_de_fonte_fechada.py", RAIZ / "contato" / "jobs" / "carga_fonte_fechada.py",
                    RAIZ / "contato" / "prova_de_fonte_fechada.py",
                    PASTA / "terraform" / "tce_mg.tf", PASTA / "fluxos" / "carga_tce_mg.yaml.tftpl"):
        texto = caminho.read_text(encoding="utf-8").lower()
        for proibido in ("anthropic", "bedrock", "invoke_model", "claude"):
            assert proibido not in texto, (caminho.name, proibido)
