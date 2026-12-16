## Sem tag, 16/12/2026 (branch envio-de-fonte-fechada-2026-12-16)

**O arquivo de uma fonte que só abre pelo navegador (fonte fechada) ganha o caminho inteiro até a nuvem: o Mac baixa e
envia sozinho, e no dia 20 de cada mês a nuvem carrega.** A tarefa do Mac e o fluxo da nuvem entram desligados, e só
ligam depois da prova com um arquivo real.

- `contato/fonte_fechada.py` é o registro das fontes fechadas, hoje com uma (`tce_mg`), e guarda as três regras comuns:
  o que é um manifesto completo, qual é o download completo mais novo no S3 e quando o arquivo do mês está atrasado. Uma
  fonte nova entra com a linha dela no registro, o programa de download, o leitor e o nome na permissão do envio.
- `contato/envio_de_fonte_fechada.py` manda a pasta do mês para `bruto/<fonte>/dt=<dia>/`, o mesmo formato de endereço
  das fontes abertas. Cada arquivo é conferido no tamanho e no hash (SHA-256) antes e depois de subir, e o
  `manifesto.json` sobe por último. O arquivo que já está lá igual é pulado, então o envio interrompido continua do que
  falta e o envio repetido não manda nada.
- O programa de download do tribunal (`contato/jobs/tce_download.py`) chama o envio no fim da rodada. O manifesto ganha
  os campos `completo` e `falta`, e o download que não terminou inteiro não sobe. O envio que falha fica pendente, e a
  rodada seguinte tenta de novo sem entrar no portal.
- A tarefa do Mac passa a tentar às 10:00, 13:00, 16:00 e 19:00, porque a rodada se perde quando o Mac está desligado na
  hora. O portal continua com uma entrada por dia. O limite da rodada foi de 3.000 para 5.400 segundos, para caber o
  envio depois do download.
- O job `carga_tce_mg` virou `carga_fonte_fechada`, com a fonte como parâmetro. Ele roda no mesmo contêiner das fontes
  abertas, pula a pasta com manifesto incompleto, diz o motivo no resumo e carrega o download completo mais novo. A fonte
  que falha não para a seguinte.
- O aviso do arquivo atrasado: no dia da carga, quando o arquivo do mês não chegou, o job publica o evento
  `arquivo.atrasado` e a regra nova `arquivo_atrasado` (`carga_mapa/terraform/alerta.tf`) manda um e-mail. O mês avisado
  fica gravado no banco, e por isso sai um e-mail só por mês e por fonte. No Mac, o envio que falhou vira linha em
  `~/.claude/avisos/ativos.json`, o arquivo que o lembrete do chat já lê.
- `contato/prova_de_fonte_fechada.py` segue um contrato do arquivo enviado até a lista alvo, em cinco elos, sem gravar
  nada: o arquivo no S3 com o hash do Mac, a rodada da nuvem no histórico de execução, o contrato na `publicacao` igual
  ao do arquivo, a situação do órgão e o órgão na lista alvo.
- No Terraform, as variáveis `dia_tce_mg`, `hora_tce_mg_utc`, `teto_tce_mg_horas` e `fluxo_tce_mg_ligado` viraram
  `dia_fontes_fechadas`, `hora_fontes_fechadas_utc`, `teto_fontes_fechadas_horas` e `fluxo_fontes_fechadas_ligado`. A
  chave `tcemg` e o nome do arquivo YAML ficam, porque trocar qualquer um dos dois apagaria um objeto do S3, e a trava da
  publicação recusa plano que apaga.
- A política nova `agentes-envio-de-fonte-fechada` (`infra/github/agentes.tf`) deixa o perfil `agentes` listar, gravar e
  reler só `bruto/<fonte>/` das fontes fechadas. Ela não aumenta o que o perfil já podia, e nenhuma chave nova entra no
  Mac. Sem migração.
- Os comandos do envio à mão, da carga à mão, da prova e de ligar estão em `docs/runbook.md`, na seção "A fonte fechada".
