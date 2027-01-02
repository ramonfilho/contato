"""A página Minha senha (/minha-senha, 27/12/2026).

Para que serve: toda pessoa, de qualquer perfil, troca a própria senha dizendo a atual. Quem esqueceu a senha não passa por aqui: recebe um código no
e-mail e cria a senha nova em /esqueci-a-senha (contato/tela_da_senha_esquecida.py).
O que consome: acesso.trocar_a_propria_senha da função do banco (contato/acesso_do_piloto.py), que confere a senha atual e conta o erro como erro de entrada.
Quem usa: a rota /minha-senha de contato/tela_do_piloto.py, pelo menu de toda página. Como se prova: tests/test_troca_da_senha.py.

A troca encerra todas as sessões abertas da pessoa. O navegador em que ela trocou recebe uma sessão nova na mesma resposta, e ela continua trabalhando.
"""
from __future__ import annotations

import time
from typing import Any

from contato import tela_visual as visual
from contato.usuarios_na_tela import MINIMO_DA_SENHA, SENHA_CURTA, duas_senhas

ROTA = "/minha-senha"
_e = visual._e
TROCADA = "A sua senha foi trocada. Se ela estava aberta em outro computador, lá é preciso entrar de novo."
FALTA_A_ATUAL = "Digite a sua senha atual."
ATUAL_ERRADA = "A senha atual não confere. A sua senha continua a mesma."
IGUAL_A_ATUAL = "A senha nova é igual à atual. Escolha outra."
MUITOS_ERROS = "A senha atual foi digitada errada cinco vezes, e a troca só volta a funcionar daqui a 15 minutos. A sua senha continua a mesma."


def pagina(*, base: str, cascata: dict[str, Any], erro: str = "", campo_errado: str = "", trocada: bool = False) -> str:
    """As três senhas nunca voltam para o formulário. `campo_errado` é o campo que o servidor recusou, e a frase sai embaixo dele."""
    no_campo = lambda nome: f' data-ui-erro="{_e(erro)}"' if erro and campo_errado == nome else ""  # noqa: E731
    aviso = visual.faixa_de_erro(erro, bool(campo_errado)) if erro else visual.aviso_certo(TROCADA, "", "feito") if trocada else ""
    form = (f'<form class="filtros" method="post" action="{_e(base)}{ROTA}" aria-label="Trocar a minha senha" autocomplete="off" {visual.FICA_NA_PAGINA}>'
            f'<input type="hidden" name="token" value="{_e(cascata["token"])}">'
            '<div class="br-input"><label for="s-atual">Senha atual</label>'
            f'<input id="s-atual" name="senha_atual" type="password" autocomplete="current-password" data-errado="{_e(FALTA_A_ATUAL)}"{no_campo("senha_atual")} required></div>'
            f'{duas_senhas("s", "Senha nova", no_campo("senha2"), no_campo("senha"))}'
            '<div class="acoes"><button class="br-button primary" type="submit">Trocar a minha senha</button></div></form>')
    corpo = ('<div class="titulo-pagina"><h1>Minha senha</h1></div>\n<p class="sub">Ao trocar, a senha antiga deixa de valer em todo computador em que ela estiver aberta. '
             f'Neste você continua dentro do sistema.</p>\n{aviso}\n<section aria-labelledby="h-trocar"><h2 id="h-trocar" class="h-mini">Trocar a senha</h2>{form}</section>')
    return visual.pagina_com_casca("Minha senha", corpo, base=base, cascata=cascata, ativo="minha-senha",
                                   migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Minha senha", None)])


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    """GET mostra o formulário. POST troca a senha, e o registro de acesso diz que a própria pessoa a trocou, ou por que não trocou. A senha não entra no registro."""
    cascata = ler_cascata()
    if metodo == "GET":
        return tela._resposta(200, pagina(base=base, cascata=cascata, trocada=consulta.get("feito") == "trocada"))

    def recusa(codigo: int, erro: str, campo: str = "", porque: str = "senha-fora-da-regra") -> dict:
        if campos.get(tela.SEM_SAIR):      # a página não troca, e as três senhas continuam escritas nela
            return {**tela._em_json(codigo, {"erros": {campo: erro}} if campo else {"aviso": erro}), "registro": {"detalhe": porque}}
        return {**tela._resposta(codigo, pagina(base=base, cascata=cascata, erro=erro, campo_errado=campo)), "registro": {"detalhe": porque}}

    atual, nova = campos.get("senha_atual", ""), campos.get("senha", "")
    if not atual:
        return recusa(400, FALTA_A_ATUAL, "senha_atual")
    if len(nova) < MINIMO_DA_SENHA:
        return recusa(400, SENHA_CURTA, "senha")
    if nova != campos.get("senha2"):
        return recusa(400, visual.SENHAS_DIFERENTES, "senha2")
    if nova == atual:
        return recusa(400, IGUAL_A_ATUAL, "senha")
    retorno = fonte.trocar_a_propria_senha(usuario_id, atual, nova)
    if retorno.get("mudou") is True:
        fonte.esquecer_cascata(usuario_id)
        abre = max(time.time(), float(retorno["sessoes_valem_desde"]))      # o relógio do banco pode estar um segundo à frente do da tela, e a sessão nova não pode nascer vencida
        return tela._redireciona(base, f"{ROTA}?feito=trocada", [tela._cookie(tela.abrir_sessao(segredo, usuario_id, abre), base, tela.VALIDADE_SEGUNDOS)])
    if retorno.get("motivo") == "bloqueada":
        return recusa(429, MUITOS_ERROS, "senha_atual", "senha-errada-cinco-vezes")
    if retorno.get("motivo") == "atual_errada":
        return recusa(400, ATUAL_ERRADA, "senha_atual", "senha-atual-errada")
    if retorno.get("motivo") == "invalido":
        return recusa(400, "Dado fora da regra: " + str(retorno.get("texto") or "confira os campos") + ".")
    raise tela.SemAcesso("a conta foi bloqueada ou apagada durante a troca da senha")
