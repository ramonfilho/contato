"""Lê qualquer documento de compra pronto e diz quais dos 22 problemas repetidos aparecem nele, com o trecho e o que escrever no lugar.

A lista é a da segunda leitura dos 24 documentos, de 27/12/2026, em que nenhum foi assinado. Entrada: as partes do documento, como o banco as guarda (chave, título, texto, quadros e avisos),
ou um texto corrido (partes_do_texto). A ficha, o pedido e o outro documento da compra são opcionais, e cada um que chega deixa a leitura mais certa. Processamento: um teste por problema, por
programa, sem modelo. Saída: uma lista de Vicio. Com `certo`, o programa sabe o que escrever, e a frase vai para a correção. Sem ele, a pessoa vê o aviso com o lugar.
Quem usa: contato/redator_fim.py, em todo documento, antes de a pessoa ver. À mão: python -m contato.redator_vicios arquivo.txt [o outro documento.txt]. Como se prova: tests/test_redator_vicios.py."""
from __future__ import annotations

import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from contato import redator_fala, redator_posicoes, regras_por_tipo
from contato.redator_conferencia import _NORMA_TECNICA, simples
from contato.redator_leitura import _ABREVIADAS, _em_frases

NOMES = {1: "regra do objeto vaga ou vencida", 2: "falta a medida que forma o preço", 3: "dotação dada como confirmada", 4: "linha do plano dada como prevista", 5: "alerta do programa sem destino",
         6: "fato de outra compra", 7: "frase cortada deixou a seguinte solta", 8: "conta das quantidades em branco", 9: "estudo sem nenhum valor", 10: "documentos dizem o contrário um do outro",
         11: "garantia maior que a validade", 12: "serviço de 12 meses em contrato de 12", 13: "multa sem o piso da lei", 14: "serviço com regra de compra de produto", 15: "limite da microempresa vencido",
         16: "falta o lugar de assinar", 17: "equipe designada sem nomes", 18: "endereço da entrega em branco", 19: "frase fixa com erro", 20: "fala interna do programa", 21: "risco com o responsável trocado",
         22: "afirmação sem fonte"}
# norma revogada: (como o texto a cita, sem acento, qual vale). Quem achar outra põe aqui, com a fonte
REVOGADAS = ((r"portaria\s+(?:n\S*\s*)?18\b[^.;|]{0,50}(?:log|exercito|2006)", "Portaria COLOG 289/2026, do Exército"),)
_ORGAO = re.compile(r"\b(?:orgao|orgaos) (?:que regula\w*|regulador\w*|competente|fiscalizador\w*)\b")
_COM_NOME = re.compile(r"\b(?:anvisa|mapa|ministerio|inmetro|exercito|marinha|ibama|anatel|anp|crea|cft|crm|crmv|crbm|corpo de bombeiros|vigilancia sanitaria|conselho regional|capitania|receita|secretaria)\b")
_DISPENSA = re.compile(r"\b(?:dispensa|nao (?:pede|exige|precisa de|depende de|requer))\b[^.;|]{0,50}\b(?:autorizacao|licenca|registro|chancela|alvara|homologacao)\b")
_DECLARA = re.compile(r"\b(?:fabricante|rotulo|ficha tecnica|proposta|licitante|contratada|empresa)\b[^.;|]{0,40}\bdeclar\w+|\bdeclarad\w+ (?:pel[oa]|n[oa])s? (?:propri[oa] )?(?:fabricante|proposta|rotulo|ficha|licitante|contratada)")
_ADIADA = re.compile(r"\bcabe (?:a|ao) (?:licitante|contratada|empresa)[^.;|]{0,30}\b(?:dimensionar|definir|escolher|fixar)|\b(?:sera|serao|seguira|seguirao)[^.;|]{0,40}\b(?:definid\w+ (?:pel|n|em |conforme)|o cronograma do plano|o plano aprovado)|"
                     r"\be nao por um numero fixo|\bcobre todas as|\bdefinid\w+ na proposta|\b(?:quantidade|numero) (?:sera |que )?(?:definid|dimensionad)\w+ (?:pel[oa]|n[oa])")
_FONTE = re.compile(r"\bpncp\b|\bpainel de precos|\bcompras? (?:n\S* )?\d|\bhttps?:|\b(?:segundo|de acordo com) (?:o|a|os|as) (?!estudo|este)\w+|\b\d+ (?:compras|editais|fornecedor\w+|fabricantes|empresas|contratos|orgaos)\b|\bconsulta de \d|"
                    r"\b(?:lei|decreto|portaria|resolucao|rdc|norma)\b[^.;]{0,20}\d|\bpedido da secretaria\b|\ba secretaria (?:informou|registrou|pediu)")
_MERCADO = re.compile(r"\b(?:ha|existem?|encontra\w*|conta com|dispoe de)\b[^.;|]{0,40}\b(?:varios|diversos|poucos|muitos|inumeros|ampl\w+|restrit\w+|reduzid\w+|numero \w+)\b[^.;|]{0,60}\b(?:fornecedor\w*|fabricantes?|empresas?|prestador\w*|organizadora\w*|provedor\w*|marcas?|mercado)\b|"
                      r"\b(?:varios|diversos|poucos|muitos|inumeros)\b (?:\w+ ){0,3}(?:fornecedor\w*|fabricantes?|empresas?|prestador\w*|organizadora\w*|provedor\w*|marcas)\b|\bmercado\b[^.;|]{0,40}\b(?:ampl\w+|restrit\w+|concorrid\w+|competitiv\w+|especializad\w+|consolidad\w+|pequeno|oferece|dispoe|conta com)\b|"
                      r"\bpraticas? (?:usua\w+|comu\w+|corrente\w*|de mercado)\b|\b(?:usua\w+|comu\w+) (?:no mercado|dos fabricantes|entre (?:os )?fabricantes)|\bdisponive\w+ no mercado\b|\bpor varias empresas\b")
_PASSADO = re.compile(r"\bnos ultimos (?:anos|meses)\b|\bhistoricamente\b|\btradicionalmente\b|\bcada vez mais\b|\bdemanda (?:crescente|reprimida)\b|\btem aumentado\b|\bvem (?:aumentando|crescendo)\b|\bfrequentemente\b|\bcostuma\w* (?:falhar|atrasar|quebrar|ocorrer)|"
                      r"\bque a urgencia exige\b|\bja (?:ocorreram|houve|foram registrad\w+)\b|\ba experiencia (?:mostra|demonstra|da secretaria)\b")
_OUTRA_COMPRA = re.compile(r"\b(?:compra|contratacao|licitacao|contrato|pregao) anterior\w*\b|\bultima (?:compra|contratacao|licitacao)\b")
_SOLTA = re.compile(r"^(?:fara o mesmo|o mesmo vale|a classificacao e compativel|essa escolha|esse teor|esse numero|esses valores)\b")
_DO_MUNICIPIO = re.compile(r"^(?:acompanhar|fiscalizar|conferir|recusar|rejeitar|pesar|multar|aplicar|verificar|exigir|designar|vistoriar|inspecionar|cobrar|notificar|prever no (?:termo|edital)|definir|convocar|checar|testar a|receber)")
_FIXAS = ((r"14\.1333", "Lei 14.133/2021, sem o número a mais"), (r"firma reconhecida", "sem firma reconhecida (Lei 14.133/2021, art. 12, V)"),
          (r"inciso viii do caput do art\.? 20\b(?![^.;]{0,30}decreto)", "inciso VIII do art. 20 do Decreto municipal 847/2023"), (r"[;,]\s*[.;,]|\.;|;\.", "uma pontuação só"))
_SERVICO_DE_PRODUTO = re.compile(r"conferencia sumaria|categoria material|modelo, tipo, fabricante|nota fiscal dos produtos|garantia dos servicos e aquel\w+ estabelecid\w+|transporte dos produtos|catalogo do produto|folheto")
_VIDA = re.compile(r"\bvalidade\b")
_COM_TETO = re.compile(r"\bate (?:as |os |o limite de |a quantidade de )?\d|\b(?:participacao|valor estimado|preco)\b")          # a ordem diz quando, e o contrato já diz até quanto
_DECLARADA_COM_NUMERO = re.compile(r"\d[\d.,]*\s*(?:kg|g|ml|l|litros?|mm|cm|m|%|por cento|meses|dias|quilos?|quilogramas?)\b[^.;|]{0,40}\bdeclarad")
_POR_VEZ = re.compile(r"\bpor (?:ordem|feira|evento|vez|visita)|\bcada (?:ordem|feira|evento|visita)|\bde cada vez|\bvisitas?\b|\bpreventivas?\b")          # a exigência que diz quanto se pede de cada vez


@dataclass(frozen=True)
class Frase:
    chave: str
    parte: str
    texto: str
    celulas: tuple[str, ...] = ()        # a linha inteira, quando está numa tabela
    quadro: str = ""
    primeira: bool = False               # a que abre um parágrafo


@dataclass(frozen=True)
class Vicio:
    numero: int
    chave: str
    parte: str
    trecho: str
    porque: str
    certo: str = ""

    @property
    def nome(self) -> str:
        return NOMES[self.numero]


def partes_do_texto(texto: str) -> list[dict[str, Any]]:
    """Um documento em texto corrido, cortado nos títulos numerados em maiúsculas. A linha com barras é de tabela, e o aviso da tela não é documento."""
    partes: list[dict[str, Any]] = [{"chave": "", "titulo": "", "texto": "", "quadros": [], "avisos": []}]
    for bloco in re.split(r"\n\s*\n", texto):
        if m := re.match(r"\s*\d{1,2}\.\s+([A-ZÀ-Ý][A-ZÀ-Ý0-9 ,./()ºª-]{3,})\s*$", bloco):
            partes.append({"chave": "", "titulo": m.group(1), "texto": "", "quadros": [], "avisos": []})
        elif " | " in bloco:
            linhas = [l.split(" | ") for l in bloco.split("\n") if " | " in l]
            partes[-1]["quadros"].append({"titulo": bloco.split("\n")[0], "cabeca": linhas[0], "linhas": linhas[1:]})
        elif not bloco.lstrip().startswith("[Ao lado do texto"):
            partes[-1]["texto"] += "\n\n" + bloco
    return [p for p in partes if p["texto"].strip() or p["quadros"]]


_COLADAS = (re.compile(r"\b[a-zà-ý]+[A-ZÀ-Ý][\wà-ý]*"), re.compile(r"[a-zà-ý]{2,}[.;:!?][A-Za-zÀ-ý][a-zà-ý]*"), re.compile(r"([A-Za-zÀ-ý]{2,})\. (?=[a-zà-ý]{2,})"))
_SIGLAS = re.compile(r"d[BA]+|k[WVA]+h?|m[ALVW]h?|pH|kN|eSocial|gov|com|www|https?", re.IGNORECASE)
_ENDERECO = re.compile(r"https?:|www\.|@|\.(?:gov|com|br|org|pdf|digital|php)\b")


def pedacos_soltos(texto: str) -> list[str]:
    """A frase cortada no meio e colada na outra: "conforme o mA assistência técnica", "da contratação.atação.", "12 meses. meses.". A sigla, o endereço da internet e a abreviatura não contam."""
    saem = []
    for padrao in _COLADAS:
        for m in padrao.finditer(texto):
            perto = re.search(r"\S*$", texto[:m.start()]).group(0) + re.match(r"\S*", texto[m.start():]).group(0)  # type: ignore[union-attr]
            sigla = _SIGLAS.fullmatch(m.group(0)) and not re.search(r"\b(?:o|a|os|as|do|da|no|na|um|uma) $", texto[:m.start()])
            abreviada = m.lastindex and _ABREVIADAS.search(m.group(1) + ".")
            if not sigla and not abreviada and not _ENDERECO.search(perto):
                saem.append(texto[max(0, m.start() - 40):m.end() + 25].strip())
    return saem


def usa_o_dado(dado: str, texto: str) -> bool:
    """O texto usa o dado que a ficha recusou? Com código ou número grande, basta ele. Sem número, vale o pedaço como está nos fatos."""
    d, s = simples(dado), simples(texto)
    if m := re.search(r"\blinha (\d+)\b", d):
        return bool(re.search(rf"\blinha\s+{m.group(1)}(?!\d)", s))
    codigos = [c for c in re.findall(r"\d{4}\.\d\d\.\d{3}[\d.]*\d|\d{4,}(?:[./-]\d+)*", d) if not re.fullmatch(r"(?:19|20)\d\d", c)]          # o ano sozinho está em toda lei
    return any(re.search(rf"(?<![\d.]){re.escape(c)}(?!\d)", s) for c in codigos) if codigos else len(d) >= 12 and d.strip(" .") in s


def frases(partes: Sequence[Mapping[str, Any]]) -> Iterator[Frase]:
    for p in partes:
        for paragrafo in (x for x in str(p.get("texto") or "").split("\n") if x.strip()):
            for n, (a, b) in enumerate(_em_frases(paragrafo, 0)):
                yield Frase(p.get("chave") or "", p["titulo"], paragrafo[a:b].strip(), primeira=n == 0)
        for q in p.get("quadros") or []:
            for l in q["linhas"]:
                yield Frase(p.get("chave") or "", p["titulo"], " | ".join(map(str, l)), tuple(map(str, l)), q.get("titulo") or "")


def natureza_do(todas: Sequence[Frase]) -> str:
    """bem ou serviço, pelo que o documento mais diz, quando quem chama não sabe."""
    corrido = simples(" ".join(f.texto for f in todas))
    return "servico" if len(re.findall(r"ordem de servico|execucao do servico|prestacao d|servico recusado", corrido)) > len(re.findall(r"ordem de fornecimento|item recusado|produto recusado|entrega do", corrido)) else "material"


def ler(partes: Sequence[Mapping[str, Any]], *, tipo: str, natureza: str = "", ficha: Mapping[str, Any] | None = None, compra: Mapping[str, Any] | None = None,
        outro: Sequence[Mapping[str, Any]] = (), ano: int | None = None) -> list[Vicio]:
    """Todos os problemas repetidos que o documento tem. `outro` é o estudo, quando se lê o termo, e o contrário. `ano` é o da assinatura, e sem ele vale o do documento."""
    ano = ano or regras_por_tipo.data_do_documento(compra or {}).year
    todas, saem, ditos = list(frases(partes)), [], set()
    natureza = natureza or natureza_do(todas)
    corrido, servico, termo = simples(" \n ".join(f.texto for f in todas)), natureza == "servico", tipo == "termo_de_referencia"
    pedido = (compra or {}).get("pedido") or {}
    # o que a pessoa digitou no pedido vale como confirmado. O que o sistema sugeriu só vale quando ela confirma
    confirmado = {k: bool((pedido.get(k) or {}).get("confirmado") or (compra or {}).get(k)) for k in ("dotacao", "linha_do_plano")}

    def achar(numero: int, f: Frase | None, porque: str, certo: str = "", trecho: str = "") -> None:
        v = Vicio(numero, f.chave if f else "", f.parte if f else "", trecho or (f.texto if f else ""), porque, certo)
        if (numero, v.trecho) not in ditos:
            ditos.add((numero, v.trecho))
            saem.append(v)
    exigencias = [f for f in todas if f.quadro.startswith("Requisitos")]
    diz_quanto_por_vez = any(_POR_VEZ.search(simples(f.texto)) and re.search(r"\d", f.celulas[1]) for f in exigencias if len(f.celulas) > 1)
    for f in todas:
        s = simples(f.texto)
        # 1 a 4: a regra do objeto, a medida, a dotação e o plano
        if _ORGAO.search(s) and not _COM_NOME.search(s):
            achar(1, f, "não diz qual é o órgão", "Escreva o nome do órgão e o artigo da norma. Se os fatos não os trazem, tire a exigência.")
        if re.search(r"\bnormas? tecnicas?\b[^.;|]{0,30}\b(?:em vigor|vigentes?|aplicave\w+|brasileiras?|pertinentes?)\b", s) and "contab" not in s and not _NORMA_TECNICA.search(f.texto):
            achar(1, f, "cita norma técnica sem dizer qual", "Escreva a norma com o número, se os fatos a trazem, ou o limite que se mede no lugar dela.")
        for padrao, vale in REVOGADAS:
            if re.search(padrao, s):
                achar(1, f, f"a norma foi revogada, e a que vale é a {vale}", f"Troque a norma revogada pela {vale}.")
        if _DISPENSA.search(s) and not re.search(r"\b(?:lei|decreto|portaria|resolucao|rdc|instrucao)\b[^.;]{0,25}\d", s):
            achar(1, f, "diz que não precisa de autorização e não cita a norma", "Cite a norma que dispensa, se os fatos a trazem, ou tire a afirmação.")
        medida = simples(f.celulas[1]) if f in exigencias and len(f.celulas) > 1 else ""
        if _DECLARA.search(s) and not (medida and re.search(r"\d", medida)) and not re.search(r"\bdeclaracao\b", s) and not _DECLARADA_COM_NUMERO.search(s) and (f.quadro == "" or medida):
            achar(2, f, "a medida é a que o fabricante ou a empresa declarar, e qualquer valor serve", "Escreva o mínimo ou o máximo que a ficha traz para esta exigência.")
        elif _ADIADA.search(s) and not _COM_TETO.search(s) and not diz_quanto_por_vez:
            achar(2, f, "a quantidade que forma o preço fica para depois do contrato", "Escreva a quantidade que a ficha traz.")
        elif medida and not re.search(r"\d", medida) and re.search(r"\b(?:menos|reducao|alivio|compative\w+(?! com [ao]s? (?:modelo|marca|aparelho|equipamento|cadeira|elevador))|adequad\w+|suficiente|comprovad\w+)\b", medida):
            achar(2, f, "a exigência não tem número", "Escreva o mínimo ou o máximo que a ficha traz para esta exigência.")
        if not confirmado["dotacao"] and re.search(r"\bconfirmad\w+ pela ccoaf|\bconfirmacao da ccoaf|\bccoaf (?:ja )?confirm\w+|\bcabe na dotacao|\bha (?:saldo|disponibilidade)|\bdotacao\b[^.;]{0,60}\bconfirmad\w+", s):
            achar(3, f, "ninguém confirmou a dotação", "Escreva que a dotação é a indicada pela secretaria, a confirmar pela CCOAF antes da reserva, sem falar em saldo.")
        if not confirmado["linha_do_plano"] and re.search(r"\blinhas? \d+[^.;]{0,80}\bplano\b|\bplano\b[^.;]{0,80}\blinha \d+|\b(?:prevista|consta|incluida|contemplada)\b[^.;]{0,60}\bplano (?:anual|de contratac)", s) and not re.search(r"\bnao (?:consta|esta prevista)", s):
            achar(4, f, "a linha do plano é sugestão, e ninguém a confirmou", "Diga que a linha é a indicada, a confirmar, ou que a compra não consta do plano e segue com a aprovação do secretário de Planejamento (Decreto 1.316/2024, art. 14).")
        # 6, 7, 8, 17 e 18: a outra compra, a frase solta e os campos
        if _OUTRA_COMPRA.search(s) and not re.search(r"\d{1,6}/20\d\d", s):
            achar(6, f, "fala de uma compra anterior sem o número dela", "Diga o número, o ano e a secretaria da compra anterior, se os fatos os trazem, ou tire a referência.")
        if f.primeira and _SOLTA.search(s) or (s.startswith("a classificacao e compativel") and not re.search(r"\d{2}\.\d{3}\.", corrido)):
            achar(7, f, "depende de uma frase que não está no texto", "Reescreva a frase para ela se entender sozinha.")
        if soltos := pedacos_soltos(" | ".join(f.celulas) if f.celulas else f.texto):
            achar(7, f, f'a frase está cortada no meio: "{soltos[0]}"', "Escreva a frase inteira, sem o pedaço de palavra que sobrou.")
        for campo in re.findall(r"\[falta:[^\]]*\]", s):
            if re.search(r"\bconta\b|calculo|quantidades?\b", campo):
                achar(8, f, "a conta das quantidades está em branco")
            elif "endereco" in campo:
                achar(18, f, "o endereço da entrega está em branco")
            elif re.search(r"equipe|integrantes", campo):
                achar(17, f, "os nomes da equipe estão em branco")
        # 14 a 16, 19 a 22
        if servico and (m := _SERVICO_DE_PRODUTO.search(s)):
            achar(14, f, f'"{m.group(0)}" é regra de compra de produto, e aqui é serviço', "Use a regra de serviço: termo detalhado no recebimento, categoria serviço e nota fiscal do serviço.")
        if ano >= 2027 and re.search(r"\b80\.000|participacao exclusiva\b[^.;]{0,90}\b(?:nao se aplica|ultrapassa|supera)", s):
            achar(15, f, "o limite de R$ 80 mil vale só até 31/12/2026 (Lei Complementar 238/2026)", "Use o limite que vale no ano da assinatura, com uma frase só: exclusiva, com cota ou aberta.")
        if re.search(r"\bassina por (?:a|ordena)\b|entram aqui no dia da assinatura", s):
            achar(16, f, "a frase do lugar de assinar é recado do programa", "Ponha as linhas de nome, cargo e matrícula.")
        for padrao, vale in _FIXAS:
            if re.search(padrao, s):
                achar(19, f, "frase fixa da prefeitura com erro", f"O certo: {vale}.")
        if dita := redator_fala.achar(f.texto) or re.findall(r"medida pela prova", f.texto) or (f.celulas and simples(f.celulas[-1]) == "pedido da secretaria" and ["pedido da secretaria"]):
            achar(20, f, f'"{dita[0]}" é fala do programa', redator_fala.em_portugues(f.texto) if not f.celulas else "Tire a coluna da origem do documento.")
        if len(f.celulas) > 2 and re.search(r"\b(?:risco|probabilidade|impacto|responde)", simples(f.quadro + f.parte)):
            quem, acoes = simples(f.celulas[-1]), [c for c in map(simples, f.celulas[1:-1]) if _DO_MUNICIPIO.search(c)]
            if re.search(r"^(?:a )?(?:contratada|fornecedor\w*|empresa)\s*\.?$", quem) and acoes:
                achar(21, f, "quem confere, recusa e multa é o Município", "Troque o responsável desta linha para o Município (gestor ou fiscal).")
        if (_MERCADO.search(s) or _PASSADO.search(s)) and not _FONTE.search(s) and not f.celulas and not re.search(r"\b(?:fossem?|se houver|quando houver|passaria\w*|teria\w*|precisaria\w*|exigiria\w*|poderia\w*)\b", s):
            achar(22, f, "afirma sobre o mercado, a necessidade ou o passado e não diz de onde", "Cite de onde saiu, com número e data, se os fatos trazem. Se não trazem, tire a afirmação e deixe só o que a compra decide.")
    # os do documento inteiro
    if not termo and not re.search(r"r\$ ?\d", corrido) and "preco a tres empresas" not in corrido:          # sem compra pública parecida, a cotação entra como anexo do estudo
        achar(9, next((f for f in todas if f.chave == "valor_estimado" or "pesquisa de precos" in simples(f.texto)), None), "o estudo não tem nenhum valor em reais (Lei 14.133/2021, art. 18, § 2º)")
    if termo and "multa" in corrido and not re.search(r"0,5 ?%[^.;]{0,60}(?:contrat|minim|pis)|nao (?:sera )?inferior a 0,5|1\.?998/2026", corrido):
        achar(13, next((f for f in todas if "multa" in simples(f.texto) and "%" in f.texto), None), "a multa não diz o piso de 0,5% do contrato (Lei 14.133/2021, art. 156, § 3º) nem cita o Decreto 1.998/2026")
    if termo and not any(re.search(r"assinatur|elaborac|responsave", simples(p["titulo"])) for p in partes):
        achar(16, next(reversed(todas), None), "o termo acaba sem o lugar de assinar, a data e o de acordo do ordenador", trecho="(o fim do documento)")
    if re.search(r"designada neste processo|equipe de planejamento[^.;]{0,120}designad", corrido) and any(v.numero == 17 for v in saem):
        achar(17, next((f for f in todas if "designada" in simples(f.texto)), None), "diz que a equipe já foi designada, e os nomes estão em branco", "Tire a palavra designada enquanto os nomes não existem.")
    garante = next((f for f in todas if re.search(r"\bgarantia\b[^.;]{0,90}\b(?:12|24|36) (?:\([^)]*\) )?meses", simples(f.texto)) and "contrat" not in simples(f.texto)[:20]), None)
    if not servico and garante and re.search(r"\bvalidade\b[^.;|]{0,80}\b(?:meses|%|por cento|metade|dois tercos)|\bprazo de validade\b|\bvalidade (?:minima|na entrega|impressa)", corrido) and not re.search(r"garantia[^.;]{0,80}(?:ate o fim da validade|validade impressa|limitada a validade)|nunca depois da validade|ate essa data, quando ela vem antes", corrido):
        achar(11, garante, "a garantia pode passar da validade do produto", "Em produto que vence, a garantia vai até a validade impressa na embalagem.")
    if servico and re.search(r"\b12 (?:\([^)]*\) )?meses\b[^.;]{0,120}\bordem de servico|\bordem de servico\b[^.;]{0,160}\b12 (?:\([^)]*\) )?meses", corrido) and re.search(r"vigencia[^.;]{0,80}\b12 (?:\([^)]*\) )?meses[^.;]{0,60}assinatura", corrido):
        achar(12, next(f for f in todas if re.search(r"ordem de servico", simples(f.texto)) and "12" in f.texto) if any("ordem de servico" in simples(f.texto) and "12" in f.texto for f in todas) else None,
              "o serviço dura 12 meses a partir da ordem, e o contrato acaba 12 meses depois da assinatura", "Conte a vigência do contrato com folga para o início, o recebimento e o pagamento.")
    # 10: contra a ficha, contra o outro documento e contra ele mesmo
    aqui, la = [f.texto for f in todas if not f.celulas], [f.texto for f in frases(outro) if not f.celulas]
    por_texto = {f.texto: f for f in reversed(todas)}
    posicoes = redator_posicoes.decidir(ficha or {}, natureza, la if termo else aqui)
    for d in redator_posicoes.entre(aqui, la, posicoes):
        achar(10, por_texto.get(d["trecho"]), f"{d['nome']}: diz o contrário de \"{d['contra'][:160]}\"" if d["contra"] else f"{d['nome']}: foge da ficha", d["certo"])
    def pede_atestado(textos: Sequence[str]) -> str | None:
        return next((x for x in textos if re.search(r"\b(?:apresent\w+|exig\w+|comprov\w+)\b[^.;]{0,60}\batestado", simples(x))), None)
    def na_tabela(quem: Iterator[Frase] | Sequence[Frase]) -> bool:          # a linha do quadro de requisitos também pede
        return any(f.celulas and "atestado" in simples(f.celulas[0]) for f in quem)
    if aqui and la and bool(pede_atestado(aqui) or na_tabela(todas)) != bool(pede_atestado(la) or na_tabela(frases(outro))):       # quem não o pede pode calar, em vez de dispensar
        quem = por_texto.get(pede_atestado(aqui) or "") or next((f for f in todas if "habilitac" in simples(f.parte + f.texto)), None)
        achar(10, quem, "um documento pede atestado de experiência, e o outro não", posicoes["atestado"]["certo"])
    longa = re.search(r"\b(?:6\d|7\d|8\d|9\d|1\d\d) (?:\([^)]*\) )?dias\b[^.;]{0,60}\b(?:ordem de fornecimento|entrega)|\bsob (?:encomenda|medida)\b|\bentrega\b[^.;]{0,60}\b(?:6\d|7\d|8\d|9\d|1\d\d) (?:\([^)]*\) )?dias", corrido)
    if longa or (servico and re.search(r"\bplanto(?:es|nista)|\bescala de (?:plantao|trabalho|servico|revezamento)", corrido)):
        for f in todas:
            if re.search(r"\b(?:tro(?:ca|que)\w*|substitu\w+|refeit\w+|corrig\w+)\b[^.;]{0,120}\b(?:3|5) (?:\([^)]*\) )?dias uteis", simples(f.texto)):
                achar(10, f, "o prazo da troca não cabe nesta compra: " + ("a entrega leva mais de 60 dias" if longa else "o serviço tem hora marcada"),
                      "A troca leva no máximo o prazo da entrega." if longa else "A falta no plantão é coberta em horas, e não em dias.")
    if termo and any("sigilos" in simples(f.texto) for f in todas) and any(f.quadro.startswith("Valor estimado") for f in todas):
        achar(10, next(f for f in todas if "sigilos" in simples(f.texto)), "diz que o preço é sigiloso, e a tabela ao lado mostra cada preço", redator_posicoes.POR_CHAVE["sigilo"].certo["publico"])
    for p in partes:
        for a in p.get("avisos") or []:
            if a["porque"].startswith("O sistema tirou: a frase"):
                achar(7, None, "o filtro tirou esta frase, e ela pode estar certa", trecho=a["trecho"])
    # 5: o que a ficha anotou e ficou sem destino: o dado recusado que o texto usa, e o documento da secretaria de que ninguém avisou
    avisados, d = simples(" ".join(a["porque"] + " " + a["trecho"] for p in partes for a in p.get("avisos") or [])), (ficha or {}).get("decide") or {}
    for x in d.get("recusados") or []:
        if f := next((f for f in todas if usa_o_dado(x["dado"], f.texto)), None):
            achar(5, f, f"usa um dado que a ficha recusou: {x['porque']}", "Escreva sem usar esse dado.")
    if d.get("junta") and simples(d["junta"])[:60] not in avisados:
        achar(5, None, "a empresa precisa deste documento para cotar, e ninguém pediu para a secretaria juntar", trecho=d["junta"])
    for a in [] if "recusados" in d else d.get("alertas") or []:          # a ficha guardada antes de 27/12/2026
        if simples(str(a))[:60] not in avisados:
            achar(5, None, "o programa anotou e não avisou", trecho=str(a))
    return saem


if __name__ == "__main__":
    from pathlib import Path
    lidos = [Path(a).read_text(encoding="utf-8") for a in sys.argv[1:3]]
    for v in ler(partes_do_texto(lidos[0]), tipo="termo_de_referencia" if "TERMO" in sys.argv[1].upper() else "estudo_tecnico", outro=partes_do_texto(lidos[1]) if lidos[1:] else ()):
        print(f"{v.numero}. {v.nome} | {v.parte} | {v.trecho[:160]} | {v.porque}")
