"""O gabarito da separação dos documentos das compras, e a medida da regra contra ele (25/12/2026).

Para que serve: toda mudança na separação do PDF em partes (contato/partes_do_documento_da_compra.py) é medida aqui, em todas as compras com arquivo guardado, antes de publicar.
O que consome: um banco com a base (a cópia do Mac ou outra, só para leitura) e os dois arquivos de tests/fixtures/separacao_das_compras/, sem texto de documento:
- gabarito.tsv: uma linha por edital, termo de referência ou estudo técnico que existe no arquivo de uma compra, com os lugares em que a parte pode começar (comecos_aceitos: um só,
  menos quando há uma capa só com o título) e em que ela pode acabar (fins_aceitos: o fim do corpo e o fim de cada anexo do próprio documento). O lugar é exato. "33" é a página 33 inteira, e "33+739" é o meio dela, depois das primeiras 739
  letras, sem contar espaço. A parte que acaba noutro lugar está errada, mesmo que a página seja a certa. A linha com situacao diz por que o documento, que existe no arquivo, não pode
  chegar ao redator. O documento que não existe em arquivo nenhum da compra tem uma linha que diz isso. O grupo diz de onde a compra veio: "prefeitura" e "outros órgãos" estão na base,
  e "ajuste", "fechado" e "fechado de 25/12" são compras de outros órgãos sorteadas no portal nacional, que não estão na base (o texto delas se baixa do portal pela chave e pelo número
  do arquivo). Os dois primeiros ajudaram a escrever a regra e não dizem quanto ela acerta em documento novo.
  O "fechado de 25/12" diz. São 80 compras de órgãos que nenhum outro grupo tem, sorteadas com a regra pronta, com o gabarito escrito antes da medida, e medidas uma vez só: chegaram
  certos 118 dos 143 documentos (49 de 58 editais, 44 de 56 termos e 25 de 29 estudos), nenhum dos 2 que não podem chegar, e 15 partes chegaram com a página errada ou com o nome errado.
  Agora ele também está visto: a próxima mudança da regra pede outro grupo fechado.
- outros_documentos.tsv: onde estão as minutas de contrato, as atas, os anexos e os outros papéis dos mesmos arquivos, por uma leitura só, sem conferência a olho. Só servem para `aprende`.
Como o gabarito foi feito, em 24/12/2026: um modelo leu o retrato de cada arquivo, página por página, e outro pedido leu o índice dos títulos de seção, os dois sem as regras do programa. Onde
os dois e o programa diziam o mesmo, entrou a resposta deles. Onde divergiam, a página foi lida a olho.
Como se usa:
  python3 scripts/gabarito_da_separacao.py mede <endereço do banco>         a regra de hoje e a lista de correções contra o gabarito. Sai com erro quando um documento não chega certo.
  python3 scripts/gabarito_da_separacao.py mede <endereço> --sem-lista      só a regra, sem a lista de correções
  python3 scripts/gabarito_da_separacao.py mede <endereço> --sem-titulo     com o título de cada documento apagado do texto: quanto a regra acha só pelos assuntos e pela numeração
  python3 scripts/gabarito_da_separacao.py aprende <endereço>               refaz contato/assuntos_do_documento.json. Mudou um assunto, roda este antes do mede.
Como se prova: tests/test_gabarito_da_separacao.py confere a forma dos arquivos, e que a tabela tem todos os assuntos.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from contato import assuntos_do_documento as assuntos  # noqa: E402
from contato import bordas_do_documento as bordas  # noqa: E402
from contato import correcao_das_partes  # noqa: E402
from contato import partes_do_documento_da_compra as regra  # noqa: E402
from contato.documentos_da_compra import MAXIMO_DO_TEXTO  # noqa: E402
from contato.porta_do_cpf import para_o_log  # noqa: E402

PASTA = RAIZ / "tests" / "fixtures" / "separacao_das_compras"
GABARITO, OUTROS = PASTA / "gabarito.tsv", PASTA / "outros_documentos.tsv"
NAO_EXISTE = "não existe no arquivo"
NA_BASE = ("prefeitura", "outros órgãos")
PROCESSOS = 3

# ---------- como a tabela dos assuntos é contada
CHANCE_MINIMA = 0.03          # o assunto que nenhum documento do tipo traz conta como 3%, porque a base é pequena
FOLGA = 0.7                   # o assunto que metade dos documentos do tipo traz não custa nada
PESO = 0.5
PESO_DA_ATA = 0.3             # o edital, o termo e o estudo de um registro de preços falam da ata
FRACAO_DA_PALAVRA_COMUM = 0.30


Lugar = tuple[int, int | None]          # a página e as letras dela antes do corte. Sem corte, None: a página inteira


@dataclass(frozen=True)
class Documento:
    grupo: str
    compra: str
    arquivo: int
    tipo: str
    situacao: str
    comecos: tuple[Lugar, ...]
    fins: tuple[Lugar, ...]               # em ordem: o primeiro é o fim do corpo, ou do primeiro pedaço em que a parte pode acabar


def lugar_de(escrito: str) -> Lugar:
    """"33" é a página 33 inteira, e "33+739" é o meio dela, depois de 739 letras."""
    pagina, _, letras = escrito.partition("+")
    return int(pagina), int(letras) if letras else None


def escreve_lugar(lugar: Lugar) -> str:
    return str(lugar[0]) if lugar[1] is None else f"{lugar[0]}+{lugar[1]}"


def _letras(texto: str) -> int:
    """As letras sem contar espaço nem quebra: a mesma conta se o texto for extraído de novo com outros espaços."""
    return len("".join(texto.split()))


def comeco_da_parte(parte: regra.Parte, paginas: list[str]) -> Lugar:
    antes = _letras(paginas[parte.pagina_inicial - 1][:parte.comeca_em]) if parte.comeca_em is not None else 0
    return parte.pagina_inicial, antes or None


def fim_da_parte(parte: regra.Parte, paginas: list[str]) -> Lugar:
    """O corte depois da última letra da página é a página inteira, e o corte antes da primeira é a página anterior inteira."""
    pagina = parte.pagina_final
    if parte.acaba_em is None:
        return pagina, None
    antes, tudo = _letras(paginas[pagina - 1][:parte.acaba_em]), _letras(paginas[pagina - 1])
    return (pagina - 1, None) if antes == 0 and pagina > 1 else (pagina, None if antes >= tudo else antes)


def linhas_de(arquivo: Path) -> list[dict[str, str]]:
    with arquivo.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def gabarito() -> list[Documento]:
    """Os documentos que existem nos arquivos. As linhas do que não existe ficam só no arquivo."""
    return [Documento(l["grupo"], l["compra"], int(l["arquivo"]), l["documento"], l["situacao"], *(tuple(map(lugar_de, l[c].split())) for c in ("comecos_aceitos", "fins_aceitos")))
            for l in linhas_de(GABARITO) if l["comecos_aceitos"]]


def confere(documentos: list[Documento], partes: list[regra.Parte], paginas: list[str]) -> tuple[Counter, list[str]]:
    """O que se esperava de um arquivo contra as partes seguras que a regra deu. Conta por tipo os certos, os que faltam, os que não deviam chegar e os que não existem. A parte só é
    certa quando começa no lugar do documento e acaba num dos fins aceitos. A que não pode chegar conta como chegada mesmo com o corte errado."""
    onde = {id(p): (comeco_da_parte(p, paginas), fim_da_parte(p, paginas)) for p in partes}
    sobram = [p for p in partes if p.separacao == regra.SEGURA and p.tipo in regra.PRINCIPAIS]
    conta, erros = Counter(), []

    def escreve(p: regra.Parte) -> str:
        return f"{p.tipo} {' a '.join(map(escreve_lugar, onde[id(p)]))}"

    for d in documentos:
        esperado = f"{d.tipo} {' ou '.join(map(escreve_lugar, d.comecos))} a {' ou '.join(map(escreve_lugar, d.fins))}"
        achada = next((p for p in sobram if p.tipo == d.tipo and (
            p.pagina_inicial <= d.fins[-1][0] and p.pagina_final >= d.comecos[0][0] if d.situacao else onde[id(p)][0] in d.comecos and onde[id(p)][1] in d.fins)), None)
        if achada:
            sobram.remove(achada)
        if d.situacao:
            conta[d.tipo, "não devia chegar e chegou" if achada else "não devia chegar e não chega"] += 1
            erros += [f"chega, e não devia ({d.situacao}): {esperado}"] if achada else []
        else:
            conta[d.tipo, "certo" if achada else "errado"] += 1
            perto = [f"{escreve(p)} {p.motivo or p.separacao}" for p in partes if p.pagina_inicial <= d.fins[-1][0] and p.pagina_final >= d.comecos[0][0]]
            erros += [] if achada else [f"não chega certo: {esperado}. A regra deu: {'; '.join(perto)}"]
    for p in sobram:
        conta[p.tipo, "chega e não existe"] += 1
        erros.append(f"chega e não existe: {escreve(p)}")
    return conta, erros


# ---------- os textos da base

def textos(endereco: str) -> dict[tuple[str, int], tuple[str, str | None]]:
    """O texto de cada arquivo e o objeto da compra dele. O banco é aberto só para leitura."""
    import psycopg

    with psycopg.connect(endereco) as con:
        con.read_only = True
        return {(chave, numero): (texto, objeto) for chave, numero, texto, objeto in con.execute(
            "SELECT t.chave_compra, t.sequencial_documento, t.texto, c.objeto FROM texto_do_documento_da_compra t LEFT JOIN compra_publicada_do_orgao c ON c.chave_origem = t.chave_compra "
            "ORDER BY 1, 2") if texto and texto.strip()}


def sem_os_titulos(texto: str, documentos: list[Documento]) -> str:
    """O texto com o título de cada documento trocado por uma linha que não diz nada, com o mesmo número de letras, para os lugares do gabarito continuarem valendo."""
    paginas = texto.split("\f")
    for d in documentos:
        linhas = paginas[d.comecos[0][0] - 1].split("\n")
        for i, linha in enumerate(linhas):
            limpa = " ".join(linha.split())
            dobrada = assuntos.dobra(limpa)
            if len(limpa) <= bordas.MAXIMO_DO_TITULO and (bordas._tipo_do_nome(dobrada) in regra.PRINCIPAIS or dobrada.startswith(("anexo", "apendice", "apenso"))):
                linhas[i] = ("documento" * len(limpa))[:_letras(linha)]
        paginas[d.comecos[0][0] - 1] = "\n".join(linhas)
    return "\f".join(paginas)


def _separa(pedido: tuple[tuple[str, int], str, str | None, list[Documento], bool]) -> tuple[Counter, list[str]]:
    chave, texto, objeto, documentos, com_a_lista = pedido
    cortado = regra.parou_no_teto(texto, MAXIMO_DO_TEXTO)
    partes = (correcao_das_partes.separar_documento(*chave, texto, cortado=cortado, objeto=objeto) if com_a_lista
              else regra.confere_com_o_objeto(regra.separar_em_partes(texto, cortado=cortado), objeto, texto))
    return confere(documentos, partes, regra.paginas_do_texto(texto))


def mede(endereco: str, *, com_a_lista: bool = True, com_os_titulos: bool = True) -> int:
    """Escreve a conta por grupo e tipo e cada arquivo com erro. Devolve quantos documentos não saíram como o gabarito diz."""
    por_arquivo: dict[tuple[str, int], list[Documento]] = defaultdict(list)
    grupo_de: dict[str, str] = {}
    for l in linhas_de(GABARITO):
        grupo_de[l["compra"]] = l["grupo"]
    for d in gabarito():
        por_arquivo[d.compra, d.arquivo].append(d)
    da_base = {chave: v for chave, v in textos(endereco).items() if grupo_de.get(chave[0]) in NA_BASE}
    faltam = [chave for chave in por_arquivo if grupo_de[chave[0]] in NA_BASE and chave not in da_base]
    pedidos = [(chave, texto if com_os_titulos else sem_os_titulos(texto, por_arquivo[chave]), objeto, por_arquivo[chave], com_a_lista) for chave, (texto, objeto) in da_base.items()]
    contas: dict[str, Counter] = {grupo: Counter() for grupo in NA_BASE}
    with ProcessPoolExecutor(PROCESSOS) as processos:
        erros = []
        for (chave, *_), (conta, do_arquivo) in zip(pedidos, processos.map(_separa, pedidos, chunksize=8), strict=True):
            contas[grupo_de[chave[0]]] += conta
            erros += [f"{chave[0]} arquivo {chave[1]}: {erro}" for erro in do_arquivo]
    for grupo, conta in contas.items():
        for tipo in regra.PRINCIPAIS:
            linha = ", ".join(f"{quanto} {n}" for (t, quanto), n in sorted(conta.items()) if t == tipo)
            print(para_o_log(f"{grupo}: {tipo}: {linha}"))
    erros += [f"{compra} arquivo {arquivo}: o texto não está neste banco" for compra, arquivo in faltam]
    for erro in erros:
        print(para_o_log(f"  {erro}"))
    print(para_o_log(f"{len(pedidos)} arquivos conferidos, {len(erros)} documentos diferentes do gabarito"))
    return len(erros)


# ---------- a tabela dos assuntos

def _le_os_assuntos(pedido: tuple[str, str]) -> tuple[str, int]:
    tipo, texto = pedido
    return tipo, assuntos.assuntos_de(assuntos.dobra_sem_guardar(" ".join(texto.split())))


def _custos(lidos: list[tuple[str, int]]) -> dict[str, dict[str, float]]:
    """O custo de cada assunto em cada tipo. O mesmo modelo usado em cem compras traz os mesmos assuntos e conta uma vez."""
    modelos = {tipo: {achados for t, achados in lidos if t == tipo} for tipo in assuntos.TIPOS_DO_CORTE}
    tabela: dict[str, dict[str, float]] = {}
    for tipo, vistos in modelos.items():
        tabela[tipo] = {}
        for i, (dono, nome, *_) in enumerate(assuntos._TODOS):
            chance = min(1 - CHANCE_MINIMA, max(CHANCE_MINIMA, (sum(a >> i & 1 for a in vistos) + 0.5) / (len(vistos) + 1)))
            peso = PESO * (PESO_DA_ATA if dono == assuntos.ATA_DE_REGISTRO_DE_PRECOS and tipo in regra.PRINCIPAIS else 1)
            tabela[tipo][nome] = round(peso * max(0.0, -math.log(chance) - FOLGA), 2)
    return tabela


def aprende(endereco: str) -> None:
    """Refaz contato/assuntos_do_documento.json com os documentos do gabarito e os outros dos mesmos arquivos."""
    da_base = textos(endereco)
    documentos = [d for d in gabarito() if d.grupo in NA_BASE]
    vezes = Counter((d.compra, d.arquivo) for d in documentos)
    pedidos = []
    for d in documentos:
        paginas = regra.paginas_do_texto(da_base[d.compra, d.arquivo][0])
        if (len(paginas) > 1 or vezes[d.compra, d.arquivo] == 1) and (not d.situacao or "outra compra" in d.situacao):
            pedidos.append((d.tipo, " ".join(paginas[d.comecos[0][0] - 1:d.fins[0][0]])))
    for l in linhas_de(OUTROS):
        paginas = regra.paginas_do_texto(da_base[l["compra"], int(l["arquivo"])][0])
        pedidos.append((l["documento"], " ".join(paginas[int(l["de"]) - 1:int(l["ate"])])))
    with ProcessPoolExecutor(PROCESSOS) as processos:
        lidos = list(processos.map(_le_os_assuntos, pedidos, chunksize=32))
    n = assuntos.LETRAS_DO_COMECO_DA_PALAVRA
    arquivos = [{palavra[:n] for palavra in re.findall(r"[a-z]{4,}", assuntos.dobra_sem_guardar(da_base[chave][0]))} for chave in sorted(vezes)]
    em_quantos = Counter(palavra for palavras in arquivos for palavra in palavras)
    comuns = sorted(palavra for palavra, quantos in em_quantos.items() if quantos >= FRACAO_DA_PALAVRA_COMUM * len(arquivos))
    assuntos.ARQUIVO.write_text(json.dumps({"custo_do_assunto": _custos(lidos), "palavras_comuns": comuns}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(para_o_log(f"{len(lidos)} documentos, {len(set(lidos))} modelos diferentes, {len(comuns)} palavras comuns em {len(arquivos)} arquivos"))


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("o_que", choices=("mede", "aprende"))
    ap.add_argument("endereco", help="o endereço do banco com a base, só para leitura")
    ap.add_argument("--sem-lista", action="store_true", help="só a regra, sem a lista de correções")
    ap.add_argument("--sem-titulo", action="store_true", help="com o título de cada documento apagado do texto")
    a = ap.parse_args()
    if a.o_que == "aprende":
        aprende(a.endereco)
        return 0
    diferentes = mede(a.endereco, com_a_lista=not (a.sem_lista or a.sem_titulo), com_os_titulos=not a.sem_titulo)
    return 0 if diferentes == 0 or a.sem_lista or a.sem_titulo else 1


if __name__ == "__main__":
    raise SystemExit(main())
