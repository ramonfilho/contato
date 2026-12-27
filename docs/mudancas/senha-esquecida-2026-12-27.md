## Quem esqueceu a senha troca a própria senha (27/12/2026)

- **O que muda para a pessoa.** A entrada tem "Esqueci a senha". A pessoa escreve o e-mail, recebe um código de 6 números e cria a senha nova. O código vale 15 minutos e uma vez só, e morre no quinto erro.
- **Quem tem cadastro não aparece.** O pedido do código e a entrada respondem igual para o e-mail com e sem cadastro. A senha errada, a conta que espera os 15 minutos e o e-mail sem cadastro leem a mesma frase.
- **E-mail recusado.** O serviço de e-mail pode recusar o endereço da pessoa e aceitar a caixa de teste, e a diferença diria quem tem cadastro. Por isso a página, os limites e o pedido guardado ficam iguais com o e-mail aceito e com o recusado, e a página manda procurar quem cuida dos acessos. O pedido recusado conta no limite. A equipe recebe um e-mail no toque seguinte, de 5 em 5 minutos, pelo aviso de lentidão (`contato/aviso_de_lentidao.py`).
- **Limites.** Por pessoa, 3 pedidos em 15 minutos e 10 por dia. Por endereço de internet, 400 por hora e 1.200 por dia, porque a prefeitura sai inteira por um endereço só. O teste faz 360 pedidos de 120 pessoas na mesma hora.
- **Defeito achado com o usuário do ar.** O pedido lia o nome da prefeitura numa tabela que o usuário `compras_app` só enxerga quando a transação diz qual é. Ninguém com cadastro receberia o código. Os testes deste pacote agora abrem o banco com esse usuário.
- **Antes de entrar na linha principal.** Entrar já publica, então o Ramon roda antes `python3 scripts/aws/liga_o_email_da_senha.py --aplicar` (infra/github/README.md, última seção). O comando roda de qualquer pasta. Sem ele a publicação para com acesso negado.
- **Banco.** Migração 0068, tabela `codigo_da_senha`. As linhas saem depois de um dia, pela rotina do dia.
- **Desfazer.** `--volta` no mesmo comando tira a permissão, os registros e o remetente. O desfazer da tabela está no começo da 0068.
