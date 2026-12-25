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
"duvidosa" e o motivo da dúvida). É "segura" quando o título aparece entre as 3 primeiras linhas da página e nada no trecho é
estranho. É "duvidosa" quando a parte é não identificada, quando o título está mais abaixo na página, quando o tipo veio de uma frase
("O presente Estudo Técnico Preliminar...") e não de um título, quando a parte tem página sem texto (escaneada sem leitura) e quando o
texto veio sem separação de páginas. Desde a versão 4 o texto da parte pode tirar algumas dessas dúvidas (item c, abaixo). Nada aqui chama rede,
banco ou modelo: é texto entrando e lista saindo.

Versão 4 (24/12/2026, medida em 871 documentos da base): só a parte segura chega ao redator, e ela errava nos dois sentidos.
a) A folha de rosto do anexo (o título e até LETRAS_DA_FOLHA_DE_ROSTO letras) saía como termo seguro em 48 compras. Agora é duvidosa.
b) O fim de uma frase abria parte ("... conforme especificado no item 4 do" e, na página seguinte, "Estudo Técnico Preliminar."), e a
   citação de um anexo também ("Anexo X deste Edital."). Nenhuma das duas abre mais.
c) O termo de verdade ficava duvidoso em 146 compras: o timbre empurrava o título para a quarta linha, o termo começava no meio da página
   depois do fim do edital, ou o anexo do próprio termo vinha logo depois. A dúvida agora cai quando o TEXTO da parte prova o que o título
   diz: ele trata dos assuntos de um termo (ASSUNTOS, contados de MINIMO_DE_ASSUNTOS em diante) e a numeração começa do 1. No termo e no
   estudo essa prova só aceita o duvidoso, porque há termo curto que não trata de tudo. No edital ela também recusa, porque a errata e o
   termo de ratificação trazem o mesmo título dele, que é o número da compra.
d) A parte que começa no meio da página traz só o texto dela, a partir do título, e o que vem antes fica com a parte anterior. As duas
   partes têm então a mesma página, uma até o título e a outra a partir dele.
e) No texto cortado no teto do banco, a última parte é duvidosa, porque o fim dela ficou de fora.
f) A leitura de todas as compras com termo ou estudo seguro, por outro caminho, achou o que sobrava: o estudo que vem como apenso, apêndice ou anexo do termo
   ficava dentro dele, a página que abre com um "ANEXO I" sem nome e traz logo o anexo seguinte passava por índice, o resto curto do termo no alto da página ia
   com o estudo, e o título com ponto e vírgula ou abaixo do último item da lista de anexos não abria o termo.
O que é só de um arquivo antigo não vira regra: fica na lista de contato/correcao_das_partes.py, com as páginas conferidas a olho.
"""
from __future__ import annotations

import functools
import re
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, replace

from contato.porta_do_cpf import corta_sem_cpf

EDITAL = "edital"
TERMO_DE_REFERENCIA = "termo_de_referencia"
ESTUDO_TECNICO = "estudo_tecnico"
MINUTA_DE_CONTRATO = "minuta_de_contrato"
ATA_DE_REGISTRO_DE_PRECOS = "ata_de_registro_de_precos"
CONTRATO = "contrato"   # o contrato assinado de um órgão (a busca fora de Contagem, 19/12/2026). A separação nunca produz este tipo.
ANEXO = "anexo"
NAO_IDENTIFICADA = "nao_identificada"
TIPOS = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, ATA_DE_REGISTRO_DE_PRECOS, CONTRATO, ANEXO, NAO_IDENTIFICADA)

VERSAO_DA_REGRA = "4"            # sobe quando uma regra de separação muda: o banco guarda a versão que separou cada documento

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
# Medido em 24/12/2026 na base inteira: além do cabeçalho, do rodapé e do título, as folhas de rosto têm de 0 a 151 letras, e a menor parte de
# verdade desses tipos tem 728. O anexo fica de fora, porque existe declaração de três linhas.
LETRAS_DA_FOLHA_DE_ROSTO = 300
LETRAS_DO_TIMBRE = 120           # o que pode haver acima do título sem ser texto da parte anterior: o nome do órgão, da secretaria e o endereço

_NUMERAL = r"(?:[ivxlc|]+|\d+|unico)(?:-[a-z])?(?:\.[ivxlc\d]+)*"
_NUMERAL_MAIUSCULO = r"(?:[IVXLC|]+|\d+|UNICO)(?:-[A-Z])?(?:\.[IVXLC\d]+)*"
_ANEXO = re.compile(rf"^anexo\s*(?P<num>{_NUMERAL})(?![a-z\d])\s*[-–—:.)]*\s*(?P<resto>.*)$")
_PREFIXO_DE_PAGINA = re.compile(r"^p[aá]gina\s*\d+\s*(?:de\s*\d+)?\s*", re.IGNORECASE)
_TERMO = re.compile(r"^(?:termo de referencia|projeto basico)\b")
_ESTUDO = re.compile(r"^(?:etp\s*[-–\u2014:]?\s*)?estudo tecnico preliminar\b")
_MINUTA = re.compile(r"^(?:minuta\s+(?:d[eoa]s?\s+)?(?:termo\s+de\s+)?(?:contrat|credenciament)\w*|minuta\s+contrato|contrato administrativo\s*n)")
_ATA = re.compile(r"^(?:minuta (?:d[ea]s? )?)?ata de registro de precos?\b")
# O estudo que vem como apenso, apêndice ou anexo do próprio termo: "APENDICE DO ANEXO I – ESTUDO TÉCNICO PRELIMINAR", "ANEXO VII DO TERMO DE REFERÊNCIA - ESTUDO
# TÉCNICO PRELIMINAR". O numeral é dele, e não do edital, então não conta como anexo repetido.
_ESTUDO_DO_TERMO = re.compile(r"^(?:(?:apenso|apendice)\b[^.;,]{0,60}?|anexo\s*[ivxlc|\d]+\s*(?:d[oe]|ao)\s*(?:termo de referencia|projeto basico)|anexo unico\s*(?:d[oe]|ao)?\s*(?:termo de referencia|projeto basico))"
                              r"\s*[-–\u2014:]?\s*(?:etp\s*[-–\u2014:]?\s*)?(?<!do )(?<!de )(?<!ao )estudo tecnico preliminar\b")
_FRASE_DE_ABERTURA = re.compile(r"^(?:o )?presente (?P<quem>estudo tecnico preliminar|termo de referencia|projeto basico)\b")
_EDITAL = re.compile(r"^(?:edital\b|minuta do edital\b|aviso (?:de )?(?:dispensa|contratacao direta|licitacao|edital)\b|processo licitatorio\b|processo de dispensa\b|"
                     r"(?:pregao|concorrencia|dispensa|inexigibilidade|credenciamento|leilao)\b.*\b(?:n[uo]mero|n[o°º.]|\d))")
_INDICE = re.compile(r"^(?:sumario|indice(?! d[eoa]s? (?!anexos))|lista de anexos)\b")   # o "Índice de Avarias" é uma linha de tabela


@dataclass(frozen=True)
class Parte:
    tipo: str
    pagina_inicial: int
    pagina_final: int
    titulo: str | None
    separacao: str   # SEGURA ou DUVIDOSA
    motivo: str | None   # por que a separação é duvidosa (None quando é segura)
    # A página dividida com a parte vizinha: onde o texto desta começa na primeira página e onde ele acaba na última. None é a página inteira.
    comeca_em: int | None = None
    acaba_em: int | None = None

    def como_dicionario(self) -> dict:
        """Os seis campos que o banco guarda. O corte da página não vai: ele já está no texto que texto_da_parte devolve."""
        return {c: v for c, v in asdict(self).items() if c not in ("comeca_em", "acaba_em")}


@dataclass(frozen=True)
class _Titulo:
    tipo: str
    texto: str
    numeral: str | None
    linha: int           # a posição da linha entre as do topo da página, de 1
    de_frase: bool = False   # o tipo veio de uma frase ("O presente ..."), não de um título
    dentro_da_linha: int | None = None   # o título está no meio da linha de número este (de 0), depois do logotipo ou do timbre

    @property
    def lugar(self) -> int:
        """O índice, a partir de 0, da linha da página em que o título está."""
        return self.linha - 1 if self.dentro_da_linha is None else self.dentro_da_linha


_ACENTOS = re.compile("[\u0300-\u036f]+")          # os acentos do português, depois de separados da letra
_DEPOIS_DOS_ACENTOS = re.compile("[\u0370-\U0010ffff]")


@functools.lru_cache(maxsize=32768)
def dobra(texto: str) -> str:
    """Minúscula e sem acento, para casar título com ou sem acento (o OCR perde muito acento). A mesma linha passa aqui várias vezes."""
    if texto.isascii():
        return texto.lower()
    limpo = _ACENTOS.sub("", unicodedata.normalize("NFD", texto))
    if _DEPOIS_DOS_ACENTOS.search(limpo):   # sinal de outro alfabeto ou travessão: confere letra por letra
        limpo = "".join(c for c in limpo if c < "\u0370" or unicodedata.category(c) != "Mn")
    return limpo.lower()


def paginas_do_texto(texto: str) -> list[str]:
    """As páginas do texto, separadas por \\f. O \\f final (que o pdfminer e o pdftotext deixam) não vira página vazia."""
    paginas = texto.split("\f")
    if len(paginas) > 1 and not paginas[-1].strip():
        paginas.pop()
    return paginas


def _linhas_e_lugares(pagina: str) -> tuple[list[str], list[int]]:
    """As linhas da página, limpas, e a posição de cada uma no texto da página, para cortar a página no título."""
    linhas, lugares, lugar = [], [], 0
    for bruta in pagina.split("\n"):
        linha = _PREFIXO_DE_PAGINA.sub("", " ".join(bruta.split()))
        if len(linha) >= 3:
            linhas.append(linha)
            lugares.append(lugar)
        lugar += len(bruta) + 1
    return linhas, lugares


def _linhas(pagina: str) -> list[str]:
    return _linhas_e_lugares(pagina)[0]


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


# A linha de cima da "ATA DE REGISTRO DE PREÇO N°011/2025" que é só mais um item da lista de contratos parecidos de outros órgãos. No alto da página o processo e
# o pregão não contam, porque a minuta da própria ata também os traz ali.
_CONTRATO_DE_OUTRO_ORGAO = re.compile(r"^(?:contrato|ata de registro)\b.*\d+\s*[/.]\s*\d{2,4}")
_REFERENCIA_DE_PRECO = re.compile(r"^(?:contrato|ata de registro|processo|pregao|nota de empenho|dispensa)\b.*\d+\s*[/.]\s*\d{2,4}")
# O que vem antes do "ANEXO" quando ele não é título: a letra do item de lista ("C) ANEXO III - MINUTA") e a frase que o cita ("... os equipamentos (ANEXO II – RELAÇÃO").
_ANTES_DO_ANEXO_CITADO = re.compile(r"^\W*(?:[A-Za-z]|\d{1,2}|[IVX]+)\s*[).–-]\s*$|^\s*[a-zà-ý]|\(\s*$")
_ANEXO_NO_MEIO = re.compile(rf"\bANEXO\s*(?P<num>{_NUMERAL_MAIUSCULO})(?![A-Z\d])\s*[-–\u2014:]\s*(?=\S)")
_COMECO_DA_PRIMEIRA_SECAO = re.compile(r"\s+1\s*(?:[.)–\u2014-]|\.\s*1\b)\s*.*$")
VIZINHANCA_DA_LISTA = 120        # letras depois de "ANEXO I - TÍTULO" em que outro anexo citado diz que é lista
MAXIMO_DE_PALAVRAS_DO_TITULO = 12
MAXIMO_DE_PALAVRAS_COM_PONTO_FINAL = 5
TERMINAIS_DE_ITEM_DE_LISTA = (";", ",")


_CABECALHO_DE_LISTA_DE_ANEXOS = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s*)?(?:(?:d[oa]s?|lista de|relacao de)\s+)?anexos\s*:?$")
MINIMO_DE_PALAVRAS_DA_FRASE_QUE_ANUNCIA_LISTA = 4


_LIGACOES = frozenset(["de", "do", "da", "dos", "das", "o", "a", "os", "as", "com", "ao", "aos", "no", "na", "nos", "nas", "pelo", "pela", "conforme", "segundo", "neste", "nesse", "deste", "desse", "este", "esse", "e", "ou", "em", "por", "para", "seu", "sua", "um", "uma", "que", "se"])
_DEIXAM_A_FRASE_ABERTA = _LIGACOES | {"nesta", "nessa", "desta", "dessa", "esta", "essa", "constante", "constantes", "presente", "referido", "respectivo", "item", "itens"}
FRACAO_DE_MAIUSCULAS_DO_TITULO = 0.8
PALAVRAS_DE_UMA_FRASE = 5
# O que o topo da página traz antes do título: o órgão, a secretaria, o endereço e as marcas do formulário. Não conta como linha acima do título.
_TIMBRE = re.compile(r"^\W*(?:(?:prefeitura|municipio|camara|governo|estado|secretaria|subsecretaria|superintendencia|diretoria|departamento|coordenadoria|coordenacao|gerencia|"
                     r"gabinete|fundo|fundacao|autarquia|ministerio|universidade|instituto|unidade|folha|pagina|completo|simplificado|www|https?|rua|avenida|praca|fone|telefone|tel|cep|e-?mail)\b|av\.)")
# A citação de um anexo dentro de uma frase: "Anexo X deste Edital", "Anexo XXVI da Portaria de Consolidação nº 2"
_CITACAO_DE_ANEXO = re.compile(r"^(?:\(|(?:n|d)?est[ea]s?\b|(?:n|d)?ess[ea]s?\b|[nd][oa] presente\b)")
_ANEXO_DE_NORMA = re.compile(r"^d[oa]s?\s+(?:portaria|instrucao normativa|in\b|lei\b|decreto|resolucao|norma\b)")


def _fracao_de_maiusculas(texto: str) -> float:
    letras = [c for c in texto if c.isalpha()]
    return sum(c.isupper() for c in letras) / len(letras) if letras else 0.0


def _ultima_fora_do_timbre(linhas: list[str]) -> str | None:
    return next((linha for linha in reversed(linhas) if not _TIMBRE.match(dobra(linha))), None)


def _deixa_a_frase_aberta(linha: str | None) -> bool:
    """A linha acaba em palavra de ligação ("conforme exigido neste", "conforme,"): a frase continua na linha de baixo ou na página seguinte."""
    palavras = dobra(linha or "").rstrip(" ,").split()
    return bool(palavras) and palavras[-1] in _DEIXAM_A_FRASE_ABERTA


def _e_fim_de_frase(original: str, na_mesma_pagina: str | None, na_pagina_anterior: str | None) -> bool:
    """O título de tipo que é só o fim de uma frase: "... conforme especificado no item 4 do" e, na linha de baixo ou no topo da página seguinte,
    "Estudo Técnico Preliminar." O título todo em maiúsculas só perde para uma frase da mesma página: no topo ele é o cabeçalho do formulário, que
    corta a frase da página anterior no meio, e a leitura por imagem deixa restos do logotipo acima dele."""
    if _fracao_de_maiusculas(original) < FRACAO_DE_MAIUSCULAS_DO_TITULO:
        return original.endswith(".") or _deixa_a_frase_aberta(na_mesma_pagina or na_pagina_anterior)
    return _deixa_a_frase_aberta(na_mesma_pagina) and len(na_mesma_pagina.split()) >= PALAVRAS_DE_UMA_FRASE


def _e_citacao_de_anexo(original: str, resto: str, anterior: str | None) -> bool:
    """O anexo citado no meio de uma frase, que não abre parte: o que é "deste Edital", o que é de uma norma e, depois de uma linha que deixou a
    frase aberta, o que não tem título próprio em maiúsculas ("... pelo mesmo Responsável Técnico, conforme," e "ANEXO VI.")."""
    em_maiusculas = _fracao_de_maiusculas(original) >= FRACAO_DE_MAIUSCULAS_DO_TITULO
    if _ANEXO_DE_NORMA.match(resto) or (_CITACAO_DE_ANEXO.match(resto) and not em_maiusculas):
        return True
    return _deixa_a_frase_aberta(anterior) and not (em_maiusculas and re.search(r"[a-z]{3}", resto))


def _e_titulo_de_tipo(linha_dobrada: str) -> bool:
    """O título curto que fica sozinho na linha. A frase do corpo que a quebra de linha deixou começando por "Termo de Referência," não é."""
    palavras = len(linha_dobrada.split())
    if linha_dobrada.endswith(".") and palavras > MAXIMO_DE_PALAVRAS_COM_PONTO_FINAL:
        return False   # "Termo de Referência e no Contrato Administrativo." é o fim de uma frase
    return "," not in linha_dobrada and not linha_dobrada.endswith(";") and palavras <= MAXIMO_DE_PALAVRAS_DO_TITULO


def _titulo_com_ponto_e_virgula(linhas: list[str], posicao: int) -> bool:
    """O "ANEXO II - TERMO DE REFERÊNCIA;" que abre o termo: tem a seção 1 na linha vizinha e nenhum outro anexo ao lado. Na lista de anexos do edital a linha
    termina igual, e a vizinha é o anexo seguinte."""
    vizinhas = linhas[max(0, posicao - 1):posicao] + linhas[posicao + 1:posicao + 3]
    casou = _ANEXO.match(dobra(linhas[posicao]))
    return (linhas[posicao].endswith(";") and casou is not None and _tipo_do_titulo_do_anexo(casou["resto"].strip()) in (TERMO_DE_REFERENCIA, ESTUDO_TECNICO)
            and not any(re.search(r"\banexo\b", dobra(l)) for l in vizinhas) and _abre_na_secao_1(vizinhas) is True)


def _titulo_da_linha(linhas: list[str], posicao: int, fim_da_pagina_anterior: str | None = None) -> _Titulo | None:
    """O título que a linha `posicao` abre, ou None. Linha longa não é título (é frase do corpo do texto)."""
    original = linhas[posicao]
    if len(original) > MAXIMO_DO_TITULO:
        return None
    acima = _ultima_fora_do_timbre(linhas[:posicao])   # entre a frase e o título pode estar só o timbre da página
    linha = dobra(original)
    if _ESTUDO_DO_TERMO.match(linha) and not original.endswith((".", *TERMINAIS_DE_ITEM_DE_LISTA)):
        return _Titulo(ESTUDO_TECNICO, original, None, posicao + 1)
    casou = _ANEXO.match(linha)
    if casou and _e_citacao_de_anexo(original, casou["resto"].strip(), acima or fim_da_pagina_anterior):
        return None
    if casou and posicao > 0 and _CABECALHO_DE_LISTA_DE_ANEXOS.match(dobra(linhas[posicao - 1])):
        return None   # entrada da lista de anexos que o edital traz no fim ("26. ANEXOS" e as linhas abaixo): cita o anexo, não abre parte
    # "ANEXO III, integrante deste Edital," e o item de lista "ANEXO II - X;" são frase
    if casou and not casou["resto"].startswith(",") and (not original.endswith(TERMINAIS_DE_ITEM_DE_LISTA) or _titulo_com_ponto_e_virgula(linhas, posicao)):
        resto = casou["resto"].strip()
        titulo = original
        if not resto and posicao + 1 < len(linhas) and len(linhas[posicao + 1]) <= 100:
            resto = dobra(linhas[posicao + 1]).strip()
            titulo = f"{original} {linhas[posicao + 1]}"
            if len(resto.split()) <= 2 and posicao + 2 < len(linhas) and len(linhas[posicao + 2]) <= 100:   # "ANEXO VIII" / "MINUTA" / "ATA DE REGISTRO DE PREÇO"
                resto = dobra(f"{linhas[posicao + 1]} {linhas[posicao + 2]}").strip()
                titulo = f"{titulo} {linhas[posicao + 2]}"
        return _Titulo(_tipo_do_titulo_do_anexo(resto), titulo[:MAXIMO_DO_TITULO], casou["num"], posicao + 1)
    if len(original) <= 100 and _e_titulo_de_tipo(linha) and not _e_fim_de_frase(original, acima, fim_da_pagina_anterior):
        if _TERMO.match(linha):
            return _Titulo(TERMO_DE_REFERENCIA, original, None, posicao + 1)
        if _ESTUDO.match(linha):
            return _Titulo(ESTUDO_TECNICO, original, None, posicao + 1)
        if _MINUTA.match(linha):
            return _Titulo(MINUTA_DE_CONTRATO, original, None, posicao + 1)
        if _ATA.match(linha) and not (posicao > 0 and _CONTRATO_DE_OUTRO_ORGAO.match(dobra(linhas[posicao - 1]))):
            return _Titulo(ATA_DE_REGISTRO_DE_PRECOS, original, None, posicao + 1)
    return None


_TIPOS_DE_TITULO_SOLTO = ((_TERMO, TERMO_DE_REFERENCIA), (_ESTUDO, ESTUDO_TECNICO), (_MINUTA, MINUTA_DE_CONTRATO), (_ATA, ATA_DE_REGISTRO_DE_PRECOS))
_SEPARADOR_DE_ANEXO = re.compile(r"^anexo\s*(?:[ivxlc|]+|\d+|unico)(?:-[a-z])?(?:\.[ivxlc\d]+)*\s*[-–—:]\s*\S")
MAXIMO_DE_PALAVRAS_DO_TITULO_NO_CORPO = 16
FRACAO_DE_MAIUSCULAS_DO_TITULO_NO_CORPO = 0.9


def _titulo_no_corpo(linhas: list[str], posicao: int, fim_da_pagina_anterior: str | None = None) -> _Titulo | None:
    """O título que fica no meio ou no pé da página, depois de texto da parte anterior. As regras são mais duras que as do topo, porque
    ali a linha também pode ser frase do corpo: o anexo precisa de separador (ANEXO IV - TÍTULO) e não pode acabar em ponto, vírgula ou
    ponto e vírgula, e o título de TR, estudo, minuta ou ata precisa estar sozinho na linha e todo em maiúsculas."""
    original = linhas[posicao]
    if len(original) > MAXIMO_DO_TITULO or original.endswith((",", ";", ".")) and not _titulo_com_ponto_e_virgula(linhas, posicao):
        return None
    if posicao > 0 and linhas[posicao - 1].endswith(":") and len(linhas[posicao - 1].split()) >= MINIMO_DE_PALAVRAS_DA_FRASE_QUE_ANUNCIA_LISTA:
        return None   # item de lista ("Integram este Edital os seguintes anexos:"), a lista pode continuar na página seguinte
    linha = dobra(original)
    if "," in linha or len(linha.split()) > MAXIMO_DE_PALAVRAS_DO_TITULO_NO_CORPO:
        return None
    if _ESTUDO_DO_TERMO.match(linha):
        return _Titulo(ESTUDO_TECNICO, original, None, posicao + 1) if _fracao_de_maiusculas(original) >= FRACAO_DE_MAIUSCULAS_DO_TITULO else None
    if _SEPARADOR_DE_ANEXO.match(linha):
        achado = _titulo_da_linha(linhas, posicao, fim_da_pagina_anterior)
        return achado if achado and achado.numeral is not None else None
    if (len(linha.split()) <= 8 and _fracao_de_maiusculas(original) >= FRACAO_DE_MAIUSCULAS_DO_TITULO_NO_CORPO
            and not _e_fim_de_frase(original, _ultima_fora_do_timbre(linhas[:posicao]), fim_da_pagina_anterior)):
        tipo = next((tipo for modelo, tipo in _TIPOS_DE_TITULO_SOLTO if modelo.match(linha)), None)
        na_lista_de_precos = tipo == ATA_DE_REGISTRO_DE_PRECOS and posicao > 0 and _REFERENCIA_DE_PRECO.match(dobra(linhas[posicao - 1]))
        return _Titulo(tipo, original, None, posicao + 1) if tipo and not na_lista_de_precos else None
    return None


def _titulo_no_meio_da_linha(linhas: list[str]) -> _Titulo | None:
    """Leitura por imagem cola o logotipo ao título ("REFEITURA DE (()Transcon CONTAGEM ANEXO I - QUALIFICAÇÃO"), e há PDF que devolve a página
    inteira numa linha só, com o timbre antes do título. Só vale "ANEXO" em maiúsculas, com numeral e título, nas duas primeiras linhas, e a
    lista de anexos no fim do edital ("ANEXO I – TERMO DE REFERÊNCIA; 19.2. ANEXO II – MINUTA") não abre. Sai duvidosa, a não ser que o texto prove."""
    for posicao, original in enumerate(linhas[:2]):
        if _ANEXO.match(dobra(original)):
            continue
        for achou in _ANEXO_NO_MEIO.finditer(original):
            resto = dobra(original[achou.end():]).strip()
            antes = original[:achou.start()]
            if not re.search(r"[A-Za-z]", antes) or _ANTES_DO_ANEXO_CITADO.search(antes) or re.search(r"\banexos?\b", resto[:VIZINHANCA_DA_LISTA]):
                break   # "15.1 ANEXO I.I" é seção, não ruído, e o anexo citado ao lado de outro é a lista do fim do edital
            titulo = _COMECO_DA_PRIMEIRA_SECAO.sub("", original[achou.start():]) or original[achou.start():]
            return _Titulo(_tipo_do_titulo_do_anexo(resto), titulo[:MAXIMO_DO_TITULO], achou["num"].lower(), LINHAS_QUE_VALEM_SEGURO + 1, dentro_da_linha=posicao)
    return None


_TITULO_SOLTO_NO_MEIO = re.compile(r"\b(?P<titulo>(?:TERMO DE REFER[EÊ]NCIA|PROJETO B[AÁ]SICO|ESTUDO T[EÉ]CNICO PRELIMINAR|MINUTA D[EOA] CONTRATO|ATA DE REGISTRO DE PRE[CÇ]OS?)"
                                   r"(?:(?: |/)[A-ZÀ-Ý/]+){0,3})(?:\s*\([A-Z?]{2,3}\)?)?(?P<sobra>(?:\s+\S{1,3}){0,4})\s*$")
MAXIMO_DE_CARACTERES_DO_RUIDO = 40


def _titulo_solto_no_meio_da_linha(linhas: list[str]) -> _Titulo | None:
    """Leitura por imagem cola o logotipo ao título ("és CONTAGEM Sus TERMO DE REFERÊNCIA / PROJETO BÁSICO"). Vale o título de tipo, todo em
    maiúsculas, que fecha a linha depois de um ruído curto das três primeiras linhas, quando o ruído não termina em palavra de ligação
    ("DE ACORDO COM O TERMO DE REFERÊNCIA" é frase). Depois dele podem vir até quatro restos do logotipo, de até duas letras cada um
    ("PROJETO BÁSICO (a"). O título não está no começo da linha, e por isso a separação sai duvidosa, a não ser que o texto prove."""
    for posicao, original in enumerate(linhas[:LINHAS_QUE_VALEM_SEGURO]):
        achou = _TITULO_SOLTO_NO_MEIO.search(original)
        if not achou or achou.start() == 0:
            continue
        antes = original[:achou.start()].strip()
        if not antes or len(antes) > MAXIMO_DE_CARACTERES_DO_RUIDO or dobra(antes.split()[-1]) in _LIGACOES or re.match(r"\d{1,2}(?:\.\d+)*\s*[.)–-]\s*\w", antes):
            continue   # a frase ou o nome de uma seção numerada, que fala do documento
        if any(sobra in _LIGACOES or sum(c.isalpha() for c in sobra) > 2 for sobra in achou["sobra"].split()):
            continue   # "TERMO DE REFERÊNCIA e no" é o meio de uma frase
        titulo = achou["titulo"]
        tipo = _titulo_da_linha([titulo], 0)
        if tipo:
            return _Titulo(tipo.tipo, titulo, None, LINHAS_QUE_VALEM_SEGURO + 1, dentro_da_linha=posicao)
    return None


LETRAS_DE_CORPO_PROPRIO = 300     # o que vem depois do título na página para ela ser o documento, e não a lista


def _e_pagina_de_indice(linhas: list[str]) -> bool:
    topo = linhas[:LINHAS_DO_TOPO]
    if any(_INDICE.match(dobra(l)) for l in topo[:3]):
        return True
    muitos = len({dobra(l) for l in topo if _ANEXO.match(dobra(l))}) >= 2 or len({dobra(l) for l in linhas if _ANEXO.match(dobra(l))}) >= 3
    return muitos and _depois_dos_numerais_soltos(linhas) is None


def _depois_dos_numerais_soltos(linhas: list[str]) -> int | None:
    """A linha do título, quando a página abre com um ou mais "ANEXO I" sem nome, que sobraram do anexo anterior, e logo abaixo vem o título de outro anexo com o
    corpo dele ("ANEXO II – MODELO DE PROPOSTA COMERCIAL" e a proposta). A lista de anexos do edital traz o nome de cada um e não tem corpo."""
    achados = [_ANEXO.match(dobra(l)) for l in linhas]
    lugar = next((i for i, casou in enumerate(achados[:LINHAS_QUE_VALEM_SEGURO + 1]) if casou), None)
    if lugar is None or achados[lugar]["resto"]:
        return None
    while lugar < len(achados) and achados[lugar] and not achados[lugar]["resto"]:
        lugar += 1
    if lugar == len(achados) or not achados[lugar] or linhas[lugar].endswith((".", *TERMINAIS_DE_ITEM_DE_LISTA)):
        return None
    return lugar if sum(len(l) for l in linhas[lugar + 1:]) > LETRAS_DE_CORPO_PROPRIO else None


# A abertura de um termo, de um estudo ou de um edital: a seção 1 ou, sem número, a palavra que a nomeia.
_SECAO_NUMERADA = re.compile(r"^(?:(?P<numero>\d{1,2}(?!\.\d{3})(?:(?:\s*\.\s*\d{1,2})+\b|(?=\s*[.)–\u2014-])))|(?P<solto>\d{1,2})\s+[A-ZÀ-Ý]{4,}|(?P<romano>[IVX]{1,4})\s*[.)–\u2014-]\s)")
_A_PRIMEIRA = re.compile(r"0?1(?:\s*\.\s*0?[01])*")   # 1, 1.1, 1.1.1: o 1.4.5 já é o meio da seção 1
_PALAVRA_DE_ABERTURA = re.compile(r"(?:objeto|introducao|informacoes (?:basicas|gerais)|condicoes gerais da contratacao)\b")
LETRAS_DE_UM_SUBTITULO = 60
LETRAS_DO_COMECO_DA_LINHA_UNICA = 600


def _abre_na_secao_1(linhas: list[str]) -> bool | None:
    """As linhas trazem o começo do documento? Vale a primeira seção numerada, que tem de ser a 1, ou a palavra que nomeia a abertura. None: nada
    ali diz. Na página que o PDF devolveu numa linha só, a palavra é procurada no começo dela."""
    for linha in linhas:
        casou = _SECAO_NUMERADA.match(linha)
        if casou:
            return casou["romano"] == "I" or bool(_A_PRIMEIRA.fullmatch(casou["numero"] or casou["solto"] or ""))
        dobrada = dobra(linha[:LETRAS_DO_COMECO_DA_LINHA_UNICA])
        if len(linha) > LETRAS_DO_COMECO_DA_LINHA_UNICA:
            if re.search(rf"\b{_PALAVRA_DE_ABERTURA.pattern}", dobrada):
                return True
        elif re.match(rf"(?:d?[oa]s? )?{_PALAVRA_DE_ABERTURA.pattern}", dobrada) and linha[0].isupper() and (len(linha) <= LETRAS_DE_UM_SUBTITULO or ":" in linha[:LETRAS_DE_UM_SUBTITULO]):
            return True
    return None


_SUBSECAO = re.compile(r"^(\d{1,2})\s*\.\s*\d{1,2}(?:\s*\.\s*\d{1,2})*\s*\.?\s+[A-ZÀ-Ý]")


def _comeca_no_meio(linhas: list[str]) -> bool:
    """A primeira seção numerada é uma subseção do meio do documento ("11.1.2. A Comissão submeterá..."): o título de cima é o cabeçalho do formulário do termo
    nas páginas do edital, e não o começo do termo."""
    for linha in linhas:
        casou = _SUBSECAO.match(linha)
        if casou:
            return int(casou[1]) > 1
        if _SECAO_NUMERADA.match(linha) or len(linha) <= LETRAS_DE_UM_SUBTITULO and re.search(rf"\b{_PALAVRA_DE_ABERTURA.pattern}", dobra(linha)):
            return False
    return False


_ABERTURA_DE_DOCUMENTO = re.compile(r"\b1\s*[.)–\u2014-]?\s*(?:d[aeo]s? |identificacao |definicao |descricao )*(?:objeto|condicoes gerais|introducao|identificacao|informacoes)\b")


def _abre_como_documento(linhas: list[str]) -> bool:
    """A seção 1 fala do objeto ou das condições gerais, como no termo e no estudo. A planilha, o requerimento e a lista de especificações que vêm em
    anexo ao termo também começam do 1, mas não por aí."""
    return bool(_ABERTURA_DE_DOCUMENTO.search(dobra(" ".join(linhas))[:LETRAS_DO_COMECO_DA_LINHA_UNICA]))


def _titulo_depois_da_lista(linhas: list[str]) -> _Titulo | None:
    """A página que acaba a lista de anexos do edital e, depois das assinaturas, abre o termo ou o estudo. O título é o último anexo da página, está
    longe da lista e tem a seção 1 ao lado."""
    anexos = [i for i, l in enumerate(linhas) if _ANEXO.match(dobra(l))]
    if len(anexos) < 2 or anexos[-1] - anexos[-2] <= LINHAS_DO_TOPO:
        return None
    achado = _titulo_no_corpo(linhas, anexos[-1])
    vizinhas = linhas[anexos[-1] - 1:anexos[-1]] + linhas[anexos[-1] + 1:anexos[-1] + 4]
    return achado if achado and achado.tipo in (TERMO_DE_REFERENCIA, ESTUDO_TECNICO) and _abre_na_secao_1(vizinhas) else None


_ANEXO_DA_PARTE = {TERMO_DE_REFERENCIA: r"(?:termo de referencia|projeto basico)", MINUTA_DE_CONTRATO: r"(?:contrato|termo de credenciamento)",
                   ESTUDO_TECNICO: r"estudo tecnico", ATA_DE_REGISTRO_DE_PRECOS: r"ata\b"}


def _dono_do_anexo(titulo: _Titulo | None) -> str | None:
    """De que parte o anexo é, quando o título diz ("ANEXO I DO TERMO DE REFERÊNCIA - ESPECIFICAÇÃO", "Anexo I do Estudo Técnico Preliminar")."""
    casou = _ANEXO.match(dobra(titulo.texto)) if titulo and titulo.numeral is not None else None
    if not casou:
        return None
    return next((tipo for tipo, modelo in _ANEXO_DA_PARTE.items() if re.match(rf"^d[oa]s? {modelo}", casou["resto"].strip())), None)


def _chave_do_anexo(titulo: _Titulo, aberta: str | None = None) -> str | None:
    """A identidade do anexo, para o numeral que se repete. Em geral é só o numeral: o "ANEXO I" solto que a minuta ou o termo trazem dentro de
    si é o mesmo "ANEXO I" que já abriu parte. Quando o título diz de que parte o anexo é ("ANEXO I DO TERMO DE REFERÊNCIA - ESPECIFICAÇÃO"),
    o numeral mais as três primeiras palavras do título o identificam, e o "ANEXO I" do edital continua livre. Dentro da minuta só vale o
    anexo dela, porque ali o anexo do termo é citação."""
    if titulo.numeral is None:
        return None
    dono = _dono_do_anexo(titulo)
    if dono is None or (aberta == MINUTA_DE_CONTRATO and dono != MINUTA_DE_CONTRATO):
        return titulo.numeral
    return f"{titulo.numeral}|{' '.join(_ANEXO.match(dobra(titulo.texto))['resto'].split()[:3])}"


def _titulo_da_pagina(linhas: list[str], primeira_pagina: bool, fim_da_pagina_anterior: str | None = None) -> _Titulo | None:
    """O título que abre uma parte nesta página. Primeiro o das linhas do topo (na primeira página, título explícito de tipo vale mais que
    o de edital), depois o que fica no meio ou no pé da página (a parte começa ali, e a separação sai duvidosa, a não ser que o texto prove)."""
    if _e_pagina_de_indice(linhas):
        return _titulo_depois_da_lista(linhas)   # índice, sumário ou lista de anexos: cita os títulos, não começa nenhum
    topo = linhas[:LINHAS_DO_TOPO_PAGINA_1 if primeira_pagina else LINHAS_DO_TOPO]
    for posicao in range(_depois_dos_numerais_soltos(linhas) or 0, len(topo)):
        achado = _titulo_da_linha(topo, posicao, fim_da_pagina_anterior)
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
                return _Titulo(tipo, linha[:MAXIMO_DO_TITULO], None, posicao + 1, de_frase=True)
    return next((t for t in (_titulo_no_corpo(linhas, i, fim_da_pagina_anterior) for i in range(len(linhas))) if t), None)


def _titulos_no_corpo(linhas: list[str], fim_da_pagina_anterior: str | None = None) -> list[_Titulo]:
    """Todas as linhas da página com cara de título (as regras do corpo da página), para conferir o que ficou dentro de uma parte."""
    if _e_pagina_de_indice(linhas):
        return []
    return [t for t in (_titulo_no_corpo(linhas, i, fim_da_pagina_anterior) for i in range(len(linhas))) if t]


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


# ---------- a prova do texto: o que faz a parte duvidosa valer (versão 4)

# Os assuntos de que cada documento trata, um padrão por assunto. Na base de 24/12/2026 o termo duvidoso que é termo trata de 7 a 12 destes 12, o estudo
# de 11 a 13 destes 13 e o edital de 8 a 12 destes 12. A folha de rosto trata de 0 ou 1, o termo de ratificação que cita o número da compra, de 2 ou 3, e a
# errata do edital, de 0 a 6. Há 5 termos e estudos curtos de verdade com 0 a 4, e por isso esta prova só recusa edital.
ASSUNTOS: dict[str, tuple[re.Pattern[str], ...]] = {tipo: tuple(re.compile(rf"\b(?:{a})") for a in assuntos) for tipo, assuntos in {
    TERMO_DE_REFERENCIA: (
        r"objeto\b", r"justificativa|fundamentacao|necessidade da contratacao", r"requisitos|especificac", r"(?:obrigac\w+|deveres|responsabilidades) d[aoe]s?\b",
        r"fiscalizac|gestao do contrato|fiscal do contrato|gestor do contrato", r"pagamento", r"sanc(?:ao|oes)|penalidade|infrac(?:ao|oes) administrativa",
        r"dotac(?:ao|oes) orcamentaria|adequacao orcamentaria|recursos orcamentarios", r"vigencia|prazo de (?:entrega|execucao)",
        r"estimativa d[oe] (?:valor|preco)|valor (?:total )?estimado|preco estimado|valor da contratacao|valor global",
        r"criterios? de (?:selecao|julgamento)|forma de selecao|habilitacao|qualificacao tecnica",
        r"recebimento (?:provisorio|definitivo|do objeto|dos)|medicao|criterios de aceitacao"),
    ESTUDO_TECNICO: (
        r"descricao da necessidade|necessidade da contratacao|problema a ser resolvido", r"requisitos d[ae]",
        r"levantamento de mercado|alternativas (?:possiveis|de mercado|disponiveis)|solucoes (?:de mercado|existentes)",
        r"descricao da solucao|solucao como um todo|solucao escolhida", r"estimativas? d[ae]s? quantidades?|quantitativo", r"estimativa d[oe] (?:valor|preco)|valor estimado",
        r"parcelamento", r"contratac\w+ (?:correlat|interdependente)", r"plano (?:anual )?de contratac|plano anual|pca\b|planejamento (?:da administracao|estrategico)",
        r"resultados (?:pretendidos|esperados)|beneficios", r"providencias", r"impactos? ambienta|sustentabilidade", r"viabilidade|posicionamento conclusivo"),
    EDITAL: (
        r"preambulo|torna publico", r"objeto\b", r"condicoes (?:de|para) participacao|participacao n|poderao participar|impedidos de participar|nao poderao",
        r"propostas?\b", r"lances?\b|sessao publica", r"habilitacao",
        r"recursos? administrativ|dos recursos|razoes d[eo] recurso|interpor recurso|intencao de recorrer", r"sanc(?:ao|oes)|penalidade", r"impugna", r"esclarecimentos",
        r"assinatura do contrato|assinar o contrato|ata de registro|termo de contrato|adjudicac|homologac", r"anexo")}.items()}
MINIMO_DE_ASSUNTOS = 7
# As marcas do formulário do termo e do estudo, que às vezes a leitura põe acima do título: são da própria parte.
_MARCA_DO_FORMULARIO = re.compile(r"\bunidade (?:solicitante|requisitante)\b|\bidentificacao d[oa] (?:termo|estudo|area)\b|^(?:tr|etp|dfd) n")
TIPOS_COM_CORPO = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, ATA_DE_REGISTRO_DE_PRECOS)   # o anexo pode ter três linhas
_PRIMEIRO_NUMERAL = ("i", "l", "|", "1", "unico")   # o "ANEXO I" dentro do termo, do estudo ou da minuta é o anexo dela mesma ("l" e "|" são o I da leitura por imagem)
_ESTUDO_ANEXO_AO_TERMO = re.compile(r"termo de referencia\s*[-–\u2014]\s*(?:etp\s*[-–\u2014:]?\s*)?estudo tecnico preliminar")


@dataclass(frozen=True)
class _Inicio:
    pagina: int              # o índice da página, de 0
    titulo: _Titulo | None
    numeral_repetido: bool = False   # o numeral do anexo já tinha aberto outra parte


@dataclass(frozen=True)
class _Duvida:
    motivo: str
    o_texto_resolve: bool = False    # some quando o texto da parte prova o que o título diz


def _trata_dos_assuntos(tipo: str, linhas: list[str]) -> bool:
    texto = dobra(" ".join(linhas))
    return sum(1 for assunto in ASSUNTOS[tipo] if assunto.search(texto)) >= MINIMO_DE_ASSUNTOS


def esta_inteiro(tipo: str, texto: str) -> bool:
    """O texto de uma parte segura é o documento inteiro: trata dos assuntos dele e começa na seção 1. O termo de uma folha e a parte que só repete um pedaço
    do documento não passam. Vale para os três tipos de ASSUNTOS."""
    linhas = [linha for pagina in paginas_do_texto(texto) for linha in _linhas(pagina)]
    return _trata_dos_assuntos(tipo, linhas) and _abre_na_secao_1(linhas) is not False


_PALAVRA = re.compile(r"[a-z]{4,}")


class _Paginas:
    """As páginas de um documento, com o que a separação lê delas mais de uma vez."""

    def __init__(self, paginas: list[str]) -> None:
        self.cruas = paginas
        juntas = [_linhas_e_lugares(p) for p in paginas]
        self.todas = [linhas for linhas, _ in juntas]
        self.cabecalhos = _cabecalhos(self.todas)
        ficam = [[i for i, l in enumerate(linhas) if _chave_de_cabecalho(l) not in self.cabecalhos] for linhas in self.todas]
        self.linhas = [[linhas[i] for i in quais] for linhas, quais in zip(self.todas, ficam, strict=True)]
        self.lugares = [[lugares[i] for i in quais] for (_, lugares), quais in zip(juntas, ficam, strict=True)]
        self.no_corpo = [_titulos_no_corpo(linhas, self.fim_da_anterior(i)) for i, linhas in enumerate(self.linhas)]

    @functools.cached_property
    def _palavras_do_timbre(self) -> frozenset[str]:
        """As palavras que o alto de três páginas ou mais traz, para reconhecer o logotipo que a leitura por imagem escreve cada vez de um jeito."""
        vezes = Counter(palavra for linhas in self.todas for palavra in {w for l in linhas[:LINHAS_DO_TOPO] for w in _PALAVRA.findall(dobra(l))})
        return frozenset(palavra for palavra, n in vezes.items() if n >= 3)

    def e_do_timbre(self, linha: str) -> bool:
        return all(palavra in self._palavras_do_timbre for palavra in _PALAVRA.findall(dobra(linha)))

    def fim_da_anterior(self, pagina: int) -> str | None:
        """A última linha da página anterior fora do rodapé, que pode ter deixado uma frase aberta."""
        return _ultima_fora_do_timbre(self.linhas[pagina - 1]) if pagina > 0 else None

    def no_titulo(self, inicio: _Inicio) -> tuple[list[str], list[str]]:
        """As linhas da página acima do título e as de baixo, sem as linhas do próprio título."""
        linhas, titulo = self.linhas[inicio.pagina], inicio.titulo
        if titulo is None or titulo.lugar >= len(linhas):
            return [], linhas
        a_do_titulo = linhas[titulo.lugar]
        if titulo.dentro_da_linha is not None:
            return linhas[:titulo.lugar], [r for r in [a_do_titulo.partition(titulo.texto)[2].strip()] if r] + linhas[titulo.lugar + 1:]
        if not titulo.texto.startswith(a_do_titulo[:MAXIMO_DO_TITULO]):
            return [], linhas   # o título do documento era o cabeçalho que se repete, e já saiu das linhas
        abaixo, inteiro = linhas[titulo.lugar + 1:], dobra(titulo.texto)
        while abaixo and dobra(abaixo[0]) in inteiro:
            abaixo = abaixo[1:]
        return linhas[:titulo.lugar], abaixo

    def da_primeira(self, inicio: _Inicio) -> list[str]:
        """As linhas da primeira página da parte, sem o título: as do corte em diante quando ela é cortada, e todas quando ela é inteira da parte."""
        acima, abaixo = self.no_titulo(inicio)
        return acima[_linha_do_corte(self, inicio) or 0:] + abaixo

    def corpo(self, inicio: _Inicio, fim: int, ate: int | None = None) -> list[str]:
        """As linhas da parte sem cabeçalho, rodapé e título. `ate` é a linha da última página em que começa a parte seguinte."""
        corpo = self.da_primeira(inicio)
        for pagina in range(inicio.pagina + 1, fim + 1):
            corpo = corpo + (self.linhas[pagina] if pagina < fim or ate is None else self.linhas[pagina][:ate])
        return corpo

    def no_topo(self, inicio: _Inicio) -> bool:
        """O título está entre as primeiras linhas da página, ou só tem o timbre acima dele."""
        titulo = inicio.titulo
        return titulo is not None and titulo.dentro_da_linha is None and (
            titulo.linha <= LINHAS_QUE_VALEM_SEGURO or _letras(self.no_titulo(inicio)[0]) <= LETRAS_DO_TIMBRE // 2)

    def abre_na_secao_1(self, inicio: _Inicio) -> bool | None:
        """A parte começa do começo dela? Quando a página do título não diz, vale a seguinte (o título pode estar no pé da página)."""
        diz = _abre_na_secao_1(self.da_primeira(inicio))
        if diz is None and inicio.pagina + 1 < len(self.linhas):
            diz = _abre_na_secao_1(self.linhas[inicio.pagina + 1])
        return diz


def _letras(linhas: list[str]) -> int:
    """As letras de um trecho, sem as linhas do timbre."""
    return sum(len(linha) for linha in linhas if not _TIMBRE.match(dobra(linha)))


# As últimas linhas de uma parte, quando elas sobram no alto da página seguinte: a aprovação, a assinatura, a data e o resto de uma tabela.
_ULTIMAS_LINHAS = re.compile(r"^(?:[2-9]|[1-9]\d)\s*[.–-]\s*(?!anexo)[a-z]|\bmatricula\b|\bordenador|^data\s*:|\bsecretario municipal\b|procurador|\bcomissao de\b|\blote \d|"
                             r"\bquantidade\b|\bunitario\b")
# A quem o modelo de proposta é dirigido ("À Prefeitura do Município de Contagem"): às vezes a leitura o põe na linha de cima do título do anexo.
_DESTINATARIO = re.compile(r"^(?:À|Ao|AO)\s+(?i:prefeitura|munic[ií]pio|secretaria|funda[cç][aã]o|autarquia|comiss[aã]o|c[aâ]mara|pregoeir)[^.]*$")


def _sobrou_da_anterior(p: _Paginas, inicio: _Inicio, acima: list[str]) -> bool:
    """O pouco texto acima do título é o fim da parte anterior, e não o timbre? Vale a linha de aprovação ou de tabela e a que termina a frase da página anterior."""
    texto = [dobra(l) for l in acima if not _TIMBRE.match(dobra(l)) and not p.e_do_timbre(l)]
    da_anterior = p.linhas[inicio.pagina - 1]   # a última linha de verdade: "Secretária de" tem cara de timbre, e continua em "Defesa Social"
    return any(_ULTIMAS_LINHAS.search(l) for l in texto) or bool(texto and da_anterior) and _deixa_a_frase_aberta(da_anterior[-1])


def _linha_do_corte(p: _Paginas, inicio: _Inicio) -> int | None:
    """A linha do título, quando acima dele há texto da parte anterior: a página é cortada ali. None quando a página é inteira da parte. O subtítulo
    da seção 1 e o destinatário da proposta que a leitura pôs logo acima do título ficam com ele. Na folha de rosto o que está acima do "ANEXO I" é o nome do
    próprio anexo."""
    if inicio.pagina == 0 or inicio.titulo is None or inicio.titulo.dentro_da_linha is not None:
        return None
    acima, abaixo = p.no_titulo(inicio)
    if any(_MARCA_DO_FORMULARIO.search(dobra(l)) for l in acima) or _letras(acima) <= LETRAS_DO_TIMBRE and not _sobrou_da_anterior(p, inicio, acima):
        return None
    if not abaixo and _letras(acima) <= LETRAS_DA_FOLHA_DE_ROSTO and all(_fracao_de_maiusculas(l) >= FRACAO_DE_MAIUSCULAS_DO_TITULO for l in acima if not _TIMBRE.match(dobra(l))):
        return None
    e_dele = _abre_na_secao_1(acima[-1:]) is True or inicio.titulo.tipo == ANEXO and _DESTINATARIO.match(acima[-1])
    return inicio.titulo.lugar - (1 if e_dele and len(acima[-1]) <= LETRAS_DE_UM_SUBTITULO else 0)


def _inicios(p: _Paginas) -> tuple[list[_Inicio], set[tuple[int, str]]]:
    """Onde cada parte começa, e os títulos já conhecidos de cada página, que não são estranhos dentro de outra parte."""
    inicios: list[_Inicio] = []
    cedidos: set[tuple[int, str]] = set()
    aberta: str | None = None
    numerais: dict[str, str] = {}   # chave do anexo -> tipo que ela abriu
    ultimo_tipo_de_parte_principal: str | None = None
    for indice, linhas in enumerate(p.linhas):
        titulo = _titulo_da_pagina(linhas, indice == 0, p.fim_da_anterior(indice))
        if indice == 0 and titulo is None and p.cabecalhos:
            titulo = _titulo_da_pagina(p.todas[0], True)   # o título do documento pode ser o próprio cabeçalho que se repete
        if titulo is None:
            if indice == 0:
                inicios.append(_Inicio(0, None))
                aberta = NAO_IDENTIFICADA
            continue
        if titulo.tipo == TERMO_DE_REFERENCIA == aberta and _ESTUDO_ANEXO_AO_TERMO.search(dobra(titulo.texto)):
            titulo = replace(titulo, tipo=ESTUDO_TECNICO)   # "ANEXO ÚNICO TERMO DE REFERÊNCIA - ESTUDO TÉCNICO PRELIMINAR" depois do termo é o estudo
        chave = _chave_do_anexo(titulo, aberta)
        repetido = chave is not None and chave in numerais
        if indice > 0 and repetido and titulo.tipo != MINUTA_DE_CONTRATO and not (
                aberta == ESTUDO_TECNICO and _SEPARADOR_DE_ANEXO.match(dobra(titulo.texto))):
            continue   # o mesmo anexo, que já abriu parte: é a citação dele dentro da parte aberta (a minuta traz um). Depois do estudo é anexo novo
        if (indice > 0 and titulo.numeral is not None and titulo.tipo == aberta and aberta in (TERMO_DE_REFERENCIA, ESTUDO_TECNICO)
                and not _abre_como_documento(p.no_titulo(_Inicio(indice, titulo))[1])
                and _letras(p.corpo(inicios[-1], indice - 1)) > LETRAS_DA_FOLHA_DE_ROSTO):
            continue   # "ANEXO ÚNICO – TERMO DE REFERÊNCIA" depois do termo é o anexo dele (a planilha, o requerimento, a designação de fiscais): fica dentro dele
        if chave is not None:
            numerais[chave] = titulo.tipo
        if indice > 0 and titulo.tipo == aberta and titulo.tipo != ANEXO and titulo.numeral is None:
            ultimo = inicios[-1]
            if ultimo.pagina == indice - 1 and ultimo.titulo is not None and _no_pe_da_pagina(p.linhas[indice - 1], ultimo.titulo):
                cedidos.add((ultimo.pagina, ultimo.titulo.texto))
                inicios[-1] = _Inicio(indice, titulo)   # o título ficou sozinho no pé da página anterior e a capa do mesmo tipo está nesta: a parte começa aqui
            continue   # o mesmo tipo da parte aberta: cabeçalho repetido, não parte nova
        if titulo.tipo != ANEXO:
            if titulo.tipo == ultimo_tipo_de_parte_principal:
                for velha in [k for k, tipo in numerais.items() if tipo == ANEXO]:
                    del numerais[velha]   # a segunda minuta do arquivo traz de novo os anexos dela, com os mesmos numerais da primeira
            ultimo_tipo_de_parte_principal = titulo.tipo
        inicios.append(_Inicio(indice, titulo, repetido))
        aberta = titulo.tipo
        for outro in p.no_corpo[indice]:   # anexo novo na mesma página (o ANEXO VII abre a página e o VIII fecha): outra parte, que divide a página
            if outro.tipo == ANEXO and outro.numeral is not None and _chave_do_anexo(outro, aberta) not in numerais:
                numerais[_chave_do_anexo(outro, aberta)] = ANEXO
                inicios.append(_Inicio(indice, outro))
                aberta = ANEXO
    if not inicios or inicios[0].pagina != 0:
        inicios.insert(0, _Inicio(0, None))
    conhecidos = cedidos | {(i.pagina, i.titulo.texto) for i in inicios if i.titulo}
    return inicios, conhecidos


FOLGA_DO_TETO = 200   # letras: quem corta o texto no teto pode recuar até isso, para não deixar no banco o começo de um CPF


def parou_no_teto(texto: str, teto: int) -> bool:
    """O texto que chega ao teto do banco parou nele, aqui ou em quem leu o arquivo, e o que vinha depois não está aqui."""
    return len(texto) > teto - FOLGA_DO_TETO


def separar_em_partes(texto: str, *, cortado: bool = False) -> list[Parte]:
    """As partes do texto de um arquivo da compra. Texto vazio devolve lista vazia. `cortado` diz que o texto parou no teto do banco: a última
    parte fica duvidosa, porque o fim dela não está aqui."""
    paginas = paginas_do_texto(texto)
    if not texto.strip() or not paginas:
        return []
    p = _Paginas(paginas)
    inicios, conhecidos = _inicios(p)
    por_pagina = Counter(i.pagina for i in inicios)
    cortes = [_linha_do_corte(p, i) if por_pagina[i.pagina] == 1 else None for i in inicios]
    partes = []
    for ordem, inicio in enumerate(inicios):
        seguinte = inicios[ordem + 1] if ordem + 1 < len(inicios) else None
        corte, corte_do_fim = cortes[ordem], cortes[ordem + 1] if seguinte else None
        fim = len(paginas) - 1 if seguinte is None else seguinte.pagina if corte_do_fim is not None else max(inicio.pagina, seguinte.pagina - 1)
        partes.append(_montar(p, inicio, fim, seguinte, corte_do_fim, conhecidos, divide_pagina=por_pagina[inicio.pagina] > 1,
                              cortado=cortado and seguinte is None,
                              comeca_em=None if corte is None else p.lugares[inicio.pagina][corte],
                              acaba_em=None if corte_do_fim is None else p.lugares[fim][corte_do_fim]))
    return partes


def _titulo_estranho_dentro(p: _Paginas, inicio: _Inicio, fim: int, ate: int | None, conhecidos: set[tuple[int, str]]) -> str | None:
    """Uma linha com cara de título dentro da parte (um segundo título na página que a abriu, ou um anexo que não abriu parte porque o numeral
    se repete) tira a separação de segura. Não conta o mesmo tipo que a parte já tem (o cabeçalho "TERMO DE REFERÊNCIA" que se repete, o título
    "ANEXO I – TERMO DE REFERÊNCIA" ao lado do título do formulário) nem o primeiro anexo do próprio termo, do próprio estudo ou da própria minuta."""
    titulo, tipo = inicio.titulo, inicio.titulo.tipo if inicio.titulo else None
    for indice in range(inicio.pagina, fim + 1):
        for achado in p.no_corpo[indice]:
            if titulo and indice == inicio.pagina and (titulo.texto.startswith(achado.texto) or achado.texto.startswith(titulo.texto)):
                continue   # é o próprio título que abriu a parte
            if achado.tipo == tipo and tipo != ANEXO or (indice, achado.texto) in conhecidos:
                continue
            if tipo in (TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO) and achado.tipo == ANEXO and (
                    achado.numeral in (*_PRIMEIRO_NUMERAL, titulo.numeral) or _dono_do_anexo(achado) == tipo):
                continue   # o "ANEXO II" dentro do termo que é o ANEXO II do edital também é dele: o edital não tem dois com o mesmo numeral
            if ate is not None and indice == fim and achado.lugar >= ate:
                continue   # já é da parte seguinte, que começa no meio desta página
            return f"há linha com cara de título dentro da parte, na página {indice + 1}: {corta_sem_cpf(achado.texto, 60)}"
    return None


def _montar(p: _Paginas, inicio: _Inicio, fim: int, seguinte: _Inicio | None, ate: int | None, conhecidos: set[tuple[int, str]], *, divide_pagina: bool,
            cortado: bool, comeca_em: int | None, acaba_em: int | None) -> Parte:
    titulo = inicio.titulo
    tipo, texto_do_titulo = (titulo.tipo, titulo.texto) if titulo else (NAO_IDENTIFICADA, None)
    corpo = p.corpo(inicio, fim, ate)
    # o termo ou o estudo seguinte que abre no meio dele: a primeira página dele não foi reconhecida e está no fim desta parte
    seguinte_no_meio = bool(seguinte and seguinte.titulo.tipo in (TERMO_DE_REFERENCIA, ESTUDO_TECNICO) and p.abre_na_secao_1(seguinte) is False)
    duvidas = []
    if seguinte and seguinte.numeral_repetido and not p.no_topo(seguinte):
        duvidas.append(_Duvida("a parte seguinte abriu com um numeral de anexo que já tinha aberto outra parte, então o fim desta é incerto", True))
    if inicio.numeral_repetido:
        duvidas.append(_Duvida("o numeral do anexo já tinha aberto outra parte", True))
    if divide_pagina:
        duvidas.append(_Duvida("a página de abertura é dividida com outra parte (dois títulos na mesma página)"))
    estranho = _titulo_estranho_dentro(p, inicio, fim, ate, conhecidos)
    if estranho:
        duvidas.append(_Duvida(estranho))
    if titulo is None:
        duvidas.append(_Duvida("a primeira página não tem título de parte"))
    elif titulo.de_frase:
        duvidas.append(_Duvida("o tipo veio de uma frase do texto, não de um título", True))
    elif titulo.linha > LINHAS_QUE_VALEM_SEGURO and not (
            # com só o timbre acima dele, o título está no topo. No edital não basta, porque o termo de ratificação também cita o número da compra ali, e no
            # formulário escaneado o título se repete em toda página: sem o numeral do anexo, a página tem de trazer a seção 1
            tipo != EDITAL and p.no_topo(inicio) and not seguinte_no_meio
            and (titulo.numeral is not None or tipo not in ASSUNTOS or p.abre_na_secao_1(inicio))):
        duvidas.append(_Duvida(f"o título está na linha {titulo.linha} da página", True))
    if tipo in (TERMO_DE_REFERENCIA, ESTUDO_TECNICO) and _comeca_no_meio(p.da_primeira(inicio)):
        duvidas.append(_Duvida("a primeira página está no meio da numeração, e o começo da parte pode estar em outra"))
    sem_texto = [i + 1 for i in range(inicio.pagina, fim + 1) if _pagina_sem_texto(p.cruas[i])]
    if sem_texto and not (sem_texto == [fim + 1] and fim > inicio.pagina and tipo in ASSUNTOS):   # a folha em branco do fim não tira texto da parte
        duvidas.append(_Duvida(f"{len(sem_texto)} página(s) sem texto legível (escaneada sem leitura ou fonte sem mapa de caracteres), a primeira é a {sem_texto[0]}"))
    elif tipo in TIPOS_COM_CORPO and _letras(corpo) <= LETRAS_DA_FOLHA_DE_ROSTO:
        duvidas.append(_Duvida(f"a parte é só a folha de rosto: além do título ela tem {_letras(corpo)} letras de texto"))
    elif tipo == EDITAL and not _trata_dos_assuntos(EDITAL, corpo):   # todo documento da compra cita o número dela, que é o que dá o título de edital
        duvidas.append(_Duvida("o texto não trata dos assuntos de um edital: pode ser errata, ratificação ou outro documento que cita o número da compra"))
    if len(p.cruas) == 1 and len(p.cruas[0]) > CARACTERES_DE_TEXTO_SEM_PAGINAS:
        duvidas.append(_Duvida("o texto veio sem separação de páginas", True))
    if cortado:
        duvidas.append(_Duvida("o texto do arquivo foi cortado no teto do banco, e o fim desta parte ficou de fora"))
    if (duvidas and tipo in ASSUNTOS and all(d.o_texto_resolve for d in duvidas) and not seguinte_no_meio
            and (tipo == EDITAL or p.abre_na_secao_1(inicio)) and _trata_dos_assuntos(tipo, corpo)):
        duvidas = []
    return Parte(tipo, inicio.pagina + 1, fim + 1, texto_do_titulo, DUVIDOSA if duvidas else SEGURA, "; ".join(d.motivo for d in duvidas) or None, comeca_em, acaba_em)


def texto_da_parte(texto: str, parte: Parte) -> str:
    """O texto das páginas da parte (para a IA ler só ela). As páginas voltam separadas por \\f, como entraram, e a página dividida com a parte
    vizinha volta só com o pedaço desta."""
    paginas = paginas_do_texto(texto)[parte.pagina_inicial - 1:parte.pagina_final]
    if parte.acaba_em is not None:   # antes do corte do começo: numa parte de uma página só, os dois lugares contam da mesma página inteira
        paginas[-1] = paginas[-1][:parte.acaba_em]
    if parte.comeca_em is not None:
        paginas[0] = paginas[0][parte.comeca_em:]
    return "\f".join(paginas)
