## Sem tag, 02/01/2027 (branch testes-sem-sorte-2027-01-02)

- Cinco testes deixam de falhar por sorte, e nenhum código do sistema muda.
- `tests/test_campos_limpos.py`, a marca invisível em qualquer campo: as consultas que a tela faz ao mesmo tempo chegam em qualquer ordem, e só elas são
  comparadas sem a ordem. O conteúdo, a quantidade e a ordem das outras chamadas continuam conferidos.
- `tests/test_tela_do_piloto.py`, a secretaria vê só o que é dela: as duas páginas de "não encontrada" abrem com a hora parada, porque a página diz quantos
  segundos faltam da sessão. A comparação continua letra por letra.
- `tests/test_redator_na_nuvem.py`, o serviço fora do ar por 7 minutos: só os 7 minutos da queda andam depressa. Antes, a máquina cheia gastava em 1,6 segundo
  os 8 minutos que sobravam, e o documento passava para a etapa seguinte.
- `tests/test_compras_para_escolher.py`, a página no clique já com a lista: a ordem conferida é a de quem pede, e não a de quem começa a andar primeiro. O vetor
  continua pedido antes de a cascata ser lida, e calculado uma vez só.
- `tests/test_juiz_da_base_de_leitura.py`, a resposta cortada não derruba as outras: a cortada chega primeiro, seja qual for a das cinco que a pegou.
