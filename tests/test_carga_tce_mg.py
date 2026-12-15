"""O relógio da comparação e a agenda mensal dos contratos do Tribunal de Contas de Minas na nuvem (12/12/2026).

O job contato/jobs/carga_tce_mg.py roda aqui contra o banco de teste, com um balde de mentira no lugar do S3, que serve
os arquivos do recorte de tests/fixtures/tce_mg/dt=2026-12-11/. O Terraform e o YAML do fluxo são lidos como texto.
"""
import json
import re
import shutil
from pathlib import Path

import pytest

from contato import db, tce_mg
from contato.jobs import carga_tce_mg
from contato.lambdas import banco
from tests.test_tce_mg import FIXTURE, _mapa

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "carga_mapa"
BALDE = "carga-mapa-teste"
ORIGEM = f"s3://{BALDE}/bruto/tce_mg/dt=2026-12-11"


class BaldeFalso:
    """Um S3 de mentira: cada chave aponta para um arquivo local. Responde só o que o código pede ao boto3."""

    def __init__(self, arquivos: dict[str, Path]):
        self.arquivos = arquivos
        self.copias: list[str] = []

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None, MaxKeys=1000, ContinuationToken=None):
        assert Bucket == BALDE
        chaves = sorted(c for c in self.arquivos if c.startswith(Prefix))
        if Delimiter:
            pastas = sorted({Prefix + c[len(Prefix):].split(Delimiter, 1)[0] + Delimiter
                             for c in chaves if Delimiter in c[len(Prefix):]})
            return {"CommonPrefixes": [{"Prefix": p} for p in pastas], "IsTruncated": False}
        conteudo = [{"Key": c} for c in chaves[:MaxKeys]]
        return {"Contents": conteudo, "KeyCount": len(conteudo), "IsTruncated": False}

    def download_file(self, Bucket, Key, Filename):
        assert Bucket == BALDE
        if Key not in self.arquivos:
            raise RuntimeError(f"An error occurred (404) when calling the HeadObject operation: {Key}")
        shutil.copyfile(self.arquivos[Key], Filename)
        self.copias.append(Key)


def _balde() -> BaldeFalso:
    arquivos = {f"bruto/tce_mg/dt=2026-12-11/{p.name}": p for p in FIXTURE.iterdir()}
    # Um envio pela metade, mais novo, sem o manifesto (que sobe por último), e um arquivo solto fora de pasta dt=.
    arquivos["bruto/tce_mg/dt=2027-01-05/SICOM.2026.todos_municipios.contrato.zip"] = FIXTURE / "manifesto.json"
    arquivos["bruto/tce_mg/leia_me.txt"] = FIXTURE / "manifesto.json"
    return BaldeFalso(arquivos)


def _resumo(capsys) -> dict:
    # O molde de contato/jobs/base.py escreve a linha dele com o mesmo prefixo, e o resumo do job é a linha com o JSON.
    saida = capsys.readouterr().out.splitlines()
    linhas = [linha for linha in saida if linha.startswith("[carga_tce_mg] venda: {")]
    assert len(linhas) == 1, saida
    return json.loads(linhas[0].split(": ", 1)[1])


def test_o_download_mais_novo_e_a_pasta_com_manifesto_e_a_copia_sai_pelo_cliente(tmp_path):
    balde = _balde()
    assert tce_mg.ultimo_download_no_s3(balde, BALDE) == ORIGEM
    assert tce_mg.ultimo_download_no_s3(BaldeFalso({}), BALDE) is None
    manifesto = tce_mg.ler_manifesto(ORIGEM, cliente_s3=balde)
    assert [a["categoria"] for a in manifesto["arquivos"]] == ["contrato", "orgao"]
    assert balde.copias == ["bruto/tce_mg/dt=2026-12-11/manifesto.json"]
    with pytest.raises(tce_mg.ArquivoInvalido, match="nao deu para copiar"):
        tce_mg.abrir_pacote(ORIGEM, "nao_existe.zip", pasta_temporaria=tmp_path, cliente_s3=balde)


def test_o_job_carrega_o_download_novo_e_na_segunda_rodada_nao_grava_nada(banco_url, monkeypatch, capsys):
    con = db.conectar("venda", banco_url)
    try:
        _mapa(con)
    finally:
        con.close()
    balde = _balde()
    monkeypatch.setattr(carga_tce_mg, "cliente_s3", lambda: balde)
    monkeypatch.delenv("CONTATO_BANCO_RESTRITO", raising=False)
    monkeypatch.delenv("CARGA_BALDE", raising=False)
    argv = ["--instancia", "venda", "--banco", banco_url, "--balde", BALDE]
    assert carga_tce_mg.main(argv) == 0
    primeira = _resumo(capsys)
    assert (primeira["carga"], primeira["origem"], primeira["contratos"], primeira["cidades"]) == (
        "gravada", ORIGEM, 5, 1)
    # O pacote de contratos copiado sai da pasta temporária depois de lido.
    assert "bruto/tce_mg/dt=2026-12-11/SICOM.2026.todos_municipios.contrato.zip" in balde.copias
    # A segunda rodada acha a mesma data inteira no progresso e não grava nada. Com --de-novo, grava de novo.
    assert carga_tce_mg.main(argv) == 0
    assert _resumo(capsys)["carga"] == "nada_novo"
    assert carga_tce_mg.main([*argv, "--de-novo"]) == 0
    assert _resumo(capsys)["carga"] == "gravada"
    # Sem nenhum download no balde, a rodada termina sem erro.
    monkeypatch.setattr(carga_tce_mg, "cliente_s3", lambda: BaldeFalso({}))
    assert carga_tce_mg.main(argv) == 0
    assert _resumo(capsys) == {"carga": "sem_download", "origem": None}
    con = db.conectar("venda", banco_url)
    try:
        assert con.execute(f"SELECT COUNT(*) FROM {tce_mg.TABELA}").fetchone()[0] == 5
        contrato = {"categoria": "contrato", "membros": 1}
        orgao = {"categoria": "orgao", "membros": 1}
        assert tce_mg.ja_carregado(con, "2026-12-11", {"arquivos": [contrato, orgao]})
        assert not tce_mg.ja_carregado(con, "2026-12-11", {"arquivos": [{"categoria": "contrato", "membros": 2}]})
        assert not tce_mg.ja_carregado(con, "2027-01-05", {"arquivos": [contrato]})
        assert not tce_mg.ja_carregado(con, "2026-12-11", {"arquivos": [orgao]})
    finally:
        con.close()
    with pytest.raises(SystemExit):
        carga_tce_mg.main(["--instancia", "venda"])  # sem balde e sem CARGA_BALDE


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
                         ("limite_comparacao_tce_mg", "200"), ("dia_tce_mg", "20"), ("hora_tce_mg_utc", "15"),
                         ("teto_tce_mg_horas", "3")):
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


def test_a_agenda_mensal_sobe_o_job_do_tribunal_no_conteiner_sem_esperar():
    yaml = pytest.importorskip("yaml")
    texto = (PASTA / "fluxos" / "carga_tce_mg.yaml.tftpl").read_text(encoding="utf-8")
    assert "schedule: cron(0 ${hora_tce_mg} ${dia_tce_mg} * ? *)" in texto
    preenchido = re.sub(r"\$\{subredes_json\}", '["subnet-x"]', texto)
    preenchido = re.sub(r"\$\{[a-z_]+\}", "x", preenchido)
    (dag,) = yaml.safe_load(preenchido).values()
    (tarefa,) = dag["tasks"].values()
    assert tarefa["wait_for_completion"] is False and tarefa["launch_type"] == "FARGATE" and tarefa["retries"] == 1
    (sobrescrita,) = tarefa["overrides"]["containerOverrides"]
    assert sobrescrita["command"][-1] == "timeout -k 60 x python -m contato.jobs.carga_tce_mg --instancia venda"
    fontes = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    assert re.search(r'tcemg\s+=\s+"carga_tce_mg\.yaml\.tftpl"', fontes)
    assert re.search(r'teto_tce_mg\s+=\s+"\$\{var\.teto_tce_mg_horas\}h"', fontes)
    assert re.search(r"dia_tce_mg\s+=\s+var\.dia_tce_mg\b", fontes)
    assert re.search(r"hora_tce_mg\s+=\s+var\.hora_tce_mg_utc\b", fontes)
    # O papel da tarefa já lê bruto/* no balde, e a carga não pede permissão nova.
    assert 'resources = ["${aws_s3_bucket.dados.arn}/bruto/*"]' in fontes or "/bruto/*" in fontes


def test_o_fluxo_do_tribunal_so_nasce_com_a_variavel_ligada_e_o_yaml_e_o_relogio_continuam():
    # Em 12/12/2026 a publicação parou ao criar o fluxo tcemg: o papel da publicação não tinha CreateWorkflow em workflow/*.
    fontes = (PASTA / "terraform" / "fontes.tf").read_text(encoding="utf-8")
    fluxo = _bloco(fontes, 'resource "awscc_mwaaserverless_workflow" "fluxo"')
    assert re.search(r'for_each\s*=\s*local\.com_fontes \? \{ for nome, arquivo in local\.fluxos : nome => arquivo '
                     r'if nome != "tcemg" \|\| var\.fluxo_tce_mg_ligado \} : \{\}', fluxo)
    # O YAML no S3 já está no estado: sair do for_each dele seria uma destruição, que a trava da publicação barra.
    yaml_no_s3 = _bloco(fontes, 'resource "aws_s3_object" "fluxo"')
    assert re.search(r"for_each\s*=\s*local\.com_fontes \? local\.fluxos : \{\}", yaml_no_s3)
    variaveis = (PASTA / "terraform" / "variables.tf").read_text(encoding="utf-8")
    bloco = _bloco(variaveis, 'variable "fluxo_tce_mg_ligado"')
    assert re.search(r"type\s*=\s*bool", bloco)
    assert re.search(r"default\s*=\s*false[ \t]*(\n|$)", bloco)
    # O relógio da comparação, que já roda, não depende da variável do fluxo.
    assert "fluxo_tce_mg_ligado" not in (PASTA / "terraform" / "tce_mg.tf").read_text(encoding="utf-8")


def test_nem_a_carga_nem_o_relogio_chamam_modelo_de_linguagem():
    for caminho in (RAIZ / "contato" / "tce_mg.py", RAIZ / "contato" / "jobs" / "carga_tce_mg.py",
                    PASTA / "terraform" / "tce_mg.tf", PASTA / "fluxos" / "carga_tce_mg.yaml.tftpl"):
        texto = caminho.read_text(encoding="utf-8").lower()
        for proibido in ("anthropic", "bedrock", "invoke_model", "claude"):
            assert proibido not in texto, (caminho.name, proibido)
