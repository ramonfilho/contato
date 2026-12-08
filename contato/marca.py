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
4- a marca entra na mesma transação da publicação (gravar). A gravação só acrescenta e atualiza, porque o usuário
   restrito do banco não apaga linha. Quem apaga a marca que deixou de valer é recalcular, que refaz a base inteira a
   partir do objeto guardado, sem reler fonte, e pede o usuário dono.
Saída: as linhas de publicacao_produto, uma por publicação e produto casado.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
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


def _casa(termo: Termo, texto: str) -> bool:
    if termo.veredito == "nao_entra" or not any(forma in texto for forma in termo.formas):
        return False
    if termo.acompanhantes and not any(palavra in texto for palavra in termo.acompanhantes):
        return False
    return not any(palavra in texto for palavra in termo.excluem)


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
    "INSERT INTO publicacao_produto (fonte, chave_origem, produto, termo, evidencia, marcada_em) "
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


def recalcular(con: db.Conexao, lista: Iterable[Termo] | None = None, lote: int = LOTE_DO_RECALCULO) -> dict:
    """Refaz a marca da base inteira com os termos de agora, a partir do objeto guardado em publicacao.

    É o que faz valer uma mudança de veredito no catálogo sem reler fonte nenhuma. Numa transação só, apaga todas as
    marcas e grava de novo, lendo as publicações em páginas pela chave. Pede uma conexão do usuário dono do banco,
    porque o usuário restrito não apaga linha. Devolve quantas publicações leu e quantas marcas gravou."""
    lista = termos() if lista is None else tuple(lista)
    agora = db.agora_iso()
    lidas = marcas = 0
    ultima = ("", "")
    with db.escrever(con), con.cursor() as cursor:
        cursor.execute("DELETE FROM publicacao_produto")
        while True:
            pagina = con.execute(
                "SELECT fonte, chave_origem, objeto FROM publicacao WHERE (fonte, chave_origem) > (%s, %s) "
                "ORDER BY fonte, chave_origem LIMIT %s",
                (*ultima, lote),
            ).fetchall()
            if not pagina:
                break
            marcas += gravar(cursor, pagina, agora, lista)
            lidas += len(pagina)
            ultima = (pagina[-1]["fonte"], pagina[-1]["chave_origem"])
    return {"publicacoes": lidas, "marcas": marcas}
