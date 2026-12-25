"""A rotina anual e mensal do plano para uma lista de órgãos (passos 9 e 11, 18/12/2026).

Entrada: uma conexão do banco do piloto, o cliente do portal, a lista de CNPJs dos órgãos do cliente (vinda do cadastro
do piloto, passo 4, que ainda não existe: hoje quem chama passa a lista) e o dia de hoje.
O que acontece:
1- plano: para cada órgão, lê o plano do ano corrente (a conferência mensal) e o do ano seguinte (o plano novo, que
   aparece sozinho na primeira rodada depois de publicado, sem ninguém lembrar de pedir). Ano sem plano publicado não
   é erro. Mudança fica em mudanca_do_plano_anual, e o resumo diz "sem mudança" quando nada mudou.
2- falha do portal (FonteFora) ou leitura incompleta sobe como exceção, para o alarme de falha que o relógio vai ter
   (passo 11, depois do passo 2) avisar. Nada é engolido aqui.
Saída: o resumo em texto de cada órgão.

O relógio que chama esta rotina (EventBridge Scheduler) e a função da nuvem que a roda dependem do passo 2 e não estão
neste ramo.
"""
from __future__ import annotations

import datetime as dt

from carga_mapa import pncp
from contato import banco_do_piloto, db, plano_anual


def rodar_plano(con: db.Conexao, cliente: pncp.Cliente, cnpjs: list[str], hoje: dt.date,
                agora: str | None = None) -> list[banco_do_piloto.ResultadoDoPlano]:
    resultados = []
    for cnpj in cnpjs:
        for ano in plano_anual.anos_da_rotina(hoje):
            for plano in plano_anual.ler_plano(cliente, cnpj, ano, hoje):
                resultados.append(banco_do_piloto.gravar_plano(con, plano, agora))
    return resultados


def resumo_do_plano(resultados: list[banco_do_piloto.ResultadoDoPlano]) -> str:
    if not resultados:
        return "nenhum plano publicado"
    if all(r.sem_mudanca for r in resultados):
        return "sem mudança"
    return "; ".join(f"{r.id_pca}: {r.novos} novos, {r.alterados} alterados, {r.retirados} retirados"
                     for r in resultados if not r.sem_mudanca)
