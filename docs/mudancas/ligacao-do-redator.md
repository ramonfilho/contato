## Sem tag, 31/12/2026 (branch ligacao-do-redator)

A escrita nova do termo de referência e do estudo técnico, com as quatro peças num ramo só (`ligacao-contrato`, `ligacao-entrada`, `ligacao-nascimento` e `ligacao-tela`, cada uma com a nota dela). A base é o
`obra-primeira-parte`, e este ramo entra depois dele. Não tem migração. A chave `CONTATO_ESCRITA_DA_COMPRA` nasce desligada, e com ela desligada as páginas e as respostas do sistema são as de antes.

- **O programa que escreve está aqui, desligado (01/01/2027).** São as duas versões, em `contato/escrita_versoes/`: a só com código (sem_ia_4) e o agente redator (agente_redator_5_congelada). A chave
  `CONTATO_ESCRITA_DA_COMPRA` tem os três valores, desligada, sem_ia e agente_redator, e a escolha é do Ramon. Quem escreve é a função do redator, que já existe. A versão sem IA não chama o modelo e funciona com
  `redator_ligado` desligado. Por isso a tela ganhou a variável `CONTATO_TELA_FUNCAO_DA_ESCRITA`.
- **A cópia de uma versão mais nova** é `python -m scripts.copia_a_escrita --sem-ia PASTA --agente-redator PASTA --tabelas ARQUIVO`. O `versoes.json` guarda o sha256 de cada arquivo, e o teste reprova a
  mudança feita à mão. Os dados tirados de compras publicadas não entram no repositório. Eles vão para ARQUIVO.
- **Antes de ligar a chave**, mande ARQUIVO ao banco pela operação `escrita.guardar_tabelas`, com o campo `tabelas`. Sem isso o horário da entrega vira pergunta, e algumas sugestões não aparecem.
- **A IA que cai não chega à pessoa.** O sistema espera e pergunta de novo sozinho, a resposta que não fecha um documento conta no teto do dia, e a rodada que morre depois de pagar continua do mesmo texto.
- **O gestor do contrato** saiu das perguntas. Ele é um campo fixo no alto da página, com o último que a secretaria usou noutra compra, e não conta como dado que falta.
- **O motivo do fabricante** em aberto segura o envio do estudo e do termo, na página e no banco.
- **O sistema reconhece o fabricante no pedido (01/01/2027).** `contato/fabricante_no_pedido.py` lê o texto de cada item e diz se ele escolhe um fabricante ou modelo, ou se só cita um, como em "para impressora HP"
  ou "ou similar". A entrada leva a norma do art. 41, I, da Lei 14.133/2021, e a versão sem IA pergunta o motivo só dos itens que o indicam. Antes ela dizia que não havia fabricante. O nome que não está na lista,
  sem a palavra "marca" nem código de modelo, ainda passa sem ser visto.
- **A trava do fabricante não depende do nome do lugar.** O agente redator escreve "por que precisa ser HP", e o sistema reconhece pela frase, pela pergunta ou pelo nome.
- **O documento escrito de novo não pergunta outra vez.** O agente redator recebe o que a secretaria já respondeu, com o pedido de manter os lugares. A mesma pergunta com outras palavras é reconhecida, e a resposta
  entra. As respondidas contam nas 5 da compra, nas duas versões. A resposta que perdeu o lugar, e a sugestão que a pessoa tinha mudado, aparecem na página quando não couberem no texto novo.
- **A verba continua num campo só (#512), também na escrita nova.** Quem escreve recebe o código, e o banco guarda a marca, na parte e no que a ficha sabe dela. Trocar a verba muda a página na hora e só pede texto
  novo quando muda a natureza da despesa. A resposta que traz um código de verba é recusada, e a página diz que ele se troca no campo. O plano anual chega às versões como sim ou não.
- **A data da aprovação** de seguir sem estudo entra no termo, e a versão sem IA não a pergunta mais.
- **Três operações novas** na função do banco: `escrita.guardar_tabelas`, `escrita.ler_tabelas` e `escrita.medidas`, a conta das escritas por versão. Nenhuma migração. O pacote das funções ganhou o PyYAML.
- **O aviso do texto novo.** Quando o sistema escreve de novo, a página diz por quê. A parte corrigida à mão que não existe mais no texto novo aparece no aviso, com o que estava nela.
- **Confirmar não é mudar.** Quem só confirma a forma que o sistema já tinha sugerido não faz o termo aprovado voltar.
- **O número da versão** do documento segue a conta do ramo da obra, em que cada forma da compra tem as versões dela.
- **O Enviar espera a resposta entrar.** Quando a resposta é recusada, quando outra pessoa respondeu antes ou quando o texto mudou com a página aberta, o documento não vai. A página diz por quê, e o que a
  pessoa escreveu no campo recusado continua nele. `documento.responder` ganhou o campo `sobre`, que é opcional e diz qual texto estava na tela.
- **A resposta muda sempre.** Ela também muda depois de o documento ser escrito de novo, na tabela e no termo. A ficha guarda o texto sem as respostas, e saiu a lista de linhas que fazia isso só para a primeira escrita.
- **O número com palavra.** "3 mil" entra na conta como 3.000. Com "2 dúzias", "3 e meia" ou "50 centavos" o sistema não faz a conta, e a página pede o total.
- **O texto e a tabela têm cada um a sua resposta (01/01/2027).** Quem corrige a frase de uma parte continua mudando o número da tabela dela pelo campo, e o total acompanha. Antes a tabela ficava sem campo.
  Quando o sistema escreve de novo, a frase corrigida continua, e a tabela da parte é a nova.
- **`documento.responder` só diz `gravada` quando a resposta entrou.** A que não tem mais lugar no texto volta em `sairam`, e a página diz isso com o que a pessoa tinha respondido.
- **A resposta dada durante a escrita não se perde.** Ela fica na ficha da compra, com quem a deu, a página mostra, e `documento.terminar` a põe no texto novo. A que não cabe mais aparece na página do texto novo,
  com o que a pessoa tinha respondido. Não tem migração.
- **A opção vale pelo texto que a pessoa leu, e não pelo número.** A mesma pergunta pode ser escrita de novo com as opções noutra ordem. O campo `lida`, opcional, leva a marca do texto.
- **O termo diferente do estudo aprovado** ganha uma frase na página do termo, que some quando os dois voltam a dizer o mesmo. Não pede clique.
- **Pequenos.** "1,200" na quantidade não entra na conta, e a página pede o total. O preço "10,5" sai como "R$ 10,50". A caixa Corrigir não diz mais que foi outra pessoa quando foi a própria, e não para quando só a
  tabela mudou. A página do estudo abre sozinha quando os preços acabam.
- **A prova** está em `tests/test_resposta_durante_a_escrita.py`, `tests/test_resposta_no_documento.py` e `tests/test_perguntas_no_navegador.py`.
- **A exigência da Anvisa sai inteira.** A versão sem inteligência artificial partia a frase na vírgula e juntava só um pedaço.
- **Saiu** a regra que obrigava a passar de novo pela requisição quando a forma muda. O ramo da obra já faz isso, com a chave ligada ou não.
- **A prova do caminho inteiro** está em `tests/test_ligacao_do_redator.py`, com quem escreve inventado e as duas versões da chave.
