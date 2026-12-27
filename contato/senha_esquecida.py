"""O código de quem esqueceu a senha, no banco (27/12/2026, migração 0068).

Para que serve: "Quem esqueceu a senha, troca a própria senha." (Ramon, 27/12/2026, 18:00). A pessoa pede um código, ele chega no e-mail dela, e com ele ela cria a senha nova.
Entra: o e-mail digitado, o endereço de rede e a assinatura do código, que a tela sorteou. O código nunca chega aqui. Processa: conta os pedidos, acha a conta e guarda o pedido, ou
confere a assinatura e troca a senha. Sai: para quem mandar o e-mail, ou se a senha mudou.
Quem usa: contato/tela_da_senha_esquecida.py, pela função do banco (operações senha.*). Como se prova: tests/test_senha_esquecida.py.

O e-mail que não é de ninguém passa pelas mesmas contas e grava a mesma linha. A conta apagada e a bloqueada por quem administra são tratadas assim também. A conta da Bring, que
ninguém mais pode trocar, troca a própria senha por aqui, como todas."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
from typing import Any

from contato import acesso_do_piloto as acesso
from contato import db

VALE_MINUTOS = 15
ERROS_POR_CODIGO = 5
SEGUNDOS_ENTRE_PEDIDOS = 60        # o clique repetido não manda outro e-mail, e o código que já saiu continua valendo
# (minutos, quantos pedidos cabem neles). A prefeitura inteira sai para a internet pelo mesmo endereço, com 120 pessoas no primeiro dia do teste (04/01/2027). O limite do endereço
# deixa as 120 pedirem três vezes na mesma hora, e cada uma chegar ao limite dela no mesmo dia. Ele só segura programa que pede sem parar.
# Cada código aceita 5 erros, então 10 pedidos por dia dão no máximo 50 palpites em 1 milhão contra a mesma pessoa.
LIMITE_DA_PESSOA = ((15, 3), (24 * 60, 10))
LIMITE_DO_ENDERECO = ((60, 400), (24 * 60, 1200))
PODE_TROCAR = "apagada_em IS NULL AND acesso_bloqueado_em IS NULL"


def _chave(email: Any) -> str:
    chave = email.strip().lower() if isinstance(email, str) else ""
    if len(chave) > 200 or not acesso.PADRAO_EMAIL.match(chave):
        raise acesso.CadastroInvalido("e-mail fora do formato")
    return chave


def _resumo(tipo: str, texto: str) -> str:
    return hashlib.sha256(f"{tipo}|{texto}".encode()).hexdigest()


def _passou(con: db.Conexao, coluna: str, valor: str, limites: tuple[tuple[int, int], ...], agora: dt.datetime) -> bool:
    contas = " OR ".join(f"count(*) FILTER (WHERE pedido_em > %(agora)s::timestamptz - INTERVAL '{minutos} minutes') >= {quantos}" for minutos, quantos in limites)
    so_os_que_sairam = " AND saiu" if coluna == "pessoa" else ""      # o e-mail que não saiu não gasta a vez da pessoa
    return con.execute(f"SELECT {contas} AS passou FROM codigo_da_senha WHERE {coluna} = %(valor)s{so_os_que_sairam}", {"agora": agora, "valor": valor}).fetchone()["passou"]


def pedir(con: db.Conexao, *, email: str, endereco: str | None, assinatura: str, agora: dt.datetime | None = None) -> dict[str, Any]:
    """Guarda um pedido de código. `resultado` é "mandar" (e `para` diz a quem, ou vem vazio quando ninguém recebe), "ja_saiu" (há menos de um minuto) ou "muitos". `conta` é só
    para o registro de acesso. A resposta da tela não pode depender de `para` nem de `conta`."""
    agora = agora or acesso._agora()
    chave = _chave(email)
    pessoa, lugar = _resumo("pessoa", chave), _resumo("endereco", endereco) if endereco else None
    with db.escrever(con):
        con.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 68))", (pessoa,))        # dois pedidos juntos da mesma pessoa entram um depois do outro
        dela = con.execute(f"SELECT id, nome, email, prefeitura_id FROM usuario WHERE email = %s AND {PODE_TROCAR}", (chave,)).fetchone()
        # O usuário do ar só enxerga a prefeitura que a transação diz. Sem isto ninguém receberia o código. As mesmas duas perguntas saem para quem não tem cadastro.
        onde = dela["prefeitura_id"] if dela else 0
        con.execute("SELECT set_config('app.prefeitura_id', %s, true)", (str(onde),))
        prefeitura = con.execute("SELECT nome FROM prefeitura WHERE id = %s", (onde,)).fetchone()
        conta = {"conta": dela["id"]} if dela else {}
        ultimo = con.execute("SELECT 1 FROM codigo_da_senha WHERE pessoa = %s AND saiu AND usado_em IS NULL AND erros < %s AND pedido_em > %s",
                             (pessoa, ERROS_POR_CODIGO, agora - dt.timedelta(seconds=SEGUNDOS_ENTRE_PEDIDOS))).fetchone()
        muitos = _passou(con, "pessoa", pessoa, LIMITE_DA_PESSOA, agora), _passou(con, "endereco", lugar or "", LIMITE_DO_ENDERECO, agora)
        if ultimo or any(muitos):
            return {"resultado": "ja_saiu" if ultimo else "muitos", **conta}
        con.execute("INSERT INTO codigo_da_senha (pessoa, endereco, usuario_id, assinatura, pedido_em, vence_em) VALUES (%s, %s, %s, %s, %s, %s)",
                    (pessoa, lugar, dela["id"] if dela else None, assinatura, agora, agora + dt.timedelta(minutes=VALE_MINUTOS)))
    return {"resultado": "mandar", "para": {"nome": dela["nome"], "email": dela["email"], "prefeitura": prefeitura["nome"] if prefeitura else "prefeitura"} if dela else None, **conta}


def nao_saiu(con: db.Conexao, *, email: str, assinatura: str) -> dict[str, bool]:
    """O serviço de e-mail recusou: o código não vale, e a pessoa pode pedir outro na mesma hora."""
    with db.escrever(con):
        con.execute("UPDATE codigo_da_senha SET saiu = FALSE WHERE pessoa = %s AND assinatura = %s", (_resumo("pessoa", _chave(email)), assinatura))
    return {"anotou": True}


def trocar(con: db.Conexao, *, email: str, assinatura: str, nova: str, agora: dt.datetime | None = None) -> dict[str, Any]:
    """Troca a senha de quem tem o código certo. Só o último pedido vale, uma vez, por 15 minutos e até o quinto erro. O pedido de antes de a senha mudar por outro caminho, ou de
    antes de a conta ser bloqueada, também não vale. Os motivos são "codigo" (qualquer recusa) e "muitos_erros", iguais para o e-mail que não é de ninguém."""
    agora = agora or acesso._agora()
    chave = _chave(email)
    if not isinstance(nova, str) or len(nova) < acesso.TAMANHO_MINIMO_DA_SENHA:
        raise acesso.CadastroInvalido(f"a senha precisa ter pelo menos {acesso.TAMANHO_MINIMO_DA_SENHA} caracteres")
    with db.escrever(con):
        linha = con.execute("SELECT id, usuario_id, assinatura, pedido_em, erros, saiu AND usado_em IS NULL AND vence_em > %s AS vale FROM codigo_da_senha WHERE pessoa = %s "
                            "ORDER BY id DESC LIMIT 1 FOR UPDATE", (agora, _resumo("pessoa", chave))).fetchone()
        conta = {"conta": linha["usuario_id"]} if linha and linha["usuario_id"] else {}
        if linha is None or not linha["vale"]:
            return {"mudou": False, "motivo": "codigo", **conta}
        if linha["erros"] >= ERROS_POR_CODIGO:
            return {"mudou": False, "motivo": "muitos_erros", **conta}
        if not hmac.compare_digest(str(assinatura).encode(), linha["assinatura"].encode()):
            con.execute("UPDATE codigo_da_senha SET erros = erros + 1 WHERE id = %s", (linha["id"],))
            return {"mudou": False, "motivo": "muitos_erros" if linha["erros"] + 1 >= ERROS_POR_CODIGO else "codigo", **conta}
        campos = acesso._com_a_senha_nova(nova)
        mudou = con.execute(f"UPDATE usuario SET {', '.join(f'{c} = %({c})s' for c in campos)} WHERE id = %(id)s AND email = %(email)s AND {PODE_TROCAR} "
                            "AND COALESCE(sessoes_valem_desde, 0) <= extract(epoch FROM %(pedido_em)s::timestamptz) RETURNING id",
                            {**campos, "id": linha["usuario_id"], "email": chave, "pedido_em": linha["pedido_em"]}).fetchone()
        con.execute("UPDATE codigo_da_senha SET usado_em = %s WHERE id = %s", (agora, linha["id"]))
    return {"mudou": True, **conta} if mudou else {"mudou": False, "motivo": "codigo", **conta}


def limpar(con: db.Conexao) -> int:
    """Tira os pedidos com mais de um dia. Chama a rotina do dia, junto do registro de acesso."""
    with db.escrever(con):
        return con.execute("SELECT limpar_codigos_da_senha() AS n").fetchone()["n"]
