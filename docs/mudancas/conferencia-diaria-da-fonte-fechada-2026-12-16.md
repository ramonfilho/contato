## Sem tag, 16/12/2026 (branch conferencia-diaria-da-fonte-fechada-2026-12-16)

**O Mac passa a entrar no site de uma fonte fechada todo dia, e a nuvem passa a conferir a pasta toda noite, às 21:00.**
Antes o Mac só entrava 28 dias depois do último arquivo bom, e a nuvem só olhava no dia 20. Fonte fechada é a que só abre
pelo navegador, e a primeira é o Tribunal de Contas de Minas. A tarefa do Mac e o fluxo da nuvem continuam desligados.

- O tribunal entrega um pacote por ano, e os anos antigos também mudam: os de 2022 a 2024 foram gerados de novo em
  novembro. O programa de download (`contato/jobs/tce_download.py`) olha os cinco anos em cada visita e baixa só o ano que
  mudou, com os contratos e a lista de órgãos dele.
- A página do tribunal não mostra a data do pacote. Ela mostra a quantidade de arquivos e o tamanho, e o endereço do botão
  Baixar termina no número do pacote. Com os três iguais aos da última vez, nada é baixado, e o dia fica como
  `sem_arquivo_novo`. O pacote gerado de novo com o mesmo conteúdo é baixado e não vai para a nuvem.
- O estado do Mac guarda duas datas: `ultima_visita`, o dia em que ele olhou todos os anos, e `gerado_no_tribunal_em`, a
  data que cada pacote traz dentro. A primeira sobe para a nuvem em `bruto/<fonte>/visita.json`, também no dia sem arquivo
  novo.
- A pasta do dia leva só os anos que vieram inteiros. Quando a visita para no meio, inclusive no teste de robô, o ano que
  já desceu sobe no mesmo dia, e o que faltou fica para a visita seguinte. O teste de robô continua parando a visita, e
  nada tenta passar por ele.
- A carga da nuvem (`contato/jobs/carga_fonte_fechada.py`) compara cada contrato e cada termo do arquivo com o que está no
  banco e grava só o novo e o diferente. Na noite sem pasta nova ela roda só o passo dos contratos que só vieram em
  aditivo, com a pasta mais nova, e repetir esse passo não conta nada em dobro. O resumo sai no campo `carga`:
  `gravada`, `nada_novo`, `sem_download`, `manifesto_incompleto` ou `outra_rodada`.
- A medida da comparação, num Postgres do Mac, com o arquivo de 11/12/2026 carregado e conferido de novo com outra data de
  pasta: os cinco anos levaram 39 segundos, contra 251 da carga inteira, e nenhum dos 610.383 contratos foi regravado.
- Duas rodadas ao mesmo tempo não gravam em dobro, porque cada uma pede ao banco a trava da fonte, e a segunda sai sem
  gravar. A rodada que caiu no meio é continuada pela seguinte, da cidade que falta. Com mais de uma pasta esperando, a
  mais nova entra primeiro.
- O aviso de atraso agora fala da visita, e não do arquivo, porque quem decide quando o pacote muda é o tribunal. Ele sai
  no chat com 2 dias sem visita completa e por e-mail com 3, um e-mail por atraso. Os dois prazos foram decididos em
  17/12/2026 (palavras do Ramon: "aviso: concordo com o prazo.", entrada 1056 do registro de decisões) e moram em
  `contato/fonte_fechada.py`.
- O contrato que a fonte só cita em aditivo passa a contar como contrato ativo (palavras do Ramon, 16/12/2026: "Então
  precisa contar. Precisamos ter aditivos contando como contratos ativos."). A operação 48 da função do banco
  (`termos_do_contrato.gravar_contratos_sem_o_original`) grava uma linha da `publicacao` por contrato, com
  `aditivo sem o contrato original` na coluna `tipo`, quando a maior data nova de fim dos aditivos é de hoje em diante e
  nenhuma rescisão o encerrou. O original que chega com outra chave encerra essa linha (`cancelada` = 1), sem apagar.
  Com o arquivo de 11/12/2026, num banco do Mac, foram 2.085 recebidos e 2.074 gravados. O comando que roda só esse
  passo é `python -m contato.tce_mg aditivos-sem-contrato <pasta ou s3://...> --perfil agentes`.
- A carga grava o resultado de cada pasta em `bruto/<fonte>/carga.json` (gravada, com os contratos novos e mudados, ou
  falhou, com o erro), pela permissão de gravar em `bruto/` que o papel da tarefa já tem. O Mac lê esse arquivo com o
  perfil `agentes`, que já lê `bruto/<fonte>/`.
- O aviso do arquivo novo (`contato/aviso_do_arquivo_novo.py`): quando o Mac baixa um pacote que mudou, nasce uma linha
  no `~/.claude/avisos/ativos.json`, que o chat do Escritório mostra. Na rodada seguinte do Mac a linha troca para o
  resultado da carga das 21:00 (gravada, falhou ou não rodou), e ela só sai com
  `python -m contato.aviso_do_arquivo_novo --fonte tce_mg --fecha`.
- A pasta nova que falha na carga, e a que só entra depois da primeira noite em que já estava inteira no S3, mandam um
  e-mail pela mesma regra `arquivo_atrasado`, um por pasta e por caso. O e-mail ganhou o assunto e o que fazer.
- A prova do aviso da visita atrasada (`contato/prova_do_aviso_de_atraso.py`) põe a última visita completa do estado
  do Mac 3 dias para trás, confere o aviso e devolve o estado como estava.
- A prova (`contato/prova_de_fonte_fechada.py`) aceita a rodada que terminou uma carga interrompida, e tenta primeiro os
  contratos que entraram na base nela.
- A opção `--forca` do programa de download saiu. Para baixar tudo outra vez, basta apagar o campo `pacotes` do
  `estado.json`.
- No Terraform, a variável `dia_fontes_fechadas` saiu, e `hora_fontes_fechadas_utc` foi de 15 para 0, que é 21:00 em
  Brasília, depois da última rodada do Mac. A regra `arquivo_atrasado` fica com o mesmo nome e com o texto novo do e-mail.
  Nenhuma permissão, nenhum papel e nenhum recurso novo, e nenhum recurso apagado. Sem migração.
- Falta a prova com uma visita de verdade. O portal só foi visto num dia, e por isso ainda é suposição que o número do
  pacote fica igual de uma visita para outra enquanto o tribunal não gera outro.
