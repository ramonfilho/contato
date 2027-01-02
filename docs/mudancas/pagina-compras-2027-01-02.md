## Sem tag, 02/01/2027 (branch pagina-compras-2027-01-02)

**Na lista Compras, cada compra tem Continuar a compra e três botões que abrem ali mesmo: as etapas com o responsável e o prazo, o histórico e os documentos.**

- Quem está com a vez vê Continuar a compra, que abre a etapa parada. Os outros veem Ver a compra (`_linha_da_compra` em `contato/tela_da_compra.py`).
- O painel de etapas e o de documentos saem da página da compra. Lá fica só o que se escreve e se responde, e o histórico no fim.
- O que há em cada painel só é lido no clique, em `/compra?processo=N&painel=etapas`, `historico` ou `documentos`. A lista não lê nada a mais no banco.
- Salvar o responsável ou o prazo não sai da lista: o `compra.js` troca só aquela etapa, a frase da compra e o aviso dela no alto.
- `/compras?processo=N&painel=etapas` abre a lista com o painel aberto. Recarregar, voltar de um documento e o endereço antigo, com `preencher=` ou com `#h-docs`, chegam nele. A compra que não está naquela página da lista aparece antes das outras.
- A conta de cada linha da lista mora em `na_lista`, em `contato/onde_parou.py`, e a função do banco usa a mesma. O resultado dela não muda.
- Sem migração, sem dado novo no banco, e sem mudança de login nem de permissão.
