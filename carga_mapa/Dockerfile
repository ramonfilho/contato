# syntax=docker/dockerfile:1
# Uma receita, duas imagens, as duas para arm64. Nenhuma foi construída ainda: construir e mandar para o ECR é o
# passo 2 do README, depois do "pode criar".
#
# Os dois comandos rodam na raiz do repositório contato, e a pasta carga_mapa é o contexto da imagem.
#   docker buildx build --platform linux/arm64 --target laco -t <repositorio laco>:0.1.0 carga_mapa
#   docker buildx build --platform linux/arm64 --target fontes --build-context contato=. \
#       -t <repositorio fontes>:0.1.0 carga_mapa

# ---------- alvo laco: as funções Lambda do laço, da reserva do PNCP, do lote do modelo e da leitura diária pelo modelo, com as rotas da chamada direta, o ensaio em lote e a segunda leitura em lote (só biblioteca padrão e o boto3 da base) ----------
FROM public.ecr.aws/lambda/python:3.13 AS laco
COPY __init__.py armazem.py compra.py duvidas.py evento.py ensaio_em_lote.py segunda_em_lote.py fontes.py laco.py vez.py leitor_lento.py recusa_do_portal.py planilha_das_duvidas.py orgaos_com_potencial.py leitura_do_modelo.py lote_modelo.py rota_do_modelo.py pncp.py prorrogacao.py publicacao.py rodada.py ${LAMBDA_TASK_ROOT}/carga_mapa/
CMD ["carga_mapa.laco.handler"]

# ---------- alvo fontes: o contêiner do Fargate, com o pacote contato, esta pasta e o dbt ----------
FROM python:3.13-slim AS fontes
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app:/app/contato_repo
WORKDIR /app
# O leitor do PNCP (contato/fontes/pncp_assinatura.py) tira o texto do edital em PDF pelo pdftotext, que no Debian vem
# do pacote poppler-utils. Sem o programa o leitor não quebra: ele lê o PDF como texto vazio, conta o órgão como
# "sem_edital" e não grava pessoa nem porta. O pacote entra antes das cópias para a camada valer entre as versões.
# O tesseract com o idioma por (19/12/2026) é o OCR da leitura de imagem dos documentos das compras (contato/leitura_de_imagem.py),
# que lê o PDF escaneado da fila do piloto. O pdftoppm, que desenha a página para o OCR, vem no mesmo poppler-utils.
# O catdoc (GPL, 762 KB) lê o Word antigo (.doc de 97 a 2003) e o bsdtar do libarchive-tools (BSD, 403 KB, e a libarchive já
# vem com o tesseract) abre o .rar, para os PDFs de dentro (19/12/2026). Os dois tiram da fila o arquivo que ficava "sem leitor".
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-por catdoc libarchive-tools && rm -rf /var/lib/apt/lists/*
# Desde 19/12/2026 o pip entra antes das cópias do pacote contato. Quando a publicação muda só contato/ ou instancias/,
# a montagem refaz só as duas cópias, e a camada do pip vem pronta do cache do GitHub (cache-from type=gha no
# .github/workflows/publica.yml). Na publicação 50538799015 o pip levou 14,9 s, e a compressão e o envio das camadas
# novas ao ECR levaram mais 15 s, com a camada do pip como a maior delas. As versões do dbt-postgres e do dbt-core são
# as da imagem que estava no ar em 19/12/2026 (entradas-0c86cd39f70d5d4b, pip da publicação 50538799015: dbt-postgres
# 1.11.0 e dbt-core 1.13.0b1, uma versão beta que o dbt-postgres puxou sem versão escrita). Sem a versão escrita, a
# montagem com cache repetiria a versão de quando a camada foi guardada, e a montagem sem cache pegaria a mais nova do
# PyPI.
COPY --from=contato scripts/aws/requisitos_lambda.txt /app/requisitos.txt
RUN pip install --no-cache-dir -r /app/requisitos.txt dbt-postgres==1.11.0 dbt-core==1.13.0b1 numpy==2.4.6 snowballstemmer==3.2.1
# O clone entra inteiro porque o contato/config.py lê instancias/<instancia>.toml ao lado do pacote.
COPY --from=contato contato /app/contato_repo/contato
COPY --from=contato instancias /app/contato_repo/instancias
COPY __init__.py armazem.py compra.py evento.py fontes.py laco.py vez.py pncp.py publicacao.py receita_nuvem.py receita_spark.py recusa_do_portal.py rodada.py /app/carga_mapa/
COPY dbt /app/dbt
CMD ["python", "-m", "carga_mapa.fontes", "ibge"]
