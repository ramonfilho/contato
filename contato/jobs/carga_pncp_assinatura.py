"""O leitor das assinaturas dos editais do PNCP: quem assina o edital mais recente de cada prefeitura, e o e-mail de licitação.

    python -m contato.jobs.carga_pncp_assinatura --instancia venda --uf MG --dias 45
    python -m contato.jobs.carga_pncp_assinatura --instancia venda --max-orgaos 20 --sem-modelo --banco postgresql://...

Entrada: as prefeituras que a carga da Receita gravou em orgao (python -m contato.jobs.carga_fontes roda antes) e a API
pública do PNCP. O job usa a rede.
Processamento: contato/fontes/pncp_assinatura.py. A consulta das compras dos últimos --dias dias é fatiada em janelas de
--fatia-dias dias, com nova tentativa e espera crescente em cada pedido. Para cada prefeitura com compra na janela, o
edital mais recente é baixado e lido pela regra. Quando a regra falha, a janela de 2 KB vai ao Haiku 5.5, salvo com
--sem-modelo, sem a chave anthropic da instância ou com o gestor de limite fechado. A prefeitura que fica sem pessoa
ganha o dia e o motivo em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (pncp_assinatura.tentativa.<cnpj>) e, na rodada seguinte, é tentada depois de todas as
outras, para não gastar o --max-orgaos na frente das que ainda não foram lidas.
A rodada tem teto de 50 minutos (--teto-minutos): a tarefa do fluxo diário é derrubada pelo Airflow sem servidor com 1
hora, sem fechar, como em 13/12/2026. No teto o job para de pedir ao Portal, grava o que leu e o resumo diz quantas
janelas da consulta e quantas prefeituras ficaram para a rodada seguinte (parou_no_teto, janelas_para_a_proxima,
prefeituras_para_a_proxima). A prefeitura já gravada não é baixada de novo.
Nenhuma janela da consulta some calada: a que cai em todas as tentativas, a que o Portal recusa, a que o teto não deixa
pedir e a que vem duas vezes com menos compras que o total do Portal (janelas_sem_conta) ficam gravadas em identidade_do_banco_e_ponto_de_parada_de_cada_fonte (pncp_assinatura.consulta), e a rodada
seguinte começa por elas. Na primeira recusa do Portal (HTTP 403 ou 429, ou página no lugar do JSON) o job para de pedir,
sem nova tentativa, grava o que leu e o resumo sai com portal_recusou, recusas e janelas_para_a_proxima. A janela que vem
vazia sem prova (janelas_vazias_sem_prova) não é dada por lida, e a rodada seguinte pergunta de novo. A recusa na
consulta dobra a pausa entre os pedidos da consulta da rodada seguinte, de 1 s até 8 s (pausa_da_proxima_consulta_s).
O código de saída avisa da sobra (14/12/2026, decisão 1014 do registro do Escritório). Quando o resumo sai com
portal_recusou verdadeiro ou com janelas_para_a_proxima acima de 0, o job grava tudo, escreve o resumo, fecha a linha
do histórico como ok e só então sai com o código 75 (CODIGO_COM_SOBRA). Na nuvem, o contêiner que para com código
diferente de 0 vira e-mail pela regra tarefa_parou_com_erro (carga_mapa/terraform/alerta.tf), que já existia. A rodada
sem sobra sai com 0, o job que cai com exceção continua saindo com 1, e a recusa da guarda do banco com 3.
Saída: pessoa (fonte pncp, com o órgão e sem ibge) e a porta de e-mail do órgão com setor licitacao, a marca
pncp_assinatura.ultima_data em identidade_do_banco_e_ponto_de_parada_de_cada_fonte, e uma linha em historico_de_execucao_dos_programas_com_custo_e_erro com os tokens e o custo do modelo, gravados mesmo quando a
rodada cai no meio. O job está em levantamento.JOBS_DE_CAPTURA, então a porta nova sai da rodada já com ordem. O partido não roda este job:
quem assina edital é agente público, e o partido não carrega agente público (contato/envio.py).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta

from contato import config, db
from contato.fontes import comum, pncp_assinatura
from contato.jobs import base

NOME = "carga_pncp_assinatura"
# O código de saída da rodada que gravou tudo e deixou janela da consulta para a próxima, ou que levou recusa do Portal.
# É o EX_TEMPFAIL do sysexits.h (falha passageira, para tentar de novo depois), e fica longe do 1 (o job caiu), do 3 (a
# guarda do banco recusou) e do 124 (o teto de tempo do fluxo mensal).
CODIGO_COM_SOBRA = 75


def _modalidades(texto: str) -> tuple[int, ...]:
    return tuple(int(m) for m in texto.split(",") if m.strip())


def gravar_uso_modelo(con, uso: pncp_assinatura.UsoModelo) -> None:
    """Os tokens e o custo do modelo vão na linha 'rodando' deste job em historico_de_execucao_dos_programas_com_custo_e_erro, que o molde fecha depois."""
    if not uso.chamadas:
        return
    with db.escrever(con):
        con.execute(
            "UPDATE historico_de_execucao_dos_programas_com_custo_e_erro SET modelo = %s, tokens_entrada = %s, tokens_saida = %s, custo_usd = %s "
            "WHERE id = (SELECT max(id) FROM historico_de_execucao_dos_programas_com_custo_e_erro WHERE job = %s AND estado = 'rodando')",
            (pncp_assinatura.MODELO, uso.tokens_entrada, uso.tokens_saida, uso.custo_usd, NOME),
        )


def main(argv: list[str] | None = None, *, rede: pncp_assinatura.Rede | None = None, **injetados) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--uf", default="MG", choices=sorted(comum.UF_CODIGO))
    parser.add_argument("--dias", type=int, default=45, help="quantos dias para trás a consulta de compras cobre")
    parser.add_argument("--ate", default=None, help="o último dia da consulta (AAAA-MM-DD), o padrão é hoje")
    parser.add_argument("--fatia-dias", type=int, default=7, help="o tamanho da janela de cada consulta, partida ao meio quando cai")
    parser.add_argument("--modalidades", default="6,4,7", help="códigos de modalidade do PNCP (6 pregão eletrônico)")
    parser.add_argument("--max-orgaos", type=int, default=0,
                        help="para depois de baixar N prefeituras novas (as já lidas não contam, 0 lê todas)")
    parser.add_argument("--sem-modelo", action="store_true", help="não chama o Haiku quando a regra falha")
    parser.add_argument("--teto-minutos", type=float, default=pncp_assinatura.TETO_DA_RODADA_S / 60,
                        help="a rodada para de pedir ao Portal depois de N minutos e fecha com o que leu (0 tira o teto)")
    proprios, resto = parser.parse_known_args(argv)
    fim = date.fromisoformat(proprios.ate) if proprios.ate else date.fromisoformat(comum.hoje())
    inicio = fim - timedelta(days=max(proprios.dias, 1) - 1)

    sobra: dict = {}  # preenchido pelo corpo quando o resumo traz janela pendente ou recusa

    def corpo(cfg: config.Config, con) -> int:
        if cfg.instancia == "partido":
            print(f"[{NOME}] partido: pulada (quem assina edital é agente público, e o partido não carrega agente público)")
            return 0
        uso = pncp_assinatura.UsoModelo()
        try:
            resultado = pncp_assinatura.levantar(
                con, cfg.instancia, cfg.dados["segredos"][pncp_assinatura.SEGREDO],
                uf=proprios.uf, inicio=inicio, fim=fim, modalidades=_modalidades(proprios.modalidades),
                fatia_dias=proprios.fatia_dias, max_orgaos=proprios.max_orgaos, usar_modelo=not proprios.sem_modelo,
                rede=rede, uso=uso, teto_s=max(proprios.teto_minutos, 0.0) * 60, **injetados,
            )
        finally:
            gravar_uso_modelo(con, uso)  # o que o modelo já gastou fica em historico_de_execucao_dos_programas_com_custo_e_erro mesmo quando a rodada cai no meio
        print(f"[{NOME}] {cfg.instancia} {inicio}..{fim}: {json.dumps(resultado, ensure_ascii=False, sort_keys=True)}")
        janelas = int(resultado.get("janelas_para_a_proxima") or 0)
        if resultado.get("portal_recusou") or janelas > 0:
            sobra.update(instancia=cfg.instancia, janelas=janelas, recusou=bool(resultado.get("portal_recusou")))
        gravadas = int(resultado["pessoas"]) + int(resultado["portas_email"])
        return base.Itens(gravadas, lidas=int(resultado.get("compras_lidas") or 0), gravadas=gravadas)

    codigo = base.executar(
        NOME, corpo, resto,
        descricao="assinaturas e e-mail de licitacao dos editais do PNCP (--uf, --dias, --ate, --fatia-dias, "
                  "--modalidades, --max-orgaos, --sem-modelo, --teto-minutos)",
    )
    if codigo == base.CODIGO_OK and sobra:
        # o molde já gravou tudo e fechou a linha do histórico como ok: o código só existe para o e-mail de aviso sair
        print(
            f"[{NOME}] {sobra['instancia']}: saída {CODIGO_COM_SOBRA}, porque a rodada deixou {sobra['janelas']} janela(s) "
            f"da consulta para a próxima (portal_recusou {'true' if sobra['recusou'] else 'false'}). O que foi lido está "
            "gravado, e a linha do histórico fechou ok.",
            file=sys.stderr,
        )
        return CODIGO_COM_SOBRA
    return codigo


if __name__ == "__main__":
    raise SystemExit(main())
