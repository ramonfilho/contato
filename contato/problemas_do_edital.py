"""Os 27 problemas da terceira leitura, procurados em qualquer edital pronto (27/12/2026).

Para que serve: a pessoa aperta um botão e o texto sai conferido. Cada pergunta desta lista é um erro que duas leituras feitas por gente acharam em oito editais.
Entrada: o edital e a minuta do contrato, como texto corrido (o arquivo que o sistema grava, ou o edital publicado) ou como as partes gravadas ({chave, titulo, texto, quadros}).
O que acontece: 1- o texto é repartido em três lugares: o corpo do edital, o termo de referência (Anexo I) e a minuta; 2- cada pergunta procura o seu erro, e compara um lugar com o
outro quando o erro é uma contradição; 3- o que ela acha sai com o número do problema, o lugar e o trecho.
Saída: a lista dos achados, na ordem dos números. Quem usa: contato/edital.py, que passa a lista em todo edital que escreve, e scripts/edital/procura_os_27.py.
Como se prova: tests/test_problemas_do_edital.py, com a frase errada e a certa de cada um.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contato.redator_conferencia import simples

CORPO, TERMO, MINUTA = "edital", "termo", "minuta"
NOMES = {1: "o prazo de entrega sai errado", 2: "a habilitação contraria o termo", 3: "quem pode disputar sai errado", 4: "o edital cria uma regra que o termo nega", 5: "a exigência técnica contraria a norma ou fica em aberto",
         6: "a medida que decide fica por conta do fabricante", 7: "o endereço da entrega sai em branco", 8: "a capa sai com campo em branco", 9: "a dotação é de outra finalidade", 10: "o documento que vai com a proposta fica escondido",
         11: "a conta da quantidade fica por fazer", 12: "o plano anual citado é de outro ano", 13: "há recado do sistema no documento", 14: "a multa de atraso contraria o decreto municipal", 15: "a multa fica abaixo do piso da lei",
         16: "o recebimento provisório sai sumário em serviço", 17: "a extinção é de outro tipo de contrato", 18: "a habilitação é pedida em dois momentos", 19: "a mesma certidão tem dois prazos", 20: "a pequena empresa perde um direito",
         21: "a amostra não diz onde entregar nem quem analisa", 22: "a planilha de custos é exigida sem modelo", 23: "o texto pede firma reconhecida em cartório", 24: "um endereço de consulta não abre",
         25: "sobra texto de outro tipo de compra", 26: "o preço é público no edital e sigiloso no termo", 27: "erro pequeno de escrita"}
# Os endereços que não abriram no teste de 27/12/2026, com o que vale no lugar. scripts/edital/testa_os_enderecos.py faz o teste outra vez.
NAO_ABREM = ("portaldatransparencia.gov.br/ceis", "contas.tcu.gov.br/ords/f?p=1660", "ww3.contagem.mg.gov.br/cadimp", "portaldoempreendedor.gov.br", "www.portaltransparencia.gov.br/ceis")
REVOGADAS = {r"portaria (?:n\S* ?)?18 ?[-–]? ?d ?log": "a Portaria COLOG 289/2026 revogou a Portaria 18 DLOG", r"nij[- ]?(?:standard)?[- ]?0101\.04": "a Portaria COLOG 289/2026 usa a NIJ 0101.06 e a 0101.07"}
_PRAZO = r"(\d{1,3}) ?(?:\([^)]{2,40}\) ?)?(dias? uteis|dias? corridos|dias?|horas?|mes(?:es)?)"
_DOCUMENTO = r"laudo|ficha tecnica|certificado|catalogo|registro|declaracao|planilha|manual|prospecto|bula|fispq|\bfds\b"
_UNIDADES = "quilograma|unidade|escola|pacote|plantao|mes|litro|metro|caixa|frasco|hora|servico|peca|par|kit|galao|diaria|conjunto|quilo|tonelada|rolo|saco"


@dataclass(frozen=True)
class Achado:
    numero: int
    onde: str              # edital, termo ou minuta
    trecho: str
    porque: str = ""

    def dados(self) -> dict[str, Any]:
        return {"numero": self.numero, "problema": NOMES[self.numero], "onde": self.onde, "trecho": self.trecho, "porque": self.porque}


@dataclass
class Documento:
    """O edital repartido. Cada lugar é uma lista de (o parágrafo como está, o parágrafo sem acento)."""
    lugares: dict[str, list[tuple[str, str]]]
    compra: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.tudo = {k: " \n ".join(s for _, s in v) for k, v in self.lugares.items()}
        self.capa = self.tudo[CORPO][:9000]
        self.rp = bool(re.search(r"registro de precos \|? ?sim|para registro de precos", self.capa))
        inicio = " ".join(s for _, s in self.lugares[TERMO][:14]) + self.capa[:2500]
        self.servico = bool(re.search(r"objeto: (?:a )?(?:contratacao de|prestacao|servico|execucao|locacao)|servicos? comum|servico continu", inicio)) and not re.search(r"objeto: (?:a |o )?(?:registro de precos para )?(?:futura e eventual )?(?:aquisicao|compra|fornecimento)", inicio)
        nega = re.search(r"nao (?:tem|possui|e|se trata de)[^.;]{0,50}continu", self.tudo[TERMO])
        self.continuo = not nega and bool(re.search(r"(?:natureza|servicos?|fornecimento|carater|prestacao)[^.;]{0,30}continu(?:o|a|ad[oa])", self.tudo[TERMO]))
        ano = re.search(r"abertura, no dia \d{1,2}(?:/\d{2}/| de \w+ de )(\d{4})", self.capa)
        self.ano = int(ano.group(1)) if ano else None

    def frases(self, *lugares: str) -> Iterator[tuple[str, str, str]]:
        for lugar in lugares or tuple(self.lugares):
            for bruto, _ in self.lugares.get(lugar, []):
                for f in re.split(r"(?<=[.;:])\s+(?=[A-ZÀ-Ý“\"])", bruto):
                    yield lugar, f, simples(f)


def _texto_em_paragrafos(texto: str) -> list[str]:
    return [t for x in re.split(r"\n\s*\n|\n(?=\s*(?:\d{1,2}(?:\.\d{1,3})+\.?|[a-z]\)|[-•])\s)|\n(?=[^\n]*\|)", texto) if (t := re.sub(r"\s+", " ", x).strip())]


def do_texto(edital: str, minuta: str = "", compra: Mapping[str, Any] | None = None) -> Documento:
    """O edital como texto corrido: o que o sistema grava, ou o publicado. O termo começa no Anexo I e vai até o Anexo II."""
    ps = _texto_em_paragrafos(edital)
    eh_termo = [bool(re.match(r"(?:\d{1,3}\. )?anexo i\b(?!, item)(?:(?!anexo i[iv]).){0,60}(?:termo de referencia)?$|\d{1,3}\. anexo i, item", simples(p))) and p.upper() == p for p in ps]
    de = next((n for n, x in enumerate(eh_termo) if x), len(ps))
    ate = next((n for n in range(de + 1, len(ps)) if re.match(r"(?:\d{1,3}\. )?anexo ii\b", simples(ps[n])) and ps[n][:20].upper() == ps[n][:20]), len(ps))
    return Documento({k: [(p, simples(p)) for p in v] for k, v in ((CORPO, ps[:de] + ps[ate:]), (TERMO, ps[de:ate]), (MINUTA, _texto_em_paragrafos(minuta)))}, compra or {})


def das_partes(edital: Sequence[Mapping[str, Any]], minuta: Sequence[Mapping[str, Any]] = (), compra: Mapping[str, Any] | None = None, prefixo_do_termo: str = "anexo_i_") -> Documento:
    """As partes gravadas. O termo é a parte do Anexo I, pela chave."""
    def linhas(p: Mapping[str, Any]) -> list[str]:
        return [str(p.get("titulo") or ""), *_texto_em_paragrafos(p.get("texto") or ""), *(" | ".join(str(c) for c in linha) for q in p.get("quadros") or [] for linha in (q["cabeca"], *q["linhas"]))]
    lugares: dict[str, list[str]] = {CORPO: [], TERMO: [], MINUTA: [x for p in minuta for x in linhas(p)]}
    for p in edital:
        lugares[TERMO if str(p.get("chave") or "").startswith(prefixo_do_termo) else CORPO] += linhas(p)
    return Documento({k: [(x, simples(x)) for x in v if x] for k, v in lugares.items()}, compra or {})


PERGUNTAS: dict[int, Callable[[Documento], Iterable[Achado]]] = {}


def pergunta(n: int) -> Callable[[Callable[[Documento], Iterable[Achado]]], Callable[[Documento], Iterable[Achado]]]:
    def guarda(f: Callable[[Documento], Iterable[Achado]]) -> Callable[[Documento], Iterable[Achado]]:
        PERGUNTAS[n] = f
        return f
    return guarda


def _acha(d: Documento, n: int, padrao: str, *lugares: str, menos: str = "", porque: str = "") -> Iterator[Achado]:
    for lugar, f, s in d.frases(*lugares):
        if re.search(padrao, s) and not (menos and re.search(menos, s)):
            yield Achado(n, lugar, f[:400], porque)


def _norma(m: re.Match[str]) -> tuple[str, str]:
    unidade = m.group(2)
    return m.group(1).lstrip("0"), "horas" if unidade.startswith("hora") else "meses" if unidade.startswith("mes") else "dias uteis" if "uteis" in unidade else "dias"


def prazos_de_entrega(d: Documento) -> set[tuple[str, str]]:
    """Os prazos que o termo dá à entrega ou ao começo do serviço. "Das 8 às 16 horas" é horário, e não prazo."""
    sai = set()
    for _, _, s in d.frases(TERMO):
        if re.search(r"entreg|fornec|execu|inici|instala", s):
            sai |= {_norma(m) for m in re.finditer(rf"(?<!as ){_PRAZO}", s)}
    return sai


@pergunta(1)
def _prazo(d: Documento) -> Iterator[Achado]:
    do_termo, pedido = prazos_de_entrega(d), re.search(_PRAZO, simples(str((d.compra.get("entrega") or {}).get("prazo") or "")))
    for lugar, f, s in d.frases(CORPO, MINUTA):
        for m in re.finditer(rf"o prazo e de {_PRAZO}|prazo de entrega \| {_PRAZO}", s):
            achado = _norma(re.search(_PRAZO, m.group(0)))
            if pedido and achado != _norma(pedido):
                yield Achado(1, lugar, f[:300], f"o pedido diz {pedido.group(0)}")
            elif not pedido and do_termo and achado not in do_termo:
                yield Achado(1, lugar, f[:300], "o termo não dá esse prazo à entrega")


_TECNICO = (r"registro (?:da (?:empresa|licitante|pessoa juridica)|no (?:conselho|crm|crea|cau|coren|mapa))|responsavel tecnico|atestados? de capacidade|(?:alvara|licenca) sanitari|autorizacao de funcionamento|certificado de registro no exercito")
_NAO_PEDE = r"nao (?:se |sera |serao |ha |havera )?(?:exig|ped|necess)\w*[^.;]{0,60}(?:qualificacao tecnica|atestado|documento tecnico)|(?:qualificacao tecnica|atestado)[^.;]{0,80}nao (?:se |sera |serao )?(?:exig|ped)|dispensa\w*[^.;]{0,40}(?:qualificacao tecnica|atestado)"


@pergunta(2)
def _habilitacao(d: Documento) -> Iterator[Achado]:
    pede = next((f for _, f, s in d.frases(TERMO) if re.search(_TECNICO, s) and re.search(r"habilita|licitante|empresa|apresent|compro", s) and not re.search(r"\bnao\b|\bsem\b|dispens", s)), None)
    nega = next((f for _, f, s in d.frases(TERMO) if re.search(_NAO_PEDE, s)), None)
    sem_economica = next((f for _, f, s in d.frases(TERMO) if re.search(r"nao[^.;]{0,60}economico[- ]financeir|economico[- ]financeir[^.;]{0,60}nao (?:se |sera )?(?:exig|ped)", s)), None)
    if pede:
        yield from _acha(d, 2, r"nao sera exigida documentacao de qualificacao tecnica", CORPO, porque=f"o termo pede: {pede[:200]}")
    if nega and not pede:
        yield from _acha(d, 2, r"documentos de qualificacao tecnica[^.;]{0,70}sao os (?:do|dos|da) ite", CORPO, porque=f"o termo diz: {nega[:200]}")
    if sem_economica:
        yield from _acha(d, 2, r"certidao negativa[^.;]{0,60}falencia|falencia[^.;]{0,80}(?:expedida|emitida)", CORPO, porque=f"o termo diz: {sem_economica[:200]}")


@pergunta(3)
def _participacao(d: Documento) -> Iterator[Achado]:
    nega = next((f for _, f, s in d.frases(TERMO) if re.search(r"(?:participacao|licitacao|disputa)[^.;]{0,60}nao (?:sera|e) exclusiv", s)), None)
    if nega and not re.search(r"(?:vale|prevalece) (?:o limite|a participacao|o)? ?(?:desta|esta) clausula", d.tudo[CORPO]):
        yield from _acha(d, 3, r"somente poderao participar microempresas", CORPO, porque=f"o termo diz: {nega[:200]}")
    yield from _acha(d, 3, r"de valor ate o limite da lei", CORPO, porque="falta o valor do limite e o ato que o fixou")
    motivo = re.search(r"art\. ?49|sem cota reservada, porque|nao ha cota reservada", d.tudo[CORPO] + d.tudo[TERMO])
    for bruto, s in d.lugares[CORPO]:
        m = re.search(r"\| ?([\d.]+)(?:,\d+)? [a-z]+[^|]*\|[^|]*\| ?r\$ ([\d.]+),\d\d ?\| ?ampla", s)
        if m and not motivo and not d.servico and int(m.group(1).replace(".", "")) >= 4 and "cota" not in s and int(m.group(2).replace(".", "")) > 80_000:
            yield Achado(3, CORPO, bruto[:300], "bem que se divide, acima do limite, sem a cota de até 25% e sem o motivo do art. 49")


@pergunta(4)
def _regra_criada(d: Documento) -> Iterator[Achado]:
    if not d.continuo:
        yield from _acha(d, 4, r"prorrogad\w+ sucessivamente|vigencia maxima de 10", CORPO, MINUTA, porque="o termo não diz que o serviço é contínuo (art. 107 da Lei 14.133)")
    unica = next((f for _, f, s in d.frases(TERMO) if re.search(r"nao serao aceitas entregas parciais|entrega unica|em parcela unica|\bsem parcelas\b|de uma (?:so )?vez", s)), None)
    if unica:
        yield from _acha(d, 4, r"entrega e parcelada|entregas? parcelad", CORPO, MINUTA, porque=f"o termo diz: {unica[:200]}")


@pergunta(5)
def _norma_do_termo(d: Documento) -> Iterator[Achado]:
    for padrao, porque in REVOGADAS.items():
        yield from _acha(d, 5, padrao, TERMO, CORPO, porque=porque)
    yield from _acha(d, 5, r"nao depende da autorizacao previa", TERMO, porque="a Portaria COLOG 289/2026, art. 48, § 2º, pede a autorização para o nível III-A")
    yield from _acha(d, 5, r"registro[^.;]{0,40}no orgao que regula|quando esse orgao o exigir", TERMO, porque="não diz que órgão é nem que norma pede o registro")
    yield from _acha(d, 5, r"citad[ao]s? pelo numero", TERMO, porque="o número da norma não aparece")


@pergunta(6)
def _medida_do_fabricante(d: Documento) -> Iterator[Achado]:
    yield from _acha(d, 6, r"que (?:a ficha tecnica d)?o fabricante declara|que a ficha tecnica[^.;]{0,30}declara|declarad[oa]s? (?:no rotulo|pelo fabricante|na ficha tecnica)|menos esforco na lombar", TERMO, porque="a empresa escolhe o número que decide a própria proposta")
    if not re.search(r"\d+(?:,\d+)? ?(?:mm|cm|milimetro|centimetro)[^.;]{0,120}(?:bloco|porta-isca)|(?:bloco|porta-isca)[^.;]{0,120}\d+(?:,\d+)? ?(?:mm|cm|milimetro|centimetro)", d.tudo[TERMO]):
        yield from _acha(d, 6, r"encaix\w+[^.;]{0,80}(?:porta-isca|haste)|(?:porta-isca|bloco)[^.;]{0,80}encaix\w+", TERMO, porque="o encaixe não tem medida")


@pergunta(7)
def _endereco(d: Documento) -> Iterator[Achado]:
    yield from _acha(d, 7, r"\[falta: [^\]]*endereco", porque="a Lei 14.133, art. 40, § 1º, II, pede o local no termo")


@pergunta(8)
def _capa(d: Documento) -> Iterator[Achado]:
    for lugar, f, s in d.frases(CORPO):
        for m in re.finditer(r"\[falta: (o numero d|o nome do pregoeiro|a dotacao|a data do orcamento)[^\]]*\]", s):
            yield Achado(8, lugar, f[:200], m.group(0))


_DOTACAO = re.compile(r"\b\d{3,4}\.\d{2}\.(\d{3})\.\d{4}\.\d{3,4}\.(\d)\.?(\d)\.?(\d{2})\.?(\d{2})")
ELEMENTOS = {"bem": ("30", "32", "52"), "servico": ("33", "34", "35", "36", "37", "39", "40", "48")}


@pergunta(9)
def _dotacao(d: Documento) -> Iterator[Achado]:
    tipo, assunto = "servico" if d.servico else "bem", d.tudo[TERMO]
    for lugar, f, s in d.frases():
        if m := _DOTACAO.search(s):
            if m.group(5) not in ELEMENTOS[tipo]:
                yield Achado(9, lugar, f[:260], f"o elemento {m.group(5)} não é de {'serviço' if d.servico else 'compra de bem'} (Portaria STN/SOF 163/2001)")
            if m.group(1) == "366" and not re.search(r"\beja\b[^.;]{0,60}(?:aluno|estudante|turma)|jovens e adultos[^.;]{0,60}(?:aluno|estudante|turma)", assunto):
                yield Achado(9, lugar, f[:260], "a subfunção 366 é de jovens e adultos (Portaria 42/1999)")
    dotacao = (d.compra.get("pedido") or {}).get("dotacao") or {}
    if dotacao and not dotacao.get("confirmado"):
        yield from _acha(d, 9, r"ccoaf[^.;]{0,40}confirm(?:a|ou)\b|confirmad\w+ pela ccoaf", TERMO, porque="a dotação do pedido ainda é uma sugestão")


def _com_a_proposta(d: Documento) -> list[tuple[str, str]]:
    """(o documento, a frase) de cada papel que o termo manda junto com a proposta."""
    sai = []
    for _, f, s in d.frases(TERMO):
        if re.search(r"(?:entreg|apresent|envi|acompanh|junt|anex)\w*[^.;]{0,70}(?:com|a|da) (?:a )?proposta", s) and not re.search(r"\bnao\b[^.;]{0,30}(?:exig|apresent|envi)|modelo de proposta", s):
            sai += [(x, f) for x in dict.fromkeys(re.findall(_DOCUMENTO, s))]
    return sai


@pergunta(10)
def _proposta(d: Documento) -> Iterator[Achado]:
    yield from _acha(d, 10, r"os da secao .{0,3}apresentacao da proposta e dos documentos de habilitacao", CORPO, porque="a seção apontada não diz que documentos são")
    faltam = {x: f for x, f in _com_a_proposta(d) if x not in d.tudo[CORPO]}
    for x, f in faltam.items():
        yield Achado(10, CORPO, f[:300], f"o edital não fala deste documento: {x}")


@pergunta(11)
def _conta(d: Documento) -> Iterator[Achado]:
    yield from _acha(d, 11, r"\bse houver, a quantidade sera|quantidade[^.;]{0,90}deve(?:m)? (?:corresponder|equivaler)|elas devem equivaler|desse consumo devem ser descontad|a quantidade sera (?:reduzida|ajustada|revista|conferida)|antes da (?:publicacao|licitacao)[^.;]{0,80}(?:confer|confirm|levant|informa)\w*|(?:falta|precisa|deve\w*) (?:conferir|confirmar|levantar|informar)[^.;]{0,60}(?:quantidade|numero de|quantos)|a secretaria (?:confere|confirma|informa|levanta)[^.;]{0,80}(?:quantidade|numero de|quantos|consumo|estoque)", TERMO,
                     porque="a conta da quantidade ficou para depois")


@pergunta(12)
def _plano(d: Documento) -> Iterator[Achado]:
    if d.ano:
        for lugar, f, s in d.frases(TERMO, CORPO):
            if m := re.search(r"plano (?:de contratac(?:oes|ao) anual|anual de contratac(?:oes|ao))[^.;]{0,30}?(20\d\d)", s):
                if int(m.group(1)) != d.ano:
                    yield Achado(12, lugar, f[:300], f"a compra é de {d.ano}")


@pergunta(13)
def _recado(d: Documento) -> Iterator[Achado]:
    yield from _acha(d, 13, r"entra(?:m)? aqui no dia|escreva (?:assim|aqui)|preencher aqui|o sistema (?:vai|escreve|preenche)|texto a ser (?:incluido|definido)", porque="é recado de quem escreve, e não texto do documento")


DECRETO = r"0,5 ?% \(cinco decimos por cento\) por dia"


@pergunta(14)
def _multa_de_atraso(d: Documento) -> Iterator[Achado]:
    vale = re.search(DECRETO, d.tudo[CORPO]) and "1.998/2026" in d.tudo[CORPO]
    for lugar, f, s in d.frases(CORPO, MINUTA):
        for m in re.finditer(r"(\d{1,2}(?:,\d+)?) ?%(?: \([^)]*\))?[^.;]{0,30}(?:por|ao|a cada) dia", s):
            if m.group(1) != "0,5" and "vale" not in s:
                yield Achado(14, lugar, f[:300], "o Decreto Municipal 1.998/2026, art. 8º, fixa 0,5% por dia, até 30%")
    if not vale:
        yield Achado(14, CORPO, "", "o edital não traz a multa de atraso do Decreto Municipal 1.998/2026, art. 8º")


@pergunta(15)
def _piso(d: Documento) -> Iterator[Achado]:
    piso = r"(?:nunca|nao podera ser|nao sera|minimo|inferior)[^.;]{0,60}0,5 ?%[^.;]{0,60}(?:contrat|licitad)|0,5 ?%[^.;]{0,60}(?:nem superior|e (?:no )?maximo|minimo)"
    for lugar in (CORPO, MINUTA):
        if re.search(r"\d ?%[^.;]{0,60}(?:parcela|item) (?:descumprid|inadimplid|em atraso|recusad|nao cumprid)", d.tudo[lugar] + (d.tudo[TERMO] if lugar == CORPO else "")) and not re.search(piso, d.tudo[lugar]):
            yield Achado(15, lugar, "", "falta o piso de 0,5% do valor do contrato (Lei 14.133, art. 156, § 3º) junto da multa sobre a parcela")


@pergunta(16)
def _recebimento(d: Documento) -> Iterator[Achado]:
    if d.servico:
        yield from _acha(d, 16, r"(?:provisori\w+|recebimento)[^.;]{0,160}sumari|sumari\w+[^.;]{0,80}(?:provisori|recebimento)", porque="em serviço, a Lei 14.133, art. 140, I, a, pede termo detalhado")


@pergunta(17)
def _extincao(d: Documento) -> Iterator[Achado]:
    if d.continuo:
        yield from _acha(d, 17, r"vigencia ficara prorrogada ate a conclusao do objeto|quando (?:cumpridas as obrigacoes|concluido o objeto)", MINUTA, porque="é regra do contrato por escopo (art. 111), e este é contínuo")
    else:
        yield from _acha(d, 17, r"nao mais lhe oferece vantagem", MINUTA, porque="é regra do contrato contínuo (art. 106, III), e este não é")


@pergunta(18)
def _dois_momentos(d: Documento) -> Iterator[Achado]:
    yield from _acha(d, 18, r"em conjunto com a apresentacao da proposta, a respectiva documentacao|envio dos documentos de habilitacao sao obrigatori|documentos de habilitacao[^.;]{0,60}concomitantemente com a proposta", CORPO, porque="a habilitação é só do vencedor (Lei 14.133, art. 63, II)")


@pergunta(19)
def _dois_prazos(d: Documento) -> Iterator[Achado]:
    for lugar, f, s in d.frases(CORPO):
        if re.search(r"no maximo 6 \(seis\) meses|ate 6 \(seis\) meses[^.;]{0,40}(?:emiss|expedi)", s) and re.search(r"certida|emitid|expedid", s):
            yield Achado(19, lugar, f[:300], "a regra geral dá 90 dias à certidão sem prazo")
        if re.search(r"90 \(noventa\) dias", s) and re.search(r"validade|emiss|expedi", s) and "proposta" not in s and not re.search(r"so |somente a certidao|atestad[^.;]{0,60}nao|nao se aplica|certidao que nao traz prazo", s):
            yield Achado(19, lugar, f[:300], "os 90 dias alcançam o atestado, que não vence (Lei 14.133, art. 67, § 2º)")


@pergunta(20)
def _regularizar(d: Documento) -> Iterator[Achado]:
    for lugar, f, s in d.frases(CORPO, MINUTA):
        if re.search(r"restricao[^.;]{0,120}regularidade fiscal|regularidade fiscal[^.;]{0,160}(?:prazo de 0?5|cinco dias)", s) and (re.search(r"mediante requerimento", s) or re.search(r"\b0?5 \(cinco\) dias uteis", s) and "trabalhista" not in s):
            yield Achado(20, lugar, f[:300], "a Lei Complementar 123, art. 43, § 1º, dá o prazo sem pedido e inclui a regularidade trabalhista")


@pergunta(21)
def _amostra(d: Documento) -> Iterator[Achado]:
    if re.search(r"amostra \| exigida|sera exigida (?:a )?amostra|apresentara a amostra", d.tudo[CORPO]):
        quem = re.search(r"amostra[^.;]{0,200}(?:analisad|avaliad|examinad|testad|conferid|aprovad)\w+[^.;]{0,60}(?:pel[ao]|por) |(?:fiscal|servidor|comissao|equipe|laboratorio|gari|guarda)[^.;]{0,120}(?:analis|avali|examin|test|confer|veste|mede)\w*[^.;]{0,80}amostra|convocacao informara[^.;]{0,60}quem fara a analise", d.tudo[TERMO] + d.tudo[CORPO])
        onde = re.search(r"amostra[^.;]{0,260}(?:\brua\b|avenida|\bav\.|praca|rodovia|alameda|\bcep\b)|convocacao informara o endereco", d.tudo[TERMO] + d.tudo[CORPO])
        if not quem or not onde:
            yield Achado(21, TERMO, "", "a amostra é exigida, e falta " + " e ".join(x for x, tem in (("quem a analisa", quem), ("o endereço da entrega dela", onde)) if not tem))


@pergunta(22)
def _planilha(d: Documento) -> Iterator[Achado]:
    obra = re.search(r"objeto: [^.]{0,120}(?:obra|engenharia|reforma|pavimenta)", d.capa)
    if not obra:
        yield from _acha(d, 22, r"bonificacoes e despesas indiretas|\bbdi\b", CORPO, porque="o BDI é de obra e serviço de engenharia (Lei 14.133, art. 56, § 5º)")
    if not re.search(r"modelo d[ae] planilha|planilha (?:de|do) (?:composicao do )?custos?[^.;\n]{0,60}(?:anexo|modelo)|composicao do custo d[oe][^.;\n]{0,40}\|", d.tudo[CORPO]):
        yield from _acha(d, 22, r"planilha[^.;]{0,60}(?:de|dos) custos", CORPO, menos=r"\bnao\b|se houver|quando|pedido de alteracao", porque="o edital não traz o modelo da planilha")


@pergunta(23)
def _firma(d: Documento) -> Iterator[Achado]:
    vale = re.search(r"nao se exige (?:o )?reconhecimento de firma", d.tudo[CORPO])
    yield from _acha(d, 23, r"firma reconhecida", *((CORPO,) if vale else (CORPO, TERMO, MINUTA)), menos=r"nao se exige|sem firma|dispens|vale sem", porque="a Lei 14.133, art. 12, V, só admite isso quando há dúvida de autenticidade")


@pergunta(24)
def _enderecos(d: Documento) -> Iterator[Achado]:
    for lugar, f, s in d.frases():
        for x in NAO_ABREM:
            if x in s.replace(" ", ""):
                yield Achado(24, lugar, f[:240], x)


@pergunta(25)
def _sobra(d: Documento) -> Iterator[Achado]:
    if not d.rp:
        yield from _acha(d, 25, r"contrato ou (?:a )?ata de registro de precos|ata de registro de precos,? quando", CORPO, MINUTA, porque="a compra não é por registro de preços")
    if re.search(r"objeto|vigencia", d.tudo[MINUTA][:9000]) and not d.rp:
        yield from _acha(d, 25, r"nota (?:de empenho )?esta substituindo o contrato", CORPO, MINUTA, porque="esta compra tem contrato")
    if re.search(r"valor estimado \| r\$", d.capa):
        yield from _acha(d, 25, r"orcamento (?:estimado )?(?:tera |de )?(?:carater )?sigiloso|orcamento sigiloso|quando o orcamento for sigiloso", CORPO, porque="o preço está na capa")
    if "maior desconto" not in d.capa:
        yield from _acha(d, 25, r"\bmaior desconto\b", CORPO, MINUTA, menos=r"maior retorno", porque="o critério desta compra é o menor preço")
    if d.servico:
        yield from _acha(d, 25, r"marca (?:de cada item|e (?:o )?(?:fabricante|modelo)|do produto|do item)", CORPO, porque="serviço não tem marca")


@pergunta(26)
def _sigilo(d: Documento) -> Iterator[Achado]:
    if re.search(r"r\$ ?\d", d.tudo[CORPO]) and not re.search(r"vale o preco publicado|orcamento estimado (?:desta licitacao )?e publico", d.tudo[CORPO]):
        yield from _acha(d, 26, r"(?:classificad\w+|mantid\w+|tratad\w+) como sigilos|(?:orcamento|estimativa|pesquisa)[^.;]{0,120}sigilos|para que os valores de referencia nao orientem", TERMO, menos=r"nao (?:e|sera|ha|tem) (?:carater )?sigil", porque="o mesmo edital publica o preço de cada item")


PEQUENOS = (          # (o erro, onde se procura, o que é)
    (r"tem por objeto (?:aquisicao|contratacao|prestacao|registro|fornecimento|execucao|locacao)\b", (CORPO, MINUTA), "falta o artigo antes do objeto"),
    (r"\bsem codigo\b", (TERMO, CORPO), "a coluna do catálogo saiu sem o código"),
    (r"caput do art\. 20\b(?![^.;]{0,60}(?:decreto|lei))", (TERMO, CORPO, MINUTA), "não diz de que norma é o art. 20"),
    (r"14\.1333|ceis e o e o cadastro|\bo subitem deste edital", (CORPO, MINUTA, TERMO), "erro de digitação do texto padrão"),
    (r"gestor[^.;]{0,80}(?:abr|instaur)\w+[^.;]{0,40}processo[^.;]{0,60}(?:sanc|responsabiliza|penalid)", (TERMO,), "o Decreto 1.998/2026, arts. 31 e 32, dá isso à comissão da Secretaria-Geral"),
    (r"registro de precos para registro de precos", (MINUTA, CORPO), "a frase repete o registro de preços"))


@pergunta(27)
def _pequenos(d: Documento) -> Iterator[Achado]:
    for padrao, lugares, porque in PEQUENOS:
        yield from _acha(d, 27, padrao, *lugares, porque=porque)
    for lugar, bruto, s in d.frases(CORPO, MINUTA):
        if m := re.search(rf"\b((?:[2-9]|\d{{2,}}|\d{{1,3}}(?:\.\d{{3}})+)(?:,\d+)?) ({_UNIDADES})\b(?! ?[\d(])", s):
            if not re.search(r"^0+$", m.group(1)):
                yield Achado(27, lugar, bruto[:200], f"a unidade sai no singular: {m.group(0)}")
    assina = {_norma(m) for _, _, s in d.frases(CORPO) if re.search(r"assinar|assinatura d[oa] (?:contrato|termo)", s) and re.search(r"adjudicat|vencedor|convoca", s) for m in re.finditer(rf"prazo de (?:ate )?{_PRAZO}", s)}
    if len({u for _, u in assina if u.startswith("dias")}) > 1:
        yield Achado(27, CORPO, " e ".join(f"{n} {u}" for n, u in sorted(assina)), "há dois prazos para assinar o contrato")
    validade = [s for _, _, s in d.frases(CORPO) if re.search(r"validade da proposta|proposta[^.;]{0,40}validade", s)]
    if any(re.search(r"apresentacao|abertura|sessao", s) for s in validade) and any(re.search(r"(?:contad\w+|partir)[^.;]{0,30}assinatura", s) for s in validade):
        yield Achado(27, CORPO, validade[0][:200], "a validade da proposta conta de dois dias diferentes")
    if re.search(r"30 ?%[^.;]{0,120}multas?|multas?[^.;]{0,160}30 ?%", d.tudo[MINUTA]) and not re.search(r"30 ?%", d.tudo[CORPO]):
        yield Achado(27, CORPO, "", "o teto de 30% das multas está na minuta e falta no edital")
    corrige = {x for _, _, s in d.frases(CORPO, MINUTA, TERMO) if re.search(r"atras\w+[^.;]{0,60}pagamento|pagamento[^.;]{0,60}atras", s) and re.search(r"corrig|atualiza", s) for x in re.findall(r"dia em que devia sair|adimplemento|vencimento|apresentacao da nota", s)}
    if len(corrige) > 1:
        yield Achado(27, CORPO, " e ".join(sorted(corrige)), "a correção do pagamento atrasado conta de dois dias diferentes")


def procurar(d: Documento) -> list[Achado]:
    """Os achados, sem repetir o mesmo trecho no mesmo número."""
    return list(dict.fromkeys(a for n in sorted(PERGUNTAS) for a in PERGUNTAS[n](d)))
