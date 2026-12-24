"""O aditivo, a rescisão e a apostila de contrato de qualquer fonte, num lugar só, e a ligação ao contrato (migração 0024).

Palavras do Ramon, 15/12/2026, "3.7.2- aprovado, pode construir.", sobre o texto: "O aditivo de qualquer fonte mora num
lugar só, também com a fonte na linha." No mesmo dia, sobre qual data vale entre vários aditivos, "4- Maior data.",
sobre a rescisão, "5- Entra." (o texto: "entrar, com o contrato rescindido valendo como encerrado na data da
rescisão"), e sobre a data digitada errada pelo órgão, "6- Pode manter a data absurda original do aditivo."

Entrada: os termos que o leitor de uma fonte entrega. Cada termo traz a fonte, o tipo (aditivo, rescisão ou
apostila), a chave dele nessa fonte, a chave do contrato nessa fonte (a chave_origem da publicacao) e, quando há, a
data nova de fim (no aditivo), a data da rescisão ou a data do registro (na apostila).
O que acontece:
1- gravar confere o pedido e grava ou troca cada termo na tabela termo_do_contrato, pela chave (fonte, tipo,
   chave_origem). O termo entra com ou sem o contrato dele na publicacao. Gravar termo não cria contrato: quem cria é o
   item 5.
2- Na mesma transação, ligar refaz, nos contratos desses termos que já estão na publicacao, as quatro colunas que saem
   dos termos: fim_da_vigencia_nos_aditivos, aditivos, rescindido e rescindido_em. A conta olha todos os termos do
   contrato naquela fonte, de qualquer ano. O leitor que grava um contrato na publicacao chama ligar para ele, e assim
   o termo que chegou antes do contrato é ligado quando o contrato chega.
3- A data que vale entre vários aditivos do mesmo contrato mora só em DATA_QUE_VALE_ENTRE_OS_ADITIVOS (a maior). Não há
   teto nem filtro de data: a data fica como veio no aditivo e é usada como está.
   A apostila (migração 0033, 23/12/2026) é o registro simples do reajuste previsto no contrato e do empenho. Ela fica
   guardada com a data, o tipo nas palavras da fonte, o valor e a descrição, e nunca escreve na publicacao: não muda o
   fim da vigência, a contagem de aditivos nem a rescisão, nem no contrato que só tem apostila
   (TIPOS_QUE_MUDAM_O_CONTRATO).
4- contar só lê: por fonte e por tipo, quantos termos acham o contrato na publicacao, quantos não acham e quantos
   trazem data. A leitura anda em fatias pela chave primária da tabela (contato/contagem_em_fatias.py), para a conta
   caber no tempo da função do banco com a tabela cheia.
5- gravar_contratos_sem_o_original faz o aditivo sem contrato contar como contrato ativo (16/12/2026). Palavras do
   Ramon, 16/12/2026: "Então precisa contar. Precisamos ter aditivos contando como contratos ativos." De 12/12/2026:
   "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por fonte." De 15/12/2026: "contrato
   único é contado uma vez só, independente da fonte."
   a) O leitor da fonte entrega o contrato que ela só cita em aditivo, com o que o aditivo diz dele: a chave, a cidade,
      o órgão, o dia da assinatura e o texto dos aditivos. Este módulo não procura o contrato em arquivo nenhum.
   b) Quem diz se ele conta são os termos dele que já estão na tabela: a maior data nova de fim tem de ser de hoje em
      diante, e a rescisão encerra. O contrato que já tem o original na publicacao nunca é tocado.
   c) O que conta vira uma linha da publicacao, uma por contrato, com a mesma chave que o original teria e com
      SEM_O_ORIGINAL na coluna tipo, que é a anotação de que o contrato original não veio. A data de fim fica em
      fim_da_vigencia_nos_aditivos, escrita por ligar, e a vigencia_fim fica vazia, porque ninguém a leu.
   d) O texto vai no objeto e passa pela mesma busca por palavras de toda publicação (contato/publicacao.py), e o que a
      busca acha entra na mesma fila da leitura pelo modelo. Sem texto o objeto fica vazio, a busca não acha nada, e o
      órgão continua na lista alvo com todos os produtos.
   e) O original que chega com a mesma chave troca a linha inteira, inclusive a coluna tipo. Quando a fonte passa a
      entregar o aditivo com a chave de outro contrato (o original chegou com outra chave), gravar liga o termo ao
      contrato novo e encerra a linha que ficou sem termo nenhum (cancelada = 1). Nenhuma linha é apagada, e a situação
      do órgão (contato/situacao.py) deixa a linha encerrada fora da conta.
6- que_mudaram também só lê: dos termos que o leitor montou, diz quais são novos ou diferentes dos da tabela, para a
   carga que confere a fonte todo dia gravar só esses. gravar com so_o_que_mudou faz essa conta antes de gravar.
Saída: de gravar, quantos termos foram gravados e quantos contratos foram ligados. De ligar, quantos contratos mudaram.
De contar, as contagens por fonte e tipo da fatia lida, com `proxima` dizendo onde o pedido seguinte continua. De
gravar_contratos_sem_o_original, quantos contratos entraram, quantos ficaram de fora por cada motivo e quantos a busca
por palavras achou. De que_mudaram, a lista dos termos a gravar.

Este módulo não sabe o nome de fonte nenhuma. O contrato que nenhum termo cita fica como está, e por isso a conferência
de prorrogação do Portal (carga_mapa/prorrogacao.py), que escreve as mesmas colunas da publicacao sem passar por aqui,
continua valendo para a fonte dela.
"""
from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from contato import contagem_em_fatias, db, publicacao

TABELA = "termo_do_contrato"
ADITIVO = "aditivo"
RESCISAO = "rescisao"
APOSTILA = "apostila"
TIPOS = (ADITIVO, RESCISAO, APOSTILA)
# Só estes escrevem no contrato. A apostila não muda o fim, a contagem de aditivos nem a rescisão, e o contrato que só
# tem apostila é, para a ligação, um contrato sem termo.
TIPOS_QUE_MUDAM_O_CONTRATO = (ADITIVO, RESCISAO)
_QUE_MUDAM_O_CONTRATO = "t.tipo IN (" + ", ".join(f"'{tipo}'" for tipo in TIPOS_QUE_MUDAM_O_CONTRATO) + ")"
MAXIMO_POR_PEDIDO = 500
CHAVE = ("fonte", "tipo", "chave_origem")  # a chave primária, por onde a contagem anda

CAMPOS_OBRIGATORIOS = ("fonte", "tipo", "chave_origem", "chave_origem_do_contrato")
CAMPOS_TEXTO = ("numero", "tipo_na_fonte", "alteracao_de_valor", "descricao")
CAMPOS_VALOR = ("valor",)
CAMPOS_DATA = ("assinado_em", "novo_fim_da_vigencia", "rescindido_em")
CAMPOS_INTEIRO = ("ano_do_arquivo",)
CAMPOS = (*CAMPOS_OBRIGATORIOS, *CAMPOS_TEXTO, *CAMPOS_VALOR, *CAMPOS_DATA, *CAMPOS_INTEIRO)
CONTAGENS = ("termos", "com_contrato", "sem_contrato", "com_data", "sem_data", "com_data_nova_depois_da_data_pedida")

# A anotação de que o contrato original não veio, na coluna tipo da publicacao, onde a fonte escreve o tipo do
# instrumento. O original que chega com a mesma chave troca o valor pelo dele.
SEM_O_ORIGINAL = "aditivo sem o contrato original"
# O que o leitor de uma fonte entrega de cada contrato que ela só cita em aditivo: os campos da publicação, menos os
# três que este módulo escreve, e o tipo do órgão, que só serve para achar o CNPJ dele no mapa.
CAMPOS_DO_CONTRATO = (*(campo for campo in publicacao.CAMPOS if campo not in ("etapa", "tipo", "cancelada")),
                      "tipo_do_orgao")
# O mapa de órgãos tem uma prefeitura e uma Câmara por cidade. Nos outros tipos a cidade e o tipo não dizem qual é o
# órgão, e o contrato fica sem CNPJ, como o contrato original do mesmo órgão.
TIPOS_COM_UM_ORGAO_POR_CIDADE = ("prefeitura", "camara")
# Por que um contrato pedido não vira linha, com o nome que a resposta usa.
SEM_TERMO = "sem_termo"
JA_TINHA_O_ORIGINAL = "ja_tinham_o_original"
SEM_DATA_DE_HOJE_EM_DIANTE = "sem_data_de_hoje_em_diante"
ENCERRADO_PELA_RESCISAO = "encerrados_pela_rescisao"
MOTIVOS = (SEM_TERMO, JA_TINHA_O_ORIGINAL, SEM_DATA_DE_HOJE_EM_DIANTE, ENCERRADO_PELA_RESCISAO)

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
# O que os termos de cada contrato pedido dizem dele, com os termos de todos os anos. É a mesma conta para ligar o termo
# ao contrato e para decidir se o contrato que só veio em aditivo está ativo.
_O_QUE_OS_TERMOS_DIZEM = (
    f"SELECT t.chave_origem_do_contrato AS contrato, {DATA_QUE_VALE_ENTRE_OS_ADITIVOS} AS fim, "
    f"(COUNT(*) FILTER (WHERE t.tipo = '{ADITIVO}'))::integer AS aditivos, "
    f"(COUNT(*) FILTER (WHERE t.tipo = '{RESCISAO}') > 0)::integer AS rescindido, "
    f"{DATA_QUE_VALE_ENTRE_AS_RESCISOES} AS rescindido_em "
    f"FROM {TABELA} t WHERE t.fonte = %(fonte)s AND t.chave_origem_do_contrato = ANY(%(contratos)s) "
    f"AND {_QUE_MUDAM_O_CONTRATO} GROUP BY 1"
)
# Refaz as quatro colunas só nos contratos pedidos que têm pelo menos um aditivo ou uma rescisão na tabela, e só quando o
# valor muda. O contrato sem nenhum dos dois na tabela fica como está, porque nenhuma operação apaga termo.
_LIGAR = (
    "UPDATE publicacao p SET fim_da_vigencia_nos_aditivos = r.fim, aditivos = r.aditivos, rescindido = r.rescindido, "
    "rescindido_em = r.rescindido_em, atualizado_em = %(agora)s "
    f"FROM ({_O_QUE_OS_TERMOS_DIZEM}) r "
    "WHERE p.fonte = %(fonte)s AND p.chave_origem = r.contrato AND p.etapa = 'contrato' "
    "AND (p.fim_da_vigencia_nos_aditivos IS DISTINCT FROM r.fim OR p.aditivos IS DISTINCT FROM r.aditivos "
    "OR p.rescindido IS DISTINCT FROM r.rescindido OR p.rescindido_em IS DISTINCT FROM r.rescindido_em)"
)
_DOS_CONTRATOS = (f"SELECT {', '.join(CAMPOS)} FROM {TABELA} "
                  "WHERE fonte = %s AND chave_origem_do_contrato = ANY(%s)")
# Os contratos que os termos do pedido deixam: o termo já estava na tabela com um contrato e vem agora com outro. A
# leitura roda antes da gravação, que troca o valor antigo.
_CONTRATOS_QUE_OS_TERMOS_DEIXAM = (
    "SELECT DISTINCT t.fonte, t.chave_origem_do_contrato AS contrato "
    "FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[]) AS pedido (fonte, tipo, chave_origem, contrato) "
    f"JOIN {TABELA} t ON t.fonte = pedido.fonte AND t.tipo = pedido.tipo AND t.chave_origem = pedido.chave_origem "
    "WHERE t.chave_origem_do_contrato <> pedido.contrato"
)
# Encerra a linha que só existia por causa do aditivo e ficou sem termo nenhum, porque os termos dela passaram para o
# contrato original, que chegou com outra chave. Só a linha com SEM_O_ORIGINAL é tocada, e nenhuma é apagada.
_ENCERRAR_A_LINHA_SEM_TERMO = (
    "UPDATE publicacao p SET cancelada = 1, fim_da_vigencia_nos_aditivos = NULL, aditivos = 0, rescindido = 0, "
    "rescindido_em = NULL, atualizado_em = %(agora)s "
    "WHERE p.fonte = %(fonte)s AND p.chave_origem = ANY(%(contratos)s) AND p.etapa = 'contrato' "
    f"AND p.tipo = '{SEM_O_ORIGINAL}' AND p.cancelada = 0 "
    f"AND NOT EXISTS (SELECT 1 FROM {TABELA} t WHERE t.fonte = p.fonte AND t.chave_origem_do_contrato = p.chave_origem "
    f"AND {_QUE_MUDAM_O_CONTRATO})"
)
# O que decide se o contrato pedido conta: o que os termos dizem dele e se a publicacao já tem a linha dele.
_ESTADO_DO_CONTRATO = (
    "SELECT r.contrato, r.fim, r.rescindido, r.rescindido_em, (p.chave_origem IS NOT NULL) AS na_tabela, "
    f"p.tipo AS tipo_na_tabela FROM ({_O_QUE_OS_TERMOS_DIZEM}) r "
    "LEFT JOIN publicacao p ON p.fonte = %(fonte)s AND p.chave_origem = r.contrato"
)
_CNPJ_PELA_CIDADE_E_PELO_TIPO = (
    "SELECT o.ibge, o.tipo, MIN(o.cnpj) AS cnpj FROM orgao o WHERE o.ibge = ANY(%s) AND o.tipo = ANY(%s) "
    "GROUP BY o.ibge, o.tipo HAVING COUNT(*) = 1"
)
_CIDADES = "SELECT m.ibge, m.uf, m.nome FROM municipio m WHERE m.ibge = ANY(%s)"
# A linha que só existe por causa do aditivo não é o contrato, e o termo dela continua contado como termo sem contrato.
_SEM_CONTRATO_NO_PEDIDO = (
    "SELECT COUNT(*) AS total FROM unnest(%s::text[], %s::text[]) AS pedido (fonte, contrato) "
    "WHERE NOT EXISTS (SELECT 1 FROM publicacao p WHERE p.fonte = pedido.fonte AND p.chave_origem = pedido.contrato "
    f"AND p.tipo IS DISTINCT FROM '{SEM_O_ORIGINAL}')"
)
# Um lote da contagem: os termos depois da posição, na ordem da chave, cada um com o que a conta olha nele. O contrato
# de cada termo é procurado na publicacao pela chave primária dela. As linhas que só existem por causa do aditivo são
# poucas e saem à parte, pelo índice da etapa e do tipo, para o lote não abrir a linha da publicacao de cada termo.
_COLUNAS_DO_LOTE = "fonte, tipo, chave_origem, chave_origem_do_contrato, novo_fim_da_vigencia, rescindido_em, assinado_em"
_LOTE_DA_CONTAGEM = (
    "WITH so_de_aditivo AS MATERIALIZED (SELECT fonte, chave_origem FROM publicacao "
    f"WHERE etapa = 'contrato' AND tipo = '{SEM_O_ORIGINAL}') "
    "SELECT t.fonte, t.tipo, t.chave_origem, (p.chave_origem IS NOT NULL AND s.chave_origem IS NULL) AS com_contrato, "
    f"(CASE WHEN t.tipo = '{APOSTILA}' THEN t.assinado_em ELSE COALESCE(t.novo_fim_da_vigencia, t.rescindido_em) END "
    "IS NOT NULL) AS com_data, "
    "COALESCE(t.novo_fim_da_vigencia > %(depois_de)s::text, FALSE) AS com_data_nova_depois_da_data_pedida "
    "FROM ({termos}) t LEFT JOIN publicacao p ON p.fonte = t.fonte AND p.chave_origem = t.chave_origem_do_contrato "
    "LEFT JOIN so_de_aditivo s ON s.fonte = t.fonte AND s.chave_origem = t.chave_origem_do_contrato "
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


def _tem_data(linha: Mapping) -> bool:
    """A data que diz o que o termo fez: a nova de fim no aditivo, a da rescisão, e a do registro na apostila."""
    return bool(linha["assinado_em"] if linha["tipo"] == APOSTILA else linha["novo_fim_da_vigencia"] or linha["rescindido_em"])


def gravar(con: db.Conexao, termos: Any, so_o_que_mudou: bool = False) -> dict:
    """Grava ou troca os termos numa transação e, na mesma transação, liga cada um ao contrato dele que já está na
    publicacao. O termo sem contrato na base fica gravado. Com so_o_que_mudou, o termo que já está igual na tabela não é
    gravado de novo. Devolve {"gravados": n, "iguais": i, "aditivos": a, "rescisoes": r, "apostilas": p, "com_data": d,
    "sem_contrato_na_hora": s, "contratos_ligados": c, "linhas_de_aditivo_encerradas": e}. iguais só conta com
    so_o_que_mudou. A apostila é gravada e não toca em contrato nenhum.
    sem_contrato_na_hora conta os termos do pedido cujo contrato não estava na publicacao na hora da gravação, e a
    contagem que vale depois da carga inteira é a de contar. O termo que muda de contrato refaz os dois contratos, e
    linhas_de_aditivo_encerradas conta as linhas que só existiam por causa dele e ficaram sem termo."""
    linhas = conferir(termos)
    pedidas = len(linhas)
    if so_o_que_mudou:
        linhas = [linha for fonte in sorted({linha["fonte"] for linha in linhas})
                  for linha in que_mudaram(con, fonte, [outra for outra in linhas if outra["fonte"] == fonte])]
    iguais = pedidas - len(linhas)
    if not linhas:
        return {"gravados": 0, "iguais": iguais, "aditivos": 0, "rescisoes": 0, "apostilas": 0, "com_data": 0,
                "sem_contrato_na_hora": 0, "contratos_ligados": 0, "linhas_de_aditivo_encerradas": 0}
    agora = db.agora_iso()
    que_mudam = [linha for linha in linhas if linha["tipo"] in TIPOS_QUE_MUDAM_O_CONTRATO]
    por_fonte: dict[str, list[str]] = {}
    for linha in que_mudam:
        por_fonte.setdefault(linha["fonte"], []).append(linha["chave_origem_do_contrato"])
    ligados = encerradas = 0
    with db.escrever(con), con.cursor() as cursor:
        deixados: dict[str, list[str]] = {}
        for linha in con.execute(_CONTRATOS_QUE_OS_TERMOS_DEIXAM, tuple(
                [linha[campo] for linha in que_mudam] for campo in CAMPOS_OBRIGATORIOS)).fetchall():
            deixados.setdefault(linha["fonte"], []).append(linha["contrato"])
        cursor.executemany(_GRAVAR, [(*(linha[campo] for campo in CAMPOS), agora, agora) for linha in linhas])
        for fonte, contratos in sorted(por_fonte.items()):
            ligados += ligar(cursor, fonte, [*contratos, *deixados.get(fonte, [])], agora)
        for fonte, contratos in sorted(deixados.items()):
            cursor.execute(_ENCERRAR_A_LINHA_SEM_TERMO, {"fonte": fonte, "contratos": contratos, "agora": agora})
            encerradas += cursor.rowcount
        sem_contrato = int(con.execute(_SEM_CONTRATO_NO_PEDIDO, (
            [linha["fonte"] for linha in linhas], [linha["chave_origem_do_contrato"] for linha in linhas],
        )).fetchone()["total"])
    return {"gravados": len(linhas), "iguais": iguais,
            "aditivos": sum(1 for linha in linhas if linha["tipo"] == ADITIVO),
            "rescisoes": sum(1 for linha in linhas if linha["tipo"] == RESCISAO),
            "apostilas": sum(1 for linha in linhas if linha["tipo"] == APOSTILA),
            "com_data": sum(1 for linha in linhas if _tem_data(linha)),
            "sem_contrato_na_hora": sem_contrato, "contratos_ligados": ligados,
            "linhas_de_aditivo_encerradas": encerradas}


def _conferir_contratos(contratos: Any) -> dict[tuple[str, str], tuple[dict, str | None]]:
    """Os contratos pedidos, conferidos, pela fonte e pela chave: a linha com os campos da publicação e o tipo do
    órgão. O contrato repetido no pedido fica com a última ocorrência."""
    if not isinstance(contratos, Sequence) or isinstance(contratos, (str, bytes)):
        raise PedidoInvalido("contratos tem de ser uma lista")
    if len(contratos) > MAXIMO_POR_PEDIDO:
        raise PedidoInvalido(f"no maximo {MAXIMO_POR_PEDIDO} itens em contratos por pedido, e vieram {len(contratos)}")
    tipos, linhas = [], []
    for numero, item in enumerate(contratos, start=1):
        if not isinstance(item, Mapping):
            raise PedidoInvalido(f"contrato {numero}: tem de ser um objeto")
        sobra = sorted(set(item) - set(CAMPOS_DO_CONTRATO))
        if sobra:
            raise PedidoInvalido(f"contrato {numero}: campos desconhecidos {sobra}")
        tipo = item.get("tipo_do_orgao")
        if tipo is not None and not isinstance(tipo, str):
            raise PedidoInvalido(f"contrato {numero}: tipo_do_orgao tem de ser texto ou nulo")
        tipos.append(tipo)
        linhas.append({**{campo: valor for campo, valor in item.items() if campo != "tipo_do_orgao"},
                       "etapa": "contrato", "tipo": SEM_O_ORIGINAL})
    try:
        linhas = publicacao.conferir(linhas)
    except publicacao.PedidoInvalido as erro:
        raise PedidoInvalido(str(erro)) from erro
    return {(linha["fonte"], linha["chave_origem"]): (linha, tipo) for linha, tipo in zip(linhas, tipos)}


def _por_que_nao_conta(estado: Any, hoje: str) -> str | None:
    """O motivo que deixa o contrato pedido de fora, ou None quando ele conta como contrato ativo."""
    if estado is None:
        return SEM_TERMO
    if estado["na_tabela"] and estado["tipo_na_tabela"] != SEM_O_ORIGINAL:
        return JA_TINHA_O_ORIGINAL
    if estado["fim"] is None or estado["fim"] < hoje:
        return SEM_DATA_DE_HOJE_EM_DIANTE
    # A rescisão com data de hoje em diante ainda não encerrou o contrato, como na situação do órgão.
    if estado["rescindido"] and (estado["rescindido_em"] is None or estado["rescindido_em"] < hoje):
        return ENCERRADO_PELA_RESCISAO
    return None


def _completar(con: db.Conexao, contratos: Sequence[tuple[dict, str | None]]) -> list[dict]:
    """As linhas com o que a fonte não trouxe e o banco sabe: o CNPJ da prefeitura e da Câmara, pelo mapa de órgãos,
    e o nome e a UF da cidade, pela tabela municipio. O que a fonte trouxe fica como veio."""
    cidades = sorted({linha["ibge"] for linha, _ in contratos if linha["ibge"]})
    cnpjs = {(achado["ibge"], achado["tipo"]): achado["cnpj"] for achado in con.execute(
        _CNPJ_PELA_CIDADE_E_PELO_TIPO, (cidades, list(TIPOS_COM_UM_ORGAO_POR_CIDADE))).fetchall()}
    nomes = {achado["ibge"]: achado for achado in con.execute(_CIDADES, (cidades,)).fetchall()}
    prontas = []
    for linha, tipo in contratos:
        cidade = nomes.get(linha["ibge"])
        prontas.append({**linha, "objeto": (linha["objeto"] or "").strip() or None,
                        "cnpj_orgao": linha["cnpj_orgao"] or cnpjs.get((linha["ibge"], tipo)),
                        "uf": linha["uf"] or (cidade["uf"] if cidade else None),
                        "municipio": linha["municipio"] or (cidade["nome"] if cidade else None)})
    return prontas


def gravar_contratos_sem_o_original(con: db.Conexao, contratos: Any, hoje: dt.date | None = None) -> dict:
    """Faz contar como contrato ativo o contrato que a fonte só cita em aditivo (item 5 do cabeçalho).

    Entrada: até MAXIMO_POR_PEDIDO contratos, cada um com os campos de CAMPOS_DO_CONTRATO que o aditivo traz (a fonte e a
    chave são obrigatórias). Os termos deles já têm de estar na tabela, porque são eles que dizem a data de fim e a
    rescisão.
    O que acontece, numa transação: o contrato com a maior data nova de hoje em diante, sem rescisão que já valeu e sem
    o original na publicacao ganha uma linha lá, ou troca a que já tinha vindo do aditivo. A gravação é a de toda
    publicação, com a mesma busca por palavras no texto, e a data de fim vem de ligar.
    Saída: {"recebidos": n, "gravados": g, "com_texto": t, "com_cnpj_do_orgao": c, um número para cada motivo de
    MOTIVOS, "achados_da_busca": a, "erro_da_busca": nulo ou o texto do erro}. A linha que já tinha vindo do aditivo e
    deixou de contar não é apagada nem trocada: a data de fim dela passou, ou a rescisão está nela."""
    pedidos = _conferir_contratos(contratos)
    resultado = {"recebidos": len(pedidos), "gravados": 0, "com_texto": 0, "com_cnpj_do_orgao": 0,
                 **dict.fromkeys(MOTIVOS, 0), "achados_da_busca": 0, "erro_da_busca": None}
    if not pedidos:
        return resultado
    hoje_iso, agora = (hoje or dt.datetime.now(db.FUSO).date()).isoformat(), db.agora_iso()
    por_fonte: dict[str, list[str]] = {}
    for fonte, chave in pedidos:
        por_fonte.setdefault(fonte, []).append(chave)
    with db.escrever(con), con.cursor() as cursor:
        contam = []
        for fonte, chaves in sorted(por_fonte.items()):
            estados = {estado["contrato"]: estado for estado in con.execute(
                _ESTADO_DO_CONTRATO, {"fonte": fonte, "contratos": chaves}).fetchall()}
            for chave in chaves:
                motivo = _por_que_nao_conta(estados.get(chave), hoje_iso)
                if motivo is None:
                    contam.append(pedidos[(fonte, chave)])
                else:
                    resultado[motivo] += 1
        linhas = _completar(con, contam)
        da_busca = publicacao.gravar_com_marca(con, linhas)
        for fonte in por_fonte:
            ligar(cursor, fonte, [linha["chave_origem"] for linha in linhas if linha["fonte"] == fonte], agora)
    return {**resultado, "gravados": len(linhas), "com_texto": sum(1 for linha in linhas if linha["objeto"]),
            "com_cnpj_do_orgao": sum(1 for linha in linhas if linha["cnpj_orgao"]),
            "achados_da_busca": da_busca["marcas"], "erro_da_busca": da_busca["erro_marca"]}


def contar(con: db.Conexao, fonte: Any = None, data_nova_depois_de: Any = None, depois_de: Any = None,
           limite: Any = None, a_cada_lote: Callable[[contagem_em_fatias.Fatia, tuple | None, tuple], None] | None = None,
           relogio: Callable[[], float] = time.monotonic) -> dict:
    """Uma fatia da contagem. Só lê: por fonte e por tipo, quantos termos a fatia tem, quantos acham o contrato na
    publicacao, quantos não acham, quantos trazem data (a data nova de fim no aditivo, a da rescisão na rescisão, a do
    registro na apostila) e, quando data_nova_depois_de vem, quantos aditivos trazem data nova depois dela (a contagem das datas digitadas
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
