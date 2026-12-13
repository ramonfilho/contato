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


def gravar(cursor, publicacoes: Sequence[Mapping], agora: str, lista: Iterable[Termo] | None = None) -> int:
    """Grava a marca das publicações recebidas, dentro da transação de quem chama, e devolve quantas marcas saíram.

    Cada publicação traz fonte, chave_origem e objeto, e já está na tabela publicacao. A marca que já existe para o
    mesmo produto é atualizada, e nenhuma linha é apagada aqui."""
    lista = termos() if lista is None else tuple(lista)
    marcas = [
        (publicacao["fonte"], publicacao["chave_origem"], marca["produto"], marca["termo"], marca["evidencia"], agora)
        for publicacao in publicacoes
        for marca in casar(publicacao["objeto"], lista)
    ]
    if marcas:
        cursor.executemany(_GRAVAR, marcas)
    return len(marcas)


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
    perguntado antes de cada lote. Devolve quantas publicações leu, quantas marcas gravou, se chegou ao fim (fim) e a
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

# As duas chaves moram em identidade_do_banco_e_ponto_de_parada_de_cada_fonte. A primeira guarda a impressão do
# catálogo cuja busca já passou pela base inteira. A segunda guarda a busca que parou no meio: a impressão do catálogo
# dela e a chave da última publicação lida, para a chamada seguinte continuar dali.
CHAVE_DO_CATALOGO_BUSCADO = "catalogo_de_termos.buscado"
CHAVE_DA_BUSCA_EM_CURSO = "catalogo_de_termos.busca_em_curso"
_LER_VALOR = "SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s"
_GUARDAR_VALOR = ("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) "
                  "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor")
_APAGAR_VALOR = "DELETE FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s"


def impressao_do_catalogo(lista: Iterable[Termo] | None = None) -> str:
    """O resumo (sha256) do que decide a busca: de cada termo, na ordem do catálogo, o produto, o termo, as formas, o
    veredito, a evidência, as palavras acompanhantes e as que excluem. O motivo e o conferido ficam de fora, porque
    mudar um deles não muda o que a busca acha."""
    itens = [[termo.produto, termo.termo, list(termo.formas), termo.veredito, termo.evidencia,
              list(termo.acompanhantes), list(termo.excluem)] for termo in (termos() if lista is None else lista)]
    return hashlib.sha256(json.dumps(itens, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def refazer_se_o_catalogo_mudou(con: db.Conexao, lista: Iterable[Termo] | None = None, lote: int = LOTE_DO_RECALCULO,
                                tem_tempo: Callable[[], bool] = lambda: True) -> dict:
    """Refaz a busca dos termos nas publicações já gravadas só quando o catálogo deste pacote é outro.

    Entrada: a conexão do usuário dono do banco. O que acontece: a impressão do catálogo do pacote
    (impressao_do_catalogo) é comparada com a que o banco guarda como já buscada. Quando são iguais, nenhuma publicação
    é lida e nada é gravado. Quando são diferentes, o recálculo (recalcular) roda um lote por vez, nesta mesma conexão,
    a partir do ponto em que a busca deste mesmo catálogo parou, ou do começo quando o catálogo é outro. Quando o tempo
    acaba antes do fim, a chave da última publicação lida fica guardada. Quando a base inteira passou, a impressão fica
    guardada como buscada. Saída: mudou, catalogo (a impressão), retomada_de, publicacoes, marcas, fim e proxima. Quem
    chama repete a chamada, sem argumento, até fim vir true."""
    if lista is None:
        if not Path(config.CATALOGO_PRODUTOS).exists():
            raise config.ConfigError("busca dos termos sem o catalogo instancias/produtos.toml: nada foi apagado")
        lista = termos()
    lista = tuple(lista)
    impressao = impressao_do_catalogo(lista)
    with db.escrever(con):
        buscado = con.execute(_LER_VALOR, (CHAVE_DO_CATALOGO_BUSCADO,)).fetchone()
        em_curso = con.execute(_LER_VALOR, (CHAVE_DA_BUSCA_EM_CURSO,)).fetchone()
    if buscado is not None and buscado[0] == impressao:
        return {"mudou": False, "catalogo": impressao, "retomada_de": None, "publicacoes": 0, "marcas": 0,
                "fim": True, "proxima": None}
    parada = json.loads(em_curso[0]) if em_curso is not None else {}
    depois_de = parada.get("proxima") if parada.get("catalogo") == impressao else None
    resultado = recalcular(con, lista, lote=lote, depois_de=depois_de, tem_tempo=tem_tempo)
    with db.escrever(con):
        if resultado["fim"]:
            con.execute(_GUARDAR_VALOR, (CHAVE_DO_CATALOGO_BUSCADO, impressao))
            con.execute(_APAGAR_VALOR, (CHAVE_DA_BUSCA_EM_CURSO,))
        else:
            con.execute(_GUARDAR_VALOR, (CHAVE_DA_BUSCA_EM_CURSO,
                                         json.dumps({"catalogo": impressao, "proxima": resultado["proxima"]})))
    return {"mudou": True, "catalogo": impressao, "retomada_de": depois_de, **resultado}
