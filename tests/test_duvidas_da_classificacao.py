"""As dúvidas da classificação: a saída para a pessoa e a volta das respostas dela (contato/duvidas_da_classificacao.py
e carga_mapa/duvidas.py). O banco é o Postgres de teste, e o bucket é uma pasta."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
import types
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

from carga_mapa import armazem as arm
from carga_mapa import duvidas as rodada
from carga_mapa import planilha_das_duvidas as pl
from carga_mapa import prorrogacao as funcao_das_0515
from contato import classificacao_do_contrato, criterio_da_classificacao, db
from contato import duvidas_da_classificacao as duvidas
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido

HORA = "2026-12-13T09:00:00-03:00"
DEPOIS = "2026-12-14T05:15:00-03:00"
VERSAO = criterio_da_classificacao.VERSAO
CHAVES = ("11111111000111-2-000001/2026", "22222222000122-2-000002/2026", "33333333000133-2-000003/2026")
CPF = "123.456.789" + "-" + "09"  # montado em pedaços, para o arquivo não levar um CPF formatado
OBJETO = f"Contratação de sistema de ouvidoria. Fiscal: {CPF}, fiscal@prefeitura.gov.br"
RAIZ = Path(__file__).resolve().parent.parent


def linha_do_modelo(chave: str, **troca) -> dict:
    base = {"fonte": "pncp", "chave_origem": chave, "produto": "ouvidoria", "termo": "ouvidoria", "classificacao": "fora",
            "em_duvida": True, "motivo": "objeto curto", "classificada_por": "modelo-da-nuvem",
            "versao_do_criterio": VERSAO,
            # A dúvida só chega à pessoa depois de o modelo forte também não decidir (a segunda leitura, 13/12/2026).
            "origem": classificacao_do_contrato.ORIGEM_DO_MODELO_FORTE}
    base.update(troca)
    return base


@pytest.fixture
def con(novo_banco_url):
    """Três contratos lidos pelo modelo: os dois primeiros em dúvida e o terceiro decidido."""
    conexao = db.conectar("venda", novo_banco_url())
    with db.escrever(conexao):
        for numero, chave in enumerate(CHAVES, start=1):
            conexao.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, orgao, objeto, lido_em, atualizado_em) "
                            "VALUES ('pncp', %s, 'contrato', %s, %s, %s, %s)",
                            (chave, f"PREFEITURA {numero}", OBJETO, HORA, HORA))
    classificacao_do_contrato.gravar(conexao, [linha_do_modelo(CHAVES[0]), linha_do_modelo(CHAVES[1]),
                                               linha_do_modelo(CHAVES[2], em_duvida=False)], agora=HORA)
    yield conexao
    conexao.close()


def _linha(con, chave: str) -> dict:
    return dict(con.execute(
        "SELECT classificacao, em_duvida, motivo, classificada_por, classificada_em, versao_do_criterio, origem "
        "FROM classificacao_do_contrato_potencial WHERE chave_origem = %s", (chave,)).fetchone())


def resposta(chave: str, **troca) -> dict:
    """A linha de resposta no formato que a pessoa já usou, com a versão do critério copiada do lote."""
    base = {"id": f"ouvidoria|ouvidoria|{chave}", "modelo": "Claude Opus 4.5", "categoria": "licenca",
            "motivo": "licença de sistema de ouvidoria", "entrada": 0, "saida": 0, "versao_do_criterio": VERSAO}
    base.update(troca)
    return base


def pedir_ao_banco(con):
    """O pedido da rodada da nuvem, entregue direto à lista de operações da função do banco, com a ida e a volta em JSON."""
    def pedir(pedido: dict) -> dict:
        argumentos = json.loads(json.dumps({campo: valor for campo, valor in pedido.items() if campo != "op"}))
        return json.loads(json.dumps(banco.executar(con, pedido["op"], argumentos)))
    return pedir


# ---------- a saída ----------

def test_as_duas_operacoes_estao_na_lista_fechada_da_funcao_do_banco(con):
    assert {"classificacoes.duvidas_abertas", "classificacoes.resolver_duvidas"} <= set(banco.OPERACOES)
    with pytest.raises(EventoInvalido):
        banco.executar(con, "classificacoes.duvidas_abertas", {"fonte": "pncp"})
    with pytest.raises(EventoInvalido):
        banco.executar(con, "classificacoes.resolver_duvidas", {"respostas": [resposta(CHAVES[0])], "outro": 1})
    assert banco.executar(con, "classificacoes.duvidas_abertas", {})["total"] == 2


def test_a_saida_traz_so_o_par_em_duvida_no_formato_do_lote_com_a_versao_do_criterio(con):
    pagina = duvidas.abertas(con)
    assert [duvida["id"] for duvida in pagina["duvidas"]] == [f"ouvidoria|ouvidoria|{chave}" for chave in CHAVES[:2]]
    primeira = pagina["duvidas"][0]
    assert set(primeira) == {"id", "fonte", "produto", "termo", "orgao", "objeto", "versao_do_criterio",
                             "resposta_do_modelo"}
    assert (primeira["fonte"], primeira["produto"], primeira["termo"], primeira["orgao"]) == (
        "pncp", "ouvidoria", "ouvidoria", "PREFEITURA 1")
    assert primeira["versao_do_criterio"] == VERSAO == pagina["versao_do_criterio"]
    assert pagina["texto_do_criterio"] == criterio_da_classificacao.TEXTO
    assert primeira["resposta_do_modelo"] == {
        "classificacao": "fora", "motivo": "objeto curto", "classificada_por": "modelo-da-nuvem",
        "classificada_em": HORA, "versao_do_criterio": VERSAO, "origem": "modelo_forte"}
    assert (pagina["total"], pagina["proxima"]) == (2, None)


def test_o_objeto_sai_sem_cpf_sem_email_e_cortado(con):
    objeto = duvidas.abertas(con)["duvidas"][0]["objeto"]
    assert CPF not in objeto and "fiscal@" not in objeto and "[cpf]" in objeto and "[e-mail]" in objeto
    assert len(duvidas.objeto_limpo("x" * (duvidas.OBJETO_MAXIMO + 50))) == duvidas.OBJETO_MAXIMO
    assert duvidas.objeto_limpo(None) == ""


def test_a_saida_anda_em_paginas_pelo_ponto_onde_a_anterior_parou(con):
    primeira = duvidas.abertas(con, 1)
    assert len(primeira["duvidas"]) == 1 and primeira["proxima"] == ["pncp", CHAVES[0], "ouvidoria", "ouvidoria"]
    segunda = duvidas.abertas(con, 1, primeira["proxima"])
    assert segunda["duvidas"][0]["id"].endswith(CHAVES[1])
    assert duvidas.abertas(con, 1, segunda["proxima"])["duvidas"] == []
    for limite, depois_de in ((0, None), (501, None), (True, None), ("10", None), (10, "pncp"), (10, ["pncp", "x"])):
        with pytest.raises(PedidoInvalido):
            duvidas.abertas(con, limite, depois_de)


# ---------- a volta ----------

def test_a_resposta_da_pessoa_troca_a_do_modelo_com_a_origem_e_a_versao_e_devolve_a_linha_anterior(con):
    resultado = duvidas.resolver(con, [resposta(CHAVES[0])], agora=DEPOIS)
    assert {campo: resultado[campo] for campo in ("recebidas", "gravadas", "fora_da_tabela", "sem_publicacao")} == {
        "recebidas": 1, "gravadas": 1, "fora_da_tabela": 0, "sem_publicacao": 0}
    assert _linha(con, CHAVES[0]) == {
        "classificacao": "produto_nosso", "em_duvida": 0, "motivo": "licença de sistema de ouvidoria",
        "classificada_por": "claude-opus-4-5", "classificada_em": DEPOIS, "versao_do_criterio": VERSAO,
        "origem": "pessoa_com_modelo_forte"}
    # a linha como estava antes da troca: a resposta do modelo, que a tabela não guarda mais
    assert resultado["anteriores"] == [{
        "fonte": "pncp", "chave_origem": CHAVES[0], "produto": "ouvidoria", "termo": "ouvidoria", "classificacao": "fora",
        "em_duvida": 1, "motivo": "objeto curto", "classificada_por": "modelo-da-nuvem", "classificada_em": HORA,
        "versao_do_criterio": VERSAO, "origem": "modelo_forte"}]
    assert [duvida["id"] for duvida in duvidas.abertas(con)["duvidas"]] == [f"ouvidoria|ouvidoria|{CHAVES[1]}"]
    assert _linha(con, CHAVES[1])["origem"] == "modelo_forte"  # a dúvida sem resposta fica como estava


def test_a_volta_rodada_duas_vezes_deixa_a_tabela_igual(con):
    duvidas.resolver(con, [resposta(CHAVES[0]), resposta(CHAVES[1], categoria="outro")], agora=DEPOIS)
    antes = [_linha(con, chave) for chave in CHAVES]
    de_novo = duvidas.resolver(con, [resposta(CHAVES[0]), resposta(CHAVES[1], categoria="outro")], agora=DEPOIS)
    assert de_novo["gravadas"] == 2 and [_linha(con, chave) for chave in CHAVES] == antes
    assert int(con.execute("SELECT COUNT(*) FROM classificacao_do_contrato_potencial").fetchone()[0]) == 3


def test_a_pessoa_que_tambem_nao_decide_deixa_o_par_em_duvida_com_a_resposta_dela(con):
    duvidas.resolver(con, [resposta(CHAVES[0], categoria="modulo", duvida=True)], agora=DEPOIS)
    linha = _linha(con, CHAVES[0])
    assert (linha["classificacao"], linha["em_duvida"], linha["origem"]) == ("modulo", 1, "pessoa_com_modelo_forte")
    # Desde 13/12/2026 a dúvida que a pessoa devolveu como dúvida não sai de novo: a linha continua com em_duvida = 1.
    pagina = duvidas.abertas(con)
    assert len(pagina["duvidas"]) == 1 and (pagina["total"], pagina["devolvidas_como_duvida"]) == (1, 1)


def test_a_resposta_de_um_par_que_nao_esta_na_tabela_fica_de_fora(con):
    fora = resposta(CHAVES[0], id=f"ouvidoria|e-sic|{CHAVES[0]}")
    resultado = duvidas.resolver(con, [fora, resposta(CHAVES[1])], agora=DEPOIS)
    assert (resultado["gravadas"], resultado["fora_da_tabela"]) == (1, 1)
    assert int(con.execute("SELECT COUNT(*) FROM classificacao_do_contrato_potencial").fetchone()[0]) == 3
    so_fora = duvidas.resolver(con, [fora], agora=DEPOIS)
    assert (so_fora["gravadas"], so_fora["fora_da_tabela"], so_fora["anteriores"]) == (0, 1, [])


@pytest.mark.parametrize("errada", [
    {"categoria": "talvez"}, {"versao_do_criterio": "2020-01-01"}, {"id": "ouvidoria|ouvidoria"}, {"id": 7},
    {"modelo": ""}, {"modelo": "4o"}, {"duvida": "sim"}, {"motivo": "x" * 501}, {"sobra": 1}, {"fonte": "PNCP"},
])
def test_uma_resposta_fora_da_regra_recusa_o_pedido_sem_gravar_nada(con, errada):
    with pytest.raises(PedidoInvalido):
        duvidas.resolver(con, [resposta(CHAVES[1]), resposta(CHAVES[0], **errada)], agora=DEPOIS)
    assert _linha(con, CHAVES[1])["origem"] == "modelo_forte"


def test_a_volta_recusa_a_lista_vazia_a_grande_demais_a_repetida_e_a_sem_versao(con):
    sem_versao = {campo: valor for campo, valor in resposta(CHAVES[0]).items() if campo != "versao_do_criterio"}
    for lista in ([], [resposta(CHAVES[0])] * 501, "x", [resposta(CHAVES[0]), resposta(CHAVES[0])], [sem_versao], ["x"]):
        with pytest.raises(PedidoInvalido):
            duvidas.resolver(con, lista)


def test_o_id_aceita_termo_com_barra_em_pe_e_o_nome_do_modelo_entra_no_formato_da_coluna():
    assert duvidas.partes_do_identificador("rpps|a|b|chave") == ("rpps", "a|b", "chave")
    assert duvidas.identificador("rpps", "a|b", "chave") == "rpps|a|b|chave"
    assert duvidas.nome_do_modelo(" GPT-5.2 Pro ") == "gpt-5-2-pro"
    assert len(duvidas.nome_do_modelo("m" * 80)) == 40


# ---------- a rodada da nuvem, com uma pasta no lugar do bucket ----------

def _indice(pasta: Path) -> dict:
    return json.loads((pasta / rodada.PASTA / "abertas" / "INDICE.json").read_text(encoding="utf-8"))


def _por_resposta(pasta: Path, nome: str, linhas: list) -> None:
    destino = pasta / rodada.PASTA / "respostas" / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text("".join((linha if isinstance(linha, str) else json.dumps(linha, ensure_ascii=False)) + "\n"
                               for linha in linhas), encoding="utf-8")


def test_a_rodada_grava_os_lotes_do_dia_e_o_indice_com_o_criterio(con, tmp_path, monkeypatch):
    monkeypatch.setattr(rodada, "TAMANHO_DO_LOTE", 1)
    monkeypatch.setattr(rodada, "PAGINA", 1)  # duas páginas, para a rodada andar pelo ponto onde a anterior parou
    resumo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path), HORA)
    assert resumo["saida"] == {"duvidas_abertas_no_banco": 2, "duvidas_nos_lotes": 2, "lotes": 2, "incompleta": False,
                               "lotes_na_pasta_do_dia": 2, "devolvidas_como_duvida": 0, "versao_do_criterio": VERSAO,
                               "esperam_o_modelo_forte": 0,
                               "planilha": {"atualizada": False},
                               "aviso": {"enviado": False, "motivo": "a planilha não foi atualizada nesta rodada"}}
    assert resumo["volta"]["arquivos"] == 0
    indice = _indice(tmp_path)
    assert indice == json.loads((tmp_path / rodada.PASTA / "abertas" / "dt=2026-12-13" / "INDICE.json").read_text("utf-8"))
    assert indice["lotes"] == [{"arquivo": rodada.chave_do_lote("2026-12-13", 1), "duvidas": 1},
                               {"arquivo": rodada.chave_do_lote("2026-12-13", 2), "duvidas": 1}]
    assert (indice["versao_do_criterio"], indice["texto_do_criterio"]) == (VERSAO, criterio_da_classificacao.TEXTO)
    assert indice["pasta_das_respostas"] == f"{rodada.PASTA}/respostas/" and "categoria" in indice["como_responder"]
    lote = (tmp_path / rodada.chave_do_lote("2026-12-13", 1)).read_text(encoding="utf-8").splitlines()
    assert len(lote) == 1
    linha = json.loads(lote[0])
    assert linha["id"] == f"ouvidoria|ouvidoria|{CHAVES[0]}" and linha["versao_do_criterio"] == VERSAO
    assert linha["orgao"] == "PREFEITURA 1" and linha["resposta_do_modelo"]["classificada_por"] == "modelo-da-nuvem"


def test_a_rodada_le_a_resposta_grava_o_recibo_com_a_linha_anterior_e_nao_le_de_novo(con, tmp_path):
    armazem, pedir = arm.ArmazemPasta(tmp_path), pedir_ao_banco(con)
    rodada.rodar(pedir, armazem, HORA)
    _por_resposta(tmp_path, "respostas_agente_lote_01.jsonl", [resposta(CHAVES[0]), ""])
    resumo = rodada.rodar(pedir, armazem, DEPOIS)
    assert {campo: resumo["volta"][campo] for campo in ("arquivos", "lidos", "ja_lidos", "respostas", "gravadas")} == {
        "arquivos": 1, "lidos": 1, "ja_lidos": 0, "respostas": 1, "gravadas": 1}
    assert resumo["saida"]["duvidas_nos_lotes"] == 1  # a dúvida resolvida já não sai no lote do mesmo dia
    assert _linha(con, CHAVES[0])["origem"] == "pessoa_com_modelo_forte"
    recibos = list((tmp_path / rodada.PASTA / "recibos").iterdir())
    assert len(recibos) == 1 and recibos[0].name.startswith("respostas_agente_lote_01.jsonl.")
    recibo = json.loads(recibos[0].read_text(encoding="utf-8"))
    assert (recibo["respostas"], recibo["gravadas"], recibo["lido_em"]) == (1, 1, DEPOIS)
    assert recibo["anteriores"][0]["classificada_por"] == "modelo-da-nuvem" and recibo["anteriores"][0]["em_duvida"] == 1
    # o lote do dia anterior continua no lugar, com a resposta do modelo
    assert (tmp_path / rodada.chave_do_lote("2026-12-13", 1)).exists()

    antes = _linha(con, CHAVES[0])
    de_novo = rodada.rodar(pedir, armazem, "2026-12-15T05:15:00-03:00")
    assert (de_novo["volta"]["ja_lidos"], de_novo["volta"]["lidos"], de_novo["volta"]["gravadas"]) == (1, 0, 0)
    assert _linha(con, CHAVES[0]) == antes and len(list((tmp_path / rodada.PASTA / "recibos").iterdir())) == 1

    # o mesmo nome com outro conteúdo é outro arquivo: a correção da pessoa entra
    _por_resposta(tmp_path, "respostas_agente_lote_01.jsonl", [resposta(CHAVES[0], categoria="modulo")])
    corrigida = rodada.rodar(pedir, armazem, "2026-12-16T05:15:00-03:00")
    assert corrigida["volta"]["lidos"] == 1 and _linha(con, CHAVES[0])["classificacao"] == "modulo"


def test_o_arquivo_recusado_fica_sem_recibo_nao_impede_o_outro_e_o_erro_sobe_no_fim(con, tmp_path):
    armazem, pedir = arm.ArmazemPasta(tmp_path), pedir_ao_banco(con)
    _por_resposta(tmp_path, "a_quebrado.jsonl", ["isto nao e json"])
    _por_resposta(tmp_path, "b_fora_da_regra.jsonl", [resposta(CHAVES[0], categoria="talvez")])
    _por_resposta(tmp_path, "c_certo.jsonl", [resposta(CHAVES[1])])
    _por_resposta(tmp_path, "leia.txt", ["nao e resposta"])
    resumo = rodada.rodar(pedir, armazem, DEPOIS)
    assert (resumo["volta"]["arquivos"], resumo["volta"]["lidos"]) == (3, 1)
    assert [recusado["arquivo"].rsplit("/", 1)[-1] for recusado in resumo["volta"]["recusados"]] == [
        "a_quebrado.jsonl", "b_fora_da_regra.jsonl"]
    assert _linha(con, CHAVES[0])["origem"] == "modelo_forte"
    assert _linha(con, CHAVES[1])["origem"] == "pessoa_com_modelo_forte"
    with pytest.raises(rodada.RespostaRecusada):
        rodada.conferir_recusas(resumo)
    rodada.conferir_recusas({"volta": {"recusados": []}, "saida": {"duvidas_abertas_no_banco": 0, "incompleta": False}})


def test_sem_tempo_a_rodada_deixa_a_resposta_para_depois_e_o_indice_sai_incompleto(con, tmp_path):
    _por_resposta(tmp_path, "c_certo.jsonl", [resposta(CHAVES[1])])
    resumo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path), DEPOIS, lambda: False)
    assert resumo["volta"]["ficaram_para_depois"] == 1 and resumo["saida"]["incompleta"] is True
    assert _linha(con, CHAVES[1])["origem"] == "modelo_forte" and _indice(tmp_path)["incompleta"] is True


def test_a_listagem_do_s3_anda_pelas_paginas_e_tira_as_aspas_do_etag():
    class S3DeTeste:
        def __init__(self) -> None:
            self.pedidos: list[dict] = []

        def list_objects_v2(self, **pedido) -> dict:
            self.pedidos.append(pedido)
            if "ContinuationToken" not in pedido:
                return {"Contents": [{"Key": "p/a.jsonl", "ETag": '"e1"'}], "IsTruncated": True,
                        "NextContinuationToken": "segue"}
            return {"Contents": [{"Key": "p/b.jsonl", "ETag": '"e2"'}], "IsTruncated": False}

    s3 = S3DeTeste()
    assert arm.ArmazemS3("balde", s3).listar("p/") == [("p/a.jsonl", "e1"), ("p/b.jsonl", "e2")]
    assert s3.pedidos[1] == {"Bucket": "balde", "Prefix": "p/", "ContinuationToken": "segue"}
    assert arm.ArmazemS3("balde", types.SimpleNamespace(list_objects_v2=lambda **pedido: {})).listar("p/") == []
    assert arm.ArmazemPasta("/pasta/que/nao/existe").listar("p/") == []


# ---------- a carona na função das 05:15 ----------

class _BancoDeTeste:
    pedidos: list[dict] = []
    falha_nas_duvidas = False

    def __init__(self, cliente: object, funcao: str) -> None:
        pass

    def _pedir(self, pedido: dict) -> dict:
        type(self).pedidos.append(pedido)
        if pedido["op"] == "classificacoes.duvidas_abertas":
            if type(self).falha_nas_duvidas:
                raise RuntimeError("a Lambda banco recusou")
            return {"duvidas": [], "total": 0, "proxima": None, "versao_do_criterio": VERSAO, "texto_do_criterio": "t"}
        return {"compras": [], "total": 0} if pedido["op"] == "compras_abertas.a_conferir" else {"contratos": []}


@pytest.fixture
def funcao(monkeypatch, tmp_path):
    _BancoDeTeste.pedidos, _BancoDeTeste.falha_nas_duvidas = [], False
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda nome: None))
    monkeypatch.setattr(funcao_das_0515.publicacao, "BancoLambda", _BancoDeTeste)
    monkeypatch.setattr(funcao_das_0515.armazem, "ArmazemS3", lambda balde: arm.ArmazemPasta(tmp_path / balde))
    monkeypatch.setenv("CARGA_FUNCAO_BANCO", "banco-de-teste")
    monkeypatch.setenv("CARGA_BALDE", "balde-de-teste")
    return tmp_path / "balde-de-teste"


def test_a_funcao_das_0515_roda_as_duvidas_antes_das_conferencias_quando_a_chave_esta_ligada(funcao, monkeypatch, capsys):
    monkeypatch.setenv("CARGA_DUVIDAS_LIGADAS", "1")
    resumo = funcao_das_0515.handler({}, None)
    assert [pedido["op"] for pedido in _BancoDeTeste.pedidos] == [
        "classificacoes.duvidas_abertas", "compras_abertas.a_conferir", "prorrogacoes.a_conferir"]
    assert resumo["duvidas_da_classificacao"]["saida"]["lotes"] == 0
    assert _indice(funcao)["duvidas_abertas_no_banco"] == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["duvidas_da_classificacao"]["volta"]["arquivos"] == 0


def test_com_a_chave_desligada_a_funcao_das_0515_nao_toca_nas_duvidas(funcao, monkeypatch):
    monkeypatch.setenv("CARGA_DUVIDAS_LIGADAS", "0")
    resumo = funcao_das_0515.handler({}, None)
    assert [pedido["op"] for pedido in _BancoDeTeste.pedidos] == ["compras_abertas.a_conferir", "prorrogacoes.a_conferir"]
    assert resumo["duvidas_da_classificacao"] is None and not funcao.exists()
    assert rodada.ligada({"CARGA_DUVIDAS_LIGADAS": "1"}) is False  # sem o nome do bucket a rodada não anda


def test_a_falha_das_duvidas_nao_impede_as_conferencias_e_sobe_no_fim(funcao, monkeypatch, capsys):
    monkeypatch.setenv("CARGA_DUVIDAS_LIGADAS", "1")
    _BancoDeTeste.falha_nas_duvidas = True
    with pytest.raises(RuntimeError, match="recusou"):
        funcao_das_0515.handler({}, None)
    assert [pedido["op"] for pedido in _BancoDeTeste.pedidos][-2:] == ["compras_abertas.a_conferir", "prorrogacoes.a_conferir"]
    assert "RuntimeError" in json.loads(capsys.readouterr().out.strip().splitlines()[-1])["duvidas_da_classificacao"]["erro"]


def test_a_entrada_propria_da_rodada_usa_o_bucket_e_a_funcao_do_banco_do_ambiente(funcao, monkeypatch, capsys):
    monkeypatch.setattr(rodada.arm, "ArmazemS3", lambda balde: arm.ArmazemPasta(funcao))
    resumo = rodada.handler({}, None)
    assert resumo["saida"]["lotes"] == 0 and _indice(funcao)["dia"] == resumo_do_log(capsys)["saida_dia"]
    monkeypatch.delenv("CARGA_BALDE")
    with pytest.raises(RuntimeError):
        rodada.handler({}, None)


def resumo_do_log(capsys) -> dict:
    linha = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert linha["rodada"] == "duvidas_da_classificacao"
    return {"saida_dia": funcao_das_0515.evento.agora_brasilia().date().isoformat()}


def test_a_rodada_vai_na_imagem_do_laco_e_a_chave_esta_no_terraform():
    pasta = RAIZ / "carga_mapa"
    assert "compra.py duvidas.py evento.py" in (pasta / "Dockerfile").read_text(encoding="utf-8").splitlines()[11]
    funcao_tf = (pasta / "terraform" / "prorrogacao.tf").read_text(encoding="utf-8")
    assert 'CARGA_DUVIDAS_LIGADAS = var.duvidas_da_classificacao_ligadas ? "1" : "0"' in funcao_tf
    assert "CARGA_BALDE           = aws_s3_bucket.dados.bucket" in funcao_tf
    assert 'variable "duvidas_da_classificacao_ligadas"' in (pasta / "terraform" / "variables.tf").read_text(encoding="utf-8")
    # a pasta das dúvidas fica debaixo de estado/, onde o papel do leitor já grava e lê, sem permissão nova
    assert rodada.PASTA.startswith("estado/") and '"${aws_s3_bucket.dados.arn}/estado/*"' in (
        pasta / "terraform" / "laco.tf").read_text(encoding="utf-8")


def test_a_origem_da_pessoa_com_modelo_forte_tem_uma_definicao_so():
    # A leitura do modelo da nuvem e as dúvidas da pessoa precisam falar do mesmo valor, senão o modelo releria o par que
    # a pessoa resolveu. A constante mora em classificacao_do_contrato, e a das dúvidas aponta para ela.
    assert duvidas.ORIGEM_DA_PESSOA == classificacao_do_contrato.ORIGEM_DA_PESSOA_COM_MODELO_FORTE
    assert classificacao_do_contrato.ORIGEM_DA_PESSOA_COM_MODELO_FORTE == "pessoa_com_modelo_forte"


# ---------- o arquivo grande, a pasta vazia e a dúvida devolvida como dúvida (13/12/2026) ----------

def test_o_arquivo_que_vai_em_mais_de_um_pedido_continua_de_onde_parou_e_guarda_a_resposta_anterior_do_modelo(
        con, tmp_path, monkeypatch):
    """O arquivo com mais de 500 linhas vai em mais de um pedido. Aqui o pedido tem 1 linha, para o caso caber no teste."""
    monkeypatch.setattr(rodada, "LOTE_DA_VOLTA", 1)
    armazem, do_banco, pedidos = arm.ArmazemPasta(tmp_path), pedir_ao_banco(con), []
    cai = {"vezes": 1}

    def pedir(pedido: dict) -> dict:
        if pedido["op"] == "classificacoes.resolver_duvidas":
            pedidos.append(pedido["respostas"][0]["id"])
            if len(pedidos) == 2 and cai["vezes"]:  # o segundo pedido cai uma vez, como o banco ocupado
                cai["vezes"] -= 1
                raise RuntimeError("a Lambda banco passou do tempo")
        return do_banco(pedido)

    _por_resposta(tmp_path, "grande.jsonl", [resposta(CHAVES[0]), resposta(CHAVES[1])])
    primeira = rodada.rodar(pedir, armazem, DEPOIS)
    assert primeira["volta"]["recusados"][0]["linhas_ja_gravadas"] == 1 and primeira["volta"]["lidos"] == 0
    with pytest.raises(rodada.RespostaRecusada):
        rodada.conferir_recusas(primeira)
    (recibo,) = (tmp_path / rodada.PASTA / "recibos").iterdir()
    parcial = json.loads(recibo.read_text(encoding="utf-8"))
    assert parcial["parcial"] is True and parcial["linhas_gravadas"] == 1
    assert [linha["classificada_por"] for linha in parcial["anteriores"]] == ["modelo-da-nuvem"]
    assert _linha(con, CHAVES[0])["origem"] == "pessoa_com_modelo_forte" and _linha(con, CHAVES[1])["origem"] == "modelo_forte"

    # No dia seguinte a rodada manda só a linha que faltava, e o recibo fecha com as duas respostas anteriores do modelo.
    segunda = rodada.rodar(pedir, armazem, "2026-12-15T08:45:00-03:00")
    assert pedidos == [f"ouvidoria|ouvidoria|{CHAVES[0]}", f"ouvidoria|ouvidoria|{CHAVES[1]}",
                       f"ouvidoria|ouvidoria|{CHAVES[1]}"]
    assert (segunda["volta"]["lidos"], segunda["volta"]["recusados"], segunda["volta"]["gravadas"]) == (1, [], 2)
    fechado = json.loads(recibo.read_text(encoding="utf-8"))
    assert "parcial" not in fechado and (fechado["respostas"], fechado["gravadas"], fechado["linhas_gravadas"]) == (2, 2, 2)
    assert [linha["classificada_por"] for linha in fechado["anteriores"]] == ["modelo-da-nuvem", "modelo-da-nuvem"]
    assert _linha(con, CHAVES[1])["origem"] == "pessoa_com_modelo_forte"
    terceira = rodada.rodar(pedir, armazem, "2026-12-16T08:45:00-03:00")
    assert (terceira["volta"]["ja_lidos"], terceira["volta"]["lidos"]) == (1, 0) and len(pedidos) == 3


def test_o_id_repetido_no_arquivo_inteiro_recusa_o_arquivo_antes_do_primeiro_pedido(con, tmp_path, monkeypatch):
    monkeypatch.setattr(rodada, "LOTE_DA_VOLTA", 1)  # cada linha num pedido: a função do banco não veria a repetição
    _por_resposta(tmp_path, "repetido.jsonl", [resposta(CHAVES[0]), resposta(CHAVES[1]), resposta(CHAVES[0], categoria="outro")])
    resumo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path), DEPOIS)
    assert "aparece duas vezes" in resumo["volta"]["recusados"][0]["erro"]
    assert resumo["volta"]["recusados"][0]["linhas_ja_gravadas"] == 0
    assert _linha(con, CHAVES[0])["origem"] == "modelo_forte" and not (tmp_path / rodada.PASTA / "recibos").exists()


def test_com_duvida_aberta_e_nenhum_lote_na_pasta_do_dia_a_rodada_termina_com_erro(con, tmp_path):
    class NaoGravaLote(arm.ArmazemPasta):
        def gravar(self, chave: str, conteudo: bytes) -> None:
            if "/lote_" not in chave:  # o lote some no caminho, e os índices chegam
                super().gravar(chave, conteudo)

    resumo = rodada.rodar(pedir_ao_banco(con), NaoGravaLote(tmp_path), HORA)
    assert resumo["saida"]["duvidas_abertas_no_banco"] == 2 and resumo["saida"]["lotes_na_pasta_do_dia"] == 0
    with pytest.raises(rodada.DuvidasSemArquivo, match="2 dúvida"):
        rodada.conferir_recusas(resumo)
    # A rodada que ficou sem tempo antes da primeira página também não deixa arquivo, e também é erro.
    sem_tempo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path / "outro"), HORA, lambda: False)
    assert sem_tempo["saida"]["incompleta"] and sem_tempo["saida"]["lotes_na_pasta_do_dia"] == 0
    with pytest.raises(rodada.DuvidasSemArquivo):
        rodada.conferir_recusas(sem_tempo)
    # A rodada normal conta o lote que está na pasta, e sem dúvida aberta a pasta sem lote não é erro.
    certo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path / "certo"), HORA)
    assert certo["saida"]["lotes_na_pasta_do_dia"] == 1
    rodada.conferir_recusas(certo)
    rodada.conferir_recusas({"volta": {"recusados": []}, "saida": {"duvidas_abertas_no_banco": 0, "incompleta": False,
                                                                   "lotes_na_pasta_do_dia": 0}})


def test_a_duvida_que_a_pessoa_devolve_como_duvida_nao_volta_no_arquivo_e_o_orgao_continua_em_duvida(con, tmp_path):
    armazem, pedir = arm.ArmazemPasta(tmp_path), pedir_ao_banco(con)
    _por_resposta(tmp_path, "dia_1.jsonl", [resposta(CHAVES[0], categoria="outro", duvida=True, motivo="texto não decide")])
    resumo = rodada.rodar(pedir, armazem, DEPOIS)
    # A linha continua em dúvida na tabela, que é o que a lista alvo lê, e sai do arquivo da pessoa.
    linha = _linha(con, CHAVES[0])
    assert (linha["em_duvida"], linha["origem"]) == (1, "pessoa_com_modelo_forte")
    assert resumo["saida"]["duvidas_abertas_no_banco"] == 1 and resumo["saida"]["devolvidas_como_duvida"] == 1
    lote = (tmp_path / rodada.chave_do_lote("2026-12-14", 1)).read_text(encoding="utf-8")
    assert CHAVES[0] not in lote and CHAVES[1] in lote
    indice = _indice(tmp_path)
    assert indice["devolvidas_como_duvida_que_nao_saem_mais"] == 1
    assert "não volta para você todo dia" in indice["como_responder"] and "continua na lista alvo" in indice["como_responder"]
    pagina = duvidas.abertas(con)
    assert (pagina["total"], pagina["devolvidas_como_duvida"]) == (1, 1)
    # Outra resposta com o mesmo id fecha a dúvida.
    _por_resposta(tmp_path, "dia_2.jsonl", [resposta(CHAVES[0], categoria="licenca")])
    rodada.rodar(pedir, armazem, "2026-12-15T08:45:00-03:00")
    assert _linha(con, CHAVES[0])["em_duvida"] == 0 and duvidas.abertas(con)["devolvidas_como_duvida"] == 0


# ---------- ponta a ponta com o S3 de mentira: a dúvida sai, a pessoa responde e a resposta volta ----------

class _S3DeMentira:
    """O cliente do S3 na memória, com o que o ArmazemS3 usa: gravar, ler, listar em páginas e o erro de chave ausente."""

    class exceptions:  # noqa: N801 - o nome é o do boto3
        class NoSuchKey(Exception):
            pass

    def __init__(self) -> None:
        self.objetos: dict[str, bytes] = {}

    def put_object(self, Bucket, Key, Body, **outros):
        self.objetos[Key] = Body

    def get_object(self, Bucket, Key):
        if Key not in self.objetos:
            raise self.exceptions.NoSuchKey(Key)
        return {"Body": types.SimpleNamespace(read=lambda: self.objetos[Key])}

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        import hashlib
        chaves = sorted(chave for chave in self.objetos if chave.startswith(Prefix))
        inicio = int(ContinuationToken or 0)
        pagina = chaves[inicio:inicio + 2]  # páginas de 2, para a listagem andar pelo ContinuationToken
        resposta = {"Contents": [{"Key": chave, "ETag": f'"{hashlib.md5(self.objetos[chave]).hexdigest()}"'}
                                 for chave in pagina], "IsTruncated": inicio + 2 < len(chaves)}
        if resposta["IsTruncated"]:
            resposta["NextContinuationToken"] = str(inicio + 2)
        return resposta


def test_ponta_a_ponta_a_duvida_sai_para_o_bucket_a_pessoa_responde_pelo_indice_e_a_resposta_volta_para_a_tabela(con):
    """O caminho inteiro da pessoa, com o Postgres de teste e o S3 de mentira, sem tocar a nuvem: a rodada grava as
    dúvidas, a pessoa abre o índice, lê o lote, grava as respostas na pasta que o índice diz, e a rodada seguinte grava
    a tabela, fecha o recibo e tira a dúvida respondida do lote."""
    s3, pedir = _S3DeMentira(), pedir_ao_banco(con)
    armazem = arm.ArmazemS3("balde-de-mentira", s3)
    ida = rodada.rodar(pedir, armazem, HORA)
    rodada.conferir_recusas(ida)
    assert ida["saida"]["lotes_na_pasta_do_dia"] == 1 and ida["saida"]["duvidas_nos_lotes"] == 2

    # A pessoa: abre o INDICE.json da pasta abertas, acha o lote do dia e a pasta das respostas, e segue o como_responder.
    indice = json.loads(s3.objetos[f"{rodada.PASTA}/abertas/INDICE.json"])
    assert indice["dia"] == "2026-12-13" and indice["pasta_das_respostas"] == f"{rodada.PASTA}/respostas/"
    (lote,) = indice["lotes"]
    linhas = [json.loads(linha) for linha in s3.objetos[lote["arquivo"]].decode("utf-8").splitlines()]
    assert [linha["id"] for linha in linhas] == [f"ouvidoria|ouvidoria|{chave}" for chave in CHAVES[:2]]
    assert CPF not in s3.objetos[lote["arquivo"]].decode("utf-8")
    respostas = [{"id": linhas[0]["id"], "versao_do_criterio": linhas[0]["versao_do_criterio"], "modelo": "Claude Opus",
                  "categoria": "licenca", "motivo": "licença de sistema de ouvidoria"},
                 {"id": linhas[1]["id"], "versao_do_criterio": linhas[1]["versao_do_criterio"], "modelo": "Claude Opus",
                  "categoria": "outro", "motivo": "o texto inteiro não decide", "duvida": True}]
    s3.put_object(Bucket="balde-de-mentira", Key=indice["pasta_das_respostas"] + "respostas_2026-12-13.jsonl",
                  Body="".join(json.dumps(r, ensure_ascii=False) + "\n" for r in respostas).encode("utf-8"))

    # A rodada do dia seguinte: a volta grava as duas respostas, e a saída não traz mais nenhuma das duas.
    volta = rodada.rodar(pedir, armazem, DEPOIS)
    rodada.conferir_recusas(volta)
    assert {campo: volta["volta"][campo] for campo in ("arquivos", "lidos", "respostas", "gravadas", "recusados")} == {
        "arquivos": 1, "lidos": 1, "respostas": 2, "gravadas": 2, "recusados": []}
    primeira, segunda = _linha(con, CHAVES[0]), _linha(con, CHAVES[1])
    assert (primeira["classificacao"], primeira["em_duvida"], primeira["classificada_por"]) == ("produto_nosso", 0, "claude-opus")
    assert (segunda["em_duvida"], segunda["origem"]) == (1, "pessoa_com_modelo_forte")  # o órgão continua em dúvida
    recibos = [chave for chave in s3.objetos if chave.startswith(f"{rodada.PASTA}/recibos/")]
    assert len(recibos) == 1 and recibos[0].split("/")[-1].startswith("respostas_2026-12-13.jsonl.")
    recibo = json.loads(s3.objetos[recibos[0]])
    assert "parcial" not in recibo and len(recibo["anteriores"]) == 2
    assert volta["saida"] == {"duvidas_abertas_no_banco": 0, "duvidas_nos_lotes": 0, "lotes": 0, "lotes_na_pasta_do_dia": 0,
                              "devolvidas_como_duvida": 1, "incompleta": False, "versao_do_criterio": VERSAO,
                              "esperam_o_modelo_forte": 0, "planilha": {"atualizada": False},
                              "aviso": {"enviado": False, "motivo": "sem dúvida aberta"}}
    # No terceiro dia o arquivo já tem recibo e nada muda.
    terceira = rodada.rodar(pedir, armazem, "2026-12-15T08:45:00-03:00")
    assert (terceira["volta"]["ja_lidos"], terceira["volta"]["lidos"]) == (1, 0)
    assert _linha(con, CHAVES[0]) == primeira and _linha(con, CHAVES[1]) == segunda


# ---------------------------------------------------------------- o e-mail das dúvidas (13/12/2026)
# Palavras do Ramon, 13/12/2026 às 18:42:21: "faz as dúvidas chegarem para a pessoa por e-mail". Nenhum teste manda
# e-mail: quem recebe a mensagem é uma lista local, e o SNS é um dublê.


def test_sem_duvida_aberta_nao_sai_email(tmp_path):
    enviados = []
    vazio = lambda pedido: {"duvidas": [], "total": 0, "versao_do_criterio": VERSAO,  # noqa: E731
                            "texto_do_criterio": "c", "proxima": None}
    saida = rodada.publicar_abertas(vazio, arm.ArmazemPasta(tmp_path), "2026-12-13", avisar=enviados.append)
    assert enviados == [] and saida["aviso"] == {"enviado": False, "motivo": "sem dúvida aberta"}
    rodada.conferir_recusas({"volta": {"recusados": []}, "saida": saida})


def test_o_avisador_publica_no_topico_do_ambiente_e_sem_topico_nao_existe():
    class Sns:
        def __init__(self):
            self.pedidos = []

        def publish(self, **pedido):
            self.pedidos.append(pedido)

    sns = Sns()
    assert rodada.avisador({}) is None and rodada.avisador({"CARGA_TOPICO_DAS_DUVIDAS": ""}) is None
    rodada.avisador({"CARGA_TOPICO_DAS_DUVIDAS": "arn:topico-de-teste"}, sns)("assunto", "corpo")
    assert sns.pedidos == [{"TopicArn": "arn:topico-de-teste", "Subject": "assunto", "Message": "corpo"}]


def test_o_topico_das_duvidas_esta_no_terraform_sem_endereco_escrito_e_a_funcao_pode_publicar_so_nele():
    pasta = Path(__file__).resolve().parents[1] / "carga_mapa" / "terraform"
    topico = (pasta / "duvidas.tf").read_text(encoding="utf-8")
    assert 'name = "${var.prefixo}-duvidas-da-classificacao"' in topico and 'protocol  = "email"' in topico
    assert 'endpoint  = var.email_das_duvidas != "" ? var.email_das_duvidas : var.email_alerta' in topico
    variavel = topico.split('variable "email_das_duvidas"')[1].split("\n}")[0]
    assert 'default     = ""' in variavel and "sensitive   = true" in variavel
    assert "@" not in "\n".join(linha for linha in topico.splitlines() if not linha.lstrip().startswith("#"))
    assert "CARGA_TOPICO_DAS_DUVIDAS = aws_sns_topic.duvidas.arn" in (pasta / "prorrogacao.tf").read_text(encoding="utf-8")
    regra = (pasta / "laco.tf").read_text(encoding="utf-8").split('sid       = "EmailDasDuvidas"')[1].split("}")[0]
    assert 'actions   = ["sns:Publish"]' in regra and "resources = [aws_sns_topic.duvidas.arn]" in regra
    publica = (pasta.parents[1] / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    assert "EMAIL_DAS_DUVIDAS: ${{ secrets.EMAIL_DAS_DUVIDAS }}" in publica
    assert '-var "email_das_duvidas=${EMAIL_DAS_DUVIDAS}"' in publica


# ---------------------------------------------------------------- a volta pela planilha (14/12/2026)
# Decisão do Ramon de 14/12/2026 às 09:01: "Quero link com arquivo xlsx no Google Sheets, em que é possível digitar a
# classificação em uma linha na planilha." Nenhum teste fala com o Google: a API e o endereço do token são um dublê
# que guarda as abas na memória, e a chave é montada aqui de dois primos conhecidos.

ID_DA_PLANILHA = "planilha-de-teste"
CABECALHO_DA_PESSOA = ["Nº", "Órgão", "Produto procurado", "Objeto do contrato", "O que o modelo achou",
                       "Sua classificação", "Motivo (até 15 palavras)", "id", "versao_do_criterio", "fonte"]


def _chave_de_teste() -> tuple[str, int, int]:
    """Uma chave RSA de teste no envelope PKCS#8 em PEM, com o módulo e o expoente público para conferir a assinatura."""
    p, q, e = 2**521 - 1, 2**607 - 1, 65537  # dois primos de Mersenne: a chave não abre nada fora deste teste
    n, d = p * q, pow(e, -1, (p - 1) * (q - 1))

    def der(tipo: int, conteudo: bytes) -> bytes:
        tamanho = len(conteudo)
        if tamanho < 128:
            return bytes([tipo, tamanho]) + conteudo
        em_bytes = tamanho.to_bytes((tamanho.bit_length() + 7) // 8, "big")
        return bytes([tipo, 0x80 | len(em_bytes)]) + em_bytes + conteudo

    def inteiro(valor: int) -> bytes:
        return der(0x02, valor.to_bytes(valor.bit_length() // 8 + 1, "big"))

    pkcs1 = der(0x30, b"".join(inteiro(valor) for valor in (0, n, e, d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p))))
    pkcs8 = der(0x30, inteiro(0) + der(0x30, bytes.fromhex("06092a864886f70d0101010500")) + der(0x04, pkcs1))
    marca = "PRIVATE " + "KEY-----"  # em pedaços, para o arquivo não levar o cabeçalho de uma chave
    return f"-----BEGIN {marca}\n{base64.encodebytes(pkcs8).decode()}-----END {marca}\n", n, e


PEM_DE_TESTE, MODULO_DE_TESTE, EXPOENTE_DE_TESTE = _chave_de_teste()


class _GoogleDeMentira:
    """A API do Google Sheets e o endereço do token: as abas ficam na memória, e cada pedido é anotado."""

    def __init__(self, abas: dict | None = None, codigo_de_erro: int | None = None, grade: int = 1000) -> None:
        self.abas = {titulo: [list(linha) for linha in linhas] for titulo, linhas in (abas or {}).items()}
        self.pedidos, self.mudancas, self.codigo_de_erro, self.grade, self.pedido_de_token = [], [], codigo_de_erro, grade, ""

    def __call__(self, metodo: str, url: str, cabecalhos: dict, corpo: bytes | None) -> dict:
        self.pedidos.append((metodo, url))
        if url == pl.ENDERECO_DO_TOKEN:
            self.pedido_de_token = urllib.parse.parse_qs(corpo.decode("ascii"))["assertion"][0]
            return {"access_token": "token-de-teste", "expires_in": 3600}
        assert cabecalhos["Authorization"] == "Bearer token-de-teste"
        if self.codigo_de_erro:
            raise urllib.error.HTTPError(url, self.codigo_de_erro, "recusado", None, None)
        caminho = urllib.parse.unquote(url.removeprefix(f"{pl.API}/{ID_DA_PLANILHA}"))
        dados = json.loads(corpo) if corpo else None
        if caminho.startswith("?fields="):
            return {"sheets": [{"properties": {"sheetId": numero, "title": titulo,
                                               "gridProperties": {"rowCount": max(self.grade, len(linhas))}}}
                               for numero, (titulo, linhas) in enumerate(self.abas.items())]}
        if caminho == ":batchUpdate":
            for pedido in dados["requests"]:
                if "addSheet" in pedido:
                    self.abas[pedido["addSheet"]["properties"]["title"]] = []
                if "appendDimension" in pedido:
                    self.grade += pedido["appendDimension"]["length"]
                self.mudancas.append(pedido)
            return {}
        casou = re.match(r"/values/'(.+)'!A(\d+)(?::J(\d*))?(:append|:clear)?(\?.*)?$", caminho)
        linhas, inicio, acao = self.abas[casou.group(1)], int(casou.group(2)), casou.group(4)
        if metodo == "GET":
            return {"values": [list(linha) for linha in linhas]} if linhas else {}
        if acao == ":append":
            assert "valueInputOption=RAW" in caminho
            linhas.extend(dados["values"])
        elif acao == ":clear":
            assert int(casou.group(3)) <= self.grade  # limpar além da grade é erro na API de verdade
            del linhas[inicio - 1:]
        else:
            assert metodo == "PUT" and "valueInputOption=RAW" in caminho
            assert inicio - 1 + len(dados["values"]) <= self.grade  # gravar além da grade é erro na API de verdade
            linhas[inicio - 1:inicio - 1 + len(dados["values"])] = dados["values"]
        return {}


def _abertas_da_pessoa(*preenchido: tuple[str, str]) -> list[list]:
    """A aba das abertas como a pessoa a deixou: uma linha por dúvida do banco de teste, com o que ela digitou. A linha
    sem nada digitado vem curta, porque a API do Google corta as células vazias do fim."""
    linhas = [CABECALHO_DA_PESSOA]
    for numero, chave in enumerate(CHAVES[:2], start=1):
        escolha, motivo = preenchido[numero - 1] if len(preenchido) >= numero else ("", "")
        linhas.append([str(numero), f"PREFEITURA {numero}", "ouvidoria", "objeto do contrato",
                       "licença (compra o sistema). objeto curto", escolha, motivo,
                       f"ouvidoria|ouvidoria|{chave}", VERSAO, "pncp"])
    return linhas


def _planilha(google: _GoogleDeMentira) -> pl.Planilha:
    conta = {"client_email": "robo@projeto-de-teste.iam.gserviceaccount.com", "private_key": PEM_DE_TESTE}
    return pl.Planilha(conta, ID_DA_PLANILHA, http=google, relogio=lambda: 1_800_000_000)


def _rodar_com_planilha(con, pasta: Path, google: _GoogleDeMentira, **mais) -> dict:
    return rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(pasta), HORA, planilha=_planilha(google), **mais)


def test_a_resposta_digitada_na_planilha_e_gravada_vai_para_as_respondidas_e_a_aba_fica_so_com_as_abertas(con, tmp_path):
    google = _GoogleDeMentira({pl.ABA_ABERTAS: _abertas_da_pessoa(("licença", "licença de sistema de ouvidoria"))})
    enviados = []
    resumo = _rodar_com_planilha(con, tmp_path, google, avisar=lambda assunto, corpo: enviados.append((assunto, corpo)))
    # a gravação é a da volta por arquivo: a origem da pessoa, o modelo "pessoa" e a categoria na régua da tabela
    linha = _linha(con, CHAVES[0])
    assert (linha["classificacao"], linha["em_duvida"], linha["classificada_por"], linha["origem"]) == (
        "produto_nosso", 0, "pessoa", duvidas.ORIGEM_DA_PESSOA)
    assert linha["motivo"] == "licença de sistema de ouvidoria" and _linha(con, CHAVES[1])["em_duvida"] == 1
    assert resumo["planilha"] == {"respostas": 1, "gravadas": 1, "fora_da_tabela": 0, "sem_publicacao": 0,
                                  "fora_da_lista": [], "recusadas": [], "avisos": []}
    # o recibo guarda a resposta gravada e a linha da tabela como estava antes (a resposta do modelo)
    recibo, = (tmp_path / rodada.PASTA / "recibos").glob("planilha_*.json")
    guardado = json.loads(recibo.read_text(encoding="utf-8"))
    assert guardado["origem"] == "planilha" and guardado["respostas"][0]["id"] == f"ouvidoria|ouvidoria|{CHAVES[0]}"
    assert guardado["anteriores"][0]["classificada_por"] == "modelo-da-nuvem" and guardado["gravadas"] == 1
    # a aba das respondidas foi criada com o cabeçalho e recebeu a linha com a data
    assert google.abas[pl.ABA_RESPONDIDAS] == [
        pl.CABECALHO_RESPONDIDAS,
        ["1", "PREFEITURA 1", "objeto do contrato", "licença", "licença de sistema de ouvidoria", "13/12/2026 09:00"]]
    # a aba das abertas foi regravada só com a dúvida que continua aberta, no formato das dez colunas
    abertas = google.abas[pl.ABA_ABERTAS]
    assert abertas[0] == pl.CABECALHO_ABERTAS and len(abertas) == 2 and resumo["saida"]["planilha"] == {
        "atualizada": True, "linhas": 1}
    assert abertas[1][:3] == [1, "PREFEITURA 2", "ouvidoria"] and abertas[1][5:] == [
        "", "", f"ouvidoria|ouvidoria|{CHAVES[1]}", VERSAO, "pncp"]
    assert abertas[1][4] == "fora (curso, outro assunto ou coincidência). objeto curto" and CPF not in abertas[1][3]
    # a lista da coluna da pessoa e as três colunas escondidas são refeitas a cada regravação
    lista, esconde = google.mudancas[-2]["setDataValidation"], google.mudancas[-1]["updateDimensionProperties"]
    assert [valor["userEnteredValue"] for valor in lista["rule"]["condition"]["values"]] == [
        "licença", "módulo", "serviço de pessoas", "curso", "coincidência", "outro", "continua dúvida"]
    assert (lista["range"]["startColumnIndex"], lista["range"]["startRowIndex"]) == (5, 1)
    assert (esconde["range"]["startIndex"], esconde["range"]["endIndex"]) == (7, 10)
    # o e-mail é curto: a contagem, o link e como responder, sem caminho de arquivo nem lista das dúvidas
    (assunto, corpo), = enviados
    assert assunto == "Duvidas da classificacao: 1 para responder" and assunto.isascii()
    assert corpo.startswith("1 dúvida da classificação dos contratos espera a sua resposta.")
    assert f"https://docs.google.com/spreadsheets/d/{ID_DA_PLANILHA}/edit" in corpo and len(corpo) < 500
    assert not any(proibido in corpo for proibido in ("s3://", "jsonl", "estado/", CHAVES[1], "PREFEITURA"))
    assert resumo["saida"]["aviso"] == {"enviado": True, "assunto": assunto}
    rodada.conferir_recusas(resumo)
    # a rodada seguinte não acha nada preenchido e não grava de novo
    de_novo = _rodar_com_planilha(con, tmp_path, google)
    assert de_novo["planilha"]["respostas"] == 0 and len(google.abas[pl.ABA_RESPONDIDAS]) == 2


def test_continua_duvida_grava_a_linha_em_duvida_com_a_categoria_que_o_modelo_achou_e_tira_da_aba(con, tmp_path):
    google = _GoogleDeMentira({pl.ABA_ABERTAS: _abertas_da_pessoa(("", ""), ("Continua duvida", "o objeto não diz"))})
    resumo = _rodar_com_planilha(con, tmp_path, google)
    linha = _linha(con, CHAVES[1])
    assert (linha["classificacao"], linha["em_duvida"], linha["origem"]) == ("produto_nosso", 1, duvidas.ORIGEM_DA_PESSOA)
    assert resumo["planilha"]["gravadas"] == 1 and resumo["saida"]["devolvidas_como_duvida"] == 1
    assert google.abas[pl.ABA_RESPONDIDAS][1][3:] == ["continua dúvida", "o objeto não diz", "13/12/2026 09:00"]
    assert [linha[7] for linha in google.abas[pl.ABA_ABERTAS][1:]] == [f"ouvidoria|ouvidoria|{CHAVES[0]}"]


def test_o_valor_fora_da_lista_nao_e_gravado_fica_na_aba_e_entra_no_aviso_do_resumo(con, tmp_path):
    google = _GoogleDeMentira({pl.ABA_ABERTAS: _abertas_da_pessoa(("talvez", "não sei"), (" Servico  de pessoas", ""))})
    resumo = _rodar_com_planilha(con, tmp_path, google)
    assert resumo["planilha"]["fora_da_lista"] == [{"linha": 2, "valor": "talvez"}]
    assert resumo["planilha"]["avisos"] == [
        "1 linha(s) com classificação fora da lista não foram gravadas e continuam na aba das abertas"]
    assert _linha(con, CHAVES[0])["classificada_por"] == "modelo-da-nuvem"  # a linha fora da lista não mexeu no banco
    # a outra linha, digitada sem acento e com espaço a mais, é da lista e foi gravada
    assert (_linha(con, CHAVES[1])["classificacao"], resumo["planilha"]["gravadas"]) == ("servico_de_pessoas", 1)
    # a aba regravada devolve à linha o que a pessoa digitou, para ela corrigir
    abertas = google.abas[pl.ABA_ABERTAS]
    assert len(abertas) == 2 and abertas[1][5:8] == ["talvez", "não sei", f"ouvidoria|ouvidoria|{CHAVES[0]}"]
    rodada.conferir_recusas(resumo)


def test_sem_o_parametro_da_chave_a_rodada_nao_cai_e_segue_com_os_lotes_e_os_arquivos(funcao, monkeypatch, con, tmp_path):
    class ParameterNotFound(Exception):
        pass

    class Ssm:
        def get_parameter(self, **pedido):
            raise ParameterNotFound("o valor do erro nunca vai para o aviso")

    ambiente = {"CARGA_PLANILHA_DAS_DUVIDAS": ID_DA_PLANILHA, "CARGA_PARAMETRO_DA_PLANILHA": "/contato/venda/chave"}
    planilha, aviso = pl.do_ambiente(ambiente, Ssm)
    assert planilha is None and aviso == "sem a planilha: o parâmetro /contato/venda/chave não foi lido (ParameterNotFound)"
    assert pl.do_ambiente({}, Ssm)[1].startswith("sem a planilha: faltam CARGA_PLANILHA_DAS_DUVIDAS")

    class SsmComLixo:
        def get_parameter(self, **pedido):
            assert pedido == {"Name": "/contato/venda/chave", "WithDecryption": True}
            return {"Parameter": {"Value": "isto não é JSON"}}

    assert pl.do_ambiente(ambiente, SsmComLixo) == (
        None, "sem a planilha: o parâmetro /contato/venda/chave não é o JSON da conta de serviço")
    # a rodada com dúvida aberta e sem a planilha: os lotes saem, a resposta por arquivo entra, e o e-mail não sai
    _por_resposta(tmp_path, "respostas.jsonl", [resposta(CHAVES[0])])
    enviados = []
    resumo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path), HORA, avisar=enviados.append, sem_planilha=aviso)
    assert resumo["planilha"] == {"avisos": [aviso]} and resumo["volta"]["gravadas"] == 1
    assert resumo["saida"]["lotes_na_pasta_do_dia"] == 1 and enviados == []
    assert resumo["saida"]["aviso"] == {"enviado": False, "motivo": "a planilha não foi atualizada nesta rodada"}
    rodada.conferir_recusas(resumo)
    # a função inteira, com o parâmetro ausente no cofre, termina sem erro e põe o aviso no resumo
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda nome: Ssm() if nome == "ssm" else None))
    for nome, valor in {**ambiente, "CARGA_DUVIDAS_LIGADAS": "1"}.items():
        monkeypatch.setenv(nome, valor)
    assert funcao_das_0515.handler({}, None)["duvidas_da_classificacao"]["planilha"] == {"avisos": [aviso]}


def test_a_planilha_que_nao_responde_vira_aviso_e_a_rodada_segue(con, tmp_path):
    google = _GoogleDeMentira({pl.ABA_ABERTAS: _abertas_da_pessoa(("licença", ""))}, codigo_de_erro=403)
    enviados = []
    resumo = _rodar_com_planilha(con, tmp_path, google, avisar=enviados.append)
    assert resumo["planilha"] == {"avisos": [
        "a planilha não foi lida, e a rodada seguiu sem ela: a leitura das abas recebeu o código 403"]}
    assert resumo["saida"]["planilha"] == {"atualizada": False} and resumo["saida"]["lotes_na_pasta_do_dia"] == 1
    assert enviados == [] and _linha(con, CHAVES[0])["classificada_por"] == "modelo-da-nuvem"
    assert "token-de-teste" not in json.dumps(resumo) and "PRIVATE" not in json.dumps(resumo)
    rodada.conferir_recusas(resumo)


def test_o_email_que_nao_sai_entra_no_resumo_e_vira_erro_no_fim_da_rodada(con, tmp_path):
    def cai(assunto, corpo):
        raise RuntimeError("AuthorizationError: sem permissão de publicar")

    resumo = _rodar_com_planilha(con, tmp_path, _GoogleDeMentira(), avisar=cai)
    assert resumo["saida"]["aviso"] == {"enviado": False,
                                        "erro": "RuntimeError: AuthorizationError: sem permissão de publicar"}
    assert resumo["saida"]["planilha"]["atualizada"] and resumo["saida"]["lotes_na_pasta_do_dia"] == 1
    with pytest.raises(rodada.AvisoNaoEnviado, match="2 dúvida"):
        rodada.conferir_recusas(resumo)


def test_a_resposta_que_a_gravacao_recusa_fica_na_aba_e_o_erro_sobe_no_fim(con, tmp_path):
    abertas = _abertas_da_pessoa(("módulo", "parte de um pacote"))
    abertas[1][8] = "1999-01-01"  # uma versão do critério que não existe
    google = _GoogleDeMentira({pl.ABA_ABERTAS: abertas})
    resumo = _rodar_com_planilha(con, tmp_path, google)
    assert resumo["planilha"]["recusadas"][0]["respostas"] == 1 and resumo["planilha"]["gravadas"] == 0
    assert google.abas[pl.ABA_ABERTAS][1][5:7] == ["módulo", "parte de um pacote"]
    assert pl.ABA_RESPONDIDAS not in google.abas or len(google.abas[pl.ABA_RESPONDIDAS]) == 1
    with pytest.raises(rodada.RespostaRecusada, match="1 resposta\\(s\\) da planilha"):
        rodada.conferir_recusas(resumo)


def test_a_aba_que_falta_e_criada_e_a_grade_curta_ganha_linhas_antes_da_gravacao(con, tmp_path):
    google = _GoogleDeMentira(grade=2)  # a planilha sem aba nenhuma e com a grade menor que a lista
    resumo = _rodar_com_planilha(con, tmp_path, google)
    assert resumo["saida"]["planilha"] == {"atualizada": True, "linhas": 2}
    assert [linha[0] for linha in google.abas[pl.ABA_ABERTAS]] == ["Nº", 1, 2]
    assert google.abas[pl.ABA_RESPONDIDAS] == [pl.CABECALHO_RESPONDIDAS]
    assert any("appendDimension" in pedido for pedido in google.mudancas)


def test_o_pedido_de_token_e_assinado_com_a_chave_da_conta_e_so_pede_o_escopo_das_planilhas():
    google = _GoogleDeMentira()
    _planilha(google).abas()
    cabeca, corpo, assinatura = google.pedido_de_token.split(".")
    aberto = lambda parte: base64.urlsafe_b64decode(parte + "=" * (-len(parte) % 4))  # noqa: E731
    assert json.loads(aberto(cabeca)) == {"alg": "RS256", "typ": "JWT"}
    assert json.loads(aberto(corpo)) == {
        "iss": "robo@projeto-de-teste.iam.gserviceaccount.com", "scope": "https://www.googleapis.com/auth/spreadsheets",
        "aud": "https://oauth2.googleapis.com/token", "iat": 1_800_000_000, "exp": 1_800_003_600}
    # a conferência com a chave pública: a assinatura aberta é o bloco PKCS#1 v1.5 com o SHA-256 do que foi assinado
    tamanho = (MODULO_DE_TESTE.bit_length() + 7) // 8
    bloco = pow(int.from_bytes(aberto(assinatura), "big"), EXPOENTE_DE_TESTE, MODULO_DE_TESTE).to_bytes(tamanho, "big")
    assert bloco.startswith(b"\x00\x01\xff") and bloco.endswith(hashlib.sha256(f"{cabeca}.{corpo}".encode()).digest())
    with pytest.raises(pl.ErroDaPlanilha, match="não é uma chave RSA"):
        pl.chave_rsa("isto não é uma chave")


def test_o_evento_so_das_duvidas_nao_faz_pedido_ao_portal(funcao, monkeypatch, capsys):
    monkeypatch.setenv("CARGA_DUVIDAS_LIGADAS", "1")
    resumo = funcao_das_0515.handler({"op": "duvidas"}, None)
    assert [pedido["op"] for pedido in _BancoDeTeste.pedidos] == ["classificacoes.duvidas_abertas"]
    assert set(resumo) == {"duvidas_da_classificacao"} and resumo["duvidas_da_classificacao"]["saida"]["lotes"] == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["conferencia"] == "so_as_duvidas"
    _BancoDeTeste.falha_nas_duvidas = True
    with pytest.raises(RuntimeError, match="recusou"):
        funcao_das_0515.handler({"op": "duvidas"}, None)


def test_a_planilha_vai_na_imagem_e_o_terraform_so_da_a_leitura_do_parametro():
    pasta = RAIZ / "carga_mapa"
    assert "planilha_das_duvidas.py" in (pasta / "Dockerfile").read_text(encoding="utf-8").splitlines()[11]
    variaveis = (pasta / "terraform" / "duvidas.tf").read_text(encoding="utf-8")
    assert 'default     = "/contato/venda/google_planilhas_conta_de_servico"' in variaveis
    assert 'variable "planilha_das_duvidas"' in variaveis and "aws_ssm_parameter" not in variaveis
    funcao_tf = (pasta / "terraform" / "prorrogacao.tf").read_text(encoding="utf-8")
    assert "CARGA_PLANILHA_DAS_DUVIDAS  = var.planilha_das_duvidas" in funcao_tf
    assert "CARGA_PARAMETRO_DA_PLANILHA = var.parametro_da_planilha_das_duvidas" in funcao_tf
    regra = (pasta / "terraform" / "laco.tf").read_text(encoding="utf-8").split(
        'sid       = "LeAChaveDaPlanilhaDasDuvidas"')[1].split("}\n")[0]
    assert 'actions   = ["ssm:GetParameter"]' in regra
    assert "parameter${var.parametro_da_planilha_das_duvidas}" in regra
    # o código não leva o id da planilha nem biblioteca de fora: só a biblioteca padrão
    codigo = (pasta / "planilha_das_duvidas.py").read_text(encoding="utf-8")
    assert "1nIjxY" not in codigo and "import boto3" not in codigo and "google.oauth2" not in codigo

