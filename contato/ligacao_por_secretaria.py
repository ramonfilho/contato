"""A leitura que liga a linha do plano anual às compras e aos contratos da mesma secretaria (item 9 do sistema 1, 18/12/2026).

Para que serve: em 576 das 580 linhas do plano de 2026 de Contagem o texto é só o nome da classe ("SERVIÇOS DE ENGENHARIA"), e por isso a
comparação por palavras acha candidato para 20 linhas e erra a maioria. Quem lê as linhas de uma secretaria todas juntas, ao lado de todos
os contratos e compras dela, consegue separar uma da outra pelo objeto, pelo valor por ano, pelo tipo de contratação e pela vigência.

Entrada: as linhas do plano com secretaria, tipo de contratação (lido do PDF), quantidade, valor e data desejada, as compras publicadas e os
contratos do banco do piloto, inclusive os assinados em anos anteriores que ainda valiam no ano do plano.
Processamento:
1- alvos_do_ano fica com a compra publicada de novembro do ano anterior até o fim do ano do plano e com o contrato que valeu em algum dia do
   ano. O contrato de vários anos leva também o valor dividido pelos anos, porque a linha do plano é o gasto de um ano.
2- montar_lotes faz um pedido por secretaria, com todas as linhas e todos os alvos dela. O alvo sem secretaria no dado ("Unidade Única",
   "Prefeitura Municipal") ou de uma unidade que não tem linha no plano vai num pedido à parte, com as linhas de todas as secretarias. Pedido
   acima de LIMITE_DE_TOKENS é dividido em partes.
3- Quem lê recebe BLOCO_FIXO e o pedido, e devolve um JSON. Pode ser o modelo pela porta única (leitura_da_ligacao.chamada_pelo_gateway) ou
   uma sessão que lê o pedido. Nenhuma função deste arquivo chama modelo ou rede sozinha.
4- ler_resposta confere tudo contra o pedido: o item e o número do alvo têm de existir nele. O que não confere é recusado e contado.
5- gravar escreve cada par como situacao = 'duvida' e como = 'modelo', com o grau e a frase de quem leu. Nunca vira ligação certa: a certa só
   nasce da prova escrita (contato/ligacao_pela_prova.py), e a ligação que a prova escreveu não é tocada. O que uma leitura nova não
   traz mais fica com vigente = falso. Nenhum DELETE.
Saída: as ligações na tabela ligacao_do_plano_anual e uma linha por pedido lido em leitura_da_ligacao_por_secretaria. O pedido é
identificado pelo sha256 do texto dele, e o que não mudou não é lido de novo.

Escolhas que esperam o sim do Ramon (estão em constantes ou em alvos_do_ano, e no desenho desenho_ligacao_solucao_2026-12-18.md): o
contrato de ano anterior em vigor conta para a linha, o valor de contrato de vários anos é dividido pelos anos, os dois graus e a compra publicada
desde novembro do ano anterior.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from contato import db
from contato import ligacao_do_plano as base
from contato.leitura_da_ligacao import RespostaInvalida, tokens_estimados
from contato.plano_pdf import normalizar

PASSO = "ligar_por_secretaria"
TAREFA = "ligar_por_secretaria"
COMO = "modelo"
SITUACAO = "duvida"                       # nunca "certa": a certa só nasce da prova escrita
GRAUS = {"alto": 3, "provavel": 1}        # grau da leitura e os pontos que ele grava
LIMITE_DE_TOKENS = 60_000                 # tamanho estimado de um pedido. Acima disso ele é dividido
TAMANHO_DO_OBJETO = 400
TAMANHO_DO_MOTIVO = 400
MES_DA_PRIMEIRA_COMPRA = 11               # a compra de novembro e dezembro do ano anterior pode atender a linha do ano
DIAS_DE_CONTRATO_DE_VARIOS_ANOS = 511     # 1,4 ano: acima disso o valor é dividido pelos anos da vigência
SEM_SECRETARIA = "sem secretaria no dado"
LEITOR = re.compile(r"^[a-z0-9][a-z0-9._-]{1,59}$")
AVISO = "leitura sem prova escrita: ligação provável para o setor conferir, nunca ligação confirmada"

BLOCO_FIXO = (
    "Você liga as linhas do plano anual de contratações de uma secretaria às compras e aos contratos que atendem cada uma. O texto da linha "
    "costuma ser só o nome de uma classe ampla, e por isso compare todas as linhas com todos os alvos antes de responder.\n"
    "O que separa uma linha da outra, nesta ordem:\n"
    "1- O objeto do alvo cabe na classe da linha.\n"
    "2- O valor. Use valor_por_ano quando o contrato vale vários anos. A soma de vários contratos do mesmo registro de preços pode ser o "
    "valor da linha, e o credenciamento pode bater pelo valor unitário vezes um número inteiro.\n"
    "3- O tipo_de_contratacao da linha. prorrogacao e renovacao pedem contrato que já existia, e o fim da vigência costuma ficar perto da "
    "data desejada. nova pede compra ou contrato do ano.\n"
    "4- A secretaria do alvo, quando ela vem escrita.\n"
    "Um alvo que serviria a várias linhas vai na linha de valor mais perto. Valor parecido com objeto de outra classe não liga.\n"
    "Graus: alto quando o objeto cabe na classe e o valor, a vigência ou um nome específico confirma que é esta linha e não outra do mesmo "
    "tipo. provavel quando o objeto cabe e é a melhor linha, e falta essa confirmação. Não sendo nenhum dos dois, deixe a linha fora.\n"
    "Responda só com um JSON: {\"ligacoes\": [{\"item\": número da linha, \"alvos\": [números da lista], \"grau\": \"alto\" | \"provavel\", "
    "\"motivo\": uma frase com o que bateu}]}. Cada item aparece no máximo uma vez. Use só o que está no pedido."
)


@dataclass(frozen=True)
class Contratado:
    """Uma compra ou um contrato com o que a leitura usa."""
    tipo: str                             # "compra" ou "contrato"
    chave: str
    fonte: str
    secretaria: str | None
    objeto: str | None
    valor: float | None
    inicio: str | None                    # publicação da compra, ou assinatura do contrato (senão o início da vigência)
    fim: str | None = None                # o fim mais tardio entre a vigência e os aditivos
    rescindido_em: str | None = None
    chave_da_compra: str | None = None

    @property
    def par(self) -> tuple[str, str, str]:
        return (self.tipo, self.chave, self.fonte)


@dataclass(frozen=True)
class Lote:
    """Um pedido de leitura: as linhas, os alvos na ordem do número que eles têm no pedido, o texto e a impressão dele."""
    documento: str
    secretaria: str
    linhas: tuple[Mapping[str, Any], ...]
    alvos: tuple[Contratado, ...]
    texto: str
    impressao: str

    @property
    def tokens(self) -> int:
        return tokens_estimados(BLOCO_FIXO) + tokens_estimados(self.texto)


@dataclass(frozen=True)
class LinhaLigada:
    id_pca: str
    numero_item: int
    alvos: tuple[int, ...]                # números do pedido, a partir de 1
    grau: str
    motivo: str


@dataclass
class RespostaConferida:
    ligadas: list[LinhaLigada] = field(default_factory=list)
    recusadas: list[str] = field(default_factory=list)


@dataclass
class RelatorioDaRodada:
    pedidos: int = 0
    ja_lidos: int = 0
    lidos: int = 0
    respostas_invalidas: int = 0
    parou_por: str | None = None
    linhas_ligadas: int = 0
    recusadas: int = 0


# ---------- os alvos do ano ----------

def _dia(texto: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat((texto or "")[:10])
    except ValueError:
        return None


def valor_por_ano(alvo: Contratado) -> float | None:
    """O valor do contrato dividido pelos anos da vigência (arredondados), quando ela passa de 1,4 ano. Nos outros casos, o próprio valor."""
    inicio, fim = _dia(alvo.inicio), _dia(alvo.fim)
    if not alvo.valor or inicio is None or fim is None or (fim - inicio).days <= DIAS_DE_CONTRATO_DE_VARIOS_ANOS:
        return alvo.valor
    return round(alvo.valor / max(1, round((fim - inicio).days / 365.25)), 2)


def alvos_do_ano(alvos: Iterable[Contratado], ano: int) -> list[Contratado]:
    """A compra publicada de novembro do ano anterior ao fim do ano, e o contrato que valeu em algum dia do ano."""
    primeiro, ultimo = f"{ano}-01-01", f"{ano}-12-31"
    saida = []
    for a in alvos:
        inicio, fim = (a.inicio or "")[:10], (a.fim or "")[:10]
        if a.tipo == "compra":
            serve = f"{ano - 1}-{MES_DA_PRIMEIRA_COMPRA:02d}-01" <= inicio <= ultimo
        else:
            rescindido_antes = bool(a.rescindido_em) and a.rescindido_em[:10] < primeiro
            serve = inicio <= ultimo and not rescindido_antes and (fim >= primeiro if fim else inicio >= primeiro)
        if serve:
            saida.append(a)
    return sorted(saida, key=lambda a: a.par)


# ---------- os pedidos ----------

def _generica(nome: str | None) -> bool:
    return base.comparar_secretarias(nome, nome) == "desconhecida"


def mesma_secretaria(da_linha: str, do_alvo: str | None) -> bool:
    """Se o alvo entra no pedido da secretaria da linha. O nome parecido entra (o Tribunal corta o nome em 50 letras, e "Obras e Serviços
    Urbanos" serve às duas secretarias), porque quem lê vê o nome e decide."""
    if normalizar(da_linha) == normalizar(do_alvo):
        return True
    return not _generica(do_alvo) and base.comparar_secretarias(da_linha, do_alvo) in ("mesma", "parecida")


def _linha_no_pedido(linha: Mapping[str, Any], com_secretaria: bool) -> dict:
    grupo = linha.get("grupo_contratacao")
    dados = {
        "item": linha["numero_item"], "secretaria": linha.get("unidade_requisitante") if com_secretaria else None,
        "descricao": linha.get("descricao"), "classe": None if linha.get("classe_nome") == linha.get("descricao") else linha.get("classe_nome"),
        "grupo": None if grupo == linha.get("descricao") else grupo, "tipo_de_contratacao": linha.get("tipo_de_contratacao"),
        "quantidade": linha.get("quantidade"), "valor": linha.get("valor_total"), "data_desejada": linha.get("data_desejada"),
    }
    return {k: v for k, v in dados.items() if v is not None}


def _alvo_no_pedido(numero: int, alvo: Contratado, numero_da_compra: int | None) -> dict:
    por_ano = valor_por_ano(alvo)
    dados = {
        "n": numero, "tipo": alvo.tipo, "secretaria": (alvo.secretaria or "").strip() or None,
        "objeto": re.sub(r"\s+", " ", alvo.objeto or "").strip()[:TAMANHO_DO_OBJETO], "valor": alvo.valor,
        "valor_por_ano": por_ano if por_ano != alvo.valor else None, "inicio": (alvo.inicio or "")[:10] or None,
        "fim": (alvo.fim or "")[:10] or None, "rescindido_em": (alvo.rescindido_em or "")[:10] or None, "nasceu_da_compra": numero_da_compra,
    }
    return {k: v for k, v in dados.items() if v is not None}


def _montar(documento: str, secretaria: str, linhas: Sequence[Mapping[str, Any]], alvos: Sequence[Contratado], com_secretaria: bool) -> Lote:
    compras = {a.chave: n for n, a in enumerate(alvos, start=1) if a.tipo == "compra"}
    texto = json.dumps({
        "secretaria": secretaria, "linhas": [_linha_no_pedido(l, com_secretaria) for l in linhas],
        "alvos": [_alvo_no_pedido(n, a, compras.get(a.chave_da_compra or "")) for n, a in enumerate(alvos, start=1)],
    }, ensure_ascii=False, separators=(",", ":"))
    # a chave do plano e as chaves dos alvos entram na impressão: o mesmo texto com outro contrato por trás é outro pedido
    identidade = json.dumps([BLOCO_FIXO, texto, [l["id_pca"] for l in linhas], [a.par for a in alvos]], ensure_ascii=False)
    return Lote(documento, secretaria, tuple(linhas), tuple(alvos), texto, hashlib.sha256(identidade.encode("utf-8")).hexdigest())


def _em_partes(itens: Sequence[Any], tamanho: Callable[[Any], int], limite: int) -> list[list[Any]]:
    partes: list[list[Any]] = [[]]
    soma = 0
    for item in itens:
        custo = tamanho(item)
        if partes[-1] and soma + custo > limite:
            partes.append([])
            soma = 0
        partes[-1].append(item)
        soma += custo
    return partes


def _lotes_da_secretaria(ano: int, secretaria: str, linhas: Sequence[Mapping[str, Any]], alvos: Sequence[Contratado], limite: int,
                         com_secretaria: bool) -> list[Lote]:
    def da_linha(l):
        return tokens_estimados(json.dumps(_linha_no_pedido(l, com_secretaria), ensure_ascii=False))

    def do_alvo(a):
        return tokens_estimados(json.dumps(_alvo_no_pedido(999, a, None), ensure_ascii=False))

    das_linhas, dos_alvos = sum(map(da_linha, linhas)), sum(map(do_alvo, alvos))
    if das_linhas + dos_alvos <= limite:
        partes = [(list(linhas), list(alvos))]
    else:
        para_linhas = max(limite // 2, limite - dos_alvos)
        para_alvos = max(limite // 2, limite - das_linhas)
        partes = [(l, a) for l in _em_partes(linhas, da_linha, para_linhas) for a in _em_partes(alvos, do_alvo, para_alvos)]
    slug = "-".join(normalizar(secretaria).split())[:80]
    return [_montar(f"{ano}#{slug}#{n}", secretaria, l, a, com_secretaria) for n, (l, a) in enumerate(partes, start=1)]


def montar_lotes(linhas: Sequence[Mapping[str, Any]], alvos: Iterable[Contratado], ano: int, limite: int = LIMITE_DE_TOKENS) -> list[Lote]:
    """Um pedido por secretaria e um para os alvos que nenhuma secretaria do plano reconhece. A linha sem secretaria entra nesse último."""
    do_ano = alvos_do_ano(alvos, ano)
    por_secretaria: dict[str, list[Mapping[str, Any]]] = {}
    nomes: dict[str, str] = {}
    sem_nome: list[Mapping[str, Any]] = []
    for l in sorted((l for l in linhas if l["ano"] == ano), key=lambda l: (l["id_pca"], l["numero_item"])):
        chave = normalizar(l.get("unidade_requisitante"))
        if not chave:
            sem_nome.append(l)
            continue
        nomes.setdefault(chave, l["unidade_requisitante"].strip())
        por_secretaria.setdefault(chave, []).append(l)
    lotes: list[Lote] = []
    reconhecidos: set[tuple[str, str, str]] = set()
    for chave in sorted(por_secretaria):
        dela = [a for a in do_ano if mesma_secretaria(nomes[chave], a.secretaria)]
        reconhecidos.update(a.par for a in dela)
        if dela:
            lotes += _lotes_da_secretaria(ano, nomes[chave], por_secretaria[chave], dela, limite, False)
    soltos = [a for a in do_ano if a.par not in reconhecidos]
    todas = [l for chave in sorted(por_secretaria) for l in por_secretaria[chave]]
    if soltos and todas:
        lotes += _lotes_da_secretaria(ano, SEM_SECRETARIA, todas, soltos, limite, True)
    if sem_nome and do_ano:
        lotes += [replace(l, documento=l.documento.replace("#", "#linhas-", 1))
                  for l in _lotes_da_secretaria(ano, SEM_SECRETARIA, sem_nome, do_ano, limite, True)]
    return lotes


# ---------- a resposta ----------

def ler_resposta(texto: str, lote: Lote) -> RespostaConferida:
    """Confere a resposta contra o pedido. O JSON fora do formato levanta RespostaInvalida, e a ligação que não confere é recusada sozinha."""
    limpo = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip()) if isinstance(texto, str) else ""
    try:
        dados = json.loads(limpo)
    except ValueError as erro:
        raise RespostaInvalida("a resposta não é JSON") from erro
    if not isinstance(dados, dict) or set(dados) != {"ligacoes"} or not isinstance(dados["ligacoes"], list):
        raise RespostaInvalida("a resposta tem de ter só a lista ligacoes")
    planos: dict[int, list[str]] = {}
    for l in lote.linhas:
        planos.setdefault(l["numero_item"], []).append(l["id_pca"])
    vistos: set[int] = set()
    saida = RespostaConferida()
    for posicao, bruta in enumerate(dados["ligacoes"], start=1):
        item = bruta.get("item") if isinstance(bruta, dict) else None
        alvos = bruta.get("alvos") if isinstance(bruta, dict) else None
        motivo = bruta.get("motivo") if isinstance(bruta, dict) else None
        if type(item) is not int or len(planos.get(item, ())) != 1:
            saida.recusadas.append(f"ligação {posicao}: o item não é uma linha do pedido")
        elif item in vistos:
            saida.recusadas.append(f"item {item}: apareceu duas vezes")
        elif not isinstance(alvos, list) or not alvos or any(type(n) is not int or not 1 <= n <= len(lote.alvos) for n in alvos):
            saida.recusadas.append(f"item {item}: alvo que não está no pedido")
        elif not isinstance(bruta.get("grau"), str) or bruta["grau"] not in GRAUS:
            saida.recusadas.append(f"item {item}: grau fora de {sorted(GRAUS)}")
        elif not isinstance(motivo, str) or not motivo.strip():
            saida.recusadas.append(f"item {item}: sem motivo")
        else:
            vistos.add(item)
            # sem a secretaria no dado falta uma das provas do grau alto
            grau = "provavel" if lote.secretaria == SEM_SECRETARIA else bruta["grau"]
            saida.ligadas.append(LinhaLigada(planos[item][0], item, tuple(dict.fromkeys(alvos)), grau, motivo.strip()[:TAMANHO_DO_MOTIVO]))
    return saida


def motivo_da_ligacao(lote: Lote, ligada: LinhaLigada, alvo: Contratado, leitor: str) -> dict:
    """O que a tabela guarda ao lado do par: a frase de quem leu e a conta de valor que o programa fez sozinho."""
    linha = next(l for l in lote.linhas if l["id_pca"] == ligada.id_pca and l["numero_item"] == ligada.numero_item)
    soma = round(sum(valor_por_ano(lote.alvos[n - 1]) or 0 for n in ligada.alvos), 2)
    valor = linha.get("valor_total")
    return {"tarefa": TAREFA, "leitor": leitor, "grau": ligada.grau, "motivo": ligada.motivo, "prova_escrita": False, "aviso": AVISO,
            "secretaria_do_alvo": alvo.secretaria, "valor_da_linha": valor, "valor_por_ano_do_alvo": valor_por_ano(alvo),
            "valor_por_ano_dos_alvos": soma, "razao_do_valor": round(soma / valor, 4) if valor and soma else None,
            "alvos_da_linha": len(ligada.alvos), "inicio": alvo.inicio, "fim_da_vigencia": alvo.fim,
            "tipo_de_contratacao": linha.get("tipo_de_contratacao"), "pedido": lote.impressao}


# ---------- o banco ----------

def ler_linhas(con: db.Conexao, cnpj: str, ano: int) -> list[dict]:
    """As linhas vivas do plano do ano sem ligação certa, com a secretaria do cadastro (senão a lida no PDF, senão a do portal)."""
    nomes = ("id_pca", "numero_item", "ano", "unidade_requisitante", "descricao", "classe_nome", "grupo_contratacao", "quantidade",
             "valor_total", "data_desejada", "tipo_de_contratacao")
    with db.escrever(con):   # o cadastro de secretarias tem regra de acesso por linha, e a carga diz quem é dentro da transação
        con.execute("SELECT set_config('app.papel', 'carga', true)")
        return [dict(zip(nomes, tuple(r))) for r in con.execute(
            "SELECT i.id_pca, i.numero_item, i.ano, COALESCE(s.nome, NULLIF(TRIM(si.nome_lido), ''), NULLIF(TRIM(i.unidade_requisitante), '')), "
            "i.descricao, i.classe_nome, i.grupo_contratacao, i.quantidade, i.valor_total, i.data_desejada, si.tipo_de_contratacao "
            "FROM item_do_plano_anual i LEFT JOIN secretaria_do_item_do_plano si ON si.id_pca = i.id_pca AND si.numero_item = i.numero_item "
            "LEFT JOIN secretaria s ON s.id = si.secretaria_id WHERE i.cnpj_orgao = %s AND i.ano = %s AND i.retirado_em IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM ligacao_do_plano_anual l WHERE l.id_pca = i.id_pca AND l.numero_item = i.numero_item "
            "AND l.vigente AND l.situacao = 'certa') ORDER BY i.id_pca, i.numero_item", (cnpj, ano)).fetchall()]


def ler_alvos(con: db.Conexao) -> list[Contratado]:
    """As compras não canceladas e os contratos que ninguém absorveu. O contrato sem secretaria leva o nome do órgão, quando ele diz algo."""
    compras = con.execute(
        "SELECT chave_origem, COALESCE(NULLIF(TRIM(unidade), ''), orgao), objeto, COALESCE(NULLIF(valor_final, 0), valor_estimado), publicada_em "
        "FROM compra_publicada_do_orgao WHERE cancelada = 0").fetchall()
    contratos = con.execute(
        "SELECT chave_origem, fonte, COALESCE(NULLIF(TRIM(secretaria), ''), orgao), objeto, valor, "
        "COALESCE(NULLIF(assinada_em, ''), vigencia_inicio), GREATEST(vigencia_fim, fim_da_vigencia_corrigido), rescindido_em, chave_da_compra "
        "FROM contrato_do_cliente WHERE cancelada = 0 AND absorvido_por_fonte IS NULL").fetchall()
    return [Contratado("compra", r[0], "pncp", r[1], r[2], r[3], r[4]) for r in (tuple(x) for x in compras)] + [
        Contratado("contrato", r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8] or None) for r in (tuple(x) for x in contratos)]


def lotes_do_banco(con: db.Conexao, cnpj: str, ano: int) -> list[Lote]:
    return montar_lotes(ler_linhas(con, cnpj, ano), ler_alvos(con), ano)


def _ja_lidas(con: db.Conexao, cnpj: str, ano: int) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT impressao FROM leitura_da_ligacao_por_secretaria WHERE cnpj_orgao = %s AND ano = %s", (cnpj, ano)).fetchall()}


def pedidos(con: db.Conexao, cnpj: str, ano: int) -> dict:
    """Só lê: os pedidos de hoje, sem o texto, com o tamanho de cada um e se ele já foi lido."""
    lidas = _ja_lidas(con, cnpj, ano)
    lista = [{"impressao": l.impressao, "documento": l.documento, "secretaria": l.secretaria, "linhas": len(l.linhas), "alvos": len(l.alvos),
              "tokens": l.tokens, "lido": l.impressao in lidas} for l in lotes_do_banco(con, cnpj, ano)]
    return {"ano": ano, "pedidos": lista, "tokens": sum(p["tokens"] for p in lista), "tokens_por_ler": sum(p["tokens"] for p in lista if not p["lido"])}


def pedido(con: db.Conexao, cnpj: str, ano: int, impressao: str) -> Lote:
    """O pedido de hoje com essa impressão. Se as linhas ou os contratos mudaram desde a lista, ele não existe mais."""
    for lote in lotes_do_banco(con, cnpj, ano):
        if lote.impressao == impressao:
            return lote
    raise LookupError("nenhum pedido de hoje tem essa impressao: os dados mudaram desde a lista")


def gravar(con: db.Conexao, cnpj: str, ano: int, lote: Lote, resposta: RespostaConferida, leitor: str, oferecidos: Iterable[Lote] = (),
           agora: str | None = None) -> dict:
    """Grava a leitura de um pedido. Regrava por cima de 'comparacao' e de 'modelo', e nunca por cima da prova escrita. Aposenta, nas linhas
    do pedido, o par que a leitura nova não trouxe e o par cujo alvo não está em nenhum pedido de hoje (`oferecidos`)."""
    from contato.banco_do_piloto import agora_iso
    if not LEITOR.match(leitor or ""):
        raise ValueError("leitor tem de ter de 2 a 60 letras minusculas, numeros, ponto, hifen ou sublinhado")
    agora = agora or agora_iso()
    das_linhas = {(l["id_pca"], l["numero_item"]) for l in lote.linhas}
    neste = {a.par for a in lote.alvos}
    de_hoje: dict[tuple[str, int], set] = {}
    for outro in (lote, *oferecidos):
        for l in outro.linhas:
            chave = (l["id_pca"], l["numero_item"])
            if chave in das_linhas:
                de_hoje.setdefault(chave, set()).update(a.par for a in outro.alvos)
    pares = [(ligada, lote.alvos[n - 1]) for ligada in resposta.ligadas for n in ligada.alvos]
    trazidos = {(l.id_pca, l.numero_item, *a.par) for l, a in pares}
    gravadas = aposentadas = 0
    with db.escrever(con):
        for ligada, alvo in pares:
            motivo = json.dumps(motivo_da_ligacao(lote, ligada, alvo, leitor), ensure_ascii=False, sort_keys=True)
            gravadas += con.execute(
                "INSERT INTO ligacao_do_plano_anual AS t (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, "
                "motivo, vigente, calculada_em) VALUES (%s, %s, %s, %s, %s, 'duvida', 'modelo', %s, %s, TRUE, %s) "
                "ON CONFLICT (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo) DO UPDATE SET situacao = 'duvida', como = 'modelo', "
                "pontos = EXCLUDED.pontos, motivo = EXCLUDED.motivo, prova = NULL, vigente = TRUE, calculada_em = EXCLUDED.calculada_em "
                "WHERE t.como IN ('comparacao', 'modelo') OR NOT t.vigente",
                (ligada.id_pca, ligada.numero_item, *alvo.par, GRAUS[ligada.grau], motivo, agora)).rowcount
        for r in con.execute("SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo FROM ligacao_do_plano_anual l "
                             "JOIN item_do_plano_anual i ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item "
                             "WHERE i.cnpj_orgao = %s AND i.ano = %s AND l.vigente AND l.como = 'modelo'", (cnpj, ano)).fetchall():
            chave = tuple(r)
            linha, par = chave[:2], chave[2:]
            if linha not in das_linhas or chave in trazidos or (par not in neste and par in de_hoje[linha]):
                continue
            aposentadas += con.execute(
                "UPDATE ligacao_do_plano_anual SET vigente = FALSE, calculada_em = %s WHERE id_pca = %s AND numero_item = %s "
                "AND tipo_alvo = %s AND chave_alvo = %s AND fonte_do_alvo = %s AND como = 'modelo'", (agora, *chave)).rowcount
        con.execute(
            "INSERT INTO leitura_da_ligacao_por_secretaria (impressao, cnpj_orgao, ano, documento, leitor, linhas, alvos, ligadas, recusadas, "
            "lida_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (impressao) DO UPDATE SET leitor = EXCLUDED.leitor, "
            "ligadas = EXCLUDED.ligadas, recusadas = EXCLUDED.recusadas, lida_em = EXCLUDED.lida_em",
            (lote.impressao, cnpj, ano, lote.documento, leitor, len(lote.linhas), len(lote.alvos), len(resposta.ligadas),
             len(resposta.recusadas), agora))
    return {"documento": lote.documento, "linhas_ligadas": len(resposta.ligadas), "pares_gravados": gravadas, "aposentadas": aposentadas,
            "recusadas": resposta.recusadas}


def ler_e_gravar(con: db.Conexao, cnpj: str, ano: int, chamar: Callable[[str, str, str], Any], leitor: str) -> RelatorioDaRodada:
    """Lê os pedidos que ainda não foram lidos e grava cada um assim que a resposta chega. `chamar(documento, texto, bloco_fixo)` é a porta de
    quem lê. A primeira falha dela (teto de gasto, serviço fora) para a rodada, e o que já foi gravado fica. A resposta inválida não
    grava nada e o pedido volta na próxima rodada."""
    lotes = lotes_do_banco(con, cnpj, ano)
    lidas = _ja_lidas(con, cnpj, ano)
    relatorio = RelatorioDaRodada(pedidos=len(lotes))
    for lote in lotes:
        if lote.impressao in lidas:
            relatorio.ja_lidos += 1
            continue
        try:
            resposta = chamar(lote.documento, lote.texto, BLOCO_FIXO)
        except Exception as erro:  # noqa: BLE001 - a primeira falha da porta para a rodada
            relatorio.parou_por = f"{lote.documento}: {type(erro).__name__}"
            break
        relatorio.lidos += 1
        try:
            conferida = ler_resposta(getattr(resposta, "texto", resposta), lote)
        except RespostaInvalida:
            relatorio.respostas_invalidas += 1
            continue
        gravar(con, cnpj, ano, lote, conferida, leitor, lotes)
        relatorio.linhas_ligadas += len(conferida.ligadas)
        relatorio.recusadas += len(conferida.recusadas)
    return relatorio


def ligacoes_da_linha(con: db.Conexao, id_pca: str, numero_item: int) -> dict:
    """Só lê: o que a leitura ligou numa linha do plano, do grau alto para o provável, com o motivo inteiro."""
    achadas = [{"tipo_alvo": r[0], "chave_alvo": r[1], "fonte_do_alvo": r[2], "pontos": r[3], "motivo": json.loads(r[4])} for r in (
        tuple(x) for x in con.execute(
            "SELECT tipo_alvo, chave_alvo, fonte_do_alvo, pontos, motivo FROM ligacao_do_plano_anual WHERE id_pca = %s AND numero_item = %s "
            "AND vigente AND como = 'modelo' ORDER BY pontos DESC, tipo_alvo, chave_alvo", (id_pca, numero_item)).fetchall())]
    return {"id_pca": id_pca, "numero_item": numero_item, "situacao": SITUACAO, "ligacoes": achadas}
