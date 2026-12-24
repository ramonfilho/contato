## Sem tag, 23/12/2026 (branch corte-dos-relogios-2026-12-23)

- O relógio `carga-mapa-historico-contratos`, parado desde 11/12/2026, sai do Terraform, com o apagamento declarado em
  `carga_mapa/terraform/apagamentos_declarados.toml`. A função, o log, o alarme e o cursor continuam. A variável
  `historico_contratos_ligado` sai junto, porque ligada sem o relógio ela deixaria os contratos sem leitor.
- A comparação entre fontes (`carga-mapa-comparacao-tce-mg`) passa de 92 chamadas por dia para uma por noite, às 23:44,
  antes da cópia noturna do piloto das 23:50, que copia as ligações que ela grava.
- O limite da chamada vai de 200 para 500, e a nova procura dos contratos sem cópia anda do resultado mais antigo para o
  mais novo. Na ordem da chave, uma chamada por noite repetiria sempre os mesmos contratos.
- O contrato suspeito novo do Tribunal passa a esperar até a noite pela comparação, antes de ir à leitura do modelo.
