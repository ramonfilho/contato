"""O leitor das atas de registro de preços que um órgão publicou no portal federal (PNCP), 18/12/2026.

Para que serve: a compra por registro de preços gera uma ata e não um contrato (26 dos 50 pregões de Contagem são assim), e sem ler a
ata a linha do plano atendida por registro de preços aparece só como "virou compra". Este leitor traz a ata de cada órgão, com a chave
da compra de onde ela nasceu, para o estado "ata assinada" do painel (entrada 1101 do registro de decisões).
Ele é genérico, como a entrada 1101 pede: recebe o CNPJ de um órgão e um período, não conhece cidade nem cliente, e qualquer outro
sistema (a captação, por exemplo) chama as mesmas funções. A captação segue pausada e não grava ata agora.

Entrada: o CNPJ de um órgão, o período em dois dias AAAAMMDD e um `carga_mapa.pncp.Cliente` (que espera 3 segundos entre um pedido
e o seguinte, tenta de novo com espera crescente em HTTP 429, 5xx e queda de conexão, e se identifica com `carga-mapa/1.0`).
Processamento:
1- um GET em https://pncp.gov.br/api/consulta/v1/atas (consulta de atas por PERÍODO DE VIGÊNCIA, campos do swagger lido em 23/10/2026:
   dataInicial, dataFinal, cnpj, pagina e tamanhoPagina) com 50 atas por página, o mesmo tamanho da lista de compras. O tamanho máximo
   da rota de atas não foi medido, e 50 é o que o portal aceita nas listas vizinhas.
2- cada ata vira uma linha de ata_do_cliente (migração 0011). Só entra a ata cujo órgão (cnpjOrgao) é o CNPJ pedido: o que o portal
   devolve de outro órgão fica contado e fora. Ata sem número de controle não tem chave e fica contada e fora.
3- a leitura confere o total: a soma das atas recebidas tem de ser o totalRegistros que o portal disse ter. Diferença recusa a leitura
   (LeituraIncompleta) e nada é gravado.
Saída: AtasLidas com as linhas, o total que o portal informou e as contagens do que ficou fora. Período sem ata (HTTP 204) volta com 0.
"""
from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field

from carga_mapa import pncp
from carga_mapa import publicacao as publicacao_pncp

FONTE = "pncp"
BASE_ATAS = "https://pncp.gov.br/api/consulta/v1/atas"
TAMANHO_PAGINA_ATAS = 500   # medido em 18/12/2026: o portal devolveu as 402 atas da Prefeitura numa página só (o máximo não foi medido acima disso)
MAXIMO_DE_PAGINAS = 200   # trava contra laço sem fim se o portal repetir páginas: 200 páginas de 500 são 100 mil atas de um só órgão


class LeituraIncompleta(RuntimeError):
    """O portal disse ter mais (ou menos) atas do que o leitor recebeu. Nada é gravado."""


@dataclass
class AtasLidas:
    cnpj: str
    inicio: str
    fim: str
    total_na_fonte: int = 0
    linhas: list[dict] = field(default_factory=list)
    de_outros_orgaos: int = 0
    sem_chave: int = 0


def montar_url_atas(cnpj: str, inicio: str, fim: str, pagina: int, tamanho: int = TAMANHO_PAGINA_ATAS) -> str:
    """O endereço das atas de um órgão com vigência entre duas datas (AAAAMMDD)."""
    return BASE_ATAS + "?" + urllib.parse.urlencode(
        {"dataInicial": inicio, "dataFinal": fim, "cnpj": cnpj, "pagina": pagina, "tamanhoPagina": tamanho})


def linha_da_ata(item: dict) -> dict | None:
    """A linha de ata_do_cliente para uma ata do portal, ou None quando a ata não traz o número de controle (a chave dela)."""
    chave = publicacao_pncp._texto(item.get("numeroControlePNCPAta"))
    if not chave:
        return None
    return {
        "fonte": FONTE,
        "chave_origem": chave,
        "cnpj_orgao": publicacao_pncp._texto(item.get("cnpjOrgao")),
        "chave_da_compra": publicacao_pncp._texto(item.get("numeroControlePNCPCompra")),
        "objeto": publicacao_pncp._texto(item.get("objetoContratacao")),
        "assinada_em": publicacao_pncp._dia(item.get("dataAssinatura")),
        "cancelada": 1 if item.get("cancelado") is True else 0,
    }


def ler_atas_do_orgao(cliente: pncp.Cliente, cnpj: str, inicio: str, fim: str, tamanho: int = TAMANHO_PAGINA_ATAS) -> AtasLidas:
    """Lê todas as páginas das atas de um órgão no período e confere o total. A ata repetida entre páginas vale uma vez, a última leitura."""
    lidas = AtasLidas(cnpj=cnpj, inicio=inicio, fim=fim)
    por_chave: dict[str, dict] = {}
    recebidos = 0
    numero = 1
    while True:
        pagina = cliente.ler_url(montar_url_atas(cnpj, inicio, fim, numero, tamanho), numero, f"atas {cnpj} {inicio} a {fim} pagina {numero}")
        lidas.total_na_fonte = pagina.total_registros
        recebidos += len(pagina.itens)
        for item in pagina.itens:
            linha = linha_da_ata(item)
            if linha is None:
                lidas.sem_chave += 1
            elif linha["cnpj_orgao"] != cnpj:
                lidas.de_outros_orgaos += 1
            else:
                por_chave[linha["chave_origem"]] = linha
        if numero >= pagina.total_paginas or not pagina.itens:
            break
        numero += 1
        if numero > MAXIMO_DE_PAGINAS:
            raise LeituraIncompleta(f"o portal passou de {MAXIMO_DE_PAGINAS} paginas de atas para {cnpj}: a leitura parou")
    if recebidos != lidas.total_na_fonte:
        raise LeituraIncompleta(f"o portal disse ter {lidas.total_na_fonte} atas de {cnpj} entre {inicio} e {fim}, e vieram {recebidos}")
    lidas.linhas = list(por_chave.values())
    return lidas
