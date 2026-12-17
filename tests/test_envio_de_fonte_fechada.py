"""O envio do download de uma fonte fechada, do Mac para o S3 (contato/envio_de_fonte_fechada.py, 16/12/2026).

Os testes seguram seis coisas: o manifesto sobe por último, o envio interrompido continua do que falta, o envio
repetido não manda nada, o download incompleto ou mudado no disco não sai do Mac, a data da visita sobe conferida, e o
resultado da carga da nuvem (carga.json) é lido com o mesmo perfil.
Nenhum teste fala com a nuvem: o S3 é o de tests/fonte_fechada_apoio.py, e o programa aws é trocado por uma função que
guarda o comando.
"""
import base64
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from contato import envio_de_fonte_fechada as envio
from contato import fonte_fechada
from contato.envio_de_fonte_fechada import EnvioFalhou
from contato.fonte_fechada import ManifestoIncompleto
from tests.fonte_fechada_apoio import BALDE, S3Falso, pasta_de_download

ARQUIVOS = {"a.zip": b"primeiro", "b.zip": b"segundo arquivo", "c.zip": b"3"}
NO_S3 = "bruto/tce_mg/dt=2026-12-11/"


@pytest.fixture
def pasta(tmp_path):
    return pasta_de_download(tmp_path, "2026-12-11", ARQUIVOS)


def _calado(texto):
    return None


def _na_nuvem(s3):
    """Os dias dos downloads completos que a carga acha, e os motivos dos recusados."""
    completos, recusados = fonte_fechada.downloads_completos(s3, BALDE, fonte_fechada.fonte("tce_mg"))
    return [d.dia for d in completos], [r["motivo"] for r in recusados]


def test_o_envio_manda_a_pasta_com_o_manifesto_por_ultimo(pasta):
    s3 = S3Falso()
    feito = envio.envia("tce_mg", pasta, s3, diz=_calado)
    assert s3.mandados == [NO_S3 + nome for nome in ("a.zip", "b.zip", "c.zip", "manifesto.json")]
    assert feito == {"destino": f"s3://{BALDE}/bruto/tce_mg/dt=2026-12-11",
                     "enviados": ["a.zip", "b.zip", "c.zip", "manifesto.json"], "ja_estavam": []}
    assert s3.objetos[NO_S3 + "b.zip"] == ARQUIVOS["b.zip"]
    assert _na_nuvem(s3) == (["2026-12-11"], [])


def test_o_envio_interrompido_nao_abre_a_porta_da_carga_e_continua_do_que_falta(pasta):
    s3 = S3Falso(cai_no="b.zip")
    estado = envio.tenta("tce_mg", pasta, s3, diz=_calado)
    assert estado["situacao"] == envio.PENDENTE and "a rede caiu" in estado["motivo"]
    assert s3.mandados == [NO_S3 + "a.zip"]
    # Sem o manifesto na pasta, a carga da nuvem não acha download nenhum para ler.
    completos, motivos = _na_nuvem(s3)
    assert completos == [] and "o envio não terminou" in motivos[0]
    s3.cai_no = ""
    estado = envio.tenta("tce_mg", pasta, s3, diz=_calado)
    assert (estado["situacao"], estado["enviados"], estado["ja_estavam"], estado["motivo"]) == (envio.ENVIADO, 3, 1, "")
    assert s3.mandados == [NO_S3 + nome for nome in ("a.zip", "b.zip", "c.zip", "manifesto.json")]


def test_o_envio_que_cai_no_manifesto_deixa_a_porta_fechada(pasta):
    s3 = S3Falso(cai_no="manifesto.json")
    assert envio.tenta("tce_mg", pasta, s3, diz=_calado)["situacao"] == envio.PENDENTE
    assert len(s3.mandados) == 3
    assert _na_nuvem(s3)[0] == []


def test_o_envio_repetido_nao_manda_nada_e_nao_deixa_nada_em_dobro(pasta):
    s3 = S3Falso()
    envio.envia("tce_mg", pasta, s3, diz=_calado)
    antes = dict(s3.objetos)
    feito = envio.envia("tce_mg", pasta, s3, diz=_calado)
    assert feito["enviados"] == [] and len(feito["ja_estavam"]) == 4
    assert len(s3.mandados) == 4 and s3.objetos == antes


def test_o_arquivo_que_ja_estava_sem_hash_sobe_uma_vez_mais_na_mesma_chave(pasta):
    """Os arquivos de 11/12/2026 subiram à mão, sem o SHA-256 guardado. O tamanho igual não basta para pular."""
    s3 = S3Falso({NO_S3 + nome: corpo for nome, corpo in ARQUIVOS.items()})
    assert envio.envia("tce_mg", pasta, s3, diz=_calado)["enviados"] == ["a.zip", "b.zip", "c.zip", "manifesto.json"]
    assert len(s3.objetos) == 4
    assert envio.envia("tce_mg", pasta, s3, diz=_calado)["enviados"] == []


def test_o_arquivo_trocado_no_s3_com_o_mesmo_tamanho_sobe_de_novo(pasta):
    s3 = S3Falso()
    envio.envia("tce_mg", pasta, s3, diz=_calado)
    outro = b"PRIMEIRO"
    s3.objetos[NO_S3 + "a.zip"], s3.hashes[NO_S3 + "a.zip"] = outro, hashlib.sha256(outro).hexdigest()
    assert envio.envia("tce_mg", pasta, s3, diz=_calado)["enviados"] == ["a.zip"]
    assert s3.objetos[NO_S3 + "a.zip"] == ARQUIVOS["a.zip"]


def _sem_manifesto(pasta):
    (pasta / "manifesto.json").unlink()


def _manifesto_cortado(pasta):
    (pasta / "manifesto.json").write_text('{"arquivos": [', encoding="utf-8")


def _download_parcial(pasta):
    manifesto = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    manifesto.update(completo=False, falta=["2026 orgao (a linha não está na tela)"])
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")


@pytest.mark.parametrize(("estraga", "motivo"), [
    (_sem_manifesto, "não há manifesto.json"),
    (_manifesto_cortado, "não é um JSON"),
    (_download_parcial, "faltou: 2026 orgao"),
])
def test_o_manifesto_incompleto_nao_manda_nada(pasta, estraga, motivo):
    estraga(pasta)
    s3 = S3Falso()
    with pytest.raises(ManifestoIncompleto, match=motivo):
        envio.envia("tce_mg", pasta, s3, diz=_calado)
    assert s3.mandados == []
    estado = envio.tenta("tce_mg", pasta, s3, diz=_calado)
    assert estado["situacao"] == envio.PENDENTE and s3.mandados == []


@pytest.mark.parametrize(("estraga", "motivo"), [
    (lambda pasta: (pasta / "b.zip").unlink(), "b.zip não está na pasta"),
    (lambda pasta: (pasta / "b.zip").write_bytes(b"curto"), "b.zip tem 5 bytes, e o manifesto diz 15"),
    (lambda pasta: (pasta / "b.zip").write_bytes(b"SEGUNDO ARQUIVO"), "b.zip mudou no disco"),
])
def test_o_arquivo_que_mudou_no_disco_nao_sai_do_mac(pasta, estraga, motivo):
    estraga(pasta)
    s3 = S3Falso()
    with pytest.raises(EnvioFalhou, match=motivo):
        envio.envia("tce_mg", pasta, s3, diz=_calado)
    assert s3.mandados == []


def test_o_arquivo_que_chega_diferente_para_o_envio_antes_do_manifesto(pasta):
    class S3QueCorta(S3Falso):
        def manda(self, chave, arquivo, sha256):
            super().manda(chave, arquivo, sha256)
            if chave.endswith("/b.zip"):
                self.objetos[chave] = self.objetos[chave][:-1]

    s3 = S3QueCorta()
    with pytest.raises(EnvioFalhou, match="b.zip chegou diferente ao S3: 14 bytes de 15"):
        envio.envia("tce_mg", pasta, s3, diz=_calado)
    assert NO_S3 + "manifesto.json" not in s3.objetos


def test_a_fonte_desconhecida_e_a_pasta_sem_data_ficam_pendentes_com_o_motivo(pasta, tmp_path):
    assert "não existe" in envio.tenta("tce_sp", pasta, S3Falso(), diz=_calado)["motivo"]
    assert "dt=AAAA-MM-DD" in envio.tenta("tce_mg", tmp_path, S3Falso(), diz=_calado)["motivo"]


# ---------------------------------------------------------------- a data da visita

def test_a_visita_sobe_sempre_no_mesmo_endereco_fora_das_pastas_dt(tmp_path):
    s3, arquivo = S3Falso(), tmp_path / "visita.json"
    for dia in ("2026-12-16", "2026-12-17"):
        arquivo.write_text(json.dumps({"ultima_visita": dia}), encoding="utf-8")
        estado = envio.tenta_visita("tce_mg", arquivo, s3)
        assert (estado["situacao"], estado["pasta"]) == (envio.ENVIADO, "")
        assert estado["destino"] == f"s3://{BALDE}/bruto/tce_mg/visita.json"
        assert fonte_fechada.visita_no_s3(s3, BALDE, fonte_fechada.fonte("tce_mg")) == {"ultima_visita": dia}
    assert list(s3.objetos) == ["bruto/tce_mg/visita.json"] and _na_nuvem(s3) == ([], [])


def test_a_visita_que_nao_sobe_fica_pendente_com_o_motivo(tmp_path):
    arquivo = tmp_path / "visita.json"
    assert envio.tenta_visita("tce_mg", arquivo, S3Falso())["situacao"] == envio.PENDENTE, "o arquivo não existe"
    arquivo.write_text("{}", encoding="utf-8")
    estado = envio.tenta_visita("tce_mg", arquivo, S3Falso(cai_no="visita.json"))
    assert estado["situacao"] == envio.PENDENTE and "a rede caiu" in estado["motivo"]


# ---------------------------------------------------------------- o programa aws

class ProgramaAws:
    """O subprocess.run trocado: guarda cada comando e responde com o que o teste pediu."""

    def __init__(self, saida="", codigo=0, erro="", levanta=None):
        self.comandos, self.limites = [], []
        self.saida, self.codigo, self.erro, self.levanta = saida, codigo, erro, levanta

    def __call__(self, comando, **opcoes):
        self.comandos.append(comando)
        self.limites.append(opcoes["timeout"])
        if self.levanta:
            raise self.levanta
        return subprocess.CompletedProcess(comando, self.codigo, self.saida, self.erro)


def test_o_put_object_leva_o_hash_e_o_perfil_dos_agentes(monkeypatch, tmp_path):
    aws = ProgramaAws()
    monkeypatch.setattr(envio.subprocess, "run", aws)
    em_hexadecimal = hashlib.sha256(b"x").hexdigest()
    envio.S3PeloAws(BALDE).manda("bruto/x/dt=2026-12-11/a.zip", tmp_path / "a.zip", em_hexadecimal)
    (comando,) = aws.comandos
    assert comando[:3] == ["aws", "s3api", "put-object"]
    pares = dict(zip(comando[3:-1:2], comando[4::2], strict=False))
    assert pares["--bucket"] == BALDE and pares["--key"] == "bruto/x/dt=2026-12-11/a.zip"
    assert base64.b64decode(pares["--checksum-sha256"]).hex() == em_hexadecimal
    assert pares["--profile"] == "agentes" and pares["--region"] == "us-east-1"
    assert aws.limites == [envio.LIMITE_ARQUIVO_S]


def test_a_lista_e_a_conferencia_leem_a_resposta_do_s3(monkeypatch):
    aws = ProgramaAws(json.dumps({"Contents": [{"Key": "bruto/x/a.zip", "Size": 7}]}))
    monkeypatch.setattr(envio.subprocess, "run", aws)
    s3 = envio.S3PeloAws(BALDE)
    assert s3.tamanhos("bruto/x/") == {"bruto/x/a.zip": 7}
    aws.saida = ""  # o programa aws não escreve nada quando a pasta está vazia
    assert s3.tamanhos("bruto/x/") == {}
    em_base64 = base64.b64encode(hashlib.sha256(b"x").digest()).decode()
    aws.saida = json.dumps({"ContentLength": 1, "ChecksumSHA256": em_base64})
    assert s3.tamanho_e_hash("bruto/x/a.zip") == (1, hashlib.sha256(b"x").hexdigest())
    assert aws.comandos[-1][aws.comandos[-1].index("--checksum-mode") + 1] == "ENABLED"
    aws.saida = json.dumps({"ContentLength": 1})  # subiu sem SHA-256
    assert s3.tamanho_e_hash("bruto/x/a.zip") == (1, "")
    aws.saida = json.dumps({"ContentLength": 1, "ChecksumSHA256": em_base64 + "-3"})  # subiu em partes
    assert s3.tamanho_e_hash("bruto/x/a.zip") == (1, "")


def test_a_leitura_do_carga_json_usa_o_get_object_do_perfil_dos_agentes(monkeypatch):
    """O aviso do arquivo novo lê o resultado da carga da nuvem com a mesma permissão do envio (17/12/2026)."""
    class GravaOArquivo(ProgramaAws):
        def __call__(self, comando, **opcoes):
            resposta = super().__call__(comando, **opcoes)
            if resposta.returncode == 0:
                Path(comando[comando.index("--key") + 2]).write_bytes(b'{"carga": "gravada"}')
            return resposta

    aws = GravaOArquivo(json.dumps({"ContentLength": 20}))
    monkeypatch.setattr(envio.subprocess, "run", aws)
    s3 = envio.S3PeloAws(BALDE)
    assert s3.le("bruto/tce_mg/carga.json") == b'{"carga": "gravada"}'
    comando = aws.comandos[-1]
    assert comando[:3] == ["aws", "s3api", "get-object"] and comando[comando.index("--key") + 1] == "bruto/tce_mg/carga.json"
    assert comando[comando.index("--profile") + 1] == "agentes"
    aws.codigo, aws.erro = 254, "An error occurred (NoSuchKey) when calling the GetObject operation"
    assert s3.le("bruto/tce_mg/carga.json") is None  # a nuvem ainda não gravou nenhum
    aws.erro = "An error occurred (AccessDenied) when calling the GetObject operation"
    with pytest.raises(envio.EnvioFalhou, match="AccessDenied"):
        s3.le("bruto/tce_mg/carga.json")


@pytest.mark.parametrize(("aws", "motivo"), [
    (ProgramaAws(codigo=254, erro="\nAn error occurred (AccessDenied) when calling the PutObject operation"), "AccessDenied"),
    (ProgramaAws(levanta=subprocess.TimeoutExpired("aws", 120)), "passou de 120 segundos"),
    (ProgramaAws(levanta=FileNotFoundError("aws")), "não está instalado"),
])
def test_a_falha_do_programa_aws_vira_envio_pendente_com_o_motivo(monkeypatch, pasta, aws, motivo):
    monkeypatch.setattr(envio.subprocess, "run", aws)
    estado = envio.tenta("tce_mg", pasta, diz=_calado)
    assert estado["situacao"] == envio.PENDENTE
    assert motivo in estado["motivo"]


# ---------------------------------------------------------------- o comando e o aviso do chat

def test_o_comando_termina_com_0_so_quando_tudo_subiu(monkeypatch, pasta, capsys):
    s3 = S3Falso(cai_no="c.zip")
    monkeypatch.setattr(envio, "S3PeloAws", lambda balde, perfil: s3)
    argv = ["--fonte", "tce_mg", "--pasta", str(pasta)]
    assert envio.main(argv) == 1
    s3.cai_no = ""
    capsys.readouterr()
    assert envio.main(argv) == 0
    assert '"situacao": "enviado"' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        envio.main(["--fonte", "tce_sp", "--pasta", str(pasta)])


def test_o_aviso_do_envio_parado_cabe_no_lembrete_do_chat(pasta):
    """O lembrete do chat mostra no máximo 3 linhas de 600 caracteres."""
    estado = {"situacao": envio.PENDENTE, "pasta": "/Users/alguem/sistemas/venda/tce_mg/dt=2026-12-11",
              "motivo": "o pedido put-object ao S3 falhou: " + "x" * 400, "quando": "16/12/2026 10:00:00"}
    linhas = envio.linhas_do_envio_parado("tce_mg", estado)
    assert len(linhas) == 2 and all(len(linha) <= 600 for linha in linhas)
    assert "Tribunal de Contas de Minas Gerais" in linhas[0] and "put-object" in linhas[0]
    assert linhas[1].endswith("--fonte tce_mg --pasta /Users/alguem/sistemas/venda/tce_mg/dt=2026-12-11")
    visita = envio.linhas_do_envio_parado("tce_mg", {**estado, "pasta": ""})
    assert len(visita) == 2 and all(len(linha) <= 600 for linha in visita)
    assert "a data da última visita ao site da fonte Tribunal de Contas de Minas Gerais não subiu" in visita[0]
    assert "--pasta" not in visita[1], "a visita não tem pasta para mandar à mão"
