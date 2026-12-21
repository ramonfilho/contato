"""O gabarito do encaixe do texto livre no Catálogo Federal (20/12/2026), usado pelo teste e pelo script de medição em analises/.

Cada caso é um texto comum de pedido de prefeitura, o tipo do item que ele pede (material ou serviço) e o padrão que a descrição do item
precisa ter para ser "o tipo de coisa pedida". O padrão é lido sobre a descrição sem acento e em maiúsculas, sem as aspas do começo. O caso
acerta quando o item encaixado, ou uma das quatro alternativas, é do tipo pedido e casa com o padrão (critério do conferente: a tela mostra o
item e as alternativas, e a secretaria troca). O texto sem sentido acerta quando nada é encaixado.

Os dez primeiros são os do conferente de 20/12/2026, e os cinco seguintes são os mesmos pedidos escritos do jeito de quem pede.
Na segunda conferência (20/12/2026) o padrão passou a conferir o item, e não só o nome do produto: o que o texto pede (S10, 500 mg, 24
polegadas, giratória, branca) tem de estar na descrição, e o uso que um servidor recusaria (gasolina de aviação, amoxicilina associada)
fica fora."""
from __future__ import annotations

import re

ACENTOS = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçñÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑ", "aaaaaeeeeiiiiooooouuuucnAAAAAEEEEIIIIOOOOOUUUUCN")

M, S = "material", "servico"
PAPEL_A4 = r"^PAPEL\b(?!.*\b(HIGIENICO|TOALHA|ALUMINIO|CARBONO)\b)(?=.*\bA4\b)(?!.*\bCOR: (?!BRANC))"   # A4 e branco (ou sem cor)
GASOLINA = r"^GASOLINA\b.*AUTOMOTIV"   # a automotiva, e nunca a de aviação
NOTEBOOK = r"^(NOTEBOOK|MICROCOMPUTADOR PESSOAL (NOTEBOOK|TIPO LAPTOP))\b"
ESGOTO = r"DESENTUP|MANUTENCAO DE REDES.*ESGOTO|LIMPEZA DE FOSSA"

GABARITO: list[tuple[str, str | None, str | None]] = [
    # os dez do conferente
    ("papel sulfite A4", M, PAPEL_A4),
    ("dipirona", M, r"^DIPIRONA\b(?!.*ASSOCIA)"),
    ("gasolina", M, GASOLINA),
    ("notebook", M, NOTEBOOK),
    ("desentupimento de rede de esgoto", S, ESGOTO),
    ("luva de procedimento", M, r"^LUVA\b.*PROCEDIMENTO"),
    ("caneta esferográfica azul", M, r"^CANETA ESFEROGRAFICA\b.*AZUL"),
    ("cadeira giratória", M, r"^CADEIRA\b(?! DE RODAS| ODONTOLOGICA| CLINICA| PARA AUTOMOVEL| DE BARBEARIA).*GIRATORI"),
    ("manutenção de ar condicionado", S, r"(?=.*AR CONDICIONADO)(?=.*MANUTENCAO)"),
    ("xyzzy blorft", None, None),
    # os mesmos pedidos, do jeito de quem pede
    ("resma de papel sulfite A4 para impressora", M, PAPEL_A4),
    ("dipirona 500mg comprimido", M, r"^DIPIRONA\b(?!.*ASSOCIA).*\b500 ?MG\b(?!/)"),
    ("gasolina para os veículos da frota", M, GASOLINA),
    ("notebook para uso administrativo", M, NOTEBOOK),
    ("serviço de desentupimento de rede de esgoto", S, ESGOTO),
    # escritório
    ("grampeador", M, r"^GRAMPEADOR\b(?! CIRURGICO| PELE)"),
    ("clipes para papel", M, r"^CLIPE\b(?! BATERIA| PARA ANEURISMA| USO CIRURGICO)"),
    ("envelope pardo", M, r"^ENVELOPE\b.*PARD"),
    ("toner para impressora HP", M, r"^(CARTUCHO )?TONER\b.*\bHP\b"),
    ("fita adesiva transparente", M, r"^FITA ADESIVA\b(?! - USO CUTANEO)"),
    ("pasta suspensa", M, r"^PASTA (ARQUIVO|SUSPENSA)\b.*SUSPENSA"),
    # limpeza
    ("detergente neutro", M, r"^DETERGENTE\b.*NEUTRO"),
    ("água sanitária", M, r"^AGUA SANITARIA"),
    ("saco de lixo 100 litros", M, r"^SACO\b.*LIXO.*\b100 ?(L|LITROS)\b"),
    ("papel higiênico", M, r"^PAPEL HIGIENICO"),
    ("vassoura", M, r"^VASSOURA\b(?! MECANICA)"),
    ("desinfetante", M, r"^DESINFETANTE"),
    # saúde
    ("paracetamol gotas", M, r"^PARACETAMOL\b(?!.*ASSOCIA).*(GOTAS|SOLUCAO ORAL)"),
    ("seringa descartável 5ml", M, r"^SERINGA\b(?! DE SOLUCAO| LABORATORIO| PARA BOMBA| ODONTOLOGICA).*(?<![\d,.])5 ?ML\b"),
    ("álcool em gel 70%", M, r"^ALCOOL ETILICO\b.*GEL"),
    ("máscara cirúrgica", M, r"^MASCARA (CIRURGICA|DESCARTAVEL)"),
    ("amoxicilina 500mg", M, r"^AMOXICILINA\b(?!.*(ASSOCIA|CLAVULAN|CLARITROMICINA)).*\b500 ?MG\b"),
    # combustível
    ("óleo diesel S10", M, r"^OLEO DIESEL\b.*AUTOMOTIVO.*ENXOFRE 10 MG/KG"),   # o S10 do catálogo é o enxofre de 10 mg/kg
    ("álcool combustível", M, r"^ALCOOL\b.*COMBUSTIVEL"),
    # informática
    ("mouse sem fio", M, r"^MOUSE\b(?! PAD).*(SEM FIO|WIRELESS)"),
    ("teclado USB", M, r"^TECLADO\b(?! PARA).*\bUSB\b"),
    ("monitor 24 polegadas", M, r"^MONITOR (COMPUTADOR|VIDEO)\b.*\b(23[,.]8|24) ?(POL|\")"),
    ("cartucho de tinta para impressora", M, r"^CARTUCHO (DE )?TINTA\b"),
    # serviço de manutenção e outros serviços
    ("manutenção de veículos", S, r"(?=.*MANUTENCAO)(?=.*VEICUL)"),
    ("manutenção de computadores", S, r"(?=.*MANUTENCAO)(?=.*COMPUTADOR)"),
    ("dedetização", S, r"DEDETIZACAO|DESINSETIZACAO"),
    ("coleta de lixo", S, r"COLETA\b.*LIXO"),
    ("poda de árvores", S, r"\bPODA\b"),
    ("contratação de empresa de limpeza e conservação", S, r"LIMPEZA E CONSERVACAO|SERVICO ESPECIALIZADO DE LIMPEZA"),
    ("locação de veículos", S, r"LOCACAO\b.*VEICUL"),
    # obra pequena
    ("reforma de telhado", S, r"TELHADO"),
    ("pintura de parede", S, r"PINTURA EM GERAL|REFORMA PREDIAL"),
    ("cimento", M, r"^CIMENTO\b.*PORTLAND"),
    ("tinta acrílica branca", M, r"^TINTA ACRILICA\b.*BRANC"),
    ("areia lavada", M, r"^AREIA\b(?! PARA FUNDICAO| - FILTRACAO)"),
    # alimentação escolar
    ("arroz tipo 1", M, r"^ARROZ\b.*TIPO ?1\b"),
    ("feijão carioca", M, r"^(FEIJAO|LEGUMINOSA,.*FEIJAO).*CARIOCA"),
    ("leite integral", M, r"^LEITE\b(?! CONDENSADO| COCO| SOJA| DE ARROZ).*INTEGRAL"),
    ("óleo de soja", M, r"^OLEO VEGETAL\b.*SOJA"),
    ("carne moída", M, r"^CARNE\b.*MOIDA"),
    ("banana prata", M, r"^FRUTA\b.*BANANA.*PRATA"),
    ("fornecimento de alimentação escolar", S, r"^(?!.*(CONSULTORIA|TIQUETE|TICKET|VALE)).*(REFEIC|ALIMENTACAO ESCOLAR|MERENDA)"),
]


# A lista separada (20/12/2026, segunda conferência): 44 pedidos que o ajuste do encaixe não usa. Ela foi escrita antes da segunda rodada
# de ajuste, e o padrão de cada caso confere o item (o produto e o que o texto pede, como 600 mg ou 8 furos), lido no próprio catálogo.
# O ajuste olha só o total dela, antes e depois.
LISTA_SEPARADA = [
    # escritório
    ("bloco de anotações adesivo", M, r"^BLOCO\b.*(ADESIV|AUTOADESIV)"),
    ("lápis preto nº 2", M, r"^LAPIS\b(?!.*\bCOR(ES)?\b)(?!.*CERA).*\b(PRETO|GRAFITE)\b"),
    ("borracha branca escolar", M, r"^BORRACHA (APAGADORA|ESCOLAR|PARA APAGAR)|^BORRACHA\b.*APAGAR"),
    ("cola branca 90g", M, r"^COLA\b.*\b(BRANCA|PVA)\b"),
    ("tesoura escolar sem ponta", M, r"^TESOURA\b.*(ESCOLAR|SEM PONTA|PONTA (ARREDONDADA|ROMBA|REDONDA))"),
    ("pincel atômico", M, r"^PINCEL ATOMICO"),
    ("calculadora de mesa 12 dígitos", M, r"^CALCULADORA\b(?!.*(GRAFICA|CIENTIFICA)).*NUMERO DIGITOS: 12\b"),
    # limpeza e copa
    ("pano de chão", M, r"^PANO\b.*\b(CHAO|LIMPEZA)\b"),
    ("esponja dupla face", M, r"^ESPONJA\b.*DUPLA FACE"),
    ("luva de borracha para limpeza", M, r"^LUVA\b(?!.*(PROCEDIMENTO|CIRURG|ESTERIL|ISOLANTE|ALTA TENSAO)).*(BORRACHA|LATEX).*(LIMPEZA|DOMESTIC|MULTIUSO|FORRAD)"),
    ("copo descartável 200ml", M, r"^COPO\b.*DESCARTAVEL.*\b200 ?ML\b"),
    ("papel toalha interfolhado", M, r"^(TOALHA DE PAPEL|PAPEL TOALHA)\b.*INTERFOLHA"),
    ("sabão em pó", M, r"^SABAO\b.*\bPO\b"),
    # saúde
    ("ibuprofeno 600mg", M, r"^IBUPROFENO\b(?!.*ASSOCIA).*\b600 ?MG\b"),
    ("omeprazol 20mg", M, r"^OMEPRAZOL\b(?!.*ASSOCIA).*\b20 ?MG\b"),
    ("losartana 50mg", M, r"^LOSARTANA\b(?!.*(ASSOCIA|HIDROCLOROT)).*\b50 ?MG\b"),
    ("soro fisiológico 0,9%", M, r"^CLORETO DE SODIO\b.*\b0[,.]9 ?%"),
    ("agulha hipodérmica descartável", M, r"^AGULHA\b.*HIPODERMICA"),
    ("esparadrapo", M, r"^FITA ADESIVA - USO CUTANEO\b.*ESPARADRAPO"),
    ("termômetro digital", M, r"^TERMOMETRO\b.*DIGITAL"),
    ("atadura de crepe", M, r"^ATADURA CREPOM"),
    # alimentação
    ("macarrão espaguete", M, r"^MACARRAO\b.*ESPAGUETE"),
    ("açúcar cristal", M, r"^ACUCAR\b.*CRISTAL"),
    ("café torrado e moído", M, r"^CAFE\b.*TORRADO.*MOIDO"),
    ("farinha de trigo", M, r"^FARINHA\b.*TRIGO"),
    ("sal refinado", M, r"^SAL\b.*REFINADO"),
    ("água mineral sem gás 500ml", M, r"^AGUA MINERAL\b(?!.*COM GAS).*\b500 ?ML\b"),
    # informática
    ("pen drive 32gb", M, r"^(MEMORIA PORTATIL MICROCOMPUTADOR|MEMORIA FLASH)\b(?=.*PEN ?DRIVE)(?=.*\b32 ?GB\b)"),
    ("cabo HDMI", M, r"^CABO\b.*\bHDMI\b"),
    ("nobreak 1200va", M, r"^FONTE ALIMENTACAO ININTERRUPTA\b.*\b(1[.,]2 ?KVA|1\.?200 ?VA)\b"),
    ("impressora multifuncional laser", M, r"^(IMPRESSORA|EQUIPAMENTO MULTIFUNCIONAL|MULTIFUNCIONAL)\b.*LASER"),
    # obra, frota
    ("tijolo cerâmico 8 furos", M, r"^TIJOLO\b.*QUANTIDADE FUROS: 8\b"),
    ("brita 1", M, r"^(PEDRA BRITADA|BRITA)\b"),
    ("cal hidratada", M, r"^CAL\b.*HIDRATADA"),
    ("óleo lubrificante para motor", M, r"^OLEO LUBRIFICANTE\b.*MOTOR"),
    ("bateria automotiva 60ah", M, r"^BATERIA\b(?!.*(CELULAR|NOTEBOOK|RADIO)).*\b60 ?AH\b"),
    # serviços
    ("serviço de vigilância armada", S, r"VIGILANCIA\b.*ARMAD"),
    ("coleta de lixo hospitalar", S, r"(COLETA|RECOLHIMENTO).*(HOSPITALAR|SAUDE|INFECT)|RESIDUOS? (DE )?SERVICOS? DE SAUDE"),
    ("locação de impressoras", S, r"LOCACAO.*(IMPRESSORA|IMPRESSAO|REPROGRAF)|OUTSOURCING.*IMPRESS"),
    ("transporte escolar", S, r"TRANSPORTE.*(ESCOLAR|ESTUDANTE|ALUNO)"),
    ("serviço de jardinagem", S, r"JARDINAGEM|\bJARDI"),
    ("recarga de extintores", S, r"EXTINTOR"),
    ("lavagem de veículos", S, r"LAVAGEM.*VEICUL|VEICUL.*LAVAGEM"),
    ("serviço de chaveiro", S, r"CHAVEIRO|(COPIA|CONFECCAO|DUPLICACAO) DE CHAVE"),
]

def descricao_lida(descricao: str) -> str:
    """A descrição como o padrão a lê: sem acento, em maiúsculas, sem aspas nem espaço no começo."""
    return descricao.translate(ACENTOS).upper().lstrip('" ')


def item_certo(item: dict | None, tipo: str | None, padrao: str | None) -> bool:
    """O item é do tipo pedido e a descrição casa com o padrão. Para o texto sem sentido (tipo vazio), certo é não ter item."""
    if tipo is None:
        return item is None
    return item is not None and item["tipo"] == tipo and re.search(padrao, descricao_lida(item["descricao"])) is not None


def confere(encaixe: dict, tipo: str | None, padrao: str | None) -> tuple[bool, bool]:
    """(acertou entre o item e as alternativas, acertou já no item encaixado)."""
    no_item = item_certo(encaixe["item"], tipo, padrao)
    if tipo is None:
        return no_item, no_item
    return no_item or any(item_certo(a, tipo, padrao) for a in encaixe["alternativas"]), no_item
