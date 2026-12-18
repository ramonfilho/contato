"""Os candidatos da linha do plano anual, por palavras e valor, sem prova escrita (item 9 do sistema 1, pacote 3b, 18/12/2026).

Para que serve: a linha do plano que nenhum edital cita (a Saúde, a obra e a merenda da amostra) precisa de uma lista curta de compras e
contratos que podem tê-la atendido, para o painel mostrar "em dúvida, com candidato" e para a leitura do modelo (pacote 4) ter por onde
começar. Aqui o programa só ordena. Nada desta peça é ligação confirmada: toda linha gravada é `situacao = 'duvida'` e `como = 'comparacao'`.
Só a prova escrita (contato/ligacao_pela_prova.py: o edital, o grupo e a chave da compra) vira "certa".

Entrada: as linhas vivas do plano com a secretaria (a do cadastro, lida do PDF, ou a do portal), as compras não canceladas e os contratos
que ninguém absorveu, no formato Alvo de contato/ligacao_do_plano.py, e o que a prova escrita já ligou.
Processamento, por linha e por alvo do mesmo órgão cliente:
1- Sai quem tem outra secretaria (nenhuma palavra do nome em comum). Nome vazio ou genérico ("Unidade Única") não tira nem prova nada.
2- Precisa de palavra em comum entre o texto da linha (descrição, classe e grupo) e o objeto: 1 palavra quando a secretaria é a mesma, 2
   quando ela é desconhecida ou só parecida. Sem isso qualquer compra serviria de candidata de qualquer linha.
3- Valor e ano NÃO cortam mais (a régua da entrada 1099 cortava em 110% do valor, e o papel higiênico do pregão 006/2026 vale 2,6 vezes a
   linha 125 do plano, entrada 1100 e desenho 1.2 item 5 e 6). Eles só ordenam, junto com a secretaria, as palavras e a data.
4- Ordem: grau "provavel" (a secretaria é a mesma e o valor é igual com 1 real de folga, ou o texto é forte com 3 palavras ou mais) antes de
   "candidato" (o resto), depois os pontos (secretaria, texto forte, valor a 1%, data a 120 dias), o ano igual, as palavras em comum, a
   cobertura das palavras da linha e a proximidade do valor.
5- A linha que já tem compra (ou contrato) certo pela prova não recebe candidato desse tipo. Cada linha guarda até MAXIMO_POR_TIPO (5)
   candidatos de cada tipo.
Saída: uma Candidato por linha e alvo, com o grau, a posição na lista e o que foi comparado, no motivo. A gravação usa a tabela
ligacao_do_plano_anual com `como = 'comparacao'`, sem DELETE: o candidato que a rodada de hoje não traz mais fica com `vigente` falso, e a
segunda rodada seguida muda 0 linhas.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from contato import db
from contato import ligacao_do_plano as base
from contato.comparacao_entre_fontes import valores_parecidos
from contato.ligacao_do_plano import Alvo

COMO = "comparacao"
SITUACAO = "duvida"             # nunca "certa": a certa só nasce da prova escrita
GRAUS = ("provavel", "candidato")
MAXIMO_POR_TIPO = base.MAXIMO_POR_TIPO
PALAVRAS_COM_SECRETARIA_IGUAL = 2   # uma palavra solta ('tecnico', 'equipamento') sozinha só vale com o valor a 1%
PALAVRAS_SEM_SECRETARIA_IGUAL = 2
AVISO = "sem prova escrita: candidato para o setor ou o modelo conferir, nunca ligação confirmada"


@dataclass
class Candidato:
    id_pca: str
    numero_item: int
    tipo_alvo: str
    chave_alvo: str
    fonte_do_alvo: str
    grau: str                     # "provavel" ou "candidato"
    pontos: int                   # secretaria, texto forte, valor a 1% e data, de 0 a 4
    posicao: int                  # 1 é o melhor da linha neste tipo
    motivo: dict = field(default_factory=dict)


@dataclass
class ResultadoDosCandidatos:
    candidatos: list[Candidato] = field(default_factory=list)

    def linhas_com_candidato(self) -> set[tuple[str, int]]:
        return {(c.id_pca, c.numero_item) for c in self.candidatos}

    def contar(self) -> dict[str, int]:
        saida: dict[str, int] = defaultdict(int)
        for c in self.candidatos:
            saida[f"{c.tipo_alvo}_{c.grau}"] += 1
        saida["linhas_com_candidato"] = len(self.linhas_com_candidato())
        return dict(saida)


@lru_cache(maxsize=20000)
def _secretaria(a: str | None, b: str | None) -> str:
    return base.comparar_secretarias(a, b)


def _distancia_do_valor(valor_da_linha: float | None, valor_do_alvo: float | None) -> float:
    """Quanto o valor do alvo fica longe do da linha, em casas de 10 (0 é igual). Sem um dos valores, a pior distância."""
    if not valor_da_linha or not valor_do_alvo or valor_da_linha <= 0 or valor_do_alvo <= 0:
        return 99.0
    return abs(math.log10(valor_do_alvo / valor_da_linha))


def _comparar(linha: Mapping[str, Any], raizes_da_linha: set[str], alvo: Alvo, raizes_do_alvo: set[str]) -> tuple | None:
    secretaria = _secretaria(linha.get("unidade_requisitante"), alvo.unidade)
    if secretaria == "outra":
        return None
    em_comum = raizes_da_linha & raizes_do_alvo
    minimo = PALAVRAS_COM_SECRETARIA_IGUAL if secretaria == "mesma" else PALAVRAS_SEM_SECRETARIA_IGUAL
    valor_perto = valores_parecidos(linha.get("valor_total"), alvo.valor)
    if len(em_comum) < minimo and not (secretaria == "mesma" and valor_perto and em_comum):
        return None
    if secretaria != "mesma" and not valor_perto:
        return None   # sem a secretaria confirmada, só o valor a 1% sustenta o candidato (nos dados de Contagem, palavras sozinhas acertaram 3 de 20)
    cobertura = len(em_comum) / len(raizes_da_linha)
    valor_da_linha = linha.get("valor_total")
    dias = base._dias_entre(linha.get("data_desejada"), alvo.data)
    mesma = secretaria == "mesma"
    valor_igual = bool(valor_da_linha and alvo.valor and abs(valor_da_linha - alvo.valor) <= base.REAIS_DO_VALOR_IGUAL)
    texto_forte = cobertura >= base.COBERTURA_PARA_SER_CERTA and len(em_comum) >= base.PALAVRAS_PARA_SER_CERTA
    data_proxima = dias is not None and dias <= base.DIAS_DE_DATA_PROXIMA
    ano_do_alvo = base._ano_de(alvo.data)
    ano_igual = ano_do_alvo == linha["ano"]
    provavel = mesma and (valor_igual or (texto_forte and len(em_comum) >= base.PALAVRAS_SO_PELO_TEXTO))
    pontos = int(mesma + texto_forte + valor_perto + data_proxima)
    distancia = _distancia_do_valor(valor_da_linha, alvo.valor)
    motivo: dict[str, Any] = {
        "regra": COMO, "prova_escrita": False, "aviso": AVISO, "grau": "provavel" if provavel else "candidato",
        "secretaria": secretaria, "palavras_em_comum": sorted(em_comum), "cobertura": round(cobertura, 2),
        "valor_da_linha": valor_da_linha, "valor_do_alvo": alvo.valor, "valor_igual": valor_igual, "valor_a_1_porcento": valor_perto,
        "razao_do_valor": round(alvo.valor / valor_da_linha, 2) if valor_da_linha and alvo.valor else None,
        "ano_da_linha": linha["ano"], "ano_do_alvo": ano_do_alvo, "dias_da_data_desejada": dias,
    }
    ordem = (provavel, pontos, ano_igual, len(em_comum), cobertura, -distancia)
    return ordem, ("provavel" if provavel else "candidato"), pontos, motivo


def candidatar(linhas: Sequence[Mapping[str, Any]], compras: Iterable[Alvo], contratos: Iterable[Alvo],
               ligadas_pela_prova: Iterable[tuple[str, int, str, str, str, str]] = ()) -> ResultadoDosCandidatos:
    """Os candidatos de cada linha. `ligadas_pela_prova` são as (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao) que a prova
    escrita já ligou: a linha com ligação certa de um tipo não recebe candidato desse tipo, e o alvo que a prova já ligou não vira candidato."""
    ligadas = {(i, n, t, c, f) for i, n, t, c, f, _ in ligadas_pela_prova}
    ja_certas = {(i, n, t) for i, n, t, _, _, situacao in ligadas_pela_prova if situacao == "certa"}
    alvos = [(a, base.raizes_do_texto(a.objeto)) for a in (*compras, *contratos)]
    alvos = [(a, r) for a, r in alvos if r]
    resultado = ResultadoDosCandidatos()
    for linha in linhas:
        raizes = base.raizes_do_texto(base._texto_da_linha(linha))
        if not raizes:
            continue
        por_tipo: dict[str, list[tuple]] = defaultdict(list)
        for alvo, raizes_do_alvo in alvos:
            if (linha["id_pca"], linha["numero_item"], alvo.tipo) in ja_certas or (
                    linha["id_pca"], linha["numero_item"], alvo.tipo, alvo.chave, alvo.fonte) in ligadas:
                continue
            achado = _comparar(linha, raizes, alvo, raizes_do_alvo)
            if achado is not None:
                por_tipo[alvo.tipo].append((achado, alvo))
        for tipo in base.TIPOS:
            melhores = sorted(por_tipo.get(tipo, []), key=lambda x: (x[0][0], x[1].chave), reverse=True)
            for posicao, ((_, grau, pontos, motivo), alvo) in enumerate(melhores[:MAXIMO_POR_TIPO], start=1):
                resultado.candidatos.append(Candidato(linha["id_pca"], linha["numero_item"], tipo, alvo.chave, alvo.fonte, grau,
                                                      pontos, posicao, {**motivo, "posicao": posicao}))
    resultado.candidatos.sort(key=lambda c: (c.id_pca, c.numero_item, c.tipo_alvo, c.posicao))
    return resultado


# ---------------------------------------------------------------------------------------------------------
# O banco do piloto.

def ler_linhas(con: db.Conexao, cnpj: str) -> list[dict]:
    """As linhas vivas do plano do órgão, de todos os anos, com a secretaria do cadastro (lida do PDF) quando existe e senão a do portal."""
    consulta = (
        "SELECT i.id_pca, i.numero_item, i.ano, COALESCE(s.nome, NULLIF(TRIM(i.unidade_requisitante), '')) AS unidade_requisitante, "
        "i.descricao, i.classe_nome, i.grupo_contratacao, i.valor_total, i.data_desejada "
        "FROM item_do_plano_anual i LEFT JOIN secretaria_do_item_do_plano si ON si.id_pca = i.id_pca AND si.numero_item = i.numero_item "
        "LEFT JOIN secretaria s ON s.id = si.secretaria_id "
        "WHERE i.cnpj_orgao = %s AND i.retirado_em IS NULL ORDER BY i.id_pca, i.numero_item")
    nomes = ("id_pca", "numero_item", "ano", "unidade_requisitante", "descricao", "classe_nome", "grupo_contratacao", "valor_total", "data_desejada")
    with db.escrever(con):   # o cadastro de secretarias tem regra de acesso por linha, e a carga diz quem é dentro da transação
        con.execute("SELECT set_config('app.papel', 'carga', true)")
        return [dict(zip(nomes, tuple(r))) for r in con.execute(consulta, (cnpj,)).fetchall()]


def ler_compras(con: db.Conexao) -> list[Alvo]:
    """Todas as compras não canceladas do banco (o banco do piloto só tem as dos órgãos do cliente)."""
    campos = ("chave_origem", "unidade", "objeto", "valor_final", "valor_estimado", "publicada_em")
    linhas = con.execute(f"SELECT {', '.join(campos)} FROM compra_publicada_do_orgao WHERE cancelada = 0 ORDER BY chave_origem").fetchall()
    return [base.alvo_da_compra(dict(zip(campos, tuple(r)))) for r in linhas]


def ler_contratos(con: db.Conexao) -> list[Alvo]:
    """Os contratos de qualquer fonte que ninguém absorveu e não foram cancelados."""
    linhas = con.execute(
        "SELECT fonte, chave_origem, secretaria, objeto, valor, assinada_em, chave_da_compra FROM contrato_do_cliente "
        "WHERE cancelada = 0 AND absorvido_por_fonte IS NULL ORDER BY fonte, chave_origem").fetchall()
    return [Alvo("contrato", r[1], r[0], r[2], r[3], r[4], r[5], r[6] or None) for r in (tuple(x) for x in linhas)]


def ler_ligadas_pela_prova(con: db.Conexao, cnpj: str) -> list[tuple[str, int, str, str, str, str]]:
    """O que a comparação não volta a propor: o par com prova escrita e o par que a leitura por secretaria já julgou, aceito ou descartado."""
    return [(r[0], int(r[1]), r[2], r[3], r[4], r[5]) for r in (tuple(x) for x in con.execute(
        "SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo, l.situacao FROM ligacao_do_plano_anual l "
        "JOIN item_do_plano_anual i ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND "
        "((l.vigente AND l.como IN ('edital', 'grupo', 'identificador')) OR l.como = 'modelo')", (cnpj,)).fetchall())]


@dataclass
class ResultadoDaGravacao:
    gravadas: int
    mudadas: int
    aposentadas: int


def gravar(con: db.Conexao, cnpj: str, resultado: ResultadoDosCandidatos, agora: str | None = None) -> ResultadoDaGravacao:
    """Grava por INSERT ... ON CONFLICT UPDATE e aposenta (vigente = falso) o candidato que a rodada de hoje não traz mais. Sem DELETE.
    Mexe só nas linhas com como = 'comparacao'. Repetir com o mesmo dado muda 0 linhas."""
    from contato.banco_do_piloto import agora_iso
    agora = agora or agora_iso()
    mudadas = 0
    with db.escrever(con):
        antes = {tuple(r[:5]): (r[5], r[6], r[7], r[8]) for r in (tuple(x) for x in con.execute(
            "SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo, l.situacao, l.pontos, l.motivo, l.vigente "
            "FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item "
            "WHERE i.cnpj_orgao = %s AND l.como = 'comparacao'", (cnpj,)).fetchall())}
        mantidas = set()
        for c in resultado.candidatos:
            chave = (c.id_pca, c.numero_item, c.tipo_alvo, c.chave_alvo, c.fonte_do_alvo)
            mantidas.add(chave)
            motivo = json.dumps(c.motivo, ensure_ascii=False, sort_keys=True)
            if antes.get(chave) == (SITUACAO, c.pontos, motivo, True):
                continue
            mudadas += 1
            con.execute(
                "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, "
                "motivo, vigente, calculada_em) VALUES (%s, %s, %s, %s, %s, 'duvida', 'comparacao', %s, %s, TRUE, %s) "
                "ON CONFLICT (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo) DO UPDATE SET situacao = 'duvida', "
                "como = 'comparacao', pontos = EXCLUDED.pontos, motivo = EXCLUDED.motivo, vigente = TRUE, calculada_em = EXCLUDED.calculada_em "
                "WHERE ligacao_do_plano_anual.como = 'comparacao'",
                (*chave, c.pontos, motivo, agora))
        aposentadas = 0
        for chave, (_, _, _, vigente) in antes.items():
            if chave not in mantidas and vigente:
                aposentadas += con.execute(
                    "UPDATE ligacao_do_plano_anual SET vigente = FALSE, calculada_em = %s WHERE id_pca = %s AND numero_item = %s "
                    "AND tipo_alvo = %s AND chave_alvo = %s AND fonte_do_alvo = %s AND como = 'comparacao'", (agora, *chave)).rowcount
    return ResultadoDaGravacao(len(resultado.candidatos), mudadas, aposentadas)


def candidatar_e_gravar(con: db.Conexao, cnpj: str, agora: str | None = None) -> tuple[ResultadoDosCandidatos, ResultadoDaGravacao]:
    todos = ler_linhas(con, cnpj)
    resultado = candidatar(todos, ler_compras(con), ler_contratos(con), ler_ligadas_pela_prova(con, cnpj))
    return resultado, gravar(con, cnpj, resultado, agora)


def candidatos_da_linha(con: db.Conexao, id_pca: str, numero_item: int) -> dict:
    """Só lê: os candidatos vigentes de uma linha do plano, do melhor para o pior, cada um com o que foi comparado."""
    linhas = con.execute(
        "SELECT tipo_alvo, chave_alvo, fonte_do_alvo, pontos, motivo FROM ligacao_do_plano_anual "
        "WHERE id_pca = %s AND numero_item = %s AND vigente AND como = 'comparacao' ORDER BY tipo_alvo, chave_alvo",
        (id_pca, numero_item)).fetchall()
    candidatos = [{"tipo_alvo": r[0], "chave_alvo": r[1], "fonte_do_alvo": r[2], "pontos": r[3], "motivo": json.loads(r[4])}
                  for r in (tuple(x) for x in linhas)]
    candidatos.sort(key=lambda c: (c["tipo_alvo"], c["motivo"].get("posicao", 99)))
    return {"id_pca": id_pca, "numero_item": numero_item, "situacao": SITUACAO, "candidatos": candidatos}
