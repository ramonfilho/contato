## Sem tag, 26/12/2026 (branch filas-que-seguem-na-recusa-2026-12-26)

- **O defeito.** Quando o portal recusava o primeiro item de uma fila, a rodada parava nele, a seguinte recomeçava por ele, e os de trás nunca eram lidos. No Mac, com os 28 órgãos do
  ar e o primeiro recusado com HTTP 403, as seis chamadas do plano anual de 01 a 04/01/2027 liam 0 de 56 no código de antes e 54 de 56 neste.
- **A regra, uma só** (`carga_mapa/recusa_do_portal.py`, `Recusas.recusou`). A primeira recusa para a rodada, e o item vai para o fim da fila. Recusado de novo noutra rodada, ele não
  para mais a fila. A segunda recusa que conta (20 horas ou mais depois da última, para a queda curta não contar duas vezes) põe o item na lista dos recusados e avisa alguém. Ele volta
  sozinho em 7 dias, e a leitura boa apaga a marca. Duas recusas seguidas, o 429 e a página de verificação param a rodada.
- **18 filas usam a regra.** Na captação: os dias abertos das listas de compras, a releitura dos dias fechados, os contratos antigos, os contratos perto do fim, as compras abertas e as
  janelas das assinaturas. No sistema de compras: as compras da noite, os arquivos de cada uma, os escaneados, a segunda leitura dos números, as edições e as buscas do diário do Tribunal
  de Contas, as normas de Contagem, a lista pública delas, as normas federais, o plano anual, o PDF do plano e os pagamentos. `tests/test_toda_fila_segue_na_recusa.py` passa por todas.
- **Onde ver a lista.** Nas compras, `recusas_do_portal.lista` da função do banco. Nos contratos e nas compras abertas, o campo `recusados` do registro da rodada. Nas outras, o arquivo de estado.
- **O banco.** A migração 0036 da captação põe a coluna `recusa_do_portal` na `publicacao`: 1 ms com 300 mil linhas, sem regravar nenhuma. Ela espera até 30 s por uma leitura em curso. A 0053
  do banco de compras cria a tabela `item_recusado_pelo_portal`, vazia, em 2 ms, e não toca em tabela que já existe.
- **Os pagamentos da prefeitura** tinham um relógio só, às 05:00, e a AWS não repete a rodada. De 24 a 26/12 o portal respondeu 500 às 05:00 e voltou de manhã. O mesmo relógio passa a chamar
  às 5, 7, 9 e 11 horas, com `tenta_ate` = 11. Depois de uma rodada completa, as outras do dia não pedem nada. O alarme toca quando a das 11 falha, e na hora quando um mês entra na lista.
- **O plano anual** começa por outro órgão a cada dia da rotina (10 adiante). Com o portal lento, a 8 s por resposta, os 12 últimos dos 28 nunca eram lidos.
- Saem a operação `documentos_da_compra.anotar_recusa` e o campo `recusadas_pelo_portal` de `documentos_da_compra.contar`, que a lista nova substitui.
- **A busca do diário que não veio.** A leitura guarda no `lido_ate.json` o começo do período da primeira noite sem ela (`busca_que_falta_desde`) e pede desde ali até ela voltar. Sem isso o começo
  andava com as decisões que as outras buscas gravavam, e a edição que só ela acha não era lida nem avisada. `tests/test_diario_sem_perder_edicao.py` roda 60 noites com o dia andando.
- **Cinco acertos da conferência.** O arquivo que falhou e o órgão tirou da lista não segura mais a compra em erro (`na_lista`, campo novo e opcional de `documentos_da_compra.gravar`). O decreto novo
  de compras recusado duas vezes avisa quando chega. A linha que leva o dia recusado ao erro da rodada ganhou teste. O montador do pacote volta a exigir `contato/partes_corrigidas_a_mao.json` e
  `contato/assuntos_do_documento.json`. O leitor do diário volta a abrir sozinho, como o teste à mão de São Paulo o leva.
- **A ordem de subir.** A 0052 do banco de compras é da busca geral (PR 429). Esta mudança só sobe junto com ela ou depois dela, porque o código recusa a numeração com salto.
- **Para voltar atrás.** O código anterior não conhece os dias que o leitor dos contratos antigos pôs de lado. Antes de voltar, em `estado/pncp_leitor_lento_contratos.json`, ponha em `proximo` o dia mais
  velho de `recusados` e esvazie `cursor`. O código que voltar leva os arquivos das migrações 0036 e 0053.
