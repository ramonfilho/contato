## Sem tag, 25/12/2026 (branch python-da-nuvem-2026-12-25)

- A releitura das 6h às 11h volta a funcionar. Desde a publicação das 02:02 de 25/12/2026 toda chamada dela morria em segundos com `NameError`, em `ler_passada` (`carga_mapa/laco.py`, linha 1204): a variável de uma compreensão tinha o nome de uma variável de fora da função, e do Python 3.12 em diante a de fora se perde. A nuvem roda o 3.13, e os testes rodavam no 3.11. Muda só o nome da variável.
- A CI roda os testes dos leitores do Portal também no Python da nuvem (3.13), e eles barram. A suíte inteira no 3.13 fica para o pacote seguinte: nela já caíam `tests/test_campos_limpos.py` e `tests/test_conexao_da_funcao.py`, e na segunda rodada um teste travou.
- `tests/test_python_da_nuvem.py` lê todo arquivo pela gramática do Python e reprova o mesmo padrão em qualquer lugar. Ele também reprova a função ou o contêiner que ficar em outra versão do Python, e a CI que não rodar a versão da nuvem.
