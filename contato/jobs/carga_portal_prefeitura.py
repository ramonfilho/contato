"""O leitor do portal da prefeitura: o site, o horário, o titular de cada secretaria e o telefone, o e-mail e o formulário.

    python -m contato.jobs.carga_portal_prefeitura --instancia venda --uf MG --max-orgaos 30 --sem-modelo --banco postgresql://...

Entrada: as prefeituras que a carga da Receita e a do IBGE gravaram em orgao e municipio (python -m
contato.jobs.carga_fontes roda antes) e o portal de cada uma. O job usa a rede.
Processamento: contato/fontes/portal_prefeitura.py. Para cada prefeitura sem site gravado, a leitura tenta os sete
endereços em ordem (www.<cidade>.mg.gov.br, <cidade>.mg.gov.br, as variações sem conectivo, com hífen, prefeitura<cidade>,
pm<cidade> e <cidade>.com.br), acha a página de secretarias e a de contato e extrai nome, pasta, telefone, e-mail,
WhatsApp e formulário. Cada site tem pausa de 1 segundo entre pedidos e limite de tempo. O site que bloqueia (401, 403,
429 ou página de desafio) fica registrado como bloqueado em identidade_do_banco_e_ponto_de_parada_de_cada_fonte e não é tentado de novo. A prefeitura em que nenhum
endereço abriu ganha o dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (portal_prefeitura.tentativa.<cnpj>) e, na rodada seguinte, é tentada
depois de todas as outras, para não gastar o --max-orgaos na frente das que ainda não foram lidas. A página que a regra não leu
vai ao Haiku 5.5 num trecho de 2 KB, salvo com --sem-modelo, sem a chave anthropic da instância ou com o gestor de
limite fechado.
Saída: orgao.site e orgao.horario_atendimento, uma pessoa por titular (fonte portal, com o órgão e sem ibge), as portas
(origem site_prefeitura), já com ordem porque o job está em levantamento.JOBS_DE_CAPTURA, e uma linha em historico_de_execucao_dos_programas_com_custo_e_erro com os
tokens e o custo do modelo. O partido não roda este job: o titular de
secretaria é agente público, e o partido não carrega agente público (contato/envio.py).
"""
from __future__ import annotations

import argparse
import json

from contato import config, db
from contato.fontes import comum, portal_prefeitura
from contato.jobs import base

NOME = "carga_portal_prefeitura"


def gravar_uso_modelo(con, uso: portal_prefeitura.UsoModelo) -> None:
    """Os tokens e o custo do modelo vão na linha 'rodando' deste job em historico_de_execucao_dos_programas_com_custo_e_erro, que o molde fecha depois."""
    if not uso.chamadas:
        return
    with db.escrever(con):
        con.execute(
            "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET modelo = %s, tokens_entrada = %s, tokens_saida = %s, custo_usd = %s "
            "WHERE id = (SELECT max(id) FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = %s AND estado = 'rodando')",
            (portal_prefeitura.MODELO, uso.tokens_entrada, uso.tokens_saida, uso.custo_usd, NOME),
        )


def main(argv: list[str] | None = None, *, rede: portal_prefeitura.Rede | None = None, **injetados) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--uf", default="MG", choices=sorted(comum.UF_CODIGO))
    parser.add_argument("--max-orgaos", type=int, default=0,
                        help="para depois de N prefeituras tentadas nesta rodada (as já lidas não contam, 0 lê todas)")
    parser.add_argument("--trabalhadores", type=int, default=6, help="quantos sites são lidos ao mesmo tempo")
    parser.add_argument("--refazer", action="store_true", help="lê de novo a prefeitura que já tem site gravado")
    parser.add_argument("--sem-modelo", action="store_true", help="não chama o Haiku para a página que a regra não leu")
    proprios, resto = parser.parse_known_args(argv)

    def corpo(cfg: config.Config, con) -> int:
        if cfg.instancia == "partido":
            print(f"[{NOME}] partido: pulada (o titular de secretaria é agente público, e o partido não carrega agente público)")
            return 0
        uso = portal_prefeitura.UsoModelo()
        try:
            resultado = portal_prefeitura.levantar(
                con, cfg.instancia, cfg.dados["segredos"][portal_prefeitura.SEGREDO],
                uf=proprios.uf, max_orgaos=proprios.max_orgaos, refazer=proprios.refazer,
                trabalhadores=proprios.trabalhadores, usar_modelo=not proprios.sem_modelo,
                rede=rede, uso=uso, **injetados,
            )
        finally:
            gravar_uso_modelo(con, uso)  # o que o modelo já gastou fica em historico_de_execucao_dos_programas_com_custo_e_erro mesmo quando a rodada cai no meio
        print(f"[{NOME}] {cfg.instancia} {proprios.uf}: {json.dumps(resultado, ensure_ascii=False, sort_keys=True)}")
        return int(resultado["pessoas"]) + int(resultado["portas_email"]) + int(resultado["portas_telefone"])

    return base.executar(
        NOME, corpo, resto,
        descricao="site, horario, titulares de secretaria e portas do portal da prefeitura (--uf, --max-orgaos, "
                  "--trabalhadores, --refazer, --sem-modelo)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
