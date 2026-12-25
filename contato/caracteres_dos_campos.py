"""Os caracteres que a limpeza de campo tira ou troca por espaço, escritos um por um (25/12/2026).

Para que serve: a página e o servidor comparam o texto do pedido, e por isso limpam igual. A lista é uma só, e não pergunta nada ao Python nem ao navegador,
porque cada um traz a tabela de caracteres da versão dele (o Python 3.11 traz a Unicode 14, e o 3.13 da nuvem traz a 15.1).
Quem usa: contato/tela_do_piloto.py (limpo) e a página, que recebe as duas listas na marca do script (contato/tela_visual.py) e as lê no tela.js.
Forma: códigos em hexadecimal separados por espaço, e a faixa com um hífen no meio."""
from __future__ import annotations

import re

# O que não aparece e some.
SOMEM = (
    "ad 34f 600-605 61c 6dd 70f 890-891 8e2 "       # hífen opcional, junção e sinais de formato do árabe e do siríaco
    "115f 1160 3164 ffa0 "                          # as letras em branco do coreano
    "17b4-17b5 180b-180f "                          # vogais sem desenho do khmer e seletores do mongol
    "200b-200f 202a-202e 2060-206f "                # espaço de largura zero, junções e direção do texto
    "2800 "                                         # o espaço do braile
    "fe00-fe0f fff0-fffc "                          # seletores de variação, anotação e o que sobra da figura copiada
    "110bd 110cd 13430-1343f 13441-13442 "          # sinais do kaithi, formato do hieróglifo e os dois em branco dele
    "1bca0-1bcaf 1d173-1d17a e0000-e0fff"           # taquigrafia, notação musical e etiquetas
)
# O que vale por espaço e vira um espaço só.
VIRAM_ESPACO = (
    "0-20 7f-a0 "                                   # controle, quebra de linha, espaço e espaço que não quebra
    "1680 2000-200a 2028-2029 202f 205f 3000 "      # os espaços de outras larguras e línguas, e as quebras de linha e de parágrafo
    "feff"                                          # a marca de começo de arquivo
)


def expressao(lista: str, depois: str = "") -> re.Pattern[str]:
    """A expressão que acha qualquer caractere da lista. `depois` é o que vem atrás da classe, como o + de um ou mais."""
    faixas = ("-".join(f"\\U{int(ponta, 16):08x}" for ponta in faixa.split("-")) for faixa in lista.split())
    return re.compile(f"[{''.join(faixas)}]{depois}")
