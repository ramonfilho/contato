## Sem tag, 27/12/2026 (branch ajuste-120-pessoas-2026-12-27)

Em construção. A medida com 120 pessoas ainda não foi feita com este código.

- **A fila fica na nuvem.** A função do banco do piloto tem até 15 cópias (`reserved_concurrent_executions`), cada uma com a conexão dela. O pedido 16 leva o
  429 da AWS antes de rodar, e `contato/nuvem.py` espera a vaga e pede de novo. A página espera até 22 segundos no total, e quem chegou antes pergunta mais vezes.
  Antes a espera batia na porta do banco: às 11:16 de 27/12/2026 havia 64 conexões abertas para 10 vagas.
- **O teto de conexões vai de 10 para 40**, e o alarme de 9 para 30. O uso normal fica em 15, e chega a 30 nos minutos depois de uma publicação.
- **Uma chamada por página.** Sem os acessos da pessoa guardados, a tela pede os acessos e a lista juntos (`acesso.cascata_e_pagina`), no Início, na busca e em Fornecedores.
- **A manhã começa quente.** O leitor das 5 h termina relendo as tabelas e os índices das telas (`telas.reler`, migração 0071, com o `pg_prewarm`).
- **O envio que cai não se perde.** Quando os 22 segundos acabam, ou a resposta se perde no caminho, a página guarda o que a pessoa escreveu, diz que vai enviar sozinha e manda
  de novo quando o sistema responde. O banco reconhece o envio repetido (`contato/envio_unico.py`, tabela `envio_da_tela`, migração 0071) e grava uma vez só. O cadastro de
  usuário e a troca de senha passam a enviar sem sair da página, porque a senha não volta em página nenhuma. Sem vaga a página espera o tempo que for. O envio que cai com o
  sistema de pé sai até 3 vezes, e depois o texto volta no formulário.
- **Permissão nova da publicação:** `lambda:PutFunctionConcurrency`, para pôr o limite de cópias, e `lambda:DeleteFunctionConcurrency`, para o tirar se o pacote voltar atrás. As
  duas cabem no teto de hoje, e a própria publicação as dá a si mesma no passo do vínculo. O passo novo espera a permissão valer antes do apply da carga.
- **A migração é a 0071.** A 0069 e a 0070 são do rascunho 474. O banco recusa numeração com salto, e por isso este pacote sobe junto com elas ou depois.

O pacote 464 (preços firmes) limita a lista de espera do índice das palavras em 64 kB. Sem ele a carga dos preços deixa a busca lenta, com qualquer número de pessoas.
