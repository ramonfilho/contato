## Sem tag, 28/12/2026 (branch lei-caminhos-2026-12-28)

A lei chega à compra por três caminhos em vez de um, e a obrigação recusada com dúvida deixa de sumir calada (Decisão 335). Muda o banco: migração 0071, número provisório.

- `contato/leis_procura.py` e `contato/migracoes_compras/0071_procura_direta_nas_obrigacoes.sql`: o texto da compra procura direto nas 8.986 obrigações, por palavra e por sentido, sem depender de fato. Os sinais de sentido vêm prontos no pacote das obrigações.
- `contato/leis_procura.py`: as normas e os registros que outros órgãos puseram no edital da mesma coisa. A que está na base entra na escolha, e a que não está vira aviso, com o nome dela e o órgão.
- `contato/leis_obrigacoes.py`: a escolha é feita por grupos, cada um com a resposta guardada. A resposta da compra ganha `confira`, `fora_da_base`, `sem_resposta` e `aviso`, que diz quando quase nada apareceu.
- `contato/leis_obrigacoes.py`: a releitura recusada não vira mais zero obrigação. A leitura anterior continua valendo, a recusa fica registrada e o artigo volta para a fila.
- `contato/leis_obrigacoes.py`: a resposta guardada que vale para todos os órgãos não é mais sobrescrita por um usuário. Quem cuida do sistema a troca (`leis.trocar_guardada`), e a correção de um órgão vale só para ele.
- `scripts/normas_citadas_em_editais.py` e `scripts/sentido_das_obrigacoes.py`: refazem no Mac a frequência das normas nos editais e os sinais das obrigações novas.
