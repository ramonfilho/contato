"""A marca de produto: qual publicação cita qual produto do catálogo (migração 0008, 08/12/2026).

Entrada: o objeto de cada publicação (compra, contrato ou ata) que o contato.publicacao.gravar acabou de gravar, e os
termos de busca de cada produto, que são dado do catálogo instancias/produtos.toml (o campo termos de cada bloco, lido
por config.produtos_da_captacao). O cabeçalho do catálogo explica cada campo do termo.
O que acontece:
1- o objeto e o termo são comparados sem acento, sem maiúscula e sem pontuação, e o termo só casa como palavra inteira:
   "URA" casa com "sistema de URA" e não casa com "procuradoria". As variantes do termo valem como o termo;
2- o termo com veredito nao_entra não marca. O termo com acompanhantes só casa quando o objeto traz pelo menos uma
   delas, e o termo com excluem não casa quando o objeto traz uma delas. As duas listas casam pelo começo da palavra,
   para "sistema" valer para "sistemas";
3- cada produto casado vira uma marca só, com o termo que casou e o tipo de evidência, que é um campo do termo e a
   marca copia. Quando mais de um termo do mesmo produto casa, fica o primeiro com evidência "especifico", e sem ele
   o primeiro que casou, na ordem do catálogo. A marca nunca tira órgão de lista nenhuma: ela só diz o que o objeto
   cita e com que tipo de evidência;
4- a marca entra na mesma transação da publicação (gravar), dentro de um SAVEPOINT: a marca que falha é desfeita
   sozinha, a publicação é gravada assim mesmo e o erro volta contado para quem chamou (contato.publicacao). A
   gravação só acrescenta e atualiza, porque o usuário restrito do banco não apaga linha;
5- quem marca o que ficou sem marca e apaga a marca que deixou de valer é recalcular, que refaz a base em lotes a
   partir do objeto guardado, sem reler fonte, e pede o usuário dono. Na nuvem ele roda pela operação
   recalcular_marcas da função da migração (contato/lambdas/migracao.py).
Saída: as linhas de contrato_potencial, uma por publicação e produto casado.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from contato import config, db

VEREDITOS = ("entra", "entra_com_condicao", "nao_entra")
ESPECIFICO = "especifico"
# O tipo de evidência é só um rótulo do que o objeto mostra. Nenhum deles tira o órgão da lista de captação.
EVIDENCIAS = (ESPECIFICO, "pacote", "sem_ia", "servico_de_gente")
CAMPOS_TERMO = frozenset({"termo", "variantes", "veredito", "evidencia", "acompanhantes", "excluem", "conferido",
                          "motivo"})
LOTE_DO_RECALCULO = 2000


@dataclass(frozen=True)
class Termo:
    produto: str                     # o identificador do produto no catálogo
    termo: str                       # o termo como está escrito no catálogo, que é o que a marca guarda
    formas: tuple[str, ...]          # o termo e as variantes, normalizados e entre espaços
    veredito: str
    evidencia: str
    acompanhantes: tuple[str, ...]   # normalizadas, com o espaço só na frente, para casar pelo começo da palavra
    excluem: tuple[str, ...]
    conferido: bool


def normalizar(texto: Any) -> str:
    """O texto em minúsculas, sem acento e só com letras e dígitos, com um espaço entre as palavras e nas pontas."""
    sem_acento = unicodedata.normalize("NFD", texto.lower() if isinstance(texto, str) else "")
    sem_acento = "".join(letra for letra in sem_acento if unicodedata.category(letra) != "Mn")
    return " " + re.sub(r"[^a-z0-9]+", " ", sem_acento).strip() + " "


def _palavras(onde: str, campo: str, valor: Any) -> tuple[str, ...]:
    if not isinstance(valor, list) or not all(isinstance(item, str) and normalizar(item).strip() for item in valor):
        raise config.ConfigError(f"{onde}: {campo} tem de ser uma lista de palavras")
    return tuple(valor)


def _ler_termo(produto: str, item: Any) -> Termo:
    onde = f"produto {produto!r}"
    if not isinstance(item, Mapping) or not isinstance(item.get("termo"), str) or not normalizar(item["termo"]).strip():
        raise config.ConfigError(f"{onde}: cada termo tem de ter o campo termo com texto")
    onde = f"{onde}, termo {item['termo']!r}"
    sobra = sorted(set(item) - CAMPOS_TERMO)
    if sobra:
        raise config.ConfigError(f"{onde}: campos desconhecidos {sobra}")
    veredito, evidencia = item.get("veredito"), item.get("evidencia", ESPECIFICO)
    if veredito not in VEREDITOS:
        raise config.ConfigError(f"{onde}: veredito tem de ser um de {list(VEREDITOS)}")
    if evidencia not in EVIDENCIAS:
        raise config.ConfigError(f"{onde}: evidencia tem de ser uma de {list(EVIDENCIAS)}")
    if not isinstance(item.get("conferido"), bool):
        raise config.ConfigError(f"{onde}: conferido tem de ser true ou false")
    if not isinstance(item.get("motivo", ""), str):
        raise config.ConfigError(f"{onde}: motivo tem de ser texto")
    variantes = _palavras(onde, "variantes", item.get("variantes", []))
    acompanhantes = _palavras(onde, "acompanhantes", item.get("acompanhantes", []))
    excluem = _palavras(onde, "excluem", item.get("excluem", []))
    if veredito == "entra_com_condicao" and not (acompanhantes or excluem or evidencia != ESPECIFICO):
        raise config.ConfigError(f"{onde}: entra_com_condicao pede acompanhantes, excluem ou evidencia fora de {ESPECIFICO}")
    return Termo(
        produto=produto, termo=item["termo"], veredito=veredito, evidencia=evidencia, conferido=item["conferido"],
        formas=tuple(dict.fromkeys(normalizar(forma) for forma in (item["termo"], *variantes))),
        acompanhantes=tuple(normalizar(palavra).rstrip() for palavra in acompanhantes),
        excluem=tuple(normalizar(palavra).rstrip() for palavra in excluem),
    )


def ler_termos(catalogo: Mapping[str, Mapping]) -> tuple[Termo, ...]:
    """Os termos de todos os produtos do catálogo, na ordem do arquivo, ou ConfigError no primeiro termo malformado."""
    lidos: list[Termo] = []
    for produto, bloco in catalogo.items():
        itens = bloco.get("termos", [])
        if not isinstance(itens, list):
            raise config.ConfigError(f"produto {produto!r}: termos tem de ser uma lista")
        vistos: set[str] = set()
        for item in itens:
            termo = _ler_termo(produto, item)
            if termo.formas[0] in vistos:
                raise config.ConfigError(f"produto {produto!r}: o termo {termo.termo!r} esta escrito duas vezes")
            vistos.add(termo.formas[0])
            lidos.append(termo)
    return tuple(lidos)


_lidos: dict[Path, tuple[int, tuple[Termo, ...]]] = {}


def termos(caminho: Path | None = None) -> tuple[Termo, ...]:
    """Os termos do catálogo em uso. O arquivo só é lido de novo quando muda no disco.

    Sem o arquivo não há termo, e nada é marcado. É o caso do pacote da Lambda do partido, que não leva o catálogo da
    venda (scripts/aws/montar_pacote_lambda.sh). No pacote da venda o arquivo é obrigatório."""
    arquivo = Path(caminho or config.CATALOGO_PRODUTOS)
    if not arquivo.exists():
        return ()
    carimbo = arquivo.stat().st_mtime_ns
    guardado = _lidos.get(arquivo)
    if guardado is None or guardado[0] != carimbo:
        guardado = (carimbo, ler_termos(config.produtos_da_captacao(arquivo)))
        _lidos[arquivo] = guardado
    return guardado[1]


def casa_no_texto(termo: Termo, texto: str) -> bool:
    """A regra do texto, sem olhar o veredito: o termo (ou uma variante) como palavra inteira no texto já
    normalizado, com pelo menos uma acompanhante quando o termo tem acompanhantes, e sem nenhuma palavra de excluem.

    A marca (_casa) e a contagem por termo (contato.medicao.termos_nos_contratos) usam esta mesma função, para a
    contagem dizer o que a marca acharia."""
    if not any(forma in texto for forma in termo.formas):
        return False
    if termo.acompanhantes and not any(palavra in texto for palavra in termo.acompanhantes):
        return False
    return not any(palavra in texto for palavra in termo.excluem)


def _casa(termo: Termo, texto: str) -> bool:
    return termo.veredito != "nao_entra" and casa_no_texto(termo, texto)


def casar(objeto: Any, lista: Iterable[Termo] | None = None) -> list[dict]:
    """As marcas de um objeto: [{"produto", "termo", "evidencia"}], uma por produto casado, na ordem do catálogo."""
    texto = normalizar(objeto)
    if not texto.strip():
        return []
    achados: dict[str, Termo] = {}
    for termo in (termos() if lista is None else lista):
        atual = achados.get(termo.produto)
        if atual is not None and (atual.evidencia == ESPECIFICO or termo.evidencia != ESPECIFICO):
            continue  # o produto já tem a marca dele, e só um termo de evidência específica troca a que não é
        if _casa(termo, texto):
            achados[termo.produto] = termo
    return [{"produto": termo.produto, "termo": termo.termo, "evidencia": termo.evidencia} for termo in achados.values()]


_GRAVAR = (
    "INSERT INTO contrato_potencial (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
    "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (fonte, chave_origem, produto) DO UPDATE SET "
    "termo = EXCLUDED.termo, evidencia = EXCLUDED.evidencia, marcada_em = EXCLUDED.marcada_em"
)


# A marca vale para a publicação de qualquer fonte (15/12/2026). Palavras do Ramon, 12/12/2026: "Se é contrato, tem que
# ficar na mesma tabela dos outros contratos, diferenciando por fonte." A marca é a porta de tudo o que vem depois: a
# publicação marcada entra na fila da leitura pelo modelo (contato/classificacao_do_contrato.py, que custa por
# chamada) e na consulta da situação (contato/situacao.py). Nenhuma lista de fontes decide quem recebe a marca: o que
# decide é o objeto casar com um termo do catálogo. Toda gravação de marca passa por gravar (a gravação da publicação,
# a marca do leitor que grava por comando próprio, o recálculo e a busca refeita quando o catálogo muda).


def gravar(cursor, publicacoes: Sequence[Mapping], agora: str, lista: Iterable[Termo] | None = None) -> int:
    """Grava a marca das publicações recebidas, dentro da transação de quem chama, e devolve quantas marcas saíram.

    Cada publicação traz fonte, chave_origem e objeto, e já está na tabela publicacao. A marca que já existe para o
    mesmo produto é atualizada, e nenhuma linha é apagada aqui. A fonte da publicação não muda nada: a publicação de
    qualquer fonte recebe a marca quando o objeto casa com um termo."""
    lista = termos() if lista is None else tuple(lista)
    marcas = [
        (publicacao["fonte"], publicacao["chave_origem"], marca["produto"], marca["termo"], marca["evidencia"], agora)
        for publicacao in publicacoes
        for marca in casar(publicacao["objeto"], lista)
    ]
    if marcas:
        cursor.executemany(_GRAVAR, marcas)
    return len(marcas)


_LER_AS_GRAVADAS = "SELECT fonte, chave_origem, objeto FROM publicacao WHERE fonte = %s AND chave_origem = ANY(%s)"


def marcar_as_gravadas(con: db.Conexao, cursor, fonte: str, chaves: Sequence[str], agora: str,
                       lista: Iterable[Termo] | None = None) -> dict:
    """A marca das publicações que um leitor acabou de gravar na tabela publicacao por comando próprio, sem passar por
    contato.publicacao.gravar_com_marca, dentro da transação de quem chama.

    Entrada: a fonte e as chaves das publicações gravadas. O que acontece: o objeto de cada uma é lido da publicacao e
    passa por gravar, a mesma busca por termo de toda publicação. A marca roda num SAVEPOINT, como na gravação comum:
    quando ela falha (catálogo malformado, permissão que falta), o banco desfaz só a marca, a gravação do leitor fica,
    e o erro volta em erro_marca. Quem cobre a publicação que ficou sem marca é o recálculo (recalcular, que aceita
    começar numa fonte pelo depois_de). Saída: {"marcas": n, "erro_marca": None ou o texto do erro}."""
    if not chaves:
        return {"marcas": 0, "erro_marca": None}
    try:
        with db.escrever(con):  # dentro da transação aberta ele vira SAVEPOINT (contato.db.escrever)
            gravadas = con.execute(_LER_AS_GRAVADAS, (fonte, list(chaves))).fetchall()
            return {"marcas": gravar(cursor, gravadas, agora, lista), "erro_marca": None}
    except Exception as falha:  # noqa: BLE001 - a marca nunca impede a gravação do leitor
        return {"marcas": 0, "erro_marca": f"{type(falha).__name__}: {falha}"[:300]}


# O {so} recebe o filtro das compras copiadas quando o recálculo é só delas, e fica vazio no recálculo geral.
_LER_LOTE = (
    "SELECT fonte, chave_origem, objeto FROM publicacao WHERE (fonte, chave_origem) > (%s, %s){so} "
    "ORDER BY fonte, chave_origem LIMIT %s"
)
# Só as marcas das publicações lidas no lote saem, pela chave de cada uma. A publicação que o leitor grava no meio do
# recálculo fica com a marca que a gravação dela escreveu.
_APAGAR_DO_LOTE = (
    "DELETE FROM contrato_potencial AS m USING unnest(%s::text[], %s::text[]) AS p (fonte, chave_origem) "
    "WHERE m.fonte = p.fonte AND m.chave_origem = p.chave_origem"
)


def recalcular(con: db.Conexao, lista: Iterable[Termo] | None = None, lote: int = LOTE_DO_RECALCULO,
               depois_de: Sequence[str] | None = None, maximo: int | None = None,
               tem_tempo: Callable[[], bool] = lambda: True, so_copiadas: bool = False) -> dict:
    """Refaz a marca das publicações já gravadas (compra, contrato e ata), em lotes, a partir do objeto guardado.

    Serve para marcar o que entrou antes de a marca existir, para cobrir a publicação cuja marca falhou na gravação e
    para fazer valer uma mudança de termo no catálogo, sem reler fonte nenhuma. As publicações são lidas em páginas
    pela chave (fonte, chave_origem). Cada lote é uma transação: apaga as marcas das publicações do lote e grava as de
    agora. Por isso rodar de novo não duplica nada, e a rodada interrompida deixa pronto o que já passou.
    depois_de é a chave em que a rodada anterior parou, maximo é o teto de publicações desta rodada e tem_tempo é
    perguntado antes de cada lote. As páginas seguem a ordem da fonte, e por isso depois_de com o nome de uma fonte e a
    chave vazia começa a rodada na primeira publicação dessa fonte, sem passar pelas fontes que vêm antes dela. Devolve quantas publicações leu, quantas marcas gravou, se chegou ao fim (fim) e a
    chave para continuar (proxima, que entra como depois_de na rodada seguinte).
    Com so_copiadas, a rotina passa só pelas compras que a migração 0010 copiou da tabela antiga e que nenhum
    leitor regravou (contato.publicacao.COPIADA_SEM_LEITOR), e a marca das outras publicações fica como está.
    Pede uma conexão do usuário dono do banco, porque o usuário restrito não apaga linha. Sem o arquivo do catálogo a
    rotina recusa rodar, porque sem termo ela apagaria todas as marcas."""
    if lista is None:
        if not Path(config.CATALOGO_PRODUTOS).exists():
            raise config.ConfigError("recalculo da marca sem o catalogo instancias/produtos.toml: nada foi apagado")
        lista = termos()
    lista = tuple(lista)
    from contato import publicacao  # importado aqui dentro, porque contato.publicacao importa este módulo

    ler_lote = _LER_LOTE.format(so=f" AND {publicacao.COPIADA_SEM_LEITOR}" if so_copiadas else "")
    ultima = (str(depois_de[0]), str(depois_de[1])) if depois_de else ("", "")
    lidas = marcas = 0
    fim = False
    while not fim and tem_tempo() and (maximo is None or lidas < maximo):
        tamanho = lote if maximo is None else min(lote, maximo - lidas)
        agora = db.agora_iso()
        with db.escrever(con), con.cursor() as cursor:
            pagina = con.execute(ler_lote, (*ultima, tamanho)).fetchall()
            if pagina:
                cursor.execute(_APAGAR_DO_LOTE, ([linha["fonte"] for linha in pagina],
                                                 [linha["chave_origem"] for linha in pagina]))
                marcas += gravar(cursor, pagina, agora, lista)
        if not pagina:
            fim = True
        else:
            lidas += len(pagina)
            ultima = (pagina[-1]["fonte"], pagina[-1]["chave_origem"])
    return {"publicacoes": lidas, "marcas": marcas, "fim": fim, "proxima": None if fim else list(ultima)}


# ---------------------------------------------------------------------------------------------------------
# A busca refeita sozinha quando o catálogo muda (desenho de 13/12/2026: "Tudo rodando na nuvem, de forma automática")

# As três chaves moram em identidade_do_banco_e_ponto_de_parada_de_cada_fonte. A primeira guarda a impressão do
# catálogo cuja busca já passou pela base. A segunda guarda o retrato desse catálogo (os termos com tudo o que decide
# a busca), que é o que deixa descobrir quais termos mudaram. A terceira guarda a busca que parou no meio: a impressão
# do catálogo dela, o caminho (curto ou inteiro) e o ponto em que parou.
CHAVE_DO_CATALOGO_BUSCADO = "catalogo_de_termos.buscado"
CHAVE_DO_RETRATO_BUSCADO = "catalogo_de_termos.retrato_buscado"
CHAVE_DA_BUSCA_EM_CURSO = "catalogo_de_termos.busca_em_curso"
CAMINHO_CURTO, CAMINHO_INTEIRO = "curto", "inteiro"
# A fatia do caminho curto, em páginas da tabela publicacao. Em 13/12/2026, 3.000 páginas (umas 34 mil publicações)
# levaram 2 segundos no banco da nuvem, e a tabela tinha 196.951 páginas (66 fatias, 134 segundos de banco).
PAGINAS_DA_FATIA = 3000
# O ponto de partida: o retrato do catálogo que o banco da nuvem já tinha buscado antes de esta busca refeita existir
# (o da linha principal em 13/12/2026). Ele vai no pacote, com versão, e vale só no banco que o arquivo descreve, pela
# instância e pela data de criação guardadas na tabela de identidade. Em 13/12/2026 a base inteira foi conferida com
# ele, só com leitura (a conta está no próprio arquivo).
RETRATO_INICIAL = Path(__file__).resolve().parent / "dados" / "retrato_inicial_do_catalogo.json"
_IDENTIDADE_DO_BANCO = ("instancia", "criado_em")
_LER_VALOR = "SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s"
_GUARDAR_VALOR = ("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) "
                  "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor")
_APAGAR_VALOR = "DELETE FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s"

# A função normalizar escrita em SQL, para o banco achar o objeto que traz uma forma sem mandar o texto para o Python.
# O texto é decomposto (NFD), perde as marcas de acento, vai para minúsculas, e tudo o que não é letra de a a z nem
# dígito vira um espaço. As marcas tiradas são as dos cinco blocos de marcas combinantes do Unicode, que cobrem todo
# acento de texto em alfabeto latino. O teste compara esta expressão com normalizar, texto por texto.
NORMAL_NO_BANCO = (
    "(' ' || btrim(regexp_replace(lower(regexp_replace(normalize({coluna}, NFD), "
    "'[\\u0300-\\u036F\\u1AB0-\\u1AFF\\u1DC0-\\u1DFF\\u20D0-\\u20FF\\uFE20-\\uFE2F]', '', 'g')), "
    "'[^a-z0-9]+', ' ', 'g')) || ' ')"
)
_TRAZ_UMA_FORMA = NORMAL_NO_BANCO.format(coluna="objeto") + " LIKE ANY(%s::text[])"
_PAGINAS_DA_TABELA = ("SELECT (pg_relation_size('publicacao'::regclass) / current_setting('block_size')::bigint)::bigint "
                      "AS paginas")
# O instante em que a busca curta começou: a transação mais antiga ainda aberta. Toda linha escrita depois dele tem
# o xmin igual ou maior, e é isso que o fecho procura.
_INSTANTE = "SELECT pg_snapshot_xmin(pg_current_snapshot())::xid::text AS desde"
_ACHAR_NA_FATIA = ("SELECT fonte, chave_origem FROM publicacao WHERE ctid >= %s::tid AND ctid < %s::tid AND "
                   + _TRAZ_UMA_FORMA)
# O CASE faz o banco olhar primeiro a idade da linha, que é barata, e só normalizar o objeto da linha escrita depois
# do começo da busca.
_ACHAR_AS_TARDIAS = ("SELECT fonte, chave_origem FROM publicacao WHERE CASE WHEN age(xmin) <= age(%s::xid) THEN "
                     + _TRAZ_UMA_FORMA + " ELSE FALSE END")
_LER_PELAS_CHAVES = (
    "SELECT p.fonte, p.chave_origem, p.objeto FROM publicacao p JOIN unnest(%s::text[], %s::text[]) "
    "AS c (fonte, chave_origem) ON p.fonte = c.fonte AND p.chave_origem = c.chave_origem"
)


def retrato_do_catalogo(lista: Iterable[Termo] | None = None) -> list[list]:
    """De cada termo, na ordem do catálogo, o que decide a busca: o produto, o termo, as formas, o veredito, a
    evidência, as palavras acompanhantes e as que excluem. O motivo e o conferido ficam de fora, porque mudar um deles
    não muda o que a busca acha. O retrato vai para o banco como JSON, e por isso só tem listas e textos."""
    return [[termo.produto, termo.termo, list(termo.formas), termo.veredito, termo.evidencia,
             list(termo.acompanhantes), list(termo.excluem)] for termo in (termos() if lista is None else lista)]


def _impressao(retrato: list) -> str:
    return hashlib.sha256(json.dumps(retrato, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def impressao_do_catalogo(lista: Iterable[Termo] | None = None) -> str:
    """O resumo (sha256) do retrato do catálogo (retrato_do_catalogo)."""
    return _impressao(retrato_do_catalogo(lista))


def formas_que_mudaram(antes: list, agora: list) -> tuple[str, ...]:
    """As formas, já normalizadas, dos termos que entraram, saíram ou mudaram entre dois retratos do catálogo.

    Só a publicação cujo objeto traz uma dessas formas pode ter achado diferente nos dois catálogos, porque o termo só
    casa quando uma forma dele está no objeto. Do termo que mudou entram as formas de antes e as de agora, e o lado em
    que ele está como nao_entra fica de fora, porque ali ele não acha nada. Quando a ordem dos termos que não mudaram
    é outra dentro de um produto, todos os termos desse produto contam como mudados, porque a ordem decide qual termo
    fica com o contrato. O mesmo vale para o produto que traz o mesmo termo escrito duas vezes."""
    formas: set[str] = set()
    for produto in {item[0] for item in antes} | {item[0] for item in agora}:
        de_antes = [item for item in antes if item[0] == produto]
        de_agora = [item for item in agora if item[0] == produto]
        velhos, novos = {item[1]: item for item in de_antes}, {item[1]: item for item in de_agora}
        mudou = {termo for termo in velhos.keys() | novos.keys() if velhos.get(termo) != novos.get(termo)}
        repetido = len(velhos) != len(de_antes) or len(novos) != len(de_agora)
        if repetido or ([termo for termo in velhos if termo in novos and termo not in mudou]
                        != [termo for termo in novos if termo in velhos and termo not in mudou]):
            mudados = [*de_antes, *de_agora]
        else:
            mudados = [item for termo in mudou for item in (velhos.get(termo), novos.get(termo)) if item is not None]
        formas.update(forma for item in mudados if item[3] != "nao_entra" for forma in item[2])
    return tuple(sorted(formas))


def _guardado(con: db.Conexao, chave: str) -> str | None:
    linha = con.execute(_LER_VALOR, (chave,)).fetchone()
    return None if linha is None else linha[0]


def _json(texto: str | None) -> Any:
    try:
        return None if texto is None else json.loads(texto)
    except ValueError:
        return None


def _retrato_valido(retrato: Any) -> bool:
    """O retrato tem a forma que retrato_do_catalogo grava: uma lista de termos, cada um com sete campos."""
    def textos(valor: Any) -> bool:
        return isinstance(valor, list) and all(isinstance(item, str) for item in valor)

    return isinstance(retrato, list) and all(
        isinstance(item, list) and len(item) == 7 and all(isinstance(item[n], str) for n in (0, 1, 3, 4))
        and all(textos(item[n]) for n in (2, 5, 6)) for item in retrato)


def retrato_inicial(con: db.Conexao, caminho: Path | None = None) -> dict | None:
    """O ponto de partida do banco que ainda não guarda catálogo buscado, ou None quando ele não é confiável.

    Entrada: a conexão e o arquivo RETRATO_INICIAL do pacote. O arquivo só vale quando as três conferências passam:
    1- ele existe, é JSON e traz a versão.
    2- o retrato dele, e o de cada catálogo anterior, tem a forma certa e bate com a impressão escrita ao lado, o que
       pega o arquivo cortado ou editado à mão.
    3- o banco é o que foi conferido: a instância e a data de criação da tabela de identidade são as do arquivo. Banco
       novo, de teste ou de outra instância não passa, e fica com a base inteira.
    Saída: o conteúdo do arquivo, com versao, retrato e anteriores. Os anteriores são catálogos mais velhos em que uma
    parte pequena da base ainda pode estar, e as grafias que mudaram desde eles entram na primeira busca."""
    try:
        inicial = json.loads(Path(caminho or RETRATO_INICIAL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(inicial, dict) or not isinstance(inicial.get("versao"), str) or not inicial["versao"]:
        return None
    anteriores = inicial.get("anteriores", [])
    if not isinstance(anteriores, list):
        return None
    for item in (inicial, *anteriores):
        if not isinstance(item, dict) or not _retrato_valido(item.get("retrato")):
            return None
        if _impressao(item["retrato"]) != item.get("impressao"):
            return None
    banco = inicial.get("banco")
    if not isinstance(banco, dict) or set(banco) != set(_IDENTIDADE_DO_BANCO):
        return None
    if not all(isinstance(valor, str) and valor for valor in banco.values()):
        return None
    if any(_guardado(con, chave) != valor for chave, valor in banco.items()):
        return None
    return {**inicial, "anteriores": anteriores}


def _regravar(con: db.Conexao, achadas: Sequence[Mapping], lista: tuple[Termo, ...]) -> int:
    """Refaz a busca nas publicações achadas, pelas chaves: lê o objeto de agora, apaga os achados delas e grava os do
    catálogo novo, tudo na mesma transação, como o recálculo faz com o lote dele."""
    marcas = 0
    for inicio in range(0, len(achadas), LOTE_DO_RECALCULO):
        parte = achadas[inicio:inicio + LOTE_DO_RECALCULO]
        fontes, chaves = [linha["fonte"] for linha in parte], [linha["chave_origem"] for linha in parte]
        agora = db.agora_iso()
        with db.escrever(con), con.cursor() as cursor:
            frescas = con.execute(_LER_PELAS_CHAVES, (fontes, chaves)).fetchall()
            cursor.execute(_APAGAR_DO_LOTE, (fontes, chaves))
            marcas += gravar(cursor, frescas, agora, lista)
    return marcas


def refazer_onde_mudou(con: db.Conexao, lista: Iterable[Termo], formas: Sequence[str], estado: dict,
                       paginas: int = PAGINAS_DA_FATIA, tem_tempo: Callable[[], bool] = lambda: True,
                       tem_tempo_do_fecho: Callable[[], bool] | None = None) -> dict:
    """O caminho curto: refaz a busca só nas publicações cujo objeto traz uma das formas recebidas.

    Entrada: a conexão do dono, o catálogo novo, as formas dos termos que mudaram e o estado da busca (pagina e desde),
    que esta função atualiza. O que acontece, em duas partes:
    1- a varredura anda pela tabela em fatias de páginas (ctid), uma consulta por fatia. O banco normaliza o objeto
       (NORMAL_NO_BANCO) e devolve só as chaves das publicações que trazem uma forma. Cada publicação achada é refeita
       com o catálogo inteiro (_regravar), que é o mesmo que o recálculo da base inteira faria com ela.
    2- o fecho roda uma vez, quando a varredura passou da última página: uma consulta só procura, entre as linhas
       escritas depois do começo da busca, as que trazem uma forma. Ele existe porque a linha regravada no meio da
       varredura muda de página, e pode sair de uma página ainda não lida para uma já lida.
    A publicação que não traz nenhuma forma fica como está, e o achado dela é o mesmo nos dois catálogos.
    Saída: publicacoes (quantas foram refeitas), marcas, tardias (as do fecho), fim e andou. O estado recebido sai com
    a página seguinte, para a chamada seguinte continuar dali."""
    lista, padroes = tuple(lista), [f"%{forma}%" for forma in formas]
    refeitas = marcas = tardias = fatias = 0
    fim, varreu = not padroes, False
    if not fim and not estado.get("desde"):
        estado["desde"] = con.execute(_INSTANTE).fetchone()[0]
    while not fim and not varreu and tem_tempo():
        if int(estado["pagina"]) >= int(con.execute(_PAGINAS_DA_TABELA).fetchone()[0]):
            varreu = True
            break
        achadas = con.execute(_ACHAR_NA_FATIA, (f"({int(estado['pagina'])},0)",
                                                 f"({int(estado['pagina']) + paginas},0)", padroes)).fetchall()
        marcas += _regravar(con, achadas, lista)
        refeitas, fatias = refeitas + len(achadas), fatias + 1
        estado["pagina"] = int(estado["pagina"]) + paginas
    if varreu and (tem_tempo_do_fecho or tem_tempo)():
        achadas = con.execute(_ACHAR_AS_TARDIAS, (estado["desde"], padroes)).fetchall()
        marcas += _regravar(con, achadas, lista)
        refeitas, tardias, fim = refeitas + len(achadas), len(achadas), True
    return {"publicacoes": refeitas, "marcas": marcas, "tardias": tardias, "fim": fim, "andou": fim or fatias > 0}


def refazer_se_o_catalogo_mudou(con: db.Conexao, lista: Iterable[Termo] | None = None, lote: int = LOTE_DO_RECALCULO,
                                tem_tempo: Callable[[], bool] = lambda: True, paginas: int = PAGINAS_DA_FATIA,
                                tem_tempo_do_fecho: Callable[[], bool] | None = None) -> dict:
    """Refaz a busca dos termos nas publicações já gravadas só quando o catálogo deste pacote é outro.

    Entrada: a conexão do usuário dono do banco. O que acontece: a impressão do catálogo do pacote
    (impressao_do_catalogo) é comparada com a que o banco guarda como já buscada. Quando são iguais e nenhuma busca
    ficou pela metade, nenhuma publicação é lida e nada é gravado. Nos outros casos há dois caminhos:
    - o curto (refazer_onde_mudou), quando o banco guarda o retrato do catálogo já buscado. A função compara os dois
      retratos, descobre as formas dos termos que entraram, saíram ou mudaram (formas_que_mudaram) e refaz a busca só
      nas publicações que trazem uma delas. Quando uma busca curta de outro catálogo parou no meio, as formas que
      mudaram desde aquele catálogo entram junto, porque parte da base já está nele.
      Quando o banco não guarda catálogo buscado nenhum, que é o caso da primeira vez, o retrato vem do ponto de
      partida do pacote (retrato_inicial), e a saída diz a versão dele em partida.
    - o inteiro (recalcular), quando não há retrato confiável: o guardado é ilegível ou de outro catálogo, ou o banco
      não guarda nenhum e o ponto de partida não vale para ele. Ele passa a base toda, um lote por vez.
    Nos dois, a busca roda nesta mesma conexão, continua do ponto em que a busca deste mesmo catálogo parou e guarda o
    ponto quando o tempo acaba antes do fim. Quando termina, a impressão e o retrato ficam guardados como buscados.
    Saída: mudou, catalogo (a impressão), caminho, partida, retomada_de, publicacoes, marcas, fim, proxima e andou.
    No caminho curto, retomada_de e proxima são números de página. Quem chama repete a chamada, sem argumento, até fim
    vir true."""
    if lista is None:
        if not Path(config.CATALOGO_PRODUTOS).exists():
            raise config.ConfigError("busca dos termos sem o catalogo instancias/produtos.toml: nada foi apagado")
        lista = termos()
    lista = tuple(lista)
    retrato = retrato_do_catalogo(lista)
    impressao = _impressao(retrato)
    with db.escrever(con):
        buscado = _guardado(con, CHAVE_DO_CATALOGO_BUSCADO)
        retrato_guardado = _guardado(con, CHAVE_DO_RETRATO_BUSCADO)
        parada = _json(_guardado(con, CHAVE_DA_BUSCA_EM_CURSO))
    base, anteriores, partida = _json(retrato_guardado), [], None
    if buscado is None and retrato_guardado is None:
        # O banco não guarda catálogo buscado nenhum: a busca parte do retrato inicial do pacote, quando ele vale.
        inicial = retrato_inicial(con)
        if inicial is not None:
            base, partida = inicial["retrato"], inicial["versao"]
            anteriores = [item["retrato"] for item in inicial["anteriores"]]
    parada = parada if isinstance(parada, dict) else {}
    # Com uma busca de outro catálogo parada no meio, parte da base está naquele catálogo, e a busca roda mesmo quando
    # o catálogo do pacote voltou a ser o já buscado.
    if buscado == impressao and not parada:
        return {"mudou": False, "catalogo": impressao, "caminho": None, "retomada_de": None, "publicacoes": 0,
                "marcas": 0, "fim": True, "proxima": None, "andou": False}
    # O retrato só vale como base quando é o do catálogo que o banco diz ter buscado.
    base_vale = isinstance(base, list) and (partida is not None or (buscado is not None and _impressao(base) == buscado))
    em_curso_curta = parada.get("caminho") == CAMINHO_CURTO and isinstance(parada.get("retratos"), list)
    if parada.get("catalogo") == impressao and (parada.get("caminho") == CAMINHO_INTEIRO or (em_curso_curta and base_vale)):
        estado = parada
    elif base_vale and (not parada or em_curso_curta):
        # Uma busca curta de outro catálogo que parou no meio deixou parte da base naquele catálogo. O retrato dele
        # continua na lista, e as formas que mudaram desde ele entram na busca deste.
        estado = {"catalogo": impressao, "caminho": CAMINHO_CURTO, "pagina": 0, "desde": None,
                  "retratos": [*parada.get("retratos", []), retrato]}
    else:
        estado = {"catalogo": impressao, "caminho": CAMINHO_INTEIRO, "proxima": None}
    if estado["caminho"] == CAMINHO_CURTO:
        formas: set[str] = set()
        for anterior in (base, *anteriores, *estado["retratos"][:-1]):
            formas.update(formas_que_mudaram(anterior, retrato))
        retomada_de = estado["pagina"]
        resultado = refazer_onde_mudou(con, lista, sorted(formas), estado, paginas, tem_tempo, tem_tempo_do_fecho)
        resultado = {**resultado, "formas": len(formas), "proxima": None if resultado["fim"] else estado["pagina"]}
    else:
        retomada_de = estado.get("proxima")
        resultado = recalcular(con, lista, lote=lote, depois_de=retomada_de, tem_tempo=tem_tempo)
        resultado = {**resultado, "andou": resultado["fim"] or resultado["publicacoes"] > 0}
        estado["proxima"] = resultado["proxima"]
    with db.escrever(con):
        if resultado["fim"]:
            con.execute(_GUARDAR_VALOR, (CHAVE_DO_CATALOGO_BUSCADO, impressao))
            con.execute(_GUARDAR_VALOR, (CHAVE_DO_RETRATO_BUSCADO, json.dumps(retrato, ensure_ascii=False)))
            con.execute(_APAGAR_VALOR, (CHAVE_DA_BUSCA_EM_CURSO,))
        else:
            con.execute(_GUARDAR_VALOR, (CHAVE_DA_BUSCA_EM_CURSO, json.dumps(estado, ensure_ascii=False)))
    return {"mudou": True, "catalogo": impressao, "caminho": estado["caminho"], "partida": partida,
            "retomada_de": retomada_de, **resultado}
