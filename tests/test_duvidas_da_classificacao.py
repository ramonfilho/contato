"""As dúvidas da classificação: a saída para a pessoa e a volta das respostas dela (contato/duvidas_da_classificacao.py
e carga_mapa/duvidas.py). O banco é o Postgres de teste, e o bucket é uma pasta."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from carga_mapa import armazem as arm
from carga_mapa import duvidas as rodada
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
            "versao_do_criterio": VERSAO, "origem": "leitura_diaria"}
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
        "classificada_em": HORA, "versao_do_criterio": VERSAO, "origem": "leitura_diaria"}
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
        "versao_do_criterio": VERSAO, "origem": "leitura_diaria"}]
    assert [duvida["id"] for duvida in duvidas.abertas(con)["duvidas"]] == [f"ouvidoria|ouvidoria|{CHAVES[1]}"]
    assert _linha(con, CHAVES[1])["origem"] == "leitura_diaria"  # a dúvida sem resposta fica como estava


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
    assert len(duvidas.abertas(con)["duvidas"]) == 2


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
    assert _linha(con, CHAVES[1])["origem"] == "leitura_diaria"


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
                               "versao_do_criterio": VERSAO}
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
    assert _linha(con, CHAVES[0])["origem"] == "leitura_diaria"
    assert _linha(con, CHAVES[1])["origem"] == "pessoa_com_modelo_forte"
    with pytest.raises(rodada.RespostaRecusada):
        rodada.conferir_recusas(resumo)
    rodada.conferir_recusas({"volta": {"recusados": []}})


def test_sem_tempo_a_rodada_deixa_a_resposta_para_depois_e_o_indice_sai_incompleto(con, tmp_path):
    _por_resposta(tmp_path, "c_certo.jsonl", [resposta(CHAVES[1])])
    resumo = rodada.rodar(pedir_ao_banco(con), arm.ArmazemPasta(tmp_path), DEPOIS, lambda: False)
    assert resumo["volta"]["ficaram_para_depois"] == 1 and resumo["saida"]["incompleta"] is True
    assert _linha(con, CHAVES[1])["origem"] == "leitura_diaria" and _indice(tmp_path)["incompleta"] is True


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
