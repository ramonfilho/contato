"""A chegada diária dos preços (contato/jobs/chegada_dos_precos.py): o pacote do Tribunal que o Mac manda ao S3 e os meses do Portal, sem rede nem AWS."""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import urllib.error
import zipfile
from pathlib import Path

import pytest

from contato import envio_de_fonte_fechada, precos_do_portal, precos_do_tribunal
from contato import envio_dos_precos as envio
from contato.jobs import chegada_dos_precos as job
from tests.fonte_fechada_apoio import S3Falso
from tests.test_pesquisa_de_precos import preco
from tests.test_precos_do_portal import COMPRA, ITEM

PACOTE = Path(__file__).resolve().parent / "fixtures" / "tce_mg" / "dt=2026-12-11"
TERRAFORM = Path(__file__).resolve().parents[1] / "carga_mapa" / "terraform"


def _zip(nome: str, linha: dict) -> bytes:
    texto, saida = io.StringIO(), io.BytesIO()
    folha = csv.DictWriter(texto, list(linha), delimiter=";")
    folha.writeheader()
    folha.writerow(linha)
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr(nome.removesuffix(".zip"), texto.getvalue())
    return saida.getvalue()


@pytest.fixture
def nuvem(monkeypatch):
    """O S3 com o pacote do Tribunal, o site do governo com dois dos três meses, e a função do banco, que guarda o que recebeu."""
    s3, pedidos, baixados = S3Falso(), [], []
    envio_de_fonte_fechada.envia("tce_mg", PACOTE, s3, diz=lambda *_: None)
    site = {f"{tipo}_{mes}.csv.zip": _zip(f"{tipo}_{mes}.csv.zip", linha) for mes in ("2026_11", "2026_12") for tipo, linha in (("compra", COMPRA), ("compra_item", ITEM))}

    def abrir(url, so_cabecalho=False):
        nome = url.rsplit("/", 1)[-1]
        if nome not in site:
            raise precos_do_portal.ArquivoIndisponivel(nome) from urllib.error.HTTPError(url, 404, "nao existe", {}, None)
        if not so_cabecalho:
            baixados.append(nome)
        resposta = io.BytesIO(site[nome])
        resposta.headers = {"Content-Length": str(len(site[nome]))}
        return resposta

    def pedir(op, argumentos):
        if pedir.recusa and op == "base_de_precos.gravar":
            raise envio.EnvioParou("banco fora")
        pedidos.append(op)
        return {}
    pedir.recusa = False

    def ler(pasta, ano, _cidades):
        assert (pasta / f"SICOM.{ano}.todos_municipios.contrato.zip").exists()      # só o ano que o pacote tem é lido
        yield from (preco(n, 100.0 + n) for n in range(3))
    monkeypatch.setattr(precos_do_tribunal, "ler", ler)
    monkeypatch.setattr(precos_do_portal, "_abrir", abrir)
    monkeypatch.setattr(precos_do_portal, "PAUSA_S", 0)
    monkeypatch.setattr(envio, "PAUSA_S", 0)
    monkeypatch.setattr(job, "hoje", lambda: dt.date(2027, 1, 2))
    return s3, site, pedir, pedidos, baixados


def test_a_segunda_rodada_do_mesmo_dia_nao_le_nem_manda_nada(nuvem):
    s3, _, pedir, pedidos, baixados = nuvem
    # em 2 de janeiro o Portal ainda não publicou o mês novo, e isso não é falha
    contas = job.rodada(s3, s3.balde, pedir)
    assert contas["tribunal"]["novos"] == 3 and contas["portal"]["novos"] >= 1 and not any(c["parou"] for c in contas.values())
    assert pedidos.count("base_de_precos.gravar") == 2 and len(baixados) == 4 and job.MEMORIA in s3.objetos
    pedidos.clear(), baixados.clear(), s3.gravados.clear()
    contas = job.rodada(s3, s3.balde, pedir)
    assert [c["lidos"] for c in contas.values()] == [0, 0] and not pedidos and not baixados and not s3.gravados


def test_so_o_mes_refeito_pelo_governo_e_lido_de_novo_e_so_o_preco_mudado_vai(nuvem):
    s3, site, pedir, pedidos, baixados = nuvem
    job.rodada(s3, s3.balde, pedir)
    baixados.clear()
    site["compra_item_2026_12.csv.zip"] = _zip("compra_item_2026_12.csv.zip", {**ITEM, "valor_unitario_resultado": "99.10000000", "descricao_resumida": "BOLA DE FUTSAL OFICIAL"})
    contas = job.rodada(s3, s3.balde, pedir)
    assert sorted(baixados) == ["compra_2026_12.csv.zip", "compra_item_2026_12.csv.zip"] and contas["portal"]["novos"] == 1 and contas["tribunal"]["lidos"] == 0


def test_a_falha_de_uma_fonte_sai_no_fim_e_a_rodada_seguinte_manda_o_que_faltou(nuvem):
    s3, _, pedir, pedidos, _ = nuvem
    pedir.recusa = True
    contas = job.rodada(s3, s3.balde, pedir)
    assert "banco fora" in contas["tribunal"]["parou"] and "banco fora" in contas["portal"]["parou"] and not pedidos
    pedir.recusa = False
    contas = job.rodada(s3, s3.balde, pedir)
    assert contas["tribunal"]["novos"] == 3 and contas["portal"]["novos"] >= 1 and pedidos.count("base_de_precos.gravar") == 2


def test_a_falha_vira_o_codigo_1_que_manda_o_e_mail_das_outras_cargas(nuvem, monkeypatch, banco_url, capsys):
    s3, _, pedir, _, _ = nuvem
    monkeypatch.setattr(job, "cliente_s3", lambda: s3)
    monkeypatch.setattr(envio, "pela_funcao", lambda funcao, perfil=None: pedir)
    monkeypatch.setattr(job.chegada_das_compras_por_item, "rodada", lambda *_: [])      # as compras por item têm o teste delas (tests/test_consertos_do_qa.py)
    argumentos = ["--instancia", "venda", "--banco", banco_url, "--balde", s3.balde, "--funcao", "carga-mapa-compras-banco"]
    pedir.recusa = True
    assert job.main(argumentos) == 1
    pedir.recusa = False
    assert job.main(argumentos) == 0


def test_o_conteiner_das_fontes_so_chama_a_funcao_do_banco_do_sistema_de_compras():
    fontes = (TERRAFORM / "fontes.tf").read_text(encoding="utf-8")
    papel = fontes[fontes.index('resource "aws_iam_role_policy" "fontes_tarefa"'):fontes.index('resource "aws_ecs_task_definition" "fontes"')]
    assert re.findall(r'Action\s*=\s*"lambda:InvokeFunction"\s*\n\s*Resource\s*=\s*"([^"]+)"', papel) == ["arn:aws:lambda:${var.regiao}:${local.conta}:function:${local.nome_compras_banco}"]
    assert re.search(r"funcao_dos_precos\s*=\s*local\.nome_compras_banco", fontes)
