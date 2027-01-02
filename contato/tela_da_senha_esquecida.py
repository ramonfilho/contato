"""As duas páginas de quem esqueceu a senha (27/12/2026): /esqueci-a-senha, que pede o código, e /esqueci-a-senha/codigo, que cria a senha nova.

Para que serve: "Quem esqueceu a senha, troca a própria senha." (Ramon, 27/12/2026, 18:00). Abre sem login. O que consome: as operações senha.* da função do banco
(contato/senha_esquecida.py) e o envio (contato/envio_de_email.py). Como se prova: tests/test_senha_esquecida.py.

A resposta é a mesma para o e-mail que existe e o que não existe, também no tempo e na falha: quando ninguém recebe o código, a mesma mensagem vai para a caixa de teste da AWS,
que aceita tudo e não chega a pessoa nenhuma. O serviço pode recusar só a pessoa e aceitar a caixa de teste. Por isso a recusa não muda a página, os limites nem o pedido guardado,
e quem fica sabendo é a equipe, por e-mail (contato/aviso_de_lentidao.py). O código é sorteado aqui, vai no e-mail e não fica guardado: o banco recebe só a assinatura dele."""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from contato import envio_de_email
from contato import tela_visual as visual
from contato.usuarios_na_tela import MINIMO_DA_SENHA, SENHA_CURTA, duas_senhas

ROTA, ROTA_DO_CODIGO = "/esqueci-a-senha", "/esqueci-a-senha/codigo"
VALE_MINUTOS = 15                                  # o mesmo do banco (senha_esquecida.VALE_MINUTOS)
CAIXA_DE_TESTE = "success@simulator.amazonses.com"
_e = visual._e
QUEM_AJUDA = "peça para trocar a senha a quem cuida dos acessos na sua secretaria ou no setor de compras"
EMAIL_NAO_SAIU = f"O e-mail com o código não saiu, e a sua senha continua a mesma. Para entrar agora, {QUEM_AJUDA}."
MUITOS_PEDIDOS = f"Foram muitos pedidos de código em pouco tempo, e nenhum e-mail novo saiu. Use o código do e-mail mais novo ou {QUEM_AJUDA}."
SEIS_NUMEROS = "O código tem 6 números. Confira no e-mail."
SEIS_NUMEROS_NO_CAMPO = "[^0-9]*([0-9][^0-9]*){6}"      # a página confere antes de enviar, e aceita o espaço e o traço de quem copia, como o servidor
CODIGO_ERRADO = "Este código não vale. Confira o número no e-mail mais novo ou peça outro código."
MUITOS_ERROS = "O código foi digitado errado cinco vezes e não vale mais. Peça outro código."
ASSUNTO = "Seu código para trocar a senha do sistema de compras"


def texto_do_email(codigo: str, para: dict[str, str], agora: datetime) -> str:
    nome = para["nome"].split()[0] if para["nome"].strip() else ""
    return (f"Olá{', ' + nome if nome else ''}.\n\nFoi pedida uma senha nova para {para['email']} no sistema de compras da {para['prefeitura']}, às {agora:%H:%M} de {agora:%d/%m/%Y}.\n\n"
            f"O seu código é:\n\n{codigo}\n\nDigite esse número na página em que você pediu o código. Ele vale por {VALE_MINUTOS} minutos e uma vez só.\n\n"
            "Se não foi você que pediu, não faça nada: a sua senha continua a mesma. Não passe este código a ninguém. Se chegar outro e-mail como este sem você pedir, "
            "avise quem cuida dos acessos na sua secretaria ou no setor de compras.\n\nEste e-mail sai sozinho, e ninguém lê as respostas.\n")


def _cartao(titulo: str, base: str, erro: str, no_campo: bool, corpo: str) -> str:
    faixa = visual.faixa_de_erro(erro, no_campo) if erro else ""
    return (visual.cabecalho_da_pagina(titulo, base) + '<body class="entrada">\n<div class="aurora" aria-hidden="true"><i></i><i></i><i></i></div>\n<main id="conteudo" class="cartao-entrada">\n'
            f'<img class="logo-entrada" src="{visual.estatico(base, "logo-azul-escura-bring.svg")}" alt="Bring" width="133" height="44">\n<h1>{titulo}</h1>\n{faixa}\n{corpo}\n'
            f'<p class="esqueci"><a href="{_e(base)}/entrar">Voltar para a entrada</a></p>\n<a class="ligacao-da-privacidade" href="{_e(base)}/privacidade">Aviso de privacidade</a>\n</main>\n</body>\n</html>\n')


def _campo_do_email(email: str, erro: str) -> str:
    return ('<div class="br-input"><label for="email">E-mail</label><input id="email" name="email" type="text" inputmode="email" autocapitalize="none" autocorrect="off" spellcheck="false" '
            f'autocomplete="username" maxlength="200" value="{_e(email)}" {visual.CONFERE_EMAIL}{erro} required></div>\n')


def pagina_do_pedido(base: str, email: str = "", erro: str = "", no_campo: bool = False) -> str:
    dele = f' data-ui-erro="{_e(erro)}"' if erro and no_campo else ""
    return _cartao("Esqueci a senha", base, erro, no_campo,
                   f'<p>Escreva o e-mail que você usa para entrar. Ele recebe um código de 6 números, e com o código você cria a senha nova.</p>\n<form method="post" action="{_e(base)}{ROTA}">\n'
                   f'{_campo_do_email(email, dele)}<button class="br-button primary block" type="submit">Enviar o código</button>\n</form>\n'
                   f'<p class="esqueci"><a href="{_e(base)}{ROTA_DO_CODIGO}">Já tenho o código</a></p>')


def pagina_do_codigo(base: str, email: str = "", erro: str = "", campo: str = "", pediu: bool = False) -> str:
    """As senhas e o código nunca voltam para o formulário. `campo` é o que o servidor recusou. `pediu` é a página de quem acabou de pedir o código: ela serve também a quem o serviço
    de e-mail recusou, e por isso não garante que o código chega nem manda pedir outro."""
    no_campo = lambda nome: f' data-ui-erro="{_e(erro)}"' if erro and campo == nome else ""  # noqa: E731
    aviso = (f"<p>Se <strong>{_e(email)}</strong> tiver cadastro, o código costuma chegar em até 2 minutos. Ele vale por {VALE_MINUTOS} minutos e uma vez só.</p>" if pediu and not erro else
             "<p>Escreva o código de 6 números que chegou no seu e-mail e crie a senha nova.</p>")
    outro = "" if pediu else f', <a href="{_e(base)}{ROTA}">peça outro código</a>'
    return _cartao("Crie a senha nova", base, erro, bool(campo),
                   f'{aviso}\n<form method="post" action="{_e(base)}{ROTA_DO_CODIGO}" autocomplete="off">\n{_campo_do_email(email, no_campo("email"))}'
                   '<div class="br-input"><label for="codigo">Código de 6 números</label><input id="codigo" name="codigo" type="text" inputmode="numeric" autocomplete="one-time-code" '
                   f'maxlength="12" pattern="{SEIS_NUMEROS_NO_CAMPO}" data-errado="{_e(SEIS_NUMEROS)}"{no_campo("codigo")} required></div>\n{duas_senhas("n", "Senha nova", no_campo("senha2"), no_campo("senha"))}\n'
                   '<button class="br-button primary block" type="submit">Trocar a senha</button>\n</form>\n'
                   f'<p>O código não chegou? Olhe o lixo eletrônico{outro} ou {QUEM_AJUDA}.</p>')


def atender(tela: Any, evento: dict, metodo: str, rota: str, fonte: Any, segredo: str, base: str, endereco: str | None) -> dict:
    if metodo == "GET":
        return tela._resposta(200, pagina_do_pedido(base) if rota == ROTA else pagina_do_codigo(base))
    if metodo != "POST" or not tela._envio_do_proprio_site(evento):
        return tela._resposta(403, visual.pagina_de_erro("Envio recusado", "Use o formulário desta página.", base))
    campos = tela._formulario(evento)
    email = campos.get("email", "").lower()
    assina = lambda codigo: tela._assinar(segredo, f"codigo-da-senha|{email}|{codigo}")  # noqa: E731
    return (_pedir if rota == ROTA else _trocar)(tela, fonte, base, email, campos, assina, endereco)


def _email_certo(email: str) -> bool:
    return len(email) <= 200 and re.match(visual.REGRA_DO_EMAIL, email) is not None


def _pedir(tela: Any, fonte: Any, base: str, email: str, campos: dict[str, str], assina: Any, endereco: str | None) -> dict:
    def volta(codigo: int, corpo: str, porque: str, conta: int | None = None, o_que: str = "recusado") -> dict:
        return {**tela._resposta(codigo, corpo), "registro": {"o_que": o_que, "detalhe": porque, "conta": conta}}

    if not _email_certo(email):
        return volta(400, pagina_do_pedido(base, email[:200], visual.AVISO_DO_EMAIL, True), "email-fora-do-formato")
    if not envio_de_email.ligado():
        return volta(200, pagina_do_pedido(base, email, EMAIL_NAO_SAIU), "email-nao-saiu", o_que="falhou")
    codigo = f"{secrets.randbelow(10 ** 6):06d}"
    retorno = fonte.pedir_codigo(email, endereco, assina(codigo))
    conta = retorno.get("conta")
    if retorno.get("resultado") == "muitos":
        return volta(429, pagina_do_codigo(base, email, MUITOS_PEDIDOS, pediu=True), "muitos-pedidos-de-codigo", conta)
    pagina = pagina_do_codigo(base, email, pediu=True)
    if retorno.get("resultado") == "mandar":
        para = retorno.get("para") or {"nome": "", "email": CAIXA_DE_TESTE, "prefeitura": "prefeitura"}
        try:
            envio_de_email.enviar(para["email"], ASSUNTO, texto_do_email(codigo, para, datetime.now(timezone(timedelta(hours=-3)))))
        except envio_de_email.EmailNaoSaiu:      # só o registro de acesso muda: qualquer outra diferença diria quem tem cadastro
            return volta(200, pagina, "email-nao-saiu", conta, "falhou")
    return volta(200, pagina, "pediu-o-codigo", conta, "abriu")


def _trocar(tela: Any, fonte: Any, base: str, email: str, campos: dict[str, str], assina: Any, endereco: str | None) -> dict:
    def recusa(erro: str, campo: str, porque: str = "senha-fora-da-regra", conta: int | None = None) -> dict:
        return {**tela._resposta(400, pagina_do_codigo(base, email[:200], erro, campo)), "registro": {"o_que": "recusado", "detalhe": porque, "conta": conta}}

    codigo, nova = re.sub(r"\D", "", campos.get("codigo", ""), flags=re.ASCII), campos.get("senha", "")
    if not _email_certo(email):
        return recusa(visual.AVISO_DO_EMAIL, "email", "email-fora-do-formato")
    if len(codigo) != 6:
        return recusa(SEIS_NUMEROS, "codigo", "codigo-que-nao-vale")
    if len(nova) < MINIMO_DA_SENHA:
        return recusa(SENHA_CURTA, "senha")
    if nova != campos.get("senha2"):
        return recusa(visual.SENHAS_DIFERENTES, "senha2")
    retorno = fonte.trocar_com_codigo(email, assina(codigo), nova)
    conta = retorno.get("conta")
    if retorno.get("mudou") is True:
        fonte.esquecer_cascata(conta)
        return {**tela._redireciona(base, "/entrar?feito=senha", [tela._cookie("", base, 0)]), "registro": {"o_que": "mudou", "detalhe": "trocou-a-senha-com-o-codigo", "conta": conta}}
    if retorno.get("motivo") == "muitos_erros":
        return recusa(MUITOS_ERROS, "codigo", "codigo-errado-cinco-vezes", conta)
    return recusa(CODIGO_ERRADO, "codigo", "codigo-que-nao-vale", conta)
