"""A carga mensal dos contratos do Tribunal de Contas de Minas, na nuvem (12/12/2026).

    python -m contato.jobs.carga_tce_mg --instancia venda [--balde <balde>] [--origem s3://...] [--de-novo]

Entrada: o download do Tribunal no S3, em s3://<balde>/bruto/tce_mg/dt=AAAA-MM-DD/, com o manifesto.json, que sobe por
último. O balde vem da variável CARGA_BALDE, que a definição da tarefa carga-mapa-fontes já leva
(carga_mapa/terraform/fontes.tf). Quem chama é o fluxo tcemg do Airflow sem servidor
(carga_mapa/fluxos/carga_tce_mg.yaml.tftpl), uma vez por mês, num contêiner da imagem da varredura.

O que acontece: sem --origem, o job acha a pasta dt= mais nova que tem o manifesto (tce_mg.ultimo_download_no_s3).
Quando o progresso já tem uma linha daquela data para cada cidade de cada pacote de contratos (tce_mg.ja_carregado),
a rodada termina sem gravar nada, a não ser com --de-novo. Senão, o job copia cada pacote pelo boto3 e grava pelo mesmo
contratos_do_tribunal.gravar da Lambda banco, direto no banco, com o usuário restrito (CONTATO_BANCO_RESTRITO=1 na
definição da tarefa). A comparação com o Portal fica com o relógio de carga_mapa/terraform/tce_mg.tf, que chama a
Lambda banco quatro vezes por hora e pega o contrato suspeito que a carga gravou sem resultado.

Saída: a linha de JSON com as contagens na tela (carga = sem_download, nada_novo ou gravada), e o número de contratos
gravados como itens da linha em historico_de_execucao_dos_programas_com_custo_e_erro, pelo molde de
contato/jobs/base.py. Nenhum modelo de linguagem é chamado: a carga é leitura de CSV e gravação em SQL.
"""
from __future__ import annotations

import argparse
import json
import os

from contato import tce_mg
from contato.jobs import base

NOME = "carga_tce_mg"


def cliente_s3():
    """O cliente do S3 do contêiner. O boto3 entra só na imagem da nuvem (scripts/aws/requisitos_lambda.txt), por isso
    ele é importado aqui dentro, e os testes trocam esta função por um balde de mentira."""
    import boto3

    return boto3.client("s3", region_name=os.environ.get("AWS_REGION", tce_mg.REGIAO))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--balde", default=os.environ.get("CARGA_BALDE", ""),
                        help="o balde do download (o padrao e a variavel CARGA_BALDE)")
    parser.add_argument("--origem", default=None,
                        help="s3://balde/bruto/tce_mg/dt=AAAA-MM-DD, para carregar uma data certa")
    parser.add_argument("--de-novo", action="store_true",
                        help="carrega mesmo quando o progresso diz que a data ja entrou inteira")
    proprios, resto = parser.parse_known_args(argv)
    if proprios.origem and not proprios.origem.startswith("s3://"):
        parser.error("--origem tem de ser s3://balde/bruto/tce_mg/dt=AAAA-MM-DD")
    if not proprios.origem and not proprios.balde:
        parser.error("falta o balde: --balde ou a variavel CARGA_BALDE")

    def corpo(cfg, con) -> int:
        cliente = cliente_s3()
        origem = proprios.origem or tce_mg.ultimo_download_no_s3(cliente, proprios.balde)
        resumo: dict = {"origem": origem}
        if origem is None:
            resumo["carga"] = "sem_download"
        else:
            manifesto = tce_mg.ler_manifesto(origem, cliente_s3=cliente)
            if not proprios.de_novo and tce_mg.ja_carregado(con, tce_mg.data_do_arquivo(origem), manifesto):
                resumo["carga"] = "nada_novo"
            else:
                resumo.update(tce_mg.carregar(origem, tce_mg.DestinoBanco(con), cliente_s3=cliente))
                resumo["carga"] = "gravada"
        print(f"[{NOME}] {cfg.instancia}: {json.dumps(resumo, ensure_ascii=False, sort_keys=True)}", flush=True)
        return int(resumo.get("contratos", 0))

    return base.executar(
        NOME, corpo, resto,
        descricao="a carga mensal dos contratos do Tribunal de Contas de Minas pelo S3 (--balde, --origem, --de-novo)",
    )


if __name__ == "__main__":
    raise SystemExit(main())
