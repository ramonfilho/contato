# Revisão do banco, lente da documentação (23/10/2026)

> Documento histórico de 23/10/2026, do tempo em que o banco era um arquivo SQLite por instância. Desde 05/11/2026 o banco
> é Postgres e o código fala só com ele (`docs/banco_de_dados.md`, seção 1).

**Nota de cobertura: 2 de 10.** O banco tem comentários de SQL úteis e um inventário de nomes em teste. Não tem dicionário, diagrama, mapa de quem escreve e lê, nem consulta de exemplo.

A régua é a do pedido do Ramon: alguém que nunca viu o código precisa escrever uma consulta só lendo a documentação. Com o que existe hoje, essa pessoa não consegue. Ela teria que abrir 401 linhas de SQL, o `db.py`, e cinco documentos do escritório que ficam fora do repositório e discordam do banco em alguns pontos.

## 1. O que existe

| Item | Onde | O que cobre |
|---|---|---|
| Comentário de coluna | `contato/migrations/0001_init.sql` (345 linhas) | Cerca de 70 das 205 colunas têm comentário na mesma linha. Quando há, quase sempre lista os valores possíveis (ex.: `mensagem.estado`: fila, enviando, enviada, falhou) |
| Cabeçalho de grupo | mesmo arquivo | Diz qual seção do desenho pediu cada bloco (D19 5.1, D21 seção 9, A.1 a A.11). É rastreio de origem, e não descrição do que a tabela guarda |
| Cabeçalho da 0002 | `0002_contato.sql` | Explica a refeita de `pessoa` e os índices. É bom para quem mantém a migração |
| Inventário de nomes | `tests/test_db.py`, lista `TABELAS_DO_DESENHO` | Só os 35 nomes. Nada de coluna |
| Arquitetura | `docs/arquitetura.md` (52 linhas) | Diz "35 tabelas do desenho". Não descreve nenhuma |
| Runbook | `docs/runbook.md` (119 linhas) | Migração, trava, backup. Nenhuma consulta de negócio |
| Mapa factual | `docs/revisao_banco/01_mapa.md` | Tem as fichas por tabela, mas nasceu desta revisão e não é documentação do produto |

## 2. Conferência contra o que a régua pede

| Exigência | Existe? | Evidência |
|---|---|---|
| O que cada tabela guarda, em uma frase | Parcial, sem padrão | Há frase de abertura em poucas tabelas. As outras só têm o nome e o comentário do grupo. `contato` (histórico) e `ligacao` não dizem em que se diferenciam de `mensagem` |
| Cada coluna com tipo | Sim, no SQL | Tipos SQLite declarados. Datas são texto ISO 8601 com fuso, dito uma vez no cabeçalho do arquivo e em nenhum lugar por coluna |
| Cada coluna com significado | Cerca de um terço | Colunas como `conta_envio.teto_dia`, `intervalo_min_s`, `bloqueios_30d`, `compra.modalidade`, `amparo`, `classe`, `situacao.nota` não têm comentário ou não dizem unidade e faixa |
| Exemplo por coluna | Não | Quase nenhum exemplo real. Só valores de enumeração |
| Valores possíveis | Parcial e só em comentário | Nenhum `CHECK`, exceto `length(uf)=2` em `pessoa`. A lista de classes difere entre `resposta.classe` e `contato.resposta_classe` sem aviso. O banco aceita qualquer texto |
| Chaves e ligações | Quase nada | Uma única chave estrangeira declarada (`orgao.ibge`). Os demais `_id` são inteiros soltos, e a ligação só aparece por convenção de nome. Quem lê o SQL não sabe que `situacao.prova` aponta para `compra.controle_pncp` nem que `porta.orgao_id` é um CNPJ |
| Diagrama das ligações | Não | Nenhum arquivo |
| Quem escreve e quem lê | Não | Está só no `01_mapa.md`. Hoje a resposta honesta é "ninguém" para 31 tabelas, e isso também não está escrito em lugar permanente |
| Consultas de exemplo | Não | Zero. Nem para o caso mais óbvio (órgãos de Minas sem porta, mensagens do dia por conta) |
| Glossário | Não | Termos como porta, passo, onda, nota, gargalo, varredura, chave_envio só se entendem pelo desenho do escritório |
| Versão do dicionário ligada à migração | Não | Nada obriga a atualizar a documentação quando a 0003 sair |

## 3. O que falta, em ordem de dano

1- **Dicionário de dados por tabela e coluna**, com tipo, significado, unidade, exemplo real e valores possíveis. Hoje 135 colunas não têm sentido escrito.
2- **Diagrama de ligações** (Mermaid em `docs/`). Como só há uma chave declarada, o diagrama precisa mostrar as ligações lógicas (pessoa, canal_pessoa, mensagem, fila_envio, resposta) e dizer quais são só por convenção.
3- **Mapa de dono por tabela**: qual job escreve, qual lê, em que roadmap nasce. Sem ele, quem lê não sabe que 33 das 37 tabelas estão vazias e 31 sem escritor.
4- **Consultas de exemplo** para as dez perguntas que ele fará (cobertura de portas por UF, fila do dia, taxa de resposta por conta, órgãos sem porta, quem pediu para sair, custo por rodada).
5- **Descrição de uma frase por tabela**, mais a distinção entre tabelas parecidas (`canal_pessoa` e `porta`, `contato` e `mensagem`, `descadastro` e `nao_contatar`, `ata` e `compra`).
6- **Glossário** dos termos do domínio.
7- **Fonte única**: o D19 seção 5.1 ainda lista tabelas que não existem (`lideranca`, `contato_partido`, `canal_lideranca`) e não tem `uf`. O D21 seção 9 e o SQL divergem em detalhes. Hoje há três versões do esquema e nenhuma está marcada como a vigente.
8- **Referência ao terceiro banco** (`fontes.db`, tarefa 2.4 do roadmap), que não consta em nenhum dicionário.
9- **Aviso de divergências conhecidas** (roadmap cita `conta_envio.seguidores_dia`, `post_instagram.hashtags` e a migração 0003 de `fila_envio`, que não batem com o banco).
10- **Teste que impeça a documentação de envelhecer**: um teste que compara colunas do banco migrado com o dicionário e falha se divergir.

## 4. As 8 conclusões principais

1- A nota de cobertura é **2 de 10**. Há comentário de SQL e uma lista de nomes em teste, e nada do resto do que o pedido exige.
2- **Não existe dicionário de colunas.** Cerca de um terço das colunas tem comentário, quase todos listando valores, e quase nenhum com exemplo, unidade ou faixa.
3- **Não existe diagrama nem mapa de ligações**, e isso pesa mais do que em outros bancos, porque só uma chave estrangeira está declarada. A relação entre as tabelas vive em convenção de nome e na cabeça de quem escreveu o desenho.
4- **Não existe documento de quem escreve e quem lê.** O único registro é o `01_mapa.md` desta revisão, que mostra 33 tabelas vazias e só `mensagem`, `fila_envio`, `runs` e `heartbeat` com escritor no código.
5- **Não existe nenhuma consulta de exemplo.** O objetivo do Ramon (levantamento, relatório, conectar outro banco) não tem ponto de partida escrito.
6- **A fonte do esquema está espalhada e divergente.** O desenho de 19/10, o de 21/10 e o SQL descrevem esquemas diferentes, e o repositório aponta para documentos fora dele. Alguém de fora do Mac dele não tem acesso.
7- **Pela régua dele, a condição de "não precisa alterar nada" não se cumpre**: o desenho não está coberto por documentação extensa e detalhada. Esta lente, sozinha, aponta redesenho ou, no mínimo, documentação completa antes de qualquer carga. Se a documentação for escrita e ela expuser as sobreposições do `01_mapa.md` (seção 7), o redesenho vira consequência natural, e não opinião.
8- **Escrever o dicionário agora é barato e útil mesmo se o desenho mudar.** Com 33 tabelas vazias, nada precisa migrar dado. A ordem mais segura é: decidir o desenho, escrever o dicionário e o diagrama junto com a migração, e ligar um teste que compare banco e dicionário.

Nenhum código nem migração foi alterado nesta revisão.
