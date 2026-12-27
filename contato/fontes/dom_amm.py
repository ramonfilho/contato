"""Os secretários municipais que o Diário Oficial dos Municípios Mineiros publica (roadmap 3.2, método de 21/10/2026).

O DOM é o diário da AMM (Associação Mineira de Municípios) e roda no SIGPub em www.diariomunicipal.com.br/amm-mg,
sem chave nem login. A busca é um GET em /amm-mg/pesquisar (título ou palavra do texto, período e página, 25 matérias
por página), e cada matéria tem o texto limpo em /amm-mg/download/materia/<código>, com a entidade no cabeçalho.

Entrada: as matérias que a coleta grava em dom_amm/materias/<código>.json na pasta de dados, uma por arquivo. A
coleta busca, semana a semana, por título "nomeia", "exonera", "designa" e "secretário" e por texto "secretário" e
"secretária".
O texto entra porque, na edição 4.382 de 16/10/2026, os quatro títulos acharam 9 matérias e 1 dos 100 secretários, e as
duas palavras no texto acharam 597 matérias e os 100. Com --tudo a coleta lista todas as matérias do período, porque a
busca exige um filtro além da data e a palavra "de" no texto devolveu 1.042 das 1.045 matérias daquela edição.
Processamento: o texto de cada matéria passa por três leituras:
    1- a assinatura: uma linha com o nome e a seguinte com "Secretário(a) Municipal de PASTA", ou as duas numa linha só.
    2- a nomeação ("Nomear FULANO para o cargo de Secretário Municipal de PASTA"), com a data do ato.
    3- a exoneração ("Exonerar FULANO do cargo de Secretária Municipal de PASTA"), com a data em que a pessoa saiu.
O ato só é lido no corpo da portaria ou do decreto, do "RESOLVE", do "DECRETA" ou do "Art. 1º" em diante, e assim o
título e a ementa ("Nomeia FULANO ... e dá outras providências") não viram ato. Cada verbo abre uma oração com tipo
próprio: "Exonera Y e nomeia X" dá os dois atos, e "na vaga de Y, exonerado" continua sendo a nomeação de X.
"Secretaria Municipal de PASTA" sem acento é o órgão e não vira pessoa. A designação para cobrir férias, licença ou um
período marcado também não vira pessoa, porque o titular continua no cargo, e o mesmo vale para quem assina como
interino, substituto ou "em exercício". Subsecretário, assessor e chefe de gabinete "do Secretário" não contam. O
município vem da entidade da matéria ("Prefeitura de Abaeté"), casada sem acento com a tabela municipio.
Saída: uma linha de pessoa por cidade e nome (fonte dom_amm, papel secretario), com cargo, pasta e data_ato. A data_ato
é a da nomeação, e fica nula quando a pessoa só apareceu assinando, porque o ato que deu o cargo não está na matéria.
O gênero do cargo soma todas as leituras da pessoa e o primeiro nome dela, e assim uma leitura só não decide.
A exoneração grava cargo_ate e não apaga a linha, e assim a pessoa sai das consultas e do envio sem perder o histórico.
O CPF e o RG que um ato traga saem do texto antes de a matéria ser gravada em disco.

    python -m contato.fontes.dom_amm coletar --desde 2025-01-01 --pasta-dados <pasta>
    python -m contato.fontes.dom_amm coletar --desde 2026-10-16 --ate 2026-10-16 --tudo --pasta-dados <pasta>
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from contato import db, papeis
from contato.fontes import comum, tse

FONTE = "dom_amm"
URL_BASE = "https://www.diariomunicipal.com.br/amm-mg"
TERMOS = ("nomeia", "exonera", "designa", "secretário")
TERMOS_TEXTO = ("secretário", "secretária")
TEXTO_TUDO = "de"
POR_PAGINA = 25
MAX_PAGINAS = 400
DIAS_POR_JANELA = 7
BASE_LEGAL_VENDA = tse.BASE_LEGAL_VENDA
MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
         "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
PARTICULAS = ("da", "de", "do", "das", "dos", "e")

# O nome de gente: de 2 a 8 palavras com inicial maiúscula (ou todas maiúsculas), com da, de, do e "e" no meio.
_PALAVRA = r"[A-ZÀ-Ý][a-zà-ÿ]+(?:['’][A-ZÀ-Ýa-zà-ÿ]+)?|[A-ZÀ-Ý]{2,}(?:['’][A-ZÀ-Ý]+)?"
# A inicial do meio, com ponto ("LARISSA S. BARBOSA"). Ela nunca abre nem fecha o nome.
_INICIAL = r"[A-ZÀ-Ý]\.(?=\s+[A-ZÀ-Ý])"
_LIGA = r"d[aeo]s?|e|d['’]"
NOME = rf"(?:{_PALAVRA})(?:\s+(?:(?:{_LIGA})\s+)?(?:{_PALAVRA}|{_INICIAL})){{1,7}}"
PADRAO_NOME = re.compile(NOME)
# Palavras que nunca fazem parte de um nome: o verbo do ato, o cargo, o órgão, a pasta e o vocabulário do diário.
PARADAS = set(["ART", "ARTIGO", "PORTARIA", "DECRETO", "LEI", "LEIS", "PREFEITO", "PREFEITA", "PREFEITURA", "MUNICIPAL", "MUNICIPIO", "SECRETARIO", "SECRETARIA", "SECRETARIAS", "CAMARA", "ESTADO", "MINAS", "GERAIS", "GABINETE", "PRESIDENTE", "DIRETOR", "DIRETORA", "COORDENADOR", "COORDENADORA", "RESOLVE", "DECRETA", "PUBLIQUE", "REGISTRE", "CUMPRA", "PUBLIQUESE", "REGISTRESE", "CUMPRASE", "NOMEAR", "NOMEIA", "NOMEADO", "NOMEADA", "EXONERAR", "EXONERA", "EXONERADO", "EXONERADA", "DESIGNAR", "DESIGNA", "DESIGNADO", "DESIGNADA", "FICA", "FICAM", "EMPOSSAR", "EMPOSSA", "CARGO", "CARGOS", "COMISSAO", "PROVIMENTO", "EFETIVO", "EFETIVA", "INTERINAMENTE", "INTERINO", "INTERINA", "SUBSTITUTO", "SUBSTITUTA", "ADJUNTO", "ADJUNTA", "EXECUTIVO", "EXECUTIVA", "NIVEL", "GRAU", "MATRICULA", "ANEXO", "COMPLEMENTAR", "ORGANICA", "PARECER", "CONTRATO", "EXTRATO", "AVISO", "EDITAL", "PREGAO", "LICITACAO", "PROCESSO", "ATA", "TERMO", "CONSELHO", "FUNDO", "SAAE", "REPRESENTANTE", "GESTOR", "GESTORA", "FISCAL", "ENGENHEIRO", "ENGENHEIRA", "ARQUITETO", "CONTADOR", "CONTADORA", "ADVOGADO", "PROCURADOR", "CONTROLADOR", "ASSESSOR", "ASSESSORA", "CHEFE", "TITULAR", "SUPLENTE", "MEMBRO", "MEMBROS", "SERVIDOR", "SERVIDORA", "SENHOR", "SENHORA", "PUBLICADO", "PUBLICACAO", "CONSIDERANDO", "REVOGAM", "REVOGASE", "DISPOSICOES", "CONTRARIO", "VIGOR", "DATA", "OBRAS", "SAUDE", "EDUCACAO", "ADMINISTRACAO", "FAZENDA", "GOVERNO", "SR", "SRA", "DR", "DRA", "PROF", "PROFA", "MG", "CPF", "RG", "CNPJ", "BRASIL", "REPUBLICA", "FEDERATIVA", "ORGAO", "RESPONSAVEL", "DIRETORIA", "DEPARTAMENTO", "SETOR", "PLANO", "EXPANSAO", "LICITACOES", "LICITA", "AMM", "DESENVOLVIMENTO", "SOCIAL", "LAZER", "JUVENTUDE", "ESPORTE", "ESPORTES", "CULTURA", "TURISMO", "MEIO", "AMBIENTE", "PLANEJAMENTO", "FINANCAS", "ASSISTENCIA", "ECONOMICO", "AGRICULTURA", "INFRAESTRUTURA", "TRANSPORTE", "TRANSPORTES", "SEGURANCA", "HABITACAO", "CONTABILIDADE", "GESTAO", "PESSOAS", "RECURSOS", "HUMANOS", "COMUNICACAO", "CONTROLE", "INTERNO", "EQUIPE", "TRABALHO", "REGISTRO", "LIMITACOES", "LEIA", "ONDE", "AUTORIA", "ASSINADO", "DIGITALMENTE", "ERRATA", "OUTRAS", "PROVIDENCIAS", "PARA", "EXERCER", "PUBLICA", "COMPARECEU", "REPRESENTANTES", "GOVERNAMENTAIS", "NAO", "MOBILIDADE", "TRANSITO", "SOCIEDADE", "CIVIL", "ENTIDADES", "TITULARES", "SUPLENTES", "CANDIDATO", "CANDIDATA", "AUSENTE", "PRESENTE", "NOMEACAO", "EXONERACAO", "DESIGNACAO", "FUNCAO"])
# O "(A)" que algumas prefeituras põem antes do nome de quem assina ("(A) MARIA EXEMPLO").
PREFIXO_GENERO = re.compile(r"^\(\s*[oa]\s*\)\s*", re.IGNORECASE)
PADRAO_TRATAMENTO = re.compile(r"^(?:(?:o|a)\s+)?(?:Sr[aª]?\.?|Sr[ºª]\.?|Senhor[a]?|Dr[aª]?\.?|Prof[aª]?\.?)\s+", re.IGNORECASE)
# A primeira letra solta do nome, que o editor de texto da prefeitura às vezes separa ("N EWTON MOURA").
LETRA_SOLTA = re.compile(r"^([A-ZÀ-Ý]) (?=[A-ZÀ-Ý]{2,}\b)")
PADRAO_MARCA_PESSOA = re.compile(r"(?:\bSr[aª]?\.?|\bSr[ºª]\.?|\bsenhor[a]?|\bservidor[a]?|\bDr[aª]?\.?)\s*$", re.IGNORECASE)

# O cargo de gente: "Secretário(a) Municipal de PASTA", com ou sem "Municipal". No ato, "Secretaria" sem acento é o
# órgão e não vira pessoa. Na assinatura, logo abaixo do nome, ela vale como cargo, porque muita prefeitura assina
# assim, e ali o "de" depois de "Municipal" pode faltar ("Secretário(a) Municipal Saúde"). O \b da frente deixa de fora
# o subsecretário.
_GENERO_ABERTO = r"(?:\s*\(\s*[oa]\s*\))?"
_SECRETARIO = rf"(?i:\bsecret(?:ári[oa]|ario){_GENERO_ABERTO})"
_SECRETARIO_OU_ORGAO = rf"(?i:\bsecret[áa]ri[oa]{_GENERO_ABERTO})"
_DE = r"(?i:d[aeo]s?)"
CARGO = rf"{_SECRETARIO}\s+(?:(?i:municipal)\s+)?{_DE}\s+"
CARGO_ASSINATURA = rf"{_SECRETARIO_OU_ORGAO}\s+(?:(?i:municipal)\s+(?:{_DE}\s+)?|{_DE}\s+)"
PADRAO_LINHA_CARGO = re.compile(rf"^{CARGO_ASSINATURA}(?P<pasta>.+?)\s*[.;,]?$")
PADRAO_LINHA_NOME_CARGO = re.compile(rf"^(?P<nome>{NOME})\s*[,–\-:/]\s*{CARGO_ASSINATURA}(?P<pasta>.+?)\s*[.;,]?$")
PADRAO_CARGO_NO_ATO = re.compile(rf"[“\"]?{CARGO}")
# "o cargo de Secretária Municipal, na estrutura da Secretaria Municipal de Desenvolvimento Social": a pasta é a do
# órgão.
PADRAO_CARGO_SEM_PASTA = re.compile(rf"{_SECRETARIO}\s+(?i:municipal)\b(?!\s+{_DE}\s)")
PADRAO_ORGAO = re.compile(rf"(?i:\bsecretaria\s+(?:municipal\s+)?){_DE}\s+")
# O cargo que é de outra pessoa: "Assessor da Secretária", "Chefe de Gabinete do Secretário", "subordinado ao Secretário".
GENITIVO = re.compile(r"(?:\b(?:d[oa]s?|pel[oa]s?|aos?)|(?<!\S)às?)\s*[“\"]?\s*$", re.IGNORECASE)
# O cargo que a pessoa já tem: "Chefe de Gabinete, cumulativamente com as atribuições do cargo de Secretário de Governo".
CUMULATIVO = re.compile(r"cumulativ\w*\s+com\b[^.;]*$", re.IGNORECASE)
# Depois do aposto ("JOSÉ EXEMPLO, Secretário de Obras, para exercer a função de gestor"), o ato é outra função, e o
# cargo do aposto é o que a pessoa já tem.
FUNCAO = re.compile(
    r"\b(?:fun[çc][ãa]o|fun[çc][õo]es|gestor|gestora|fiscal|membro|membros|(?<!em )comiss[ãa]o|conselho|presid\w*|"
    r"coordena\w*|agente|pregoeir\w*|ordenador\w*|representa\w*|compor|integrar|respons[áa]vel|comit[êe]|equipe|grupo|"
    r"respond\w*)\b", re.IGNORECASE)
PASTA_RECUSADA = re.compile(
    r"^(?:C[âa]mara|Mesa|Presid|Comiss|Comit|Conselho|Junta|Cons[óo]rcio|Associa|Estado|Uni[ãa]o|Rep[úu]blica)"
    r"|\bAdjunt|\bExecutiv", re.IGNORECASE)
# Onde a pasta acaba dentro do ato: pontuação, aspas ou o começo do resto da frase.
PADRAO_FIM_PASTA = re.compile(
    r"\s*[”\".;:()]|,\s+(?=[a-zà-ÿ0-9])|\s+(?:a partir|para o qual|para|enquanto|com|cumulativ\w*|interinamente|"
    r"em car[áa]ter|durante|n[íi]vel|fazendo|ficando|previsto|prevista|desta|deste|na presente|no per[íi]odo|"
    r"e d[áa] outras|do munic[íi]pio|da prefeitura|o senhor|a senhora|o sr|a sra|ao sr|à sra|lotad[oa]|s[íi]mbolo|"
    r"c[óo]digo|matr[íi]cula|portador|inscrit)\b", re.IGNORECASE)
# O que vem grudado na pasta e não é dela: outra função, a cidade, o número do ato.
PADRAO_CORTE_PASTA = re.compile(
    r"(?:\s*[;/(]|\s+[-–]\s|[\s,]+(?:e\s+)?(?:Gestor|Gestora|[ÓO]rg[ãa]o|Contratante|Ordenador|Ordenadora|Munic[íi]pio|"
    r"Prefeit\w*|Portaria|Decreto|Matr[íi]cula|Mat\.|CPF|Interin\w*|Substitut\w*|em exerc[íi]cio|Publicad\w*|Leia[- ]?se|www|"
    r"Titular)\b"
    r"|\s+(?:de|do|da)\s+[^,;]*?/\s*MG\b).*$", re.IGNORECASE)
VERBO = re.compile(
    r"\b(?:nome(?:ar|ia|ado|ada|ados|adas)|exoner(?:ar|a|ado|ada|ados|adas)|design(?:ar|a|ado|ada|ados|adas))\b", re.IGNORECASE)
EXONERA = re.compile(r"\bexoner(?:ar|a|ado|ada|ados|adas)\b", re.IGNORECASE)
DESIGNA = re.compile(r"\bdesign", re.IGNORECASE)
RESPONDE = re.compile(r"\brespond", re.IGNORECASE)
# O que faz da oração uma cobertura por um período, e não um cargo: férias, licença, interino, substituto, "em
# exercício", "durante o afastamento". "Em substituição a FULANO" sozinho é a troca do titular e continua nomeação.
SUBSTITUICAO = re.compile(
    r"f[ée]rias|tempor[áa]ri|afastament|licen[çc]a|aus[êe]ncia|impediment|eventua|interin|em exerc[íi]cio|"
    r"\bsubstitut[oa]s?\b|\b(?:d[oa]|aos?)\s+titular\b|(?<!\S)às?\s+titular\b|no per[íi]odo (?:de|compreendido)|"
    r"at[ée] o retorno|enquanto durar|em substitui[çc][ãa]o(?=\s*(?:[,.;:)]|$|tempor|durante|aos?\s+titular|à\s+titular))",
    re.IGNORECASE)
# Na exoneração, o que mostra que a pessoa só cobria o cargo e nunca foi titular.
INTERINO = re.compile(r"interin|\bsubstitut[oa]\b|em exerc[íi]cio|\bem substitui", re.IGNORECASE)
# O mesmo aviso numa linha só, logo abaixo do cargo da assinatura ("Secretário Municipal de Saúde" / "Interino").
INTERINO_SOZINHO = re.compile(r"^\W*(?:interin|em exerc[íi]cio|substitut[oa]\b|em substitui)", re.IGNORECASE)
# Onde o corpo do ato começa: "RESOLVE", "DECRETA" (também com as letras espaçadas), "resolve nomear" ou o "Art. 1º".
INICIO_CORPO = re.compile(
    r"^\W*(?:r\s*e\s*s\s*o\s*l\s*v\s*e|d\s*e\s*c\s*r\s*e\s*t\s*a)\b|\b(?:resolve|decreta)\W*$"
    r"|\b(?:resolve|decreta)\s*[:,-]?\s*(?=nome|exoner|design)|^\W*art(?:igo)?\.?\s*1\s*[º°o]?(?!\d)", re.IGNORECASE)
# O cabeçalho de outro ato na mesma matéria ("PORTARIA Nº 12/2026"): dali até o próximo corpo vem título e ementa.
CABECALHO_ATO = re.compile(
    r"^\W*(?:p\s*o\s*r\s*t\s*a\s*r\s*i\s*a|d\s*e\s*c\s*r\s*e\s*t\s*o|resolu[çc][ãa]o|lei)\b.{0,40}?\d", re.IGNORECASE)
EMENTA = re.compile(r"outras provid[êe]ncias|^\W*(?:disp[õo]e\s+sobre|ementa\b)", re.IGNORECASE)
# O nome que vem depois destas palavras é o de quem saiu ou do titular, e só vale quando a oração não tem outro.
CORTE_NOME = re.compile(r"\b(?:em\s+substitui[çc][ãa]o|na\s+vaga|em\s+vaga|no\s+lugar|vag[oa]\s+(?:com|em|pela|por))", re.IGNORECASE)
# "Município de São Lourenço", "Prefeitura de Abaeté": o que vem depois é lugar, e não gente.
LUGAR = re.compile(r"(?:munic[íi]pio|prefeitura|c[âa]mara|estado|cidade|comarca|distrito)\b", re.IGNORECASE)
CITA_CARGO = re.compile(r"\b(?:cargo|fun[çc][ãa]o|emprego)\b", re.IGNORECASE)
MESMO_CARGO = re.compile(r"\b(?:mesmo|referido|citado|aludido)\s+cargo\b", re.IGNORECASE)
SEM_EFEITO = re.compile(r"sem efeito", re.IGNORECASE)
ONDE_SE_LE = re.compile(r"onde se l[êe]", re.IGNORECASE)
LEIA_SE = re.compile(r"^leia[- ]?se\b", re.IGNORECASE)
TITULO_LISTA_NOMEIA = re.compile(r"\bnome(?:ia|ar)\s+(?:os\s+|as\s+)?secret[áa]ri", re.IGNORECASE)
PADRAO_A_PARTIR = re.compile(r"a partir de\s+(\d{1,2}º?\s+de\s+[a-zç]+\s+de\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})", re.IGNORECASE)
PADRAO_LINHA_DATA = re.compile(
    r"\b(\d{1,2})º?\s+de\s+([a-zç]+)\s+(?:de\s+)?(\d{4})\.?$|\b(\d{1,2})/(\d{1,2})/(\d{4})\.?$", re.IGNORECASE)
PADRAO_DOCUMENTO = re.compile(
    r"\b\d{3}\.\d{3}\.\d{3}[-‐]\d{2}\b|(?<![\d./-])\d{11}(?!\d|[./-]\d)"
    r"|\bR\.?G\.?\s*(?:n[º°o.]*\s*)?(?:[A-Z]{2}[-\s]?)?[\d.\-/]{5,}",
)
# Entidades que pertencem a uma cidade. A câmara entra porque publica o projeto que o secretário da prefeitura assina.
# Consórcio, associação e agência ficam de fora, porque reúnem várias cidades.
PADRAO_ENTIDADE_DA_CIDADE = re.compile(
    r"^(?:PREFEITURA|MUNICIPIO|CAMARA|FUNDO|SAAE|SERVICO AUTONOMO|INSTITUTO|SECRETARIA|GABINETE|AUTARQUIA|"
    r"DEPARTAMENTO|FUNDACAO)\b")


# A página da busca que diz que nada foi achado. Sem ela e sem a contagem, a página não é uma resposta da busca.
SEM_RESULTADO = re.compile(r"busca-avancada__aviso|Nenhuma mat[ée]ria encontrada", re.IGNORECASE)


class PaginaSemLista(ValueError):
    """A página da busca voltou sem a contagem, sem cartão e sem o aviso de busca vazia (erro ou manutenção do SIGPub
    com status 200). A busca fica pendente para a rodada seguinte, e nunca vira busca vazia guardada."""


def data_iso(texto: str) -> str:
    """O tipo de --desde e --ate na linha de comando: só AAAA-MM-DD, com uma data que existe."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto or ""):
        try:
            return date.fromisoformat(texto).isoformat()
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"data invalida: {texto!r} (use AAAA-MM-DD)")


def _get(url: str, timeout: float = 60.0) -> str:
    pedido = urllib.request.Request(url, headers={"User-Agent": comum.USER_AGENT, **comum.SEM_COMPRESSAO})
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return resposta.read().decode("utf-8", "replace")


def url_busca(ini: str, fim: str, *, titulo: str = "", texto: str = "", pagina: int = 1) -> str:
    campos = {"texto": texto, "titulo": titulo, "entidade": "", "orgao": "", "dataInicio": ini, "dataFim": fim,
              "ordenacao": "recente", "pagina": str(pagina)}
    return f"{URL_BASE}/pesquisar?" + urllib.parse.urlencode({f"busca_avancada[{k}]": v for k, v in campos.items()})


def url_materia(codigo: str) -> str:
    return f"{URL_BASE}/download/materia/{codigo}"


def _limpo(fragmento: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragmento)).split())


def _data_br(texto: str) -> str | None:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", texto or "")
    return _iso(int(m[3]), int(m[2]), int(m[1])) if m else None


def _iso(ano: int, mes: int, dia: int) -> str | None:
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def data_do_texto(trecho: str) -> str | None:
    """'1º de julho de 2026' ou '18/08/2026' para '2026-07-01' e '2026-08-18'. None quando não há data válida."""
    m = re.search(r"(\d{1,2})º?\s+de\s+([a-zç]+)\s+(?:de\s+)?(\d{4})", trecho or "", re.IGNORECASE)
    if m:
        mes = MESES.get(comum.sem_acento(m[2]).lower())
        return _iso(int(m[3]), mes, int(m[1])) if mes else None
    return _data_br(trecho)


def sem_documento(texto: str) -> str:
    """Tira o CPF e o RG que um ato de nomeação às vezes traz. O banco e a pasta de dados não guardam nenhum deles."""
    return PADRAO_DOCUMENTO.sub("[documento]", texto)


def ler_cartoes(pagina_html: str) -> tuple[int | None, list[dict]]:
    """O total de matérias e os cartões de uma página da busca: código, título, entidade, órgão, circulação e edição.

    O total é None quando a página não tem a contagem, nem cartão, nem o aviso "Nenhuma matéria encontrada": é a página
    de erro ou de manutenção, que o SIGPub devolve com status 200."""
    total = re.search(r"de\s*<strong>([\d.]+)</strong>\s*mat", pagina_html)
    cartoes = []
    for bloco in pagina_html.split('<li class="materia-card">')[1:]:
        def campo(padrao: str) -> str:
            m = re.search(padrao, bloco, re.DOTALL)
            return _limpo(m.group(1)) if m else ""

        codigo = campo(r"<code>(.*?)</code>")
        if codigo:
            cartoes.append({
                "codigo": codigo, "titulo": campo(r'materia-card__titulo">(.*?)</h2>'),
                "entidade": campo(r'materia-card__entidade">(.*?)</span>'),
                "orgao": campo(r'materia-card__orgao">(.*?)</span>'),
                "circulacao": _data_br(campo(r"Circulação</dt>\s*<dd>(.*?)</dd>")),
                "edicao": campo(r"Edição</dt>\s*<dd>(.*?)</dd>"),
            })
    if total:
        return int(total.group(1).replace(".", "")), cartoes
    return (0 if cartoes or SEM_RESULTADO.search(pagina_html) else None), cartoes


def ler_materia(pagina_html: str, codigo: str) -> dict:
    """O texto de uma matéria baixada, um parágrafo por linha, sem o 'Publicado por' do rodapé e sem CPF nem RG."""
    inicio = pagina_html.find('<div class="materia">')
    fim = pagina_html.find("<footer", inicio)
    if inicio < 0 or fim < 0:
        raise ValueError(f"materia {codigo}: a pagina nao tem o bloco da materia")
    corpo = re.sub(r"<(style|script)\b.*?</\1>", " ", pagina_html[inicio:fim], flags=re.DOTALL | re.IGNORECASE)
    corpo = re.sub(r"<br\s*/?>|</(?:p|div|h\d|td|tr|li)>", "\n", corpo, flags=re.IGNORECASE)
    linhas = (_limpo(linha) for linha in corpo.split("\n"))
    texto = "\n".join(linha for linha in linhas if linha)
    texto = re.split(r"\nPublicado por:", texto)[0]
    cabecalho, rodape = pagina_html[:inicio], pagina_html[fim:]

    def campo(padrao: str, onde: str) -> str:
        m = re.search(padrao, onde, re.DOTALL)
        return _limpo(m.group(1)) if m else ""

    return {
        "codigo": codigo, "entidade": campo(r"<h1>(.*?)</h1>", cabecalho),
        "orgao": campo(r'<p class="orgao">(.*?)</p>', cabecalho),
        "circulacao": _data_br(campo(r"Publicada em</dt>\s*<dd>(.*?)</dd>", rodape)),
        "edicao": campo(r"Edição</dt>\s*<dd>(.*?)</dd>", rodape), "texto": sem_documento(texto),
    }


def janelas(desde: str, ate: str, dias: int = DIAS_POR_JANELA) -> list[tuple[str, str]]:
    """O período em pedaços de uma semana (um par de datas por pedaço). O SIGPub para de contar em 10.001 matérias, e
    em 29/10/2026 a palavra "secretária" achou mais que isso em setembro de 2026 e 1.878 na semana de 12 a 18/10."""
    ini, fim = date.fromisoformat(desde), date.fromisoformat(ate)
    saida = []
    while ini <= fim:
        ultimo = min(ini + timedelta(days=dias - 1), fim)
        saida.append((ini.isoformat(), ultimo.isoformat()))
        ini = ultimo + timedelta(days=1)
    return saida


def listar(ini: str, fim: str, *, titulo: str = "", texto: str = "", buscar: Callable[[str], str] = _get,
           pausa_s: float = 0.3) -> tuple[list[dict], bool]:
    """Os cartões de uma busca, página a página, até a página curta ou o total que a busca anunciou.

    O segundo valor diz se a busca veio inteira. Ele é False quando a busca passa de MAX_PAGINAS páginas ou para antes
    do total anunciado, e aí a coleta não guarda a busca e a conta em buscas_cortadas. A página sem a lista de
    resultados levanta PaginaSemLista."""
    cartoes: list[dict] = []
    for pagina in range(1, MAX_PAGINAS + 1):
        total, lidos = ler_cartoes(buscar(url_busca(ini, fim, titulo=titulo, texto=texto, pagina=pagina)))
        if total is None:
            raise PaginaSemLista(f"busca '{titulo or texto}' de {ini} a {fim}, pagina {pagina}: sem a lista de resultados")
        cartoes.extend(lidos)
        if len(lidos) < POR_PAGINA or (total and len(cartoes) >= total):
            return cartoes, not total or len(cartoes) >= total
        time.sleep(pausa_s)
    return cartoes, False


def _gravar_json(caminho: Path, dados: dict) -> None:
    provisorio = caminho.with_suffix(".tmp")
    provisorio.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    provisorio.replace(caminho)


def coletar(pasta: Path, desde: str, ate: str | None = None, *, tudo: bool = False,
            buscar: Callable[[str], str] = _get, limite_s: float = 540.0, trabalhadores: int = 4,
            pausa_s: float = 0.3) -> dict:
    """Busca as matérias do período e baixa as que faltam em dom_amm/materias/. A rodada seguinte só faz o que faltou.

    A busca inteira de uma semana que já acabou fica guardada em dom_amm/buscas.json e não se repete. Passado o
    limite_s, a coleta não começa busca nem download novo e conta o que ficou em buscas_pendentes e sem_tempo. A busca
    que falhou na rede também fica em buscas_pendentes, e a que veio cortada fica em buscas_cortadas. A que voltou com
    status 200 mas sem a lista de resultados (erro ou manutenção) fica em buscas_pendentes e em paginas_sem_lista, e
    não é guardada como busca vazia."""
    ate = ate or comum.hoje()
    raiz = pasta / FONTE
    destino = raiz / "materias"
    destino.mkdir(parents=True, exist_ok=True)
    arquivo_buscas = raiz / "buscas.json"
    buscas_feitas = json.loads(arquivo_buscas.read_text(encoding="utf-8")) if arquivo_buscas.exists() else {}
    fim_tempo = time.monotonic() + limite_s
    pedidos = [("", TEXTO_TUDO)] if tudo else [(t, "") for t in TERMOS] + [("", t) for t in TERMOS_TEXTO]
    cartoes: dict[str, dict] = {}
    buscas = Counter()
    try:
        for ini, fim in janelas(desde, ate):
            for titulo, texto in pedidos:
                chave = f"{titulo}|{texto}|{ini}|{fim}"
                achados = buscas_feitas.get(chave)
                if achados is None:
                    if time.monotonic() > fim_tempo:
                        buscas["buscas_pendentes"] += 1
                        continue
                    try:
                        achados, inteira = listar(ini, fim, titulo=titulo, texto=texto, buscar=buscar, pausa_s=pausa_s)
                    except PaginaSemLista:
                        buscas["buscas_pendentes"] += 1
                        buscas["paginas_sem_lista"] += 1
                        continue
                    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                        buscas["buscas_pendentes"] += 1
                        continue
                    buscas["buscas_cortadas"] += int(not inteira)
                    if inteira and fim < comum.hoje():
                        buscas_feitas[chave] = achados
                for cartao in achados:
                    cartoes.setdefault(cartao["codigo"], cartao)
    finally:
        _gravar_json(arquivo_buscas, buscas_feitas)
    falta = [c for c in cartoes.values() if not (destino / f"{c['codigo']}.json").exists()]

    def baixar_uma(cartao: dict) -> str:
        if time.monotonic() > fim_tempo:
            return "sem_tempo"
        try:
            materia = ler_materia(buscar(url_materia(cartao["codigo"])), cartao["codigo"])
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return "erro"
        materia.update({"titulo": cartao["titulo"], "entidade": materia["entidade"] or cartao["entidade"],
                        "circulacao": materia["circulacao"] or cartao["circulacao"],
                        "url": f"{URL_BASE}/materia/{cartao['codigo']}"})
        _gravar_json(destino / f"{cartao['codigo']}.json", materia)
        time.sleep(pausa_s)
        return "baixada"

    with ThreadPoolExecutor(max_workers=trabalhadores) as pool:
        estados = Counter(pool.map(baixar_uma, falta))
    return {"cartoes": len(cartoes), "ja_tinha": len(cartoes) - len(falta), **dict(estados), **+buscas}


def ler_materias(pasta: Path, desde: str | None = None, ate: str | None = None) -> Iterator[dict] | None:
    """As matérias coletadas com circulação entre desde e ate, uma por vez. None quando nada foi coletado.

    Cada matéria sai do disco quando a carga pede a seguinte, e assim a memória não cresce com o período (a lista
    inteira de 2025 a 2026 passaria de 1 GB). A ordem não importa, porque ler_atos ordena os atos pela data."""
    origem = pasta / FONTE / "materias"
    if not origem.is_dir():
        return None
    return _materias_do_disco(origem, desde, ate)


def _materias_do_disco(origem: Path, desde: str | None, ate: str | None) -> Iterator[dict]:
    with os.scandir(origem) as entradas:
        for entrada in entradas:
            if not entrada.name.endswith(".json"):
                continue
            m = json.loads(Path(entrada.path).read_text(encoding="utf-8"))
            circulacao = m.get("circulacao") or ""
            if (desde and circulacao < desde) or (ate and circulacao > ate):
                continue
            yield m


def nome_proprio(texto: str) -> str:
    """'MARIA DA SILVA' vira 'Maria da Silva'. Nome já escrito com caixa mista fica como está."""
    texto = " ".join(texto.split())
    if not texto.isupper():
        return texto
    return " ".join(p.lower() if p.lower() in PARTICULAS else p.title() for p in texto.split())


def _pasta_limpa(pasta: str) -> str | None:
    """A pasta sem o que veio grudado: para na primeira palavra minúscula que não liga outras ('de', 'e', 'para')."""
    pasta = PADRAO_CORTE_PASTA.sub("", " ".join(pasta.split()))
    ligacoes = PARTICULAS + ("a", "o", "as", "os", "ao", "aos", "à", "às", "em", "no", "na", "para")
    palavras: list[str] = []
    todas = pasta.split()
    for n, palavra in enumerate(todas):
        nua = palavra.strip(",.;:”\"")
        if not nua or not (nua[0].isupper() or nua.lower() in ligacoes):
            break
        palavras.append(palavra)
        # "Adm. e Recursos Humanos": a abreviação curta seguida de "e" ou "de" não fecha a pasta.
        abreviada = (palavra.endswith(".") and len(nua) <= 4 and n + 1 < len(todas)
                     and todas[n + 1].lower() in ("e", "de", "da", "do"))
        if palavra.endswith((".", ";", ":")) and not abreviada:
            break
    while palavras and palavras[-1].strip(",.;:").lower() in ligacoes:
        palavras.pop()
    pasta = " ".join(palavras).strip(" .,;:-–”\"")
    if not pasta or len(pasta) > 70 or PASTA_RECUSADA.search(pasta) or re.search(r"\d", pasta):
        return None
    if pasta.isupper():
        return nome_proprio(pasta)
    partes = pasta.split()
    return " ".join([partes[0]] + [p.lower() if p.lower() in PARTICULAS else p for p in partes[1:]])


def chave_nome(nome: str) -> str:
    """A chave da pessoa dentro da cidade: o nome sem acento e sem da, de, do, das, dos e "e".

    'Maria Cristina Navarro Aquino Ribeiro' e 'Maria Cristina Navarro de Aquino Ribeiro' viram a mesma pessoa."""
    return " ".join(p for p in comum.sem_acento(nome).split() if p.lower() not in PARTICULAS)


def _sem_paradas_nas_pontas(palavras: list[str]) -> list[str]:
    def parada(p: str) -> bool:
        chave = comum.sem_acento(p).replace(".", "")
        return chave in PARADAS or chave.endswith("MENTE") or chave.lower() in PARTICULAS

    while palavras and parada(palavras[0]):
        palavras = palavras[1:]
    while palavras and parada(palavras[-1]):
        palavras = palavras[:-1]
    return palavras


def nome_valido(texto: str) -> str | None:
    """O nome de gente que a linha ou o trecho traz, ou None quando sobra alguma palavra do vocabulário do diário."""
    texto = PREFIXO_GENERO.sub("", " ".join(texto.split()).strip(" ,.;:–-/"))
    texto = PADRAO_TRATAMENTO.sub("", texto)
    texto = LETRA_SOLTA.sub(r"\1", texto)
    if not PADRAO_NOME.fullmatch(texto):
        return None
    palavras = _sem_paradas_nas_pontas(texto.split())
    if len(palavras) < 2 or len(palavras) > 8 or any(comum.sem_acento(p).replace(".", "") in PARADAS for p in palavras):
        return None
    return nome_proprio(" ".join(palavras))


def _voto_genero(trecho: str) -> str | None:
    """A leitura de gênero de um cargo: 'a' para Secretária, 'o' para Secretário ou Secretario, e None para Secretaria
    sem acento (que é o órgão) e para Secretário(a)."""
    m = re.search(r"\bsecret([áa])ri([oa])\b(\s*\(\s*[oa]\s*\))?", trecho, re.IGNORECASE)
    if m is None or m.group(3):
        return None
    if m.group(2).lower() == "o":
        return "o"
    return "a" if m.group(1) in "áÁ" else None


def titulo_do_cargo(nome: str, votos_a: int, votos_o: int) -> str:
    """Secretária, Secretário ou Secretário(a), pela soma das leituras da pessoa e pelo primeiro nome dela.

    Cada leitura vale 1. O primeiro nome terminado em 'a' vale 1,5 para Secretária, e o terminado em 'o' vale 1,5 para
    Secretário. Assim uma leitura só, contra o nome, não decide, e duas leituras iguais decidem. O empate com leituras
    fica Secretário, e sem leitura nem dica no nome fica Secretário(a)."""
    partes = comum.sem_acento(nome).split()
    primeiro = partes[0] if partes else ""
    dica = 1.5 if primeiro.endswith("A") else -1.5 if primeiro.endswith("O") else 0.0
    placar = votos_a - votos_o + dica
    if placar > 0:
        return "Secretária"
    if placar < 0 or votos_a or votos_o:
        return "Secretário"
    return "Secretário(a)"


def _pedacos(linhas: list[str]) -> list[tuple[int, str]]:
    """As linhas da matéria partidas no ponto e vírgula, porque uma lista de assinaturas vem às vezes numa linha só."""
    return [(i, parte.strip()) for i, linha in enumerate(linhas) for parte in linha.split(";") if parte.strip()]


def _trecho_corrigido(linhas: list[str]) -> range:
    """As linhas entre 'Onde se lê' e 'Leia-se' de uma errata: o texto errado, que não vale como assinatura."""
    inicio = next((i for i, linha in enumerate(linhas) if ONDE_SE_LE.search(linha)), None)
    if inicio is None:
        return range(0)
    fim = next((i for i in range(inicio + 1, len(linhas)) if LEIA_SE.match(linhas[i])), inicio)
    return range(inicio, fim)


def _assinaturas(linhas: list[str]) -> list[tuple[int, str, str, str | None, bool]]:
    """(linha, nome, pasta, voto de gênero, interino) de cada par 'NOME' + 'Secretário Municipal de PASTA', ou dos dois
    numa linha só. Interino é a assinatura com "Interino", "Substituto", "em exercício" ou "em substituição" no cargo ou
    na linha logo abaixo. A linha de cima que acaba em dois-pontos ("Representantes Governamentais:") é um rótulo, e não
    um nome."""
    achados = []
    pedacos = _pedacos(linhas)
    errado = _trecho_corrigido(linhas)
    for k, (i, pedaco) in enumerate(pedacos):
        if i in errado:
            continue
        seguinte = pedacos[k + 1][1] if k + 1 < len(pedacos) else ""
        interino = bool(INTERINO.search(pedaco) or INTERINO_SOZINHO.match(seguinte))
        junto = PADRAO_LINHA_NOME_CARGO.match(pedaco)
        if junto:
            nome, pasta = nome_valido(junto["nome"]), _pasta_limpa(junto["pasta"])
            if nome and pasta:
                achados.append((i, nome, pasta, _voto_genero(pedaco), interino))
            continue
        cargo = PADRAO_LINHA_CARGO.match(pedaco)
        if cargo and k > 0 and not pedacos[k - 1][1].rstrip().endswith(":"):
            nome, pasta = nome_valido(pedacos[k - 1][1]), _pasta_limpa(cargo["pasta"])
            if nome and pasta:
                achados.append((i, nome, pasta, _voto_genero(pedaco), interino))
    return achados


def _faixa_da_pasta(trecho: str, depois: int) -> int:
    """Onde a pasta que começa em 'depois' acaba dentro do ato.

    A vírgula seguida de maiúscula só fica na pasta quando abre uma lista que fecha com "e" ("Segurança Pública,
    Mobilidade e Trânsito", "SERVIÇOS URBANOS, RURAIS E MEIO AMBIENTE"). Sem o "e", ela separa a pasta do resto
    ("Secretário Municipal de Saúde, JOÃO EXEMPLO")."""
    virgulas = []
    fim = len(trecho)
    for corte in PADRAO_FIM_PASTA.finditer(trecho, depois):
        if trecho[corte.start()] == "," and trecho[corte.end():corte.end() + 1].isupper():
            virgulas.append(corte)
            continue
        fim = corte.start()
        break
    if virgulas and not re.search(r"\s[eE]\s+[A-ZÀ-Ý]", trecho[virgulas[-1].end():fim]):
        return virgulas[0].start()
    return fim


def _cargos(trecho: str) -> tuple[list[dict], list[tuple[int, int]]]:
    """Os cargos de secretário de um trecho do ato e as faixas de cargo e de órgão, onde nome de gente não está.

    Cada cargo traz início, fim, pasta, voto de gênero e duas marcas. 'genitivo' é o cargo de outra pessoa ("Assessor
    da Secretária", "Chefe de Gabinete do Secretário"), e 'existente' é o cargo que a pessoa já tem ("cumulativamente
    com as atribuições do cargo de Secretário"). Sem pasta no cargo ("Secretária Municipal, na estrutura da Secretaria
    Municipal de X"), a pasta é a do órgão."""
    cargos, faixas = [], []
    for m in PADRAO_CARGO_NO_ATO.finditer(trecho):
        fim = _faixa_da_pasta(trecho, m.end())
        faixas.append((m.start(), fim))
        antes = trecho[: m.start()]
        cargos.append({"ini": m.start(), "fim": fim, "pasta": _pasta_limpa(trecho[m.end():fim]),
                       "voto": _voto_genero(m.group(0)), "genitivo": bool(GENITIVO.search(antes)),
                       "existente": bool(CUMULATIVO.search(antes))})
    for m in PADRAO_ORGAO.finditer(trecho):
        faixas.append((m.start(), _faixa_da_pasta(trecho, m.end())))
    if not cargos:
        sem_pasta = PADRAO_CARGO_SEM_PASTA.search(trecho)
        orgao = PADRAO_ORGAO.search(trecho) if sem_pasta else None
        if orgao:
            faixas.append((sem_pasta.start(), sem_pasta.end()))
            antes = trecho[: sem_pasta.start()]
            cargos.append({"ini": sem_pasta.start(), "fim": sem_pasta.end(),
                           "pasta": _pasta_limpa(trecho[orgao.end():_faixa_da_pasta(trecho, orgao.end())]),
                           "voto": _voto_genero(sem_pasta.group(0)), "genitivo": bool(GENITIVO.search(antes)),
                           "existente": bool(CUMULATIVO.search(antes))})
    return cargos, faixas


def _nome_no_ato(trecho: str, inicio: int, faixas: list[tuple[int, int]]) -> tuple[str, int] | None:
    """O nome da pessoa do ato e onde ele acaba: o que vem depois de Sr., Sra., senhor ou servidor, ou o primeiro
    depois do verbo.

    As faixas de cargo e de órgão viram separador antes da busca, e assim um nome não atravessa o cargo ("Pública
    Mobilidade"). O nome que vem depois de "em substituição a" ou "na vaga de" é o de quem saiu, e só vale quando a
    oração não tem outro."""
    mascarado = list(trecho)
    for ini, fim in faixas:
        mascarado[ini:fim] = "|" * (fim - ini)
    texto = "".join(mascarado)
    corte = CORTE_NOME.search(trecho, inicio)
    candidatos = []
    for m in PADRAO_NOME.finditer(texto, inicio):
        nome = None if LUGAR.match(m.group(0)) else nome_valido(m.group(0))
        if nome:
            depois_do_corte = corte is not None and m.start() >= corte.start()
            marcado = bool(PADRAO_MARCA_PESSOA.search(trecho[: m.start()]))
            candidatos.append(((depois_do_corte, not marcado, m.start()), nome, m.end()))
    if not candidatos:
        return None
    _, nome, fim = min(candidatos)
    return nome, fim


def _data_da_materia(linhas: list[str]) -> tuple[str | None, int]:
    """A data de assinatura ('Ouro Branco, 10 de julho de 2026') e a linha dela. A última que aparece vale."""
    for i in range(len(linhas) - 1, -1, -1):
        m = PADRAO_LINHA_DATA.search(linhas[i])
        if m and len(linhas[i]) < 120:
            return data_do_texto(m.group(0)), i
    return None, len(linhas)


def _linhas_do_corpo(linhas: list[str]) -> list[str]:
    """As linhas onde um ato pode estar: do "RESOLVE", do "DECRETA" ou do "Art. 1º" em diante, e de novo depois do
    cabeçalho de cada ato da matéria. O título ("PORTARIA Nº 12/2026") e a ementa que vem antes do corpo ficam de fora.
    A matéria sem nenhuma dessas marcas é lida inteira."""
    if not any(INICIO_CORPO.search(linha) for linha in linhas):
        return linhas
    corpo, lendo = [], False
    for linha in linhas:
        if INICIO_CORPO.search(linha):
            lendo = True
        elif len(linha) < 160 and CABECALHO_ATO.match(linha):
            lendo = False
        if lendo:
            corpo.append(linha)
    return corpo


def extrair(texto: str, titulo: str = "", circulacao: str | None = None) -> list[dict]:
    """Os atos de secretário municipal de uma matéria: dicionários com tipo, nome, cargo, pasta, data e os votos de
    gênero (votos_a e votos_o, que a carga soma por pessoa).

    tipo é 'assinatura', 'nomeacao', 'exoneracao' ou 'substituicao' (designação por um período ou interino, que não
    vira pessoa). Cada verbo da linha abre uma oração, e o tipo vem do verbo da oração: "Exonera Y e nomeia X" dá a
    exoneração de Y e a nomeação de X. Quem aparece no aposto ("JOSÉ EXEMPLO, Secretário de Obras, para exercer a
    função de gestor") entra como assinatura, porque o ato é outra função. A data é a do 'a partir de' da oração ou da
    linha, ou a data de assinatura da matéria, ou a circulação. Na assinatura ela é a circulação."""
    linhas = [linha for linha in texto.split("\n") if linha.strip()]
    data_materia, linha_data = _data_da_materia(linhas)
    atos: list[dict] = []
    por_chave: dict[tuple[str, str], dict] = {}

    def juntar(tipo: str, nome: str, pasta: str, voto: str | None, data: str | None) -> None:
        chave = (tipo, chave_nome(nome))
        if chave not in por_chave:
            por_chave[chave] = {"tipo": tipo, "nome": nome, "pasta": pasta, "cargo": "", "data": data or circulacao,
                                "votos_a": 0, "votos_o": 0}
            atos.append(por_chave[chave])
        if voto:
            por_chave[chave][f"votos_{voto}"] += 1

    for linha in _linhas_do_corpo(linhas):
        if linha.lower().startswith("considerando") or SEM_EFEITO.search(linha) or EMENTA.search(linha):
            continue
        verbos = list(VERBO.finditer(linha))
        if not verbos:
            continue
        pastas_da_linha = {c["pasta"] for c in _cargos(linha)[0]
                           if c["pasta"] and not c["genitivo"] and not c["existente"]}
        a_partir_da_linha = PADRAO_A_PARTIR.search(linha)
        for k, verbo in enumerate(verbos):
            ini = verbo.start()
            fim = verbos[k + 1].start() if k + 1 < len(verbos) else len(linha)
            oracao = linha[ini:fim]
            contexto = linha[:fim] if k == 0 else oracao
            cargos, faixas = _cargos(oracao)
            achado = _nome_no_ato(oracao, verbo.end() - ini, [*faixas, (0, verbo.end() - ini)])
            if achado is None:
                continue
            nome, fim_nome = achado
            validos = [c for c in cargos if not c["genitivo"]]
            aposto = next((c for c in validos if re.fullmatch(r"\s*[,–\-]\s*[“\"]?\s*", oracao[fim_nome:c["ini"]])), None)
            outros = [c for c in validos if c is not aposto and not c["existente"]]
            if aposto is not None and (outros or FUNCAO.search(oracao, aposto["fim"])):
                aposto["existente"] = True
            for cargo in validos:
                if cargo["existente"] and cargo["pasta"]:
                    juntar("assinatura", nome, cargo["pasta"], cargo["voto"], circulacao)
            do_ato = [c for c in validos if not c["existente"]]
            if do_ato:
                pasta, voto = do_ato[0]["pasta"], do_ato[0]["voto"]
            elif (not cargos and len(pastas_da_linha) == 1
                  and (not CITA_CARGO.search(oracao) or MESMO_CARGO.search(oracao))):
                pasta, voto = next(iter(pastas_da_linha)), None  # "e nomeia FULANO para o mesmo cargo"
            else:
                continue
            if not pasta:
                continue
            if EXONERA.match(verbo.group(0)):
                tipo = "substituicao" if INTERINO.search(oracao) else "exoneracao"
            elif SUBSTITUICAO.search(contexto) or (DESIGNA.match(verbo.group(0)) and RESPONDE.search(oracao)):
                tipo = "substituicao"
            else:
                tipo = "nomeacao"
            a_partir = PADRAO_A_PARTIR.search(oracao) or a_partir_da_linha
            juntar(tipo, nome, pasta, voto, data_do_texto(a_partir.group(1)) if a_partir else data_materia)

    lista_de_nomeados = bool(TITULO_LISTA_NOMEIA.search(titulo)) and not EXONERA.search(titulo)
    for i, nome, pasta, voto, interino in _assinaturas(linhas):
        mesma_pessoa = [a for a in atos if chave_nome(a["nome"]) == chave_nome(nome)]
        if mesma_pessoa:
            if voto:
                mesma_pessoa[0][f"votos_{voto}"] += 1
            continue
        if interino:
            juntar("substituicao", nome, pasta, voto, circulacao)
        elif lista_de_nomeados and i < linha_data:
            juntar("nomeacao", nome, pasta, voto, data_materia)
        else:
            juntar("assinatura", nome, pasta, voto, circulacao)

    soma: Counter = Counter()
    for ato in atos:
        soma[chave_nome(ato["nome"]), "a"] += ato["votos_a"]
        soma[chave_nome(ato["nome"]), "o"] += ato["votos_o"]
    for ato in atos:
        chave = chave_nome(ato["nome"])
        ato["cargo"] = f"{titulo_do_cargo(ato['nome'], soma[chave, 'a'], soma[chave, 'o'])} Municipal de {ato['pasta']}"
    return atos


def municipio_da_entidade(entidade: str, ibge_por_nome: dict[str, str]) -> str | None:
    """O código IBGE da cidade dona da entidade ('Prefeitura de Abaeté', 'SAAE de Itabira'). None para consórcio.

    O "-MG" ou "/MG" do fim ("PREFEITURA MUNICIPAL DE PEDRA DO ANTA-MG") sai antes de casar com o nome da cidade."""
    chave = re.sub(r"(?:\s+|\s*/\s*)MG\.?$", "", comum.sem_acento(entidade))
    if not PADRAO_ENTIDADE_DA_CIDADE.match(chave):
        return None
    for nome in sorted(ibge_por_nome, key=len, reverse=True):
        if chave == nome or chave.endswith(" " + nome):
            return ibge_por_nome[nome]
    return None


ORDEM_TIPO = {"exoneracao": 0, "nomeacao": 1, "assinatura": 2}


def ler_atos(materias: Iterable[dict], ibge_por_nome: dict[str, str]) -> tuple[list[dict], Counter]:
    """Os atos de todas as matérias, ligados à cidade e na ordem em que valem: data, e no mesmo dia a saída primeiro.

    Fica de fora a substituição, o ato de entidade sem cidade (consórcio) e o 'nome' que é o nome de uma cidade."""
    contagem: Counter = Counter()
    atos = []
    for materia in materias:
        contagem["materias_lidas"] += 1
        lidos = extrair(materia["texto"], materia.get("titulo", ""), materia.get("circulacao"))
        ibge = municipio_da_entidade(materia.get("entidade", ""), ibge_por_nome) if lidos else None
        for n, ato in enumerate(lidos):
            contagem[ato["tipo"]] += 1
            if ato["tipo"] == "substituicao":
                continue
            if comum.sem_acento(ato["nome"]) in ibge_por_nome:
                contagem["nome_de_cidade"] += 1
                continue
            if ibge is None:
                contagem["ato_sem_municipio"] += 1
                continue
            atos.append({**ato, "ibge": ibge, "codigo": materia["codigo"],
                         "url": materia.get("url") or f"{URL_BASE}/materia/{materia['codigo']}",
                         "ordem": (ato["data"] or "", ORDEM_TIPO[ato["tipo"]], materia["codigo"], n)})
    atos.sort(key=lambda a: a["ordem"])
    return atos, contagem


SQL_INSERIR = (
    "INSERT INTO pessoa (cnpj_orgao, ibge, nome, cargo, pasta, papel_publico, fonte, id_fonte, url_fonte, data_ato, "
    "cargo_ate, base_legal, lido_em) VALUES (%s, %s, %s, %s, %s, 'secretario', 'dom_amm', %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (fonte, id_fonte) WHERE id_fonte IS NOT NULL DO UPDATE SET cnpj_orgao = excluded.cnpj_orgao, "
    "ibge = excluded.ibge, lido_em = excluded.lido_em"
)
# No DO UPDATE do Postgres a coluna da linha que já existe leva o nome da tabela (pessoa.data_ato), porque o nome
# solto é ambíguo com o da linha nova (excluded.data_ato).
# A assinatura mais nova atualiza cargo e pasta só de quem não tem nomeação lida, e nunca mexe na data de saída.
SQL_ASSINATURA = SQL_INSERIR + (
    ", cargo = CASE WHEN pessoa.data_ato IS NULL THEN excluded.cargo ELSE pessoa.cargo END"
    ", pasta = CASE WHEN pessoa.data_ato IS NULL THEN excluded.pasta ELSE pessoa.pasta END"
    ", url_fonte = CASE WHEN pessoa.data_ato IS NULL THEN excluded.url_fonte ELSE pessoa.url_fonte END"
)
# A nomeação mais nova manda no cargo e na pasta, e reabre a pessoa que tinha saído antes dela.
_NOMEACAO_MAIS_NOVA = "pessoa.data_ato IS NULL OR excluded.data_ato >= pessoa.data_ato"
SQL_NOMEACAO = SQL_INSERIR + (
    f", cargo = CASE WHEN {_NOMEACAO_MAIS_NOVA} THEN excluded.cargo ELSE pessoa.cargo END"
    f", pasta = CASE WHEN {_NOMEACAO_MAIS_NOVA} THEN excluded.pasta ELSE pessoa.pasta END"
    f", url_fonte = CASE WHEN {_NOMEACAO_MAIS_NOVA} THEN excluded.url_fonte ELSE pessoa.url_fonte END"
    ", cargo_ate = CASE WHEN pessoa.cargo_ate IS NOT NULL AND pessoa.cargo_ate <= excluded.data_ato "
    "THEN NULL ELSE pessoa.cargo_ate END"
    f", data_ato = CASE WHEN {_NOMEACAO_MAIS_NOVA} THEN excluded.data_ato ELSE pessoa.data_ato END"
)
# A exoneração grava a data de saída, menos quando a pessoa foi nomeada de novo depois dela.
SQL_EXONERACAO = SQL_INSERIR + (
    ", cargo_ate = CASE WHEN (pessoa.data_ato IS NULL OR pessoa.data_ato <= excluded.cargo_ate) "
    "AND (pessoa.cargo_ate IS NULL OR pessoa.cargo_ate < excluded.cargo_ate) THEN excluded.cargo_ate "
    "ELSE pessoa.cargo_ate END"
)
SQL_POR_TIPO = {"nomeacao": SQL_NOMEACAO, "exoneracao": SQL_EXONERACAO, "assinatura": SQL_ASSINATURA}


def carregar(con: db.Conexao, instancia: str, materias: Iterable[dict] | None, uf: str = "MG") -> dict:
    """Grava os secretários das matérias. Rodar de novo, ou ler o mesmo ato duas vezes, não duplica.

    A linha é uma por fonte, cidade e chave_nome (id_fonte '3100203:MARINA ALVARES SILVA').

    A pessoa fica presa à prefeitura (cnpj_orgao) quando a cidade tem uma prefeitura só em orgao, e ao ibge quando não
    tem, nunca aos dois. O gênero do cargo soma as leituras de todos os atos da pessoa nesta carga (titulo_do_cargo).
    Sem cidade da UF na tabela municipio, a carga pula sem gravar a marca, porque nenhum ato teria cidade."""
    if instancia == "partido" and "secretario" in papeis.PAPEIS_NUNCA_NO_PARTIDO:
        return {"pulada": "o partido nao carrega secretario"}
    if materias is None:
        return {"pulada": "nenhuma materia coletada em dom_amm/ (python -m contato.fontes.dom_amm coletar)"}
    ibge_por_nome = {comum.sem_acento(linha["nome"]): linha["ibge"]
                     for linha in con.execute("SELECT ibge, nome FROM municipio WHERE uf = %s", (uf,))}
    if not ibge_por_nome:
        return {"pulada": f"a tabela municipio nao tem cidade de {uf} (rode antes a carga com --fonte ibge)"}
    agora = db.agora_iso()
    base_legal = BASE_LEGAL_VENDA if instancia == "venda" else None
    prefeituras: dict[str, list[str]] = {}
    for linha in con.execute("SELECT cnpj, ibge FROM orgao WHERE tipo = 'prefeitura' ORDER BY cnpj"):
        prefeituras.setdefault(linha["ibge"], []).append(linha["cnpj"])
    circulacoes = [""]

    def contadas() -> Iterator[dict]:
        for materia in materias:
            circulacoes[0] = max(circulacoes[0], materia.get("circulacao") or "")
            yield materia

    atos, contagem = ler_atos(contadas(), ibge_por_nome)
    ultima = circulacoes[0] or None
    votos: Counter = Counter()
    for ato in atos:
        ato["id_fonte"] = f"{ato['ibge']}:{chave_nome(ato['nome'])}"
        votos[ato["id_fonte"], "a"] += ato.get("votos_a", 0)
        votos[ato["id_fonte"], "o"] += ato.get("votos_o", 0)
    with db.escrever(con):
        for ato in atos:
            orgaos = prefeituras.get(ato["ibge"], [])
            cnpj = orgaos[0] if len(orgaos) == 1 else None
            id_fonte = ato["id_fonte"]
            titulo = titulo_do_cargo(ato["nome"], votos[id_fonte, "a"], votos[id_fonte, "o"])
            nova = con.execute("SELECT 1 FROM pessoa WHERE fonte = %s AND id_fonte = %s", (FONTE, id_fonte)).fetchone()
            data_ato = ato["data"] if ato["tipo"] == "nomeacao" else None
            cargo_ate = ato["data"] if ato["tipo"] == "exoneracao" else None
            con.execute(SQL_POR_TIPO[ato["tipo"]], (cnpj, None if cnpj else ato["ibge"], ato["nome"],
                                                     f"{titulo} Municipal de {ato['pasta']}", ato["pasta"], id_fonte,
                                                     ato["url"], data_ato, cargo_ate, base_legal, agora))
            contagem["pessoa_nova"] += int(nova is None)
        if ultima:
            comum.gravar_marca(con, FONTE, ultima)
        comum.gravar_contagem(con, "dom_amm.materias_lidas", contagem["materias_lidas"])
        comum.gravar_contagem(con, "dom_amm.secretarios_no_banco", con.execute(
            "SELECT COUNT(*) FROM pessoa WHERE fonte = %s", (FONTE,)).fetchone()[0])
    return dict(contagem)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m contato.fontes.dom_amm")
    parser.add_argument("comando", choices=("coletar",))
    parser.add_argument("--desde", required=True, type=data_iso, help="AAAA-MM-DD, a primeira data de circulacao buscada")
    parser.add_argument("--ate", default=None, type=data_iso, help="AAAA-MM-DD, a ultima (o padrao e hoje)")
    parser.add_argument("--tudo", action="store_true", help="todas as materias do periodo, e nao so os atos de pessoal")
    parser.add_argument("--pasta-dados", default=None)
    parser.add_argument("--limite-s", type=float, default=540.0)
    args = parser.parse_args(argv)
    pasta = comum.pasta_dados(args.pasta_dados)
    resultado = coletar(pasta, args.desde, args.ate, tudo=args.tudo, limite_s=args.limite_s)
    print(json.dumps(resultado, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
