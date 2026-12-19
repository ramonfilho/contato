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

Quatro listas:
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
