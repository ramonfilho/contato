## Sem tag, 27/12/2026 (branch redator-final-2026-12-27)

- As quatro frentes do redator num ramo só: a junção dos documentos (um valor, uma regra por assunto, frase inteira), as perguntas à secretaria, o valor em reais na nuvem e a
  escrita na nuvem com a troca de um dado por clique. A escrita usa o Opus 5.6, e a pesquisa das perguntas usa o Sonnet 5.6.
- A parte do valor no estudo é sempre do programa (`contato/valor_preliminar.py`). Com três preços de cada item ela traz o total. Sem eles, traz o previsto na linha do plano anual, dito
  como previsão, e a faixa das compras parecidas de cada item, que agora também vem do banco da nuvem (`pesquisa_de_precos.preliminar`, campo `perto`).
- A página Complete o pedido e a página da compra mostram o mesmo bloco: até três perguntas e a lista do que o sistema já preencheu. O botão confirma tudo o que está na tela.
- O que está no pedido vence a conta do sistema: a sugestão do raticida dizia 625 porta-iscas, e o pedido comprava 800. Agora ela diz os 800 e quanto cabe a cada um (`perguntas_da_compra._no_pedido`).
- A estimativa sem documento sai escrita como "estimativa do sistema", também no aviso do documento, e a pergunta concorda com o nome: "Quantas piscinas esta compra atende".
- Quem confirma o pedido antes de a linha do plano anual chegar segue na hora, e o estudo começa. A linha espera na página da compra, com o botão Confirmar a linha, e entra sozinha quando o sistema a acha (`etapas_da_compra.o_que_completa`, `tela_da_compra.linha_que_falta`).
- O edital lê o termo aprovado como está gravado. Nada do que a IA ou a pessoa escreveu muda sem um clique.
- A requisição por regra, as três liberações e o Pronto para publicar (rascunho 443) entram no caminho de dois cliques. A requisição nasce pronta na aprovação do termo e acompanha o termo que
  voltou e foi aprovado de novo. Com o sim da CCOAF, o edital começa sozinho, e os números da capa ficam para o fim também na página da compra.
- A segunda rodada do preparo espera a primeira (`complemento.pegar_a_vez`): quem confirmava logo depois de abrir o pedido pagava duas vezes a pesquisa do objeto e a conferência dos preços.
  A vez vale também entre duas abas na escolha do modelo, na página dos preços e no estudo. Quem morre perde a vez em 90 segundos.
- O prazo que acaba com documento de outro órgão por conferir não vira mais compra sem modelo. O sistema tenta de novo sozinho, na página aberta e, com ela fechada, na função do redator. O estudo
  só começa sem modelo quando nenhuma compra serve, ou quando o documento que falta não abriu em 30 minutos de tentativas (`segue_sozinho.NAO_ABRE_EM`).
- A multa por não cumprir o contrato inteiro é de 30% nos quatro documentos, lida do Decreto municipal 1.998/2026 (`contato/multas_do_decreto.py`). O termo dizia 10%.
- Nenhum documento pede posto de 44 horas (`contato/jornada_de_trabalho.py`). O redator escreve 42, ou 40 a partir de 16/12/2027, e a parte leva o aviso com a Emenda Constitucional 141/2026.
- Na nuvem, a função do redator passa a poder chamar a do vetor de sentido e recebe quatro nomes no ambiente (`compras_redator.tf`). Nenhum mecanismo novo.
