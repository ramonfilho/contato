## Sem tag, 31/12/2026 (branch obra-primeira-parte)

A primeira parte da compra de obra. A engenharia manda o projeto e a planilha, e o sistema prepara o que vai em volta. Este ramo junta o `cortes-dia-4` (até 6e27af76) e entra depois dele. O pacote dos preços (#487) saiu daqui. Não tem
migração própria: os dados cabem em `campo_da_compra`.

- **O tipo.** O sistema reconhece sozinho a obra e o serviço de engenharia, pelo grupo do item no Catálogo Federal ou, no item sem código, pelo começo da frase. "Limpeza com mão de obra" e "tinta para a
  reforma da escola" são compra comum. Na dúvida entre obra e serviço de engenharia, vale obra. A pessoa muda o tipo com um clique, nos dois sentidos.
- **O que a pessoa recebe.** O documento do pedido em PDF, o recado para a engenharia e a folha em PDF com o que chegou e o que falta. Um botão copia o recado e baixa os dois PDFs.
- **Quando os papéis chegam.** Ela informa o número do processo no SEI, o valor da planilha, a data-base, o prazo e quais dos cinco papéis chegaram. O mesmo clique salva e baixa a folha. A folha diz
  "Informado pela secretaria, sem conferência do conteúdo".
- **Cliques.** No navegador, em 390 e 1280 pontos: 4 para pedir, ou 5 com a troca do tipo. Na volta são 3 quando chegou tudo, e no máximo 5. Escrever não conta como clique.
- **Reforma e manutenção** que precisam de planilha de engenheiro seguem o mesmo caminho.
- **O sistema não escreve em obra.** O estudo, o termo, o edital e a minuta ficam travados na tela e no servidor, com o redator ligado ou não.
- **O limite da dispensa.** Obra e serviço de engenharia usam o art. 75, I (R$ 137.634,36 em 2027), com o valor da planilha. As outras compras continuam no inciso II (R$ 68.817,19).
- **A obra que começou antes,** com o estudo já enviado, segue de onde estava e ganha o lugar de anotar os papéis. A compra comum que passou do estudo sem ter um volta a esperar a engenharia quando vira obra.
- **O que ficou para depois:** anexar arquivo, a entrada do engenheiro, a aprovação da planilha, a compra direta com a concessionária de energia e o estudo e o termo da obra.
- **O prazo no papel.** Na obra, o documento do pedido e a requisição dizem só o lugar, e o prazo é o da planilha da engenharia. Antes, o documento do pedido trazia os dias de entrega que o Complete o
  pedido sugere, e desmentia a folha que ia no mesmo arquivo.
- **A troca que faz a compra voltar.** A compra que passou do estudo sem ter um volta para ele quando vira obra. A página agora pergunta antes. A página aberta desde antes não pergunta, e o servidor
  recusa o envio dela até a pessoa confirmar. Desfazer depois não devolve as aprovações, e a pergunta diz isso.
- **A obra que já tem estudo.** Na etapa do termo e na do edital, a página diz que o documento é feito fora do sistema, sem botão de escrever, e oferece o recado ou a folha. O setor de compras lê o mesmo.
- **Duas pessoas na mesma obra.** A página manda de volta a última linha que mostrava (`sobre`), como a correção de uma parte do documento já faz. Só entra o que a pessoa mudou, e o que outra gravou no
  meio continua. Se as duas mudaram o mesmo campo, nada é gravado: a página volta com o que ela escreveu e, junto do campo, o que está gravado agora. Antes, a página velha apagava o SEI, o valor, a
  data-base, o prazo e os papéis.
- **Sair sem salvar.** O formulário dos papéis pergunta antes de a pessoa sair, também quando ela aperta o botão de outro formulário, como o do tipo e o da forma da compra. A pergunta dos outros
  formulários é do pacote de interface (`interface.js`) e vale em todas as páginas que já protegiam o que foi escrito.
- **O valor nos papéis.** Na obra que já tem a planilha, a requisição, a previsão de recursos, as liberações e o Pronto para publicar dizem o valor dela. Antes diziam o da pesquisa de preços, e o documento
  do pedido dizia outro. O valor escrito como 195,500.00, copiado de uma planilha em inglês, é lido certo em todas as telas.
- **O campo recusado** mostra a frase do erro junto dele.
- **O voltar do navegador.** Ele devolvia as caixas dos papéis como estavam antes, junto da linha de agora (`sobre`), e salvar apagava o que outra pessoa marcou. O formulário agora vem sempre com o que
  está gravado (`autocomplete="off"`).
- **Duas pessoas na mesma compra comum.** O responsável e o prazo de cada etapa e o número do SEI ganharam a regra dos papéis da obra: só entra o que a pessoa mudou, e o campo que as duas mudaram volta com
  os dois valores, sem gravar nada. Antes, a página aberta há mais tempo apagava o nome e o prazo. O envio recusado, como o de um dia que não existe, volta com o que a pessoa escreveu.
- **A obra em emergência** espera a engenharia. Só a compra comum em emergência vai direto aos preços.
- **O teste das duas pessoas.** A página nova tira o `feito=` do endereço assim que abre, e o teste às vezes olhava tarde demais e reprovava sem defeito na tela. Agora ele começa a esperar antes do clique.
