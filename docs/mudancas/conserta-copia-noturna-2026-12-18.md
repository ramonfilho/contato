## Sem tag, 2026-12-18 (branch conserta-copia-noturna-2026-12-18)

**Conserto da cópia noturna dos contratos de Contagem.** A primeira rodada na nuvem falhou: `contratos.ler_do_cliente` estourava o tempo da consulta na página 11 de 200 contratos.

- Leitura de 50 em 50 contratos (`PAGINA` em `contato/compras_contratos.py`): as 51 páginas levaram 66 s, a maior 5,5 s.
- A função `carga-mapa-compras-copia` passa de 300 para 420 s, mudança no lugar, só nesse campo.
- Operação nova `contratos_do_cliente.contar` na função do banco do piloto, só leitura, sem migração.
- Testes em `tests/test_copia_de_contratos_do_cliente.py`.
