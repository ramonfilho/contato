"""Os conjuntos de pedidos da bancada, guardados fora do repositório, numa pasta que quem constrói a busca não abre.

Entrada: os dois arquivos que uma prova escreve, os pedidos e o gabarito, casados pelo número do pedido (n).
O que acontece: guardar() lê os dois, separa as compras de cada gabarito (conta.py) e grava um arquivo comprimido em nao_abrir/, para uma procura de texto na
pasta de dados não mostrar pedido nem resposta. Há dois tipos:
- fixo: serve para comparar versões quantas vezes for preciso.
- inedito: feito só de compras nunca usadas. Ele decide se uma versão sobe, e uma vez só: depois que mede um commit, vale como fixo para os outros.
Uma compra foi usada quando ela, ou outra publicação dela, já foi a resposta certa de um pedido (vistas). O programa olha três lugares: compras_usadas.txt, que
recebe as compras de todo conjunto guardado, os próprios conjuntos, pelo texto do pedido, e todo gabarito em JSON solto na pasta de dados. O terceiro existe
porque a lista é feita à mão: em 24/12/2026 ela não tinha os 330 pedidos que ajustaram a nota da busca, e 136 compras deles passavam por nunca usadas. O
gabarito que não é JSON, ou que fica fora da pasta de dados, só entra pela lista.
Saída: o conjunto aberto na memória. O programa só mostra contagens, e nunca o texto do pedido nem a chave de uma compra.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from scripts.bancada_da_busca import conta

DADOS = Path(os.environ.get("CONTATO_BANCADA_DADOS") or "/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados")
PASTA = DADOS / "bancada_da_busca"
FECHADA = PASTA / "nao_abrir"
USADAS = PASTA / "compras_usadas.txt"
FIXO, INEDITO = "fixo", "inedito"
NOME = re.compile(r"[a-z0-9][a-z0-9_\-]{2,60}")
TIPOS_DE_DOCUMENTO = ("estudo_tecnico", "termo_de_referencia", "edital")
MARCAS_DE_PEDIDO = {"n", "pedido"}      # o registro com um destes campos e uma compra certa é o gabarito de um pedido, e não uma lista de compras
MAIOR_GABARITO = 15_000_000             # bytes
LEIA_ANTES = """A BANCADA DA BUSCA DAS COMPRAS PARECIDAS (scripts/bancada_da_busca, no repositório contato)

Quem constrói ou conserta a busca não abre a pasta nao_abrir. Ela tem os pedidos, os gabaritos e as respostas do modelo, que repetem o pedido. Quem lê esses
arquivos passa a ajustar a busca para eles, e a medida deixa de valer.
O programa abre os conjuntos sozinho e só mostra números. As medidas prontas ficam em medidas, sem texto de pedido e sem chave de compra.
compras_usadas.txt tem as compras que já foram a resposta certa de algum pedido. O conjunto inédito não pode ter nenhuma delas, nem outra publicação delas.
Quem ajusta a busca com pedidos próprios soma as compras deles à lista: python3 scripts/bancada_da_busca usadas --somar <gabarito>. O programa acha sozinho
só o gabarito em JSON que fica na pasta de dados.
Quem escreve um conjunto inédito não é quem constrói. Ele parte da lista que o comando ineditas grava aqui dentro e, depois de guardar o conjunto, apaga os
arquivos de origem, que ficam em texto aberto.
"""


class ConjuntoRecusado(ValueError):
    """O conjunto não pode ser guardado ou usado como foi pedido. A mensagem diz o motivo, sem texto de pedido e sem chave de compra."""


def _registros(arquivo: Path) -> dict[str, dict[str, Any]]:
    """{número do pedido: o registro}, de uma lista, de um JSONL ou de um objeto com a lista dentro."""
    texto = arquivo.read_text(encoding="utf-8")
    dado = [json.loads(linha) for linha in texto.splitlines() if linha.strip()] if arquivo.suffix == ".jsonl" else json.loads(texto)
    if isinstance(dado, dict):
        listas = [v for v in dado.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if len(listas) != 1:
            raise ConjuntoRecusado(f"{arquivo.name} tem {len(listas)} listas de registros, e a bancada precisa de uma")
        dado = listas[0]
    if not all(isinstance(r, dict) and str(r.get("n", "")).strip() for r in dado):
        raise ConjuntoRecusado(f"{arquivo.name} tem registro sem o número do pedido (n)")
    saida = {str(r["n"]): r for r in dado}
    if len(saida) != len(dado):
        raise ConjuntoRecusado(f"{arquivo.name} tem dois registros com o mesmo número")
    return saida


def casos(pedidos: Path, gabarito: Path, secretaria: str | None = None) -> list[dict[str, Any]]:
    """Cada pedido com as compras do gabarito dele já separadas."""
    p, g = _registros(pedidos), _registros(gabarito)
    if set(p) != set(g):
        raise ConjuntoRecusado(f"{len(set(p) - set(g))} pedidos não têm gabarito, e {len(set(g) - set(p))} gabaritos não têm pedido")
    saida = []
    for n, registro in p.items():
        texto, tipo = registro.get("pedido"), registro.get("tipo") or "termo_de_referencia"
        if not isinstance(texto, str) or len(texto.strip()) < 3 or tipo not in TIPOS_DE_DOCUMENTO:
            raise ConjuntoRecusado(f"o pedido {n} está sem texto ou com um tipo de documento que a página não tem")
        try:
            separado = conta.separa(g[n])
        except conta.GabaritoEstranho as erro:
            raise ConjuntoRecusado(f"o gabarito do pedido {n}: {erro}") from None
        saida.append({"n": n, "pedido": texto, "tipo": tipo, "forma": registro.get("forma") or None, "secretaria": registro.get("secretaria") or secretaria, **separado})
    return saida


def usadas() -> dict[str, str]:
    """{chave da compra: de onde ela veio}."""
    if not USADAS.exists():
        return {}
    return dict(linha.split("\t", 1) for linha in USADAS.read_text(encoding="utf-8").splitlines() if "\t" in linha)


def somar_usadas(chaves: set[str], fonte: str) -> int:
    """Acrescenta as compras à lista das usadas. Devolve quantas eram novas."""
    ja = usadas()
    novas = sorted(chaves - set(ja))
    if novas:
        gravar_de_uma_vez(USADAS, "".join(f"{chave}\t{de}\n" for chave, de in sorted({**ja, **{chave: fonte for chave in novas}}.items())).encode())
    return len(novas)


def _corrido(texto: str) -> str:
    """As letras e os algarismos do pedido, sem acento, caixa, espaço nem pontuação."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto).casefold() if c.isalnum())


def _pedidos_com_gabarito(valor: Any) -> Iterator[dict[str, Any]]:
    if isinstance(valor, dict):
        if MARCAS_DE_PEDIDO & valor.keys():
            yield valor
        else:
            for v in valor.values():
                yield from _pedidos_com_gabarito(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from _pedidos_com_gabarito(v)


def gabaritos_soltos(interessam: set[str], fora: tuple[Path, ...] = (), proprios: frozenset[tuple[str, str]] = frozenset()) -> dict[str, set[str]]:
    """{arquivo: as compras de `interessam` que ele dá como certas para algum pedido}, de todo JSON da pasta de dados que não é da bancada. `fora` são os
    arquivos de origem do conjunto que está sendo guardado. Na pasta deles fica o rascunho de quem o escreveu, e o registro com o mesmo número de pedido e a
    mesma compra (`proprios`) é esse rascunho, e não uma prova antiga."""
    fora = tuple(a.resolve() for a in fora)
    pastas_de_origem = {a.parent for a in fora}
    achados: dict[str, set[str]] = {}
    for arquivo in sorted(DADOS.resolve().rglob("*.json*")):
        if arquivo.suffix not in (".json", ".jsonl") or arquivo in fora or PASTA.resolve() in arquivo.parents:
            continue
        try:
            texto = arquivo.read_bytes() if arquivo.stat().st_size <= MAIOR_GABARITO else b""
        except OSError:                                      # outro programa apagou o arquivo no meio da procura
            continue
        if interessam.isdisjoint(k.decode() for k in _CHAVE_EM_BYTES.findall(texto)):
            continue
        certas: set[str] = set()
        for pedaco in _json_de(texto.decode("utf-8", "ignore")):
            for registro in _pedidos_com_gabarito(pedaco):
                do_registro = conta.alvos(registro) & interessam
                certas |= {k for k in do_registro if (str(registro.get("n")), k) not in proprios} if arquivo.parent in pastas_de_origem else do_registro
        if certas:
            achados[str(arquivo.relative_to(DADOS.resolve()))] = certas
    return achados


_CHAVE_EM_BYTES = re.compile(conta.CHAVE.pattern.encode())


def _json_de(texto: str) -> list[Any]:
    """O JSON do arquivo, ou o de cada linha dele. O que não é JSON não entra."""
    try:
        return [json.loads(texto)]
    except ValueError:
        saida = []
        for linha in texto.splitlines():
            try:
                saida.append(json.loads(linha))
            except ValueError:
                continue
        return saida


def vistas(compra_de: dict[str, str], fora: tuple[Path, ...] = (), proprios: frozenset[tuple[str, str]] = frozenset()) -> dict[str, str]:
    """{compra: onde ela já foi a resposta certa de um pedido}. A outra publicação de uma usada é a mesma compra, pela junção da base do dia (`compra_de`)."""
    saida = {}
    for arquivo, chaves in gabaritos_soltos(set(compra_de), fora, proprios).items():
        saida |= {compra_de[k]: arquivo for k in chaves}
    return saida | {compra_de.get(k, k): "a lista das usadas" for k in usadas()}


def _ja_vistos(lista: list[dict[str, Any]], compra_de: dict[str, str], fora: tuple[Path, ...]) -> dict[str, list[str]]:
    """{motivo: os números dos pedidos}. Vazio quando o conjunto é mesmo inédito."""
    vista, motivos = vistas(compra_de, fora, frozenset((c["n"], k) for c in lista for lugar in ("certas", "aceitas") for k in c[lugar])), defaultdict(list)
    guardados = {_corrido(c["pedido"]): nome for nome in nomes() for c in abrir(nome)["casos"]}
    for c in lista:
        onde = {quem: {vista[compra_de.get(k, k)] for k in c[lugar] if compra_de.get(k, k) in vista} for quem, lugar in (("a compra certa", "certas"), ("outra compra que vale", "aceitas"))}
        for quem, fontes in onde.items():
            if fontes:
                motivos[f"{quem} já foi usada ({', '.join(sorted(fontes))})"].append(c["n"])
        if _corrido(c["pedido"]) in guardados:
            motivos[f"o texto é o de um pedido do conjunto {guardados[_corrido(c['pedido'])]}"].append(c["n"])
    return dict(motivos)


def gravar_de_uma_vez(arquivo: Path, dados: bytes) -> None:
    """De uma vez: quem lê nunca pega o arquivo pela metade."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    provisorio = arquivo.with_name(f".{arquivo.name}.{os.getpid()}")
    provisorio.write_bytes(dados)
    provisorio.replace(arquivo)


def _arquivo(nome: str) -> Path:
    if not NOME.fullmatch(nome):
        raise ConjuntoRecusado("o nome do conjunto tem de 3 a 61 letras minúsculas, algarismos, hífen ou sublinhado")
    return FECHADA / f"{nome}.json.gz"


def _guardar_aberto(conjunto: dict[str, Any]) -> None:
    gravar_de_uma_vez(_arquivo(conjunto["nome"]), gzip.compress(json.dumps(conjunto, ensure_ascii=False).encode(), mtime=0))
    gravar_de_uma_vez(PASTA / "LEIA_ANTES.txt", LEIA_ANTES.encode())


def guardar(nome: str, tipo: str, pedidos: Path, gabarito: Path, secretaria: str | None = None, compra_de: dict[str, str] | None = None, aviso: str | None = None) -> dict[str, Any]:
    """Guarda um conjunto novo e devolve o resumo dele. O conjunto que já existe não é trocado. O inédito precisa da junção da base do dia (`compra_de`), para
    saber que publicações são a mesma compra. `aviso` é uma frase que sai em toda medida feita com o conjunto."""
    if tipo not in (FIXO, INEDITO):
        raise ConjuntoRecusado(f"tipo tem de ser {FIXO} ou {INEDITO}")
    if _arquivo(nome).exists():
        raise ConjuntoRecusado(f"já existe um conjunto com o nome {nome}, e ele não se troca: guarde com outro nome")
    lista = casos(pedidos, gabarito, secretaria)
    if tipo == INEDITO:
        if not usadas():
            raise ConjuntoRecusado("a lista das compras usadas está vazia, e sem ela não há como saber se as compras são inéditas: rode antes o comando usadas")
        if not compra_de:
            raise ConjuntoRecusado("sem a cópia da base do dia não há como saber que publicações são a mesma compra: rode antes o comando copiar")
        motivos = _ja_vistos(lista, compra_de, (pedidos, gabarito))
        if motivos:
            raise ConjuntoRecusado("não é inédito: " + ". ".join(f"{motivo}: {len(n)} pedidos ({', '.join(n)})" for motivo, n in motivos.items()))
    conjunto = {"nome": nome, "tipo": tipo, "guardado_em": time.strftime("%d/%m/%Y %H:%M:%S"), "aviso": aviso, "medidas": [], "casos": lista,
                "origem": {parte: {"arquivo": str(arquivo), "sha256": hashlib.sha256(arquivo.read_bytes()).hexdigest()} for parte, arquivo in (("pedidos", pedidos), ("gabarito", gabarito))}}
    _guardar_aberto(conjunto)
    somar_usadas({chave for c in lista for lugar in ("certas", "aceitas", "parecidas") for chave in c[lugar]}, f"conjunto {nome}")
    return resumo(conjunto)


def abrir(nome: str) -> dict[str, Any]:
    arquivo = _arquivo(nome)
    if not arquivo.exists():
        raise ConjuntoRecusado(f"não há conjunto com o nome {nome}. Os que existem: {', '.join(nomes()) or 'nenhum'}")
    return json.loads(gzip.decompress(arquivo.read_bytes()))


def nomes() -> list[str]:
    return sorted(a.name.removesuffix(".json.gz") for a in FECHADA.glob("*.json.gz")) if FECHADA.is_dir() else []


def decide(conjunto: dict[str, Any], commit: str) -> bool:
    """O conjunto inédito decide a primeira versão que ele mede. Medir de novo o mesmo commit continua valendo."""
    return conjunto["tipo"] == INEDITO and all(m["commit"] == commit for m in conjunto["medidas"])


def anotar_medida(nome: str, commit: str, arquivo: Path) -> None:
    conjunto = abrir(nome)
    conjunto["medidas"].append({"commit": commit, "arquivo": arquivo.name, "quando": time.strftime("%d/%m/%Y %H:%M:%S")})
    _guardar_aberto(conjunto)


def resumo(conjunto: dict[str, Any]) -> dict[str, Any]:
    """Só contagens."""
    lista = conjunto["casos"]
    return {"nome": conjunto["nome"], "tipo": conjunto["tipo"], "pedidos": len(lista), "de_compra_real": sum(bool(c["certas"]) for c in lista),
            "nunca_comprada_com_parecida": sum(bool(c["parecidas"]) and not c["certas"] for c in lista),
            "nunca_comprada_sem_parecida": sum(not c["certas"] and not c["parecidas"] for c in lista),
            "com_outra_aceita": sum(bool(c["aceitas"]) for c in lista), "compras_a_parte": sum(len(c["a_parte"]) for c in lista),
            "documentos": dict(Counter(c["tipo"] for c in lista)), "formas": dict(Counter(c["forma"] or "sem forma" for c in lista)), "medidas": len(conjunto["medidas"])}
