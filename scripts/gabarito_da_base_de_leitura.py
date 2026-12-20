"""Gabarito da prova da base de leitura do redator (item 0.1.4), escrito em 19/12/2026 antes de qualquer busca rodar.

Este arquivo entra no ramo num commit só dele, antes do código da busca, para o histórico mostrar que a resposta esperada veio antes
do resultado.

De onde vêm os objetos: do arquivo de conferência do banco contra o portal nacional (conferencia_banco_contra_portal_2026-12-18.csv,
na pasta do portfólio de prefeituras), que traz o objeto de cada compra cortado em uns 200 caracteres. Nenhuma compra daqui está na
base de leitura: as da prova e da calibração são compras de 2023 a 2025 que o leitor do portal não leu (a leitura começa em
01/01/2026), ou compras de órgãos de fora da prefeitura.

Três listas:
1- CALIBRACAO_TEM_PARECIDA e CALIBRACAO_SEM_PARECIDA: 33 compras sorteadas com a semente 20261219 (30 da prefeitura, FUNEC e
   TRANSCON de 2023 a 2025, e 30 da Polícia Militar e do Ministério da Justiça), rotuladas à mão lendo os objetos das compras da
   base, antes de qualquer nota. Servem para escolher a medida de semelhança e o limiar do sinal "Contagem não tem compra parecida".
   As 27 sorteadas que ficaram ambíguas no rótulo não entram. A 2024/23 (Govplan) sai porque o contrato dela está na base.
2- PROVA: 11 compras antigas de Contagem com o conjunto de compras da base que contam como acerto no topo, e 2 compras da Polícia
   Militar de objeto que Contagem nunca comprou (nenhum objeto de compra ou contrato da prefeitura, da FUNEC, da TRANSCON ou da
   Câmara no arquivo de conferência tem "piscina" ou "desentup"). A prova roda uma vez, com a medida e o limiar já congelados
   pela calibração.
"""

CNPJ_MUNICIPIO = "18715508000131"
CNPJ_FUNEC = "16694465000120"


def _m(numero_e_ano: str) -> str:
    return f"{CNPJ_MUNICIPIO}-1-{numero_e_ano}"


CALIBRACAO_TEM_PARECIDA = [
    (_m("000073/2025"), "[Portal de Compras Públicas] - PRESTAÇÃO DE SERVIÇOS DE CONSULTORIA PARA ANÁLISE E ADEQUAÇÃO DE PROJETOS DE ENGENHARIA, GERENCIAMENTO E SUPERVISÃO DO REMANESCENTE DE OBRA, SUPORTE ADMINISTRATIVO, TÉCN"),
    (_m("000224/2024"), "Aquisição de medicamentos manipulados padronizados na RELAÇÃO MUNICIPAL DE MEDICAMENTOS ESSENCIAIS - REMUME, destinados aos atendimentos realizados nos Centros de Atendimento Especializados (Iria Dini"),
    (_m("000181/2025"), "[Portal de Compras Públicas] - Revitalização do pavimento, da rede de drenagem, acessibilidade e sinalização de vias da regional Sede, Contagem/MG"),
    (_m("000062/2025"), "Contratação de empresa especializada na prestação de serviço para locação de 06 (seis) freezers horizontais com capacidade entre 400 a 439 litros, para o período de 03/07/2025 a 14/07/2025, com finali"),
    (_m("000017/2025"), "Contratação por dispensa de licitação de pessoa jurídica para a prestação de serviços de extração de recortes diários, com o fornecimento de informações à área Jurídica da Procuradoria-Geral do Municí"),
    (_m("000242/2024"), "Rateio das despesas do Consórcio Público Instituição de Cooperação Intermunicipal do Médio Paraopeba (ICISMEP) entre os CONSORCIADOS, tendo como finalidade o efetivo funcionamento da sede administrati"),
    (_m("000028/2024"), "[Portal de Compras Públicas] - EXECUÇÃO DE OBRAS DE REVITALIZAÇÃO DO PAVIMENTO, DRENAGEM SUPERFICIAL E IMPLANTAÇÃO DE REDES DE DRENAGEM EM VIAS – PROGRAMA ASFALTO NOVO, CONTAGEM/MG. . • LOTE 1 - Re"),
    (_m("000111/2024"), "A contratação tem por objeto a Locação de imóvel para continuar a sediar a AUTARQUIA MUNICIPAL DE TRÂNSITO E TRANSPORTE DE CONTAGEM – TRANSCON, localizado na avenida Babita Camargos, nº 1.295, LUC 21,"),
    (_m("000122/2024"), "A contratação tem por objeto o serviço de assinatura de licença de uso de software de simulação de transportes Ainsum Next, conforme condições, quantidades e exigências estabelecidas no Termo de Refer"),
    (_m("000154/2025"), "Contratação por dispensa de licitação de serviços de assinatura de software de programas de computador do tipo editor gráfico e editor de vídeo, com funcionalidades compatíveis com as necessidades da"),
    (_m("000009/2023"), "Contratação da apresentação musical da banda Legião II, por meio da associação civil exclusiva da banda: GLOBAL SUPPORT para apresentação no município de Contagem MG durante os eventos da cidade."),
    (_m("000069/2024"), "Contratação de serviços de manutenção preventiva e corretiva especializada, com reposição de peças incluído, exceto tubos de raios X e FPD, para o equipamento de Raios-X. Modelo: Radspeed Pro, Marca S"),
    (_m("000288/2024"), "REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE PRODUTOS ODONTOLÓGICOS PARA ATENDER A REDE SUS DO MUNICÍPIO DE CONTAGEM/MG."),
    (_m("000049/2024"), "Locação de imóvel imóvel para abrigar o Projeto Fica Vivo; registrado no Cartório de Registro de Imóveis de Contagem sob a matrícula nº. 31.918, livro nº. 02, com área considerada de 165m?, com descri"),
    ("16695025000197-1-000258/2025", "A aquisição dos materiais de Consumo/ Escritório para o 48° BPM em MG."),
    ("00394494010441-1-000141/2022", "O objeto da presente dispensa é a escolha da proposta mais vantajosa para a contratação, por dispensa de licitação, de empresa especializada para \"Fornecimento de água mineral e gás GLP\" para \"Delegac"),
    ("16695025000197-1-000795/2026", "Aquisição definitiva de mobiliários, materiais de consumo, utensílios domésticos, equipamentos de uso administrativo e recursos audiovisuais."),
    ("00394494010441-1-000004/2022", "Aquisição de Gêneros Alimentícios, açúcar cristal e copo descartável, para a Superintendência da Polícia Rodoviária Federal em Minas Gerais."),
    ("16695025000197-1-000494/2024", "MATERIAIS DE CONSTRUÇÃO para atender a Sede da 2ª Região de Polícia Militar com o COP/Trânsito, em Contagem/MG"),
    ("16695025000197-1-000201/2024", "Itens de Material de Escritório"),
]

CALIBRACAO_SEM_PARECIDA = [
    (_m("000149/2024"), "[Portal de Compras Públicas] - CONTRATAÇÃO DE EMPRESA PARA FORNECIMENTO DE EQUIPAMENTO DE ARMAZENAMENTO DE DADOS DO TIPO STORAGE, PARA ATENDIMENTO DA DEMANDA DA SECRETARIA MUNICIPAL DE TECNOLOGIA DA I"),
    (_m("000130/2024"), "[Portal de Compras Públicas] - Contratação de Empresa especializada em serviço de fretamento para realização do transporte de 03 (três) veículos do tipo MASTER FURGÃO (AMBULÂNCIA) – RENAULT, doados pe"),
    (_m("000081/2025"), "[Portal de Compras Públicas] - REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE RAÇÃO PARA ALIMENTAÇÃO E MANUTENÇÃO DOS ANIMAIS (CÃES E GATOS) DA UNIDADE DE VIGILÂNCIA E CONTROLE DE ZOONOSES (UV"),
    (_m("000116/2024"), "SELEÇÃO PÚBLICA DE ENTIDADES ORGANIZADORAS INTERESSADAS EM PROMOVER EMPREENDIMENTOS HABITACIONAIS DE INTERESSE SOCIAL EM IMÓVEIS SITUADOS NO MUNICÍPIO DE CONTAGEM, DISPONIBILIZADOS POR MEIO DESTE PROC"),
    ("00394494010441-1-000756/2025", "Inatalação/Manutenção - Circuito Fechado TV"),
    ("16695025000197-1-000300/2025", "Serviço de serralheria para confecção e instalação de um portão corrediço automatizado para o 66° BPM em Betim"),
    ("00394494010441-1-000407/2026", "Contratação de serviço especializado, para desmontagem de torre de radiocomunicação em João Pinheiro/MG"),
    ("16695025000197-1-000968/2025", "Aquisição de 02 (duas) FRAGMENTADORAS a fim de serem utilizadas pela Seção de Inteligência do 2º Batalhão de Policiamento Especializado e pelo Núcleo de Justiça e Disciplina/Secretaria do 2ºBPE"),
    ("16695025000197-1-000877/2025", "Um compressor de ar para atender demanda da seção FROTA/EM2ªRPM."),
    ("16695025000197-1-001339/2024", "Serviço de manutenção e reparo em sistema de caixa d´ água"),
    ("00394494010441-1-000022/2022", "Contratação de empresa especializada para confecção de recortes de filme (PU), do tipo termo transferência, com os nomes dos Policiais Rodoviários Federais lotados na Superintendência da Polícia Rodov"),
    ("16695025000197-1-001126/2026", "Suprimentos de informática e pilhas para as Bases Comunitárias Móveis da 2ª RPM."),
    ("00394494010441-1-000272/2024", "Aquisição de equipamentos e insumos para sistema de monitoramento por câmeras CFTV para a Sede da Delegacia 15, UOP's I e Tática em Uberlândia/MG."),
]

# Cada caso: a compra de onde o objeto veio, o objeto, o sinal esperado e o conjunto de compras da base que conta como acerto quando
# aparece em primeiro lugar entre as compras parecidas. Conjunto vazio: o acerto é o sinal dizer que Contagem não tem compra parecida.
PROVA = [
    {"nome": "locação de ambulância", "de": _m("000186/2025"),
     "objeto": "[Portal de Compras Públicas] - CONTRATAÇÃO DE EMPRESA ESPECIALIZADA NA LOCAÇÃO DE AMBULÂNCIA TIPO B PARA O SERVIÇO MÓVEL DE URGÊNCIA, AMBULÂNCIA TIPO A, E AMBULÂNCIA TIPO A COM ACESSIBILIDADE PARA O T",
     "tem_parecida": True, "aceitas": {_m("000222/2025"), _m("000029/2026")}},
    {"nome": "material didático de inglês", "de": _m("000199/2025"),
     "objeto": "REGISTRO DE PREÇO PARA FUTURA E EVENTUAL AQUISIÇÃO DO MATERIAL DIDÁTICO DE LÍNGUA INGLESA SPAGHETTI KIDS, PARA ATENDER A DEMANDA DOS ESTUDANTES DO 1º AO 5º ANO DO ENSINO FUNDAMENTAL DA REDE MUNICIPAL",
     "tem_parecida": True, "aceitas": {_m("000005/2026")}},
    {"nome": "dispositivos para oxigenoterapia", "de": _m("000159/2025"),
     "objeto": "REGISTRO DE PREÇOS PARA FUTURA E EVENTUAL AQUISIÇÃO DE DISPOSITIVOS PARA OXIGENOTERAPIA PARA ATENDER A REDE SUS DO MUNICÍPIO DE CONTAGEM/MG.",
     "tem_parecida": True, "aceitas": {_m("000044/2026")}},
    {"nome": "polpa de frutas da agricultura familiar", "de": _m("000143/2025"),
     "objeto": "Aquisição do gênero alimentício POLPA DE FRUTAS CONGELADA, da Agricultura Familiar, por meio exclusivo de processo de Chamada Pública Eletrônica visando a contratação de Cooperativas de Agricultores e",
     "tem_parecida": True, "aceitas": {_m("000237/2025")}},
    {"nome": "premiação da mostra audiovisual escolar", "de": _m("000167/2025"),
     "objeto": "AQUISIÇÃO DE ITENS PARA A PREMIAÇÃO DOS GANHADORES DA MOSTRA AUDIOVISUAL ESCOLAR (MAVE), DA 3ª EDIÇÃO COM O TEMA: “A PAZ COMO CULTURA: VIVÊNCIA ESSA IDEIA”, REALIZADA EM 2023 E DA 4ª EDIÇÃO COM O TEMA",
     "tem_parecida": True, "aceitas": {_m("000100/2026"), _m("000207/2026"), f"{CNPJ_FUNEC}-1-000011/2026"}},
    {"nome": "modificação de rede de distribuição de energia", "de": _m("000236/2024"),
     "objeto": "Dispensa de Licitação N° 047/2024 - MODIFICAÇÃO DE REDE DE DISTRIBUIÇÃO AÉREA PARA ATENDIMENTO NAS RUAS “F” E “B” DO BAIRRO TUPÃ, NO MUNICÍPIO DE CONTAGEM, CONTENDO REALOCAÇÃO DE 05 POSTES EQUIPADOS",
     "tem_parecida": True, "aceitas": {_m(n) for n in ("000020/2026", "000021/2026", "000039/2026", "000060/2026", "000069/2026", "000070/2026",
                                                     "000084/2026", "000119/2026", "000129/2026", "000187/2026", "000188/2026", "000223/2025")}},
    {"nome": "drenagem pluvial em vias", "de": _m("000218/2025"),
     "objeto": "[Portal de Compras Públicas] - CONCORRÊNCIA ELETRÔNICA N. 030/2025 PROCESSO N. 243/2025 EDITAL N. 131/2025 OBJETO IMPLANTAÇÃO DE REDES DE DRENAGEM PLUVIAL EM VIAS DO BAIRRO VALE DAS AMENDOEI",
     "tem_parecida": True, "aceitas": {_m("000033/2026"), _m("000177/2026"), _m("000117/2026"), _m("000123/2026")}},
    {"nome": "locação de imóvel para o Conselho Tutelar", "de": _m("000156/2024"),
     "objeto": "Locação de imóvel para abrigar o Conselho Tutelar Ressaca, localizado no endereço da Rua: Zarife de Oliveira Dias nº. 106, CEP: 32.115-240, Novo Progresso - Contagem/MG, com 05 (cinco) salas tipo admi",
     "tem_parecida": True, "aceitas": {_m(n) for n in ("000018/2026", "000023/2026", "000051/2026", "000080/2026", "000085/2026", "000106/2026",
                                                     "000194/2026", "000200/2026", "000209/2026", "000246/2025", "000247/2025", "000262/2025",
                                                     "000292/2024")}},
    {"nome": "café gourmet", "de": _m("000173/2024"),
     "objeto": "[Portal de Compras Públicas] - Registro de Preços para futura e eventual aquisição de Café Tipo Gourmet, pacote de 500g, com a finalidade de atender as demandas da Secretaria de Educação do Município",
     "tem_parecida": True, "aceitas": {_m("000208/2026")}},
    {"nome": "açúcar cristal (a parecida é um edital que só está no Mac)", "de": _m("000109/2025"),
     "objeto": "Registro de Preços para futura e eventual aquisição de gênero alimentício (AÇÚCAR TIPO CRISTAL, BRANCO, PACOTE DE 5KG), destinado ao atendimento das demandas da Prefeitura de Contagem, conforme condiç",
     "tem_parecida": True, "aceitas": {_m("000143/2024")}},
    {"nome": "transporte escolar", "de": _m("000233/2024"),
     "objeto": "[Portal de Compras Públicas] - Contratação de pessoa jurídica especializada, de forma continua, para transporte escolar, com utilização de veículo tipo ônibus com capacidade mínima de 43 (quarenta e",
     "tem_parecida": True, "aceitas": {_m("000046/2026")}},
    {"nome": "limpeza de piscina (Contagem nunca comprou)", "de": "16695025000197-1-000668/2025",
     "objeto": "Aquisição de materiais para limpeza e manutenção da piscina do 18º Batalhão",
     "tem_parecida": False, "aceitas": set()},
    {"nome": "desentupimento de rede de esgoto (Contagem nunca comprou)", "de": "16695025000197-1-001000/2025",
     "objeto": "O objeto é a contratação de serviço de Desentupimento e Limpeza preventiva dos banheiros e da rede de esgoto na Unidade PM, o 40º BPM.",
     "tem_parecida": False, "aceitas": set()},
]
