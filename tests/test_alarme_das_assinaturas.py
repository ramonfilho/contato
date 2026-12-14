"""O alarme da leitura das assinaturas do Portal (14/12/2026, carga_mapa/terraform/assinaturas_alarme.tf).

A tarefa fecha com sucesso quando o Portal recusa ou quando sobra janela, e quem avisa é um alarme sobre a linha de
resumo do job. Estes testes aplicam os dois padrões do Terraform à linha no formato que o job escreve, e os testes do
job (tests/test_carga_pncp_assinatura.py) aplicam os mesmos padrões à linha que ele escreveu de verdade."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from contato.jobs import carga_pncp_assinatura

RAIZ = Path(__file__).resolve().parent.parent
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
ARQUIVO = TERRAFORM / "assinaturas_alarme.tf"
# O que o CloudWatch Logs aceita numa expressão regular de filtro: letra, número, os símbolos : _ # = @ / ; , - e os
# operadores ^ $ ? [ ] { } | \ * + e o ponto. Parênteses, aspas e espaço ficam fora.
ACEITO_PELO_CLOUDWATCH = re.compile(r"[A-Za-z0-9:_#=@/;,\-^$?\[\]{}|\\*+.]+")


def texto() -> str:
    return ARQUIVO.read_text(encoding="utf-8")


def expressao(nome: str) -> str:
    """A expressão do filtro como o CloudWatch a recebe: sem os sinais de porcentagem e sem a barra dobrada do HCL."""
    bruto = re.search(rf'{nome}\s*=\s*"(.+)"', texto()).group(1)
    assert bruto.startswith("%") and bruto.endswith("%") and bruto.count("%") == 2
    return bruto[1:-1].replace("\\\\", "\\")


def com_sobra(linha: str) -> bool:
    return re.search(expressao("padrao_assinaturas_com_sobra"), linha) is not None


def sem_sobra(linha: str) -> bool:
    return re.search(expressao("padrao_assinaturas_sem_sobra"), linha) is not None


def linha_de_resumo(saida: str) -> str:
    """A linha de resumo que o job da venda escreveu, a mesma que vai para o grupo de log das fontes."""
    linhas = [linha for linha in saida.splitlines() if linha.startswith(f"[{carga_pncp_assinatura.NOME}] venda")]
    assert len(linhas) == 1
    return linhas[0]


def _linha(**campos) -> str:
    resumo = {"compras_lidas": 5086, "erros_de_rede": {}, "janelas_para_a_proxima": 0, "janelas_partidas": 3,
              "janelas_pendentes_da_rodada_anterior": 0, "parou_no_teto": False, "portal_recusou": False,
              "prefeituras_para_a_proxima": 0, "recusas": 0, **campos}
    return (f"[{carga_pncp_assinatura.NOME}] venda 2026-10-31..2026-12-14: "
            f"{json.dumps(resumo, ensure_ascii=False, sort_keys=True)}")


def _bloco(tipo: str, nome: str) -> str:
    return re.search(rf'resource "{tipo}" "{nome}" \{{(.+?)\n\}}', texto(), re.DOTALL).group(1)


@pytest.mark.parametrize("campos", [
    {"janelas_para_a_proxima": 16, "portal_recusou": True, "recusas": 1},  # a carga das 13:33 de 14/12/2026
    {"janelas_para_a_proxima": 6, "parou_no_teto": True},                  # o teto de tempo, sem recusa
    {"janelas_para_a_proxima": 10},                                        # número que termina em zero
    {"janelas_para_a_proxima": 1, "janelas_pendentes_da_rodada_anterior": 0},
    {"portal_recusou": True, "recusas": 1},                                # a recusa no edital, sem janela pendente
])
def test_a_rodada_com_janela_pendente_ou_com_recusa_grava_o_ponto_1_e_so_ele(campos):
    linha = _linha(**campos)
    assert com_sobra(linha) and not sem_sobra(linha)


@pytest.mark.parametrize("campos", [
    {},
    {"janelas_pendentes_da_rodada_anterior": 16},  # a rodada que leu o que a anterior deixou e não deixou nada
    {"prefeituras_para_a_proxima": 40},            # prefeitura pendente sem janela pendente não liga este alarme
    {"janelas_partidas": 43, "compras_lidas": 0},
])
def test_a_rodada_sem_sobra_grava_o_ponto_0_e_so_ele(campos):
    linha = _linha(**campos)
    assert sem_sobra(linha) and not com_sobra(linha)


@pytest.mark.parametrize("linha", [
    f"[{carga_pncp_assinatura.NOME}] partido: pulada (quem assina edital é agente público, e o partido não carrega agente público)",
    '[carga_fontes] venda sapl: {"janelas_para_a_proxima": 3, "portal_recusou": true}',
    '{"varredura": {"fonte": "sapl", "comandos": 54, "falhas": []}}',
    "janela 2026-12-13..2026-12-13 da modalidade 6 perdida",
])
def test_linha_que_nao_e_o_resumo_do_job_nao_grava_ponto_nenhum(linha):
    assert not com_sobra(linha) and not sem_sobra(linha)


def test_os_dois_padroes_so_usam_o_que_a_expressao_regular_do_cloudwatch_aceita():
    for nome in ("padrao_assinaturas_com_sobra", "padrao_assinaturas_sem_sobra"):
        corpo = expressao(nome)
        assert ACEITO_PELO_CLOUDWATCH.fullmatch(corpo), nome
        assert len(corpo) + 2 <= 1024, nome  # o teto do padrão de um filtro
    # um grupo de log aceita até 5 filtros com expressão regular
    filtros = sum(arquivo.read_text(encoding="utf-8").count('resource "aws_cloudwatch_log_metric_filter"')
                  for arquivo in TERRAFORM.glob("*.tf"))
    assert filtros == 2


def test_os_dois_filtros_leem_o_grupo_das_fontes_e_gravam_1_e_0_na_mesma_metrica():
    sobra = _bloco("aws_cloudwatch_log_metric_filter", "assinaturas_com_sobra")
    limpa = _bloco("aws_cloudwatch_log_metric_filter", "assinaturas_sem_sobra")
    for bloco, padrao, valor in ((sobra, "padrao_assinaturas_com_sobra", "1"), (limpa, "padrao_assinaturas_sem_sobra", "0")):
        assert re.search(r"log_group_name\s*=\s*aws_cloudwatch_log_group\.fontes\.name", bloco)
        assert re.search(rf"pattern\s*=\s*local\.{padrao}\b", bloco)
        assert re.search(r"name\s*=\s*local\.metrica_das_assinaturas\b", bloco)
        assert re.search(r"namespace\s*=\s*local\.espaco_da_metrica_assinaturas\b", bloco)
        assert re.search(rf'value\s*=\s*"{valor}"', bloco)
        assert "default_value" not in bloco  # sem rodada não há ponto, e o alarme fica como estava


def test_o_alarme_liga_no_ponto_1_fica_como_esta_sem_ponto_novo_e_manda_e_mail():
    alarme = _bloco("aws_cloudwatch_metric_alarm", "assinaturas_com_janela_pendente")
    for campo, valor in (("statistic", '"Maximum"'), ("period", "300"), ("evaluation_periods", "1"), ("threshold", "1"),
                         ("comparison_operator", '"GreaterThanOrEqualToThreshold"'), ("treat_missing_data", '"ignore"'),
                         ("metric_name", "local.metrica_das_assinaturas"),
                         ("namespace", "local.espaco_da_metrica_assinaturas"),
                         ("alarm_name", "local.nome_alarme_das_assinaturas")):
        assert re.search(rf"\b{campo}\s*=\s*{re.escape(valor)}\n", alarme), campo
    assert re.search(r"alarm_actions\s*=\s*\[aws_sns_topic\.alerta\.arn\]", alarme)
    # o nome começa pelo prefixo, que é o que a política do tópico e a permissão do papel da publicação aceitam
    assert re.search(r'nome_alarme_das_assinaturas\s*=\s*"\$\{var\.prefixo\}-assinaturas-com-janela-pendente"', texto())
    # nenhum destino novo: o arquivo não cria tópico nem inscrição
    assert "aws_sns_topic_subscription" not in texto() and 'resource "aws_sns_topic"' not in texto()


def test_o_papel_da_publicacao_cria_filtro_de_metrica_nos_grupos_do_projeto_e_nao_apaga():
    papel = (RAIZ / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    grupos = re.search(r'Sid\s*=\s*"GruposDeLog".+?Resource\s*=\s*"([^"]+)"', papel, re.DOTALL)
    assert '"logs:PutMetricFilter"' in grupos.group(0)
    # apagar o filtro fica fora do papel, como as outras ações que apagam (tests/test_trava_destruicao.py)
    assert "DeleteMetricFilter" not in papel
    assert grupos.group(1) == "arn:aws:logs:${local.rc}:log-group:*${var.prefixo}*"
    # o grupo das fontes cabe nesse padrão: /ecs/<prefixo>-fontes
    fontes = (TERRAFORM / "fontes.tf").read_text(encoding="utf-8")
    assert re.search(r'resource "aws_cloudwatch_log_group" "fontes" \{\s*name\s*=\s*"/ecs/\$\{local\.nome_fontes\}"', fontes)
