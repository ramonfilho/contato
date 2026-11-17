"""O levantamento de contatos (roadmap 3.6, desenho A.1 com a atualização de 22/10): põe as portas em ordem.

Palavras dele, 22/10, ponto 2.2: "o job que preenche os contatos é lançado no mesmo momento que a primeira
captura de contato em si. Assim os contatos já ficam disponíveis para o follow-up se não conseguirmos o contato
na primeira tentativa."

Entrada: as portas que as fontes já gravaram em porta (a carga da fase 0, os leitores 3.2 a 3.5, a busca_individual
da 5.6 e a varredura da 6.3), as do órgão (porta de equipe) e as das pessoas dele (porta pessoal).
Processamento: para_orgao ordena pela regra do Permaneo (método, seção 2.8: canal de equipe antes do pessoal,
porque alguém responde no mesmo dia e transfere) e grava porta.ordem de 1 em diante. O estado não muda: a porta
nasce por_tentar pelo DEFAULT do banco, e a que já foi tentada continua como está.
Saída: a tabela porta em ordem antes de qualquer mensagem e antes de qualquer falha, e proxima_porta, que diz
qual porta abre agora (a seguinte abre depois de falha ou de 4 dias úteis sem resposta). A falha é a do envio
(envio.FALHOU_DE_VEZ), e a porta só abre quando o envio aceita a primeira mensagem por ela (envio.recusa).

Quem chama:
1- Todo job de captura, ao fim da própria rodada: o molde (contato/jobs/base.py) chama ordenar_pendentes depois
   do corpo quando o nome do job está em JOBS_DE_CAPTURA ou quando o job passa captura=True. Assim todo órgão
   que ganhou a primeira linha de porta sai da rodada com a fila pronta.
2- A rodada das 08:00 (python -m contato.jobs.levantamento --instancia venda), que só varre o que ficou para
   trás: a porta com ordem nula, de uma captura que caiu antes do fim ou de um job que não é de captura.

SQL sem função de data (desenho de 29/10 em sistemas_gatilho_nuvem_2026-10-29.md, IMPACTOS): a conta de dia útil e a
ordem são feitas em Python, e a hora vem de db.agora_iso.
"""
from __future__ import annotations

import datetime as dt
import functools
from collections.abc import Iterable
from typing import NamedTuple

from contato import db, envio
from contato.jobs import base

NOME = "levantamento"

# Os jobs de captura de hoje e os já desenhados no roadmap. Um leitor novo (3.2 a 3.5) que rode como job próprio
# entra aqui ou passa captura=True para base.executar. Os dois leitores que já rodam como job próprio são o das
# assinaturas dos editais do PNCP (a porta de licitação) e o do portal da prefeitura (telefone, e-mail e formulário).
# O leitor do diário da AMM roda dentro da carga_fontes.
JOBS_DE_CAPTURA = (
    "carga_fontes", "busca_individual", "varredura", "carga_pncp_assinatura", "carga_portal_prefeitura",
)

# Os degraus do Permaneo, na ordem do desenho A.1. O que não cabe em nenhum (o prefeito, o vereador, a porta de
# equipe sem setor) vem depois do formulário, e a pessoa que deixou o cargo vem por último.
DEGRAUS = (
    "atendimento_ouvidoria",  # setor atendimento ou ouvidoria (telefone, WhatsApp e e-mail publicados)
    "licitacao",              # setor licitacao (o e-mail do edital no PNCP)
    "gabinete",               # setor gabinete
    "secretario",             # porta pessoal do secretário da pasta
    "chefe_gabinete",         # porta pessoal do chefe de gabinete
    "institucional",          # setor institucional (o e-mail e o telefone do cadastro da Receita)
    "formulario",             # o formulário do site, qualquer que seja o setor
    "resto",
    "fora_do_cargo",
)
# Dentro do mesmo degrau, o canal escrito vem antes da ligação e do perfil, e o id menor (a porta lida antes) desempata.
CANAIS = ("email", "whatsapp", "telefone", "instagram", "facebook", "linkedin", "formulario")
PRAZO_DIAS_UTEIS = 4  # desenho, seção 8, item 4
# O que fecha uma porta mora no envio, para que os dois decidam igual: envio.PORTA_MORTA (o estado da porta),
# envio.FALHOU_DE_VEZ (a mensagem que falhou de vez) e envio.RESPOSTA_DE_FALHA (o aviso que nenhuma pessoa
# escreveu, que também não conta como conversa).

COLUNAS = (
    "t.id, t.cnpj_orgao, t.pessoa_id, t.canal, t.setor, t.ordem, t.estado, t.tentada_em, "
    "p.cnpj_orgao AS orgao_da_pessoa, p.papel_publico, p.cargo_ate"
)


class Proxima(NamedTuple):
    """O que proxima_porta decidiu. motivo: abre, esperando, respondeu, acabou ou sem_porta."""

    motivo: str
    porta_id: int | None


# 1. Os dias úteis

def _pascoa(ano: int) -> dt.date:
    """O domingo de Páscoa pelo algoritmo de Meeus, Jones e Butcher (calendário gregoriano)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mes = (h + m - 7 * n + 114) // 31
    dia = (h + m - 7 * n + 114) % 31 + 1
    return dt.date(ano, mes, dia)


@functools.lru_cache(maxsize=None)
def feriados(ano: int) -> frozenset[dt.date]:
    """Os feriados nacionais (Leis 662/1949, 6.802/1980 e 14.759/2023) e a Sexta-feira Santa, mais o Carnaval e o
    Corpus Christi. Os dois últimos são ponto facultativo, e entram porque a prefeitura costuma fechar. Tratar o dia
    como não útil atrasa a porta seguinte em um dia, e tratá-lo como útil a abriria com o órgão fechado."""
    fixos = ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))
    pascoa = _pascoa(ano)
    moveis = (pascoa - dt.timedelta(days=48), pascoa - dt.timedelta(days=47),  # Carnaval, segunda e terça
              pascoa - dt.timedelta(days=2), pascoa + dt.timedelta(days=60))    # Sexta-feira Santa e Corpus Christi
    return frozenset([dt.date(ano, mes, dia) for mes, dia in fixos] + list(moveis))


def dia_util(dia: dt.date) -> bool:
    return dia.weekday() < 5 and dia not in feriados(dia.year)


def _data(valor: str | dt.date) -> dt.date:
    return valor if isinstance(valor, dt.date) else dt.date.fromisoformat(str(valor)[:10])


def dias_uteis_entre(inicio: str | dt.date, fim: str | dt.date) -> int:
    """Quantos dias úteis vão do dia seguinte a inicio até fim, inclusive. A mensagem de segunda-feira faz
    4 dias úteis na sexta. inicio aceita a data e hora inteira (só o dia conta)."""
    comeco, final = _data(inicio), _data(fim)
    dia, conta = comeco + dt.timedelta(days=1), 0
    while dia <= final:
        conta += dia_util(dia)
        dia += dt.timedelta(days=1)
    return conta


def _hoje(hoje: str | dt.date | None) -> dt.date:
    return _data(db.agora_iso() if hoje is None else hoje)


# 2. A ordem do Permaneo

def _saiu_do_cargo(porta, dia: dt.date) -> bool:
    """A pessoa com cargo_ate até hoje, a mesma conta de envio.conferir_linha_legal. O mandato com o fim marcado
    no futuro ainda está no cargo."""
    return porta["pessoa_id"] is not None and porta["cargo_ate"] is not None and str(porta["cargo_ate"]) <= dia.isoformat()


def degrau(porta: db.Linha | dict, hoje: str | dt.date | None = None) -> int:
    """A posição da porta em DEGRAUS (0 é o atendimento). porta traz canal, setor, pessoa_id, papel_publico e cargo_ate.
    hoje (o padrão é o dia de db.agora_iso) decide se a pessoa já deixou o cargo, como em proxima_porta."""
    if _saiu_do_cargo(porta, _hoje(hoje)):
        nome = "fora_do_cargo"
    elif porta["canal"] == "formulario":
        nome = "formulario"
    elif porta["pessoa_id"] is None:
        setor = porta["setor"]
        nome = {"atendimento": "atendimento_ouvidoria", "ouvidoria": "atendimento_ouvidoria",
                "licitacao": "licitacao", "gabinete": "gabinete", "institucional": "institucional"}.get(setor, "resto")
    elif porta["papel_publico"] in ("secretario", "chefe_gabinete"):
        nome = str(porta["papel_publico"])
    else:
        nome = "resto"
    return DEGRAUS.index(nome)


def _chave(porta, dia: dt.date) -> tuple[int, int, int]:
    canal = CANAIS.index(porta["canal"]) if porta["canal"] in CANAIS else len(CANAIS)
    return (degrau(porta, dia), canal, int(porta["id"]))


def _gravar_ordem(con: db.Conexao, portas: Iterable) -> list[int]:
    """Ordena as portas de um dono e grava ordem de 1 em diante, só onde o número mudou. Devolve os ids na ordem."""
    dia = _hoje(None)
    fila = sorted(portas, key=lambda porta: _chave(porta, dia))
    with db.escrever(con):
        for posicao, porta in enumerate(fila, start=1):
            if porta["ordem"] != posicao:
                con.execute("UPDATE porta SET ordem = %s WHERE id = %s", (posicao, porta["id"]))
    return [int(porta["id"]) for porta in fila]


def _portas_do_orgao(con: db.Conexao, cnpj: str) -> list[db.Linha]:
    """As portas de equipe do órgão e as portas pessoais de quem trabalha nele. São duas consultas em vez de um OR.
    A primeira acha as portas de equipe pelo idx_porta_orgao_unica (cnpj_orgao na frente). A segunda não tem
    índice próprio, porque pessoa.cnpj_orgao não tem (criar um pede migração nova)."""
    equipe = con.execute(
        f"SELECT {COLUNAS} FROM porta t LEFT JOIN pessoa p ON p.id = t.pessoa_id WHERE t.cnpj_orgao = %s", (cnpj,)
    ).fetchall()
    pessoais = con.execute(
        f"SELECT {COLUNAS} FROM pessoa p JOIN porta t ON t.pessoa_id = p.id WHERE p.cnpj_orgao = %s", (cnpj,)
    ).fetchall()
    return equipe + pessoais


def para_orgao(con: db.Conexao, cnpj: str) -> list[int]:
    """Junta as portas do órgão e das pessoas dele, ordena pelo Permaneo e grava porta.ordem. Devolve os ids na
    ordem (lista vazia quando o órgão ainda não tem porta). Rodar de novo não muda nada."""
    with db.escrever(con):  # a leitura fica dentro da trava, como em ordenar_pendentes
        return _gravar_ordem(con, _portas_do_orgao(con, cnpj))


def para_pessoa(con: db.Conexao, pessoa_id: int) -> list[int]:
    """A fila da pessoa sem órgão (a do TSE no partido, que só tem a cidade). Pessoa com órgão entra na fila dele."""
    linhas = con.execute(
        f"SELECT {COLUNAS} FROM porta t JOIN pessoa p ON p.id = t.pessoa_id WHERE t.pessoa_id = %s", (pessoa_id,)
    ).fetchall()
    if linhas and linhas[0]["orgao_da_pessoa"] is not None:
        return para_orgao(con, str(linhas[0]["orgao_da_pessoa"]))
    return _gravar_ordem(con, linhas)


def ordenar_pendentes(con: db.Conexao) -> int:
    """Ordena a fila de todo dono que tem porta com ordem nula, numa transação só. Devolve quantas portas estavam
    sem ordem. É o que o job de captura chama ao fim da rodada e o que a rodada das 08:00 roda.

    Uma leitura só da tabela porta, agrupada em Python, em vez de uma consulta por órgão: pessoa.cnpj_orgao não tem
    índice, e a primeira carga grava milhares de órgãos de uma vez."""
    sem_ordem = 0
    with db.escrever(con):  # a leitura fica dentro da trava: uma captura de outro processo não entra no meio
        pendentes = con.execute(
            "SELECT DISTINCT COALESCE(t.cnpj_orgao, p.cnpj_orgao) AS orgao, t.pessoa_id "
            "FROM porta t LEFT JOIN pessoa p ON p.id = t.pessoa_id WHERE t.ordem IS NULL"
        ).fetchall()
        orgaos = {str(linha["orgao"]) for linha in pendentes if linha["orgao"] is not None}
        pessoas = {int(linha["pessoa_id"]) for linha in pendentes if linha["orgao"] is None}
        if not orgaos and not pessoas:
            return 0
        grupos: dict[tuple[str, str | int], list[db.Linha]] = {}
        for porta in con.execute(f"SELECT {COLUNAS} FROM porta t LEFT JOIN pessoa p ON p.id = t.pessoa_id"):
            orgao = porta["cnpj_orgao"] if porta["cnpj_orgao"] is not None else porta["orgao_da_pessoa"]
            dono = ("orgao", str(orgao)) if orgao is not None else ("pessoa", int(porta["pessoa_id"]))
            if dono[1] in (orgaos if dono[0] == "orgao" else pessoas):
                grupos.setdefault(dono, []).append(porta)
                sem_ordem += porta["ordem"] is None
        for portas in grupos.values():
            _gravar_ordem(con, portas)
    return sem_ordem


# 3. A porta que abre agora

def _por_porta(linhas) -> dict[int, list[db.Linha]]:
    saida: dict[int, list[db.Linha]] = {}
    for linha in linhas:
        saida.setdefault(int(linha["porta_id"]), []).append(linha)
    return saida


def _whatsapp_barrado(porta, mensagens) -> bool:
    """A porta de WhatsApp cuja primeira mensagem está na fila só porque o caminho foi barrado: a nossa conta travada
    (erro começando por envio.PREFIXO_CONTA) ou o 131049 da Meta (envio.PREFIXO_ESPERA_24H). Pela decisão 6a de
    16/11/2026, a porta de e-mail do órgão abre na hora, e a mensagem de WhatsApp continua na fila dela."""
    if porta["canal"] != "whatsapp":
        return False
    vivas = [m for m in mensagens if m["estado"] in ("fila", "enviando", "falhou")]
    return bool(vivas) and all(
        m["passo"] == "primeira" and m["estado"] == "fila" and envio.caminho_barrado(m["erro"]) for m in vivas
    )


def _numero_sem_whatsapp(porta, mensagens) -> bool:
    """A primeira mensagem de WhatsApp desta porta falhou de vez: o número não tem WhatsApp (o 131026 da Meta ou a
    resposta sem_whatsapp), ou a porta falhou ou ficou desatualizada."""
    return porta["canal"] == "whatsapp" and any(m["passo"] == "primeira" and m["morta"] for m in mensagens)


def _whatsapp_nao_entregou(porta, mensagens) -> bool:
    """A primeira mensagem de WhatsApp desta porta não chegou: falhou de vez (o 131026, o sem_whatsapp) ou está
    parada num caminho barrado. Depois dela, o canal seguinte é o e-mail, salvo o segundo número de WhatsApp da mesma
    pessoa quando o primeiro não tem WhatsApp (proxima_porta, item 5)."""
    return _whatsapp_barrado(porta, mensagens) or _numero_sem_whatsapp(porta, mensagens)


def proxima_porta(
    con: db.Conexao,
    cnpj: str,
    hoje: str | dt.date | None = None,
    prazo: int = PRAZO_DIAS_UTEIS,
    cobrancas: int = 0,
) -> Proxima:
    """Qual porta do órgão abre agora, uma por vez (desenho A.1). A leitura é só de consulta: não grava nada.

    1- Alguém respondeu por qualquer porta do órgão (porta respondeu, ou resposta fora de envio.RESPOSTA_DE_FALHA):
       respondeu. A conversa segue pelo caixa_venda (5.4), e nenhuma porta nova abre.
    2- A porta fecha quando falhou de vez, pelo mesmo critério do envio (envio.PORTA_MORTA e envio.FALHOU_DE_VEZ):
       porta falhou ou desatualizada, mensagem que falhou com classe permanente, ou resposta devolvido ou
       sem_whatsapp à mensagem dela. Fecha também quando a pessoa deixou o cargo até hoje.
    3- A porta espera quando tem mensagem na fila, enviando ou com falha passageira. A falha passageira que gastou as
       tentativas também espera: a engenharia 3.4 manda o aviso de mensagem travada e não fecha a porta, e
       assim uma queda de rede ou de servidor não faz o órgão pular de porta sozinho. A exceção é a decisão 6a de
       16/11/2026: a porta de WhatsApp cuja primeira mensagem está parada pela nossa conta travada ou pelo 131049 da
       Meta não segura o órgão, e a porta seguinte abre na hora (o número sem WhatsApp já fecha a porta pelo item 2).
    4- A porta espera quando a última mensagem enviada por ela tem menos de `prazo` dias úteis, ou quando ela ainda
       não enviou `cobrancas` cobranças. Cumpridas as duas e sem resposta, ela fica para trás e a seguinte abre.
       A cobrança pela mesma porta conta como a última mensagem e recomeça o prazo. O padrão cobrancas=0 é o
       aceite da 3.6 (o prazo conta da primeira mensagem). O desenho A.1 conta o prazo da cobrança, e quem segue
       o desenho (a cobranca_venda da 5.5) passa cobrancas=1: assim o job mensagem das 08:45 não abre a porta
       seguinte quando a cobrança das 08:20 ainda não entrou na fila.
    5- Abre a primeira porta por_tentar, sem mensagem, que o envio aceita no passo primeira (envio.recusa). A porta
       recusada fica de fora: nao_contatar, a linha legal, ou a mesma pessoa no mesmo canal (ou o mesmo endereço)
       que já recebeu a primeira por outra porta sem falha de vez (regras 4 e 5 da chave). Sem essa conferência o
       órgão travaria numa porta que o envio recusa todo dia. Depois de uma primeira mensagem de WhatsApp que não
       chegou (item 2 ou a exceção do item 3), a porta que abre é a primeira de e-mail que passa nessas conferências,
       porque o canal seguinte ao WhatsApp barrado é sempre o e-mail. Sem porta de e-mail livre, vale a ordem. A
       exceção é o número sem WhatsApp de uma pessoa (item 2: o 131026 ou a resposta sem_whatsapp): o segundo número de
       WhatsApp dela que passa nas conferências abre antes do e-mail (decisão de 17/11/2026, "Conversa via WhatsApp é
       sempre preferível à de e-mail", 05/11/2026). O caminho barrado (a nossa conta ou o 131049) não diz nada do
       número, e o segundo número continua recusado pela regra 4 da chave enquanto a primeira mensagem está na fila.
    6- Sem porta para abrir, acabou: é a vez da varredura (A.2)."""
    dia = _hoje(hoje)
    portas = sorted(_portas_do_orgao(con, cnpj), key=lambda p: (p["ordem"] is None, p["ordem"] or 0, p["id"]))
    if not portas:
        return Proxima("sem_porta", None)
    ids = [int(p["id"]) for p in portas]
    marcas = ", ".join("%s" for _ in ids)
    mensagens = _por_porta(con.execute(
        f"SELECT m.porta_id, m.passo, m.estado, m.enviada_em, m.erro, ({envio.FALHOU_DE_VEZ}) AS morta "
        f"FROM mensagem m JOIN porta t ON t.id = m.porta_id WHERE m.porta_id IN ({marcas})",
        ids,
    ))
    respostas = _por_porta(con.execute(
        "SELECT COALESCE(r.porta_id, m.porta_id) AS porta_id, r.classe FROM resposta r "
        f"LEFT JOIN mensagem m ON m.id = r.mensagem_id WHERE r.porta_id IN ({marcas}) OR m.porta_id IN ({marcas})",
        ids + ids,
    ))
    for porta in portas:
        conversa = [r for r in respostas.get(int(porta["id"]), []) if r["classe"] not in envio.RESPOSTA_DE_FALHA]
        if porta["estado"] == "respondeu" or conversa:
            return Proxima("respondeu", int(porta["id"]))
    livre = livre_email = None
    whatsapp_nao_entregou = False
    sem_whatsapp = {  # as pessoas cujo número de WhatsApp não tem WhatsApp
        int(p["pessoa_id"]) for p in portas
        if p["pessoa_id"] is not None and _numero_sem_whatsapp(p, mensagens.get(int(p["id"]), []))
    }
    segundo_numero: dict[int, int] = {}  # pessoa de sem_whatsapp -> a primeira porta de WhatsApp dela que o envio aceita
    for porta in portas:
        porta_id = int(porta["id"])
        enviadas = mensagens.get(porta_id, [])
        whatsapp_nao_entregou = whatsapp_nao_entregou or _whatsapp_nao_entregou(porta, enviadas)
        pessoa = int(porta["pessoa_id"]) if porta["pessoa_id"] is not None else None
        if porta["estado"] in envio.PORTA_MORTA or _saiu_do_cargo(porta, dia) or any(m["morta"] for m in enviadas):
            continue
        if any(m["estado"] in ("fila", "enviando", "falhou") for m in enviadas):
            if _whatsapp_barrado(porta, enviadas):
                continue  # decisão 6a: a primeira de WhatsApp barrada (conta ou 131049) não segura o órgão
            return Proxima("esperando", porta_id)  # na fila, saindo, ou falha passageira (nova tentativa ou BLOQUEIO)
        datas = [str(m["enviada_em"]) for m in enviadas if m["enviada_em"] is not None]
        datas += [str(porta["tentada_em"])] if porta["tentada_em"] is not None else []
        if datas:
            cobradas = sum(1 for m in enviadas if m["enviada_em"] is not None and str(m["passo"]).startswith("cobranca"))
            if dias_uteis_entre(max(datas), dia) < prazo or cobradas < cobrancas:
                return Proxima("esperando", porta_id)
            continue
        if porta["estado"] == "tentada":
            return Proxima("esperando", porta_id)  # tentada sem data: não abre outra no escuro
        quer_segundo = porta["canal"] == "whatsapp" and pessoa in sem_whatsapp and pessoa not in segundo_numero
        quer = livre is None or (livre_email is None and porta["canal"] == "email") or quer_segundo
        if quer and envio.recusa(con, porta_id) is None:
            livre = porta_id if livre is None else livre
            if porta["canal"] == "email" and livre_email is None:
                livre_email = porta_id
            if quer_segundo:
                segundo_numero[pessoa] = porta_id
    segundo = next(iter(segundo_numero.values()), None)
    if segundo is not None:
        return Proxima("abre", segundo)  # o número sem WhatsApp: o segundo número da pessoa vem antes do e-mail
    if whatsapp_nao_entregou and livre_email is not None:
        return Proxima("abre", livre_email)  # o canal seguinte ao WhatsApp barrado é sempre o e-mail
    return Proxima("abre", livre) if livre is not None else Proxima("acabou", None)


# 4. O job das 08:00

def corpo(cfg, con) -> int:
    return ordenar_pendentes(con)


def main(argv: list[str] | None = None) -> int:
    return base.executar(
        NOME, corpo, argv, descricao="o levantamento das 08:00: ordena as portas que a captura deixou sem ordem"
    )


if __name__ == "__main__":
    raise SystemExit(main())
