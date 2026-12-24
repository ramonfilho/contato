## Sem tag, 24/12/2026 (branch cpf-corte-na-gravacao)

- O texto cortado antes de ir ao banco (título, motivo, linha citada, objeto, órgão e documento) passa por uma função só,
  `corta_para_gravar`, em `contato/corte_na_gravacao.py`. Quando o corte cai dentro de um CPF, ele recua até antes do número, e o começo dele nem
  chega ao banco. Nos outros casos o texto guardado é o mesmo de antes.
- A lista `CORTES_GUARDADOS` da porta do CPF continua valendo para o que já foi gravado, e ganha o objeto dos órgãos em dúvida (600 letras).
- `tests/test_corte_na_gravacao.py` reprova o arquivo que grava e corta por fora da função.
- Sem migração, e nada é regravado no banco.
