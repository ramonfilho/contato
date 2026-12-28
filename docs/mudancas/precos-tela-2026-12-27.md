## Sem tag, 27/12/2026 (branch precos-tela-2026-12-27)

- A página da pesquisa de preços do sistema de compras (`contato/tela_dos_precos.py`, em `/precos`): cada item abre no lugar, com o preço, o total, quantos preços
  valem, de que compra veio cada um e o motivo dos que não valem. O filtro deixa só o que pede atenção.
- O item com menos de três preços traz a justificativa escrita, o texto do pedido pronto para as empresas, quem já vendeu, quem foi consultado e o lugar de anotar a
  resposta com o arquivo da proposta. Enviar ao setor de compras só acende quando cada item tem três preços ou a justificativa.
- A tabela `consulta_a_empresa` guarda a empresa que recebeu o pedido e o dia (`contato/empresas_consultadas.py`), porque o decreto 826/2023 pede no processo a relação de
  quem não respondeu. A migração é a 0061. A 0059 é da vez do redator e a 0060 é da segurança, e os testes completam as duas até elas chegarem.
- A pesquisa sai em planilha e em tabela para colar no processo (`contato/tabela_dos_precos.py`), com os oito conteúdos do art. 3º do decreto.
- O roteador da tela lê envio com arquivo de até 4 MB, só em `/precos`.
- Os preços começam a ser procurados quando o pedido vira compra, sem ninguém esperar, e a página deles continua o preparo (`contato/preparo_dos_precos.py`). A chamada que
  cai é feita de novo pelo `compra.js`, e nenhuma frase pede à pessoa para tentar outra vez.
- O serviço feito para um contrato só mostra a frase no lugar da lista de preços e abre direto no pedido às empresas.
- O decreto 826/2023 não diz quantos dias a empresa tem para responder (art. 5º, § 2º, I): o pedido vem com 5 dias úteis, e a pessoa troca o dia num campo. O arquivo da
  proposta é obrigatório, porque o decreto pede proposta formal (art. 5º, § 2º, II) e os documentos que dão suporte ao valor (art. 3º, VII).
- Só o item aberto vem com os preços dentro, e os outros buscam os deles no clique (`consultadas.um_item`). Com 50 itens de 60 preços a página foi de 5,4 MB para 0,2 MB.
- Usar todas as justificativas é uma chamada só ao banco (`precos.justificar_todas`), no lugar de uma por item.
- A mesma empresa conta uma vez por item, com a proposta mais nova. Quem respondeu se escolhe na lista das consultadas, e o nome comparado não olha acento, pontuação nem o tipo
  da sociedade (`pesquisa_de_precos.chave_da_empresa`).
- O preço do Portal Nacional, que tem número negativo de até 17 algarismos, sai e volta para a conta. O preço de menos de um real aparece com as quatro casas também na planilha.
- A justificativa cita a fonte verdadeira de cada preço usado: quantos vieram do Tribunal de Contas de Minas Gerais e quantos do Portal Nacional de Contratações Públicas, com o
  estado de quem comprou. Antes ela dizia Minas Gerais também para o preço de outro estado.
- A resposta da empresa sai sem trocar de página. Recusada, ou com o sistema fora do ar, o arquivo continua escolhido e o que a pessoa escreveu continua no lugar. O envio que se
  repete sozinho entra uma vez só.
- O banco também recusa o que chega fora da vez, e o que chega depois de a pesquisa ser enviada ou fechada (trava_da_pesquisa_de_precos, na migração 0061).
- A página dos preços não abre mais de novo sozinha. A lista vem inteira na hora, e o preço de cada item entra na linha dele quando fica pronto, sem mexer no item aberto nem no que a pessoa
  escreve (`trazOsPrecos`, no `compra.js`). O total e o envio só aparecem com todos os preços. O item já conferido não muda quando duas chamadas do preparo andam juntas.
- Enquanto os preços chegam, o que está debaixo do mouse não sai do lugar, nem quando o item aberto acima dele ganha os preços de dentro. Vale para outro item da lista e para o botão de enviar. O item aberto antes da hora guarda a frase da espera até o que há dentro chegar, e a frase da contagem não anda para o lado.
- A página da compra tinha um botão apertado, o Preencher do responsável e do prazo, porque o estilo da página dos preços usava uma classe com o mesmo nome. O Chrome do GitHub acusou, e o estilo agora só vale para as partes que mudam na página dos preços.
- A pergunta que a página dos preços faz sozinha, de 2 em 2 segundos, não entra no aviso de lentidão do lote 29.
