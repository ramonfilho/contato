"""Os alarmes dos programas agendados de leitura: todo alarme manda e-mail e todo leitor tem alarme (10/12/2026)."""
from __future__ import annotations

import re
from pathlib import Path

TERRAFORM = Path(__file__).resolve().parent.parent / "carga_mapa" / "terraform"
LEITORES_AGENDADOS = {"laco", "reserva", "historico", "outras_modalidades", "prorrogacao"}


def alarmes() -> dict[str, str]:
    achados: dict[str, str] = {}
    for arquivo in sorted(TERRAFORM.glob("*.tf")):
        texto = arquivo.read_text(encoding="utf-8")
        for nome, corpo in re.findall(r'resource "aws_cloudwatch_metric_alarm" "(\w+)" \{(.+?)\n\}', texto, re.DOTALL):
            achados[nome] = corpo
    return achados


def numero(corpo: str, campo: str) -> int:
    return int(re.search(rf"\b{campo}\s*=\s*(\d+)", corpo).group(1))


def test_todo_alarme_manda_e_mail_pelo_topico_do_alerta():
    achados = alarmes()
    assert len(achados) >= 5
    for nome, corpo in achados.items():
        assert re.search(r"alarm_actions\s*=\s*\[aws_sns_topic\.alerta\.arn\]", corpo), f"o alarme {nome} não avisa ninguém"


def test_todo_programa_agendado_de_leitura_tem_alarme_sobre_os_erros_da_funcao():
    vigiadas = set()
    for corpo in alarmes().values():
        funcao = re.search(r"FunctionName\s*=\s*aws_lambda_function\.(\w+)", corpo)
        if funcao and 'metric_name         = "Errors"' in corpo:
            vigiadas.add(funcao.group(1))
    assert LEITORES_AGENDADOS <= vigiadas


def test_os_dois_alarmes_novos_toleram_a_queda_isolada_do_portal():
    achados = alarmes()
    historico, reserva = achados["historico_com_erro"], achados["reserva_com_erro"]
    # histórico: 3 das 4 rodadas da hora com erro, em 2 horas seguidas. Uma queda de 41 minutos não chega a isso.
    assert [numero(historico, campo) for campo in ("period", "threshold", "evaluation_periods", "datapoints_to_alarm")] == [
        3600, 3, 2, 2]
    # reserva: 2 chamadas com erro na hora, em 2 das últimas 6 horas
    assert [numero(reserva, campo) for campo in ("period", "threshold", "evaluation_periods", "datapoints_to_alarm")] == [
        3600, 2, 6, 2]
    for corpo in (historico, reserva):
        assert 'treat_missing_data  = "notBreaching"' in corpo and "local.com_laco ? 1 : 0" in corpo


def test_o_alarme_do_laco_so_liga_com_duas_horas_seguidas_de_erro():
    """15/12/2026 (registro, entrada 1041): o alarme do laço de 15 minutos ligava com 3 rodadas com erro em 1 hora, e a
    queda do Portal de madrugada mandou 1 e-mail em 14/12 às 04:39 e outro em 15/12 às 04:40. Agora ele pede 3 rodadas
    com erro ou mais em cada uma de 2 horas seguidas, a mesma conta do alarme do robô de histórico."""
    achados = alarmes()
    laco = achados["laco_com_erro"]
    assert [numero(laco, campo) for campo in ("period", "threshold", "evaluation_periods", "datapoints_to_alarm")] == [
        3600, 3, 2, 2]
    assert 'statistic           = "Sum"' in laco and 'comparison_operator = "GreaterThanOrEqualToThreshold"' in laco
    assert 'treat_missing_data  = "notBreaching"' in laco and "local.com_laco ? 1 : 0" in laco
    assert "FunctionName = aws_lambda_function.laco[0].function_name" in laco
    assert "ok_actions" not in laco  # continua sem e-mail na volta ao normal
    # a reserva, do mesmo arquivo, não mudou nesta entrada
    assert [numero(achados["reserva_com_erro"], campo) for campo in ("threshold", "evaluation_periods")] == [2, 6]


def test_o_topico_do_alerta_aceita_a_publicacao_dos_alarmes_desta_conta():
    tf = (TERRAFORM / "alerta.tf").read_text(encoding="utf-8")
    politica = re.search(r'data "aws_iam_policy_document" "alerta" \{(.+?)\n\}', tf, re.DOTALL).group(1)
    assert 'identifiers = ["cloudwatch.amazonaws.com"]' in politica
    assert "alarm:${var.prefixo}-*" in politica and "${local.conta}" in politica
    assert 'identifiers = ["events.amazonaws.com"]' in politica  # as regras continuam publicando


def test_a_publicacao_monta_a_imagem_das_fontes_prova_que_ela_sobe_e_confere_a_tarefa():
    workflow = (TERRAFORM.parent.parent / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    monta = workflow.index("--target fontes --build-context contato=.")
    prova = workflow.index("import carga_mapa.fontes, contato.jobs.carga_fontes")
    plano = workflow.index("terraform plan -input=false")
    aplica = workflow.index("terraform apply -input=false")
    confere = workflow.index("não aponta para a imagem das fontes desta etiqueta")
    assert monta < prova < plano < aplica < confere  # a imagem que não sobe não chega à definição de tarefa
    assert 'imagem_fontes=${registro}/${PREFIXO}-fontes:${etiqueta_fontes}' in workflow  # a etiqueta sai do conteúdo
    # a máquina do trabalho é arm64, como a tarefa, e nada é emulado (13/12/2026)
    assert "runs-on: ubuntu-24.04-arm" in workflow and "tonistiigi/binfmt" not in workflow


def test_os_tres_alarmes_do_banco_olham_o_rds_e_tem_os_limites_das_metricas_de_12_12():
    achados = alarmes()
    esperado = {
        "banco_cpu_alta": ("CPUUtilization", 300, 25, 4, 3),
        "banco_conexoes_altas": ("DatabaseConnections", 300, 12, 3, 2),
        "banco_credito_de_cpu_baixo": ("CPUCreditBalance", 300, 100, 1, None),
    }
    for nome, (metrica, periodo, limite, janela, pontos) in esperado.items():
        corpo = achados[nome]
        assert f'metric_name         = "{metrica}"' in corpo and 'namespace           = "AWS/RDS"' in corpo
        assert [numero(corpo, "period"), numero(corpo, "threshold"), numero(corpo, "evaluation_periods")] == [
            periodo, limite, janela]
        assert pontos is None or numero(corpo, "datapoints_to_alarm") == pontos
        assert "DBInstanceIdentifier = var.banco_rds" in corpo
        assert "ok_actions          = [aws_sns_topic.alerta.arn]" in corpo


def test_o_alarme_de_memoria_do_banco_toca_abaixo_de_50_mb_por_10_minutos():
    """13/12/2026: 50 MB livres por 10 minutos. O banco tem 1 GB e reiniciou em 12/12/2026 com 58 MB livres."""
    achados = alarmes()
    corpo = achados["banco_memoria_baixa"]
    assert 'metric_name         = "FreeableMemory"' in corpo and 'namespace           = "AWS/RDS"' in corpo
    assert numero(corpo, "threshold") == 50 * 1024 * 1024  # a métrica vem em bytes
    assert numero(corpo, "period") * numero(corpo, "evaluation_periods") == 600  # 10 minutos
    assert numero(corpo, "datapoints_to_alarm") == numero(corpo, "evaluation_periods") == 2
    assert 'comparison_operator = "LessThanThreshold"' in corpo
    assert 'statistic           = "Maximum"' in corpo  # os 10 minutos inteiros abaixo do limite
    assert "DBInstanceIdentifier = var.banco_rds" in corpo
    assert "ok_actions          = [aws_sns_topic.alerta.arn]" in corpo
    # A faixa gratuita do CloudWatch cobre 10 alarmes, e até 13/12/2026 a pasta tinha exatamente 10. Nesse dia entrou
    # o bloco funcao_com_erro, que cria 4 alarmes de uma vez (lote do modelo, migração, banco da venda e porta): são
    # 14 alarmes, 4 acima da faixa gratuita, a US$ 0,10 por alarme por mês. Alarme novo além destes muda esta conta. Em 21/12/2026 entrou o da cópia noturna das compras (15 alarmes, 5 acima da faixa gratuita).
    # Em 22/12/2026 (Decisão 80, registro 1179) entraram os das quatro funções do piloto que um relógio chama e o do
    # leitor lento: 20 alarmes, 10 acima da faixa gratuita, cerca de US$ 1,00 por mês. Com o do modelo da busca por sentido (Decisão 118) são 21.
    assert len(achados) == 12 and "for_each            = local.funcoes_com_alarme_de_erro" in achados["funcao_com_erro"]
    funcoes = re.search(r"funcoes_com_alarme_de_erro = \{(.+?)\n  \}", (TERRAFORM / "alerta.tf").read_text(encoding="utf-8"),
                        re.DOTALL).group(1)
    assert len(achados) - 1 + funcoes.count("funcao = ") == 21


def test_todo_relogio_chama_programa_que_tem_alarme():
    """22/12/2026 (Decisão 80 do chat do Escritório, registro 1179): a cópia noturna falhou nas noites de 18 a 21/12
    sem avisar ninguém, porque não tinha alarme. Todo relógio (aws_scheduler_schedule) que chama uma função da pasta
    precisa de um alarme sobre os erros dela, ao lado da função ou no bloco funcao_com_erro de alerta.tf. O relógio que
    sobe contêiner no cluster da carga fica coberto pela regra tarefa_parou_com_erro, e o relógio que chama a função do
    banco da venda pelo ARN fica coberto pela entrada banco do mesmo bloco."""
    textos = {a.name: a.read_text(encoding="utf-8") for a in sorted(TERRAFORM.glob("*.tf"))}
    tudo = "\n".join(textos.values())
    # nome de cada função da pasta: recurso -> local.nome_...
    nome_da_funcao = {}
    for recurso, corpo in re.findall(r'resource "aws_lambda_function" "(\w+)" \{(.+?)\n\}', tudo, re.DOTALL):
        nome = re.search(r"function_name\s*=\s*(local\.\w+)", corpo)
        if nome:
            nome_da_funcao[recurso] = nome.group(1)
    # funções com alarme de erro
    vigiadas = set()
    for corpo in alarmes().values():
        if 'metric_name         = "Errors"' in corpo:
            vigiadas.update(re.findall(r"FunctionName\s*=\s*aws_lambda_function\.(\w+)", corpo))
    bloco = re.search(r"funcoes_com_alarme_de_erro = \{(.+?)\n  \}", textos["alerta.tf"], re.DOTALL).group(1)
    nomes_no_bloco = set(re.findall(r"funcao = (local\.\w+|var\.\w+)", bloco))
    vigiadas.update(r for r, n in nome_da_funcao.items() if n in nomes_no_bloco)
    # o que cada relógio chama
    toques = re.search(r"toques_compras = \{(.+?)\n  \}", textos["compras_toque.tf"], re.DOTALL).group(1)
    chamadas, contenedores, pelo_arn = set(), 0, 0
    for nome, corpo in re.findall(r'resource "aws_scheduler_schedule" "(\w+)" \{(.+?)\n\}', tudo, re.DOTALL):
        alvo = re.search(r"target \{\s*arn\s*=\s*(\S+)", corpo).group(1)
        if alvo.startswith("aws_lambda_function."):
            chamadas.add(alvo.split(".")[1].split("[")[0])
        elif alvo == "each.value.funcao":
            chamadas.update(re.findall(r"aws_lambda_function\.(\w+)\.arn", toques))
        elif alvo == "aws_ecs_cluster.carga.arn":
            contenedores += 1
        elif alvo == "local.arn_da_funcao_banco":
            pelo_arn += 1
        else:
            raise AssertionError(f"o relógio {nome} chama {alvo}, que este teste ainda não sabe conferir")
    sem_alarme = sorted(chamadas - vigiadas)
    assert not sem_alarme, f"relógio chamando função sem alarme: {sem_alarme}"
    assert {"compras_catalogo", "compras_leitor", "compras_tela", "compras_banco", "leitor_lento",
            "compras_copia"} <= chamadas  # o teste enxerga os relógios do piloto
    regra = re.search(r'resource "aws_cloudwatch_event_rule" "tarefa_parou_com_erro" \{(.+?)\n\}', textos["alerta.tf"],
                      re.DOTALL).group(1)
    assert contenedores >= 1 and "clusterArn = [aws_ecs_cluster.carga.arn]" in regra
    assert pelo_arn >= 1 and "banco       = { funcao = var.funcao_banco" in bloco


def test_todo_alarme_que_liga_com_um_erro_so_olha_janelas_de_5_minutos():
    """Decisão 95 (22/12/2026): o alarme que liga com 1 erro numa janela só (threshold 1, evaluation_periods 1) olha
    janelas de 5 minutos. Com a janela de 1 hora, a métrica Errors, que só existe na hora em que houve chamada, deixava
    o último ponto valendo por umas 3 horas: o alarme do catálogo ligou pelo erro das 13:09 e só voltou ao normal
    sozinho às 16:11, e nesse tempo uma falha nova não mandava e-mail. Os alarmes que pedem 2 pontos (laço, reserva,
    histórico, leitor lento e outras modalidades) continuam com 1 hora."""
    achados = alarmes()
    de_um_erro = {nome: corpo for nome, corpo in achados.items()
                  if 'metric_name         = "Errors"' in corpo and numero(corpo, "threshold") == 1
                  and numero(corpo, "evaluation_periods") == 1}
    assert {"funcao_com_erro", "prorrogacao_com_erro", "leitura_do_modelo_com_erro"} <= set(de_um_erro)
    for nome, corpo in de_um_erro.items():
        assert numero(corpo, "period") == 300, f"o alarme {nome} prende o disparo por horas depois de um erro só"
        assert 'treat_missing_data  = "notBreaching"' in corpo and 'statistic           = "Sum"' in corpo
    for nome in ("laco_com_erro", "reserva_com_erro", "historico_com_erro", "leitor_lento_com_erro",
                 "outras_modalidades_com_erro"):
        assert numero(achados[nome], "period") == 3600 and numero(achados[nome], "datapoints_to_alarm") == 2


def test_os_agentes_so_forcam_o_estado_dos_alarmes_do_projeto():
    """Decisão 94 (22/12/2026): o perfil agentes põe um alarme em ALARM e de volta em OK para provar o e-mail, e nada mais."""
    tf = (TERRAFORM.parent.parent / "infra" / "github" / "agentes.tf").read_text(encoding="utf-8")
    politica = re.search(r'resource "aws_iam_policy" "agentes_prova_de_alarme" \{(.+?)\n\}\n', tf, re.DOTALL).group(1)
    assert re.findall(r'Action\s*=\s*(\[[^\]]*\])', politica) == ['["cloudwatch:SetAlarmState"]']
    assert re.findall(r'Resource\s*=\s*"([^"]+)"', politica) == ["arn:aws:cloudwatch:${local.rc}:alarm:${var.prefixo}-*"]
    assert 'policy_arn = aws_iam_policy.agentes_prova_de_alarme.arn' in tf
    codigo = "\n".join(l for l in tf.splitlines() if not l.lstrip().startswith("#"))
    assert codigo.count("SetAlarmState") == 1  # nenhuma outra política do usuário dá a ação
