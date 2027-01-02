"""A forma da compra: dispensa por valor, licitação, fornecedor único, emergência ou compra por ata (31/12/2026).

Para que serve: o sistema sugere a forma e diz por quê, e o servidor muda na página da compra quando quiser. A forma decide se a compra passa pelo estudo técnico e que documento fecha a compra.
Entrada: a compra como compra_em_andamento.py a lê, com o que está em campo_da_compra (a forma que a pessoa escolheu, o motivo dela, e a que o sistema seguiu) e o resumo da pesquisa de preços.
Processamento: `sugestao` compara o valor da pesquisa com o limite do art. 75 da Lei 14.133, que é o do inciso I na obra, no serviço de engenharia e na manutenção de veículo (`do_inciso_i`), e o do inciso II no resto. `da_compra` junta a escolha e a sugestão. `razao` escreve por que não há licitação, com os dados desta compra. Por que não há estudo está em contato/estudo_dispensado.py.
Saída: {forma, escolha, motivo, sugestao, porque, tem_base} para a tela, e o texto de por que não há licitação para o termo, a requisição e o PDF. Quem grava e move a compra é contato/compra_em_andamento.py.
Este arquivo não abre banco, porque a tela, que não tem acesso a ele, também o usa. Como se prova: tests/test_forma_da_compra.py."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from contato import obra, regras_do_edital

DISPENSA, LICITACAO, UNICO, EMERGENCIA, ATA = "dispensa_por_valor", "licitacao", "fornecedor_unico", "emergencia", "compra_por_ata"
# forma: (o nome, o que ela é, numa linha)
FORMAS: dict[str, tuple[str, str]] = {
    DISPENSA: ("Dispensa por valor", "O valor fica abaixo do limite da lei, e não há disputa."),
    LICITACAO: ("Licitação", "As empresas disputam, e a compra passa pelo estudo técnico."),
    UNICO: ("Fornecedor único", "Só uma empresa pode vender o que se pede."),
    EMERGENCIA: ("Emergência", "Esperar pela licitação causa prejuízo ou risco às pessoas."),
    ATA: ("Compra por ata", "O item já está numa ata de registro de preços. A compra passa pelo estudo técnico.")}
NA_OBRA = "As empresas disputam. Na obra é concorrência. No serviço comum de engenharia, também pode ser pregão."          # Lei 14.133/2021, artigos 6º, XXXVIII e XLI, e 29
PEDEM_MOTIVO = {UNICO: "Escreva por que só uma empresa pode vender.", EMERGENCIA: "Escreva qual é a emergência."}
ETAPA, ESCOLHIDA, MOTIVO, DO_SISTEMA = "pedido", "forma_da_compra", "motivo_da_forma", "forma_do_sistema"       # onde e com que nome a forma mora em campo_da_compra
CAMPOS = (ESCOLHIDA, MOTIVO, DO_SISTEMA)
TAMANHO_DO_MOTIVO = 600
PRECOS_QUE_BASTAM = 3        # com menos que isto, o item fora do Catálogo Federal não define a forma da compra
PRECO_PRESTA = (None, "justificativa")        # o item com um ou dois preços já tem valor, e só falta a justificativa
MONTADO = "Montado pelo sistema, sem disputa"       # o nome de quem escreveu, nos dois documentos do fim da compra que não tem edital
FUSO = timezone(timedelta(hours=-3))
O_QUE_FECHA = {DISPENSA: ("o aviso da dispensa", "o contrato da dispensa"), UNICO: ("a justificativa da inexigibilidade", "o contrato da inexigibilidade"),
               EMERGENCIA: ("a justificativa da dispensa por emergência", "o contrato da compra por emergência"), ATA: ("o pedido de compra pela ata", "o contrato da compra por ata")}


ANTES_DE_FECHAR = ("pedido", "estudo-tecnico", "pesquisa-de-precos")        # as etapas do banco em que o valor ainda não fechou


def valor_fechado(compra: Mapping[str, Any]) -> bool:
    """O setor de compras já fechou o valor, mesmo que a compra tenha voltado ao estudo depois."""
    ultimo = next((a["acao"] for a in reversed(compra.get("andamentos") or []) if a["etapa"] == "pesquisa-de-precos" and a.get("depois_do_movimento") != -1), None)          # -1 é de antes da troca do item
    return compra["processo"].get("etapa", "pedido") not in ANTES_DE_FECHAR or ultimo == "aprovou"


def montado(forma: str) -> str:
    """O nome de quem escreveu os dois documentos do fim, na compra sem disputa. Ele diz para que forma os dois foram montados."""
    return f"{MONTADO}: {FORMAS[forma][0].lower()}"


def escrito_para(redator: str | None, forma: str) -> bool:
    """O documento do fim serve à forma de agora: o que foi montado para ela, ou, na licitação, o edital e a minuta de verdade. O que não serve fica guardado, e volta se a forma voltar."""
    return redator == montado(forma) if sem_disputa(forma) else not colado_pela_pessoa(redator)


def pula_o_estudo(forma: str) -> bool:
    """A dispensa e a inexigibilidade (Decreto Municipal 832/2023, artigo 4º, § 1º, I), e a emergência (§ 2º, IV). A compra por ata não está nas exceções do decreto, e passa pelo estudo como a licitação."""
    return forma in (DISPENSA, UNICO, EMERGENCIA)


def sem_disputa(forma: str) -> bool:
    """A compra que não tem edital, pregão nem dia da disputa."""
    return forma in FORMAS and forma != LICITACAO


def sugere_outra(vale: Mapping[str, Any]) -> bool:
    """A sugestão do sistema é outra forma. Sem base não há sugestão."""
    return vale.get("tem_base", True) and vale["sugestao"] != vale["forma"]


# Os grupos do Catálogo Federal que são obra ou serviço de engenharia, e os itens que ele pôs neles e não são: pneu, coleta de lixo, móvel, rede de computador e aluguel de máquina
_GRUPO_DE_ENGENHARIA = re.compile(r"^\s*(tipos especiais de servicos de constru|servicos gerais de constru|servicos? de preparacao do local da constru|montagem e instalacao de constru|servicos de engenharia\b)")
_NAO_E_ENGENHARIA, _REFORMA_DE_QUADRA = {4030, 10170, 13200, 13692, 14265}, 30315
# O item sem código vale pelo que a pessoa escreveu. "Reforma de cadeiras" e "obras de arte" não são obra: depois de obra, construção, reforma, ampliação ou demolição tem de vir o que se constrói. Na dúvida
# fica o inciso II, que é o limite menor, e a compra vai para a licitação em vez de passar do limite sem aviso
_COMECO = r"^(?:(?:execucao|contratacao|prestacao|servicos?|empresa|especializad[ao]s?|para|de|da|do|em|na|no)\s+)*"
_CONSTRUIDO = (r"(?:escolas?|creches?|cemeis?|umeis?|hospita(?:l|is)|maternidade|ubs|upas?|unidades? (?:basicas? )?de (?:saude|pronto|ensino|educacao)|unidades? (?:basicas?|escolar(?:es)?)|postos? de saude|"
               r"centros? (?:de (?:saude|educacao|referencia|convivencia|especialidades)|municipa(?:l|is)|cultura(?:l|is)|comunitarios?|esportivos?|administrativos?)|predios?|edificios?|edificac(?:ao|oes)|imove(?:l|is)|"
               r"sede|galpao|galpoes|ginasios?|quadras?|pracas?|parques? (?:municipa(?:l|is)|urbanos?|ecologicos?)|muros?|calcadas?|passeios?|pontes?|viadutos?|passarelas?|ruas?|avenidas?|vias?|estradas?|"
               r"telhados?|coberturas?|fachadas?|banheiros?|vestiarios?|salas? de aula|auditorios?|teatros?|bibliotecas?|mercados?|cemiterios?|terminais?|abrigos? de onibus|casas?|moradias?|contencao|encostas?|"
               r"corregos?|cana(?:l|is) de (?:agua|drenagem)|redes? (?:de (?:agua|esgoto|drenagem)|pluvia(?:l|is))|galerias? (?:de aguas? )?pluvia(?:l|is)|reservatorios?)\b")
_NAO_E_OBRA = re.compile(r"\b(softwares?|sites?|aplicativos?|online|virtua(?:l|is)|digita(?:l|is)|licencas?|mov(?:el|eis)|mobiliario|bonecas?|brinquedos?|maquetes?|pneus?|passarinhos?|passaros?)\b")
_EMPRESA_DE_ENGENHARIA = re.compile(r"^(?:contratacao de )?(?:uma )?(?:empresas?|firmas?) (?:especializadas? )?(?:de|em) engenharia(?: civil| especializada)?\b[ ,]*(?:para |na |no |em )?(?:a |o )?")
_TRABALHO_DE_ENGENHEIRO = re.compile(r"(?:elaboracao de |execucao de |realizacao de )?(?:projetos?|laudos?|vistorias?|pericias?|fiscalizacao de obras?|obras?)\b(?! de arte)")
_ENGENHARIA = re.compile(_COMECO + r"(?:obras? (?:de )?)?(?:engenharia\b(?! clinica| de (?:dados|sistemas?|producao))|(?:pavimentacao|recapeamento|terraplenagem)\b|drenagem (?:pluvial|urbana|superficial|profunda|de (?:agua|aguas|via|vias|rua|ruas))\b|"
                         r"(?:(?:obras?|construcao|reforma|ampliacao|demolicao)(?: (?:gera(?:l|is)|completas?|parcia(?:l|is)|tota(?:l|is)|predia(?:l|is)|eletricas?|hidraulicas?|estrutura(?:l|is)))*(?: e | de | da | do | das | dos | na | no | em |, ))+(?:nov[ao]s? |antig[ao]s? )?"
                         + _CONSTRUIDO + r"|reforma predial\b)")
_ATO_DO_CONSERTO = r"(?:manutencao|reparos?|consertos?|revisao|assistencia tecnica|alinhamento|balanceamento|cambagem|lanternagem|funilaria|pintura|troca de oleo|troca (?:de )?filtro|estofamento|retifica)"
_CONSERTO = re.compile(rf"\b{_ATO_DO_CONSERTO}\b")
_VEICULO = re.compile(r"\b(veiculos?|automove(?:l|is)|automotiv[oa]s?|carros?|caminhao|caminhoes|caminhonetes?|onibus|micro-?onibus|vans?|ambulancias?|viaturas?|motocicletas?|motos?)\b")
_NAO_E_CONSERTO = re.compile(r"\b(softwares?|aplicativos?|rastread\w+|rastreamento|carros? (?:maca|funcional|de (?:limpeza|emergencia|curativos?))|motos?[ -](?:bombas?|serras?|gerador(?:es)?)|transporte|locacao|aluguel|maquina|elevador|gerenciamento|administracao|placa|seguro|polimento|rebocaveis|nao motorizados)\b")
# O item sem código não diz se é serviço ou coisa que se compra. Só vale como conserto o que começa pelo conserto e diz logo o veículo: "peças para manutenção dos veículos" e "tinta para pintura de viaturas"
# são compra de material, e "curso de manutenção de motocicletas" é aula. Na dúvida fica o inciso II, que é o limite menor
_CONSERTO_DE_VEICULO = re.compile(_COMECO + rf"{_ATO_DO_CONSERTO}(?:[ ,/]+(?:{_ATO_DO_CONSERTO}|preventiv[ao]s?|corretiv[ao]s?|preditiv[ao]s?|gera(?:l|is)|mecanic[ao]s?|eletric[ao]s?|automotiv[ao]s?|complet[ao]s?|periodic[ao]s?|"
                                  rf"e|em|n[ao]s?|d[eao]s?|toda|frotas?|motor(?:es)?|cambio|freios?|suspensao|conjunto|servicos?))*[ ,/]+{_VEICULO.pattern}")


def simples(texto: Any) -> str:
    """Sem acento, em minúsculas e sem \"mão de obra\", para as regras de palavra."""
    limpo = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\bmaos? de obras?\b", " ", limpo).strip()


def _item_do_inciso_i(i: Mapping[str, Any]) -> bool:
    if i.get("tipo") == "material":
        return False
    codigo, texto = int(i["codigo"]) if i.get("codigo") else None, simples(i.get("descricao") if i.get("codigo") else i.get("texto"))
    if codigo is None:
        dela = _EMPRESA_DE_ENGENHARIA.sub("", texto)          # quem é de engenharia é a empresa, e vale o que ela vai fazer
        if dela != texto and _TRABALHO_DE_ENGENHEIRO.match(dela):
            return True
        return bool(_CONSERTO_DE_VEICULO.search(texto)) and not _NAO_E_CONSERTO.search(texto) or bool(_ENGENHARIA.search(dela)) and not _NAO_E_OBRA.search(texto)
    if _CONSERTO.search(texto) and _VEICULO.search(texto) and not _NAO_E_CONSERTO.search(texto):
        return True
    return codigo == _REFORMA_DE_QUADRA or codigo not in _NAO_E_ENGENHARIA and bool(_GRUPO_DE_ENGENHARIA.search(simples(i.get("grupo"))))


def do_inciso_i(itens: Sequence[Mapping[str, Any]]) -> bool:
    """O limite da compra é o do inciso I do art. 75: obra, serviço de engenharia e manutenção de veículo automotor. Basta um item fora disso para valer o do inciso II, que é o menor.
    O item com código vale pelo que o Catálogo Federal diz dele (`descricao` e `grupo`), e o sem código, pelo que a pessoa escreveu."""
    return bool(itens) and all(_item_do_inciso_i(i) for i in itens)


def formas_de(compra: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    """As formas que a página mostra. Na obra, a licitação diz de que tipo ela é."""
    return {**FORMAS, LICITACAO: (FORMAS[LICITACAO][0], NA_OBRA)} if obra.e_de_engenharia(compra) else FORMAS


def _vale_o_inciso_i(compra: Mapping[str, Any]) -> bool:
    """A pessoa que escolheu o tipo decide. Sem a escolha dela, vale o que os itens dizem."""
    if obra.escolhido(compra) == obra.COMUM:          # a manutenção de veículo é compra comum, e continua com o limite maior
        return bool(compra.get("inciso_i")) and not compra.get("obra_no_catalogo")
    return bool(compra.get("inciso_i")) or obra.so_de_engenharia(compra)


def limite(compra: Mapping[str, Any], ano: int | None = None) -> tuple[Decimal, str, str]:
    """(o valor, o ato que o fixou, o inciso do art. 75). A dispensa cabe abaixo dele."""
    ano, inciso = ano or datetime.now(FUSO).year, "I" if _vale_o_inciso_i(compra) else "II"
    valor, ato, _ = (regras_do_edital.valor_do_art_75_i if inciso == "I" else regras_do_edital.valor_do_art_75_ii)(ano)
    return Decimal(str(valor)), ato, inciso


def total_firme(precos: Mapping[str, Any] | None) -> Decimal | None:
    """O valor da compra, ou None enquanto algum item está sem preço ou com preço provisório. A soma ignora o item sem preço, e por isso ela sozinha não serve."""
    itens = (precos or {}).get("itens") or []
    if not itens or any(i["total"] is None or i.get("provisorio") or i.get("falta") not in PRECO_PRESTA for i in itens):
        return None
    return Decimal(str((precos or {})["total"]))


def valor_da_compra(compra: Mapping[str, Any]) -> Decimal | None:
    """O valor da planilha da engenharia, na obra que já a recebeu, ou o da pesquisa de preços. A obra que ainda espera a planilha não tem valor, porque pesquisa de preços não serve para ela."""
    if obra.e_de_engenharia(compra) and (da_planilha := obra.valor(compra)) is not None:
        return da_planilha
    return None if obra.espera_a_engenharia(compra) else total_firme(compra.get("precos"))


def _itens_sem_base(compra: Mapping[str, Any]) -> list[tuple[Any, str, int]]:
    if obra.e_de_engenharia(compra) and obra.valor(compra) is not None:
        return []
    precos = {i.get("item_id"): i.get("precos") or 0 for i in (compra.get("precos") or {}).get("itens") or []}
    return [(i["id"], str(i.get("texto") or ""), precos[i["id"]]) for i in compra.get("itens") or [] if not i.get("codigo") and i.get("id") in precos and precos[i["id"]] < PRECOS_QUE_BASTAM]


def sem_base(compra: Mapping[str, Any]) -> list[tuple[str, int]]:
    """[(o item, quantos preços ele tem)] dos itens fora do Catálogo Federal com menos de três preços. O valor deles não define a forma da compra: um preço só já fez um carro elétrico valer como o item
    pedido e a compra virar licitação (Ramon, 02/01/2027: "isso, não decide"). Na obra com a planilha da engenharia o valor não vem destes preços."""
    return [(texto, n) for _, texto, n in _itens_sem_base(compra)]


def sugestao(compra: Mapping[str, Any], ano: int | None = None) -> tuple[str, str] | None:
    """(a forma, por quê), ou None enquanto o valor não está firme ou algum item não tem base. O valor igual ao limite já não cabe na dispensa: a lei diz "valores inferiores"."""
    if (total := valor_da_compra(compra)) is None or sem_base(compra):
        return None
    (teto, _, inciso), reais = limite(compra, ano), regras_do_edital.reais
    de_que = " para obra, serviço de engenharia e manutenção de veículo" if inciso == "I" else ""
    if total < teto:
        return DISPENSA, f"O valor estimado é {reais(float(total))}, abaixo do limite de {reais(float(teto))}{de_que}."
    return LICITACAO, f"O valor estimado é {reais(float(total))}, e a dispensa só vai até menos de {reais(float(teto))}{de_que}."


def espera_o_valor(compra: Mapping[str, Any]) -> bool:
    """A pesquisa de algum item ainda corre, como logo depois de a quantidade mudar: até o total sair, ninguém sabe se a dispensa por valor cabe. O item pesquisado que ficou sem preço não espera mais nada,
    e a obra tem o valor da planilha."""
    if obra.e_de_engenharia(compra) or obra.espera_a_engenharia(compra) or valor_fechado(compra):
        return False
    itens = (compra.get("precos") or {}).get("itens") or []
    return not itens or any(i.get("provisorio") or i.get("falta") == "sem_pesquisa" for i in itens)


def por_que_nao_escolhe(compra: Mapping[str, Any]) -> str:
    """Por que a dispensa por valor aparece apagada na lista das formas: o total passou do limite, ou ainda não saiu."""
    return por_que_nao_cabe(compra) or (ESPERA_O_VALOR if espera_o_valor(compra) else "")


def por_que_nao_aprova(compra: Mapping[str, Any]) -> str:
    """Por que a justificativa da dispensa por valor ainda não pode ser aprovada: sem o total, ninguém sabe se ela cabe no limite (Ramon, 02/01/2027, às 10:44). Vazio nas outras formas."""
    return ESPERA_PARA_APROVAR if gravada(compra) == DISPENSA and espera_o_valor(compra) else ""


def sem_preco(compra: Mapping[str, Any]) -> list[tuple[int, str]]:
    """[(o número, o nome)] dos itens que ainda não têm preço. A soma da pesquisa não conta com eles, e por isso ela não é o valor da compra. Na obra com a planilha da engenharia o valor não vem destes preços."""
    if obra.e_de_engenharia(compra):
        return []
    nomes = {i["id"]: str(i.get("texto") or "") for i in compra.get("itens") or []}
    return [(i["item_id"], nomes.get(i["item_id"], "")) for i in (compra.get("precos") or {}).get("itens") or [] if i["total"] is None]


def dispensa_sem_preco(compra: Mapping[str, Any]) -> list[tuple[int, str]]:
    """Os itens sem preço que seguram o PDF da justificativa e o do mapa na dispensa por valor: com um deles ninguém sabe se a compra cabe no limite. A aprovação não espera, porque o preço só se põe na
    etapa dos preços, que vem depois dela, e o setor de compras não fecha o valor com item sem preço (pesquisa_de_precos.o_que_impede). As outras formas não têm limite de valor."""
    return sem_preco(compra) if gravada(compra) == DISPENSA else []


def dito_sem_preco(faltam: Sequence[tuple[int, str]]) -> str:
    """Falta o preço de “camiseta” e de mais 1 item."""
    nome, resto = faltam[0][1], len(faltam) - 1
    return f"Falta o preço de “{nome[:60]}”" + (f" e de mais {resto} {'item' if resto == 1 else 'itens'}" if resto else "")


def acima_do_limite(compra: Mapping[str, Any], ano: int | None = None, *, com_os_fracos: bool = False) -> tuple[Decimal, Decimal] | None:
    """(o total, o limite) quando a dispensa por valor não cabe. Basta a soma dos itens com preço firme já passar: o que falta só aumenta o total. O item sem base só entra depois que o setor de compras fecha
    os preços, porque até lá um preço só não decide a forma (sem_base). `com_os_fracos` conta com ele antes disso, só para segurar o papel."""
    if obra.e_de_engenharia(compra) or obra.espera_a_engenharia(compra):
        total = valor_da_compra(compra)
    else:
        fracos = set() if com_os_fracos or valor_fechado(compra) else {n for n, _, _ in _itens_sem_base(compra)}
        firmes = [i for i in (compra.get("precos") or {}).get("itens") or [] if i["total"] is not None and not i.get("provisorio") and i.get("falta") in PRECO_PRESTA and i.get("item_id") not in fracos]
        total = sum((Decimal(str(i["total"])) for i in firmes), Decimal(0)) if firmes else None
    if total is None or total < (teto := limite(compra, ano)[0]):
        return None
    return total, teto


def por_que_nao_cabe(compra: Mapping[str, Any], ano: int | None = None) -> str:
    """Por que a dispensa por valor não pode ser escolhida nem seguir (Decisão 418), com o total e o limite. Vazio quando ela cabe."""
    if not (passou := acima_do_limite(compra, ano)):
        return ""
    total, teto = (regras_do_edital.reais(float(v)) for v in passou)
    return f"O valor da compra chega a {total}, e a dispensa por valor só vai até menos de {teto}."


def barrada(compra: Mapping[str, Any], ano: int | None = None) -> bool:
    """A compra está como dispensa por valor com o total acima do limite: nenhum documento dela é montado, enviado nem aprovado. A emergência e as outras formas não têm esse limite."""
    return gravada(compra) == DISPENSA and acima_do_limite(compra, ano) is not None


SEM_VALOR = "O valor da compra ainda não está pronto, e por isso o sistema não sugere a forma."
SEM_PRECO = "O sistema não achou preço para todos os itens, e por isso não sugere a forma."
ESPERA_O_VALOR = "O valor da compra ainda não está pronto. A dispensa por valor só pode ser escolhida quando ele sair."
ESPERA_PARA_APROVAR = "O valor da compra ainda não está pronto. A dispensa por valor só pode ser aprovada quando ele sair."
SEM_PLANILHA = "O valor vem da planilha da engenharia. Se ele ficar abaixo de {teto}, o sistema muda para dispensa sozinho."


def por_que_sem_base(compra: Mapping[str, Any]) -> str:
    """Por que o sistema não sugere a forma, com o nome do item. Vazio quando todo item tem base."""
    if not (fracos := sem_base(compra)):
        return ""
    (texto, n), resto = fracos[0], len(fracos) - 1
    tem = "não tem preço nenhum" if not n else f'tem só {n} {"preço" if n == 1 else "preços"}'
    mais = f" O mesmo acontece com mais {resto} {'item' if resto == 1 else 'itens'}." if resto else ""
    return f"O sistema não sugere a forma, porque o item “{texto}” está fora do Catálogo Federal e {tem}. Para sugerir, ele precisa de pelo menos {PRECOS_QUE_BASTAM}.{mais}"


def por_que_sem_valor(compra: Mapping[str, Any]) -> str:
    """A frase única de quando o sistema não sugere a forma, a que vale naquele momento."""
    if espera_o_valor(compra):
        return ESPERA_O_VALOR
    sem_preco = not obra.espera_a_engenharia(compra) and any(i.get("falta") == "sem_preco" for i in (compra.get("precos") or {}).get("itens") or [])
    return por_que_sem_base(compra) or (SEM_PRECO if sem_preco else SEM_VALOR)


def da_compra(compra: Mapping[str, Any], ano: int | None = None) -> dict[str, Any]:
    """A forma que vale agora. Vale a que a pessoa escolheu. Sem escolha, até o valor fechar, vale a sugestão de agora, e depois a que o sistema gravou no fechamento.
    A compra de antes desta mudança, que já passou dos preços, continua como licitação até alguém dizer outra coisa."""
    dita, dela = compra.get("forma") or {}, sugestao(compra, ano)
    escolha, seguiu, fechou = dita.get("escolha"), dita.get("do_sistema"), valor_fechado(compra)
    forma = escolha["valor"] if escolha else (seguiu or LICITACAO) if fechou or dela is None else dela[0]
    return {"forma": forma, "escolha": escolha, "motivo": dita.get("motivo") or "" if escolha and forma in (*PEDEM_MOTIVO, ATA) else "", "sugestao": dela[0] if dela else LICITACAO,
            "porque": dela[1] if dela else SEM_PLANILHA.format(teto=regras_do_edital.reais(float(limite(compra, ano)[0]))) if obra.e_de_engenharia(compra) else por_que_sem_valor(compra), "tem_base": dela is not None}


def gravada(compra: Mapping[str, Any]) -> str:
    """A forma que está no banco, da pessoa ou do sistema. Vazio quando ninguém a decidiu ainda."""
    dita = compra.get("forma") or {}
    return (dita.get("escolha") or {}).get("valor") or dita.get("do_sistema") or ""


def itens_ditos(itens: Sequence[Mapping[str, Any]]) -> str:
    def quantos(valor: Any) -> str:
        inteiro, _, resto = f"{Decimal(str(valor)).normalize():f}".partition(".")
        return f"{int(inteiro):,}".replace(",", ".") + (f",{resto}" if resto else "")
    def de_que(i: Mapping[str, Any]) -> str:
        unidade = str(i["unidade"] or "unidade")
        return unidade + ("s" if Decimal(str(i["quantidade"])) > 1 and re.fullmatch(r"[^\W\d]{3,}[aeo]", unidade, re.IGNORECASE) else "")
    ditos = [f'{quantos(i["quantidade"])} {de_que(i)} de {i["texto"]}' for i in itens[:3]]
    return "; ".join(ditos) + (f" e mais {len(itens) - 3} itens" if len(itens) > 4 else " e mais 1 item" if len(itens) == 4 else "")


def _motivo_do_pedido(compra: Mapping[str, Any]) -> str:
    return str(((compra.get("pedido") or {}).get("motivo") or {}).get("motivo") or "").strip().rstrip(".")


def o_que_pede(compra: Mapping[str, Any]) -> str:
    motivo, itens = _motivo_do_pedido(compra), itens_ditos(compra.get("itens") or [])
    return (f"Esta compra pede {itens}. " if itens else "") + (f"O motivo do pedido: {motivo}. " if motivo else "")


def _valor(compra: Mapping[str, Any]) -> str:
    precos = compra.get("precos") or {}
    if obra.e_de_engenharia(compra) and (da_planilha := obra.valor(compra)) is not None:
        return f"O valor é {regras_do_edital.reais(float(da_planilha))}, pela planilha da engenharia."
    if (total := total_firme(precos)) is None:
        return "O valor estimado sai da pesquisa de preços desta compra."
    quantos = [i.get("precos") or 0 for i in precos["itens"]]
    return f"O valor estimado é {regras_do_edital.reais(float(total))}, pela pesquisa que comparou {sum(quantos)} {'preço' if sum(quantos) == 1 else 'preços'}."


def razao(compra: Mapping[str, Any], ano: int | None = None, *, com_valor: bool = True) -> str:
    """Por que a compra vai sem licitação, com o que a pessoa escreveu. Vazio na licitação. `com_valor` é falso na justificativa da etapa do estudo, que é aprovada antes de o valor fechar: o que ela
    dissesse do valor ficaria velho no papel. O valor e o limite são aprovados com o termo de referência."""
    vale, valor = da_compra(compra, ano), f" {_valor(compra)}" if com_valor else ""
    forma, motivo = vale["forma"], str(vale["motivo"]).strip().rstrip(".")
    if forma == DISPENSA:
        teto, ato, inciso = limite(compra, ano)
        cabe = (total := valor_da_compra(compra)) is None or total < teto
        do_valor = (f"{_valor(compra)} O limite é {regras_do_edital.reais(float(teto))}{f' ({ato})' if ato else ''}. " + ("" if cabe else "O valor não fica abaixo dele, e a forma foi escolhida pelo servidor. ")
                    if com_valor else "O valor sai da pesquisa de preços e é conferido com o limite da lei na aprovação do termo de referência. ")
        return (f"A compra é por dispensa de licitação em razão do valor (Lei 14.133/2021, artigo 75, {inciso}). {do_valor}"
                + "O sistema não tem a soma do que a unidade já gastou no ano com objetos da mesma natureza, e este texto não a confirma. A autoridade certifica à parte que a compra não foi dividida (Decreto Municipal 875/2023, artigo 3º).")
    if forma == UNICO:
        return f"A compra é por inexigibilidade, porque só um fornecedor pode atender (Lei 14.133/2021, artigo 74). O motivo: {motivo}.{valor}"
    if forma == EMERGENCIA:
        return f"A compra é por dispensa em razão de emergência (Lei 14.133/2021, artigo 75, VIII). A emergência: {motivo}.{valor}"
    if forma == ATA:
        return f"A compra usa uma ata de registro de preços (Decreto Municipal 846/2023). A ata: {motivo or '[FALTA: o número da ata e o órgão dela]'}.{valor}"
    return ""


SEM_ESTUDO = {
    DISPENSA: "O estudo é facultativo na dispensa, com justificativa aprovada pela autoridade competente (Decreto Municipal 832/2023, artigo 4º, § 1º, I).",
    UNICO: "O estudo é facultativo na inexigibilidade, com justificativa aprovada pela autoridade competente (Decreto Municipal 832/2023, artigo 4º, § 1º, I).",
    EMERGENCIA: "O estudo é dispensável na emergência (Decreto Municipal 832/2023, artigo 4º, § 2º, IV)."}


def vista(compra: Mapping[str, Any]) -> str:
    """O que a pessoa tinha na tela quando aprovou o termo: se a forma ou o motivo mudou depois, a aprovação não vale para o texto novo."""
    dita = compra.get("forma") or {}
    escolha = dita.get("escolha") or {}
    return f'{gravada(compra)}:{escolha.get("id") or 0}'


def colado_pela_pessoa(redator: str | None) -> bool:
    """O documento do fim que o sistema só abre, com o texto do modelo da prefeitura colado pela pessoa. O agente redator não o escreve: ele poria um edital de pregão no lugar."""
    return (redator or "").startswith(MONTADO)


def do_fim(forma: str, minuta: bool) -> str:
    """O texto dos dois documentos do fim, na compra sem disputa: o sistema ainda não os escreve, e a pessoa cola o do modelo da prefeitura."""
    aviso, contrato = O_QUE_FECHA[forma]
    return (f"O sistema preparou o termo de referência, a pesquisa de preços e a requisição desta compra. Ele ainda não escreve {aviso} nem {contrato}, que continuam no modelo da prefeitura.\n\n"
            f"[FALTA: {contrato if minuta else aviso}, no modelo da prefeitura]")


def motivo_limpo(texto: Any) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


