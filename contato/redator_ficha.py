"""A ficha única da compra: quem faz, em quanto tempo, a partir de quando e com que medida. Decidida uma vez, e lida por todas as partes do estudo e do termo.

Entrada: o pedido da secretaria, a praxe de Contagem (redator_praxe.json) e o texto da compra parecida. O que acontece:
1- o programa preenche o que não depende de redação: entrega, recebimento, troca, pagamento, correção, multa, vigência e reajuste. O valor que ninguém informou entra
   pronto, com a origem à vista (a praxe de Contagem, contada nos termos vigentes, ou o próprio pedido);
2- uma chamada ao modelo maior decide o objeto e os requisitos técnicos. Cada requisito tem a medida, a forma de conferir e a origem, e é o programa que diz a origem:
   ele procura o número no pedido, na compra parecida e na praxe. Número que não está em nenhum deles não entra, e a exigência passa a se medir pela prova;
3- toda frase escrita é comparada com a ficha: outro prazo, outra pessoa, outro marco, multa sem percentual e exigência sem medida voltam para o modelo consertar;
4- campos() diz o que só a prefeitura sabe, e em que parte de cada documento isso se pergunta, uma vez. Nenhuma outra parte abre campo.
Saída: a ficha (dict que vai ao banco com o estudo, e que o termo lê). Quem usa: contato/redator.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from contato import regras_por_tipo
from contato.redator_palavras import _COM_UNIDADE, _ENDERECO, FALTA, simples

_TEMPO = r"(\d{1,3})\s*(?:\([^)]{2,40}\)\s*)?(dias? uteis|dias? corridos|dias?|horas|meses|anos?)"
_LONGE = r"[^.;]{0,80}?"
_SO_DELE = r"(?:(?!nota|\bpag|troc|substitu|garantia)[^.;]){0,80}?"          # sem passar para outro assunto da mesma frase
PRAZOS = {       # chave da regra: como a frase fala dela, sem acento
    "definitivo": r"(?:recebid\w+ definitivamente|recebimento definitivo)" + _SO_DELE + r"(?:prazo|em ate|no maximo)" + _SO_DELE + _TEMPO,
    "troca": r"(?:substitu\w+|troca\w*|reposicao)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO,
    "pagamento": r"\bpagamento\b" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO,
    "vigencia": r"(?:vigencia do contrato|prazo de vigencia)" + _LONGE + _TEMPO,
    "garantia": r"\bgarantia\b[^.;]{0,50}?(?:minim\w+|de|por)\s+" + _TEMPO,
}
VAGAS = re.compile(r"\b(com folga|com margem|(?:fabricacao|producao) recente|(?:peso|volume|tamanho) reduzid\w+|muito abaixo|(?:normas?|exigencias?|registros?|certificad\w+|laudos?|validade)[^.;,]{0,25} quando houver|conforme a especificacao tecnica|"
                   r"de boa qualidade|qualidade comprovada|adequad\w+ ao uso)\b")
COM_EXIGENCIA = ("objeto", "requisitos", "solucao", "execucao", "garantia_do_objeto", "especificacoes")       # as partes em que a palavra vaga deixa a empresa sem saber o que cotar

PEDIDO = """Monte a ficha técnica desta compra, que as partes do estudo e do termo vão copiar. Responda só com um JSON com estas chaves, em frases curtas:
{"objeto": "uma frase", "solucao": "uma ou duas frases", "divisao": "por item, por lote ou objeto único, com o motivo", "julgamento": "o critério de julgamento, com o motivo",
"comum": "se o objeto é bem ou serviço comum, com o motivo",
"alternativas": ["a alternativa e por que perde ou ganha"],
"garantia": {"medida": "12 meses", "origem": "compra anterior, praxe ou usual"},
"amostra": {"exige": false, "motivo": "uma frase", "teste": "o que se mede e o resultado que aprova"},
"requisitos": [{"exigencia": "validade na entrega", "medida": "no mínimo 12 meses", "confere": "data impressa na embalagem", "origem": "compra anterior"}],
"recusados": [{"dado": "o pedaço dos fatos que está errado, ou é de outra secretaria ou de outro objeto, copiado como está", "porque": "uma frase"}],
"junta": "a lista, a relação ou o calendário que só a secretaria tem e sem o qual a empresa não cota, com o que ele diz, ou vazio"}

Os requisitos, de 6 a 14, são o que a empresa precisa saber para cotar e o fiscal para recusar:
- Toda medida é um número com unidade, uma norma com o número dela ou uma prova com o resultado que aprova. Palavra vaga não é medida (com folga, recente, reduzido, adequado, de qualidade).
- Número só entra quando está nos fatos, na compra anterior ou no que Contagem mais usa. As exigências técnicas da compra anterior passam para cá com os números dela: validade, garantia, norma, teste, embalagem, composição. Item que protege a vida nunca sai com exigência menor que a dela. Quando o item é parecido e o uso é outro, o número dela entra do mesmo jeito, e o requisito leva também "outro_uso": true, para a pessoa ver de onde ele veio.
- Quando nenhum deles traz o número, não escreva o que você sabe de memória, nem abra campo: a medida é um teste de uso, com o que se faz e o que se vê quando o item passa, de um jeito que duas pessoas chegam ao mesmo resultado. Assim: "o bloco entra e fica preso no porta-isca do item 2, testado na entrega".
- Quem decide se o item passa é o Município, e nunca o fabricante. Estas medidas não reprovam ninguém e não se escrevem: o que a ficha técnica do fabricante declara, dentro da tolerância do fabricante, os níveis declarados no rótulo, menos do que sem o equipamento.
- Registro, autorização e norma só entram quando estão nos fatos, no já decidido ou no que dois órgãos pedem, com o nome do órgão e o número da norma. A norma da compra anterior pode ter sido trocada: se o já decidido diz outra, vale a do já decidido.
- O que falta para a empresa cotar você decide aqui, e nunca deixa como dúvida nem como alerta: quantas vezes, com que antecedência, em quantas horas, quantos de cada vez, o que está incluído no preço, quem leva, quem instala e quem descarta. Isso é condição da execução ou da entrega, e quem compra é que a escolhe: ponha como requisito, com o número mais simples de cumprir e de conferir, e com "decidido": true. Assim: {"exigencia": "Limpeza do banheiro químico", "medida": "no mínimo 1 vez por diária, com reposição de papel higiênico, incluída no preço", "confere": "vistoria do fiscal", "decidido": true}. Na manutenção, diga quantas visitas preventivas por equipamento ao ano e em quantas horas a empresa atende o chamado.
- Medida do próprio produto ou do equipamento (tamanho, peso, resistência, potência, composição) não se decide: sai dos fatos, da compra anterior ou da norma, ou vira teste de uso. O fardo, o pacote e o tamanho de fábrica ficam livres, com o preço pela unidade da tabela.
- "confere" diz como se mede aquilo: laudo, certificado, rótulo, pesagem, ensaio.
- O teste da amostra diz o que a pessoa faz com ela e o que se vê quando ela passa. Só peça amostra quando o papel não basta para saber se o item serve.
- "junta" é um documento só, e só quando a cotação depende dele: a lista dos equipamentos com marca e modelo, a relação dos locais, o calendário. Preço, dotação, linha do plano, gestor e o que você mesmo pode decidir não entram ali.
Fora dos requisitos, não escreva número que não esteja nos fatos nem afirme nada sobre a secretaria que os fatos não digam. Nenhuma chave diz quantos fornecedores existem nem como é o mercado: a consulta ao portal nacional é que diz, e o sistema a escreve."""
DE_NOVO = "\n\nVocê já respondeu isto uma vez, e estes números não estão nos fatos, na compra anterior nem no que Contagem mais usa: {}. Responda de novo o JSON inteiro, com a prova no lugar de cada um."
PEDIDO_DELA, DO_ESTUDO = "pedido da secretaria", "exigência proposta neste estudo, medida pela prova"
_CITA_NORMA = re.compile(r"\b(?:lei|decreto|portaria|resolucao|instrucao|rdc|nbr|abnt|iso|nr|norma)\b[^.;]{0,25}\d")          # norma de memória não é decisão de ninguém
DECIDIDO = "condição fixada neste estudo"          # quantas vezes, com que antecedência, em quantas horas: quem compra escolhe, e o número não é fato de ninguém
_DO_PRODUTO = re.compile(r"\d\s*(?:mm|cm|metros?|m|m2|m²|m3|m³|g|kg|mg|gramas?|quilos?|quilogramas?|ml|l|litros?|mpa|kpa|v|volts?|w|watts?|kw|kva|cv|hp|hz|db|dba|decibeis|lux|lumens|n|newtons?|graus|°c|ºc|bar|psi|fios|denier|polegadas?|ppm|ph)\b")
CORRIGIDO = "corrigido por uma pessoa"          # o começo da origem do dado que alguém trocou num documento (contato/ficha_guardada.py)
DA_LEITURA = "acertado na última leitura do documento"          # a origem da regra que a leitura forte mudou junto com o texto (contato/redator_leitura_forte.py)
_VARIOS = re.compile(r"\b(?:unidades|escolas|residencias?|casas?|domicilios?|postos|bairros|creches|pracas)\b")


def do_pedido(compra: Mapping[str, Any]) -> dict[str, Any]:
    """A entrega, o plano, a dotação e os tamanhos: do Novo pedido (compra["pedido"], com o texto pronto, a origem e o confirmado) ou dos campos antigos da compra."""
    novo, entrega = compra.get("pedido") or {}, dict(compra.get("entrega") or {})
    e = novo.get("entrega") or {}
    # o endereço que a pessoa ainda não confirmou entra como a dotação e o plano: preenchido, com a origem no aviso da tela
    if e.get("endereco"):
        entrega["endereco"] = e["endereco"]
    entrega.setdefault("endereco", None)
    if e.get("prazo_dias") and (e.get("confirmado") or not entrega.get("prazo")):
        entrega["prazo"] = f"{e['prazo_dias']} dias {'úteis' if e.get('prazo_uteis') else 'corridos'}, contados da ordem de fornecimento"
    if e.get("partes"):
        entrega["entregas"] = "entrega única" if int(e["partes"]) == 1 else f"{e['partes']} partes" + (f", uma a cada {e['cada_dias']} dias" if e.get("cada_dias") else "")
    sugeridos = [(n, x["texto"], x.get("origem") or "sugestão do sistema") for n, x in
                 (("endereço e prazo da entrega", e if entrega["endereco"] and entrega["endereco"] == e.get("endereco") else {}), ("linha do plano anual", novo.get("linha_do_plano") or {}), ("dotação orçamentária", novo.get("dotacao") or {}),
                  *((f"{v.get('nome') or 'tamanho'} de cada peça", v) for v in novo.get("variacoes") or [])) if x.get("texto") and not x.get("confirmado")]
    return {"entrega": entrega, "plano": (novo.get("linha_do_plano") or {}).get("texto") or compra.get("linha_do_plano"),
            "dotacao": (novo.get("dotacao") or {}).get("texto") or compra.get("dotacao"), "variacoes": [v["texto"] for v in novo.get("variacoes") or [] if v.get("texto")], "sugeridos": sugeridos}


def regras(compra: Mapping[str, Any], natureza: str, praxe: Mapping[str, Mapping[str, Any]], multas: Mapping[str, Mapping[str, str]]) -> dict[str, dict[str, str]]:
    """As linhas que o programa preenche sozinho. `praxe` é o valor mais usado por assunto, e `multas` a cláusula dos editais vigentes. A linha com "valor" traz o que
    ninguém informou: a tela mostra a origem ao lado."""
    entrega, bem = do_pedido(compra)["entrega"], natureza == "material"
    onde = str(entrega.get("local") or "")
    saem: dict[str, dict[str, str]] = {}

    def por(chave: str, texto: str, origem: str, valor: str = "", o_que: str = "") -> None:
        saem[chave] = {"texto": texto, "origem": origem, **({"valor": valor, "o_que": o_que} if valor else {})}

    def usual(chave: str, assunto: str, senao: str, texto: str) -> None:
        a = praxe.get(assunto) or {}
        v = str(a.get("valor") or senao)
        por(chave, texto.format(v), f"o que Contagem mais usa ({a['compras']} de {a['de']} termos de referência)" if a else "valor usual em Contagem", v, str(a.get("o_que") or chave))
    if entrega["endereco"] or _VARIOS.search(simples(onde)) or _ENDERECO.search(onde):
        por("local", "Local: " + (f"{onde}, {entrega['endereco']}" if onde and entrega["endereco"] else entrega["endereco"] or onde) + ".", PEDIDO_DELA)
    else:
        no = f"no endereço que a ordem de {'fornecimento' if bem else 'serviço'} indicar"
        por("local", f"Local: {onde or 'o da secretaria que pede'}, em Contagem/MG, {no}.", "o pedido não diz o endereço", no, "endereço")
    if entrega.get("prazo"):
        por("prazo", f"Prazo {'da entrega' if bem else 'da execução'}: {entrega['prazo']}.", PEDIDO_DELA)
    elif bem:
        por("prazo", "Prazo da entrega: 30 dias corridos, contados da ordem de fornecimento.", "o limite da entrega imediata (art. 6º, inciso X, da Lei 14.133/2021)", "30 dias corridos", "prazo da entrega")
    else:
        usual("prazo", "vigencia", "12 meses", "Prazo da execução: durante a vigência do contrato, de {}, a partir do dia que a ordem de serviço marcar.")
    if bem:
        por("entregas", f"Entregas: {entrega.get('entregas') or 'entrega única'}.", *([PEDIDO_DELA] if entrega.get("entregas") else ["o pedido não divide a entrega", "entrega única", "número de entregas"]))
        usual("horario", "horario", "em dia útil, no horário de trabalho da unidade", "Horário da entrega: {}.")
    por("provisorio", f"Recebimento provisório: pelo fiscal do contrato, {'no ato da entrega' if bem else 'ao fim de cada etapa'}, com a conferência sumária.", "art. 140 da Lei 14.133/2021 e Decreto municipal 847/2023")
    usual("definitivo", "definitivo", "10 dias úteis", "Recebimento definitivo: pelo gestor do contrato, em até {} depois do provisório, por termo detalhado.")
    refaz = ("O item recusado ou com defeito é trocado", "troca") if bem else ("O serviço recusado é refeito", "correcao")
    usual("troca", refaz[1], "5 dias úteis", refaz[0] + " pela contratada em até {}, contados da notificação, sem custo para o Município.")
    usual("pagamento", "pagamento", "30 dias corridos", "Pagamento: em até {}, contados da apresentação da nota fiscal, que a contratada só apresenta depois do recebimento definitivo.")
    por("parte_aceita", "Quando só uma parte é aceita, o Município paga a parte aceita no mesmo prazo, e a outra espera a correção.", "art. 143 da Lei 14.133/2021")
    por("correcao", "Se o Município atrasar o pagamento, o valor é corrigido pelo IPCA, do dia em que devia sair até o dia em que sair.", "art. 92, V, da Lei 14.133/2021, com o índice dos termos vigentes")
    usual("vigencia", "vigencia", "12 meses", "Vigência do contrato: {}, contados da assinatura.")
    usual("reajuste", "reajuste", "IPCA", "Reajuste: só depois de um ano, contado da data do orçamento estimado, pelo {}.")
    usual("amostra", "amostra", "5 dias úteis", "A amostra, quando exigida, é entregue em até {} depois da convocação, na secretaria que pede.")
    for chave, m in multas.items():
        por(f"multa_{chave}", m["texto"], m["origem"], (re.findall(r"\d+(?:,\d+)?%", m["texto"]) or [""])[0], "percentual desta multa")
    por("menor", "Entre os documentos de habilitação está a declaração do art. 68, VI, da Lei 14.133/2021, sobre o trabalho de menor.", "Lei 14.133/2021")
    for papel in ("gestor", "fiscal"):
        if entrega.get(papel):
            por(papel, f"{papel.capitalize()} do contrato: {entrega[papel]}.", PEDIDO_DELA)
    if not (entrega.get("gestor") and entrega.get("fiscal")):
        falta = " e ".join(p for p in ("gestor", "fiscal") if not entrega.get(p))
        por("designacao", f"O {falta} do contrato {'são designados' if ' e ' in falta else 'é designado'} pela autoridade máxima da secretaria antes da assinatura do contrato. Escreva assim, sem nome e sem campo.", "Decreto municipal 847/2023, art. 8º")
    return saem


def origens(ficha: Mapping[str, Any], compra: Mapping[str, Any], no_quadro: bool = False) -> list[tuple[str, str, str]]:
    """(o valor, o que ele é, de onde veio) de tudo o que está pronto no texto e a secretaria não informou. `no_quadro`: o quadro dos requisitos já diz a origem de cada um."""
    d = ficha.get("decide") or {}
    g = {"exigencia": "garantia", **d["garantia"]} if d.get("garantia") else {}
    return [*((v, n, o) for n, v, o in do_pedido(compra)["sugeridos"]), *((r["valor"], r["o_que"], r["origem"]) for r in ficha["regras"].values() if r.get("valor") and not r.get("da_lei") and not r["origem"].startswith(CORRIGIDO)),
            *((r["medida"], r["exigencia"], r["origem"]) for r in [*([] if no_quadro else d.get("requisitos") or []), *([g] if g else [])] if r["origem"] not in (PEDIDO_DELA, DO_ESTUDO) and not r["origem"].startswith(CORRIGIDO))]


def _sabidos(texto: str) -> set[str]:
    return {n.replace(".", "").lstrip("0") or "0" for n in re.findall(r"\d+(?:[.,]\d+)*", texto)}


def _com_unidade(texto: str) -> set[tuple[str, str]]:
    return {(m.group(1).replace(".", ""), simples(m.group(2))[:3]) for m in _COM_UNIDADE.finditer(texto)}


# o número que mede o produto e forma o preço: ele vem de compra parecida, norma ou catálogo, com a origem guardada, ou vira pergunta à pessoa
_TECNICA = re.compile(r"\b(?:espessura|camadas?|gramatura|capacidade|autonomia|potencia|pressao|densidade|teor|concentracao|resistencia|tensao|vazao|velocidade|alcance|dimens\w+|comprimento|largura|"
                      r"altura|diametro|volume|temperatura|absorcao|rendimento|forca|peso)\b")
_MARCAS = {"kevlar": "aramida", "twaron": "aramida", "velcro": "fecho de contato", "isopor": "poliestireno expandido", "lycra": "elastano"}
_VAGAS = {"minim", "maxim", "taman", "medid", "cada", "produ", "exigi"}
_PESO_DA_ORIGEM = ("^o? ?pedido d", "lei|rdc|decreto|portaria|norma|nbr", "dois ou mais", "contagem|parecida", "proposta neste")


def _e_tecnica(exigencia: Any, medida: Any) -> bool:
    return bool(re.search(r"\d", str(medida))) and bool(_TECNICA.search(simples(f"{exigencia} {medida}")))


def _a_fonte_diz(medida: str, exigencia: str, texto: str) -> bool:
    """Cada número está na fonte perto da palavra que ele mede: o 10 da quantidade não prova 10 camadas."""
    s, palavras = simples(texto), {x[:6] for x in re.findall(r"[a-z]{5,}", simples(f"{exigencia} {medida}"))}

    def perto(n: str) -> bool:
        return any(any(p in s[max(0, m.start() - 90):m.end() + 90] for p in palavras) for m in re.finditer(rf"(?<![\d.,]){re.escape(n)}(?!\d|[.,]\d)", s))
    return all(perto(n) for n in re.findall(r"\d+(?:[.,]\d+)*", simples(medida)))


def _raizes(texto: str) -> set[str]:
    return {x[:5] for x in re.findall(r"[a-z]{4,}", simples(texto))} - _VAGAS


def _mesma_medida(a: Mapping[str, str], b: Mapping[str, str]) -> bool:
    ra, rb, ua, ub = _raizes(a["exigencia"]), _raizes(b["exigencia"]), _com_unidade(a["medida"]), _com_unidade(b["medida"])
    if ua.intersection(ub) and ra.intersection(rb):
        return True
    juntas = _raizes(a["exigencia"] + " " + a["medida"]).intersection(_raizes(b["exigencia"] + " " + b["medida"]))
    return bool({u for _, u in ua}.intersection(u for _, u in ub)) and (bool(ra and rb and (ra <= rb or rb <= ra)) or len(juntas) >= 2)


def acertar_os_requisitos(requisitos: Sequence[Mapping[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(os que ficam, os que viram pergunta). A mesma medida entra uma vez, pela melhor origem e com a matéria no lugar da marca. O que não cabe no mundo sai: 10 camadas de 201 g/m² em 0,45 mm."""
    def peso(r: Mapping[str, str]) -> tuple[int, int]:
        return next((n for n, p in enumerate(_PESO_DA_ORIGEM) if re.search(p, simples(r["origem"]))), 9), -len(r["medida"])

    def sem_marca(t: str) -> str:
        return re.sub(r"(?i)\b(" + "|".join(_MARCAS) + r")\b", lambda m: _MARCAS[m.group(1).lower()], t)
    ficam: list[dict[str, str]] = []
    for r in requisitos:
        limpo = {**r, **{k: sem_marca(str(r[k])) for k in ("exigencia", "medida", "confere")}}
        igual = next((n for n, a in enumerate(ficam) if _mesma_medida(a, limpo)), None)
        if igual is None:
            ficam.append(limpo)
        else:
            ficam[igual] = min((ficam[igual], limpo), key=peso)

    def medida(padrao: str) -> float:
        achada = next((m for r in ficam if (m := re.search(padrao, simples(f"{r['exigencia']} {r['medida']}")))), None)
        return float(achada.group(1).replace(",", ".")) if achada else 0.0
    camadas, gramas, espessura = medida(r"(\d+) camadas"), medida(r"(\d+(?:,\d+)?) g/m"), medida(r"espessura\D{0,40}(\d+(?:,\d+)?) ?mm")
    nao_cabe = bool(espessura) and camadas * gramas / (espessura * 1000) > 2          # em g/cm³, e nenhuma fibra pesa isso
    fora = [r for r in ficam if nao_cabe and "espessura" in simples(r["exigencia"] + r["medida"])]
    return [r for r in ficam if r not in fora], [{"exigencia": r["exigencia"], "sugestao": "", "porque": "a medida não cabe com as camadas e a gramatura"} for r in fora]


def sem_medida(requisitos: Sequence[Mapping[str, str]], compra: Mapping[str, Any]) -> list[dict[str, str]]:
    """O item de produto que nenhum requisito mede vira pergunta: o porta-isca do raticida saiu sem tamanho nem material."""
    saem = []
    for i in compra["itens"]:
        nome = re.split(r"\b(?:com|sem|para|em|de uso)\b", simples(i["texto"]))[0].strip()
        dele = [r for r in requisitos if len(compra["itens"]) == 1 or nome in simples(f"{r['exigencia']} {r['medida']}")]
        if str(i.get("tipo") or "material") == "material" and not any(_e_tecnica(r["exigencia"], r["medida"]) or re.search(r"taman|material|composi", simples(r["exigencia"])) for r in dele):
            saem.append({"exigencia": f"tamanho e material de {i['texto']}", "sugestao": "", "porque": "sem isso qualquer um serve, e o preço não se compara"})
    return saem


class SemFonte(ValueError):
    """A resposta traz número que não está em fonte nenhuma: `numeros` são as medidas em que ele está."""

    def __init__(self, medidas: list[str]):
        super().__init__("medida sem fonte")
        self.medidas = medidas


_DO_VALOR, _QUE_FALTA = re.compile(r"\b(?:pesquisa de precos|valor(?:es)? estimad\w+)\b"), re.compile(r"\b(?:nao (?:traz\w*|ha|esta\w*|consta\w*)|falta\w*|depende\w*)\b")


def alertas(decide: Mapping[str, Any]) -> list[str]:
    """Os alertas que valem em todos os documentos. O da falta do valor sai: a ficha é decidida com o estudo, antes dos preços, e o termo a lê com o valor já fechado. Se há valor, de onde
    ele veio e quem pode disputar, o programa diz na parte de cada um, com o que o banco tem na hora."""
    return [str(a) for a in decide.get("alertas") or [] if not (_DO_VALOR.search(dito := simples(str(a))) and _QUE_FALTA.search(dito))]


def ler(resposta: str, fontes: Mapping[str, str], ultima: bool = False) -> dict[str, Any]:
    """O que o modelo decidiu, com a origem de cada medida dita pelo programa. `fontes` é o texto de cada origem, da mais forte para a mais fraca. A medida com número
    que não está em nenhuma volta para o modelo (SemFonte), e na `ultima` vez ela vira a prova que a confere."""
    m = re.search(r"\{.*\}", resposta, re.DOTALL)
    lida = json.loads(m.group(0)) if m else {}
    if not isinstance(lida, dict) or not lida.get("objeto") or not lida.get("solucao") or not isinstance(lida.get("requisitos"), list):
        raise ValueError("a ficha veio incompleta")
    sabidos, sem_fonte = _sabidos("\n".join(fontes.values())), []

    def boas(v: Any) -> Any:      # a frase com número que ninguém informou sai das decisões, para não ir a todas as partes
        if isinstance(v, list):
            return [x for x in v if not _sabidos(FALTA.sub(" ", str(x))) - sabidos]
        return " ".join(x for x in re.split(r"(?<=[.;])\s+", str(v)) if not _sabidos(FALTA.sub(" ", x)) - sabidos)
    lida.pop("mercado", None)            # quem diz como é o mercado é a consulta de preços (valor_preliminar.mercado)
    lida["recusados"] = [{"dado": " ".join(str(x["dado"]).split()), "porque": str(x.get("porque") or "").strip()} for x in lida.get("recusados") or [] if isinstance(x, dict) and x.get("dado")]
    lida["alertas"] = [f"{x['dado'].rstrip('.')}: {x['porque']}" for x in lida["recusados"]]
    lida["junta"] = " ".join(str(lida.get("junta") or "").split()).strip(" .")
    if len(lida["junta"]) < 12 or FALTA.search(lida["junta"]) or simples(lida["junta"]).startswith(("vazio", "nenhum", "nao ")):
        lida["junta"] = ""
    for chave in ("objeto", "solucao", "divisao", "julgamento", "comum", "alternativas"):
        if lida.get(chave):
            lida[chave] = boas(lida[chave])

    def limpa(dita: Any) -> str:
        dita = FALTA.sub(lambda m: m.group(0).partition("Sugestão:")[2].strip(" ]"), str(dita or ""))       # o campo que o modelo abriu mesmo assim fica só com o valor
        return " ".join(dita.split()).strip(" .,;")

    lida["perguntar"] = []

    def origem(dita: str, o_que: str = "") -> str | None:
        """A primeira origem que, com as anteriores, tem todos os números da medida, e pelo menos um deles com a mesma unidade."""
        numeros, pares, junto = _sabidos(dita), _com_unidade(dita), ""
        if not numeros:
            return DO_ESTUDO
        for nome, texto in fontes.items():
            junto += "\n" + texto
            if not numeros - _sabidos(junto) and (not pares or pares.intersection(_com_unidade(junto))) and (not o_que or _a_fonte_diz(dita, o_que, junto)):
                return nome
        return None

    def requisito(r: Mapping[str, Any]) -> dict[str, str] | None:
        dita, confere = limpa(r.get("medida")), limpa(r.get("confere"))
        tecnica = _e_tecnica(r.get("exigencia"), dita)
        de = origem(dita, str(r.get("exigencia")) if tecnica else "") if dita else None
        if de is None and tecnica:          # a pessoa responde, com o valor que o sistema proporia ao lado
            lida["perguntar"].append({"exigencia": str(r["exigencia"]).rstrip("."), "sugestao": dita, "porque": "nenhuma compra parecida, norma ou catálogo traz esse número"})
        if origem(confere) is None:
            confere = "documento do fabricante e conferência no recebimento"
        if de is None and r.get("decidido") and not tecnica and not _DO_PRODUTO.search(simples(dita)) and not _CITA_NORMA.search(simples(dita)):
            de = DECIDIDO
        if de is None:
            sem_fonte.append(dita)
            return None          # medida de memória não entra, e "comprovada por data impressa" não reprova ninguém
        elif r.get("outro_uso") and de not in (PEDIDO_DELA, DO_ESTUDO):
            de += ", feita para outro uso"
        return {"exigencia": str(r["exigencia"]).rstrip("."), "medida": dita, "confere": confere, "origem": de} if dita else None
    lida["requisitos"] = [x for r in lida["requisitos"] if isinstance(r, dict) and r.get("exigencia") and not _sabidos(str(r["exigencia"])) - sabidos and (x := requisito(r))][:14]
    g = requisito({"exigencia": "garantia", "medida": (lida.get("garantia") or {}).get("medida") if isinstance(lida.get("garantia"), dict) else "", "confere": "o termo de garantia do fabricante"})
    lida["garantia"] = {"medida": g["medida"], "origem": g["origem"]} if g else None
    a = lida["amostra"] = lida.get("amostra") if isinstance(lida.get("amostra"), dict) else {}
    a["teste"], a["motivo"] = limpa(a.get("teste")), limpa(a.get("motivo"))
    if a.get("exige") and origem(a["teste"]) is None:
        sem_fonte.append(a["teste"])
        a["teste"] = boas(a["teste"]) or "a amostra cumpre as medidas do quadro de requisitos"
    if [x for x in sem_fonte if x] and not ultima:
        raise SemFonte([x for x in sem_fonte if x])
    if lida.get("alertas"):
        lida["alertas"] = alertas(lida)
    return lida


def em_linhas(ficha: Mapping[str, Any]) -> list[str]:
    """A ficha como as partes a leem."""
    d = ficha.get("decide") or {}
    a = d.get("amostra") or {}
    saem = [r["texto"] for k, r in ficha["regras"].items() if k != "amostra" or a.get("exige")]
    if d.get("garantia"):
        saem.append(regras_por_tipo.frase_da_garantia(d["garantia"]))
    saem.append(f"Amostra: exigida da primeira colocada. Motivo: {a.get('motivo')}. Teste: {a.get('teste')}." if a.get("exige") else "Amostra: não é exigida.")
    for r in d.get("requisitos") or []:
        saem.append(f"Requisito: {r['exigencia']}. Medida: {r['medida']}. Como se confere: {r['confere'] or 'na entrega'}.")
    for chave, nome in (("objeto", "Objeto"), ("solucao", "Solução escolhida"), ("comum", "Bem ou serviço comum"), ("mercado", "Mercado"), ("divisao", "Divisão"), ("julgamento", "Julgamento")):
        if d.get(chave):
            saem.append(f"{nome}: {d[chave]}")
    if d.get("alternativas"):
        saem.append("Alternativas estudadas: " + " ".join(str(x).rstrip(".") + "." for x in d["alternativas"]))
    if d.get("junta"):
        saem.append(f"Documento da secretaria que acompanha o edital como anexo: {d['junta']}. Cite-o uma vez só, onde a empresa precisa dele para cotar, e não escreva que ele falta nem que já está no processo.")
    for campo in ficha.get("em_aberto") or []:
        saem.append(f"Em aberto no estudo, e ninguém informou ainda: {campo}. Não escreva que esse dado consta do estudo nem que está demonstrado.")
    return saem


def fixa_cabe(frase: str, natureza: str) -> str | None:
    """A frase fixa da prefeitura, com o erro de digitação consertado, ou None quando ela é de outro tipo de compra."""
    frase = re.sub(r"(?i)\bgestor do contato\b", "gestor do contrato", frase)
    s = simples(frase)
    if s.strip(" .;-") in ("o prazo de validade", "a) o prazo de validade") or (natureza == "material" and "garantia dos servicos" in s) or (natureza == "servico" and "garantia dos produtos" in s):
        return None
    if natureza != "material":
        return frase
    return re.sub(r"(?i)\b(ordem|ordens) de serviços?\b", lambda m: f"{m.group(1)} de fornecimento", frase)


def arrumar(texto: str) -> str:
    """O estudo só é chamado de aprovado quando há registro disso, e o pedido não traz."""
    return re.sub(r"(?i)(estudo técnico preliminar(?: \(ETP\))?)[ ,]+(?:já |devidamente )*aprovad[oa]\b,?", r"\1", texto)


def contradiz(frase: str, ficha: Mapping[str, Any], chave: str = "") -> list[str]:
    """O que a frase diz diferente da ficha, ou deixa sem medida."""
    s, r, saem = simples(FALTA.sub(" ", frase)), ficha["regras"], []
    s = re.sub(r"\b(?:notas?|documentos?|cupom) fisca(?:l|is)\b", "nota", s)       # a nota não é o fiscal
    if re.search(r"(?:recebimento definitivo|definitivamente|termo definitivo)[^.;]{0,60}\b(?:pel[oa]|d[oa]|ao)s? (?:servidor )?fisca|fisca\w+[^.;]{0,50}(?:recebimento definitivo|definitivamente)", s) and "gestor" not in s:
        saem.append(r["definitivo"]["texto"])
    if re.search(r"(?:recebimento provisorio|provisoriamente)[^.;]{0,60}\b(?:pel[oa]|d[oa]|ao)s? gestor|gestor\w*[^.;]{0,50}(?:recebimento provisorio|provisoriamente)", s) and "fisca" not in s and "definitiv" not in s:
        saem.append(r["provisorio"]["texto"])
    if re.search(r"\bpagamento\b[^.;]{0,140}\bdias\b[^.;]{0,40}(?:contad\w+|a partir|apos|depois)[^.;]{0,40}(?:atest\w+|recebimento|liquidac\w+)", s) and "nota" not in s:
        saem.append(r["pagamento"]["texto"])
    garantia = ((ficha.get("decide") or {}).get("garantia") or {}).get("medida", "")
    for qual, padrao in PRAZOS.items():
        certo = simples(garantia if qual == "garantia" else r[qual]["texto"])
        m = re.search(padrao, s)
        outra = qual == "garantia" and re.search(r"garantia (?:da|de) (?:proposta|execucao)|contratual", s)
        if m and certo and not outra and not (qual == "definitivo" and "provisori" in s[:m.start(1)].rsplit("definitiv", 1)[-1]) and not re.search(rf"\b0*{int(m.group(1))}\b[^,.]*{m.group(2)[:4]}", certo):
            saem.append(r[qual]["texto"] if qual != "garantia" else regras_por_tipo.frase_da_garantia((ficha.get("decide") or {}).get("garantia") or {"medida": garantia}))
    if "multa" in s:
        certos = {n for k, x in r.items() if k.startswith("multa_") for n in re.findall(r"(\d+(?:,\d+)?)%", x["texto"])} | {"0,5", "30"}
        if (set(re.findall(r"(\d+(?:,\d+)?)\s*(?:\([^)]*\)\s*)?%", s)) - certos) or re.search(r"multa[^.;]{0,120}(?:dentro dos limites|limites previstos|nos termos da lei|percentual (?:previsto|definido|fixado))", s):
            saem.append("Os percentuais da multa são os da ficha: " + " ".join(x["texto"] for k, x in r.items() if k.startswith("multa_")))
    if (chave in COM_EXIGENCIA or not chave) and (m := VAGAS.search(s)):
        saem.append(f'"{m.group(0)}" não tem medida: use a medida da ficha, a norma ou o teste')
    for campo in ficha.get("em_aberto") or []:
        nomes = {p[:6] for p in re.findall(r"[a-z]{6,}", simples(campo))}
        if re.search(r"\b(?:constam?|demonstrad\w+|comprovad\w+|detalhad\w+)\b[^.;]{0,80}(?:estudo|parte \d)", s) and nomes.intersection(p[:6] for p in re.findall(r"[a-z]{6,}", s)):
            saem.append(f"no estudo este dado está em aberto ({campo}), e não dá para dizer que ele consta de lá")
            break
    return saem


def comparar(textos: Mapping[str, str], ficha: Mapping[str, Any]) -> list[dict[str, str]]:
    """No fim, cada frase dos documentos contra a ficha: o que ainda ficou diferente."""
    return [{"onde": onde, "trecho": f.strip()[:300], "ficha": c} for onde, texto in textos.items() for f in re.split(r"(?<=[.;])\s+|\n", texto) if f.strip() for c in contradiz(f, ficha)]
