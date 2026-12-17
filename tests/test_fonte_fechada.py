"""O que vale para qualquer fonte fechada (contato/fonte_fechada.py, 16/12/2026): o registro, o manifesto, os downloads
completos no S3 e a visita atrasada. Nada aqui fala com a nuvem: o S3 é o de tests/fonte_fechada_apoio.py.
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


# ---------------------------------------------------------------- regra 2: os downloads completos no S3

def test_os_completos_saem_do_mais_novo_ao_mais_antigo_e_os_incompletos_saem_com_o_motivo(tmp_path):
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
    completos, recusados = fonte_fechada.downloads_completos(S3Falso(objetos, por_pagina=2), BALDE, TCE)
    assert [(d.origem, d.dia) for d in completos] == [
        (f"s3://{BALDE}/bruto/tce_mg/dt={dia}", dia) for dia in ("2026-11-05", "2026-10-08")]
    assert [a["nome"] for a in completos[0].manifesto["arquivos"]] == ["a.zip", "b.zip"]
    assert [r["dia"] for r in recusados] == ["2027-01-28", "2026-12-31", "2026-12-03"]
    motivos = [r["motivo"] for r in recusados]
    assert "faltou: 2027 orgao" in motivos[0]
    assert "b.zip não está na pasta" in motivos[1]
    assert "o manifesto.json sobe por último e não está na pasta" in motivos[2]


def test_a_pasta_incompleta_mais_velha_do_que_uma_completa_nao_e_um_envio_parado(tmp_path):
    velha, nova = (pasta_de_download(tmp_path, dia, {"a.zip": b"aaaa"}) for dia in ("2026-12-11", "2027-01-08"))
    balde = S3Falso({**no_balde("tce_mg", velha, sem=("a.zip",)), **no_balde("tce_mg", nova)})
    completos, recusados = fonte_fechada.downloads_completos(balde, BALDE, TCE)
    assert ([d.dia for d in completos], recusados) == (["2027-01-08"], [])


def test_o_arquivo_com_outro_tamanho_e_o_manifesto_ilegivel_nao_passam(tmp_path):
    pasta = pasta_de_download(tmp_path, "2026-12-11", {"a.zip": b"aaaa"})
    objetos = no_balde("tce_mg", pasta)
    cortado = S3Falso({**objetos, "bruto/tce_mg/dt=2026-12-11/a.zip": b"aa"})
    completos, recusados = fonte_fechada.downloads_completos(cortado, BALDE, TCE)
    assert completos == [] and "a.zip tem 2 bytes, e o manifesto diz 4" in recusados[0]["motivo"]
    ilegivel = S3Falso({**objetos, "bruto/tce_mg/dt=2026-12-11/manifesto.json": b"{pela metade"})
    assert "não é um JSON" in fonte_fechada.downloads_completos(ilegivel, BALDE, TCE)[1][0]["motivo"]


def test_o_balde_sem_nenhuma_pasta_da_fonte_devolve_nada():
    assert fonte_fechada.downloads_completos(S3Falso(), BALDE, TCE) == ([], [])


# ---------------------------------------------------------------- regra 3: a visita atrasada

@pytest.mark.parametrize(("ultima", "hoje", "no_chat", "no_email"), [
    ("2026-12-16", "2026-12-16", False, False),
    ("2026-12-16", "2026-12-17", False, False),  # a visita de hoje ainda não aconteceu
    ("2026-12-16", "2026-12-18", True, False),   # um dia inteiro sem visita
    ("2026-12-16", "2026-12-19", True, True),
    ("2026-12-18", "2026-12-20", True, False),   # sexta-feira a domingo, com o Mac desligado no fim de semana
    (None, "2026-12-16", True, True),
    ("", "2026-12-16", True, True),
    ("ontem", "2026-12-16", True, True),
    (20261216, "2026-12-16", True, True),
])
def test_a_visita_atrasa_pelo_prazo_do_chat_e_pelo_do_email(ultima, hoje, no_chat, no_email):
    dia = dt.date.fromisoformat(hoje)
    assert fonte_fechada.visita_atrasada(ultima, dia, fonte_fechada.DIAS_SEM_VISITA_NO_CHAT) is no_chat
    assert fonte_fechada.visita_atrasada(ultima, dia, fonte_fechada.DIAS_SEM_VISITA_NO_EMAIL) is no_email


def test_a_visita_do_s3_e_lida_e_a_que_falta_ou_nao_se_le_vem_vazia():
    chave = "bruto/tce_mg/visita.json"
    assert fonte_fechada.visita_no_s3(S3Falso({chave: b'{"ultima_visita": "2026-12-16"}'}), BALDE, TCE) == {
        "ultima_visita": "2026-12-16"}
    for objetos in ({}, {chave: b"{pela metade"}, {chave: b"[1]"}, {chave: b"\xff\xfe"}, {chave + ".velho": b"{}"}):
        assert fonte_fechada.visita_no_s3(S3Falso(objetos), BALDE, TCE) == {}
