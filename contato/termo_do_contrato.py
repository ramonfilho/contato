"""O aditivo e a rescisão de contrato de qualquer fonte, num lugar só, e a ligação deles ao contrato (migração 0024).

Palavras do Ramon, 15/12/2026, "3.7.2- aprovado, pode construir.", sobre o texto: "O aditivo de qualquer fonte mora num
lugar só, também com a fonte na linha." No mesmo dia, sobre qual data vale entre vários aditivos, "4- Maior data.",
sobre a rescisão, "5- Entra." (o texto: "entrar, com o contrato rescindido valendo como encerrado na data da
rescisão"), e sobre a data digitada errada pelo órgão, "6- Pode manter a data absurda original do aditivo."

Entrada: os termos que o leitor de uma fonte entrega. Cada termo traz a fonte, o tipo (aditivo ou rescisão), a chave
dele nessa fonte, a chave do contrato nessa fonte (a chave_origem da publicacao) e, quando há, a data nova de fim (no
aditivo) ou a data da rescisão.
O que acontece:
1- gravar confere o pedido e grava ou troca cada termo na tabela termo_do_contrato, pela chave (fonte, tipo,
   chave_origem). O termo entra com ou sem o contrato dele na publicacao, e nenhum contrato é criado por causa dele.
2- Na mesma transação, ligar refaz, nos contratos desses termos que já estão na publicacao, as quatro colunas que saem
   dos termos: fim_da_vigencia_nos_aditivos, aditivos, rescindido e rescindido_em. A conta olha todos os termos do
   contrato naquela fonte, de qualquer ano. O leitor que grava um contrato na publicacao chama ligar para ele, e assim
   o termo que chegou antes do contrato é ligado quando o contrato chega.
3- A data que vale entre vários aditivos do mesmo contrato mora só em DATA_QUE_VALE_ENTRE_OS_ADITIVOS (a maior). Não há
   teto nem filtro de data: a data fica como veio no aditivo e é usada como está.
4- contar só lê: por fonte e por tipo, quantos termos acham o contrato na publicacao, quantos não acham e quantos
   trazem data. A leitura anda em fatias pela chave primária da tabela (contato/contagem_em_fatias.py), para a conta
   caber no tempo da função do banco com a tabela cheia.
5- que_mudaram também só lê: dos termos que o leitor montou, diz quais são novos ou diferentes dos da tabela, para a
   carga que confere a fonte todo dia gravar só esses.
Saída: de gravar, quantos termos foram gravados e quantos contratos foram ligados. De ligar, quantos contratos mudaram.
De contar, as contagens por fonte e tipo da fatia lida, com `proxima` dizendo onde o pedido seguinte continua. De
que_mudaram, a lista dos termos a gravar.

Este módulo não sabe o nome de fonte nenhuma. O contrato que nenhum termo cita fica como está, e por isso a conferência
de prorrogação do Portal (carga_mapa/prorrogacao.py), que escreve as mesmas colunas da publicacao sem passar por aqui,
continua valendo para a fonte dela.
"""
from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import contagem_em_fatias, db

TABELA = "termo_do_contrato"
ADITIVO = "aditivo"
RESCISAO = "rescisao"
TIPOS = (ADITIVO, RESCISAO)
MAXIMO_POR_PEDIDO = 500
CHAVE = ("fonte", "tipo", "chave_origem")  # a chave primária, por onde a contagem anda

CAMPOS_OBRIGATORIOS = ("fonte", "tipo", "chave_origem", "chave_origem_do_contrato")
CAMPOS_TEXTO = ("numero", "tipo_na_fonte", "alteracao_de_valor")
CAMPOS_VALOR = ("valor",)
CAMPOS_DATA = ("assinado_em", "novo_fim_da_vigencia", "rescindido_em")
CAMPOS_INTEIRO = ("ano_do_arquivo",)
CAMPOS = (*CAMPOS_OBRIGATORIOS, *CAMPOS_TEXTO, *CAMPOS_VALOR, *CAMPOS_DATA, *CAMPOS_INTEIRO)
CONTAGENS = ("termos", "com_contrato", "sem_contrato", "com_data", "sem_data", "com_data_nova_depois_da_data_pedida")

# A regra de qual data dos aditivos vale para o contrato mora só aqui (Ramon, 15/12/2026: "4- Maior data."): a maior
# data nova de fim entre os aditivos do contrato na fonte, de qualquer ano. O aditivo sem data nova entra na contagem e
# não muda a data. Não há teto de data (Ramon, 15/12/2026: "6- Pode manter a data absurda original do aditivo."). Para
# trocar a regra, troca-se só esta expressão e gravam-se os termos de novo, que refazem a coluna de cada contrato.
DATA_QUE_VALE_ENTRE_OS_ADITIVOS = "MAX(t.novo_fim_da_vigencia)"
# O contrato rescindido vale como encerrado na data da rescisão (Ramon, 15/12/2026: "5- Entra."). Quando a fonte
# entrega mais de uma rescisão do mesmo contrato, a publicacao guarda a primeira data, a do dia em que o contrato
# acabou. A frase dele não diz qual das datas vale nesse caso, e a escolha da primeira está no relatório como pergunta.
DATA_QUE_VALE_ENTRE_AS_RESCISOES = "MIN(t.rescindido_em)"

_COLUNAS = (*CAMPOS, "lido_em", "atualizado_em")
_GRAVAR = (
    f"INSERT INTO {TABELA} ({', '.join(_COLUNAS)}) VALUES ({', '.join(['%s'] * len(_COLUNAS))}) "
    "ON CONFLICT (fonte, tipo, chave_origem) DO UPDATE SET "
    + ", ".join(f"{campo} = EXCLUDED.{campo}" for campo in (*CAMPOS[3:], "atualizado_em"))
)
# Refaz as quatro colunas só nos contratos pedidos que têm pelo menos um termo na tabela, e só quando o valor muda. O
# contrato sem termo na tabela fica como está, porque nenhuma operação apaga termo.
_LIGAR = (
    "UPDATE publicacao p SET fim_da_vigencia_nos_aditivos = r.fim, aditivos = r.aditivos, rescindido = r.rescindido, "
    "rescindido_em = r.rescindido_em, atualizado_em = %(agora)s "
    f"FROM (SELECT t.chave_origem_do_contrato AS contrato, {DATA_QUE_VALE_ENTRE_OS_ADITIVOS} AS fim, "
    f"(COUNT(*) FILTER (WHERE t.tipo = '{ADITIVO}'))::integer AS aditivos, "
    f"(COUNT(*) FILTER (WHERE t.tipo = '{RESCISAO}') > 0)::integer AS rescindido, "
    f"{DATA_QUE_VALE_ENTRE_AS_RESCISOES} AS rescindido_em "
    f"FROM {TABELA} t WHERE t.fonte = %(fonte)s AND t.chave_origem_do_contrato = ANY(%(contratos)s) GROUP BY 1) r "
    "WHERE p.fonte = %(fonte)s AND p.chave_origem = r.contrato AND p.etapa = 'contrato' "
    "AND (p.fim_da_vigencia_nos_aditivos IS DISTINCT FROM r.fim OR p.aditivos IS DISTINCT FROM r.aditivos "
    "OR p.rescindido IS DISTINCT FROM r.rescindido OR p.rescindido_em IS DISTINCT FROM r.rescindido_em)"
)
_DOS_CONTRATOS = (f"SELECT {', '.join(CAMPOS)} FROM {TABELA} "
                  "WHERE fonte = %s AND chave_origem_do_contrato = ANY(%s)")
_SEM_CONTRATO_NO_PEDIDO = (
    "SELECT COUNT(*) AS total FROM unnest(%s::text[], %s::text[]) AS pedido (fonte, contrato) "
    "WHERE NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = pedido.fonte AND p.chave_origem = pedido.contrato)"
)
# Um lote da contagem: os termos depois da posição, na ordem da chave, cada um com o que a conta olha nele. O contrato
# de cada termo é procurado na publicacao pela chave primária dela.
_COLUNAS_DO_LOTE = "fonte, tipo, chave_origem, chave_origem_do_contrato, novo_fim_da_vigencia, rescindido_em"
_LOTE_DA_CONTAGEM = (
    "SELECT t.fonte, t.tipo, t.chave_origem, (p.chave_origem IS NOT NULL) AS com_contrato, "
    "(COALESCE(t.novo_fim_da_vigencia, t.rescindido_em) IS NOT NULL) AS com_data, "
    "COALESCE(t.novo_fim_da_vigencia > %(depois_de)s::text, FALSE) AS com_data_nova_depois_da_data_pedida "
    "FROM ({termos}) t LEFT JOIN publicacao p ON p.fonte = t.fonte AND p.chave_origem = t.chave_origem_do_contrato "
    "ORDER BY t.fonte, t.tipo, t.chave_origem"
)


class PedidoInvalido(ValueError):
    """O pedido de gravação ou de contagem veio fora da regra."""


def _data_iso(texto: Any) -> dt.date | None:
    if not isinstance(texto, str) or len(texto) != 10:
        return None
    try:
        return dt.date.fromisoformat(texto)
    except ValueError:
        return None


def _texto_cheio(valor: Any) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _conferir(numero: int, item: Any) -> dict:
    if not isinstance(item, Mapping):
        raise PedidoInvalido(f"termo {numero}: tem de ser um objeto")
    sobra = sorted(set(item) - set(CAMPOS))
    if sobra:
        raise PedidoInvalido(f"termo {numero}: campos desconhecidos {sobra}")
    for campo in ("fonte", "chave_origem", "chave_origem_do_contrato"):
        if not _texto_cheio(item.get(campo)):
            raise PedidoInvalido(f"termo {numero}: {campo} tem de ser texto")
    if item.get("tipo") not in TIPOS:
        raise PedidoInvalido(f"termo {numero}: tipo tem de ser um de {list(TIPOS)}")
    for campo in CAMPOS_TEXTO:
        valor = item.get(campo)
        if valor is not None and not isinstance(valor, str):
            raise PedidoInvalido(f"termo {numero}: {campo} tem de ser texto ou nulo")
    for campo in CAMPOS_VALOR:
        valor = item.get(campo)
        if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor < 0):
            raise PedidoInvalido(f"termo {numero}: {campo} tem de ser numero sem sinal ou nulo")
    for campo in CAMPOS_DATA:
        valor = item.get(campo)
        if valor is not None and _data_iso(valor) is None:
            raise PedidoInvalido(f"termo {numero}: {campo} tem de ser uma data AAAA-MM-DD ou nulo")
    ano = item.get("ano_do_arquivo")
    if ano is not None and (isinstance(ano, bool) or not isinstance(ano, int) or not 2000 <= ano <= 2100):
        raise PedidoInvalido(f"termo {numero}: ano_do_arquivo tem de ser um ano entre 2000 e 2100, ou nulo")
    if item["tipo"] != ADITIVO and item.get("novo_fim_da_vigencia") is not None:
        raise PedidoInvalido(f"termo {numero}: novo_fim_da_vigencia so vem no aditivo")
    if item["tipo"] != RESCISAO and item.get("rescindido_em") is not None:
        raise PedidoInvalido(f"termo {numero}: rescindido_em so vem na rescisao")
    return {campo: item.get(campo) for campo in CAMPOS}


def conferir(termos: Any) -> list[dict]:
    """A lista conferida, ou PedidoInvalido com o número do primeiro termo fora da regra. O termo repetido no pedido
    (a mesma fonte, o mesmo tipo e a mesma chave) fica com a última ocorrência."""
    if not isinstance(termos, Sequence) or isinstance(termos, (str, bytes)):
        raise PedidoInvalido("termos tem de ser uma lista")
    if len(termos) > MAXIMO_POR_PEDIDO:
        raise PedidoInvalido(f"no maximo {MAXIMO_POR_PEDIDO} itens em termos por pedido, e vieram {len(termos)}")
    linhas: dict[tuple[str, str, str], dict] = {}
    for numero, item in enumerate(termos, start=1):
        linha = _conferir(numero, item)
        linhas[(linha["fonte"], linha["tipo"], linha["chave_origem"])] = linha
    return list(linhas.values())


def que_mudaram(con: db.Conexao, fonte: str, termos: Sequence[Mapping]) -> list[Mapping]:
    """Dos termos de uma fonte, os que ainda não estão na tabela ou que estão diferentes nela, na ordem em que vieram. Os
    da tabela são procurados pelo contrato, e por isso o termo que trocou de contrato também sai aqui."""
    contratos = sorted({termo["chave_origem_do_contrato"] for termo in termos})
    if not contratos:
        return []
    na_tabela = {(linha["tipo"], linha["chave_origem"]): linha
                 for linha in con.execute(_DOS_CONTRATOS, (fonte, contratos)).fetchall()}
    saida = []
    for numero, termo in enumerate(termos, start=1):
        novo = _conferir(numero, termo)
        gravado = na_tabela.get((novo["tipo"], novo["chave_origem"]))
        if gravado is None or any(novo[campo] != gravado[campo] for campo in CAMPOS):
            saida.append(termo)
    return saida


def ligar(cursor: Any, fonte: str, contratos: Sequence[str], agora: str) -> int:
    """A peça única da ligação: refaz, nos contratos pedidos da fonte que estão na publicacao, as quatro colunas que
    saem dos termos (o fim pelos aditivos, a contagem de aditivos, se foi rescindido e a data da rescisão), com os
    termos de todos os anos. Roda dentro da transação de quem chama e devolve quantos contratos mudaram."""
    chaves = sorted(set(contratos))
    if not chaves:
        return 0
    cursor.execute(_LIGAR, {"fonte": fonte, "contratos": chaves, "agora": agora})
    return cursor.rowcount


def gravar(con: db.Conexao, termos: Any) -> dict:
    """Grava ou troca os termos numa transação e, na mesma transação, liga cada um ao contrato dele que já está na
    publicacao. O termo sem contrato na base fica gravado. Devolve {"gravados": n, "aditivos": a, "rescisoes": r,
    "com_data": d, "sem_contrato_na_hora": s, "contratos_ligados": c}. sem_contrato_na_hora conta os termos do pedido
    cujo contrato não estava na publicacao na hora da gravação, e a contagem que vale depois da carga inteira é a de
    contar."""
    linhas = conferir(termos)
    if not linhas:
        return {"gravados": 0, "aditivos": 0, "rescisoes": 0, "com_data": 0, "sem_contrato_na_hora": 0,
                "contratos_ligados": 0}
    agora = db.agora_iso()
    por_fonte: dict[str, list[str]] = {}
    for linha in linhas:
        por_fonte.setdefault(linha["fonte"], []).append(linha["chave_origem_do_contrato"])
    ligados = 0
    with db.escrever(con), con.cursor() as cursor:
        cursor.executemany(_GRAVAR, [(*(linha[campo] for campo in CAMPOS), agora, agora) for linha in linhas])
        for fonte, contratos in sorted(por_fonte.items()):
            ligados += ligar(cursor, fonte, contratos, agora)
        sem_contrato = int(con.execute(_SEM_CONTRATO_NO_PEDIDO, (
            [linha["fonte"] for linha in linhas], [linha["chave_origem_do_contrato"] for linha in linhas],
        )).fetchone()["total"])
    return {"gravados": len(linhas),
            "aditivos": sum(1 for linha in linhas if linha["tipo"] == ADITIVO),
            "rescisoes": sum(1 for linha in linhas if linha["tipo"] == RESCISAO),
            "com_data": sum(1 for linha in linhas if linha["novo_fim_da_vigencia"] or linha["rescindido_em"]),
            "sem_contrato_na_hora": sem_contrato, "contratos_ligados": ligados}


def contar(con: db.Conexao, fonte: Any = None, data_nova_depois_de: Any = None, depois_de: Any = None,
           limite: Any = None, a_cada_lote: Callable[[contagem_em_fatias.Fatia, tuple | None, tuple], None] | None = None,
           relogio: Callable[[], float] = time.monotonic) -> dict:
    """Uma fatia da contagem. Só lê: por fonte e por tipo, quantos termos a fatia tem, quantos acham o contrato na
    publicacao, quantos não acham, quantos trazem data (a data nova de fim no aditivo, a data da rescisão na rescisão)
    e, quando data_nova_depois_de vem, quantos aditivos trazem data nova depois dela (a contagem das datas digitadas
    erradas, que o código não corta). Com fonte, conta só a dela.

    A leitura anda pela chave primária, em lotes de `limite` termos, a partir de depois_de (o objeto que o pedido
    anterior devolveu em `proxima`), e para de abrir lote quando o tempo do pedido passa. `proxima` volta nula quando a
    tabela chegou ao fim, e quem pede soma as fatias (contagem_em_fatias.somar_as_fatias). O leitor que tem uma conta
    própria sobre os mesmos termos passa a_cada_lote, que recebe a fatia e a posição de antes e de depois do lote."""
    if fonte is not None and not _texto_cheio(fonte):
        raise PedidoInvalido("fonte tem de ser texto, ou nulo")
    if data_nova_depois_de is not None and _data_iso(data_nova_depois_de) is None:
        raise PedidoInvalido("data_nova_depois_de tem de ser uma data AAAA-MM-DD, ou nulo")
    try:
        posicao = contagem_em_fatias.posicao_do_pedido(depois_de, CHAVE)
        fatia = contagem_em_fatias.Fatia(con, limite, relogio)
    except contagem_em_fatias.PedidoInvalido as erro:
        raise PedidoInvalido(str(erro)) from erro
    contagem: dict[tuple[str, str], dict] = {}

    def conta(linhas: list, antes: tuple | None, depois: tuple) -> None:
        for linha in linhas:
            item = contagem.setdefault((linha["fonte"], linha["tipo"]), dict.fromkeys(CONTAGENS, 0))
            item["termos"] += 1
            item["com_contrato" if linha["com_contrato"] else "sem_contrato"] += 1
            item["com_data" if linha["com_data"] else "sem_data"] += 1
            item["com_data_nova_depois_da_data_pedida"] += 1 if linha["com_data_nova_depois_da_data_pedida"] else 0
        if a_cada_lote is not None:
            a_cada_lote(fatia, antes, depois)

    termos = contagem_em_fatias.consulta_do_lote(_COLUNAS_DO_LOTE, TABELA, CHAVE, fonte is not None)
    posicao, fim = fatia.andar(lambda tem_posicao: _LOTE_DA_CONTAGEM.format(termos=termos(tem_posicao)),
                               {"fonte": fonte, "depois_de": data_nova_depois_de}, CHAVE, posicao, conta)
    return {"termos_por_fonte_e_tipo": [{"fonte": quem[0], "tipo": quem[1], **contagem[quem]} for quem in sorted(contagem)],
            "data_nova_depois_de": data_nova_depois_de,
            "proxima": None if fim else dict(zip(CHAVE, posicao or ()))}
