"""A carga mensal das fontes fechadas na nuvem e o relógio da comparação do Tribunal de Contas de Minas.

O job contato/jobs/carga_fonte_fechada.py (16/12/2026, antes carga_tce_mg.py, de 12/12/2026) roda aqui contra o banco de
teste, com o S3 de mentira de tests/fonte_fechada_apoio.py, e o arquivo chega a ele pelo mesmo envio que o Mac usa. O
arquivo é o recorte de tests/fixtures/tce_mg/dt=2026-12-11/. A segunda fonte fechada é inventada, com o leitor dela feito
no próprio teste. O Terraform e o YAML do fluxo são lidos como texto. Nada fala com a nuvem.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from carga_mapa import evento
from contato import db, envio_de_fonte_fechada, fonte_fechada, marca, tce_mg
from contato.jobs import carga_fonte_fechada as job
from contato.lambdas import banco
from tests.fonte_fechada_apoio import BALDE, S3Falso, pasta_de_download
from tests.test_tce_mg import CNPJ_PREFEITURA, FIXTURE, _mapa

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "carga_mapa"
ORIGEM = f"s3://{BALDE}/bruto/tce_mg/dt=2026-12-11"
INVENTADA = "tribunal_inventado"


@pytest.fixture
def nuvem(monkeypatch):
    """O S3 com o download de 11/12/2026 que o Mac enviou, o barramento de mentira e o dia da rodada, que o teste troca."""
    tudo = SimpleNamespace(s3=S3Falso(), barramento=evento.PublicadorMemoria(), dia=dt.date(2026, 12, 20))
    envio_de_fonte_fechada.envia("tce_mg", FIXTURE, tudo.s3, diz=lambda *_: None)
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

    def carregar(origem, destino, cliente_s3=None):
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


def _do_mes(url: str) -> list[str]:
    """A rodada como o fluxo do dia 20 chama."""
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
    assert (primeira["carga"], primeira["origem"], primeira["contratos"], primeira["cidades"]) == ("gravada", ORIGEM, 5, 1)
    assert [r["dia"] for r in primeira["recusados"]] == ["2027-01-05"]
    assert "bruto/tce_mg/dt=2026-12-11/SICOM.2026.todos_municipios.contrato.zip" in nuvem.s3.copias
    # A segunda rodada acha a mesma data inteira no progresso e não grava nada. Com --de-novo, grava de novo.
    assert job.main(argv) == 0
    assert _resumos(capsys)["tce_mg"]["carga"] == "nada_novo"
    assert job.main([*argv, "--de-novo"]) == 0
    assert _resumos(capsys)["tce_mg"]["carga"] == "gravada"
    # Os contratos estão na tabela comum, com a fonte na linha, e o histórico tem uma linha por rodada.
    assert _consulta(banco_com_mapa, "SELECT fonte, COUNT(*) FROM publicacao GROUP BY fonte") == [("tce_mg", 5)]
    assert _consulta(banco_com_mapa, "SELECT estado, itens FROM historico_de_execucao_dos_programas_com_custo_e_erro "
                                     "WHERE job = %s ORDER BY inicio", job.NOME) == [("ok", 5), ("ok", 0), ("ok", 5)]
    con = db.conectar("venda", banco_com_mapa)
    try:
        contrato = {"categoria": "contrato", "membros": 1}
        orgao = {"categoria": "orgao", "membros": 1}
        assert tce_mg.ja_carregado(con, "2026-12-11", {"arquivos": [contrato, orgao]})
        assert not tce_mg.ja_carregado(con, "2026-12-11", {"arquivos": [{"categoria": "contrato", "membros": 2}]})
        assert not tce_mg.ja_carregado(con, "2027-01-05", {"arquivos": [contrato]})
        assert not tce_mg.ja_carregado(con, "2026-12-11", {"arquivos": [orgao]})
    finally:
        con.close()


def test_o_envio_incompleto_nunca_e_lido(banco_com_mapa, nuvem, capsys):
    """Só há uma pasta no balde, e ela não está inteira: primeiro falta o manifesto, depois falta um pacote."""
    pacote = "bruto/tce_mg/dt=2026-12-11/SICOM.2026.todos_municipios.orgao.zip"
    manifesto = "bruto/tce_mg/dt=2026-12-11/manifesto.json"
    for falta, motivo in ((manifesto, "o envio não terminou"), (pacote, "orgao.zip não está na pasta")):
        guardado = nuvem.s3.objetos.pop(falta)
        assert job.main(_rodada(banco_com_mapa)) == 0
        resumo = _resumos(capsys)["tce_mg"]
        assert (resumo["carga"], resumo["origem"]) == ("manifesto_incompleto", None)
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
    assert _resumos(capsys)["tce_mg"] == {"carga": "sem_download", "fonte": "tce_mg", "origem": None}
    for argv in (["--instancia", "venda", "--fonte", "tce_mg"],                     # sem balde e sem CARGA_BALDE
                 ["--instancia", "venda", "--balde", BALDE],                        # sem a fonte
                 _rodada(banco_com_mapa, fonte="tce_sp"),                           # fonte que não existe
                 _rodada(banco_com_mapa, "--avisa-atraso"),                         # sem barramento
                 _rodada(banco_com_mapa, "--origem", ORIGEM, fonte="todas"),        # a data certa é de uma fonte só
                 _rodada(banco_com_mapa, "--origem", "s3://b/bruto/outra/dt=2026-12-11")):
        with pytest.raises(SystemExit):
            job.main(argv)


# ---------------------------------------------------------------- o arquivo do mês atrasado

def _detalhes(nuvem) -> list[dict]:
    assert all(e["DetailType"] == "arquivo.atrasado" and e["EventBusName"] == "carga-mapa" for e in nuvem.barramento.entradas)
    return [json.loads(e["Detail"]) for e in nuvem.barramento.entradas]


def test_o_mes_atrasado_manda_um_aviso_so_e_o_mes_seguinte_avisa_de_novo(banco_com_mapa, nuvem, capsys):
    argv = _do_mes(banco_com_mapa)
    assert job.main(argv) == 0  # 20/12/2026, com o arquivo de 11/12/2026
    resumo = _resumos(capsys)["tce_mg"]
    assert (resumo["carga"], resumo["aviso"]) == ("gravada", "no_prazo")
    assert nuvem.barramento.entradas == []
    nuvem.dia = dt.date(2027, 1, 20)  # nenhum arquivo novo chegou: a rodada avisa e termina com o código 0
    for esperado in ("avisado", "ja_avisado", "ja_avisado"):
        assert job.main(argv) == 0
        resumo = _resumos(capsys)["tce_mg"]
        assert (resumo["carga"], resumo["aviso"]) == ("nada_novo", esperado)
    assert _detalhes(nuvem) == [{
        "fonte": "tce_mg", "descricao": "Tribunal de Contas de Minas Gerais", "mes": "01/2027", "ultimo": "11/12/2026",
        "motivo": "nenhum arquivo novo chegou ao S3 depois da carga do mês anterior"}]
    nuvem.dia = dt.date(2027, 2, 20)
    assert job.main(argv) == 0
    assert [d["mes"] for d in _detalhes(nuvem)] == ["01/2027", "02/2027"]
    # Sem --avisa-atraso (a rodada à mão) nada é conferido nem mandado.
    nuvem.dia = dt.date(2027, 3, 20)
    capsys.readouterr()
    assert job.main(_rodada(banco_com_mapa)) == 0
    assert "aviso" not in _resumos(capsys)["tce_mg"] and len(nuvem.barramento.entradas) == 2


def test_o_aviso_diz_que_o_envio_do_mes_ficou_pela_metade(banco_com_mapa, nuvem, capsys):
    nuvem.s3.objetos["bruto/tce_mg/dt=2027-01-08/SICOM.2027.todos_municipios.contrato.zip"] = b"metade"
    nuvem.dia = dt.date(2027, 1, 20)
    assert job.main(_do_mes(banco_com_mapa)) == 0
    (detalhe,) = _detalhes(nuvem)
    assert detalhe["ultimo"] == "11/12/2026"
    assert detalhe["motivo"].startswith("a pasta de 2027-01-08 está incompleta: o envio não terminou")
    nuvem.s3 = S3Falso()  # nenhum download completo, nunca
    nuvem.dia = dt.date(2027, 2, 20)
    assert job.main(_do_mes(banco_com_mapa)) == 0
    assert _detalhes(nuvem)[-1]["ultimo"] == "nenhum"


def test_o_aviso_recusado_pelo_barramento_faz_a_rodada_falhar_e_a_seguinte_tenta_de_novo(banco_com_mapa, nuvem, monkeypatch):
    class Recusa:
        def put_events(self, Entries):
            return {"FailedEntryCount": len(Entries)}

    nuvem.dia = dt.date(2027, 1, 20)
    bom, nuvem.barramento = nuvem.barramento, Recusa()
    assert job.main(_do_mes(banco_com_mapa)) == 1
    nuvem.barramento = bom
    assert job.main(_do_mes(banco_com_mapa)) == 0
    assert [d["mes"] for d in _detalhes(nuvem)] == ["01/2027"]


# ---------------------------------------------------------------- uma segunda fonte fechada, inventada

def _manda_a_segunda(nuvem, tmp_path, dia: str, corpo: str) -> None:
    pasta = pasta_de_download(tmp_path / INVENTADA, dia, {"contratos.txt": corpo.encode()})
    envio_de_fonte_fechada.envia(INVENTADA, pasta, nuvem.s3, diz=lambda *_: None)


def test_uma_segunda_fonte_fechada_entra_so_com_o_registro_e_o_leitor_dela(banco_com_mapa, nuvem, segunda_fonte, tmp_path, capsys):
    _manda_a_segunda(nuvem, tmp_path, "2026-12-15", f"77|{CNPJ_PREFEITURA}|software de ouvidoria|\n78|{CNPJ_PREFEITURA}|papel|\n")
    assert f"bruto/{INVENTADA}/dt=2026-12-15/manifesto.json" == nuvem.s3.mandados[-1]
    argv = _do_mes(banco_com_mapa)
    assert job.main(argv) == 0
    resumos = _resumos(capsys)
    assert {nome: (r["carga"], r["contratos"], r["aviso"]) for nome, r in resumos.items()} == {
        "tce_mg": ("gravada", 5, "no_prazo"), INVENTADA: ("gravada", 2, "no_prazo")}
    # As duas fontes estão na mesma tabela, e o nome da fonte na linha diz de onde cada contrato veio.
    assert _consulta(banco_com_mapa, "SELECT fonte, COUNT(*) FROM publicacao GROUP BY fonte ORDER BY fonte") == [
        ("tce_mg", 5), (INVENTADA, 2)]
    # O atraso e o aviso são de cada fonte: em 20/01/2027 só a inventada recebeu arquivo novo.
    _manda_a_segunda(nuvem, tmp_path, "2027-01-12", f"79|{CNPJ_PREFEITURA}|caneta|\n")
    nuvem.dia = dt.date(2027, 1, 20)
    assert job.main(argv) == 0
    assert {nome: (r["carga"], r["aviso"]) for nome, r in _resumos(capsys).items()} == {
        "tce_mg": ("nada_novo", "avisado"), INVENTADA: ("gravada", "no_prazo")}
    assert [d["fonte"] for d in _detalhes(nuvem)] == ["tce_mg"]
    nuvem.dia = dt.date(2027, 2, 20)
    assert job.main(argv) == 0
    assert [(d["fonte"], d["descricao"]) for d in _detalhes(nuvem)[1:]] == [
        ("tce_mg", "Tribunal de Contas de Minas Gerais"), (INVENTADA, "Tribunal Inventado")]


def test_a_fonte_que_falha_nao_para_a_seguinte_e_a_rodada_termina_com_erro(banco_com_mapa, nuvem, segunda_fonte, tmp_path,
                                                                       capsys, monkeypatch):
    _manda_a_segunda(nuvem, tmp_path, "2026-12-15", f"77|{CNPJ_PREFEITURA}|papel|\n")

    def quebra(*_, **__):
        raise tce_mg.ArquivoInvalido("o pacote veio com outra forma")

    monkeypatch.setattr(tce_mg, "carregar", quebra)
    assert job.main(_do_mes(banco_com_mapa)) == 1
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
                         ("ritmo_comparacao_tce_mg", '"cron(14/15 0-5,7-23 * * ? *)"'),
                         ("limite_comparacao_tce_mg", "200"), ("dia_fontes_fechadas", "20"),
                         ("hora_fontes_fechadas_utc", "15"), ("teto_fontes_fechadas_horas", "3")):
        bloco = _bloco(variaveis, f'variable "{nome}"')
        assert re.search(r"default\s*=\s*" + re.escape(padrao) + r"[ \t]*(\n|$)", bloco), nome
    assert 200 <= tce_mg.MAXIMO_DA_COMPARACAO  # o limite do relógio cabe na operação


def test_o_horario_do_relogio_da_comparacao_nao_bate_com_o_fluxo_diario_com_o_leitor_nem_com_a_leitura_do_modelo():
    """Ligado desde 15/12/2026. O leitor de 15 minutos começa aos 08, 23, 38 e 53 minutos e a comparação não roda nos
    PAUSA_NA_COLETA_S segundos dele. A leitura do modelo começa perto do minuto 05 e para no teto da função dela."""
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    horario = re.search(r'default\s*=\s*"cron\((\d+)/(\d+) 0-5,7-23 \* \* \? \*\)"',
                        _bloco(variaveis, 'variable "ritmo_comparacao_tce_mg"'))  # a hora 6 fica fora: o fluxo das 06:00
    minutos = list(range(int(horario.group(1)), 60, int(horario.group(2))))
    assert minutos == [14, 29, 44, 59]
    ocupados = {minuto for comeco in (8, 23, 38, 53)
                for minuto in range(comeco, comeco + tce_mg.PAUSA_NA_COLETA_S // 60 + 1)}
    leitura = (PASTA / "terraform" / "leitura_do_modelo.tf").read_text(encoding="utf-8")
    teto_s = int(re.search(r"^\s*timeout\s*=\s*(\d+)", leitura, re.MULTILINE).group(1))
    ocupados |= set(range(5, 5 + teto_s // 60 + 1))
    assert not ocupados & set(minutos)
    utc = re.search(r"default\s*=\s*(\d+)", _bloco(variaveis, 'variable "hora_diaria_utc"')).group(1)
    assert int(utc) - 3 == 6  # o fluxo diário continua às 06:00 de Brasília


# ---------------------------------------------------------------- o fluxo do dia 20 e a permissão dele

def test_a_agenda_mensal_sobe_o_job_das_fontes_fechadas_no_conteiner_sem_esperar():
    yaml = pytest.importorskip("yaml")
    texto = (PASTA / "fluxos" / "carga_tce_mg.yaml.tftpl").read_text(encoding="utf-8")
    assert "schedule: cron(0 ${hora_fechadas} ${dia_fechadas} * ? *)" in texto
    preenchido = re.sub(r"\$\{subredes_json\}", '["subnet-x"]', texto)
    preenchido = re.sub(r"\$\{[a-z_]+\}", "x", preenchido)
    (dag,) = yaml.safe_load(preenchido).values()
    (tarefa,) = dag["tasks"].values()
    assert tarefa["wait_for_completion"] is False and tarefa["launch_type"] == "FARGATE" and tarefa["retries"] == 1
    (sobrescrita,) = tarefa["overrides"]["containerOverrides"]
    assert sobrescrita["command"][-1] == (
        "timeout -k 60 x python -m contato.jobs.carga_fonte_fechada --instancia venda --fonte todas --avisa-atraso")
    fontes = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    assert re.search(r'tcemg\s+=\s+"carga_tce_mg\.yaml\.tftpl"', fontes)
    assert re.search(r'teto_fechadas\s+=\s+"\$\{var\.teto_fontes_fechadas_horas\}h"', fontes)
    assert re.search(r"dia_fechadas\s+=\s+var\.dia_fontes_fechadas\b", fontes)
    assert re.search(r"hora_fechadas\s+=\s+var\.hora_fontes_fechadas_utc\b", fontes)
    # O papel da tarefa já lê bruto/* no balde. O que entrou foi publicar no barramento da captação, que leva o aviso.
    assert "/bruto/*" in fontes
    papel = _bloco(fontes, 'resource "aws_iam_role_policy" "fontes_tarefa"')
    assert re.search(r'Action\s*=\s*"events:PutEvents"\s*\n\s*Resource\s*=\s*aws_cloudwatch_event_bus\.captacao\.arn', papel)
    tarefa_ecs = _bloco(fontes, 'resource "aws_ecs_task_definition" "fontes"')
    assert '{ name = "CARGA_BARRAMENTO", value = aws_cloudwatch_event_bus.captacao.name }' in tarefa_ecs
    assert '{ name = "CARGA_BALDE", value = aws_s3_bucket.dados.bucket }' in tarefa_ecs


def test_o_evento_do_atraso_vira_um_email_pela_regra_do_barramento():
    alerta = (PASTA / "terraform" / "alerta.tf").read_text(encoding="utf-8")
    regra = _bloco(alerta, 'resource "aws_cloudwatch_event_rule" "arquivo_atrasado"')
    assert f'detail-type = ["{evento.TIPO_ARQUIVO_ATRASADO}"]' in regra and f'"{evento.FONTE}"' in regra
    assert "event_bus_name = aws_cloudwatch_event_bus.captacao.name" in regra
    alvo = _bloco(alerta, 'resource "aws_cloudwatch_event_target" "arquivo_atrasado"')
    assert re.search(r"arn\s*=\s*aws_sns_topic\.alerta\.arn", alvo)
    # Todo campo que o texto do e-mail usa existe no evento que o job publica.
    usados = set(re.findall(r'"\$\.detail\.(\w+)"', alvo))
    assert usados == {"descricao", "mes", "ultimo", "motivo"} and usados <= {"fonte", "descricao", "mes", "ultimo", "motivo"}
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
    assert re.search(r"default\s*=\s*false[ \t]*(\n|$)", bloco)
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
