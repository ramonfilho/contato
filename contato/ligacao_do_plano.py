"""A ligação da linha do plano anual à compra publicada e ao contrato assinado, 18/12/2026 (passo 13 do sistema 1).

Entrada: as linhas do plano anual de um órgão (tabela item_do_plano_anual), as compras que o órgão publicou no portal
federal (compra_publicada_do_orgao) e os contratos dele, já num formato comum (Alvo). O órgão é dado: nada aqui conhece
cidade, e o contrato de qualquer fonte entra, porque o chamador o converte para Alvo (hoje há o do Tribunal de Contas,
em alvo_do_contrato_do_tribunal).
O que acontece, para cada linha do plano e cada compra ou contrato do mesmo ano:
1- Identificador primeiro. O contrato que traz a chave da compra (chave_da_compra) liga à compra, e a linha que tem uma
   compra certa recebe esse contrato como certo, com como = "identificador". Nenhuma das fontes gravadas traz
   identificador que ligue o plano a uma compra ou contrato: o portal não escreve o plano de origem na compra, e o
   contrato do Tribunal de Contas não escreve a compra. Por isso, hoje, quase tudo entra pelo passo 2.
2- Comparação, sem modelo de IA. Quatro conferências por candidato:
   - secretaria: os dois nomes de unidade, normalizados (sem "secretaria municipal de", "fundo municipal de", sigla do
     fundo e acento), dão mesma, outra, parecida ou desconhecida. "Outra" (nenhuma palavra em comum) tira o candidato.
     Nome que o portal não preenche ou nome genérico ("Unidade Única", "Prefeitura Municipal de ...") fica desconhecido e
     não tira nem prova nada.
   - palavras: as palavras do texto da linha (descrição, classe e grupo, sem plural) que aparecem no objeto, sem as
     palavras de qualquer objeto ("serviços", "aquisição", "registro de preços", "rede"). Sem palavra em comum o candidato
     sai.
   - valor: o candidato que custa mais de 110% do valor da linha sai, porque a linha é o teto planejado. Valor menor que o
     da linha entra (a linha do plano costuma ser uma verba, e a compra, uma parte dela).
   - data: o candidato tem de ser do ano do plano. A distância até a data desejada vai no motivo e não decide.
3- Certa ou dúvida. Vira "certa" só quando a secretaria é a mesma nos dois lados, com ao menos uma palavra em comum, e o
   valor é igual ao da linha (1 real de folga), ou o texto é forte (3 palavras ou mais, cobrindo 75% ou mais das palavras
   da linha). Vira "dúvida" quando sobra um sinal além de uma palavra solta: valor a 1% com secretaria igual ou 2 palavras,
   ou texto forte de 2 palavras, ou secretaria igual com 2 palavras cobrindo metade da linha. O resto não é gravado.
   Cada dúvida carrega o motivo escrito (por exemplo, "secretaria da linha ou do alvo vazia ou genérica"). Cada linha
   guarda no máximo MAXIMO_POR_TIPO candidatos de cada tipo, os de mais pontos.
4- Estado da linha, para o painel: contrato (tem contrato certo), compra (tem compra certa e nada de contrato certo),
   em_duvida (só ligação de dúvida) e sem_ligacao.
Saída: a lista de Ligacao e, por linha, o estado. A gravação no banco do piloto e a consulta do painel estão no fim deste
arquivo.

Limites que esta peça não esconde: o plano de Contagem tem a secretaria em 153 das 580 linhas (o passo 12 vai completar
pelo PDF), a linha do plano é uma categoria ampla ("SERVIÇOS DE ENGENHARIA", R$ 6,6 milhões) e a compra ou o contrato é
um objeto específico, e o modelo de IA do desenho (passo 13) não é chamado aqui. Por isso quase tudo que a comparação
acha é dúvida, e as poucas certas são as de valor igual.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contato import db
from contato.comparacao_entre_fontes import palavras, valores_parecidos

# Os limites da comparação. Cada um está no motivo da ligação, para quem confere.
PALAVRAS_PARA_SER_CERTA = 2          # palavras da linha achadas no objeto para o texto contar como forte (e para a dúvida)
PALAVRAS_SO_PELO_TEXTO = 3           # palavras para a ligação ser certa sem o valor igual
COBERTURA_PARA_SER_CERTA = 0.75      # parte das palavras da linha que o objeto tem para o texto contar como forte
COBERTURA_MINIMA_DA_DUVIDA = 0.5     # com a secretaria igual e 2 palavras, metade das palavras da linha basta para ser dúvida
REAIS_DO_VALOR_IGUAL = 1.0           # o valor da linha e o do contrato iguais, com 1 real de folga
TETO_DE_VALOR = 1.10                 # o candidato que passa de 110% do valor da linha sai
MAXIMO_POR_TIPO = 5                  # candidatos guardados por linha e por tipo (compra, contrato)
DIAS_DE_DATA_PROXIMA = 120           # candidato a até 120 dias da data desejada ganha o ponto da data
TAMANHO_DA_RAIZ = 5                  # a unidade compara pelas 5 primeiras letras (desenv e desenvolvimento)

TIPOS = ("compra", "contrato")
SITUACOES = ("certa", "duvida")
COMO = ("identificador", "comparacao", "modelo")
ESTADOS = ("contrato", "compra", "em_duvida", "sem_ligacao")

# Palavras de qualquer objeto, que não dizem o que se compra.
PALAVRAS_DE_QUALQUER_OBJETO = frozenset({
    "servico", "servicos", "outros", "outras", "outro", "diversos", "diversas", "itens", "item", "material", "materiais",
    "para", "geral", "gerais", "municipal", "municipais", "municipio", "prestacao", "contratacao", "aquisicao", "empresa",
    "especializada", "registro", "precos", "eventual", "futura", "fornecimento", "execucao", "relativos", "relativo",
    "com", "por", "dos", "das", "nas", "nos", "que", "uma", "sem", "mais", "ate", "tipo", "demais", "conforme", "objeto",
    "atender", "necessidades", "contagem", "prefeitura", "secretaria", "atraves", "inclusive", "bem", "bens",
    "rede", "unidades", "pessoa", "juridica", "especializado", "especializados", "especializadas", "futuro", "eventuais", "decreto",
})
# Palavras que só dão o tipo da unidade, e não qual é.
PALAVRAS_DE_TIPO_DE_UNIDADE = frozenset({
    "de", "da", "do", "dos", "das", "e", "a", "o", "mun", "municipal", "municipais", "secretaria", "fundo", "autarquia",
    "fundacao", "instituto", "sec", "no", "na",
})
TIPOS_QUE_TRAZEM_SIGLA = frozenset({"fundo", "autarquia", "fundacao", "instituto"})
UNIDADES_GENERICAS = frozenset({"unica", "unidade", "prefeitura", "orgao", "gabinete"})


@dataclass
class Alvo:
    """Uma compra ou um contrato, no formato que a comparação lê."""
    tipo: str                     # "compra" ou "contrato"
    chave: str                    # numeroControlePNCP da compra, ou a chave do contrato na fonte dele
    fonte: str                    # "pncp" na compra, "tce_mg" no contrato do Tribunal
    unidade: str | None           # a secretaria que o dado traz
    objeto: str | None
    valor: float | None
    data: str | None              # publicada_em da compra, assinado_em do contrato (AAAA-MM-DD...)
    chave_da_compra: str | None = None  # só no contrato que a fonte liga a uma compra


@dataclass
class Ligacao:
    id_pca: str
    numero_item: int
    tipo_alvo: str
    chave_alvo: str
    fonte_do_alvo: str
    situacao: str                 # "certa" ou "duvida"
    como: str                     # "identificador", "comparacao" ou "modelo" (a leitura por IA, contato/leitura_da_ligacao.py)
    pontos: int                   # secretaria, palavras, valor e data, de 0 a 4
    motivo: dict = field(default_factory=dict)


@dataclass
class ResultadoDaLigacao:
    ligacoes: list[Ligacao]
    estado_por_linha: dict[tuple[str, int], str]

    def contar(self) -> dict[str, int]:
        """Quantas linhas caíram em cada estado, e por qual caminho a melhor ligação de cada tipo veio."""
        saida: dict[str, int] = {estado: 0 for estado in ESTADOS}
        for estado in self.estado_por_linha.values():
            saida[estado] += 1
        melhor = self._melhor_por_linha_e_tipo()
        for tipo in TIPOS:
            for rotulo in ("identificador", "comparacao_certa", "modelo_certa", "duvida", "nenhuma"):
                saida[f"{tipo}_{rotulo}"] = 0
            for linha in self.estado_por_linha:
                lig = melhor.get((linha, tipo))
                if lig is None:
                    saida[f"{tipo}_nenhuma"] += 1
                elif lig.situacao == "duvida":
                    saida[f"{tipo}_duvida"] += 1
                elif lig.como == "identificador":
                    saida[f"{tipo}_identificador"] += 1
                elif lig.como == "modelo":
                    saida[f"{tipo}_modelo_certa"] += 1
                else:
                    saida[f"{tipo}_comparacao_certa"] += 1
        return saida

    def _melhor_por_linha_e_tipo(self) -> dict[tuple[tuple[str, int], str], Ligacao]:
        melhor: dict[tuple[tuple[str, int], str], Ligacao] = {}
        for lig in self.ligacoes:
            chave = ((lig.id_pca, lig.numero_item), lig.tipo_alvo)
            atual = melhor.get(chave)
            if atual is None or _ordem(lig) > _ordem(atual):
                melhor[chave] = lig
        return melhor


def _ordem(lig: Ligacao) -> tuple:
    return (lig.situacao == "certa", lig.como == "identificador", lig.pontos)


# ---------------------------------------------------------------------------------------------------------
# As conferências.

def _raiz(palavra: str) -> str:
    return palavra[:TAMANHO_DA_RAIZ]


def _sem_plural(palavra: str) -> str:
    if palavra.endswith("oes"):
        return palavra[:-3] + "ao"
    if palavra.endswith("ais"):
        return palavra[:-3] + "al"
    if palavra.endswith("s") and not palavra.endswith("ss") and len(palavra) > 4:
        return palavra[:-1]
    return palavra


def raizes_do_texto(texto: str | None) -> set[str]:
    """As palavras que dizem o que se compra, sem plural: 4 letras ou mais, sem as de qualquer objeto. Comparar pelas
    5 primeiras letras juntava "médicos" e "medicamentos", "condicionado" e "condições", e por isso o texto compara a
    palavra inteira (só o plural cai)."""
    return {_sem_plural(p) for p in palavras(texto) if len(p) >= 4 and p not in PALAVRAS_DE_QUALQUER_OBJETO}


def _raizes_da_unidade(nome: str | None) -> set[str] | None:
    """As raízes que identificam a unidade, ou None quando o nome é vazio ou genérico.

    "FMS FUNDO MUNICIPAL DE SAUDE" e " Secretaria Municipal de Saúde" dão o mesmo conjunto ({"saude"}). A sigla que vem
    antes de "fundo", "autarquia", "fundação" ou "instituto" é descartada (FMS, TRANSCON, PARC)."""
    if not nome or not nome.strip():
        return None
    todas = palavras_na_ordem(nome)
    if any(p in TIPOS_QUE_TRAZEM_SIGLA for p in todas[1:]):
        todas = todas[1:]
    uteis = [p for p in todas if p not in PALAVRAS_DE_TIPO_DE_UNIDADE]
    if not uteis or any(p in UNIDADES_GENERICAS for p in uteis):
        return None
    return {_raiz(p) for p in uteis}


def palavras_na_ordem(texto: str) -> list[str]:
    """As palavras do texto na ordem em que aparecem (palavras() devolve conjunto e perde a ordem)."""
    chao = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower()
    return re.findall(r"[a-z0-9]{2,}", chao)


def comparar_secretarias(a: str | None, b: str | None) -> str:
    """"mesma", "outra", "parecida" ou "desconhecida".

    mesma: as raízes são as mesmas. outra: nenhuma raiz em comum. parecida: algo em comum e algo diferente (por exemplo,
    "Desenvolvimento Social" contra "Assistência Social", ou o nome que o Tribunal corta em 50 letras). desconhecida: um
    dos lados vem vazio ou genérico. O cadastro de secretarias (passos 4 e 12) vai trocar esta regra por casamento
    exato, e o resultado "parecida" é o que ele vai resolver."""
    ra, rb = _raizes_da_unidade(a), _raizes_da_unidade(b)
    if ra is None or rb is None:
        return "desconhecida"
    if ra == rb:
        return "mesma"
    if not ra & rb:
        return "outra"
    return "parecida"


def _texto_da_linha(linha: Mapping[str, Any]) -> str:
    return " ".join(str(linha.get(c) or "") for c in ("descricao", "classe_nome", "grupo_contratacao"))


def _dias_entre(a: str | None, b: str | None) -> int | None:
    try:
        return abs((dt.date.fromisoformat((a or "")[:10]) - dt.date.fromisoformat((b or "")[:10])).days)
    except ValueError:
        return None


def _ano_de(data: str | None) -> int | None:
    return int(data[:4]) if data and data[:4].isdigit() else None


# ---------------------------------------------------------------------------------------------------------
# Os alvos.

def alvo_da_compra(linha: Mapping[str, Any]) -> Alvo:
    """A linha de compra_publicada_do_orgao como Alvo. A compra cancelada não entra."""
    valor = linha.get("valor_final") or linha.get("valor_estimado")
    return Alvo("compra", linha["chave_origem"], "pncp", linha.get("unidade"), linha.get("objeto"), valor,
                linha.get("publicada_em"))


def alvo_do_contrato_do_tribunal(linha: Mapping[str, Any]) -> Alvo:
    """A linha de contrato_do_tribunal_de_contas_de_minas (com a unidade, migração 0027) como Alvo. Quando a unidade do
    contrato vem vazia, vale o nome do órgão, que é a unidade das autarquias e fundações."""
    return Alvo("contrato", linha["numero_sequencial_no_tribunal"], "tce_mg", linha.get("unidade") or linha.get("nome_do_orgao"),
                linha.get("objeto"), linha.get("valor_do_contrato"), linha.get("assinado_em"))


def alvo_do_contrato_do_portal(item: Mapping[str, Any]) -> Alvo:
    """O contrato da consulta pública de contratos do portal federal (PNCP) como Alvo. Ele traz a chave da compra de onde
    nasceu (numeroControlePncpCompra), e é por ela que o contrato liga à compra."""
    valor = item.get("valorGlobal") or item.get("valorInicial")
    unidade = (item.get("unidadeOrgao") or {}).get("nomeUnidade")
    return Alvo("contrato", item["numeroControlePNCP"], "pncp", unidade, item.get("objetoContrato"),
                valor if isinstance(valor, (int, float)) else None, item.get("dataAssinatura"),
                item.get("numeroControlePncpCompra") or None)


def contratos_por_identificador(compras: Iterable[Alvo], contratos: Iterable[Alvo]) -> list[tuple[str, str]]:
    """Os pares (chave da compra, chave do contrato) que a fonte do contrato ligou pelo identificador, só quando a compra
    está entre as dadas."""
    chaves = {c.chave for c in compras}
    return [(c.chave_da_compra, c.chave) for c in contratos if c.chave_da_compra in chaves]


# ---------------------------------------------------------------------------------------------------------
# A ligação.

def _comparar(linha: Mapping[str, Any], raizes_da_linha: set[str], alvo: Alvo) -> Ligacao | None:
    """A ligação de comparação entre uma linha e um alvo, ou None quando o alvo não serve nem de dúvida."""
    if _ano_de(alvo.data) != linha["ano"]:
        return None
    secretaria = comparar_secretarias(linha.get("unidade_requisitante"), alvo.unidade)
    if secretaria == "outra":
        return None
    valor_da_linha = linha.get("valor_total")
    if valor_da_linha and alvo.valor and alvo.valor > valor_da_linha * TETO_DE_VALOR:
        return None
    em_comum = raizes_da_linha & raizes_do_texto(alvo.objeto)
    if not em_comum:
        return None
    cobertura = len(em_comum) / len(raizes_da_linha)
    dias = _dias_entre(linha.get("data_desejada"), alvo.data)
    mesma = secretaria == "mesma"
    valor_perto = valores_parecidos(valor_da_linha, alvo.valor)
    valor_igual = bool(valor_da_linha and alvo.valor and abs(valor_da_linha - alvo.valor) <= REAIS_DO_VALOR_IGUAL)
    texto_forte = cobertura >= COBERTURA_PARA_SER_CERTA and len(em_comum) >= PALAVRAS_PARA_SER_CERTA
    data_proxima = dias is not None and dias <= DIAS_DE_DATA_PROXIMA
    # Certa: a secretaria é a mesma, com ao menos uma palavra em comum, e o valor é igual ao da linha (com 1 real de folga,
    # porque valor "perto" por 1% coincide à toa: as 580 linhas têm valores densos), ou o texto é forte com
    # PALAVRAS_SO_PELO_TEXTO palavras. Dúvida: algum sinal além de uma palavra solta em comum.
    certa = mesma and (valor_igual or (texto_forte and len(em_comum) >= PALAVRAS_SO_PELO_TEXTO))
    sinal = ((valor_perto and (mesma or len(em_comum) >= 2)) or texto_forte
             or (mesma and len(em_comum) >= 2 and cobertura >= COBERTURA_MINIMA_DA_DUVIDA))
    if not certa and not sinal:
        return None
    motivo: dict[str, Any] = {
        "secretaria": secretaria, "palavras_em_comum": sorted(em_comum), "cobertura": round(cobertura, 2),
        "valor_da_linha": valor_da_linha, "valor_do_alvo": alvo.valor, "valor_igual": valor_igual,
        "valor_bate_com_1_porcento": valor_perto,
        "dias_da_data_desejada": dias,
    }
    if not certa:
        motivo["por_que_duvida"] = _por_que_duvida(secretaria, valor_igual, valor_perto, len(em_comum), cobertura)
    pontos = mesma + texto_forte + valor_perto + data_proxima
    return Ligacao(linha["id_pca"], linha["numero_item"], alvo.tipo, alvo.chave, alvo.fonte, "certa" if certa else "duvida",
                   "comparacao", int(pontos), motivo)


def _por_que_duvida(secretaria: str, valor_igual: bool, valor_perto: bool, em_comum: int, cobertura: float) -> str:
    razoes = []
    if secretaria == "desconhecida":
        razoes.append("secretaria da linha ou do alvo vazia ou genérica")
    elif secretaria == "parecida":
        razoes.append("secretaria só parecida")
    if not valor_igual:
        razoes.append("valor perto da linha (1%), mas não igual" if valor_perto else "valor diferente do da linha")
    if em_comum < PALAVRAS_SO_PELO_TEXTO:
        razoes.append(f"só {em_comum} palavra(s) em comum, e o texto sozinho pede {PALAVRAS_SO_PELO_TEXTO}")
    elif cobertura < COBERTURA_PARA_SER_CERTA:
        razoes.append(f"o objeto cobre só {round(cobertura * 100)}% das palavras da linha")
    return "; ".join(razoes)


def ligar(linhas: Sequence[Mapping[str, Any]], compras: Iterable[Alvo], contratos: Iterable[Alvo]) -> ResultadoDaLigacao:
    """Liga cada linha do plano às compras e aos contratos do mesmo ano. Cada linha traz as colunas de item_do_plano_anual
    (id_pca, numero_item, ano, unidade_requisitante, descricao, classe_nome, grupo_contratacao, valor_total,
    data_desejada)."""
    compras, contratos = list(compras), list(contratos)
    por_compra = {c.chave: c for c in compras}
    contratos_da_compra: dict[str, list[Alvo]] = defaultdict(list)
    for contrato in contratos:
        if contrato.chave_da_compra and contrato.chave_da_compra in por_compra:
            contratos_da_compra[contrato.chave_da_compra].append(contrato)
    todas: list[Ligacao] = []
    for linha in linhas:
        raizes = raizes_do_texto(_texto_da_linha(linha))
        da_linha: list[Ligacao] = []
        if raizes:
            for alvo in (*compras, *contratos):
                lig = _comparar(linha, raizes, alvo)
                if lig is not None:
                    da_linha.append(lig)
        # O identificador: a compra leva junto o contrato que a fonte ligou a ela. Compra certa dá contrato certo, e compra
        # em dúvida dá contrato em dúvida (a ligação do contrato à compra é certa, a da linha à compra não é).
        for lig in [l for l in da_linha if l.tipo_alvo == "compra"]:
            for contrato in contratos_da_compra.get(lig.chave_alvo, []):
                da_linha = [l for l in da_linha if not (l.tipo_alvo == "contrato" and l.chave_alvo == contrato.chave
                                                        and l.fonte_do_alvo == contrato.fonte and l.situacao == "duvida")]
                if any(l.tipo_alvo == "contrato" and l.chave_alvo == contrato.chave and l.fonte_do_alvo == contrato.fonte
                       and l.situacao == "certa" for l in da_linha):
                    continue
                da_linha.append(Ligacao(linha["id_pca"], linha["numero_item"], "contrato", contrato.chave, contrato.fonte,
                                        lig.situacao, "identificador", 4 if lig.situacao == "certa" else 1,
                                        {"pela_compra": lig.chave_alvo, "situacao_da_compra": lig.situacao}))
        for tipo in TIPOS:
            deste_tipo = sorted((l for l in da_linha if l.tipo_alvo == tipo), key=_ordem, reverse=True)
            todas.extend(deste_tipo[:MAXIMO_POR_TIPO])
    return ResultadoDaLigacao(todas, _estados(linhas, todas))


def _estados(linhas: Sequence[Mapping[str, Any]], ligacoes: Iterable[Ligacao]) -> dict[tuple[str, int], str]:
    certas: dict[tuple[str, int], set[str]] = defaultdict(set)
    qualquer: set[tuple[str, int]] = set()
    for lig in ligacoes:
        chave = (lig.id_pca, lig.numero_item)
        qualquer.add(chave)
        if lig.situacao == "certa":
            certas[chave].add(lig.tipo_alvo)
    estados = {}
    for linha in linhas:
        chave = (linha["id_pca"], linha["numero_item"])
        if "contrato" in certas[chave]:
            estados[chave] = "contrato"
        elif "compra" in certas[chave]:
            estados[chave] = "compra"
        elif chave in qualquer:
            estados[chave] = "em_duvida"
        else:
            estados[chave] = "sem_ligacao"
    return estados


# ---------------------------------------------------------------------------------------------------------
# O banco do piloto.

def _colunas_da_linha() -> str:
    return ("id_pca, numero_item, ano, unidade_requisitante, descricao, classe_nome, grupo_contratacao, valor_total, "
            "data_desejada")


def ler_linhas(con: db.Conexao, cnpj: str, ano: int) -> list[dict]:
    """As linhas vivas (não retiradas) do plano de um órgão e ano."""
    nomes = [c.strip() for c in _colunas_da_linha().split(",")]
    consulta = (f"SELECT {_colunas_da_linha()} FROM item_do_plano_anual WHERE cnpj_orgao = %s AND ano = %s "
                "AND retirado_em IS NULL ORDER BY id_pca, numero_item")
    return [dict(zip(nomes, tuple(r))) for r in con.execute(consulta, (cnpj, ano)).fetchall()]


def ler_compras(con: db.Conexao, cnpj: str) -> list[Alvo]:
    """As compras não canceladas de um órgão, no banco do piloto."""
    campos = ("chave_origem", "unidade", "objeto", "valor_final", "valor_estimado", "publicada_em")
    linhas = con.execute(f"SELECT {', '.join(campos)} FROM compra_publicada_do_orgao WHERE cnpj_orgao = %s AND cancelada = 0",
                         (cnpj,)).fetchall()
    return [alvo_da_compra(dict(zip(campos, tuple(r)))) for r in linhas]


@dataclass
class ResultadoDaGravacao:
    gravadas: int
    apagadas: int


def inserir(con: db.Conexao, lig: Ligacao, agora: str) -> None:
    con.execute(
        "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, "
        "como, pontos, motivo, calculada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (lig.id_pca, lig.numero_item, lig.tipo_alvo, lig.chave_alvo, lig.fonte_do_alvo, lig.situacao, lig.como,
         lig.pontos, json.dumps(lig.motivo, ensure_ascii=False, sort_keys=True), agora))


def gravar(con: db.Conexao, linhas: Sequence[Mapping[str, Any]], resultado: ResultadoDaLigacao,
           agora: str | None = None) -> ResultadoDaGravacao:
    """Troca, numa transação, as ligações das linhas dadas pelas calculadas agora. Repetir o cálculo com o mesmo dado
    regrava as mesmas ligações (mesmas chaves, mesmo conteúdo)."""
    from contato.banco_do_piloto import agora_iso
    agora = agora or agora_iso()
    chaves = [(l["id_pca"], l["numero_item"]) for l in linhas]
    apagadas = 0
    with db.escrever(con):
        for id_pca, numero in chaves:
            apagadas += con.execute("DELETE FROM ligacao_do_plano_anual WHERE id_pca = %s AND numero_item = %s",
                                    (id_pca, numero)).rowcount
        for lig in resultado.ligacoes:
            inserir(con, lig, agora)
    return ResultadoDaGravacao(len(resultado.ligacoes), apagadas)


def ligar_e_gravar(con: db.Conexao, cnpj: str, ano: int, contratos: Iterable[Alvo],
                   agora: str | None = None) -> ResultadoDaLigacao:
    """Lê o plano e as compras do banco do piloto, liga aos contratos dados e grava."""
    linhas = ler_linhas(con, cnpj, ano)
    resultado = ligar(linhas, ler_compras(con, cnpj), contratos)
    gravar(con, linhas, resultado, agora)
    return resultado


def situacao_das_linhas(con: db.Conexao, cnpj: str, ano: int, hoje: dt.date) -> list[dict]:
    """O que o painel mostra: uma linha por item vivo do plano, com a secretaria que o plano traz, o estado (contrato,
    compra, em_duvida, sem_ligacao), se a data desejada já passou e quantas ligações de cada tipo e situação ela tem."""
    consulta = (
        "SELECT i.id_pca, i.numero_item, i.unidade_requisitante, i.descricao, i.valor_total, i.data_desejada, "
        "COALESCE(SUM(CASE WHEN l.tipo_alvo = 'contrato' AND l.situacao = 'certa' THEN 1 ELSE 0 END), 0), "
        "COALESCE(SUM(CASE WHEN l.tipo_alvo = 'compra' AND l.situacao = 'certa' THEN 1 ELSE 0 END), 0), "
        "COALESCE(SUM(CASE WHEN l.situacao = 'duvida' THEN 1 ELSE 0 END), 0) "
        "FROM item_do_plano_anual i LEFT JOIN ligacao_do_plano_anual l ON l.id_pca = i.id_pca AND l.numero_item = i.numero_item "
        "WHERE i.cnpj_orgao = %s AND i.ano = %s AND i.retirado_em IS NULL "
        "GROUP BY i.id_pca, i.numero_item, i.unidade_requisitante, i.descricao, i.valor_total, i.data_desejada "
        "ORDER BY i.id_pca, i.numero_item")
    saida = []
    for r in con.execute(consulta, (cnpj, ano)).fetchall():
        id_pca, numero, unidade, descricao, valor, desejada, contratos, compras, duvidas = tuple(r)
        estado = "contrato" if contratos else "compra" if compras else "em_duvida" if duvidas else "sem_ligacao"
        saida.append({"id_pca": id_pca, "numero_item": numero, "secretaria_do_plano": (unidade or "").strip() or None,
                      "descricao": descricao, "valor_total": valor, "data_desejada": desejada, "estado": estado,
                      "passou_da_data_desejada": bool(desejada and desejada[:10] < hoje.isoformat() and estado != "contrato"),
                      "contratos_certos": int(contratos), "compras_certas": int(compras), "ligacoes_em_duvida": int(duvidas)})
    return saida
