## Sem tag, 02/01/2027 (branch prova-da-tela-a-mao-2027-01-02)

- **A tela aberta à mão vale como prova depois de uma rodada rápida (Decisão 419).** A publicação só fecha quando cada função que mudou roda certo, e a prova da tela era só o passo da publicação que abre a
  entrada. O caminho rápido troca a tela minutos depois, e o lote ficava sem conferir para sempre.
- **Como se abre.** `python3 prova_da_tela.py`, depois de cada rodada rápida. O programa abre a página Esqueci a senha pelo site e escreve a hora, a resposta e a versão da função.
- **O que continua recusado.** Ninguém abriu. A abertura é de antes da troca ou de outra versão. A última abertura não deu certo. A publicação do lote não tinha aberto a entrada.
- **O que a prova não alcança.** Ela diz que a função sobe e desenha uma página. A página que mudou se prova à parte.
- **Para ligar.** Nada muda na nuvem nem no site. O programa da conferência mora fora do repositório. Depois da conferência deste pacote, a cópia deste arquivo vai para o lado dele, e ele passa a chamar
  `procura` na função da tela, quando a prova pelo passo não serve.
- Testes: `tests/test_prova_da_tela.py`.
