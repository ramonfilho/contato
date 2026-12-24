"""As compras do piloto de compras vêm da lista da captação, na cópia noturna (item 0.1.14, 20/12/2026).

Palavras do Ramon, 20/12/2026, 14:54:13: "Mas pq precisamos de algo separado por contagem? Se leu Brasil, contagem tá ali no
meio e é só uma query diferente, não?" Até 19/12/2026 o piloto tinha um leitor próprio do portal federal (contato/compras_leitor.py,
op compras.ler, com os relógios que ficaram depois dele). Agora a captação, que já lê as compras do Brasil inteiro, guarda a compra na tabela
comum publicacao, e esta peça só traz para o piloto as dos órgãos que a lista de órgãos do cliente tem.

Entrada: a configuração da instância (a cidade em [cliente], a data inicial das compras em [leitor].compras_desde), a lista de
CNPJs dos órgãos com situação "incluido" (a mesma que a cópia dos contratos usa) e `pedir`, a função que faz um pedido à captação
(na nuvem invoca a contato-venda-banco, no teste é uma função de mentira).
O que acontece:
1- lê da captação, um CNPJ por vez (como a cópia dos contratos, que com 25 CNPJs numa consulta só estourou o tempo do banco), a
   operação compras.ler_do_cliente na parte "compras", e depois, pelo código IBGE da cidade, a parte "de_fora": as compras da cidade
   que são de órgão fora da lista. Se passar de TEMPO_MAXIMO_S, falha sem gravar nada, e a noite seguinte tenta de novo.
2- põe cada compra no formato da tabela compra_publicada_do_orgao do piloto (linha_do_piloto): as mesmas 22 colunas que o leitor
   do portal gravava. O ano da compra sai do fim do número de controle, o endereço da compra no portal sai do mesmo número, e o
   número que o órgão deu e a hora de atualização no portal vêm das colunas novas da migração 0030 da captação.
3- manda as compras e as de órgão de fora à operação compras_do_cliente.gravar do banco do piloto, que grava só o que mudou, sem
   apagar nada, e na mesma noite pede à operação orgaos_do_cliente.classificar para pôr em dúvida o órgão novo que apareceu.
4- pede à operação copia.conferir do piloto (contato/conferencia_da_copia.py, item 0.1.19) para procurar cada chave mandada, e a
   chave que não está lá faz a rodada falhar com até 50 chaves no texto.
Saída: as contagens da rodada. A segunda rodada seguida, sem mudança na captação, grava 0 compras.

A compra que a captação ainda não tem com o número ou com a hora de atualização (as que foram lidas antes da migração 0030) chega
com esses dois campos vazios, e a gravação mantém o valor que o piloto já tinha. O que não existia no piloto entra vazio e fica
assim até o portal atualizar a compra e o leitor da captação a ler de novo.

Nenhum nome de cidade, de órgão ou de CNPJ está neste código: tudo vem da configuração e dos dados.
"""
from __future__ import annotations

import datetime as dt
import re
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from carga_mapa import rodada
from contato import compras_do_cliente, compras_do_orgao, conferencia_da_copia, orgaos_do_cliente
from contato.corte_na_gravacao import corta_para_gravar

OP_DE_LEITURA = "compras.ler_do_cliente"
OP_DE_GRAVACAO = "compras_do_cliente.gravar"
OP_DE_CLASSIFICACAO = "orgaos_do_cliente.classificar"
TEMPO_MAXIMO_S = 90.0  # 28 órgãos de Contagem levam uns 40 s (1,4 s por consulta de um CNPJ)
PAGINA = 200
MAXIMO_DE_PAGINAS = 200
COMPRAS_POR_PEDIDO = 300  # cada compra tem cerca de 1,2 KB, e o pedido de uma Lambda vai até 6 MB
FUSO_DE_BRASILIA = dt.timezone(dt.timedelta(hours=-3))
# Os dois campos que a captação passou a guardar só em 20/12/2026. Vazios, não apagam o que o piloto já tem.
CAMPOS_QUE_A_CAPTACAO_PODE_NAO_TER = ("numero_da_compra", "atualizada_no_portal_em")
_ANO_NO_NUMERO = re.compile(r"/(\d{4})$")

Pedir = Callable[[str, dict], Any]


class CopiaDeComprasFalhou(RuntimeError):
    """A leitura das compras não terminou, e nada foi gravado."""


def linha_do_piloto(compra: Mapping[str, Any]) -> dict:
    """A compra da lista da captação no formato de compra_publicada_do_orgao (as colunas de banco_do_piloto.COLUNAS_COMPRA)."""
    chave = compra["chave_origem"]
    ano = _ANO_NO_NUMERO.search(chave)
    return {
        "chave_origem": chave, "cnpj_orgao": compra.get("cnpj_orgao"), "orgao": compra.get("orgao"),
        "unidade_codigo": compra.get("unidade_codigo"), "unidade": compra.get("unidade"),
        "ano_da_compra": int(ano.group(1)) if ano else None, "numero_da_compra": compra.get("numero_da_compra"),
        "processo": compra.get("processo"), "modalidade": compra.get("modalidade"), "modalidade_nome": compra.get("modalidade_nome"),
        "modo_disputa": compra.get("modo_disputa"), "amparo_legal": compra.get("amparo_legal"),
        "registro_preco": compra.get("registro_preco"), "objeto": compra.get("objeto"),
        "valor_estimado": compra.get("valor_estimado"), "valor_final": compra.get("valor_final"),
        "situacao": compra.get("situacao"), "cancelada": compra.get("cancelada") or 0, "publicada_em": compra.get("publicada_em"),
        "atualizada_no_portal_em": compra.get("atualizada_no_portal_em"),
        "link_do_portal": compras_do_orgao.link_da_compra(chave), "link_do_sistema_de_origem": compra.get("link_origem"),
    }


def de_fora_do_piloto(compra: Mapping[str, Any]) -> dict:
    """A compra de órgão fora da lista no formato de compra_de_orgao_fora_da_lista (orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA)."""
    objeto = orgaos_do_cliente._texto(compra.get("objeto"))
    return {"chave_origem": compra["chave_origem"], "cnpj_orgao": compra["cnpj_orgao"], "orgao": orgaos_do_cliente._texto(compra.get("orgao")),
            "esfera": compra.get("esfera"), "poder": compra.get("poder"), "unidade": orgaos_do_cliente._texto(compra.get("unidade")),
            "objeto": corta_para_gravar(objeto, orgaos_do_cliente.TAMANHO_DO_TEXTO) if objeto else None,
            "modalidade_nome": compra.get("modalidade_nome"), "publicada_em": compra.get("publicada_em"),
            "link_do_portal": compras_do_orgao.link_da_compra(compra["chave_origem"])}


def _ler_parte(pedir: Pedir, parte: str, cnpjs: Sequence[str], ibge: str | None, comeco: float, relogio: Callable[[], float]) -> list[dict]:
    """Todas as páginas de uma parte, para um grupo de CNPJs, sem repetir a compra."""
    achadas: dict[str, dict] = {}
    depois_de = None
    for _ in range(MAXIMO_DE_PAGINAS):
        argumentos: dict[str, Any] = {"parte": parte, "cnpjs": list(cnpjs), "limite": PAGINA}
        if ibge:
            argumentos["ibge"] = ibge
        if depois_de is not None:
            argumentos["depois_de"] = depois_de
        resposta = pedir(OP_DE_LEITURA, argumentos)
        for compra in resposta["compras"]:
            achadas.setdefault(compra["chave_origem"], compra)
        depois_de = resposta["proxima"]
        if depois_de is None:
            return [achadas[k] for k in sorted(achadas)]
        if relogio() - comeco > TEMPO_MAXIMO_S:
            raise CopiaDeComprasFalhou(f"a leitura das compras na captacao passou de {TEMPO_MAXIMO_S:.0f} s e nada foi gravado")
    raise CopiaDeComprasFalhou(f"a leitura das compras na captacao passou de {MAXIMO_DE_PAGINAS} paginas e nada foi gravado")


def ler_da_captacao(pedir: Pedir, cnpjs: Sequence[str], ibge: str, desde: str | None = None,
                    relogio: Callable[[], float] = time.monotonic) -> tuple[list[dict], list[dict]]:
    """As compras dos órgãos da lista (um CNPJ por vez) e as compras da cidade que são de órgão fora dela, já no formato do
    piloto. `desde` (AAAA-MM-DD) deixa de fora a compra publicada antes dele, como o leitor do portal fazia. Falha, sem devolver
    nada, se passar do tempo."""
    comeco = relogio()
    do_cliente: dict[str, dict] = {}
    for cnpj in dict.fromkeys(cnpjs):
        for compra in _ler_parte(pedir, compras_do_cliente.COMPRAS, [cnpj], None, comeco, relogio):
            do_cliente.setdefault(compra["chave_origem"], compra)
    de_fora = _ler_parte(pedir, compras_do_cliente.DE_FORA, list(dict.fromkeys(cnpjs)), ibge, comeco, relogio)
    linhas = [linha_do_piloto(do_cliente[k]) for k in sorted(do_cliente)]
    if desde:
        linhas = [l for l in linhas if not l["publicada_em"] or l["publicada_em"][:10] >= desde]
    return linhas, [de_fora_do_piloto(c) for c in de_fora]


def copiar(pedir: Pedir, ao_piloto: Pedir, cnpjs: Sequence[str], ibge: str, *, desde: str | None = None, cidade: str | None = None,
           relogio: Callable[[], float] = time.monotonic, hoje: dt.date | None = None) -> dict:
    """Uma rodada: lê da captação e manda gravar no banco do piloto, em pedidos de COMPRAS_POR_PEDIDO compras. O `ciclo` é o dia de
    hoje em Brasília. Devolve as contagens da gravação e o resultado da classificação dos órgãos novos."""
    compras, de_fora = ler_da_captacao(pedir, cnpjs, ibge, desde, relogio)
    ciclo = (hoje or dt.datetime.now(FUSO_DE_BRASILIA).date()).isoformat()
    soma = {"compras_lidas": len(compras), "de_orgao_fora_da_lista_lidas": len(de_fora), "novas": 0, "mudadas": 0, "iguais": 0,
            "de_fora_mudadas": 0}
    pedidos = [(compras[i:i + COMPRAS_POR_PEDIDO], []) for i in range(0, len(compras), COMPRAS_POR_PEDIDO)]
    pedidos += [([], de_fora[i:i + COMPRAS_POR_PEDIDO]) for i in range(0, len(de_fora), COMPRAS_POR_PEDIDO)]
    for do_lote, fora_do_lote in pedidos:
        r = ao_piloto(OP_DE_GRAVACAO, {"compras": do_lote, "de_fora": fora_do_lote, "ciclo": ciclo})
        for campo in ("novas", "mudadas", "iguais", "de_fora_mudadas"):
            soma[campo] += int(r.get(campo) or 0)
    soma["orgaos"] = ao_piloto(OP_DE_CLASSIFICACAO, {"ciclo": ciclo, **({"cidade": cidade} if cidade else {})})
    if compras or de_fora:  # item 0.1.19: depois da classificação, para o órgão novo entrar em dúvida mesmo quando falta compra
        conferencia = ao_piloto(conferencia_da_copia.OP, {"compras": [c["chave_origem"] for c in compras],
                                                          "de_fora": [c["chave_origem"] for c in de_fora]})
        soma["conferencia"] = conferencia
        falta = conferencia_da_copia.faltas(conferencia)
        if falta:
            raise rodada.com_contagens(CopiaDeComprasFalhou(falta), soma)
    return soma
