"""A leitura diária pelo modelo da nuvem (carga_mapa/leitura_do_modelo.py) e as peças dela no Terraform (13/12/2026).

Os testes rodam sem a nuvem e sem modelo nenhum: o S3, a função do banco e a função do lote são falsos. Eles conferem
que a rodada nasce desligada, que o custo do volume inteiro vai para o log antes do pedido e para no teto que já existe
no código do lote, que o teste para em 100 contratos, que é um lote por vez, que a resposta que o modelo não decidiu
entra como dúvida e que a função fala com o banco um pedido por vez.
"""
import io
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import lote_modelo
from contato import criterio_da_classificacao as criterio

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = (RAIZ / "carga_mapa" / "terraform" / "leitura_do_modelo.tf").read_text(encoding="utf-8")
VARIAVEIS = (RAIZ / "carga_mapa" / "terraform" / "variables.tf").read_text(encoding="utf-8")
BALDE = "carga-mapa-111122223333"
AGORA = datetime(2026, 12, 14, 6, 0, 0)
TRABALHO = "arn:aws:bedrock:us-east-1:111122223333:model-invocation-job/abc123"
OBJETO = ("Contratação de empresa especializada para licença de uso de sistema de ouvidoria digital com atendimento "
          "ao cidadão por aplicativo de mensagens e painel de acompanhamento das manifestações. " * 3)[:400]


def cfg(**troca) -> leitura.Config:
    base = {"balde": BALDE, "funcao_banco": "contato-venda-banco", "funcao_lote": "carga-mapa-lote-modelo",
            "ligada": True, "pares_por_rodada": 0}
    base.update(troca)
    return leitura.Config(**base)


def par(contrato: int, produto: str = "ouvidoria") -> dict:
    return {"fonte": "pncp", "chave_origem": f"{contrato:014d}-2-000001/2026", "produto": produto,
            "nome_do_produto": "Ouvidoria com IA", "termo": "ouvidoria digital", "etapa": "contrato",
            "orgao": "PREFEITURA MUNICIPAL DE EXEMPLOPOLIS", "objeto": OBJETO}


class SemArquivo(Exception):
    response = {"Error": {"Code": "NoSuchKey"}}


class S3Falso:
    def __init__(self):
        self.arquivos: dict[str, bytes] = {}

    def get_object(self, Bucket, Key):
        assert Bucket == BALDE
        if Key not in self.arquivos:
            raise SemArquivo(Key)
        return {"Body": io.BytesIO(self.arquivos[Key])}

    def put_object(self, Bucket, Key, Body, **outros):
        assert Bucket == BALDE
        self.arquivos[Key] = Body

    def list_objects_v2(self, Bucket, Prefix):
        return {"Contents": [{"Key": chave} for chave in sorted(self.arquivos) if chave.startswith(Prefix)]}

    def estado(self) -> dict:
        return json.loads(self.arquivos[leitura.CHAVE_DO_ESTADO])


class BancoFalso:
    """A função do banco: serve os pares em páginas pelo cursor e conta as gravações, um pedido por vez."""

    def __init__(self, pares: list[dict]):
        self.pares = sorted(pares, key=lambda p: (p["fonte"], p["chave_origem"], p["produto"]))
        self.pedidos: list[dict] = []

    def __call__(self, pedido: dict) -> dict:
        self.pedidos.append(pedido)
        if pedido["op"] == "classificacoes.sem_resposta":
            depois = tuple(pedido.get("depois_de") or ("", "", ""))
            resto = [p for p in self.pares if (p["fonte"], p["chave_origem"], p["produto"]) > depois]
            pagina = resto[:pedido["limite"]]
            saida = {"versao_do_criterio": criterio.VERSAO, "criterio": criterio.TEXTO,
                     "le_a_compra_em_andamento": True, "pares": pagina,
                     "proxima": ([pagina[-1]["fonte"], pagina[-1]["chave_origem"], pagina[-1]["produto"]]
                                 if len(pagina) == pedido["limite"] else None)}
            if "depois_de" not in pedido:
                saida["sem_resposta"] = {"pares": len(self.pares),
                                         "publicacoes": len({p["chave_origem"] for p in self.pares})}
            return saida
        assert pedido["op"] == "classificacoes.gravar_do_modelo"
        duvidas = sum(1 for r in pedido["respostas"] if r["categoria"] is None or r["duvida"])
        return {"gravadas": len(pedido["respostas"]), "em_duvida": duvidas, "ja_tinham_resposta": 0,
                "sem_publicacao": 0, "versao_do_criterio": pedido["versao_do_criterio"]}

    def ops(self) -> list[str]:
        return [pedido["op"] for pedido in self.pedidos]


class LoteFalso:
    def __init__(self, situacao: str = "InProgress", aceita: bool = True):
        self.situacao, self.aceita, self.pedidos = situacao, aceita, []

    def __call__(self, pedido: dict) -> dict:
        self.pedidos.append(pedido)
        if pedido["op"] == "pede":
            return {"ok": True, "trabalho": TRABALHO} if self.aceita else {"ok": False, "erro": "LoteRecusado: teto"}
        return {"ok": True, "op": "estado", "trabalho": pedido["trabalho"], "situacao": self.situacao, "mensagem": ""}


def saida_do_lote(record_id: str, texto: str | None = None, erro: str | None = None) -> str:
    if erro:
        return json.dumps({"recordId": record_id, "error": {"errorMessage": erro}})
    return json.dumps({"recordId": record_id, "modelOutput": {
        "content": [{"type": "text", "text": texto}], "usage": {"input_tokens": 1500, "output_tokens": 40}}})


# ---------- desligada, e o teste chamado à mão ----------

def test_a_rodada_do_relogio_nasce_desligada_e_nao_toca_em_nada():
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(150)]), LoteFalso()
    resposta = leitura.roda({"op": "roda"}, cfg(ligada=False), s3, banco, lote, AGORA)
    assert resposta == {"ok": True, "teste": False, "leitura": "desligada"}
    assert not s3.arquivos and not banco.pedidos and not lote.pedidos
    assert leitura.config_do_ambiente({}).ligada is False
    assert leitura.config_do_ambiente({"CARGA_LEITURA_DO_MODELO_LIGADA": "false"}).ligada is False
    assert leitura.config_do_ambiente({"CARGA_LEITURA_DO_MODELO_LIGADA": "true"}).ligada is True


def test_o_teste_roda_com_a_leitura_desligada_e_para_em_100_contratos():
    # 130 contratos, e os 10 primeiros têm dois produtos: 100 contratos dão 110 pares.
    pares = [par(i) for i in range(130)] + [par(i, "atendimento") for i in range(10)]
    s3, banco, lote = S3Falso(), BancoFalso(pares), LoteFalso()
    resposta = leitura.roda({"op": "roda", "teste": True}, cfg(ligada=False), s3, banco, lote, AGORA)
    assert resposta["leitura"] == "pediu" and resposta["teste"] is True
    assert resposta["contratos_da_rodada"] == leitura.CONTRATOS_DO_TESTE == 100
    assert resposta["pares_da_rodada"] == 110 and resposta["pares_sem_resposta_no_banco"] == 140
    assert resposta["custo_maximo_da_rodada_em_dolares"] < lote_modelo.TETO_EM_DOLARES
    estado = s3.estado()
    assert estado["trabalho"] == TRABALHO and estado["teste"] is True and "pedido_no_dia" not in estado
    assert lote.pedidos[0]["nome"].endswith("-teste")


# ---------- o custo, o teto e o pedido ----------

def test_a_rodada_grava_o_custo_do_volume_inteiro_no_log_antes_de_pedir_o_lote(capsys):
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(150)]), LoteFalso()
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA)
    log = json.loads(capsys.readouterr().out.splitlines()[0])
    assert log["leitura"] == "custo" and log["pares_do_volume"] == 150
    assert log["custo_maximo_do_volume_em_dolares"] == resposta["custo_maximo_do_volume_em_dolares"] > 0
    assert log["teto_em_dolares"] == lote_modelo.TETO_EM_DOLARES == 2.0
    assert resposta["leitura"] == "pediu" and resposta["trabalho"] == TRABALHO
    pedido = lote.pedidos[0]
    assert pedido["op"] == "pede" and pedido["entrada"].startswith(f"s3://{BALDE}/modelo/entrada/leitura-diaria/")
    assert pedido["saida"].startswith(f"s3://{BALDE}/modelo/saida/leitura-diaria/") and pedido["saida"].endswith("/")
    assert lote_modelo.NOME_VALIDO.fullmatch(pedido["nome"])
    # A entrada passa na conferência da função do lote, e cada linha leva o texto do critério com a versão vigente.
    texto = s3.arquivos[pedido["entrada"].removeprefix(f"s3://{BALDE}/")].decode("utf-8")
    linhas, _, saida_maxima = lote_modelo.confere_linhas(texto)
    assert linhas == 150 and saida_maxima == 150 * leitura.MAX_TOKENS
    primeira = json.loads(texto.splitlines()[0])
    assert primeira["modelInput"]["system"] == criterio.TEXTO
    assert "Tipo de produto: Ouvidoria com IA" in primeira["modelInput"]["messages"][0]["content"][0]["text"]
    mapa = json.loads(s3.arquivos[s3.estado()["mapa"]])
    assert mapa["versao_do_criterio"] == criterio.VERSAO and len(mapa["pares"]) == 150
    assert mapa["pares"][primeira["recordId"]] == {campo: par(0)[campo] for campo in
                                                   ("fonte", "chave_origem", "produto", "termo")}
    assert s3.estado()["pedido_no_dia"] == "2026-12-14"


def test_o_volume_que_passa_do_teto_para_a_rodada_sem_pedir_nada(capsys):
    # 2.417 pares, o volume medido em 13/12/2026, com o texto do critério vigente e o objeto de 400 caracteres.
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(2417)]), LoteFalso()
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA)
    assert resposta["leitura"] == "parou_no_teto" and resposta["pares_do_volume"] == 2417
    assert resposta["custo_maximo_do_volume_em_dolares"] > lote_modelo.TETO_EM_DOLARES
    assert not lote.pedidos and not s3.arquivos
    assert json.loads(capsys.readouterr().out.splitlines()[0])["leitura"] == "custo"
    # O banco serviu uma página por vez, cada uma pelo cursor da anterior.
    assert banco.ops() == ["classificacoes.sem_resposta"] * 5
    assert "depois_de" not in banco.pedidos[0] and all("depois_de" in pedido for pedido in banco.pedidos[1:])


def test_o_corte_por_rodada_so_vale_quando_o_parametro_e_maior_que_zero():
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(2417)]), LoteFalso()
    resposta = leitura.roda({"op": "roda"}, cfg(pares_por_rodada=1000), s3, banco, lote, AGORA)
    assert resposta["leitura"] == "pediu" and resposta["pares_da_rodada"] == 1000
    assert resposta["custo_maximo_do_volume_em_dolares"] > lote_modelo.TETO_EM_DOLARES
    assert resposta["custo_maximo_da_rodada_em_dolares"] <= lote_modelo.TETO_EM_DOLARES
    assert leitura.config_do_ambiente({}).pares_por_rodada == 0


def test_menos_de_100_pares_esperam_juntar_e_o_dia_nao_e_gasto():
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(40)]), LoteFalso()
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA)
    assert resposta["leitura"] == "espera_juntar" and resposta["pares_da_rodada"] == 40
    assert not lote.pedidos and not s3.arquivos


def test_a_recusa_da_funcao_do_lote_para_a_rodada_e_nao_pede_de_novo_no_mesmo_dia():
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(150)]), LoteFalso(aceita=False)
    with pytest.raises(leitura.LeituraParada):
        leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA)
    assert "trabalho" not in s3.estado()
    assert leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA)["leitura"] == "ja_pediu_hoje"
    assert len(lote.pedidos) == 1


# ---------- um lote por vez, e as respostas ----------

def _com_trabalho_pedido(n: int = 150) -> tuple[S3Falso, BancoFalso, LoteFalso, dict]:
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(n)]), LoteFalso()
    pedido = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA)
    banco.pedidos.clear()
    return s3, banco, lote, pedido


def test_com_trabalho_em_curso_a_rodada_espera_e_nao_fala_com_o_banco():
    s3, banco, lote, _ = _com_trabalho_pedido()
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA.replace(hour=7))
    assert resposta["leitura"] == "esperando_o_trabalho" and resposta["situacao"] == "InProgress"
    assert not banco.pedidos and [p["op"] for p in lote.pedidos] == ["pede", "estado"]


def test_o_trabalho_acabado_vira_resposta_gravada_e_o_que_o_modelo_nao_decidiu_vira_duvida():
    s3, banco, lote, pedido = _com_trabalho_pedido()
    pasta = pedido["saida"].removeprefix(f"s3://{BALDE}/") + "abc123/"
    s3.arquivos[pasta + "manifest.json.out"] = b"{}"
    s3.arquivos[pasta + "pares.jsonl.out"] = "\n".join([
        saida_do_lote("PAR00000001", '{"categoria": "licenca", "motivo": "licença de ouvidoria", "duvida": false}'),
        saida_do_lote("PAR00000002", 'Acho que é {"categoria": "modulo", "motivo": "parte de pacote", "duvida": true}'),
        saida_do_lote("PAR00000003", "não sei dizer"),
        saida_do_lote("PAR00000004", erro="content filtered"),
        saida_do_lote("PAR00000005", '{"categoria": "curso", "motivo": "sem o campo da dúvida"}'),
        saida_do_lote("PAR99999999", '{"categoria": "licenca", "duvida": false}'),
    ]).encode("utf-8")
    lote.situacao = "Completed"
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA.replace(hour=9))
    recolhida = resposta["recolhida"]
    assert recolhida["pares_pedidos"] == 150 and recolhida["respostas_lidas"] == 5
    assert recolhida["sem_linha_na_saida"] == 145 and recolhida["o_modelo_nao_decidiu"] == 2
    assert recolhida["tokens_de_entrada"] == 1500 * 5 and recolhida["custo_medido_em_dolares"] > 0
    gravacao = [p for p in banco.pedidos if p["op"] == "classificacoes.gravar_do_modelo"]
    assert len(gravacao) == 1 and gravacao[0]["versao_do_criterio"] == criterio.VERSAO
    respostas = gravacao[0]["respostas"]
    assert [(r["categoria"], r["duvida"]) for r in respostas] == [
        ("licenca", False), ("modulo", True), (None, True), (None, True), ("curso", True)]
    assert respostas[0]["chave_origem"] == par(0)["chave_origem"] and respostas[0]["termo"] == "ouvidoria digital"
    assert respostas[2]["motivo"].startswith("resposta fora do formato") and "erro do lote" in respostas[3]["motivo"]
    assert set(respostas[0]) == {"fonte", "chave_origem", "produto", "termo", "categoria", "duvida", "motivo"}
    # No mesmo dia do pedido, a rodada grava e não pede outro lote. No dia seguinte ela pede.
    assert resposta["leitura"] == "ja_pediu_hoje" and "trabalho" not in s3.estado()
    amanha = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA.replace(day=15))
    assert amanha["leitura"] == "pediu"


def test_as_respostas_vao_ao_banco_em_pedidos_pequenos_um_depois_do_outro():
    s3, banco, lote, pedido = _com_trabalho_pedido(450)
    pasta = pedido["saida"].removeprefix(f"s3://{BALDE}/") + "abc123/"
    s3.arquivos[pasta + "pares.jsonl.out"] = "\n".join(
        saida_do_lote(f"PAR{n:08d}", '{"categoria": "outro", "motivo": "outro assunto", "duvida": false}')
        for n in range(1, 451)).encode("utf-8")
    lote.situacao = "Completed"
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA.replace(hour=9))
    tamanhos = [len(p["respostas"]) for p in banco.pedidos if p["op"] == "classificacoes.gravar_do_modelo"]
    assert tamanhos == [200, 200, 50] and max(tamanhos) <= leitura.LOTE_DE_GRAVACAO
    assert resposta["recolhida"]["gravadas"] == 450


def test_o_trabalho_que_morreu_nao_grava_nada_e_nao_pede_outro_na_mesma_chamada():
    s3, banco, lote, _ = _com_trabalho_pedido()
    lote.situacao = "Failed"
    resposta = leitura.roda({"op": "roda"}, cfg(), s3, banco, lote, AGORA.replace(day=15))
    assert resposta["leitura"] == "trabalho_nao_acabou" and resposta["trabalho_que_nao_acabou"]["situacao"] == "Failed"
    assert not banco.pedidos and "trabalho" not in s3.estado()
    assert [p["op"] for p in lote.pedidos] == ["pede", "estado"]


def test_o_teste_recolhe_o_trabalho_e_nao_pede_outro():
    s3, banco, lote = S3Falso(), BancoFalso([par(i) for i in range(130)]), LoteFalso()
    pedido = leitura.roda({"op": "roda", "teste": True}, cfg(ligada=False), s3, banco, lote, AGORA)
    pasta = pedido["saida"].removeprefix(f"s3://{BALDE}/") + "abc123/"
    s3.arquivos[pasta + "pares.jsonl.out"] = saida_do_lote(
        "PAR00000001", '{"categoria": "licenca", "motivo": "licença", "duvida": false}').encode("utf-8")
    lote.situacao = "Completed"
    resposta = leitura.roda({"op": "roda", "teste": True}, cfg(ligada=False), s3, banco, lote, AGORA.replace(hour=8))
    assert resposta["leitura"] == "recolheu" and resposta["recolhida"]["gravadas"] == 1
    assert [p["op"] for p in lote.pedidos] == ["pede", "estado"]


# ---------- as peças fora do Python ----------

def test_as_categorias_sao_as_do_criterio_e_o_teto_e_o_do_lote():
    assert leitura.CATEGORIAS == criterio.CATEGORIAS
    fonte = (RAIZ / "carga_mapa" / "leitura_do_modelo.py").read_text(encoding="utf-8")
    assert "TETO_EM_DOLARES =" not in fonte and "lote_modelo.TETO_EM_DOLARES" in fonte


def test_o_terraform_nasce_desligado_e_a_imagem_leva_o_arquivo():
    assert re.search(r'variable "leitura_do_modelo_ligada" \{[^}]*default\s*=\s*false', VARIAVEIS, re.DOTALL)
    assert re.search(r'variable "leitura_do_modelo_pares_por_rodada" \{[^}]*default\s*=\s*0', VARIAVEIS, re.DOTALL)
    assert 'state                        = var.leitura_do_modelo_ligada ? "ENABLED" : "DISABLED"' in TERRAFORM
    assert "CARGA_LEITURA_DO_MODELO_LIGADA = tostring(var.leitura_do_modelo_ligada)" in TERRAFORM
    assert 'command = ["carga_mapa.leitura_do_modelo.handler"]' in TERRAFORM
    assert "permissions_boundary = local.teto_dos_servicos" in TERRAFORM
    # A função chama só a do banco e a do lote, e o relógio pode chamar a função.
    assert "resources = [local.arn_da_funcao_banco, local.arn_da_funcao_do_lote]" in TERRAFORM
    assert "bedrock:" not in TERRAFORM and "iam:PassRole" not in TERRAFORM
    assert "local.arn_da_leitura_do_modelo" in (RAIZ / "carga_mapa" / "terraform" / "laco.tf").read_text(encoding="utf-8")
    docker = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    assert "leitura_do_modelo.py lote_modelo.py" in docker.split("AS fontes")[0]
