## Sem tag, 23/12/2026 (branch sistema-volta-sozinho-e-chave-leve-2026-12-23)

- Quando o banco não responde, a tela do piloto não pede mais para tentar de novo. Ela mostra "Estamos abrindo esta página.", pergunta sozinha a cada
  3 s e abre a página quando o sistema volta. Depois de 1 minuto a frase vira "O sistema está fora do ar. Esta página volta sozinha.".
- O envio que cai (abrir pedido, cadastrar usuário, escolher a compra) não é refeito, porque pode ter sido gravado. A tela diz que ele não foi confirmado
  e abre a página que mostra o que ficou gravado.
- A rota `/no-ar` responde 200 só quando o banco responde. Quem estava entrando ou saindo espera por ela.
- O painel do Plano anual, fora do menu, usa o mesmo bloco no lugar do botão "Tentar de novo". O "Envio recusado" não pede mais para enviar outra vez.
- `nuvem.ler_parametro` lê o Parameter Store pela chamada leve quando roda numa Lambda, e cai no boto3 se ela falhar. A cópia nova da tela esperava o boto3
  antes da primeira pergunta ao modelo.
- Nenhum banco, tabela, migração, permissão ou recurso novo na nuvem.
- Testes: `tests/test_sistema_volta_sozinho.py`, `tests/test_tela_velocidade.py` e `tests/test_tela_do_piloto.py`.
