"""A situação de cada órgão com cada produto do catálogo, calculada na hora da consulta (09/12/2026).

Entrada: a marca de produto (contrato_potencial), a publicação (publicacao), o mapa de órgãos (orgao e municipio), a
conferência de prorrogação (5 colunas da própria publicacao) e o registro de leitura (progresso_da_leitura_por_data_e_fonte). Saída: uma linha por
órgão e por produto, com uma de seis situações e as publicações que a explicam. Nada disso fica guardado: toda
consulta recalcula, e por isso a situação muda sozinha no dia em que o contrato vence.

As seis situações, nas palavras da decisão de 09/12/2026:
1- tem: contrato dentro do período em que vale e sem cancelamento. O empenho conta como contrato, e a linha mostra o
   tipo do documento (tipo_do_documento) para quem lê separar um do outro.
2- vence: esse contrato acaba em até 120 dias (DIAS_PARA_VENCER).
3- comprando_agora: existe compra aberta do órgão que cita o produto. O nome vale para dispensa, inexigibilidade e
   pregão. Desde 09/12/2026 o Portal Nacional tem dois leitores (carga_mapa/laco.py): o de 15 minutos lê a dispensa, e
   o de hora em hora lê pregão, concorrência e inexigibilidade. Os dois gravam na mesma tabela e passam pela mesma
   marca de produto, e por isso a compra aberta de qualquer uma dessas modalidades aparece aqui. A compra que o
   Portal suspendeu, revogou ou anulou não conta, em nenhuma modalidade (SITUACOES_DE_COMPRA_PARADA). O credenciamento (12)
   e o concurso (3), que o leitor de hora em hora lê desde 20/12/2026, ficam fora da venda: a compra deles nem entra
   na evidência (MODALIDADES_FORA_DA_VENDA, de contato/criterio_da_classificacao.py).
4- contrato_vencido: o contrato venceu ou foi cancelado. A rescisão lida na conferência de prorrogação entra aqui.
5- sem_evidencia: o período foi lido inteiro e nada do órgão cita o produto.
6- nao_lido_ainda: o período do órgão ainda não foi lido inteiro.

Como a linha escolhe entre as seis. Cada publicação achada por termo ganha a situação dela, e o órgão fica com a primeira desta
ordem: tem, vence, comprando_agora, contrato_vencido. Dois contratos do mesmo produto, um acabando e outro novo, dão
"tem". Sem nenhuma das quatro, a linha sai sem_evidencia quando o período foi lido inteiro e nao_lido_ainda quando
não foi.
A compra que já fechou e a compra parada na fonte (suspensa, revogada ou anulada) não definem situação, mas aparecem
na lista de evidências e ligam o campo so_compra_que_ja_fechou, porque nenhuma das seis descreve esses casos. A
evidência traz em situacao_na_fonte o nome que a fonte deu à situação da compra, para quem lê separar os dois casos.

Órgão lido. A fonte é lida por data, e não órgão por órgão, então a resposta vale para todos de uma vez: o período
conta como lido quando todo dia fechado dos últimos 365 dias da lista de contratos do Portal Nacional tem, no registro
de leitura, pelo menos 98% do total que o Portal disse ter. Os dias são os do leitor (carga_mapa/laco.py), e o teste
tests/test_situacao.py confere que os dois lados continuam iguais. Os 98% são só desta conta: desde 24/12/2026 o leitor
relê o dia até ter o total inteiro. A resposta traz em fontes cada lista lida,
quantos dias do período ela tem inteiros e se ela entra na regra. São nove listas: a dos contratos, a da dispensa e as
sete do leitor de hora em hora. Só a dos contratos entra na regra.

Quem assinou. O contrato conta para o órgão que assinou e, quando quem assinou é o fundo de saúde, o fundo de
assistência ou um órgão do tipo "outro" com SECRETARIA ou FUNDO na razão social, conta também para a prefeitura da
mesma cidade. Autarquia, serviço de água, instituto de previdência, consórcio e Câmara não contam para a prefeitura. A
secretaria sem CNPJ próprio assina com o CNPJ da prefeitura e já entra pelo primeiro caminho, com o nome dela no campo
unidade_que_assinou. O contrato de órgão que o mapa não tem fica guardado e não aparece.

Só o que a empresa vende. A consulta responde pelos pares de produto e tipo de órgão do campo quem_compra do catálogo
(instancias/produtos.toml). A marca de um produto num órgão de tipo que não compra aquele produto fica guardada e não
vira linha.

A data de fim que vale é a mais distante entre a da publicação e as duas da conferência de prorrogação, porque a
prorrogação não devolve o contrato à lista que o leitor lê.

Contrato de qualquer fonte (15/12/2026). Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela
dos outros contratos, diferenciando por fonte." A consulta parte da marca de produto e da tabela publicacao sem
olhar a fonte, e a marca vale para a publicação de qualquer fonte (contato/marca.py). O contrato que o leitor de um
tribunal de contas leva para a publicacao passa pelos mesmos filtros de data do contrato do Portal, e a evidência
traz a fonte na linha. A fonte só aparece escrita na regra do período lido (FONTE_DO_PERIODO_LIDO e _LISTAS), que
continua medida nas listas diárias que o leitor do Portal registra por data.

A rescisão com data (15/12/2026: "5- Entra.", sobre o texto "o contrato rescindido valendo como encerrado na data da
rescisão"). A coluna rescindido_em da publicacao (migração 0024, escrita por contato/termo_do_contrato.py, que guarda
a primeira data quando há duas rescisões) passa a ser a data de fim que vale: antes dela o contrato segue os filtros
de data (tem ou vence), e depois dela conta como contrato vencido. O contrato rescindido sem data continua contando
como vencido desde já, como antes.

O mesmo contrato em duas fontes (15/12/2026, texto aprovado com "3.7.2- aprovado, pode construir."): "Quando duas
fontes trazem o mesmo contrato, as duas linhas ficam e são ligadas uma à outra. Quando as cópias discordam na data de
fim, vale a maior." A ligação mora em comparacao_do_contrato_com_outra_fonte (migração 0023,
contato/contrato_entre_fontes.py), e a consulta a lê nos dois sentidos. Para cada contrato, a data de fim é a maior
entre a da linha e as das cópias ligadas (_COPIAS e _VALE). O par conta como um contrato só: quando duas cópias
ligadas do mesmo órgão e produto entram na evidência, fica a de menor chave (fonte, chave_origem), e a outra sai da
conta e da lista (_SEM_REPETIR). As duas linhas continuam na publicacao. A evidência traz copias_em_outra_fonte, com
quantas cópias a linha tem. Três escolhas desta consulta não vieram escritas na decisão e ficam em _VALE, cada uma numa
linha: a rescisão de qualquer cópia vale para o par, na primeira data, a cópia cancelada na fonte não empresta a data
de fim dela, e o par só conta como cancelado quando todas as cópias estão canceladas.

O contrato que a fonte só cita em aditivo (16/12/2026). Palavras do Ramon: "Então precisa contar. Precisamos ter
aditivos contando como contratos ativos." Quem grava a linha dele na publicacao é contato/termo_do_contrato.py, e aqui
ele passa pelos mesmos filtros de data, pela mesma dúvida e pela mesma classificação de qualquer contrato. A evidência
mostra tipo_do_documento com "aditivo sem o contrato original", que é a anotação de que o contrato original não veio.
Quando o original chega com outra chave, os aditivos passam para ele e a linha do aditivo é encerrada. A linha
encerrada (_LINHA_DE_ADITIVO_ENCERRADA) sai da evidência e da conta das cópias, porque o contrato já conta pela linha do
original. Sem isso ela contaria como um contrato vencido a mais.

O contrato repetido herda a classificação (15/12/2026, por volta das 11:05: "mas no caso, só os contratos que não são
repetidos, né? Independente da fonte, se o contrato é repetido, não justifica re-classificar ele."). A fila do modelo
manda só uma das cópias (contato/classificacao_do_contrato.py), e a linha sem classificação própria usa a da cópia
ligada, do mesmo produto (_HERDADA). A evidência diz quando isso aconteceu, em classificacao_herdada_de_copia.

Prioridade baixa (decisões de 09/12/2026). O contrato em que o produto aparece só como módulo de um sistema maior
(evidência pacote), na versão comum sem inteligência artificial (sem_ia) ou como serviço feito por pessoas
(servico_de_gente) não conta para "tem", "vence" nem "contrato_vencido": a situação da linha é calculada sem ele.
Enquanto esse contrato vale, ele volta ao lado, em criterio_de_prioridade_baixa, com o rótulo, os dados do contrato e
a situação em que o próprio contrato está (tem ou vence). É um critério para a conta de prioridade, que outra peça
faz: esta consulta entrega o fato e não calcula prioridade nenhuma. O contrato desses rótulos que já venceu, foi
cancelado ou rescindido deixa de gerar o critério e não aparece na linha. O critério sai também quando a linha tem
outra situação por um contrato específico. A compra aberta vale como "comprando_agora" com qualquer rótulo do termo.

A classificação do contrato (12/12/2026, com a regra do contrato ainda não lido de 13/12/2026). O termo de busca é
só a rede: o contrato que ele acha é suspeito, e quem diz se o objeto é compra de produto como o nosso é a leitura do
objeto (decisões 986 e 987 do registro do Escritório, de 13/12/2026: "Revisar tudo."). O que a leitura achou fica na
tabela classificacao_do_contrato_potencial (migração 0021), uma linha por publicação, produto e termo. A consulta lê a
linha do mesmo termo que achou o contrato. Desde 13/12/2026 o modelo da nuvem lê também a compra em andamento
(LE_A_COMPRA_EM_ANDAMENTO), e a compra lida recebe o tratamento do contrato com a mesma resposta, sem regra própria:
a) lida com dúvida, ela continua valendo como "comprando_agora" e sai sinalizada como dúvida, em contrato_em_duvida,
   com a mesma origem do contrato ("leitura_em_duvida") e dentro da conta contratos_em_duvida (Ramon, 13/12/2026 às
   11:02:37: "o que o modelo não decidir fica como dúvida, o órgão continua na lista (sinalizado como dúvoda), e uma
   pessoa resolve com o modelo forte dela.").
b) lida sem dúvida como modulo ou servico_de_pessoas, ela não define a situação e, enquanto está em andamento, vira
   critério de prioridade baixa com o rótulo da leitura, como o contrato do item 2. A que já fechou ou parou na fonte
   sai da conta, como o contrato de prioridade baixa que venceu.
c) lida sem dúvida como fora, ela sai da linha, como o contrato do item 3.
d) lida sem dúvida como produto_nosso, ela vale como "comprando_agora", como já valia.
A compra ainda não lida segue valendo como "comprando_agora", sem anotação de dúvida: a regra do objeto ainda não
lido (item 1) é só do contrato. Os nomes contrato_em_duvida e contratos_em_duvida ficaram como eram, e desde então
levam também a compra lida com dúvida. O que cada caso faz com o contrato:
1- em dúvida. São dois casos, e o campo origem_da_duvida diz qual: "leitura_em_duvida" quando quem leu o objeto não
   teve certeza (em_duvida = 1, com qualquer palpite), e "objeto_ainda_nao_lido" quando o par de contrato e produto
   ainda não tem linha na tabela (ORIGEM_DA_DUVIDA_NA_LEITURA e ORIGEM_DA_DUVIDA_SEM_LEITURA). Nenhum termo decide
   sozinho que o órgão tem o produto, e por isso o contrato ainda não lido vale como dúvida, com qualquer rótulo do
   termo. Nos dois casos o contrato passa pelos mesmos filtros de data de qualquer contrato e leva a anotação de
   dúvida junto. Palavras do Ramon, 13/12/2026: "Contrato em dúvida que já venceu é
   contrato. Temos filtros de condições para isso: vencendo (120d), vencido, ordem de compra, etc., vamos usar eles.
   Mas se é dúvida dúvida mesmo, então entra na tabela como dúvida, uai." O que venceu, foi cancelado ou rescindido
   conta para "contrato_vencido", e o que acaba em até 120 dias conta para "vence"
   (SITUACOES_QUE_O_CONTRATO_EM_DUVIDA_DEFINE). O que vale por mais de 120 dias é a dúvida de fato: ele não conta
   para "tem", porque isso tiraria o órgão da lista alvo antes da classificação final (decisão 973 do registro do
   Escritório: "E o modelo em dúvida continua na lista alvo até ser classificado."). Todo contrato em dúvida volta ao
   lado, em contrato_em_duvida, com a origem da dúvida, o palpite (vazio no contrato ainda não lido) e a situação do
   próprio contrato, e entra na conta contratos_em_duvida. A conta contratos_ainda_nao_lidos diz quantos deles estão
   sem leitura. A linha com situação "vence" ou "contrato_vencido" e sem evidência tem a explicação nessa lista. A dúvida vale
   igual com qualquer palpite e com qualquer rótulo do termo, não é critério de prioridade baixa, e o empenho em
   dúvida passa pelos mesmos filtros, como todo empenho.
2- modulo e servico_de_pessoas, sem dúvida: o contrato não define a situação e, enquanto vale, vira critério de
   prioridade baixa com o rótulo da leitura, qualquer que seja o rótulo do termo (decisões 898 e 965). Vencido,
   cancelado ou rescindido, sai da conta, como o contrato de rótulo de termo.
3- fora, sem dúvida: o objeto não é o produto, e o contrato deixa de aparecer na linha (decisões 931 e 976). A regra
   mora numa constante só, CLASSIFICACOES_QUE_NAO_CONTAM.
4- produto_nosso, sem dúvida: o contrato conta, e vale o rótulo do termo. Com o termo específico ele define a
   situação (tem, vence ou contrato_vencido), e com o termo de pacote, sem IA ou serviço de gente ele vira critério de
   prioridade baixa.
Cada evidência e cada critério trazem classificacao_do_contrato e classificacao_em_duvida, e o critério traz
origem_do_rotulo ("termo" ou "classificacao"). O peso de cada rótulo é da conta de prioridade, que outra peça faz:
esta consulta só deixa o rótulo à mão.

Quem ainda não tem o produto, e os órgãos com potencial (14/12/2026). O órgão já tem o produto só na situação
"tem" (SITUACOES_EM_QUE_O_ORGAO_JA_TEM), e nas outras cinco ele ainda não tem: é o que o texto acima já dizia quando
fala que contar como "tem" tiraria o órgão da lista alvo. A regra mora na função ainda_nao_tem, que a consulta usa no
campo ainda_nao_tem de cada linha e que a operação orgaos_com_potencial usa para montar a lista. O passo 6 do desenho
(decisão 987 do registro do Escritório, 13/12/2026): "O sistema entrega os órgãos com potencial de compra, cada um com
os sistemas que ainda não tem, e o órgão sem contrato nenhum entra com todos." orgaos_com_potencial devolve uma linha
por órgão do mapa que ainda não tem pelo menos um dos produtos vendidos ao tipo dele, com os produtos que faltam e,
entre eles, os que estão com contrato vencido, com contrato que vence em até 120 dias, com compra aberta e com
contrato em dúvida. Ela usa as mesmas expressões da consulta (a evidência, a melhor ordem por órgão e produto, o
período lido e os pares do catálogo), em páginas por CNPJ, e não guarda nada. Quem escreve a aba da planilha com essas
linhas é a rodada da nuvem (carga_mapa/orgaos_com_potencial.py).

O nome de cada situação mora num lugar só: as seis constantes logo abaixo (TEM, VENCE, COMPRANDO_AGORA,
CONTRATO_VENCIDO, SEM_EVIDENCIA e NAO_LIDO_AINDA). Trocar um nome é trocar o texto de uma delas, e o SQL usa só o
número da ordem.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from contato import config, contrato_entre_fontes, db, termo_do_contrato
from contato.contrato_potencial import conferir_limite, conferir_produto
from contato.criterio_da_classificacao import LE_A_COMPRA_EM_ANDAMENTO, SQL_MODALIDADE_FORA_DA_VENDA
from contato.publicacao import PedidoInvalido

# O nome de cada situação, num lugar só. O resto do código usa a constante, e o SQL usa o número da ordem.
TEM = "tem"
VENCE = "vence"
COMPRANDO_AGORA = "comprando_agora"
CONTRATO_VENCIDO = "contrato_vencido"
SEM_EVIDENCIA = "sem_evidencia"
NAO_LIDO_AINDA = "nao_lido_ainda"
SITUACOES = (TEM, VENCE, COMPRANDO_AGORA, CONTRATO_VENCIDO, SEM_EVIDENCIA, NAO_LIDO_AINDA)
_COM_EVIDENCIA = {1: TEM, 2: VENCE, 3: COMPRANDO_AGORA, 4: CONTRATO_VENCIDO}  # a ordem em que a linha escolhe
DIAS_PARA_VENCER = 120
# A regra de quem ainda não tem o produto, num lugar só (14/12/2026). O órgão já tem o produto só quando a linha dele
# dá a situação tem. Nas outras cinco situações (vence, comprando agora, contrato vencido, sem evidência e não lido ainda) ele
# ainda não tem, e o produto entra na lista dos sistemas que faltam ao órgão. Tirar ou pôr uma situação aqui muda, de
# uma vez, o campo ainda_nao_tem da consulta e a lista dos órgãos com potencial.
SITUACOES_EM_QUE_O_ORGAO_JA_TEM = (TEM,)
# Os rótulos de evidência da marca de produto (contato/marca.py) com que o contrato não define a situação. Enquanto
# ele vale, vira critério de prioridade baixa. Vencido, cancelado ou rescindido, sai da conta.
EVIDENCIAS_DE_PRIORIDADE_BAIXA = ("pacote", "sem_ia", "servico_de_gente")
# As respostas da leitura do objeto (contato/classificacao_do_contrato.py) que mudam o que o contrato faz na linha,
# quando a linha da classificação está sem dúvida. As duas primeiras deixam o órgão no alvo com o critério de
# prioridade baixa (decisões 898 e 965). "fora" quer dizer que o objeto não é o produto, e o contrato sai da linha
# (decisões 931 e 976). "produto_nosso" não está em nenhuma das duas: nele o contrato conta e vale o rótulo do termo.
CLASSIFICACOES_DE_PRIORIDADE_BAIXA = ("modulo", "servico_de_pessoas")
CLASSIFICACOES_QUE_NAO_CONTAM = ("fora",)
# O grupo de cada publicação dentro da linha: a que define a situação, a que vira critério de prioridade baixa e o
# contrato em dúvida, que nunca conta como tem (TEM) e mantém o órgão na lista alvo até a classificação final (decisão 973).
GRUPO_DA_SITUACAO = "situacao"
GRUPO_DE_PRIORIDADE_BAIXA = "prioridade_baixa"
GRUPO_EM_DUVIDA = "em_duvida"
# As situações que o contrato em dúvida define na linha, pelos mesmos filtros de data de qualquer contrato (Ramon,
# 13/12/2026: "Contrato em dúvida que já venceu é contrato."). TEM fica de fora: o contrato em dúvida que vale por
# mais de 120 dias entra só como dúvida, e o órgão continua na lista alvo.
SITUACOES_QUE_O_CONTRATO_EM_DUVIDA_DEFINE = (VENCE, CONTRATO_VENCIDO)
# A compra em andamento que o modelo leu com dúvida continua valendo como comprando agora e leva a anotação de dúvida
# (13/12/2026). Contrato nunca cai em COMPRANDO_AGORA, e compra nunca cai nas situações da linha de cima.
SITUACOES_QUE_A_COMPRA_EM_DUVIDA_DEFINE = (COMPRANDO_AGORA,)
# De onde vem a dúvida do contrato. Na primeira, quem leu o objeto não teve certeza e deixou um palpite. Na segunda, o
# par de contrato e produto ainda não tem linha na tabela da classificação: o termo de busca achou o contrato e ninguém
# leu o objeto (decisões 986 e 987, de 13/12/2026). O nome fala do objeto do contrato, para não se confundir com a
# situação NAO_LIDO_AINDA, que fala do período do órgão.
ORIGEM_DA_DUVIDA_NA_LEITURA = "leitura_em_duvida"
ORIGEM_DA_DUVIDA_SEM_LEITURA = "objeto_ainda_nao_lido"
ORIGEM_NO_TERMO = "termo"
ORIGEM_NA_CLASSIFICACAO = "classificacao"
# A compra que a fonte suspendeu, revogou ou anulou não está comprando agora (regra de 09/12/2026). No Portal o campo é
# o situacaoCompraId, com o nome em situacaoCompraNome: 1 "Divulgada no PNCP", 2 "Revogada", 3 "Anulada" e 4
# "Suspensa". O leitor (carga_mapa/publicacao.py) guarda o nome na coluna situacao e liga a coluna cancelada nos
# códigos 2 e 3. A suspensa só tem o nome, e por isso a consulta olha as duas colunas. A compra sem situação guardada
# (as linhas que a migração 0010 copiou da tabela antiga) continua contando pela data, porque nada diz que ela parou.
SITUACOES_DE_COMPRA_PARADA = ("suspensa", "revogada", "anulada")

TIPOS_DE_ORGAO = ("prefeitura", "camara", "fundo_saude", "fundo_assistencia", "saae", "rpps", "consorcio",
                  "associacao_de_municipios", "autarquia", "outro")

# O período do órgão lido. Os dias são os do leitor: DIAS_CONFERIDOS_CONTRATOS, DIAS_ABERTOS e DIAS_CONFERIDOS de
# carga_mapa/laco.py. Eles ficam repetidos aqui porque a Lambda banco não leva o pacote do leitor. O mínimo de 98% é só
# desta conta, porque o leitor exige o total inteiro desde 24/12/2026.
# A fonte das listas diárias em que o período lido é medido. Ela vale só para a regra do órgão lido (fontes_lidas): o
# contrato entra na consulta com qualquer fonte, pela marca de produto.
FONTE_DO_PERIODO_LIDO = "pncp"
LISTA_DOS_CONTRATOS = "contrato"
DIAS_DO_PERIODO = 365
DIAS_ABERTOS_NA_FONTE = 2
MINIMO_GRAVADO_PCT = 98
LISTA_DAS_COMPRAS = "compra/8"
DIAS_DAS_COMPRAS = 30
# As sete listas do leitor de hora em hora (MODALIDADES_OUTRAS de carga_mapa/laco.py), na ordem dele, com o nome que a
# resposta mostra. O teste tests/test_situacao.py confere que as listas são as mesmas do leitor.
LISTAS_DO_LEITOR_DE_HORA_EM_HORA = (("compra/6", "pregão eletrônico"), ("compra/7", "pregão presencial"),
                                    ("compra/4", "concorrência eletrônica"), ("compra/5", "concorrência presencial"),
                                    ("compra/9", "inexigibilidade"),
                                    ("compra/12", "credenciamento"), ("compra/3", "concurso"))
# Cada lista leva a fonte dela na linha: a lista de outra fonte que registrar a leitura por data entra aqui como dado.
_LISTAS = (
    (FONTE_DO_PERIODO_LIDO, LISTA_DOS_CONTRATOS, DIAS_DO_PERIODO,
     "contratos e empenhos do Portal Nacional de Contratações Públicas", True),
    (FONTE_DO_PERIODO_LIDO, LISTA_DAS_COMPRAS, DIAS_DAS_COMPRAS,
     "compras por dispensa de licitação do Portal Nacional, a lista do leitor de 15 minutos", False),
    *((FONTE_DO_PERIODO_LIDO, lista, DIAS_DAS_COMPRAS,
       f"avisos de {nome} do Portal Nacional, uma das sete listas do leitor de hora em hora", False)
      for lista, nome in LISTAS_DO_LEITOR_DE_HORA_EM_HORA),
)

LIMITE_PADRAO = 100
LIMITE_MAXIMO = 500
# A página da lista dos órgãos com potencial é por órgão, e não por órgão e produto: cada linha leva só nomes curtos e
# identificadores de produto, e mil delas ficam perto de 500 KB, longe do limite de 6 MB da resposta da função.
LIMITE_PADRAO_DOS_ORGAOS = 1000
LIMITE_MAXIMO_DOS_ORGAOS = 2000
EVIDENCIAS_POR_LINHA = 5

_PADRAO_CNPJ = re.compile(r"^[0-9A-Z]{14}$")
_PADRAO_IBGE = re.compile(r"^[0-9]{7}$")
_PADRAO_UF = re.compile(r"^[A-Z]{2}$")

# A data de fim da própria linha: a maior entre a da publicação e as duas que a conferência de prorrogação e a ligação
# dos termos (contato/termo_do_contrato.py) escrevem.
_FIM_DA_LINHA = "GREATEST({p}.vigencia_fim, {p}.fim_da_vigencia_no_contrato, {p}.fim_da_vigencia_nos_aditivos)"
# A linha que só existia por causa do aditivo e foi encerrada porque o contrato original chegou com outra chave
# (contato/termo_do_contrato.py). Ela não conta em lugar nenhum: o contrato é o da linha do original.
_LINHA_DE_ADITIVO_ENCERRADA = ("({p}.cancelada = 1 AND {p}.tipo IS NOT DISTINCT FROM "
                               f"'{termo_do_contrato.SEM_O_ORIGINAL}')")
# A chave de uma linha da publicacao num texto só, para a lista das cópias caber numa coluna. O chr(31) é o separador
# de campo do ASCII, que nenhuma fonte usa em chave.
_CHAVE_DA_LINHA = "{p}.fonte || chr(31) || {p}.chave_origem"
# As cópias do contrato em outra fonte (15/12/2026): as linhas que a tabela da comparação liga a ele, nos dois
# sentidos, porque quem compara grava a ligação só do lado dele. Cada sentido usa um índice da tabela (a chave
# primária e o índice pela outra fonte). A subconsulta devolve sempre uma linha: sem cópia, todas as colunas vêm
# vazias. A data de fim das cópias deixa de fora a cópia cancelada na fonte. A linha de aditivo encerrada não conta
# como cópia (a coluna chaves), e a classificação que ela já tem continua valendo para a cópia ligada a ela (_HERDADA).
_COPIAS = f"""LEFT JOIN LATERAL (
      SELECT MAX({_FIM_DA_LINHA.format(p="o")}) FILTER (WHERE o.cancelada = 0) AS fim,
             MAX(COALESCE(o.rescindido, 0)) AS rescindido,
             MIN(o.rescindido_em) FILTER (WHERE COALESCE(o.rescindido, 0) = 1) AS rescindido_em,
             MIN(o.cancelada) AS cancelada, ARRAY_AGG({_CHAVE_DA_LINHA.format(p="o")})
               FILTER (WHERE NOT {_LINHA_DE_ADITIVO_ENCERRADA.format(p="o")}) AS chaves,
             ARRAY_AGG(o.fonte) AS fontes, ARRAY_AGG(o.chave_origem) AS chaves_origem
      FROM ({contrato_entre_fontes.ligadas_a("p")}) ligada
      JOIN publicacao o ON o.fonte = ligada.fonte AND o.chave_origem = ligada.chave_origem AND o.etapa = 'contrato'
    ) copia ON p.etapa = 'contrato'"""
# O que vale para o contrato, juntando a linha e as cópias dela. Cada regra mora numa linha desta subconsulta:
# cancelado: o contrato só conta como cancelado quando a linha e todas as cópias estão canceladas na fonte.
# rescindido e rescindido_em: a rescisão de qualquer cópia vale para o contrato, na primeira data (a mesma regra de
#   contato/termo_do_contrato.py para duas rescisões do mesmo contrato).
# fim_entre_as_copias: "Quando as cópias discordam na data de fim, vale a maior." A linha cancelada não empresta a
#   data dela, e quando todas estão canceladas a coluna mostra a data da própria linha.
_VALE = f"""CROSS JOIN LATERAL (
      SELECT (p.cancelada = 1 AND COALESCE(copia.cancelada, 1) = 1) AS cancelado,
             (COALESCE(p.rescindido, 0) = 1 OR COALESCE(copia.rescindido, 0) = 1) AS rescindido,
             LEAST(CASE WHEN COALESCE(p.rescindido, 0) = 1 THEN p.rescindido_em END, copia.rescindido_em) AS rescindido_em,
             COALESCE(GREATEST(CASE WHEN p.cancelada = 0 THEN {_FIM_DA_LINHA.format(p="p")} END, copia.fim),
                      {_FIM_DA_LINHA.format(p="p")}) AS fim_entre_as_copias
    ) vale"""
# A data de fim que vale: a da rescisão, quando o contrato foi rescindido com data, e senão a maior entre as cópias.
_FIM = "COALESCE(vale.rescindido_em, vale.fim_entre_as_copias)"
_COMPRA_PARADA = ("(p.cancelada = 1 OR LOWER(BTRIM(COALESCE(p.situacao, ''))) IN ("
                  + ", ".join(f"'{nome}'" for nome in SITUACOES_DE_COMPRA_PARADA) + "))")
# ordem_do_documento é a situação da própria publicação. ordem é a que a linha usa: vazia no contrato de prioridade
# baixa e no contrato em dúvida que vale por mais de 120 dias. _ENTRA tira da evidência o contrato de prioridade
# baixa que já venceu (a ordem 4).
_ORDEM_DO_DOCUMENTO = f"""CASE
      WHEN p.etapa = 'contrato' AND vale.cancelado THEN 4
      WHEN p.etapa = 'contrato' AND vale.rescindido AND vale.rescindido_em IS NULL THEN 4
      WHEN p.etapa = 'contrato' AND {_FIM} < %(hoje)s THEN 4
      WHEN p.etapa = 'contrato' AND {_FIM} <= %(vence_ate)s THEN 2
      WHEN p.etapa = 'contrato' THEN 1
      WHEN p.etapa = 'compra' AND NOT {_COMPRA_PARADA} AND p.encerra_em > %(agora)s THEN 3
    END"""
def _entre_aspas(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{valor}'" for valor in valores)


# A leitura do objeto (a linha c, de classificacao_do_contrato_potencial) vale no contrato e, com
# LE_A_COMPRA_EM_ANDAMENTO, na compra. Todo contrato cai em um de três casos: lido sem dúvida (em_duvida = 0), lido com
# dúvida (em_duvida = 1) e ainda não lido (sem linha na tabela, e aí c.em_duvida vem vazio). A compra lida cai nos dois
# primeiros, com as mesmas expressões do contrato, e a compra ainda não lida não é dúvida. IS NOT DISTINCT FROM e
# IS NULL devolvem verdadeiro ou falso, nunca vazio, e por isso nenhuma expressão abaixo some com uma publicação por
# engano.
_ETAPA_COM_LEITURA = "p.etapa IN ('contrato', 'compra')" if LE_A_COMPRA_EM_ANDAMENTO else "p.etapa = 'contrato'"
_DUVIDA_DA_LEITURA = f"({_ETAPA_COM_LEITURA} AND c.em_duvida IS NOT DISTINCT FROM 1)"
_AINDA_NAO_LIDO = "(p.etapa = 'contrato' AND c.em_duvida IS NULL)"
_EM_DUVIDA = f"({_DUVIDA_DA_LEITURA} OR {_AINDA_NAO_LIDO})"
_ORIGEM_DA_DUVIDA = (f"CASE WHEN {_DUVIDA_DA_LEITURA} THEN '{ORIGEM_DA_DUVIDA_NA_LEITURA}' "
                     f"WHEN {_AINDA_NAO_LIDO} THEN '{ORIGEM_DA_DUVIDA_SEM_LEITURA}' END")
_LIDO = f"({_ETAPA_COM_LEITURA} AND c.em_duvida IS NOT DISTINCT FROM 0)"
_BAIXA_PELA_LEITURA = f"({_LIDO} AND c.classificacao IN ({_entre_aspas(CLASSIFICACOES_DE_PRIORIDADE_BAIXA)}))"
_FORA_PELA_LEITURA = f"({_LIDO} AND c.classificacao IN ({_entre_aspas(CLASSIFICACOES_QUE_NAO_CONTAM)}))"
_BAIXA_PELO_TERMO = f"(p.etapa = 'contrato' AND m.evidencia IN ({_entre_aspas(EVIDENCIAS_DE_PRIORIDADE_BAIXA)}))"
_BAIXA = f"(NOT {_EM_DUVIDA} AND ({_BAIXA_PELA_LEITURA} OR {_BAIXA_PELO_TERMO}))"
_GRUPO = (f"CASE WHEN {_EM_DUVIDA} THEN '{GRUPO_EM_DUVIDA}' WHEN {_BAIXA} THEN '{GRUPO_DE_PRIORIDADE_BAIXA}' "
          f"ELSE '{GRUPO_DA_SITUACAO}' END")
# O rótulo do critério de prioridade baixa e de onde ele veio. A leitura do objeto passa na frente do rótulo do termo.
_ROTULO = (f"CASE WHEN {_EM_DUVIDA} THEN NULL WHEN {_BAIXA_PELA_LEITURA} THEN c.classificacao "
           f"WHEN {_BAIXA_PELO_TERMO} THEN m.evidencia END")
_ORIGEM_DO_ROTULO = (f"CASE WHEN {_EM_DUVIDA} THEN NULL WHEN {_BAIXA_PELA_LEITURA} THEN '{ORIGEM_NA_CLASSIFICACAO}' "
                     f"WHEN {_BAIXA_PELO_TERMO} THEN '{ORIGEM_NO_TERMO}' END")
# A ordem que a linha usa. O contrato em dúvida entra nela quando o filtro de data o põe em VENCE ou em
# CONTRATO_VENCIDO, e a compra lida com dúvida entra quando está em andamento (COMPRANDO_AGORA). O grupo continua
# sendo o da dúvida, que é a anotação que a publicação leva junto.
_ORDENS_DA_DUVIDA = ", ".join(str(ordem) for ordem, nome in _COM_EVIDENCIA.items()
                              if nome in (*SITUACOES_QUE_O_CONTRATO_EM_DUVIDA_DEFINE,
                                          *SITUACOES_QUE_A_COMPRA_EM_DUVIDA_DEFINE))
_ORDEM_NA_LINHA = (f"CASE WHEN {_GRUPO} = '{GRUPO_DA_SITUACAO}' "
                   f"OR ({_EM_DUVIDA} AND {_ORDEM_DO_DOCUMENTO} IN ({_ORDENS_DA_DUVIDA})) THEN {_ORDEM_DO_DOCUMENTO} END")
_COLUNAS = f"""{{dono}}.cnpj AS cnpj_do_orgao, m.produto, m.termo, m.evidencia AS tipo_de_evidencia, p.fonte,
    p.chave_origem, p.etapa, p.tipo AS tipo_do_documento, p.cnpj_orgao AS cnpj_de_quem_assinou, p.orgao AS quem_assinou,
    p.unidade AS unidade_que_assinou, a.tipo AS tipo_de_quem_assinou, p.objeto, p.valor_estimado, p.valor_final,
    p.assinada_em, p.vigencia_inicio, p.vigencia_fim, {_FIM} AS fim_da_vigencia_conferido,
    p.conferida_em AS prorrogacao_conferida_em, p.cancelada, vale.rescindido::integer AS rescindido,
    vale.rescindido_em, COALESCE(CARDINALITY(copia.chaves), 0) AS copias_em_outra_fonte, copia.chaves AS copias,
    p.encerra_em,
    p.link_fonte, p.situacao AS situacao_na_fonte, c.classificacao AS classificacao_do_contrato,
    (c.em_duvida = 1) AS classificacao_em_duvida, c.herdada_de_copia AS classificacao_herdada_de_copia,
    {_ORDEM_DO_DOCUMENTO} AS ordem_do_documento, {_GRUPO} AS grupo,
    {_ROTULO} AS rotulo, {_ORIGEM_DO_ROTULO} AS origem_do_rotulo, {_ORIGEM_DA_DUVIDA} AS origem_da_duvida,
    {_ORDEM_NA_LINHA} AS ordem"""
# Sai da evidência o contrato lido como fora do produto e o contrato de prioridade baixa que já venceu (a ordem 4). O
# contrato em dúvida fica, vencido ou não: o vencido conta como contrato vencido, com a anotação de dúvida.
# A compra lida segue as mesmas duas saídas (13/12/2026, com LE_A_COMPRA_EM_ANDAMENTO de
# contato/criterio_da_classificacao.py): a lida como fora sai por _FORA_PELA_LEITURA, e a de prioridade baixa sai
# quando deixa de estar em andamento, que na compra é a ordem vazia (fechou ou parou na fonte). É o par do contrato de
# prioridade baixa que venceu. A compra em dúvida fica, como o contrato em dúvida.
# A linha de aditivo encerrada também sai (16/12/2026): o contrato dela já conta pela linha do original.
_NAO_VALE_MAIS = f"({_ORDEM_DO_DOCUMENTO} = 4 OR (p.etapa = 'compra' AND {_ORDEM_DO_DOCUMENTO} IS NULL))"
_ENTRA = (f"p.etapa IN ('contrato', 'compra') AND NOT {_FORA_PELA_LEITURA} "
          f"AND NOT ({_BAIXA} AND {_NAO_VALE_MAIS}) AND NOT {_LINHA_DE_ADITIVO_ENCERRADA.format(p='p')} "
          f"AND NOT (p.etapa = 'compra' AND {SQL_MODALIDADE_FORA_DA_VENDA})")
# A classificação herdada da cópia (15/12/2026). Palavras do Ramon, 15/12/2026, por volta das 11:05: "mas no caso, só
# os contratos que não são repetidos, né? Independente da fonte, se o contrato é repetido, não justifica re-classificar
# ele." O contrato repetido não vai ao modelo (contato/classificacao_do_contrato.py tira da fila), e aqui ele usa a
# classificação da cópia: quando a linha não tem classificação própria, vale a da cópia ligada com marca do mesmo
# produto, lida pelo termo que achou a cópia. Com mais de uma cópia classificada vale a de menor chave. A
# classificação própria, quando existe, passa na frente. O apelido c continua sendo a classificação que a linha usa.
_HERDADA = """LEFT JOIN LATERAL (
      SELECT h.classificacao, h.em_duvida
      FROM unnest(copia.fontes, copia.chaves_origem) AS k (fonte, chave_origem)
      JOIN contrato_potencial mk ON mk.fonte = k.fonte AND mk.chave_origem = k.chave_origem AND mk.produto = m.produto
      JOIN classificacao_do_contrato_potencial h ON h.fonte = mk.fonte AND h.chave_origem = mk.chave_origem
        AND h.produto = mk.produto AND h.termo = mk.termo
      ORDER BY k.fonte, k.chave_origem LIMIT 1
    ) herdada ON propria.fonte IS NULL
    CROSS JOIN LATERAL (
      SELECT COALESCE(propria.classificacao, herdada.classificacao) AS classificacao,
             COALESCE(propria.em_duvida, herdada.em_duvida) AS em_duvida,
             (propria.fonte IS NULL AND herdada.classificacao IS NOT NULL) AS herdada_de_copia
    ) c"""
# A classificação entra pelo mesmo termo que achou o contrato. A lida por outro termo fica guardada e não entra,
# porque a regra que junta duas leituras do mesmo contrato ainda não existe (migração 0021). Sem a linha do mesmo
# termo, o contrato vale como ainda não lido.
_MARCADA = f"""FROM contrato_potencial m
    JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem
    JOIN orgao a ON a.cnpj = p.cnpj_orgao
    LEFT JOIN classificacao_do_contrato_potencial propria ON propria.fonte = m.fonte
      AND propria.chave_origem = m.chave_origem AND propria.produto = m.produto AND propria.termo = m.termo
    {_COPIAS}
    {_HERDADA}
    {_VALE}"""
# Quem assina pela prefeitura: os dois tipos de fundo do mapa, e a secretaria e o fundo que o mapa guarda como "outro".
_CONTA_PARA_A_PREFEITURA = (r"(a.tipo IN ('fundo_saude', 'fundo_assistencia') "
                            r"OR (a.tipo = 'outro' AND a.razao ~* '\m(SECRETARIA|FUNDO)\M'))")
_PREFEITURA_DA_CIDADE = ("JOIN orgao prefeitura ON prefeitura.ibge = a.ibge AND prefeitura.tipo = 'prefeitura' "
                         "AND prefeitura.cnpj <> a.cnpj")
# As duas junções ficam separadas, cada uma por igualdade, para o banco usar o índice do CNPJ nas duas.
_EVIDENCIA = f"""SELECT {_COLUNAS.format(dono="a")} {_MARCADA}
    JOIN par ON par.produto = m.produto AND par.tipo_de_orgao = a.tipo
    WHERE {_ENTRA}{{filtro_do_orgao}}
  UNION ALL
  SELECT {_COLUNAS.format(dono="prefeitura")} {_MARCADA}
    {_PREFEITURA_DA_CIDADE}
    JOIN par ON par.produto = m.produto AND par.tipo_de_orgao = 'prefeitura'
    WHERE {_ENTRA} AND {_CONTA_PARA_A_PREFEITURA}{{filtro_da_prefeitura}}"""
# Os dois comandos pequenos que rodam antes da evidência quando o pedido diz os órgãos (16/12/2026): quem assina por
# eles, com o tipo de órgão em que o contrato conta, e as marcas das publicações de quem assina. A lista das marcas
# entra no corte da evidência (_cortes). Sem ela, o banco não tinha como saber que o órgão tem poucas marcas e abria a
# publicação de todas as marcas do país, uma a uma, para ficar com as dele: na nuvem, um órgão e um produto liam perto
# de 22 mil páginas do disco e levavam 14 segundos. Os dois comandos usam as mesmas peças da evidência (a junção com a
# prefeitura e quem conta para ela), para a lista nunca perder uma marca que a evidência aceita. A lista leva a chave
# sem a fonte: a mesma chave em duas fontes só deixa passar uma linha a mais, que o corte do órgão tira.
_QUEM_ASSINA = f"""SELECT a.cnpj, a.tipo AS conta_como FROM orgao a WHERE TRUE{{filtro_do_orgao}}
  UNION ALL
  SELECT a.cnpj, prefeitura.tipo FROM orgao a
    {_PREFEITURA_DA_CIDADE}
    WHERE {_CONTA_PARA_A_PREFEITURA}{{filtro_da_prefeitura}}"""
# As marcas saem em duas partes desde 31/12/2026, para o banco não abrir a publicação de cada marca do país, que levava de 7
# a 8 segundos por página da lista dos órgãos com potencial. A chave do Portal começa com o CNPJ do órgão, e a primeira
# parte lê só a tabela das marcas. A segunda procura cada marca num índice pequeno, o da migração 0038, que só tem as
# publicações em que o CNPJ do órgão não está no começo da chave e repete a condição dele com o mesmo texto. Juntas, elas
# trazem toda marca de quem assina. A procura uma a uma, em ordem de chave, fica escrita na consulta (LATERAL e LIMIT 1)
# porque o banco não sabe que essas publicações são poucas e voltaria a abrir a linha de cada uma na tabela.
_MARCAS_DE_QUEM_ASSINA = """SELECT m.chave_origem FROM contrato_potencial m
    WHERE LEFT(m.chave_origem, 14) = ANY(%(assinam)s) AND m.produto = ANY(%(vendidos)s)
  UNION
  SELECT p.chave_origem FROM (SELECT DISTINCT m.fonte, m.chave_origem FROM contrato_potencial m
                              WHERE m.produto = ANY(%(vendidos)s) ORDER BY m.fonte, m.chave_origem) k
    CROSS JOIN LATERAL (SELECT u.chave_origem FROM publicacao u
                        WHERE u.fonte = k.fonte AND u.chave_origem = k.chave_origem
                          AND u.cnpj_orgao <> LEFT(u.chave_origem, 14) AND u.cnpj_orgao = ANY(%(assinam)s) LIMIT 1) p"""
_DA_PAGINA = " AND {dono}.cnpj = ANY(%(cnpjs)s)"  # a condição dos órgãos da página, no formato que _cortes recebe
# O par de cópias conta como um contrato só (15/12/2026). Das cópias ligadas que entram na evidência do mesmo órgão e
# produto fica a de menor chave (fonte, chave_origem), e as outras saem. A linha sem cópia passa direto. A cópia que
# não entra na evidência (sem marca do produto, lida como fora, de órgão sem CNPJ) não tira a outra da conta.
# O NOT EXISTS fica sem OR, para o banco resolver por junção pela igualdade de órgão e produto, e o lado de dentro só
# tem as linhas com cópia, que são poucas. Na linha sem cópia a lista vem vazia, a comparação com ANY não casa, e ela
# passa direto.
_SEM_REPETIR = f"""evidencia_de_cada_linha AS ({_EVIDENCIA}),
  evidencia AS (
    SELECT e.* FROM evidencia_de_cada_linha e
    WHERE NOT EXISTS (
      SELECT 1 FROM evidencia_de_cada_linha o
      WHERE o.cnpj_do_orgao = e.cnpj_do_orgao AND o.produto = e.produto AND o.etapa = 'contrato'
        AND o.copias IS NOT NULL AND (o.fonte, o.chave_origem) < (e.fonte, e.chave_origem)
        AND {_CHAVE_DA_LINHA.format(p="o")} = ANY(e.copias)))"""
_PAR = "par (produto, tipo_de_orgao) AS (SELECT * FROM unnest(%(produtos)s::text[], %(tipos)s::text[]))"
_MELHOR = ("melhor AS (SELECT cnpj_do_orgao, produto, MIN(ordem) AS ordem, "
           f"COUNT(*) FILTER (WHERE grupo = '{GRUPO_DA_SITUACAO}') AS evidencias, "
           f"COUNT(*) FILTER (WHERE grupo = '{GRUPO_DE_PRIORIDADE_BAIXA}') AS de_prioridade_baixa, "
           f"COUNT(*) FILTER (WHERE grupo = '{GRUPO_EM_DUVIDA}') AS em_duvida, "
           f"COUNT(*) FILTER (WHERE origem_da_duvida = '{ORIGEM_DA_DUVIDA_SEM_LEITURA}') AS ainda_nao_lidos "
           "FROM evidencia GROUP BY cnpj_do_orgao, produto)")
_LINHAS = f"""WITH {_PAR}, {_SEM_REPETIR}, {_MELHOR}
  SELECT o.cnpj, o.razao, o.tipo, o.ibge, mu.nome AS municipio, mu.uf, par.produto, melhor.ordem,
         COALESCE(melhor.evidencias, 0) AS evidencias, COALESCE(melhor.de_prioridade_baixa, 0) AS de_prioridade_baixa,
         COALESCE(melhor.em_duvida, 0) AS em_duvida, COALESCE(melhor.ainda_nao_lidos, 0) AS ainda_nao_lidos
  FROM orgao o
  JOIN municipio mu ON mu.ibge = o.ibge
  JOIN par ON par.tipo_de_orgao = o.tipo
  LEFT JOIN melhor ON melhor.cnpj_do_orgao = o.cnpj AND melhor.produto = par.produto
  WHERE (o.cnpj, par.produto) > (%(depois_cnpj)s, %(depois_produto)s){{filtro}}
  ORDER BY o.cnpj, par.produto LIMIT %(limite)s"""
_EVIDENCIAS = f"""WITH {_PAR}, {_SEM_REPETIR}
  SELECT * FROM (
    SELECT e.*, ROW_NUMBER() OVER (PARTITION BY e.cnpj_do_orgao, e.produto, e.grupo
                                   ORDER BY e.ordem_do_documento, e.fim_da_vigencia_conferido DESC NULLS LAST, e.fonte,
                                            e.chave_origem) AS posicao
    FROM evidencia e) numerada
  WHERE posicao <= %(por_linha)s ORDER BY cnpj_do_orgao, produto, grupo, posicao"""
_CONTAGEM = f"""WITH {_PAR}, {_SEM_REPETIR}, {_MELHOR}
  SELECT par.produto, o.tipo AS tipo_de_orgao, melhor.ordem,
         COALESCE(melhor.de_prioridade_baixa, 0) > 0 AS com_criterio,
         COALESCE(melhor.em_duvida, 0) > 0 AS com_duvida,
         COALESCE(melhor.ainda_nao_lidos, 0) > 0 AS com_nao_lido, COUNT(*) AS orgaos
  FROM orgao o
  JOIN par ON par.tipo_de_orgao = o.tipo
  LEFT JOIN melhor ON melhor.cnpj_do_orgao = o.cnpj AND melhor.produto = par.produto
  GROUP BY 1, 2, 3, 4, 5, 6"""
# A prova da conferência com qualquer fonte: os contratos da evidência por fonte e pela situação do próprio contrato.
# O contrato que conta para o órgão que assinou e para a prefeitura, ou para dois produtos, é contado uma vez.
_CONTRATOS_POR_FONTE = f"""WITH {_PAR}, {_SEM_REPETIR}
  SELECT fonte, ordem_do_documento, COUNT(DISTINCT chave_origem) AS contratos
  FROM evidencia WHERE etapa = 'contrato' GROUP BY fonte, ordem_do_documento ORDER BY fonte, ordem_do_documento"""
# A lista dos órgãos com potencial lê em duas consultas separadas, e nunca numa junção com LIMIT: uma página de órgãos
# pela ordem do CNPJ, com a mesma junção com o município que a consulta da situação usa, e a melhor ordem de cada par
# de órgão e produto só dos órgãos da página, com os mesmos cortes que a consulta usa para as evidências (_cortes).
_ORGAOS_DA_PAGINA = """SELECT o.cnpj, o.razao, o.tipo, mu.nome AS municipio, mu.uf
  FROM orgao o
  JOIN municipio mu ON mu.ibge = o.ibge
  WHERE o.tipo = ANY(%(tipos_que_compram)s) AND o.cnpj > %(depois)s
  ORDER BY o.cnpj LIMIT %(limite)s"""
_MELHOR_DOS_ORGAOS = f"""WITH {_PAR}, {_SEM_REPETIR}, {_MELHOR}
  SELECT cnpj_do_orgao, produto, ordem, em_duvida FROM melhor"""
# Quantos órgãos do mapa contam para a prefeitura da cidade, por tipo: os dois fundos e o "outro" reconhecido pelo nome.
_QUEM_ASSINA_PELA_PREFEITURA = (f"SELECT a.tipo, COUNT(*) AS orgaos FROM orgao a WHERE {_CONTA_PARA_A_PREFEITURA} "
                                "GROUP BY a.tipo ORDER BY a.tipo")
_DIAS_INTEIROS = """SELECT COUNT(DISTINCT dia) AS inteiros FROM progresso_da_leitura_por_data_e_fonte
  WHERE fonte = %(fonte)s AND lista = %(lista)s AND dia BETWEEN %(primeiro)s AND %(ultimo)s
    AND (total_fonte IS NULL OR total_gravado * 100 >= total_fonte * %(minimo)s)"""
_CAMPOS_DA_EVIDENCIA = ("fonte", "chave_origem", "etapa", "tipo_do_documento", "termo", "tipo_de_evidencia",
                        "cnpj_de_quem_assinou", "quem_assinou", "unidade_que_assinou", "tipo_de_quem_assinou", "objeto",
                        "valor_estimado", "valor_final", "assinada_em", "vigencia_inicio", "vigencia_fim",
                        "fim_da_vigencia_conferido", "prorrogacao_conferida_em", "cancelada", "rescindido", "rescindido_em",
                        "copias_em_outra_fonte", "encerra_em",
                        "situacao_na_fonte", "link_fonte", "classificacao_do_contrato", "classificacao_em_duvida",
                        "classificacao_herdada_de_copia")


def pares_vendidos(caminho: Path | None = None) -> list[tuple[str, str]]:
    """Os pares de produto e tipo de órgão que a empresa vende, na ordem do catálogo: o campo quem_compra de cada bloco.

    O produto sem quem_compra não tem par e não aparece na consulta. O tipo que não existe no mapa de órgãos levanta
    ConfigError, para um erro de digitação no catálogo não esconder um produto inteiro."""
    pares: list[tuple[str, str]] = []
    for produto, bloco in config.produtos_da_captacao(caminho).items():
        tipos = bloco.get("quem_compra") or []
        if not isinstance(tipos, list) or any(tipo not in TIPOS_DE_ORGAO for tipo in tipos):
            raise config.ConfigError(f"produto {produto!r} com quem_compra fora dos tipos de orgao: {tipos!r}")
        pares.extend((produto, tipo) for tipo in tipos)
    return pares


def _momento(agora: str | None) -> tuple[str, dt.date]:
    agora = agora or db.agora_iso()
    return agora, dt.date.fromisoformat(agora[:10])


def fontes_lidas(con: db.Conexao, hoje: dt.date) -> list[dict]:
    """Cada lista lida, quantos dias fechados do período ela tem inteiros e se ela entra na regra do órgão lido."""
    fontes = []
    for fonte, lista, dias, o_que_e, conta in _LISTAS:
        primeiro = hoje - dt.timedelta(days=dias)
        ultimo = hoje - dt.timedelta(days=DIAS_ABERTOS_NA_FONTE + 1)
        esperados = dias - DIAS_ABERTOS_NA_FONTE
        inteiros = int(con.execute(_DIAS_INTEIROS, {
            "fonte": fonte, "lista": lista, "primeiro": primeiro.isoformat(), "ultimo": ultimo.isoformat(),
            "minimo": MINIMO_GRAVADO_PCT}).fetchone()["inteiros"])
        fontes.append({"fonte": fonte, "lista": lista, "o_que_e": o_que_e, "primeiro_dia": primeiro.isoformat(),
                       "ultimo_dia": ultimo.isoformat(), "dias_do_periodo": esperados, "dias_lidos_inteiros": inteiros,
                       "lida_inteira": inteiros >= esperados, "conta_para_orgao_lido": conta})
    return fontes


def periodo_lido(fontes: list[dict]) -> bool:
    """O período conta como lido quando toda lista que entra na regra está inteira."""
    return all(fonte["lida_inteira"] for fonte in fontes if fonte["conta_para_orgao_lido"])


def _situacao(ordem: Any, lido: bool) -> str:
    if ordem is not None:
        return _COM_EVIDENCIA[int(ordem)]
    return SEM_EVIDENCIA if lido else NAO_LIDO_AINDA


def ainda_nao_tem(situacao: str) -> bool:
    """A regra de quem ainda não tem o produto, num lugar só: toda situação fora de SITUACOES_EM_QUE_O_ORGAO_JA_TEM."""
    return situacao not in SITUACOES_EM_QUE_O_ORGAO_JA_TEM


def _texto(valor: Any, nome: str, padrao: re.Pattern, exemplo: str) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not padrao.match(valor):
        raise PedidoInvalido(f"{nome} tem de vir no formato de {exemplo}")
    return valor


def _depois_de(depois_de: Any) -> tuple[str, str]:
    if depois_de is None:
        return ("", "")
    if (not isinstance(depois_de, (list, tuple)) or len(depois_de) != 2
            or not all(isinstance(parte, str) for parte in depois_de)):
        raise PedidoInvalido("depois_de tem de ser a lista [cnpj_do_orgao, produto] que a pagina anterior devolveu")
    return (depois_de[0], depois_de[1])


def _valores(agora: str, hoje: dt.date, pares: list[tuple[str, str]]) -> dict:
    return {"agora": agora, "hoje": hoje.isoformat(),
            "vence_ate": (hoje + dt.timedelta(days=DIAS_PARA_VENCER)).isoformat(),
            "produtos": [produto for produto, _ in pares], "tipos": [tipo for _, tipo in pares]}


def _cortes(con: db.Conexao, valores: dict, dos_orgaos: str) -> tuple[dict, dict]:
    """Os dois cortes da evidência, o de quem assina e o da prefeitura, com os valores do comando que os usa.

    Entrada: dos_orgaos é a condição que diz os órgãos do pedido, com {dono} no lugar de quem recebe a linha, e vem
    vazia quando o pedido é do mapa inteiro. O que acontece: com a condição, a função lê a lista das marcas de quem
    assina por esses órgãos, só dos produtos vendidos ao tipo deles, e põe a lista nos dois cortes. O segundo comando
    do mesmo pedido usa a lista que o primeiro já leu, porque os órgãos da página saem dos órgãos do pedido. A lista só
    tira linha que a condição dos órgãos e os pares de produto e tipo já tirariam, e por isso a resposta não muda."""
    do_produto = " AND m.produto = %(produto)s" if "produto" in valores else ""
    do_orgao, da_prefeitura = dos_orgaos.format(dono="a"), dos_orgaos.format(dono="prefeitura")
    if dos_orgaos and "marcas" not in valores:
        assinam = con.execute(_QUEM_ASSINA.format(filtro_do_orgao=do_orgao, filtro_da_prefeitura=da_prefeitura),
                              valores).fetchall()
        conta_como = {orgao["conta_como"] for orgao in assinam}
        vendidos = {produto for produto, tipo in zip(valores["produtos"], valores["tipos"])
                    if tipo in conta_como and valores.get("produto") in (None, produto)}
        marcas = con.execute(_MARCAS_DE_QUEM_ASSINA, {"assinam": sorted({orgao["cnpj"] for orgao in assinam}),
                                                      "vendidos": sorted(vendidos)}).fetchall()
        valores = {**valores, "marcas": sorted(marca["chave_origem"] for marca in marcas)}
    das_marcas = " AND m.chave_origem = ANY(%(marcas)s)" if "marcas" in valores else ""
    return {"filtro_do_orgao": do_produto + do_orgao + das_marcas,
            "filtro_da_prefeitura": do_produto + da_prefeitura + das_marcas}, valores


def consultar(con: db.Conexao, produto: Any = None, situacao: Any = None, tipo_de_orgao: Any = None, cnpj: Any = None,
              ibge: Any = None, uf: Any = None, prioridade_baixa: Any = None, depois_de: Any = None,
              limite: Any = None, *, agora: str | None = None, pares: list[tuple[str, str]] | None = None) -> dict:
    """Uma página de linhas de órgão e produto, cada uma com a situação e as publicações que a explicam.

    Os sete filtros são opcionais e somam: produto, situacao, tipo_de_orgao, cnpj, ibge (a cidade), uf e
    prioridade_baixa (true traz só a linha com o critério, false só a sem ele). depois_de é o campo proxima da página
    anterior, e limite é o tamanho da página (100 quando não vem, 500 no máximo). Cada linha traz até 5 evidências, da
    que define a situação para as demais, até 5 contratos do critério de prioridade baixa e até 5 contratos em
    dúvida, com a contagem de cada grupo ao lado. O contrato em dúvida que vence em até 120 dias ou já venceu define a
    situação da linha e fica na lista contrato_em_duvida, com situacao_do_contrato dizendo qual das duas e
    origem_da_duvida dizendo se a leitura ficou em dúvida ou se o objeto ainda não foi lido.
    agora e pares são trocados no teste: a hora de Brasília e os pares do catálogo quando não vêm."""
    produto = conferir_produto(produto)
    if situacao is not None and situacao not in SITUACOES:
        raise PedidoInvalido(f"situacao tem de ser uma de: {', '.join(SITUACOES)}")
    if prioridade_baixa is not None and not isinstance(prioridade_baixa, bool):
        raise PedidoInvalido("prioridade_baixa tem de ser true ou false")
    if tipo_de_orgao is not None and tipo_de_orgao not in TIPOS_DE_ORGAO:
        raise PedidoInvalido(f"tipo_de_orgao tem de ser um de: {', '.join(TIPOS_DE_ORGAO)}")
    cnpj = _texto(cnpj, "cnpj", _PADRAO_CNPJ, "14 caracteres, sem ponto nem barra")
    ibge = _texto(ibge, "ibge", _PADRAO_IBGE, "7 digitos")
    uf = _texto(uf, "uf", _PADRAO_UF, "duas letras maiusculas")
    limite = conferir_limite(limite, LIMITE_PADRAO, LIMITE_MAXIMO)
    depois_cnpj, depois_produto = _depois_de(depois_de)
    agora, hoje = _momento(agora)
    fontes = fontes_lidas(con, hoje)
    lido = periodo_lido(fontes)

    valores = {**_valores(agora, hoje, pares_vendidos() if pares is None else pares), "depois_cnpj": depois_cnpj,
               "depois_produto": depois_produto, "limite": limite + 1}
    filtro, dos_orgaos = "", ""
    for nome, valor, coluna, na_evidencia in (("produto", produto, "par.produto", None),  # _cortes põe o do produto
                                              ("tipo_de_orgao", tipo_de_orgao, "o.tipo", None),
                                              ("cnpj", cnpj, "o.cnpj", "{dono}.cnpj"),
                                              ("ibge", ibge, "o.ibge", "{dono}.ibge"), ("uf", uf, "mu.uf", None)):
        if valor is None:
            continue
        valores[nome] = valor
        filtro += f" AND {coluna} = %({nome})s"
        if na_evidencia:  # o mesmo corte dentro da evidência, para o banco não somar a base inteira
            dos_orgaos += f" AND {na_evidencia} = %({nome})s"
    if situacao in _COM_EVIDENCIA.values():
        valores["ordem"] = next(ordem for ordem, nome in _COM_EVIDENCIA.items() if nome == situacao)
        filtro += " AND melhor.ordem = %(ordem)s"
    elif situacao is not None:  # sem_evidencia e nao_lido_ainda são a mesma linha, e o período lido diz qual das duas
        filtro += " AND melhor.ordem IS NULL" if (situacao == SEM_EVIDENCIA) == lido else " AND FALSE"
    if prioridade_baixa is not None:
        filtro += " AND COALESCE(melhor.de_prioridade_baixa, 0) " + ("> 0" if prioridade_baixa else "= 0")

    cortes, valores = _cortes(con, valores, dos_orgaos)
    lidas = con.execute(_LINHAS.format(filtro=filtro, **cortes), valores).fetchall()
    pagina = lidas[:limite]
    evidencias: dict[tuple[str, str], list[dict]] = {}
    criterios: dict[tuple[str, str], list[dict]] = {}
    duvidas: dict[tuple[str, str], list[dict]] = {}
    cnpjs = sorted({linha["cnpj"] for linha in pagina
                    if linha["evidencias"] or linha["de_prioridade_baixa"] or linha["em_duvida"]})
    if cnpjs:
        cortes, valores = _cortes(con, {**valores, "cnpjs": cnpjs, "por_linha": EVIDENCIAS_POR_LINHA}, _DA_PAGINA)
        for achada in con.execute(_EVIDENCIAS.format(**cortes), valores).fetchall():
            item = {campo: achada[campo] for campo in _CAMPOS_DA_EVIDENCIA}
            chave = (achada["cnpj_do_orgao"], achada["produto"])
            do_contrato = _COM_EVIDENCIA.get(achada["ordem_do_documento"])
            if achada["grupo"] == GRUPO_DE_PRIORIDADE_BAIXA:  # não define a situação e volta como critério de prioridade
                criterios.setdefault(chave, []).append({
                    "rotulo": achada["rotulo"], "origem_do_rotulo": achada["origem_do_rotulo"],
                    "situacao_do_contrato": do_contrato, **item})
            elif achada["grupo"] == GRUPO_EM_DUVIDA:  # nunca conta como TEM, e o órgão continua na lista alvo
                duvidas.setdefault(chave, []).append({"origem_da_duvida": achada["origem_da_duvida"],
                                                      "situacao_do_contrato": do_contrato, **item})
            else:
                item["situacao"] = _COM_EVIDENCIA.get(achada["ordem"])  # None na compra que já fechou ou parou na fonte
                evidencias.setdefault(chave, []).append(item)
    linhas = [{"cnpj_do_orgao": linha["cnpj"], "orgao": linha["razao"], "tipo_de_orgao": linha["tipo"],
               "ibge": linha["ibge"], "municipio": linha["municipio"], "uf": linha["uf"], "produto": linha["produto"],
               "situacao": _situacao(linha["ordem"], lido),
               "ainda_nao_tem": ainda_nao_tem(_situacao(linha["ordem"], lido)),
               "so_compra_que_ja_fechou": linha["ordem"] is None and int(linha["evidencias"]) > 0,
               "evidencias": int(linha["evidencias"]),
               "evidencia": evidencias.get((linha["cnpj"], linha["produto"]), []),
               "contratos_de_prioridade_baixa": int(linha["de_prioridade_baixa"]),
               "criterio_de_prioridade_baixa": criterios.get((linha["cnpj"], linha["produto"]), []),
               "contratos_em_duvida": int(linha["em_duvida"]),
               "contratos_ainda_nao_lidos": int(linha["ainda_nao_lidos"]),
               "contrato_em_duvida": duvidas.get((linha["cnpj"], linha["produto"]), [])} for linha in pagina]
    proxima = [pagina[-1]["cnpj"], pagina[-1]["produto"]] if len(lidas) > limite else None
    return {"hoje": hoje.isoformat(), "periodo_lido_inteiro": lido, "fontes": fontes, "linhas": linhas,
            "proxima": proxima}


def orgaos_com_potencial(con: db.Conexao, depois_de: Any = None, limite: Any = None,
                         so_com_contrato_ou_compra: Any = None, *, agora: str | None = None,
                         pares: list[tuple[str, str]] | None = None, nomes: dict[str, str] | None = None) -> dict:
    """Uma página dos órgãos com potencial de compra: cada órgão do mapa que ainda não tem pelo menos um dos produtos
    vendidos ao tipo dele, com a lista dos produtos que faltam.

    Entrada: depois_de é o campo proxima da página anterior (um CNPJ), limite é quantos órgãos do mapa a página lê
    (1.000 quando não vem, 2.000 no máximo) e so_com_contrato_ou_compra é o corte opcional, desligado quando não vem.
    O que acontece: a página lê os órgãos dos tipos que compram algum produto, pela ordem do CNPJ, e calcula a situação
    de cada produto vendido ao tipo do órgão pelas mesmas expressões da consulta. O produto entra em ainda_nao_tem pela
    função ainda_nao_tem, e o órgão entra na página quando a lista dele não está vazia. O órgão sem contrato nenhum
    entra com todos os produtos do tipo dele. Com o corte ligado, só entra o órgão em que pelo menos um produto que
    falta tem contrato vencido, contrato que vence em até 120 dias, compra aberta ou contrato em dúvida.
    Saída: orgaos, com uma linha por órgão (os produtos em ainda_nao_tem e, dentro deles, contrato_vencido, vence,
    comprando_agora e em_duvida, todos pelo identificador do catálogo e na ordem dele), produtos, com o nome de cada
    identificador, dias_para_vencer, orgaos_lidos (quantos órgãos do mapa a página leu) e proxima.
    agora, pares e nomes são trocados no teste."""
    if depois_de is not None and not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser o cnpj que a pagina anterior devolveu em proxima")
    if so_com_contrato_ou_compra is not None and not isinstance(so_com_contrato_ou_compra, bool):
        raise PedidoInvalido("so_com_contrato_ou_compra tem de ser true ou false")
    limite = conferir_limite(limite, LIMITE_PADRAO_DOS_ORGAOS, LIMITE_MAXIMO_DOS_ORGAOS)
    agora, hoje = _momento(agora)
    lido = periodo_lido(fontes_lidas(con, hoje))
    pares = pares_vendidos() if pares is None else pares
    do_tipo: dict[str, list[str]] = {}
    for produto, tipo in pares:
        do_tipo.setdefault(tipo, []).append(produto)
    if nomes is None:
        catalogo = config.produtos_da_captacao()
        nomes = {produto: str(catalogo[produto]["nome"]) for produto, _ in pares if produto in catalogo}

    lidos = con.execute(_ORGAOS_DA_PAGINA, {"tipos_que_compram": sorted(do_tipo), "depois": depois_de or "",
                                            "limite": limite + 1}).fetchall()
    pagina = lidos[:limite]
    melhor: dict[tuple[str, str], Any] = {}
    if pagina:
        cortes, valores = _cortes(con, {**_valores(agora, hoje, pares), "cnpjs": [orgao["cnpj"] for orgao in pagina]},
                                  _DA_PAGINA)
        for achado in con.execute(_MELHOR_DOS_ORGAOS.format(**cortes), valores).fetchall():
            melhor[(achado["cnpj_do_orgao"], achado["produto"])] = achado
    orgaos = []
    for orgao in pagina:
        falta: list[str] = []
        por_situacao: dict[str, list[str]] = {CONTRATO_VENCIDO: [], VENCE: [], COMPRANDO_AGORA: []}
        em_duvida: list[str] = []
        for produto in do_tipo[orgao["tipo"]]:
            achado = melhor.get((orgao["cnpj"], produto))
            da_linha = _situacao(achado["ordem"] if achado else None, lido)
            if not ainda_nao_tem(da_linha):
                continue
            falta.append(produto)
            if da_linha in por_situacao:
                por_situacao[da_linha].append(produto)
            if achado and int(achado["em_duvida"]) > 0:
                em_duvida.append(produto)
        com_contrato_ou_compra = bool(em_duvida) or any(por_situacao.values())
        if not falta or (so_com_contrato_ou_compra and not com_contrato_ou_compra):
            continue
        orgaos.append({"cnpj_do_orgao": orgao["cnpj"], "orgao": orgao["razao"], "tipo_de_orgao": orgao["tipo"],
                       "municipio": orgao["municipio"], "uf": orgao["uf"], "ainda_nao_tem": falta,
                       # as três listas levam o nome da própria situação: contrato_vencido, vence e comprando_agora
                       CONTRATO_VENCIDO: por_situacao[CONTRATO_VENCIDO], VENCE: por_situacao[VENCE],
                       COMPRANDO_AGORA: por_situacao[COMPRANDO_AGORA], "em_duvida": em_duvida})
    return {"hoje": hoje.isoformat(), "periodo_lido_inteiro": lido, "dias_para_vencer": DIAS_PARA_VENCER,
            "so_com_contrato_ou_compra": bool(so_com_contrato_ou_compra), "produtos": nomes,
            "orgaos_lidos": len(pagina), "orgaos": orgaos,
            "proxima": pagina[-1]["cnpj"] if len(lidos) > limite else None}


def contratos_por_fonte(con: db.Conexao, *, agora: str | None = None,
                        pares: list[tuple[str, str]] | None = None) -> dict:
    """Quantos contratos da conferência cada fonte tem em cada situação do próprio contrato: tem, vence e
    contrato_vencido. Só lê.

    Entram os contratos da evidência: com marca de um produto vendido ao tipo do órgão, de órgão do mapa e que a
    leitura não deu como fora do produto, com qualquer grupo (situação, dúvida e prioridade baixa). O par de cópias
    ligadas conta uma vez, na fonte da linha de menor chave. É a prova de que o contrato de outra fonte chegou a
    "vencido" e a "vence em 120 dias"."""
    agora, hoje = _momento(agora)
    pares = pares_vendidos() if pares is None else pares
    por_fonte: dict[str, dict] = {}
    consulta = _CONTRATOS_POR_FONTE.format(filtro_do_orgao="", filtro_da_prefeitura="")
    for linha in con.execute(consulta, _valores(agora, hoje, pares)).fetchall():
        item = por_fonte.setdefault(linha["fonte"], {"fonte": linha["fonte"], TEM: 0, VENCE: 0, CONTRATO_VENCIDO: 0})
        item[_COM_EVIDENCIA[int(linha["ordem_do_documento"])]] += int(linha["contratos"])
    return {"hoje": hoje.isoformat(), "dias_para_vencer": DIAS_PARA_VENCER,
            "contratos_por_fonte": [por_fonte[fonte] for fonte in sorted(por_fonte)]}


def contar(con: db.Conexao, *, agora: str | None = None, pares: list[tuple[str, str]] | None = None) -> dict:
    """Quantos órgãos do mapa estão em cada situação, por produto e por tipo de órgão, na ordem do catálogo, e quantos
    deles têm o critério de prioridade baixa, contrato em dúvida e contrato ainda não lido. Traz também quantos órgãos do mapa assinam pela prefeitura, por tipo."""
    agora, hoje = _momento(agora)
    fontes = fontes_lidas(con, hoje)
    lido = periodo_lido(fontes)
    pares = pares_vendidos() if pares is None else pares
    por_par = {par: {"produto": par[0], "tipo_de_orgao": par[1], "orgaos": 0,
                     "por_situacao": {situacao: 0 for situacao in SITUACOES},
                     "com_criterio_de_prioridade_baixa": 0, "com_contrato_em_duvida": 0,
                     "com_contrato_ainda_nao_lido": 0} for par in pares}
    consulta = _CONTAGEM.format(filtro_do_orgao="", filtro_da_prefeitura="")
    for linha in con.execute(consulta, _valores(agora, hoje, pares)).fetchall():
        item = por_par[(linha["produto"], linha["tipo_de_orgao"])]
        item["orgaos"] += int(linha["orgaos"])
        item["por_situacao"][_situacao(linha["ordem"], lido)] += int(linha["orgaos"])
        if linha["com_criterio"]:
            item["com_criterio_de_prioridade_baixa"] += int(linha["orgaos"])
        if linha["com_duvida"]:
            item["com_contrato_em_duvida"] += int(linha["orgaos"])
        if linha["com_nao_lido"]:
            item["com_contrato_ainda_nao_lido"] += int(linha["orgaos"])
    assinam = {linha["tipo"]: int(linha["orgaos"]) for linha in con.execute(_QUEM_ASSINA_PELA_PREFEITURA).fetchall()}
    return {"hoje": hoje.isoformat(), "periodo_lido_inteiro": lido, "fontes": fontes,
            "por_produto_e_tipo_de_orgao": list(por_par.values()), "orgaos_que_assinam_pela_prefeitura": assinam}
