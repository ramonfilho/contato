"""A Lambda carga-mapa-compras-banco: a única peça da nuvem que abre o banco do piloto de compras de Contagem
(passo 2 do piloto, 18/12/2026). É o mesmo desenho da contato-venda-banco (contato/lambdas/banco.py): dentro da rede
privada, no grupo de segurança que o grupo do RDS já aceita na porta 5432, com uma lista fechada de operações.

Entrada: um evento {"op": ..., ...}, da prova (`aws lambda invoke`), das peças do piloto ou do relógio do piloto.
O que acontece: a operação precisa estar na lista fechada abaixo. A conexão abre pelo db.conectar_restrito, com a URL do
usuário restrito compras_app (a variável cifrada CONTATO_COMPRAS_BANCO_URL, que o Terraform monta), e a dona do banco
é conferida: um banco que não seja da instância compras é recusado. Ela fica aberta entre execuções da mesma função.
Saída: {"ok": true, "op": ..., "resultado": ...}, ou {"ok": false, ...} com o tipo do erro e a mensagem sem senha.

As operações (as peças seguintes do piloto entram por OPERACOES e por executar, uma PR por peça):
1- catalogo: as tabelas e visões do banco, quantas migrações de contato/migracoes_compras/ já estão aplicadas, a versão
   do esquema e o inet_client_addr() (172.31 é a rede privada).
2- ping: SELECT 1.
3- prova.gravar: {"texto": "..."}, uma linha em registro_de_prova_da_ligacao. O resultado é o id e a hora gravada.
4- prova.ler: {"limite": n}, as últimas linhas da mesma tabela, de 1 a 20 (o padrão é 5).
5- as quatro de chamadas_de_ia (passo 3, migração 0002): gravar, gasto_hoje, ler e relatorio. Gravam e leem a tabela
   chamada_de_ia (contato/chamadas_de_ia.py). gravar recebe os campos de registro.validar_gravacao mais passo, documento e
   tipo e devolve o run_id. gasto_hoje não recebe campo. ler recebe run_id. relatorio recebe desde e ate (AAAA-MM-DD, os
   dois opcionais), só lê, e devolve o custo por tipo, por modelo e por passo. Nenhuma aceita SQL.
6- as três de acesso (passo 4, migração 0004): o login e a leitura em nome de um usuário, com a regra de acesso por linha
   (contato/acesso_do_piloto.py). entrar recebe email e chave (a senha digitada) e, se quiser, com_cascata (verdadeiro: devolve junto a cascata do usuário, na mesma chamada) e devolve {"entrou": true, "usuario": {...}}
   ou {"entrou": false, "motivo": "recusada" ou "bloqueada"}. cascata recebe usuario_id e devolve a prefeitura, o setor, os
   sistemas e as secretarias que esse usuário alcança. processos recebe usuario_id e sistema (o slug) e devolve os processos
   do sistema que a regra de acesso por linha deixa esse usuário ver. As leituras trocam para o papel compras_acesso.
6.1- os usuários (contato/acesso_do_piloto.py). acesso.usuarios lista, acesso.criar_usuario cria e, desde 26/12/2026 (migração 0054), acesso.mudar_usuario recebe
   usuario_id, alvo_id e uma mudança só: cria_acessos (o poder de criar os acessos da secretaria, que só o central dá e tira), bloqueado ou senha. Quem tem o poder só
   alcança usuário comum da própria secretaria, e fora disso a resposta é {"mudou": false, "motivo": "negado"}.
   A senha de outra pessoa do setor de compras o central também troca. acesso.trocar_a_propria_senha (27/12/2026) recebe usuario_id, atual e nova, de qualquer perfil, e
   volta sessoes_valem_desde ou o motivo: atual_errada, bloqueada, invalido ou negado.
7- contratos_do_cliente.gravar: {"contratos": [...], "ligacoes": [...]}, o que a cópia noturna leu da captação
   (contato/compras_contratos.py, passo 8). Quem chama é a função carga-mapa-compras-copia, que fica fora da rede privada
   e é a única que alcança a captação. Grava só o que mudou, numa transação só, sem apagar nada, e devolve as contagens.
7.01- contratos_do_cliente.marcar_copia: sem argumento. A cópia noturna chama depois de gravar e conferir os contratos, e a operação grava a
   hora da última cópia boa em identidade_do_banco_e_ponto_de_parada_de_cada_fonte. fornecedores.listar devolve essa hora.
7.1- compras_do_cliente.gravar: {"compras": [...], "de_fora": [...], "ciclo": "AAAA-MM-DD"}, o que a cópia noturna leu da lista
   da captação (contato/compras_da_copia.py, item 0.1.14, 20/12/2026). compras são as compras dos órgãos incluídos, nas 22 colunas de
   compra_publicada_do_orgao, e de_fora as da cidade que são de órgão fora da lista. Grava só o que mudou, numa transação só, sem apagar
   nada, e o número da compra e a hora de atualização que a captação mandou vazios ficam como o piloto já tinha. Devolve novas, mudadas,
   iguais e de_fora_mudadas.
8- contratos_do_cliente.contar: sem argumento, só leitura. Devolve quantos contratos a cópia deixou no banco, quantos estão
   absorvidos como cópia de outro, quantos a visão sem duplicado mostra, quantos têm secretaria e quantas cópias há.
8.01- contratos_do_cliente.por_secretaria (Decisão 102, 22/12/2026): recebe usuario_id e, se quiser, dono (o slug de uma secretaria). Só leitura. Devolve
   quantos contratos há de cada secretaria ou fundo pelo nome original, o dono que o cadastro dá a cada nome, o total por dono, quantos o
   usuário enxerga e, com dono, a fonte e a chave de cada contrato dele (contato/compras_contratos.py, por_secretaria).
8.02- compras_do_orgao.por_secretaria (Decisão 102, 22/12/2026): recebe usuario_id. Só leitura. Devolve quantas compras de Contagem há de cada
   unidade (nome original) e o dono que o cadastro dá a ela, o total por dono, quantas compras cada secretaria vê só pela ligação do plano
   anual, o total e quantas o usuário enxerga pela mesma regra da busca (contato/compras_contratos.py, compras_por_secretaria).
8.1- copia.conferir (item 0.1.19, 22/12/2026): recebe pelo menos uma entre contratos ([fonte, chave_origem] de cada contrato), compras
   e de_fora (chave_origem de cada compra), as chaves que a cópia noturna acabou de mandar gravar, e devolve, para cada lista, quantas
   foram enviadas, quantas estão no piloto e até 50 das que faltam (contato/conferencia_da_copia.py). Só leitura.
9- a da leitura do portal (terceiro pacote, 18/12/2026), que a função dos leitores (carga-mapa-compras-leitor, fora da
   rede privada e sem banco) chama: plano_anual.gravar recebe {"plano": {...}} e grava um plano lido com o histórico do que mudou
   (contato/banco_do_piloto.py, gravar_plano).
9.1- busca.buscar (item 12 do cartão do sistema 1): recebe usuario_id e q e, desde 26/12/2026, tipo (plano, compra, contrato ou documento) e pagina, e devolve o que bate com o texto no plano anual, nas compras
   publicadas e nos contratos, só do que a regra de acesso deixa esse usuário ver (contato/busca_do_piloto.py). Só leitura.
9.2- normas.gravar e normas.buscar (item 0.1.6, texto das normas por artigo, migração 0016, contato/normas_por_artigo.py).
   normas.gravar recebe linhas (até 200 por chamada, cada uma no formato de normas_por_artigo.jsonl: norma, numero, ano, artigo, texto,
   capitulo, secao, situacao, arquivo_origem, e esfera opcional desde a migração 0040: municipal, estadual ou federal, com o decreto
   municipal e a lei federal quando a linha não diz) e grava as versões de artigo, decidindo a situação de cada uma (vigente, substituída,
   revogada, vetada ou a conferir). Chamar de novo com as mesmas linhas não duplica nada. Todas as versões de um mesmo artigo vão no
   mesmo lote. Devolve linhas, novas, mudadas, iguais e por_situacao.
   normas.buscar recebe usuario_id (de quem existe no cadastro) e pelo menos um entre norma ("lei 14133", "decreto 855/2023", "decreto
   estadual 48779/2024", "lei complementar municipal 192/2015"), artigo ("37",
   "4-A") e palavras, mais incluir_antigas (padrão falso) e limite (1 a 100, padrão 20). Devolve {"artigos": [...]} com a redação vigente e o artigo a conferir (campo aviso), e
   as outras (substituída, revogada, vetada) só quando incluir_antigas é verdadeiro. Cada artigo traz também situacao_da_norma, a
   situação da norma inteira no catálogo (vigente, revogada ou revogada_em_parte, migração 0041). Só leitura.
   normas.estado recebe só usuario_id e devolve o catálogo das normas guardadas (tabela norma, migração 0041): as contagens de normas e
   de artigos por esfera e situação, e a lista das normas com nome, artigos, versões, situação, revogada_por e mudou_em. Só leitura.
   normas.gravar refaz, na mesma transação, a linha do catálogo de cada norma do lote, e devolve também normas_do_catalogo.
   Desde a migração 0042 (Decisões 104, 105 e 106): normas.gravar guarda na norma_artigo_anterior a linha de um artigo antes de
   trocá-la, com vista_desde e substituida_em. normas.buscar com incluir_antigas traz também anteriores (esses textos trocados), e a
   busca por uma norma que não está guardada traz citada_nao_guardada (a norma citada nos decretos, com quem cita), quando há. normas.estado traz
   conferida_em em cada norma e citadas_nao_guardadas. normas.releitura recebe dia (AAAA-MM-DD), relidas (até 500 normas, cada uma com
   esfera, tipo, numero e ano) e citadas (até 500, cada uma com esfera, que pode ser vazia, tipo, numero, ano, que pode ser nulo, e
   citada_em), grava conferida_em = dia nas relidas e a lista das citadas, e devolve as contagens e as relidas fora do catálogo. A
   varredura mensal dos decretos (contato/atualizacao_da_noite.py) chama essa operação. prova.versoes_das_normas recebe usuario_id,
   norma e artigo, grava um texto de prova no artigo vigente numa transação que termina sempre desfeita, e devolve cada passo com o
   esperado, o visto e se bateu (normas_por_artigo.prova_de_versao).
9.2.1- leis.gravar, leis.estado, leis.assunto e leis.trecho (Decisão 335, migração 0069, contato/leis_guardadas.py): a lei inteira por parágrafo e inciso.
   leis.gravar recebe lei, dispositivos e dia, só grava o que mudou e devolve o que mudou com as exigências que dependem. leis.estado não recebe nada.
   leis.assunto recebe usuario_id e assunto (e onde, leis e limite) e abre os artigos em vigor. leis.trecho recebe usuario_id, lei e trecho (e artigo e
   onde) e diz se o trecho está na norma, palavra por palavra.
9.2.2- As obrigações da lei (migração 0070, contato/leis_obrigacoes.py). leis.para_ler devolve os artigos sem leitura do texto de hoje, leis.artigos abre alguns
   artigos de uma norma, e leis.leitura_gravar guarda a leitura do Mac e recusa o trecho que não está na lei. leis.candidatas recebe usuario_id e fatos (e
   onde) e devolve as obrigações que os fatos abrem. As respostas da IA ficam na porta única (respostas_guardadas.*).
9.3- decisoes.gravar e decisoes.buscar (item 0.1.8, decisões do TCE-MG e do TCU sobre compras, migração 0027, contato/decisoes_no_banco.py).
   decisoes.gravar recebe linhas (até 200 por chamada, cada uma no formato de decisoes.jsonl: tribunal, numero, chave, data, link, orgao,
   municipio, de_contagem, natureza, grupo, resultado, decisao, causa, causa_id, causas, documento, artigo, trecho, como_causa) e grava
   uma linha por (tribunal, numero, chave). Chamar de novo com as mesmas linhas não duplica nada. Devolve linhas, novas, mudadas, iguais e por_grupo.
   decisoes.buscar recebe usuario_id (de quem existe no cadastro) e pelo menos um entre causa, tribunal, municipio, documento, artigo,
   so_contagem, so_rotuladas_por_modelo (só as decisões rotuladas por modelo, como_causa = leitura, modelo ou modelo (Fable 5.2, ...)) e palavras, mais limite (1 a 100, padrão 20). Devolve {"decisoes": [...]}, cada uma com a causa, o trecho que a prova e o link. Só leitura.
   decisoes.estado recebe só usuario_id (de quem existe no cadastro) e conta o que está gravado: por tribunal, o total, as linhas por grupo, as com causa
   com causa dada por modelo e por regra, as sem classe (os dois modelos discordaram), as que aguardam, as de Contagem e o dia da última carga que mudou linha. Só leitura.
   decisoes.chaves (não recebe campo, só leitura, 22/12/2026): a chave de cada decisão gravada (tribunal, numero, chave), com data, decisao
   e resultado, para a atualização das decisões no leitor da noite (contato/atualizacao_da_noite.py) saber o que já está guardado.
   decisoes_de_teste.ler e decisoes_de_teste.apagar (23/12/2026, migração 0047, nenhuma recebe campo): leem e apagam só as decisões com chave
   TESTE-, que a prova do par (contato/prova_do_par.py --grava) grava pela decisoes.gravar. Buscar, estado e chaves nunca devolvem essas linhas.
9.4- exigencias.contar (item 0.1.5, só leitura, não recebe campo): conta as exigências em vigor da tabela exigencia_do_documento_da_compra, numa
   transação só de leitura, sem devolver texto de exigência. Devolve {"total", "retiradas", "por_tribunal" (TCE-MG, TCU e sem_tribunal, que é a lei
   e os decretos), "por_documento", "por_norma" (lei, decreto, decisao_tce_mg, decisao_tcu)}. A soma de por_tribunal fecha com o total.
   exigencias.textos (item 0.1.5, só leitura, não recebe campo, 23/12/2026): devolve {"total", "exigencias"}, com o texto e todos os campos do
   arquivo de cada exigência em vigor. scripts/compara_exigencias_com_o_banco.py compara essa resposta com os dois arquivos da lista.
9.7- documentos_da_compra.somas_dos_textos (só leitura, depois_de opcional): o tamanho e a soma de conferência de cada texto com parte vigente, sem trecho de texto, em páginas de 100. Devolve {"textos": [{chave_compra, sequencial_documento, caracteres, md5}], "proxima"}. É a prova da cópia da base no Mac (scripts/bancada_da_busca/copia.py).
9.6- documentos_da_compra.textos_sem_partes (só leitura, não recebe campo): lista, sem trecho de texto, os textos guardados sem nenhuma parte vigente (o critério do textos_sem_partes de documentos_da_compra.contar). Devolve {"total", "devolvidos" (até 500), "textos": [{chave_compra, sequencial_documento, cnpj_orgao, orgao, caracteres, metodo, leitura (imagem, texto ou desconhecida), truncado, situacao_do_orgao (incluido, excecao, duvida ou fora_da_lista)}]}.
9.5- modelo_de_documento.contar (item 5.3, só leitura, não recebe campo): conta o modelo de documento de Contagem em vigor, sem texto de documento.
   Devolve {"modelos", "secoes", "frases", "documentos_de_origem", "modelos_por_tipo", "documentos_de_origem_por_cnpj_fora"}.
10- secretaria_do_plano.gravar (item 8 do cartão do sistema 1, migração 0008): recebe prefeitura (o slug do cadastro), id_pca e linhas
   (as linhas de DFD que contato/plano_pdf.py leu do PDF do plano anual). Casa cada item do plano com a linha do PDF, casa o nome
   com o cadastro de secretarias e grava uma linha por item em secretaria_do_item_do_plano, sem duplicar (contato/secretaria_do_plano.py).
   Devolve as contagens e a lista de nomes que o cadastro não tem.
   secretaria_do_plano.do_portal (31/12/2026) recebe prefeitura e id_pca e anota a secretaria que o portal nacional traz em cada linha, sem apagar a que o banco já tem.
   É a que a rotina do plano chama. A gravar fica para o arquivo que a prefeitura entregar, porque nenhum programa baixa mais o PDF.
11- as cinco do pacote 1 e 2 da ligação do plano (migração 0009). documentos_da_compra.pendentes recebe limite (1 a 500), cnpj
   (opcional) e espera_dias (0 a 365, dias até tentar de novo uma lista que falhou, fora a que nem respondeu, que volta sem espera) e devolve as compras que ainda precisam de leitura, com os arquivos que já foram lidos. Desde 19/12/2026 só vem compra de órgão
   'incluido' na lista do cliente, e puladas_fora_da_lista conta, por situação do órgão, as que ficaram de fora sem nada escrito. Desde 23/12/2026
   da_carga conta as compras de antes de 2026 que faltam ler, da_carga_fora_pela_situacao as revogadas, anuladas e suspensas delas, que não
   são lidas, e com_carga falso (opcional) tira as da carga da lista. sem_termo_lidas_antes_de (opcional, data e hora ISO com o fuso, 24/12/2026)
   traz de novo, no fim da fila, as compras cuja lista foi lida antes desse instante e que não têm termo de referência seguro, para o leitor
   achar o termo publicado com outro tipo. documentos_da_compra.gravar
   recebe chave_compra, atualizada_no_portal_em, arquivos_na_lista, completa, arquivos, lista_falhou (opcional) e na_lista (opcional, o número de cada arquivo que o
   portal lista hoje, para o que falhou e saiu da lista não segurar a compra em erro), grava uma compra por chamada e devolve a
   situação dela (contato/documentos_da_compra.py). documentos_da_compra.gravar_texto (migração 0013) recebe chave_compra,
   sequencial_documento e texto e guarda o texto de um arquivo já gravado, para a busca da tela (uma chamada por arquivo, para o corpo
   do pedido ficar abaixo do limite da função). documentos_da_compra.contar não recebe campo e conta as compras e os arquivos por
   situação, e os textos guardados com quantos ainda não têm medida (textos_sem_medida), numa transação só de leitura. Desde
   20/12/2026 conta também as partes vigentes e as sem md5_do_texto, os documentos com partes e quantos têm as partes do texto gravado
   hoje, as linhas das substituídas, os textos sem parte vigente (textos_sem_partes) e os textos cortados no teto (textos_truncados). documentos_da_compra.citacoes recebe item, id_pca e limite (até 100) e mostra as citações da linha do plano.
   plano_anual.contar não recebe campo e conta as linhas do plano com e sem o código do grupo. Só pendentes e gravar são do leitor.
13- leitura.pagina (só leitura, 18/12/2026, contato/leitura_do_piloto.py): {"conjunto", "depois_de", "limite", "cnpj"}. Devolve em páginas (até 500 linhas) o que o piloto
   guardou: planos, itens_do_plano, compras, leituras_de_documentos, documentos, citacoes, contratos e pagamentos_a_credor (23/12/2026). Roda numa transação SET TRANSACTION READ ONLY, com
   colunas escritas à mão e sem tabela de usuário, senha ou sessão. Serve para o Mac medir a ligação do plano sem ler o portal nem abrir o banco.
13.1- recusas_do_portal (25/12/2026, migração 0053, contato/recusas_no_banco.py): a marca do item que o portal recusou, nas filas dos leitores. recusas_do_portal.ler recebe
   fila e devolve a marca de cada item dela. recusas_do_portal.guardar recebe fila, item e marca (nula quando o portal entregou o item), e repetir dá no mesmo.
   recusas_do_portal.lista não recebe campo e devolve a lista visível: os itens de todas as filas recusados duas vezes ou mais, cada um com a marca (quantas vezes, quando e por quê).
13.2- intencoes (02/01/2027, migração 0081, contato/intencoes_de_registro.py): a cópia das intenções de registro de preços. intencoes.estado não recebe campo e diz a hora da última cópia inteira.
   intencoes.conferir recebe lista, a das intenções no prazo, fora_do_formato, as linhas que não deu para ler, e hoje, e devolve as que falta ler no dia. intencoes.gravar recebe unidade, ano, sequencial,
   itens e hoje. Com itens vazio ela marca que a leitura falhou e deixa os de antes. Repetir dá no mesmo. intencoes.responder é da página: recebe usuario_id, processo_id e, se quiser, resposta (entrar
   ou nao), qual e lista_vista, a marca da lista que a pessoa tinha na tela, e guarda a consulta da compra em nome da pessoa.
14- trava_do_leitor.pegar (nome, dono, segundos) e trava_do_leitor.soltar (nome, dono): a trava que deixa a função dos leitores rodar uma
   rodada por vez (contato/trava_do_leitor.py, tabela da migração 0011). Pegar devolve {pegou, dono}, e a trava vence sozinha em `segundos`.
12- rotinas: o que um relógio do piloto chamaria dentro da rede privada. Roda cada rotina de ROTINAS, na ordem. Hoje
   ROTINAS está vazia: a cópia dos contratos mudou para a carga-mapa-compras-copia (a rede privada não alcança a captação), e
   o leitor do plano anual roda na carga-mapa-compras-leitor.
13- os cinco dos órgãos do cliente (18/12/2026, migração 0010, contato/orgaos_do_cliente.py). orgaos_do_cliente.listar (sem argumento)
   devolve os CNPJs que a leitura dos planos e a cópia das compras e dos contratos usam. classificar recebe ciclo (AAAA-MM-DD) e, se quiser, cidade, olha
   as compras de órgão fora da lista que a cópia guardou e põe todo órgão novo em dúvida, sem incluir ninguém (Ramon, 19/12/2026: "órgão novo fica em dúvida e o vetor
   fica pra depois"), com a pista de dinheiro da prefeitura na prova quando o banco tem uma. duvidas
   (limite opcional) só lê e devolve cada órgão em dúvida com nome, quantidade de compras e o texto delas. decidir recebe cnpj,
   situacao (incluido ou excecao), motivo e dia (nome e prova opcionais), e é como uma pessoa tira um órgão da dúvida.
   pendentes_de_confirmacao (sem argumento, 20/12/2026, migração 0031) só lê e devolve cada órgão cuja classificação espera a confirmação
   do setor no dia da implantação (Decisão 29 do Ramon: "sai, e fica em lista pendente."), com a situação de hoje, o motivo, a pendência
   e quantas compras o banco guarda dele.
16- as quatro da carga do catálogo federal em lotes (19/12/2026, migração 0017, contato/catalogo_federal_em_lotes.py), que a função carga-mapa-compras-catalogo
   chama toda semana. catalogo.abrir recebe tipo, arquivo, dia e, se quiser, fonte_etag e fonte_modificada_em: devolve carga_id, lotes_gravados (a retomada) e
   ja_carregada quando a última carga fechada é da mesma versão da fonte. catalogo.gravar recebe carga_id, lote e itens (até 20.000, cada um uma lista na
   ordem codigo, descricao, grupo_codigo, grupo_nome, classe_codigo, classe_nome, pdm_codigo, pdm_nome, situacao): repetir o mesmo lote não grava nem conta
   duas vezes. catalogo.fechar recebe carga_id, lotes, linhas_no_arquivo e sha256 (e, se a fonte realmente encolheu, aceita_queda): só ele marca o item que a
   fonte deixou de trazer. catalogo.estado não recebe campo e só lê (mostra a última conferência de cada tipo: hora, relogio ou manual). catalogo.conferir recebe tipo, origem e situacao e
   registra uma conferência (migração 0021). catalogo.buscar recebe texto e, se quiser, tipo (material, servico ou ambos) e limite, e devolve código, descrição, unidade (vazia), grupo, classe, pdm, situação e nota. A operação catalogo (sem ponto) continua sendo a das tabelas do banco.
18- a guarda do texto e a fila da leitura de imagem (19/12/2026, migração 0023). documentos_da_compra.gravar_texto aceita também metodo
   (opcional: pdfminer, pdftotext, tesseract_por_0_90_180_270...) e, desde 20/12/2026, cortado_na_leitura (opcional, verdadeiro quando
   quem leu já cortou o texto no teto, e a linha grava truncado) e, desde 23/12/2026, paginas_sem_texto (opcional, os números das
   páginas escaneadas do arquivo misto, que entra na fila enquanto elas estiverem vazias no texto guardado) e conferencia_dos_numeros (opcional, os números em que as duas
   leituras da página escaneada discordam, no formato da migração 0046), só grava o texto bom e não pior que o guardado
   (contato/qualidade_do_texto.py, o mesmo código do script do Mac), guarda a medida na linha do texto e devolve gravado, a medida e o
   motivo. documentos_da_compra.medir_textos recebe limite (1 a 200) e mede os textos que ainda não têm medida.
   documentos_da_compra.gravar_medidas recebe medidas (lista de 1 a 500, cada uma com chave_compra, sequencial_documento, metodo, md5,
   a medida e o motivo) e grava a medida do texto cujo md5 confere (a carga do arquivo do Mac, scripts/carga_das_medidas_do_texto.py).
   leitura_de_imagem.pendentes recebe limite (1 a 200) e devolve os arquivos da fila. leitura_de_imagem.concluir recebe
   chave_compra, sequencial_documento e situacao (lido, ilegivel, sem_leitor ou falhou) e, se quiser, resultado, metodo, legibilidade,
   paginas, paginas_com_ocr, segundos e conta (falso quando o portal nem respondeu, para a tentativa não contar). leitura_de_imagem.contar não recebe campo (contato/fila_da_leitura_de_imagem.py).
   leitura_de_imagem.numeros_pendentes não recebe campo e lista os arquivos com página escaneada que ficou sem a segunda leitura dos
   números. leitura_de_imagem.paginas_pendentes recebe chave_compra e sequencial_documento e devolve essas páginas com o texto.
   leitura_de_imagem.completar_numeros grava o resultado delas (contato/numeros_em_duvida.py).
   leitura_de_imagem.saidas recebe desde (data e hora ISO) e limite (1 a 500, padrão 100), os dois opcionais, e só lê, numa transação
   SET TRANSACTION READ ONLY: cada arquivo que a leitura de imagem já tentou, com o motivo de entrada, a situação, o motivo da saída,
   as páginas lidas e as do OCR, e o md5, os caracteres e o método do texto que ficou no banco.
15- as seis do processo da compra (19/12/2026, migração 0014, contato/processo_da_compra.py), todas com usuario_id, o usuário que o login devolveu. O banco
   recusa o processo que esse usuário não vê. processo.abrir recebe sistema, secretaria, referencia e titulo. avancar recebe processo_id e para_etapa.
   devolver recebe também motivo. assinar recebe processo_id. ligar_compra recebe processo_id e chave_compra, e só vale para o setor central. ler recebe
   processo_id, só lê, e devolve o processo com a etapa, o histórico e as compras publicadas, ou nulo quando ele está fora do alcance do usuário.
   ligar_compra só aceita compra de órgão da prefeitura do processo (migração 0018).
16- as três das partes do documento da compra (19/12/2026, migração 0022, contato/partes_no_banco.py). partes_do_documento_da_compra.gravar recebe
   chave_compra e documentos (até 50, cada um com sequencial_documento, versao_da_regra e partes), grava o lote numa transação e a regra nova
   substitui a separação antiga do documento. Na leitura diária (contato/depois_do_texto_novo.py) cada documento traz também md5_do_texto,
   o md5 do texto gravado de que as partes saíram (migração 0028): o documento sem partes ganha as partes, o que tem partes de outro texto
   tem as partes refeitas (volta em refeitos, e a separação antiga vai inteira para parte_do_documento_da_compra_substituida na mesma
   transação) e o que tem partes deste texto fica intacto (volta em intactos). partes_do_documento_da_compra.refazer (24/12/2026)
   não recebe campo e separa de novo, do texto guardado, um lote dos documentos separados por uma regra mais velha. Devolve documentos, mudaram,
   iguais, recusados, marcados_como_cortados, letras e faltam. partes_do_documento_da_compra.buscar recebe usuario_id e chave_compra, e opcionalmente tipo,
   sequencial_documento e com_texto, recusa o usuário fora do cadastro, e devolve as partes vigentes, cada uma com a situacao escrita e com vale,
   que diz qual usar quando o órgão publicou o mesmo documento mais de uma vez (24/12/2026: o último que está inteiro).
17- prova.processo (19/12/2026): recebe usuario_id (um usuário central), sistema, secretaria e outra (dois slugs). Grava, lê e tenta o acesso cruzado
   do processo numa transação só, que termina sempre desfeita, e devolve cada passo com o esperado, o visto e se bateu (processo_da_compra.prova).
17.1- prova.isolamento_pelo_plano (24/12/2026, item 0.4): recebe usuario_id (um usuário central), secretaria e outra (dois slugs). Liga uma compra
   inventada a uma linha do plano da primeira, confere que só ela e o central a acham, numa transação que termina sempre desfeita, e devolve
   cada passo com o esperado, o visto e se bateu (contato/isolamento_pelo_plano.py). Não liga compra real.
21- dado_de_teste.gravar_compra (22/12/2026): recebe chave_origem, que começa com TESTE-, e opcionalmente objeto, e grava uma compra de teste (origem busca_fora, sem tocar o estado da leitura do portal). O documento e o texto dela saem pelas operações de sempre.
20- dado_de_teste.apagar (22/12/2026, migrações 0037, 0051 e 0079, Decisão 84): com contas, apaga só essas contas de teste e o que elas abriram. Sem campo, apaga o dado de teste, menos a conta das compras de exemplo: o usuário de e-mail @teste.invalid, o
   processo que ele abriu, com qualquer referência e com tudo o que pende dele, e a compra de chave TESTE-. Devolve as linhas apagadas por tabela. O processo
   aberto por usuário de verdade nunca sai, nem o que usuário de verdade gravou em processo de teste: com os dois no mesmo processo, a operação recusa, sem
   apagar nada, e diz qual é o processo, em que tabela e o número do usuário que mexeu. Nenhum DELETE é dado em tabela, e o histórico de compra real continua sem apagar.
19- a da base de leitura do redator (19/12/2026, migração 0024, contato/base_de_leitura.py). base_de_leitura.buscar recebe usuario_id, tipo
   (estudo_tecnico, termo_de_referencia ou edital, o documento que a redação vai escrever) e objeto, e opcionalmente limite. Só lê, recusa
   o usuário fora do cadastro e devolve os trechos das compras de Contagem mais parecidas (compra, documento, parte, página, órgão e esfera),
   o sinal de quando Contagem não tem compra parecida e, separado e com aviso, o material de órgão de outra esfera. Texto repetido sai uma vez.
18- as três da busca fora de Contagem (19/12/2026, migração 0025, contato/compra_de_fora.py), que o leitor de fora da rede privada chama.
   compra_de_fora.gravar recebe compra (chave_origem, cnpj_orgao, esfera, uf e o resto do que o portal diz) e a grava com origem 'busca_fora',
   sem duplicar e recusando órgão da lista do cliente. compra_de_fora.semelhanca recebe objeto e candidatas (chave_compra, objeto, cnpj_orgao) e
   devolve a semelhança de cada uma e as palavras do pedido da mais rara para a mais comum. compra_de_fora.guardadas recebe chaves e devolve
   os tipos de parte seguros das compras que o banco já tem.
21- as doze da página da compra (27/12/2026, migração 0057). compra.listar e compra.ler dizem em que ponto cada compra está e de quem é a vez. compra.andar envia, aprova ou
   devolve com o motivo, e muda a etapa na mesma transação (contato/compra_em_andamento.py). compra.anotar guarda o responsável, o prazo e o número do SEI. compra.mudar_a_forma
   grava a forma da compra que a pessoa escolheu e a leva à etapa certa, e compra.seguir_a_sugestao manda a de valor pequeno para quem aprova a justificativa. compra.justificar guarda a frase da secretaria.
   compra.mudar_o_tipo e compra.anotar_a_obra são da obra e do serviço de engenharia (contato/obra.py). As documento.*
   guardam o texto de cada documento por versão e por parte, e são também a porta do programa que escreve (contato/documentos_do_processo.py diz a ordem delas).
22- as três do fim da compra (27/12/2026, migração 0063). compra.andar aceita também liberacao, com o que veio escrito no papel da CCOAF, do jurídico ou da autoridade, e
   compra.arquivo devolve o arquivo anexado nela (contato/liberacoes_da_compra.py). documento.montar escreve a requisição por regra, sem modelo de linguagem
   (contato/requisicao_no_banco.py). compra.deixar_pronta grava os números do edital, do processo e do pregão e refaz a data da disputa (contato/publicacao_da_compra.py).
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import json
import re
import sys
import time
from collections.abc import Callable

import psycopg

from contato import (
    acesso_do_piloto,
    banco_do_piloto,
    base_de_leitura,
    busca_do_piloto,
    catalogo_federal,
    catalogo_federal_em_lotes,
    chamadas_de_ia,
    complemento_do_pedido,
    compra_de_fora,
    compra_em_andamento,
    compras_contratos,
    compras_para_escolher,
    compras_por_item,
    conferencia_da_copia,
    config,
    cotacao_dolar,
    dado_de_teste,
    dados_do_teste,
    db,
    decisoes_no_banco,
    documentos_da_compra,
    documentos_do_processo,
    dotacao_da_compra,
    endereco_e_motivo,
    empresas_consultadas,
    encaixe_no_catalogo,
    envio_unico,
    exigencias_da_compra,
    fila_da_leitura_de_imagem,
    intencoes_de_registro,
    isolamento_pelo_plano,
    item_ja_escolhido,
    leis_guardadas,
    leis_obrigacoes,
    leitura_com_prazo,
    leitura_do_piloto,
    liberacoes_da_compra,
    medida_que_falta,
    modelo_de_documento,
    normas_por_artigo,
    numeros_em_duvida,
    orgaos_do_cliente,
    pagamentos_do_municipio,
    partes_no_banco,
    pesquisa_de_precos,
    processo_da_compra,
    publicacao_da_compra,
    recusas_no_banco,
    registro_de_acesso,
    requisicao_no_banco,
    respostas_guardadas,
    secretaria_do_plano,
    senha_esquecida,
    sugestao_e_escolha,
    toque,
    trava_do_leitor,
    troca_do_item,
    vetor_de_sentido,
    vez_da_busca,
)
from contato.compras_na_memoria import ComprasNaMemoria
from contato.conexao_da_funcao import ConexaoDaFuncao, teto_cheio
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao
from contato.porta_do_cpf import para_o_log, resposta_sem_cpf

INSTANCIA = "compras"
OPERACOES = ("leis.para_ler", "leis.artigos", "leis.leitura_gravar", "leis.candidatas", "leis.gravar", "leis.estado", "leis.assunto", "leis.trecho", "catalogo", "ping", "prova.gravar", "prova.ler", "chamadas_de_ia.gravar", "chamadas_de_ia.gravar_varias", "chamadas_de_ia.gasto_hoje",
             "chamadas_de_ia.ler", "chamadas_de_ia.relatorio", "cotacao_dolar.ler", "cotacao_dolar.gravar", "acesso.entrar", "acesso.cascata", "acesso.processos", "acesso.usuarios", "acesso.criar_usuario", "acesso.mudar_usuario", "acesso.nomear_aprovador", "busca.buscar", "normas.gravar", "normas.buscar", "normas.estado", "normas.releitura", "prova.versoes_das_normas", "decisoes.gravar", "decisoes.buscar", "decisoes.estado", "decisoes.chaves", "exigencias.contar", "exigencias.textos", "modelo_de_documento.contar",
             "contratos_do_cliente.gravar", "contratos_do_cliente.marcar_copia", "contratos_do_cliente.contar", "contratos_do_cliente.por_secretaria", "compras_do_orgao.por_secretaria", "copia.conferir", "compras_do_cliente.gravar", "plano_anual.gravar", "plano_anual.conferidos",
             "secretaria_do_plano.gravar", "secretaria_do_plano.do_portal", "documentos_da_compra.pendentes",
             "documentos_da_compra.gravar", "documentos_da_compra.gravar_texto", "documentos_da_compra.contar", "documentos_da_compra.textos_sem_partes", "documentos_da_compra.somas_dos_textos", "documentos_da_compra.citacoes", "plano_anual.contar",
             "documentos_da_compra.medir_textos", "documentos_da_compra.gravar_medidas", "leitura_de_imagem.pendentes", "leitura_de_imagem.concluir", "leitura_de_imagem.contar", "leitura_de_imagem.saidas",
             "leitura_de_imagem.numeros_pendentes", "leitura_de_imagem.paginas_pendentes", "leitura_de_imagem.completar_numeros",
             "orgaos_do_cliente.listar", "orgaos_do_cliente.classificar", "orgaos_do_cliente.duvidas", "orgaos_do_cliente.decidir",
             "orgaos_do_cliente.pendentes_de_confirmacao",
             "pagamentos_do_municipio.gravar", "pagamentos_do_municipio.ligar", "pagamentos_do_municipio.sem_cnpj",
             "catalogo.abrir", "catalogo.gravar", "catalogo.fechar", "catalogo.estado", "catalogo.buscar", "catalogo.conferir",
             "leitura.pagina", "trava_do_leitor.pegar", "trava_do_leitor.soltar", "processo.abrir", "processo.avancar", "processo.devolver",
             "processo.assinar", "processo.ligar_compra", "processo.ler", "processo.listar", "pedido.abrir", "pedido.encaixar", "pedido.candidatos", "compras_por_item.ja_lidos", "compras_por_item.descricoes", "compras_por_item.gravar", "compras_por_item.nomes", "prova.processo", "partes_do_documento_da_compra.gravar", "partes_do_documento_da_compra.refazer",
             "partes_do_documento_da_compra.buscar", "base_de_leitura.buscar", "compras_para_escolher.pedido", "compras_para_escolher.preparar", "compras_para_escolher.candidatas", "compras_para_escolher.cartoes", "compras_para_escolher.escolher", "compras_para_escolher.modelo", "compras_para_escolher.mostradas", "vetor_de_sentido.pendentes", "vetor_de_sentido.gravar", "dado_de_teste.apagar", "dado_de_teste.gravar_compra", "compra_de_fora.gravar", "compra_de_fora.semelhanca", "compra_de_fora.guardadas", "rotinas")
OPERACOES += ("recusas_do_portal.ler", "recusas_do_portal.guardar", "recusas_do_portal.lista")
OPERACOES += ("base_de_precos.gravar", "base_de_precos.contar_palavras")  # a base da pesquisa de preços (contato/precos_no_banco.py)
OPERACOES += ("acesso.cascata_e_pagina", "telas.reler")  # os acessos e a lista da página numa conexão só, e a releitura de depois da carga da noite (27/12/2026)
COM_OS_ACESSOS = frozenset({"compra.listar", "busca.buscar", "fornecedores.listar"})   # só leitura, e só as listas que uma página inteira espera
OPERACOES += ("fornecedores.listar", "fornecedores.empresa")  # a aba de fornecedores da tela (contato/fornecedores_do_piloto.py), só leitura
OPERACOES += ("compras_por_item.itens",)      # as descrições novas do Catálogo, em levas, antes do mês delas (contato/jobs/chegada_das_compras_por_item.py)
OPERACOES += ("pedido.medidas", "pedido.guardado", "item_ja_escolhido.guardar", "item_ja_escolhido.por_pensar")      # o item que já foi escolhido para o mesmo texto (contato/item_ja_escolhido.py)
OPERACOES += ("respostas_guardadas.ler", "respostas_guardadas.guardar", "respostas_guardadas.contar", "respostas_guardadas.soltar", "respostas_guardadas.esquecer")   # o que o modelo já respondeu na tela Compras parecidas (contato/respostas_guardadas.py)
OPERACOES += ("pedido.sugestoes",)   # o que o sistema sugeriu em cada linha do pedido e o que a pessoa escolheu, só leitura (contato/sugestao_e_escolha.py)
PASTA = db.PASTA_MIGRACOES.parent / "migracoes_compras"
OPERACOES += ("intencoes.estado", "intencoes.conferir", "intencoes.gravar", "intencoes.responder")   # quem está abrindo registro de preços do mesmo item (contato/intencoes_de_registro.py, migração 0081)
OPERACOES += ("decisoes_de_teste.ler", "decisoes_de_teste.apagar")   # a prova com gravação (contato/prova_do_par.py), só a chave TESTE-
OPERACOES += ("acesso.identificar_usuario", "complemento.ler", "complemento.o_modelo_disse", "complemento.confirmar", "complemento.trocar_verba", "complemento.trocar_endereco", "complemento.preparar", "complemento.medidas", "complemento.responder_medidas", "complemento.rascunho")   # a entrega, os tamanhos, o plano e a verba do pedido, com a troca da verba em qualquer etapa
OPERACOES += ("compra.listar", "compra.ler", "compra.andar", "compra.anotar", "compra.mudar_a_forma", "compra.seguir_a_sugestao", "compra.justificar", "compra.mudar_o_tipo", "compra.anotar_a_obra", "documento.comecar", "documento.retomar", "documento.partes", "documento.gravar_parte",
              "documento.terminar", "documento.ler", "documento.corrigir_parte", "documento.trocar_dado", "documento.desfazer_troca", "documento.devolver_o_termo", "precos.ler", "precos.anotar", "precos.anexo", "precos.a_preparar", "precos.candidatos", "precos.soltar", "precos.guardar", "precos.pedir_de_novo", "precos.justificar_todas",
              "consultadas.pesquisa", "consultadas.um_item", "consultadas.anotar", "documento.escrever_parte_de_novo")   # a página da compra (migração 0057)
OPERACOES += ("acesso.nomes_que_ficaram", "acesso.decidir_o_que_ficou")   # o nome de conta apagada que continua nos textos: a pessoa vê os trechos e decide
OPERACOES += ("acesso.apagar_conta",)   # a conta sai de verdade, e o histórico das compras fica (migração 0060)
OPERACOES += ("senha.pedir", "senha.trocar")   # quem esqueceu a senha: o pedido do código e a troca (contato/senha_esquecida.py, migração 0068)
OPERACOES += ("acesso.trocar_a_propria_senha",)   # usuario_id, atual e nova: a pessoa troca a senha dela, e as sessões abertas antes acabam
OPERACOES += ("teste.estado", "teste.marcar", "teste.apagar", "teste.do_dia", "teste.avisado")   # a saída das contas do teste (contato/dados_do_teste.py)
OPERACOES += ("acesso.sessao",)      # a sessão ainda vale: a página que saiu da cópia guardada do acesso pergunta antes de responder
OPERACOES += ("registro_de_acesso.gravar", "registro_de_acesso.ler")   # quem entrou e o que fez (contato/registro_de_acesso.py, migração 0060)
OPERACOES += ("compra.arquivo", "compra.deixar_pronta", "documento.montar", "compra.trocar_item", "compra.cancelar", "compra.texto_certo")   # as liberações, o Pronto para publicar e a requisição (migração 0063)
OPERACOES += ("documento.ler_ficha", "documento.guardar_ficha")   # a ficha da compra, que os quatro documentos leem (migração 0059)
OPERACOES += ("documento.pegar_a_vez", "documento.soltar_a_vez", "documento.parados")   # um redator por documento de cada vez (migração 0059), e os que ficaram sem ninguém escrevendo
OPERACOES += ("prova.isolamento_pelo_plano",)   # a prova desfeita do item 0.4 (contato/isolamento_pelo_plano.py)
TOQUE = {"op": "toque"}
TAMANHO_MAXIMO_DA_PROVA = 200
LIMITE_PADRAO_DA_PROVA = 5
LIMITE_MAXIMO_DA_PROVA = 20
PRAZO_DOS_CANDIDATOS_S = 2.0          # a tela espera 4,5 s pelo item, com o modelo dentro. No ar, antes do prazo, esta leitura já levou 5,66 s
PARA_FECHAR_OS_CANDIDATOS_S = 0.5     # do prazo, o que fica para a descrição e as contagens do que a busca já achou

# nome da rotina: função que recebe a conexão e devolve um dicionário. Uma PR por rotina acrescenta a dela aqui.
ROTINAS: dict[str, Callable[[db.Conexao], dict]] = {}

_guardada: ConexaoDaFuncao | None = None
_compras = ComprasNaMemoria()          # as compras da base de leitura, que esta cópia da função guarda entre um pedido e outro


def catalogo(con: db.Conexao) -> dict:
    migracoes = db.listar_migracoes(PASTA)
    endereco = con.execute("SELECT inet_client_addr() AS cliente").fetchone()["cliente"]
    return {
        "tabelas": db.tabelas(con),
        "visoes": db.visoes(con),
        "migracoes_do_pacote": len(migracoes),
        "versao_esquema": db.versao_atual(con),
        "endereco_cliente": None if endereco is None else str(endereco),
    }


def _sem_argumentos(op: str, argumentos: dict) -> None:
    if argumentos:
        raise EventoInvalido(f"a operacao {op} nao aceita {sorted(argumentos)}")


def prova_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"texto"}:
        raise EventoInvalido("prova.gravar pede so o campo texto")
    texto = argumentos["texto"]
    if not isinstance(texto, str) or not 1 <= len(texto) <= TAMANHO_MAXIMO_DA_PROVA:
        raise EventoInvalido(f"texto tem de ser um texto de 1 a {TAMANHO_MAXIMO_DA_PROVA} caracteres")
    gravado_em = db.agora_iso()
    with db.escrever(con):
        linha = con.execute(
            "INSERT INTO registro_de_prova_da_ligacao (texto, gravado_em) VALUES (%s, %s) RETURNING id",
            (texto, gravado_em),
        ).fetchone()
    return {"id": int(linha["id"]), "gravado_em": gravado_em}


def prova_ler(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) - {"limite"}:
        raise EventoInvalido("prova.ler aceita so o campo limite")
    limite = argumentos.get("limite", LIMITE_PADRAO_DA_PROVA)
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAXIMO_DA_PROVA:
        raise EventoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO_DA_PROVA}")
    linhas = con.execute(
        "SELECT id, texto, gravado_em FROM registro_de_prova_da_ligacao ORDER BY id DESC LIMIT %s", (limite,)
    ).fetchall()
    return {"linhas": [{"id": int(l["id"]), "texto": l["texto"], "gravado_em": l["gravado_em"]} for l in linhas]}


def contratos_do_cliente_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"contratos", "ligacoes"}:
        raise EventoInvalido("contratos_do_cliente.gravar recebe so contratos e ligacoes")
    contratos, ligacoes = argumentos["contratos"], argumentos["ligacoes"]
    if not isinstance(contratos, list) or not isinstance(ligacoes, list):
        raise EventoInvalido("contratos e ligacoes tem de ser listas")
    for contrato in contratos:
        if not isinstance(contrato, dict) or not all(isinstance(contrato.get(c), str) and contrato[c] for c in ("fonte", "chave_origem")):
            raise EventoInvalido("todo contrato tem de trazer fonte e chave_origem")
    for ligacao in ligacoes:
        if not isinstance(ligacao, dict) or not all(isinstance(ligacao.get(c), str) and ligacao[c] for c in compras_contratos.CAMPOS_DA_LIGACAO[:4]):
            raise EventoInvalido("toda ligacao tem de trazer fonte, chave_origem, outra_fonte e chave_origem_na_outra_fonte")
    return compras_contratos.gravar_lidos(con, contratos, ligacoes)


def compras_do_cliente_gravar(con: db.Conexao, argumentos: dict) -> dict:
    """A cópia noturna das compras (item 0.1.14): as compras da lista da captação cujo órgão está incluído, e as de órgão fora dela."""
    if set(argumentos) != {"compras", "de_fora", "ciclo"}:
        raise EventoInvalido("compras_do_cliente.gravar recebe so compras, de_fora e ciclo")
    ciclo = _dia(argumentos, "ciclo").isoformat()
    compras, de_fora = argumentos["compras"], argumentos["de_fora"]
    if not isinstance(compras, list) or not all(
            isinstance(l, dict) and set(banco_do_piloto.COLUNAS_COMPRA) <= set(l) and isinstance(l["chave_origem"], str) and l["chave_origem"]
            for l in compras):
        raise EventoInvalido("compras tem de ser uma lista de compras com " + ", ".join(banco_do_piloto.COLUNAS_COMPRA))
    if not isinstance(de_fora, list) or not all(
            isinstance(c, dict) and set(c) == set(orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA) and isinstance(c["chave_origem"], str)
            and isinstance(c["cnpj_orgao"], str) and re.fullmatch(r"[0-9]{14}", c["cnpj_orgao"]) for c in de_fora):
        raise EventoInvalido("de_fora tem de ser uma lista de compras com " + ", ".join(orgaos_do_cliente.CAMPOS_DA_COMPRA_DE_FORA))
    # a lista de órgãos é a do próprio banco, e não a que veio no pedido: compra de órgão que não está incluído não entra
    incluidos = set(orgaos_do_cliente.listar(con)["cnpjs"])
    if not all(l.get("cnpj_orgao") in incluidos for l in compras):
        raise EventoInvalido("toda compra tem de ser de um orgao incluido em orgao_do_cliente")
    return banco_do_piloto.gravar_compras_da_lista(con, compras, de_fora=de_fora, ciclo=ciclo)


LIMITE_DE_LINHAS_DE_NORMAS = 200


def normas_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"linhas"}:
        raise EventoInvalido("normas.gravar recebe so o campo linhas")
    linhas = argumentos["linhas"]
    if not isinstance(linhas, list) or not 1 <= len(linhas) <= LIMITE_DE_LINHAS_DE_NORMAS:
        raise EventoInvalido(f"linhas tem de ser uma lista de 1 a {LIMITE_DE_LINHAS_DE_NORMAS} itens")
    try:
        conferidas = [normas_por_artigo.conferir_linha(x, f"linha {i}") for i, x in enumerate(linhas, 1)]
    except normas_por_artigo.ArquivoInvalido as erro:
        raise EventoInvalido(f"normas.gravar: {erro}") from None
    r = normas_por_artigo.gravar(con, conferidas)
    return {"linhas": r.lidas, "novas": r.novas, "mudadas": r.mudadas, "iguais": r.iguais, "por_situacao": r.por_situacao,
            "normas_do_catalogo": r.normas_do_catalogo}


def leis_operacao(con: db.Conexao, op: str, argumentos: dict) -> dict | list:
    """A lei por parágrafo e inciso (migração 0069, contato/leis_guardadas.py). A rotina da noite grava e pergunta o estado. O redator e a conferência leem."""
    podem = {"leis.gravar": ({"lei", "dispositivos", "dia"}, set()), "leis.estado": (set(), set()), "leis.assunto": ({"usuario_id", "assunto"}, {"onde", "leis", "limite"}),
             "leis.trecho": ({"usuario_id", "lei", "trecho"}, {"artigo", "onde"}), "leis.para_ler": (set(), set()), "leis.artigos": ({"lei", "artigos"}, set()),
             "leis.leitura_gravar": ({"lei", "modelo", "artigos"}, set()), "leis.candidatas": ({"usuario_id", "fatos"}, {"onde"})}
    obrigatorios, opcionais = podem[op]
    if not obrigatorios <= set(argumentos) <= obrigatorios | opcionais:
        raise EventoInvalido(f"{op} recebe {', '.join(sorted(obrigatorios)) or 'nada'}" + (f" e, opcionais, {', '.join(sorted(opcionais))}" if opcionais else ""))
    try:
        if op == "leis.gravar":
            return leis_guardadas.gravar(con, argumentos["lei"], argumentos["dispositivos"], argumentos["dia"])
        if op == "leis.estado":
            return leis_guardadas.estado(con)
        if op == "leis.para_ler":
            return leis_obrigacoes.para_ler(con)
        if op == "leis.artigos":
            return leis_guardadas.artigos_da_lei(con, argumentos["lei"], argumentos["artigos"])
        if op == "leis.leitura_gravar":
            return leis_obrigacoes.gravar_leitura(con, argumentos["lei"], argumentos["modelo"], argumentos["artigos"])
        if acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) is None:
            raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
        resto = {c: v for c, v in argumentos.items() if c != "usuario_id"}
        with leitura_do_piloto.transacao_so_leitura(con):
            if op == "leis.candidatas":
                return leis_obrigacoes.candidatas(con, resto["fatos"], onde=resto.get("onde", ()))
            return leis_guardadas.abrir_assunto(con, **resto) if op == "leis.assunto" else leis_guardadas.conferir_trecho(con, **resto)
    except (leis_guardadas.PedidoInvalido, leis_guardadas.LeiForaDoSistema, leis_guardadas.LeituraPelaMetade) as erro:
        raise EventoInvalido(f"{op}: {erro}") from None


def normas_estado(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"usuario_id"}:
        raise EventoInvalido("normas.estado recebe só usuario_id")
    if acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    with leitura_do_piloto.transacao_so_leitura(con):
        return normas_por_artigo.estado_do_catalogo(con)


def normas_buscar(con: db.Conexao, argumentos: dict) -> dict:
    extras = set(argumentos) - {"usuario_id", "norma", "artigo", "palavras", "incluir_antigas", "limite"}
    if extras or "usuario_id" not in argumentos:
        raise EventoInvalido("normas.buscar recebe usuario_id e, opcionais, norma, artigo, palavras, incluir_antigas e limite")
    if acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    for campo in ("norma", "artigo", "palavras"):
        if campo in argumentos and not isinstance(argumentos[campo], str):
            raise EventoInvalido(f"{campo} tem de ser um texto")
    antigas = argumentos.get("incluir_antigas", False)
    if not isinstance(antigas, bool):
        raise EventoInvalido("incluir_antigas tem de ser verdadeiro ou falso")
    try:
        achados = normas_por_artigo.buscar(
            con, norma=argumentos.get("norma"), artigo=argumentos.get("artigo"), palavras=argumentos.get("palavras"),
            incluir_antigas=antigas, limite=argumentos.get("limite", normas_por_artigo.LIMITE_PADRAO))
    except normas_por_artigo.BuscaInvalida as erro:
        raise EventoInvalido(str(erro)) from None
    saida: dict = {"artigos": achados}
    if antigas:
        saida["anteriores"] = normas_por_artigo.anteriores_de(con, achados)
    if argumentos.get("norma") and not achados:
        esfera, tipo, numero, ano = normas_por_artigo.ler_norma_com_esfera(argumentos["norma"])
        citadas = normas_por_artigo.citadas_nao_guardadas(con, esfera=esfera, tipo=tipo, numero=numero, ano=ano)
        if citadas:
            saida["citada_nao_guardada"] = citadas
    return saida


def normas_releitura(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"dia", "relidas", "citadas"}:
        raise EventoInvalido("normas.releitura recebe so dia, relidas e citadas")
    try:
        return normas_por_artigo.gravar_releitura(con, argumentos["dia"], argumentos["relidas"], argumentos["citadas"])
    except normas_por_artigo.BuscaInvalida as erro:
        raise EventoInvalido(f"normas.releitura: {erro}") from None


def prova_versoes_das_normas(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"usuario_id", "norma", "artigo"}:
        raise EventoInvalido("prova.versoes_das_normas recebe so usuario_id, norma e artigo")
    if acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    for campo in ("norma", "artigo"):
        if not isinstance(argumentos[campo], str):
            raise EventoInvalido(f"{campo} tem de ser um texto")
    try:
        return normas_por_artigo.prova_de_versao(con, norma=argumentos["norma"], artigo=argumentos["artigo"])
    except normas_por_artigo.BuscaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


LIMITE_DE_LINHAS_DE_DECISOES = 200


def decisoes_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"linhas"}:
        raise EventoInvalido("decisoes.gravar recebe so o campo linhas")
    linhas = argumentos["linhas"]
    if not isinstance(linhas, list) or not 1 <= len(linhas) <= LIMITE_DE_LINHAS_DE_DECISOES:
        raise EventoInvalido(f"linhas tem de ser uma lista de 1 a {LIMITE_DE_LINHAS_DE_DECISOES} itens")
    try:
        conferidas = [decisoes_no_banco.conferir_linha(x, f"linha {i}") for i, x in enumerate(linhas, 1)]
    except decisoes_no_banco.ArquivoInvalido as erro:
        raise EventoInvalido(f"decisoes.gravar: {erro}") from None
    r = decisoes_no_banco.gravar(con, conferidas)
    return {"linhas": r.lidas, "novas": r.novas, "mudadas": r.mudadas, "iguais": r.iguais, "por_grupo": r.por_grupo}


def decisoes_buscar(con: db.Conexao, argumentos: dict) -> dict:
    extras = set(argumentos) - {"usuario_id", "causa", "tribunal", "municipio", "documento", "artigo", "so_contagem", "so_rotuladas_por_modelo", "palavras", "limite"}
    if extras or "usuario_id" not in argumentos:
        raise EventoInvalido("decisoes.buscar recebe usuario_id e, opcionais, causa, tribunal, municipio, documento, artigo, so_contagem, so_rotuladas_por_modelo, palavras e limite")
    if acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    for campo in ("causa", "tribunal", "municipio", "documento", "artigo", "palavras"):
        if campo in argumentos and not isinstance(argumentos[campo], str):
            raise EventoInvalido(f"{campo} tem de ser um texto")
    so_contagem = argumentos.get("so_contagem", False)
    so_lidas = argumentos.get("so_rotuladas_por_modelo", False)
    if not isinstance(so_contagem, bool) or not isinstance(so_lidas, bool):
        raise EventoInvalido("so_contagem e so_rotuladas_por_modelo têm de ser verdadeiro ou falso")
    try:
        achadas = decisoes_no_banco.buscar(
            con, causa=argumentos.get("causa"), tribunal=argumentos.get("tribunal"), municipio=argumentos.get("municipio"),
            documento=argumentos.get("documento"), artigo=argumentos.get("artigo"), so_contagem=so_contagem, so_rotuladas_por_modelo=so_lidas,
            palavras=argumentos.get("palavras"), limite=argumentos.get("limite", decisoes_no_banco.LIMITE_PADRAO))
    except decisoes_no_banco.BuscaInvalida as erro:
        raise EventoInvalido(str(erro)) from None
    return {"decisoes": achadas}


def decisoes_estado(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"usuario_id"}:
        raise EventoInvalido("decisoes.estado recebe só usuario_id")
    if acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    return decisoes_no_banco.estado(con)


def _texto(argumentos: dict, campo: str) -> str:
    valor = argumentos.get(campo)
    if not isinstance(valor, str) or not valor:
        raise EventoInvalido(f"{campo} tem de ser um texto")
    return valor


def _inteiro(argumentos: dict, campo: str, minimo: int = 0) -> int:
    valor = argumentos.get(campo)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < minimo:
        raise EventoInvalido(f"{campo} tem de ser um inteiro a partir de {minimo}")
    return valor


def _dia(argumentos: dict, campo: str) -> dt.date:
    try:
        return dt.date.fromisoformat(_texto(argumentos, campo))
    except ValueError:
        raise EventoInvalido(f"{campo} tem de ser uma data AAAA-MM-DD") from None


def plano_anual_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"plano"}:
        raise EventoInvalido("plano_anual.gravar recebe so o campo plano")
    try:
        plano = banco_do_piloto.plano_de_dicionario(argumentos["plano"])
    except ValueError as erro:
        raise EventoInvalido(str(erro)) from None
    r = banco_do_piloto.gravar_plano(con, plano)
    return {"id_pca": r.id_pca, "ano": r.ano, "itens_lidos": r.itens_lidos, "valor_total": r.valor_total,
            "novos": r.novos, "alterados": r.alterados, "retirados": r.retirados, "completados": r.completados, "sem_mudanca": r.sem_mudanca}


def plano_anual_conferidos(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"ano"}:
        raise EventoInvalido("plano_anual.conferidos recebe so o campo ano")
    return {"conferidos": banco_do_piloto.plano_conferido_por_orgao(con, _inteiro(argumentos, "ano", 2000))}


def secretaria_do_plano_gravar(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"prefeitura", "id_pca", "linhas"}:
        raise EventoInvalido("secretaria_do_plano.gravar recebe so prefeitura, id_pca e linhas")
    try:
        return secretaria_do_plano.gravar(con, prefeitura=_texto(argumentos, "prefeitura"), id_pca=_texto(argumentos, "id_pca"),
                                          linhas=secretaria_do_plano.linhas_de_dicionarios(argumentos["linhas"]))
    except secretaria_do_plano.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def secretaria_do_plano_do_portal(con: db.Conexao, argumentos: dict) -> dict:
    if set(argumentos) != {"prefeitura", "id_pca"}:
        raise EventoInvalido("secretaria_do_plano.do_portal recebe so prefeitura e id_pca")
    try:
        return secretaria_do_plano.gravar_do_portal(con, prefeitura=_texto(argumentos, "prefeitura"), id_pca=_texto(argumentos, "id_pca"))
    except secretaria_do_plano.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def _limite(argumentos: dict, maximo: int, padrao: int) -> int:
    limite = argumentos.get("limite", padrao)
    if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= maximo:
        raise EventoInvalido(f"limite tem de ser um inteiro de 1 a {maximo}")
    return limite


def documentos_pendentes(con: db.Conexao, argumentos: dict) -> dict:
    if not set(argumentos) <= {"limite", "cnpj", "espera_dias", "com_carga", "sem_termo_lidas_antes_de"}:
        raise EventoInvalido("documentos_da_compra.pendentes recebe so limite, cnpj, espera_dias, com_carga e sem_termo_lidas_antes_de")
    com_carga = argumentos.get("com_carga", True)
    if not isinstance(com_carga, bool):
        raise EventoInvalido("com_carga tem de ser verdadeiro ou falso")
    cnpj = argumentos.get("cnpj")
    if cnpj is not None:
        _texto(argumentos, "cnpj")
    espera = argumentos.get("espera_dias", documentos_da_compra.ESPERA_PADRAO_DA_LISTA_DIAS)
    if isinstance(espera, bool) or not isinstance(espera, int) or not 0 <= espera <= 365:
        raise EventoInvalido("espera_dias tem de ser um inteiro de 0 a 365")
    try:
        return documentos_da_compra.pendentes(con, _limite(argumentos, documentos_da_compra.LIMITE_DE_PENDENTES, 50), cnpj, espera, com_carga,
                                              argumentos.get("sem_termo_lidas_antes_de"))
    except documentos_da_compra.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def documentos_gravar(con: db.Conexao, argumentos: dict) -> dict:
    obrigatorios = {"chave_compra", "atualizada_no_portal_em", "arquivos_na_lista", "completa", "arquivos"}
    if not obrigatorios <= set(argumentos) <= obrigatorios | {"lista_falhou", "na_lista"}:
        raise EventoInvalido("documentos_da_compra.gravar recebe so chave_compra, atualizada_no_portal_em, arquivos_na_lista, completa, arquivos, na_lista e, se a lista falhou, lista_falhou")
    if not isinstance(argumentos["completa"], bool):
        raise EventoInvalido("completa tem de ser verdadeiro ou falso")
    try:
        return documentos_da_compra.gravar(con, chave_compra=argumentos["chave_compra"], atualizada_no_portal_em=argumentos["atualizada_no_portal_em"],
                                           arquivos_na_lista=argumentos["arquivos_na_lista"], completa=argumentos["completa"],
                                           arquivos=argumentos["arquivos"], lista_falhou=argumentos.get("lista_falhou"),
                                           na_lista=argumentos.get("na_lista"))
    except documentos_da_compra.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def intencoes_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """A cópia das intenções de registro de preços (contato/copia_das_intencoes.py lê o governo, e contato/intencoes_de_registro.py grava)."""
    campos = {"intencoes.estado": set(), "intencoes.conferir": {"lista", "fora_do_formato", "hoje"}, "intencoes.gravar": {"unidade", "ano", "sequencial", "itens", "hoje"}}[op]
    if set(argumentos) != campos:
        raise EventoInvalido(f"{op} recebe so {', '.join(sorted(campos)) or 'o nome da operacao'}")
    try:
        return getattr(intencoes_de_registro, op.partition(".")[2])(con, **argumentos)
    except intencoes_de_registro.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def recusas_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """A marca do item que o portal recusou, nas filas dos leitores (contato/recusas_no_banco.py)."""
    campos = {"recusas_do_portal.ler": {"fila"}, "recusas_do_portal.guardar": {"fila", "item", "marca"}, "recusas_do_portal.lista": set()}[op]
    if set(argumentos) != campos:
        raise EventoInvalido(f"{op} recebe so {', '.join(sorted(campos)) or 'o nome da operacao'}")
    try:
        if op == "recusas_do_portal.guardar":
            return recusas_no_banco.guardar(con, **argumentos)
        with leitura_do_piloto.transacao_so_leitura(con):
            return recusas_no_banco.lista(con) if op == "recusas_do_portal.lista" else recusas_no_banco.ler(con, argumentos["fila"])
    except recusas_no_banco.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def documentos_gravar_texto(con: db.Conexao, argumentos: dict) -> dict:
    obrigatorios = {"chave_compra", "sequencial_documento", "texto"}
    if not obrigatorios <= set(argumentos) <= obrigatorios | {"metodo", "cortado_na_leitura", "paginas_sem_texto", "conferencia_dos_numeros"}:
        raise EventoInvalido("documentos_da_compra.gravar_texto recebe so chave_compra, sequencial_documento, texto e, se quiser, metodo, "
                             "cortado_na_leitura, paginas_sem_texto e conferencia_dos_numeros")
    try:
        return documentos_da_compra.gravar_texto(con, chave_compra=argumentos["chave_compra"],
                                                 sequencial_documento=argumentos["sequencial_documento"], texto=argumentos["texto"],
                                                 metodo=argumentos.get("metodo"),
                                                 cortado_na_leitura=argumentos.get("cortado_na_leitura", False),
                                                 paginas_sem_texto=argumentos.get("paginas_sem_texto"),
                                                 conferencia_dos_numeros=argumentos.get("conferencia_dos_numeros"))
    except documentos_da_compra.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


CAMPOS_DA_CONCLUSAO = {"chave_compra", "sequencial_documento", "situacao", "resultado", "metodo", "legibilidade", "paginas",
                       "paginas_com_ocr", "segundos", "conta"}


def leitura_de_imagem_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """A fila da leitura de imagem (contato/fila_da_leitura_de_imagem.py) e a medida dos textos antigos."""
    try:
        if op == "documentos_da_compra.medir_textos":
            if not set(argumentos) <= {"limite"}:
                raise EventoInvalido("documentos_da_compra.medir_textos recebe so o campo limite, opcional")
            return documentos_da_compra.medir_textos(con, _limite(argumentos, documentos_da_compra.MAXIMO_DA_MEDIDA,
                                                                  documentos_da_compra.LIMITE_DA_MEDIDA))
        if op == "documentos_da_compra.gravar_medidas":
            if set(argumentos) != {"medidas"}:
                raise EventoInvalido("documentos_da_compra.gravar_medidas recebe so o campo medidas")
            return documentos_da_compra.gravar_medidas(con, medidas=argumentos["medidas"])
        if op == "leitura_de_imagem.pendentes":
            if not set(argumentos) <= {"limite"}:
                raise EventoInvalido("leitura_de_imagem.pendentes recebe so o campo limite, opcional")
            return fila_da_leitura_de_imagem.pendentes(con, _limite(argumentos, fila_da_leitura_de_imagem.LIMITE_MAXIMO,
                                                                    fila_da_leitura_de_imagem.LIMITE_PADRAO))
        if op == "leitura_de_imagem.concluir":
            if not {"chave_compra", "sequencial_documento", "situacao"} <= set(argumentos) <= CAMPOS_DA_CONCLUSAO:
                raise EventoInvalido("leitura_de_imagem.concluir recebe chave_compra, sequencial_documento e situacao e, se quiser, "
                                     + ", ".join(sorted(CAMPOS_DA_CONCLUSAO - {"chave_compra", "sequencial_documento", "situacao"})))
            return fila_da_leitura_de_imagem.concluir(con, **argumentos)
        if op == "leitura_de_imagem.numeros_pendentes":
            _sem_argumentos(op, argumentos)
            return numeros_em_duvida.pendentes(con)
        if op in ("leitura_de_imagem.paginas_pendentes", "leitura_de_imagem.completar_numeros"):
            campos = {"chave_compra", "sequencial_documento"}
            if op == "leitura_de_imagem.completar_numeros":
                campos |= {"md5_do_texto", "paginas_conferidas", "paginas_sem_conferencia", "paginas_que_falharam", "numeros"}
            if set(argumentos) != campos:
                raise EventoInvalido(f"{op} recebe " + ", ".join(sorted(campos)))
            faz = numeros_em_duvida.completar if op == "leitura_de_imagem.completar_numeros" else numeros_em_duvida.paginas_pendentes
            return faz(con, **argumentos)
        if op == "leitura_de_imagem.saidas":
            if not set(argumentos) <= {"desde", "limite"}:
                raise EventoInvalido("leitura_de_imagem.saidas recebe so desde e limite, os dois opcionais")
            limite = _limite(argumentos, fila_da_leitura_de_imagem.LIMITE_DAS_SAIDAS_MAXIMO, fila_da_leitura_de_imagem.LIMITE_DAS_SAIDAS_PADRAO)
            with leitura_do_piloto.transacao_so_leitura(con):
                return fila_da_leitura_de_imagem.saidas(con, argumentos.get("desde"), limite)
        _sem_argumentos(op, argumentos)
        return fila_da_leitura_de_imagem.contar(con)
    except (documentos_da_compra.EntradaInvalida, fila_da_leitura_de_imagem.EntradaInvalida, numeros_em_duvida.ForaDoFormato) as erro:
        raise EventoInvalido(str(erro)) from None


def documentos_citacoes(con: db.Conexao, argumentos: dict) -> dict:
    if not set(argumentos) <= {"item", "id_pca", "limite"}:
        raise EventoInvalido("documentos_da_compra.citacoes recebe so item, id_pca e limite")
    item = argumentos.get("item")
    if item is not None:
        _inteiro(argumentos, "item", 1)
    id_pca = argumentos.get("id_pca")
    if id_pca is not None:
        _texto(argumentos, "id_pca")
    return documentos_da_compra.citacoes(con, item=item, id_pca=id_pca, limite=_limite(argumentos, documentos_da_compra.LIMITE_DAS_CITACOES, 20))


def orgaos_do_cliente_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    try:
        if op == "orgaos_do_cliente.listar":
            _sem_argumentos(op, argumentos)
            return orgaos_do_cliente.listar(con)
        if op == "orgaos_do_cliente.classificar":
            if not {"ciclo"} <= set(argumentos) <= {"ciclo", "cidade"}:
                raise EventoInvalido("orgaos_do_cliente.classificar recebe ciclo e, se quiser, cidade")
            cidade = _texto(argumentos, "cidade") if "cidade" in argumentos else None
            return orgaos_do_cliente.classificar(con, _dia(argumentos, "ciclo").isoformat(), cidade=cidade)
        if op == "orgaos_do_cliente.duvidas":
            if not set(argumentos) <= {"limite"}:
                raise EventoInvalido("orgaos_do_cliente.duvidas recebe so o campo limite, opcional")
            limite = _inteiro(argumentos, "limite", 1) if "limite" in argumentos else orgaos_do_cliente.LIMITE_DA_LISTA_DE_DUVIDAS
            return orgaos_do_cliente.duvidas(con, min(limite, orgaos_do_cliente.LIMITE_DA_LISTA_DE_DUVIDAS))
        if op == "orgaos_do_cliente.pendentes_de_confirmacao":
            _sem_argumentos(op, argumentos)
            with leitura_do_piloto.transacao_so_leitura(con):
                return orgaos_do_cliente.pendentes_de_confirmacao(con)
        if set(argumentos) - {"cnpj", "situacao", "motivo", "dia", "nome", "prova"} or not {"cnpj", "situacao", "motivo", "dia"} <= set(argumentos):
            raise EventoInvalido("orgaos_do_cliente.decidir recebe cnpj, situacao, motivo e dia, e nome se quiser")
        return orgaos_do_cliente.decidir(con, _texto(argumentos, "cnpj"), _texto(argumentos, "situacao"), _texto(argumentos, "motivo"),
                                         _dia(argumentos, "dia").isoformat(), argumentos.get("nome"), argumentos.get("prova"))
    except orgaos_do_cliente.OrgaoInvalido as erro:
        raise EventoInvalido(str(erro)) from None


def pagamentos_do_municipio_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """18/12/2026, migração 0012: os pagamentos da prefeitura por credor (contato/pagamentos_do_municipio.py)."""
    try:
        if op == "pagamentos_do_municipio.sem_cnpj":
            if not set(argumentos) <= {"limite"}:
                raise EventoInvalido("pagamentos_do_municipio.sem_cnpj recebe so o campo limite, opcional")
            limite = _inteiro(argumentos, "limite", 1) if "limite" in argumentos else pagamentos_do_municipio.LIMITE_DE_CREDORES_SEM_CNPJ
            return {"credores": pagamentos_do_municipio.credores_sem_cnpj(con, min(limite, pagamentos_do_municipio.LIMITE_DE_CREDORES_SEM_CNPJ))}
        if op == "pagamentos_do_municipio.ligar":
            if set(argumentos) != {"dia"}:
                raise EventoInvalido("pagamentos_do_municipio.ligar recebe so o campo dia")
            return pagamentos_do_municipio.ligar(con, _dia(argumentos, "dia").isoformat(), pagamentos_do_municipio.PORTAL + pagamentos_do_municipio.RELATORIO)
        if set(argumentos) != {"ano", "mes", "hoje", "credores", "linhas_lidas"}:
            raise EventoInvalido("pagamentos_do_municipio.gravar recebe ano, mes, hoje, credores e linhas_lidas")
        ano, mes = _inteiro(argumentos, "ano", 2000), _inteiro(argumentos, "mes", 1)
        credores = argumentos["credores"]
        campos = {"ano", "mes", "credor", "pagamentos", "centavos", "naps"}
        if mes > 12 or not isinstance(credores, list) or not all(
                isinstance(c, dict) and set(c) == campos and isinstance(c["credor"], str) and c["credor"].strip()
                and isinstance(c["pagamentos"], int) and isinstance(c["centavos"], int) and isinstance(c["naps"], str) for c in credores):
            raise EventoInvalido("credores tem de ser uma lista de " + ", ".join(sorted(campos)) + " e mes de 1 a 12")
        return pagamentos_do_municipio.gravar(con, ano, mes, _dia(argumentos, "hoje").isoformat(), credores,
                                              _inteiro(argumentos, "linhas_lidas", 0),
                                              pagamentos_do_municipio.PORTAL + pagamentos_do_municipio.RELATORIO)
    except pagamentos_do_municipio.PagamentosInvalidos as erro:
        raise EventoInvalido(str(erro)) from None


CAMPOS_DO_PROCESSO = {  # os campos de texto de cada operação, além de usuario_id e (fora abrir) processo_id
    "processo.abrir": ("sistema", "secretaria", "referencia", "titulo"), "processo.avancar": ("para_etapa",),
    "processo.devolver": ("para_etapa", "motivo"), "processo.assinar": (), "processo.ligar_compra": ("chave_compra",), "processo.ler": ()}


def processo_executar(con: db.Conexao, op: str, argumentos: dict) -> dict | None:
    numeros = ("usuario_id",) if op == "processo.abrir" else ("usuario_id", "processo_id")
    esperados = (*numeros, *CAMPOS_DO_PROCESSO[op])
    if set(argumentos) != set(esperados):
        raise EventoInvalido(f"{op} recebe so {', '.join(esperados)}")
    quem_e_qual = [_inteiro(argumentos, campo, 1) for campo in numeros]
    textos = {campo: _texto(argumentos, campo) for campo in CAMPOS_DO_PROCESSO[op]}
    funcao = getattr(processo_da_compra, op.removeprefix("processo."))
    try:
        return funcao(con, *quem_e_qual, **textos)
    except processo_da_compra.ProcessoInvalido as erro:
        raise EventoInvalido(str(erro)) from None


def partes_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    try:
        if op == "partes_do_documento_da_compra.gravar":
            if set(argumentos) != {"chave_compra", "documentos"}:
                raise EventoInvalido("partes_do_documento_da_compra.gravar recebe so chave_compra e documentos")
            return partes_no_banco.gravar(con, chave_compra=argumentos["chave_compra"], documentos=argumentos["documentos"])
        if op == "partes_do_documento_da_compra.refazer":
            _sem_argumentos(op, argumentos)
            return partes_no_banco.refazer(con)
        if not {"usuario_id", "chave_compra"} <= set(argumentos) or set(argumentos) - {"usuario_id", "chave_compra", "tipo", "sequencial_documento", "com_texto"}:
            raise EventoInvalido("partes_do_documento_da_compra.buscar recebe usuario_id, chave_compra e, se quiser, tipo, sequencial_documento e com_texto")
        if not isinstance(argumentos.get("com_texto", True), bool):
            raise EventoInvalido("com_texto tem de ser verdadeiro ou falso")
        return partes_no_banco.buscar(con, _inteiro(argumentos, "usuario_id", 1), chave_compra=argumentos["chave_compra"], tipo=argumentos.get("tipo"),
                                      sequencial_documento=argumentos.get("sequencial_documento"), com_texto=argumentos.get("com_texto", True))
    except partes_no_banco.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


CAMPOS_DE_COMPRAS_PARA_ESCOLHER = {   # operação: (campos obrigatórios, campos opcionais)
    "compras_para_escolher.pedido": ({"usuario_id", "processo_id"}, {"tipo", "forma"}),
    "compras_para_escolher.preparar": ({"usuario_id", "objeto"}, set()),
    "compras_para_escolher.candidatas": ({"usuario_id", "tipo", "objeto"}, {"vetor_do_pedido", "secretaria", "forma", "preparo", "com_o_cartao", "pergunta"}),
    "compras_para_escolher.cartoes": ({"usuario_id", "tipo", "candidatas"}, {"secretaria"}),
    "compras_para_escolher.escolher": ({"usuario_id", "processo_id", "tipo", "origem", "mostradas", "texto_buscado"},
                                       {"chave_compra", "linhas", "objeto", "orgao", "sugerida", "so_o_documento"}),
    "compras_para_escolher.modelo": ({"usuario_id", "processo_id", "tipo"}, {"com_texto", "forma"}),
    "compras_para_escolher.mostradas": ({"usuario_id", "processo_id", "tipo"}, {"secretaria", "forma"}),
}


CAMPOS_DA_COMPRA = {   # operação: (campos obrigatórios, campos opcionais). A regra de cada uma está em compra_em_andamento.py e em documentos_do_processo.py
    "compra.listar": ({"usuario_id"}, {"pagina", "por", "filtro", "alto"}), "compra.ler": ({"usuario_id", "processo_id"}, set()),
    "compra.andar": ({"usuario_id", "processo_id", "etapa", "acao", "por"}, {"motivo", "liberacao", "visto"}), "compra.anotar": ({"usuario_id", "processo_id", "etapa", "campos"}, {"sobre"}),
    "compra.mudar_a_forma": ({"usuario_id", "processo_id", "forma"}, {"motivo", "visto"}), "compra.seguir_a_sugestao": ({"usuario_id", "processo_id"}, set()), "compra.justificar": ({"usuario_id", "processo_id", "porque"}, set()),   # contato/forma_da_compra.py e contato/estudo_dispensado.py
    "compra.mudar_o_tipo": ({"usuario_id", "processo_id", "tipo"}, {"ciente"}), "compra.anotar_a_obra": ({"usuario_id", "processo_id", "campos"}, {"sobre"}),   # contato/obra.py
    "documento.comecar": ({"usuario_id", "processo_id", "tipo"}, {"de_novo", "sobre"}), "documento.retomar": ({"usuario_id", "processo_id", "tipo"}, set()),
    "documento.partes": ({"usuario_id", "documento_id", "redator", "partes"}, set()),
    "documento.gravar_parte": ({"usuario_id", "documento_id", "ordem", "estado"}, {"texto", "quadros", "avisos", "exigencias", "vez"}),
    "documento.pegar_a_vez": ({"usuario_id", "documento_id", "quem"}, {"segundos"}), "documento.soltar_a_vez": ({"usuario_id", "documento_id", "quem"}, {"so_se_acabou"}),   # migração 0059
    "documento.ler_ficha": ({"usuario_id", "processo_id"}, set()), "documento.guardar_ficha": ({"usuario_id", "documento_id", "ficha"}, {"vez"}),
    "documento.parados": (set(), set()), "documento.terminar": ({"usuario_id", "documento_id"}, set()), "documento.ler": ({"usuario_id", "processo_id", "tipo"}, {"depois_de"}),
    "complemento.ler": ({"usuario_id", "processo_id"}, {"demanda"}), "complemento.o_modelo_disse": ({"usuario_id", "processo_id", "respostas"}, {"falha"}),
    "complemento.confirmar": ({"usuario_id", "processo_id", "motivo", "entrega", "variacoes", "plano", "dotacao"}, {"precos", "visto", "seguir", "quem_pede"}), "complemento.trocar_verba": ({"usuario_id", "processo_id", "dotacao"}, {"visto"}),
    "complemento.trocar_endereco": ({"usuario_id", "processo_id", "endereco", "motivo"}, {"visto", "entrega", "plano", "seguir", "quem_pede"}),   # até a compra ficar pronta para publicar (contato/endereco_e_motivo.py)
    "complemento.medidas": ({"usuario_id", "processo_id"}, set()), "complemento.responder_medidas": ({"usuario_id", "processo_id", "precos"}, set()), "complemento.preparar": ({"limite"}, set()),
    "complemento.rascunho": ({"usuario_id", "processo_id", "campos", "chegou"}, {"tela"}),   # o que a pessoa escreveu e ainda não confirmou (migração 0072)
    "documento.corrigir_parte": ({"usuario_id", "processo_id", "tipo", "ordem", "texto", "sobre"}, set()),
    "documento.escrever_parte_de_novo": ({"usuario_id", "processo_id", "tipo", "ordem", "sobre"}, set()),
    "documento.trocar_dado": ({"usuario_id", "processo_id", "tipo", "visto", "escolhidas"}, set()),
    "documento.desfazer_troca": ({"usuario_id", "processo_id", "tipo", "troca"}, set()),
    "documento.devolver_o_termo": ({"usuario_id", "processo_id"}, set()),
    "precos.ler": ({"usuario_id", "processo_id"}, set()),   # a pesquisa de preços (contato/pesquisa_de_precos.py): ler pesquisa sozinho o item que falta
    "precos.anotar": ({"usuario_id", "processo_id", "item_id", "acao"}, {"preco_id", "texto", "empresa", "valor", "dia", "anexo", "devolve"}),
    "precos.justificar_todas": ({"usuario_id", "processo_id"}, set()),
    "precos.anexo": ({"usuario_id", "processo_id", "acao_id"}, set()),
    "precos.a_preparar": ({"usuario_id", "processo_id"}, {"quem"}),   # as três do preparo (contato/preparo_dos_precos.py): o que falta conferir, as compras achadas e o resultado
    "precos.candidatos": ({"usuario_id", "processo_id", "item_id"}, {"nomes", "tipo"}),
    "precos.soltar": ({"quem", "chaves"}, set()),   # a página que terminou, ou falhou, deixa a outra perguntar ao modelo
    "precos.guardar": ({"usuario_id", "processo_id", "item_id"}, {"conferencia", "sem_comparacao", "final", "como_estava", "tipo", "so_as_respostas"}),
    "precos.pedir_de_novo": ({"usuario_id", "processo_id"}, set()),   # a pessoa pediu uma pesquisa nova: só assim o preço conferido muda
    "consultadas.pesquisa": ({"usuario_id", "processo_id"}, {"so_item", "procura"}),   # o precos.ler com as empresas consultadas em cada item (contato/empresas_consultadas.py)
    "consultadas.um_item": ({"usuario_id", "processo_id", "item_id"}, set()),   # o item que a pessoa abriu, sem ler os preços dos outros
    "consultadas.anotar": ({"usuario_id", "processo_id", "item_id", "acao"}, {"empresa", "cnpj", "dia", "consulta_id"}),
    # as liberações que vêm de fora, a requisição montada por regra e o fim da compra (migração 0063)
    "compra.arquivo": ({"usuario_id", "processo_id", "andamento_id"}, set()), "compra.deixar_pronta": ({"usuario_id", "processo_id", "campos"}, {"faltas"}),
    "documento.montar": ({"usuario_id", "documento_id"}, set()),
    "intencoes.responder": ({"usuario_id", "processo_id"}, {"resposta", "qual", "lista_vista"}),   # a secretaria entra com o outro órgão ou não (contato/intencoes_de_registro.py)
    "compra.trocar_item": ({"usuario_id", "processo_id", "itens"}, {"visto"}), "compra.cancelar": ({"usuario_id", "processo_id"}, set()), "compra.texto_certo": ({"usuario_id", "processo_id", "qual", "troca"}, set()),   # migração 0077
}
DE_OUTRO_ARQUIVO = {"compra.arquivo": liberacoes_da_compra, "compra.deixar_pronta": publicacao_da_compra, "documento.montar": requisicao_no_banco, "compra.trocar_item": troca_do_item, "compra.cancelar": troca_do_item, "compra.texto_certo": troca_do_item,
                   "intencoes.responder": intencoes_de_registro, "complemento.trocar_verba": dotacao_da_compra, "complemento.trocar_endereco": endereco_e_motivo}


def compra_executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    """O que a regra da compra recusa volta como {"recusado": a frase}, para a tela dizer à pessoa. Campo faltando ou sobrando é erro de quem chamou."""
    obrigatorios, opcionais = CAMPOS_DA_COMPRA[op]
    if not obrigatorios <= set(argumentos) <= obrigatorios | opcionais:
        raise EventoInvalido(f"{op} recebe {sorted(obrigatorios)}" + (f" e, se quiser, {sorted(opcionais)}" if opcionais else ""))
    de_quem_e_qual = ("usuario_id", "processo_id", "documento_id", "andamento_id")
    numeros = [_inteiro(argumentos, campo, 1) for campo in de_quem_e_qual if campo in obrigatorios]
    resto = {k: v for k, v in argumentos.items() if k not in de_quem_e_qual}
    for campo in ("ordem", "sobre", "depois_de", "pagina", "limite", "item_id", "acao_id", "consulta_id", "so_item", *(("troca",) if op == "compra.texto_certo" else ()), *(("por", "alto") if op == "compra.listar" else ()), *(("visto",) if op == "compra.trocar_item" else ())):      # em compra.andar, `por` é o papel de quem age
        if campo in resto:
            resto[campo] = _inteiro(resto, campo, 0)
    if "filtro" in resto and not (isinstance(resto["filtro"], dict) and set(resto["filtro"]) <= set(compra_em_andamento.FILTROS_DA_LISTA)
                                  and all(isinstance(v, str) for v in resto["filtro"].values())):
        raise EventoInvalido("filtro tem de trazer só textos, em " + ", ".join(compra_em_andamento.FILTROS_DA_LISTA))
    modulo = DE_OUTRO_ARQUIVO.get(op) or {"compra": compra_em_andamento, "complemento": complemento_do_pedido, "precos": pesquisa_de_precos, "consultadas": empresas_consultadas}.get(op.partition(".")[0], documentos_do_processo)
    try:
        if op in envio_unico.GRAVACOES and "processo_id" in argumentos and op != "compra.cancelar":
            troca_do_item.recusar_o_cancelado(con, argumentos["usuario_id"], argumentos["processo_id"])
        return getattr(modulo, op.partition(".")[2])(con, *numeros, **resto)
    except processo_da_compra.ItemPorConferir as erro:      # na troca do item, como em pedido.abrir: a tela mostra essas linhas de novo
        return {"recusado": str(erro), "conferir": erro.linhas}
    except (compra_em_andamento.CompraInvalida, processo_da_compra.ProcessoInvalido, pesquisa_de_precos.PesquisaInvalida) as erro:
        return {"recusado": str(erro)}


def _prefeitura_das_respostas(con: db.Conexao, argumentos: dict) -> int:
    """O número, no banco, da prefeitura dona das respostas guardadas. A tela manda a pessoa, e a prefeitura sai do cadastro dela. O programa do Mac, que não tem pessoa, manda o nome curto."""
    if "prefeitura" in argumentos:
        with con.transaction():      # quem lê é a carga, como em secretaria_do_plano: a regra de acesso por linha só mostra a prefeitura a ela e a quem é de lá
            con.execute("SELECT set_config('app.papel', 'carga', true)")
            linha = con.execute("SELECT id FROM prefeitura WHERE slug = %s", (_texto(argumentos, "prefeitura"),)).fetchone()
        numero = linha["id"] if linha else None
    else:
        quem = acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1))
        numero = quem.prefeitura_id if quem else None
    if numero is None:
        raise EventoInvalido("quem pede a resposta guardada nao esta no cadastro")
    return numero


# operação: (campos obrigatórios, campos opcionais). As três primeiras são de quem é da Bring, e as duas últimas, da rotina diária (contato/lambdas/confere_agendados.py)
CAMPOS_DO_TESTE = {"teste.estado": ({"usuario_id"}, set()), "teste.marcar": ({"usuario_id"}, {"terminou_em", "contratou_em"}), "teste.apagar": ({"usuario_id", "palavra"}, {"vistos", "tirar"}),
                   "teste.do_dia": (set(), set()), "teste.avisado": ({"prefeitura_id", "terminou_em", "codigo", "mensagem"}, set())}


def teste_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """A saída das contas do teste. O que a regra recusa volta como {"recusado": a frase}, para a tela dizer à pessoa."""
    obrigatorios, opcionais = CAMPOS_DO_TESTE[op]
    if not obrigatorios <= set(argumentos) <= obrigatorios | opcionais:
        raise EventoInvalido(f"{op} recebe {sorted(obrigatorios | opcionais)}")
    if op == "teste.do_dia":
        senha_esquecida.limpar(con)
        return {"sairam_do_registro": registro_de_acesso.limpar(con), "sairam_dos_rascunhos": complemento_do_pedido.limpar_rascunhos(con), "avisar": dados_do_teste.a_avisar(con)}
    if op == "teste.avisado":
        if not all(isinstance(argumentos[c], str) and 8 <= len(argumentos[c].strip()) <= 200 for c in ("codigo", "mensagem")):
            raise EventoInvalido("teste.avisado: o codigo do envio e o numero da mensagem sao textos de 8 a 200 letras")
        return dados_do_teste.avisado(con, _inteiro(argumentos, "prefeitura_id", 1), _dia(argumentos, "terminou_em"), codigo=argumentos["codigo"], mensagem=argumentos["mensagem"])
    resto = {k: _dia(argumentos, k) if k.endswith("_em") else v for k, v in argumentos.items() if k != "usuario_id"}
    try:
        return getattr(dados_do_teste, op.partition(".")[2])(con, _inteiro(argumentos, "usuario_id", 1), **resto)
    except dados_do_teste.SaidaRecusada as erro:
        return {"recusado": str(erro)}


CAMPOS_DA_SENHA = {"senha.pedir": {"email", "endereco", "assinatura"}, "senha.trocar": {"email", "assinatura", "nova"}}


def senha_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """Quem esqueceu a senha. Quem chama não está dentro do sistema, e a assinatura do código é a prova de que o e-mail é dela."""
    if set(argumentos) != CAMPOS_DA_SENHA[op] or not re.fullmatch(r"[0-9a-f]{64}", str(argumentos["assinatura"])):
        raise EventoInvalido(f"{op} recebe {sorted(CAMPOS_DA_SENHA[op])}, e a assinatura tem 64 letras e numeros")
    try:
        return getattr(senha_esquecida, op.partition(".")[2])(con, **argumentos)
    except acesso_do_piloto.CadastroInvalido as erro:
        return {"mudou": False, "resultado": "invalido", "motivo": "invalido", "texto": str(erro)}


def registro_de_acesso_ler(con: db.Conexao, argumentos: dict) -> dict:
    """As linhas do registro que quem administra os acessos pode ver. Quem não administra recebe leu=False, e a tela responde como página que não existe."""
    filtros = {"pessoa", "o_que", "de", "ate", "compra", "pagina", "tudo", "meses"}
    if not {"usuario_id"} <= set(argumentos) <= {"usuario_id"} | filtros:
        raise EventoInvalido(f"registro_de_acesso.ler recebe usuario_id e, se quiser, {sorted(filtros)}")
    pedidos = {k: v for k, v in argumentos.items() if k in filtros and v not in (None, "")}
    for campo in ("pessoa", "pagina"):
        if campo in pedidos:
            pedidos[campo] = _inteiro(pedidos, campo, 1)
    for campo in ("de", "ate"):
        if campo in pedidos:
            pedidos[campo] = _dia(pedidos, campo)
    if "compra" in pedidos and (not isinstance(pedidos["compra"], str) or len(pedidos["compra"]) > 80) or not all(isinstance(pedidos.get(c, False), bool) for c in ("tudo", "meses")):
        raise EventoInvalido("registro_de_acesso.ler: a compra e um texto de ate 80 letras, e tudo e meses sao verdadeiro ou falso")
    try:
        return {"leu": True, **registro_de_acesso.ler(con, _inteiro(argumentos, "usuario_id", 1), **pedidos)}
    except acesso_do_piloto.AcessoNegado:
        return {"leu": False, "motivo": "negado"}
    except registro_de_acesso.RegistroInvalido as erro:
        raise EventoInvalido(str(erro)) from None


def compras_para_escolher_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    obrigatorios, opcionais = CAMPOS_DE_COMPRAS_PARA_ESCOLHER[op]
    if not obrigatorios <= set(argumentos) <= obrigatorios | opcionais:
        raise EventoInvalido(f"{op} recebe {sorted(obrigatorios)} e, se quiser, {sorted(opcionais)}")
    resto = {k: v for k, v in argumentos.items() if k not in ("usuario_id", "processo_id")}
    usuario = _inteiro(argumentos, "usuario_id", 1)
    try:
        if op == "compras_para_escolher.preparar":
            return compras_para_escolher.preparar(con, usuario, **resto, guardada=_compras)
        if op == "compras_para_escolher.candidatas":
            return compras_para_escolher.candidatas(con, usuario, **resto, guardada=_compras)
        if op == "compras_para_escolher.cartoes":
            return compras_para_escolher.cartoes(con, usuario, **resto)
        processo = _inteiro(argumentos, "processo_id", 1)
        if op == "compras_para_escolher.pedido":
            return compras_para_escolher.pedido(con, usuario, processo, **resto)
        if op == "compras_para_escolher.modelo":
            return compras_para_escolher.modelo(con, usuario, processo, **resto)
        if op == "compras_para_escolher.mostradas":
            return compras_para_escolher.mostradas(con, usuario, processo, **resto)
        return compras_para_escolher.escolher(con, usuario, processo, **resto)
    except compras_para_escolher.EscolhaFechada as erro:
        return {"recusado": str(erro)}
    except (compras_para_escolher.EntradaInvalida, base_de_leitura.EntradaInvalida) as erro:
        raise EventoInvalido(str(erro)) from None


def base_de_leitura_buscar(con: db.Conexao, argumentos: dict) -> dict:
    aceitos = {"usuario_id", "tipo", "objeto", "limite", "vetor_do_pedido", "candidatas_do_juiz", "escolha_do_juiz"}
    if not {"usuario_id", "tipo", "objeto"} <= set(argumentos) or set(argumentos) - aceitos:
        raise EventoInvalido("base_de_leitura.buscar recebe usuario_id, tipo e objeto e, se quiser, limite, vetor_do_pedido (base64), "
                             "candidatas_do_juiz e escolha_do_juiz")
    try:
        return base_de_leitura.buscar(con, _inteiro(argumentos, "usuario_id", 1), tipo=argumentos["tipo"], objeto=argumentos["objeto"],
                                      limite=argumentos.get("limite", base_de_leitura.LIMITE_PADRAO_DE_TRECHOS),
                                      vetor_do_pedido=argumentos.get("vetor_do_pedido"),
                                      candidatas_do_juiz=argumentos.get("candidatas_do_juiz", False),
                                      escolha_do_juiz=argumentos.get("escolha_do_juiz"), guardada=_compras)
    except base_de_leitura.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def vetor_de_sentido_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """Os vetores de sentido das compras (migração 0038). Esta função fica na rede privada, sem internet, e por isso só lê e grava: quem
    calcula o vetor pelo modelo aberto (Decisão 118) é a cópia noturna, fora da rede privada (contato/vetor_de_sentido.py, preencher)."""
    try:
        if op == "vetor_de_sentido.pendentes":
            if set(argumentos) - {"limite", "depois_de"}:
                raise EventoInvalido("vetor_de_sentido.pendentes recebe, se quiser, limite e depois_de")
            return vetor_de_sentido.pendentes(con, argumentos.get("limite", vetor_de_sentido.COMPRAS_POR_PAGINA), argumentos.get("depois_de"))
        if set(argumentos) != {"modelo", "dimensoes", "vetores"}:
            raise EventoInvalido("vetor_de_sentido.gravar recebe so modelo, dimensoes e vetores")
        return vetor_de_sentido.gravar(con, argumentos["modelo"], argumentos["dimensoes"], argumentos["vetores"])
    except vetor_de_sentido.VetorInvalido as erro:
        raise EventoInvalido(str(erro)) from None


def catalogo_federal_buscar(con: db.Conexao, argumentos: dict) -> dict:
    """19/12/2026: a busca no catálogo federal pela nuvem. Entrada: texto, tipo (material, servico ou ambos) e limite (até 100, padrão 20).
    Saída: itens com tipo, codigo, descricao, unidade (sempre vazia, o catálogo federal não traz), grupo, classe, pdm, situacao e nota
    (o ts_rank da busca: maior é mais parecido, 1.0 quando o texto era o código exato). Palavras sem acento e fora de ordem, todas obrigatórias."""
    if not {"texto"} <= set(argumentos) <= {"texto", "tipo", "limite"}:
        raise EventoInvalido("catalogo.buscar recebe texto e, se quiser, tipo (material, servico ou ambos) e limite")
    tipo = argumentos.get("tipo", "ambos")
    if tipo not in ("material", "servico", "ambos"):
        raise EventoInvalido("catalogo.buscar: tipo tem de ser material, servico ou ambos")
    limite = argumentos.get("limite", catalogo_federal.LIMITE_PADRAO)
    if isinstance(limite, bool) or not isinstance(limite, int):
        raise EventoInvalido("catalogo.buscar: limite tem de ser um inteiro")
    texto = argumentos["texto"]
    if not isinstance(texto, str) or not texto.strip() or len(texto) > 300:
        raise EventoInvalido("catalogo.buscar: texto tem de ter de 1 a 300 caracteres")
    itens = catalogo_federal.buscar(con, texto, None if tipo == "ambos" else tipo, limite, com_nota=True)
    return {"texto": texto, "tipo": tipo, "itens": [{k: v for k, v in i.items() if k != "fora_do_arquivo_em"} for i in itens]}


def catalogo_federal_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    """19/12/2026, migração 0017: a carga do catálogo federal em lotes (contato/catalogo_federal_em_lotes.py)."""
    lotes = catalogo_federal_em_lotes
    try:
        if op == "catalogo.estado":
            _sem_argumentos(op, argumentos)
            return lotes.estado(con)
        if op == "catalogo.buscar":
            return catalogo_federal_buscar(con, argumentos)
        if op == "catalogo.conferir":
            if set(argumentos) != {"tipo", "origem", "situacao"}:
                raise EventoInvalido("catalogo.conferir recebe so tipo, origem e situacao")
            return lotes.registrar_conferencia(con, argumentos["tipo"], argumentos["origem"], argumentos["situacao"])
        if op == "catalogo.abrir":
            if not {"tipo", "arquivo", "dia"} <= set(argumentos) <= {"tipo", "arquivo", "dia", "fonte_etag", "fonte_modificada_em"}:
                raise EventoInvalido("catalogo.abrir recebe tipo, arquivo, dia e, se quiser, fonte_etag e fonte_modificada_em")
            return lotes.abrir(con, argumentos["tipo"], argumentos["arquivo"], argumentos["dia"], argumentos.get("fonte_etag"),
                               argumentos.get("fonte_modificada_em"))
        if op == "catalogo.gravar":
            if set(argumentos) != {"carga_id", "lote", "itens"}:
                raise EventoInvalido("catalogo.gravar recebe so carga_id, lote e itens")
            return lotes.gravar_lote(con, argumentos["carga_id"], argumentos["lote"], argumentos["itens"])
        if not {"carga_id", "lotes", "linhas_no_arquivo", "sha256"} <= set(argumentos) <= {"carga_id", "lotes", "linhas_no_arquivo", "sha256", "aceita_queda"}:
            raise EventoInvalido("catalogo.fechar recebe carga_id, lotes, linhas_no_arquivo, sha256 e, se quiser, aceita_queda")
        return lotes.fechar(con, argumentos["carga_id"], argumentos["lotes"], argumentos["linhas_no_arquivo"], argumentos["sha256"],
                            argumentos.get("aceita_queda", False))
    except lotes.EntradaInvalida as erro:
        raise EventoInvalido(f"{op}: {erro}") from None


def compra_de_fora_executar(con: db.Conexao, op: str, argumentos: dict) -> dict:
    campos = {"compra_de_fora.gravar": {"compra"}, "compra_de_fora.semelhanca": {"objeto", "candidatas"}, "compra_de_fora.guardadas": {"chaves"}}[op]
    if set(argumentos) != campos:
        raise EventoInvalido(f"{op} recebe so {', '.join(sorted(campos))}")
    try:
        if op == "compra_de_fora.gravar":
            return compra_de_fora.gravar(con, compra=argumentos["compra"])
        if op == "compra_de_fora.semelhanca":
            return compra_de_fora.semelhanca(con, objeto=argumentos["objeto"], candidatas=argumentos["candidatas"])
        return compra_de_fora.guardadas(con, chaves=argumentos["chaves"])
    except compra_de_fora.EntradaInvalida as erro:
        raise EventoInvalido(str(erro)) from None


def rotinas(con: db.Conexao) -> dict:
    resultados: dict[str, dict] = {}
    falhas: list[str] = []
    for nome, funcao in ROTINAS.items():
        try:
            resultados[nome] = funcao(con)
        except Exception as erro:  # noqa: BLE001 - uma rotina que falha não para as outras
            falhas.append(nome)
            print(para_o_log(f"[compras-banco] rotina {nome} falhou: {falha(None, erro)['erro']}"), file=sys.stderr, flush=True)
    if falhas:
        raise RuntimeError(f"rotinas que falharam: {', '.join(falhas)} (o motivo de cada uma esta no log da funcao)")
    return {"rotinas": resultados}


def executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    """A única entrada das operações, na nuvem e na tela. Toda resposta sai pela porta do CPF (contato/porta_do_cpf.py). O pedido de quem está dentro do
    sistema traz a sessão (de quem é e quando abriu), e nada roda, nem para ler, se ela não vale mais. A gravação que traz o número do envio da pessoa acontece uma vez só
    (contato/envio_unico.py)."""
    if "sessao" in argumentos:
        argumentos = dict(argumentos)
        acesso_do_piloto.conferir_sessao(con, argumentos.pop("sessao"))
    numero = argumentos.get("envio") if op in envio_unico.GRAVACOES else None
    if numero is not None:
        if not isinstance(numero, str) or not envio_unico.NUMERO.fullmatch(numero):
            raise EventoInvalido("envio tem de ser o número que a página deu, de 16 a 64 letras, números e hífens")
        argumentos = {k: v for k, v in argumentos.items() if k != "envio"}

    def rodar() -> object:
        return resposta_sem_cpf(_executar(con, op, argumentos), op)
    return rodar() if numero is None else envio_unico.uma_vez(con, numero, op, argumentos, rodar)


def _cascata_e_pagina(con: db.Conexao, argumentos: dict) -> dict:
    """Os acessos da pessoa e a lista que a página dela mostra, na mesma conexão. A lista é sempre da mesma pessoa, e a que falha não volta: a página a
    pede sozinha e trata a recusa como sempre."""
    if set(argumentos) != {"usuario_id", "lista", "argumentos"} or argumentos["lista"] not in COM_OS_ACESSOS or not isinstance(argumentos["argumentos"], dict):
        raise EventoInvalido("acesso.cascata_e_pagina recebe usuario_id, lista e argumentos, com uma das listas das paginas")
    if argumentos["argumentos"].get("usuario_id") != argumentos["usuario_id"]:
        raise EventoInvalido("acesso.cascata_e_pagina: a lista e de outro usuario")
    juntas = {"cascata": executar(con, "acesso.cascata", {"usuario_id": argumentos["usuario_id"]})}
    try:
        juntas["pagina"] = executar(con, argumentos["lista"], argumentos["argumentos"])
    except Exception as erro:  # noqa: BLE001 - a página pede de novo sozinha, e aí o erro aparece com o nome da operação
        print(para_o_log(f"[compras-banco] junto com os acessos: {falha(argumentos['lista'], erro)['erro']}"), file=sys.stderr, flush=True)
    return juntas


def _executar(con: db.Conexao, op: str, argumentos: dict) -> object:
    if op == "catalogo":
        _sem_argumentos(op, argumentos)
        return catalogo(con)
    if op == "ping":
        _sem_argumentos(op, argumentos)
        return {"ping": int(con.execute("SELECT 1 AS um").fetchone()["um"])}
    if op == "prova.gravar":
        return prova_gravar(con, argumentos)
    if op == "prova.ler":
        return prova_ler(con, argumentos)
    if op == "chamadas_de_ia.gravar":
        return chamadas_de_ia.gravar(con, argumentos)
    if op == "chamadas_de_ia.gravar_varias":
        if set(argumentos) != {"linhas"}:
            raise EventoInvalido("chamadas_de_ia.gravar_varias recebe so o campo linhas")
        return chamadas_de_ia.gravar_varias(con, argumentos["linhas"])
    if op == "chamadas_de_ia.gasto_hoje":
        _sem_argumentos(op, argumentos)
        return chamadas_de_ia.gasto_hoje(con)
    if op == "chamadas_de_ia.ler":
        if set(argumentos) != {"run_id"}:
            raise EventoInvalido("chamadas_de_ia.ler recebe so o campo run_id")
        return chamadas_de_ia.ler(con, argumentos["run_id"])
    if op == "chamadas_de_ia.relatorio":
        if not set(argumentos) <= {"desde", "ate", "passo", "tipo", "modelo"}:
            raise EventoInvalido("chamadas_de_ia.relatorio recebe so desde, ate, passo, tipo e modelo, todos opcionais")
        return {**chamadas_de_ia.relatorio(con, argumentos.get("desde"), argumentos.get("ate"), argumentos.get("passo"), argumentos.get("tipo"), argumentos.get("modelo")),
                "cotacoes": cotacao_dolar.ler_gravadas(con)}       # na mesma ida, para a tela não esperar outra
    if op == "cotacao_dolar.ler":
        _sem_argumentos(op, argumentos)
        return cotacao_dolar.ler_gravadas(con)
    if op == "cotacao_dolar.gravar":
        if set(argumentos) != {"linhas"} or not isinstance(argumentos["linhas"], list) or len(argumentos["linhas"]) > 400:
            raise EventoInvalido("cotacao_dolar.gravar recebe so linhas, uma lista de ate 400")
        try:
            return {"entraram": cotacao_dolar.gravar(con, argumentos["linhas"])}
        except (ValueError, TypeError, KeyError, ArithmeticError) as erro:
            raise EventoInvalido(f"cotacao_dolar.gravar: linha fora do formato ({type(erro).__name__})") from None
    if op == "acesso.sessao":       # a página que não pediu mais nada ao banco: executar() já conferiu a sessão
        _sem_argumentos(op, argumentos)
        return {"vale": True}
    if op == "acesso.entrar":
        if set(argumentos) - {"com_cascata"} != {"email", "chave"} or argumentos.get("com_cascata", False) not in (True, False):
            raise EventoInvalido("acesso.entrar recebe so email e chave, e se quiser com_cascata (verdadeiro ou falso)")
        try:
            usuario = acesso_do_piloto.autenticar(con, argumentos["email"], argumentos["chave"])
            retorno = {"entrou": True, "usuario": usuario.como_dict()}
            if argumentos.get("com_cascata") is True:  # a tela pede junto, e a próxima página dela não chama o banco de novo
                retorno["cascata"] = acesso_do_piloto.cascata(con, usuario.id)
            if (desde := acesso_do_piloto.sessoes_valem_desde(con, usuario.id)) > time.time():      # a senha mudou neste mesmo segundo, e a sessão nova não pode nascer vencida
                retorno["sessoes_valem_desde"] = desde
            return retorno
        except acesso_do_piloto.ContaBloqueada:
            return {"entrou": False, "motivo": "bloqueada", **acesso_do_piloto.conta_do_email(con, argumentos["email"])}
        except acesso_do_piloto.AcessoFechado:
            return {"entrou": False, "motivo": "acesso_bloqueado", **acesso_do_piloto.conta_do_email(con, argumentos["email"])}
        except acesso_do_piloto.AcessoNegado:
            return {"entrou": False, "motivo": "recusada", **acesso_do_piloto.conta_do_email(con, argumentos["email"])}
    if op == "acesso.cascata":
        if set(argumentos) != {"usuario_id"}:
            raise EventoInvalido("acesso.cascata recebe so usuario_id")
        return acesso_do_piloto.cascata(con, argumentos["usuario_id"])
    if op == "acesso.cascata_e_pagina":
        return _cascata_e_pagina(con, argumentos)
    if op == "telas.reler":
        _sem_argumentos(op, argumentos)
        return dict(con.execute("SELECT * FROM reler_as_telas()").fetchone())
    if op == "acesso.processos":
        if set(argumentos) != {"usuario_id", "sistema"}:
            raise EventoInvalido("acesso.processos recebe so usuario_id e sistema")
        return acesso_do_piloto.processos(con, argumentos["usuario_id"], argumentos["sistema"])
    if op == "acesso.usuarios":
        if set(argumentos) != {"usuario_id"}:
            raise EventoInvalido("acesso.usuarios recebe so usuario_id")
        try:
            return {"listou": True, "usuarios": acesso_do_piloto.usuarios_da_prefeitura(con, argumentos["usuario_id"]),
                    "nomes_que_ficaram": acesso_do_piloto.quantos_nomes_ficaram(con, argumentos["usuario_id"])}
        except acesso_do_piloto.AcessoNegado:
            return {"listou": False, "motivo": "negado"}
    if op == "acesso.criar_usuario":
        if set(argumentos) - {"cria_acessos"} != {"usuario_id", "email", "nome", "papel", "secretaria", "senha"}:
            raise EventoInvalido("acesso.criar_usuario recebe usuario_id, email, nome, papel, secretaria, senha e, se quiser, cria_acessos")
        try:
            novo = acesso_do_piloto.cadastrar_usuario(
                con, argumentos["usuario_id"], email=argumentos["email"], nome=argumentos["nome"], papel=argumentos["papel"],
                senha_clara=argumentos["senha"], secretaria=argumentos["secretaria"] or None, cria_acessos=argumentos.get("cria_acessos", False))
            return {"criado": True, "id": novo}
        except acesso_do_piloto.AcessoNegado:
            return {"criado": False, "motivo": "negado"}
        except acesso_do_piloto.EmailJaCadastrado:
            return {"criado": False, "motivo": "email_repetido"}
        except acesso_do_piloto.CadastroInvalido as erro:
            return {"criado": False, "motivo": "invalido", "texto": str(erro)}
    if op == "acesso.identificar_usuario":
        if set(argumentos) - {"portaria"} != {"usuario_id", "alvo_id", "cargo", "matricula"}:
            raise EventoInvalido("acesso.identificar_usuario recebe usuario_id, alvo_id, cargo, matricula e portaria")
        try:
            acesso_do_piloto.identificar_usuario(con, argumentos["usuario_id"], argumentos["alvo_id"], cargo=argumentos["cargo"], matricula=argumentos["matricula"], portaria=argumentos.get("portaria", ""))
            return {"mudou": True}
        except acesso_do_piloto.AcessoNegado:
            return {"mudou": False, "motivo": "negado"}
        except acesso_do_piloto.CadastroInvalido as erro:
            return {"mudou": False, "motivo": "invalido", "texto": str(erro)}
    if op == "acesso.nomear_aprovador":
        if not {"usuario_id", "alvo_id", "tipos"} <= set(argumentos) <= {"usuario_id", "alvo_id", "tipos", "secretaria"}:
            raise EventoInvalido("acesso.nomear_aprovador recebe usuario_id, alvo_id, tipos e, se quiser, secretaria")
        try:
            acesso_do_piloto.nomear_aprovador(con, argumentos["usuario_id"], argumentos["alvo_id"], tipos=argumentos["tipos"], secretaria=argumentos.get("secretaria") or None)
            return {"nomeou": True}
        except acesso_do_piloto.AcessoNegado:
            return {"nomeou": False, "motivo": "negado"}
        except acesso_do_piloto.CadastroInvalido as erro:
            return {"nomeou": False, "motivo": "invalido", "texto": str(erro)}
    if op == "registro_de_acesso.gravar":
        try:
            return registro_de_acesso.gravar(con, argumentos)
        except registro_de_acesso.RegistroInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op.startswith("teste."):
        return teste_executar(con, op, argumentos)
    if op in ("acesso.nomes_que_ficaram", "acesso.decidir_o_que_ficou"):
        decide = op == "acesso.decidir_o_que_ficou"
        if set(argumentos) != {"usuario_id", *(("conta_id", "quantos", "sai") if decide else ())} or decide and not isinstance(argumentos["sai"], bool):
            raise EventoInvalido(f"{op} recebe usuario_id" + (", conta_id, quantos e sai, que e verdadeiro ou falso" if decide else ""))
        quem = _inteiro(argumentos, "usuario_id", 1)
        try:
            if not decide:
                return {"listou": True, "nomes": acesso_do_piloto.nomes_que_ficaram(con, quem)}
            return {"mudou": acesso_do_piloto.decidir_o_que_ficou(con, quem, _inteiro(argumentos, "conta_id", 1), quantos=_inteiro(argumentos, "quantos", 0), sai=argumentos["sai"])}
        except acesso_do_piloto.AcessoNegado:
            return {"mudou" if decide else "listou": False, "motivo": "negado"}
    if op == "acesso.apagar_conta":
        if set(argumentos) != {"usuario_id", "alvo_id"}:
            raise EventoInvalido("acesso.apagar_conta recebe so usuario_id e alvo_id")
        try:
            r = acesso_do_piloto.apagar_conta(con, argumentos["usuario_id"], argumentos["alvo_id"])
            return {"mudou": r["apagou"], "no_lugar": r.get("no_lugar"), "nos_textos": r.get("nos_textos")}
        except acesso_do_piloto.AcessoNegado:
            return {"mudou": False, "motivo": "negado"}
        except acesso_do_piloto.CadastroInvalido as erro:
            return {"mudou": False, "motivo": "invalido", "texto": str(erro)}
    if op == "registro_de_acesso.ler":
        return registro_de_acesso_ler(con, argumentos)
    if op == "acesso.mudar_usuario":
        mudancas = {"cria_acessos": "cria_acessos", "bloqueado": "bloqueado", "senha": "senha_clara"}
        if len(argumentos) != 3 or not {"usuario_id", "alvo_id"} <= set(argumentos) <= {"usuario_id", "alvo_id", *mudancas}:
            raise EventoInvalido("acesso.mudar_usuario recebe usuario_id, alvo_id e uma mudanca: cria_acessos, bloqueado ou senha")
        try:
            acesso_do_piloto.mudar_usuario(con, argumentos["usuario_id"], argumentos["alvo_id"], **{mudancas[k]: v for k, v in argumentos.items() if k in mudancas})
            return {"mudou": True}
        except acesso_do_piloto.AcessoNegado:
            return {"mudou": False, "motivo": "negado"}
        except acesso_do_piloto.CadastroInvalido as erro:
            return {"mudou": False, "motivo": "invalido", "texto": str(erro)}
    if op.startswith("senha."):
        return senha_executar(con, op, argumentos)
    if op == "acesso.trocar_a_propria_senha":
        if set(argumentos) != {"usuario_id", "atual", "nova"}:
            raise EventoInvalido("acesso.trocar_a_propria_senha recebe so usuario_id, atual e nova")
        try:
            return {"mudou": True, "sessoes_valem_desde": acesso_do_piloto.trocar_a_propria_senha(con, argumentos["usuario_id"], atual=argumentos["atual"], nova=argumentos["nova"])}
        except acesso_do_piloto.ContaBloqueada:
            return {"mudou": False, "motivo": "bloqueada"}
        except acesso_do_piloto.SenhaAtualErrada:
            return {"mudou": False, "motivo": "atual_errada"}
        except acesso_do_piloto.AcessoNegado:
            return {"mudou": False, "motivo": "negado"}
        except acesso_do_piloto.CadastroInvalido as erro:
            return {"mudou": False, "motivo": "invalido", "texto": str(erro)}
    if op == "busca.buscar":
        if not {"usuario_id", "q"} <= set(argumentos) <= {"usuario_id", "q", "tipo", "pagina"}:
            raise EventoInvalido("busca.buscar recebe usuario_id e q e, se quiser, tipo e pagina")
        try:
            return busca_do_piloto.buscar(con, argumentos["usuario_id"], argumentos["q"], tipo=argumentos.get("tipo"), pagina=argumentos.get("pagina", 1))
        except busca_do_piloto.TermoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op.startswith("leis."):
        return leis_operacao(con, op, argumentos)
    if op == "normas.gravar":
        return normas_gravar(con, argumentos)
    if op == "normas.buscar":
        return normas_buscar(con, argumentos)
    if op == "normas.estado":
        return normas_estado(con, argumentos)
    if op == "normas.releitura":
        return normas_releitura(con, argumentos)
    if op == "prova.versoes_das_normas":
        return prova_versoes_das_normas(con, argumentos)
    if op == "decisoes.gravar":
        return decisoes_gravar(con, argumentos)
    if op == "decisoes.buscar":
        return decisoes_buscar(con, argumentos)
    if op == "decisoes.estado":
        return decisoes_estado(con, argumentos)
    if op == "decisoes.chaves":
        _sem_argumentos(op, argumentos)
        return {"decisoes": decisoes_no_banco.chaves(con)}
    if op == "decisoes_de_teste.ler":
        _sem_argumentos(op, argumentos)
        return {"decisoes": decisoes_no_banco.ler_de_teste(con)}
    if op == "decisoes_de_teste.apagar":
        _sem_argumentos(op, argumentos)
        return {"apagadas": decisoes_no_banco.apagar_de_teste(con)}
    if op == "exigencias.contar":
        _sem_argumentos(op, argumentos)
        with leitura_do_piloto.transacao_so_leitura(con):
            return exigencias_da_compra.contar(con)
    if op == "exigencias.textos":
        _sem_argumentos(op, argumentos)
        with leitura_do_piloto.transacao_so_leitura(con):
            return exigencias_da_compra.textos(con)
    if op == "modelo_de_documento.contar":
        _sem_argumentos(op, argumentos)
        with leitura_do_piloto.transacao_so_leitura(con):
            return modelo_de_documento.contar(con)
    if op == "contratos_do_cliente.gravar":
        return contratos_do_cliente_gravar(con, argumentos)
    if op == "contratos_do_cliente.marcar_copia":
        _sem_argumentos(op, argumentos)
        return compras_contratos.marcar_copia(con)
    if op == "compras_do_cliente.gravar":
        return compras_do_cliente_gravar(con, argumentos)
    if op == "contratos_do_cliente.contar":
        _sem_argumentos(op, argumentos)
        return compras_contratos.contar(con)
    if op == "contratos_do_cliente.por_secretaria":
        if not set(argumentos) <= {"usuario_id", "dono"} or "usuario_id" not in argumentos:
            raise EventoInvalido("contratos_do_cliente.por_secretaria pede usuario_id e aceita dono")
        try:
            return compras_contratos.por_secretaria(con, argumentos["usuario_id"], argumentos.get("dono"))
        except acesso_do_piloto.AcessoNegado as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "compras_do_orgao.por_secretaria":
        if set(argumentos) != {"usuario_id"}:
            raise EventoInvalido("compras_do_orgao.por_secretaria pede so usuario_id")
        try:
            return compras_contratos.compras_por_secretaria(con, argumentos["usuario_id"], "contagem")
        except acesso_do_piloto.AcessoNegado as erro:
            raise EventoInvalido(str(erro)) from None
    if op == conferencia_da_copia.OP:
        try:
            listas = conferencia_da_copia.validar(argumentos)
        except conferencia_da_copia.PedidoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
        with leitura_do_piloto.transacao_so_leitura(con):
            return conferencia_da_copia.conferir(con, listas)
    if op == "secretaria_do_plano.gravar":
        return secretaria_do_plano_gravar(con, argumentos)
    if op == "secretaria_do_plano.do_portal":
        return secretaria_do_plano_do_portal(con, argumentos)
    if op == "plano_anual.gravar":
        return plano_anual_gravar(con, argumentos)
    if op == "plano_anual.conferidos":
        return plano_anual_conferidos(con, argumentos)
    if op == "documentos_da_compra.pendentes":
        return documentos_pendentes(con, argumentos)
    if op == "documentos_da_compra.gravar":
        return documentos_gravar(con, argumentos)
    if op.startswith("recusas_do_portal."):
        return recusas_executar(con, op, argumentos)
    if op == "documentos_da_compra.gravar_texto":
        return documentos_gravar_texto(con, argumentos)
    if op == "documentos_da_compra.contar":
        _sem_argumentos(op, argumentos)
        with leitura_do_piloto.transacao_so_leitura(con):
            return documentos_da_compra.contar(con)
    if op == "documentos_da_compra.textos_sem_partes":
        _sem_argumentos(op, argumentos)
        with leitura_do_piloto.transacao_so_leitura(con):
            return documentos_da_compra.textos_sem_partes(con)
    if op == "documentos_da_compra.somas_dos_textos":
        if not set(argumentos) <= {"depois_de"}:
            raise EventoInvalido("documentos_da_compra.somas_dos_textos recebe so depois_de, opcional")
        try:
            with leitura_do_piloto.transacao_so_leitura(con):
                return documentos_da_compra.somas_dos_textos(con, argumentos.get("depois_de"))
        except documentos_da_compra.EntradaInvalida as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "documentos_da_compra.citacoes":
        return documentos_citacoes(con, argumentos)
    if op == "plano_anual.contar":
        _sem_argumentos(op, argumentos)
        return banco_do_piloto.contar_plano(con)
    if op.startswith("catalogo."):
        return catalogo_federal_executar(con, op, argumentos)
    if op in ("documentos_da_compra.medir_textos", "documentos_da_compra.gravar_medidas") or op.startswith("leitura_de_imagem."):
        return leitura_de_imagem_executar(con, op, argumentos)
    if op.startswith("orgaos_do_cliente."):
        return orgaos_do_cliente_executar(con, op, argumentos)
    if op.startswith("pagamentos_do_municipio."):
        return pagamentos_do_municipio_executar(con, op, argumentos)
    if op.startswith("partes_do_documento_da_compra."):
        return partes_executar(con, op, argumentos)
    if op.startswith("compra_de_fora."):
        return compra_de_fora_executar(con, op, argumentos)
    if op == "dado_de_teste.gravar_compra":
        if not {"chave_origem"} <= set(argumentos) <= {"chave_origem", "objeto"}:
            raise EventoInvalido("dado_de_teste.gravar_compra recebe chave_origem (comecando com TESTE-) e, se quiser, objeto")
        try:
            return dado_de_teste.gravar_compra(con, argumentos["chave_origem"], *([argumentos["objeto"]] if "objeto" in argumentos else []))
        except dado_de_teste.EntradaInvalida as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "dado_de_teste.apagar":
        contas, palavra = argumentos.get("contas"), argumentos.get("palavra", "")
        if set(argumentos) - {"contas", "palavra"} or not isinstance(palavra, str) or "contas" in argumentos and not (isinstance(contas, list) and contas and all(type(c) is int for c in contas)):
            raise EventoInvalido("dado_de_teste.apagar nao recebe campo, ou recebe contas (os numeros das contas de teste) e, para a dos exemplos, palavra")
        try:          # conta o que apagou
            return dado_de_teste.apagar(con, contas, palavra)
        except dado_de_teste.EntradaInvalida as erro:
            raise EventoInvalido(str(erro)) from None
        except psycopg.errors.RaiseException as erro:
            raise EventoInvalido(str(erro).splitlines()[0]) from None
    if op == "base_de_leitura.buscar":
        return base_de_leitura_buscar(con, argumentos)
    if op in CAMPOS_DA_COMPRA:
        return compra_executar(con, op, argumentos)
    if op.startswith("intencoes."):
        return intencoes_executar(con, op, argumentos)
    if op == "base_de_precos.gravar":      # a carga dos preços públicos, mandada do Mac em lotes comprimidos (contato/precos_no_banco.py)
        from contato import precos_no_banco
        if set(argumentos) != {"pacote"} or not isinstance(argumentos["pacote"], str):
            raise EventoInvalido("base_de_precos.gravar recebe so o pacote")
        return precos_no_banco.gravar(con, argumentos["pacote"])
    if op == "base_de_precos.contar_palavras":
        from contato import precos_no_banco
        return precos_no_banco.contar_palavras(con)
    if op.startswith("compras_para_escolher."):
        return compras_para_escolher_executar(con, op, argumentos)
    if op.startswith("respostas_guardadas."):
        campo = {"ler": {"chaves"}, "guardar": {"respostas"}, "soltar": {"chaves"}, "contar": set(), "esquecer": set()}[op.partition(".")[2]]
        de_uma_pessoa = set() if op.endswith(".esquecer") else {"usuario_id"}      # esquecer vale para todas as prefeituras: só o programa, nunca uma pessoa
        if set(argumentos) - de_uma_pessoa != {"assunto", *campo}:
            raise EventoInvalido(f"{op} recebe {', '.join(['assunto', *campo, *de_uma_pessoa])}")
        try:
            if not campo:
                return (respostas_guardadas.contar if op.endswith(".contar") else respostas_guardadas.esquecer)(con, argumentos["assunto"])
            quem = acesso_do_piloto.usuario_por_id(con, _inteiro(argumentos, "usuario_id", 1)) if "usuario_id" in argumentos else None
            if quem is None and "usuario_id" in argumentos:      # quem não existe ou está bloqueado não passa por programa
                raise EventoInvalido("nenhum usuario que possa usar o sistema tem este usuario_id")
            de_quem = {"prefeitura": quem.prefeitura_id if quem else None}      # a prefeitura sai do cadastro de quem pede, e nunca do que a tela manda
            if op.endswith(".ler"):
                prontas, com_outra = respostas_guardadas.ler_ou_pegar_a_vez(con, argumentos["assunto"], argumentos["chaves"], **de_quem)
                return {"respostas": prontas, "com_outra_pessoa": com_outra}
            if op.endswith(".soltar"):
                return respostas_guardadas.soltar(con, argumentos["assunto"], argumentos["chaves"], **de_quem)
            return respostas_guardadas.guardar(con, argumentos["assunto"], argumentos["respostas"], **de_quem)
        except respostas_guardadas.EntradaInvalida as erro:
            raise EventoInvalido(str(erro)) from None
    if op.startswith("vetor_de_sentido."):
        return vetor_de_sentido_executar(con, op, argumentos)
    if op == "processo.listar":
        if set(argumentos) != {"usuario_id"}:
            raise EventoInvalido("processo.listar recebe so usuario_id")
        return {"processos": processo_da_compra.listar(con, _inteiro(argumentos, "usuario_id", 1))}
    if op == "pedido.sugestoes":
        if set(argumentos) != {"usuario_id"}:
            raise EventoInvalido("pedido.sugestoes recebe so usuario_id")
        return {"linhas": sugestao_e_escolha.ler(con, _inteiro(argumentos, "usuario_id", 1))}
    if op == "pedido.encaixar":
        textos = argumentos.get("textos")
        if set(argumentos) - {"usuario_id"} != {"textos"} or not isinstance(textos, list) or not 1 <= len(textos) <= 10 or not all(
                isinstance(t, str) and 1 <= len(t.strip()) <= 500 for t in textos):
            raise EventoInvalido("pedido.encaixar recebe usuario_id e textos, uma lista de 1 a 10 textos de 1 a 500 caracteres")
        with leitura_do_piloto.transacao_so_leitura(con):      # a página larga a consulta aos 8 s, e espera vaga por até 5 (contato/tela_do_piloto.py): o banco não segue depois disso
            con.execute("SET LOCAL statement_timeout = 2500")
            # o texto que já tem item escolhido não procura de novo. A tela velha, no minuto entre a troca das duas funções, não diz a pessoa, e a busca segue sem o guardado
            guardados = item_ja_escolhido.ler(con, textos, _prefeitura_das_respostas(con, argumentos)) if "usuario_id" in argumentos else {}
            return {"encaixes": [{"texto": t.strip(), "item": g["itens"][0], "alternativas": g["itens"][1:], "palavras": [], "a_vista": g["a_vista"], "medida": g["medida"]} if (g := guardados.get(t))
                                 else encaixe_no_catalogo.encaixar(con, t.strip()) for t in textos]}
    if op == "pedido.guardado":      # só a tela de antes do lote 37 a chama, no minuto entre a troca das duas funções. A de agora lê pela porta única
        if set(argumentos) != {"usuario_id", "texto"} or not isinstance(argumentos["texto"], str) or not 1 <= len(argumentos["texto"].strip()) <= 500:
            raise EventoInvalido("pedido.guardado recebe usuario_id e texto, de 1 a 500 caracteres")
        return {"guardado": argumentos["texto"] in item_ja_escolhido.ler(con, [argumentos["texto"]], _prefeitura_das_respostas(con, argumentos))}
    if op == "item_ja_escolhido.guardar":
        if set(argumentos) not in ({"usuario_id", "respostas"}, {"prefeitura", "respostas"}):
            raise EventoInvalido("item_ja_escolhido.guardar recebe respostas e usuario_id, ou prefeitura quando vem do programa do Mac")
        try:
            return item_ja_escolhido.guardar(con, argumentos["respostas"], _prefeitura_das_respostas(con, argumentos))
        except respostas_guardadas.EntradaInvalida as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "item_ja_escolhido.por_pensar":
        if set(argumentos) != {"prefeitura", "quantos"} or not 1 <= _inteiro(argumentos, "quantos", 1) <= 1000:
            raise EventoInvalido("item_ja_escolhido.por_pensar recebe prefeitura e quantos, de 1 a 1000")
        return {"textos": item_ja_escolhido.por_pensar(con, argumentos["quantos"], _prefeitura_das_respostas(con, argumentos))}
    if op == "pedido.candidatos":      # o que o modelo lê para escolher o item da linha (contato/escolha_do_item.py)
        texto, nomes = argumentos.get("texto"), argumentos.get("nomes")
        if set(argumentos) != {"texto", "nomes"} or not isinstance(texto, str) or not 1 <= len(texto.strip()) <= 500 or not isinstance(nomes, list) or len(
                nomes) > encaixe_no_catalogo.NOMES_POR_PEDIDO or not all(isinstance(n, str) and 1 <= len(n.strip()) <= 80 for n in nomes):
            raise EventoInvalido("pedido.candidatos recebe so texto (1 a 500 caracteres) e nomes (ate 8, de 1 a 80 caracteres)")
        with leitura_do_piloto.transacao_so_leitura(con):
            if not vez_da_busca.pegar(con, vez_da_busca.DO_ITEM):
                return vez_da_busca.SEM_VEZ
            leitura = leitura_com_prazo.ComPrazo(con, PRAZO_DOS_CANDIDATOS_S, PARA_FECHAR_OS_CANDIDATOS_S)
            itens = compras_por_item.finalistas(leitura, texto.strip(), [n.strip() for n in nomes])
        if leitura.cortou:      # a lista é a do que já tinha chegado. Nunca o texto do pedido no registro
            print(para_o_log(json.dumps({"evento": "candidatos-cortados", "itens": len(itens)})), flush=True)
        return {"itens": itens, **({"cortada": True} if leitura.cortou else {})}
    if op == "pedido.medidas":      # um item do Catálogo por medida, quando o pedido não diz a voltagem ou o tamanho (contato/medida_que_falta.py)
        texto, rotulo, codigos = argumentos.get("texto"), argumentos.get("rotulo"), argumentos.get("codigos")
        if set(argumentos) != {"texto", "rotulo", "codigos"} or not isinstance(texto, str) or not 1 <= len(texto.strip()) <= 500 or not isinstance(rotulo, str) or not 1 <= len(
                rotulo) <= 80 or not isinstance(codigos, list) or not 1 <= len(codigos) <= 3 or not all(type(c) is int and 0 < c < 10 ** 9 for c in codigos):
            raise EventoInvalido("pedido.medidas recebe so texto (1 a 500 caracteres), rotulo (1 a 80) e codigos (1 a 3 numeros)")
        with leitura_do_piloto.transacao_so_leitura(con):      # a página espera no máximo o que sobrou dos 4,5 s, e sem resposta fica com as medidas que já leu
            con.execute("SET LOCAL statement_timeout = 2000")
            return {"itens": medida_que_falta.do_catalogo(con, texto.strip(), rotulo, codigos)}
    if op == "compras_por_item.ja_lidos":      # a chegada dos meses do arquivo aberto do governo (contato/jobs/chegada_das_compras_por_item.py)
        return {"meses": compras_por_item.ja_lidos(con)}
    if op == "compras_por_item.descricoes":
        return {"itens": [(s, c, d) for (s, c), d in compras_por_item.descricoes_do_catalogo(con, [(bool(s), int(c)) for s, c in argumentos["itens"]]).items()]}
    if op == "compras_por_item.itens":
        return compras_por_item.gravar_os_itens(con, [(bool(s), int(c)) for s, c in argumentos["itens"]])
    if op == "compras_por_item.nomes":
        return compras_por_item.gravar_os_nomes(con)
    if op == "compras_por_item.gravar":
        linhas = json.loads(gzip.decompress(base64.b64decode(argumentos["linhas"])))
        return compras_por_item.gravar_o_mes(con, argumentos["mes"], int(argumentos["tamanho"]), [(bool(s), int(c), int(q), t) for s, c, q, t in linhas])
    if op == "pedido.abrir":
        pagina = argumentos.get("pagina", "")
        if set(argumentos) - {"pagina"} != {"usuario_id", "secretaria", "itens"} or not isinstance(pagina, str) or len(pagina) > 64:
            raise EventoInvalido("pedido.abrir recebe usuario_id, secretaria, itens (lista de tipo, codigo, quantidade, texto, unidade e escolha) e, se quiser, pagina")
        try:
            return {"aberto": True, **processo_da_compra.abrir_pedido(
                con, _inteiro(argumentos, "usuario_id", 1), secretaria=_texto(argumentos, "secretaria"), itens=argumentos["itens"], pagina=pagina)}
        except processo_da_compra.ItemPorConferir as erro:      # a tela mostra essas linhas de novo, com o item, e a pessoa confere
            return {"aberto": False, "texto": str(erro), "conferir": erro.linhas}
        except processo_da_compra.ProcessoInvalido as erro:
            return {"aberto": False, "texto": str(erro)}
        except psycopg.errors.UndefinedColumn:      # só entre o código novo e a migração 0056. A transação foi desfeita, e nada ficou gravado
            return {"aberto": False, "texto": "o sistema está sendo atualizado, e nada foi gravado. Em alguns minutos ele abre"}
    if op.startswith("processo."):
        return processo_executar(con, op, argumentos)
    if op == "prova.processo":
        if set(argumentos) != {"usuario_id", "sistema", "secretaria", "outra"}:
            raise EventoInvalido("prova.processo recebe so usuario_id, sistema, secretaria e outra")
        try:
            return processo_da_compra.prova(con, _inteiro(argumentos, "usuario_id", 1), sistema=_texto(argumentos, "sistema"),
                                            secretaria=_texto(argumentos, "secretaria"), outra=_texto(argumentos, "outra"))
        except processo_da_compra.ProcessoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "prova.isolamento_pelo_plano":
        if set(argumentos) != {"usuario_id", "secretaria", "outra"}:
            raise EventoInvalido("prova.isolamento_pelo_plano recebe so usuario_id, secretaria e outra")
        try:
            return isolamento_pelo_plano.prova(con, _inteiro(argumentos, "usuario_id", 1), secretaria=_texto(argumentos, "secretaria"),
                                               outra=_texto(argumentos, "outra"))
        except isolamento_pelo_plano.ProvaInvalida as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "leitura.pagina":
        if not {"conjunto"} <= set(argumentos) <= {"conjunto", "depois_de", "limite", "cnpj"}:
            raise EventoInvalido("leitura.pagina recebe conjunto e, se quiser, depois_de, limite e cnpj")
        try:
            return leitura_do_piloto.pagina(con, argumentos["conjunto"], argumentos.get("depois_de"),
                                            argumentos.get("limite", leitura_do_piloto.LIMITE_PADRAO), argumentos.get("cnpj"))
        except leitura_do_piloto.PedidoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op in ("trava_do_leitor.pegar", "trava_do_leitor.soltar"):
        pegar = op.endswith("pegar")
        if set(argumentos) != ({"nome", "dono", "segundos"} if pegar else {"nome", "dono"}):
            raise EventoInvalido(f"{op} recebe " + ("nome, dono e segundos" if pegar else "nome e dono"))
        try:
            if pegar:
                return trava_do_leitor.pegar(con, argumentos["nome"], argumentos["dono"], argumentos["segundos"])
            return trava_do_leitor.soltar(con, argumentos["nome"], argumentos["dono"])
        except (ValueError, TypeError) as erro:
            raise EventoInvalido(f"{op}: {erro}") from None
    if op == "fornecedores.listar":
        from contato import fornecedores_do_piloto  # no ramo: o import só custa quando a aba é aberta

        if not {"usuario_id"} <= set(argumentos) <= {"usuario_id", "q", "ordem", "pagina"}:
            raise EventoInvalido("fornecedores.listar recebe usuario_id e, se quiser, q, ordem e pagina")
        try:
            return fornecedores_do_piloto.listar(con, _inteiro(argumentos, "usuario_id", 1), argumentos.get("q"), argumentos.get("ordem"),
                                                 argumentos.get("pagina"))
        except fornecedores_do_piloto.PedidoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "fornecedores.empresa":
        from contato import fornecedores_do_piloto

        if set(argumentos) != {"usuario_id", "cnpj"}:
            raise EventoInvalido("fornecedores.empresa recebe so usuario_id e cnpj")
        try:
            return fornecedores_do_piloto.empresa(con, _inteiro(argumentos, "usuario_id", 1), argumentos["cnpj"],
                                                  config.carregar(INSTANCIA).dados["cliente"]["ibge"])
        except fornecedores_do_piloto.PedidoInvalido as erro:
            raise EventoInvalido(str(erro)) from None
    if op == "rotinas":
        _sem_argumentos(op, argumentos)
        return rotinas(con)
    raise EventoInvalido(f"operacao sem executor: {op}")


def _abrir(instancia: str, espera_s: float | None = None) -> db.Conexao:
    global _guardada
    if _guardada is None:
        _guardada = ConexaoDaFuncao(lambda: db.conectar_restrito(instancia, db.url_da_config(config.carregar(instancia))))
    return _guardada.abrir(espera_s)


def _soltar() -> None:
    """Depois de cada operação, com erro ou sem: a conexão quebrada sai, e a boa só fica quando há poucas abertas."""
    if _guardada is not None:
        _guardada.soltar()


def _aprontar_a_copia(pode_abrir: bool) -> dict:
    """O que a primeira busca pagaria nesta cópia: a conexão e as compras na memória. Sem licença de quem toca, a cópia que não tem conexão viva não abre uma,
    e com o teto cheio ela desiste na hora: a vaga é das pessoas. O toque nunca derruba a função, e o banco fora do ar deixa no registro a mesma linha das
    outras falhas, que o alarme da conexão recusada conta (alerta.tf)."""
    if not pode_abrir and (_guardada is None or not _guardada.viva()):
        return {"conexao": False}
    try:
        _compras.atualizar(_abrir(INSTANCIA, espera_s=0.0), com_vetores=True)
        return {"conexao": True, "compras": len(_compras.compras())}
    except Exception as erro:  # noqa: BLE001 - toda falha vira a linha do registro e a resposta, sem senha
        if teto_cheio(erro):
            return {"conexao": False}
        motivo = falha("toque", erro)["erro"]
        print(para_o_log(f"[compras-banco] toque: {motivo}"), file=sys.stderr, flush=True)
        return {"conexao": False, "sem_banco": motivo}


def _toque(evento: dict) -> dict:
    """O toque do agendador só mantém a função acordada. O que segura (contato/copias_do_sentido.py) também deixa a cópia pronta, e a conexão dela fica
    aberta para a primeira pessoa: quem fecha a sua, quando passam de PODEM_FICAR, é a cópia que atendeu uma pessoa."""
    if "segura_ms" not in evento:
        return ok("toque", None)
    pronta = toque.segurar(evento, lambda: _aprontar_a_copia(evento.get("abre") is True))
    if pronta["conexao"]:
        try:
            pronta.update(_guardada.recolher())
        except db.Error:                 # a conexão caiu enquanto a cópia ficava ocupada
            pronta["conexao"] = False
    return ok("toque", pronta)


def handler(evento: object, contexto: object = None) -> dict:
    if toque.e_toque(evento, TOQUE):
        return _toque(evento)
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        if instancia != INSTANCIA:
            raise EventoInvalido(f"esta funcao e so da instancia {INSTANCIA}, e o ambiente diz {instancia!r}")
        op, argumentos = operacao(evento, OPERACOES)
        return ok(op, executar(_abrir(instancia), op, argumentos))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        resposta = falha(op, erro)
        print(para_o_log(f"[compras-banco] {resposta['op']}: {resposta['erro']}"), file=sys.stderr, flush=True)
        if op == "registro_de_acesso.gravar" and not isinstance(erro, EventoInvalido):
            raise RuntimeError(resposta["erro"]) from None     # a tela não espera esta gravação. Só o erro que sobe faz a nuvem tentar de novo sozinha
        return resposta
    finally:
        _soltar()
