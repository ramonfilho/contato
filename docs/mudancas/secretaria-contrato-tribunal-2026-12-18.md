## Sem tag, 18/12/2026 (branch secretaria-contrato-tribunal-2026-12-18)

- O leitor do Tribunal de Contas de Minas (`contato/tce_mg.py`) passa a carregar a unidade (a secretaria) que assinou cada
  contrato. Palavras do Ramon, 18/12/2026: "O leitor do Tribunal de Contas, vamos com a opção A." O leitor continua um só, e o
  dado serve a qualquer cidade.
- `ler_orgaos` lê também o `orgaoUnidade.csv` do pacote de órgãos (código de 5 dígitos e nome da unidade, por órgão). O
  `cod_unidade` do contrato (4 ou 5 dígitos) é completado com zeros e casado com esse cadastro. O contrato cujo código o
  cadastro não tem fica com `unidade_codigo` e `unidade` nulo, sem erro.
- A migração 0027 põe `unidade_codigo` e `unidade` na tabela `contrato_do_tribunal_de_contas_de_minas`, vazias em toda linha
  que existe. A `publicacao` não muda: ela já tinha as duas colunas (o Portal as preenche), e o contrato do Tribunal as leva
  na mesma tabela dos outros, com a fonte na linha (`_PARA_A_TABELA_COMUM`). O caminho de volta está em
  `contato/migrations/volta/0027_unidade_do_contrato_do_tribunal.sql`.
- Efeito na carga: a unidade entra na comparação do que mudou (`contratos_que_mudaram`), e por isso a primeira carga com o
  código novo regrava todo contrato do Tribunal que o arquivo traz, uma vez, e depois volta a gravar só o que mudou.
- Ordem de publicação: a função do banco rejeita campo que não conhece, então o código novo da nuvem (com a migração 0027)
  tem de estar publicado antes de o Mac rodar a carga com o leitor novo.
- A prova na nuvem, depois de publicado, é a contagem dos contratos `tce_mg` da `publicacao` com `unidade` preenchida.
