# Conferência do banco novo (23/10/2026)

> Documento histórico de 23/10/2026, do tempo em que o banco era um arquivo SQLite por instância. Desde 05/11/2026 o banco
> é Postgres e o código fala só com ele (`docs/banco_de_dados.md`, seção 1).

Conferência feita no branch `banco-revisao-2026-10-23`, sem commit. O banco de teste fica em `/private/tmp/claude-501/-Users-ramonmoreira-Desktop-empregabilidade/0880f1b3-1f8f-4670-b677-fb38d49f377a/scratchpad/banco_teste/venda.db` e o script que o enche em `.../banco_teste/roda.py`.

## 1. Testes

1- `pytest` passou **111 de 111** na manhã de 23/10, antes e depois dos ajustes desta conferência. Depois do conserto da tarde eram 122, e depois do ajuste final (seção 7) são **144 de 144**.
2- O `tests/test_documentacao_banco.py` já roda os exemplos do próprio documento. Por isso a conferência abaixo usou dados diferentes, escritos à mão.

## 2. As consultas, num banco de teste com dados meus

**Entrada:** migração aplicada pelo `db.py` (versão 1), 2 cidades (uma na onda 1), 3 órgãos, 5 pessoas (uma já exonerada, uma do partido só com cidade), 5 portas, 2 contas, 4 mensagens, 3 respostas (uma sem mensagem e sem porta), 1 pedido de não contato, 3 oportunidades, 1 bloqueio, 2 rodadas, 1 varredura e 1 post. São 41 linhas.

**Resultado:** as 15 consultas (19 comandos SQL, porque a 4, a 4b e a 9 têm mais de um) **rodam sem erro e devolvem o que se espera dos dados**. Nenhuma quebra.

| Consulta | Resultado nos meus dados |
|---|---|
| 1 | 3 respostas da semana, inclusive a que não casou com nenhuma mensagem (aparece com órgão e cidade vazios, como o texto promete) |
| 2 | 1 cidade (a secretária exonerada e a que não tem porta não contam) |
| 3, 6, 8 | 4 mensagens, funil por canal e taxa de resposta de 100% no e-mail (a devolvida não conta) |
| 4 e 4b | custo por rodada, por dia e por órgão |
| 5 | 1 órgão sem porta viva |
| 7 | contas com teto e envios de hoje |
| 9 | 1 pedido de sair, e a segunda parte acha o "sair" ainda não tratado |
| 10, 15 | etapas por cidade e 1 contrato vencendo em 60 dias |
| 11 | 2 órgãos com a próxima porta certa |
| 12 | cidade da onda desta semana com 5 portas |
| 13 | vazia com os dados de hoje. Acrescentei uma mensagem de 8 dias sem resposta e ela apareceu |
| 14 | bloqueio dentro dos 30 dias contado |

**Os limites do banco também funcionam:** pessoa com órgão e cidade ao mesmo tempo é recusada, oportunidade com órgão e cidade é recusada, segunda oportunidade para o mesmo órgão é recusada, porta sem dono é recusada. Apagar uma pessoa apagou 1 porta, 1 mensagem e 1 resposta em cascata, e apagar um órgão com dados ligados é barrado.

**Um limite da consulta 11:** ela olha só portas que têm órgão. No partido, a pessoa do TSE tem só a cidade e ficava fora. Isso está **consertado** (ver seção 5).

## 3. Cada job e tarefa do roadmap contra o esquema

A tabela de 03_o_que_mudou.md (seção 5) já traduz os nomes antigos (`canal_pessoa`, `fila_envio`, `descadastro`, `onda`, `fontes.db` e outros). Conferi o dado de cada tarefa que lê ou grava. As tarefas sem banco (0.x, 1.x, 2.1 a 2.3, 2.6, 3.1, 4.1, 4.3, 4.8, 5.1, 5.7 a 5.9, 6.4 a 6.6, 7.5, 7.6, 9.x) não aparecem abaixo, salvo as que têm uma nota.

### Tem lugar

| Tarefa | Onde o dado mora |
|---|---|
| 2.4 carga das fontes | `municipio`, `orgao`, `pessoa` (com `id_fonte` e `url_fonte`), `porta` (com `fonte_url`, `lido_em`), marcas de leitura em `meta` |
| 3.2, 3.3, 3.4 leitores | `pessoa` com cargo, pasta, `data_ato`, `cargo_ate`, e `porta` com `origem` |
| 3.6 levantamento | `porta.ordem`, `porta.setor`, `porta.estado` |
| 3.7, 3.8, 4.2 envio e fila | `mensagem.chave_envio`, `enviando_em`, `agendada_para`, `tentativas`, `classe_erro`, `porta.estado = 'falhou'` |
| 4.4 backup | contagens de `pessoa`, `mensagem`, `resposta` |
| 4.5, 7.2 guarda e gargalo | `runs`, visões `heartbeat` e `gargalo`, `bloqueio`, `conta_envio.estado` e `teto_dia`, `meta` |
| 4.6, 4.7 modelo e mensagem | `runs` com tokens, lote e custo, `mensagem.gerado_por` e `checado_em` |
| 5.2, 5.3, 5.4, 5.5 e-mail, leitura, caixa, cobrança | `mensagem`, `resposta` (classes `devolvido`, `sair`), `oportunidade.etapa`, `nao_contatar` |
| 5.6, 6.3 busca e varredura | `porta`, `varredura` com `passos`, `achados`, `custo_usd` |
| 6.0, 6.7, 7.3 onda e visita | `municipio.nota` e `onda`, visão `calendario_cidade`, `oportunidade.visita_em` e `visita_resultado` |
| 6.1, 6.2, 7.1, 8.3 remetentes | `conta_envio`, `mensagem.conferida` e `referencia`, `bloqueio` |
| 8.1, 8.2, 10.2 partido | `pessoa.liberado_em` e `eliminar_em`, `oportunidade` por cidade, `nao_contatar` do tipo `pessoa` |
| 10.3 gatilhos | contagem de `etapa = 'empenhado'` e a visão `gargalo` |

### Ficou sem lugar

**Furos grandes (descritos, sem redesenho):**

1- **3.9, o Instagram da Bring Data (e o `aquece` da DC em 8.1).** O job precisa da curva de seguidores por dia (a tarefa cita `conta_envio.seguidores_dia`, que não existe), da lista das contas seguidas com a data em que cada uma foi seguida (a regra "nunca deixa de seguir antes de 30 dias" precisa dela), das curtidas e dos comentários que **nós** fizemos, e dos comentários que recebemos nos posts com a resposta dada em até 24 horas. `post_instagram` guarda só o post e as duas contagens. O documento já avisa isso (`post_instagram`, "fica para a migração da 3.9"), e o aceite da 3.9 ("100 contas seguidas e a curva gravada por dia") não passa sem essa migração.
   **Resolvido em 23/10** pelas tabelas `interacao_instagram` e `seguidores_dia` e por `contato/instagram.py` (conserto da tarde), e pelas regras do aquecimento no registro (ajuste final, seção 7, item 14 dos testes).
2- **7.4, a leitura dos perfis do TSE.** O aceite pede "50 perfis lidos gravam bio e cidade". `porta` guarda o perfil, a URL e a hora, mas não tem coluna para a bio, o link externo nem a cidade lida no perfil. A 9.4 usa a bio para decidir o casamento duvidoso de nome, então ela também fica sem dado.
   **Resolvido em 23/10** pelas colunas `porta.bio`, `porta.link_externo` e `porta.cidade_lida` (conserto da tarde).
3- **5.4, a resposta do robô na mesma conversa.** A chave de envio é `sha256(instância, pessoa, canal, passo)` e é única. Com o passo `resposta`, o robô só consegue mandar **uma** resposta por pessoa e canal. A segunda (por exemplo, depois que o secretário pergunta o preço) bate na trava `NaoContatar`/chave repetida em `envio.registrar`. O mesmo vale para a pessoa que responde "sim" duas vezes na conversa. Falta um número de sequência no passo ou na chave.
   **Resolvido em 23/10** pela coluna `mensagem.resposta_id`, que entra na chave de envio do passo `resposta` (conserto da tarde).

**Furos médios (cada um é um campo que a tarefa usa e o esquema não guarda):**

4- **3.5, o fornecedor do portal de transparência.** A tarefa mede "qual fornecedor serve cada um dos 853 portais" e depois lê pelos três maiores. Não há onde guardar o fornecedor de cada órgão, nem o endereço do portal.
   **Resolvido em 23/10** pelas colunas `orgao.portal_url` e `orgao.portal_fornecedor` (conserto da tarde).
5- **3.4, o endereço do site da prefeitura.** O leitor testa sete padrões de endereço e acha a página de secretarias. O endereço que deu certo não tem coluna em `orgao`. `porta.canal` não tem o valor `site`.
   **Resolvido em 23/10** pela coluna `orgao.site` (conserto da tarde).
6- **5.3, a identificação da resposta que chega.** O leitor de IMAP lê "desde a própria marca" a cada 2 horas. Se a marca falhar, a mesma resposta entra duas vezes, porque `resposta` não tem o Message-ID de quem escreveu (a `mensagem` tem `referencia`, a `resposta` não).
   **Resolvido em 23/10** pela coluna `resposta.referencia`, única quando preenchida (conserto da tarde).
7- **5.1, o horário de atendimento da prefeitura** que entra no dossiê da visita não tem coluna. Pode sair da leitura do site no dia, e por isso conto como médio.
   **Resolvido em 23/10** pela coluna `orgao.horario_atendimento` (conserto da tarde).
8- **8.1, resposta sem porta de uma pessoa apagada.** A cascata apaga as respostas ligadas por `porta_id` ou `mensagem_id`. Uma resposta que chegou sem casar com ninguém (como a 3 do meu teste) fica no banco com o texto, mesmo depois do apagamento em 48 horas. Para o partido isso é dado pessoal que sobra.
   **Resolvido em 23/10** pela coluna `resposta.remetente` e pelo gatilho `porta_apaga_resposta_solta` (conserto da tarde), que no ajuste final passou a comparar o endereço normalizado pelo mesmo CHECK dos dois lados.

**O que não é furo:** a nota da cidade só guarda o resultado, não as três entradas (população, atividade no PNCP, contrato de chatbot). As entradas vêm dos arquivos do PNCP, que ficam fora do banco por decisão registrada.

## 4. O documento lido como o Ramon leria

O documento cobre 100% das colunas, e cada tabela tem "o que guarda", exemplo e valores. O que **ele não conseguiria usar sem abrir o código ou o roadmap**:

| Onde | O problema | Estado |
|---|---|---|
| `municipio.nota` | Diz as três entradas, mas não a conta nem os pesos. Eles ainda não existem (nascem na 7.3) | Avisado no glossário |
| `conta_envio.teto_dia` | Dizia que o guarda recalcula, sem dizer a regra (10, 20% por semana, 40) | Regra posta na ficha |
| `mensagem.chave_envio` | Explica o que é e não como se calcula, e o hash do exemplo não se refaz à mão | Aberto: só `contato/envio.py` mostra. Ele só precisa saber que a mesma pessoa e canal não recebe o mesmo passo duas vezes |
| `runs.tokens_cache_*` e `lote` | Cache e lote eram palavras soltas | Explicados no glossário |
| `orgao.tipo`: `saae`, `rpps` | Siglas sem tradução | Postas no glossário |
| `oportunidade.caminho`: `adesao`, `pregao`, `dispensa_*` | Sem definição | Postas no glossário |
| `oportunidade.etapa`: `anotada_sgip` | Sigla sem tradução | Posta no glossário |
| `pessoa.base_legal`: `legitimo_interesse_LIA_v1` | Sigla sem tradução | Posta no glossário |
| `conta_envio.perfil_navegador` | "Playwright" sem explicação | Posta no glossário |
| `pessoa.papel_publico` (12 valores) | A lista não diz o que separa `servidor`, `diretor` e `lideranca`. A ficha cita só a regra venda contra partido | Aberto. Pede uma frase por valor, e quem sabe o critério é o desenho A.6 |
| `varredura.passos` | É um JSON, e só o exemplo mostra a forma | Aberto, aceitável |
| `meta`: chaves `<fonte>.ultima_*` | A lista de fontes possíveis é aberta | Aberto, aceitável |
| Consulta 11 | Só vale para órgão, e a pergunta no partido não tinha resposta | Consulta 11b criada |

As datas como texto ISO, o `substr(coluna, 1, 10)`, as chaves e os CHECKs estão explicados na seção 2, e as seções 7.1 a 7.3 dão o caminho para abrir o banco só para leitura. Essa parte ele usa sem código.

## 5. O que consertei

1- **Glossário** (`docs/banco_de_dados.md`, seção 5): entraram SAAE, RPPS, dispensa/adesão/pregão, SGIP, LIA, Playwright, cache e lote, e nota.
2- **Ficha de `conta_envio`:** entrou o bullet com as regras do teto do dia, e que o código ainda não existe.
3- **Consulta 11b** na seção 6: a próxima porta de cada pessoa sem órgão, para o partido. Testada no banco de teste (devolveu a pessoa certa). O teste de documentação roda o bloco SQL novo e continua verde.
4- Rodei `pytest` de novo: **111 passam**.

## 6. O que fica para o Ramon decidir

Os furos 1, 2 e 3 pediam uma migração 0002 ou uma mudança na chave de envio, e eu não redesenhei. **Os oito furos foram resolvidos em 23/10** no conserto da tarde, sem migração 0002, editando a própria 0001 (a marca em cada furo acima diz por quê). Nada desta seção fica para depois. As linhas abertas da tabela da seção 4 também fecharam: a chave de envio está escrita na ficha de `mensagem`, e o critério de cada `papel_publico` está na ficha de `pessoa`.

## 7. As duas conferências do fim da tarde e o ajuste final (23/10)

Depois do conserto rodaram duas conferências: uma de testes adversários (19 pontos) e uma do documento e do roadmap (22 pontos). Cada ponto abaixo diz o que foi feito. Os testes de cada um estão em `tests/test_ajuste_final.py`, com o número do ponto no comentário.

### 7.1 Conferência de testes

| Ponto | O que foi feito |
|---|---|
| 1. `nao_contatar` só na fila | Resolvido em 23/10: `nao_contatar.gravar` cancela a fila barrada, e `envio.marcar_enviando` e `marcar_enviada` conferem de novo dentro da transação |
| 2. Instagram sem o hash da pessoa, "sair" por e-mail não barra os outros canais | Resolvido em 23/10: `barrada` olha todas as portas da pessoa e o hash dela, e `instagram.perfil_barrado` usa a mesma conta |
| 3. Endereço com caixa ou espaço diferente, e mesmo endereço com dois donos | Resolvido em 23/10: CHECK de endereço normalizado em `porta`, e `envio.registrar` recusa o passo já mandado para o mesmo endereço |
| 4. Segunda porta da pessoa travada depois do e-mail devolvido | Resolvido em 23/10: passa quando as anteriores falharam de vez, com `porta:<id>` na chave |
| 5. `pessoa` sem unicidade em (`fonte`, `id_fonte`) | Resolvido em 23/10: índice único parcial `idx_pessoa_fonte` |
| 6. Linha legal da Lei 9.504 fora do `registrar` | Resolvido em 23/10: `envio.conferir_linha_legal`, nos dois bancos, e a guarda de caminho chamada no `registrar` |
| 7. `registrar` ignora a porta, a pessoa e a conta | Resolvido em 23/10: porta `falhou` ou `desatualizada`, `cargo_ate`, conta não ativa, conta de outro canal e Instagram antes de 14 dias são recusados |
| 8. Consultas 11, 11b e 13 sem `cargo_ate`, e a 11 com empate | Resolvido em 23/10: as três filtram `cargo_ate`, e a 11 e a 11b escolhem uma porta por dono (`ordem`, depois `id`) |
| 9. Resposta registrada por qualquer porta | Resolvido em 23/10: gatilhos `resposta_porta_da_mensagem` e `_update` |
| 10. Gatilho normaliza diferente e apaga o "sair" | Resolvido em 23/10: endereço e remetente entram normalizados (CHECK), o gatilho compara direto e guarda o "sair" não tratado |
| 11. Rastro do Instagram depois de apagar a pessoa | Resolvido em 23/10: o gatilho apaga as interações do perfil, e `nao_contatar.apagar_pessoa` grava o hash e apaga numa transação |
| 12. Hash do telefone instável e a CLI | Resolvido em 23/10: `normalizar_numero` (sem 55, com nono dígito), número reconhecido sem `--canal`, e `--canal` só com os canais de `porta` |
| 13. Outro fuso e data torta | Resolvido em 23/10: CHECK de `-03:00` nas horas e de data válida nas datas, inclusive `seguidores_dia.dia` e `aquecimento_inicio` |
| 14. Regras do aquecimento | Resolvido em 23/10: seguir duas vezes, deixar de seguir cedo ou quem não seguimos, resposta a um `seguiu` e conta de e-mail são recusados, a curtida repetida também, `comentarios_pendentes` tira o bloqueado e a consulta 16 divide o ganho pelos dias |
| 15. `oportunidade` sem validação | Resolvido em 23/10: CHECK da etapa pela família do alvo e `oportunidade.criar` (instância, catálogo, `quem_compra`, `no_roadmap`). O INSERT cru à mão ainda passa pela instância e pelo catálogo, porque o SQL não lê o arquivo do catálogo e os exemplos do documento põem venda e partido no mesmo banco de teste |
| 16. Transação que não aninha | Resolvido em 23/10: `db.escrever` usa SAVEPOINT dentro de outra transação |
| 17. Denominador da consulta 8 | Resolvido em 23/10: o denominador são as entregues, com a definição e o exemplo de 50% escritos |
| 18. Calendário, hash do exemplo, `conta_envio`, `tentativas`, "sair" tratado sem hash, teste do documento | Resolvido em 23/10: a migração grava `calendario.inicio_onda_1`, a visão usa a segunda da semana, o hash do exemplo é o de `chave_pessoa('José da Silva', '3106200')`, índice `idx_conta_unica`, `tentativas` de 0 a 3, `sair_sem_hash` e o comando `conferir`, e o teste do documento confere resultado |
| 19. "ruff limpo" depende das regras | Resolvido em parte em 23/10: os 17 apontamentos em `tests/` foram corrigidos, e `ruff check .` sai limpo com as regras padrão da 0.16.7 e com o conjunto mínimo da CI. Adiado sem data o `ruff format`: ele reescreveria 22 arquivos que ninguém mudou nesta revisão, e o projeto nunca adotou o formatador (a CI não o roda). Fica para quando ele decidir adotar |

### 7.2 Conferência do documento e do roadmap

| Ponto | O que foi feito |
|---|---|
| 1. Chave natural de `pessoa` falsa | Resolvido em 23/10: índice `idx_pessoa_fonte` e a ficha diz o que ele cobre |
| 2. Linhas de `produto` e `oportunidade` no `03_o_que_mudou.md` | Resolvido em 23/10: as duas linhas dizem o desenho de hoje |
| 3. Furos 1 a 8 sem estado | Resolvido em 23/10: cada furo tem a marca "Resolvido em 23/10" e a seção 6 diz que nada ficou para depois |
| 4. Roadmap 2.4 com a lista curta de papéis | Resolvido em 23/10: a 2.4 e a 8.1 apontam para a tabela de `papel_publico` com os oito papéis, e o aceite da 8.1 testa os oito |
| 5. Roadmap 6.4 com dois `venda.db` escrevendo | Resolvido em 23/10: o dono é o `venda.db` do Mac, onde os remetentes, a caixa e o `nao_contatar` escrevem. O servidor só carrega as fontes, a cópia das 05:00 entra como arquivo de entrada juntado por `(fonte, id_fonte)`, e o `nao_contatar` vai do Mac ao servidor depois de cada gravação |
| 6. `contato/envio/` contra `contato/envio.py` | Resolvido em 23/10: os remetentes ficam em `contato/remetentes/<canal>.py`, e o `envio.py` fica |
| 7. Bloco "O estado em 22/10" com 0002, `pessoa.uf` e tabela `heartbeat` | Resolvido em 23/10: os itens abrem com "(superado em 23/10: ...)" |
| 8. "As somas" sem data | Resolvido em 23/10: a soma tem data e diz que o ajuste não mudou nenhuma duração |
| 9. Lista de módulos desatualizada | Resolvido em 23/10: seção 2, item 7, com os seis módulos |
| 10. Chaves estrangeiras de `mensagem` | Resolvido em 23/10: a ficha lista as quatro. O diagrama já tinha as duas setas |
| 11. Remetente e gatilho | Resolvido em 23/10: os dois lados são normalizados pelo CHECK, e a ficha diz isso |
| 12. Hash `da6d5df2...` | Resolvido em 23/10: trocado por `1105e90e...`, de `chave_pessoa('José da Silva', '3106200')` |
| 13. Código de saída do comando | Resolvido em 23/10: o texto e a docstring dizem em maiúsculas que 0 é BLOQUEADO. O código ficou como estava, porque segue o `grep` e os testes já dependem dele |
| 14. "para ele" | Resolvido em 23/10: "O comando pronto para você" |
| 15. Consulta 10 sem contagem | Resolvido em 23/10: um bloco conta e outro lista |
| 16. Teste do documento raso | Resolvido em 23/10: três testes novos (chaves estrangeiras na ficha, explicação e exemplo por coluna, resultado das consultas) |
| 17. Restrições afirmadas e não impostas | Resolvido em 23/10: CHECK em `tentativas`, `chave_envio`, `run_id`, `populacao`, `dist_bh_km`, `nota`, `valor`, `dia` e nas datas, e a etapa pela família do alvo. O produto fora do catálogo e a oportunidade de cidade na venda ficam com `oportunidade.criar`, e a seção 2, item 8, do documento diz a diferença entre o que o banco impede e o que o código garante |
| 18. Glossário | Resolvido em 23/10: entraram PK, índice único parcial, gatilho, WAL, BEGIN IMMEDIATE, busy_timeout, sha256, 0x1F e idempotente, e CHECK e fuso ganharam exemplo. FK e visão já estavam |
| 19. README | Resolvido em 23/10: "Estado em 23/10/2026", o banco refeito e a árvore com `instagram.py`, `nao_contatar.py`, `oportunidade.py` e `banco_de_dados.md` |
| 20. `arquitetura.md` | Resolvido em 23/10: os módulos novos e os dois testes novos entram na tabela, com a tarefa 6.1 |
| 21. Quem grava `oportunidade(cnpj_orgao, produto)` | Resolvido em 23/10: a tarefa 6.0 do roadmap diz que o `fila` grava por `oportunidade.criar`, lendo `config.produtos()`, e que o `transitolandia` fica de fora |
| 22. Privacidade só no SQL | Resolvido em 23/10: a frase abre a ficha de `pessoa` |
