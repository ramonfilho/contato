"""A comparação entre fontes: a peça única que procura, numa fonte, a cópia do contrato de outra fonte (15/12/2026).

Palavras do Ramon. Em 12/12/2026 às 16:08:21: "Se é contrato, tem que ficar na mesma tabela dos outros contratos,
diferenciando por fonte." Em 14/12/2026: "Parece que a gente tá falando Minas, Minas, como se alguma coisa fosse ser
feita só para Minas no sistema, o que na minha visão não é verdade." Em 15/12/2026 às 11:04:49: "Independente da fonte,
se o contrato é repetido, não justifica re-classificar ele."

Até 15/12/2026 o comparador morava dentro do leitor do primeiro tribunal (contato/tce_mg.py), com a outra fonte
escrita no SQL, e a fila dele não olhava os contratos suspeitos de produto nosso. Este módulo é o comparador de
qualquer par de fontes. O par (a fonte comparada e a fonte onde a cópia é procurada) é um valor, e a lista dos pares
mora só em PARES, abaixo. Nenhum comando daqui traz o nome de uma fonte.

Entrada: o par e o limite da fatia. Os dois lados saem da tabela comum publicacao, etapa contrato, pelos quatro campos
que toda fonte grava nela: cnpj_orgao, assinada_em, valor_final e objeto. O contrato suspeito de produto nosso é o que
a busca por palavras gravou em contrato_potencial.

O que acontece, em comparar:
1- A fila. Na frente vêm os suspeitos da fonte que ainda não têm resultado para o par. Só com so_suspeitos = false, e
   depois de os suspeitos acabarem, a fatia é completada com o resto dos contratos da fonte, lidos na ordem da chave
   a partir de depois_de (uma janela de tamanho fixo, que pula o contrato já comparado).
2- A busca dos candidatos. O contrato é procurado só no CNPJ do órgão dele e na janela de DIAS_DE_TOLERANCIA dias da
   assinatura dele. A busca anda em blocos de CONTRATOS_POR_BUSCA contratos, um comando por bloco, e as janelas do
   mesmo órgão que se encostam viram uma só. Assim uma fatia com suspeitos de anos diferentes não lê os anos do meio.
3- As réguas, que são as mesmas de 12/12/2026: a assinatura a até 31 dias, e depois o valor dentro de 1% (mesmo_valor)
   ou o objeto com 5 palavras em comum e metade das palavras do texto mais curto (mesmo_objeto). O contrato de órgão
   sem CNPJ não é procurado e recebe orgao_sem_cnpj pelo mesmo caminho. O contrato sem data de assinatura não casa.
4- O tempo. Cada comando tem teto no banco (TETO_DO_COMANDO_MS, e menos quando a chamada já gastou tempo), nenhuma
   busca nova começa depois de SEM_BUSCA_NOVA_DEPOIS_DE_S, e o que não coube fica na fila para a chamada seguinte.
5- A gravação. O resultado de cada contrato vai, numa transação só, direto para a tabela
   comparacao_do_contrato_com_outra_fonte (contato/contrato_entre_fontes.py), que é o único lugar do resultado.

Saída: as contagens da fatia (comparadas, tem, nao_tem, orgao_sem_cnpj, mesmo_valor, mesmo_objeto), quantos contratos
lidos ficaram para a chamada seguinte, quantos suspeitos ainda estão sem resultado (suspeitos_por_comparar) e proxima,
a posição em que o resto da fonte continua (nula quando só os suspeitos andam ou quando o resto acabou).

Quem usa o resultado: a fila do modelo (contato/classificacao_do_contrato.py), que segura o contrato de fonte que está
em PARES até ele ter o resultado de todos os pares da fonte dele, e a conferência de vencimento (contato/situacao.py).
"""
from __future__ import annotations

import datetime as dt
import re
import time
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

import psycopg

from contato import contrato_entre_fontes, db

# A lista dos pares: (a fonte comparada, a fonte onde a cópia é procurada). É o único lugar do sistema que diz qual
# fonte se compara com qual. O leitor de uma fonte nova ganha a comparação com uma linha aqui, e a outra fonte que não
# for a do primeiro par pede um índice por órgão e assinatura como o da migração 0020.
PARES: tuple[tuple[str, str], ...] = (
    ("tce_mg", "pncp"),  # o arquivo do Tribunal de Contas de Minas, procurado no Portal Nacional de Contratações Públicas
)

MAXIMO_POR_CHAMADA = 500
LIMITE_PADRAO = 200           # 200 contratos por chamada, como o relógio de 12/12/2026
CONTRATOS_POR_BUSCA = 50      # contratos em cada comando de busca dos candidatos
DIAS_DE_TOLERANCIA = 31
TOLERANCIA_DE_VALOR = 0.01
PALAVRAS_EM_COMUM = 5
# Os tetos (o incidente de 12/12/2026: chamadas passaram dos 15 s da função do banco, e cada chamada cortada deixava a
# leitura rodando no banco). O statement_timeout corta no banco o comando que passa do teto. O teto de cada comando é o
# menor entre TETO_DO_COMANDO_MS e o que falta para PRAZO_DA_CHAMADA_S, então a chamada inteira termina antes dos 15 s
# da função. Dentro da transação que grava, idle_in_transaction_session_timeout encerra a sessão parada.
TETO_DO_COMANDO_MS = 10_000
MENOR_TETO_MS = 500
PRAZO_DA_CHAMADA_S = 13.0
SEM_BUSCA_NOVA_DEPOIS_DE_S = 6.0
SEM_CONTAGEM_DEPOIS_DE_S = 9.0
TETO_PARADA_NA_TRANSACAO_MS = 3_000

_NOME_DE_FONTE = re.compile(r"^[a-z][a-z0-9_]*$")  # a mesma regra da coluna fonte (migração 0023)
_PALAVRA = re.compile(r"[a-z0-9]{3,}")


class PedidoInvalido(ValueError):
    """O pedido fora da regra: par que não está em PARES, limite fora da faixa ou argumento com o tipo errado."""


def conferir_os_pares(pares: Sequence[tuple[str, str]]) -> None:
    """Levanta PedidoInvalido se algum par da lista não puder ir para a tabela da comparação."""
    for par in pares:
        if len(par) != 2 or not all(isinstance(nome, str) and _NOME_DE_FONTE.fullmatch(nome) for nome in par):
            raise PedidoInvalido(f"par fora da regra do nome de fonte: {par!r}")
        if par[0] == par[1]:
            raise PedidoInvalido(f"a fonte não se compara com ela mesma: {par!r}")
    if len(set(pares)) != len(pares):
        raise PedidoInvalido("par repetido na lista de pares")


def colunas_dos_pares() -> tuple[list[str], list[str]]:
    """A lista de pares em duas colunas alinhadas (as fontes comparadas e as fontes procuradas), para entrar como
    parâmetro num comando. Quem pergunta "esta fonte se compara?" lê daqui, e não da tabela da comparação."""
    return [fonte for fonte, _ in PARES], [outra for _, outra in PARES]


# ---------------------------------------------------------------------------------------------------------
# As réguas, as mesmas de 12/12/2026 (vieram de contato/tce_mg.py sem mudar de conteúdo).


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _data_iso(texto: Any) -> dt.date | None:
    if not isinstance(texto, str) or len(texto) != 10:
        return None
    try:
        return dt.date.fromisoformat(texto)
    except ValueError:
        return None


def palavras(texto: str | None) -> set[str]:
    """As palavras de 3 letras ou mais do texto, sem acento e em minúsculas."""
    return set(_PALAVRA.findall(_sem_acento(texto or "").lower()))


def objetos_parecidos(a: str | None, b: str | None) -> bool:
    """A régua B: pelo menos PALAVRAS_EM_COMUM em comum e metade das palavras do texto mais curto."""
    pa, pb = palavras(a), palavras(b)
    if not pa or not pb:
        return False
    comum = len(pa & pb)
    return comum >= PALAVRAS_EM_COMUM and comum * 2 >= min(len(pa), len(pb))


def valores_parecidos(a: float | None, b: float | None) -> bool:
    """A régua A: a diferença dentro de TOLERANCIA_DE_VALOR do maior dos dois."""
    if a is None or b is None:
        return False
    a, b = float(a), float(b)
    maior = max(abs(a), abs(b))
    return abs(a - b) <= TOLERANCIA_DE_VALOR * maior if maior else True


def casar(contrato: Mapping[str, Any], candidatos: Sequence[Mapping[str, Any]]) -> tuple[str, str] | None:
    """A chave do candidato que é a cópia do contrato, e a régua que casou. O contrato e os candidatos trazem os campos
    da tabela comum (assinada_em, valor_final, objeto), e os candidatos já são do mesmo CNPJ. A régua A (mesmo_valor)
    vem antes da régua B (mesmo_objeto), e dentro de cada uma vale a assinatura mais próxima."""
    assinatura = _data_iso(contrato.get("assinada_em"))
    if assinatura is None:
        return None
    perto = []
    for c in candidatos:
        data = _data_iso(c.get("assinada_em"))
        if data is None:
            continue
        dias = abs((data - assinatura).days)
        if dias <= DIAS_DE_TOLERANCIA:
            perto.append((dias, c))
    perto.sort(key=lambda item: item[0])
    for dias, c in perto:
        if valores_parecidos(contrato.get("valor_final"), c.get("valor_final")):
            return str(c["chave_origem"]), "mesmo_valor"
    for dias, c in perto:
        if objetos_parecidos(contrato.get("objeto"), c.get("objeto")):
            return str(c["chave_origem"]), "mesmo_objeto"
    return None


# ---------------------------------------------------------------------------------------------------------
# A fila, a busca dos candidatos e a gravação. A fonte e a outra fonte entram sempre como valor.

_T = contrato_entre_fontes.TABELA
_CAMPOS_DO_CONTRATO = "p.chave_origem, p.cnpj_orgao, p.assinada_em, p.valor_final, p.objeto"


def _sem_resultado(linha: str) -> str:
    """O contrato da linha de apelido `linha` ainda não tem resultado para o par."""
    return (f"NOT EXISTS (SELECT 1 FROM {_T} v WHERE v.fonte = {linha}.fonte AND v.chave_origem = {linha}.chave_origem "
            "AND v.outra_fonte = %(outra_fonte)s::text)")


# Os suspeitos da fonte, na ordem da chave. A leitura parte de contrato_potencial pela chave primária dela (fonte,
# chave_origem, produto), e o contrato com dois produtos sai uma vez só. {filtro} deixa só os que estão sem resultado.
_SUSPEITOS = (
    f"SELECT {_CAMPOS_DO_CONTRATO} FROM (SELECT DISTINCT m.chave_origem FROM contrato_potencial m "
    "WHERE m.fonte = %(fonte)s::text AND m.chave_origem > %(depois_de)s::text {filtro}) s "
    "JOIN publicacao p ON p.fonte = %(fonte)s::text AND p.chave_origem = s.chave_origem "
    "WHERE p.etapa = 'contrato' ORDER BY p.chave_origem LIMIT %(limite)s::integer"
)
_SUSPEITOS_POR_COMPARAR = (
    "SELECT COUNT(DISTINCT m.chave_origem) FROM contrato_potencial m "
    "JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem "
    f"WHERE m.fonte = %(fonte)s::text AND p.etapa = 'contrato' AND {_sem_resultado('m')}"
)
# O resto da fonte: uma janela de tamanho fixo na ordem da chave primária da publicacao. O comando lê sempre limite
# linhas, com ou sem resultado, e por isso não passa por todos os contratos já comparados para achar os que faltam.
_JANELA = (
    f"SELECT {_CAMPOS_DO_CONTRATO}, EXISTS (SELECT 1 FROM {_T} v WHERE v.fonte = p.fonte "
    "AND v.chave_origem = p.chave_origem AND v.outra_fonte = %(outra_fonte)s::text) AS ja_comparado "
    "FROM publicacao p WHERE p.fonte = %(fonte)s::text AND p.etapa = 'contrato' "
    "AND p.chave_origem > %(depois_de)s::text ORDER BY p.chave_origem LIMIT %(limite)s::integer"
)
# Os candidatos de um bloco de contratos: os contratos da outra fonte do mesmo CNPJ, assinados dentro da janela de cada
# um. {outra_fonte} entra no texto como valor entre aspas, já conferido contra PARES e contra a regra do nome de fonte:
# com o valor no texto o banco consegue usar o índice parcial dos contratos daquela fonte por órgão e assinatura (o da
# migração 0020 serve o Portal), o que ele não faz quando a fonte chega como parâmetro de um comando preparado.
_CANDIDATOS = (
    "SELECT c.chave_origem, c.cnpj_orgao, c.assinada_em, c.valor_final, c.objeto "
    "FROM unnest(%(cnpjs)s::text[], %(de)s::text[], %(ate)s::text[]) AS j(cnpj, de, ate) "
    "JOIN publicacao c ON c.cnpj_orgao = j.cnpj AND c.assinada_em >= j.de AND c.assinada_em <= j.ate "
    "WHERE c.fonte = {outra_fonte} AND c.etapa = 'contrato'"
)


def consulta_dos_candidatos(outra_fonte: str) -> str:
    """O comando da busca dos candidatos, com a outra fonte escrita como valor."""
    if not isinstance(outra_fonte, str) or not _NOME_DE_FONTE.fullmatch(outra_fonte):
        raise PedidoInvalido("outra_fonte fora da regra do nome de fonte")
    return _CANDIDATOS.format(outra_fonte=f"'{outra_fonte}'")


def janelas(contratos: Sequence[Mapping[str, Any]]) -> list[tuple[str, str, str]]:
    """As janelas de busca de um bloco: (CNPJ do órgão, de, até), com DIAS_DE_TOLERANCIA dias para cada lado da
    assinatura de cada contrato. As janelas do mesmo órgão que se encostam viram uma só, e as que não se encostam
    ficam separadas, sem ler o período entre elas. O contrato sem CNPJ ou sem data não gera janela."""
    folga = dt.timedelta(days=DIAS_DE_TOLERANCIA)
    por_orgao: dict[str, list[tuple[dt.date, dt.date]]] = {}
    for contrato in contratos:
        data = _data_iso(contrato.get("assinada_em"))
        if contrato.get("cnpj_orgao") and data is not None:
            por_orgao.setdefault(contrato["cnpj_orgao"], []).append((data - folga, data + folga))
    saida = []
    for cnpj in sorted(por_orgao):
        intervalos = sorted(por_orgao[cnpj])
        de, ate = intervalos[0]
        for inicio, fim in intervalos[1:]:
            if inicio <= ate:
                ate = max(ate, fim)
            else:
                saida.append((cnpj, de.isoformat(), ate.isoformat()))
                de, ate = inicio, fim
        saida.append((cnpj, de.isoformat(), ate.isoformat()))
    return saida


class _Tempo:
    """O tempo de uma chamada: quanto já gastou, e o teto que cada comando recebe no banco."""

    def __init__(self, con: db.Conexao, relogio):
        self.con, self.relogio, self.inicio = con, relogio, relogio()

    def gasto(self) -> float:
        return self.relogio() - self.inicio

    def por_o_teto(self) -> None:
        falta_ms = int((PRAZO_DA_CHAMADA_S - self.gasto()) * 1000)
        self.con.execute(f"SET statement_timeout = {max(MENOR_TETO_MS, min(TETO_DO_COMANDO_MS, falta_ms))}")

    def ler(self, consulta: str, valores: Mapping[str, Any]) -> list[dict]:
        self.por_o_teto()
        return [dict(zip(linha.keys(), linha)) for linha in self.con.execute(consulta, valores).fetchall()]


def _contagem_vazia() -> dict:
    return {"comparadas": 0, **{r: 0 for r in contrato_entre_fontes.RESULTADOS},
            **{r: 0 for r in contrato_entre_fontes.REGRAS}, "ficaram_para_a_proxima": 0}


def _comparar_o_par(con: db.Conexao, tempo: _Tempo, fonte: str, outra_fonte: str, limite: int,
                    depois_de: str | None, so_suspeitos: bool, refazer: bool) -> dict:
    """Uma fatia de um par. Com limite zero só conta os suspeitos que faltam."""
    valores = {"fonte": fonte, "outra_fonte": outra_fonte, "depois_de": depois_de or "", "limite": limite}
    contagem = _contagem_vazia()
    com_posicao = refazer or not so_suspeitos  # a chamada anda por posição (depois_de) e devolve proxima
    fila: list[tuple[dict, bool, bool]] = []    # (o contrato, veio da leitura por posição, pular sem comparar)
    cheia = False
    if limite > 0 and refazer:
        lidos = tempo.ler(_SUSPEITOS.format(filtro="") if so_suspeitos else _JANELA, valores)
        fila = [(contrato, True, False) for contrato in lidos]
        cheia = len(lidos) == limite
    elif limite > 0:
        pendentes = tempo.ler(_SUSPEITOS.format(filtro="AND " + _sem_resultado("m")), {**valores, "depois_de": ""})
        fila = [(contrato, False, False) for contrato in pendentes]
        vagas = limite - len(pendentes)
        if not so_suspeitos and vagas > 0:  # o resto da fonte só entra quando os suspeitos não enchem a fatia
            na_frente = {contrato["chave_origem"] for contrato in pendentes}
            janela = tempo.ler(_JANELA, {**valores, "limite": vagas})
            fila += [(contrato, True, bool(contrato["ja_comparado"]) or contrato["chave_origem"] in na_frente)
                     for contrato in janela]
            cheia = len(janela) == vagas
        elif not so_suspeitos:
            cheia = True  # os suspeitos encheram a fatia, e o resto continua de onde estava
    agora = db.agora_iso()
    linhas: list[dict] = []
    andou_ate = depois_de or ""
    julgados = 0
    cortou = False
    for inicio in range(0, len(fila), CONTRATOS_POR_BUSCA):
        bloco = fila[inicio:inicio + CONTRATOS_POR_BUSCA]
        a_buscar = janelas([contrato for contrato, _, pular in bloco if not pular])
        candidatos: dict[str, list[dict]] = {}
        if a_buscar:
            if tempo.gasto() >= SEM_BUSCA_NOVA_DEPOIS_DE_S:
                cortou = True
                break
            achados = tempo.ler(consulta_dos_candidatos(outra_fonte),
                                {"cnpjs": [j[0] for j in a_buscar], "de": [j[1] for j in a_buscar],
                                 "ate": [j[2] for j in a_buscar]})
            for candidato in achados:
                candidatos.setdefault(candidato["cnpj_orgao"], []).append(candidato)
        for contrato, por_posicao, pular in bloco:
            julgados += 1
            if por_posicao:
                andou_ate = contrato["chave_origem"]
            if pular:
                continue
            chave = regra = None
            if not contrato["cnpj_orgao"]:
                resultado = contrato_entre_fontes.ORGAO_SEM_CNPJ
            else:
                casou = casar(contrato, candidatos.get(contrato["cnpj_orgao"], []))
                resultado = contrato_entre_fontes.TEM if casou else contrato_entre_fontes.NAO_TEM
                if casou:
                    chave, regra = casou
                    contagem[regra] += 1
            contagem[resultado] += 1
            linhas.append({"fonte": fonte, "chave_origem": contrato["chave_origem"], "outra_fonte": outra_fonte,
                           "resultado": resultado, "chave_origem_na_outra_fonte": chave, "regra_que_casou": regra,
                           "comparado_em": agora})
    contagem["comparadas"] = len(linhas)
    contagem["ficaram_para_a_proxima"] = sum(1 for _, _, pular in fila[julgados:] if not pular)
    if linhas:
        tempo.por_o_teto()
        with db.escrever(con), con.cursor() as cursor:
            con.execute(f"SET LOCAL idle_in_transaction_session_timeout = {int(TETO_PARADA_NA_TRANSACAO_MS)}")
            contrato_entre_fontes.gravar(cursor, linhas)
    por_comparar = None
    if tempo.gasto() < SEM_CONTAGEM_DEPOIS_DE_S:
        try:
            tempo.por_o_teto()
            por_comparar = int(con.execute(_SUSPEITOS_POR_COMPARAR, valores).fetchone()[0])
        except psycopg.errors.QueryCanceled:  # a contagem não coube no teto: o resultado já está gravado
            por_comparar = None
    proxima = andou_ate if com_posicao and (cortou or cheia) else None
    return {"fonte": fonte, "outra_fonte": outra_fonte, **contagem, "suspeitos_por_comparar": por_comparar,
            "proxima": proxima}


def comparar(con: db.Conexao, fonte: Any = None, outra_fonte: Any = None, *, limite: Any = None,
             depois_de: Any = None, so_suspeitos: Any = True, refazer: Any = False,
             relogio=time.monotonic) -> dict:
    """Compara uma fatia de contratos de uma fonte com os contratos da outra fonte do par e grava o resultado de cada
    um na tabela da comparação.

    Sem fonte e sem outra_fonte, a chamada passa por todos os pares de PARES, na ordem da lista, dentro do mesmo
    limite e do mesmo tempo (é a chamada do relógio). Com as duas, só aquele par, que tem de estar em PARES.

    limite é quantos contratos a fatia lê (até MAXIMO_POR_CHAMADA, padrão LIMITE_PADRAO). Com so_suspeitos = true, que
    é o padrão, só os suspeitos de produto nosso sem resultado entram, a chamada seguinte pega os que continuam sem
    resultado, e proxima volta nula. Com so_suspeitos = false os suspeitos continuam na frente, e a fatia é completada
    com o resto dos contratos da fonte depois de depois_de: proxima é a posição da chamada seguinte, ou nula quando o
    resto acabou. Com refazer = true a fatia anda por posição e compara de novo o contrato que já tem resultado.
    depois_de, so_suspeitos = false e refazer pedem o par.

    Devolve as contagens somadas, suspeitos_por_comparar (nulo quando a contagem não coube no tempo), proxima e
    por_par, com as mesmas contagens de cada par. O teto de cada comando volta ao padrão da sessão no fim, mesmo
    quando um comando é cortado."""
    conferir_os_pares(PARES)
    if (fonte is None) != (outra_fonte is None):
        raise PedidoInvalido("fonte e outra_fonte vêm juntas, ou nenhuma das duas")
    if limite is not None and (isinstance(limite, bool) or not isinstance(limite, int)
                               or not 1 <= limite <= MAXIMO_POR_CHAMADA):
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_POR_CHAMADA}")
    if depois_de is not None and not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser a chave em texto, ou nulo")
    if not isinstance(so_suspeitos, bool) or not isinstance(refazer, bool):
        raise PedidoInvalido("so_suspeitos e refazer têm de ser true ou false")
    if fonte is None:
        if depois_de is not None or not so_suspeitos or refazer:
            raise PedidoInvalido("depois_de, so_suspeitos = false e refazer pedem fonte e outra_fonte")
        escolhidos = list(PARES)
    elif (fonte, outra_fonte) not in PARES:
        raise PedidoInvalido(f"o par {fonte!r} e {outra_fonte!r} não está na lista de pares da comparação")
    else:
        escolhidos = [(fonte, outra_fonte)]
    resta = limite or LIMITE_PADRAO
    tempo = _Tempo(con, relogio)
    por_par = []
    try:
        for a_fonte, a_outra in escolhidos:
            do_par = _comparar_o_par(con, tempo, a_fonte, a_outra, max(resta, 0), depois_de, so_suspeitos, refazer)
            resta -= do_par["comparadas"] + do_par["ficaram_para_a_proxima"]
            por_par.append(do_par)
    finally:
        if not con.closed:
            con.execute("RESET statement_timeout")
    total = _contagem_vazia()
    for do_par in por_par:
        for campo in total:
            total[campo] += do_par[campo]
    faltam = [do_par["suspeitos_por_comparar"] for do_par in por_par]
    return {**total, "suspeitos_por_comparar": None if None in faltam else sum(faltam),
            "proxima": por_par[0]["proxima"] if len(por_par) == 1 else None, "por_par": por_par}
