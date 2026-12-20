"""Estrutura de cada documento e assunto de cada seção, os dois lidos do dado revisado à mão (revisado_a_mao.json).

O agrupamento por títulos parecidos (grupos.agrupa, corte 0,45) é regra e propõe os grupos. O nome de cada grupo, e por
isso a estrutura de cada documento, foi dado olhando os documentos, e mora no arquivo de dado. A função propostas()
refaz o agrupamento para quem for revisar o dado depois que os documentos mudarem.
"""

import json
import re
from collections import Counter
from pathlib import Path

from scripts.modelo_de_documento.grupos import agrupa, representantes

REVISADO = Path(__file__).with_name("revisado_a_mao.json")
_R = json.loads(REVISADO.read_text())
TR = [tuple(x) for x in _R["assunto_do_titulo"]["termo_de_referencia"]]
ETP = [tuple(x) for x in _R["assunto_do_titulo"]["estudo_tecnico_preliminar"]]
ED = [tuple(x) for x in _R["assunto_do_titulo"]["edital_e_aviso"]]
TIPOS = ("tr", "etp", "edital", "aviso", "ratificacao", "autorizacao")


class EstruturaNaoRevisada(ValueError):
    """O documento não está no dado revisado, ou o dado cita documento que a leitura não achou."""


def assunto(tipo, t, n, estr):
    if tipo == "tr":
        if t == "CONDICOES GERAIS" and n == 1:
            return "objeto"
        for a, r in TR:
            if re.match(r, t):
                return a
    elif tipo == "etp":
        for a, r in ETP:
            if re.match(r, t):
                return a
    else:
        for a, r in ED:
            if re.match(r, t):
                return a
    return None


def slug(t):
    return "_".join(re.sub(r"[^a-z0-9 ]", "", t.lower()).split())[:70].rstrip("_")


def chave_do_documento(x):
    return f"{x['tipo']}/{x['id']}/{x['origem']}"


def carrega(trabalho):
    return json.loads((Path(trabalho) / "secoes.json").read_text())


def conta(x):
    """O documento entra na conta: é de um dos seis tipos, não é de reserva e o CNPJ dele entra."""
    return x["tipo"] in TIPOS and not x["reserva"] and not x.get("fora_por_orgao")


def estruturas(docs):
    """{posição na lista: estrutura ou None}, na ordem do dado revisado. O documento de reserva e o de órgão que não entra
    ficam fora, e o dado revisado dele fica guardado para quando o órgão entrar. A estrutura que fica com um documento só vira
    estrutura própria (None): a seção precisa de 2 documentos para entrar, e o modelo sairia sem seção nenhuma."""
    fora = {chave_do_documento(x) for x in docs if x.get("fora_por_orgao")}
    pos = {chave_do_documento(x): i for i, x in enumerate(docs) if conta(x)}
    lista = [(k, e) for k, e in _R["estrutura_por_documento"]["documentos"] if k not in fora]
    sem_dado = sorted(set(pos) - {k for k, _ in lista})
    sem_documento = sorted({k for k, _ in lista} - set(pos))
    if sem_dado or sem_documento:
        raise EstruturaNaoRevisada(
            f"{len(sem_dado)} documento(s) sem estrutura revisada {sem_dado[:5]} e {len(sem_documento)} citado(s) no "
            f"dado sem documento {sem_documento[:5]}. Rode o montar.py com --grupos e revise revisado_a_mao.json."
        )
    quantos = Counter(e for _, e in lista if e)
    return {pos[k]: (e if e and quantos[e] >= 2 else None) for k, e in lista}


def propostas(docs, corte=0.45):
    """Grupos que a regra propõe, por tipo: [[chave_do_documento, ...], ...], do maior para o menor."""
    R = {}
    for tipo in TIPOS:
        D = [x for x in docs if x["tipo"] == tipo and conta(x)]
        R[tipo] = [[chave_do_documento(D[j]) for j in g] for g in agrupa(D, corte, representantes(D))]
    return R
