## Sem tag, 23/12/2026 (branch modo-de-prova-do-par-2026-12-23)

- O disparo à mão do leitor da noite ganha o campo `prova_do_par`: com até 10 chaves de decisões já guardadas, o contêiner roda só o par de
  modelos que classifica decisão nova (`contato/prova_do_par.py`), sem Portal, sem site de tribunal e sem gravar. O registro mostra a resposta
  de cada modelo, se concordaram, o rótulo que sairia, o custo e o tempo. Com o campo vazio, o disparo não muda.
- A prova troca o comando do contêiner, e não uma variável: numa imagem sem o módulo ela falha, em vez de rodar a leitura inteira.
- Quando o par concorda num grupo, com causa ou sem, o resultado da decisão do TCE-MG segue o grupo, em vez de ficar "a ler", e o começo da decisão
  em palavras acompanha. Nenhuma linha guardada precisou de conserto: a única com "a ler" (Consulta 1160704) foi rotulada pela regra.
- Sem migração.
