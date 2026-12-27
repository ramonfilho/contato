"""A ficha única da compra: quem faz, em quanto tempo, a partir de quando e com que medida. Decidida uma vez, e lida por todas as partes do estudo e do termo.

Entrada: o pedido da secretaria, a praxe de Contagem (redator_praxe.json) e o texto da compra parecida. O que acontece:
1- o programa preenche o que não depende de redação: entrega, recebimento, troca, pagamento, correção, multa, vigência e reajuste. Cada linha tem a origem. O que só a
   secretaria sabe vira campo com nome;
2- uma chamada ao modelo maior decide o objeto e os requisitos técnicos. Cada requisito tem a medida, a forma de conferir e a origem. O número da compra parecida passa
   para cá quando o item é o mesmo, e o número que não está em fonte nenhuma vira campo com sugestão;
3- toda frase escrita é comparada com a ficha: outro prazo, outra pessoa, outro marco, multa sem percentual e exigência sem medida voltam para o modelo consertar.
Saída: a ficha (dict que vai ao banco com o estudo, e que o termo lê). Quem usa: contato/redator.py.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from contato.redator_conferencia import FALTA, simples

_TEMPO = r"(\d{1,3})\s*(?:\([^)]{2,40}\)\s*)?(dias? uteis|dias? corridos|dias?|horas|meses|anos?)"
_LONGE = r"[^.;]{0,80}?"
PRAZOS = {       # chave da regra: como a frase fala dela, sem acento
    "definitivo": r"(?:recebid\w+ definitivamente|recebimento definitivo)" + _LONGE + r"(?:prazo|em ate|no maximo)" + _LONGE + _TEMPO,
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
"comum": "se o objeto é bem ou serviço comum, com o motivo", "mercado": "se há vários fornecedores ou poucos, dito como avaliação deste estudo",
"alternativas": ["a alternativa e por que perde ou ganha"],
"garantia": {"medida": "12 meses", "origem": "compra anterior, praxe ou usual"},
"amostra": {"exige": false, "motivo": "uma frase", "teste": "o que se mede e o resultado que aprova"},
"requisitos": [{"exigencia": "validade na entrega", "medida": "no mínimo 12 meses", "confere": "data impressa na embalagem", "origem": "compra anterior"}]}

Os requisitos, de 6 a 14, são o que a empresa precisa saber para cotar e o fiscal para recusar:
- Toda medida é um número com unidade, uma norma com o número dela ou um teste com o resultado que aprova. Palavra vaga não é medida (com folga, recente, reduzido, adequado, de qualidade).
- Quando a compra anterior é do mesmo item e para o mesmo uso, as exigências técnicas dela passam para cá com os números dela: validade, garantia, norma, teste, embalagem, composição. A origem é "compra anterior". Item que protege a vida nunca sai com exigência menor que a dela.
- Quando o item é parecido e o uso é outro, ou quando você só conhece um valor usual de mercado, a medida é um campo com a sugestão, nesta forma: [FALTA: a proteína mínima da ração. Sugestão: 26%]
- Quando ninguém sabe o valor, é um campo com nome: [FALTA: o peso máximo do equipamento]. Norma que você conhece só pelo assunto também: [FALTA: o número da norma de coletes balísticos].
- "confere" diz a prova que mede aquilo: laudo, certificado, rótulo, pesagem, ensaio.
Fora dos requisitos, não escreva número que não esteja nos fatos nem afirme nada sobre a secretaria que os fatos não digam."""


def regras(compra: Mapping[str, Any], natureza: str, praxe: Mapping[str, str], multas: Mapping[str, Mapping[str, str]]) -> dict[str, dict[str, str]]:
    """As linhas que o programa preenche sozinho. `praxe` é o valor mais usado por assunto, e `multas` a cláusula dos editais vigentes."""
    entrega, bem = compra.get("entrega") or {}, natureza == "material"
    usa, onde = "o que Contagem mais usa nos termos vigentes", str(entrega.get("local") or "")
    saem: dict[str, tuple[str, str]] = {}
    local = f"{onde}, {entrega['endereco']}" if entrega.get("endereco") else onde if re.search(r"\d", onde) else f"{onde or 'local'}: [FALTA: o endereço da entrega, com rua, número e CEP]"
    saem["local"] = (f"Local: {local}.", "pedido")
    nome = "da entrega, contado da ordem de fornecimento" if bem else "da execução, contado da ordem de serviço"
    saem["prazo"] = (f"Prazo {nome}: {entrega.get('prazo') or f'[FALTA: o prazo {nome}]'}.", "pedido")
    if bem:
        saem["entregas"] = (f"Entregas: {entrega.get('entregas') or '[FALTA: o número de entregas e o pedido mínimo de cada uma. Sugestão: entrega única]'}.", "pedido")
        saem["horario"] = (f"Horário da entrega: {praxe.get('horario', '[FALTA: o horário da entrega]')}.", usa)
    ato = "no ato da entrega" if bem else "ao fim de cada etapa"
    saem["provisorio"] = (f"Recebimento provisório: pelo fiscal do contrato, {ato}, com a conferência sumária.", "art. 140 da Lei 14.133/2021 e Decreto municipal 847/2023")
    saem["definitivo"] = (f"Recebimento definitivo: pelo gestor do contrato, em até {praxe.get('definitivo', '10 dias úteis')} depois do provisório, por termo detalhado.", f"Decreto municipal 847/2023, e o prazo é {usa}")
    refaz = ("O item recusado ou com defeito é trocado", "troca") if bem else ("O serviço recusado é refeito", "correcao")
    saem["troca"] = (f"{refaz[0]} pela contratada em até {praxe.get(refaz[1], '5 dias úteis')}, contados da notificação, sem custo para o Município.", usa)
    saem["pagamento"] = (f"Pagamento: em até {praxe.get('pagamento', '30 dias corridos')}, contados da apresentação da nota fiscal, que a contratada só apresenta depois do recebimento definitivo.", usa)
    saem["parte_aceita"] = ("Quando só uma parte é aceita, o Município paga a parte aceita no mesmo prazo, e a outra espera a correção.", "art. 143 da Lei 14.133/2021")
    saem["correcao"] = ("Se o Município atrasar o pagamento, o valor é corrigido pelo IPCA, do dia em que devia sair até o dia em que sair.", "art. 92, V, da Lei 14.133/2021, com o índice dos termos vigentes")
    saem["vigencia"] = (f"Vigência do contrato: {praxe.get('vigencia', '12 meses')}, contados da assinatura.", usa)
    saem["reajuste"] = (f"Reajuste: só depois de um ano, contado da data do orçamento estimado, pelo {praxe.get('reajuste', 'IPCA')}.", "art. 92, § 3º, da Lei 14.133/2021, com o índice mais usado")
    for chave, m in multas.items():
        saem[f"multa_{chave}"] = (m["texto"], m["origem"])
    saem["menor"] = ("Entre os documentos de habilitação está a declaração do art. 68, VI, da Lei 14.133/2021, sobre o trabalho de menor.", "Lei 14.133/2021")
    for papel in ("gestor", "fiscal"):
        saem[papel] = (f"{papel.capitalize()} do contrato: {entrega.get(papel) or f'[FALTA: o nome e a matrícula do {papel} do contrato]'}.", "pedido")
    return {k: {"texto": t, "origem": o} for k, (t, o) in saem.items()}


def _sabidos(texto: str) -> set[str]:
    return {n.replace(".", "").lstrip("0") or "0" for n in re.findall(r"\d+(?:[.,]\d+)*", texto)}


def ler(resposta: str, fontes: str) -> dict[str, Any]:
    """O que o modelo decidiu. O número que não está em nenhuma das fontes não entra como fato: vira campo com sugestão."""
    m = re.search(r"\{.*\}", resposta, re.DOTALL)
    lida = json.loads(m.group(0)) if m else {}
    if not isinstance(lida, dict) or not lida.get("objeto") or not lida.get("solucao") or not isinstance(lida.get("requisitos"), list):
        raise ValueError("a ficha veio incompleta")
    sabidos = _sabidos(fontes)

    def boas(v: Any) -> Any:      # a frase com número que ninguém informou sai das decisões, para não ir a todas as partes
        if isinstance(v, list):
            return [x for x in v if not _sabidos(FALTA.sub(" ", str(x))) - sabidos]
        return " ".join(x for x in re.split(r"(?<=[.;])\s+", str(v)) if not _sabidos(FALTA.sub(" ", x)) - sabidos)
    for chave in ("objeto", "solucao", "divisao", "julgamento", "comum", "mercado", "alternativas"):
        if lida.get(chave):
            lida[chave] = boas(lida[chave])

    def medida(nome: str, dita: str) -> str:
        dita = " ".join(str(dita).split()).rstrip(".")
        if not dita:
            return f"[FALTA: {nome}]"
        fora = _sabidos(FALTA.sub(" ", dita)) - sabidos
        return f"[FALTA: {nome}. Sugestão: {FALTA.sub('', dita).strip(' ,')}]" if fora else dita
    lida["requisitos"] = [{"exigencia": str(r["exigencia"]).rstrip("."), "medida": medida(str(r["exigencia"]).rstrip("."), r.get("medida") or ""), "confere": str(r.get("confere") or "").rstrip("."),
                           "origem": str(r.get("origem") or "")} for r in lida["requisitos"] if isinstance(r, dict) and r.get("exigencia")][:14]
    g = lida.get("garantia") if isinstance(lida.get("garantia"), dict) else {}
    lida["garantia"] = {"medida": medida("o prazo de garantia", g.get("medida") or ""), "origem": str(g.get("origem") or "")}
    return lida


def em_linhas(ficha: Mapping[str, Any]) -> list[str]:
    """A ficha como as partes a leem."""
    d = ficha.get("decide") or {}
    saem = [f"{r['texto']} (origem: {r['origem']})" for r in ficha["regras"].values()]
    if d.get("garantia"):
        saem.append(f"Garantia: {d['garantia']['medida']}, contada do recebimento definitivo. (origem: {d['garantia']['origem'] or 'usual'})")
    a = d.get("amostra") or {}
    saem.append(f"Amostra: exigida da primeira colocada, porque {a.get('motivo')} Teste: {a.get('teste')}. Prazo e local: [FALTA: o prazo e o local de entrega da amostra. Sugestão: 5 dias úteis]."
                if a.get("exige") else "Amostra: não é exigida.")
    for r in d.get("requisitos") or []:
        saem.append(f"Requisito: {r['exigencia']}. Medida: {r['medida']}. Como se confere: {r['confere'] or 'na entrega'}. (origem: {r['origem'] or 'usual'})")
    for chave, nome in (("objeto", "Objeto"), ("solucao", "Solução escolhida"), ("comum", "Bem ou serviço comum"), ("mercado", "Mercado"), ("divisao", "Divisão"), ("julgamento", "Julgamento")):
        if d.get(chave):
            saem.append(f"{nome}: {d[chave]}")
    if d.get("alternativas"):
        saem.append("Alternativas estudadas: " + " ".join(str(x).rstrip(".") + "." for x in d["alternativas"]))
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
    if re.search(r"(?:recebimento provisorio|provisoriamente)[^.;]{0,60}\b(?:pel[oa]|d[oa]|ao)s? gestor|gestor\w*[^.;]{0,50}(?:recebimento provisorio|provisoriamente)", s) and "fisca" not in s:
        saem.append(r["provisorio"]["texto"])
    if re.search(r"\bpagamento\b[^.;]{0,140}\bdias\b[^.;]{0,40}(?:contad\w+|a partir|apos|depois)[^.;]{0,40}(?:atest\w+|recebimento|liquidac\w+)", s) and "nota" not in s:
        saem.append(r["pagamento"]["texto"])
    garantia = ((ficha.get("decide") or {}).get("garantia") or {}).get("medida", "")
    for qual, padrao in PRAZOS.items():
        certo = simples(garantia if qual == "garantia" else r[qual]["texto"])
        m = re.search(padrao, s)
        outra = qual == "garantia" and re.search(r"garantia (?:da|de) (?:proposta|execucao)|contratual", s)
        if m and certo and not outra and not re.search(rf"\b0*{int(m.group(1))}\b[^,.]*{m.group(2)[:4]}", certo):
            saem.append(r[qual]["texto"] if qual != "garantia" else f"A garantia é de {garantia}, contada do recebimento definitivo.")
    if "multa" in s:
        certos = {n for k, x in r.items() if k.startswith("multa_") for n in re.findall(r"(\d+(?:,\d+)?)%", x["texto"])} | {"0,5", "30"}
        if (set(re.findall(r"(\d+(?:,\d+)?)\s*(?:\([^)]*\)\s*)?%", s)) - certos) or re.search(r"multa[^.;]{0,120}(?:dentro dos limites|limites previstos|nos termos da lei|percentual (?:previsto|definido|fixado))", s):
            saem.append("Os percentuais da multa são os da ficha: " + " ".join(x["texto"] for k, x in r.items() if k.startswith("multa_")))
    if (chave in COM_EXIGENCIA or not chave) and (m := VAGAS.search(s)):
        saem.append(f'"{m.group(0)}" não tem medida: use a medida da ficha, a norma ou o teste, ou abra o campo com o nome do que falta')
    for campo in ficha.get("em_aberto") or []:
        nomes = {p[:6] for p in re.findall(r"[a-z]{6,}", simples(campo))}
        if re.search(r"\b(?:constam?|demonstrad\w+|comprovad\w+|detalhad\w+)\b[^.;]{0,80}(?:estudo|parte \d)", s) and nomes.intersection(p[:6] for p in re.findall(r"[a-z]{6,}", s)):
            saem.append(f"no estudo este dado está em aberto ({campo}), e não dá para dizer que ele consta de lá")
            break
    return saem


def comparar(textos: Mapping[str, str], ficha: Mapping[str, Any]) -> list[dict[str, str]]:
    """No fim, cada frase dos documentos contra a ficha: o que ainda ficou diferente."""
    return [{"onde": onde, "trecho": f.strip()[:300], "ficha": c} for onde, texto in textos.items() for f in re.split(r"(?<=[.;])\s+|\n", texto) if f.strip() for c in contradiz(f, ficha)]
