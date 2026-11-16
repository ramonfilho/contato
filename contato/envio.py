"""Envio idempotente (engenharia, seção 3.3): a chave única nasce antes de a mensagem sair.

O cálculo da chave, por escrito (o mesmo de docs/banco_de_dados.md, ficha de mensagem):

1- O destino é o id da pessoa dona da porta (o texto "7"), ou "porta:<id>" quando a porta é de equipe
   (o atendimento de um órgão). Assim a mesma pessoa não recebe a primeira mensagem duas vezes por dois
   e-mails dela, e duas portas de equipe do mesmo órgão podem ser tentadas uma depois da outra (A.1).
2- Nos passos fixos (primeira, cobranca_1, cobranca_2) o texto que entra no sha256 é
   instancia, destino, canal e passo, separados pelo caractere 0x1F. Cada passo sai uma vez só.
3- No passo resposta entra um quinto pedaço: o número da resposta (resposta.id) que esta mensagem
   responde. Cada mensagem que chega pode ser respondida uma vez, e uma conversa pode ter quantas
   respostas o robô precisar. Responder de novo a mesma mensagem que chegou dá a mesma chave e é recusado.

4- A segunda porta da mesma pessoa no mesmo canal só entra quando todas as mensagens anteriores daquele
   passo falharam de vez (estado falhou com classe permanente, porta falhou ou desatualizada, ou resposta
   devolvido ou sem_whatsapp, os dois avisos que nenhuma pessoa escreveu). Ela leva um sexto pedaço, porta:<id>,
   para não colidir com a chave da primeira.
5- O mesmo endereço com dois donos (a porta de equipe e a porta pessoal com o mesmo e-mail) recebe cada
   passo uma vez só: o registro procura o endereço normalizado em outras portas do mesmo canal.

recusa(con, porta_id) faz as conferências do registro, as da lista abaixo, sem gravar (menos a conta, que só
existe na hora de enviar) e devolve o motivo, ou None. O levantamento (3.6) só abre a porta que passa nela, e por
isso os dois nunca discordam sobre qual porta pode receber a primeira mensagem.

Antes de gravar, o registro recusa (erro EnvioRecusado ou NaoContatar), nos dois bancos:
- a porta, o endereço, outra porta da mesma pessoa ou a própria pessoa em nao_contatar;
- a linha legal (Lei 9.504, art. 57-E, e desenho A.6): no partido, porta de equipe de órgão, os oito papéis
  de agente público (prefeito, vice, secretario, chefe_gabinete, diretor, controlador, procurador, servidor)
  e quem ainda não tem liberado_em vencido (o vereador só 90 dias depois da janela de venda). Na venda,
  nao_eleito, suplente e lideranca, e desde 16/11/2026 também governador, senador, deputado_federal e
  deputado_estadual (PAPEIS_FORA_DA_VENDA, a trava da venda).
- a porta falhou ou desatualizada, e a pessoa com cargo_ate até hoje (saiu do cargo);
- a conta que não está ativa, a conta de outro canal, e a DM de Instagram antes de 14 dias de aquecimento.

O remetente (a escrever) chama marcar_enviando antes de enviar e marcar_enviada depois, com o identificador
da plataforma (o Message-ID do e-mail, a URL da conversa no Instagram, a hora e o texto vistos no WhatsApp
Web). As duas conferem nao_contatar e a conta de novo, dentro da transação, porque o pedido de sair pode
chegar entre a fila e o envio. Os estados de mensagem.estado são fila, enviando, enviada e falhou. A nova
tentativa (engenharia 3.4, tarefa 3.8) usa as colunas tentativas, agendada_para, erro e classe_erro da
própria mensagem. As funções que gravam (registrar, marcar_enviando e marcar_enviada) rodam também dentro de
um db.escrever de fora (o de dentro vira SAVEPOINT). A reconciliar é a exceção e é chamada fora de transação:
a conferência usa rede e pode levar minutos, e uma transação aberta em volta dela seguraria a trava de
escrita do banco esse tempo todo, com o remetente e os jobs esperando. Por isso ela recusa a transação aberta
(RuntimeError) e abre uma transação curta para cada gravação.

A reconciliação (engenharia 3.3, tarefa 3.7) cobre o processo que morre entre marcar_enviando e
marcar_enviada. A função reconciliar acha cada enviando com mais de 10 minutos (enviando_velhos) e pergunta
ao conferidor do canal se a mensagem aparece na plataforma: a pasta Enviados pelo IMAP no e-mail, a conversa
aberta no navegador nos outros canais. Os conferidores são escritos com os remetentes (tarefas 4.x e 5.x) e
chegam aqui por um dicionário canal -> função, o que deixa o teste rodar sem rede. A resposta do conferidor
segue o contrato escrito no tipo Conferidor, mais abaixo, e decide:
1- o identificador da plataforma (texto não vazio), ou True quando a plataforma não dá um: a mensagem vira
   enviada, com conferida = 1 e enviada_em igual ao enviando_em, porque o envio saiu logo depois dele e o
   teto do dia conta pelo dia do envio.
2- None ou False: a mensagem volta para a fila, agendada para agora, e só então o remetente pode repetir.
   Se a pessoa pediu para sair nesse meio tempo, ela vai para falhou.
3- o canal não tem conferidor, o conferidor levanta erro, ou devolve um valor fora do contrato (o texto
   vazio, 0, 1, outro tipo): a mensagem fica em enviando, com o motivo em Reconciliacao.sem_conferencia, e
   aparece de novo na rodada seguinte. Na dúvida ela nunca volta para a fila, porque repetir sem conferir é
   o risco que a chave existe para evitar, e nunca vira enviada sem a plataforma ter mostrado a mensagem.
4- o remetente terminou enquanto a plataforma era conferida: a linha mudou e a reconciliação não toca nela.
A conferência roda fora da transação (ela usa rede e pode demorar), e cada gravação refaz a leitura dentro
do db.escrever, com o mesmo enviando_em, para não passar por cima de um remetente lento. A comparação
é IS NOT DISTINCT FROM, que trata nulo igual a nulo. A hora vem do
Python (db.agora_iso), e a comparação é de texto, que vale porque toda hora do banco está em -03:00.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from contato import config, db, guarda, nao_contatar

ESTADOS = ("fila", "enviando", "enviada", "falhou")
SEPARADOR = "\x1f"
PASSO_RESPOSTA = "resposta"
PAPEIS_NUNCA_NO_PARTIDO = (
    "prefeito", "vice", "secretario", "chefe_gabinete", "diretor", "controlador", "procurador", "servidor",
)
PAPEIS_NUNCA_NA_VENDA = ("nao_eleito", "suplente", "lideranca")
# A trava da venda de 16/11/2026: a venda guarda estes eleitos de 2022 (tse.PAPEIS_DA_VENDA), mas o envio não fala
# com eles. O motivo é a decisão daquele dia, e não a Lei 9.504, por isso a lista fica separada da de cima.
PAPEIS_FORA_DA_VENDA = ("governador", "senador", "deputado_federal", "deputado_estadual")
AQUECIMENTO_DIAS = {"instagram": 14}
PORTA_MORTA = ("falhou", "desatualizada")
ENVIANDO_VELHO_MIN = 10  # engenharia 3.3: um enviando com mais de 10 minutos é conferido na plataforma


class EnvioDuplicado(RuntimeError):
    """O mesmo destino, canal e passo (e, no passo resposta, a mesma resposta) já têm mensagem nesta instância."""


class NaoContatar(RuntimeError):
    """O endereço ou a pessoa da porta estão em nao_contatar."""


class EnvioRecusado(RuntimeError):
    """A linha legal, o estado da porta, da pessoa ou da conta não deixam esta mensagem sair."""


def chave_envio(
    instancia: str,
    destino: int | str,
    canal: str,
    passo: str,
    resposta_id: int | None = None,
    porta_reserva: int | None = None,
) -> str:
    """destino é o id da pessoa (inteiro) ou o texto porta:<id> de uma porta de equipe. resposta_id é
    obrigatório no passo resposta e proibido nos outros."""
    partes = {"instancia": instancia, "canal": canal, "passo": passo}
    for nome, valor in partes.items():
        if not isinstance(valor, str) or not valor.strip():
            raise ValueError(f"{nome} vazio na chave de envio")
    alvo = str(int(destino)) if isinstance(destino, int) else str(destino)
    if not alvo.strip():
        raise ValueError("destino vazio na chave de envio")
    pedacos = [instancia, alvo, canal, passo]
    if passo == PASSO_RESPOSTA:
        if resposta_id is None:
            raise ValueError("o passo resposta precisa do numero da resposta respondida")
        pedacos.append(str(int(resposta_id)))
    elif resposta_id is not None:
        raise ValueError(f"o passo {passo} nao leva numero de resposta")
    if porta_reserva is not None:
        pedacos.append(f"porta:{int(porta_reserva)}")
    bruto = SEPARADOR.join(pedacos)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def destino_da_porta(pessoa_id: int | None, porta_id: int) -> int | str:
    return int(pessoa_id) if pessoa_id is not None else f"porta:{int(porta_id)}"


def _hoje() -> str:
    return db.agora_iso()[:10]


def conferir_linha_legal(con: db.Conexao, instancia: str, porta_id: int) -> None:
    """A Lei 9.504, art. 57-E, e o desenho A.6: quem cada instância pode contatar (EnvioRecusado)."""
    linha = con.execute(
        "SELECT pessoa_id, papel_publico, porta_estado, cargo_ate FROM destino WHERE porta_id = %s", (porta_id,)
    ).fetchone()
    pessoa = None
    if linha["pessoa_id"] is not None:
        pessoa = con.execute("SELECT liberado_em FROM pessoa WHERE id = %s", (linha["pessoa_id"],)).fetchone()
    papel = linha["papel_publico"]
    if instancia == "partido":
        if pessoa is None:
            raise EnvioRecusado(f"porta {porta_id}: o partido nao escreve para porta de equipe de orgao")
        if papel in PAPEIS_NUNCA_NO_PARTIDO:
            raise EnvioRecusado(f"porta {porta_id}: o partido nunca contata {papel} (Lei 9.504, art. 57-E)")
        if pessoa["liberado_em"] is None or pessoa["liberado_em"] > _hoje():
            raise EnvioRecusado(f"porta {porta_id}: {papel} ainda nao liberado pelo quem_quando ({pessoa['liberado_em']})")
    elif papel in PAPEIS_NUNCA_NA_VENDA:
        raise EnvioRecusado(f"porta {porta_id}: a venda nunca contata {papel} (Lei 9.504, art. 57-E)")
    elif papel in PAPEIS_FORA_DA_VENDA:
        raise EnvioRecusado(f"porta {porta_id}: a venda nao contata {papel} (trava da venda de 16/11/2026)")
    if linha["porta_estado"] in PORTA_MORTA:
        raise EnvioRecusado(f"porta {porta_id}: a porta esta {linha['porta_estado']}")
    if linha["cargo_ate"] is not None and linha["cargo_ate"] <= _hoje():
        raise EnvioRecusado(f"porta {porta_id}: a pessoa deixou o cargo em {linha['cargo_ate']}")


def conferir_conta(con: db.Conexao, conta_id: int | None, canal: str) -> None:
    """A conta precisa existir, estar ativa, ser do canal da porta e ter passado do aquecimento."""
    if conta_id is None:
        return
    conta = con.execute("SELECT canal, estado, aquecimento_inicio FROM conta_envio WHERE id = %s", (conta_id,)).fetchone()
    if conta is None:
        raise LookupError(f"conta {conta_id} nao existe")
    if conta["estado"] != "ativa":
        raise EnvioRecusado(f"conta {conta_id} esta {conta['estado']}")
    if conta["canal"] != canal:
        raise EnvioRecusado(f"conta {conta_id} e do canal {conta['canal']}, e a porta e de {canal}")
    dias = AQUECIMENTO_DIAS.get(canal)
    if dias is not None:
        inicio = conta["aquecimento_inicio"]
        passados = None if inicio is None else db.dias_entre(_hoje(), str(inicio))
        if passados is None or passados < dias:
            raise EnvioRecusado(f"conta {conta_id}: {canal} so manda mensagem depois de {dias} dias de aquecimento")


def _conferir_barrada(con: db.Conexao, porta_id: int) -> None:
    if nao_contatar.barrada(con, porta_id):
        raise NaoContatar(f"porta {porta_id}: o endereco ou a pessoa pediram para nao ser contatados")


RESPOSTA_DE_FALHA = ("devolvido", "sem_whatsapp")  # os avisos que nenhuma pessoa escreveu (docs/banco_de_dados.md, consulta 8)

# A regra 4 da chave, por mensagem (m) e pela porta dela (t). O levantamento (3.6) fecha a porta por este mesmo
# texto. A falha passageira, mesmo com as 3 tentativas gastas, não entra: a engenharia 3.4 manda a linha BLOQUEIO
# para a gestora e não fecha a porta. As classes de resposta são as de RESPOSTA_DE_FALHA.
FALHOU_DE_VEZ = (
    "(m.estado = 'falhou' AND m.classe_erro = 'permanente') OR t.estado IN ('falhou', 'desatualizada') "
    "OR EXISTS (SELECT 1 FROM resposta r WHERE r.mensagem_id = m.id AND r.classe IN ('devolvido', 'sem_whatsapp'))"
)


def _chave_livre(con, instancia, porta, porta_id, canal, passo, resposta_id) -> str:
    """A chave da mensagem nova, com as regras 4 e 5 da chave (EnvioDuplicado quando o passo já saiu)."""
    destino = destino_da_porta(porta["pessoa_id"], porta_id)
    chave = chave_envio(instancia, destino, canal, passo, resposta_id)
    if passo == PASSO_RESPOSTA:
        return chave
    endereco = nao_contatar.normalizar_endereco(porta["endereco"], canal).lower()
    mesmo_endereco = con.execute(
        "SELECT m.id FROM mensagem m JOIN porta t ON t.id = m.porta_id "
        "WHERE t.canal = %s AND lower(t.endereco) = %s AND t.id <> %s AND m.passo = %s LIMIT 1",
        (canal, endereco, porta_id, passo),
    ).fetchone()
    if mesmo_endereco is not None:
        raise EnvioDuplicado(f"o endereco da porta {porta_id} ja recebeu o passo {passo} por outra porta (mensagem {mesmo_endereco[0]})")
    if porta["pessoa_id"] is None:
        return chave
    anteriores = con.execute(
        f"SELECT m.id, ({FALHOU_DE_VEZ}) AS morta FROM mensagem m JOIN porta t ON t.id = m.porta_id "
        "WHERE t.pessoa_id = %s AND t.canal = %s AND m.passo = %s",
        (porta["pessoa_id"], canal, passo),
    ).fetchall()
    if not anteriores:
        return chave
    if all(linha["morta"] for linha in anteriores):
        return chave_envio(instancia, destino, canal, passo, resposta_id, porta_reserva=porta_id)
    return chave


def recusa(con: db.Conexao, porta_id: int, passo: str = "primeira") -> str | None:
    """Por que registrar recusaria este passo fixo (primeira, cobranca_1 ou cobranca_2) por esta porta, ou None
    quando ele grava. Só lê. Confere nao_contatar, a linha legal (com o estado da porta e o cargo_ate) e as regras
    4 e 5 da chave, nesta ordem, como registrar. A conta fica de fora porque só existe na hora de enviar."""
    instancia = db.instancia_do_banco(con)
    if instancia is None:
        raise db.BancoErrado("banco sem instancia em meta: abra pelo db.conectar")
    porta = con.execute("SELECT id, pessoa_id, canal, endereco FROM porta WHERE id = %s", (porta_id,)).fetchone()
    if porta is None:
        raise LookupError(f"porta {porta_id} nao existe")
    try:
        _conferir_barrada(con, porta_id)
        conferir_linha_legal(con, instancia, porta_id)
        chave = _chave_livre(con, instancia, porta, porta_id, str(porta["canal"]), passo, None)
    except (NaoContatar, EnvioRecusado, EnvioDuplicado) as erro:
        return str(erro)
    if con.execute("SELECT 1 FROM mensagem WHERE chave_envio = %s", (chave,)).fetchone() is not None:
        return f"porta {porta_id}: o destino dela ja recebeu o passo {passo} (chave {chave[:12]})"
    return None


def registrar(
    con: db.Conexao,
    *,
    porta_id: int,
    passo: str,
    texto: str,
    conta_id: int | None = None,
    gerado_por: str = "molde",
    agendada_para: str | None = None,
    resposta_id: int | None = None,
    run_id: str | None = None,
) -> int:
    """Grava a mensagem no estado fila, pronta para o remetente. Devolve o id da mensagem.

    No passo resposta, resposta_id é a resposta que esta mensagem responde (chave de envio, item 3)."""
    instancia = db.instancia_do_banco(con)
    if instancia is None:
        raise db.BancoErrado("banco sem instancia em meta: abra pelo db.conectar")
    guarda.conferir_destino(instancia, guarda.destino_de(con))
    porta = con.execute("SELECT id, pessoa_id, canal, endereco FROM porta WHERE id = %s", (porta_id,)).fetchone()
    if porta is None:
        raise LookupError(f"porta {porta_id} nao existe")
    _conferir_barrada(con, porta_id)
    if resposta_id is not None and con.execute("SELECT 1 FROM resposta WHERE id = %s", (resposta_id,)).fetchone() is None:
        raise LookupError(f"resposta {resposta_id} nao existe")
    canal = str(porta["canal"])
    conferir_linha_legal(con, instancia, porta_id)
    conferir_conta(con, conta_id, canal)
    agora = db.agora_iso()
    try:
        with db.escrever(con):
            chave = _chave_livre(con, instancia, porta, porta_id, canal, passo, resposta_id)
            mensagem_id = int(con.execute(
                "INSERT INTO mensagem (chave_envio, porta_id, conta_id, passo, resposta_id, run_id, texto, gerado_por, "
                "estado, agendada_para, criada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'fila', %s, %s) RETURNING id",
                (chave, porta_id, conta_id, passo, resposta_id, run_id, texto, gerado_por, agendada_para or agora, agora),
            ).fetchone()[0])
    except db.IntegrityError as erro:
        if "chave_envio" not in str(erro):
            raise
        raise EnvioDuplicado(
            f"ja existe mensagem para a porta {porta_id}, canal {canal}, passo {passo}"
            f"{'' if resposta_id is None else f', resposta {resposta_id}'} (chave {chave[:12]})"
        ) from erro
    return mensagem_id


def marcar_enviando(con: db.Conexao, mensagem_id: int, conta_id: int | None = None) -> None:
    """O remetente chama logo antes de enviar. Confere nao_contatar, a linha legal e a conta de novo."""
    with db.escrever(con):
        linha = con.execute(
            "SELECT m.porta_id, m.estado, m.conta_id, t.canal FROM mensagem m JOIN porta t ON t.id = m.porta_id WHERE m.id = %s",
            (mensagem_id,),
        ).fetchone()
        if linha is None:
            raise LookupError(f"mensagem {mensagem_id} nao existe")
        if linha["estado"] != "fila":
            raise EnvioRecusado(f"mensagem {mensagem_id} esta {linha['estado']}, e so a fila vai para enviando")
        conta = conta_id if conta_id is not None else linha["conta_id"]
        _conferir_barrada(con, int(linha["porta_id"]))
        conferir_linha_legal(con, str(db.instancia_do_banco(con)), int(linha["porta_id"]))
        conferir_conta(con, conta, str(linha["canal"]))
        con.execute(
            "UPDATE mensagem SET estado = 'enviando', enviando_em = %s, conta_id = %s WHERE id = %s",
            (db.agora_iso(), conta, mensagem_id),
        )


def marcar_enviada(con: db.Conexao, mensagem_id: int, referencia: str | None = None) -> None:
    """O remetente chama depois que a plataforma aceitou. Um bloqueio gravado no meio do envio é recusado."""
    with db.escrever(con):
        linha = con.execute("SELECT porta_id, estado FROM mensagem WHERE id = %s", (mensagem_id,)).fetchone()
        if linha is None:
            raise LookupError(f"mensagem {mensagem_id} nao existe")
        if linha["estado"] != "enviando":
            raise EnvioRecusado(f"mensagem {mensagem_id} esta {linha['estado']}, e so o enviando vira enviada")
        _conferir_barrada(con, int(linha["porta_id"]))
        _gravar_enviada(con, mensagem_id, int(linha["porta_id"]), db.agora_iso(), referencia, conferida=False)


def _gravar_enviada(
    con: db.Conexao, mensagem_id: int, porta_id: int, enviada_em: str, referencia: str | None, *, conferida: bool
) -> None:
    """A gravação do estado enviada, a mesma no remetente e na reconciliação. A porta por_tentar vira tentada."""
    if conferida:
        con.execute(
            "UPDATE mensagem SET estado = 'enviada', enviada_em = %s, referencia = COALESCE(%s, referencia), conferida = 1 "
            "WHERE id = %s",
            (enviada_em, referencia, mensagem_id),
        )
    else:
        con.execute(
            "UPDATE mensagem SET estado = 'enviada', enviada_em = %s, referencia = %s WHERE id = %s",
            (enviada_em, referencia, mensagem_id),
        )
    con.execute(
        "UPDATE porta SET estado = 'tentada', tentada_em = %s WHERE id = %s AND estado = 'por_tentar'", (enviada_em, porta_id)
    )


# O contrato do conferidor (engenharia 3.3). Ele recebe a linha de enviando_velhos e responde uma de quatro coisas:
# - o identificador da plataforma, em texto não vazio (o Message-ID do e-mail, a URL da conversa): a mensagem
#   está lá, e o texto vira mensagem.referencia.
# - True: a mensagem está lá, mas a plataforma não dá identificador.
# - False ou None: a plataforma foi conferida e a mensagem não está lá.
# - levanta erro: não deu para conferir (a plataforma fora do ar, a sessão do navegador caída).
# Qualquer outro valor (o texto vazio ou só com espaços, 0, 1, outro tipo) fica fora do contrato e é tratado
# como o erro: a mensagem fica em enviando, com o motivo. Virar enviada sem prova perderia a mensagem calada,
# e voltar para a fila sem prova poderia mandar a mesma mensagem duas vezes.
Conferidor = Callable[[db.Linha], str | bool | None]


@dataclass
class Reconciliacao:
    """O que a reconciliação fez com cada enviando velho, pelo id da mensagem."""

    enviadas: list[int] = field(default_factory=list)          # a plataforma mostrou: virou enviada
    de_volta_na_fila: list[int] = field(default_factory=list)  # a plataforma não mostrou: voltou para a fila
    barradas: list[int] = field(default_factory=list)          # não saiu e a pessoa pediu para sair: falhou
    sem_conferencia: dict[int, str] = field(default_factory=dict)  # fica em enviando, com o motivo
    mudaram: list[int] = field(default_factory=list)           # o remetente terminou durante a conferência


def _limite_velho(agora: str | None, minutos: int) -> tuple[str, str]:
    """(agora, limite) no fuso do banco: o enviando com enviando_em antes do limite está velho."""
    if minutos <= 0:
        raise ValueError("o prazo do enviando velho precisa ser maior que zero")
    texto = agora or db.agora_iso()
    momento = dt.datetime.fromisoformat(texto)
    if momento.tzinfo is None:
        raise ValueError(f"a hora {texto!r} precisa do fuso (-03:00)")
    momento = momento.astimezone(db.FUSO)
    limite = momento - dt.timedelta(minutes=minutos)
    return momento.isoformat(timespec="seconds"), limite.isoformat(timespec="seconds")


def enviando_velhos(
    con: db.Conexao, *, agora: str | None = None, minutos: int = ENVIANDO_VELHO_MIN
) -> list[db.Linha]:
    """As mensagens em enviando há mais de `minutos`, a mais antiga primeiro, com o canal e o endereço da porta.

    Um enviando sem enviando_em (gravado à mão) conta como velho, para não ficar parado para sempre, e vem antes
    de todas. O NULLS FIRST fica escrito porque, sem ele, o Postgres põe o nulo por último na ordem crescente."""
    _, limite = _limite_velho(agora, minutos)
    return con.execute(
        "SELECT m.id, m.chave_envio, m.porta_id, m.conta_id, m.passo, m.resposta_id, m.texto, m.enviando_em, "
        "m.referencia, t.canal, t.endereco FROM mensagem m JOIN porta t ON t.id = m.porta_id "
        "WHERE m.estado = 'enviando' AND (m.enviando_em IS NULL OR m.enviando_em < %s) "
        "ORDER BY m.enviando_em NULLS FIRST, m.id",
        (limite,),
    ).fetchall()


def reconciliar(
    con: db.Conexao,
    conferidores: Mapping[str, Conferidor],
    *,
    agora: str | None = None,
    minutos: int = ENVIANDO_VELHO_MIN,
) -> Reconciliacao:
    """Confere na plataforma cada enviando velho antes de deixar o remetente repetir (regras 1 a 4 do topo).

    Roda fora de transação: a conferência usa rede, e uma transação aberta seguraria a trava de escrita do
    banco enquanto ela espera a plataforma."""
    if con.in_transaction:
        raise RuntimeError("reconciliar roda fora de transacao: a conferencia usa rede e seguraria a trava de escrita")
    momento, _ = _limite_velho(agora, minutos)
    resultado = Reconciliacao()
    for linha in enviando_velhos(con, agora=momento, minutos=minutos):
        mensagem_id = int(linha["id"])
        conferidor = conferidores.get(str(linha["canal"]))
        if conferidor is None:
            resultado.sem_conferencia[mensagem_id] = f"sem conferidor para o canal {linha['canal']}"
            continue
        try:
            achou = conferidor(linha)
        except Exception as erro:  # a plataforma fora do ar não pode virar "não saiu"
            resultado.sem_conferencia[mensagem_id] = f"{type(erro).__name__}: {erro}"
            continue
        fora = _fora_do_contrato(achou)
        if fora is not None:
            resultado.sem_conferencia[mensagem_id] = fora
            continue
        _gravar_conferencia(con, linha, achou, momento, resultado)
    return resultado


def _fora_do_contrato(achou: object) -> str | None:
    """O motivo quando a resposta do conferidor não é uma das do contrato (tipo Conferidor), ou None quando é."""
    if achou is None or achou is True or achou is False:
        return None
    if isinstance(achou, str) and achou.strip():
        return None
    return f"o conferidor devolveu {achou!r}, fora do contrato (referencia em texto, True, False ou None)"


def _gravar_conferencia(
    con: db.Conexao, linha: db.Linha, achou: str | bool | None, agora: str, resultado: Reconciliacao
) -> None:
    mensagem_id = int(linha["id"])
    porta_id = int(linha["porta_id"])
    enviando_em = linha["enviando_em"]
    with db.escrever(con):
        ainda = con.execute(
            "SELECT 1 FROM mensagem WHERE id = %s AND estado = 'enviando' AND enviando_em IS NOT DISTINCT FROM %s",
            (mensagem_id, enviando_em),
        ).fetchone()
        if ainda is None:
            resultado.mudaram.append(mensagem_id)
            return
        if achou is True or isinstance(achou, str):  # _fora_do_contrato já tirou o texto vazio
            referencia = achou if isinstance(achou, str) else None
            _gravar_enviada(con, mensagem_id, porta_id, enviando_em or agora, referencia, conferida=True)
            resultado.enviadas.append(mensagem_id)
            return
        if nao_contatar.barrada(con, porta_id):
            con.execute(
                "UPDATE mensagem SET estado = 'falhou', classe_erro = 'permanente', erro = 'nao_contatar' WHERE id = %s",
                (mensagem_id,),
            )
            resultado.barradas.append(mensagem_id)
            return
        con.execute(
            "UPDATE mensagem SET estado = 'fila', enviando_em = NULL, agendada_para = %s, "
            "erro = %s WHERE id = %s",
            (agora, f"reconciliacao: enviando desde {enviando_em} sem a mensagem na plataforma", mensagem_id),
        )
        resultado.de_volta_na_fila.append(mensagem_id)


# ---------------------------------------------------------------------------------------------------------
# A fila: a nova tentativa (engenharia 3.4, roadmap 3.8 e 4.2, escopo de 13/11/2026 com as decisões de 16/11/2026).
#
# Entra: a falha que o remetente recebeu na hora do envio, já com a classe (classe_da_falha lê a tabela do canal).
# Processa: marcar_falha grava a falha na mensagem em enviando, numa transação só, e decide pela classe:
# 1- passageiro: tentativas sobe 1 e a mensagem volta para a fila com a espera do TOML na posição daquela tentativa.
#    Nos passos fixos são a primeira vez mais 3 novas tentativas, com 5 min, 30 min e 2 h (decisão 1b). No passo
#    resposta são 5 min e 30 min (decisão 2a). A falha seguinte à última espera leva a mensagem a falhou, com
#    classe passageiro, e sai o aviso de mensagem travada, uma vez só (a passagem de enviando para falhou é única).
#    A porta fica como está, e a mensagem travada fica parada até a causa sumir (decisão 4a, retomar_travada).
# 2- permanente: a mensagem vai para falhou na primeira vez, sem somar em tentativas, e a porta vai para falhou
#    com o motivo. O levantamento abre a porta seguinte do órgão pelo FALHOU_DE_VEZ.
# 3- conta: a falha é da nossa conta (bloqueio, pedido de código). A mensagem volta para a fila sem gastar
#    tentativa, com erro começando por "conta: " e classe_erro nula (a coluna só aceita passageiro ou permanente),
#    e sai o aviso de conta travada, uma vez por canal. A pausa do canal é a decisão 5, que está aberta: ela mora só
#    em pausar_canal, que hoje não faz nada.
# Sai: a mensagem no estado certo, a porta marcada, o aviso por e-mail a ramon@bring-data.com (decisão 3c, pelo
# avisar que o remetente passa), e a leitura das mensagens prontas por canal (prontas), das travadas (travadas) e
# das paradas por conta (paradas_por_conta), que o check de abertura do Escritório lista na primeira resposta do dia.
# A primeira mensagem de WhatsApp que não chega (número sem WhatsApp ou conta nossa travada) abre a porta seguinte
# do órgão na hora (decisão 6a): Falha.abre_porta_seguinte avisa o redator, e o levantamento deixa de esperar
# por essa porta.

CLASSES_FALHA = ("passageiro", "permanente", "conta")
PREFIXO_CONTA = "conta: "
AVISO_PARA = "ramon@bring-data.com"  # decisão 3c de 16/11/2026
LIMITE_TENTATIVAS_BANCO = 3  # o CHECK de mensagem.tentativas (0 a 3), e o roadmap 3.8 não deixa migração nova

# A tabela de falhas, no formato que a fila define: o código que o remetente recebe vira uma das três classes.
# FALHAS_COMUNS vale nos dois canais (engenharia 3.4). FALHAS_POR_CANAL guarda os códigos de cada plataforma, e o
# remetente de cada canal (tarefas 14 e 19) acrescenta os dele aqui. O 131049 da Meta fica de fora de propósito:
# o que acontece com a mensagem de WhatsApp depois dele é pergunta aberta (escopo, parte 10).
FALHAS_COMUNS = {
    "rede": "passageiro",                # a rede caiu antes de o pedido sair
    "servidor_fora_do_ar": "passageiro", # o servidor da Meta ou da AWS está fora do ar
    "endereco_invalido": "permanente",   # o endereço não existe
    "conta_bloqueada": "conta",          # a plataforma bloqueou a nossa conta
    "pede_codigo": "conta",              # a plataforma pede código para a nossa conta
}
FALHAS_POR_CANAL: dict[str, dict[str, str]] = {
    "whatsapp": {"131026": "permanente"},  # Meta: o número não é de WhatsApp (pesquisa de 05/11/2026)
    "email": {},
}


class FalhaDesconhecida(ValueError):
    """O código ou a classe não está na tabela. A mensagem fica em enviando, para a reconciliação."""


def classe_da_falha(canal: str, codigo: str | int) -> str:
    """A classe do código no canal (FALHAS_POR_CANAL antes de FALHAS_COMUNS), ou FalhaDesconhecida."""
    tabela = {**FALHAS_COMUNS, **FALHAS_POR_CANAL.get(canal, {})}
    try:
        return tabela[str(codigo)]
    except KeyError:
        raise FalhaDesconhecida(f"o codigo {codigo!r} do canal {canal} nao esta na tabela de falhas") from None


@dataclass(frozen=True)
class Politica:
    """As esperas da nova tentativa, em minutos. O tamanho de cada lista é o número de novas tentativas."""

    esperas: tuple[int, ...]           # passos fixos (primeira, cobranca_1, cobranca_2)
    esperas_resposta: tuple[int, ...]  # passo resposta

    def do_passo(self, passo: str) -> tuple[int, ...]:
        return self.esperas_resposta if passo == PASSO_RESPOSTA else self.esperas


def _lista_de_minutos(valor: object, nome: str, origem: str) -> tuple[int, ...]:
    if not isinstance(valor, list) or not valor:
        raise config.ConfigError(f"{origem}: [envio].{nome} precisa ser uma lista de minutos")
    for item in valor:
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise config.ConfigError(f"{origem}: [envio].{nome} tem {item!r}, e cada espera e um inteiro maior que zero")
    return tuple(valor)


def politica(cfg: config.Config) -> Politica:
    """Lê tentativas_max, espera_minutos e espera_minutos_resposta do TOML da instância, ou ConfigError.

    Roda na abertura do job, antes de qualquer envio (escopo, parte 4, item 6)."""
    origem = str(cfg.caminho)
    secao = cfg.dados.get("envio")
    if not isinstance(secao, dict):
        raise config.ConfigError(f"{origem}: sem a secao [envio]")
    maximo = secao.get("tentativas_max")
    if isinstance(maximo, bool) or not isinstance(maximo, int) or not 1 <= maximo <= LIMITE_TENTATIVAS_BANCO:
        raise config.ConfigError(f"{origem}: [envio].tentativas_max precisa ser de 1 a {LIMITE_TENTATIVAS_BANCO}, e veio {maximo!r}")
    esperas = _lista_de_minutos(secao.get("espera_minutos"), "espera_minutos", origem)
    if len(esperas) < maximo:
        raise config.ConfigError(f"{origem}: [envio].espera_minutos tem {len(esperas)} esperas para {maximo} tentativas")
    resposta = _lista_de_minutos(secao.get("espera_minutos_resposta"), "espera_minutos_resposta", origem)
    if len(resposta) > LIMITE_TENTATIVAS_BANCO:
        raise config.ConfigError(f"{origem}: [envio].espera_minutos_resposta passa de {LIMITE_TENTATIVAS_BANCO} esperas")
    return Politica(esperas=esperas[:maximo], esperas_resposta=resposta)


@dataclass(frozen=True)
class Aviso:
    """O e-mail de aviso (decisão 3c). O transporte é o avisar que o remetente passa a marcar_falha."""

    tipo: str  # mensagem_travada ou conta_travada
    assunto: str
    corpo: str
    para: str = AVISO_PARA


Avisar = Callable[[Aviso], None]


@dataclass
class Falha:
    """O que marcar_falha gravou."""

    mensagem_id: int
    classe: str
    estado: str                         # fila ou falhou
    tentativas: int
    agendada_para: str | None
    porta_falhou: bool = False          # permanente: a porta foi para falhou
    travou: bool = False                # passageiro no limite: a mensagem travou
    abre_porta_seguinte: bool = False   # decisão 6a: a primeira de WhatsApp não chegou, e a porta seguinte abre já
    aviso: Aviso | None = None
    aviso_erro: str | None = None       # o avisar levantou erro, e a mensagem continua gravada


def _momento(agora: str | None) -> dt.datetime:
    texto = agora or db.agora_iso()
    momento = dt.datetime.fromisoformat(texto)
    if momento.tzinfo is None:
        raise ValueError(f"a hora {texto!r} precisa do fuso (-03:00)")
    return momento.astimezone(db.FUSO)


def _texto_hora(momento: dt.datetime) -> str:
    return momento.isoformat(timespec="seconds")


def pausar_canal(con: db.Conexao, *, canal: str, conta_id: int | None, sinal: str, agora: str) -> None:
    """A pausa do canal quando a nossa conta é travada. A decisão 5 está aberta e esta função não faz nada.

    Em 16/11/2026 a pausa de 48 horas foi recusada, porque um alerta falso do outro lado tiraria o sistema do ar por
    dois dias. Até a decisão, a fila só detecta o erro de conta e avisa: a conta continua ativa, nenhuma linha entra
    em bloqueio (a coluna acao só aceita pausa_48h, teto_metade, aposentada e reserva_assumiu, e escolher uma delas
    seria escolher o comportamento), e o remetente volta a tentar a mensagem na rodada seguinte. Esta é a única
    função que muda quando a decisão chegar. Ela roda dentro da transação de marcar_falha, então o que ela gravar
    entra junto com a mensagem, ou nada entra."""
    return None


def _linha_da_falha(con: db.Conexao, mensagem_id: int) -> db.Linha:
    linha = con.execute(
        "SELECT m.id, m.porta_id, m.conta_id, m.passo, m.estado, m.tentativas, m.erro, t.canal, "
        "COALESCE(o.razao, op.razao) AS orgao FROM mensagem m JOIN porta t ON t.id = m.porta_id "
        "LEFT JOIN orgao o ON o.cnpj = t.cnpj_orgao LEFT JOIN pessoa p ON p.id = t.pessoa_id "
        "LEFT JOIN orgao op ON op.cnpj = p.cnpj_orgao WHERE m.id = %s",
        (mensagem_id,),
    ).fetchone()
    if linha is None:
        raise LookupError(f"mensagem {mensagem_id} nao existe")
    if linha["estado"] != "enviando":
        raise EnvioRecusado(f"mensagem {mensagem_id} esta {linha['estado']}, e so o enviando aceita falha")
    return linha


def _aviso_travada(linha: db.Linha, erro: str, tentativas: int) -> Aviso:
    return Aviso(
        tipo="mensagem_travada",
        assunto=f"Mensagem travada: {linha['canal']}, passo {linha['passo']}, mensagem {linha['id']}",
        corpo=(
            f"A mensagem {linha['id']} ({linha['canal']}, passo {linha['passo']}, porta {linha['porta_id']}, "
            f"orgao {linha['orgao'] or 'sem orgao'}) falhou {tentativas + 1} vezes por motivo passageiro e parou.\n"
            f"Ultimo erro: {erro}\n"
            "Ela fica parada ate a causa sumir. Depois disso, envio.retomar_travada a devolve para a fila."
        ),
    )


def _aviso_conta(linha: db.Linha, erro: str) -> Aviso:
    return Aviso(
        tipo="conta_travada",
        assunto=f"Conta travada no canal {linha['canal']}",
        corpo=(
            f"A plataforma recusou a mensagem {linha['id']} por um erro da nossa conta "
            f"(conta {linha['conta_id'] if linha['conta_id'] is not None else 'sem conta'}, canal {linha['canal']}).\n"
            f"Sinal: {erro}\n"
            "A mensagem voltou para a fila sem gastar tentativa. A pausa do canal ainda nao tem comportamento "
            "escolhido (decisao 5), entao a conta continua ativa e o remetente tenta de novo na rodada seguinte."
        ),
    )


def _canal_ja_parado(con: db.Conexao, canal: str) -> bool:
    """Alguma mensagem do canal já está parada por erro de conta (a própria incluída, que guarda o erro anterior)."""
    return con.execute(
        "SELECT 1 FROM mensagem m JOIN porta t ON t.id = m.porta_id WHERE t.canal = %s "
        "AND m.estado IN ('fila', 'enviando') AND m.erro LIKE %s LIMIT 1",
        (canal, PREFIXO_CONTA + "%"),
    ).fetchone() is not None


def marcar_falha(
    con: db.Conexao,
    mensagem_id: int,
    classe: str,
    erro: str,
    *,
    politica: Politica,
    agora: str | None = None,
    avisar: Avisar | None = None,
) -> Falha:
    """O remetente chama quando a plataforma recusou o envio. Só a mensagem em enviando aceita falha.

    A classe fora das três e a hora sem fuso são recusadas antes de gravar, e a mensagem fica em enviando para a
    reconciliação, sem classe escolhida por padrão. O resultado incerto (o pedido saiu e a resposta não voltou)
    não passa por aqui: a mensagem fica em enviando e a reconciliação confere na plataforma. O aviso sai depois
    do COMMIT, para nunca avisar uma gravação desfeita. Se o avisar levantar erro, o erro vai para
    Falha.aviso_erro e a mensagem continua gravada (travadas e paradas_por_conta devolvem a mesma lista depois)."""
    if con.in_transaction:
        raise RuntimeError("marcar_falha roda fora de transacao: o aviso usa rede e sai depois do COMMIT")
    if classe not in CLASSES_FALHA:
        raise FalhaDesconhecida(f"classe {classe!r} fora de {', '.join(CLASSES_FALHA)}")
    if not isinstance(erro, str) or not erro.strip():
        raise ValueError("a falha precisa do texto do erro")
    erro = erro.strip()
    momento = _momento(agora)
    hora = _texto_hora(momento)
    with db.escrever(con):
        linha = _linha_da_falha(con, mensagem_id)
        canal = str(linha["canal"])
        primeira_whatsapp = canal == "whatsapp" and linha["passo"] == "primeira"
        tentativas = int(linha["tentativas"])
        if classe == "passageiro":
            esperas = politica.do_passo(str(linha["passo"]))
            if tentativas < len(esperas):
                proxima = _texto_hora(momento + dt.timedelta(minutes=esperas[tentativas]))
                con.execute(
                    "UPDATE mensagem SET estado = 'fila', enviando_em = NULL, agendada_para = %s, tentativas = %s, "
                    "erro = %s, classe_erro = 'passageiro' WHERE id = %s",
                    (proxima, tentativas + 1, erro, mensagem_id),
                )
                falha = Falha(mensagem_id, classe, "fila", tentativas + 1, proxima)
            else:
                con.execute(
                    "UPDATE mensagem SET estado = 'falhou', erro = %s, classe_erro = 'passageiro' WHERE id = %s",
                    (erro, mensagem_id),
                )
                falha = Falha(mensagem_id, classe, "falhou", tentativas, None, travou=True,
                              aviso=_aviso_travada(linha, erro, tentativas))
        elif classe == "permanente":
            con.execute(
                "UPDATE mensagem SET estado = 'falhou', erro = %s, classe_erro = 'permanente' WHERE id = %s",
                (erro, mensagem_id),
            )
            marcada = con.execute(
                "UPDATE porta SET estado = 'falhou', falhou_motivo = %s WHERE id = %s "
                "AND estado IN ('por_tentar', 'tentada') RETURNING id",
                (erro, linha["porta_id"]),
            ).fetchone()
            falha = Falha(mensagem_id, classe, "falhou", tentativas, None, porta_falhou=marcada is not None,
                          abre_porta_seguinte=primeira_whatsapp)
        else:
            ja_parado = _canal_ja_parado(con, canal)
            texto = erro if erro.startswith(PREFIXO_CONTA) else PREFIXO_CONTA + erro
            con.execute(
                "UPDATE mensagem SET estado = 'fila', enviando_em = NULL, erro = %s, classe_erro = NULL WHERE id = %s",
                (texto, mensagem_id),
            )
            pausar_canal(con, canal=canal, conta_id=linha["conta_id"], sinal=erro, agora=hora)
            agendada = con.execute("SELECT agendada_para FROM mensagem WHERE id = %s", (mensagem_id,)).fetchone()[0]
            falha = Falha(mensagem_id, classe, "fila", tentativas, agendada, abre_porta_seguinte=primeira_whatsapp,
                          aviso=None if ja_parado else _aviso_conta(linha, erro))
    if falha.aviso is not None and avisar is not None:
        try:
            avisar(falha.aviso)
        except Exception as erro_aviso:  # noqa: BLE001  (o aviso perdido não perde a mensagem, escopo parte 4 item 7)
            falha.aviso_erro = f"{type(erro_aviso).__name__}: {erro_aviso}"
    return falha


def prontas(con: db.Conexao, canal: str, *, agora: str | None = None, limite: int | None = None) -> list[db.Linha]:
    """As mensagens do canal em fila com agendada_para até agora, a mais antiga primeiro, para o remetente.

    Não devolve nada com a instância pausada (chave pausado em meta) nem no canal sem conta ativa, e deixa de fora
    a mensagem presa a uma conta que não está ativa. Dois remetentes podem receber a mesma mensagem, e quem leva é
    o primeiro marcar_enviando, porque ele só aceita a fila e roda com a trava de escrita do banco."""
    hora = _texto_hora(_momento(agora))
    if db.pausado(con) is not None:
        return []
    sql = (
        "SELECT m.id, m.porta_id, m.conta_id, m.passo, m.resposta_id, m.texto, m.agendada_para, m.tentativas, "
        "t.canal, t.endereco FROM mensagem m JOIN porta t ON t.id = m.porta_id "
        "WHERE m.estado = 'fila' AND t.canal = %s AND (m.agendada_para IS NULL OR m.agendada_para <= %s) "
        "AND (m.conta_id IS NULL OR EXISTS (SELECT 1 FROM conta_envio c WHERE c.id = m.conta_id AND c.estado = 'ativa')) "
        "AND EXISTS (SELECT 1 FROM conta_envio c WHERE c.canal = %s AND c.estado = 'ativa') "
        "ORDER BY m.agendada_para NULLS FIRST, m.id"
    )
    parametros: list[object] = [canal, hora, canal]
    if limite is not None:
        sql += " LIMIT %s"
        parametros.append(int(limite))
    return con.execute(sql, parametros).fetchall()


_COLUNAS_LISTA = (
    "m.id, m.porta_id, m.conta_id, m.passo, m.tentativas, m.erro, m.agendada_para, t.canal, "
    "COALESCE(o.razao, op.razao) AS orgao FROM mensagem m JOIN porta t ON t.id = m.porta_id "
    "LEFT JOIN orgao o ON o.cnpj = t.cnpj_orgao LEFT JOIN pessoa p ON p.id = t.pessoa_id "
    "LEFT JOIN orgao op ON op.cnpj = p.cnpj_orgao"
)


def travadas(con: db.Conexao) -> list[db.Linha]:
    """As mensagens que gastaram as tentativas por falha passageira e estão paradas (decisão 4a)."""
    return con.execute(
        f"SELECT {_COLUNAS_LISTA} WHERE m.estado = 'falhou' AND m.classe_erro = 'passageiro' ORDER BY m.id"
    ).fetchall()


def paradas_por_conta(con: db.Conexao) -> list[db.Linha]:
    """As mensagens na fila cujo último erro foi da nossa conta (decisão 5 aberta: a conta não foi pausada)."""
    return con.execute(
        f"SELECT {_COLUNAS_LISTA} WHERE m.estado = 'fila' AND m.erro LIKE %s ORDER BY m.id", (PREFIXO_CONTA + "%",)
    ).fetchall()


def retomar_travada(con: db.Conexao, mensagem_id: int, *, agora: str | None = None) -> None:
    """Devolve a mensagem travada para a fila, depois que a causa sumiu (decisão 4a).

    tentativas fica como está, então a mensagem ganha uma tentativa só: se falhar de novo por motivo passageiro,
    ela trava outra vez e o aviso sai de novo. A pessoa que pediu para sair continua barrada pelo marcar_enviando."""
    hora = _texto_hora(_momento(agora))
    with db.escrever(con):
        linha = con.execute("SELECT porta_id, estado, classe_erro FROM mensagem WHERE id = %s", (mensagem_id,)).fetchone()
        if linha is None:
            raise LookupError(f"mensagem {mensagem_id} nao existe")
        if linha["estado"] != "falhou" or linha["classe_erro"] != "passageiro":
            raise EnvioRecusado(f"mensagem {mensagem_id} nao esta travada (estado {linha['estado']}, classe {linha['classe_erro']})")
        _conferir_barrada(con, int(linha["porta_id"]))
        con.execute(
            "UPDATE mensagem SET estado = 'fila', enviando_em = NULL, agendada_para = %s, classe_erro = NULL WHERE id = %s",
            (hora, mensagem_id),
        )


def _linhas_em_dict(linhas: list[db.Linha]) -> list[dict]:
    return [{chave: linha[chave] for chave in linha.keys()} for linha in linhas]


def main(argv: list[str] | None = None) -> int:
    """python -m contato.envio travadas --instancia venda: as travadas e as paradas por conta, em JSON, para o check
    de abertura do Escritório (decisão 3c, a primeira resposta do dia). Só lê."""
    parser = argparse.ArgumentParser(prog="python -m contato.envio")
    parser.add_argument("comando", choices=("travadas",))
    parser.add_argument("--instancia", required=True, choices=config.INSTANCIAS)
    parser.add_argument("--banco", default=None, help="URL do banco, so para teste (o padrao e o segredo banco_url)")
    args = parser.parse_args(argv)
    con = db.conectar(config.carregar(args.instancia), args.banco, migrar_ao_abrir=False)
    try:
        saida = {"travadas": _linhas_em_dict(travadas(con)), "paradas_por_conta": _linhas_em_dict(paradas_por_conta(con))}
    finally:
        con.close()
    print(json.dumps(saida, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
