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
- `contato/lambdas/banco.py`: quatro operações novas, `chamadas_de_ia.gravar`, `.gasto_hoje`, `.ler` e `.relatorio`.
  Nenhuma aceita SQL, e as quatro só têm efeito no banco que tiver a tabela.
- Nenhuma cidade ou órgão no código: o documento é texto livre que o sistema escolhe, e a cidade é dado de cadastro.

**O que não muda:** permissão, papel e agenda da AWS (nenhum arquivo do Terraform), a captação e o banco `venda`. Nenhuma
migração entra em `contato/migrations/`, e por isso o `test_documentacao_banco` não pede ficha nova.

**O que espera o banco do piloto (passos 1 e 2):** a tabela só existe depois que `ESQUEMA_SQL` virar a migração 2 na pasta
de migrações própria do piloto, que o passo 2 cria. A função da nuvem que abre o banco do piloto também é do passo 2. A
prova na nuvem (uma chamada de teste gravada) e o valor do teto diário (dúvida 3 do arquivo de passos) esperam por eles.

Testes: `tests/test_chamadas_de_ia.py` (13 casos, API simulada, nenhum token gasto).
