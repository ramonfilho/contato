"""A Lambda contato-venda-banco: a única peça da nuvem que abre o RDS (tarefa 3, item 10 do plano de 06/11/2026).

Entrada: um evento {"op": ..., ...} invocado pela Lambda porta, ou pelo `aws lambda invoke` da prova.
O que acontece: a operação precisa estar na lista fechada abaixo. Nenhuma operação aceita SQL que grave. Desde
11/12/2026 a operação 22 (consulta.ler) aceita uma consulta de leitura escrita na hora, com as travas de
contato/consulta_livre.py: um comando só, transação só de leitura, 10 segundos, 500 linhas, e a visão destino
fora (pessoa e porta entraram na leitura em 11/12/2026). A conexão abre
pelo db.conectar_restrito (dona conferida, sem bootstrap e sem migração), com a URL do segredo banco_url, que na Lambda
é a variável cifrada CONTATO_VENDA_BANCO_URL. A conexão fica aberta entre execuções da mesma Lambda quente.
Saída: {"ok": true, "op": ..., "resultado": ...}, ou {"ok": false, ...} com o tipo do erro e a mensagem sem senha.

As operações (a 56 é a mais nova):
1- catalogo: as tabelas e visões do banco, quantas das migrações estão lá, a versão do esquema e o inet_client_addr(),
   que mostra de que endereço a conexão saiu (172.31 é a VPC padrão). A lista vem do pg_catalog (db.tabelas e
   db.visoes), que mostra o nome de toda tabela ao usuário restrito sem dar leitura de nenhuma linha.
2- ping: SELECT 1.
3- runs.gasto_hoje: o gasto do dia em historico_de_execucao_dos_programas_com_custo_e_erro, em dólares.
4- runs.gravar: os campos de registro.validar_gravacao, e o resultado é o run_id.
5- runs.ler: {"run_id": ...}, e o resultado é a linha ou null.
6- batimento: a rodada vazia da nuvem, chamada pelo agendamento contato-venda-batimento às 06:50 de Brasília (item 12 do
   plano). Ela faz o que o molde (contato/jobs/base.py) faz com o job vazio do launchd: com a chave pausado em identidade_do_banco_e_ponto_de_parada_de_cada_fonte não
   grava nada, e sem ela grava em historico_de_execucao_dos_programas_com_custo_e_erro uma linha do job vazio, estado ok e 0 itens, que a visão heartbeat lê como
   batimento. Não chama modelo, não lê rede e não recebe campo. O resultado é o run_id e a hora, ou o motivo da pausa.
7- (retirada em 10/12/2026) compras.gravar gravava na tabela antiga compra as compras que o laço do PNCP leu. O laço
   deixou de chamá-la, porque a tabela publicacao (operação 8) guarda as mesmas compras.
8- publicacoes.gravar: {"publicacoes": [...]}, as compras que o laço do PNCP leu, na tabela única publicacao (migração 0006), com os
   campos de contato.publicacao.CAMPOS, até 500 por pedido, numa transação. O resultado é {"gravadas": n}.
9- leituras.gravar: {"leituras": [...]}, as linhas do registro de leitura (a tabela progresso_da_leitura_por_data_e_fonte), com os campos de
   contato.publicacao.CAMPOS_LEITURA. O banco conta as publicações gravadas de cada dia na hora de escrever, e o
   resultado é {"leituras": [...]}, com as linhas como ficaram.
10- leituras.ler: {"fonte": ..., "lista": ..., "desde": "AAAA-MM-DD"}, e o resultado é {"leituras": [...]}, as linhas
   do registro daquela fonte e daquela lista do dia pedido em diante. É por ela que o leitor acha o dia incompleto.
11- contratos_potenciais.listar: {"produto": ..., "depois_de": [...], "limite": n}, os três opcionais. Só lê: devolve
   {"linhas": [...], "proxima": ...}, uma linha por publicação e produto marcado (contato/contrato_potencial.py), com o
   produto, o termo que marcou, o órgão, o objeto, o valor e a vigência. proxima entra como depois_de na página seguinte.
12- contratos_potenciais.contar: sem campos. Só lê: quantas publicações a base tem por etapa e por tipo de documento, e
   quantos contratos potenciais há por produto.
13- (retirada em 10/12/2026) compras.comparar_com_publicacao comparava a tabela antiga compra com a publicacao. Ela
   saiu com a migração 0011, que apaga a tabela antiga.
14- situacao_do_orgao.consultar: {"produto", "situacao", "tipo_de_orgao", "cnpj", "ibge", "uf", "prioridade_baixa",
   "depois_de", "limite"}, todos opcionais. Só lê: uma linha por órgão e por produto que a empresa vende àquele tipo de
   órgão, com uma de seis situações (tem, vence, comprando_agora, contrato_vencido, sem_evidencia, nao_lido_ainda), as
   publicações que a explicam, quem assinou e quais fontes já foram lidas (contato/situacao.py). O contrato com
   evidência pacote, sem_ia ou servico_de_gente não define a situação e, enquanto vale, volta em criterio_de_prioridade_baixa. proxima
   entra como depois_de.
15- situacao_do_orgao.contar: sem campos. Só lê: quantos órgãos estão em cada situação, por produto e tipo de órgão.
16- prorrogacoes.a_conferir: {"fonte": ..., "conferidas_antes_de": ..., "limite": n}, os dois últimos opcionais. Só lê:
   os contratos marcados com produto, perto do fim da vigência ou vencidos há no máximo 12 meses, que pedem releitura
   (contato/prorrogacao.py), e em recusados os que o Portal recusou em dois dias. Quem relê é carga_mapa/prorrogacao.py.
17- prorrogacoes.gravar: {"conferencias": [...]}, o que a releitura achou, até 500 por pedido, numa transação, na
   tabela publicacao, nas 5 colunas da conferência (migração 0013). O resultado é {"gravadas": n, "sem_publicacao": n}.
18- compras_abertas.a_conferir: {"fonte": ..., "limite": n}, o limite opcional. Só lê: as compras com marca de produto
   que ainda aceitam proposta e não estão canceladas, para a conferência diária reler a situação delas no Portal
   (contato/compra_aberta.py). A fila sai da compra gravada há mais tempo, que é o rodízio da conferência. O
   resultado é {"compras": [...], "total": n, "recusados": [...]}, a última com as que o Portal recusou em dois dias.
19- compras_abertas.gravar_situacao: {"situacoes": [...]}, a situação que o Portal mostrou na releitura, até 500 por
   pedido, numa transação curta. Troca só situacao, cancelada e atualizado_em da linha da compra, mudada ou não, e
   não apaga nem cria linha. O resultado é {"atualizadas": n, "sem_publicacao": n}.
20- contratos.atraso_de_publicacao: {"fonte": ..., "publicada_de": ..., "publicada_ate": ...}, os três opcionais. Só
   lê, sem trava de escrita: o histograma dos dias entre a assinatura e a publicação dos contratos de uma fatia de
   publicada_em (contato/medicao.py). Quem soma as fatias é scripts/mede_base.py.
21- orgaos_municipais.por_tipo: {"cnpj_de": ..., "cnpj_ate": ...}, os dois opcionais. Só lê, sem trava de escrita: os
   órgãos da esfera municipal de uma fatia de CNPJ, por poder e tipo, com contratos e contratos marcados por produto.
22- consulta.ler: {"sql": "..."}. Só lê: roda uma consulta escrita na hora, que comece por SELECT ou WITH, numa
   transação só de leitura que termina em ROLLBACK, com 10 segundos e 500 linhas de limite. Recusa comando duplo,
   comentário, gravação, a consulta que cita ou que leria pessoa ou porta (dado pessoal) e as funções que rodam SQL
   montado, travam o banco ou mexem na sessão (contato/consulta_livre.py). O resultado é {"colunas": [...],
   "linhas": [[...]], "total": n, "cortada": true ou false, "tabelas_lidas": [...]}.
23- orgaos.incluir_os_vindos_de_contrato: {"cnpj_de": ..., "cnpj_ate": ..., "so_contar": true ou false}, os três
   opcionais. Grava só na tabela orgao: o serviço de água e esgoto, a previdência municipal e o consórcio que têm
   publicação e faltam no cadastro entram com CNPJ, cidade, tipo e nome tirados da publicação
   (contato/orgao_vindo_do_contrato.py). Nunca regrava o órgão que já existe e não toca na publicacao. Com so_contar
   não grava nada. O resultado é {"incluidos": n, "por_tipo": {...}, "fora": {...}}.
24- orgaos.sem_publicacao_no_periodo_lido: {"tipo_de_orgao", "uf", "depois_de", "limite"}, todos opcionais. Só lê: os
   órgãos do cadastro sem nenhuma publicação nos 12 meses lidos, com a frase "nada nos 12 meses lidos" ou "ainda não
   lido" em cada um, o total e a divisão por tipo (contato/orgao_sem_publicacao.py). proxima entra como depois_de.
25- consorcios.gravar_cidades: {"linhas": [...]}, até 5.000 pares consórcio e cidade por pedido, numa transação, na
   tabela cidades_que_compoem_cada_consorcio (contato/cidades_do_consorcio.py). Cada par tem cnpj_do_consorcio,
   ibge_da_cidade, de_onde_veio (contrato_de_rateio_no_tce_mg ou outro_contrato_no_tce_mg) e contrato_mais_recente_em
   (opcional). O par cujo consórcio não está em orgao, cujo CNPJ está em orgao com outro tipo ou cuja cidade não está em
   municipio fica de fora e é contado. O par que já existe só muda para o rateio e para a data mais recente. O resultado
   é {"gravadas": n, "atualizadas": n, "ja_estavam_iguais": n, "consorcio_fora_do_cadastro": n,
   "nao_e_consorcio_no_cadastro": n, "cidade_fora_do_mapa": n, "consorcios_fora_do_cadastro": [...]}.
26- consorcios.cidades_de_um_consorcio: {"cnpj": ...}. Só lê: as cidades que compõem o consórcio, com de onde cada
   ligação veio e se a sede (orgao.ibge) está entre elas.
27- consorcios.de_uma_cidade: {"ibge": ...}. Só lê: os consórcios que a cidade compõe, com a sede de cada um.
28- consorcios.contar_cidades_conhecidas: sem campos. Só lê: quantos consórcios do cadastro têm cidade conhecida, quantos
   não têm, quantos são de Minas, quantos têm duas cidades ou mais e a sede entre elas, e os pares por fonte.
29- consorcios.gravar_cidades_pelo_portal: {"publicada_de": ..., "publicada_ate": ..., "so_contar": true ou false}, os
   três opcionais. Grava só em cidades_que_compoem_cada_consorcio, numa transação, os pares que a própria tabela
   publicacao prova numa fatia de publicada_em (de inclusive, ate exclusive, datas AAAA-MM-DD): a cidade (esfera M) que
   publicou no Portal Nacional contrato ou empenho com um consórcio do cadastro como fornecedor compõe o consórcio, com
   "rateio" no objeto dando contrato_de_rateio_no_portal e o resto outro_contrato_no_portal
   (contato/cidades_do_consorcio.py, gravar_pelo_portal). Mesma regra de força e de data de gravar_cidades. A tabela
   inteira passa do teto, então quem chama fatia (a carga mensal chama em fatias de 15 dias nos últimos 12 meses). Com
   so_contar não grava nada. O resultado é {"fatia": {...}, "gravou": bool, "contratos_lidos": n, "pares": n,
   "consorcios": n, "por_fonte": {...}, "cidade_fora_do_mapa": n, "gravadas": n, "atualizadas": n, "ja_estavam_iguais": n}.
30- contratos_do_tribunal.gravar: {"contratos": [...], "cidades_fechadas": [...]}, os contratos lidos do arquivo do
   Tribunal de Contas de Minas (contato/tce_mg.py), até 500 por pedido, numa transação, na tabela
   contrato_do_tribunal_de_contas_de_minas (migração 0019). O CNPJ do órgão é preenchido pela tabela orgao, e cada
   cidade fechada vira uma linha de progresso_da_leitura_por_data_e_fonte (fonte tce_mg, lista contrato/<ano>, pedaço
   = IBGE). O resultado é {"gravadas": n, "com_cnpj_do_orgao": m, "cidades_fechadas": k}.
31- contratos.comparar_entre_fontes: {"fonte": ..., "outra_fonte": ..., "limite": n, "depois_de": ...,
   "so_suspeitos": true, "refazer": false, "refazer_resultado": null}, todos opcionais. É a peça única da comparação
   entre fontes (contato/comparacao_entre_fontes.py, 15/12/2026), no lugar de
   contratos_do_tribunal.comparar_com_o_portal, que saiu. Compara uma fatia dos contratos de uma fonte com os da outra
   fonte do par, pelos campos da tabela comum publicacao, e grava o resultado de cada um em
   comparacao_do_contrato_com_outra_fonte. Sem fonte e sem
   outra_fonte passa por todos os pares da lista (a chamada do relógio), e no lugar que sobra procura de novo os
   suspeitos que saíram como nao_tem há mais de um dia. Os contratos suspeitos de produto nosso (os de
   contrato_potencial) vêm na frente, e o resto da fonte só entra com so_suspeitos = false, a partir de depois_de. Com
   cnpjs (e ibge, para o contrato sem CNPJ de órgão) a fatia passa só pelos contratos de um cliente, suspeitos ou não, por
   posição, pegando só os que estão sem resultado (passo 7 do piloto de compras, 18/12/2026; pede o par). Com
   refazer_resultado (tem, nao_tem ou orgao_sem_cnpj) a fatia passa só pelos contratos que já saíram com aquele
   resultado e que são suspeitos ou têm a cópia suspeita, por posição. O resultado traz as contagens (comparadas, tem,
   nao_tem, orgao_sem_cnpj, mesmo_valor, mesmo_objeto), quantos lidos ficaram para a chamada seguinte,
   suspeitos_por_comparar, proxima e por_par. As contagens saem também numa linha do log da função, porque o relógio da
   comparação não guarda a resposta.
32- classificacoes.gravar: {"classificacoes": [...]}, o que a leitura do objeto achou em cada contrato potencial, até
   500 por pedido, numa transação, com teto de 10 segundos por comando, na tabela classificacao_do_contrato_potencial
   (migração 0021, contato/classificacao_do_contrato.py). Cada item traz fonte, chave_origem, produto, termo,
   classificacao (produto_nosso, modulo, servico_de_pessoas ou fora), em_duvida, classificada_por, versao_do_criterio
   (uma versão de contato/criterio_da_classificacao.py), origem (de onde a resposta veio, migração 0022) e motivo. O item
   que já existe é regravado, e é assim que a classificação final troca a dúvida. O resultado é
   {"gravadas": n, "sem_publicacao": n}.
33- classificacoes.sem_resposta: {"depois_de": [...], "limite": n}, os dois opcionais. Só lê: uma página (até 500) dos
   pares de publicação e produto que o termo de busca achou e que ainda não têm resposta com a versão vigente do
   critério, com o texto e a versão do critério (contato/classificacao_do_contrato.py, sem_resposta). É a entrada da
   leitura diária pelo modelo da nuvem (carga_mapa/leitura_do_modelo.py). O resultado traz pares, proxima (que entra
   como depois_de) e, na primeira página, a conta de todos os pares sem resposta e, em fora_da_fila, quantos pares
   ficaram fora: os repetidos em outra fonte, os que esperam a comparação e os que a comparação não julga.
34- classificacoes.gravar_do_modelo: {"versao_do_criterio": v, "respostas": [...]}, até 500 respostas do modelo da
   nuvem, cada uma com fonte, chave_origem, produto, termo, categoria (uma das seis do critério, ou nula quando o
   modelo não decidiu), duvida e motivo. Grava com a origem modelo_da_nuvem, a resposta sem categoria entra como
   dúvida, e o par que já tem resposta com a mesma versão fica como está. O resultado é
   {"gravadas": n, "em_duvida": n, "ja_tinham_resposta": n, "sem_publicacao": n, "versao_do_criterio": v}.
35- classificacoes.duvidas_abertas: {"limite": n, "depois_de": [...]}, os dois opcionais. Uma página dos contratos que
   o modelo leu e deixou em dúvida, no formato do lote que a pessoa relê com o modelo dela, com a versão e o texto do
   critério (contato/duvidas_da_classificacao.py, abertas). Só leitura.
36- classificacoes.resolver_duvidas: {"respostas": [...]}, até 500 respostas da pessoa no formato que ela já usou. A
   resposta entra pela mesma gravação da operação 32, com a origem pessoa_com_modelo_forte, só no par que já está na
   tabela, e a operação devolve a linha como estava antes (contato/duvidas_da_classificacao.py, resolver).
37- classificacoes.com_resposta: {"limite": n}, opcional, até 100. Só lê: a amostra do ensaio da leitura pelo modelo
   (carga_mapa/leitura_do_modelo.py, ensaio), com os pares que já têm resposta na versão vigente do critério, a
   resposta que está no banco e a régua de cada produto (contato/classificacao_do_contrato.py, com_resposta).
38- classificacoes.duvidas_para_o_modelo_forte: {"limite": n}, opcional, até 500. Só lê: a fila da segunda leitura, com
   os pares em dúvida na versão vigente que o modelo forte ainda não leu e que nenhuma pessoa respondeu
   (contato/classificacao_do_contrato.py, duvidas_para_o_modelo_forte).
39- classificacoes.gravar_do_modelo_forte: {"versao_do_criterio": v, "respostas": [...]}, até 500 respostas do modelo
   forte, no formato da operação 34. Só troca a linha que ainda está na fila da operação 38, e grava o modelo em
   classificada_por e a origem modelo_forte (contato/classificacao_do_contrato.py, gravar_do_modelo_forte).
40- classificacoes.lidas_pelo_modelo_forte: {"limite": n}, opcional, até 100. Só lê: a amostra do ensaio em lote
   (carga_mapa/ensaio_em_lote.py), com os pares que o modelo forte já leu na versão vigente, na proporção real entre
   os que ele resolveu e os que ele deixou em dúvida, na ordem do md5 da chave, com a resposta do banco e a régua
   (contato/classificacao_do_contrato.py, lidas_pelo_modelo_forte).
41- situacao_do_orgao.orgaos_com_potencial: {"depois_de": cnpj, "limite": n, "so_com_contrato_ou_compra": true ou
   false}, os três opcionais. Só lê: uma página dos órgãos com potencial de compra, uma linha por órgão do mapa que
   ainda não tem pelo menos um dos produtos vendidos ao tipo dele, com os produtos que faltam e, dentro deles, os que
   têm contrato vencido, contrato que vence em até 120 dias, compra aberta e contrato em dúvida. A regra é a da
   consulta da situação (contato/situacao.py, ainda_nao_tem e orgaos_com_potencial). A página lê até 2.000 órgãos do
   mapa, e proxima entra como depois_de. Quem chama é a rodada que escreve a aba "Órgãos com potencial" da planilha
   (carga_mapa/orgaos_com_potencial.py).
42- contratos_do_tribunal.levar_para_a_tabela_comum: {"depois_de": chave, "limite": n}, os dois opcionais, até 500.
   Leva uma fatia dos contratos da tabela do arquivo do Tribunal para a tabela comum publicacao, com a fonte na
   linha, e o resultado da comparação deles para comparacao_do_contrato_com_outra_fonte (migração 0023), sem reler
   arquivo (contato/tce_mg.py, levar_para_a_tabela_comum). Desde 15/12/2026 a operação 30 já leva cada contrato que
   grava, e esta serve para os que entraram antes. O resultado é {"levados": n, "comparacoes": m, "proxima": chave}.
43- contratos.contar_por_fonte: {"fonte": texto, "depois_de": posição, "limite": n}, os três opcionais. Só lê, uma
   fatia por pedido: as linhas da publicacao por fonte e por etapa, e as comparações entre fontes por resultado
   (contato/contrato_entre_fontes.py, contar). A leitura anda pela chave primária, em lotes de limite linhas (5.000
   quando não vem), e a resposta traz `proxima`, que volta no depois_de do pedido seguinte e é nula no fim. Quem pede
   soma as fatias (contato/contagem_em_fatias.py). É a prova de que os contratos de uma fonte chegaram à tabela comum.
44- termos_do_contrato.gravar: {"termos": [...], "so_o_que_mudou": bool (opcional)}, até 500. Grava ou troca os
   aditivos, as rescisões e as apostilas de contrato de qualquer fonte na tabela termo_do_contrato (migrações 0024 e
   0033), com a fonte na linha. A apostila não mexe no contrato. Na mesma transação liga cada aditivo e cada rescisão ao contrato dele que já está na publicacao: o fim pelos aditivos (a maior data), a contagem de aditivos, se
   foi rescindido e a data da rescisão, com os termos de todos os anos (contato/termo_do_contrato.py, gravar). O termo
   sem contrato na base fica gravado. Com so_o_que_mudou, o termo igual ao da tabela não é gravado e conta em iguais. O
   resultado é {"gravados": n, "iguais": i, "aditivos": a, "rescisoes": r, "apostilas": p, "com_data": d,
   "sem_contrato_na_hora": s, "contratos_ligados": c, "linhas_de_aditivo_encerradas": e}. O termo que muda de contrato
   refaz os dois, e a linha que só existia por causa dele (operação 48) e ficou sem termo é encerrada, sem ser apagada.
45- termos_do_contrato.contar: {"fonte": texto, "data_nova_depois_de": data, "depois_de": posição, "limite": n}, os
   quatro opcionais. Só lê, uma fatia por pedido, com `proxima` como na operação 43: por fonte e por tipo, quantos
   termos acham o contrato na publicacao, quantos não acham e quantos trazem data (contato/termo_do_contrato.py,
   contar).
46- contratos_do_tribunal.contar_termos: {"data_nova_depois_de": data, "depois_de": posição, "limite": n}, os três
   opcionais. Só lê, uma fatia por pedido, com `proxima` como na operação 43: a contagem da operação 45 para a fonte
   do leitor do Tribunal e, dos aditivos com contrato, quantos o acham no pacote do mesmo ano e quantos
   só no de outro ano (contato/tce_mg.py, contar_termos).
47- situacao_do_orgao.contratos_por_fonte: sem campos. Só lê: quantos contratos da conferência de vencimento cada
   fonte tem em tem, vence e contrato_vencido, com o par de cópias ligadas contado uma vez (contato/situacao.py,
   contratos_por_fonte). É a prova de que o contrato de outra fonte chegou à conferência.
48- termos_do_contrato.gravar_contratos_sem_o_original: {"contratos": [...]}, até 500. Faz contar como contrato ativo,
   na mesma tabela publicacao, o contrato que a fonte só cita em aditivo. Quem decide são os termos dele que já estão
   na tabela (operação 44): a maior data nova de fim tem de ser de hoje em diante, e a rescisão encerra. A coluna tipo
   fica com "aditivo sem o contrato original", o texto do aditivo passa pela mesma busca por palavras, e o contrato que
   já tem o original na tabela nunca é tocado (contato/termo_do_contrato.py, gravar_contratos_sem_o_original). O
   resultado é {"recebidos": n, "gravados": g, "com_texto": t, "com_cnpj_do_orgao": c, "sem_termo": s,
   "ja_tinham_o_original": o, "sem_data_de_hoje_em_diante": d, "encerrados_pela_rescisao": r, "achados_da_busca": a,
   "erro_da_busca": null ou o erro}.
49- contratos_do_tribunal.preencher_unidade: {"contratos": [{"numero_sequencial_no_tribunal", "unidade_codigo",
   "unidade"}, ...]}, até 500. Preenche a unidade (a secretaria) dos contratos que já estavam na tabela do arquivo do
   Tribunal sem ela, só onde o código ainda é nulo, sem criar linha e sem tocar a publicacao (contato/tce_mg.py,
   preencher_unidade). Quem chama é o comando preencher-unidade, à mão, para as cidades pedidas. O resultado é
   {"recebidos": n, "preenchidos": m}.
50- contratos.ler_do_cliente: {"cnpjs": [...], "ibge": "...", "depois_de": posição, "limite": n}, só cnpjs é obrigatório.
   Só lê (contato/contratos_do_cliente.py, 18/12/2026): uma página dos contratos de qualquer fonte cujo órgão está na
   lista de CNPJs (ou veio sem CNPJ e é da cidade do ibge), com a secretaria, o fim da vigência corrigido pelos aditivos
   e o link da fonte, e depois as ligações entre cópias do mesmo contrato. É o que a cópia noturna do piloto de compras
   chama. O resultado é {"contratos": [...], "ligacoes": [...], "proxima": ...}.
51- contratos_do_tribunal.preencher_a_unidade: {"ibge": "7 dígitos", "depois_de": chave, "limite": n}, só ibge é
   obrigatório, limite até 500. Leva unidade_codigo e unidade da tabela do arquivo do Tribunal para a publicacao, nas
   linhas da fonte tce_mg daquela cidade e só onde o valor difere (contato/tce_mg.py, preencher_a_unidade). Só essas
   duas colunas mudam: nada passa pela marca de produto nem pelos termos, atualizado_em não muda, nenhuma linha é criada
   ou apagada e arquivo sem código de unidade não apaga a que a publicacao tem. O resultado é {"mudadas": n, "lidas": k,
   "proxima": chave ou null, "completo": bool, "sem_par_no_arquivo": n quando completo}. Repetir o pedido muda 0.
52- compras_parecidas.buscar: {"objeto": texto, "limite": n, "primeiro_ano": ano}, só objeto é obrigatório. Só lê
   (contato/compra_parecida_na_captacao.py, item 0.1.12, 20/12/2026): as compras e os contratos do portal que a publicacao
   já guarda e que se parecem com o objeto, pelas palavras guardadas na tabela da migração 0029 e pela mesma nota da busca de dentro
   (limiar 0,300, radical sozinho valendo metade), em três grupos (Minas, o resto do país e os órgãos federais), até
   `limite` por grupo (padrão 5), de `primeiro_ano` (padrão 2024) em diante. Cada linha traz objeto, órgão, cidade, valor,
   data, nota e a chave para baixar os arquivos no portal. O resultado é {"compras": [...], "tempos_ms": {...}, ...}.
53- compras.ler_do_cliente: {"parte": "compras" ou "de_fora", "cnpjs": [...], "ibge": "...", "depois_de": posição, "limite": n}, só
   parte e cnpjs são obrigatórios (o ibge é obrigatório na parte de_fora). Só lê (contato/compras_do_cliente.py, item 0.1.14,
   20/12/2026): uma página das compras do portal federal (fonte pncp, etapa compra) que a lista da captação já guarda, as dos
   órgãos da lista de CNPJs (parte compras) ou as da cidade do ibge que são de órgão fora dela (parte de_fora, para a rotina da
   noite achar o órgão que faltava). É o que a cópia noturna do piloto de compras chama. O resultado é {"parte": ..., "compras":
   [...], "proxima": ...}.
54- contratos.da_empresa_em_outros_orgaos: {"cnpj": ..., "orgaos": [CNPJs], "ibge": "..."}, os três obrigatórios. Só lê
   (contato/contratos_da_empresa.py, item 4.3, 23/12/2026): os 100 contratos mais novos da empresa, de qualquer fonte, fora os dos órgãos
   da lista, pelo índice da migração 0035. Sem o índice ela recusa. O resultado é {"contratos": [...], "ha_mais": bool,
   "guardados": {"desde", "faltam_de", "faltam_ate"}}.
55- runs.abrir: {"programa": ..., "run_id": ...}. Grava a linha "rodando" da rodada de um programa agendado (item 0.1.18, 23/12/2026,
   contato/registro.py) e, antes, fecha como falha a linha presa em rodando por mais do dobro do tempo máximo do programa dela.
56- runs.fechar: {"run_id": ..., "estado": "ok" ou "falhou", "lidas": n, "gravadas": n, "tentativas": n, "erro": texto}, só os dois
   primeiros obrigatórios. Fecha a linha da rodada com as contagens. Quem chama as duas é carga_mapa/rodada.py.
57- publicacoes.anotar_recusa: {"fonte": ..., "chave_origem": ..., "motivo": texto, "seguida": bool}, a última opcional. Marca mais uma
   recusa do Portal na linha da publicação (contato/fila_de_releitura.py, migração 0036, 25/12/2026), e as filas das operações 16 e 18
   põem o recusado no fim. Repetir a chamada não conta de novo. O resultado é {"antes": a marca que ela tinha, "recusa": a nova}.
"""
from __future__ import annotations

import json
import re
import sys
import time
import uuid

from contato import (
    __version__,
    cidades_do_consorcio,
    comparacao_entre_fontes,
    compras_do_cliente,
    contrato_entre_fontes,
    contratos_da_empresa,
    contratos_do_cliente,
    termo_do_contrato,
    classificacao_do_contrato,
    compra_aberta,
    compra_parecida_na_captacao,
    config,
    consulta_livre,
    contrato_potencial,
    db,
    duvidas_da_classificacao,
    fila_de_releitura,
    medicao,
    orgao_sem_publicacao,
    orgao_vindo_do_contrato,
    prorrogacao,
    publicacao,
    registro,
    situacao,
    tce_mg,
    toque,
)
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao

OPERACOES = ("catalogo", "ping", "runs.gasto_hoje", "runs.gravar", "runs.ler", "batimento",
             "publicacoes.gravar", "leituras.gravar", "leituras.ler", "contratos_potenciais.listar",
             "contratos_potenciais.contar", "situacao_do_orgao.consultar",
             "situacao_do_orgao.contar", "situacao_do_orgao.contratos_por_fonte",
             "situacao_do_orgao.orgaos_com_potencial", "prorrogacoes.a_conferir", "prorrogacoes.gravar", "compras_abertas.a_conferir",
             "compras_abertas.gravar_situacao", "contratos.atraso_de_publicacao", "orgaos_municipais.por_tipo",
             "contratos.contar_por_termo", "consulta.ler", "orgaos.incluir_os_vindos_de_contrato",
             "orgaos.sem_publicacao_no_periodo_lido", "consorcios.gravar_cidades", "consorcios.cidades_de_um_consorcio",
             "consorcios.de_uma_cidade", "consorcios.contar_cidades_conhecidas", "consorcios.gravar_cidades_pelo_portal",
             "contratos_do_tribunal.gravar", "contratos.comparar_entre_fontes", "classificacoes.gravar",
             "classificacoes.sem_resposta", "classificacoes.gravar_do_modelo",
             "classificacoes.duvidas_abertas", "classificacoes.resolver_duvidas", "classificacoes.com_resposta",
             "classificacoes.duvidas_para_o_modelo_forte", "classificacoes.gravar_do_modelo_forte",
             "classificacoes.lidas_pelo_modelo_forte", "contratos_do_tribunal.levar_para_a_tabela_comum",
             "contratos.contar_por_fonte", "termos_do_contrato.gravar", "termos_do_contrato.contar",
             "termos_do_contrato.gravar_contratos_sem_o_original",
             "contratos_do_tribunal.contar_termos", "contratos_do_tribunal.preencher_unidade", "contratos.ler_do_cliente",
             "contratos_do_tribunal.preencher_a_unidade", "compras_parecidas.buscar", "compras.ler_do_cliente",
             "contratos.da_empresa_em_outros_orgaos", "runs.abrir", "runs.fechar", "publicacoes.anotar_recusa")
_FILTROS_DA_SITUACAO = ("produto", "situacao", "tipo_de_orgao", "cnpj", "ibge", "uf", "prioridade_baixa", "depois_de",
                        "limite")
JOB_BATIMENTO = "vazio"  # o mesmo job do launchd (contato/jobs/vazio.py), para a visão heartbeat seguir a mesma série
_PADRAO_TABELA = re.compile(r"^\s*CREATE TABLE (?:IF NOT EXISTS )?([a-z_][a-z0-9_]*)", re.MULTILINE | re.IGNORECASE)
_PADRAO_VISAO = re.compile(r"^\s*CREATE (?:OR REPLACE )?VIEW ([a-z_][a-z0-9_]*)", re.MULTILINE | re.IGNORECASE)
_PADRAO_APAGA_VISAO = re.compile(r"^\s*DROP\s+VIEW\s+(?:IF\s+EXISTS\s+)?(\w+)", re.IGNORECASE | re.MULTILINE)
_PADRAO_APAGA = re.compile(r"^\s*DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(\w+)", re.IGNORECASE | re.MULTILINE)
_PADRAO_RENOMEIA = re.compile(r"^\s*ALTER\s+TABLE\s+(\w+)\s+RENAME\s+TO\s+(\w+)", re.IGNORECASE | re.MULTILINE)

TOQUE = {"op": "toque"}      # o das cópias acordadas, de 5 em 5 minutos (contato/copias_do_sentido.py): a aba Fornecedores espera por esta função
CONEXAO_PARADA_S = 240
_conexao: db.Conexao | None = None
_usada_em = 0.0


def esperado() -> tuple[list[str], list[str]]:
    """As tabelas e as visões que as migrações do pacote criam, na ordem dos arquivos. A visão que uma migração mais nova
    recria (a destino, na 0002) conta uma vez só, e a tabela ou a visão que uma migração mais nova apaga (a compra, na
    0011, e as 10 tabelas vazias com a visão gargalo, na 0012) sai. A tabela que uma migração mais nova renomeia (as
    cinco da 0014) conta pelo nome novo. A tabela de trabalho que a própria migração cria e apaga no fim (a cópia ordenada da 0029)
    não conta."""
    tabelas: list[str] = []
    visoes: list[str] = []
    for _, _, arquivo in db.listar_migracoes():
        sql = arquivo.read_text(encoding="utf-8")
        apagadas = set(_PADRAO_APAGA.findall(sql))
        tabelas = [nome for nome in tabelas if nome not in apagadas]
        visoes_apagadas = set(_PADRAO_APAGA_VISAO.findall(sql))
        visoes = [nome for nome in visoes if nome not in visoes_apagadas]
        renomeadas = dict(_PADRAO_RENOMEIA.findall(sql))
        tabelas = [renomeadas.get(nome, nome) for nome in tabelas]
        criadas = {m.group(1): m.start() for m in _PADRAO_TABELA.finditer(sql)}
        de_trabalho = {m.group(1) for m in _PADRAO_APAGA.finditer(sql) if m.group(1) in criadas and m.start() > criadas[m.group(1)]}
        tabelas += [nome for nome in _PADRAO_TABELA.findall(sql) if nome not in de_trabalho]
        visoes += _PADRAO_VISAO.findall(sql)
    return list(dict.fromkeys(tabelas)), list(dict.fromkeys(visoes))


def catalogo(con: db.Conexao) -> dict:
    tabelas_esperadas, visoes_esperadas = esperado()
    tabelas = db.tabelas(con)
    visoes = db.visoes(con)
    endereco = con.execute("SELECT inet_client_addr() AS cliente").fetchone()["cliente"]
    achadas_t = [nome for nome in tabelas_esperadas if nome in tabelas]
    achadas_v = [nome for nome in visoes_esperadas if nome in visoes]
    return {
        "tabelas": tabelas,
        "visoes": visoes,
        "tabelas_das_migracoes": f"{len(achadas_t)} de {len(tabelas_esperadas)}",
        "visoes_das_migracoes": f"{len(achadas_v)} de {len(visoes_esperadas)}",
        "faltam": sorted(set(tabelas_esperadas + visoes_esperadas) - set(achadas_t + achadas_v)),
        "versao_esquema": db.versao_atual(con),
        "endereco_cliente": None if endereco is None else str(endereco),
    }


def batimento(con: db.Conexao) -> dict:
    """Uma linha do job vazio em historico_de_execucao_dos_programas_com_custo_e_erro, já com estado ok, ou nada quando a instância está pausada."""
    motivo = db.pausado(con)
    if motivo is not None:
        return {"gravado": False, "pausado": motivo, "run_id": None}
    run_id = uuid.uuid4().hex
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute(
            "INSERT INTO historico_de_execucao_dos_programas_com_custo_e_erro (job, run_id, versao, inicio, fim, estado, itens) VALUES (%s, %s, %s, %s, %s, 'ok', 0)",
            (JOB_BATIMENTO, run_id, f"v{__version__}", agora, agora),
        )
    return {"gravado": True, "pausado": None, "run_id": run_id, "job": JOB_BATIMENTO, "hora": agora}


def _sem_argumentos(op: str, argumentos: dict) -> None:
    if argumentos:
        raise EventoInvalido(f"{op} nao recebe campos, e vieram {sorted(argumentos)}")


def executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    if op == "runs.gravar":
        return registro.gravar(con, argumentos)
    if op == "runs.abrir":
        if set(argumentos) != {"programa", "run_id"}:
            raise EventoInvalido("runs.abrir recebe programa e run_id")
        return registro.abrir_rodada(con, argumentos["programa"], argumentos["run_id"])
    if op == "runs.fechar":
        if not {"run_id", "estado"} <= set(argumentos) <= {"run_id", "estado", "lidas", "gravadas", "tentativas", "erro"}:
            raise EventoInvalido("runs.fechar recebe run_id e estado e, se quiser, lidas, gravadas, tentativas e erro")
        return registro.fechar_rodada(con, **argumentos)
    if op == "runs.ler":
        if set(argumentos) != {"run_id"}:
            raise EventoInvalido("runs.ler recebe so o campo run_id")
        return registro.ler(con, argumentos["run_id"])
    if op == "publicacoes.gravar":
        # marcar é opcional e só vem como false, quando a chave CARGA_GRAVA_MARCA do laço está desligada. Sem o campo a
        # marca de produto é gravada junto, e a falha dela volta em erro_marca sem impedir a publicação.
        if not {"publicacoes"} <= set(argumentos) <= {"publicacoes", "marcar"}:
            raise EventoInvalido("publicacoes.gravar recebe so o campo publicacoes (e o campo marcar, opcional)")
        marcar = argumentos.get("marcar", True)
        if not isinstance(marcar, bool):
            raise EventoInvalido("publicacoes.gravar: marcar tem de ser true ou false")
        resultado = publicacao.gravar_com_marca(con, argumentos["publicacoes"], marcar)
        if resultado["erro_marca"]:
            print(f"[contato-banco] publicacoes.gravar: a marca de produto falhou: {resultado['erro_marca']}",
                  file=sys.stderr, flush=True)
        return resultado
    if op == "publicacoes.anotar_recusa":
        if not {"fonte", "chave_origem", "motivo"} <= set(argumentos) <= {"fonte", "chave_origem", "motivo", "seguida"}:
            raise EventoInvalido("publicacoes.anotar_recusa recebe fonte, chave_origem e motivo, e seguida opcional")
        return fila_de_releitura.anotar_recusa(con, **argumentos)
    if op == "leituras.gravar":
        if set(argumentos) != {"leituras"}:
            raise EventoInvalido("leituras.gravar recebe so o campo leituras")
        return {"leituras": publicacao.gravar_leituras(con, argumentos["leituras"])}
    if op == "leituras.ler":
        if set(argumentos) != {"fonte", "lista", "desde"}:
            raise EventoInvalido("leituras.ler recebe so os campos fonte, lista e desde")
        return {"leituras": publicacao.ler_leituras(con, argumentos["fonte"], argumentos["lista"], argumentos["desde"])}
    if op == "contratos_potenciais.listar":
        if not set(argumentos) <= {"produto", "depois_de", "limite"}:
            raise EventoInvalido("contratos_potenciais.listar recebe so os campos produto, depois_de e limite")
        return contrato_potencial.listar(con, argumentos.get("produto"), argumentos.get("depois_de"),
                                         argumentos.get("limite"))
    if op == "situacao_do_orgao.consultar":
        if not set(argumentos) <= set(_FILTROS_DA_SITUACAO):
            raise EventoInvalido("situacao_do_orgao.consultar recebe so os campos " + ", ".join(_FILTROS_DA_SITUACAO))
        return situacao.consultar(con, **argumentos)
    if op == "prorrogacoes.a_conferir":
        if not {"fonte"} <= set(argumentos) <= {"fonte", "conferidas_antes_de", "limite", "orgaos_do_cliente"}:
            raise EventoInvalido("prorrogacoes.a_conferir recebe o campo fonte, e conferidas_antes_de, limite e orgaos_do_cliente opcionais")
        return prorrogacao.a_conferir(con, argumentos["fonte"], argumentos.get("conferidas_antes_de"),
                                      argumentos.get("limite"), argumentos.get("orgaos_do_cliente"))
    if op == "prorrogacoes.gravar":
        if set(argumentos) != {"conferencias"}:
            raise EventoInvalido("prorrogacoes.gravar recebe so o campo conferencias")
        return prorrogacao.gravar(con, argumentos["conferencias"])
    if op == "compras_abertas.a_conferir":
        if not {"fonte"} <= set(argumentos) <= {"fonte", "limite"}:
            raise EventoInvalido("compras_abertas.a_conferir recebe o campo fonte, e limite opcional")
        return compra_aberta.a_conferir(con, argumentos["fonte"], argumentos.get("limite"))
    if op == "compras_abertas.gravar_situacao":
        if set(argumentos) != {"situacoes"}:
            raise EventoInvalido("compras_abertas.gravar_situacao recebe so o campo situacoes")
        return compra_aberta.gravar_situacao(con, argumentos["situacoes"])
    if op == "contratos.atraso_de_publicacao":
        if not set(argumentos) <= {"fonte", "publicada_de", "publicada_ate"}:
            raise EventoInvalido("contratos.atraso_de_publicacao recebe so fonte, publicada_de e publicada_ate")
        return medicao.atraso_de_publicacao(con, **argumentos)
    if op == "orgaos_municipais.por_tipo":
        if not set(argumentos) <= {"cnpj_de", "cnpj_ate"}:
            raise EventoInvalido("orgaos_municipais.por_tipo recebe so cnpj_de e cnpj_ate")
        return medicao.orgaos_municipais_por_tipo(con, **argumentos)
    if op == "contratos.contar_por_termo":
        # Só lê: conta, numa fatia de chave_origem, os contratos que cada termo de busca acha, com exemplos sorteados.
        if not set(argumentos) <= {"fonte", "chave_de", "chave_ate", "depois_de", "semente", "catalogo", "maximo"}:
            raise EventoInvalido("contratos.contar_por_termo recebe so fonte, chave_de, chave_ate, depois_de, semente, "
                                 "catalogo e maximo")
        return medicao.termos_nos_contratos(con, **argumentos)
    if op == "consulta.ler":
        # Só lê: a consulta escrita na hora, com as travas de contato/consulta_livre.py.
        if set(argumentos) != {"sql"}:
            raise EventoInvalido("consulta.ler recebe so o campo sql")
        return consulta_livre.ler(con, argumentos["sql"])
    if op == "orgaos.incluir_os_vindos_de_contrato":
        # Grava só em orgao, e só a linha que falta: o órgão que já existe fica como está.
        if not set(argumentos) <= {"cnpj_de", "cnpj_ate", "so_contar"}:
            raise EventoInvalido("orgaos.incluir_os_vindos_de_contrato recebe so cnpj_de, cnpj_ate e so_contar")
        return orgao_vindo_do_contrato.incluir(con, **argumentos)
    if op == "orgaos.sem_publicacao_no_periodo_lido":
        if not set(argumentos) <= {"tipo_de_orgao", "uf", "depois_de", "limite"}:
            raise EventoInvalido("orgaos.sem_publicacao_no_periodo_lido recebe so tipo_de_orgao, uf, depois_de e limite")
        return orgao_sem_publicacao.listar(con, **argumentos)
    if op == "consorcios.gravar_cidades":
        # Grava só em cidades_que_compoem_cada_consorcio: orgao, municipio e publicacao não são tocadas.
        if set(argumentos) != {"linhas"}:
            raise EventoInvalido("consorcios.gravar_cidades recebe so o campo linhas")
        return cidades_do_consorcio.gravar(con, argumentos["linhas"])
    if op == "compras_parecidas.buscar":
        if "objeto" not in argumentos or not set(argumentos) <= {"objeto", "limite", "primeiro_ano", "registro"}:
            raise EventoInvalido("compras_parecidas.buscar recebe objeto e, se quiser, limite, primeiro_ano e registro")
        try:
            return compra_parecida_na_captacao.buscar(con, **argumentos)
        except (compra_parecida_na_captacao.EntradaInvalida, compra_parecida_na_captacao.BuscaMuitoLonga) as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "consorcios.cidades_de_um_consorcio":
        if set(argumentos) != {"cnpj"}:
            raise EventoInvalido("consorcios.cidades_de_um_consorcio recebe so o campo cnpj")
        return cidades_do_consorcio.cidades_de_um_consorcio(con, argumentos["cnpj"])
    if op == "consorcios.de_uma_cidade":
        if set(argumentos) != {"ibge"}:
            raise EventoInvalido("consorcios.de_uma_cidade recebe so o campo ibge")
        return cidades_do_consorcio.consorcios_de_uma_cidade(con, argumentos["ibge"])
    if op == "consorcios.gravar_cidades_pelo_portal":
        # Lê a publicacao numa fatia de publicada_em e grava só em cidades_que_compoem_cada_consorcio.
        if not set(argumentos) <= {"publicada_de", "publicada_ate", "so_contar"}:
            raise EventoInvalido("consorcios.gravar_cidades_pelo_portal recebe so publicada_de, publicada_ate e so_contar")
        return cidades_do_consorcio.gravar_pelo_portal(con, **argumentos)
    if op == "contratos_do_tribunal.gravar":
        if not {"contratos"} <= set(argumentos) <= {"contratos", "cidades_fechadas"}:
            raise EventoInvalido("contratos_do_tribunal.gravar recebe o campo contratos, e cidades_fechadas opcional")
        return tce_mg.gravar(con, argumentos["contratos"], argumentos.get("cidades_fechadas"))
    if op == "classificacoes.gravar":
        if set(argumentos) != {"classificacoes"}:
            raise EventoInvalido("classificacoes.gravar recebe so o campo classificacoes")
        return classificacao_do_contrato.gravar(con, argumentos["classificacoes"])
    if op == "classificacoes.sem_resposta":
        # Só lê: a fila da leitura diária pelo modelo da nuvem, uma página por pedido.
        if not set(argumentos) <= {"depois_de", "limite"}:
            raise EventoInvalido("classificacoes.sem_resposta recebe so depois_de e limite")
        return classificacao_do_contrato.sem_resposta(con, depois_de=argumentos.get("depois_de"),
                                                      limite=argumentos.get("limite"))
    if op == "classificacoes.gravar_do_modelo":
        if set(argumentos) != {"versao_do_criterio", "respostas"}:
            raise EventoInvalido("classificacoes.gravar_do_modelo recebe so versao_do_criterio e respostas")
        return classificacao_do_contrato.gravar_do_modelo(con, argumentos["versao_do_criterio"],
                                                          argumentos["respostas"])
    if op == "classificacoes.com_resposta":
        # Só lê: a amostra do ensaio da leitura pelo modelo, com a resposta que está no banco.
        if not set(argumentos) <= {"limite"}:
            raise EventoInvalido("classificacoes.com_resposta recebe so limite, opcional")
        return classificacao_do_contrato.com_resposta(con, limite=argumentos.get("limite"))
    if op == "classificacoes.duvidas_para_o_modelo_forte":
        if not set(argumentos) <= {"limite"}:
            raise EventoInvalido("classificacoes.duvidas_para_o_modelo_forte recebe so limite, opcional")
        return classificacao_do_contrato.duvidas_para_o_modelo_forte(con, limite=argumentos.get("limite"))
    if op == "classificacoes.gravar_do_modelo_forte":
        if set(argumentos) != {"versao_do_criterio", "respostas"}:
            raise EventoInvalido("classificacoes.gravar_do_modelo_forte recebe so versao_do_criterio e respostas")
        return classificacao_do_contrato.gravar_do_modelo_forte(con, argumentos["versao_do_criterio"],
                                                                argumentos["respostas"])
    if op == "classificacoes.lidas_pelo_modelo_forte":
        # Só lê: a amostra do ensaio em lote, com o que o modelo forte já respondeu.
        if not set(argumentos) <= {"limite"}:
            raise EventoInvalido("classificacoes.lidas_pelo_modelo_forte recebe so limite, opcional")
        return classificacao_do_contrato.lidas_pelo_modelo_forte(con, limite=argumentos.get("limite"))
    if op == "situacao_do_orgao.orgaos_com_potencial":
        if not set(argumentos) <= {"depois_de", "limite", "so_com_contrato_ou_compra"}:
            raise EventoInvalido("situacao_do_orgao.orgaos_com_potencial recebe so depois_de, limite e "
                                 "so_com_contrato_ou_compra, os tres opcionais")
        return situacao.orgaos_com_potencial(con, **argumentos)
    if op == "classificacoes.duvidas_abertas":
        if not set(argumentos) <= {"limite", "depois_de"}:
            raise EventoInvalido("classificacoes.duvidas_abertas recebe so limite e depois_de, os dois opcionais")
        return duvidas_da_classificacao.abertas(con, argumentos.get("limite"), argumentos.get("depois_de"))
    if op == "classificacoes.resolver_duvidas":
        if set(argumentos) != {"respostas"}:
            raise EventoInvalido("classificacoes.resolver_duvidas recebe so o campo respostas")
        return duvidas_da_classificacao.resolver(con, argumentos["respostas"])
    if op == "contratos.comparar_entre_fontes":
        if not set(argumentos) <= {"fonte", "outra_fonte", "limite", "depois_de", "so_suspeitos", "refazer",
                                   "refazer_resultado", "cnpjs", "ibge"}:
            raise EventoInvalido("contratos.comparar_entre_fontes recebe so fonte, outra_fonte, limite, depois_de, "
                                 "so_suspeitos, refazer, refazer_resultado, cnpjs e ibge, todos opcionais")
        def comparar() -> dict:
            return comparacao_entre_fontes.comparar(
                con, argumentos.get("fonte"), argumentos.get("outra_fonte"), limite=argumentos.get("limite"),
                depois_de=argumentos.get("depois_de"), so_suspeitos=argumentos.get("so_suspeitos", True),
                refazer=argumentos.get("refazer", False), refazer_resultado=argumentos.get("refazer_resultado"),
                cnpjs=argumentos.get("cnpjs"), ibge=argumentos.get("ibge"))

        # A chamada do relógio (só com o limite) é uma rodada de programa e deixa a linha dela. A da cópia noturna já está na linha da cópia.
        resultado = (registro.rodada_de_uma_vez(con, "carga-mapa-comparacao-entre-fontes", comparar, lambda r: (r["comparadas"], r["comparadas"]))
                     if set(argumentos) == {"limite"} else comparar())
        contagens = {campo: valor for campo, valor in resultado.items() if campo not in ("proxima", "por_par")}
        print(f"[contato-banco] {op}: {json.dumps(contagens)}", flush=True)  # a prova da rodada do relógio
        return resultado
    if op == "contratos_do_tribunal.preencher_unidade":
        if set(argumentos) != {"contratos"}:
            raise EventoInvalido("contratos_do_tribunal.preencher_unidade recebe so o campo contratos")
        return tce_mg.preencher_unidade(con, argumentos["contratos"])
    if op == "contratos_do_tribunal.preencher_a_unidade":
        if not set(argumentos) <= {"ibge", "depois_de", "limite"}:
            raise EventoInvalido("contratos_do_tribunal.preencher_a_unidade recebe so ibge, depois_de e limite")
        return tce_mg.preencher_a_unidade(con, argumentos.get("ibge"), argumentos.get("depois_de"), argumentos.get("limite"))
    if op == "contratos_do_tribunal.levar_para_a_tabela_comum":
        if not set(argumentos) <= {"depois_de", "limite"}:
            raise EventoInvalido("contratos_do_tribunal.levar_para_a_tabela_comum recebe so depois_de e limite")
        return tce_mg.levar_para_a_tabela_comum(con, argumentos.get("depois_de"), argumentos.get("limite"))
    if op == "termos_do_contrato.gravar":
        if "termos" not in argumentos or not set(argumentos) <= {"termos", "so_o_que_mudou"}:
            raise EventoInvalido("termos_do_contrato.gravar recebe o campo termos e, se quiser, so_o_que_mudou")
        if not isinstance(argumentos.get("so_o_que_mudou", False), bool):
            raise EventoInvalido("so_o_que_mudou tem de ser verdadeiro ou falso")
        return termo_do_contrato.gravar(con, argumentos["termos"], argumentos.get("so_o_que_mudou", False))
    if op == "termos_do_contrato.gravar_contratos_sem_o_original":
        if set(argumentos) != {"contratos"}:
            raise EventoInvalido("termos_do_contrato.gravar_contratos_sem_o_original recebe so o campo contratos")
        return termo_do_contrato.gravar_contratos_sem_o_original(con, argumentos["contratos"])
    if op == "termos_do_contrato.contar":
        if not set(argumentos) <= {"fonte", "data_nova_depois_de", "depois_de", "limite"}:
            raise EventoInvalido("termos_do_contrato.contar recebe so fonte, data_nova_depois_de, depois_de e limite, "
                                 "os quatro opcionais")
        return termo_do_contrato.contar(con, argumentos.get("fonte"), argumentos.get("data_nova_depois_de"),
                                        argumentos.get("depois_de"), argumentos.get("limite"))
    if op == "contratos_do_tribunal.contar_termos":
        if not set(argumentos) <= {"data_nova_depois_de", "depois_de", "limite"}:
            raise EventoInvalido("contratos_do_tribunal.contar_termos recebe so data_nova_depois_de, depois_de e "
                                 "limite, os tres opcionais")
        return tce_mg.contar_termos(con, argumentos.get("data_nova_depois_de"), argumentos.get("depois_de"),
                                    argumentos.get("limite"))
    if op == "contratos.ler_do_cliente":
        # Só lê, uma página por pedido: quem pede repete com depois_de igual à proxima, até ela voltar nula.
        if "cnpjs" not in argumentos or not set(argumentos) <= {"cnpjs", "ibge", "depois_de", "limite"}:
            raise EventoInvalido("contratos.ler_do_cliente recebe cnpjs e, opcionais, ibge, depois_de e limite")
        return contratos_do_cliente.ler(con, argumentos["cnpjs"], argumentos.get("ibge"), argumentos.get("depois_de"),
                                        argumentos.get("limite"))
    if op == "contratos.da_empresa_em_outros_orgaos":
        if set(argumentos) != {"cnpj", "orgaos", "ibge"}:
            raise EventoInvalido("contratos.da_empresa_em_outros_orgaos recebe so cnpj, orgaos e ibge")
        return contratos_da_empresa.em_outros_orgaos(con, argumentos["cnpj"], argumentos["orgaos"], argumentos["ibge"])
    if op == "compras.ler_do_cliente":
        # Só lê, uma página por pedido: quem pede repete com depois_de igual à proxima, até ela voltar nula.
        if not {"parte", "cnpjs"} <= set(argumentos) or not set(argumentos) <= {"parte", "cnpjs", "ibge", "depois_de", "limite"}:
            raise EventoInvalido("compras.ler_do_cliente recebe parte, cnpjs e, opcionais, ibge, depois_de e limite")
        return compras_do_cliente.ler(con, argumentos["parte"], argumentos["cnpjs"], argumentos.get("ibge"),
                                      argumentos.get("depois_de"), argumentos.get("limite"))
    if op == "contratos.contar_por_fonte":
        # Só lê, uma fatia da chave por pedido: quem pede repete com depois_de igual à proxima, até ela voltar nula.
        if not set(argumentos) <= {"fonte", "depois_de", "limite"}:
            raise EventoInvalido("contratos.contar_por_fonte recebe so fonte, depois_de e limite, os tres opcionais")
        return contrato_entre_fontes.contar(con, argumentos.get("fonte"), argumentos.get("depois_de"),
                                            argumentos.get("limite"))
    _sem_argumentos(op, argumentos)
    if op == "consorcios.contar_cidades_conhecidas":
        return cidades_do_consorcio.contar(con)
    if op == "contratos_potenciais.contar":
        return contrato_potencial.contar(con)
    if op == "situacao_do_orgao.contar":
        return situacao.contar(con)
    if op == "situacao_do_orgao.contratos_por_fonte":
        return situacao.contratos_por_fonte(con)
    if op == "ping":
        registro.ping(con)
        return "pong"
    if op == "runs.gasto_hoje":
        return registro.gasto_hoje(con)
    if op == "batimento":
        return batimento(con)
    return catalogo(con)


def _abrir(instancia: str) -> db.Conexao:
    global _conexao
    if _conexao is None or _conexao.closed or _conexao.broken:
        cfg = config.carregar(instancia)
        _conexao = db.conectar_restrito(instancia, db.url_da_config(cfg))
    return _conexao


def _descartar_se_quebrada() -> None:
    global _conexao
    if _conexao is not None and (_conexao.closed or _conexao.broken):
        _conexao = None


def _devolver_a_conexao_parada() -> dict:
    """O toque só mantém a cópia acordada. Ele não abre conexão, e fecha a que esta cópia não usa há mais de CONEXAO_PARADA_S: o usuário deste banco tem teto de
    10 (carga_mapa/permissoes.py), que os leitores e as cargas dividem. Sem toque, ela saía quando a AWS descartava a cópia, uns 8 minutos depois."""
    global _conexao
    if _conexao is not None and time.time() - _usada_em > CONEXAO_PARADA_S:
        _conexao.close()
        _conexao = None
    return {}


def handler(evento: object, contexto: object = None) -> dict:
    global _usada_em
    if toque.e_toque(evento, TOQUE):
        return ok("toque", toque.segurar(evento, _devolver_a_conexao_parada))
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        op, argumentos = operacao(evento, OPERACOES)
        return ok(op, executar(_abrir(instancia), op, argumentos))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        _descartar_se_quebrada()
        resposta = falha(op, erro)
        print(f"[contato-banco] {resposta['op']}: {resposta['erro']}", file=sys.stderr, flush=True)
        return resposta
    finally:
        _usada_em = time.time()
