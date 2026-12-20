"""Gabarito da prova nova do sinal "Contagem não tem compra parecida" (item 0.1.4), escrito em 19/12/2026 antes de rodar a busca nele.

Por que existe: na prova da busca fora de Contagem (PR 197, gabarito no commit c9b010e) o pedido de desentupimento chegou em paráfrase
e teve semelhança 0,3455, e o de chafariz teve 0,3583. Os dois passaram do limiar 0,30, e Contagem nunca comprou nenhum dos dois. A
prova de 13 objetos do gabarito_da_base_de_leitura.py usava só o texto do portal, e por isso não pegou esse erro.

Este arquivo entra no ramo num commit só dele, antes da medida nova, para o histórico mostrar que a resposta esperada veio antes.

De onde vêm os objetos: do arquivo de conferência do banco contra o portal nacional (conferencia_banco_contra_portal_2026-12-18.csv, na
pasta do portfólio de prefeituras), que traz o objeto cortado em uns 200 caracteres. Cada objeto vem em duas formas:
1- `portal`: o texto do portal, copiado como está.
2- `parafrase`: o mesmo pedido escrito como um servidor escreveria ao abrir a compra, em palavras comuns, sem número de processo, sem
   endereço e sem nome de unidade. Escrita só a partir do texto do portal, sem rodar nenhuma busca.

Quatro listas (e, no fim do arquivo, o gabarito novo de 19/12/2026 para a regra do algarismo e para a medida por vetor):
1- PARAFRASES_DA_CALIBRACAO: a paráfrase de cada uma das 33 compras da calibração do gabarito_da_base_de_leitura.py (rótulos de lá,
   sem mudança). A calibração nova usa as 66 formas (33 do portal e 33 em paráfrase).
2- PROVA_COMPROU: 14 compras antigas da prefeitura que não estão na base (de 2024 e 2025, que o leitor do portal não leu), cujo assunto
   aparece no objeto de alguma compra da base. Inclui os três erros da prova anterior (oxigenoterapia, drenagem e Conselho Tutelar),
   com as mesmas compras aceitas de lá. `aceitas` é o conjunto de compras da base que conta como acerto no topo.
3- PROVA_NUNCA_COMPROU: 12 compras ou contratos da Polícia Militar, do Ministério da Justiça e da Secretaria de Estado de Justiça e
   Segurança Pública cujo assunto não aparece em nenhum objeto de compra ou contrato da prefeitura, da FUNEC, da TRANSCON ou da Câmara,
   nem na base nem no arquivo de conferência (conferido por expressão regular nos objetos, sem acento: piscin, desentup, pneu,
   pelicula|insulfilm, etilometro|bafometro, cadeado|fechadura, nobreak, tapete|capacho, instrumentos? music, cofre, lanterna,
   binoculo). O critério olha só o objeto, como o do gabarito anterior: um item solto dentro de um edital de material de consumo da
   prefeitura não conta como compra parecida.
4- CASOS_DO_PR_197: os três pedidos de "nunca comprou" da prova da busca fora, com o texto exato de lá (o de chafariz não tem compra no
   arquivo de conferência, então não tem texto do portal).

As medidas, escolhidas antes de rodar a calibração nova (as palavras são as de base_de_leitura.palavras em todas):
- A, a do PR 193 (o "antes"): cobertura ponderada, com o peso da palavra pela raridade entre os objetos das compras de Contagem na base,
  ln((N + 1) / (df + 0,5)), e limiar 0,30.
- C: a mesma cobertura, com o peso pela raridade entre os documentos inteiros das compras de Contagem (texto_do_documento_da_compra):
  N é o número de documentos de Contagem com texto, df quantos deles têm a palavra.
- D: os mesmos pesos de C numa conta simétrica (cosseno): a soma dos pesos ao quadrado das palavras em comum, dividida pela raiz da soma
  dos quadrados das palavras do pedido vezes a raiz da soma dos quadrados das palavras do objeto da compra. Objeto comprido com palavra
  que o pedido não tem perde nota.
Regra de escolha, também escrita antes:
1- Para C e para D, o limiar é o que acerta mais rótulos nas 66 formas da calibração. No empate, vale o limiar com mais folga até a nota
  mais próxima (a mesma regra de scripts/prova_da_base_de_leitura.py).
2- Fica C, a não ser que D acerte pelo menos 2 formas a mais. D pede o peso de todas as palavras de todos os objetos a cada busca, e C só
  o das palavras do pedido.
3- A medida e o limiar escolhidos entram no módulo num commit antes da prova. A prova roda uma vez, nas 52 formas das listas 2 e 3, e
  devolve A com 0,30 (antes) e a escolhida (depois). Acerto do sinal: "tem" para PROVA_COMPROU e "não tem" para PROVA_NUNCA_COMPROU.
  Acerto de compra no topo: a primeira compra parecida da resposta está em `aceitas` (ou uma aceita saiu juntada nela como texto
  repetido), contado só em PROVA_COMPROU.
"""

CNPJ_MUNICIPIO = "18715508000131"
CNPJ_TRANSCON = "08435854000102"
PM = "16695025000197"
MJ = "00394494010441"
SEJUSP = "05487631000109"


def _m(numero_e_ano: str) -> str:
    return f"{CNPJ_MUNICIPIO}-1-{numero_e_ano}"


PARAFRASES_DA_CALIBRACAO = {
    # tem parecida
    _m("000073/2025"): "Contratar consultoria de engenharia para analisar os projetos e acompanhar o que falta de uma obra",
    _m("000224/2024"): "Compra de remédios manipulados da lista municipal de medicamentos para os centros de atendimento especializado",
    _m("000181/2025"): "Obra para recuperar o asfalto, a drenagem, a acessibilidade e a sinalização das ruas da regional Sede",
    _m("000062/2025"): "Aluguel de seis freezers horizontais de uns 400 litros por cerca de duas semanas",
    _m("000017/2025"): "Serviço de recorte diário das publicações oficiais, com as informações que a Procuradoria precisa",
    _m("000242/2024"): "Pagar a parte do município nas despesas do consórcio intermunicipal ICISMEP",
    _m("000028/2024"): "Obras do programa Asfalto Novo, com recapeamento das ruas e redes de drenagem",
    _m("000111/2024"): "Aluguel do prédio onde fica a sede da TransCon",
    _m("000122/2024"): "Assinatura da licença do programa de simulação de trânsito Aimsun Next",
    _m("000154/2025"): "Assinatura de programas de edição de imagem e de vídeo para a equipe de comunicação",
    _m("000009/2023"): "Contratar o show de uma banda para os eventos da cidade",
    _m("000069/2024"): "Manutenção preventiva e corretiva do aparelho de raio-X, com troca de peças",
    _m("000288/2024"): "Compra de materiais de dentista para as unidades de saúde do SUS",
    _m("000049/2024"): "Aluguel de um imóvel para funcionar o projeto Fica Vivo",
    f"{PM}-1-000258/2025": "Compra de material de escritório e de consumo para o batalhão",
    f"{MJ}-1-000141/2022": "Fornecimento de água mineral e de botijão de gás de cozinha para a delegacia",
    f"{PM}-1-000795/2026": "Compra de móveis, utensílios de cozinha, equipamentos de escritório e aparelhos de som e imagem",
    f"{MJ}-1-000004/2022": "Compra de açúcar e copos descartáveis para a copa da superintendência",
    f"{PM}-1-000494/2024": "Compra de material de construção para pequenas obras na sede da região",
    f"{PM}-1-000201/2024": "Compra de papel, caneta e outros materiais de escritório",
    # sem parecida
    _m("000149/2024"): "Compra de equipamento de armazenamento de dados (storage) para a secretaria de tecnologia",
    _m("000130/2024"): "Frete de três ambulâncias doadas, levadas de caminhão até a cidade",
    _m("000081/2025"): "Compra de ração para os cães e gatos do centro de controle de zoonoses",
    _m("000116/2024"): "Chamamento de entidades para construir moradias populares em imóveis do município",
    f"{MJ}-1-000756/2025": "Instalação e manutenção das câmeras de segurança",
    f"{PM}-1-000300/2025": "Fazer e instalar um portão de correr automático no quartel",
    f"{MJ}-1-000407/2026": "Desmontar uma torre de rádio",
    f"{PM}-1-000968/2025": "Compra de duas fragmentadoras de papel",
    f"{PM}-1-000877/2025": "Compra de um compressor de ar para a seção da frota",
    f"{PM}-1-001339/2024": "Conserto e manutenção da caixa d'água",
    f"{MJ}-1-000022/2022": "Fazer etiquetas termocolantes com o nome dos policiais para pregar no uniforme",
    f"{PM}-1-001126/2026": "Compra de pilhas e suprimentos de informática para as bases móveis",
    f"{MJ}-1-000272/2024": "Compra de câmeras e equipamentos de monitoramento para a sede da delegacia",
}

_LOCACOES_DE_IMOVEL = {_m(n) for n in ("000018/2026", "000023/2026", "000051/2026", "000080/2026", "000085/2026", "000106/2026",
                                       "000194/2026", "000200/2026", "000209/2026", "000246/2025", "000247/2025", "000262/2025",
                                       "000292/2024")}

PROVA_COMPROU = [
    {"nome": "dispositivos para oxigenoterapia (erro da prova anterior)", "de": _m("000159/2025"),
     "portal": "REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE DISPOSITIVOS PARA OXIGENOTERAPIA PARA ATENDER A REDE SUS DO MUNICÍPIO DE CONTAGEM/MG.",
     "parafrase": "Compra de material para dar oxigênio aos pacientes, como cateter e máscara, para as unidades de saúde",
     "aceitas": {_m("000044/2026")}},
    {"nome": "drenagem pluvial em vias (erro da prova anterior)", "de": _m("000218/2025"),
     "portal": "[Portal de Compras Públicas] - CONCORRÊNCIA ELETRÔNICA N. 030/2025\n PROCESSO N. 243/2025\n EDITAL N. 131/2025\n \n \n OBJETO\n \n IMPLANTAÇÃO DE REDES DE DRENAGEM PLUVIAL EM VIAS DO BAIRRO VALE DAS AMENDOEI",
     "parafrase": "Obra de drenagem da água da chuva nas ruas do bairro Vale das Amendoeiras",
     "aceitas": {_m("000033/2026"), _m("000177/2026"), _m("000117/2026"), _m("000123/2026")}},
    {"nome": "locação de imóvel para o Conselho Tutelar (erro da prova anterior)", "de": _m("000156/2024"),
     "portal": "Locação de imóvel para abrigar o Conselho Tutelar\xa0Ressaca, localizado no endereço da Rua: Zarife de Oliveira Dias nº. 106, CEP: 32.115-240, Novo\xa0Progresso - Contagem/MG, com 05 (cinco) salas tipo admi",
     "parafrase": "Aluguel de um imóvel com cinco salas para funcionar o Conselho Tutelar da regional Ressaca",
     "aceitas": _LOCACOES_DE_IMOVEL},
    {"nome": "fórmulas alimentares", "de": _m("000129/2024"),
     "portal": "[Portal de Compras Públicas] - REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE FÓRMULAS ALIMENTARES PADRONIZADAS PELA SECRETARIA DE SAÚDE DE CONTAGEM (PEDIÁTRICA E ADULTO) PARA ATENDER A REDE S",
     "parafrase": "Compra de fórmulas nutricionais e dietas especiais para crianças e adultos atendidos pelo SUS",
     "aceitas": {_m("000004/2026"), _m("000221/2025"), _m("000234/2025"), _m("000252/2025")}},
    {"nome": "teste rápido de gravidez", "de": _m("000075/2024"),
     "portal": "[Portal de Compras Públicas] - AQUISIÇÃO DE TESTE RÁPIDO IMUNOCROMATOGRÁFICO NA URINA (TESTE RÁPIDO DE GRAVIDEZ) PARA ATENDIMENTO ÀS USUÁRIAS DO SUS CONTAGEM.",
     "parafrase": "Compra de testes de gravidez de urina para as mulheres atendidas nos postos de saúde",
     "aceitas": {_m("000228/2025"), _m("000245/2025")}},
    {"nome": "insumos de bomba de insulina", "de": _m("000213/2024"),
     "portal": "Aquisição dos insumos necessários para o funcionamento da bomba de insulina da marca MEDTRONIC Minimed 780G - MMT 1896, para atendimento as seguintes decisões judiciais do município de Contagem: proce",
     "parafrase": "Compra do material da bomba de insulina dos pacientes que ganharam esse direito na Justiça",
     "aceitas": {_m("000231/2025"), _m("000104/2026"), _m("000154/2026")}},
    {"nome": "locação de veículos sem condutor", "de": _m("000259/2024"),
     "portal": "[Portal de Compras Públicas] - Contratação de empresa especializada no serviço de locação de veículos, sem condutor, incluindo manutenção preventiva e corretiva, reposição de peças, seguro ou proteção",
     "parafrase": "Aluguel de carros sem motorista, com manutenção e seguro por conta da locadora",
     "aceitas": {_m("000086/2025"), _m("000130/2026"), _m("000024/2026")}},
    {"nome": "créditos de vale-transporte", "de": _m("000025/2025"),
     "portal": "Venda de créditos eletrônicos de vale-transporte, a cessão do uso do cartão ótimo vale-transporte e a prestação de serviço de carga a bordo de créditos eletrônicos de vale-transporte através do Portal",
     "parafrase": "Compra de créditos de passagem de ônibus no cartão de vale-transporte dos servidores",
     "aceitas": {_m("000193/2026"), _m("000082/2026"), _m("000121/2026")}},
    {"nome": "uniforme escolar", "de": _m("000209/2024"),
     "portal": "[Portal de Compras Públicas] - REGISTRO DE PREÇO PARA FUTURA E EVENTUAL AQUISIÇÃO DE UNIFORME ESCOLAR PARA DOAÇÃO AOS ESTUDANTES MATRICULADOS DA REDE MUNICIPAL DE EDUCAÇÃO E DA REDE CONVENIADA DO MUNI",
     "parafrase": "Compra de camisetas, bermudas e agasalhos do uniforme para dar aos alunos das escolas municipais",
     "aceitas": {_m("000073/2026")}},
    {"nome": "drones no combate ao Aedes aegypti", "de": _m("000036/2024"),
     "portal": "[Portal de Compras Públicas] - Contratação de empresa especializada que utilizam veículos aéreos não tripulados (VANT´s) – Drones para realização do controle vetorial do Aedes aegypti no âmbito do Mun",
     "parafrase": "Serviço de drone para achar e tratar os focos do mosquito da dengue na cidade",
     "aceitas": {_m("000124/2026")}},
    {"nome": "lavanderia hospitalar", "de": _m("000068/2025"),
     "portal": "[Portal de Compras Públicas] - CONTRATAÇÃO DE EMPRESA ESPECIALIZADA PARA A PRESTAÇÃO DE SERVIÇOS DE LAVANDERIA HOSPITALAR (HIGIENIZAÇÃO DE ROUPAS HOSPITALARES) PARA ESTA SECRETARIA, COM LOCAÇÃO DE ENX",
     "parafrase": "Lavar os lençóis e as roupas das unidades de saúde, com aluguel do enxoval",
     "aceitas": {_m("000163/2026"), _m("000183/2026")}},
    {"nome": "kits de lanche e marmitex", "de": _m("000133/2024"),
     "portal": "[Portal de Compras Públicas] - Contratação de empresa especializada em fornecimento de kits de lanches, marmitex de almoço e/ou jantar e água mineral, incluindo todos os insumos, equipamentos e mão de",
     "parafrase": "Fornecimento de lanche, marmita de almoço e de jantar e água mineral",
     "aceitas": {_m("000150/2026"), f"{CNPJ_TRANSCON}-1-000001/2026"}},
    {"nome": "credenciamento de agências de viagens", "de": _m("000202/2024"),
     "portal": "[Portal de Compras Públicas] - CREDENCIAMENTO DE AGÊNCIAS DE VIAGENS E TURISMO PARA PRESTAÇÃO DE SERVIÇOS CONTINUADO DE EMISSÃO, ALTERAÇÃO, REMARCAÇÃO, ENDOSSO E REEMBOLSO (QUANDO APLICÁVEL) PARA FORN",
     "parafrase": "Cadastro de agências de viagem para emitir as passagens dos servidores que viajam a serviço",
     "aceitas": {_m("000006/2026"), _m("000110/2026"), f"{CNPJ_TRANSCON}-1-000004/2026"}},
    {"nome": "decoração de Natal", "de": _m("000124/2024"),
     "portal": "[Portal de Compras Públicas] - OBJETO:  AQUISIÇÃO DE MATERIAL LUMINOTÉCNICO A SER UTILIZADO NA DECORAÇÃO ARTÍSTICA E CENOGRÁFICA DA ILUMINAÇÃO PÚBLICA NATALINA DO MUNICÍPIO DE CONTAGEM PARA O ANO DE 2",
     "parafrase": "Compra de luzes e enfeites de Natal para decorar as praças e avenidas da cidade",
     "aceitas": {_m("000066/2026"), _m("000184/2026")}},
]

PROVA_NUNCA_COMPROU = [
    {"nome": "limpeza de piscina", "de": f"{PM}-1-000668/2025",
     "portal": "Aquisição de materiais para limpeza e manutenção da piscina do 18º Batalhão",
     "parafrase": "Compra de cloro e de produtos para limpar e tratar a água da piscina"},
    {"nome": "desentupimento de rede de esgoto", "de": f"{PM}-1-001000/2025",
     "portal": "O objeto é a contratação de serviço de Desentupimento e Limpeza preventiva dos banheiros e da rede de esgoto na Unidade PM, o  40º BPM.",
     "parafrase": "Contratação de serviço de desentupimento e limpeza preventiva dos banheiros e da rede de esgoto"},
    {"nome": "pneus", "de": f"{PM}-2-000307/2026",
     "portal": "COMPRA DE PNEUS PARA A FROTA DA PMMG",
     "parafrase": "Compra de pneus novos para os carros e as motos da frota"},
    {"nome": "película de proteção solar", "de": f"{PM}-1-000835/2025",
     "portal": "Serviço de instalação de película para proteção solar na sede da SAS do 40º Batalhão da PMMG, em Ribeirão das Neves.",
     "parafrase": "Colocar insulfilm nas janelas do prédio para diminuir o calor"},
    {"nome": "etilômetro", "de": f"{PM}-2-000484/2026",
     "portal": "aquisição de ETILÔMETRO DIGITAL ATIVO.",
     "parafrase": "Compra de bafômetro digital para a fiscalização"},
    {"nome": "cadeados", "de": f"{SEJUSP}-2-000073/2026",
     "portal": "Compra de Cadeados para atender a demanda da SRS Diamantina através da RP 221/2025.",
     "parafrase": "Compra de cadeados para os portões e os armários"},
    {"nome": "nobreaks", "de": f"{MJ}-2-001535/2025",
     "portal": "AQUISICAO DE 20 UNIDADES DE NOBREAK DE ACORDO COM O DESPACHO 1056 (69459909) E AUTORIZACAO ADMINISTRATIVA (69768874)",
     "parafrase": "Compra de nobreaks para proteger os computadores da queda de energia"},
    {"nome": "tapetes e capachos", "de": f"{MJ}-2-000672/2024",
     "portal": "EMPENHO PARA AQUISIÇÃO DE TAPETES (CAPACHOS) PARA A SPRF-RN. DISPENSA DE LICITAÇÃO N° 90009/2024. PROC. SEI 08664.005970/2024-85.",
     "parafrase": "Compra de capachos para as entradas do prédio"},
    {"nome": "instrumentos musicais", "de": f"{PM}-2-001372/2026",
     "portal": "compra de instrumentos musicais para a banda de música do\n EM/18ª RPM, que deve ser executado conforme condições do Termo de Referência.",
     "parafrase": "Compra de instrumentos para a banda de música da corporação"},
    {"nome": "cofre", "de": f"{MJ}-2-001597/2025",
     "portal": "AQUISIÇÃO DE COFRE MÉDIO - UASG 200109 TR 99/2025 (SEI 69067133) - PREGÃO 90024/2025 - ARP 44/2025 (SEI 69067120) - PROCESSO UG 200128 08669.011638/2025-91.",
     "parafrase": "Compra de cofre para guardar documentos e valores"},
    {"nome": "lanterna de cabeça", "de": f"{MJ}-2-000840/2026",
     "portal": "AQUISIÇÃO DE MATERIAL DE CONSUMO. LANTERNA DE CABEÇA\n 08654.005414/2026-90",
     "parafrase": "Compra de lanternas de cabeça para o trabalho à noite"},
    {"nome": "binóculos", "de": f"{PM}-2-002623/2025",
     "portal": "Aquisição de 2 (dois) Binóculos Uso Policial.",
     "parafrase": "Compra de binóculos para as equipes de patrulha"},
]

# Texto exato da prova da busca fora (gabarito do commit c9b010e). Os três são "Contagem nunca comprou".
CASOS_DO_PR_197 = [
    ("limpeza de piscina", "Aquisição de materiais para limpeza e manutenção da piscina do 18º Batalhão"),
    ("desentupimento", "Contratação de serviço de desentupimento e limpeza preventiva dos banheiros e da rede de esgoto"),
    ("chafariz", "Contratação de empresa para manutenção e conservação de chafarizes e fontes ornamentais"),
]


# ------------------------------------------------------------------------------------------------------------------------------------
# Gabarito novo, escrito em 19/12/2026 depois da prova acima e antes de rodar qualquer busca nele. Pedido da coordenação do mesmo dia:
# tirar do pedido o número de processo, o CEP e os outros termos com algarismo (hoje escapam da regra "número solto fica fora" por
# terem barra ou ponto), dizer se dá para baixar o peso de nome de rua e de bairro sem lista feita à mão, e medir a busca por vetor
# contra a de palavras, nos 52 pedidos de cima e neste gabarito. Nenhum destes pedidos aparece na calibração nem nas provas de cima.
#
# De onde vêm: do mesmo arquivo de conferência. As compras de GABARITO_NOVO_COMPROU são da prefeitura (2024 e 2025, fora da base), com
# algarismo, rua ou bairro no objeto. As de GABARITO_NOVO_NUNCA_COMPROU são contratos do Ministério da Justiça, da SEJUSP e da Polícia
# Militar com algarismo no objeto, cujo assunto não aparece em nenhum objeto de compra ou contrato de órgão municipal, nem na base nem
# no arquivo de conferência (expressão regular sem acento: tenda, torquimetro, radar|fotossensor|lombada eletronica|fiscalizacao
# eletronica, estabilizador, avaliacao d[eo] imove|laudo de avaliacao, algema, purificador|bebedouro, lavadora, colchao, ventilador,
# motosserra|rocadeira, tatame). Ficaram fora, por casar com objeto municipal ou por assunto vizinho de compra da base: coturno (botas
# 213/2026), armário (mobiliário), refrigerador (freezers 049/2026), cortina, rádio, toner, micro-ondas, bicicleta, gerador, maca.
# Ficou fora também a locação de freezers 114/2024, porque a paráfrase sairia quase igual à da calibração (062/2025).
#
# CASOS_DO_ASSUNTO_DO_PR_197: os dois pedidos de estudo técnico em que a busca fora (PR 197) mandou ao portal as três palavras mais
# raras sem a palavra do assunto (transporte escolar e café). O texto do portal é o do gabarito da busca fora (commit 4f6b235), e a
# paráfrase é minha. `assunto` é a palavra que define o assunto.
#
# As regras, escritas antes de rodar:
# 1- Regra do algarismo (R1): sai do pedido toda palavra que tem algarismo (243/2025, 32.115, -240, 500g, 1.675), além do número
#    solto que já saía. Vale para o pedido, para os objetos e para as páginas, porque passa por base_de_leitura.palavras.
# 2- Regra do endereço (R2, medida junto, para responder a pergunta da rua e do bairro): R1 e mais, só no texto do pedido, sai o que vem
#    depois de rua, avenida, av, alameda, travessa, rodovia, bairro, cep ou endereço, até a primeira vírgula, ponto, ponto e vírgula,
#    parêntese, hífen ou quebra de linha. É uma lista de 9 marcadores de endereço, sem nenhum nome de rua ou de bairro.
# 3- Para cada regra, o limiar é refeito nas 66 formas da calibração com a regra de sempre (mais acertos, e no empate o de maior folga).
# 4- A regra entra no módulo só se, neste gabarito novo (as 46 formas das duas listas, de 11 compras e 12 contratos), o sinal certo e
#    a compra certa no topo não ficarem abaixo dos da regra de hoje (peso pelos documentos, limiar 0,331), e se nos 52 pedidos de
#    cima o sinal certo não cair de 47 nem o topo de 22. Se R1 e R2 passarem, entra a que acertar mais sinais aqui, e no empate a
#    R1, que não tem lista nenhuma. Se nenhuma passar, nada entra e os números vão na devolução.
# 5- Medida por vetor, só medida, fora do módulo e fora do PR: o modelo intfloat/multilingual-e5-small, gratuito, rodando no Mac sem
#    rede (já estava no cache local), com o prefixo "query: " nos dois lados, média dos vetores das palavras pela máscara de atenção e
#    vetor de tamanho 1. Os dois lados são o texto do pedido e o objeto de cada compra de Contagem da base, os dois sem o prefixo
#    "[Portal de Compras Públicas] - ". A nota do pedido é o maior cosseno, e a compra do topo é a dona dessa nota.
# 6- Três jeitos, todos com a nota igual à maior semelhança entre as compras de Contagem e o topo igual à compra dessa nota:
#    "palavras" (a medida de hoje do módulo), "vetor" (a do item 5) e "juntos" (a média das duas notas padronizadas: de cada semelhança
#    sai a média e se divide pelo desvio das notas do jeito nas 66 formas da calibração). O limiar do vetor e o dos juntos saem das 66
#    formas pela regra do item 3. Sinal certo, "tem" quando comprou, "não tem" quando nunca comprou e compra certa no topo contam como
#    na prova de cima: o topo só conta com a nota no limiar ou acima, e vale a compra aceita ou a compra que tem documento no mesmo grupo
#    de texto repetido de uma aceita.
# 7- Nos casos do assunto, além do sinal e do topo: a palavra do assunto fica ou não entre as três de maior peso do pedido, pelo peso dos
#    objetos (o que a busca fora usa hoje) e pelo peso dos documentos (o do sinal deste ramo).

_DRENAGEM = {_m("000033/2026"), _m("000177/2026"), _m("000117/2026"), _m("000123/2026"), _m("000126/2026")}
_REDE_ELETRICA = {_m(n) for n in ("000021/2026", "000039/2026", "000060/2026", "000069/2026", "000070/2026", "000084/2026", "000119/2026",
                                  "000129/2026", "000187/2026", "000188/2026", "000223/2025")}

GABARITO_NOVO_COMPROU = [
    {"nome": "ampliação da drenagem de um bairro", "de": _m("000012/2024"),
     "portal": "[Portal de Compras Públicas] - AMPLIAÇÃO DO SISTEMA DE DRENAGEM DO BAIRRO NOVO PROGRESSO, MUNÍCIPÍO DE CONTAGEM/MG.",
     "parafrase": "Obra para ampliar a rede que escoa a água da chuva num bairro da cidade",
     "aceitas": _DRENAGEM},
    {"nome": "relocação de poste numa rua", "de": _m("000195/2024"),
     "portal": "\xa0\n DISPENSA DE LICITAÇÃO 022/2024 - MODIFICAÇÃO DE REDE, COMPREENDENDO RELOCAÇÃO DE POSTE EQUIPADO COM REDE DE BAIXA TENSÃO, PARA ATENDER SOLICITAÇÃO NA RUA ATALAIA, NO MUNICÍPIO DE CONTAGEM/MG.\n \xa0",
     "parafrase": "Mudar um poste de lugar, com a rede de baixa tensão, a pedido dos moradores de uma rua",
     "aceitas": _REDE_ELETRICA},
    {"nome": "realocação de sete postes", "de": _m("000239/2024"),
     "portal": "Dispensa de Licitação N° 050/2024 - REALOCAÇÃO DE 7 POSTES EQUIPADOS COM REDE DE MÉDIA E BAIXA TENSÃO PARA ATENDER A RUA CLÓVIS ANTONIO DE FREITAS, BAIRRO TUPÃ, NO MUNICÍPIO DE CONTAGEM/MG.",
     "parafrase": "Mudar sete postes de lugar, com a rede de média e de baixa tensão, numa rua da cidade",
     "aceitas": _REDE_ELETRICA},
    {"nome": "locação de imóvel para uma administração regional", "de": _m("000030/2024"),
     "portal": "LOCAÇÃO DE IMÓVEL PARA ABRIGAR A ADMINISTRAÇÃO REGIONAL NACIONAL NA RUA RUA QUINTINO BOCAIUVA, Nº 450, BAIRRO PEDRA AZUL - CONTAGEM/MG",
     "parafrase": "Aluguel de um prédio para funcionar uma administração regional da prefeitura",
     "aceitas": _LOCACOES_DE_IMOVEL},
    {"nome": "locação de imóvel por 24 meses", "de": _m("000033/2025"),
     "portal": "Locação do imóvel situado à Avenida Maria da Glória, nº 275 e 285, em Contagem/MG – CEP: 32010-375 para instalação da Subsecretaria Municipal de Recursos Humanos, pelo período \n de 24 meses, podendo o",
     "parafrase": "Aluguel de um imóvel por dois anos para instalar um setor da prefeitura",
     "aceitas": _LOCACOES_DE_IMOVEL},
    {"nome": "corridas de rua", "de": _m("000009/2024"),
     "portal": "[Portal de Compras Públicas] - Contratação de empresa especializada em gestão e organização de corrida de rua, para a realização de 3 (três) corridas e serviços de cronometragem no Município de Contag",
     "parafrase": "Empresa para organizar três corridas de rua, com a cronometragem",
     "aceitas": {_m("000015/2026"), _m("000089/2026")}},
    {"nome": "coffee break para eventos", "de": _m("000181/2024"),
     "portal": "[Portal de Compras Públicas] - Contratação por dispensa de licitação de empresa especializada para o fornecimento sob demanda de alimentação tipo Coffee Break para 1.675 pessoas, incluindo materiais d",
     "parafrase": "Fornecimento de coffee break para os participantes dos eventos da prefeitura",
     "aceitas": {_m("000150/2026"), f"{CNPJ_TRANSCON}-1-000001/2026"}},
    {"nome": "reforma de quadra esportiva de escola", "de": _m("000231/2024"),
     "portal": "[Portal de Compras Públicas] - EXECUÇÃO DE REFORMA DA QUADRA ESPORTIVA DA ESCOLA MUNICIPAL SANDRA ROCHA, LOCALIZADA NO BAIRRO PARQUE SÃO JOÃO, CONTAGEM/MG.",
     "parafrase": "Reforma da quadra de esportes de uma escola municipal",
     "aceitas": {_m("000056/2024")}},
    {"nome": "locação emergencial de ambulâncias", "de": _m("000020/2025"),
     "portal": "O presente termo tem como objetivo fundamentar a necessidade de contratação emergencial para a Locação de 11 (onze) ambulâncias tipo “A” sendo 10 brancas e 01 para consultório de rua, 02 (duas) Tipo A",
     "parafrase": "Aluguel de ambulâncias em caráter de emergência",
     "aceitas": {_m("000029/2026"), _m("000222/2025")}},
    {"nome": "seguro de vida de estagiários", "de": _m("000001/2024"),
     "portal": "[Portal de Compras Públicas] - CONTRATAÇÃO DE EMPRESA PARA PRESTAÇÃO DE SERVIÇOS DE COBERTURA SECURITÁRIA PARA 1.125 VIDAS DE ESTAGIÁRIOS EM ATIVIDADE NO MUNICÍPIO DE CONTAGEM/MG",
     "parafrase": "Seguro de vida para os estagiários da prefeitura",
     "aceitas": {"16694465000120-1-000005/2026"}},
    {"nome": "bicicletas elétricas", "de": _m("000208/2024"),
     "portal": "[Portal de Compras Públicas] - Aquisição de 06 (seis) bicicletas elétricas personalizadas para a Guarda Civil de Contagem, conforme condições, quantidades e exigências estabelecidas no Edital e seus a",
     "parafrase": "Compra de bicicletas elétricas para o patrulhamento da guarda municipal",
     "aceitas": {_m("000040/2026")}},
]

GABARITO_NOVO_NUNCA_COMPROU = [
    {"nome": "locação de tendas", "de": "00394494011928-2-000114/2026",
     "portal": "LOCAÇÃO DE 2 TENDAS COM DIMENSÕES DE 10 M × 10 M, TIPO PIRÂMIDE, SEM FECHAMENTO LATERAL, PELO PERÍODO DE 30 (TRINTA) DIAS. DISPENSA ELETRÔNICA 37/2026 DA UASG 200229",
     "parafrase": "Aluguel de duas tendas grandes, sem fechamento nas laterais, por um mês"},
    {"nome": "torquímetro", "de": "00394494011928-2-000132/2026",
     "portal": "AQUISIÇÃO DO ITEM 6 (TORQUIMETRO ESTALO)  CONFORME DESCRIÇÃO FEITA NO DO PREGRAO 30/2026 E TERMO DE REFERÊNCIA ANEXO. PROCESSO SEI 08666.007243/2026-02.",
     "parafrase": "Compra de torquímetro para a oficina"},
    {"nome": "manutenção de radar fotográfico", "de": "00394494011928-2-000082/2026",
     "portal": "ATENDER DESPESAS COM SERVIÇOS DE MANUTENÇÃO CORRETIVA DO EQUIPAMENTO RADAR FOTOGRÁFICO LT TRUCAM, TOMBAMENTO 2017003185, Nº DE SÉRIE TC002797. PROC 08670.002530/2026-59.",
     "parafrase": "Conserto do radar portátil de velocidade"},
    {"nome": "estabilizadores de tensão", "de": f"{MJ}-2-001568/2025",
     "portal": "VALOR QUE SE EMPENHA A FAVOR DA EMPRESA SUPER LICITE LICITACOES LTDA, CNPJ 33.275.120/0001 50, VISANDO A AQUISICAO DE 5 ESTABILIZADORES DETENSAO 1.8 KVA PARA A SPRF-CE, PROCESSO 08653.001568/2025-31, ",
     "parafrase": "Compra de estabilizadores de tensão para os computadores"},
    {"nome": "avaliação de imóvel", "de": "00394494011928-2-000026/2026",
     "portal": "CONTRATACAO DE SERVICOS DE CONTRATACAO DE SERVICO DE AVALIACAO DO IMOVEL OCUPADO PELA UNIVERSIDADE CORPORATIVA DA POLICIA RODOVIARIA FEDERAL, LOCALIZADO NA RODOVIA SC 401, KM 2,3 - BAIRRO VARGEM PEQUE",
     "parafrase": "Contratar a avaliação do valor de um imóvel ocupado pelo órgão"},
    {"nome": "algemas", "de": f"{SEJUSP}-2-000059/2026",
     "portal": "\"Compra de ALGEMAS DE PULSO, sob a forma de entrega integral, conforme condições e exigências estabelecidas no Anexo I - Termo de Referência\".",
     "parafrase": "Compra de algemas para os agentes"},
    {"nome": "bebedouros", "de": f"{SEJUSP}-2-000359/2026",
     "portal": "ADITIVO 15 UNIDADES - BEBEDOUROS\n Registro de Preços N° 248/2025 (Planejamento 376/2024)\n A ENTREGA DEVERÁ SER AGENDADA COM GUSTAVO NA SEÇÃO DE PATRIMÔNIO A TRAVÉS DOS TELEFONES (31) 3257-7707, (31) 3",
     "parafrase": "Compra de bebedouros de água para os prédios"},
    {"nome": "lavadora de alta pressão", "de": f"{PM}-2-000877/2026",
     "portal": "LAVADORA DE PRESSÃO PROFISSIONAL PARA O CAE/APM - PROCESSO SEI Nº 1250.01.0009253/2026-70.",
     "parafrase": "Compra de uma lavadora de alta pressão profissional"},
    {"nome": "colchões", "de": f"{MJ}-2-001569/2025",
     "portal": "AQUISICAO DE COLCHAO 0,88 X 1,88 PARA ATENDER A NECESSIDADE DA SPRF-RO. ARP 11/2025 (PREGAO 90023/2024 / UASG 200109). PROC 08671.003256/2025-44.",
     "parafrase": "Compra de colchões de solteiro"},
    {"nome": "ventiladores", "de": f"{PM}-2-000150/2026",
     "portal": "AQUISIÇÃO DE MATERIAIS PERMANENTES (VENTILADORES) PARA ATENDER A DEMANDA DA EFSD/APM, CONFORME PROCESSO DE COMPRA NR 01/2026. PROCESSO SEI Nº 1250.01.0017557/2025-32. EMENDA PARLAMENTAR FEDERAL DEPUTA",
     "parafrase": "Compra de ventiladores para as salas"},
    {"nome": "motosserras", "de": f"{MJ}-2-000978/2025",
     "portal": "AQUISIÇÃO DE 21 (VINTE E UM) MINI MOTOSSERRAS ELÉTRICAS PARA A SPRF-SC, CONFORME DECISÃO ADMINISTRATIVA 40/2025/NUCONT-SC, SEI 66766020, REFERENTE PROCESSO DE DISPENSA DE LICITAÇÃO 90006/2025 DA UG 20",
     "parafrase": "Compra de motosserras elétricas pequenas"},
    {"nome": "tatame", "de": f"{MJ}-2-001545/2025",
     "portal": "EMPENHO PARA AQUISIÇÃO DE TATAME PARA PISO DO DOJO CONFORME PROCESSO 08663.004792/2023-02",
     "parafrase": "Compra de tatame para forrar o chão da sala de lutas"},
]

CASOS_DO_ASSUNTO_DO_PR_197 = [
    {"nome": "transporte escolar (pedido de estudo técnico na busca fora)", "de": _m("000233/2024"), "assunto": "escolar",
     "portal": "Contratação de pessoa jurídica especializada, de forma continua, para transporte escolar, com utilização de veículo tipo ônibus com capacidade mínima de 43 passageiros",
     "parafrase": "Serviço de transporte escolar de ônibus para levar os alunos da rede municipal",
     "aceitas": {_m("000046/2026")}},
    {"nome": "café gourmet (pedido de estudo técnico na busca fora)", "de": _m("000173/2024"), "assunto": "café",
     "portal": "Registro de Preços para futura e eventual aquisição de Café Tipo Gourmet, pacote de 500g, com a finalidade de atender as demandas da Secretaria de Educação do Município",
     "parafrase": "Compra de café em pacote para as escolas e os setores da educação",
     "aceitas": {_m("000208/2026")}},
]


# ------------------------------------------------------------------------------------------------------------------------------------
# Base sem a TransCon e a FUNEC, escrito em 20/12/2026 antes de medir a regra do radical. Decisão 24 do Ramon, de 20/12/2026: "Decisão
# 24: não para as duas, com a ressalva da classificação". A migração 0026 já tira a TransCon (08435854000102), a FUNEC (16694465000120)
# e a Câmara (18561209000190) da lista de órgãos de Contagem. Na base carregada no Mac com o código da main (0c2eadb), Contagem fica com
# 254 compras e 339 documentos com texto, e saem 26 compras (15 da TransCon e 11 da FUNEC, a Câmara não tinha nenhuma).
#
# O que muda no gabarito, pela leitura dos objetos das 254 compras (busca por palavra do assunto, sem nota nenhuma, em
# o script de leitura dos rótulos, fora do repositório):
# 1- Sai das `aceitas` toda compra de órgão fora da lista. Kits de lanche, agências de viagens e coffee break continuam com aceita da
#    prefeitura (150/2026, 006/2026 e 110/2026).
# 2- O seguro de vida de estagiários perde a única aceita (a da FUNEC, 000005/2026), e nenhuma compra de Contagem tem seguro no objeto.
#    Ele passa para "nunca comprou".
# 3- Calibração: o material de escritório da PM (258/2025 e 201/2024) só achava o material de expediente da TransCon (000009/2026) e
#    passa para "sem parecida". O mobiliário da PM (795/2026) só acha, em Contagem, mobiliário hospitalar (002/2026 e 255/2025), e sai
#    da calibração por ficar ambíguo (a mesma regra das 27 sorteadas ambíguas do gabarito da calibração). A calibração fica com 32
#    compras e 64 formas: 17 com parecida e 15 sem.
# 4- Armadilha do radical: o pedido da conferência da coordenação, "construção de usina nuclear", em que a única palavra em comum com a
#    compra de manutenção de vias (132/2026) é o radical "usin", que vem de "usinado" em "concreto betuminoso usinado a quente (CBUQ)" no
#    objeto dela. Contagem nunca comprou usina. Vai só no texto da conferência, sem paráfrase.
#
# A regra do radical, escrita antes de medir:
# 1- O que muda: a palavra do pedido continua sendo o radical (to_tsvector português da normaliza_busca), mas cada radical em comum com
#    o objeto de uma compra passa a ter dois casos. Conta inteiro quando uma forma do pedido com esse radical (a palavra sem acento e no
#    singular, como sai da normaliza_busca, antes do radical) também aparece no objeto da compra. Conta só uma fração f do peso quando
#    só o radical bate (usina no pedido e usinado no objeto). O total do pedido, no denominador, não muda.
# 2- Duas versões: RR0 (f = 0, o radical sozinho não conta) e RR5 (f = 0,5, conta metade).
# 3- Vale para a semelhança das compras (o sinal e a ordem das compras parecidas). A semelhança das páginas não muda.
# 4- O limiar de cada versão é refeito nas 64 formas da calibração nova, com a regra de sempre (mais acertos, e no empate o de maior
#    folga). O "antes" é o módulo de hoje (regra R2) com o limiar refeito do mesmo jeito nas 64 formas.
# 5- Entra a versão que, com o limiar dela, não acertar menos sinais que o "antes" nos 52 pedidos nem no gabarito novo de 46, e que
#    disser "não tem" na armadilha da usina. Se as duas passarem, entra a que acertar mais sinais somando os dois, e no empate a RR5,
#    que muda menos. Se nenhuma passar, nada entra e os números vão na devolução.

ORGAOS_FORA_DA_BASE = {CNPJ_TRANSCON, "16694465000120", "18561209000190"}
_CALIBRACAO_PARA_SEM_PARECIDA = {f"{PM}-1-000258/2025", f"{PM}-1-000201/2024"}
_CALIBRACAO_AMBIGUA = {f"{PM}-1-000795/2026"}
_PASSA_PARA_NUNCA_COMPROU = {"seguro de vida de estagiários"}
ARMADILHA_DO_RADICAL = "construção de usina nuclear"


def _sem_orgaos_fora(caso: dict) -> dict:
    return {**caso, "aceitas": {a for a in caso.get("aceitas", set()) if a.split("-")[0] not in ORGAOS_FORA_DA_BASE}}


def calibracao_sem_transcon_e_funec(com_parecida: list, sem_parecida: list) -> tuple[list, list]:
    """As listas da calibração (as de gabarito_da_base_de_leitura.py) com os rótulos da base sem TransCon e FUNEC."""
    tem = [(k, o) for k, o in com_parecida if k not in _CALIBRACAO_PARA_SEM_PARECIDA.union(_CALIBRACAO_AMBIGUA)]
    sem = list(sem_parecida) + [(k, o) for k, o in com_parecida if k in _CALIBRACAO_PARA_SEM_PARECIDA]
    return tem, sem


PROVA_COMPROU_SEM_TRANSCON_E_FUNEC = [_sem_orgaos_fora(c) for c in PROVA_COMPROU]
PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC = list(PROVA_NUNCA_COMPROU)
GABARITO_NOVO_COMPROU_SEM_TRANSCON_E_FUNEC = [_sem_orgaos_fora(c) for c in GABARITO_NOVO_COMPROU if c["nome"] not in _PASSA_PARA_NUNCA_COMPROU]
GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC = list(GABARITO_NOVO_NUNCA_COMPROU) + [
    {k: v for k, v in c.items() if k != "aceitas"} for c in GABARITO_NOVO_COMPROU if c["nome"] in _PASSA_PARA_NUNCA_COMPROU]
