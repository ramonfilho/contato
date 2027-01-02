## Sem tag, 02/01/2027 (branch varias-pessoas-juntas)

- Traz o PR 526 (a busca do item mais leve, com prazo de 2 segundos), já junto com a linha principal de 02/01/2027.
- **A causa.** No ar, 3 pessoas juntas passavam e 5 travavam. A busca do item pesa tanto que o banco só dá conta de uma por vez: cada uma a mais atrasa todas. A função do banco tem 15 cópias, as
  buscas lentas ocupavam as 15, e as telas ficavam sem vaga. Nos preços havia uma segunda fila: a busca rodava com a trava das gravações (`db.escrever`), e todas as gravações do sistema esperavam.
- **As vagas** (`contato/vez_da_busca.py`): três buscas pesadas ao mesmo tempo, para todas as pessoas juntas. Os preços usam duas, e uma é só do item. Cada vaga é uma trava do Postgres que acaba com
  a transação. Quem não acha vaga volta na hora com `sem_vez`, e a tela pergunta de novo, sem ocupar cópia na espera.
- **A trava das gravações**: `precos.candidatos` e a procura de `precos.ler` só leem, e agora rodam fora dela. As compras achadas são as mesmas.
- **A página que desiste**: a escolha do item espera vaga por até 1,5 segundo, e a consulta da linha, por até 5. Depois disso a busca nem começa. A consulta da linha tem 2,5 segundos no banco, e não 7,5.
- **O prazo da escolha do item** (Decisão 397): 5 segundos na página (eram 4) e 4,5 no servidor (eram 2,8).
- A IA não muda: nem modelo, nem texto, nem as opções. As consultas repetidas dos preços ficaram como estavam.
- Nenhuma migração, tabela ou recurso novo na nuvem. Para desfazer, basta voltar o código. No minuto entre a troca das duas funções, a tela velha que recebe `sem_vez` mostra a linha sem a escolha da IA, e
  o preparo dos preços tenta de novo.
- **Conserto de dois achados da conferência** (02/01/2027). O preço que a página acha sozinha não é mais gravado por cima do preço que chegou durante a busca, do preparo ou de outra página: dentro da
  gravação, o programa relê a história do item. Antes a linha a mais era lida como pedido de pesquisa nova, e o valor podia mudar sem ninguém pedir. Essa busca também usa as duas vagas dos preços. A
  página espera a vaga por até 5 segundos, depois abre com o que há e pede o resto em seguida. A planilha e a folha do processo esperam o que a página puder, e sem vaga sai a página de espera.
- Testes: `tests/test_vez_da_busca.py`.
