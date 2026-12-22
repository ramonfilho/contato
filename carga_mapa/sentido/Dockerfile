# syntax=docker/dockerfile:1
# A imagem da função carga-mapa-compras-sentido (Decisão 118 de 22/12/2026): o modelo aberto de vetores intfloat/multilingual-e5-base
# dentro de uma imagem de Lambda arm64, com o torch só de CPU. As versões do torch e do transformers são as da medida de 22/12/2026 no
# Mac (dados/busca_por_sentido_destravar_2026-12-22.txt, parte B: torch 2.14.1 e transformers 5.20.2), e a revisão dos pesos é a do
# cache do Mac nessa medida. Montada pela publicação (.github/workflows/publica.yml) só quando muda um arquivo desta pasta
# (scripts/aws/etiqueta_fontes.py --sentido), e à mão, para o teste no Mac:
#   docker buildx build --platform linux/arm64 -t sentido-local carga_mapa/sentido
FROM public.ecr.aws/lambda/python:3.13
COPY requisitos.txt /tmp/requisitos.txt
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 \
 && pip install --no-cache-dir -r /tmp/requisitos.txt
# Os pesos entram na imagem, na revisão fixa, e a função nunca baixa nada (HF_HUB_OFFLINE). Só os arquivos que o tokenizador e o
# modelo leem: sem o model.onnx nem o pytorch_model.bin, que são os mesmos pesos em outro formato.
ARG REVISAO=d128750597153bb5987e10b1c3493a34e5a4502a
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('intfloat/multilingual-e5-base', revision='${REVISAO}', local_dir='/opt/modelo', allow_patterns=['config.json', 'model.safetensors', 'sentencepiece.bpe.model', 'special_tokens_map.json', 'tokenizer.json', 'tokenizer_config.json'])" \
 && rm -rf /opt/modelo/.cache
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 CONTATO_PASTA_DO_MODELO=/opt/modelo
COPY sentido.py ${LAMBDA_TASK_ROOT}/
CMD ["sentido.handler"]
