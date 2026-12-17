## Sem tag, 17/12/2026 (branch liga-a-rotina-da-fonte-fechada-2026-12-17)

**A rotina diária da fonte fechada (Tribunal de Contas de Minas) passa a rodar sozinha.** O Mac entra no site de manhã, à
tarde e à noite, e a nuvem confere a pasta todo dia às 21:00. Autorização do Ramon, 17/12/2026: "Esses 2 primeiros podem
sair agora".

- `fluxo_fontes_fechadas_ligado` passa a `true` em `carga_mapa/terraform/variables.tf`. A publicação cria o fluxo
  `carga-mapa-fontes-fechadas`, com agenda todo dia às 21:00 de Brasília. Nenhuma permissão muda.
- O plist `com.bringdata.venda-tce-download.plist` sai de `launchd/desligados/` e vai para `launchd/`. A instalação no Mac
  é o comando do runbook, seção "Ligar".
- Os testes que conferiam o estado desligado (`tests/test_launchd.py` e `tests/test_carga_fonte_fechada.py`) agora
  conferem o estado ligado.
