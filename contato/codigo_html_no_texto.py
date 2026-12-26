"""O sinal que a fonte mandou escrito como código HTML volta a ser sinal (26/12/2026).

Para que serve: o nome da compra, do contrato e da empresa aparecer como o órgão o escreveu. O portal nacional manda alguns com &quot; no lugar das aspas e
&amp; no lugar do &, e a tela mostrava o código. Em 26/12/2026 eram 12 das 893 compras, 15 objetos de contrato e 10 nomes de empresa.
Entrada: o texto como a fonte o mandou.
O que acontece: cada código fechado por ponto e vírgula (&quot;, &#8239;, &#x27;) vira o sinal dele, e o espaço de outra largura vira espaço comum. O código
dentro de outro (&amp;quot;) também é desfeito. O & sem ponto e vírgula fica como está: "FULANO&LTDA" não é um código, e a regra do navegador, que aceita
código sem o fim, faria dele "FULANO<DA".
Saída: o texto. O que não é texto volta como veio.
Quem usa: quem grava nome no banco do sistema de compras (contato/banco_do_piloto.py, contato/compras_contratos.py, contato/compra_de_fora.py,
contato/orgaos_do_cliente.py e contato/documentos_da_compra.py) e o _e de contato/tela_visual.py, por onde passa todo texto que a tela mostra.
Como se prova: tests/test_codigo_html_no_texto.py. Só a biblioteca padrão."""
from __future__ import annotations

import html
import re
from html.entities import html5
from typing import Any

_CODIGO = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
VEZES = 3   # um código dentro de outro, e mais uma volta de folga


def _sinal(achado: re.Match[str]) -> str:
    codigo = achado.group()
    if codigo[1] != "#" and codigo[1:] not in html5:
        return codigo
    sinal = html.unescape(codigo)
    return " " if sinal.isspace() and sinal not in "\t\n\r" else sinal


def sem_codigo_html(texto: Any) -> Any:
    if not isinstance(texto, str):
        return texto
    for _ in range(VEZES):
        if "&" not in texto:
            break
        texto = _CODIGO.sub(_sinal, texto)
    return texto
