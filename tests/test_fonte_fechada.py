"""O que vale para qualquer fonte fechada (contato/fonte_fechada.py, 16/12/2026): o registro, o manifesto, o download
completo mais novo no S3 e o atraso do arquivo do mês. Nada aqui fala com a nuvem: o S3 é o de tests/fonte_fechada_apoio.py.
"""
import copy
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from carga_mapa import fontes
from contato import fonte_fechada
from contato.fonte_fechada import ManifestoIncompleto
from contato.jobs import tce_download
from tests.fonte_fechada_apoio import BALDE, S3Falso, no_balde, pasta_de_download

RAIZ = Path(__file__).resolve().parent.parent
TCE = fonte_fechada.fonte("tce_mg")
MANIFESTO_BOM = {"completo": True, "falta": [], "arquivos": [
    {"nome": "a.zip", "bytes": 10, "sha256": "a" * 64}, {"nome": "b.zip", "bytes": 20, "sha256": "b" * 64}]}


# ---------------------------------------------------------------- o registro

def test_o_endereco_no_s3_tem_a_mesma_forma_do_das_fontes_abertas():
    dia = dt.date(2026, 12, 11)
    assert TCE.pasta_no_balde(dia.isoformat()) + "x.zip" == fontes.chave_do_arquivo("tce_mg", dia, "x.zip")
    assert TCE.pasta_no_balde() == "bruto/tce_mg/"
    assert fonte_fechada.BALDE == "carga-mapa-205138673153"


def test_o_leitor_de_cada_fonte_do_registro_tem_as_pecas_que_a_carga_e_a_prova_chamam():
    pecas = ("ja_carregado", "carregar", "DestinoBanco", "contrato_no_arquivo")
    for qual in fonte_fechada.FONTES.values():
        leitor = qual.modulo()
        assert all(callable(getattr(leitor, peca)) for peca in pecas), qual.nome


def test_a_fonte_que_nao_existe_e_a_pasta_sem_data_param_com_o_motivo():
    with pytest.raises(fonte_fechada.FonteDesconhecida, match="tce_sp.*tce_mg"):
        fonte_fechada.fonte("tce_sp")
    assert fonte_fechada.dia_da_pasta("/x/dt=2026-12-11") == fonte_fechada.dia_da_pasta("bruto/x/dt=2026-12-11/") == "2026-12-11"
    with pytest.raises(ValueError, match="dt=AAAA-MM-DD"):
        fonte_fechada.dia_da_pasta("/x/2026-12-11")


def test_a_permissao_do_envio_cobre_as_mesmas_fontes_do_registro_e_so_a_pasta_delas():
    tf = (RAIZ / "infra" / "github" / "agentes.tf").read_text(encoding="utf-8")
    lista = re.search(r'variable "fontes_fechadas" \{.*?default\s*=\s*(\[.*?\])\n\}', tf, re.DOTALL).group(1)
    assert sorted(json.loads(lista)) == sorted(fonte_fechada.FONTES)
    politica = re.search(r'resource "aws_iam_policy" "agentes_envio_de_fonte_fechada" \{(.+?)\n\}\n', tf, re.DOTALL).group(1)
    # Três ações e nenhuma a mais: nada apaga objeto, e nada sai de bruto/<fonte>/ do balde dos dados.
    assert re.findall(r'"(s3:(?!prefix)\w+)"', politica) == ["s3:ListBucket", "s3:PutObject", "s3:GetObject"]
    assert 'StringLike = { "s3:prefix" = [for f in var.fontes_fechadas : "bruto/${f}/*"] }' in politica
    assert 'Resource = [for f in var.fontes_fechadas : "${local.dados}/bruto/${f}/*"]' in politica
    assert '"*"' not in politica
    anexo = re.search(r'resource "aws_iam_user_policy_attachment" "agentes_envio_de_fonte_fechada" \{(.+?)\n\}', tf, re.DOTALL)
    assert "aws_iam_policy.agentes_envio_de_fonte_fechada.arn" in anexo.group(1)


# ---------------------------------------------------------------- regra 1: o manifesto

def test_o_manifesto_completo_passa_e_o_de_antes_do_campo_completo_tambem():
    assert fonte_fechada.arquivos_do_manifesto(MANIFESTO_BOM) == MANIFESTO_BOM["arquivos"]
    antigo = {"gerado_em": "11/12/2026 21:45:13", "arquivos": MANIFESTO_BOM["arquivos"]}
    assert fonte_fechada.arquivos_do_manifesto(antigo) == MANIFESTO_BOM["arquivos"]


@pytest.mark.parametrize(("troca", "motivo"), [
    (lambda m: m.update(completo=False, falta=["2026 orgao (a linha não está na tela)"]), "faltou: 2026 orgao"),
    (lambda m: m.update(completo=False), "faltou"),
    (lambda m: m.update(completo=None), "faltou"),
    (lambda m: m.update(completo="sim"), "faltou"),
    (lambda m: m.update(arquivos=[]), "não lista nenhum arquivo"),
    (lambda m: m.pop("arquivos"), "não lista nenhum arquivo"),
    (lambda m: m["arquivos"].append("c.zip"), "sem nome válido"),
    (lambda m: m["arquivos"][0].update(nome="../a.zip"), "sem nome válido"),
    (lambda m: m["arquivos"][0].update(nome="manifesto.json"), "sem nome válido"),
    (lambda m: m["arquivos"][0].pop("bytes"), "não diz o tamanho de a.zip"),
    (lambda m: m["arquivos"][0].update(bytes=0), "não diz o tamanho de a.zip"),
    (lambda m: m["arquivos"][1].pop("sha256"), "não diz o hash de b.zip"),
    (lambda m: m["arquivos"][1].update(sha256="abc"), "não diz o hash de b.zip"),
])
def test_o_manifesto_incompleto_e_recusado_com_o_que_falta(troca, motivo):
    manifesto = copy.deepcopy(MANIFESTO_BOM)
    troca(manifesto)
    with pytest.raises(ManifestoIncompleto, match=motivo):
        fonte_fechada.arquivos_do_manifesto(manifesto)


def test_o_manifesto_que_nao_e_um_objeto_e_recusado():
    for outro in ([], "texto", None, 3):
        with pytest.raises(ManifestoIncompleto, match="não tem a forma esperada"):
            fonte_fechada.arquivos_do_manifesto(outro)


# ---------------------------------------------------------------- regra 2: o download completo mais novo no S3

def test_o_download_mais_novo_e_o_completo_e_os_incompletos_saem_com_o_motivo(tmp_path):
    """Cinco pastas no balde, da mais velha à mais nova: duas completas e três que o envio ou o download deixou pela
    metade. Com duas chaves por página, a lista do S3 também vem em várias páginas."""
    arquivos = {"a.zip": b"aaaa", "b.zip": b"bb"}
    pastas = {dia: pasta_de_download(tmp_path, dia, arquivos) for dia in
              ("2026-10-08", "2026-11-05", "2026-12-03", "2026-12-31")}
    parcial = pasta_de_download(tmp_path, "2027-01-28", arquivos, completo=False, falta=["2027 orgao"])
    objetos = {**no_balde("tce_mg", pastas["2026-10-08"]), **no_balde("tce_mg", pastas["2026-11-05"]),
               **no_balde("tce_mg", pastas["2026-12-03"], sem=("manifesto.json",)),
               **no_balde("tce_mg", pastas["2026-12-31"], sem=("b.zip",)), **no_balde("tce_mg", parcial),
               "bruto/tce_mg/leia_me.txt": b"x", "bruto/tce_mg/rascunho/a.zip": b"x",
               "bruto/outra/dt=2027-02-01/manifesto.json": b"{}"}
    achado = fonte_fechada.download_mais_novo(S3Falso(objetos, por_pagina=2), BALDE, TCE)
    assert (achado.origem, achado.dia) == (f"s3://{BALDE}/bruto/tce_mg/dt=2026-11-05", "2026-11-05")
    assert [a["nome"] for a in achado.manifesto["arquivos"]] == ["a.zip", "b.zip"]
    assert [r["dia"] for r in achado.recusados] == ["2027-01-28", "2026-12-31", "2026-12-03"]
    motivos = [r["motivo"] for r in achado.recusados]
    assert "faltou: 2027 orgao" in motivos[0]
    assert "b.zip não está na pasta" in motivos[1]
    assert "o manifesto.json sobe por último e não está na pasta" in motivos[2]


def test_o_arquivo_com_outro_tamanho_e_o_manifesto_ilegivel_nao_passam(tmp_path):
    pasta = pasta_de_download(tmp_path, "2026-12-11", {"a.zip": b"aaaa"})
    objetos = no_balde("tce_mg", pasta)
    cortado = S3Falso({**objetos, "bruto/tce_mg/dt=2026-12-11/a.zip": b"aa"})
    achado = fonte_fechada.download_mais_novo(cortado, BALDE, TCE)
    assert (achado.origem, achado.dia) == (None, None)
    assert "a.zip tem 2 bytes, e o manifesto diz 4" in achado.recusados[0]["motivo"]
    ilegivel = S3Falso({**objetos, "bruto/tce_mg/dt=2026-12-11/manifesto.json": b"{pela metade"})
    assert "não é um JSON" in fonte_fechada.download_mais_novo(ilegivel, BALDE, TCE).recusados[0]["motivo"]


def test_o_balde_sem_nenhuma_pasta_da_fonte_devolve_nada():
    achado = fonte_fechada.download_mais_novo(S3Falso(), BALDE, TCE)
    assert (achado.origem, achado.dia, achado.manifesto, achado.recusados) == (None, None, {}, [])


# ---------------------------------------------------------------- regra 3: o arquivo do mês atrasado

@pytest.mark.parametrize(("ultimo", "hoje", "esperado"), [
    (None, "2027-01-20", True),
    ("2026-12-11", "2027-01-20", True),   # só há o arquivo que já entrou na carga de dezembro
    ("2026-12-20", "2027-01-20", True),   # o arquivo do próprio dia da carga de dezembro também já entrou
    ("2026-12-21", "2027-01-20", False),
    ("2027-01-08", "2027-01-20", False),
    ("2027-02-28", "2027-03-31", True),   # fevereiro é mais curto: um mês antes de 31/03 é o dia 28/02
    ("2027-03-01", "2027-03-31", False),
])
def test_o_arquivo_do_mes_esta_atrasado_quando_nada_chegou_depois_da_carga_do_mes_anterior(ultimo, hoje, esperado):
    assert fonte_fechada.atrasado(ultimo, dt.date.fromisoformat(hoje)) is esperado


def test_com_o_mac_ligado_nenhum_mes_atrasa_e_com_ele_desligado_atrasam_so_os_meses_sem_arquivo():
    """Três anos, dia a dia: o Mac baixa quando o último arquivo tem 28 dias ou mais, e a carga é no dia 20. Com o Mac
    desligado de 01/05 a 25/07/2027, a carga de maio ainda acha o arquivo de 30/04, atrasam junho e julho, e em agosto a
    carga já acha o arquivo de 26/07."""
    def atrasos(desligado) -> list[str]:
        dia, ultimo, saida = dt.date(2026, 12, 12), "2026-12-11", []
        while dia < dt.date(2029, 12, 31):
            if tce_download.deve_rodar({"ultimo_bom": ultimo}, dia) and not desligado(dia):
                ultimo = dia.isoformat()
            if dia.day == 20 and dia >= dt.date(2027, 1, 20) and fonte_fechada.atrasado(ultimo, dia):
                saida.append(f"{dia:%Y-%m}")
            dia += dt.timedelta(days=1)
        return saida

    assert atrasos(lambda dia: False) == []
    assert atrasos(lambda dia: dt.date(2027, 5, 1) <= dia <= dt.date(2027, 7, 25)) == ["2027-06", "2027-07"]
