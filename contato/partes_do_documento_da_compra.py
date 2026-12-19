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
   minuta de contrato traz dentro dela).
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

EDITAL = "edital"
TERMO_DE_REFERENCIA = "termo_de_referencia"
ESTUDO_TECNICO = "estudo_tecnico"
MINUTA_DE_CONTRATO = "minuta_de_contrato"
CONTRATO = "contrato"   # o contrato assinado de um órgão (a busca fora de Contagem, 19/12/2026). A separação nunca produz este tipo.
ANEXO = "anexo"
NAO_IDENTIFICADA = "nao_identificada"
TIPOS = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, CONTRATO, ANEXO, NAO_IDENTIFICADA)

VERSAO_DA_REGRA = "1"            # sobe quando uma regra de separação muda: o banco guarda a versão que separou cada documento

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
_MINUTA = re.compile(r"^(?:minuta\s+(?:d[eoa]s?\s+)?(?:termo\s+de\s+)?contrat\w*|minuta\s+contrato|contrato administrativo\s*n)")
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
    return {chave for chave, vezes in contagem.items() if vezes >= max(3, FRACAO_DO_CABECALHO * total)}


def _tipo_do_titulo_do_anexo(resto: str) -> str:
    if _TERMO.match(resto):
        return TERMO_DE_REFERENCIA
    if _ESTUDO.match(resto):
        return ESTUDO_TECNICO
    if _MINUTA.match(resto):
        return MINUTA_DE_CONTRATO
    return ANEXO


_ANEXO_NO_MEIO = re.compile(rf"(?P<antes>^.*?)\bANEXO\s*(?P<num>{_NUMERAL_MAIUSCULO})(?![A-Z\d])\s*[-–—:]\s*(?P<resto>\S.*)$")
MAXIMO_DE_PALAVRAS_DO_TITULO = 12


def _e_titulo_de_tipo(linha_dobrada: str) -> bool:
    """O título curto que fica sozinho na linha. A frase do corpo que a quebra de linha deixou começando por "Termo de Referência," não é."""
    return "," not in linha_dobrada and not linha_dobrada.endswith(";") and len(linha_dobrada.split()) <= MAXIMO_DE_PALAVRAS_DO_TITULO


def _titulo_da_linha(linhas: list[str], posicao: int) -> _Titulo | None:
    """O título que a linha `posicao` abre, ou None. Linha longa não é título (é frase do corpo do texto)."""
    original = linhas[posicao]
    if len(original) > MAXIMO_DO_TITULO:
        return None
    linha = dobra(original)
    casou = _ANEXO.match(linha)
    if casou and not casou["resto"].startswith(","):   # "ANEXO III, integrante deste Edital," é frase
        resto = casou["resto"].strip()
        titulo = original
        if not resto and posicao + 1 < len(linhas) and len(linhas[posicao + 1]) <= 100:
            resto = dobra(linhas[posicao + 1]).strip()
            titulo = f"{original} {linhas[posicao + 1]}"
        return _Titulo(_tipo_do_titulo_do_anexo(resto), titulo[:MAXIMO_DO_TITULO], casou["num"], posicao + 1)
    if len(original) <= 100 and _e_titulo_de_tipo(linha):
        if _TERMO.match(linha):
            return _Titulo(TERMO_DE_REFERENCIA, original, None, posicao + 1)
        if _ESTUDO.match(linha):
            return _Titulo(ESTUDO_TECNICO, original, None, posicao + 1)
        if _MINUTA.match(linha):
            return _Titulo(MINUTA_DE_CONTRATO, original, None, posicao + 1)
    return None


def _titulo_no_meio_da_linha(linhas: list[str]) -> _Titulo | None:
    """Leitura por imagem cola o logotipo ao título ("REFEITURA DE (()Transcon CONTAGEM ANEXO I - QUALIFICAÇÃO"). Só vale "ANEXO" em
    maiúsculas, com numeral e título, nas duas primeiras linhas. O título sai com o tipo certo, e a separação sai duvidosa."""
    for posicao, original in enumerate(linhas[:2]):
        achou = _ANEXO_NO_MEIO.search(original)
        if achou and not _ANEXO.match(dobra(original)) and re.search(r"[A-Za-z]", achou["antes"]):   # "15.1 ANEXO I.I" é seção, não ruído
            resto = dobra(achou["resto"]).strip()
            return _Titulo(_tipo_do_titulo_do_anexo(resto), original[achou.end("antes"):][:MAXIMO_DO_TITULO], achou["num"].lower(),
                           LINHAS_QUE_VALEM_SEGURO + 1)
    return None


def _titulo_da_pagina(linhas: list[str], primeira_pagina: bool) -> _Titulo | None:
    """O primeiro título entre as linhas do topo. Na primeira página, título explícito de tipo vale mais que o de edital."""
    topo = linhas[:LINHAS_DO_TOPO_PAGINA_1 if primeira_pagina else LINHAS_DO_TOPO]
    if (len({dobra(l) for l in topo if _ANEXO.match(dobra(l))}) >= 2 or len({dobra(l) for l in linhas if _ANEXO.match(dobra(l))}) >= 3
            or any(_INDICE.match(dobra(l)) for l in topo[:3])):
        return None   # índice, sumário ou lista de anexos: cita os títulos, não começa nenhum
    for posicao in range(len(topo)):
        achado = _titulo_da_linha(topo, posicao)
        if achado:
            return achado
    achado = _titulo_no_meio_da_linha(topo)
    if achado or not primeira_pagina:
        return achado
    for posicao, linha in enumerate(topo):
        if len(linha) <= MAXIMO_DO_TITULO and _EDITAL.match(dobra(linha)):
            return _Titulo(EDITAL, linha, None, posicao + 1)
    for posicao, linha in enumerate(topo):
        frase = _FRASE_DE_ABERTURA.match(dobra(linha))
        if frase:
            tipo = ESTUDO_TECNICO if frase["quem"].startswith("estudo") else TERMO_DE_REFERENCIA
            return _Titulo(tipo, linha[:MAXIMO_DO_TITULO], None, posicao + 1, de_frase=True)
    return None


def _pagina_sem_texto(pagina: str) -> bool:
    return len(re.sub(r"\s", "", pagina)) < CARACTERES_DE_PAGINA_SEM_TEXTO


def separar_em_partes(texto: str) -> list[Parte]:
    """As partes do texto de um arquivo da compra. Texto vazio devolve lista vazia."""
    paginas = paginas_do_texto(texto)
    if not texto.strip() or not paginas:
        return []
    todas = [_linhas(p) for p in paginas]
    cabecalhos = _cabecalhos(todas)
    sem_cabecalho = [[l for l in linhas if _chave_de_cabecalho(l) not in cabecalhos] for linhas in todas]

    inicios: list[tuple[int, _Titulo | None]] = []   # (índice da página, título) de cada parte
    aberta: str | None = None
    numerais: set[str] = set()
    for indice, linhas in enumerate(sem_cabecalho):
        titulo = _titulo_da_pagina(linhas, indice == 0)
        if indice == 0 and titulo is None and cabecalhos:
            titulo = _titulo_da_pagina(todas[0], True)   # o título do documento pode ser o próprio cabeçalho que se repete
        if titulo is None:
            if indice == 0:
                inicios.append((0, None))
                aberta = NAO_IDENTIFICADA
            continue
        if indice > 0 and titulo.numeral is not None and titulo.numeral in numerais:
            continue   # anexo com numeral que já abriu parte: é anexo da parte aberta (o da minuta, por exemplo)
        if titulo.numeral is not None:
            numerais.add(titulo.numeral)
        if indice > 0 and titulo.tipo == aberta and titulo.tipo != ANEXO:
            continue   # o mesmo tipo da parte aberta: cabeçalho repetido, não parte nova
        inicios.append((indice, titulo))
        aberta = titulo.tipo
    if not inicios or inicios[0][0] != 0:
        inicios.insert(0, (0, None))

    partes = []
    for ordem, (inicio, titulo) in enumerate(inicios):
        fim = inicios[ordem + 1][0] - 1 if ordem + 1 < len(inicios) else len(paginas) - 1
        partes.append(_montar(paginas, inicio, fim, titulo))
    return partes


def _montar(paginas: list[str], inicio: int, fim: int, titulo: _Titulo | None) -> Parte:
    motivos = []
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
        motivos.append(f"{len(sem_texto)} página(s) sem texto (escaneada sem leitura), a primeira é a {sem_texto[0]}")
    if len(paginas) == 1 and len(paginas[0]) > CARACTERES_DE_TEXTO_SEM_PAGINAS:
        motivos.append("o texto veio sem separação de páginas")
    return Parte(tipo, inicio + 1, fim + 1, texto_do_titulo, DUVIDOSA if motivos else SEGURA, "; ".join(motivos) or None)


def texto_da_parte(texto: str, parte: Parte) -> str:
    """O texto das páginas da parte (para a IA ler só ela). As páginas voltam separadas por \\f, como entraram."""
    return "\f".join(paginas_do_texto(texto)[parte.pagina_inicial - 1:parte.pagina_final])
