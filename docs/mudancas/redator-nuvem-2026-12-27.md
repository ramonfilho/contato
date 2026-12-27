## Sem tag, 27/12/2026 (branch redator-nuvem-2026-12-27)

- A função `carga-mapa-compras-redator` (`contato/lambdas/redator.py`, `carga_mapa/terraform/compras_redator.tf`) escreve o estudo técnico e o termo de referência na
  nuvem e grava cada parte assim que ela fica pronta. Ela nasce desligada (`redator_ligado`), e desligada a tela recebe o nome vazio em `CONTATO_TELA_FUNCAO_REDATOR`.
- O serviço do modelo caiu: a função espera e tenta sozinha. Caído até o fim dos 15 minutos, ela chama a etapa seguinte, que continua da parte em que parou, e o alarme avisa.
- Só uma rodada escreve cada documento por vez (migração 0059, `documento.pegar_a_vez` e `documento.soltar_a_vez`). Quem grava sem o campo `vez` continua como antes.
- Cada documento grava uma parte de cada vez, porque o banco aceita 10 conexões ao todo e as telas usam as mesmas.
- A tela Custo de IA mostra uma linha por documento, com o nome certo e o custo da chamada que caiu no meio.
- Aviso de crédito (`contato/gasto_da_chave.py`): um e-mail com US$ 100 gastos, um com US$ 150 e um quando sobram US$ 40, cada um com quanto foi gasto e quanto sobra. A soma começa
  do que está no parâmetro da chave mais `_credito` (`ja_gasto_usd`), para contar o gasto antes da publicação e os testes fora da nuvem.
- Toda chamada paga passa por `rodada.anotar_gasto_da_chave`. A classificação das decisões não passava, e `tests/test_toda_chamada_paga_e_anotada.py` reprova a chamada nova que não passar.
- Sem crédito, ou com a chave recusada, a função relê o cofre, manda o e-mail na hora e guarda o documento onde ele parou. `redator.continuar` chama de novo todo documento parado
  (`documento.parados`, migração 0059), e o comando da troca, no Mac do Ramon, é quem pede.
- `redator.pronto` diz a versão da chave que a função lê. Com `chamar`, faz uma chamada mínima em cada modelo do redator.
- A nuvem não repete a rodada que morreu. A página do documento vê que a escrita parou e chama o redator de novo.
- O edital e a minuta do contrato saem pela mesma função (`edital.RedacaoDoEdital`), a partir do termo de referência que está no banco, com o tempo e o custo de cada chamada gravados.
- Os números do edital, do processo e do pregão não seguram mais o parecer nem a autorização. Quem os pede é o "Pronto para publicar".
- Os dias úteis do edital usam os dias sem expediente de Contagem com a fonte oficial de cada um (`contato/feriados_de_contagem.py`). Entrou o feriado municipal do Jubileu de Nossa Senhora
  das Dores, na sexta antes da Sexta-feira da Paixão (19/03/2027), que faltava, e a Quinta-feira Santa. Saiu o dia 08/12, revogado em 2018. O decreto de 2027 ainda não foi publicado: até lá, a
  emenda de feriado e o Dia do Servidor não contam para a data da disputa e contam para o limite da impugnação, e nenhum prazo fica curto.
- `tests/test_percurso_dos_quatro_documentos.py` leva uma compra só do pedido aos quatro documentos, pelas páginas, com a função morrendo no meio, o crédito acabando e dois cliques juntos.
- Nenhuma chamada do redator leva CPF ao modelo: a regra de `contato/porta_do_cpf.py` passa em todo texto que sai da função (`EscritorDaChavePaga`).

A ficha da compra (o prazo, quem recebe, o pagamento, a garantia, a amostra, a multa, as medidas e a cota de microempresa, com a origem de cada um) fica guardada na tabela `ficha_da_compra`, na migração 0059. O estudo decide, e os outros três documentos leem dela. A pessoa corrige um dado num documento e os próximos já saem certos. O aprovado não muda, e a página dele mostra o que ficou diferente (`contato/ficha_guardada.py`).

O dado corrigido numa parte muda sozinho só na célula de quadro que é aquele dado. No texto, a página mostra cada frase que ainda diz o valor de antes, com as certas já escolhidas, e a pessoa resolve com um clique: "Trocar as escolhidas" muda as frases, e "Está certo assim" deixa o texto como está. As duas respostas ficam gravadas com o nome de quem clicou, e outro clique desfaz. O edital e a minuta vão no mesmo envio, e mudam juntos (`contato/troca_do_dado.py`, coluna `trocas` da `ficha_da_compra`, na 0059). Os cliques são provados nos motores do Safari e do Chrome, com o usuário do ar no banco (`tests/test_frases_no_navegador.py`).

O Anexo I do edital é o termo aprovado, letra por letra, e ninguém o corrige no edital. Quando um dado muda depois da aprovação, a página diz a quem está com a vez o que o termo ainda diz, o edital não segue assim, e um clique resolve: devolve o termo, com o motivo pronto, para a secretaria escolher as frases que mudam, ou diz que o termo está certo assim. Aprovado de novo, o termo entra no Anexo I na mesma gravação, e a compra volta direto ao edital quando a requisição não fala do que mudou.

O preço de uma unidade abaixo de um real sai com quatro casas no termo, no edital e na minuta.

O edital e a minuta dizem o prazo que está na ficha do banco quando o termo confirma o mesmo valor: a leitura do termo tomava "das 8 às 16 horas" por prazo da entrega. A medida do requisito que repete um prazo corrigido também muda.
