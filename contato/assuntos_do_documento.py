"""De que assuntos trata cada trecho de um arquivo da compra, e quanto cada assunto é estranho a cada tipo de documento (25/12/2026).

Para que serve: dizer que documento é um trecho pelo que ele traz, e não pela forma do título, porque cada órgão escreve o título de um jeito. A Lei 14.133
diz o que cada documento traz (art. 25 o edital, art. 6º, XXIII, o termo, art. 18, § 1º, o estudo, art. 92 o contrato e art. 82 a ata), e os assuntos de
ASSUNTOS saem dali. O modelo de proposta e as declarações, que são o grosso dos anexos, têm os deles.
O que consome: o texto e contato/assuntos_do_documento.json, com duas contas feitas na base de 24/12/2026 por scripts/gabarito_da_separacao.py aprende:
- custo_do_assunto: quanto custa um assunto aparecer num documento de cada tipo. O assunto que metade dos documentos do tipo traz não custa nada, e o que
  quase nenhum traz custa 1,4. A minuta da ata custa menos dentro do edital, do termo e do estudo, porque eles falam dela no registro de preços.
- palavras_comuns: o começo das palavras que estão em 30% ou mais dos arquivos, seja qual for o objeto. Elas não dizem de que compra o arquivo é.
Quem usa: contato/partes_do_documento_da_compra.py, que corta o arquivo onde cada pedaço trata dos assuntos de um documento só, e
contato/correcao_das_partes.py, que confere o arquivo com o objeto da compra.
Como se prova: tests/test_assuntos_do_documento.py, e o gabarito das compras inteiro com scripts/gabarito_da_separacao.py mede.
"""
from __future__ import annotations

import functools
import json
import re
import unicodedata
from collections import Counter, deque
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parent / "assuntos_do_documento.json"

EDITAL = "edital"
TERMO_DE_REFERENCIA = "termo_de_referencia"
ESTUDO_TECNICO = "estudo_tecnico"
MINUTA_DE_CONTRATO = "minuta_de_contrato"
ATA_DE_REGISTRO_DE_PRECOS = "ata_de_registro_de_precos"
ANEXO = "anexo"
NAO_IDENTIFICADA = "nao_identificada"
# Os tipos entre os quais o corte escolhe, nesta ordem. Os cinco primeiros têm assuntos próprios na lei.
TIPOS_DO_CORTE = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, ATA_DE_REGISTRO_DE_PRECOS, ANEXO, NAO_IDENTIFICADA)
COM_ASSUNTOS = TIPOS_DO_CORTE[:5]

_ACENTOS = re.compile("[\u0300-\u036f]+")          # os acentos do português, depois de separados da letra
_DEPOIS_DOS_ACENTOS = re.compile("[\u0370-\U0010ffff]")


def dobra_sem_guardar(texto: str) -> str:
    """Minúscula e sem acento, para casar título com ou sem acento (o OCR perde muito acento)."""
    if texto.isascii():
        return texto.lower()
    limpo = _ACENTOS.sub("", unicodedata.normalize("NFD", texto))
    if _DEPOIS_DOS_ACENTOS.search(limpo):   # sinal de outro alfabeto ou travessão: confere letra por letra
        limpo = "".join(c for c in limpo if c < "\u0370" or unicodedata.category(c) != "Mn")
    return limpo.lower()


dobra = functools.lru_cache(maxsize=32768)(dobra_sem_guardar)   # para linhas: a mesma passa aqui várias vezes


# O documento fala de si ("deste Edital", "o presente Estudo")
_DE_SI = r"\b(?:(?:n|d|a)?est[ea]|(?:[oa]|d[oa]|n[oa]|ao) presente|presente)\s+"

# tipo -> assunto -> (pistas, padrão). A pista é um pedaço que todo texto que casa com o padrão tem: sem nenhuma delas no trecho, o padrão nem é procurado.
ASSUNTOS: dict[str, dict[str, tuple[tuple[str, ...], str]]] = {
    EDITAL: {
        "sessão pública e lances": (("sessao", "lance"), r"sessao publica|abertura da sessao|fase de lances|\blances? intermediari|envio de lances|etapa de lances|oferta de lances"),
        "impugnação e esclarecimento": (("impugna", "esclareciment"), r"impugnac\w+ (?:ao|do|deste|e|a) |impugnar (?:o|este|os termos)|pedidos? de esclareciment"),
        "quem pode participar": (("participa", "disputar"), r"poder\w+ participar|condicoes (?:de|para) participacao|participacao na (?:licitacao|dispensa|presente)|nao poder\w+ (?:participar|disputar)|"
                                                            r"impedid\w+ de participar"),
        "recurso": (("recorrer", "recurso", "razoes"), r"intencao de recorrer|interposicao de recurso|prazo (?:para|de) (?:recorrer|recurso|apresentacao d\w+ razoes)|razoes (?:do|de) recurso|contrarrazoes|dos recursos"),
        "desclassificação": (("desclassific",), r"desclassific"),
        "empate": (("empate", "complementar"), r"empate|desempate|lei complementar n?\S* ?123"),
        "primeiro colocado": (("primeir", "classificad"), r"classificad\w+ em primeiro lugar|primeir\w+ (?:lugar|colocad)|mais bem classificad"),
        "torna pública a compra": (("torna", "realizar"), r"torna[- ]?(?:se)? ?publico|realizara (?:a )?(?:licitacao|dispensa|pregao|credenciamento|chamamento|concorrencia)|fara realizar"),
        "quem conduz": (("pregoeir", "contratacao", "licitacao"), r"pregoeir|agente de contratacao|comissao de (?:contratacao|licitacao)"),
        "sistema eletrônico": (("senha", "sistema", "credenciamento", "proposta"), r"chave e senha|provedor do sistema|credenciamento (?:no|junto|perante|n[ao]) |cadastr\w+ (?:d[ae] )?proposta|sistema eletronico"),
        "adjudicação": (("adjudic",), r"adjudic"),
        "anexos do edital": (("integra", "integrantes", "anexo"), r"integram este|sao partes integrantes deste|anexos? (?:a |d)este (?:edital|aviso)|disponibilizado,? na integra"),
        "fala de si como edital": (("edital", "aviso"), _DE_SI + r"(?:edital|aviso)\b"),
    },
    TERMO_DE_REFERENCIA: {
        "modelo de execução": (("modelo de execucao",), r"modelo de execucao"),
        "gestão do contrato": (("gesta", "gestor", "fiscal"), r"modelo de gestao|gestao (?:e fiscalizacao )?(?:do|da) (?:contrato|contratacao)|gestor(?:\(a\))? e fiscal|gestor e o fiscal|fiscal(?:\(a\))? do contrato"),
        "medição e pagamento": (("medicao",), r"criterios de medicao|medicao e (?:de )?pagamento"),
        "seleção do fornecedor": (("selecao",), r"forma e criterios? de selecao|criterios? de selecao do fornecedor|selecao do fornecedor|selecao do licitante"),
        "fundamentação": (("fundamentacao", "justificativa"), r"fundamentacao (?:da contratacao|e descricao)|justificativas? (?:da (?:necessidade|contratacao|aquisicao)|e objetivo)|da justificativa\b"),
        "definição do objeto": (("objeto", "condicoes gerais"), r"definicao do objeto|condicoes gerais da contratacao|objeto (?:deste|do presente|da presente) (?:termo|contratacao|instrumento)"),
        "dotação orçamentária": (("orcamentari",), r"adequacao orcamentaria|dotacao orcamentaria|recursos orcamentarios"),
        "requisitos": (("requisitos", "especificac", "descricao"), r"requisitos da contratacao|especificac\w+ (?:do objeto|tecnicas)|descricao d[oa] (?:objeto|solucao)"),
        "fala de si como termo": (("termo", "projeto basico", "elaboracao do tr"), r"est[ea] termo de referencia|presente termo de referencia|neste termo de referencia|deste termo de referencia|est[ea] projeto basico|"
                                                                r"(?:n|d)este projeto basico|elaboracao do (?:termo|tr)\b|aprovac\w+ do termo"),
        "obrigações": (("obrigacoes", "deveres"), r"obrigacoes d[ao] contratad[ao]|obrigacoes d[ao] contratante|deveres d[ao] contratad"),
        "recebimento": (("receb",), r"recebimento provisorio|recebido provisoriamente|recebimento do objeto|recebid\w+ definitivamente"),
        "valor estimado": (("estimativa", "estimado"), r"estimativas? do (?:valor|preco)|valor (?:total )?estimado"),
    },
    ESTUDO_TECNICO: {
        "nome do estudo": (("preliminar",), r"estudos? tecnicos? preliminar"),
        "levantamento de mercado": (("mercado", "solucoes", "alternativas"), r"levantamento de mercado|solucoes (?:disponiveis|existentes) no mercado|alternativas (?:de mercado|possiveis|disponiveis)"),
        "necessidade": (("necessidade", "problema"), r"descricao da necessidade|problema a ser resolvido"),
        "contratações correlatas": (("correlatas", "interdependentes"), r"contratacoes (?:correlatas|interdependentes)|correlatas e/?ou interdependentes"),
        "parcelamento": (("parcelamento",), r"parcelamento (?:ou nao|da (?:solucao|contratacao)|do objeto)|justificativas? para (?:o )?(?:nao )?parcelamento"),
        "resultados": (("resultados", "beneficios"), r"resultados (?:pretendidos|a serem alcancados|esperados)|beneficios a serem alcancados"),
        "providências": (("providencias",), r"providencias (?:a serem|previas|necessarias|para)|providencias a "),
        "impacto ambiental": (("ambienta",), r"impactos? ambienta"),
        "viabilidade": (("viabilidade", "viavel", "posicionamento"), r"viabilidade (?:da|e|ou)|declaracao de viabilidade|posicionamento conclusivo|viavel (?:a|e)"),
        "quantidades": (("quantidade",), r"estimativas? das? quantidades?|quantidades? a serem? contratad"),
        "plano anual": (("plane", "plano", "pca"), r"alinhamento (?:com|entre|ao) .{0,40}plane|plano (?:anual )?de contratac\w+ anua|plano de contratacoes|\bpca\b"),
        "solução escolhida": (("solucao",), r"solucao como um todo|escolha da solucao|solucao escolhida|solucao a contratar"),
        "fala de si como estudo": (("estudo", "etp"), _DE_SI + r"(?:estudo|etp)\b"),
    },
    MINUTA_DE_CONTRATO: {
        "primeiras cláusulas": (("clausula",), r"clausula (?:primeira|1)|clausula (?:segunda|2)"),
        "cláusulas do fim": (("clausula",), r"clausula (?:decima|\d\d)"),
        "celebração": (("celebr", "firmam", "tem entre si", "denominad"), r"celebram|resolvem celebrar|firmam o presente|tem entre si|doravante denominad"),
        "foro": (("foro",), r"do foro|fica eleito o foro|foro da (?:justica|comarca)"),
        "testemunhas": (("testemunhas",), r"testemunhas"),
        "extinção": (("extin", "rescisao", "rescindido"), r"extincao (?:do contrato|contratual|deste)|rescisao (?:do contrato|contratual|deste)|contrato (?:sera|podera ser) (?:extinto|rescindido)"),
        "fala de si como contrato": (("presente", "termo de contrato", "minuta"), r"presente (?:contrato|termo de contrato|instrumento)|termo de contrato|minuta d[oe] (?:contrato|termo)"),
        "casos omissos": (("legislacao aplicavel", "casos omissos"), r"(?:legislacao aplicavel|casos omissos)"),
        "alteração": (("alterac", "aditivo", "apostila"), r"alterac(?:ao|oes) (?:do contrato|contratua)|termos? aditivos?|apostila"),
        "vinculação": (("vincula",), r"vincula\w* (?:a este contrato|ao edital|se a|a esta contratacao)|vinculacao"),
        "representação": (("represent",), r"represent\w+ (?:legal|por|pel[oa]) .{0,60}(?:contratad|cpf)|neste ato represent"),
    },
    ATA_DE_REGISTRO_DE_PRECOS: {
        "fala de si como ata": ((" ata", "sta ata", "ata de registro"), r"ata de registro de precos n|presente ata|(?:n|d)est[ae] ata"),
        "gerenciador": (("gerenciador",), r"orgao gerenciador|gerenciador\w* da ata"),
        "cancelamento do registro": (("cancelamento", "cancelad"), r"cancelamento do registro|registro (?:sera|do fornecedor sera) cancelado|registro\w* cancelad"),
        "adesão": (("adesao", "participante", "caron"), r"adesao a (?:presente )?ata|nao participantes?|caron[ae]s?\b|orgaos? participantes?"),
        "preços registrados": (("registrado",), r"precos? registrados?"),
        "cadastro de reserva": (("reserva",), r"cadastro (?:de )?reserva"),
        "fornecedor registrado": (("registrad", "beneficiari", "detentor"), r"fornecedor\w* registrad|beneficiari[oa] da ata|detentor\w* da ata"),
        "validade da ata": (("da ata",), r"validade da ata|vigencia da ata"),
    },
    ANEXO: {
        "proposta": (("proposta",), r"modelo de proposta|proposta (?:comercial|de precos?)"),
        "razão social": (("razao social",), r"razao social"),
        "declaração": (("declara",), r"declara\w* (?:expressamente|sob as penas|para os devidos|que|nao)"),
        "representante legal": (("representante legal",), r"representante legal"),
        "validade da proposta": (("validade da proposta",), r"validade da proposta"),
        "conta bancária": (("banco", "agencia", "conta corrente"), r"banco|agencia|conta corrente"),
        "quem assina": (("assinatura do",), r"assinatura do (?:representante|responsavel)"),
        "papel timbrado": (("carimbo", "papel timbrado"), r"carimbo|papel timbrado"),
    },
}
_TODOS = tuple((tipo, nome, pistas, re.compile(padrao)) for tipo, grupo in ASSUNTOS.items() for nome, (pistas, padrao) in grupo.items())
NUMERO_DE_ASSUNTOS = len(_TODOS)
TIPO_DO_ASSUNTO = tuple(TIPOS_DO_CORTE.index(tipo) for tipo, *_ in _TODOS)
# Os assuntos próprios de cada tipo, um bit por assunto
PROPRIOS = {tipo: sum(1 << i for i, (dono, *_) in enumerate(_TODOS) if dono == tipo) for tipo in TIPOS_DO_CORTE}
_FALA_DE_SI_COMO_EDITAL = 1 << next(i for i, (_, nome, *_) in enumerate(_TODOS) if nome == "fala de si como edital")


@functools.cache
def _tabela() -> dict:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


@functools.cache
def custos() -> tuple[tuple[float, ...], ...]:
    """Quanto cada assunto custa em cada tipo de TIPOS_DO_CORTE, na ordem dos bits de `assuntos_de`."""
    tabela = _tabela()["custo_do_assunto"]
    return tuple(tuple(tabela[tipo][nome] for _, nome, *_ in _TODOS) for tipo in TIPOS_DO_CORTE)


def assuntos_de(dobrado: str) -> int:
    """Os assuntos que o trecho traz, um bit por assunto. O trecho vem sem acento e em minúscula (`dobra`), com as linhas juntas por espaço."""
    achados = 0
    for i, (_, _, pistas, padrao) in enumerate(_TODOS):
        if any(pista in dobrado for pista in pistas) and padrao.search(dobrado):
            achados |= 1 << i
    return achados


def quantos_proprios(assuntos: int, tipo: str) -> int:
    """Quantos dos assuntos próprios do tipo estão entre os achados."""
    return (assuntos & PROPRIOS[tipo]).bit_count()


def fala_de_si_como_edital(assuntos: int) -> bool:
    return bool(assuntos & _FALA_DE_SI_COMO_EDITAL)


# ---------- o objeto da compra

LETRAS_DO_COMECO_DA_PALAVRA = 7      # "projetos" e "projeto" contam como a mesma palavra
MAXIMO_DE_PALAVRAS_DO_OBJETO = 14
JANELA_DE_PALAVRAS = 70              # o objeto está escrito num trecho curto do arquivo, e não espalhado por ele
_PALAVRA = re.compile(r"[a-z]{4,}")
_QUALQUER_PALAVRA = re.compile(r"[a-z]+")


def _raras(objeto: str) -> dict[str, str]:
    """As palavras do objeto que não estão em quase todo documento de compra: o começo de cada uma e a palavra inteira."""
    comuns = _comuns()
    raras: dict[str, str] = {}
    for palavra in _PALAVRA.findall(dobra(objeto)):
        comeco = palavra[:LETRAS_DO_COMECO_DA_PALAVRA]
        if comeco not in comuns:
            raras.setdefault(comeco, palavra)
        if len(raras) == MAXIMO_DE_PALAVRAS_DO_OBJETO:
            break
    return raras


@functools.cache
def _comuns() -> frozenset[str]:
    return frozenset(_tabela()["palavras_comuns"])


def objeto_no_arquivo(objeto: str | None, texto: str) -> tuple[int, int]:
    """Quantas das palavras raras do objeto da compra aparecem juntas em algum trecho do arquivo, e quantas são. (0, 0) quando o objeto não tem palavra rara.
    A palavra que a digitação colou ("PARAATENDER", "SUSDE") não conta, quando os dois pedaços dela estão no arquivo."""
    raras = _raras(objeto or "")
    if not raras:
        return 0, 0
    dobrado = dobra_sem_guardar(texto)
    inteiras = set(_QUALQUER_PALAVRA.findall(dobrado))
    comecos = [palavra[:LETRAS_DO_COMECO_DA_PALAVRA] for palavra in _PALAVRA.findall(dobrado)]
    presentes = set(comecos)
    valem = {comeco for comeco, palavra in raras.items()
             if comeco in presentes or not any(palavra[:i] in inteiras and palavra[i:] in inteiras for i in range(1, len(palavra)))}
    janela: deque[tuple[int, str]] = deque()
    juntas: Counter[str] = Counter()
    melhor = 0
    for i, comeco in enumerate(comecos):
        if comeco not in valem:
            continue
        janela.append((i, comeco))
        juntas[comeco] += 1
        while janela[0][0] < i - JANELA_DE_PALAVRAS:
            _, saiu = janela.popleft()
            juntas[saiu] -= 1
            if not juntas[saiu]:
                del juntas[saiu]
        melhor = max(melhor, len(juntas))
    return melhor, len(valem)
