# Arquitetura: onde está o desenho e o que cada peça vira aqui

Este repositório tem só o código. O desenho, as decisões e as horas estão nos documentos do
escritório, no Mac dele, em `/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/`,
lidos em 22/10/2026:

1- `sistemas_engenharia_2026-10-21.md` é o documento de engenharia. Ele lista as 13 peças
   (pacote e instâncias, banco em WAL com migração numerada, envio idempotente, fila com nova
   tentativa, log estruturado, backup e restauração, batimento e alerta, interruptor de pausa,
   testes com páginas gravadas, CI, repositório e segredos, versões fixadas e release por tag,
   runbook) e a divisão entre o Mac e o servidor.
2- `sistemas_contato_desenho_2026-10-21.md` é o desenho funcional: os jobs e os horários, as
   tabelas (seção 9 e ajustes A.1 a A.15), a mecânica de cada canal e a regra de quem é contactado
   por qual sistema e quando (A.6).
3- `prospeccao_desenho_2026-10-19.md` é a base: prefeituras, órgãos e compras (seção 5.1), o
   partido (5.2 e 13.6) e o limite legal (seção 10).
4- `busca_contatos_metodo_2026-10-21.md` é o método da varredura de contatos, que vira o job
   `varredura`.
5- `roadmap_2026-10-21.md` tem as semanas.

## O que cada peça da engenharia vira neste repositório

| Peça (seção da engenharia) | Onde fica | Estado em 22/10/2026 |
|---|---|---|
| Um pacote, duas instâncias (3.1) | `contato/config.py`, `contato/guarda.py`, `instancias/venda.toml`, `instancias/partido.toml`, `contato/jobs/base.py`, `contato/jobs/vazio.py` | feito, com a guarda de instância em módulo próprio e o molde de job |
| Banco, trava, migração numerada (3.2) | `contato/db.py`, `contato/migrations/0001_init.sql`, `scripts/rodada.sh`, `docs/banco_de_dados.md`, `scripts/postgres_teste.sh` | feito, Postgres desde 05/11/2026 (ramo `banco/postgres-fase1`: a URL no segredo `banco_url`, `db.escrever` pede o `pg_advisory_xact_lock`, e o código fala só Postgres pelo psycopg 3), refeito em 23/10, consertado na mesma tarde e ajustado no fim dela: 15 tabelas na 0001 mais `schema_version` e `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` (17), 3 gatilhos e 4 visões (`destino`, `heartbeat`, `calendario_cidade`, `gargalo`), descritas coluna por coluna em `docs/banco_de_dados.md`. As migrações antigas estão em `docs/revisao_banco/arquivo/`. Migração relida sob a trava, trava por pasta na rodada |
| Envio idempotente (3.3) | `contato/envio.py`, `contato/nao_contatar.py`, `contato/oportunidade.py`, colunas `mensagem.chave_envio` e `mensagem.estado` | a chave, o registro, a conferência de `nao_contatar` (no registro e de novo em `marcar_enviando` e `marcar_enviada`), a linha legal e a conferência da conta estão feitos, o remetente não. `contato/oportunidade.py` cria a oportunidade conferindo instância e catálogo |
| Fila com nova tentativa (3.4) | colunas `agendada_para`, `tentativas`, `erro` e `classe_erro` de `mensagem`, tetos em `[envio]` do TOML | as colunas e os números estão, o laço de tentativa não |
| Log estruturado (3.5) | tabela `historico_de_execucao_dos_programas_com_custo_e_erro` (gravada pelo `jobs/base.py` com `run_id`, versão, estado, itens e traceback), pasta `logs/` de cada instância | a tabela e a gravação por rodada estão, o JSONL por evento não |
| Backup e teste de restauração (3.6) | caminho `backup` no TOML | a escrever |
| Batimento e alerta (3.7) e pausa (3.8) | visão `heartbeat` (calculada de `historico_de_execucao_dos_programas_com_custo_e_erro`), lida por `contato/heartbeat.py`, a chave `pausado` em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte`, lida por `db.pausado` logo depois de o molde abrir o banco, a operação `batimento` da Lambda `contato-venda-banco`, chamada pelo agendamento `contato-venda-batimento` da AWS às 06:50 (o plist do Mac foi desligado em 11/11/2026 e está em `launchd/desligados/`) | o batimento e a pausa estão, o guarda das 07:00 com e-mail não |
| Instagram em aquecimento (3.9 e tarefa 6.1, `envio_instagram`) | `contato/instagram.py`, tabelas `interacao_instagram` e `seguidores_dia` | o registro e as regras do aquecimento (14 dias, sem deixar de seguir antes de 30) estão feitos, o remetente não |
| Testes com páginas gravadas (3.9) | `tests/` | `test_smoke.py`, `test_db.py`, `test_instancia.py`, `test_migracoes.py` (processos de verdade), `test_nao_contatar.py`, `test_documentacao_banco.py`, `test_conserto_banco.py`, `test_ajuste_final.py`, `test_rodada.py`, `test_segredos.py`, `test_deploy.py`, `test_launchd.py`, sem fixtures de página ainda |
| CI (3.10) | `.github/workflows/ci.yml` e `revisao.yml` | feito, e o padrão de segredo da CI tem teste |
| Repositório e segredos (3.11) | `.gitignore`, `[segredos]` do TOML, `contato/segredos.py`, `config.segredo` | feito, com `python -m contato.segredos conferir venda` |
| Versões fixadas e release por tag (3.12) | `requirements.txt`, `scripts/deploy.sh`, `CHANGELOG.md`, `contato.__version__` em `historico_de_execucao_dos_programas_com_custo_e_erro.versao` | feito, o deploy recarrega os plists |
| Runbook (3.13) | `docs/runbook.md` | as entradas dos jobs que existem têm comando |
| Fase 0 da busca de contatos (roadmap 2.4) | `contato/fontes/`, `contato/jobs/carga_fontes.py`, `tests/conftest.py`, `tests/test_fontes_*.py`, `tests/test_carga_fontes.py` | feito em 29/10/2026: IBGE e Siconfi, Receita, TSE 2024 e SAPL gravados em `municipio`, `orgao`, `pessoa` e `forma_de_contato` das duas instâncias, com o papel público filtrado pela lista de `contato/envio.py` |
| Gestor de limite (CLAUDE.md global, 15/10) | `contato/limite.py` | feito: nenhuma chamada de modelo sem `python3 ~/.claude/limite/limite.py status` responder ok |
| Gateway de modelo (roadmap 4.6, tarefa 3 da captação) | `contato/modelo.py`, `contato/precos_modelo.json`, `tests/test_custo.py`, `tests/test_modelo.py` | feito no Mac: tarefa escolhe o modelo, cache no bloco fixo, lote na abordagem, custo em `historico_de_execucao_dos_programas_com_custo_e_erro`, e o juiz (`julgar`, v0.5.0) que aprova ou reprova a mensagem com os motivos. Falta a ligação com as Lambdas, e a do juiz com o envio |

## Como o código se organiza

O job roda como `python -m contato.jobs.<nome> --instancia venda`, sempre pelo molde
`contato/jobs/base.py`: ele carrega a `Config`, abre o banco pelo `db.conectar` (que chama
`contato/guarda.py` e recusa a URL do banco, a pasta e o ambiente de outra instância, código 3),
confere a pausa em `identidade_do_banco_e_ponto_de_parada_de_cada_fonte` com `db.pausado` (código 0 sem fazer nada), grava a linha em `historico_de_execucao_dos_programas_com_custo_e_erro`, roda o
corpo do job, e fecha com
`historico_de_execucao_dos_programas_com_custo_e_erro` (código 1 quando o corpo falha, com o traceback em `historico_de_execucao_dos_programas_com_custo_e_erro.erro`). O launchd chama o
lançador `~/Library/Application Support/linkedin-diario/linkedin-diario` (o `/bin/bash` chamado direto
leva `Operation not permitted` na Mesa, onde o clone mora), e o lançador chama o `scripts/rodada.sh`
com o job e a instância em `CONTATO_JOB` e `CONTATO_INSTANCIA` (à mão, são os argumentos
`rodada.sh <job> <instancia>`). A `rodada.sh` põe a trava por pasta, o limite de tempo e o log em
`~/sistemas/<instancia>/logs/`. Tudo o que escreve no banco passa por `db.escrever`, e toda
mensagem nasce por `envio.registrar`, que cria a chave única antes de qualquer remetente ver o
texto. Nenhuma chamada de modelo sai sem `contato.limite.pode_chamar_modelo` responder que pode.
