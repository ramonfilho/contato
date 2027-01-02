## Sem tag, 02/01/2027 (branch dispensa-volta-ao-estudo-2027-01-02)

**A dispensa por valor em que o total passou do limite volta ao estudo técnico (Decisão 418, Ramon, 02/01/2027: "decisão 418. Sim.").**

- Quando o setor de compras fecha os preços e o total chega ao limite, a compra volta para a secretaria. O quadro mostra o total, o limite e a lista das formas.
- Quem confirma a dispensa segue direto ao termo de referência, com os preços fechados e a justificativa já aprovada. O total confirmado fica em `campo_da_compra`, no campo `total_da_dispensa`, e o mesmo total não faz a compra voltar outra vez.
- Quem troca para licitação ou ata escreve o estudo, e depois dele vai direto ao termo. O fornecedor único pede a aprovação da justificativa nova. A emergência segue para o termo.
- Emergência, fornecedor único e ata não têm esse limite, e não voltam.
- Saiu o aviso "O valor passou do limite" do quadro Forma da compra.
- Nenhuma tabela, coluna ou migração nova.
- Testes: `tests/test_forma_da_compra.py`, com o de que outra secretaria não vê nem responde a compra que voltou.
