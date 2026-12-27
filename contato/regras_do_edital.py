"""As contas do edital que saem de regra, sem modelo: a data da disputa, a participação da micro e pequena empresa em cada item e o índice que corrige o preço.

Para que serve: a pessoa não escolhe nem calcula nada disso. Entrada: a natureza da compra, o dia da publicação, o valor de cada item e a secretaria.
Regras: Decreto Municipal 973/2023, art. 18 (prazo em dias úteis, contado do primeiro dia útil depois da divulgação no PNCP) e art. 17 (esclarecimento e impugnação até 3 dias
úteis antes), com os dias sem expediente de contato/feriados_de_contagem.py. Lei Complementar 123/2006, art. 48, com a redação da Lei Complementar 238/2026, e Lei Complementar municipal 192/2015, art. 18. Decreto Municipal 299/2006 com a
redação do Decreto 1.936/2020 (IPCA). Saída: datas, linhas de texto e tabela prontas para o edital. Como se prova: tests/test_regras_do_edital.py.
"""
from __future__ import annotations

import html
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from contato import feriados_de_contagem
from contato.redator_conferencia import simples

BENS, SERVICO, SERVICO_ESPECIAL, OBRA = "material", "servico", "servico_especial", "obra"
PRAZOS = {BENS: 8, SERVICO: 10, OBRA: 10, SERVICO_ESPECIAL: 25, "obra_especial": 25, "integrada": 60, "semi_integrada": 35}
ABERTURA, FIM_DO_ACOLHIMENTO, INICIO_DO_ACOLHIMENTO = "09h30min", "09h29min", "09h00min"
LIMITE_ATE_2026 = 80_000.0
# O art. 48, I, da LC 123/2006 passou a usar, de 01/01/2027 em diante, o valor do art. 75, I, da Lei 14.133/2021, que um decreto federal atualiza todo fim de ano.
# Conferido no site do Planalto em 27/12/2026: art. 8º (a nova letra do art. 48, I) e art. 10, II (vale de 01/01/2027 em diante) da Lei Complementar 238/2026.
DO_ART_75_I = {2026: (130_984.20, "Decreto nº 12.807/2025")}          # o ato de 2027 sai entre 29 e 31/12/2026: a linha dele entra aqui, com o valor e o número do ato
CORRECAO = {2027: 0.0508}          # o IPCA-15 de 2026 (IBGE, 23/12/2026), o índice do art. 182. Vale só enquanto o ato do ano não está na linha de cima
COTA = 0.25
TETO_DO_INTERVALO = 500.0          # o maior degrau dos 245 editais publicados de Contagem que dizem o valor (medido em 27/12/2026). Degrau alto encerra a disputa cedo
IPCA = "Índice Nacional de Preços ao Consumidor Amplo (IPCA)"


def e_dia_util(d: date, na_duvida: bool = False) -> bool:
    """`na_duvida` é a resposta para o dia que só o decreto do ano decide (contato/feriados_de_contagem.py)."""
    certos, duvida = feriados_de_contagem.sem_expediente(d.year)
    return d.weekday() < 5 and d not in certos and (na_duvida or d not in duvida)


def somar_dias_uteis(d: date, n: int) -> date:
    """O n-ésimo dia útil depois de `d`, ou antes, quando n é negativo. O próprio `d` não conta.
    O dia em dúvida não conta para a frente, e o prazo das propostas nunca fica curto. Para trás ele conta, e ninguém perde um dia para impugnar."""
    passo = timedelta(days=1 if n > 0 else -1)
    faltam = abs(n)
    while faltam:
        d += passo
        faltam -= e_dia_util(d, na_duvida=n < 0)
    return d


@dataclass(frozen=True)
class Calendario:
    publicacao: date
    inicio_do_acolhimento: date
    disputa: date
    limite_da_impugnacao: date
    dias_uteis: int
    refeito: bool = False


def calendario(liberada_em: date, natureza: str | None, *, refeito: bool = False, dias: int | None = None) -> Calendario:
    """O edital sai no PNCP no primeiro dia útil depois de `liberada_em`, e a disputa é no dia útil seguinte ao fim do prazo inteiro."""
    publicacao = somar_dias_uteis(liberada_em, 1)
    dias = dias or PRAZOS[natureza]
    disputa = somar_dias_uteis(publicacao, dias + 1)
    return Calendario(publicacao, somar_dias_uteis(publicacao, 1), disputa, somar_dias_uteis(disputa, -3), dias, refeito)


def por_extenso(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def preco(v: float) -> str:
    """O preço de uma unidade. O de menos de um real mostra quatro casas, porque são elas que fecham com o total (contato/pesquisa_de_precos.py)."""
    return reais(v) if v >= 1 else "R$ " + f"{v:.4f}".replace(".", ",")


def linhas_do_calendario(c: Calendario) -> list[list[str]]:
    d = por_extenso
    return [["Divulgação no Portal Nacional de Contratações Públicas", d(c.publicacao) if c.refeito else f"{d(c.publicacao)}, prevista. A data é refeita quando a última autorização sai"],
            ["Acolhimento das propostas", f"De {d(c.inicio_do_acolhimento)}, às {INICIO_DO_ACOLHIMENTO}, a {d(c.disputa)}, às {FIM_DO_ACOLHIMENTO}"],
            ["Abertura das propostas e sessão de lances", f"{d(c.disputa)}, às {ABERTURA}"], ["Esclarecimentos e impugnações", f"Até {d(c.limite_da_impugnacao)}"],
            ["Prazo contado", f"{c.dias_uteis} dias úteis, do primeiro dia útil depois da divulgação (art. 18 do Decreto Municipal nº 973/2023)"]]


def refazer_a_data(capa: Mapping[str, Any], liberada_em: date) -> dict[str, Any] | None:
    """A capa com as datas contadas do dia em que a última autorização saiu. O prazo em dias úteis é o que a capa já diz, e o que a pessoa preencheu fica. None quando a capa não tem o prazo."""
    linhas = [linha for q in capa.get("quadros") or [] for linha in q["linhas"]]
    dias = next((int(m.group(1)) for linha in linhas if linha[0] == "Prazo contado" and (m := re.match(r"(\d+) dias úteis", str(linha[1])))), None)
    if dias is None:
        return None
    c = calendario(liberada_em, None, refeito=True, dias=dias)
    novas = {linha[0]: linha for linha in linhas_do_calendario(c)}
    quadros = [{**q, "linhas": [novas.get(linha[0], linha) for linha in q["linhas"]]} for q in capa.get("quadros") or []]
    texto = re.sub(r"(torna pública a abertura, no dia )\d\d/\d\d/\d{4}", rf"\g<1>{por_extenso(c.disputa)}", capa.get("texto") or "")
    antes = next((date(int(m[3]), int(m[2]), int(m[1])) for linha in linhas if linha[0].startswith("Divulgação no Portal") and (m := re.match(r"(\d\d)/(\d\d)/(\d{4})", str(linha[1])))), c.publicacao)
    avisos = list(capa.get("avisos") or [])
    if limite_da_micro_empresa(antes)[0] != limite_da_micro_empresa(c.publicacao)[0]:      # o edital escrito num ano e publicado no outro
        avisos.append({"trecho": "Itens e participação", "porque": f"A publicação passou para {c.publicacao.year}, e o limite do item só para micro e pequena empresa mudou para "
                                                                     f"{reais(limite_da_micro_empresa(c.publicacao)[0])}. Escreva de novo a capa e as condições de participação."})
    return {**capa, "texto": texto, "quadros": quadros, "avisos": avisos}


_UNIDADES = ["", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZENAS = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CENTENAS = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos", "novecentos"]


def _ate_mil(n: int) -> str:
    if n == 100:
        return "cem"
    partes = [_CENTENAS[n // 100]] if n >= 100 else []
    n %= 100
    partes += [_UNIDADES[n]] if 0 < n < 20 else [x for x in (_DEZENAS[n // 10], _UNIDADES[n % 10]) if x]
    return " e ".join(partes)


def inteiro_por_extenso(n: int) -> str:
    if n == 0:
        return "zero"
    grupos = []
    for tamanho, um, varios in ((10**9, "bilhão", "bilhões"), (10**6, "milhão", "milhões"), (1000, "mil", "mil"), (1, "", "")):
        q, n = divmod(n, tamanho)
        if q:
            grupos.append((q, "mil" if tamanho == 1000 and q == 1 else f"{_ate_mil(q)} {um if q == 1 else varios}".strip()))
    texto = grupos[0][1]
    for k, (q, g) in enumerate(grupos[1:], 1):
        texto += (" e " if k == len(grupos) - 1 and (q < 100 or q % 100 == 0) else ", ") + g
    return texto


def reais_por_extenso(v: float) -> str:
    centavos = round(v * 100)
    inteiro, resto = divmod(centavos, 100)
    partes = []
    if inteiro:
        partes.append(inteiro_por_extenso(inteiro) + (" de" if inteiro % 10**6 == 0 else "") + (" real" if inteiro == 1 else " reais"))
    if resto:
        partes.append(inteiro_por_extenso(resto) + (" centavo" if resto == 1 else " centavos"))
    return f"{reais(v)} ({' e '.join(partes) or 'zero real'})"


LETRA_DA_MULTA = "O art. 8º do Decreto Municipal nº 1.998/2026 diz: “O atraso injustificado na entrega de material ou execução de serviços sujeitará o contratado à multa de mora de 0,5% (cinco décimos por cento) por dia de atraso, recaindo o cálculo sobre o valor da parcela inadimplida, até o limite de 30% (trinta por cento) do contrato ou do instrumento equivalente.” O art. 7º, § 1º, que deixa a multa entre 0,5% e 30% do contrato, é a regra geral, e o do atraso é o art. 8º."
POR_DIA = re.compile(r"(\d{1,2}(?:,\d+)?) ?%(?: \([^)]*\))?[^.;]{0,30}(?:por|ao|a cada) dia")
_ARTIGO = {"registro": "o", "fornecimento": "o", "credenciamento": "o", "servico": "o", "servicos": "os", "aquisicao": "a", "contratacao": "a", "prestacao": "a", "execucao": "a", "locacao": "a", "compra": "a", "concessao": "a"}


def com_artigo(objeto: str) -> str:
    """"aquisição de ração" -> "a aquisição de ração". O objeto que já traz o artigo, ou que começa por outra palavra, fica como está."""
    artigo = _ARTIGO.get(simples(objeto.partition(" ")[0]))
    return f"{artigo} {objeto}" if artigo else objeto


def sem_o_registro(objeto: str) -> str:
    """O objeto da ata, que já diz "o registro de preços para"."""
    return re.sub(r"(?i)^(?:o )?registro\s+de\s+pre[cç]os?\s+para\s+(?:a )?", "", objeto)


def quantos(numero: str, unidade: str) -> str:
    """"2.400" e "quilograma" -> "2.400 quilogramas". A sigla (kg, un) e a unidade que já está no plural ficam como estão."""
    nome, _, resto = unidade.strip().partition(" ")
    chao = simples(nome)
    if numero in ("0", "1") or len(nome) < 3 or nome.isupper() or re.search(r"[²³\d./]", nome) or chao.endswith("s") and chao != "mes":
        return f"{numero} {unidade}".strip()
    nome = nome[:-2] + "ões" if nome.endswith("ão") else nome[:-1] + "ns" if chao.endswith("m") else nome[:-1] + "is" if chao.endswith("al") else "meses" if chao == "mes" else nome + ("es" if chao[-1] in "rz" else "s")
    return f"{numero} {nome}{' ' + resto if resto else ''}"


def aviso_do_limite(publicacao: date) -> dict[str, str] | None:
    """O que a tela diz enquanto o ato do ano não saiu: o número que o sistema usa ainda é uma projeção."""
    valor, _, saiu = limite_da_micro_empresa(publicacao)
    return None if saiu else {"trecho": f"O limite da compra só para micro e pequena empresa em {publicacao.year} ainda é uma projeção: {reais(valor)}.",
                              "porque": f"O valor oficial sai por ato federal até 31/12/{publicacao.year - 1} (Lei nº 14.133/2021, art. 182). O sistema troca o número quando o ato sair, e a capa precisa ser escrita de novo antes de publicar."}


PAGINA_DA_LEI = "https://www2.camara.leg.br/legin/fed/lei/2021/lei-14133-1-abril-2021-791222-normaatualizada-pl.html"
PAGINA_DO_DECRETO = "https://www.planalto.gov.br/ccivil_03/_ato{de}-{ate}/{ano}/decreto/d{numero}.htm"
_NOTA_DO_75 = re.compile(r"Art\. 75\..{0,700}?\(Vide Decreto n[º°]\s*([\d.]+), de (\d{1,2})[º°]?/(\d{1,2})/(\d{4})\)")
_INCISO_I = re.compile(r"(?i)art\.?\s*75,\s*(?:caput\s*,?\s*)?inciso\s+I\b(?!I).{0,120}?R\$\s*([\d.]+,\d\d)")


def _limpa(pagina: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(strike|script|style).*?</\1>", " ", pagina))))


def busca_o_ato(ano: int, baixar: Callable[[str], str]) -> bool:
    """Procura, nas páginas oficiais, o decreto que fixa os valores da Lei 14.133 para `ano`, e passa a usar o valor dele. Falha, página fora do ar ou decreto antigo deixam a projeção.
    `baixar(endereco)` devolve o texto da página. A nota do art. 75 na página da Câmara diz o número do decreto, e o valor sai do texto dele no Planalto."""
    if ano in DO_ART_75_I:
        return True
    try:
        nota = _NOTA_DO_75.search(_limpa(baixar(PAGINA_DA_LEI)))
        if not nota or int(nota.group(4)) != ano - 1:
            return False
        de = 2023 + 4 * ((ano - 1 - 2023) // 4)
        valor = _INCISO_I.search(_limpa(baixar(PAGINA_DO_DECRETO.format(de=de, ate=de + 3, ano=ano - 1, numero=nota.group(1).replace(".", "")))))
    except (OSError, ValueError):
        return False
    novo = float(valor.group(1).replace(".", "").replace(",", ".")) if valor else 0.0
    ultimo = DO_ART_75_I[max(DO_ART_75_I)][0]
    if not ultimo < novo < ultimo * 1.25:          # fora disso a leitura pegou outro número da tabela
        return False
    DO_ART_75_I[ano] = (novo, f"Decreto nº {nota.group(1)}/{nota.group(4)}")
    return True


def valor_do_art_75_i(ano: int) -> tuple[float, str, bool]:
    """(o valor do art. 75, I, naquele ano, o ato que o fixou, se o ato já saiu). Sem o ato, o valor é o último corrigido pelo índice da lei."""
    ultimo = max(a for a in DO_ART_75_I if a <= max(ano, min(DO_ART_75_I)))
    valor, ato = DO_ART_75_I[ultimo]
    if ultimo >= ano:
        return valor, ato, True
    for a in range(ultimo + 1, ano + 1):
        valor *= 1 + CORRECAO.get(a, 0.0)
    return round(valor, 2), "", False


def limite_da_micro_empresa(publicacao: date) -> tuple[float, str, bool]:
    """(o valor do item até o qual só micro e pequena empresa participa, de onde ele sai, se é o do ano da publicação)."""
    if publicacao < date(2027, 1, 1):
        return LIMITE_ATE_2026, "art. 48, inciso I, da Lei Complementar nº 123/2006", True
    valor, ato, saiu = valor_do_art_75_i(publicacao.year)
    return valor, ("art. 48, inciso I, da Lei Complementar nº 123/2006, com a redação da Lei Complementar nº 238/2026, e do art. 75, inciso I, da Lei nº 14.133/2021, "
                   + (f"atualizado pelo {ato}" if saiu else f"atualizado para {publicacao.year} na forma do art. 182 da mesma lei")), saiu


@dataclass(frozen=True)
class Participacao:
    regime: str                      # exclusivo, cota ou ampla
    numero: str
    quantidade: float | None
    reservada: float | None


def participacao(itens: Sequence[Mapping[str, Any]], natureza: str, publicacao: date, parte: float = COTA) -> list[Participacao]:
    """A regra sai do valor de cada item. Cota só em bem que se divide: 4 unidades ou mais, em número inteiro."""
    limite, _, _ = limite_da_micro_empresa(publicacao)
    sai = []
    for n, i in enumerate(itens, 1):
        total, q = i.get("total"), i.get("quantidade")
        q = float(q) if q is not None else None
        if total is None:
            regime, reserva = "sem_valor", None
        elif float(total) <= limite:
            regime, reserva = "exclusivo", None
        elif natureza == BENS and q is not None and q >= 4:
            regime, reserva = "cota", float(int(q * parte))
        else:
            regime, reserva = "ampla", None
        sai.append(Participacao(regime, str(i.get("numero") or n), q, reserva))
    return sai


def pelo_termo(conta: Sequence[Participacao], regime: str, parte: float) -> list[Participacao]:
    """O termo aprovado manda e a conta só confere. Quando a conta de algum item já é a do termo, vale item por item. Senão, vale o que o termo diz para todos."""
    todos = regime not in {p.regime for p in conta}
    sai = []
    for p in conta:
        qual = regime if todos else p.regime
        sai.append(Participacao(qual, p.numero, p.quantidade, float(int(p.quantidade * (parte or COTA))) if qual == "cota" and p.quantidade else None))
    return sai


def _lista(numeros: Sequence[str]) -> str:
    return numeros[0] if len(numeros) == 1 else ", ".join(numeros[:-1]) + " e " + numeros[-1]


def _o_limite_em_projecao(ano: int) -> str:
    """Enquanto o ato do ano não sai, o texto diz o último valor oficial, o ato dele e que a lei manda atualizar. A projeção nunca entra como se fosse oficial."""
    valor, ato = DO_ART_75_I[max(a for a in DO_ART_75_I if a < ano)]
    return f"o limite de {reais(valor)} do {ato}, com a atualização da lei para {ano}"


def linhas_da_participacao(regras: Sequence[Participacao], publicacao: date, parte: float = COTA) -> list[tuple[str, str]]:
    limite, fonte, saiu = limite_da_micro_empresa(publicacao)
    por: dict[str, list[str]] = {}
    for r in regras:
        por.setdefault(r.regime, []).append(r.numero)

    def itens(k: str) -> str:
        return ("Para o item " if len(por[k]) == 1 else "Para os itens ") + _lista(por[k])
    quem = "microempresas (ME), empresas de pequeno porte (EPP) e microempreendedores individuais (MEI)"
    sai = []
    if "exclusivo" in por:
        sai.append(("2", f"{itens('exclusivo')}, de valor até {reais(limite) if saiu else _o_limite_em_projecao(publicacao.year)}, somente poderão participar {quem} do ramo pertinente ao objeto que atenderem a todas as exigências deste Edital e de seus Anexos, nos termos do {fonte}."))
    if "cota" in por:
        sai.append(("2", f"{itens('cota')}, fica reservada a {quem} a cota de {_por_cento(parte)} da quantidade, nos termos do art. 48, inciso III, da Lei Complementar nº 123/2006, em linha própria da tabela da capa deste Edital, com julgamento próprio. A cota principal é de ampla participação."))
    if "ampla" in por:
        sai.append(("2", f"{itens('ampla')}, a participação é ampla, para as empresas do ramo pertinente ao objeto que atenderem a todas as exigências, inclusive quanto à documentação, constantes deste Edital e de seus Anexos."))
    if "sem_valor" in por:
        sai.append(("2", f"{itens('sem_valor')}, a participação depende do valor estimado: [FALTA: o preço estimado de cada item]."))
    return sai


def _por_cento(parte: float) -> str:
    n = round((parte or COTA) * 100)
    return f"{n}% ({inteiro_por_extenso(n)} por cento)"


def intervalo_entre_lances(itens: Sequence[Mapping[str, Any]], criterio: str) -> str:
    """O menor passo entre dois lances: 0,5% do que se disputa (o preço do item, ou o total na disputa global), com teto de R$ 500,00, arredondado para um valor que se lê."""
    valores = [float(i["total"]) for i in itens if i.get("total")]
    if not valores:
        return ""
    base = sum(valores) if criterio == "global" else min(valores)
    alvo = min(base * 0.005, TETO_DO_INTERVALO)
    degraus = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000]
    return reais(max([d for d in degraus if d <= alvo], default=0.01))
