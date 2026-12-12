# Análises da captação

Esta pasta guarda, versionados, os scripts que a sessão do Escritório e os agentes escreveram para estudar as
fontes e os compradores da captação, antes e durante a construção do pacote `contato`. Eles foram escritos na
pasta de trabalho `/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/`, que não é
repositório git, e entraram aqui em 13/11/2026, quando o padrão de desenvolvimento da Bring Data foi trazido
para o contato (ver `CLAUDE.md`).

1- Cada script fica no mesmo caminho relativo que tinha na pasta de trabalho. `analises/dados/prospeccao/
   busca_pncp.py` veio de `estrategia/escritorio_2026-10/dados/prospeccao/busca_pncp.py`.
2- A cópia é o registro do script como ele rodou. O original continua na pasta de trabalho, porque os relatórios
   de pesquisa citam aquele caminho, e quem rodar de novo roda o original, ao lado dos dados.
3- Dado não entra (regra por formato do `.gitignore`). Os arquivos que os scripts leem e gravam continuam fora,
   em `estrategia/escritorio_2026-10/dados/`.
4- A CI não roda lint nem teste aqui (o ruff olha `contato` e `tests`), mas o grep de segredo olha tudo.
5- Script que vira passo repetido sai daqui e vira módulo em `contato/`, com teste, pela regra 2 da seção 1 do
   escritorio.md.

## O que tem aqui

| Pasta | Scripts |
|---|---|
| `dados/escopo_compradores_2026-10-24` | 20 |
| `dados/prefeituras` | 5 |
| `dados/prospeccao` | 11 |
| `dados/sistemas/camaras` | 1 |
| `dados/sistemas/cgu` | 2 |
| `dados/sistemas/cnpj` | 11 |
| `dados/sistemas/diarios_scripts` | 13 |
| `dados/sistemas/fns_fnde` | 2 |
| `dados/sistemas/legal_oficial` | 2 |
| `dados/sistemas/munic` | 5 |
| `dados/sistemas/pncp_demanda_scripts` | 6 |
| `dados/sistemas/pncp_mg_scripts` | 18 |
| `dados/sistemas/sigcon` | 2 |
| `dados/sistemas/transferegov` | 3 |
| `pesquisas/lucro_estimado.py` | 1 |
| `pesquisas/lucro_estimado_v2.py` | 1 |
| `pesquisas/contato_proprio_institucional_2026-12-03.py` | 1 |

Total: 104 scripts. O último nasceu numa sala, e não na pasta de trabalho: ele lê o banco da instância venda só para leitura e roda daqui, com `~/.venvs/contato/bin/python`.

## Nascidos aqui

Estes não vieram da pasta de trabalho. Eles nasceram numa sala do repositório, pelo `scripts/feature-start.sh`.

- `receita_spark_prova.py` (13/11/2026): a prova de que o job do Glue da Receita (`carga_mapa/receita_spark.py`)
  grava os mesmos bytes que o filtro Python. Ele monta em fluxo uma amostra real de até 50 mil linhas do cadastro
  de CNPJ, roda os dois filtros para as 27 UFs, com o Spark local abaixo de 2 GB, compara arquivo por arquivo e
  apaga a amostra. A primeira rodada, no mês 2026-10, deu 324 arquivos iguais em 31.163 linhas.

- `contagens/cargos_quem_leva_ao_prefeito.py` (03/12/2026): conta, só com leitura no banco da venda, quantas
  pessoas de cada cargo têm contato próprio (e-mail, telefone ou WhatsApp delas), quantas têm só o canal do órgão
  ligado a elas e quantas não têm nenhum, no Brasil e em Minas, com o corte por fonte e por pasta do secretário.
  Ele respondeu à pergunta de 03/12 sobre quem pode levar ao prefeito. A primeira rodada achou 77.407 pessoas em
  17 cargos, e o presidente da câmara não aparece como cargo no banco.
  A fase `regua` confere, só com contagens, a leitura de pasta por palavra (agricultura não entra em cultura, e
  serviços urbanos não entram em urbanismo).

- `prova_lote_bedrock_2026-12-12/prova_lote.py` (12/12/2026): monta o menor lote que o Bedrock aceita (100
  contratos) com contratos que os agentes já classificaram na medição de 11/12/2026, com o objeto inteiro lido do
  banco pela `consulta.ler`, e depois compara a categoria que o Claude Haiku 4.5 deu no lote com a dos agentes. O
  arquivo de entrada fica fora do repositório, porque leva o texto dos contratos, e sobe para
  `s3://carga-mapa-205138673153/modelo/entrada/`. A primeira montagem, em 12/12/2026, deu 100 linhas e 243.942
  caracteres de pedido, com custo máximo de US$ 0,10 pela conta da função `carga-mapa-lote-modelo`. A chamada do
  modelo espera o teto dos serviços e a publicação da PR #101.

## Saíram daqui para o pacote

- `modelo_sonnet_lote_prova.py` (16/11/2026) virou as opções `--sonnet` e `--lote` de
  `python -m contato.modelo provar venda`, com teste em `tests/test_modelo.py`, pela regra 5 acima. O texto dele
  está no histórico do git, no commit 29470d2. A rodada que ele fez em 16/11/2026 deu US$ 0,001548 no Sonnet (124
  tokens de entrada e 130 de saída) e US$ 0,000995 no lote (110 e 177, com o desconto de 50%), que terminou 149
  segundos depois da submissão.

## Segurados na pasta de trabalho

Estes scripts ficaram fora porque o texto deles tem e-mail, telefone, CPF ou cara de segredo, e dado
pessoal não entra em arquivo versionado. Eles entram depois que o dado sair do código para a configuração.

- `dados/sistemas/cnpj/testa_apis.py` (email)
- `aws/criar_usuario_agentes.py` (segredo)

## O que não veio, e por quê

- `dados/sistemas/fns_fnde/js/`: JavaScript baixado do portal do Fundo Nacional de Saúde para ler a API dele.
  É código de terceiro, não nosso.
- Os scripts de página e vídeo do portfólio (`portfolio/`), os de câmbio, certidão e catarata, e as
  ferramentas do Escritório (`sistema/trello_gestao.py`, `sistema/caixa_empresa.py`, `sistema/monitor_tarefas/`)
  não são da captação. Eles esperam um repositório próprio do Escritório, que é decisão do Ramon.
- `sistema/carga_mapa/` foi movido para o contato por outra frente, na PR #4 (`carga/mapa-publico`).
