"""O aviso de privacidade do sistema de compras (27/12/2026): o que o sistema guarda de cada pessoa, para quê, onde, por quanto tempo e com quem falar.

Abre sem login, em /privacidade, com ligação na entrada, em Esqueci a senha e no rodapé de toda página. Cada frase é um fato do sistema de hoje: mudou o país do banco,
o prazo do registro de acesso (contato/registro_de_acesso.py) ou a saída dos dados do teste (contato/dados_do_teste.py), muda aqui no mesmo pacote."""
from __future__ import annotations

from contato import tela_visual as visual

ROTA = "/privacidade"
CANAL = "ramon@bring-data.com"
PARTES = (
    ("O que o sistema guarda", (
        "O nome, o e-mail de trabalho e a secretaria de quem tem acesso. A senha fica guardada em código, e ninguém consegue ler.",
        "O dia, a hora e o endereço de rede de cada acesso, e o que a pessoa abriu, baixou, mudou ou aprovou.",
        "O nome do responsável por uma compra, quando alguém o escreve na página dela.")),
    ("Para que serve", (
        "Para a prefeitura fazer as compras, saber quem fez cada coisa e proteger o sistema. A prefeitura decide sobre os dados, e a Bring cuida do sistema para ela. "
        "Ninguém vende os dados nem usa em propaganda.",)),
    ("Onde os dados ficam", (
        "Eles ficam na nuvem da Amazon, nos Estados Unidos, em um banco cifrado. O endereço do sistema passa pela Cloudflare, a empresa que entrega o site.",
        "O texto do pedido e os trechos dos documentos vão para a inteligência artificial da Anthropic, nos Estados Unidos, sem CPF. O contrato proíbe usar esse texto para treinar.")),
    ("Por quanto tempo", (
        "O registro de acesso fica 6 meses, como a lei manda. Quando uma conta é apagada, o nome sai, e no lugar ficam o cargo e a secretaria.",
        "Se o teste acabar sem contrato, as contas e os nomes saem 30 dias depois, e as cópias de segurança somem em até 10 dias depois disso.")),
)


def pagina(base: str) -> str:
    partes = "\n".join(f"<h2>{visual._e(titulo)}</h2>\n" + "\n".join(f"<p>{visual._e(p)}</p>" for p in textos) for titulo, textos in PARTES)
    return (visual.cabecalho_da_pagina("Aviso de privacidade", base) +
            '<body class="entrada">\n<div class="aurora" aria-hidden="true"><i></i><i></i><i></i></div>\n<main id="conteudo" class="cartao-entrada privacidade">\n'
            f'<img class="logo-entrada" src="{visual.estatico(base, "logo-azul-escura-bring.svg")}" alt="Bring" width="133" height="44">\n'
            f'<h1>Aviso de privacidade</h1>\n<p>Este aviso conta o que o sistema de compras guarda sobre você e o que acontece com isso.</p>\n{partes}\n'
            f'<h2>Com quem falar</h2>\n<p>Para saber quais dados seus estão aqui, corrigir ou pedir para apagar, escreva para <a href="mailto:{CANAL}">{CANAL}</a>.</p>\n'
            f'<a class="br-button secondary block" href="{visual._e(base)}/">Voltar ao sistema</a>\n</main>\n</body>\n</html>\n')
