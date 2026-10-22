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
| Um pacote, duas instâncias (3.1) | `contato/config.py`, `instancias/venda.toml`, `instancias/partido.toml` | feito, com a guarda de instância |
| Banco em WAL, trava, migração numerada (3.2) | `contato/db.py`, `contato/migrations/0001_init.sql` | feito, 35 tabelas do desenho mais `schema_version` e `meta` |
| Envio idempotente (3.3) | `contato/envio.py`, colunas `mensagem.chave_envio` e `mensagem.estado` | a chave e o registro estão feitos, o remetente não |
| Fila com nova tentativa (3.4) | tabela `fila_envio`, tetos em `[envio]` do TOML | a tabela e os números estão, o laço de tentativa não |
| Log estruturado (3.5) | tabela `runs`, pasta `logs/` de cada instância | só a tabela |
| Backup e teste de restauração (3.6) | caminho `backup` no TOML | a escrever |
| Batimento e alerta (3.7) e pausa (3.8) | tabela `heartbeat`, arquivo `PAUSADO` lido por `Config.pausado` | a tabela e a leitura do PAUSADO estão, o guarda não |
| Testes com páginas gravadas (3.9) | `tests/` | `test_smoke.py` e `test_db.py`, sem fixtures de página ainda |
| CI (3.10) | `.github/workflows/ci.yml` e `revisao.yml` | feito |
| Repositório e segredos (3.11) | `.gitignore`, `[segredos]` do TOML, `config.segredo` | feito |
| Versões fixadas e release por tag (3.12) | `requirements.txt`, `scripts/deploy.sh`, `CHANGELOG.md` | o deploy é esqueleto |
| Runbook (3.13) | `docs/runbook.md` | esqueleto, com as entradas que já têm comando |

## Como o código se organiza

O job (a escrever) roda como `python -m contato.jobs.<nome> --instancia venda`. A primeira
linha dele carrega a `Config` e abre o banco pelo `db.conectar`, que recusa o banco de outra
instância, e a segunda confere `Config.pausado`. Tudo o que escreve no banco passa por
`db.escrever`, e toda mensagem nasce por `envio.registrar`, que cria a chave única antes de
qualquer remetente ver o texto.
