## Sem tag, 23/12/2026 (branch leitor-aceita-compra-de-teste-2026-12-23)

- A leitura de imagem (`contato/leitura_de_imagem.py`, a última etapa do leitor da noite das 00:30) aceita a compra de teste com a chave
  `TESTE-<cnpj>-1-<sequencial>-<ano>`. Ela baixa do portal o arquivo da compra real `<cnpj>-1-<sequencial>/<ano>` e guarda o texto na
  compra de teste. Antes, toda chave TESTE- saía como "sem_leitor", e não havia como provar no ar a leitura de um arquivo escaneado.
- A compra real segue o mesmo caminho e o mesmo endereço. Não há migração, operação nova nem mudança no Terraform.
- A limpeza é a que já existia (`dado_de_teste.apagar`): a compra, o documento, a fila, o texto e as partes saem juntos.
