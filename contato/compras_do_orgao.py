"""O leitor das compras que um órgão publicou no portal federal (PNCP) desde uma data, 18/12/2026.

Entrada: o CNPJ de um órgão e o período (dois dias, no máximo 365 de distância). O órgão é dado: qualquer prefeitura entra
com o CNPJ dela, e o leitor não conhece cidade.
O que acontece:
1- a consulta de compras do portal (contratacoes/publicacao) exige a modalidade, então o leitor pede uma modalidade
   por vez (as 13 de MODALIDADES) e lê todas as páginas de 50. A resposta do portal por CNPJ levou 55 s numa página de
   50 compras (medido em 18/12/2026), e por isso o cliente é o da lista de contratos: espera de 55 s e duas tentativas.
2- cada compra vira uma linha pela mesma função que a captação usa (carga_mapa/publicacao.py, linha), mais o ano e o
   número da compra e o endereço da compra no portal.
3- a leitura de cada modalidade passa pela função que conta (laco.ler_novos, 24/12/2026): as compras diferentes têm de ser
   tantas quantas o totalRegistros do portal. Diferença recusa a leitura (LeituraIncompleta). Antes a conta era a soma das
   páginas, e uma compra repetida escondia uma pulada. A modalidade que vem vazia é pedida de novo antes de valer.
Saída: a lista de CompraLida com as linhas e o total que o portal informou por modalidade. Modalidade sem compra vem com
total 0.

A gravação no banco está em contato/banco_do_piloto.py. A unidade que publicou a compra (a secretaria) é o nome que o
portal traz, e a ligação dela ao cadastro de secretarias é o passo 12.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from carga_mapa import pncp
from carga_mapa import publicacao as publicacao_pncp

# Os códigos de modalidade da Lei 14.133 no portal (manual do PNCP, tabela de domínio).
MODALIDADES = {
    1: "Leilão - Eletrônico", 2: "Diálogo Competitivo", 3: "Concurso", 4: "Concorrência - Eletrônica",
    5: "Concorrência - Presencial", 6: "Pregão - Eletrônico", 7: "Pregão - Presencial", 8: "Dispensa",
    9: "Inexigibilidade", 10: "Manifestação de Interesse", 11: "Pré-qualificação", 12: "Credenciamento",
    13: "Leilão - Presencial",
}
PAGINAS_DA_MODALIDADE = 10_000  # sem teto: um órgão tem poucas páginas de 50 compras por ano
PAGINA_DA_COMPRA = "https://pncp.gov.br/app/editais/{cnpj}/{ano}/{sequencial}"


class LeituraIncompleta(RuntimeError):
    """O portal disse ter mais (ou menos) compras do que o leitor recebeu. Nada é gravado."""


@dataclass
class CompraLida:
    modalidade: int
    total_na_fonte: int
    linhas: list[dict] = field(default_factory=list)


def link_da_compra(numero_controle: str | None) -> str | None:
    """O endereço da compra no portal, a partir do número de controle (CNPJ-1-SEQUENCIAL/ANO)."""
    try:
        chave, ano = (numero_controle or "").split("/")
        cnpj, _, sequencial = chave.split("-")
        return PAGINA_DA_COMPRA.format(cnpj=cnpj, ano=int(ano), sequencial=int(sequencial))
    except ValueError:
        return None


def linha_da_compra(item: dict) -> dict:
    """A linha de compra_publicada_do_orgao, com os campos da captação mais ano, número e endereço no portal."""
    base = publicacao_pncp.linha(item, pncp.CAMPO_HORA["publicacao"])
    ano = item.get("anoCompra")
    return {
        "chave_origem": base["chave_origem"],
        "cnpj_orgao": base["cnpj_orgao"],
        "orgao": base["orgao"],
        "unidade_codigo": base["unidade_codigo"],
        "unidade": base["unidade"],
        "ano_da_compra": ano if isinstance(ano, int) and not isinstance(ano, bool) else None,
        "numero_da_compra": base["numero_da_compra"],
        "processo": base["processo"],
        "modalidade": base["modalidade"],
        "modalidade_nome": base["modalidade_nome"],
        "modo_disputa": base["modo_disputa"],
        "amparo_legal": base["amparo_legal"],
        "registro_preco": base["registro_preco"],
        "objeto": base["objeto"],
        "valor_estimado": base["valor_estimado"],
        "valor_final": base["valor_final"],
        "situacao": base["situacao"],
        "cancelada": base["cancelada"],
        "publicada_em": base["publicada_em"],
        "atualizada_no_portal_em": base["atualizada_no_portal_em"],
        "link_do_portal": link_da_compra(base["chave_origem"]),
        "link_do_sistema_de_origem": base["link_origem"],
    }


def ler_pagina(cliente: pncp.Cliente, cnpj: str, inicio: str, fim: str, modalidade: int, numero: int) -> tuple[pncp.Pagina, list[dict]]:
    """Uma página de compras de uma modalidade: a página do portal e as linhas das compras que têm número de controle."""
    url = pncp.montar_url_compras_do_orgao(cnpj, inicio, fim, modalidade, numero)
    pagina = cliente.ler_url(url, numero, f"compras {cnpj} {inicio}-{fim} modalidade {modalidade} pagina {numero}")
    return pagina, [linha_da_compra(i) for i in pagina.itens if i.get("numeroControlePNCP")]


def ler_pagina_do_municipio(cliente: pncp.Cliente, ibge: str, inicio: str, fim: str, modalidade: int,
                            numero: int) -> tuple[pncp.Pagina, list[dict]]:
    """Uma página de compras de uma modalidade para o município inteiro (todos os órgãos com unidade nele), em linhas."""
    url = pncp.montar_url_compras_do_municipio(ibge, inicio, fim, modalidade, numero)
    pagina = cliente.ler_url(url, numero, f"compras do municipio {ibge} {inicio}-{fim} modalidade {modalidade} pagina {numero}")
    return pagina, [linha_da_compra(i) for i in pagina.itens if i.get("numeroControlePNCP")]


class _ComprasDoOrgao:
    """As compras de um órgão num período, com a cara do cliente que laco.ler_novos usa. O período já pode ter 365 dias, que é o
    máximo da consulta, então a outra pergunta da lista vazia (ate) é o mesmo período, pedido de novo."""

    def __init__(self, cliente: pncp.Cliente, cnpj: str, inicio: str, fim: str) -> None:
        self.cliente, self.cnpj, self.inicio, self.fim = cliente, cnpj, inicio, fim

    def pagina(self, rota: str, dia: str, modalidade: int, numero: int, uf: str | None = None, ate: str | None = None) -> pncp.Pagina:
        return ler_pagina(self.cliente, self.cnpj, self.inicio, self.fim, modalidade, numero)[0]


def ler_modalidade(cliente: pncp.Cliente, cnpj: str, inicio: str, fim: str, modalidade: int) -> CompraLida:
    """Todas as páginas de uma modalidade, sem repetir número de controle."""
    from carga_mapa import laco

    lido = laco.ler_novos(_ComprasDoOrgao(cliente, cnpj, inicio, fim), "publicacao", fim, modalidade, None,
                          paginas_max=PAGINAS_DA_MODALIDADE, fecha=dt.datetime.strptime(fim, "%Y%m%d").date())
    if lido["faltam"]:
        raise LeituraIncompleta(f"o portal disse ter {lido['total']} compras de {cnpj} na modalidade {modalidade} entre {inicio} e {fim}, "
                                f"e vieram {len(lido['novos'])} diferentes")
    por_chave = {i["numeroControlePNCP"]: linha_da_compra(i) for i in lido["novos"] if i.get("numeroControlePNCP")}
    return CompraLida(modalidade, int(lido["total"] or 0), list(por_chave.values()))


def ler_compras(cliente: pncp.Cliente, cnpj: str, inicio: dt.date, fim: dt.date,
                modalidades: tuple[int, ...] | None = None) -> list[CompraLida]:
    """As compras de um órgão entre dois dias, uma leitura por modalidade."""
    if (fim - inicio).days > pncp.JANELA_MAXIMA_DIAS:
        raise ValueError("o periodo passa de 365 dias: leia um ano de cada vez")
    if fim < inicio:
        raise ValueError("o fim vem antes do inicio")
    return [ler_modalidade(cliente, cnpj, inicio.strftime("%Y%m%d"), fim.strftime("%Y%m%d"), m)
            for m in (modalidades or tuple(MODALIDADES))]
