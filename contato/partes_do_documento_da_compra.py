"""Separa o texto do PDF de uma compra em partes (passo 0, item 0.1.3 do fluxo da compra, 19/12/2026).

Entrada: o texto de UM arquivo da compra, com as páginas separadas por \\f. É a mesma forma em que o leitor do PNCP guarda o texto
(contato/referencia_ao_plano.py, texto_do_pdf) e em que a migração 0013 o grava em texto_do_documento_da_compra.texto.
O que acontece:
1- Tira de cada página as linhas que se repetem em 30% ou mais das páginas (cabeçalho e rodapé) e o prefixo "Página N de M".
2- Procura, nas primeiras linhas de cada página, o TÍTULO de uma parte: "ANEXO <numeral> <título>", "TERMO DE REFERÊNCIA", "PROJETO BÁSICO",
   "ESTUDO TÉCNICO PRELIMINAR", "MINUTA DE CONTRATO" e, só na primeira página, o título de edital ("EDITAL", "PREGÃO ELETRÔNICO
   NÚMERO", "AVISO DE DISPENSA", "PROCESSO LICITATÓRIO"). O tipo do "ANEXO" vem do título que o segue (um anexo chamado "termo de
   referência" é termo de referência, um "minuta de contrato" é minuta, o resto é anexo).
3- Cada título abre uma parte, que vai até a página anterior ao título seguinte. Página sem título continua a parte aberta. Se a
   primeira página não tem título, a parte do começo fica "nao_identificada" (nunca é adivinhada pelo conteúdo).
4- Não abre parte: a página que lista vários anexos (índice ou sumário), o título do mesmo tipo da parte já aberta (o cabeçalho
   "ESTUDO TÉCNICO PRELIMINAR" que se repete numa página do meio), e o anexo cujo numeral já abriu uma parte (o "ANEXO I" que a
   minuta de contrato traz dentro dela), a entrada da lista de anexos que o edital traz no fim ("26. ANEXOS" e as linhas abaixo).
   Versão 3: a minuta de contrato abre parte mesmo com numeral de anexo já usado, e o anexo "DO TERMO DE REFERÊNCIA" abre dentro do termo.
Saída: lista de Parte (tipo, pagina_inicial, pagina_final contadas de 1, título como está no documento, separacao "segura" ou
"duvidosa" e o motivo da dúvida). É "segura" só quando o título aparece entre as 3 primeiras linhas da página e nada no trecho é
estranho. É "duvidosa" quando a parte é não identificada, quando o título está mais abaixo na página, quando o tipo veio de uma frase
("O presente Estudo Técnico Preliminar...") e não de um título, quando a parte tem página sem texto (escaneada sem leitura) e quando o
texto veio sem separação de páginas. Nada aqui chama rede, banco ou modelo: é texto entrando e lista saindo.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass

from contato.porta_do_cpf import corta_sem_cpf

from contato.corte_na_gravacao import corta_para_gravar

EDITAL = "edital"
TERMO_DE_REFERENCIA = "termo_de_referencia"
ESTUDO_TECNICO = "estudo_tecnico"
MINUTA_DE_CONTRATO = "minuta_de_contrato"
ATA_DE_REGISTRO_DE_PRECOS = "ata_de_registro_de_precos"
CONTRATO = "contrato"   # o contrato assinado de um órgão (a busca fora de Contagem, 19/12/2026). A separação nunca produz este tipo.
ANEXO = "anexo"
NAO_IDENTIFICADA = "nao_identificada"
TIPOS = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, ATA_DE_REGISTRO_DE_PRECOS, CONTRATO, ANEXO, NAO_IDENTIFICADA)

VERSAO_DA_REGRA = "3"            # sobe quando uma regra de separação muda: o banco guarda a versão que separou cada documento

SEGURA = "segura"
DUVIDOSA = "duvidosa"

LINHAS_DO_TOPO = 6               # onde o título de uma página é procurado (8 na primeira, que tem o título do documento)
LINHAS_DO_TOPO_PAGINA_1 = 8
LINHAS_QUE_VALEM_SEGURO = 3
MAXIMO_DO_TITULO = 160
FRACAO_DO_CABECALHO = 0.30       # a linha em 30% ou mais das páginas é cabeçalho ou rodapé
MINIMO_DE_PAGINAS_PARA_CABECALHO = 4
CARACTERES_DE_PAGINA_SEM_TEXTO = 40
CARACTERES_DE_TEXTO_SEM_PAGINAS = 6000   # texto longo e sem \f: a separação por página não é possível

_NUMERAL = r"(?:[ivxlc|]+|\d+|unico)(?:-[a-z])?(?:\.[ivxlc\d]+)*"
_NUMERAL_MAIUSCULO = r"(?:[IVXLC|]+|\d+|UNICO)(?:-[A-Z])?(?:\.[IVXLC\d]+)*"
_ANEXO = re.compile(rf"^anexo\s*(?P<num>{_NUMERAL})(?![a-z\d])\s*[-–—:.)]*\s*(?P<resto>.*)$")
_PREFIXO_DE_PAGINA = re.compile(r"^p[aá]gina\s*\d+\s*(?:de\s*\d+)?\s*", re.IGNORECASE)
_TERMO = re.compile(r"^(?:termo de referencia|projeto basico)\b")
_ESTUDO = re.compile(r"^estudo tecnico preliminar\b")
_MINUTA = re.compile(r"^(?:minuta\s+(?:d[eoa]s?\s+)?(?:termo\s+de\s+)?(?:contrat|credenciament)\w*|minuta\s+contrato|contrato administrativo\s*n)")
_ATA = re.compile(r"^(?:minuta (?:d[ea]s? )?)?ata de registro de precos?\b")
_FRASE_DE_ABERTURA = re.compile(r"^(?:o )?presente (?P<quem>estudo tecnico preliminar|termo de referencia|projeto basico)\b")
_EDITAL = re.compile(r"^(?:edital\b|minuta do edital\b|aviso (?:de )?(?:dispensa|contratacao direta|licitacao|edital)\b|processo licitatorio\b|processo de dispensa\b|"
                     r"(?:pregao|concorrencia|dispensa|inexigibilidade|credenciamento|leilao)\b.*\b(?:n[uo]mero|n[o°º.]|\d))")
_INDICE = re.compile(r"^(?:sumario|indice|lista de anexos)\b")


@dataclass(frozen=True)
class Parte:
    tipo: str
    pagina_inicial: int
    pagina_final: int
    titulo: str | None
    separacao: str   # SEGURA ou DUVIDOSA
    motivo: str | None   # por que a separação é duvidosa (None quando é segura)

    def como_dicionario(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class _Titulo:
    tipo: str
    texto: str
    numeral: str | None
    linha: int           # a posição da linha entre as do topo da página, de 1
    de_frase: bool = False   # o tipo veio de uma frase ("O presente ..."), não de um título


def dobra(texto: str) -> str:
    """Minúscula e sem acento, para casar título com ou sem acento (o OCR perde muito acento)."""
    sem_acento = unicodedata.normalize("NFD", texto)
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn").lower()


def paginas_do_texto(texto: str) -> list[str]:
    """As páginas do texto, separadas por \\f. O \\f final (que o pdfminer e o pdftotext deixam) não vira página vazia."""
    paginas = texto.split("\f")
    if len(paginas) > 1 and not paginas[-1].strip():
        paginas.pop()
    return paginas


def _linhas(pagina: str) -> list[str]:
    linhas = []
    for bruta in pagina.split("\n"):
        linha = _PREFIXO_DE_PAGINA.sub("", re.sub(r"\s+", " ", bruta).strip())
        if len(linha) >= 3:
            linhas.append(linha)
    return linhas


def _chave_de_cabecalho(linha: str) -> str:
    return re.sub(r"\d+", "#", dobra(linha))


def _cabecalhos(linhas_por_pagina: list[list[str]]) -> set[str]:
    """As linhas que se repetem em 30% ou mais das páginas. Só existem em documento de 4 páginas ou mais."""
    total = len(linhas_por_pagina)
    if total < MINIMO_DE_PAGINAS_PARA_CABECALHO:
        return set()
    contagem = Counter(chave for linhas in linhas_por_pagina for chave in {_chave_de_cabecalho(l) for l in linhas})
    candidatos = {chave for chave, vezes in contagem.items() if vezes >= max(3, FRACAO_DO_CABECALHO * total)}
    # O título de tipo ("ESTUDO TÉCNICO PRELIMINAR") que repete nas páginas de um documento só é cabeçalho se o documento inteiro o traz, da
    # primeira à última página. Num arquivo com duas partes (estudo nas páginas 1 a 5 e termo nas 7 a 14) ele é título e abre a parte.
    for chave in list(candidatos):
        paginas_com_a_linha = [i for i, linhas in enumerate(linhas_por_pagina) if any(_chave_de_cabecalho(l) == chave for l in linhas)]
        exemplo = next(l for l in linhas_por_pagina[paginas_com_a_linha[0]] if _chave_de_cabecalho(l) == chave)
        achado = _titulo_da_linha([exemplo], 0)
        if achado and achado.numeral is None and not (paginas_com_a_linha[0] == 0 and paginas_com_a_linha[-1] == total - 1):
            candidatos.discard(chave)
    return candidatos


def _tipo_do_titulo_do_anexo(resto: str) -> str:
    if _TERMO.match(resto):
        return TERMO_DE_REFERENCIA
    if _ESTUDO.match(resto):
        return ESTUDO_TECNICO
    if _MINUTA.match(resto):
        return MINUTA_DE_CONTRATO
    if _ATA.match(resto):
        return ATA_DE_REGISTRO_DE_PRECOS
    return ANEXO


_ANEXO_NO_MEIO = re.compile(rf"(?P<antes>^.*?)\bANEXO\s*(?P<num>{_NUMERAL_MAIUSCULO})(?![A-Z\d])\s*[-–—:]\s*(?P<resto>\S.*)$")
MAXIMO_DE_PALAVRAS_DO_TITULO = 12
MAXIMO_DE_PALAVRAS_COM_PONTO_FINAL = 5
TERMINAIS_DE_ITEM_DE_LISTA = (";", ",")


_CABECALHO_DE_LISTA_DE_ANEXOS = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s*)?(?:(?:d[oa]s?|lista de|relacao de)\s+)?anexos\s*:?$")
MINIMO_DE_PALAVRAS_DA_FRASE_QUE_ANUNCIA_LISTA = 4


def _e_titulo_de_tipo(linha_dobrada: str) -> bool:
    """O título curto que fica sozinho na linha. A frase do corpo que a quebra de linha deixou começando por "Termo de Referência," não é."""
    palavras = len(linha_dobrada.split())
    if linha_dobrada.endswith(".") and palavras > MAXIMO_DE_PALAVRAS_COM_PONTO_FINAL:
        return False   # "Termo de Referência e no Contrato Administrativo." é o fim de uma frase
    return "," not in linha_dobrada and not linha_dobrada.endswith(";") and palavras <= MAXIMO_DE_PALAVRAS_DO_TITULO


def _titulo_da_linha(linhas: list[str], posicao: int) -> _Titulo | None:
    """O título que a linha `posicao` abre, ou None. Linha longa não é título (é frase do corpo do texto)."""
    original = linhas[posicao]
    if len(original) > MAXIMO_DO_TITULO:
        return None
    linha = dobra(original)
    casou = _ANEXO.match(linha)
    if casou and posicao > 0 and _CABECALHO_DE_LISTA_DE_ANEXOS.match(dobra(linhas[posicao - 1])):
        return None   # entrada da lista de anexos que o edital traz no fim ("26. ANEXOS" e as linhas abaixo): cita o anexo, não abre parte
    if casou and not casou["resto"].startswith(",") and not original.endswith(TERMINAIS_DE_ITEM_DE_LISTA):   # "ANEXO III, integrante deste Edital," e o item de lista "ANEXO II - X;" são frase
        resto = casou["resto"].strip()
        titulo = original
        if not resto and posicao + 1 < len(linhas) and len(linhas[posicao + 1]) <= 100:
            resto = dobra(linhas[posicao + 1]).strip()
            titulo = f"{original} {linhas[posicao + 1]}"
            if len(resto.split()) <= 2 and posicao + 2 < len(linhas) and len(linhas[posicao + 2]) <= 100:   # "ANEXO VIII" / "MINUTA" / "ATA DE REGISTRO DE PREÇO"
                resto = dobra(f"{linhas[posicao + 1]} {linhas[posicao + 2]}").strip()
                titulo = f"{titulo} {linhas[posicao + 2]}"
        return _Titulo(_tipo_do_titulo_do_anexo(resto), corta_para_gravar(titulo, MAXIMO_DO_TITULO), casou["num"], posicao + 1)
    if len(original) <= 100 and _e_titulo_de_tipo(linha):
        if _TERMO.match(linha):
            return _Titulo(TERMO_DE_REFERENCIA, original, None, posicao + 1)
        if _ESTUDO.match(linha):
            return _Titulo(ESTUDO_TECNICO, original, None, posicao + 1)
        if _MINUTA.match(linha):
            return _Titulo(MINUTA_DE_CONTRATO, original, None, posicao + 1)
        if _ATA.match(linha):
            return _Titulo(ATA_DE_REGISTRO_DE_PRECOS, original, None, posicao + 1)
    return None


_TIPOS_DE_TITULO_SOLTO = ((_TERMO, TERMO_DE_REFERENCIA), (_ESTUDO, ESTUDO_TECNICO), (_MINUTA, MINUTA_DE_CONTRATO), (_ATA, ATA_DE_REGISTRO_DE_PRECOS))
_SEPARADOR_DE_ANEXO = re.compile(r"^anexo\s*(?:[ivxlc|]+|\d+|unico)(?:-[a-z])?(?:\.[ivxlc\d]+)*\s*[-–—:]\s*\S")
MAXIMO_DE_PALAVRAS_DO_TITULO_NO_CORPO = 16
FRACAO_DE_MAIUSCULAS_DO_TITULO_NO_CORPO = 0.9


def _titulo_no_corpo(linhas: list[str], posicao: int) -> _Titulo | None:
    """O título que fica no meio ou no pé da página, depois de texto da parte anterior. As regras são mais duras que as do topo, porque
    ali a linha também pode ser frase do corpo: o anexo precisa de separador (ANEXO IV - TÍTULO) e não pode acabar em ponto, vírgula ou
    ponto e vírgula, e o título de TR, estudo, minuta ou ata precisa estar sozinho na linha e todo em maiúsculas."""
    original = linhas[posicao]
    if len(original) > MAXIMO_DO_TITULO or original.endswith((",", ";", ".")):
        return None
    if posicao > 0 and linhas[posicao - 1].endswith(":") and len(linhas[posicao - 1].split()) >= MINIMO_DE_PALAVRAS_DA_FRASE_QUE_ANUNCIA_LISTA:
        return None   # item de lista ("Integram este Edital os seguintes anexos:"), a lista pode continuar na página seguinte
    linha = dobra(original)
    if "," in linha or len(linha.split()) > MAXIMO_DE_PALAVRAS_DO_TITULO_NO_CORPO:
        return None
    if _SEPARADOR_DE_ANEXO.match(linha):
        achado = _titulo_da_linha(linhas, posicao)
        return achado if achado and achado.numeral is not None else None
    letras = [c for c in original if c.isalpha()]
    if letras and len(linha.split()) <= 8 and sum(c.isupper() for c in letras) / len(letras) >= FRACAO_DE_MAIUSCULAS_DO_TITULO_NO_CORPO:
        for modelo, tipo in _TIPOS_DE_TITULO_SOLTO:
            if modelo.match(linha):
                return _Titulo(tipo, original, None, posicao + 1)
    return None


def _titulo_no_meio_da_linha(linhas: list[str]) -> _Titulo | None:
    """Leitura por imagem cola o logotipo ao título ("REFEITURA DE (()Transcon CONTAGEM ANEXO I - QUALIFICAÇÃO"). Só vale "ANEXO" em
    maiúsculas, com numeral e título, nas duas primeiras linhas. O título sai com o tipo certo, e a separação sai duvidosa."""
    for posicao, original in enumerate(linhas[:2]):
        achou = _ANEXO_NO_MEIO.search(original)
        if achou and not _ANEXO.match(dobra(original)) and re.search(r"[A-Za-z]", achou["antes"]):   # "15.1 ANEXO I.I" é seção, não ruído
            resto = dobra(achou["resto"]).strip()
            return _Titulo(_tipo_do_titulo_do_anexo(resto), corta_para_gravar(original[achou.end("antes"):], MAXIMO_DO_TITULO), achou["num"].lower(),
                           LINHAS_QUE_VALEM_SEGURO + 1)
    return None


_TITULO_SOLTO_NO_MEIO = re.compile(r"\b(?P<titulo>(?:TERMO DE REFER[EÊ]NCIA|PROJETO B[AÁ]SICO|ESTUDO T[EÉ]CNICO PRELIMINAR|MINUTA D[EOA] CONTRATO|"
                                   r"ATA DE REGISTRO DE PRE[CÇ]OS?)(?: [A-ZÀ-Ý/]+){0,3})\s*$")
_LIGACOES = frozenset(["de", "do", "da", "dos", "das", "o", "a", "os", "as", "com", "ao", "aos", "no", "na", "nos", "nas", "pelo", "pela", "conforme", "segundo", "neste", "nesse", "deste", "desse", "este", "esse", "e", "ou", "em", "por", "para", "seu", "sua", "um", "uma", "que", "se"])
MAXIMO_DE_CARACTERES_DO_RUIDO = 40


def _titulo_solto_no_meio_da_linha(linhas: list[str]) -> _Titulo | None:
    """Leitura por imagem cola o logotipo ao título ("és CONTAGEM Sus TERMO DE REFERÊNCIA / PROJETO BÁSICO"). Vale o título de tipo, todo em
    maiúsculas, que fecha a linha depois de um ruído curto das três primeiras linhas, quando o ruído não termina em palavra de ligação
    ("DE ACORDO COM O TERMO DE REFERÊNCIA" é frase). A separação sai duvidosa, porque o título não está no começo da linha."""
    for posicao, original in enumerate(linhas[:LINHAS_QUE_VALEM_SEGURO]):
        achou = _TITULO_SOLTO_NO_MEIO.search(original)
        if not achou or achou.start() == 0:
            continue
        antes = original[:achou.start()].strip()
        if not antes or len(antes) > MAXIMO_DE_CARACTERES_DO_RUIDO or dobra(antes.split()[-1]) in _LIGACOES:
            continue
        titulo = achou["titulo"]
        tipo = _titulo_da_linha([titulo], 0)
        if tipo:
            return _Titulo(tipo.tipo, titulo, None, LINHAS_QUE_VALEM_SEGURO + 1)
    return None


def _e_pagina_de_indice(linhas: list[str]) -> bool:
    topo = linhas[:LINHAS_DO_TOPO]
    return (len({dobra(l) for l in topo if _ANEXO.match(dobra(l))}) >= 2 or len({dobra(l) for l in linhas if _ANEXO.match(dobra(l))}) >= 3
            or any(_INDICE.match(dobra(l)) for l in topo[:3]))


_ANEXO_DA_PARTE = {TERMO_DE_REFERENCIA: r"(?:termo de referencia|projeto basico)", MINUTA_DE_CONTRATO: r"(?:contrato|termo de credenciamento)",
                   ESTUDO_TECNICO: r"estudo tecnico", ATA_DE_REGISTRO_DE_PRECOS: r"ata\b"}


def _chave_do_anexo(titulo: _Titulo, aberta: str | None = None) -> str | None:
    """A identidade do anexo, para o numeral que se repete. Em geral é só o numeral: o "ANEXO I" solto que a minuta ou o termo trazem dentro de
    si é o mesmo "ANEXO I" que já abriu parte. Quando o título diz que o anexo é DA parte aberta ("ANEXO I DO TERMO DE REFERÊNCIA - ESPECIFICAÇÃO"
    dentro do termo, "ANEXO I DO CONTRATO ADMINISTRATIVO" dentro da minuta), o numeral mais as três primeiras palavras do título o identificam."""
    if titulo.numeral is None:
        return None
    casou = _ANEXO.match(dobra(titulo.texto))
    modelo = _ANEXO_DA_PARTE.get(aberta or "")
    if casou and modelo and re.match(rf"^d[oa]s? {modelo}", casou["resto"].strip()):
        return f"{titulo.numeral}|{' '.join(casou['resto'].split()[:3])}"
    return titulo.numeral


def _titulo_da_pagina(linhas: list[str], primeira_pagina: bool) -> _Titulo | None:
    """O título que abre uma parte nesta página. Primeiro o das linhas do topo (na primeira página, título explícito de tipo vale mais que
    o de edital), depois o que fica no meio ou no pé da página (a parte começa na página dele, e a separação sai duvidosa)."""
    if _e_pagina_de_indice(linhas):
        return None   # índice, sumário ou lista de anexos: cita os títulos, não começa nenhum
    topo = linhas[:LINHAS_DO_TOPO_PAGINA_1 if primeira_pagina else LINHAS_DO_TOPO]
    for posicao in range(len(topo)):
        achado = _titulo_da_linha(topo, posicao)
        if achado:
            return achado
    achado = _titulo_no_meio_da_linha(topo) or _titulo_solto_no_meio_da_linha(topo)
    if achado:
        return achado
    if primeira_pagina:
        for posicao, linha in enumerate(topo):
            if len(linha) <= MAXIMO_DO_TITULO and _EDITAL.match(dobra(linha)):
                return _Titulo(EDITAL, linha, None, posicao + 1)
        for posicao, linha in enumerate(topo):
            frase = _FRASE_DE_ABERTURA.match(dobra(linha))
            if frase:
                tipo = ESTUDO_TECNICO if frase["quem"].startswith("estudo") else TERMO_DE_REFERENCIA
                return _Titulo(tipo, corta_para_gravar(linha, MAXIMO_DO_TITULO), None, posicao + 1, de_frase=True)
    return next((t for t in (_titulo_no_corpo(linhas, i) for i in range(len(linhas))) if t), None)


def _titulos_no_corpo(linhas: list[str]) -> list[_Titulo]:
    """Todas as linhas da página com cara de título (as regras do corpo da página), para conferir o que ficou dentro de uma parte."""
    if _e_pagina_de_indice(linhas):
        return []
    return [t for t in (_titulo_no_corpo(linhas, i) for i in range(len(linhas))) if t]


_LIXO_DE_FONTE = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\ufffd]|\(cid:\d+\)")
FRACAO_DE_LIXO_DA_PAGINA_ILEGIVEL = 0.01
MINIMO_DE_LIXO_DA_PAGINA_ILEGIVEL = 8


def pagina_ilegivel(pagina: str) -> bool:
    """A página cujo texto é lixo: o PDF com fonte sem mapa de caracteres (Type 3) devolve símbolos de controle e "(cid:N)" no lugar das letras.
    Português legível não tem esses caracteres, e as páginas ruins medidas em 19/12/2026 passam de 2,8% deles, então 1% ou 8 ocorrências corta."""
    sem_espaco = re.sub(r"\s", "", pagina)
    lixo = len(_LIXO_DE_FONTE.findall(pagina))
    return len(sem_espaco) >= CARACTERES_DE_PAGINA_SEM_TEXTO and (lixo >= MINIMO_DE_LIXO_DA_PAGINA_ILEGIVEL or lixo / len(sem_espaco) >= FRACAO_DE_LIXO_DA_PAGINA_ILEGIVEL)


def _pagina_sem_texto(pagina: str) -> bool:
    return len(re.sub(r"\s", "", pagina)) < CARACTERES_DE_PAGINA_SEM_TEXTO or pagina_ilegivel(pagina)


LINHAS_DO_PE_DA_PAGINA = 2


def _no_pe_da_pagina(linhas: list[str], titulo: _Titulo) -> bool:
    """O título que abriu a parte está nas últimas linhas da página, sem o texto da parte depois dele."""
    return titulo.linha > LINHAS_QUE_VALEM_SEGURO and titulo.linha > len(linhas) - LINHAS_DO_PE_DA_PAGINA - 1


def separar_em_partes(texto: str) -> list[Parte]:
    """As partes do texto de um arquivo da compra. Texto vazio devolve lista vazia."""
    paginas = paginas_do_texto(texto)
    if not texto.strip() or not paginas:
        return []
    todas = [_linhas(p) for p in paginas]
    cabecalhos = _cabecalhos(todas)
    sem_cabecalho = [[l for l in linhas if _chave_de_cabecalho(l) not in cabecalhos] for linhas in todas]

    no_corpo = [_titulos_no_corpo(linhas) for linhas in sem_cabecalho]
    inicios: list[tuple[int, _Titulo | None]] = []   # (índice da página, título) de cada parte
    aberta: str | None = None
    numerais: dict[str, str] = {}   # chave do anexo -> tipo que ela abriu
    ultimo_tipo_de_parte_principal: str | None = None
    repetidos: set[int] = set()     # posições de `inicios` cujo numeral de anexo já tinha aberto outra parte
    for indice, linhas in enumerate(sem_cabecalho):
        titulo = _titulo_da_pagina(linhas, indice == 0)
        if indice == 0 and titulo is None and cabecalhos:
            titulo = _titulo_da_pagina(todas[0], True)   # o título do documento pode ser o próprio cabeçalho que se repete
        if titulo is None:
            if indice == 0:
                inicios.append((0, None))
                aberta = NAO_IDENTIFICADA
            continue
        chave = _chave_do_anexo(titulo, aberta)
        numeral_repetido = chave is not None and any(k.split("|")[0] == titulo.numeral for k in numerais)
        if indice > 0 and chave is not None and titulo.tipo != MINUTA_DE_CONTRATO and (
                chave in numerais or ('|' not in chave and numeral_repetido)):
            continue   # o mesmo anexo, com o mesmo título, que já abriu parte: é a citação dele dentro da parte aberta (a minuta traz um)
        if chave is not None:
            numerais[chave] = titulo.tipo
        if indice > 0 and titulo.tipo == aberta and titulo.tipo != ANEXO and titulo.numeral is None:
            if inicios[-1][0] == indice - 1 and inicios[-1][1] is not None and _no_pe_da_pagina(sem_cabecalho[indice - 1], inicios[-1][1]):
                inicios[-1] = (indice, titulo)   # o título ficou sozinho no pé da página anterior e a capa do mesmo tipo está nesta: a parte começa aqui
            continue   # o mesmo tipo da parte aberta: cabeçalho repetido, não parte nova
        if titulo.tipo != ANEXO:
            if titulo.tipo == ultimo_tipo_de_parte_principal:
                for velha in [k for k, tipo in numerais.items() if tipo == ANEXO]:
                    del numerais[velha]   # a segunda minuta do arquivo traz de novo os anexos dela, com os mesmos numerais da primeira
            ultimo_tipo_de_parte_principal = titulo.tipo
        if numeral_repetido:
            repetidos.add(len(inicios))
        inicios.append((indice, titulo))
        aberta = titulo.tipo
        for outro in no_corpo[indice]:   # anexo novo na mesma página (o ANEXO VII abre a página e o VIII fecha): outra parte, que divide a página
            if outro.tipo == ANEXO and outro.numeral is not None and _chave_do_anexo(outro, aberta) not in numerais:
                numerais[_chave_do_anexo(outro, aberta)] = ANEXO
                inicios.append((indice, outro))
                aberta = ANEXO
    if not inicios or inicios[0][0] != 0:
        inicios.insert(0, (0, None))

    abridores = {(indice, titulo.texto) for indice, titulo in inicios if titulo}
    partes = []
    for ordem, (inicio, titulo) in enumerate(inicios):
        proximo = inicios[ordem + 1][0] if ordem + 1 < len(inicios) else len(paginas)
        fim = max(inicio, proximo - 1)
        divide = proximo == inicio or (ordem > 0 and inicios[ordem - 1][0] == inicio)
        partes.append(_montar(paginas, inicio, fim, titulo, _titulo_estranho_dentro(no_corpo, inicio, fim, titulo, abridores), divide, ordem in repetidos, ordem + 1 in repetidos))
    return partes


def _titulo_estranho_dentro(no_corpo: list[list[_Titulo]], inicio: int, fim: int, titulo: _Titulo | None, abridores: set | None = None) -> str | None:
    """Uma linha com cara de título dentro da parte (um segundo título na página que a abriu, ou um anexo que não abriu parte porque o numeral
    se repete) tira a separação de segura. O mesmo tipo que a parte já tem (o cabeçalho "TERMO DE REFERÊNCIA" que se repete) não conta."""
    tipo = titulo.tipo if titulo else None
    for indice in range(inicio, fim + 1):
        for achado in no_corpo[indice]:
            if titulo and indice == inicio and (titulo.texto.startswith(achado.texto) or achado.texto.startswith(titulo.texto)):
                continue   # é o próprio título que abriu a parte
            if achado.numeral is None and achado.tipo == tipo:
                continue
            if abridores and (indice, achado.texto) in abridores:
                continue   # é o título de outra parte, que abriu na mesma página
            return f"há linha com cara de título dentro da parte, na página {indice + 1}: {corta_sem_cpf(achado.texto, 60)}"
    return None


def _montar(paginas: list[str], inicio: int, fim: int, titulo: _Titulo | None, titulo_dentro: str | None = None, divide_pagina: bool = False, numeral_repetido: bool = False, fim_incerto: bool = False) -> Parte:
    motivos = []
    if fim_incerto:
        motivos.append("a parte seguinte abriu com um numeral de anexo que já tinha aberto outra parte, então o fim desta é incerto")
    if numeral_repetido:
        motivos.append("o numeral do anexo já tinha aberto outra parte")
    if divide_pagina:
        motivos.append("a página de abertura é dividida com outra parte (dois títulos na mesma página)")
    if titulo_dentro:
        motivos.append(titulo_dentro)
    if titulo is None:
        motivos.append("a primeira página não tem título de parte")
        tipo, texto_do_titulo = NAO_IDENTIFICADA, None
    else:
        tipo, texto_do_titulo = titulo.tipo, titulo.texto
        if titulo.de_frase:
            motivos.append("o tipo veio de uma frase do texto, não de um título")
        elif titulo.linha > LINHAS_QUE_VALEM_SEGURO:
            motivos.append(f"o título está na linha {titulo.linha} da página")
    sem_texto = [i + 1 for i in range(inicio, fim + 1) if _pagina_sem_texto(paginas[i])]
    if sem_texto:
        motivos.append(f"{len(sem_texto)} página(s) sem texto legível (escaneada sem leitura ou fonte sem mapa de caracteres), a primeira é a {sem_texto[0]}")
    if len(paginas) == 1 and len(paginas[0]) > CARACTERES_DE_TEXTO_SEM_PAGINAS:
        motivos.append("o texto veio sem separação de páginas")
    return Parte(tipo, inicio + 1, fim + 1, texto_do_titulo, DUVIDOSA if motivos else SEGURA, "; ".join(motivos) or None)


def texto_da_parte(texto: str, parte: Parte) -> str:
    """O texto das páginas da parte (para a IA ler só ela). As páginas voltam separadas por \\f, como entraram."""
    return "\f".join(paginas_do_texto(texto)[parte.pagina_inicial - 1:parte.pagina_final])
