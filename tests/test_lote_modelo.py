"""A função do lote do modelo de linguagem (carga_mapa/lote_modelo.py) e as peças dela no Terraform (12/12/2026).

Os testes rodam sem a nuvem, com o S3 e o Bedrock falsos. Eles conferem que a função só pede o trabalho com a entrada
e a saída nas pastas do lote, com 100 linhas ou mais e com o custo máximo abaixo do teto em dólares, que o Bedrock
assume o papel do lote só desta conta e só para trabalho em lote, que a função entrega ao Bedrock só esse papel, e que
o teto dos serviços libera o pedido e a parada do trabalho.
"""
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from carga_mapa import lote_modelo

RAIZ = Path(__file__).resolve().parents[1]
TERRAFORM = (RAIZ / "carga_mapa" / "terraform" / "lote_modelo.tf").read_text(encoding="utf-8")
BALDE = "carga-mapa-111122223333"
CFG = lote_modelo.Config(balde=BALDE, papel="arn:aws:iam::111122223333:role/carga-mapa-lote-modelo-bedrock",
                         perfil="us.anthropic.claude-haiku-4-5-20251001-v1:0")
AGORA = datetime(2026, 12, 12, 19, 30, tzinfo=timezone.utc)
ENTRADA = f"s3://{BALDE}/modelo/entrada/prova/lote.jsonl"
SAIDA = f"s3://{BALDE}/modelo/saida/prova/"
TRABALHO = "arn:aws:bedrock:us-east-1:111122223333:model-invocation-job/abc123"


def linha(i: int, texto: str = "Contratação de sistema de protocolo eletrônico", max_tokens: int = 200) -> str:
    entrada = {"anthropic_version": "bedrock-2023-05-31", "max_tokens": max_tokens,
               "messages": [{"role": "user", "content": texto}]}
    return json.dumps({"recordId": f"c{i:05d}", "modelInput": entrada}, ensure_ascii=False)


def arquivo(n: int, **campos) -> str:
    return "\n".join(linha(i, **campos) for i in range(n)) + "\n"


class S3Falso:
    def __init__(self, texto: str):
        self.texto, self.pedidos = texto, []

    def get_object(self, Bucket, Key):
        self.pedidos.append((Bucket, Key))
        return {"Body": io.BytesIO(self.texto.encode("utf-8"))}


class BedrockFalso:
    def __init__(self):
        self.pedidos = []

    def create_model_invocation_job(self, **pedido):
        self.pedidos.append(("pede", pedido))
        return {"jobArn": TRABALHO}

    def get_model_invocation_job(self, jobIdentifier):
        self.pedidos.append(("estado", jobIdentifier))
        return {"jobArn": jobIdentifier, "status": "InProgress", "submitTime": AGORA,
                "outputDataConfig": {"s3OutputDataConfig": {"s3Uri": SAIDA}}}

    def stop_model_invocation_job(self, jobIdentifier):
        self.pedidos.append(("para", jobIdentifier))
        return {}


def chama(evento: dict, texto: str = "", cfg: lote_modelo.Config = CFG):
    s3, bedrock = S3Falso(texto), BedrockFalso()
    return lote_modelo.executa(evento, cfg, s3, bedrock, AGORA), s3, bedrock


def test_pede_o_trabalho_com_o_perfil_o_papel_e_as_duas_pastas():
    resposta, s3, bedrock = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA}, arquivo(100))
    assert resposta["ok"] is True, resposta
    assert resposta["trabalho"] == TRABALHO and resposta["linhas"] == 100
    assert resposta["nome"] == "passada-20261212-193000" and resposta["teto_em_dolares"] == 2.0
    assert s3.pedidos == [(BALDE, "modelo/entrada/prova/lote.jsonl")]
    [(tipo, pedido)] = bedrock.pedidos
    assert tipo == "pede" and pedido["jobName"] == "passada-20261212-193000"
    assert pedido["modelId"] == CFG.perfil and pedido["roleArn"] == CFG.papel
    assert pedido["inputDataConfig"] == {"s3InputDataConfig": {"s3Uri": ENTRADA, "s3InputFormat": "JSONL"}}
    assert pedido["outputDataConfig"] == {"s3OutputDataConfig": {"s3Uri": SAIDA}}


def test_o_custo_maximo_soma_a_entrada_pelos_caracteres_e_a_saida_pelo_max_tokens():
    # 1 milhão de caracteres são no máximo 500 mil tokens de entrada (US$ 0,275 a US$ 0,55 o milhão), e 100 mil tokens
    # de saída custam US$ 0,275 (a US$ 2,75 o milhão).
    assert lote_modelo.custo_maximo(1_000_000, 100_000) == pytest.approx(0.55)
    assert lote_modelo.custo_maximo(0, 0) == 0


def test_o_lote_de_prova_de_100_contratos_fica_longe_do_teto():
    resposta, _, _ = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA}, arquivo(100, texto="x" * 3_000))
    assert resposta["ok"] is True and resposta["custo_maximo_em_dolares"] < 0.2


def test_menos_de_100_linhas_nao_vira_pedido():
    resposta, _, bedrock = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA}, arquivo(99))
    assert resposta["ok"] is False and "99 linhas" in resposta["erro"] and bedrock.pedidos == []


def test_custo_acima_do_teto_para_antes_do_pedido():
    # 100 linhas de 80 mil caracteres são uns 4 milhões de tokens de entrada no máximo (US$ 2,20), acima do teto de US$ 2
    resposta, _, bedrock = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA}, arquivo(100, texto="x" * 80_000))
    assert resposta["ok"] is False and "teto" in resposta["erro"] and bedrock.pedidos == []


def test_o_teto_proprio_vale_so_para_o_pedido_que_o_traz_e_o_teto_do_codigo_continua_em_2_dolares():
    # O mesmo arquivo de US$ 2,20: sem teto próprio é recusado, e com teto próprio de US$ 4,50 vira pedido.
    caro = arquivo(100, texto="x" * 80_000)
    pedido = {"op": "pede", "entrada": ENTRADA, "saida": SAIDA}
    com_teto, _, bedrock = chama({**pedido, "teto_deste_pedido_em_dolares": 4.5}, caro)
    assert com_teto["ok"] is True and com_teto["teto_em_dolares"] == 4.5 and com_teto["teto_proprio"] is True
    assert 2.0 < com_teto["custo_maximo_em_dolares"] <= 4.5 and len(bedrock.pedidos) == 1
    sem_teto, _, bedrock = chama(pedido, caro)
    assert sem_teto["ok"] is False and "US$ 2.00" in sem_teto["erro"] and bedrock.pedidos == []
    barato, _, _ = chama(pedido, arquivo(100))
    assert barato["teto_em_dolares"] == lote_modelo.TETO_EM_DOLARES == 2.0 and barato["teto_proprio"] is False
    # O teto próprio também barra: o arquivo de US$ 2,20 não passa com teto de US$ 2,10.
    apertado, _, bedrock = chama({**pedido, "teto_deste_pedido_em_dolares": 2.1}, caro)
    assert apertado["ok"] is False and "US$ 2.10" in apertado["erro"] and bedrock.pedidos == []


@pytest.mark.parametrize("valor", [5.01, 100, 0, -1, -0.5, "4.5", None, True, [4.5], float("nan"), float("inf")])
def test_o_teto_proprio_fora_do_limite_duro_ou_que_nao_e_numero_e_recusado_antes_de_ler_a_entrada(valor):
    resposta, s3, bedrock = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA,
                                   "teto_deste_pedido_em_dolares": valor}, arquivo(100))
    assert resposta["ok"] is False and "teto próprio" in resposta["erro"]
    assert s3.pedidos == [] and bedrock.pedidos == []


def test_o_limite_duro_e_de_5_dolares_e_o_teto_proprio_pode_chegar_nele():
    assert lote_modelo.LIMITE_DURO_EM_DOLARES == 5.0 and lote_modelo.TETO_EM_DOLARES == 2.0
    assert lote_modelo.teto_proprio(5) == 5.0 and lote_modelo.teto_proprio(0.01) == 0.01
    resposta, _, _ = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA, "teto_deste_pedido_em_dolares": 5.0},
                           arquivo(100))
    assert resposta["ok"] is True and resposta["teto_em_dolares"] == 5.0


@pytest.mark.parametrize("entrada, saida", [
    ("s3://outro-balde/modelo/entrada/prova/lote.jsonl", SAIDA),
    (f"s3://{BALDE}/bruto/pncp/lote.jsonl", SAIDA),
    (f"s3://{BALDE}/modelo/entrada/prova/lote.json", SAIDA),
    (ENTRADA, f"s3://{BALDE}/estado/"),
    (ENTRADA, f"s3://{BALDE}/modelo/saida/prova"),
    ("modelo/entrada/prova/lote.jsonl", SAIDA),
])
def test_entrada_e_saida_fora_das_pastas_do_lote_sao_recusadas(entrada, saida):
    resposta, s3, bedrock = chama({"op": "pede", "entrada": entrada, "saida": saida}, arquivo(100))
    assert resposta["ok"] is False and s3.pedidos == [] and bedrock.pedidos == []


@pytest.mark.parametrize("texto, trecho", [
    (arquivo(100).replace('"max_tokens": 200, ', ""), "max_tokens"),
    (arquivo(100, max_tokens=5000), "max_tokens"),
    (arquivo(100) + linha(0) + "\n", "repetido"),
    (arquivo(100) + "isto não é json\n", "não é JSON"),
    (arquivo(100) + json.dumps({"recordId": "sem-mensagem", "modelInput": {"max_tokens": 10}}) + "\n", "mensagens"),
])
def test_linha_fora_do_formato_do_lote_e_recusada(texto, trecho):
    resposta, _, bedrock = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA}, texto)
    assert resposta["ok"] is False and trecho in resposta["erro"] and bedrock.pedidos == []


def test_nome_que_o_bedrock_nao_aceita_e_recusado_antes_de_ler_a_entrada():
    resposta, s3, _ = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA, "nome": "prova do lote"}, arquivo(100))
    assert resposta["ok"] is False and s3.pedidos == []


def test_estado_e_para_usam_o_arn_do_trabalho():
    resposta, _, bedrock = chama({"op": "estado", "trabalho": TRABALHO})
    assert resposta == {"ok": True, "op": "estado", "trabalho": TRABALHO, "situacao": "InProgress", "mensagem": "",
                        "pedido_em": AGORA.isoformat(), "fim": "", "saida": SAIDA}
    resposta, _, bedrock = chama({"op": "para", "trabalho": TRABALHO})
    assert resposta["ok"] is True and bedrock.pedidos == [("para", TRABALHO)]
    resposta, _, bedrock = chama({"op": "para", "trabalho": "abc123"})
    assert resposta["ok"] is False and bedrock.pedidos == []


def test_sem_o_ambiente_ou_com_operacao_desconhecida_nada_e_pedido():
    vazio = lote_modelo.Config(balde="", papel="", perfil="")
    resposta, _, bedrock = chama({"op": "pede", "entrada": ENTRADA, "saida": SAIDA}, arquivo(100), cfg=vazio)
    assert resposta["ok"] is False and "CARGA_PAPEL_DO_LOTE" in resposta["erro"] and bedrock.pedidos == []
    resposta, _, bedrock = chama({"op": "classifica"})
    assert resposta["ok"] is False and "pede, estado, para" in resposta["erro"] and bedrock.pedidos == []
    assert lote_modelo.config_do_ambiente({"CARGA_BALDE": BALDE, "CARGA_PAPEL_DO_LOTE": CFG.papel,
                                           "CARGA_PERFIL_DO_LOTE": CFG.perfil}) == CFG


# ---------- o Terraform e o teto ----------

def bloco(inicio: str) -> str:
    """O trecho do Terraform do começo dado até a primeira chave que fecha na coluna zero."""
    comeco = TERRAFORM.index(inicio)
    return TERRAFORM[comeco:TERRAFORM.index("\n}\n", comeco)]


def declaracao(sid: str) -> str:
    """O statement do Terraform com o sid dado, até o statement seguinte ou o fim do documento."""
    comeco = TERRAFORM.index(f'sid       = "{sid}"')
    fim = min(i for i in (TERRAFORM.find("statement {", comeco), TERRAFORM.find("\n}\n", comeco)) if i > 0)
    return TERRAFORM[comeco:fim]


def test_o_bedrock_assume_o_papel_do_lote_so_desta_conta_e_so_para_trabalho_em_lote():
    confianca = bloco('data "aws_iam_policy_document" "lote_modelo_bedrock_assume"')
    assert 'identifiers = ["bedrock.amazonaws.com"]' in confianca
    assert '"aws:SourceAccount"' in confianca and "values   = [local.conta]" in confianca
    assert '"aws:SourceArn"' in confianca and "values   = [local.arn_trabalhos_lote]" in confianca
    assert ':model-invocation-job/*"' in TERRAFORM


def test_o_papel_do_bedrock_so_le_a_entrada_grava_a_saida_e_chama_o_modelo_do_lote():
    politica = bloco('data "aws_iam_policy_document" "lote_modelo_bedrock" {')
    acoes = sorted(set(re.findall(r'"([a-z0-9-]+:[A-Za-z*]+)"', politica)))
    assert acoes == ["bedrock:InvokeModel", "s3:GetObject", "s3:ListBucket", "s3:PutObject"]
    assert "resources = [local.arn_entrada_do_lote]" in declaracao("LeAEntrada")
    assert "resources = [local.arn_saida_do_lote]" in declaracao("GravaASaida")
    assert "resources = [local.arn_perfil_do_lote, local.arn_modelo_do_lote]" in declaracao("ChamaOModelo")


def test_a_funcao_entrega_ao_bedrock_so_o_papel_do_lote():
    entrega = declaracao("EntregaOPapelDoLote")
    assert 'actions   = ["iam:PassRole"]' in entrega
    assert "resources = [aws_iam_role.lote_modelo_bedrock.arn]" in entrega
    assert '"iam:PassedToService"' in entrega and 'values   = ["bedrock.amazonaws.com"]' in entrega


def test_a_funcao_pede_o_lote_so_com_o_modelo_do_lote_e_fica_fora_da_vpc():
    assert "resources = [local.arn_perfil_do_lote, local.arn_modelo_do_lote, local.arn_trabalhos_lote]" in declaracao(
        "PedeOLote")
    funcao = bloco('resource "aws_lambda_function" "lote_modelo"')
    assert 'command = ["carga_mapa.lote_modelo.handler"]' in funcao and "vpc_config" not in funcao
    assert "CARGA_PAPEL_DO_LOTE  = aws_iam_role.lote_modelo_bedrock.arn" in funcao
    assert "CARGA_PERFIL_DO_LOTE = local.perfil_do_lote" in funcao
    assert re.search(r'default\s*=\s*"anthropic\.claude-haiku-4-5-20251001-v1:0"', TERRAFORM)


def test_o_teto_dos_servicos_libera_o_pedido_e_a_parada_do_lote():
    texto = (RAIZ / "infra" / "github" / "tetos" / "servicos.json.tftpl").read_text(encoding="utf-8")
    teto = json.loads(texto.replace("${conta}", "111122223333"))
    liberadas = {acao for bloco_teto in teto["Statement"] if bloco_teto["Effect"] == "Allow"
                 for acao in bloco_teto["Action"]}
    assert {"bedrock:CreateModelInvocationJob", "bedrock:StopModelInvocationJob"} <= liberadas


def test_a_imagem_do_laco_leva_o_programa_do_lote():
    dockerfile = (RAIZ / "carga_mapa" / "Dockerfile").read_text(encoding="utf-8")
    copia = next(linha for linha in dockerfile.splitlines() if linha.startswith("COPY") and "LAMBDA_TASK_ROOT" in linha)
    assert "lote_modelo.py" in copia.split()
