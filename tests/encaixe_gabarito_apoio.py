"""O gabarito do encaixe do texto livre no Catálogo Federal (20/12/2026), usado pelo teste e pelo script de medição em analises/.

Cada caso é um texto comum de pedido de prefeitura, o tipo do item que ele pede (material ou serviço) e o padrão que a descrição do item
precisa ter para ser "o tipo de coisa pedida". O padrão é lido sobre a descrição sem acento e em maiúsculas, sem as aspas do começo. O caso
acerta quando o item encaixado, ou uma das quatro alternativas, é do tipo pedido e casa com o padrão (critério do conferente: a tela mostra o
item e as alternativas, e a secretaria troca). O texto sem sentido acerta quando nada é encaixado.

Os dez primeiros são os do conferente de 20/12/2026, e os cinco seguintes são os mesmos pedidos escritos do jeito de quem pede."""
from __future__ import annotations

import re

ACENTOS = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçñÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑ", "aaaaaeeeeiiiiooooouuuucnAAAAAEEEEIIIIOOOOOUUUUCN")

M, S = "material", "servico"
PAPEL_A4 = r"^PAPEL\b(?!.*\b(HIGIENICO|TOALHA|ALUMINIO|CARBONO)\b).*\b(A4|SULFITE)\b"
NOTEBOOK = r"^(NOTEBOOK|MICROCOMPUTADOR PESSOAL (NOTEBOOK|TIPO LAPTOP))\b"
ESGOTO = r"DESENTUP|MANUTENCAO DE REDES.*ESGOTO|LIMPEZA DE FOSSA"

GABARITO: list[tuple[str, str | None, str | None]] = [
    # os dez do conferente
    ("papel sulfite A4", M, PAPEL_A4),
    ("dipirona", M, r"^DIPIRONA"),
    ("gasolina", M, r"^GASOLINA"),
    ("notebook", M, NOTEBOOK),
    ("desentupimento de rede de esgoto", S, ESGOTO),
    ("luva de procedimento", M, r"^LUVA\b.*PROCEDIMENTO"),
    ("caneta esferográfica azul", M, r"^CANETA ESFEROGRAFICA"),
    ("cadeira giratória", M, r"^CADEIRA\b(?! DE RODAS| ODONTOLOGICA| CLINICA| PARA AUTOMOVEL| DE BARBEARIA)"),
    ("manutenção de ar condicionado", S, r"(?=.*AR CONDICIONADO)(?=.*MANUTENCAO)"),
    ("xyzzy blorft", None, None),
    # os mesmos pedidos, do jeito de quem pede
    ("resma de papel sulfite A4 para impressora", M, PAPEL_A4),
    ("dipirona 500mg comprimido", M, r"^DIPIRONA"),
    ("gasolina para os veículos da frota", M, r"^GASOLINA"),
    ("notebook para uso administrativo", M, NOTEBOOK),
    ("serviço de desentupimento de rede de esgoto", S, ESGOTO),
    # escritório
    ("grampeador", M, r"^GRAMPEADOR\b(?! CIRURGICO| PELE)"),
    ("clipes para papel", M, r"^CLIPE\b(?! BATERIA| PARA ANEURISMA| USO CIRURGICO)"),
    ("envelope pardo", M, r"^ENVELOPE\b"),
    ("toner para impressora HP", M, r"^(CARTUCHO )?TONER\b"),
    ("fita adesiva transparente", M, r"^FITA ADESIVA\b(?! - USO CUTANEO)"),
    ("pasta suspensa", M, r"^PASTA (ARQUIVO|SUSPENSA)\b.*SUSPENSA"),
    # limpeza
    ("detergente neutro", M, r"^DETERGENTE\b"),
    ("água sanitária", M, r"^AGUA SANITARIA"),
    ("saco de lixo 100 litros", M, r"^SACO\b.*LIXO"),
    ("papel higiênico", M, r"^PAPEL HIGIENICO"),
    ("vassoura", M, r"^VASSOURA\b(?! MECANICA)"),
    ("desinfetante", M, r"^DESINFETANTE"),
    # saúde
    ("paracetamol gotas", M, r"^PARACETAMOL"),
    ("seringa descartável 5ml", M, r"^SERINGA\b(?! DE SOLUCAO| LABORATORIO| PARA BOMBA| ODONTOLOGICA)"),
    ("álcool em gel 70%", M, r"^ALCOOL ETILICO\b.*GEL"),
    ("máscara cirúrgica", M, r"^MASCARA (CIRURGICA|DESCARTAVEL)"),
    ("amoxicilina 500mg", M, r"^AMOXICILINA"),
    # combustível
    ("óleo diesel S10", M, r"^OLEO DIESEL"),
    ("álcool combustível", M, r"^ALCOOL\b.*COMBUSTIVEL"),
    # informática
    ("mouse sem fio", M, r"^MOUSE\b(?! PAD)"),
    ("teclado USB", M, r"^TECLADO\b(?! PARA)"),
    ("monitor 24 polegadas", M, r"^MONITOR (COMPUTADOR|VIDEO)\b"),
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
    ("cimento", M, r"^CIMENTO\b(?! ODONTOLOGICO| ORTOPEDICO| DE IONOMERO)"),
    ("tinta acrílica branca", M, r"^TINTA ACRILICA"),
    ("areia lavada", M, r"^AREIA\b(?! PARA FUNDICAO| - FILTRACAO)"),
    # alimentação escolar
    ("arroz tipo 1", M, r"^ARROZ"),
    ("feijão carioca", M, r"^FEIJAO|^LEGUMINOSA,.*FEIJAO"),
    ("leite integral", M, r"^LEITE\b(?! CONDENSADO| COCO| SOJA| DE ARROZ)"),
    ("óleo de soja", M, r"^OLEO VEGETAL\b.*SOJA"),
    ("carne moída", M, r"^CARNE\b.*MOIDA"),
    ("banana prata", M, r"^FRUTA\b.*BANANA"),
    ("fornecimento de alimentação escolar", S, r"^(?!.*(CONSULTORIA|TIQUETE|TICKET|VALE)).*(REFEIC|ALIMENTACAO ESCOLAR|MERENDA)"),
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
