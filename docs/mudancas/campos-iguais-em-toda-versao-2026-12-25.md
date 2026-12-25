## Sem tag, 25/12/2026 (branch campos-iguais-em-toda-versao-2026-12-25)

- A lista dos caracteres que a limpeza de campo tira ou troca por espaço fica escrita em `contato/caracteres_dos_campos.py`. O servidor a usa, e a página a
  recebe na marca do script. Antes cada lado tinha a sua cópia, e a do espaço perguntava ao Python e ao navegador o que é espaço.
- No ar nada estava diferente: os 1.114.112 códigos dão a mesma limpeza no Python 3.11 e no 3.13. O que falhava no 3.13 era o teste, porque a tabela nova
  do Python passou a conhecer seis hieróglifos (U+13441 a U+13446) que a nossa faixa já tirava nas duas versões.
- A faixa ficou exata: somem os sinais de formato do hieróglifo e os dois em branco. Os que têm desenho, ou mudam o desenho do vizinho, ficam.
- A suíte inteira no Python 3.13 passa a barrar. O nome que a proteção da linha principal exige só fica verde com as duas versões verdes. Por cima do 419.
