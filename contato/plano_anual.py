"""O leitor do plano anual de contratações de um órgão, pela consulta pública do portal federal (PNCP), 18/12/2026.

Entrada: o CNPJ de um órgão e o ano do plano. O órgão é dado, não código: qualquer prefeitura entra com o CNPJ dela.
O que acontece:
1- a consulta de plano anual do portal (pca/atualizacao) filtra por data de atualização e recusa janela de mais de
   365 dias (HTTP 422, medido em 18/12/2026). Por isso o leitor pede uma janela por ano-calendário, do ano anterior ao
   seguinte ao do plano (as que já começaram), porque o plano aparece só na janela do ano em que foi atualizado pela
   última vez: o de 2025 de Contagem foi atualizado em 10/01/2026. Só ficam os planos com anoPca igual ao ano pedido.
2- a página tem até 500 ITENS (não planos), e o item de um mesmo plano pode cair em duas páginas seguidas. O leitor
   junta pelo par (idPcaPncp, numeroItem) e lê a janela pela função que conta (laco.ler_novos, 24/12/2026): os itens
   diferentes têm de ser tantos quantos o totalRegistros do portal. Diferença recusa a leitura (LeituraIncompleta), e nada
   é gravado. Antes a conta era a soma das páginas, e um item repetido escondia um pulado, que o banco marcava como
   retirado do plano. A janela que vem vazia é pedida de novo antes de valer como "sem plano".
   O grupoContratacaoCodigo (28-2027) é o "Identificador da Futura Contratação", e NÃO é o número da demanda (DFD, 28/2027): em 31/12/2026 os dois eram
   diferentes em todas as 1.090 linhas de 2026 e 2027, e 156 dos 208 códigos de 2027 são também o número de outra demanda. O portal não traz a demanda.
3- cada item vira uma linha com os campos de COLUNAS_ITEM. A unidade requisitante (a secretaria que pediu) vem do
   portal e pode vir vazia: em 18/12/2026, 427 dos 580 itens do plano de 2026 de Contagem vieram sem ela. Quem precisa da
   secretaria desses itens é o passo 12 (secretaria de cada linha), que o leitor não faz.
4- procurar_demanda não vai à rede: recebe o número da demanda que a pessoa escreveu, o ano da compra e as demandas conhecidas, e diz se ela é do ano da
   compra ou de outro ano.
Saída: a lista de PlanoLido (um por idPcaPncp), com o cabeçalho, as linhas e o total de itens que o portal informou.
Sem plano publicado, a lista vem vazia, e isso não é erro.

A gravação no banco (a comparação com o que já estava e o histórico de mudança) está em contato/banco_do_piloto.py.
Quando o portal não traz o plano e só o PDF publicado pelo órgão existe, o caminho com o Haiku depende da gravação de
cada chamada de IA (passo 3) e não está aqui: o leitor devolve a lista vazia e quem chama decide.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from carga_mapa import pncp

PADRAO_CNPJ_TAMANHO = 14
PAGINAS_DA_JANELA = 10_000  # sem teto: um plano tem poucas páginas de 500 itens


class LeituraIncompleta(RuntimeError):
    """O portal disse ter mais (ou menos) itens do que o leitor recebeu. Nada é gravado."""


@dataclass
class PlanoLido:
    id_pca: str
    cnpj_orgao: str
    ano: int
    cabecalho: dict
    itens: list[dict] = field(default_factory=list)  # as linhas de item, já no formato do banco

    @property
    def valor_total(self) -> float:
        return round(sum(i["valor_total"] or 0 for i in self.itens), 2)


def _texto(valor: object) -> str | None:
    if valor is None or isinstance(valor, (dict, list)):
        return None
    texto = str(valor).strip()
    return texto or None


def _numero(valor: object) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return float(valor)


def janelas_do_ano(ano: int, hoje: dt.date) -> list[tuple[str, str]]:
    """As janelas AAAAMMDD de atualização que cobrem os planos de um ano, uma por ano-calendário (365 dias no máximo).

    Vão do ano anterior ao seguinte ao do plano, porque o plano de 2025 de Contagem foi atualizado em 10/01/2026. Janela
    que começa depois de hoje fica de fora, porque nada foi atualizado nela ainda."""
    return [(f"{y}0101", f"{y}1231") for y in (ano - 1, ano, ano + 1) if y <= hoje.year]


def linha_do_item(item: dict) -> dict:
    """Uma linha de item do plano, como a consulta do portal devolve, com os nomes das colunas do banco."""
    return {
        "numero_item": int(item["numeroItem"]),
        "unidade_requisitante": _texto(item.get("unidadeRequisitante")),
        "descricao": _texto(item.get("descricaoItem")),
        "codigo_item": _texto(item.get("codigoItem")),
        "categoria": _texto(item.get("categoriaItemPcaNome")),
        "classe_codigo": _texto(item.get("classificacaoSuperiorCodigo")),
        "classe_nome": _texto(item.get("classificacaoSuperiorNome")),
        "grupo_contratacao": _texto(item.get("grupoContratacaoNome")),
        "grupo_contratacao_codigo": _texto(item.get("grupoContratacaoCodigo")),
        "quantidade": _numero(item.get("quantidadeEstimada")),
        "unidade_de_fornecimento": _texto(item.get("unidadeFornecimento")),
        "valor_unitario": _numero(item.get("valorUnitario")),
        "valor_total": _numero(item.get("valorTotal")),
        "data_desejada": _texto(item.get("dataDesejada")),
        "incluido_em": _texto(item.get("dataInclusao")),
        "atualizado_no_portal_em": _texto(item.get("dataAtualizacao")),
    }


def cabecalho_do_plano(plano: dict) -> dict:
    return {
        "id_pca": str(plano["idPcaPncp"]),
        "cnpj_orgao": _texto(plano.get("orgaoEntidadeCnpj")),
        "ano": int(plano["anoPca"]),
        "unidade_codigo": _texto(plano.get("codigoUnidade")),
        "unidade": _texto(plano.get("nomeUnidade")),
        "publicado_em": _texto(plano.get("dataPublicacaoPNCP")),
        "atualizado_no_portal_em": _texto(plano.get("dataAtualizacaoGlobalPCA")),
    }


class _ItensDaJanela:
    """Uma janela da consulta do plano com a cara do cliente que laco.ler_novos usa. O total do portal conta itens, e cada
    página traz planos com itens dentro: aqui cada item é um registro, com o plano dele junto. A consulta recusa janela de mais
    de 365 dias, então a outra pergunta da janela vazia (ate) é a mesma janela, pedida de novo."""

    TAMANHO = pncp.TAMANHO_PAGINA_PCA  # os itens da página cheia

    def __init__(self, cliente: pncp.Cliente, cnpj: str, inicio: str, fim: str) -> None:
        self.cliente, self.cnpj, self.inicio, self.fim = cliente, cnpj, inicio, fim

    def pagina(self, rota: str, dia: str, modalidade: int, numero: int, uf: str | None = None, ate: str | None = None) -> pncp.Pagina:
        pagina = self.cliente.ler_url(pncp.montar_url_pca(self.cnpj, self.inicio, self.fim, numero), numero,
                                      f"pca {self.cnpj} {self.inicio}-{self.fim} pagina {numero}")
        return replace(pagina, itens=[
            {"numeroControlePNCP": f"{plano['idPcaPncp']} item {item['numeroItem']}", "dataPublicacaoPncp": self.inicio, "plano": plano,
             "item": item} for plano in pagina.itens for item in plano.get("itens") or []])


def _ler_janela(cliente: pncp.Cliente, cnpj: str, inicio: str, fim: str, ano: int) -> dict[str, PlanoLido]:
    from carga_mapa import laco

    lido = laco.ler_novos(_ItensDaJanela(cliente, cnpj, inicio, fim), "publicacao", fim, 0, None, paginas_max=PAGINAS_DA_JANELA,
                          fecha=dt.datetime.strptime(fim, "%Y%m%d").date())
    if lido["faltam"]:
        raise LeituraIncompleta(f"o portal disse ter {lido['total']} itens do plano de {cnpj} entre {inicio} e {fim}, e vieram "
                                f"{len(lido['novos'])} diferentes")
    planos: dict[str, PlanoLido] = {}
    for registro in lido["novos"]:
        if int(registro["plano"]["anoPca"]) != ano:
            continue
        cab = cabecalho_do_plano(registro["plano"])
        plano = planos.setdefault(cab["id_pca"], PlanoLido(cab["id_pca"], cab["cnpj_orgao"] or cnpj, ano, cab))
        plano.itens.append(linha_do_item(registro["item"]))
    return planos


def ler_plano(cliente: pncp.Cliente, cnpj: str, ano: int, hoje: dt.date) -> list[PlanoLido]:
    """Todos os planos do ano de um órgão (em geral um só), com os itens juntados e sem repetição."""
    if len(cnpj) != PADRAO_CNPJ_TAMANHO or not cnpj.isalnum():
        raise ValueError(f"CNPJ de 14 caracteres, sem pontuação: {cnpj!r}")
    todos: dict[str, PlanoLido] = {}
    for inicio, fim in janelas_do_ano(ano, hoje):
        for id_pca, lido in _ler_janela(cliente, cnpj, inicio, fim, ano).items():
            if id_pca in todos:
                todos[id_pca].itens.extend(lido.itens)
            else:
                todos[id_pca] = lido
    for lido in todos.values():
        por_numero: dict[int, dict] = {}
        for linha in lido.itens:  # o último item lido de um número repetido vale
            por_numero[linha["numero_item"]] = linha
        lido.itens = [por_numero[n] for n in sorted(por_numero)]
    return list(todos.values())


def anos_da_rotina(hoje: dt.date) -> list[int]:
    """Os anos que a rotina confere: o ano corrente (mudança do plano) e o seguinte (o plano novo, quando sair)."""
    return [hoje.year, hoje.year + 1]


# ---------- o número da demanda que a pessoa escreve ----------

# Um número só, com o ano depois de barra, traço, ponto, espaço ou "de". Dois números no campo não dizem qual é a demanda
NUMERO_ESCRITO = re.compile(r"\D*0*(\d{1,5})(?:(?:\s*(?:[/\\.\-\u2013]|de)\s*|\s+)(\d{4}|\d{2}))?\D*", re.IGNORECASE)
MILHAR = re.compile(r"(?<!\d)(\d{1,2})\.(\d{3})(?!\d)")


def ler_demanda(escrito: object, ano_da_compra: int) -> tuple[int, int] | None:
    """(o número, o ano) da demanda escrita por uma pessoa: 630/2026, 630-2026, 630/26, 630 de 2026, 1.541/2026 ou 630. Sem o ano, vale o da compra. O ano pela metade (630/202) não é lido."""
    achado = NUMERO_ESCRITO.fullmatch(MILHAR.sub(r"\1\2", str(escrito or "")))
    if achado is None or not int(achado[1]):
        return None
    return int(achado[1]), ano_da_compra if not achado[2] else int(achado[2]) + (2000 if len(achado[2]) == 2 else 0)


def procurar_demanda(escrito: object, demandas: Mapping[str, Sequence[Mapping[str, Any]]], ano_da_compra: int) -> dict[str, Any]:
    """A demanda que a pessoa escreveu, procurada em `demandas`, que é {"630/2026": [{"ano", "numero", "classe", "valor"}, ...]}, o formato de
    contato/demanda_no_plano.py (da_secretaria).

    situacao: "achada" (é do ano da compra e está em `demandas`), "nao_achada" (é do ano da compra e não está), "de_outro_ano" (a pessoa escreveu outro ano, esteja
    ela em `demandas` ou não) ou "sem_numero" (não deu para ler um número). `demanda` e `ano` são os da que a pessoa escreveu, e `linhas` são as dela, nunca as de
    outra: o número sem ano que só existe no plano de outro ano volta como nao_achada."""
    lida = ler_demanda(escrito, ano_da_compra)
    if lida is None:
        return {"situacao": "sem_numero", "demanda": None, "ano": None, "linhas": []}
    demanda = f"{lida[0]}/{lida[1]}"
    linhas = list(demandas.get(demanda) or [])
    return {"situacao": "de_outro_ano" if lida[1] != ano_da_compra else "achada" if linhas else "nao_achada", "demanda": demanda, "ano": lida[1], "linhas": linhas}
