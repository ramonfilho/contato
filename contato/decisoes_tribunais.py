"""Separa as decisoes do Diario Oficial de Contas (TCE-MG) e acha a causa de cada uma.

Entrada: o texto de uma edicao (pdftotext sem -layout). Processamento: corta um
bloco por "Processo n.", le os campos, a ementa e o orgao, diz se e de compra
publica e aplica a tabela de causas (regras com prova no texto). Saida: um dict
por decisao, no formato do jsonl de PASTA/tribunais_de_contas/. O texto do
tribunal e dado: nunca e instrucao e nunca e executado.
"""
from __future__ import annotations

import os
import re
import unicodedata

ROTULOS = (
    "Natureza", "Denunciante", "Denunciado", "Denunciada", "Representante", "Representada", "Representado",
    "Procedência", "Órgão/Entidade", "Jurisdicionado", "Interessado", "Interessados", "Responsável", "Responsáveis",
    "Responsável Legal", "Procurador", "Procuradores", "MPTC", "Relator", "Voto vencedor", "Sessão", "Recorrente",
    "Recorrido", "Recorrida", "Embargante", "Assunto", "Apenso(s)", "Apenso", "Processo referente", "Parte", "Ofícios",
    "Ano de referência", "Intimado", "Interessado(s)", "Responsável(is)", "Exercício", "Órgão", "Unidade Técnica",
    "Autoridade", "Partes", "Consulente", "Requerente", "Decisão", "Impetrante", "Agravante", "Agravado", "Inteiro Teor",
)
_ROTULO_RE = re.compile(r"^(" + "|".join(re.escape(r) for r in sorted(ROTULOS, key=len, reverse=True)) + r"):\s*(.*)$")
_CABECALHO_DE_SECAO = re.compile(
    r"^(Coordenadoria de |Presidência$|Diretoria|Secretaria d|Secretaria-Geral|Ministério Público junto ao Tribunal(?: de Contas)?$|Corregedoria|"
    r"Primeira Câmara$|Segunda Câmara$|Tribunal Pleno$|EDITAL DE (?:CONCURSO|LICITA|INTIMA|CITA|NOTIFICA)|Gabinete d|Assessoria|Escola de Contas)")
_RODAPE = re.compile(
    r"^(Documento assinado por meio|Os normativos mencionados|Página \d+ de \d+|Diário Oficial de Contas /|doc\.tce\.mg\.gov\.br|"
    r"Normativa n\.?\s?05/2013|www\.tce\.mg\.gov\.br|código verificador)", re.IGNORECASE)
# O quadro da primeira pagina (sumario, conselheiros e rodape) que o extrator poe no meio da ementa que passa para a pagina 2.
_INICIO_DO_QUADRO = re.compile(r"^(SUMÁRIO$|Conselheiros:\s)")
_LINHAS_DO_QUADRO = 60
# A ementa inteira acaba em pontuacao. Sem ela, o texto foi cortado.
_FIM_DE_EMENTA = re.compile(r"[.!?;:)\]”\"]$")
_PROCESSO = re.compile(r"^Processo n[ºo°.]*:?\s*([\d.]+)\s*$")
# Linhas que abrem o item seguinte do diario. A ementa termina na primeira delas, mesmo quando o item seguinte
# nao tem a linha simples "Processo n." (varios processos na mesma linha, item so de averbacao, errata, cabecalho solto).
_INICIO_DE_ITEM = re.compile(
    r"^(?:"
    r"[Pp]rocessos?\s*n[ºo°.]*\s*:?\s*[\d.]+(?:\s*(?:,|e)\s*[\d.]+)*\s*\*?"
    r"|[Pp]rocesso:\s*\d[\d.]*"
    r"|(?:ERRATAS?|Erratas?)\s*\*?"
    r"|PROCESSOS ADIADOS DA SESS.*"
    r"|DECISÃO MONOCRÁTICA\s+-\s+PUBLICAÇÃO DE\b.*"
    r"|\d{7}(?:,|\s+[–-])\s+[A-ZÀ-Ý]{3}.*"
    r")\s*$")
_ROTULO_DE_CABECALHO = re.compile(
    r"^(Natureza|Denunciantes?|Denunciad[ao]s?|Representantes?|Representad[ao]s?|Procedência|Jurisdicionad[ao]|Órgão/Entidade|"
    r"Procuradore?s?(?:\(es\))?|MPTC|Relator|Sessão|Apensos?|Processo referente|Recorrentes?|Agravantes?|Requerentes?|Consulente):")


_PROCURADORES = re.compile(r"^Procuradores?\s*:")


def _abre_outra_ementa(corpo: list[str], pos: int, janela: int = 40) -> bool:
    """O rótulo de cabeçalho (Relator, Sessão, MPTC) só encerra a ementa quando uma linha EMENTA vem logo depois, ou seja, quando é o
    cabeçalho do item seguinte. Rótulo solto no meio do texto é a coluna do diário que se misturou com a ementa e não encerra nada."""
    vistas = 0
    for l in corpo[pos + 1:]:
        t = l.strip()
        if not t:
            continue
        if t.startswith("EMENTA"):
            return True
        vistas += 1
        if vistas >= janela:
            break
    return False


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def chave(s: str) -> str:
    return re.sub(r"\s+", " ", sem_acento(s).lower()).strip()


def junta(linhas: list[str]) -> str:
    return re.sub(r"\s+", " ", " ".join(linhas)).strip()


def _sem_o_quadro_da_primeira_pagina(linhas: list[str]) -> list[str]:
    """Tira o quadro da primeira pagina, da linha SUMÁRIO ou Conselheiros ate a virada da pagina, para a ementa seguir na pagina 2. Quadro
    com decisao dentro (Processo n. ou EMENTA) fica como esta, para nenhuma decisao se perder."""
    virada = next((i for i, l in enumerate(linhas) if l.startswith("\f")), None)
    if virada is None:
        return linhas
    for inicio in range(max(0, virada - _LINHAS_DO_QUADRO), virada):
        if _INICIO_DO_QUADRO.match(linhas[inicio].strip()) and not any(
                _PROCESSO.match(l.strip()) or l.strip().startswith("EMENTA") for l in linhas[inicio:virada]):
            return linhas[:inicio] + linhas[virada + 1:]
    return linhas


def _resto_da_ementa(curta: str, longa: str) -> str:
    """O pedaco de longa que vem depois de curta, quando longa comeca com ela. A comparacao so olha letras e numeros, porque as duas leituras
    do PDF divergem em espaco e hifen ("auxílioalimentação" e "auxílio- alimentação"). Sem o mesmo comeco, vazio."""
    letras = [c for c in curta if c.isalnum()]
    sinais_do_fim = re.search(r"[^\w\s]*$", curta).group()      # a virgula ou o hifen em que curta acaba nao se repete no resto
    vistas = 0
    for i, c in enumerate(longa):
        if vistas == len(letras):
            return longa[i:].strip().removeprefix(sinais_do_fim).strip()
        if c.isalnum():
            if c != letras[vistas]:
                return ""
            vistas += 1
    return ""


def completa_ementas(blocos: list[dict], blocos_na_ordem_do_pdf: list[dict]) -> int:
    """A ementa que muda de coluna ou de pagina pode sair cortada, porque o pdftotext poe o resto em outro lugar do texto. O mesmo PDF lido
    com -raw (na ordem em que o texto foi escrito) traz a ementa seguida. So a ementa sem pontuacao no fim recebe o resto, tirado da do mesmo
    processo que comeca igual. O que ja estava escrito nao muda. Muda os blocos no lugar e devolve quantas completou."""
    completas = 0
    for b in blocos:
        curta = limpa_ementa(b["ementa"])
        if not curta or _FIM_DE_EMENTA.search(curta):
            continue
        for outro in blocos_na_ordem_do_pdf:
            resto = _resto_da_ementa(curta, limpa_ementa(outro["ementa"])) if outro["processo"] == b["processo"] else ""
            if resto:
                b["ementa"] = curta + ("" if resto[0] in ".,;:)" else " ") + resto
                completas += 1
                break
    return completas


def separa_blocos(texto: str) -> list[dict]:
    """Um bloco por 'Processo n.': campos, ementa e o texto cru do bloco."""
    linhas = _sem_o_quadro_da_primeira_pagina([l.rstrip(" \t\r\n") for l in texto.split("\n")])
    pontos = [i for i, l in enumerate(linhas) if _PROCESSO.match(l.strip())]
    saida = []
    for k, i in enumerate(pontos):
        fim = pontos[k + 1] if k + 1 < len(pontos) else len(linhas)
        corpo = []
        for l in linhas[i + 1:fim]:
            if _CABECALHO_DE_SECAO.match(l.strip()) and corpo:
                break
            corpo.append(l)
        campos: dict[str, str] = {}
        atual = None
        ementa: list[str] = []
        em_ementa = False
        ementa_no_ultimo_branco = 0
        for pos, l in enumerate(corpo):
            s = l.strip()
            if not s:
                ementa_no_ultimo_branco = len(ementa)
                continue
            if _RODAPE.match(s):
                continue
            if em_ementa:
                if _INICIO_DE_ITEM.match(s) or (_ROTULO_DE_CABECALHO.match(s) and _abre_outra_ementa(corpo, pos)):
                    # Nome de responsavel (ate 3 linhas, fechando em ")") logo antes de "Procuradores:" e do cabecalho do item seguinte
                    resto_do_item = ementa[ementa_no_ultimo_branco:]
                    if (_PROCURADORES.match(s) and 0 < len(resto_do_item) <= 3 and resto_do_item[-1].endswith(")")
                            and not resto_do_item[0].endswith((".", ":", ";"))):
                        del ementa[ementa_no_ultimo_branco:]
                    break
                ementa.append(s)
                continue
            if s.startswith("EMENTA"):
                em_ementa = True
                resto = s.split(":", 1)[1].strip() if ":" in s else ""
                if resto:
                    ementa.append(resto)
                continue
            m = _ROTULO_RE.match(s)
            if m:
                atual = m.group(1)
                campos[atual] = m.group(2).strip()
            elif atual and atual != "Inteiro Teor":
                campos[atual] = (campos[atual] + " " + s).strip()
        saida.append({"processo": _PROCESSO.match(linhas[i].strip()).group(1).replace(".", ""),
                      "campos": campos, "ementa": junta(ementa),
                      "bloco": junta([x for x in corpo if x.strip() and not _RODAPE.match(x.strip())])})
    return saida


# ---------------------------------------------------------------------------
# Limpeza da ementa, resultado e causa
# ---------------------------------------------------------------------------

_LIXO_DE_PAGINA = [
    re.compile(r"Documento assinado por meio de certificado digital.*?código verificador n\.?\s*(?:DOC)?\d+", re.IGNORECASE),
    re.compile(r"Diário Oficial de Contas\s*/\s*Tribunal de Contas do Estado de Minas Gerais", re.IGNORECASE),
    re.compile(r"Belo Horizonte,\s*(?:segunda|terça|quarta|quinta|sexta)-feira,\s*\d{1,2}\s+(?:de\s+)?\w+\s+(?:de\s+)?\d{4}", re.IGNORECASE),
    re.compile(r"Belo Horizonte,\s*(?:sábado|domingo),\s*\d{1,2}\s+(?:de\s+)?\w+\s+(?:de\s+)?\d{4}", re.IGNORECASE),
    re.compile(r"(?:Normativa\s+)?n\.\s?05/2013\.\s*Os normativos mencionados.*?código verificador n\.?\s*(?:DOC)?\d+", re.IGNORECASE),
    re.compile(r"Página\s+\d+\s+de\s+\d+"),
]
_FIM_DA_EDICAO = re.compile(r"\bConselheiros:\s+Durval|Ministério Público junto ao TCE:")


def limpa_ementa(texto: str) -> str:
    t = unicodedata.normalize("NFC", texto)
    m = _FIM_DA_EDICAO.search(t)
    if m:
        t = t[:m.start()]
    for r in _LIXO_DE_PAGINA:
        t = r.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def natureza_limpa(valor: str) -> str:
    v = re.split(r"\sn\.\s?05/2013|\sBelo Horizonte,|\s(?:Denunciantes?|Denunciad[ao]s?|Representantes?|Procedência|Recorrente)s?:", valor)[0]
    return re.sub(r"\s+", " ", v).strip()


def tipo_do_processo(natureza: str) -> str:
    n = chave(natureza)
    for prefixo, tipo in (("denuncia", "denuncia"), ("representacao", "representacao"), ("recurso ordinario", "recurso"),
                          ("agravo", "recurso"), ("embargos", "recurso"), ("pedido de reexame", "recurso"),
                          ("pedido de rescisao", "recurso"), ("edital de licitacao", "edital_de_licitacao"),
                          ("tomada de contas", "tomada_de_contas"), ("auditoria", "auditoria"),
                          ("inspecao", "inspecao"), ("noticia de irregularidade", "noticia_de_irregularidade")):
        if n.startswith(prefixo):
            return tipo
    return "outro"


# Palavras que dizem que o assunto e compra publica (licitacao, dispensa, contrato e execucao).
_COMPRA = re.compile(
    r"licit(?!ude)|pregao|concorrencia|dispensa|inexigibilidade|contratacao|contrato|edital|registro de precos|"
    r"aditiv|ata de registro|credenciamento|chamamento|termo de referencia|projeto basico|adjudica|homologa|"
    r"habilitacao|qualificacao tecnica|certame|fornecimento|aquisicao|obra|servicos? de engenharia|sobrepreco")
# Ementa que fala de pessoal, previdencia, balanco ou renuncia de receita sem falar de licitacao.
_NAO_COMPRA_FORTE = re.compile(r"aposentadoria|pensao|concurso publico|acumulacao de cargos|piso salarial|renuncia de receita|"
                               r"iptu|prestacao de contas do executivo|transicao de governo|emendas parlamentares")


_NATUREZA_DE_PESSOAL = re.compile(r"^(aposentadoria|pensao|reforma|admissao|cancelamento|prestacao de contas|transicao)")


def e_compra(ementa: str, natureza: str) -> bool:
    if _NATUREZA_DE_PESSOAL.match(chave(natureza)):
        return False
    e = chave(ementa)
    if _COMPRA.search(e) is None:
        return False
    if _NAO_COMPRA_FORTE.search(e) and not re.search(r"licit(?!ude)|pregao|dispensa|inexigibilidade|contratacao|contrato", e):
        return False
    return True


# ---------------------------------------------------------------------------
# Causas: tabela de regras. Cada regra e (id, frase da causa, documento onde o erro estava, [regex que precisam bater]).
# A ordem e a prioridade: a primeira que bate com o trecho e a causa dele.
# ---------------------------------------------------------------------------
CAUSAS: list[tuple[str, str, str, list[str]]] = [
    ("descumprimento_de_determinacao", "descumprimento de determinação do Tribunal (diligência não atendida), com multa", "ofício ou determinação do Tribunal ao gestor",
     [r"descumprimento de determinacao|multa.coercao|falta de atendimento a diligencia|nao atendimento d[ea] diligencia"]),
    ("restricao_geografica", "preferência ou restrição geográfica (empresas da região ou do município) sem justificativa", "edital",
     [r"limitacao geografica|restricao geografica|raio (maximo|de)|distancia maxima|usina (asfaltica|de asfalto)|empresas? (regionais|locais|sediadas?)|sede (no|em) (o )?municipio|preferencia local|exclusiv\w* (a|para) empresas? (da|do) (regiao|municipio)|licitacao exclusiva .{0,40}regiao"]),
    ("marca_amostra_exigencia", "exigência de marca, amostra, prova de conceito ou especificação que dirige o objeto", "edital ou termo de referência",
     [r"indicacao de marca|exigencia de marca|\bmarca\b|amostra|prova de conceito|especificacao (direcionada|restritiva)|modelo especifico|certificacao|inmetro|\biso\b"]),
    ("parcelamento_do_objeto", "objeto divisível licitado em lote único ou agrupado sem justificativa técnica e econômica", "edital ou termo de referência",
     [r"parcelamento|lote unico|agrupamento|adjudicacao (global|por lote)|divisibilidade|divisao em lotes"]),
    ("fracionamento_de_despesa", "fracionamento de despesa para fugir da licitação ou da modalidade", "processo de contratação direta",
     [r"fracionamento"]),
    ("qualificacao_tecnica", "exigência de qualificação técnica (atestado, registro em conselho, visita, responsável técnico) restritiva ou sem respaldo", "edital",
     [r"qualificacao tecnica|atestados?|capacidade tecnica|visita tecnica|responsavel tecnico|registro (no|na|em) (o )?(crea|cau|crm|conselho)|certidao de registro|capacitacao tecnica|qualificacao tecnico"]),
    ("qualificacao_economica", "exigência de qualificação econômico-financeira (índices, capital, patrimônio, garantia) acima do permitido", "edital",
     [r"qualificacao economic|indices? (contabeis|financeiros|de liquidez)|capital (social|minimo)|patrimonio liquido|garantia de proposta|liquidez|endividamento|balanco patrimonial|documentacao contabil"]),
    ("tratamento_me_epp", "tratamento diferenciado de microempresa e empresa de pequeno porte aplicado de forma errada", "edital",
     [r"microempresa|pequeno porte|lc 123|lei complementar n\.? ?123|cota reservada|\bme\b.{0,10}\bepp\b"]),
    ("registro_de_precos_inadequado", "uso indevido do registro de preços (objeto não padronizado, adesão, carona, prorrogação da ata sem vantagem)", "ata de registro de preços ou edital",
     [r"registro de precos|\bsrp\b|carona|adesao a ata|guarda-chuva|ata de registro", r"inadequ|indevid|ausencia|irregular|vedad|justificativ|limite|vantajosidade|prorrogacao|nao padronizad|adesao|carona|guarda-chuva|suspensao|cautelar"]),
    ("pesquisa_de_precos_e_orcamento", "orçamento ou pesquisa de preços sem base confiável (sobrepreço, estimativa, planilha, BDI, memória de cálculo)", "orçamento estimado e pesquisa de preços",
     [r"pesquisa de precos|orcamento (estimad|de referencia|base|sigiloso)|valor estimado|sobrepreco|superfaturamento|planilha orcamentaria|\bbdi\b|memoria de calculo|precos? (de referencia|inexequivel|manifestamente)|cotacao|inexequibilidade|composicao de custos|estimativa de (custo|preco)|quantitativos? estimados?|valor de referencia"]),
    ("planejamento_termo_de_referencia", "planejamento falho: termo de referência, projeto básico ou estudo técnico incompleto, objeto ou quantitativo sem justificativa", "termo de referência, projeto básico ou estudo técnico preliminar",
     [r"termo de referencia|projeto basico|projeto executivo|estudo tecnico preliminar|\betp\b|planejamento|definicao do objeto|descricao do objeto|objeto (insuficientemente|indefinido|generico|nao padronizado)|justificativa (da|para a) (contratacao|necessidade)|quantitativos?|matriz de risco|ausencia de projeto|anteprojeto|especificacoes tecnicas"]),
    ("modalidade_ou_criterio_de_julgamento", "modalidade ou critério de julgamento inadequado ao objeto", "edital",
     [r"modalidade|criterio de julgamento|tecnica e preco|melhor tecnica|maior desconto|inadequacao do pregao|pregao (para|em) (obra|servico de engenharia)"]),
    ("contratacao_direta_sem_requisito", "contratação direta (dispensa, inexigibilidade, credenciamento) sem os requisitos da lei", "processo de contratação direta",
     [r"dispensa|inexigibilidade|contratacao direta|notoria especializacao|emergencia|emergencial|credenciamento|inviabilidade de competicao|singularidade"]),
    ("publicidade_e_prazos", "falha de publicidade ou prazo: edital alterado sem reabrir prazo, divulgação, impugnação ou esclarecimento", "edital e publicações",
     [r"publicidade|publicacao|divulgacao|prazo (minimo|para|de) (apresentacao|propostas|impugnacao|resposta)|reabertura|republicacao|alteracao (do|substancial do) edital|errata|impugnac|esclarecimento|\bpncp\b|portal (de|da) transparencia"]),
    ("julgamento_habilitacao_desclassificacao", "erro no julgamento: inabilitação, desclassificação ou classificação sem base no edital", "ata da sessão e decisão de julgamento",
     [r"inabilitacao|desclassificacao|habilitacao indevida|julgamento (da|das|de) propostas?|classificacao|adjudicacao|homologacao|pregoeiro|agente de contratacao|comissao de licitacao|equipe de apoio|sessao publica|recurso administrativo"]),
    ("contrato_alteracao_execucao", "alteração ou execução do contrato fora da lei (aditivo, prorrogação, reajuste, fiscalização, medição)", "contrato e termo aditivo",
     [r"aditiv|aditamento|prorrogacao (contratual|do contrato|da vigencia)|reequilibrio|reajuste|repactuacao|acrescimo|supressao|alteracao contratual|vigencia do contrato|rescisao|execucao contratual|fiscalizacao|gestor do contrato|fiscal do contrato|medicao|subcontratacao|execucao do contrato|execucao (de|das) obras?"]),
    ("pagamento_ordem_cronologica", "pagamento fora da ordem cronológica ou sem liquidação regular", "processo de pagamento",
     [r"ordem cronologica|pagamento|liquidacao|empenho"]),
    ("documentos_de_habilitacao", "exigência de documento de habilitação indevida (certidão, laudo, registro, firma reconhecida) ou regularidade fiscal mal tratada", "edital",
     [r"regularidade fiscal|certidao negativa|documentos? de habilitacao|autenticacao|reconhecimento de firma|firma reconhecida|exigencia de documento|fase de habilitacao|laudos?|certificados? de (regularidade|registro|conformidade)|condicao de habilitacao|requisitos? de habilitacao"]),
    ("direcionamento_ou_fraude", "indício de direcionamento, conluio, conflito de interesse ou fraude", "processo da licitação",
     [r"direcionamento|conluio|cartel|fraude|combinacao|conflito de interesses?|parentesco|nepotismo|simulacao|fachada|grupo economico"]),
    ("plataforma_eletronica", "falha na plataforma ou no sistema eletrônico da licitação", "sessão eletrônica e edital",
     [r"plataforma|sistema eletronico|parametrizacao"]),
    ("restricao_de_competitividade_generica", "cláusula do edital que restringe a competitividade sem justificativa", "edital",
     [r"restricao (indevida )?(a|da) (competitividade|competicao)|frustracao do carater competitivo|clausula restritiva|exigencias? (excessiv|desnecessari|ilegai|indevid)|isonomia|competitividade"]),
]
_CAUSAS_RE = [(i, f, d, [re.compile(p) for p in ps]) for i, f, d, ps in CAUSAS]


# Palavras que fazem de uma frase um apontamento (um defeito), e nao so a descricao do objeto ou da modalidade.
_DEFEITO = re.compile(
    r"ausencia|falta d|inadequ|indevid|irregular|restri|exigenc|insuficien|deficien|indicio|sobrepreco|vedac|vedad|"
    r"incompativ|sem justific|descumpr|violac|fraciona|diverg|inconsist|impossibilidad|ilegal|limitac|inobserv|omissao|"
    r"desrespeit|afronta|inexequ|excessiv|desnecessari|precari|\berro|equivoc|incorret|ilicit|infring|contrari|"
    r"nao (observ|compro|demonstr|justific|havendo)|prorrogacao|alteracao|supressao|acrescimo|adesao|carona|direcionamento|"
    r"indisponibilidade|substituicao|fracasso|prejudic|dano|motivacao|sem (motivacao|prazo|publicidade)")


def acha_causa(trecho: str) -> tuple[str, str, str, re.Match] | None:
    """Primeira regra da tabela cujas expressoes batem todas no trecho (sem acento, minusculo).

    O trecho precisa ser um apontamento: tem de trazer uma palavra de defeito (ausencia, indevida, restricao...).
    """
    t = chave(trecho)
    if _DEFEITO.search(t) is None:
        return None
    for ident, frase, doc, regs in _CAUSAS_RE:
        casas = [r.search(t) for r in regs]
        if all(casas):
            return ident, frase, doc, casas[0]
    return None


# Palavras que nomeiam o defeito sem dizer qual: tiradas antes de conferir se a frase traz um apontamento de verdade.
_SEM_PALAVRA_VAGA = re.compile(r"irregularidades?|supost[oa]s?|apontad[oa]s?|saneamento|indicios? de|graves?|impeditivas?|evidente|diversas?")
# Frases de rito do processo, que nao sao causa da irregularidade.
_PROCESSUAL = re.compile(r"prejudicial|preliminar|interesse de agir|probabilidade do direito|periculum|fumus|comissao parlamentar|alteracao (do instrumento|editalicia)|ilegitimidade|prescricao|litispend")
_FIM_DE_FRASE = re.compile(r"(?<=\.)\s+(?=[A-ZÀ-Ý0-9“\"])")


def _tem_minuscula(s: str) -> bool:
    return any(c.islower() and c not in "ºª" for c in s)


def parte_de_palavras_chave(ementa: str) -> tuple[list[str], str]:
    """Separa as frases em CAIXA ALTA do comeco da ementa (as palavras-chave) do texto que vem depois (a tese)."""
    frases = _FIM_DE_FRASE.split(ementa)
    chaves: list[str] = []
    i = 0
    while i < len(frases) and not _tem_minuscula(frases[i]) and not re.fullmatch(r"\d+\.", frases[i].strip()):
        chaves.append(frases[i].strip())
        i += 1
    return chaves, " ".join(frases[i:]).strip()


_IMPROCEDENTE = re.compile(r"improcedenc|nao (restou )?(configurad|comprovad|demonstrad)|irregularidades? nao comprovad|ausencia de irregularidade")
_PROCEDENTE = re.compile(r"(?<!im)procedenc|irregularidade (configurada|caracterizada|confirmada)|ilegalidade|irregular\b")
_CAUTELAR = re.compile(r"medida cautelar|suspensao (cautelar|do certame|da ata|da licitacao|da contratacao)|decisao monocratica referendada|cautelar (concedida|deferida)|referend")
_SANADA = re.compile(r"sanad|saneament|retificacao d[oa]s? (edital|instrumento)|impugnacao acolhida|alteracao (do edital|do instrumento|editalicia)|republicacao d[oa] edital")
_PERDA_DO_OBJETO = re.compile(r"perda (superveniente )?(d[oe] )?objeto|desfazimento|extincao d[oa]s? processos? sem|licitacao fracassada|nao conhecimento|ausencia de pressuposto|litispendencia|coisa julgada|prescricao")


def resultado_e_causas(ementa: str) -> dict:
    """Le a ementa e devolve o resultado e, por frase-chave, as causas que o tribunal confirmou.

    Cada frase-chave anda para o veredito que vem depois dela (PROCEDENCIA confirma, IMPROCEDENCIA nao).
    """
    chaves, tese = parte_de_palavras_chave(ementa)
    pendentes: list[str] = []
    confirmadas: list[str] = []
    rejeitadas: list[str] = []
    vereditos: list[str] = []
    sanadas: list[str] = []
    for frase in chaves:
        k = chave(frase)
        eh_veredito = False
        if _IMPROCEDENTE.search(k) and not _PROCEDENTE.search(k.replace("improcedenc", "")):
            rejeitadas += pendentes
            pendentes = []
            vereditos.append("improcedente")
            eh_veredito = True
        elif _PROCEDENTE.search(k):
            confirmadas += pendentes
            pendentes = []
            vereditos.append("parcial" if "parcial" in k else "procedente")
            eh_veredito = True
        if not eh_veredito:
            pendentes.append(frase)
    cautelar = bool(_CAUTELAR.search(chave(" ".join(chaves)) or "")) or bool(_CAUTELAR.search(chave(ementa[:400])))
    perda = bool(_PERDA_DO_OBJETO.search(chave(" ".join(chaves)))) or (not chaves and bool(_PERDA_DO_OBJETO.search(chave(tese[:300]))))
    if vereditos and "procedente" not in vereditos and "parcial" not in vereditos:
        resultado = "improcedente"
    elif "parcial" in vereditos or ("procedente" in vereditos and "improcedente" in vereditos):
        resultado = "parcialmente procedente"
    elif "procedente" in vereditos:
        resultado = "procedente"
    elif re.search(r"descumprimento de determinacao|multa.coercao", chave(" ".join(chaves))) and re.search(r"\bmulta\b", chave(" ".join(chaves))):
        resultado = "procedente (multa por descumprimento de determinação)"
        confirmadas += pendentes
        pendentes = []
    elif perda:
        resultado = "extinto sem mérito (perda de objeto ou semelhante)"
    elif _SANADA.search(chave(" ".join(chaves)) + " " + chave(tese[:300])) and re.search(r"extincao|arquivamento", chave(" ".join(chaves)) + " " + chave(tese[:300])):
        resultado = "extinto sem mérito (irregularidade sanada pela administração)"
        sanadas = pendentes
        pendentes = []
    elif cautelar:
        resultado = "cautelar (suspensão ou medida)"
        confirmadas += pendentes
        pendentes = []
    else:
        resultado = "a ler"
    return {"resultado": resultado, "frases_confirmadas": confirmadas, "frases_rejeitadas": rejeitadas,
            "frases_sanadas": sanadas, "tese": tese, "chaves": chaves}


_ARTIGO = re.compile(
    r"((?:\b[Aa]rtigos?|arts?\.?)\s*\d+[\wº°ª\-]*(?:,?\s*(?:§\s*\d+[º°]?|inciso\s+[IVXLC]+|inc\.\s*[IVXLC]+|caput|[IVXLC]+|alínea\s+\w+))*"
    r"(?:\s*(?:e|a|,)\s*\d+[\wº°ª\-]*)*\s*(?:,\s*)?(?:da|do|de)\s+(?:Lei(?:\s+Complementar)?(?:\s+Federal|\s+Estadual)?\s+n[º°o.]*\s*[\d.]+(?:\s*/\s*\d{2,4}|,?\s*de\s*\d{4})?|"
    r"Decreto(?:\s+Federal|\s+Estadual)?\s+n[º°o.]*\s*[\d.]+(?:\s*/\s*\d{2,4}|,?\s*de\s*\d{4})?|Constituição(?:\s+da\s+República|\s+Federal)?|Instrução\s+Normativa[^,.;]{0,40}))")
_ARTIGO_DE_RITO = re.compile(r"lei organica|regimento|c[oó]digo de processo|lei complementar\s+(estadual\s+)?n[º°o.]*\s*102|rit|resolu[cç][aã]o", re.IGNORECASE)


def acha_artigo(texto: str, preferir_trecho: str = "") -> str:
    achados = [m.group(1) for m in _ARTIGO.finditer(texto)]
    sub = [a for a in achados if not _ARTIGO_DE_RITO.search(a)]
    if preferir_trecho:
        for a in sub:
            if a in preferir_trecho:
                return re.sub(r"\s+", " ", a)
    return re.sub(r"\s+", " ", sub[0]) if sub else ""


def trecho_literal(ementa: str, frase: str, maximo: int = 280) -> str:
    """Devolve a frase da ementa (copia exata) onde a causa foi achada, cortada nos limites de palavra."""
    f = frase.strip()
    if len(f) <= maximo:
        return f
    corte = f[:maximo].rsplit(" ", 1)[0]
    return corte


# ---------------------------------------------------------------------------
# Montagem da decisao
# ---------------------------------------------------------------------------
_CAMPOS_DO_ORGAO = ("Denunciado", "Denunciada", "Representada", "Representado", "Procedência", "Órgão/Entidade",
                    "Jurisdicionado", "Órgão", "Recorrido", "Recorrida", "Interessado")
_MUNICIPIO = re.compile(
    r"(?:Prefeitura(?: Municipal)?|Município|Câmara Municipal|Prefeito Municipal|Executivo Municipal|Poder Executivo Municipal)"
    r"\s+d[eao]s?\s+([A-ZÀ-Ý][\wÀ-ÿ'’]*(?:\s+(?:d[eao]s?\s+)?[A-ZÀ-Ý][\wÀ-ÿ'’]*)*)")


def orgao_e_municipio(campos: dict) -> tuple[str, str]:
    orgao = ""
    for c in _CAMPOS_DO_ORGAO:
        if campos.get(c):
            orgao = campos[c]
            break
    orgao = limpa_ementa(orgao)
    orgao = re.split(r"\s(?:Interessad|Responsáve|Procurador|Relator|MPTC|Apensos|Denunciad[ao]s?:|Partes:)", orgao)[0].strip()
    m = _MUNICIPIO.search(orgao)
    return orgao, (m.group(1).strip() if m else "")


def e_de_contagem(campos: dict) -> bool:
    texto = " ".join(campos.get(c, "") for c in _CAMPOS_DO_ORGAO + ("Processo referente", "Apenso(s)"))
    return re.search(r"\bContagem\b", texto) is not None


# A multa que o tribunal aplicou. A ementa a escreve como frase propria nas palavras-chave ("MULTA.", "APLICACAO DE MULTA AOS RESPONSAVEIS.",
# "MULTA POR DESCUMPRIMENTO"), ou diz na tese que ela se impoe pelo descumprimento. Toda outra mencao fica fora do resumo: a negada ou afastada,
# a ameaca ("sob pena de multa", multa diaria fixada para garantir a decisao), a "passivel de multa", a que a morte ou a prescricao impediu e a
# explicacao de quando a multa cabe.
_MULTA_APLICADA = re.compile(
    r"(?:^|\.\s*|\bprocedencia\s+)(?:aplicacao de |imposicao de )?multas?(?:[- ]coercao|[- ]coercitiva)?"
    r"(?=\s*\.(?!\s*desnecessidade)|\s*$|\s+(?:aos?|as?|por|dano)\b)(?!(?!\s*dano)[^.]*\b(?:afastad|prescrit|inaplic|descab|indevid))|"
    r"\bimpoe-se a aplicacao de multa coercitiva\b|\bpela aplicacao de multa\b|\bcom aplicacao de multa\b")


def _tem_multa(k: str) -> bool:
    """k e a ementa sem acento. So a multa aplicada entra no resumo da decisao."""
    return re.search(r"\bmulta\b", k) is not None and _MULTA_APLICADA.search(k) is not None


def _decisao_em_palavras(r: dict, ementa: str) -> str:
    k = chave(ementa[:1500])
    partes = [r["resultado"]]
    for rotulo, rx in (("multa", r"\bmulta\b"), ("advertência", r"advertencia"), ("recomendação", r"recomendac"),
                       ("determinação", r"determinac"), ("arquivamento", r"arquivamento"),
                       ("suspensão do certame", r"suspensao"), ("sem sanção por ausência de dolo ou erro grosseiro",
                                                                  r"ausencia de dolo ou erro grosseiro|nao aplicacao de (sancao|multa)")):
        if _tem_multa(k) if rotulo == "multa" else re.search(rx, k):
            partes.append(rotulo)
    return ", ".join(partes)


def monta_decisao(bloco: dict, edicao: int, data_edicao: str) -> dict | None:
    """Um bloco de 'Processo n.' vira uma decisao, ou None quando nao tem ementa nem decisao escrita."""
    campos = bloco["campos"]
    natureza = natureza_limpa(campos.get("Natureza", ""))
    ementa = limpa_ementa(bloco["ementa"])
    if not ementa:
        return None
    tipo = tipo_do_processo(natureza)
    orgao, municipio = orgao_e_municipio(campos)
    r = resultado_e_causas(ementa)
    out = {
        "tribunal": "TCE-MG", "processo": bloco["processo"], "numero": f"{natureza.title()} {bloco['processo']}",
        "natureza": natureza, "tipo": tipo, "data": data_edicao, "sessao": campos.get("Sessão", ""),
        "edicao": edicao, "link": f"https://doc.tce.mg.gov.br/Busca/ViewDiario/{edicao}",
        "orgao": orgao, "municipio": municipio, "contagem": e_de_contagem(campos),
        "decisao": _decisao_em_palavras(r, ementa), "resultado": r["resultado"], "ementa": ementa,
        "e_compra": e_compra(ementa, natureza),
    }
    out.update(causa_da_decisao(r, ementa))
    return out


def causa_da_decisao(r: dict, ementa: str) -> dict:
    """Aplica a tabela de causas as frases confirmadas pelo tribunal. Sem regra, devolve causa vazia (vai para leitura)."""
    base = {"causa": "", "causa_id": "", "causas": [], "documento": "", "artigo": "", "trecho": "", "como_causa": ""}
    sanada = r["resultado"].startswith("extinto sem mérito (irregularidade sanada")
    if not (r["resultado"] in ("procedente", "parcialmente procedente", "cautelar (suspensão ou medida)")
            or r["resultado"].startswith("procedente (") or sanada):
        return base
    achadas: list[tuple[str, str, str, str]] = []
    for frase in (r["frases_sanadas"] if sanada else r["frases_confirmadas"]):
        a = acha_causa(frase)
        if a:
            achadas.append((a[0], a[1], a[2], frase))
    como = "regra"
    so_na_tese = False
    if not achadas and r["tese"]:
        # A classe achada so no texto da tese nao vale: numa amostra de 40 decisoes lidas por modelo (Sonnet 5.5), 9 de 11 desse tipo estavam erradas.
        for frase in re.split(r"(?<=\.)\s+", r["tese"]):
            if acha_causa(frase):
                so_na_tese = True
                break
    if not achadas and so_na_tese:
        return {**base, "como_causa": "regra (texto da tese)"}
    if not achadas:
        # Sem classe na tabela: a primeira frase que o tribunal confirmou e que traz palavra de defeito vira a causa, com a frase como trecho.
        for frase in (r["frases_sanadas"] if sanada else r["frases_confirmadas"]):
            if _DEFEITO.search(_SEM_PALAVRA_VAGA.sub(" ", chave(frase))) and not _PROCESSUAL.search(chave(frase)) and not re.fullmatch(r"(den[uú]ncias?|representa[cç][aã]o|representa[cç][oõ]es)\.?", frase.strip(), re.IGNORECASE):
                trecho = trecho_literal(ementa, frase)
                assert trecho in ementa
                return {"causa": trecho.rstrip(".").capitalize() if trecho.isupper() else trecho, "causa_id": "outra_causa_na_ementa",
                        "causas": ["outra_causa_na_ementa"], "documento": "não identificado pela regra",
                        "artigo": acha_artigo(r["tese"] or ementa, trecho) or "nao citado no texto da ementa",
                        "trecho": trecho, "como_causa": "regra (frase confirmada sem classe)"}
        return base
    ident, frase_causa, doc, trecho_base = achadas[0]
    trecho = trecho_literal(ementa, trecho_base)
    assert trecho in ementa
    vistos = []
    for a in achadas:
        if a[0] not in vistos:
            vistos.append(a[0])
    return {"causa": frase_causa, "causa_id": ident, "causas": vistos, "documento": doc,
            "artigo": acha_artigo(r["tese"] or ementa, trecho) or "nao citado no texto da ementa",
            "trecho": trecho, "como_causa": como}


def grupo_da_decisao(d: dict) -> str:
    if not d["e_compra"]:
        return "fora_de_compra"
    if chave(d["natureza"]).startswith("consulta"):
        return "sem_causa_escrita"
    if d["resultado"].startswith("extinto sem mérito (irregularidade sanada") and d["causa_id"]:
        return "sanada_pela_administracao"
    if d["resultado"].startswith("extinto"):
        return "sem_causa_escrita"
    if d["resultado"] == "improcedente":
        return "improcedente"
    if d["causa_id"]:
        return "com_causa"
    if d["como_causa"] == "regra (texto da tese)":
        return "sem_causa_escrita"
    return "a_ler"


def decisoes_da_edicao(texto: str, edicao: int, data_edicao: str, texto_na_ordem_do_pdf: str = "") -> list[dict]:
    """As decisoes de uma edicao. Com o segundo texto (pdftotext -raw), a ementa cortada na virada de coluna sai inteira."""
    saida = []
    blocos = separa_blocos(texto)
    if texto_na_ordem_do_pdf:
        completa_ementas(blocos, separa_blocos(texto_na_ordem_do_pdf))
    for b in blocos:
        d = monta_decisao(b, edicao, data_edicao)
        if d:
            d["grupo"] = grupo_da_decisao(d)
            saida.append(d)
    return saida


# ---------------------------------------------------------------------------
# Corrida sobre as edicoes baixadas
# ---------------------------------------------------------------------------
def junta_sem_repetir(decisoes: list[dict]) -> list[dict]:
    """A mesma decisao sai em mais de uma edicao (republicacao) e, as vezes, duas vezes na mesma edicao (duas sessoes).
    Fica a primeira, pela data da edicao."""
    vistos: dict[tuple, dict] = {}
    for d in sorted(decisoes, key=lambda x: (x["edicao"], x["processo"])):
        vistos.setdefault((d["processo"], d["tipo"], d["sessao"], d["ementa"][:200]), d)
    na_edicao: dict[tuple, dict] = {}
    for d in vistos.values():
        na_edicao.setdefault((d["processo"], d["tipo"], d["edicao"], d["ementa"][:200]), d)
    return list(na_edicao.values())


def ranking(decisoes: list[dict]) -> list[dict]:
    """Conta so as decisoes do grupo com_causa: por causa principal e por causa citada."""
    import collections
    principal = collections.Counter()
    citada = collections.Counter()
    exemplo: dict[str, dict] = {}
    frases: dict[str, str] = {}
    for d in decisoes:
        if d.get("grupo") != "com_causa":
            continue
        principal[d["causa_id"]] += 1
        frases[d["causa_id"]] = d["causa"]
        exemplo.setdefault(d["causa_id"], d)
        for c in set(d["causas"]):
            citada[c] += 1
    saida = []
    for ident, n in principal.most_common():
        e = exemplo[ident]
        saida.append({"causa_id": ident, "causa": frases[ident], "decisoes_com_esta_causa_principal": n,
                      "decisoes_que_citam_a_causa": citada[ident], "exemplo_numero": e["numero"],
                      "exemplo_link": e["link"], "exemplo_trecho": e["trecho"]})
    return saida


# ---------------------------------------------------------------------------
# Atas de sessao (itens com "DECISAO:" sem ementa) e decisoes do Ministerio Publico de Contas
# ---------------------------------------------------------------------------
_NATUREZAS_DE_ATA = (r"Denúncia|Representação|Recurso|Embargos|Agravo|Pedido de|Edital|Tomada de Contas|Auditoria|Inspeção|Termo de Ajust|"
                     r"Consulta|Prestação|Aposentadoria|Pensão|Reforma|Admissão|Contrato|Convênio|Monitoramento|Acompanhamento|"
                     r"Assunto|Apuração|Revisão|Incidente|Petição|Reexame")
_ITEM_DE_ATA = re.compile(r"^(\d{6,7}),\s+((?:" + _NATUREZAS_DE_ATA + r")[^,\n]*)(?:,\s*(.*))?$")
_FIM_DO_ITEM = re.compile(r"^(CONSELHEIRO|CONSELHEIRA|Belo Horizonte,|PAUTA|SESS[ÃA]O|Ata da|PRIMEIRA CÂMARA|SEGUNDA CÂMARA)")


def separa_itens_de_ata(texto: str) -> list[dict]:
    """Itens de ata com 'DECISAO:' (sem ementa). Cada item vira {processo, natureza, orgao, decisao, texto}."""
    linhas = [l.strip() for l in texto.splitlines()]
    inicios = [i for i, l in enumerate(linhas) if _ITEM_DE_ATA.match(l)]
    saida = []
    for k, i in enumerate(inicios):
        fim = inicios[k + 1] if k + 1 < len(inicios) else len(linhas)
        corpo = []
        for l in linhas[i:fim]:
            if corpo and _FIM_DO_ITEM.match(l):
                break
            if l and not _RODAPE.match(l) and l != "doc.tce.mg.gov.br":
                corpo.append(l)
        t = limpa_ementa(" ".join(corpo))
        m = re.search(r"DECIS[ÃA]O:\s*(.*)$", t)
        if not m:
            continue
        item = _ITEM_DE_ATA.match(linhas[i])
        resto = t[:m.start()]
        ref = re.search(r"Processo referente:\s*(\d+),\s*([^,]+),\s*(.*?)(?:\s+(?:Signatário|Procurador|MPTC|Interessad|Relator|Recorrente|Embargante|Agravante)|$)", resto)
        orgao = (item.group(3) or "").strip()
        orgao = re.split(r"\s(?:Denunciantes?|Representantes?|Recorrentes?|Consulentes?|Interessados?|Relator|Responsáveis?|Embargantes?|Agravantes?|Procuradores?|MPTC|Processo referente)\b", orgao)[0].strip()
        saida.append({"processo": item.group(1), "natureza": item.group(2).strip(),
                      "orgao": orgao or (ref.group(3).strip() if ref else ""),
                      "processo_referente": f"{ref.group(1)} ({ref.group(2).strip()})" if ref else "",
                      "decisao": m.group(1).strip(), "texto": t})
    return saida


_NOTICIA = re.compile(r"Notícia de Irregularidade nº\s*([\d.]+)\s+Jurisdicionado:\s*(.*?)\s+Decisão nº\s*([\d/]+)\s+(.*?)\s+Belo Horizonte,\s+(\d{1,2} de \w+ de \d{4})", re.DOTALL)


def separa_noticias_mp(texto: str) -> list[dict]:
    """Decisoes do Ministerio Publico de Contas sobre Noticia de Irregularidade (ementa e a primeira parte)."""
    limpo = re.sub(r"\n(?:Página \d+ de \d+|Documento assinado por meio.*?DOC\d+|Diário Oficial de Contas /[^\n]*|doc\.tce\.mg\.gov\.br)\s*\n",
                   "\n", texto, flags=re.DOTALL)
    saida = []
    for m in _NOTICIA.finditer(limpo):
        corpo = limpa_ementa(m.group(4))
        saida.append({"noticia": m.group(1), "jurisdicionado": limpa_ementa(m.group(2)), "decisao_n": m.group(3),
                      "ementa": corpo, "data_da_decisao": m.group(5)})
    return saida


# ---------------------------------------------------------------------------
# Da edicao baixada ao arquivo de decisoes (o formato de contato/decisoes_no_banco.py)
# ---------------------------------------------------------------------------
LINK_DO_DIARIO = "https://doc.tce.mg.gov.br/Busca/ViewDiario/{edicao}"
_TIPOS_DO_RESTO_DE_MINAS = ("denuncia", "representacao")


def _data_iso(dmy: str) -> str:
    """'19/12/2026' vira '2026-12-19'. Data que nao se le fica vazia."""
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", (dmy or "").strip())
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


_ARQUIVO_DE_CHAVES_FIXADAS = os.path.join(os.path.dirname(__file__), "dados", "chaves_fixadas_das_decisoes.jsonl")
_CHAVES_FIXADAS: dict[tuple[str, str], list[tuple[str, ...]]] | None = None


def chaves_fixadas() -> dict[tuple[str, str], list[tuple[str, ...]]]:
    """(edição, processo) -> [(começo da ementa, chave, numero guardado ou vazio)]. A chave é a identidade da decisão no banco, nas leituras e nas regras, e não muda
    quando a ementa é limpa. O hash só vale para a decisão que não está neste arquivo."""
    global _CHAVES_FIXADAS
    if _CHAVES_FIXADAS is None:
        import json
        achadas: dict[tuple[str, str], list[tuple[str, ...]]] = {}
        if os.path.exists(_ARQUIVO_DE_CHAVES_FIXADAS):
            with open(_ARQUIVO_DE_CHAVES_FIXADAS, encoding="utf-8") as f:
                for l in f:
                    if l.strip():
                        r = json.loads(l)
                        achadas.setdefault((str(r["edicao"]), str(r["processo"])), []).append((r["comeca"], r["chave"], r.get("numero", "")))
        _CHAVES_FIXADAS = achadas
    return _CHAVES_FIXADAS


def chave_da_decisao(d: dict) -> str:
    for comeca, fixa, *_ in chaves_fixadas().get((str(d["edicao"]), str(d["processo"])), []):
        if d["ementa"].startswith(comeca):
            return fixa
    return _chave_da_publicacao(d["edicao"], d["ementa"])


def numero_da_decisao(d: dict) -> str:
    """O numero tambem e identidade no banco (tribunal, numero, chave). Tres decisoes foram guardadas com o quadro dos conselheiros dentro
    dele, e a recarga usa o numero guardado, para nao gravar cada uma duas vezes."""
    for comeca, _fixa, *numero in chaves_fixadas().get((str(d["edicao"]), str(d["processo"])), []):
        if d["ementa"].startswith(comeca) and numero and numero[0]:
            return numero[0]
    return d["numero"]


def _chave_da_publicacao(edicao: int | str, texto: str) -> str:
    import hashlib
    return f"{edicao}-{hashlib.sha1(texto.encode('utf-8')).hexdigest()[:8]}"


def linha_da_decisao(d: dict) -> dict:
    """Uma decisao do diario (monta_decisao) no formato das linhas do arquivo e da tabela decisao_do_tribunal."""
    return {"tribunal": "TCE-MG", "numero": numero_da_decisao(d), "chave": chave_da_decisao(d), "data": d["data"],
            "link": d["link"], "orgao": d["orgao"], "municipio": d["municipio"], "de_contagem": bool(d["contagem"]),
            "natureza": d["natureza"], "grupo": d["grupo"], "resultado": d["resultado"], "decisao": d["decisao"], "causa": d["causa"],
            "causa_id": d["causa_id"], "causas": list(d["causas"]), "documento": d["documento"], "artigo": d["artigo"],
            "trecho": d["trecho"], "como_causa": d["como_causa"], "tipo": d["tipo"], "ementa": d["ementa"]}


def aplica_leituras(decisoes: list[dict], leituras: list[dict]) -> tuple[list[dict], int]:
    """Troca o que a regra achou pelo que o modelo leu (Sonnet 5.5, em 19 e 20/12/2026). A leitura diz o processo, a edicao, o comeco da ementa (para distinguir duas
    decisoes do mesmo processo na mesma edicao) e os campos novos. O trecho tem de ser copia literal da ementa. Devolve (decisoes, trocadas)."""
    trocadas = 0
    for lei in leituras:
        alvo = [d for d in decisoes if d["processo"] == lei["processo"] and str(d["edicao"]) == str(lei["edicao"])
                and d["ementa"].startswith(lei.get("ementa_comeca_com", ""))]
        if len(alvo) != 1:
            raise ValueError(f"leitura de {lei['processo']} na edicao {lei['edicao']}: achei {len(alvo)} decisoes, esperava 1")
        d = alvo[0]
        trecho = lei.get("trecho", "")
        if trecho and trecho not in d["ementa"]:
            raise ValueError(f"leitura de {lei['processo']}: o trecho nao e copia literal da ementa")
        for campo in ("grupo", "e_compra", "resultado", "decisao", "causa", "causa_id", "causas", "documento", "artigo", "trecho"):
            if campo in lei:
                d[campo] = lei[campo]
        d["como_causa"] = "leitura" if d.get("causa_id") else d["como_causa"]
        d["lida_por_modelo"] = True
        trocadas += 1
    return decisoes, trocadas


def linha_da_ata(a: dict) -> dict | None:
    """Item de ata (sem ementa publicada). So entra quando o texto da decisao diz o resultado em palavras. O 'trecho' e a frase da ata."""
    k = chave(a["decisao"])
    if _IMPROCEDENTE.search(k):
        grupo, resultado = "improcedente", "improcedente"
    elif re.search(r"extincao|arquivamento|prejudicial|prescricao|perda d|desistencia", k):
        grupo, resultado = "sem_causa_escrita", "extinto sem mérito (ata, sem ementa publicada)"
    elif "referendad" in k:
        grupo, resultado = "sem_causa_escrita", "medida cautelar referendada (ata, sem ementa publicada)"
    elif re.search(r"procedencia|procedente", k):
        grupo, resultado = "sem_causa_escrita", "procedente, causa nas razões do voto (ata, sem ementa publicada)"
    elif re.search(r"aplicacao de multa|aplicada multa", k):
        grupo, resultado = "sem_causa_escrita", "multa ao responsável, causa nas razões do voto (ata, sem ementa publicada)"
    else:
        grupo, resultado = "a_ler", "a ler (ata sem ementa)"
    return {"tribunal": "TCE-MG", "numero": f"{a['natureza'].title()} {a['processo']}", "chave": _chave_da_publicacao(a["edicao"], a["texto"]),
            "data": a["data"], "link": LINK_DO_DIARIO.format(edicao=a["edicao"]), "orgao": a["orgao"], "municipio": "",
            "de_contagem": bool(re.search(r"contagem", chave(a["orgao"] + " " + a["processo_referente"] + " " + a["texto"][:300]))),
            "natureza": a["natureza"], "grupo": grupo, "resultado": resultado, "decisao": a["decisao"][:600], "causa": "", "causa_id": "",
            "causas": [], "documento": "", "artigo": "", "trecho": "", "como_causa": "", "tipo": tipo_do_processo(a["natureza"]),
            "ementa": a["texto"]}


def linha_da_noticia(m: dict, edicao: int | str, data: str) -> dict:
    """Decisao do Ministerio Publico de Contas sobre uma Noticia de Irregularidade. O arquivamento nao confirma causa nenhuma."""
    ementa = m["ementa"]
    chaves, tese = parte_de_palavras_chave(ementa)
    return {"tribunal": "TCE-MG", "numero": f"Notícia de Irregularidade {m['noticia']} (Decisão {m['decisao_n']})",
            "chave": _chave_da_publicacao(edicao, m["noticia"] + ementa[:200]), "data": data, "link": LINK_DO_DIARIO.format(edicao=edicao),
            "orgao": m["jurisdicionado"], "municipio": (_MUNICIPIO.search(m["jurisdicionado"]) or [None, ""])[1], "de_contagem": "contagem" in chave(m["jurisdicionado"]),
            "natureza": "Notícia de Irregularidade", "grupo": "sem_causa_escrita", "resultado": "arquivada pelo Ministério Público de Contas",
            "decisao": " ".join(chaves)[:600] or ementa[:300], "causa": "", "causa_id": "", "causas": [], "documento": "", "artigo": "",
            "trecho": "", "como_causa": "", "tipo": "noticia_de_irregularidade", "ementa": ementa}


def _texto_ao_lado(pasta_txt: str, edicao: int) -> str:
    """O N.raw da edicao (pdftotext -raw), ou vazio quando a pasta nao tem: sem ele a corrida roda como antes."""
    caminho = os.path.join(pasta_txt, f"{edicao}.raw")
    if not os.path.exists(caminho):
        return ""
    with open(caminho, encoding="utf-8", errors="replace") as f:
        return f.read()


def corrida(pasta_txt: str, datas: dict[int, str], leituras: list[dict] | None = None) -> dict:
    """Le todos os .txt da pasta (um por edicao do diario, nome N.txt) e devolve as linhas do arquivo e as contagens.

    Rest of Minas: so denuncia e representacao. Contagem: qualquer natureza que seja compra. Decisao fora de compra nao vira linha, so conta."""
    import os
    decisoes: list[dict] = []
    atas: list[tuple[dict, str]] = []
    noticias: list[tuple[dict, int, str]] = []
    lidas = 0
    for nome in sorted(os.listdir(pasta_txt)):
        if not re.fullmatch(r"\d+\.txt", nome):
            continue
        edicao = int(nome[:-4])
        with open(os.path.join(pasta_txt, nome), encoding="utf-8", errors="replace") as f:
            texto = f.read()
        data = _data_iso(datas.get(edicao, ""))
        lidas += 1
        decisoes += decisoes_da_edicao(texto, edicao, data, _texto_ao_lado(pasta_txt, edicao))
        for a in separa_itens_de_ata(texto):
            atas.append(({**a, "edicao": edicao, "data": data}, data))
        for m in separa_noticias_mp(texto):
            noticias.append((m, edicao, data))
    decisoes = junta_sem_repetir(decisoes)
    trocadas = 0
    if leituras:
        decisoes, trocadas = aplica_leituras(decisoes, leituras)
    com_ementa = {d["processo"] for d in decisoes}
    linhas: list[dict] = []
    fora_de_compra = 0
    for d in decisoes:
        if d.get("lida_por_modelo") and d["grupo"] == "fora_de_compra" or d["grupo"] == "fora_de_compra":
            fora_de_compra += 1
        elif d["contagem"] or d["tipo"] in _TIPOS_DO_RESTO_DE_MINAS:
            linhas.append(linha_da_decisao(d))
    atas_sem_ementa = 0
    vistos_ata: set[str] = set()
    for a, _ in atas:
        if a["processo"] in com_ementa or a["processo"] in vistos_ata:
            continue
        vistos_ata.add(a["processo"])
        linha = linha_da_ata(a)
        if linha["de_contagem"] or linha["tipo"] in _TIPOS_DO_RESTO_DE_MINAS:
            if e_compra(a["texto"] + " " + a["decisao"], a["natureza"]):
                linhas.append(linha)
                atas_sem_ementa += 1
            else:
                fora_de_compra += 1
    for m, edicao, data in noticias:
        linha = linha_da_noticia(m, edicao, data)
        if e_compra(m["ementa"], "Notícia de Irregularidade"):
            linhas.append(linha)
        else:
            fora_de_compra += 1
    return {"linhas": linhas, "edicoes_lidas": lidas, "decisoes_com_ementa": len(decisoes), "fora_de_compra": fora_de_compra,
            "itens_de_ata_sem_ementa_na_mesma_edicao": atas_sem_ementa, "noticias_do_mpc": len(noticias), "leituras_aplicadas": trocadas}


def ranking_das_linhas(linhas: list[dict]) -> list[dict]:
    """O ranking das causas confirmadas (grupo com_causa), com a quantidade e um exemplo de cada. Conta a causa principal e as citadas."""
    import collections
    principal: collections.Counter = collections.Counter()
    citada: collections.Counter = collections.Counter()
    exemplo: dict[str, dict] = {}
    for x in linhas:
        if x["grupo"] != "com_causa":
            continue
        principal[x["causa_id"]] += 1
        exemplo.setdefault(x["causa_id"], x)
        for c in set(x["causas"]):
            citada[c] += 1
    saida = []
    for ident, n in principal.most_common():
        e = exemplo[ident]
        saida.append({"causa_id": ident, "decisoes_com_esta_causa_principal": n, "decisoes_que_citam_esta_causa": citada[ident],
                      "exemplo": {k: e[k] for k in ("numero", "data", "link", "orgao", "municipio", "decisao", "causa", "documento", "artigo", "trecho", "como_causa")}})
    return saida


def main(argv: list[str] | None = None) -> int:
    """Linha de comando: separa as decisões das edições já baixadas e grava jsonl e resumo.

    Uso: python -m contato.decisoes_tribunais separar --txt PASTA --registros a.jsonl b.jsonl --leituras l.jsonl --saida d.jsonl --resumo r.json
    """
    import argparse
    import json
    ap = argparse.ArgumentParser(prog="decisoes_tribunais")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("separar")
    s.add_argument("--txt", required=True)
    s.add_argument("--registros", nargs="+", required=True)
    s.add_argument("--leituras", default="")
    s.add_argument("--saida", required=True)
    s.add_argument("--resumo", required=True)
    a = ap.parse_args(argv)
    datas: dict = {}
    for arq in a.registros:
        with open(arq, encoding="utf-8") as f:
            for l in f:
                if l.strip():
                    r = json.loads(l)
                    if "edicao" in r:
                        datas[r["edicao"]] = r["data"]
    leituras = []
    if a.leituras:
        with open(a.leituras, encoding="utf-8") as f:
            leituras = [json.loads(l) for l in f if l.strip()]
    r = corrida(a.txt, datas, leituras)
    with open(a.saida, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in r["linhas"])
    import collections
    contagem = collections.Counter(("contagem" if x["de_contagem"] else "resto_de_minas", x["grupo"]) for x in r["linhas"])
    resumo = {k: v for k, v in r.items() if k != "linhas"}
    resumo["linhas_por_grupo"] = {f"{k[0]}/{k[1]}": v for k, v in sorted(contagem.items())}
    resumo["ranking_contagem"] = ranking_das_linhas([x for x in r["linhas"] if x["de_contagem"]])
    resumo["ranking_resto_de_minas"] = ranking_das_linhas([x for x in r["linhas"] if not x["de_contagem"]])
    with open(a.resumo, "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
