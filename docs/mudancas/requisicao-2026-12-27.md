## Sem tag, 27/12/2026 (branch requisicao-2026-12-27)

A compra anda da requisição até o Pronto para publicar, com as três liberações que vêm de fora do setor de compras.

- **A requisição** nasce pronta na mesma hora em que o termo de referência é aprovado, sem modelo de linguagem: itens, quantidades, valores, dotação sugerida, o motivo do estudo técnico, o responsável e o prazo. A pessoa confere, copia para o Sigma e envia. O texto é de `contato/requisicao_da_compra.py`, e a gravação, de `contato/requisicao_no_banco.py`. O responsável, o prazo e o número do SEI que mudam na página da compra mudam nela também, enquanto ela não foi enviada.
- **Há dinheiro?** O setor de compras registra a resposta da CCOAF com sim ou não, o dia e o número. O edital só começa depois do sim. O não devolve a requisição à secretaria, com o motivo.
- **O parecer do jurídico** é favorável, com correções ou contrário, com o arquivo anexado ou o texto. Com correções ou contrário, a compra volta ao edital com o motivo à vista, e precisa de um parecer novo.
- **A autorização da autoridade** abre a última etapa.
- **Pronto para publicar** reúne os documentos, pede os números do edital, do processo, do pregão e do SEI, põe cada um no lugar dele no edital e na minuta, e conta a data da disputa de novo pelos dias úteis do decreto municipal 973/2023 (`contato/regras_da_publicacao.py` e `contato/publicacao_da_compra.py`).
- **O banco** ganha na migração 0063 a resposta, o dia, o número e o texto em `andamento_da_compra`, e a tabela `arquivo_da_liberacao`, para o PDF do parecer. O nome de cada campo de `campo_da_compra` passa a ser conferido pelo código, e um campo novo não precisa mais de migração.
- **A previsão de recursos** (decreto 361/2021, artigos 1º, IV, e 2º) sai pronta na parte 7 da requisição, com botão de copiar, porque o decreto a exige antes da ida à CCOAF (`contato/previsao_de_recursos.py`). A despesa que acaba no ano usa o formulário do anexo III, e a que passa de 31 de dezembro usa o do anexo IV, com o valor dividido pelos meses do contrato. O formulário oficial cita o art. 6º, XXXIII, j, que não existe na Lei 14.133/2021, e aqui sai o XXIII, j, que é o da adequação orçamentária. As assinaturas continuam no SEI.
- O cursor já está no primeiro campo quando a página acaba de carregar (contato/tela_estatica/tela.js). Antes ele chegava um instante depois, e num computador ocupado quem entrava só com o teclado perdia a primeira letra do e-mail e era recusado.
- A compra inteira passa pela pesquisa de preços de verdade (rascunho 438), e o teste dela vale também para serviço, com o prazo de 10 dias úteis na data da disputa.
- Na requisição, cada botão de copiar fica junto da frase dele, o valor em reais não quebra em duas linhas, e a última etapa diz a hora em que ficou pronta.
- A página que se troca sozinha (o fim da escrita, os preços prontos e o sistema que voltou) cancelava o link ou o envio em que a pessoa tinha acabado de clicar. Agora a troca espera a vez dela (`trocaSozinha`, em `contato/tela_estatica/tela.js`), e `tests/test_troca_sozinha_no_navegador.py` prova isso nos dois motores.
- Toda operação do banco nos testes roda com as permissões do usuário do ar (`tests/usuario_do_ar.py`, igual ao do pacote 458). Nenhuma permissão deste pacote faltava.

## O que a conferência de 27/12 devolveu
- Trocar um número já gravado mudava o texto aprovado: o Decreto 11/2027 virava 12/2027. Agora a compra guarda até que linha vai o texto aprovado (o campo `ultima_parte_aprovada`), e toda troca preenche de novo esse texto. Só mudam os lugares reservados: o que está marcado como `[FALTA: ...]`, a linha da capa que é só de um número, a frase da abertura e o quadro das datas.
- Nenhuma liberação entra sem o que veio no papel. A regra está em `liberacoes_da_compra.conferir`, no lado do banco, e vale para a CCOAF, o jurídico e a autoridade.
- A compra não sai do Pronto para publicar sem os números, e o número do SEI já gravado só muda junto com eles.
- A tabela de mais de três colunas vira uma lista no celular, e nenhuma palavra quebra no meio.
