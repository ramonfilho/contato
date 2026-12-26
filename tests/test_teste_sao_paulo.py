"""O teste à mão do diário do TCE-MG a partir de São Paulo (scripts/aws/testa_sao_paulo.py, o workflow e a permissão), sem rede e sem AWS."""
from __future__ import annotations

import importlib.util
import io
import json
import re
import subprocess
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

from contato import decisoes_doc_tce_mg as doc

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("testa_sao_paulo", RAIZ / "scripts" / "aws" / "testa_sao_paulo.py")
sp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sp)
FLUXO = (RAIZ / ".github" / "workflows" / "teste-sao-paulo.yml").read_text(encoding="utf-8")
PAPEL = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
BOA = {"ok": True, "regiao": "sa-east-1", "respostas": [
    {"nome": "página inicial do diário", "codigo": 403, "bytes": 0, "titulo": "", "erro": ""}]}


class Site:
    """Um site de mentira: devolve o código dado a cada pedido, na ordem."""

    def __init__(self, *codigos):
        self.codigos, self.pedidos = list(codigos), []

    def __call__(self, req, timeout=None):
        self.pedidos.append(req.full_url)
        codigo = self.codigos.pop(0)
        if codigo != 200:
            raise urllib.error.HTTPError(req.full_url, codigo, "x", {}, io.BytesIO(b""))
        r = io.BytesIO(b"<title>Diario</title>")
        r.status, r.headers = 200, {}
        return r


def test_o_leitor_do_diario_abre_sozinho_como_vai_no_zip_do_teste(tmp_path):
    """O zip leva só dois arquivos, e em São Paulo não existe o pacote contato. Em 25/12/2026 o leitor passou a importar o pacote, e o teste à mão quebrou."""
    with zipfile.ZipFile(io.BytesIO(sp.monta_zip())) as z:
        z.extractall(tmp_path)
    r = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path[:] = [p for p in sys.path if 'site-packages' not in p]; sys.path.insert(0, {str(tmp_path)!r}); "
                        "import decisoes_doc_tce_mg as doc; print(doc.BASE, 'contato' in sys.modules)"], capture_output=True, text=True, cwd=tmp_path)
    assert (r.returncode, r.stdout.split()) == (0, ["https://doc.tce.mg.gov.br", "False"]), r.stderr


def test_a_recusa_na_primeira_pagina_para_o_teste():
    site = Site(403)
    r = sp.pede_o_diario(doc, abre=site, dorme=lambda s: None)
    assert [x["codigo"] for x in r] == [403] and site.pedidos == ["https://doc.tce.mg.gov.br/"]


def test_com_200_pede_uma_edicao_depois_da_pausa():
    site, pausas = Site(200, 200), []
    r = sp.pede_o_diario(doc, abre=site, dorme=pausas.append)
    assert [x["codigo"] for x in r] == [200, 200] and pausas == [3.0]
    assert site.pedidos[1] == f"https://doc.tce.mg.gov.br/Busca/ViewDiario/{sp.EDICAO}"
    assert "O diário respondeu a São Paulo." in sp.resumo({"regiao": "sa-east-1", "respostas": r})


def test_o_resumo_mostra_o_codigo_da_recusa():
    texto = sp.resumo(BOA)
    assert "HTTP 403" in texto and texto.endswith("O diário não respondeu com 200 a São Paulo.")


def test_o_zip_tem_so_os_dois_arquivos_e_o_handler_importa_o_leitor(tmp_path, monkeypatch):
    with zipfile.ZipFile(io.BytesIO(sp.monta_zip())) as z:
        assert sorted(z.namelist()) == ["decisoes_doc_tce_mg.py", "testa_sao_paulo.py"]
        z.extractall(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sp, "pede_o_diario", lambda modulo: [modulo.BASE])
    monkeypatch.setenv("AWS_REGION", "sa-east-1")
    assert sp.handler({}, None) == {"ok": True, "regiao": "sa-east-1", "respostas": ["https://doc.tce.mg.gov.br"]}


class Nuvem:
    def __init__(self, falha_em="", resposta=BOA, nao_apaga=False):
        self.falha_em, self.resposta, self.nao_apaga = falha_em, resposta, nao_apaga
        self.comandos, self.existe = [], False

    def __call__(self, servico, comando, *args):
        self.comandos.append(comando)
        if comando == self.falha_em:
            raise sp.FalhaDaAws(f"AccessDenied em {comando}")
        if comando == "create-function":
            self.existe = True
        elif comando in ("delete-function", "get-function"):
            if not self.existe:
                raise sp.FalhaDaAws("ResourceNotFoundException")
            if comando == "delete-function" and not self.nao_apaga:
                self.existe = False
        elif comando == "invoke":
            Path(args[-1]).write_text(json.dumps(self.resposta), encoding="utf-8")
        return {}


def test_chama_uma_vez_e_apaga_a_funcao(tmp_path):
    nuvem = Nuvem()
    assert sp.testa("1", tmp_path, nuvem, lambda s: None) == BOA
    assert nuvem.comandos == ["create-function", "wait", "invoke", "delete-function", "get-function"] and not nuvem.existe


@pytest.mark.parametrize("onde", ["create-function", "wait", "invoke"])
def test_se_o_teste_falha_a_funcao_sai_e_o_erro_de_verdade_aparece(tmp_path, onde):
    nuvem = Nuvem(falha_em=onde)
    with pytest.raises(sp.FalhaDaAws, match=f"AccessDenied em {onde}"):
        sp.testa("1", tmp_path, nuvem, lambda s: None)
    assert "delete-function" in nuvem.comandos and not nuvem.existe


def test_funcao_que_falhou_por_dentro_e_apagada_e_nao_conta_como_medida(tmp_path):
    nuvem = Nuvem(resposta={"errorMessage": "Task timed out"})
    with pytest.raises(sp.FalhaDaAws, match="não mediu"):
        sp.testa("1", tmp_path, nuvem, lambda s: None)
    assert not nuvem.existe


def test_funcao_que_nao_sai_vira_erro_com_o_nome_dela(tmp_path):
    with pytest.raises(sp.FalhaDaAws, match=sp.FUNCAO):
        sp.testa("1", tmp_path, Nuvem(nao_apaga=True), lambda s: None)


def test_o_workflow_so_roda_a_mao_e_na_main():
    gatilho = FLUXO.split("\non:\n")[1].split("\nconcurrency:")[0]
    assert gatilho.strip() == "workflow_dispatch:" and "if: github.ref == 'refs/heads/main'" in FLUXO
    assert "scripts/aws/testa_sao_paulo.py" in FLUXO


def test_a_permissao_vale_so_para_a_funcao_do_teste():
    regra = PAPEL.split('"TesteDeSaoPaulo"')[1].split("},")[0]
    assert set(re.findall(r'"(lambda:\w+)"', regra)) == {"lambda:CreateFunction", "lambda:GetFunction", "lambda:InvokeFunction",
                                                         "lambda:DeleteFunction"}
    assert 'sa-east-1:${local.conta}:function:${var.prefixo}-teste-diario-tce-mg"' in regra and "*" not in regra
    assert sp.FUNCAO == "carga-mapa-teste-diario-tce-mg" and PAPEL.count('"lambda:DeleteFunction"') == 1


def test_o_papel_reusado_so_escreve_o_proprio_log():
    tf = (RAIZ / "carga_mapa" / "terraform" / "compras_sentido.tf").read_text(encoding="utf-8")
    politica = tf.split('data "aws_iam_policy_document" "compras_sentido"')[1].split('resource "aws_iam_role"')[0]
    assert re.findall(r'"(\w+:\w+)"', politica) == ["logs:CreateLogStream", "logs:PutLogEvents"]
    assert sp.PAPEL == "carga-mapa-compras-sentido"
