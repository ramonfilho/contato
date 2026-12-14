"""A aba "Órgãos com potencial" da planilha do Google: os órgãos com potencial de compra, entregues por planilha
(14/12/2026).

Decisão do Ramon de 14/12/2026, perto das 12:40: "A entrega dos órgãos potenciais deve acontecer por planilha, assim
como as dúvidas". É o passo 6 do desenho de 13/12/2026 (decisão 987 do registro do Escritório): "O sistema entrega os
órgãos com potencial de compra, cada um com os sistemas que ainda não tem, e o órgão sem contrato nenhum entra com
todos."

Entrada: a Lambda banco, pela operação situacao_do_orgao.orgaos_com_potencial, que só lê, e a planilha das dúvidas
(carga_mapa/planilha_das_duvidas.py, a mesma conta de serviço e o mesmo id). Este programa não abre o banco e não
decide quem entra: a regra de quem ainda não tem o produto mora em contato/situacao.py (ainda_nao_tem), o mesmo
código da consulta da situação do órgão, e chega aqui já aplicada.
O que acontece, uma vez por dia, de carona na função da conferência de prorrogação das 08:45
(carga_mapa/prorrogacao.py, handler), depois das dúvidas e antes das compras:
1- listar() pede as páginas da operação, de PAGINA em PAGINA órgãos do mapa, até a página sem proxima.
2- linhas_da_aba() monta uma linha por órgão, com o nome de cada produto no lugar do identificador. As linhas saem
   em quatro grupos (decisão do Ramon de 14/12/2026, "3- aba inteira", sobre a aba com todos os órgãos e os de
   contrato vencido ou vencendo no topo): primeiro o órgão com algum sistema de contrato vencido, depois o que tem
   contrato que vence em até 120 dias, depois o que tem dúvida, e por último o órgão sem contrato conhecido. Dentro
   de cada grupo a ordem é alfabética, por estado, município e órgão. A aba não calcula prioridade: a conta de
   prioridade é de outra peça.
3- regravar() cria a aba quando ela falta, aumenta a grade quando precisa, grava a tabela de LINHAS_POR_GRAVACAO em
   LINHAS_POR_GRAVACAO linhas, limpa o que sobrou da rodada anterior abaixo dela e congela a linha do cabeçalho.
Saída: a aba reescrita e o resumo da rodada, que vai para o log da função.

A aba é só de leitura para a pessoa. Este programa nunca lê a aba: não há pedido de leitura dos valores dela em
nenhuma função daqui, e por isso nada do que for digitado nela volta para o banco. O que a pessoa digitar some na
rodada seguinte, quando a aba é reescrita.

As colunas. "Órgão" é a razão social do mapa. "Tipo" é Prefeitura, Câmara ou Outro, com o tipo do mapa entre
parênteses. "Sistemas que ainda não tem" traz o nome de catálogo de cada produto vendido ao tipo do órgão em que a
situação não é "tem". "Contrato vencido", "Vence em até 120 dias" e "Em dúvida" repetem, dessa lista, os produtos em
que a linha do órgão dá contrato vencido, dá vence, ou tem contrato em dúvida. O produto com compra aberta aparece só
em "Sistemas que ainda não tem", porque a aba não tem coluna para ele.

O corte (so_com_contrato_ou_compra) é um parâmetro, desligado por padrão: sem ele entra todo órgão que ainda não tem
algum produto, e com ele só o órgão em que pelo menos um produto que falta tem contrato vencido, contrato que vence,
compra aberta ou contrato em dúvida. Na função ele vem da variável CARGA_ORGAOS_SO_COM_CONTRATO_OU_COMPRA.

A falha. A lista que vem incompleta (falta de tempo ou teto de páginas) não é escrita, para a aba não ficar com parte
dos órgãos. A planilha que não responde, a operação recusada e a lista incompleta entram no campo erro do resumo, e
conferir() levanta AbaDosOrgaosNaoEscrita depois de o resumo ir para o log, para o alarme da função avisar. Nada
disso impede a rodada das dúvidas nem as conferências, que rodam em blocos separados.
"""
from __future__ import annotations

import os
from typing import Callable

from carga_mapa import planilha_das_duvidas

ABA = "Órgãos com potencial"
OPERACAO = "situacao_do_orgao.orgaos_com_potencial"
ULTIMA_COLUNA = "H"            # a aba tem oito colunas, de A a H
PAGINA = 1000                  # órgãos do mapa por pedido à Lambda banco (o padrão da operação)
TETO_DE_PAGINAS = 100          # 100 mil órgãos numa rodada. Acima disso a lista conta como incompleta
LINHAS_POR_GRAVACAO = 1000     # linhas por pedido de gravação ao Google, para cada pedido ficar perto de 1 MB
# De carona na função de 900 s, a aba só começa uma página ou a gravação enquanto faltam mais de 630 s: ela usa do
# segundo 120, onde as dúvidas param, até o segundo 270, e as compras abertas ficam com o tempo até o segundo 390.
MARGEM_MS = 630_000
SEPARADOR = " | "              # entre os nomes dos produtos, porque o nome de catálogo já tem vírgula
# O tipo do mapa (orgao.tipo) em palavras. Só os seis tipos que compram algum produto do catálogo chegam aqui.
NOME_DO_TIPO = {"prefeitura": "Prefeitura", "camara": "Câmara", "saae": "Outro (serviço de água e esgoto)",
                "rpps": "Outro (instituto de previdência)", "consorcio": "Outro (consórcio)",
                "associacao_de_municipios": "Outro (associação de municípios)"}
_ORDEM_DO_TIPO = {tipo: posicao for posicao, tipo in enumerate(NOME_DO_TIPO)}
# Os grupos da ordem das linhas, do topo para baixo (14/12/2026). O órgão entra no primeiro grupo em que tem algum
# produto, e o que não tem produto em nenhum dos três vai para o último grupo, o do órgão sem contrato conhecido
# (o órgão que só tem compra aberta fica nesse último grupo, porque a compra ainda não é contrato).
GRUPOS_DA_ORDEM = ("contrato_vencido", "vence", "em_duvida")


class AbaDosOrgaosNaoEscrita(RuntimeError):
    """A rodada andou e a aba dos órgãos com potencial não foi reescrita inteira."""


def cabecalho(dias_para_vencer: object) -> list[str]:
    """A linha do cabeçalho. O número de dias vem da operação, para o texto acompanhar a regra do banco."""
    return ["Órgão", "Tipo", "Município", "Estado", "Sistemas que ainda não tem", "Contrato vencido",
            f"Vence em até {dias_para_vencer} dias", "Em dúvida"]


def listar(pedir: Callable[[dict], dict], tem_tempo: Callable[[], bool] = lambda: True,
           so_com_contrato_ou_compra: bool = False) -> dict:
    """Todas as páginas da operação dos órgãos com potencial. incompleta sai verdadeiro quando o tempo acaba ou o
    teto de páginas é atingido antes da última página."""
    saida: dict = {"orgaos": [], "produtos": {}, "paginas": 0, "orgaos_do_mapa_lidos": 0, "incompleta": False,
                   "dias_para_vencer": None, "periodo_lido_inteiro": None, "hoje": None}
    depois_de = None
    for _ in range(TETO_DE_PAGINAS):
        if not tem_tempo():
            saida["incompleta"] = True
            return saida
        pedido: dict = {"op": OPERACAO, "limite": PAGINA}
        if depois_de is not None:
            pedido["depois_de"] = depois_de
        if so_com_contrato_ou_compra:
            pedido["so_com_contrato_ou_compra"] = True
        pagina = pedir(pedido)
        saida["orgaos"].extend(pagina["orgaos"])
        saida["produtos"].update(pagina["produtos"])
        saida["paginas"] += 1
        saida["orgaos_do_mapa_lidos"] += int(pagina["orgaos_lidos"])
        for campo in ("dias_para_vencer", "periodo_lido_inteiro", "hoje"):
            saida[campo] = pagina[campo]
        depois_de = pagina.get("proxima")
        if depois_de is None:
            return saida
    saida["incompleta"] = True
    return saida


def grupo_da_ordem(orgao: dict) -> int:
    """A posição do grupo do órgão na aba: 0 com contrato vencido, 1 com contrato que vence, 2 com dúvida e 3 sem
    contrato conhecido."""
    for posicao, campo in enumerate(GRUPOS_DA_ORDEM):
        if orgao.get(campo):
            return posicao
    return len(GRUPOS_DA_ORDEM)


def linhas_da_aba(orgaos: list[dict], produtos: dict[str, str]) -> list[list]:
    """Uma linha por órgão, nas oito colunas da aba. Primeiro vem o grupo do órgão (grupo_da_ordem) e, dentro do
    grupo, a ordem alfabética de estado, município, tipo e órgão."""
    def nomes(identificadores: list[str]) -> str:
        return SEPARADOR.join(str(produtos.get(produto, produto)) for produto in identificadores)

    ordenados = sorted(orgaos, key=lambda orgao: (
        grupo_da_ordem(orgao), str(orgao.get("uf") or ""), str(orgao.get("municipio") or ""),
        _ORDEM_DO_TIPO.get(orgao.get("tipo_de_orgao"), len(_ORDEM_DO_TIPO)), str(orgao.get("orgao") or ""),
        str(orgao.get("cnpj_do_orgao") or "")))
    return [[orgao.get("orgao") or "", NOME_DO_TIPO.get(orgao.get("tipo_de_orgao"), f"Outro ({orgao.get('tipo_de_orgao')})"),
             orgao.get("municipio") or "", orgao.get("uf") or "", nomes(orgao["ainda_nao_tem"]),
             nomes(orgao["contrato_vencido"]), nomes(orgao["vence"]), nomes(orgao["em_duvida"])]
            for orgao in ordenados]


def regravar(planilha, tabela: list[list]) -> int:
    """Reescreve a aba com a tabela (o cabeçalho na primeira linha) e devolve quantas linhas de órgão ela tem.

    A gravação vem antes da limpeza do resto, para a falha no meio não deixar a aba vazia. Nenhum pedido aqui lê os
    valores da aba."""
    abas = planilha.abas()
    if ABA not in abas:
        planilha.mudar([{"addSheet": {"properties": {"title": ABA}}}])
        abas = planilha.abas()
    aba = abas[ABA]
    if aba["linhas"] < len(tabela):
        planilha.mudar([{"appendDimension": {"sheetId": aba["id"], "dimension": "ROWS",
                                             "length": len(tabela) - aba["linhas"]}}])
    for inicio in range(0, len(tabela), LINHAS_POR_GRAVACAO):
        planilha.gravar(f"'{ABA}'!A{inicio + 1}", tabela[inicio:inicio + LINHAS_POR_GRAVACAO])
    if aba["linhas"] > len(tabela):
        planilha.limpar(f"'{ABA}'!A{len(tabela) + 1}:{ULTIMA_COLUNA}{aba['linhas']}")
    # A linha do cabeçalho fica parada quando a pessoa rola a aba.
    planilha.mudar([{"updateSheetProperties": {
        "properties": {"sheetId": aba["id"], "gridProperties": {"frozenRowCount": 1}},
        "fields": "gridProperties.frozenRowCount"}}])
    return len(tabela) - 1


def rodar(pedir: Callable[[dict], dict], planilha=None, sem_planilha: str | None = None,
          tem_tempo: Callable[[], bool] = lambda: True, so_com_contrato_ou_compra: bool = False) -> dict:
    """A rodada do dia da aba: lista os órgãos com potencial e reescreve a aba. Nunca levanta erro: a falha entra no
    campo erro do resumo, e quem levanta depois do log é conferir()."""
    resumo: dict = {"aba": ABA, "atualizada": False, "linhas": 0,
                    "so_com_contrato_ou_compra": bool(so_com_contrato_ou_compra)}
    if planilha is None:
        resumo["erro"] = (sem_planilha or "sem a planilha")[:300]
        return resumo
    try:
        lista = listar(pedir, tem_tempo, so_com_contrato_ou_compra)
    except Exception as erro:  # noqa: BLE001 - a aba fica como estava, e o erro sobe no fim da rodada, pelo conferir
        resumo["erro"] = f"a lista dos órgãos não foi lida: {type(erro).__name__}: {erro}"[:300]
        return resumo
    resumo.update({campo: lista[campo] for campo in ("paginas", "orgaos_do_mapa_lidos", "periodo_lido_inteiro", "hoje")})
    if lista["incompleta"] or not tem_tempo():
        resumo["erro"] = ("a lista dos órgãos veio incompleta ou faltou tempo para gravar, e a aba ficou como estava "
                          f"({lista['paginas']} página(s) lida(s))")
        return resumo
    tabela = [cabecalho(lista["dias_para_vencer"]), *linhas_da_aba(lista["orgaos"], lista["produtos"])]
    try:
        resumo["linhas"] = regravar(planilha, tabela)
        resumo["atualizada"] = True
    except Exception as erro:  # noqa: BLE001 - a mensagem do ErroDaPlanilha nunca leva chave nem token
        motivo = str(erro) if isinstance(erro, planilha_das_duvidas.ErroDaPlanilha) else type(erro).__name__
        resumo["erro"] = f"a aba dos órgãos não foi reescrita inteira: {motivo}"[:300]
    return resumo


def conferir(resumo: dict) -> None:
    """Levanta AbaDosOrgaosNaoEscrita, depois de o resumo já ter ido para o log, quando a aba não foi reescrita."""
    if resumo.get("erro") or not resumo.get("atualizada"):
        raise AbaDosOrgaosNaoEscrita(f'a aba "{ABA}" não foi reescrita nesta rodada: {resumo.get("erro") or "sem motivo"}')


def ligada(ambiente: dict | None = None) -> bool:
    """A aba só é escrita com a chave CARGA_ORGAOS_COM_POTENCIAL_LIGADOS em 1."""
    return (os.environ if ambiente is None else ambiente).get("CARGA_ORGAOS_COM_POTENCIAL_LIGADOS") == "1"


def com_o_corte(ambiente: dict | None = None) -> bool:
    """O corte opcional da lista: CARGA_ORGAOS_SO_COM_CONTRATO_OU_COMPRA em 1 deixa só o órgão com contrato vencido,
    contrato que vence, compra aberta ou contrato em dúvida num produto que falta."""
    return (os.environ if ambiente is None else ambiente).get("CARGA_ORGAOS_SO_COM_CONTRATO_OU_COMPRA") == "1"
