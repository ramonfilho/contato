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
        "banco_conexoes_altas": ("DatabaseConnections", 300, 9, 3, 2),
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


def test_o_alarme_de_memoria_do_banco_toca_abaixo_de_65_mb_por_5_minutos():
    """24/12/2026: 65 MB livres por 5 minutos. Com os 50 MB por 10 minutos de 13/12 ele não teria ligado na queda de 12/12."""
    achados = alarmes()
    corpo = achados["banco_memoria_baixa"]
    assert 'metric_name         = "FreeableMemory"' in corpo and 'namespace           = "AWS/RDS"' in corpo
    assert numero(corpo, "threshold") == 65 * 1024 * 1024  # a métrica vem em bytes
    assert numero(corpo, "period") * numero(corpo, "evaluation_periods") == 300  # 5 minutos
    assert "datapoints_to_alarm" not in corpo  # 1 período basta
    assert 'comparison_operator = "LessThanThreshold"' in corpo
    assert 'statistic           = "Maximum"' in corpo  # os 5 minutos inteiros abaixo do limite
    assert "DBInstanceIdentifier = var.banco_rds" in corpo
    assert "ok_actions          = [aws_sns_topic.alerta.arn]" in corpo
    # A faixa gratuita do CloudWatch cobre 10 alarmes, e até 13/12/2026 a pasta tinha exatamente 10. Nesse dia entrou
    # o bloco funcao_com_erro, que cria 4 alarmes de uma vez (lote do modelo, migração, banco da venda e porta): são
    # 14 alarmes, 4 acima da faixa gratuita, a US$ 0,10 por alarme por mês. Alarme novo além destes muda esta conta. Em 21/12/2026 entrou o da cópia noturna das compras (15 alarmes, 5 acima da faixa gratuita).
    # Em 22/12/2026 (Decisão 80, registro 1179) entraram os das quatro funções do piloto que um relógio chama e o do
    # leitor lento: 20 alarmes, 10 acima da faixa gratuita, cerca de US$ 1,00 por mês. Com o do modelo da busca por
    # sentido (Decisão 118) são 21. No mesmo dia (Decisão 122) entrou o da conexão recusada do banco do piloto, que lê o
    # registro da função: 22 alarmes, 12 acima da faixa gratuita, cerca de US$ 1,20 por mês, e a métrica dele é a única
    # métrica própria da conta (faixa gratuita de 10).
    # Em 23/12/2026 entrou o da função das 3 compras de outros órgãos, que nasce com o toque dela. O toque foi ligado no mesmo dia (Decisão 164):
    # 23 alarmes, 13 acima da faixa gratuita, cerca de US$ 1,30 por mês.
    assert 'count               = var.toque_do_edital_de_fora_ligado ? 1 : 0' in achados["compras_edital_de_fora_com_erro"]
    # No mesmo dia (item 0.1.18, Decisão 212) entraram os 10 do programa que não rodou, em dois blocos (programa_que_nao_rodou.tf): 33
    # alarmes, 23 acima da faixa gratuita, cerca de US$ 2,30 por mês, e 4 métricas próprias.
    # Em 24/12/2026 (Decisão 231) entraram os 2 da conferência diária dos programas agendados (confere_agendados.tf), o de erro e o de não ter
    # rodado. No mesmo dia entraram os 5 do banco do piloto de compras (banco_compras_alarmes.tf) e o do crédito de disco da captação: 41 alarmes, 31
    # acima da faixa gratuita, cerca de US$ 3,10 por mês.
    # Em 27/12/2026 entrou o do redator (compras_redator.tf): 42 alarmes, 32 acima da faixa gratuita, cerca de US$ 3,20 por mês.
    assert len(achados) == 25 and "for_each            = local.funcoes_com_alarme_de_erro" in achados["funcao_com_erro"]
    funcoes = re.search(r"funcoes_com_alarme_de_erro = \{(.+?)\n  \}", (TERRAFORM / "alerta.tf").read_text(encoding="utf-8"),
                        re.DOTALL).group(1)
    nao_rodou = (TERRAFORM / "programa_que_nao_rodou.tf").read_text(encoding="utf-8")
    assert len(achados) - 3 + funcoes.count("funcao = ") + nao_rodou.count(", ligado = ") == 42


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
    # funcao_com_erro cobre várias funções: o número de janelas sai do mapa janelas_do_alarme_de_erro, e é 1 para quem não está nele
    de_um_erro = {nome: corpo for nome, corpo in achados.items()
                  if 'metric_name         = "Errors"' in corpo and numero(corpo, "threshold") == 1
                  and (nome == "funcao_com_erro" or numero(corpo, "evaluation_periods") == 1
                       or re.search(r"datapoints_to_alarm\s*=\s*1\b", corpo))}
    assert {"funcao_com_erro", "prorrogacao_com_erro", "leitura_do_modelo_com_erro"} <= set(de_um_erro)
    for nome, corpo in de_um_erro.items():
        assert numero(corpo, "period") == 300, f"o alarme {nome} prende o disparo por horas depois de um erro só"
        assert 'treat_missing_data  = "notBreaching"' in corpo and 'statistic           = "Sum"' in corpo
    for nome in ("laco_com_erro", "reserva_com_erro", "historico_com_erro", "leitor_lento_com_erro",
                 "outras_modalidades_com_erro"):
        assert numero(achados[nome], "period") == 3600 and numero(achados[nome], "datapoints_to_alarm") == 2


# A duração máxima das duas funções que nascem fora desta pasta, lida na AWS em 24/12/2026.
DURACAO_FORA_DA_PASTA = {"var.funcao_banco": 15, "var.funcao_porta": 180}
FOLGA_DA_METRICA_S = 120  # o fim da chamada, a métrica chegar e o alarme ser avaliado, de minuto em minuto


def alcance_s(periodo: int, janelas: int, tocada: bool) -> int:
    """Quanto tempo para trás o alarme enxerga. Com 1 janela a AWS olha 3 períodos (medido em 24/12/2026: o alarme de 5 minutos ligou pelo
    ponto de 15 minutos antes e o perdeu no minuto seguinte). Com mais janelas conta só o que a AWS promete, período vezes janelas.
    A função tocada de 5 em 5 minutos grava sempre um ponto novo com zero erro, e aí 1 janela vale 1 período só."""
    return periodo * (3 if janelas == 1 and not tocada else janelas)


def tocadas(tudo: str) -> set[str]:
    """As funções que um relógio de 5 em 5 minutos chama, pelo nome do recurso."""
    toques = re.search(r"toques_compras = \{(.+?)\n  \}", tudo, re.DOTALL).group(1)
    achadas: set[str] = set()
    for corpo in re.findall(r'resource "aws_scheduler_schedule" "\w+" \{(.+?)\n\}', tudo, re.DOTALL):
        if re.search(r'schedule_expression\s*=\s*"rate\(5 minutes\)"', corpo):
            achadas.update(re.findall(r"aws_lambda_function\.(\w+)", toques if "each.value.funcao" in corpo else corpo))
    return achadas


def alarmes_de_erro(textos: dict[str, str]) -> dict[str, tuple[int, int]]:
    """Cada alarme sobre a métrica Errors: o alcance dele e a duração máxima da função que ele vigia, em segundos."""
    tudo = "\n".join(textos.values())
    teto_do_laco = re.search(r"limite_laco_s\s*=\s*min\((\d+),", tudo)
    duracao: dict[str, int] = dict(DURACAO_FORA_DA_PASTA)
    com_toque = tocadas(tudo)
    for recurso, corpo in re.findall(r'resource "aws_lambda_function" "(\w+)" \{(.+?)\n\}', tudo, re.DOTALL):
        tempo = re.search(r"\n\s+timeout\s*=\s*(\S+)", corpo)
        valor = tempo.group(1) if tempo else "3"  # sem timeout escrito a AWS usa 3 s
        segundos = int(teto_do_laco.group(1)) if valor == "local.limite_laco_s" else int(valor)
        nome_da_funcao = re.search(r"function_name\s*=\s*(\S+)", corpo).group(1)
        duracao[recurso] = duracao[nome_da_funcao] = segundos
        if recurso in com_toque:
            com_toque.add(nome_da_funcao)
    mapa = re.search(r"janelas_do_alarme_de_erro = \{(.+?)\n  \}", tudo, re.DOTALL).group(1)
    janelas = {nome: int(n) for nome, n in re.findall(r"^\s+(\w+)\s*=\s*(\d+)", mapa, re.MULTILINE)}
    bloco = re.search(r"funcoes_com_alarme_de_erro = \{(.+?)\n  \}", tudo, re.DOTALL).group(1)
    achados = {}
    for nome, corpo in re.findall(r'resource "aws_cloudwatch_metric_alarm" "(\w+)" \{(.+?)\n\}', tudo, re.DOTALL):
        if not re.search(r'metric_name\s*=\s*"Errors"', corpo):
            continue
        periodo = numero(corpo, "period")
        if nome == "funcao_com_erro":
            entradas = re.findall(r"^\s+(\w+)\s*=\s*\{ funcao = ([\w.]+)", bloco, re.MULTILINE)
            assert len(entradas) == bloco.count("funcao = ") and set(janelas) <= {chave for chave, _ in entradas}
            for chave, funcao in entradas:
                achados[f"{nome}[{chave}]"] = (alcance_s(periodo, janelas.get(chave, 1), funcao in com_toque), duracao[funcao])
        else:
            recurso = re.search(r"FunctionName\s*=\s*aws_lambda_function\.(\w+)", corpo).group(1)
            achados[nome] = (alcance_s(periodo, numero(corpo, "evaluation_periods"), recurso in com_toque), duracao[recurso])
    return achados


def curtos(textos: dict[str, str]) -> set[str]:
    return {nome for nome, (alcance, duracao) in alarmes_de_erro(textos).items() if alcance < duracao + FOLGA_DA_METRICA_S}


def test_todo_alarme_de_erro_enxerga_a_falha_da_rodada_que_usou_o_tempo_todo():
    """24/12/2026: a métrica Errors leva a hora do começo da chamada. A leitura dos pagamentos começou às 05:00:49 e falhou às 05:15:06, e o
    alarme de 1 janela, que às 05:16 já olhava das 05:01 em diante, não avisou. O alarme novo cujo alcance não cobre a duração máxima da
    função dele, com 2 minutos de folga, cai aqui. A função que o teste não conhece também cai."""
    textos = {a.name: a.read_text(encoding="utf-8") for a in sorted(TERRAFORM.glob("*.tf"))}
    achados = alarmes_de_erro(textos)
    assert {"funcao_com_erro[compras_leitor]", "funcao_com_erro[compras_catalogo]", "funcao_com_erro[migracao]", "prorrogacao_com_erro",
            "funcao_com_erro[compras_copia]", "laco_com_erro"} <= set(achados)
    assert not curtos(textos), f"alarme que perde a falha no fim do tempo da função: {sorted(curtos(textos))}"
    corpo = alarmes()["funcao_com_erro"]
    assert "evaluation_periods  = lookup(local.janelas_do_alarme_de_erro, each.key, 1)" in corpo
    assert "datapoints_to_alarm = contains(keys(local.janelas_do_alarme_de_erro), each.key) ? 1 : null" in corpo  # um erro basta


def test_o_alarme_novo_com_janela_curta_e_apontado():
    """A prova do teste de cima: o alarme novo com 1 janela numa função de 900 s, no bloco comum ou num recurso próprio, é apontado."""
    textos = {a.name: a.read_text(encoding="utf-8") for a in sorted(TERRAFORM.glob("*.tf"))}
    textos["novo.tf"] = """
resource "aws_lambda_function" "nova" {
  function_name = local.nome_nova
  timeout       = 900
}

resource "aws_cloudwatch_metric_alarm" "nova_com_erro" {
  metric_name         = "Errors"
  period              = 300
  evaluation_periods  = 1
  dimensions = {
    FunctionName = aws_lambda_function.nova.function_name
  }
}
"""
    assert curtos(textos) == {"nova_com_erro"}
    del textos["novo.tf"]
    alerta = textos["alerta.tf"]
    textos["alerta.tf"] = re.sub(r"\n    migracao +=\s*4", "", alerta)
    assert curtos(textos) == {"funcao_com_erro[migracao]"}
    # a cópia das compras do dia dura até 600 s e divide a função com o toque de 5 em 5 minutos: o valor antigo, 1 janela, é apontado
    assert {"compras_copia", "compras_tela", "compras_banco", "compras_edital_de_fora"} == tocadas("\n".join(textos.values()))
    textos["alerta.tf"] = re.sub(r"\n    compras_copia +=\s*4", "", alerta)
    assert textos["alerta.tf"] != alerta and curtos(textos) == {"funcao_com_erro[compras_copia]"}


def test_a_conexao_recusada_do_banco_do_piloto_acende_o_alarme_pelo_registro_da_funcao():
    """Decisão 122 (22/12/2026): a função do banco do piloto devolve a falha como resposta e não termina com erro, então
    o alarme de erros não via a conexão recusada (as 25 recusas de 21/12/2026). Um filtro conta no registro dela as
    linhas da conexão que não abre, e um alarme de 5 minutos manda e-mail quando a contagem passa de zero."""
    tf = (TERRAFORM / "alerta.tf").read_text(encoding="utf-8")
    filtro = re.search(r'resource "aws_cloudwatch_log_metric_filter" "compras_banco_conexao_recusada" \{(.+?)\n\}', tf,
                       re.DOTALL).group(1)
    alarme = alarmes()["compras_banco_conexao_recusada"]
    assert "log_group_name = aws_cloudwatch_log_group.compras_banco.name" in filtro
    assert "pattern        = local.padrao_da_conexao_recusada" in filtro
    assert 'value         = "1"' in filtro and 'default_value = "0"' in filtro  # 0 nas horas sem recusa: volta ao normal
    for campo in ("name", "namespace"):
        local = re.search(rf"\b{campo}\s*=\s*local\.(\w+)", filtro).group(1)
        no_alarme = "metric_name" if campo == "name" else "namespace"
        assert re.search(rf"\b{no_alarme}\s*=\s*local\.{local}\b", alarme)  # o alarme lê a métrica que o filtro escreve
    assert [numero(alarme, "period"), numero(alarme, "evaluation_periods"), numero(alarme, "threshold")] == [300, 1, 1]
    assert 'statistic           = "Sum"' in alarme and 'treat_missing_data  = "notBreaching"' in alarme
    assert 'alarm_name          = "${local.nome_compras_banco}-conexao-recusada"' in alarme  # começa por carga-mapa-
    # O padrão do filtro: três termos entre aspas, todos obrigatórios na mesma linha (sintaxe do CloudWatch Logs).
    padrao = re.search(r'padrao_da_conexao_recusada = "(.+)"\n', tf).group(1).replace('\\"', '"')
    termos = re.findall(r'"([^"]+)"', padrao)
    assert termos == ["[compras-banco]", "OperationalError", "nao deu para abrir"]
    # E o publicador pode criar o filtro no grupo de log da carga.
    main = (TERRAFORM.parent.parent / "infra" / "github" / "main.tf").read_text(encoding="utf-8")
    grupos = re.search(r'Sid\s*=\s*"GruposDeLog".+?Resource = "([^"]+)"', main, re.DOTALL)
    assert '"logs:PutMetricFilter"' in grupos.group(0) and grupos.group(1).endswith("log-group:*${var.prefixo}*")


def test_a_linha_que_a_funcao_do_banco_do_piloto_escreve_na_recusa_tem_os_termos_do_filtro(monkeypatch, capsys):
    """A linha de verdade: a função do banco do piloto tenta abrir um banco que recusa a conexão (a porta 1 do próprio
    Mac), devolve a falha como resposta e escreve no registro a linha que o filtro da Decisão 122 conta, sem a senha."""
    from contato import db
    from contato.lambdas import compras_banco

    destino = "postgresql://usuario:" + "senha-de-teste@127.0.0.1:1/compras"
    monkeypatch.setenv("CONTATO_INSTANCIA", compras_banco.INSTANCIA)
    monkeypatch.setattr(compras_banco, "_abrir", lambda instancia: db.abrir(destino))
    resposta = compras_banco.handler({"op": "rotinas"})
    assert resposta["ok"] is False and resposta["op"] == "rotinas"  # a função não termina com erro: o alarme de erros não vê
    linha = [l for l in capsys.readouterr().err.splitlines() if l.startswith("[compras-banco]")]
    assert len(linha) == 1
    tf = (TERRAFORM / "alerta.tf").read_text(encoding="utf-8")
    padrao = re.search(r'padrao_da_conexao_recusada = "(.+)"\n', tf).group(1).replace('\\"', '"')
    for termo in re.findall(r'"([^"]+)"', padrao):
        assert termo in linha[0], f"a linha da recusa não tem {termo!r}: {linha[0]}"
    assert "senha-de-teste" not in linha[0]


def test_os_agentes_so_forcam_o_estado_dos_alarmes_do_projeto():
    """Decisão 94 (22/12/2026): o perfil agentes põe um alarme em ALARM e de volta em OK para provar o e-mail, e nada mais."""
    tf = (TERRAFORM.parent.parent / "infra" / "github" / "agentes.tf").read_text(encoding="utf-8")
    politica = re.search(r'resource "aws_iam_policy" "agentes_prova_de_alarme" \{(.+?)\n\}\n', tf, re.DOTALL).group(1)
    assert re.findall(r'Action\s*=\s*(\[[^\]]*\])', politica) == ['["cloudwatch:SetAlarmState"]']
    assert re.findall(r'Resource\s*=\s*"([^"]+)"', politica) == ["arn:aws:cloudwatch:${local.rc}:alarm:${var.prefixo}-*"]
    assert 'policy_arn = aws_iam_policy.agentes_prova_de_alarme.arn' in tf
    codigo = "\n".join(l for l in tf.splitlines() if not l.lstrip().startswith("#"))
    assert codigo.count("SetAlarmState") == 1  # nenhuma outra política do usuário dá a ação


def test_o_email_da_tarefa_que_parou_aponta_o_registro_de_cada_conteiner():
    """23/12/2026: a regra vale para todo contêiner do cluster, e o texto mandava olhar só o registro da varredura. O aviso da leitura da
    noite fica em outro grupo. Cada definição de tarefa tem de aparecer no texto com o contêiner, o grupo e o começo do fluxo dela."""
    texto = (TERRAFORM / "alerta.tf").read_text(encoding="utf-8")
    alvo = re.search(r'resource "aws_cloudwatch_event_target" "tarefa_parou_com_erro" \{(.+?)\n\}', texto, re.DOTALL).group(1)
    assert 'conteiner = "$.detail.containers[0].name"' in alvo and "<conteiner>" in alvo
    linhas = alvo.split("<<-EOT")[1].splitlines()
    tarefas = 0
    for arquivo in sorted(TERRAFORM.glob("*.tf")):
        for corpo in re.findall(r'resource "aws_ecs_task_definition" "\w+" \{(.+?)\n\}', arquivo.read_text(encoding="utf-8"), re.DOTALL):
            tarefas += 1
            conteiner = re.search(r'container_definitions = jsonencode\(\[\{\s+name\s+= "([\w-]+)"', corpo).group(1)
            grupo = re.search(r"awslogs-group\s+= (\S+)", corpo).group(1)
            comeco = re.search(r'awslogs-stream-prefix = "([\w-]+)"', corpo).group(1)
            assert any(f"contêiner {conteiner}:" in x and "${" + grupo + "}" in x and f"{comeco}/{conteiner}/" in x for x in linhas), conteiner
    assert tarefas >= 2
