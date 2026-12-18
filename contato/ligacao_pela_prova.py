"""A ligação da linha do plano anual à compra e ao contrato só pela prova escrita (item 9 do sistema 1, pacote 3, 18/12/2026).

Para que serve: o painel do plano por secretaria (item 10) precisa saber, para cada linha do plano, qual compra e qual contrato a
atendem. Aqui só entra ligação que tem prova: o trecho do edital que cita a linha, o código do grupo de contratação, ou a chave da
compra que o contrato traz. Linha sem prova fica sem ligação e nunca recebe palpite (comparação de palavras e valor, e o modelo de
IA, são o pacote 3b e o 4, e esta peça não os chama).

Entrada (tudo já gravado no banco do piloto, nada de rede nem de modelo):
- as linhas vivas do plano (item_do_plano_anual) com a classe e o código do grupo de cada uma,
- as citações que o leitor de documentos achou nos editais (referencia_ao_plano_na_compra, só as vigentes),
- as compras não canceladas do órgão (compra_publicada_do_orgao),
- os contratos do cliente que ninguém absorveu (contrato_do_cliente), com a chave da compra (migração 0009).
Processamento, em três regras, na ordem:
1- "edital": a citação traz o identificador do plano (como "18715508000131-0-000001/2026") e os itens. A linha que o plano dá a cada
   item citado liga à compra. O ano do plano pode ser qualquer um (entrada 1100 do registro de decisões). É "certa" quando todo
   código que o edital cita (classe e/ou grupo) bate com o da linha, e "dúvida" quando um código não bate ou o edital não cita
   nenhum para conferir. Item que o plano citado não tem, ou plano que o banco ainda não leu, não liga nada.
2- "grupo": a citação traz só o código do grupo (como "24-2025", o "Identificador da Futura Contratação"). O portal define o grupo
   como o conjunto de linhas que vira uma compra, então a compra liga a todas as linhas daquele grupo no plano do ano do código (ou
   no plano que o edital cita). É "certa".
3- "identificador": o contrato que traz a chave da compra (numeroControlePncpCompra, gravada em contrato_do_cliente.chave_da_compra)
   leva as mesmas linhas da compra, com a mesma situação. A cópia de outra fonte que a deduplicação absorveu empresta a chave ao
   contrato principal quando ele não tem a dele.
Saída: uma Prova por ligação, com a regra, o documento (compra, arquivo e ordem da citação), as frases do edital e o código
conferido. Toda ligação desta peça guarda a prova na coluna `prova` da tabela ligacao_do_plano_anual (migração 0010), e o banco recusa a linha
de "edital" ou "grupo" sem ela (a de "identificador" leva a prova pelo código, e o teste confere). A gravação não usa DELETE (o papel da nuvem não tem): a ligação que a prova de hoje não sustenta mais
fica com `vigente` = falso.
"""
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contato import db

COMO_DA_PROVA = ("edital", "grupo", "identificador")
PONTOS_DA_CERTA = 4       # a mesma escala 0 a 4 da comparação: prova escrita e conferida é o máximo
PONTOS_DA_DUVIDA = 2      # a prova existe, mas um código não bate ou falta código para conferir
MAXIMO_DA_FRASE = 400


@dataclass(frozen=True)
class Citacao:
    """Uma citação vigente de linha do plano, como o leitor de documentos gravou."""
    chave_compra: str
    sequencial_documento: int
    ordem: int
    id_pca: str | None
    ano_do_plano: int | None
    itens: tuple[int, ...]
    grupo_codigo: str | None
    classe_codigo: str | None
    linha: str


@dataclass(frozen=True)
class Contrato:
    fonte: str
    chave: str
    cnpj_orgao: str | None
    chave_da_compra: str | None


@dataclass(frozen=True)
class Ata:
    """A ata de registro de preços assinada e publicada, que traz a chave da compra de onde nasceu (tabela ata_do_cliente, migração 0011)."""
    fonte: str
    chave: str
    cnpj_orgao: str | None
    chave_da_compra: str | None


@dataclass
class Prova:
    id_pca: str
    numero_item: int
    tipo_alvo: str            # "compra", "contrato" ou "ata"
    chave_alvo: str
    fonte_do_alvo: str        # "pncp" na compra, a fonte do contrato no contrato
    situacao: str             # "certa" ou "duvida"
    como: str                 # "edital", "grupo" ou "identificador"
    prova: dict = field(default_factory=dict)

    @property
    def pontos(self) -> int:
        return PONTOS_DA_CERTA if self.situacao == "certa" else PONTOS_DA_DUVIDA


@dataclass
class SemLigacao:
    """Citação que não ligou nada, com o motivo. É o que o relatório mostra em vez de um palpite."""
    chave_compra: str
    sequencial_documento: int
    ordem: int
    motivo: str
    detalhe: str


@dataclass
class ResultadoDaProva:
    ligacoes: list[Prova] = field(default_factory=list)
    sem_ligacao: list[SemLigacao] = field(default_factory=list)

    def contar(self) -> dict[str, int]:
        saida: dict[str, int] = defaultdict(int)
        for p in self.ligacoes:
            saida[f"{p.tipo_alvo}_{p.como}_{p.situacao}"] += 1
        for s in self.sem_ligacao:
            saida[f"sem_ligacao_{s.motivo}"] += 1
        return dict(saida)


def _prova_da_citacao(c: Citacao) -> dict:
    return {"documento": {"chave_compra": c.chave_compra, "sequencial_documento": c.sequencial_documento, "ordem": c.ordem},
            "frase_do_edital": c.linha[:MAXIMO_DA_FRASE]}


def _conferir_codigos(c: Citacao, linha: Mapping[str, Any]) -> tuple[str, dict]:
    """Confere a classe e o grupo que o edital cita contra os da linha. Devolve a situação e o que foi conferido."""
    conferido: dict[str, Any] = {}
    batem, falham = 0, 0
    if c.classe_codigo:
        ok = c.classe_codigo == (linha.get("classe_codigo") or "")
        conferido["classe"] = {"citada": c.classe_codigo, "da_linha": linha.get("classe_codigo"), "bate": ok}
        batem, falham = batem + ok, falham + (not ok)
    if c.grupo_codigo:
        ok = c.grupo_codigo == (linha.get("grupo_contratacao_codigo") or "")
        conferido["grupo"] = {"citado": c.grupo_codigo, "da_linha": linha.get("grupo_contratacao_codigo"), "bate": ok}
        batem, falham = batem + ok, falham + (not ok)
    if falham:
        return "duvida", {**conferido, "por_que_duvida": "um código que o edital cita não bate com o da linha do plano"}
    if not batem:
        return "duvida", {**conferido, "por_que_duvida": "o edital cita o item sem classe nem grupo, e não há código para conferir"}
    return "certa", conferido


def _pior(a: str, b: str) -> str:
    return "duvida" if "duvida" in (a, b) else "certa"


def ligar_pela_prova(linhas: Sequence[Mapping[str, Any]], citacoes: Iterable[Citacao], compras: Mapping[str, str],
                     contratos: Iterable[Contrato], atas: Iterable[Ata] = ()) -> ResultadoDaProva:
    """Liga cada linha do plano que a prova sustenta. `compras` é chave da compra -> CNPJ do órgão, só das compras não canceladas.
    Cada linha traz id_pca, numero_item, ano, cnpj_orgao, classe_codigo e grupo_contratacao_codigo. A ata que traz a chave da compra leva as
    linhas da compra como o contrato leva (tipo_alvo "ata", estado "ata assinada" no painel)."""
    por_item = {(l["id_pca"], l["numero_item"]): l for l in linhas}
    por_grupo: dict[tuple[str, int, str], list[Mapping[str, Any]]] = defaultdict(list)
    for l in linhas:
        if l.get("grupo_contratacao_codigo"):
            por_grupo[(l["cnpj_orgao"], l["ano"], l["grupo_contratacao_codigo"])].append(l)
    resultado = ResultadoDaProva()
    # (id_pca, item, compra) -> a melhor prova: certa vence dúvida, e o primeiro documento (menor sequencial e ordem) vence o resto
    melhores: dict[tuple[str, int, str], Prova] = {}

    def propor(linha: Mapping[str, Any], c: Citacao, situacao: str, como: str, conferido: dict) -> None:
        chave = (linha["id_pca"], linha["numero_item"], c.chave_compra)
        nova = Prova(linha["id_pca"], linha["numero_item"], "compra", c.chave_compra, "pncp", situacao, como,
                     {"regra": como, **_prova_da_citacao(c), "conferido": conferido})
        atual = melhores.get(chave)
        if atual is None or (atual.situacao == "duvida" and situacao == "certa"):
            melhores[chave] = nova

    for c in sorted(citacoes, key=lambda x: (x.chave_compra, x.sequencial_documento, x.ordem)):
        def sem(motivo: str, detalhe: str) -> None:
            resultado.sem_ligacao.append(SemLigacao(c.chave_compra, c.sequencial_documento, c.ordem, motivo, detalhe))
        cnpj = compras.get(c.chave_compra)
        if cnpj is None:
            sem("compra_fora_do_banco", "a compra citada não está entre as compras não canceladas do órgão")
            continue
        if c.itens:
            if not c.id_pca:
                sem("item_sem_plano_citado", f"o edital cita o item {list(c.itens)} sem dizer de qual plano")
                continue
            for item in c.itens:
                linha = por_item.get((c.id_pca, item))
                if linha is None:
                    sem("item_fora_do_plano_lido", f"o plano {c.id_pca} não tem o item {item} no banco (plano não lido ou item que não existe)")
                elif linha["cnpj_orgao"] != cnpj:
                    sem("outro_orgao", f"a linha {c.id_pca} item {item} é de outro CNPJ que o da compra")
                else:
                    situacao, conferido = _conferir_codigos(c, linha)
                    propor(linha, c, situacao, "edital", conferido)
        elif c.grupo_codigo:
            alvos = [l for (cn, ano, g), ls in por_grupo.items() if cn == cnpj and g == c.grupo_codigo
                     and (ano == c.ano_do_plano if c.ano_do_plano else True) for l in ls
                     if not c.id_pca or l["id_pca"] == c.id_pca]
            if not alvos:
                sem("grupo_sem_linhas", f"nenhuma linha do banco tem o grupo {c.grupo_codigo}"
                    + (f" no plano de {c.ano_do_plano}" if c.ano_do_plano else ""))
            for linha in alvos:
                propor(linha, c, "certa", "grupo", {"grupo": {"citado": c.grupo_codigo, "da_linha": linha["grupo_contratacao_codigo"], "bate": True}})
        else:
            sem("citacao_sem_item_nem_grupo", "a citação não traz item nem grupo, só o plano")
    resultado.ligacoes.extend(sorted(melhores.values(), key=lambda p: (p.id_pca, p.numero_item, p.chave_alvo)))

    # o contrato leva as linhas da compra que a chave dele aponta, com a mesma situação
    contratos_da_compra: dict[str, list[Contrato]] = defaultdict(list)
    for contrato in contratos:
        if contrato.chave_da_compra:
            contratos_da_compra[contrato.chave_da_compra].append(contrato)
    do_contrato: list[Prova] = []
    for p in resultado.ligacoes:
        for contrato in contratos_da_compra.get(p.chave_alvo, []):
            do_contrato.append(Prova(
                p.id_pca, p.numero_item, "contrato", contrato.chave, contrato.fonte, p.situacao, "identificador",
                {"regra": "identificador", "chave_da_compra": contrato.chave_da_compra, "compra_ligada_por": p.como,
                 "prova_da_compra": p.prova}))
    resultado.ligacoes.extend(sorted(do_contrato, key=lambda p: (p.id_pca, p.numero_item, p.chave_alvo)))

    # a ata assinada leva as linhas da compra que a chave dela aponta, com a mesma situação (a ata não é contrato: é o estado "ata assinada")
    atas_da_compra: dict[str, list[Ata]] = defaultdict(list)
    for ata in atas:
        if ata.chave_da_compra:
            atas_da_compra[ata.chave_da_compra].append(ata)
    da_ata: list[Prova] = []
    for p in resultado.ligacoes:
        if p.tipo_alvo != "compra":
            continue
        for ata in atas_da_compra.get(p.chave_alvo, []):
            da_ata.append(Prova(
                p.id_pca, p.numero_item, "ata", ata.chave, ata.fonte, p.situacao, "identificador",
                {"regra": "identificador", "chave_da_compra": ata.chave_da_compra, "compra_ligada_por": p.como,
                 "prova_da_compra": p.prova}))
    resultado.ligacoes.extend(sorted(da_ata, key=lambda p: (p.id_pca, p.numero_item, p.chave_alvo)))
    return resultado


# ---------------------------------------------------------------------------------------------------------
# O banco do piloto.

def ler_linhas(con: db.Conexao, cnpj: str) -> list[dict]:
    """As linhas vivas (não retiradas) do plano do órgão, de todos os anos que o banco leu."""
    colunas = ("id_pca", "numero_item", "ano", "cnpj_orgao", "classe_codigo", "grupo_contratacao_codigo")
    return [dict(zip(colunas, tuple(r))) for r in con.execute(
        f"SELECT {', '.join(colunas)} FROM item_do_plano_anual WHERE cnpj_orgao = %s AND retirado_em IS NULL "
        "ORDER BY id_pca, numero_item", (cnpj,)).fetchall()]


def ler_citacoes(con: db.Conexao, cnpj: str) -> list[Citacao]:
    linhas = con.execute(
        "SELECT r.chave_compra, r.sequencial_documento, r.ordem, r.id_pca, r.ano_do_plano, r.itens, r.grupo_codigo, r.classe_codigo, r.linha "
        "FROM referencia_ao_plano_na_compra r JOIN compra_publicada_do_orgao c ON c.chave_origem = r.chave_compra "
        "WHERE r.vigente AND c.cnpj_orgao = %s ORDER BY r.chave_compra, r.sequencial_documento, r.ordem", (cnpj,)).fetchall()
    return [Citacao(r[0], int(r[1]), int(r[2]), r[3], r[4], tuple(int(i) for i in r[5] or ()), r[6], r[7], r[8]) for r in linhas]


def ler_compras(con: db.Conexao, cnpj: str) -> dict[str, str]:
    return {r[0]: r[1] for r in con.execute(
        "SELECT chave_origem, cnpj_orgao FROM compra_publicada_do_orgao WHERE cnpj_orgao = %s AND cancelada = 0", (cnpj,)).fetchall()}


def ler_contratos(con: db.Conexao, cnpj: str) -> list[Contrato]:
    """Os contratos do cliente que ninguém absorveu, e a cópia absorvida empresta a chave da compra ao principal que não a tem."""
    emprestadas: dict[tuple[str, str], str] = {}
    for fonte, chave, absorvido_por_fonte, absorvido_por_chave, da_compra in (tuple(r) for r in con.execute(
            "SELECT fonte, chave_origem, absorvido_por_fonte, absorvido_por_chave, chave_da_compra FROM contrato_do_cliente "
            "WHERE cnpj_orgao = %s AND cancelada = 0 AND absorvido_por_fonte IS NOT NULL AND chave_da_compra IS NOT NULL",
            (cnpj,)).fetchall()):
        emprestadas.setdefault((absorvido_por_fonte, absorvido_por_chave), da_compra)
    saida = []
    for fonte, chave, da_compra in (tuple(r) for r in con.execute(
            "SELECT fonte, chave_origem, chave_da_compra FROM contrato_do_cliente WHERE cnpj_orgao = %s AND cancelada = 0 "
            "AND absorvido_por_fonte IS NULL ORDER BY fonte, chave_origem", (cnpj,)).fetchall()):
        saida.append(Contrato(fonte, chave, cnpj, da_compra or emprestadas.get((fonte, chave))))
    return saida


def ler_atas(con: db.Conexao, cnpj: str) -> list[Ata]:
    """As atas assinadas e não canceladas do órgão (a tabela fica vazia até o leitor de atas existir)."""
    return [Ata(r[0], r[1], cnpj, r[2]) for r in (tuple(x) for x in con.execute(
        "SELECT fonte, chave_origem, chave_da_compra FROM ata_do_cliente WHERE cnpj_orgao = %s AND cancelada = 0 "
        "ORDER BY fonte, chave_origem", (cnpj,)).fetchall())]


@dataclass
class ResultadoDaGravacao:
    gravadas: int
    mudadas: int
    aposentadas: int
    sem_ligacao: dict[str, int]


def gravar(con: db.Conexao, cnpj: str, resultado: ResultadoDaProva, agora: str | None = None) -> ResultadoDaGravacao:
    """Grava por INSERT ... ON CONFLICT UPDATE e aposenta (vigente = falso) o que a prova de hoje não sustenta. Sem DELETE.
    Repetir com o mesmo dado muda 0 linhas: a ligação só é regravada quando a situação, o jeito ou a prova mudam."""
    from contato.banco_do_piloto import agora_iso
    agora = agora or agora_iso()
    mudadas = 0
    with db.escrever(con):
        antes = {tuple(r[:5]): (r[5], r[6], r[7], r[8]) for r in (tuple(x) for x in con.execute(
            "SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo, l.situacao, l.como, l.prova, l.vigente "
            "FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item "
            "WHERE i.cnpj_orgao = %s AND l.como IN ('edital', 'grupo', 'identificador')", (cnpj,)).fetchall())}
        mantidas = set()
        for p in resultado.ligacoes:
            chave = (p.id_pca, p.numero_item, p.tipo_alvo, p.chave_alvo, p.fonte_do_alvo)
            mantidas.add(chave)
            prova = json.dumps(p.prova, ensure_ascii=False, sort_keys=True)
            if antes.get(chave) == (p.situacao, p.como, prova, True):
                continue
            mudadas += 1
            con.execute(
                "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, "
                "motivo, prova, vigente, calculada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s) "
                "ON CONFLICT (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo) DO UPDATE SET situacao = EXCLUDED.situacao, "
                "como = EXCLUDED.como, pontos = EXCLUDED.pontos, motivo = EXCLUDED.motivo, prova = EXCLUDED.prova, vigente = TRUE, "
                "calculada_em = EXCLUDED.calculada_em",
                (*chave, p.situacao, p.como, p.pontos, prova, prova, agora))
        aposentadas = 0
        for chave, (_, _, _, vigente) in antes.items():
            if chave not in mantidas and vigente:
                aposentadas += con.execute(
                    "UPDATE ligacao_do_plano_anual SET vigente = FALSE, calculada_em = %s WHERE id_pca = %s AND numero_item = %s "
                    "AND tipo_alvo = %s AND chave_alvo = %s AND fonte_do_alvo = %s AND como IN ('edital', 'grupo', 'identificador')",
                    (agora, *chave)).rowcount
    sem: dict[str, int] = defaultdict(int)
    for s in resultado.sem_ligacao:
        sem[s.motivo] += 1
    return ResultadoDaGravacao(len(resultado.ligacoes), mudadas, aposentadas, dict(sem))


def ligar_e_gravar(con: db.Conexao, cnpj: str, agora: str | None = None) -> tuple[ResultadoDaProva, ResultadoDaGravacao]:
    resultado = ligar_pela_prova(ler_linhas(con, cnpj), ler_citacoes(con, cnpj), ler_compras(con, cnpj), ler_contratos(con, cnpj),
                                 ler_atas(con, cnpj))
    return resultado, gravar(con, cnpj, resultado, agora)


def contar(con: db.Conexao, cnpj: str) -> dict:
    """Só lê: as linhas vivas do plano por estado e as ligações por tipo, regra e situação. O estado de cada linha, do mais forte para o mais
    fraco: com_contrato (contrato certo), com_ata (ata assinada certa e nenhum contrato certo), so_com_compra (compra certa e nada acima),
    so_em_duvida (só ligação não certa, com_candidato diz quantas dessas têm candidato por palavras e valor, e com_leitura quantas a leitura por secretaria ligou) e sem_ligacao."""
    linhas = con.execute(
        "SELECT i.ano, COUNT(*) AS linhas, "
        "COUNT(*) FILTER (WHERE e.contrato) AS com_contrato, "
        "COUNT(*) FILTER (WHERE e.ata AND NOT e.contrato) AS com_ata, "
        "COUNT(*) FILTER (WHERE e.compra AND NOT e.ata AND NOT e.contrato) AS so_com_compra, "
        "COUNT(*) FILTER (WHERE e.qualquer AND NOT e.certa) AS so_em_duvida, "
        "COUNT(*) FILTER (WHERE e.qualquer AND NOT e.certa AND e.candidato) AS com_candidato, "
        "COUNT(*) FILTER (WHERE e.leitura AND NOT e.certa) AS com_leitura "
        "FROM item_do_plano_anual i LEFT JOIN LATERAL ("
        "SELECT COALESCE(bool_or(l.tipo_alvo = 'contrato' AND l.situacao = 'certa'), FALSE) AS contrato, "
        "COALESCE(bool_or(l.tipo_alvo = 'ata' AND l.situacao = 'certa'), FALSE) AS ata, "
        "COALESCE(bool_or(l.tipo_alvo = 'compra' AND l.situacao = 'certa'), FALSE) AS compra, "
        "COALESCE(bool_or(l.situacao = 'certa'), FALSE) AS certa, COUNT(l.id_pca) > 0 AS qualquer, "
        "COALESCE(bool_or(l.como = 'comparacao'), FALSE) AS candidato, "
        "COALESCE(bool_or(l.como = 'modelo'), FALSE) AS leitura "
        "FROM ligacao_do_plano_anual l WHERE l.id_pca = i.id_pca AND l.numero_item = i.numero_item AND l.vigente) e ON TRUE "
        "WHERE i.cnpj_orgao = %s AND i.retirado_em IS NULL GROUP BY i.ano ORDER BY i.ano", (cnpj,)).fetchall()
    por_ano = {}
    for ano, total, contrato, ata, compra, duvida, candidato, leitura in (tuple(r) for r in linhas):
        por_ano[str(ano)] = {"linhas": int(total), "com_contrato": int(contrato), "com_ata": int(ata), "so_com_compra": int(compra),
                             "so_em_duvida": int(duvida), "com_candidato": int(candidato), "com_leitura": int(leitura),
                             "sem_ligacao": int(total) - int(contrato) - int(ata) - int(compra) - int(duvida)}
    por_regra = {f"{r[0]}_{r[1]}_{r[2]}": int(r[3]) for r in (tuple(x) for x in con.execute(
        "SELECT l.tipo_alvo, l.como, l.situacao, COUNT(*) FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i "
        "ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND l.vigente "
        "AND l.como IN ('edital', 'grupo', 'identificador', 'comparacao', 'modelo') GROUP BY 1, 2, 3 ORDER BY 1, 2, 3", (cnpj,)).fetchall())}
    return {"linhas_por_ano": por_ano, "ligacoes_por_regra": por_regra}


def provas_da_linha(con: db.Conexao, id_pca: str, numero_item: int) -> dict:
    """Só lê: as ligações vigentes de uma linha do plano, cada uma com a prova que a sustenta."""
    linhas = con.execute(
        "SELECT tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, prova FROM ligacao_do_plano_anual "
        "WHERE id_pca = %s AND numero_item = %s AND vigente AND como IN ('edital', 'grupo', 'identificador') "
        "ORDER BY tipo_alvo, chave_alvo", (id_pca, numero_item)).fetchall()
    return {"id_pca": id_pca, "numero_item": numero_item, "ligacoes": [
        {"tipo_alvo": r[0], "chave_alvo": r[1], "fonte_do_alvo": r[2], "situacao": r[3], "como": r[4], "prova": json.loads(r[5])}
        for r in (tuple(x) for x in linhas)]}
