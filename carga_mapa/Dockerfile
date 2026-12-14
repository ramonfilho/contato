# syntax=docker/dockerfile:1
# Uma receita, duas imagens, as duas para arm64. Nenhuma foi construída ainda: construir e mandar para o ECR é o
# passo 2 do README, depois do "pode criar".
#
# Os dois comandos rodam na raiz do repositório contato, e a pasta carga_mapa é o contexto da imagem.
#   docker buildx build --platform linux/arm64 --target laco -t <repositorio laco>:0.1.0 carga_mapa
#   docker buildx build --platform linux/arm64 --target fontes --build-context contato=. \
#       -t <repositorio fontes>:0.1.0 carga_mapa

# ---------- alvo laco: as funções Lambda do laço, da reserva do PNCP, do lote do modelo e da leitura diária pelo modelo, com as rotas da chamada direta e o ensaio em lote (só biblioteca padrão e o boto3 da base) ----------
# Todo módulo de carga_mapa que uma função importa tem de estar na linha COPY abaixo, e o tests/test_imagem_do_laco.py
# reprova o que faltar. Em 14/12/2026 o ensaio_em_lote.py ficou fora e o pedido do ensaio caiu no import, na nuvem.
FROM public.ecr.aws/lambda/python:3.13 AS laco
COPY __init__.py armazem.py compra.py duvidas.py ensaio_em_lote.py evento.py fontes.py laco.py planilha_das_duvidas.py leitura_do_modelo.py lote_modelo.py rota_do_modelo.py pncp.py prorrogacao.py publicacao.py ${LAMBDA_TASK_ROOT}/carga_mapa/
CMD ["carga_mapa.laco.handler"]

# ---------- alvo fontes: o contêiner do Fargate, com o pacote contato, esta pasta e o dbt ----------
FROM python:3.13-slim AS fontes
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app:/app/contato_repo
WORKDIR /app
# O leitor do PNCP (contato/fontes/pncp_assinatura.py) tira o texto do edital em PDF pelo pdftotext, que no Debian vem
# do pacote poppler-utils. Sem o programa o leitor não quebra: ele lê o PDF como texto vazio, conta o órgão como
# "sem_edital" e não grava pessoa nem porta. O pacote entra antes das cópias para a camada valer entre as versões.
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/*
# O clone entra inteiro porque o contato/config.py lê instancias/<instancia>.toml ao lado do pacote.
COPY --from=contato contato /app/contato_repo/contato
COPY --from=contato instancias /app/contato_repo/instancias
COPY --from=contato scripts/aws/requisitos_lambda.txt /app/requisitos.txt
RUN pip install --no-cache-dir -r /app/requisitos.txt dbt-postgres
COPY __init__.py armazem.py compra.py evento.py fontes.py laco.py pncp.py publicacao.py receita_nuvem.py receita_spark.py /app/carga_mapa/
COPY dbt /app/dbt
CMD ["python", "-m", "carga_mapa.fontes", "ibge"]
