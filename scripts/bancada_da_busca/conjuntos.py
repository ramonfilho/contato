"""Os conjuntos de pedidos da bancada, guardados fora do repositório, numa pasta que quem constrói a busca não abre.

Entrada: os dois arquivos que uma prova escreve, os pedidos e o gabarito, casados pelo número do pedido (n).
O que acontece: guardar() lê os dois, separa as compras de cada gabarito (compras.py) e grava um arquivo comprimido em nao_abrir/, para uma procura de texto na
pasta de dados não mostrar pedido nem resposta. Há dois tipos:
- fixo: serve para comparar versões quantas vezes for preciso.
- inedito: feito só de compras nunca usadas. Ele decide se uma versão sobe, e uma vez só: depois que mede um commit, vale como fixo para os outros.
O que já foi visto não fica anotado em lugar nenhum: ja_visto() calcula na hora, para quem guarda, para quem mede e para o comando ineditas. Uma compra foi vista
quando já foi a certa, a que vale ou a parecida de um pedido, e um texto, quando já foi o de um pedido. São três fontes: compras_usadas.txt, feita à mão, os conjuntos
guardados e todo pedido e gabarito em JSON da pasta de dados. Em 24/12/2026 a lista feita à mão não tinha os 330 pedidos que ajustaram a nota da busca, e o
conjunto que já estava guardado decidia mesmo depois de alguém usar as compras dele. O gabarito que não é JSON, ou que fica fora da pasta de dados, só entra
pela lista.
Saída: o conjunto aberto na memória. O programa só mostra contagens, e nunca o texto do pedido nem o número de uma compra.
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
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.bancada_da_busca.compras import Compra, Compras, GabaritoEstranho, alvos, separa

DADOS = Path(os.environ.get("CONTATO_BANCADA_DADOS") or "/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados")
PASTA = DADOS / "bancada_da_busca"
FECHADA = PASTA / "nao_abrir"
USADAS = PASTA / "compras_usadas.txt"
FIXO, INEDITO = "fixo", "inedito"
NOME = re.compile(r"[a-z0-9][a-z0-9_\-]{2,60}")
TIPOS_DE_DOCUMENTO = ("estudo_tecnico", "termo_de_referencia", "edital")
DE_PEDIDO = {"n", "pedido"}             # o registro com um destes campos é de um pedido
DE_GABARITO = {"certa", "certas", "chave_certa", "aceitas", "parecidas"}      # sem o número do pedido, só estes campos são de gabarito. A lista de contratos também tem chave_da_compra
_TEM_PEDIDO = re.compile(rb'"(?:pedido|chave_da_compra|linhas_da_compra|' + "|".join(sorted(DE_GABARITO)).encode() + rb')"')      # o JSON sem nenhum destes campos nem é aberto
LEIA_ANTES = """A BANCADA DA BUSCA DAS COMPRAS PARECIDAS (scripts/bancada_da_busca, no repositório contato)

Quem constrói ou conserta a busca não abre a pasta nao_abrir. Ela tem os pedidos, os gabaritos e as respostas do modelo, que repetem o pedido. Quem lê esses
arquivos passa a ajustar a busca para eles, e a medida deixa de valer.
O programa abre os conjuntos sozinho e só mostra números. As medidas prontas ficam em medidas, sem texto de pedido e sem chave de compra.
compras_usadas.txt tem compras que já foram a resposta certa de algum pedido, somadas à mão. Quem ajusta a busca com pedidos próprios soma as compras deles:
python3 scripts/bancada_da_busca usadas --somar <gabarito>. O programa acha sozinho o que está nos conjuntos guardados e nos JSON da pasta de dados.
Quem escreve um conjunto inédito não é quem constrói. Ele parte da lista que o comando ineditas grava aqui dentro e, depois de guardar o conjunto, apaga os
arquivos de origem, que ficam em texto aberto. Enquanto eles existirem, ou se alguém usar as compras do conjunto depois, a medida diz que ele não decide mais.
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
            separado = separa(g[n])
        except GabaritoEstranho as erro:
            raise ConjuntoRecusado(f"o gabarito do pedido {n}: {erro}") from None
        saida.append({"n": n, "pedido": texto, "tipo": tipo, "forma": registro.get("forma") or None, "secretaria": registro.get("secretaria") or secretaria, **separado})
    return saida


def usadas() -> dict[str, str]:
    """{publicação: de onde ela veio}, da lista feita à mão."""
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


def _de_pedido(valor: Any) -> Iterator[dict[str, Any]]:
    """Os registros de pedido e de gabarito dentro de um JSON qualquer, também os que estão dentro de outro."""
    if isinstance(valor, dict):
        if DE_PEDIDO & valor.keys():
            yield valor
        elif DE_GABARITO & valor.keys():
            yield {campo: valor[campo] for campo in DE_GABARITO & valor.keys()}
        for v in valor.values():
            yield from _de_pedido(v)
    elif isinstance(valor, list):
        for v in valor:
            yield from _de_pedido(v)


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


def registros_soltos(fora: tuple[Path, ...] = ()) -> Iterator[tuple[str, dict[str, Any]]]:
    """(arquivo, registro) de cada pedido e de cada gabarito em JSON da pasta de dados. Só ficam de fora a pasta da bancada e os arquivos de `fora`."""
    fora = tuple(a.resolve() for a in fora)
    for arquivo in sorted(DADOS.resolve().rglob("*.json*")):
        if arquivo.suffix not in (".json", ".jsonl") or arquivo in fora or PASTA.resolve() in arquivo.parents:
            continue
        try:
            texto = arquivo.read_bytes()
        except OSError:                                      # outro programa apagou o arquivo no meio da procura
            continue
        if _TEM_PEDIDO.search(texto):
            for pedaco in _json_de(texto.decode("utf-8", "ignore")):
                for registro in _de_pedido(pedaco):
                    yield str(arquivo.relative_to(DADOS.resolve())), registro


@dataclass(frozen=True)
class Visto:
    """O que já apareceu, e onde: as compras do gabarito de algum pedido, menos as à parte, e os textos de pedido, só com letras e algarismos."""
    compras: dict[Compra, str]
    textos: dict[str, str]


def ja_visto(base: Compras | dict[str, str] | None, menos: str | None = None, fora: tuple[Path, ...] = ()) -> Visto:
    """O que já foi visto, calculado agora. `menos` é o conjunto que pergunta por si mesmo, e `fora` são os dois arquivos de origem dele, na hora de guardar."""
    compras_da_base, textos = Compras.desta(base), {}
    onde = dict.fromkeys(compras_da_base.de(usadas()), "a lista das usadas")
    for nome in nomes():
        for caso in abrir(nome)["casos"] if nome != menos else ():
            onde |= dict.fromkeys(compras_da_base.de(caso["certas"] + caso["aceitas"] + caso["parecidas"]), f"o conjunto {nome}")
            textos[_corrido(caso["pedido"])] = f"o conjunto {nome}"
    for arquivo, registro in registros_soltos(fora):
        for compra in compras_da_base.de(alvos(registro)):
            onde.setdefault(compra, arquivo)
        if isinstance(registro.get("pedido"), str):
            textos.setdefault(_corrido(registro["pedido"]), arquivo)
    return Visto(onde, textos)


def _quais(pedidos: list[str]) -> str:
    return f"{len(pedidos)} pedido{'s' if len(pedidos) != 1 else ''} ({', '.join(pedidos)})"


def _motivos(casos_do_conjunto: list[dict[str, Any]], base: Compras | dict[str, str] | None, visto: Visto) -> list[str]:
    """Por que estes pedidos não são inéditos, com os números deles. Vazio quando são. A parecida de um pedido de coisa nunca comprada pode repetir, porque o
    acerto dele é a resposta "nenhuma", e não uma compra."""
    compras_da_base, motivos = Compras.desta(base), defaultdict(list)
    for c in casos_do_conjunto:
        for quem, lugar in (("a compra certa", "certas"), ("outra compra que vale", "aceitas")):
            fontes = {visto.compras[compra] for compra in compras_da_base.de(c[lugar]) if compra in visto.compras}
            if fontes:
                motivos[f"{quem} já foi usada ({', '.join(sorted(fontes))})"].append(c["n"])
        if _corrido(c["pedido"]) in visto.textos:
            motivos[f"o texto já apareceu ({visto.textos[_corrido(c['pedido'])]})"].append(c["n"])
    return [f"{motivo}: {_quais(n)}" for motivo, n in motivos.items()]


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


def guardar(nome: str, tipo: str, pedidos: Path, gabarito: Path, secretaria: str | None = None, compra_de: Compras | dict[str, str] | None = None, aviso: str | None = None) -> dict[str, Any]:
    """Guarda um conjunto novo e devolve o resumo dele. O conjunto que já existe não é trocado. `compra_de` são as compras da base do dia. Sem elas o inédito é
    recusado. As compras do conjunto não vão para a lista aberta, porque ali quem constrói as veria. `aviso` é uma frase que sai em toda medida feita com ele."""
    if tipo not in (FIXO, INEDITO):
        raise ConjuntoRecusado(f"tipo tem de ser {FIXO} ou {INEDITO}")
    if _arquivo(nome).exists():
        raise ConjuntoRecusado(f"já existe um conjunto com o nome {nome}, e ele não se troca: guarde com outro nome")
    lista, compras_da_base = casos(pedidos, gabarito, secretaria), Compras.desta(compra_de)
    dos_dois_lados = [c["n"] for c in lista if compras_da_base.gabarito(c).a_parte_que_sao_certas]
    if dos_dois_lados:
        raise ConjuntoRecusado(f"o gabarito deixa à parte outra publicação da própria compra certa em {_quais(dos_dois_lados)}. Diga que ela vale, ou tire-a do gabarito")
    if tipo == INEDITO:
        if not usadas() and not nomes():
            raise ConjuntoRecusado("a lista das compras usadas está vazia, e sem ela não há como saber se as compras são inéditas: rode antes o comando usadas")
        if not compras_da_base:
            raise ConjuntoRecusado("sem a cópia da base do dia não há como saber que publicações são a mesma compra: rode antes o comando copiar")
        motivos = _motivos(lista, compras_da_base, ja_visto(compras_da_base, fora=(pedidos, gabarito)))
        if motivos:
            raise ConjuntoRecusado("não é inédito: " + ". ".join(motivos))
    conjunto = {"nome": nome, "tipo": tipo, "guardado_em": time.strftime("%d/%m/%Y %H:%M:%S"), "aviso": aviso, "medidas": [], "casos": lista,
                "origem": {parte: {"arquivo": str(arquivo), "sha256": hashlib.sha256(arquivo.read_bytes()).hexdigest()} for parte, arquivo in (("pedidos", pedidos), ("gabarito", gabarito))}}
    _guardar_aberto(conjunto)
    return resumo(conjunto)


def abrir(nome: str) -> dict[str, Any]:
    arquivo = _arquivo(nome)
    if not arquivo.exists():
        raise ConjuntoRecusado(f"não há conjunto com o nome {nome}. Os que existem: {', '.join(nomes()) or 'nenhum'}")
    return json.loads(gzip.decompress(arquivo.read_bytes()))


def nomes() -> list[str]:
    return sorted(a.name.removesuffix(".json.gz") for a in FECHADA.glob("*.json.gz")) if FECHADA.is_dir() else []


def por_que_nao_decide(conjunto: dict[str, Any], commit: str, compra_de: Compras | dict[str, str] | None = None) -> list[str]:
    """Por que a medida deste commit neste conjunto não decide se ele sobe. Vazio quando decide. O que era verdade quando o conjunto nasceu é olhado de novo."""
    if conjunto["tipo"] != INEDITO:
        return ["o conjunto é fixo, e compara versões"]
    if any(m["commit"] != commit for m in conjunto["medidas"]):
        return ["o conjunto já decidiu outra versão"]
    return _motivos(conjunto["casos"], compra_de, ja_visto(compra_de, menos=conjunto["nome"]))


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
