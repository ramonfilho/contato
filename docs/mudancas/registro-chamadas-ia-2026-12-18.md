## Sem tag, 18/12/2026 (branch registro-chamadas-ia-2026-12-18)

**Toda chamada de IA do piloto de compras passa a ter onde ser gravada, com o custo de leitura separado do de redação.**
É o passo 3 de `passos_base_e_sistema1_2026-12-18.md`. Decisão do Ramon, 18/12/2026 às 09:49:53: "o que é custo de
leitura, o que é custo de redação, quantas chamadas foram feitas, em que tipo de modelo, etc. Tudo isso tem que ter
registro".

- `contato/chamadas_de_ia.py` (novo): a tabela `chamada_de_ia` (`ESQUEMA_SQL`), com passo, documento, tipo (leitura,
  redação ou conferência), tarefa, modelo, lote, tokens, custo e estado. O `RegistroDoPiloto` tem a cara do `Registro` de
  `contato/registro.py`, então `modelo.chamar(..., registro=)` grava nele sem mudar o gateway. A chamada que falha na API
  também fica gravada, com custo zero. O teto diário de `[modelo] teto_diario_usd` passa a ler o gasto da tabela do
  piloto. `relatorio()` devolve chamadas, falhas, tokens e custo por tipo, por modelo e por passo (é o que a tela do
  passo 15 vai ler).
- `contato/modelo.py`: a lista de tarefas pode vir da configuração da instância, em `[modelo.tarefas.<nome>]` (modelo,
  max_tokens, esforco, tipo, lote). Tarefa que já existe no código troca só os campos escritos, e a nova precisa de
  modelo, max_tokens, esforco e tipo. Modelo sem preço, tipo fora da lista e campo desconhecido são recusados. Sem a
  seção, nada muda para a venda e o partido.
- `contato/precos_modelo.json`: Opus 5.5 (US$ 4 entrada, 20 saída) e Fable 5.2 (US$ 8 e 40), com data e fonte
  (`custo_ia_redator_opcoes_2026-12-18.md`, seção 4).
- `contato/lambdas/compras_banco.py` (a função do banco do piloto, do PR 159): quatro operações novas,
  `chamadas_de_ia.gravar`, `.gasto_hoje`, `.ler` e `.relatorio`. Nenhuma aceita SQL. O `contato/lambdas/banco.py` da
  captação fica como na main.
- `contato/migracoes_compras/0002_chamada_de_ia.sql`: a tabela `chamada_de_ia`, como migração do banco do piloto.
- Nenhuma cidade ou órgão no código: o documento é texto livre que o sistema escolhe, e a cidade é dado de cadastro.

**O que não muda:** permissão, papel e agenda da AWS (nenhum arquivo do Terraform), a captação e o banco `venda`. Nenhuma
migração entra em `contato/migrations/`. A base deste ramo é o ramo do PR 159, e a tabela é a migração 0002 da pasta do
piloto. A prova na nuvem (uma chamada de teste gravada) e o valor do teto diário esperam a publicação.

Testes: `tests/test_chamadas_de_ia.py` (13 casos, API simulada, nenhum token gasto, banco migrado pela pasta do piloto).
