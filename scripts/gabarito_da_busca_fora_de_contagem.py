"""Gabarito da prova da busca fora de Contagem (item 0.1.4), escrito em 19/12/2026 antes de qualquer busca rodar no portal.

Este arquivo entra no ramo num commit só dele, antes do código, para o histórico mostrar que a resposta esperada veio antes do resultado.
Nenhum critério de escolha novo: valem a ordem e o corte da Decisão 17 (municípios de Minas, depois o resto do país, só de 2024 em
diante, a compra mais parecida e mais recente que tenha o documento pedido) e a Decisão 18 (documento federal pelo objeto).

Oito casos:
1- Três objetos que Contagem nunca comprou (piscina e desentupimento, do gabarito da base de leitura, e chafariz, que não aparece em
   nenhum objeto de compra ou contrato da base nem do arquivo de conferência). Esperado: o sinal diz que Contagem não tem compra
   parecida, a busca fora roda, e a compra escolhida é de município de Minas (esfera municipal, UF MG), de 2024 em diante, com objeto
   que fala do assunto e com parte segura do tipo pedido gravada. Se nenhum município de Minas tiver o documento, vale o resto do país.
   Se o portal não devolver nenhuma compra com o documento, o esperado é a resposta dizer "nao_achou", sem inventar.
2- Três pedidos de documento federal. Esperado: uma compra de órgão de esfera federal, de 2024 em diante, com objeto do assunto e parte
   segura do tipo pedido, com a esfera "federal" gravada no documento e na compra. O sinal de Contagem não importa para o federal.
3- Dois objetos em que Contagem TEM compra parecida (café gourmet e transporte escolar, do gabarito da base) e a compra tem termo de
   referência mas nenhum estudo técnico (contado na base em 19/12/2026: das 274 compras de Contagem, 146 têm termo de referência seguro
   e nenhum estudo técnico). Pedido de estudo técnico. Esperado: o sinal diz que Contagem tem compra parecida e que falta o tipo, a
   busca fora roda só para o estudo técnico, e o material de fora vem separado do de Contagem, com a origem escrita.

Caso 9, acrescentado em 19/12/2026 pelo coordenador, antes de o código de contrato existir: um pedido de contrato de órgão federal
("os estudos técnicos, os termos de referência e os contratos de órgãos federais, com a esfera do órgão guardada em cada um"). Esperado: um
contrato (chave CNPJ-2-SEQUENCIAL/ANO) de órgão de esfera federal, de 2024 em diante, com objeto do assunto, gravado com a esfera "federal"
e com o arquivo inteiro como uma parte segura do tipo contrato. Contrato nunca é buscado em município.

O que conta como acerto de cada caso fica em `esperado`. A prova real só compara; ela não muda o gabarito.
"""

PRIMEIRO_ANO = 2024

CASOS = [
    {"nome": "limpeza de piscina (Contagem nunca comprou)", "tipo": "termo_de_referencia",
     "objeto": "Aquisição de materiais para limpeza e manutenção da piscina do 18º Batalhão", "palavras_do_objeto": ("piscin",),
     "esperado": {"contagem_tem_parecida": False, "busca_fora": True, "esfera": "municipal", "uf_preferida": "MG"}},
    {"nome": "desentupimento de rede de esgoto (Contagem nunca comprou)", "tipo": "termo_de_referencia",
     "objeto": "Contratação de serviço de desentupimento e limpeza preventiva dos banheiros e da rede de esgoto",
     "palavras_do_objeto": ("desentup", "esgoto"),
     "esperado": {"contagem_tem_parecida": False, "busca_fora": True, "esfera": "municipal", "uf_preferida": "MG"}},
    {"nome": "manutenção de chafariz (Contagem nunca comprou)", "tipo": "termo_de_referencia",
     "objeto": "Contratação de empresa para manutenção e conservação de chafarizes e fontes ornamentais", "palavras_do_objeto": ("chafariz", "fonte"),
     "esperado": {"contagem_tem_parecida": False, "busca_fora": True, "esfera": "municipal", "uf_preferida": "MG"}},
    {"nome": "federal: estudo técnico de vigilância patrimonial", "tipo": "estudo_tecnico",
     "objeto": "Contratação de serviços de vigilância patrimonial armada", "palavras_do_objeto": ("vigil",),
     "esperado": {"federal": True, "esfera": "federal"}},
    {"nome": "federal: termo de referência de computadores", "tipo": "termo_de_referencia",
     "objeto": "Aquisição de computadores desktop e notebooks", "palavras_do_objeto": ("computador", "notebook", "desktop"),
     "esperado": {"federal": True, "esfera": "federal"}},
    {"nome": "federal: edital de manutenção de ar-condicionado", "tipo": "edital",
     "objeto": "Serviço de manutenção preventiva e corretiva de aparelhos de ar-condicionado", "palavras_do_objeto": ("condicionado", "climatiza"),
     "esperado": {"federal": True, "esfera": "federal"}},
    {"nome": "café gourmet, pedido de estudo técnico (Contagem tem TR e não tem ETP)", "tipo": "estudo_tecnico",
     "objeto": "Registro de Preços para futura e eventual aquisição de Café Tipo Gourmet, pacote de 500g, com a finalidade de atender as demandas da Secretaria de Educação do Município",
     "palavras_do_objeto": ("café", "cafe"),
     "esperado": {"contagem_tem_parecida": True, "contagem_tem_documento_do_tipo": False, "busca_fora": True, "so_do_tipo_que_falta": True,
                  "compra_de_contagem_na_frente": "18715508000131-1-000208/2026"}},
    {"nome": "transporte escolar, pedido de estudo técnico (Contagem tem TR e não tem ETP)", "tipo": "estudo_tecnico",
     "objeto": "Contratação de pessoa jurídica especializada, de forma continua, para transporte escolar, com utilização de veículo tipo ônibus com capacidade mínima de 43 passageiros",
     "palavras_do_objeto": ("transporte escolar", "escolar"),
     "esperado": {"contagem_tem_parecida": True, "contagem_tem_documento_do_tipo": False, "busca_fora": True, "so_do_tipo_que_falta": True,
                  "compra_de_contagem_na_frente": "18715508000131-1-000046/2026"}},
    {"nome": "federal: contrato de limpeza e conservação predial", "tipo": "contrato",
     "objeto": "Contratação de serviços de limpeza e conservação predial", "palavras_do_objeto": ("limpeza", "conserva"),
     "esperado": {"federal": True, "esfera": "federal", "contrato": True}},
]
