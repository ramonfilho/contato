# O sistema de compras aguenta 120 pessoas ao mesmo tempo (Decisão 306)

Em construção. A medida com 120 pessoas ainda não foi feita com este código.

- **A fila fica na nuvem.** A função do banco do piloto tem até 15 cópias (`reserved_concurrent_executions`), cada uma com a conexão dela. O pedido 16 leva o
  429 da AWS antes de rodar, e `contato/nuvem.py` espera a vaga e pede de novo. A página espera até 22 segundos no total, e quem chegou antes pergunta mais vezes.
  Antes a espera batia na porta do banco: às 11:16 de 27/12/2026 havia 64 conexões abertas para 10 vagas.
- **O teto de conexões vai de 10 para 40**, e o alarme de 9 para 30. O uso normal fica em 15, e chega a 30 nos minutos depois de uma publicação.
- **Uma chamada por página.** Sem os acessos da pessoa guardados, a tela pede os acessos e a lista juntos (`acesso.cascata_e_pagina`), no Início, na busca e em Fornecedores.
- **A manhã começa quente.** O leitor das 5 h termina relendo as tabelas e os índices das telas (`telas.reler`, migração 0069, com o `pg_prewarm`).
- **Permissão nova da publicação:** `lambda:PutFunctionConcurrency`, em `infra/github/main.tf`, dentro do teto que já existe.

O pacote 464 (preços firmes) limita a lista de espera do índice das palavras em 64 kB. Sem ele a carga dos preços deixa a busca lenta, com qualquer número de pessoas.
