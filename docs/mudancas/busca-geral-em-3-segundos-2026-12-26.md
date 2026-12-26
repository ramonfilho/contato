## Sem tag, 26/12/2026 (branch busca-geral-em-3-segundos-2026-12-26)

- A busca geral, a caixa no alto de toda tela, responde em menos de 3 segundos. Em 26/12/2026, no ar, 6 de 16 buscas passaram disso, e "Secretaria de Saúde" levou 10,7 s
  dentro da função do banco. Ela acha as mesmas coisas, na mesma ordem.
- A causa era dupla:
  1. **Processador:** cada busca refazia as palavras de cada título (tirar o acento, seis trocas de plural, o dicionário e a semelhança) nas 3.809 linhas de contrato, compra e plano.
     Isso levava de 1,9 a 3 s em toda busca, mesmo sem achar nada.
  2. **Disco:** para pôr em ordem os documentos achados, a busca abria a lista inteira de palavras de cada um. "Secretaria de Saúde" lia 12.061 páginas de 8 KB e "contratação de empresa", 13.416, e o banco só tem 90 MB
     livres de memória. É por isso que a mesma busca levava ora 4,8, ora 10,7 s.
- O conserto (migração 0052, `contato/busca_do_piloto.py`):
  - `item_do_plano_anual`, `secretaria_do_item_do_plano`, `contrato_do_cliente` e `compra_publicada_do_orgao` ganham `textos_da_busca` e `palavras_da_busca`, colunas que o banco
    refaz sozinho quando a linha muda. A busca só compara. O objeto parecido com o texto digitado errado sai de um índice de trigramas.
  - A tabela nova `palavras_do_documento_por_balde` guarda a lista de palavras de cada documento repartida em 128 pedaços, e a nota lê só os das palavras digitadas. Um gatilho a
    mantém, e o documento relido fica no mesmo lugar do disco. A nota sai igual até a última casa. "Secretaria de Saúde" passa a ler 1.351 páginas.
  - O texto de cada um dos 25 documentos da tela é aberto uma vez. Antes o Postgres o abria até 5 vezes.
  - Os nomes do cadastro são normalizados uma vez por cópia da função (`normalizar`, em `contato/plano_pdf.py`). Antes eram 8.560 vezes por busca.
- O número que fecha, escrito antes de medir: nenhuma acima de 3 s em 40 buscas, também com 3 pessoas ao mesmo tempo, com o banco de hoje e com o dobro das compras.
- Medido numa imitação da máquina do ar (2 processadores, 1 GB, Postgres 16), ajustada até o código antigo repetir os tempos dele no ar, e com a memória vazia no começo. O tempo é o
  da função do banco. O navegador soma perto de 0,3 s.

  | 40 buscas | Antes | Agora |
  |---|---|---|
  | Banco de hoje, uma pessoa | mediana 3,1 s, pior 7,7 s, 26 acima de 3 s | mediana 0,3 s, pior 0,8 s |
  | Banco de hoje, 3 pessoas ao mesmo tempo | mediana 7,4 s, pior 10,0 s (10 buscas de cada uma) | mediana 0,2 s, pior 0,9 s |
  | O dobro das linhas, uma pessoa | mediana 6,9 s, pior 16,8 s (10 buscas) | mediana 0,4 s, pior 1,3 s |
  | O dobro das linhas, 3 pessoas ao mesmo tempo | não medido | mediana 0,5 s, pior 1,7 s |

- O mesmo resultado foi conferido campo por campo entre o código antigo e o novo, na cópia da base: as 40 buscas com o usuário central e com dois de secretaria, as 40 no banco dobrado, e
  mais 232 textos sorteados do próprio banco, com o central e com o da Saúde.
- **A migração 0052** leva de 15 a 20 s no ritmo do ar. As quatro tabelas dos títulos ficam sem poder ser lidas pelos últimos 3 s. A tabela do texto dos documentos continua lida o tempo todo.
- Entre a troca da função e a migração, na publicação, a busca geral responde com a página de espera, como em todo pacote que muda o banco.
- Para voltar atrás, desfazer só o código: o arquivo da migração fica, e as colunas, a tabela e os índices novos não atrapalham o código antigo.
- **O nome com código no lugar do sinal.** O portal nacional manda alguns nomes com `&quot;` no lugar das aspas e `&amp;` no lugar do `&`, e a tela mostrava o código. Em 26/12/2026
  eram 12 das 893 compras, 15 objetos de contrato e 10 nomes de empresa. Nenhum plano, título de documento, pagamento ou citação guardada tinha o defeito.
  - Na tela: o `_e` de `contato/tela_visual.py`, por onde passa todo texto, desfaz o código antes de escapar. Vale para a busca, as compras parecidas, os fornecedores e os outros órgãos.
  - Na entrada: a cópia das compras e dos contratos, o plano, a compra de outro órgão, a de órgão fora da lista e o título do documento gravam o sinal (`contato/codigo_html_no_texto.py`).
  - O que já está gravado: a cópia da noite reescreve 36 das 37 linhas. A que sobra é da Câmara, que saiu da lista de órgãos em 19/12/2026. A cópia não passa por ela, e a tela a mostra certa.
- Testes: `tests/test_busca_geral_rapida.py` e `tests/test_codigo_html_no_texto.py`.
