"""A política que deixa o perfil agentes chamar o modelo de linguagem continua estreita.

Entrada: o texto de infra/github/agentes.tf.
O que acontece: o teste lê o bloco da política agentes-modelo-de-linguagem e a variável dos modelos.
Saída: reprova a política que chame qualquer modelo (recurso "*" ou ação com curinga na chamada), a parte da lista que
ganhe ação que não seja leitura, o modelo escrito com curinga na variável, a assinatura do modelo na loja da AWS
(AWS Marketplace) que não esteja presa ao pedido feito pelo Bedrock, e o pedido de aumento de cota (Service Quotas)
que não esteja preso ao serviço bedrock.
"""
import re
from pathlib import Path

TEXTO = (Path(__file__).resolve().parents[1] / "infra" / "github" / "agentes.tf").read_text(encoding="utf-8")


def _depois_de(marca: str) -> str:
    assert marca in TEXTO, f"o agentes.tf não tem mais {marca}"
    return TEXTO.split(marca, 1)[1]


def _declaracoes() -> dict[str, str]:
    """Cada declaração da política, pelo nome dela (o Sid)."""
    bloco = _depois_de('resource "aws_iam_policy" "agentes_modelo_de_linguagem"').split("\n}\n", 1)[0]
    pedacos = re.split(r'Sid\s*=\s*"', bloco)[1:]
    return {pedaco.split('"', 1)[0]: pedaco for pedaco in pedacos}


def test_a_politica_e_gerenciada_e_nao_em_linha():
    """A soma das políticas em linha de um usuário tem teto de 2.048 caracteres, e a da leitura da carga ocupa 1.595."""
    assert 'resource "aws_iam_user_policy" "agentes_modelo_de_linguagem"' not in TEXTO
    anexo = _depois_de('resource "aws_iam_user_policy_attachment" "agentes_modelo_de_linguagem"')
    assert "aws_iam_policy.agentes_modelo_de_linguagem.arn" in anexo


def test_a_politica_tem_as_seis_declaracoes():
    assert set(_declaracoes()) == {"ListaDosModelos", "ChamadaPeloPerfilDeInferencia", "ChamadaNoModeloSoPeloPerfil",
                                   "AssinaturaDoModeloSoPeloBedrock", "CotaDoBedrockLerEPedir",
                                   "CotaDeQualquerServicoSoLer"}


def test_a_cota_so_e_pedida_para_o_bedrock_e_o_resto_so_le():
    """O pedido de aumento de cota fica preso ao serviço bedrock (chave servicequotas:service), e as leituras que não
    aceitam essa chave ficam numa declaração só de leitura, sem condição."""
    declaracoes = _declaracoes()
    texto = declaracoes["CotaDoBedrockLerEPedir"]
    acoes = re.search(r"Action\s*=\s*\[([^\]]*)\]", texto).group(1)
    assert set(re.findall(r'"([^"]+)"', acoes)) == {"servicequotas:GetServiceQuota",
                                                    "servicequotas:ListRequestedServiceQuotaChangeHistoryByQuota",
                                                    "servicequotas:RequestServiceQuotaIncrease"}
    assert re.search(r'Condition\s*=\s*\{\s*StringEquals\s*=\s*\{\s*"servicequotas:service"\s*=\s*"bedrock"\s*\}\s*\}', texto)
    leitura = declaracoes["CotaDeQualquerServicoSoLer"]
    acoes = re.search(r"Action\s*=\s*\[([^\]]*)\]", leitura).group(1)
    nomes = re.findall(r'"([^"]+)"', acoes)
    assert len(nomes) == 6
    assert all(re.fullmatch(r"servicequotas:(List|Get)[A-Za-z]+", nome) for nome in nomes)
    assert "Condition" not in leitura
    pedem_aumento = [nome for nome, texto in declaracoes.items() if "RequestServiceQuotaIncrease" in texto]
    assert pedem_aumento == ["CotaDoBedrockLerEPedir"]


def test_a_assinatura_do_modelo_so_passa_pelo_bedrock():
    """As ações da loja da AWS só valem quando o pedido chega à loja pelo Bedrock (a primeira chamada a um modelo)."""
    texto = _declaracoes()["AssinaturaDoModeloSoPeloBedrock"]
    acoes = re.search(r"Action\s*=\s*\[([^\]]*)\]", texto).group(1)
    assert set(re.findall(r'"([^"]+)"', acoes)) == {"aws-marketplace:Subscribe", "aws-marketplace:ViewSubscriptions",
                                                    "aws-marketplace:Unsubscribe"}
    assert re.search(r'Condition\s*=\s*\{\s*StringEquals\s*=\s*\{\s*"aws:CalledViaLast"\s*=\s*"bedrock\.amazonaws\.com"\s*\}\s*\}',
                     texto)


def test_a_chamada_so_alcanca_modelo_nomeado():
    declaracoes = _declaracoes()
    for nome in ("ChamadaPeloPerfilDeInferencia", "ChamadaNoModeloSoPeloPerfil"):
        texto = declaracoes[nome]
        acoes = re.search(r"Action\s*=\s*\[([^\]]*)\]", texto).group(1)
        assert re.findall(r'"([^"]+)"', acoes) == ["bedrock:InvokeModel"]
        assert re.search(r"Resource\s*=\s*local\.(perfis_de_inferencia|modelos_base)\b", texto)
    assert "bedrock:InferenceProfileArn" in declaracoes["ChamadaNoModeloSoPeloPerfil"]


def test_a_parte_da_lista_so_le():
    acoes = re.search(r"Action\s*=\s*\[([^\]]*)\]", _declaracoes()["ListaDosModelos"]).group(1)
    nomes = re.findall(r'"([^"]+)"', acoes)
    assert nomes
    assert all(re.fullmatch(r"bedrock:(List|Get)[A-Za-z]+", nome) for nome in nomes)


def test_nenhuma_acao_do_bloco_tem_curinga():
    for texto in _declaracoes().values():
        acoes = re.search(r"Action\s*=\s*\[([^\]]*)\]", texto).group(1)
        assert "*" not in acoes


def test_os_modelos_da_variavel_vem_escritos_por_inteiro():
    variavel = _depois_de('variable "modelos_do_agente"').split("\n}\n", 1)[0]
    modelos = re.findall(r'"(anthropic\.[^"]+)"', variavel)
    assert modelos
    assert all("*" not in modelo for modelo in modelos)
