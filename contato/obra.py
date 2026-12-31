"""A compra de obra e de serviço de engenharia: o tipo, os papéis que a engenharia traz, o recado para ela e a folha com o que chegou e o que falta (31/12/2026).

Para que serve: o projeto e a planilha de preços de uma obra só podem vir de engenheiro ou arquiteto. O sistema reconhece a obra, prepara o recado que pede esses papéis e mostra o que falta chegar. A
reforma e a manutenção que precisam de planilha de engenheiro seguem o mesmo caminho.
Entrada: a compra como contato/compra_em_andamento.py a lê. Em compra["obra"] vem o que está em campo_da_compra, e em compra["obra_no_catalogo"], se os itens dela são de obra.
Processamento: `reconhece` olha o item, `tipo` junta a escolha da pessoa e a sugestão, e `limpar` confere o que ela escreveu quando os papéis chegaram.
Saída: o tipo, o texto do recado, as partes da folha em PDF e a frase da vez.
O sistema não escreve nada de engenharia, nem o estudo ou o termo de uma obra (`o_sistema_escreve`), e não confere o conteúdo dos papéis. A folha diz isso.
Este arquivo não abre banco nem monta tela, porque os dois lados o usam. Quem grava é contato/compra_em_andamento.py, e a tela é contato/tela_da_obra.py. Como se prova: tests/test_obra.py."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

from contato import regras_do_edital

OBRA, ENGENHARIA, COMUM = "obra", "servico_de_engenharia", "compra_comum"
# tipo: (o nome, como ele entra numa frase, o que o botão de mudar diz)
TIPOS: dict[str, tuple[str, str, str]] = {
    OBRA: ("Obra", "esta obra", "É obra"), ENGENHARIA: ("Serviço de engenharia", "este serviço de engenharia", "É serviço de engenharia"), COMUM: ("Compra comum", "esta compra", "É compra comum")}
ETAPA, TIPO, VALOR, DATA_BASE, PRAZO, CHEGARAM = "pedido", "tipo_da_compra", "valor_da_planilha", "data_base_da_planilha", "prazo_da_obra", "papeis_que_chegaram"      # onde e com que nome moram em campo_da_compra
CAMPOS = (TIPO, VALOR, DATA_BASE, PRAZO, CHEGARAM)
SEI = "processo_no_sei"          # mora na mesma etapa, e a página da compra comum também o grava
FOLHA = "folha_da_obra"          # o nome da folha no endereço de baixar, junto dos documentos (contato/documento_em_pdf.py)
# papel: (o nome, o que vem nele, a norma). A planilha completa é a do Decreto 902/2023, e as outras linhas são da Lei 14.133/2021
PAPEIS: dict[str, tuple[str, str, str]] = {
    "projeto": ("Projeto básico completo", "Memorial descritivo e projetos ou croquis.", "Lei 14.133/2021, artigo 6º, XXV"),
    "executivo": ("Projeto executivo", "Ou a demonstração de que dá para seguir sem ele, sem prejuízo para a qualidade.", "Lei 14.133/2021, artigos 46, § 1º, e 18, § 3º"),
    "planilha": ("Planilha orçamentária completa", "Folha de fechamento, planilha, cronograma, composição do BDI, memória de cálculo, relatório fotográfico, termo de responsabilidade e declaração de direito autoral. "
                 "Quando couber, folha resumo, composições e cotações.", "Decreto Municipal 902/2023, artigo 11, § 1º"),
    "art": ("ART ou RRT quitada", "O registro do responsável técnico pelo projeto e pela planilha.", "Decreto Municipal 902/2023, artigo 11, § 1º, VIII"),
    "licenca": ("Licença ambiental prévia", "Só quando couber. Se não couber, a engenharia diz isso por escrito.", "Lei 14.133/2021, artigo 115, § 4º")}
SO_A_ENGENHARIA = "na obra, o projeto e a planilha vêm da engenharia, e o sistema não escreve este documento"
SEM_CONFERENCIA = "Informado pela secretaria, sem conferência do conteúdo."
DO_REDATOR = ("estudo_tecnico", "termo_de_referencia", "edital", "minuta_do_contrato")          # o que o agente redator escreve nas outras compras, e não escreve em obra

# ---------------------------------------------------------------------------------------------------------
# Que tipo de compra é.

_DE_OBRA = r"(?:construcao|construir|reforma|reformar|ampliacao|ampliar|pavimentacao|pavimentar|recapeamento|recapear|asfaltamento|asfaltar|drenagem|terraplenagem|demolicao|edificacao|urbanizacao)"
_DE_MANUTENCAO = r"(?:manutencao|conserto|consertar|reparos?|reparar|pintura|pintar|adequacao|adaptacao|recuperacao|impermeabilizacao|impermeabilizar|revitalizacao)"
_COMECO = r"^(?:(?:obras?|servicos?|execucao|contratacao|realizacao|empresa|para|especializada|pequen[ao]|grande|nova|em|de|da|do|a|e)\s+)*"
_JEITO = r"(?:\s+(?:pequen[ao]|geral|complet[ao]|parcial|total|preventiva|corretiva|interna|externa|e|pintura|reforma|ampliacao|manutencao))*"
_LUGAR = (r"(?:\s+(?:predial|prediais|civil)\b|\s+(?:de|da|do|das|dos|em|na|no|nas|nos|a|o)\s+(?:(?:um|uma|nova|novo|a|o)\s+)?(?:predios?|edificios?|escolas?|creches?|cmeis?|telhados?|coberturas?|quadras?|muros?|"
          r"calcadas?|passeios?|ruas?|avenidas?|vias?|pracas?|parques?|pontes?|viadutos?|galpao|galpoes|banheiros?|fachadas?|pisos?|salas?|cozinhas?|auditorios?|ginasios?|campos?|unidades?|ubs|upas?|postos?|hospital|"
          r"hospitais|sede|imove(?:l|is)|pistas?|estacionamentos?|centros?|cras|creas|cemiterios?|mercados?|teatros?|bibliotecas?)\b)")
_SEM_LUGAR = re.compile(_COMECO + r"(?:pavimentacao|pavimentar|recapeamento|recapear|asfaltamento|asfaltar|drenagem|terraplenagem|obras? civi[sl]|engenharia(?! de (?:software|requisitos|dados|trafego)))\b")
_COM_LUGAR = re.compile(_COMECO + rf"(?:{_DE_OBRA}|{_DE_MANUTENCAO}){_JEITO}{_LUGAR}")
_OBRA_DE_LUGAR = re.compile(rf"^(?:execucao d[ae]s? )?obras?{_JEITO}{_LUGAR}")
# a pessoa já diz que há planilha de engenheiro. A planilha eletrônica e a do computador não contam
_COM_PLANILHA = re.compile(r"\bplanilha (?:orcamentaria|de engenh\w+|d[ao] engenh\w+|de custos? d[ae] obra|sinapi|sicro|sudecap)\b")
_E_OBRA, _E_MANUTENCAO = re.compile(rf"\b{_DE_OBRA}\b"), re.compile(rf"\b(?:{_DE_MANUTENCAO}|laudo|engenharia|projetos?|consultoria|supervisao|fiscalizacao|vistoria|sondagem|topografia)\b")


def _simples(texto: Any) -> str:
    """Sem acento, sem maiúscula e com um espaço só. "Mão de obra" sai do texto, porque não é obra."""
    limpo = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"\bmaos? de obras?\b", " ", re.sub(r"[^a-z0-9 ]+", " ", limpo)).split())


def reconhece(itens: Iterable[Mapping[str, Any]], de_obra: Collection[int]) -> bool:
    """Se algum item é obra ou serviço de engenharia. O item que tem código vale pelo grupo dele no Catálogo Federal, e `de_obra` traz os códigos desses grupos. O que não tem código vale pelo começo da
    frase: "tinta para a reforma da escola" é tinta, e "reforma da escola" é obra. O serviço que fala da planilha de engenheiro é de engenharia com qualquer código."""
    for i in itens:
        if i.get("tipo") == "material":
            continue
        texto = _simples(i.get("texto"))
        if _COM_PLANILHA.search(texto) or i.get("codigo") is not None and int(i["codigo"]) in de_obra:
            return True
        if i.get("codigo") is None and any(r.search(texto) for r in (_SEM_LUGAR, _COM_LUGAR, _OBRA_DE_LUGAR)):
            return True
    return False


def sugestao(compra: Mapping[str, Any]) -> str:
    """Na dúvida entre obra e serviço de engenharia, vale obra, que é a regra mais exigente. A manutenção e o conserto que mantêm o prédio como ele é são serviço de engenharia (Lei 14.133, art. 6º, XXI)."""
    if not compra.get("obra_no_catalogo"):
        return COMUM
    texto = _simples(" ".join([str(i.get("texto") or "") for i in compra.get("de_servico") or []] or [str(compra["processo"].get("titulo") or "")]))
    return ENGENHARIA if _E_MANUTENCAO.search(texto) and not _E_OBRA.search(re.sub(r"\bprojetos? .*", "", texto)) else OBRA


def _dita(compra: Mapping[str, Any]) -> Mapping[str, Any]:
    return compra.get("obra") or {}


def escolhido(compra: Mapping[str, Any]) -> str:
    """O tipo que uma pessoa escolheu, ou vazio."""
    return str((_dita(compra).get("escolha") or {}).get("valor") or "")


def so_de_engenharia(compra: Mapping[str, Any]) -> bool:
    """A compra inteira é de engenharia: a pessoa disse, ou nenhum item dela é de outra coisa. A compra que mistura obra com cadeira fica com o limite menor até alguém dizer o tipo."""
    return escolhido(compra) in (OBRA, ENGENHARIA) or bool(compra.get("so_obra")) and not any(i.get("tipo") == "material" for i in compra.get("itens") or [])


def tipo(compra: Mapping[str, Any]) -> str:
    """O tipo que vale agora: o que a pessoa escolheu ou, sem escolha, a sugestão."""
    return escolhido(compra) or sugestao(compra)


def e_de_engenharia(compra: Mapping[str, Any]) -> bool:
    return tipo(compra) != COMUM


def o_sistema_escreve(compra: Mapping[str, Any], documento: str) -> bool:
    """O agente redator não escreve em obra. A requisição sai por regra, e continua saindo."""
    return documento not in DO_REDATOR or not e_de_engenharia(compra)


def espera_a_engenharia(compra: Mapping[str, Any]) -> bool:
    """A compra de engenharia que não tem estudo enviado. A que começou antes desta mudança, com o estudo já enviado, segue o caminho em que estava."""
    return e_de_engenharia(compra) and not any(a["etapa"] == "estudo-tecnico" and a["acao"] == "enviou" for a in compra.get("andamentos") or [])


# ---------------------------------------------------------------------------------------------------------
# O que a secretaria informa quando os papéis chegam.

def chegaram(compra: Mapping[str, Any]) -> list[str]:
    ditos = str(_dita(compra).get("chegaram") or "").split(",")
    return [p for p in PAPEIS if p in ditos]


def faltam(compra: Mapping[str, Any]) -> list[str]:
    tem = chegaram(compra)
    return [p for p in PAPEIS if p not in tem]


def valor(compra: Mapping[str, Any]) -> Decimal | None:
    """O valor da planilha da engenharia, que na obra fica no lugar da pesquisa de preços."""
    dito = _dita(compra).get("valor")
    return Decimal(str(dito)) if dito else None


def total(compra: Mapping[str, Any]) -> Any:
    """O valor que vai nos papéis da compra: o da planilha, na obra que já a recebeu, e o da pesquisa de preços nas outras. Um papel não diz um valor diferente do outro."""
    da_planilha = valor(compra) if e_de_engenharia(compra) else None
    return (compra.get("precos") or {}).get("total") if da_planilha is None else da_planilha


def limite_da_dispensa(ano: int) -> tuple[float, str]:
    """(o valor, o ato). O da obra e do serviço de engenharia é o do inciso I do artigo 75, e o das outras compras é o do inciso II."""
    return regras_do_edital.valor_do_art_75_i(ano)[:2]


_MESES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
ESCREVA = {VALOR: "Escreva o valor total da planilha em reais. Exemplo: 195.500,00", DATA_BASE: "Escreva o mês e o ano da data-base. Exemplo: 10/2026", PRAZO: "Escreva o prazo em dias ou em meses. Exemplo: 180 dias"}


def _mes(texto: str) -> str | None:
    limpo = " ".join(re.sub(r"[/.-]", " ", unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()).split())
    if m := re.fullmatch(rf"({'|'.join(_MESES)})(?: de)? (20\d\d)", limpo):
        return f"{_MESES.index(m[1]) + 1:02d}/{m[2]}"
    m = re.fullmatch(r"(?:\d{1,2} )?(\d{1,2}) (20\d\d)", limpo)
    return f"{int(m[1]):02d}/{m[2]}" if m and 1 <= int(m[1]) <= 12 else None


def _tempo(texto: str) -> str | None:
    m = re.fullmatch(r"0*([1-9]\d{0,3})\s*(dias?|mes|meses|mês)( corridos| úteis| uteis)?", " ".join(texto.lower().split()))
    if not m:
        return None
    nome = "dia" if m[2].startswith("dia") else "mês" if m[1] == "1" else "mese"
    return f"{m[1]} {nome}{'' if m[1] == '1' else 's'}{(m[3] or '').replace('uteis', 'úteis')}"


def _dinheiro(texto: str) -> str | None:
    """O número já vem lido da tela, com ponto nos centavos."""
    try:
        v = Decimal(texto)
    except InvalidOperation:
        return None
    return f"{v:.2f}" if v.is_finite() and 0 < v < Decimal(10) ** 12 else None


def limpar(campos: Mapping[str, Any]) -> tuple[dict[str, str | None], str]:
    """(o que gravar, a frase do que está errado). Campo vazio apaga, e nenhum é obrigatório: os papéis chegam aos poucos."""
    limpos: dict[str, str | None] = {}
    for campo, le in ((VALOR, _dinheiro), (DATA_BASE, _mes), (PRAZO, _tempo)):
        if campo in campos:
            escrito = str(campos[campo] or "").strip()
            limpos[campo] = le(escrito[:80]) if escrito else None
            if escrito and limpos[campo] is None:
                return {}, ESCREVA[campo]
    if CHEGARAM in campos:
        ditos = campos[CHEGARAM] or []
        limpos[CHEGARAM] = ",".join(p for p in PAPEIS if p in ditos) or None
    return limpos, ""


def juntar(escrito: Mapping[str, str | None], visto: Mapping[str, str | None], gravado: Mapping[str, str | None]) -> tuple[dict[str, str | None], list[str]]:
    """Duas pessoas na mesma obra. `visto` é o que a página mostrava a quem salva, e `gravado` é o de agora. O que ela não mudou fica como a outra deixou, e o que ela mudou entra. Volta também os campos que
    as duas mudaram, cada uma com um valor: nesses o sistema não escolhe. O papel é só chegou ou não chegou, e nele as duas nunca discordam."""
    junto: dict[str, str | None] = {}
    batem = []
    for campo, dela in escrito.items():
        antes, agora = visto.get(campo), gravado.get(campo)
        if campo == CHEGARAM:
            ela, na_tela, tem = (set((v or "").split(",")) for v in (dela, antes, agora))
            fica = tem - (na_tela - ela) | (ela - na_tela)
            junto[campo] = ",".join(p for p in PAPEIS if p in fica) or None
            continue
        junto[campo] = agora if dela == antes else dela
        if agora != antes and dela not in (antes, agora):
            batem.append(campo)
    return junto, batem


# ---------------------------------------------------------------------------------------------------------
# As frases, o recado e a folha.

def quantos_faltam(compra: Mapping[str, Any]) -> str:
    n = len(faltam(compra))
    return "" if not n else "Falta 1 papel da engenharia." if n == 1 else f"Faltam {n} papéis da engenharia."


def frase_da_vez(compra: Mapping[str, Any]) -> str:
    """O que a lista das compras e o alto da página dizem que falta."""
    if not chegaram(compra):
        return "Falta a engenharia mandar o projeto e a planilha."
    return quantos_faltam(compra) or "Os papéis da engenharia chegaram."


def _endereco(compra: Mapping[str, Any]) -> str:
    entrega = (compra.get("pedido") or {}).get("entrega") or {}
    return str(entrega.get("endereco") or "").strip() if entrega.get("confirmado") else ""


def entrega(compra: Mapping[str, Any]) -> dict[str, Any] | None:
    """O que os papéis dizem do lugar e do prazo. Na obra o prazo é o da planilha da engenharia, e não os dias de entrega que o Complete o pedido sugere. Na compra comum nada muda."""
    dela, prazo = (compra.get("pedido") or {}).get("entrega"), _dita(compra).get("prazo")
    if not dela or not e_de_engenharia(compra):
        return dela
    return {**dela, "servico": True, "texto": f"O serviço será feito neste endereço: {dela.get('endereco') or '[FALTA: o endereço do serviço]'}. "
            + (f"O prazo é de {prazo}, pela planilha da engenharia." if prazo else "O prazo vem da planilha da engenharia.")}


def _motivo(compra: Mapping[str, Any]) -> str:
    return str(((compra.get("pedido") or {}).get("motivo") or {}).get("motivo") or "").strip()


def _quantidade(valor_: Any) -> str:
    inteiro, _, resto = f"{Decimal(str(valor_)).normalize():f}".partition(".")
    return f"{int(inteiro):,}".replace(",", ".") + (f",{resto}" if resto else "")


def _itens(compra: Mapping[str, Any]) -> list[str]:
    return [f'{i["texto"]} ({_quantidade(i["quantidade"])} {i["unidade"] or "unidade"})' for i in compra.get("itens") or []]


def recado(compra: Mapping[str, Any], *, secretaria: str, quem: str) -> str:
    """O recado que pede o projeto e a planilha, pronto para copiar. Sai por regra, do que já está no pedido."""
    do_pedido, qual = compra["processo"], tipo(compra)
    alto = "O que ainda falta receber" if chegaram(compra) else "O que precisamos receber"          # o segundo recado pede só o que falta
    pecas = "\n".join(f"{n}. {PAPEIS[p][0]}. {PAPEIS[p][1]}" for n, p in enumerate(faltam(compra) or PAPEIS, 1))
    itens = "\n".join(f"- {i}" for i in _itens(compra))
    motivo = _motivo(compra)
    return (f'Assunto: Projeto e planilha de {do_pedido["titulo"]}\n\nPrezados,\n\nA {secretaria} vai contratar {TIPOS[qual if qual != COMUM else OBRA][1]} e pede à engenharia o projeto e a planilha.\n\n'
            f"O que foi pedido:\n{itens}\n\nOnde: {_endereco(compra) or '(escreva o endereço)'}\n" + (f"Por que: {motivo}\n" if motivo else "") +
            f'Número do pedido: {do_pedido["referencia"]}\n\n{alto}:\n{pecas}\n\n'
            "Junto com os papéis, escreva o valor total da planilha, o mês da data-base, o prazo da obra e o número do processo no SEI em que eles estão.\n\n"
            f"Atenciosamente,\n{quem}\n{secretaria}\n")


def no_sei(compra: Mapping[str, Any]) -> str:
    return str((compra.get("campos") or {}).get("pedido", {}).get("processo_no_sei") or "")


def folha(compra: Mapping[str, Any]) -> list[dict[str, Any]]:
    """As partes da folha em PDF: o que se pediu, o que chegou e o que falta, o valor e onde os papéis estão."""
    tem, dita = chegaram(compra), _dita(compra)
    total, motivo = valor(compra), _motivo(compra)
    linhas = [[nome, f"{vem}\n{norma}", "Falta" if papel not in tem else "Chegou, ou não cabe" if papel == "licenca" else "Chegou"] for papel, (nome, vem, norma) in PAPEIS.items()]
    resumo = "Todos os papéis chegaram." if len(tem) == len(PAPEIS) else "Nenhum papel chegou ainda." if not tem else f"{'Chegou' if len(tem) == 1 else 'Chegaram'} {len(tem)} de {len(PAPEIS)}."
    ditos = [("Valor total da planilha", regras_do_edital.reais(float(total)) if total else "[FALTA: o valor da planilha]"), ("Data-base", dita.get("data_base") or "[FALTA: a data-base]"),
             ("Prazo da obra", dita.get("prazo") or "[FALTA: o prazo da obra]")]
    sei = no_sei(compra)
    ditos.append(("Os papéis estão no processo do SEI", sei or "[FALTA: o número do processo no SEI]"))
    partes = [("O que foi pedido", "\n".join([f"Tipo: {TIPOS[tipo(compra)][0]}", *_itens(compra), f"Endereço: {_endereco(compra) or '[FALTA: o endereço]'}", *([f"Motivo: {motivo}"] if motivo else [])]), []),
              ("O que chegou e o que falta", f"{resumo} {SEM_CONFERENCIA}", [{"titulo": "Papéis da engenharia", "cabeca": ["Papel", "O que vem nele", "Situação"], "linhas": linhas}]),
              ("Valor, prazo e onde os papéis estão", "\n".join(f"{nome}: {dito}" for nome, dito in ditos), [])]
    return [{"ordem": n, "titulo": titulo, "texto": texto, "quadros": quadros} for n, (titulo, texto, quadros) in enumerate(partes, 1)]
