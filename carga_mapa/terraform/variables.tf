variable "regiao" {
  description = "A região da conta. O banco contato-venda está na Virgínia (Ramon, 05/11/2026: \"Vamos deixar em Virgínia mesmo.\")."
  type        = string
  default     = "us-east-1"
}

variable "prefixo" {
  description = "O começo do nome de todo recurso desta pasta."
  type        = string
  default     = "carga-mapa"
}

variable "intervalo_pncp_minutos" {
  description = "De quantos em quantos minutos o relógio chama o laço do PNCP. 15 é a decisão 4 do escopo, e 1 é o laço minuto a minuto, que custa perto de US$ 1,00 a mais por mês."
  type        = number
  default     = 15

  validation {
    condition     = var.intervalo_pncp_minutos >= 1 && var.intervalo_pncp_minutos <= 60 && floor(var.intervalo_pncp_minutos) == var.intervalo_pncp_minutos
    error_message = "O intervalo é um número inteiro de 1 a 60 minutos."
  }
}

variable "laco_ligado" {
  description = "false cria o relógio desligado, para ligar depois."
  type        = bool
  default     = true
}

variable "modalidades_reserva" {
  description = "Os códigos de modalidade que a reserva lê pela rota atualizacao e grava na publicacao (Decisão 50, 21/12/2026, e as 13 desde o conserto do mesmo dia, porque sem o leitor próprio de compras do portal só a reserva leva ao piloto a compra atualizada e a das modalidades raras): 8 dispensa, 6 pregão eletrônico, 7 pregão presencial, 4 concorrência eletrônica, 5 concorrência presencial, 9 inexigibilidade, 12 credenciamento, 3 concurso, 1 leilão eletrônico, 2 diálogo competitivo, 10 manifestação de interesse, 11 pré-qualificação e 13 leilão presencial. O evento compra.aberta sai só da dispensa. O laço de 15 minutos continua com var.modalidades_pncp."
  type        = string
  default     = "8,6,7,4,5,9,12,3,1,2,10,11,13"
}

variable "modalidades_pncp" {
  description = "Os códigos de modalidade que o laço lê, separados por vírgula. 8 é dispensa."
  type        = string
  default     = "8"
}

variable "rota_pncp" {
  description = "publicacao (só compra nova) ou atualizacao (compra nova e compra alterada)."
  type        = string
  default     = "publicacao"

  validation {
    condition     = contains(["publicacao", "atualizacao"], var.rota_pncp)
    error_message = "A rota é publicacao ou atualizacao."
  }
}

variable "funcao_banco" {
  description = "A Lambda banco do contato (tarefa 3), que o laço chama para gravar cada compra lida na tabela publicacao do RDS. Vazio desliga a gravação."
  type        = string
  default     = "contato-venda-banco"
}

variable "funcao_porta" {
  description = "A Lambda da porta do contato (contato-venda-porta), que nasce fora desta pasta. O nome serve só para o alarme de erro dela (alerta.tf)."
  type        = string
  default     = "contato-venda-porta"
}

variable "grava_publicacao" {
  description = "Liga, no laço, a gravação na tabela publicacao, o registro de leitura e a releitura dos dias incompletos. Só vira true depois da migração 0006 no banco da venda, das permissões e do pacote novo da Lambda banco, porque a Lambda banco antiga recusa as operações novas e a rodada termina com erro. Ligada em 08/12/2026, depois de a publicação aplicar a migração 0006, conceder as permissões e trocar o pacote da Lambda banco. Desligar é uma PR que volta o padrão para false."
  type        = bool
  default     = true
}

variable "grava_contratos" {
  description = "Liga, no laço, a leitura da lista de contratos do PNCP, que grava na tabela publicacao com a etapa contrato. Só vale com a grava_publicacao ligada, e pede a migração 0007 no banco da venda e o pacote novo da Lambda banco, porque a Lambda banco antiga recusa as três colunas novas e a rodada termina com erro. Ligada em 08/12/2026, na mesma publicação que aplica a migração 0007 e troca o pacote da Lambda banco. Desligar é uma PR que volta o padrão para false."
  type        = bool
  default     = true
}

variable "grava_marca" {
  description = "Liga, na gravação da publicação, a marca de produto (tabela contrato_potencial, migração 0008 do contato). Desligada, o laço manda marcar = false e a função do banco grava a publicação sem marca. A falha da marca nunca impede a gravação da publicação."
  type        = bool
  default     = true
}

variable "imagem_laco_uri" {
  description = "O endereço da imagem Docker do laço no ECR, com a etiqueta. Vazio na primeira aplicação, porque o repositório nasce antes da imagem."
  type        = string
  default     = ""
}

variable "imagem_fontes_uri" {
  description = "O endereço da imagem Docker da varredura (pacote contato, carga_mapa e dbt) no ECR. Vazio na primeira aplicação."
  type        = string
  default     = ""
}

variable "imagem_sentido_uri" {
  description = "O endereço da imagem Docker do modelo aberto da busca por sentido no ECR (pasta carga_mapa/sentido, Decisão 118). Vazio na primeira aplicação, porque o repositório nasce antes da imagem."
  type        = string
  default     = ""
}

variable "dias_de_log" {
  description = "Quantos dias o CloudWatch guarda cada log."
  type        = number
  default     = 14
}

variable "nome_sg_banco" {
  description = "O nome do grupo de segurança do RDS, criado na tarefa 2."
  type        = string
  default     = "contato-venda-db"
}

variable "nome_sg_lambda_banco" {
  description = "O nome do grupo de segurança da Lambda banco do contato (tarefa 3), que o grupo do RDS já aceita na porta 5432. A função da migração usa o mesmo grupo, e por isso nenhuma regra de rede muda."
  type        = string
  default     = "contato-venda-banco-lambda"
}

variable "zona_do_banco" {
  description = "A zona de disponibilidade do RDS e da Lambda banco. A função da migração fica na sub-rede padrão dessa zona."
  type        = string
  default     = "us-east-1d"
}

variable "pacote_funcoes_zip" {
  description = "O caminho do zip das funções do contato (scripts/aws/montar_pacote_lambda.sh venda), visto da pasta em que o terraform roda. É o código da função da migração, e o zip precisa existir antes do plano."
  type        = string
  default     = "../../dist/contato_lambda_venda_arm64.zip"
}

variable "parametro_banco_url" {
  description = "O nome do parâmetro do SSM (SecureString) com a URL do banco, criado na tarefa 3. O Terraform só monta o ARN com o nome e nunca lê o valor."
  type        = string
  default     = "/contato/venda/banco_url"
}

variable "hora_diaria_utc" {
  description = "A hora UTC da varredura diária. 9 é 06:00 em Brasília."
  type        = number
  default     = 9
}

variable "dia_mensal" {
  description = "O dia do mês em que a Receita e o TSE rodam."
  type        = number
  default     = 16
}

variable "glue_versao" {
  description = "A versão do Glue do filtro da Receita. 6.0 é Spark 4.1.1, Python 3.13 e Java 17, a mesma do pyspark do requirements.txt."
  type        = string
  default     = "6.0"
}

variable "glue_trabalhadores" {
  description = "Quantos trabalhadores G.1X (1 DPU cada) o job da Receita usa. 2 é o mínimo do Glue."
  type        = number
  default     = 2
}

variable "glue_classe" {
  description = "STANDARD (US$ 0,308 por DPU-hora no 6.0) ou FLEX (US$ 0,203, começa quando houver máquina sobrando)."
  type        = string
  default     = "STANDARD"

  validation {
    condition     = contains(["STANDARD", "FLEX"], var.glue_classe)
    error_message = "A classe é STANDARD ou FLEX."
  }
}

variable "glue_teto_minutos" {
  description = "O tempo máximo de uma execução do job da Receita. Passou disso, o Glue para e não cobra mais."
  type        = number
  default     = 60
}

variable "receita_compartilhamento" {
  description = "O código do link público de download do cadastro de CNPJ (arquivos.receitafederal.gov.br/index.php/s/<código>), publicado no conjunto de dados da Receita no dados.gov.br. O download da Receita manda esse código como usuário do Basic (contato/fontes/receita.py), e sem ele a Receita para no primeiro zip. É público, então fica aqui e na definição da tarefa, sem parâmetro no SSM."
  type        = string
  default     = "gn672Ad4CF8N6TK"
}

variable "dias_dos_pedacos_receita" {
  description = "Depois de quantos dias o S3 apaga a extração mensal da Receita (receita/mes=<mês>/) e o arquivo bruto dela (bruto/receita/). Com 35, a rodada de um mês ainda está no bucket quando a rodada do mês seguinte começa, no dia var.dia_mensal."
  type        = number
  default     = 35
}

variable "email_alerta" {
  description = "Quem recebe o e-mail quando um contêiner da varredura para com erro, quando o job do Glue da Receita falha e quando uma execução dos fluxos falha ou passa do tempo (alerta.tf). A inscrição só vale depois do clique no link de confirmação que a AWS manda para este endereço."
  type        = string
  default     = "ramon@bring-data.com"
}

variable "teto_receita_horas" {
  description = "O tempo máximo, em horas, do comando da Receita no fluxo mensal. Passou disso, o timeout para o comando com o código 124, o TSE roda em seguida, e o contêiner sai com 124, que vira e-mail pela regra do alerta. Em 16/11/2026 só o download dos 21 zips levou 1 hora e 47 minutos, e o pior caso estimado da rodada inteira é perto de 4 horas."
  type        = number
  default     = 6
}

variable "teto_tse_horas" {
  description = "O tempo máximo, em horas, do comando do TSE no fluxo mensal. Em 16/11/2026 o TSE das 27 UFs levou uns 6 minutos."
  type        = number
  default     = 1
}

variable "horarios_reserva_da_noite" {
  description = "As chamadas da reserva que leem o dia de hoje (payload {\"hoje\": true}), na hora de Brasília: às 16:20, 18:20, 20:20 e 22:20. A última sai 90 minutos antes da cópia das 23:50 e termina em até 15 minutos. Com elas a compra atualizada à tarde chega à publicacao antes da cópia, e o documento é lido às 00:30 da mesma noite."
  type        = string
  default     = "cron(20 16,18,20,22 * * ? *)"
}

variable "horarios_reserva" {
  description = "Os horários a mais da reserva do PNCP, na hora de Brasília: aos 20 e aos 40 minutos de cada hora, das 6 às 11. A chamada das 06:00 sai da varredura diária."
  type        = string
  default     = "cron(20/20 6-11 * * ? *)"
}

variable "paginas_historico_contratos" {
  description = "O teto de páginas de contrato por rodada do robô de histórico (CARGA_PAGINAS_CONTRATOS na função dele). A rodada tem 810 s de leitura: 40 páginas cabem com o Portal a 16 a 20 s por página, e a 43 s por página o tempo da função para a leitura perto da página 18."
  type        = number
  default     = 40
}

variable "conferencia_prorrogacao_ligada" {
  description = "Liga a conferência de prorrogação (a função carga-mapa-conferencia-prorrogacao, chamada uma vez por dia). Ela relê no Portal os contratos marcados com produto que estão perto do fim da vigência. Só vale com a grava_publicacao ligada. Desligada, o relógio para e a função continua existindo."
  type        = bool
  default     = true
}

variable "duvidas_da_classificacao_ligadas" {
  description = "Liga a rodada das dúvidas da classificação dentro da função da conferência de prorrogação (uma vez por dia, às 08:45 de Brasília). Ela grava em estado/duvidas_da_classificacao/abertas/ do bucket os contratos que o modelo deixou em dúvida, no formato de lote que a pessoa já usou, e lê de estado/duvidas_da_classificacao/respostas/ as respostas da pessoa, que entram na tabela classificacao_do_contrato_potencial pela Lambda banco. Desligada, a função faz só as duas conferências."
  type        = bool
  default     = true
}

variable "pedidos_conferencia_prorrogacao" {
  description = "O teto de pedidos ao Portal por rodada da conferência de prorrogação (CARGA_PEDIDOS_PRORROGACAO na função dela). Cada contrato custa dois pedidos, a página do contrato e a lista de termos: 120 pedidos são 60 contratos por dia, e o resto da fila fica para o dia seguinte."
  type        = number
  default     = 120
}

variable "orgaos_do_cliente_na_prorrogacao" {
  description = "Os CNPJs dos órgãos do cliente (CARGA_ORGAOS_DO_CLIENTE na função da conferência de prorrogação): a Prefeitura de Contagem, a TransCon e a FUNEC, como na tabela orgao_do_cliente do banco de compras. Os contratos deles com o fim perto ou passado há até 12 meses são relidos no Portal mesmo sem marca de produto, porque a aba de fornecedores mostra a data de fim de todos. Eles dividem o teto de pedidos da rodada com a fila que já existia. Lista vazia: só o contrato marcado com produto é relido."
  type        = list(string)
  default     = ["18715508000131", "08435854000102", "16694465000120"]
}

variable "horario_conferencia_prorrogacao" {
  description = "O horário da conferência de prorrogação, na hora de Brasília: uma vez por dia, às 08:45. Até 13/12/2026 era 05:15: a rodada de 12/12/2026 deixou 18 contratos sem resposta e a de 13/12/2026 conferiu 0 de 60, com o leitor de 15 minutos sem conexão com o Portal das 04:39 às 07:54. Até 11/12/2026 era 04:30, e o Portal respondeu HTTP 503 das 04:00 às 04:53 nos 7 dias de 05/12 a 11/12/2026. Às 08:45 a rodada cai dentro dos horários da reserva (chamadas às 08:20 e às 08:40, cada uma com até 900 s) e, como em qualquer horário, cruza com o leitor de 15 minutos. O leitor de pregão, concorrência e inexigibilidade, chamado uma vez por hora, começa perto do minuto 46 (relógio lido na nuvem em 13/12/2026) e cruza também. Ela não usa cursor, então não disputa estado com nenhum deles, e nesses minutos o Portal recebe os pedidos de mais de um robô, cada um com o próprio intervalo de 3 s. A rodada leva uns 9 minutos e a função para aos 900 s."
  type        = string
  default     = "cron(45 8 * * ? *)"
}

variable "leitor_pregao_concorrencia_inexigibilidade_ligado" {
  description = "Liga o leitor de pregão, concorrência e inexigibilidade (a função carga-mapa-leitor-pregao-concorrencia-inexigibilidade, chamada uma vez por hora). Só vale com a grava_publicacao ligada. Desligada, o relógio para e a função continua existindo."
  type        = bool
  default     = true
}

variable "modalidades_pregao_concorrencia_inexigibilidade" {
  description = "Os códigos de modalidade do Portal que esse leitor lê, conferidos no Portal em 09/12/2026: 6 é pregão eletrônico, 7 é pregão presencial, 4 é concorrência eletrônica, 5 é concorrência presencial e 9 é inexigibilidade. Desde 20/12/2026 (item 0.1.16, Decisão 37) entram também 12, credenciamento, e 3, concurso, que só gravam a tabela publicacao e nunca viram aviso. A dispensa (8) é do laço de 15 minutos e não entra aqui."
  type        = string
  default     = "6,7,4,5,9,12,3"
}

variable "pedidos_pregao_concorrencia_inexigibilidade" {
  description = "O teto de pedidos ao Portal por rodada desse leitor, somadas as sete modalidades (CARGA_PEDIDOS_RODADA na função dele). Com o Portal a uns 12 s por página, 60 pedidos são perto de 720 s, e a função para de pedir aos 780 s."
  type        = number
  default     = 60
}

variable "horario_pregao_concorrencia_inexigibilidade" {
  description = "O relógio desse leitor: uma rodada por hora, contada da hora em que o relógio nasceu."
  type        = string
  default     = "rate(1 hour)"
}

variable "comparacao_tce_mg_ligada" {
  description = "Liga o relógio da comparação entre fontes (aws_scheduler_schedule.comparacao_tce_mg, em tce_mg.tf), que chama a função do banco com a operação contratos.comparar_entre_fontes e compara os contratos suspeitos de produto nosso de todos os pares da lista. Ligado de novo em 15/12/2026 por ordem do Ramon (\"ligar\"), porque o suspeito passou a esperar a comparação antes de ir ao modelo. Desligada, o relógio para, e a tabela e a função continuam como estão."
  type        = bool
  default     = true
}

variable "ritmo_comparacao_tce_mg" {
  description = "O horário do relógio da comparação entre fontes, na hora de Brasília: uma vez por noite, às 23:44, 6 minutos antes da cópia noturna do piloto (horario_rotinas_compras, 23:50), que copia as ligações gravadas aqui. O minuto 44 cai 6 minutos depois do começo de uma rodada do leitor de 15 minutos (38), que grava no banco nos primeiros 3 minutos, e longe da leitura do modelo, que começa perto do minuto 05. Até 23/12/2026 eram 92 chamadas por dia, aos 14, 29, 44 e 59 minutos de cada hora menos a das 06:00, e a maioria voltava com 0 contratos. O contrato suspeito novo espera a comparação antes de ir ao modelo, então agora ele espera até a noite."
  type        = string
  default     = "cron(44 23 * * ? *)"
}

variable "limite_comparacao_tce_mg" {
  description = "Quantas linhas cada chamada do relógio compara, de 1 a 500 (o MAXIMO_POR_CHAMADA de contato/comparacao_entre_fontes.py). Era 200 com 92 chamadas por dia. Com uma chamada por noite são 500: os suspeitos novos primeiro, e o lugar que sobra procura de novo os que saíram como nao_tem, do resultado mais antigo para o mais novo (foram 2.770 comparações em 22/12/2026, então a fila dá uma volta em cerca de 6 noites). Uma chamada de 200 levou 1,6 s em 22/12/2026. Em 12/12/2026, chamadas de 500 linhas em 8 ondas ao mesmo tempo passaram dos 15 s da função. Hoje é uma chamada só, com o prazo de 13 s da própria operação, e o que não couber fica na fila."
  type        = number
  default     = 500

  validation {
    condition     = var.limite_comparacao_tce_mg >= 1 && var.limite_comparacao_tce_mg <= 500
    error_message = "O limite da comparação vai de 1 a 500."
  }
}

variable "hora_fontes_fechadas_utc" {
  description = "A hora UTC da conferência diária das fontes fechadas, as que só abrem pelo navegador e que o Mac visita, baixa e envia (contato/fonte_fechada.py). 0 é 21:00 em Brasília, depois da última rodada da tarefa do Mac, que começa às 19:00 e tem limite de 90 minutos."
  type        = number
  default     = 0
}

variable "teto_fontes_fechadas_horas" {
  description = "O tempo máximo, em horas, do comando da carga das fontes fechadas. Passou disso, o timeout para o comando com o código 124, e o contêiner que sai com código diferente de 0 vira e-mail pela regra tarefa_parou_com_erro. As 3 horas são um teto. A carga inteira do arquivo de 11/12/2026, no contêiner, levou 1.642,7 segundos (uns 27 minutos) em 16/12/2026, e a noite que só compara leva menos."
  type        = number
  default     = 3
}

variable "fluxo_fontes_fechadas_ligado" {
  description = "Cria o fluxo carga-mapa-fontes-fechadas do Airflow sem servidor (awscc_mwaaserverless_workflow.fluxo, em fontes.tf), que todo dia, na hora var.hora_fontes_fechadas_utc, carrega o que o Mac enviou, escreve o resultado em bruto/<fonte>/carga.json para o Mac ler, e avisa por e-mail quando o Mac está há dias sem entrar no site, quando a carga da pasta nova falha e quando a pasta nova só entra depois da primeira noite em que já estava no S3. Ligado em 17/12/2026, depois da prova na nuvem com o arquivo real. Desligar é voltar este padrão para false numa PR, mas o plano apagaria o fluxo, e a trava da publicação recusa isso (docs/runbook.md, seção Ligar). A ligação foi trocar este padrão para true numa PR: a permissão de criar o fluxo já está no papel da publicação (CriaFluxoDoAirflow, em infra/github/main.tf). O YAML do fluxo no S3 e o relógio da comparação (tce_mg.tf) não dependem desta variável."
  type        = bool
  default     = true
}

variable "leitura_do_modelo_ligada" {
  description = "Liga a leitura diária dos contratos suspeitos pelo modelo da nuvem (leitura_do_modelo.tf): o relógio dela e a rodada do relógio na função. Ligada por padrão desde 13/12/2026 (decisão do Ramon: hoje e depois todo dia, pelo Fable direto), no modo direto pela rota anthropic. Desligada, o relógio fica parado, a função recusa a rodada do relógio, e só o teste de 100 contratos chamado à mão roda. Ligar vem depois do aviso ao Ramon."
  type        = bool
  default     = true
}

variable "horario_leitura_do_modelo" {
  description = "O relógio da leitura diária pelo modelo da nuvem. De hora em hora a função confere o trabalho em curso no Bedrock e grava as respostas quando ele acaba. O pedido de um trabalho novo sai no máximo uma vez por dia, e a hora cheia em que ele sai é a primeira do dia sem trabalho em curso."
  type        = string
  default     = "rate(1 hour)"
}

variable "leitura_do_modelo_pares_por_rodada" {
  description = "O corte de pares por rodada da leitura diária (CARGA_LEITURA_PARES_POR_RODADA). Com 0 a rodada é o volume inteiro dos pares sem resposta, e é o custo máximo dele que para no teto em dólares do código. Um número maior que 0 divide o volume em rodadas diárias desse tamanho. O valor só muda por decisão do Ramon."
  type        = number
  default     = 0
}

variable "leitura_do_modelo_modo" {
  description = "O modo da leitura diária pelo modelo (CARGA_LEITURA_MODO): lote (um trabalho em lote do Bedrock por dia, com no mínimo 100 pares) ou direto (o padrão desde 13/12/2026, um par por chamada ao modelo, sem esperar juntar 100). O modo direto só funciona depois que o papel da função ganhar a permissão da rota escolhida."
  type        = string
  default     = "direto"

  validation {
    condition     = contains(["lote", "direto"], var.leitura_do_modelo_modo)
    error_message = "O modo da leitura é lote ou direto."
  }
}

variable "leitura_do_modelo_rota" {
  description = "A rota do modo direto (CARGA_LEITURA_ROTA): amazon (InvokeModel do Bedrock com o Claude Haiku 4.5) ou anthropic (o padrão desde 13/12/2026, Messages API da Anthropic, com a chave lida do parâmetro cifrado de leitura_do_modelo_parametro_da_chave). O teto em dólares do código vale para as duas, com o preço de cada uma."
  type        = string
  default     = "anthropic"

  validation {
    condition     = contains(["amazon", "anthropic"], var.leitura_do_modelo_rota)
    error_message = "A rota da leitura é amazon ou anthropic."
  }
}

variable "leitura_do_modelo_pausa_em_segundos" {
  description = "A espera, em segundos, entre o fim de uma chamada direta ao modelo e o começo da seguinte (CARGA_LEITURA_PAUSA_EM_SEGUNDOS)."
  type        = number
  default     = 0.5
}

variable "leitura_do_modelo_chamadas_por_minuto" {
  description = "O limite de chamadas diretas ao modelo por minuto (CARGA_LEITURA_CHAMADAS_POR_MINUTO). Com 30, o começo de uma chamada fica a 2 segundos do começo da anterior."
  type        = number
  default     = 30
}

variable "leitura_do_modelo_modelo_anthropic" {
  description = "O id do modelo na rota anthropic (CARGA_MODELO_ANTHROPIC). O preço da rota no código (carga_mapa/rota_do_modelo.py) é o deste modelo, então trocar o modelo pede trocar o preço junto."
  type        = string
  default     = "claude-haiku-5-5"
}

variable "leitura_do_modelo_parametro_da_chave" {
  description = "O nome do parâmetro do SSM (SecureString) com a chave da Anthropic da leitura diária, no padrão /contato/<instancia>/<nome>. O Terraform só passa o nome à função e nunca lê o valor."
  type        = string
  default     = "/contato/venda/anthropic_leitura_do_modelo"
}

variable "orgaos_com_potencial_ligados" {
  description = "Liga a escrita diária da aba \"Órgãos com potencial\" na planilha das dúvidas (carga_mapa/orgaos_com_potencial.py), de carona na função da conferência de prorrogação. A aba traz uma linha por órgão do mapa que ainda não tem algum produto do catálogo, pela regra de contato/situacao.py."
  type        = bool
  default     = true
}

variable "orgaos_so_com_contrato_ou_compra" {
  description = "O corte opcional da aba \"Órgãos com potencial\". Com false entra todo órgão que ainda não tem algum produto, inclusive o órgão sem contrato nenhum. Com true só entra o órgão em que pelo menos um produto que falta tem contrato vencido, contrato que vence em até 120 dias, compra aberta ou contrato em dúvida."
  type        = bool
  default     = false
}

variable "leitor_lento_contratos_ligado" {
  description = "A chave do leitor lento dos contratos antigos (a função carga-mapa-leitor-lento-contratos, uma rodada por hora). Ele lê a lista de contratos do Portal de 01/01/2022 até a véspera da janela de 365 dias do leitor de 15 minutos, um dia por vez, e nunca pede enquanto outro leitor do Portal está pedindo. Com false o relógio para e a função recusa a rodada, mesmo chamada à mão. Quando o período termina ele para de pedir sozinho, e uma PR põe false aqui para o relógio parar de chamar a função vazia."
  type        = bool
  default     = true
}

variable "paginas_leitor_lento_contratos" {
  description = "O teto de páginas de 500 contratos por rodada do leitor lento (CARGA_LENTO_PAGINAS). 20 páginas são um dia inteiro da lista no volume de dezembro de 2026 (16 a 20 páginas por dia de semana)."
  type        = number
  default     = 20
}

variable "horario_leitor_lento_contratos" {
  description = "O relógio do leitor lento: uma rodada por hora, contada da hora em que o relógio nasceu."
  type        = string
  default     = "rate(1 hour)"
}

variable "horas_paradas_leitor_lento_contratos" {
  description = "As horas de Brasília em que o leitor lento não pede nada, no formato inicio-fim (CARGA_LENTO_HORAS_PARADAS). 6-12 cobre o fluxo diário das 06:00, a reserva das 6 às 11 e a conferência de prorrogação das 08:45. Vazio tira a parada."
  type        = string
  default     = "6-12"
}

variable "toque_compras_ligado" {
  description = "Liga o toque a cada 5 minutos nas funções da tela e do banco do piloto de compras (compras_toque.tf), que as mantém acordadas."
  type        = bool
  default     = true
}
