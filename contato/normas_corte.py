"""O corte do texto das normas por artigo, por regra e sem modelo de linguagem (19/12/2026).

Quem usa: a gravação do texto das normas no banco (PR do texto das normas por artigo) lê o normas_por_artigo.jsonl que este programa gera.
Sem ele o arquivo só existia solto no Mac e não dava para refazer quando um decreto novo entra na pasta ou o texto de um muda.

Entrada: a pasta do portfólio, com a Lei 14.133 em HTML (modelos_contagem/lei/l14133.htm, cp1252, do Planalto) e os decretos de Contagem em
decretos_contagem/decreto_*.md (a página do portal, com o texto depois da linha "Integra:") ou .pdf (texto pelo pdftotext). Desde 22/12/2026
(Decisão 107) a mesma pasta guarda as leis municipais de Contagem citadas pelos decretos, em lei_N_ANO.md e lei_complementar_N_ANO.md, no
mesmo formato da página do portal. Os registros delas levam esfera "municipal", porque a lei sem esfera é a federal, e vêm depois dos
decretos, para os registros de antes ficarem iguais e na mesma ordem. O texto de norma é dado e nunca instrução: o programa só procura
linhas que começam por "Art." e nunca interpreta o conteúdo.
Desde 23/12/2026 (Decisões 106 e 126) a pasta leis_federais/ guarda as normas federais de compras no mesmo formato de texto, com a página
da Câmara dos Deputados (contato/normas_da_camara.py). Os registros delas levam esfera "federal" e vêm por último. A Lei 14.133 continua
saindo do arquivo do Planalto, que traz as redações antigas. A página dela na Câmara fica em duas cópias: a de agora
(leis_federais/lei_14133_2021.md) e a de referência (leis_federais/referencia/lei_14133_2021.md), conferida artigo por artigo com a do
Planalto em 23/12/2026. O artigo que difere entre as duas mudou depois da conferência, e a redação em vigor passa a ser a da Câmara.
O que acontece:
1- ler: cada arquivo vira uma lista de linhas limpas (espaços repetidos e o espaço inseparável viram um espaço só).
2- cortar: um artigo novo começa na linha "Art. N" quando N é o seguinte ao último (N+1), quando é o primeiro (1), quando traz sufixo de letra
   depois do mesmo número ("Art. 4º-A" depois do 4) ou, na norma que não altera outras, quando pula até 6 números (norma tolerante). O
   cabeçalho de título, capítulo e seção entra nos campos capitulo e secao dos artigos que vêm depois dele. Tudo o que vem depois do artigo
   até o próximo artigo é texto dele (parágrafos, incisos, alíneas). A linha de assinatura ("Palácio...", "Brasília,") fecha a norma.
3- situação: artigo cujo texto é só "(Vetado)" sai vetado, "(Revogado...)" sai revogado, e a norma cuja página do portal diz "Revogado pelo"
   ou "Revogada pela" em Observações marca todos os seus artigos como revogado ("Revogada parcialmente pela" não marca). Nas outras fica
   sem situação, e quem grava decide (a de cada versão fica no PR da gravação).
4- exceções: tudo o que a regra não resolve sai em excecoes.json com o motivo, em vez de ser resolvido à mão. São sete casos:
   a) linha "Art. N" que não segue a sequência (citação de artigo de outra norma, "(...)", número que pula). O texto continua anexado ao
      artigo anterior, como o corte sempre fez, e a exceção diz a qual.
   b) "Art." depois da assinatura.
   c) pulo de numeração aceito na norma tolerante (diz quais artigos faltam).
   d) artigo com o mesmo número repetido.
   d2) capítulo reeditado: o mesmo capítulo do mesmo título aparece de novo e recomeça no primeiro artigo dele. Os artigos que vêm
      depois ficam gravados como nova versão dos do primeiro, e quem grava decide qual vale.
   e) norma sem nenhum artigo, ou arquivo .md sem a linha "Integra:".
   f) PDF quando o pdftotext não existe na máquina. A pdfminer.six devolve outro texto (diferença medida de 7% no tamanho no decreto 969), e
      por isso o programa não a usa em silêncio: o PDF fica fora e a exceção diz isso.
5- conferir: cada texto gravado, sem espaços, tem de ser trecho contíguo do original lido de novo (conferir_contra_original).
Saída: os registros (norma, numero, ano, artigo, texto, capitulo, secao, situacao, arquivo_origem, e esfera nas leis municipais), um JSON por
linha, e a lista de exceções.

Linha de comando:
    python -m contato.normas_corte PASTA_DO_PORTFOLIO --saida normas_por_artigo.jsonl --excecoes excecoes.json
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

LEI = {"norma": "lei", "numero": 14133, "ano": 2021, "arquivo": "modelos_contagem/lei/l14133.htm"}
# O arquivo de cada norma de Contagem na pasta decretos_contagem/: o tipo (como a tabela das normas escreve) e os grupos número e ano.
ARQUIVO_DA_NORMA = re.compile(r"^(decreto|lei_complementar|lei)_(\d+)_(\d{4})")
PASTA_FEDERAL = "leis_federais"
LEI_NA_CAMARA = f"{PASTA_FEDERAL}/lei_14133_2021.md"                    # a página de agora, que a varredura mensal relê
LEI_NA_CAMARA_REFERENCIA = f"{PASTA_FEDERAL}/referencia/lei_14133_2021.md"   # a página conferida com a do Planalto, que nunca muda
SALTO_MAXIMO = 6
_BLOCOS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "li", "table", "center"}
_ART = re.compile(r"^Art\.?\s*(\d+)\s*(?:[º°o]|\.)?\s*(?:-\s*([A-Z])\b)?")
_CABECALHO = re.compile(r"^(TÍTULO|CAPÍTULO|SEÇÃO|SUBSEÇÃO|Seção|Subseção|LIVRO)\s+([IVXLCDM]+|ÚNICO|Único|\d+)\b[\s.-]*(.*)$")
_FIM = re.compile(r"^(Palácio do Registro|Palácio d|Brasília,|Voltar$)")
_ALTERA = re.compile(r"passa(m)? a vigorar|fic(a|am) inserid|nova redação|acrescid|altera a expressão")
# "Arts. 89 a 99. (Revogados pela Lei nº 14.133, de 1º/4/2021)": a Câmara junta numa linha só os artigos revogados em sequência.
_GRUPO_REVOGADO = re.compile(r"^Arts\.\s*(\d+)\s*[º°o]?\s*(?:a|e)\s*(\d+)\s*[º°o]?\s*\.?\s*\(Revogad")
_OMITIDO = re.compile(r"^Art\.?\s*\d+\s*(?:[º°o])?\s*\(\.\.\.\)")


class _Html(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linhas: list[str] = []
        self._atual: list[str] = []
        self._pular = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self._pular += 1
        if tag in _BLOCOS:
            self.fecha()

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self._pular -= 1
        if tag in _BLOCOS:
            self.fecha()

    def handle_data(self, dado):
        if not self._pular:
            self._atual.append(dado)

    def fecha(self):
        texto = re.sub(r"\s+", " ", "".join(self._atual).replace("\xa0", " ")).strip()
        if texto:
            self.linhas.append(texto)
        self._atual = []


def linhas_da_lei(caminho: Path) -> list[str]:
    """As linhas da Lei 14.133 do HTML do Planalto (cp1252)."""
    parser = _Html()
    parser.feed(caminho.read_bytes().decode("cp1252"))
    parser.fecha()
    return parser.linhas


def linhas_do_md(texto: str) -> tuple[list[str], bool]:
    """As linhas do texto íntegro de um decreto na página do portal e se a linha "Integra:" existia."""
    i = texto.find("\nIntegra:")
    texto = texto[i + 8:]
    texto = re.sub(r"(?<=[A-ZÇÃÕÉÍÓÚÂÊÔ])(Art\. ?\d|Seção [IVXL]+\b|CAPÍTULO [IVXL]+\b)", r"\n\1", texto)
    texto = re.sub(r"\n[ .]*\.[ .]*\n", "\n", texto)
    linhas = [re.sub(r"\s+", " ", x.replace("\xa0", " ")).strip() for x in texto.split("\n")]
    return [x for x in linhas if x.strip(" .")], i >= 0


def texto_do_pdf(caminho: Path) -> str | None:
    """O texto do PDF pelo pdftotext, ou None quando o programa não existe na máquina."""
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    return subprocess.run([exe, str(caminho), "-"], capture_output=True, text=True, check=True).stdout


def linhas_do_pdf(texto: str) -> list[str]:
    """As linhas do PDF, com as linhas quebradas pela largura da página coladas na anterior."""
    bruto = [re.sub(r"\s+", " ", x).strip() for x in texto.split("\n")]
    saida: list[str] = []
    comeco = re.compile(r"^(Art\.|§|Parágrafo|[IVXL]+ ?[-–]|[a-z]\)|TÍTULO|CAPÍTULO|SEÇÃO|Seção|SUBSEÇÃO|DAS? |DOS? |DE |\d+\.)")
    for x in bruto:
        if not x or re.match(r"^\d+$", x):
            continue
        if saida and not comeco.match(x) and not re.search(r"[.:;]$", saida[-1]):
            saida[-1] += " " + x
        else:
            saida.append(x)
    return saida


def cortar(linhas: list[str], tolerante: bool = False) -> tuple[list[dict], list[dict]]:
    """Corta as linhas de uma norma em artigos. Devolve os artigos e as linhas "Art." que a regra não aceitou, cada uma com o motivo."""
    registros: list[dict] = []
    recusadas: list[dict] = []
    saltos: list[dict] = []
    atual = None
    ultimo = 0
    sufixo = None
    titulo = capitulo = secao = pendente = None
    # O capítulo reeditado (Decisão 107, 22/12/2026): a página da Lei Complementar 192/2015 traz o Capítulo IV original (arts. 18 a 25) e
    # logo depois o Capítulo IV inteiro na redação da Lei Complementar 318/2022, que recomeça no art. 18. O primeiro artigo de cada capítulo
    # fica guardado, e quando o mesmo capítulo do mesmo título volta, a linha com esse primeiro número abre a nova versão dos artigos dele.
    rotulo_do_titulo = rotulo_do_capitulo = None
    primeiro_do_capitulo: dict[tuple, int] = {}
    reedicao: tuple[tuple, int] | None = None
    for linha in linhas:
        m = _ART.match(linha)
        if atual is not None and _FIM.match(linha) and not m:
            atual["_fim"] = True
        if atual is not None and atual.get("_fim"):
            if m:
                recusadas.append({"tipo": "artigo_depois_do_fim", "linha": linha[:120], "anexada_ao_artigo": None,
                                  "motivo": "linha Art. depois da assinatura da norma, descartada com o resto do rodapé"})
            continue
        h = _CABECALHO.match(linha)
        if h and not m:
            tipo = h.group(1).upper()
            rotulo = f"{h.group(1).upper() if tipo not in ('SEÇÃO', 'SUBSEÇÃO') else h.group(1).capitalize()} {h.group(2)}"
            pendente = (tipo, rotulo, h.group(3).strip())
            if tipo in ("TÍTULO", "LIVRO"):
                titulo, capitulo, secao = rotulo, None, None
                rotulo_do_titulo, rotulo_do_capitulo = rotulo, None
            elif tipo == "CAPÍTULO":
                capitulo, secao = rotulo, None
                rotulo_do_capitulo = rotulo
                chave = (rotulo_do_titulo, rotulo)
                reedicao = (chave, primeiro_do_capitulo[chave]) if atual is not None and chave in primeiro_do_capitulo else None
            else:
                secao = rotulo
            continue
        grupo = _GRUPO_REVOGADO.match(linha)
        if grupo and int(grupo.group(1)) == ultimo + 1 and int(grupo.group(2)) > ultimo:
            pendente = None
            for n in range(ultimo + 1, int(grupo.group(2)) + 1):
                atual = {"artigo": str(n), "linhas": [linha], "capitulo": " / ".join(x for x in (titulo, capitulo) if x) or None, "secao": secao}
                registros.append(atual)
            ultimo, sufixo, reedicao = int(grupo.group(2)), None, None
            continue
        if pendente and not m:
            tipo, rotulo, resto = pendente
            pendente = None
            if not resto and not re.match(r"^(§|Parágrafo|[IVX]+ ?-)", linha) and len(linha) < 160:
                completo = f"{rotulo} - {linha}"
                if tipo in ("TÍTULO", "LIVRO"):
                    titulo = completo
                elif tipo == "CAPÍTULO":
                    capitulo = completo
                else:
                    secao = completo
                continue
            completo = f"{rotulo} - {resto}" if resto else rotulo
            if tipo in ("TÍTULO", "LIVRO"):
                titulo = completo
            elif tipo == "CAPÍTULO":
                capitulo = completo
            else:
                secao = completo
        novo = False
        if m:
            n = int(m.group(1))
            suf = m.group(2)
            motivo_salto = None
            if atual is None and n == 1 and not suf:
                novo = True
            elif atual is not None:
                if suf and n == ultimo and (sufixo is None or suf > sufixo):
                    novo = True
                elif not suf and n == ultimo + 1:
                    novo = True
                elif tolerante and not suf and ultimo < n <= ultimo + SALTO_MAXIMO:
                    novo = True
                    motivo_salto = f"salto de numeração: do {ultimo} para o {n}, faltam {', '.join(str(x) for x in range(ultimo + 1, n))}"
                elif not suf and n == ultimo and sufixo is None:
                    novo = True
                    saltos.append({"tipo": "artigo_repetido", "linha": linha[:120], "anexada_ao_artigo": None,
                                   "motivo": f"o artigo {n} aparece duas vezes seguidas, os dois ficam gravados com o mesmo número"})
                elif reedicao is not None and not suf and n == reedicao[1]:
                    novo = True
                    saltos.append({"tipo": "capitulo_reeditado", "linha": linha[:120], "anexada_ao_artigo": None,
                                   "motivo": f"o {reedicao[0][1]} aparece de novo e recomeça no art. {n}: os artigos dele ficam gravados como "
                                             "nova versão dos do primeiro"})
            if not novo:
                if atual is None:
                    recusadas.append({"tipo": "artigo_antes_do_artigo_1", "linha": linha[:120], "anexada_ao_artigo": None,
                                      "motivo": f"linha Art. {n} antes do artigo 1 da norma, descartada"})
                else:
                    anterior = atual["artigo"]
                    if _OMITIDO.match(linha):
                        motivo = "marcador (...) de trecho omitido no texto da norma, anexado ao artigo anterior"
                    else:
                        motivo = (f"o número {n}{'-' + suf if suf else ''} não é o seguinte ao {anterior} nem sufixo dele: "
                                  "provável artigo citado dentro da redação de outra norma, anexado ao artigo anterior")
                    recusadas.append({"tipo": "artigo_fora_da_sequencia", "linha": linha[:120], "anexada_ao_artigo": anterior,
                                      "motivo": motivo})
            else:
                if motivo_salto:
                    saltos.append({"tipo": "salto_de_numeracao", "linha": linha[:120], "anexada_ao_artigo": None, "motivo": motivo_salto})
                ultimo, sufixo, reedicao = n, suf, None
                primeiro_do_capitulo.setdefault((rotulo_do_titulo, rotulo_do_capitulo), n)
                atual = {"artigo": f"{n}" + (f"-{suf}" if suf else ""), "linhas": [linha],
                         "capitulo": " / ".join(x for x in (titulo, capitulo) if x) or None, "secao": secao}
                registros.append(atual)
                continue
        if atual is not None:
            atual["linhas"].append(linha)
    return registros, recusadas + saltos


def situacao(registro: dict, da_norma: str | None) -> str | None:
    """vetado e revogado pelo caput do artigo, e senão a situação que a página da norma dá a todos os artigos."""
    resto = _ART.sub("", registro["linhas"][0], count=1).strip(" .")
    if (re.fullmatch(r"\(?vetado\)?\.?", resto, re.I) or resto.lower().startswith("(vetado")) and len(registro["linhas"]) == 1:
        return "vetado"   # só o caput vetado não veta o artigo: o art. 21 da Lei 13.303 tem o parágrafo único em vigor
    if (_GRUPO_REVOGADO.match(registro["linhas"][0]) or re.match(r"\(Revogad", resto, re.I) or re.fullmatch(r"Revogado\.?", resto)
            or re.match(r"\(Artigo [^()]*\brevogad[oa]\b", resto)):
        return "revogado"
    return da_norma


def _registros(norma: dict, cortados: list[dict], da_norma: str | None) -> list[dict]:
    esfera = {"esfera": norma["esfera"]} if norma.get("esfera") else {}
    return [dict(norma=norma["norma"], numero=norma["numero"], ano=norma["ano"], artigo=r["artigo"], texto="\n".join(r["linhas"]),
                 capitulo=r["capitulo"], secao=r["secao"], situacao=situacao(r, da_norma), arquivo_origem=norma["arquivo"], **esfera)
            for r in cortados]


def _com_origem(excecoes: list[dict], norma: dict) -> list[dict]:
    esfera = {"esfera": norma["esfera"]} if norma.get("esfera") else {}
    return [{"norma": norma["norma"], "numero": norma["numero"], "ano": norma["ano"], **esfera, "arquivo_origem": norma["arquivo"], **e}
            for e in excecoes]


def arquivos_das_normas(pasta: str | Path) -> list[Path]:
    """Os arquivos das normas de Contagem na pasta decretos_contagem/: os decretos primeiro e depois as leis municipais (Decisão 107)."""
    pasta = Path(pasta)
    decretos = sorted(pasta.glob("decreto_*"))
    leis = sorted(pasta.glob("lei_*"))
    return [p for p in decretos + leis if p.is_file() and ARQUIVO_DA_NORMA.match(p.name)]


def arquivos_federais(raiz: str | Path) -> list[Path]:
    """Os arquivos da pasta leis_federais/, com a página da Lei 14.133 na Câmara. Pasta que não existe devolve lista vazia."""
    return arquivos_das_normas(Path(raiz) / PASTA_FEDERAL)


# A nota de quem alterou o trecho, como a Câmara escreve: "(Parágrafo com redação dada pela Lei nº 14.770, de 22/12/2023)".
_NOTA_DE_ALTERACAO = re.compile(r"\([^()]*\bpel[oa] (?:Lei|Medida Provisória|Emenda)\b[^()]*\)", re.I)
# As outras notas da página, que não são texto da lei: "(Vide Decreto nº 12.807, de 29/12/2025)", "(Regulamento)", "(Vigência)", a do
# parágrafo vetado e mantido pelo Congresso, e a do trecho vetado ("(VETADO na Lei nº 15.210...)" vale o mesmo que "(VETADO)").
_OUTRA_NOTA = re.compile(r"\((?:Vide|Regulamento|Vigência|Promulgação|(?:Parágrafo|Inciso|Alínea|Artigo) vetad)[^()]*\)", re.I)
_VETADO_NA_LEI = re.compile(r"\(VETADO\b[^()]*\)", re.I)


def conteudo_sem_forma(texto: str) -> str:
    """O texto sem as notas de alteração, a pontuação, os espaços e a caixa: o que sobra igual é diferença só de forma."""
    sem_nota = _OUTRA_NOTA.sub(" ", _NOTA_DE_ALTERACAO.sub(" ", _VETADO_NA_LEI.sub(" vetado ", texto))).lower().replace("º", "").replace("°", "").replace("ª", "")
    return re.sub(r"[\W_]+", "", sem_nota)


def _pela_camara(raiz: Path, lei: dict, registros: list[dict]) -> tuple[list[dict], list[dict]]:
    """Os registros da Lei 14.133 com a redação da Câmara nos artigos que uma lei mudou depois da conferência de 23/12/2026. Diferença só
    de forma (espaço, pontuação, caixa) não muda nada. Diferença de conteúdo sem nota nova de lei que alterou também não muda o texto
    guardado e vira exceção, que a varredura leva ao aviso. O artigo que uma lei mudou troca o texto da última versão guardada, e a gravação no banco guarda o texto anterior com as datas. O artigo novo entra depois do que
    vem antes dele na página. O artigo que sumiu da página fica como está e vira exceção."""
    agora, referencia = raiz / LEI_NA_CAMARA, raiz / LEI_NA_CAMARA_REFERENCIA
    if not (agora.exists() and referencia.exists()):
        return registros, []

    def artigos(caminho: Path) -> dict[str, dict]:
        cortados, _ = cortar(linhas_do_md(caminho.read_text(encoding="utf-8"))[0])
        return {r["artigo"]: r for r in _registros({**lei, "arquivo": LEI_NA_CAMARA}, cortados, None)}

    novos, velhos = artigos(agora), artigos(referencia)
    saida, excecoes, anterior = list(registros), [], None
    for artigo, novo in novos.items():
        velho = velhos[artigo]["texto"] if artigo in velhos else ""
        if conteudo_sem_forma(novo["texto"]) != conteudo_sem_forma(velho):
            if not {_sem_espaco(x) for x in _NOTA_DE_ALTERACAO.findall(novo["texto"])} - {
                    _sem_espaco(x) for x in _NOTA_DE_ALTERACAO.findall(velho)}:
                excecoes.append({"tipo": "artigo_mudou_sem_nota_de_lei", "linha": novo["texto"][:120], "anexada_ao_artigo": None,
                                 "motivo": f"o art. {artigo} mudou na página da Câmara sem nota nova de lei que o alterou, e o texto "
                                           "guardado ficou como estava"})
                anterior = artigo
                continue
            posicoes = [i for i, r in enumerate(saida) if r["artigo"] == artigo]
            if posicoes:
                saida[posicoes[-1]] = novo
            else:
                depois_de = [i for i, r in enumerate(saida) if r["artigo"] == anterior]
                saida.insert(depois_de[-1] + 1 if depois_de else len(saida), novo)
        anterior = artigo
    for artigo in velhos:
        if artigo not in novos:
            excecoes.append({"tipo": "artigo_sumiu_da_camara", "linha": None, "anexada_ao_artigo": None,
                             "motivo": f"o art. {artigo} não está mais na página da Câmara, e o texto guardado ficou como estava"})
    return saida, excecoes


def cortar_a_pasta(raiz: str | Path) -> tuple[list[dict], list[dict]]:
    """Corta a lei e todos os decretos da pasta do portfólio. Devolve os registros e as exceções."""
    raiz = Path(raiz)
    registros: list[dict] = []
    excecoes: list[dict] = []

    lei = dict(LEI)
    cortados, recusadas = cortar(linhas_da_lei(raiz / lei["arquivo"]))
    da_lei, sumidos = _pela_camara(raiz, lei, _registros(lei, cortados, None))
    registros += da_lei
    excecoes += _com_origem(recusadas + sumidos, lei)

    federais = [p for p in arquivos_federais(raiz) if p.name != Path(LEI_NA_CAMARA).name]
    for caminho in arquivos_das_normas(raiz / "decretos_contagem") + federais:
        arquivo, nome = str(caminho), caminho.name
        casou = ARQUIVO_DA_NORMA.match(nome)
        norma = {"norma": casou.group(1), "numero": int(casou.group(2)), "ano": int(casou.group(3)), "arquivo": f"{caminho.parent.name}/{nome}"}
        if caminho.parent.name == PASTA_FEDERAL:
            norma["esfera"] = "federal"
        elif norma["norma"] != "decreto":
            norma["esfera"] = "municipal"
        da_norma = None
        if arquivo.endswith(".pdf"):
            bruto = texto_do_pdf(Path(arquivo))
            if bruto is None:
                excecoes += _com_origem([{"tipo": "pdf_sem_extrator", "linha": None, "anexada_ao_artigo": None,
                                          "motivo": "o pdftotext não existe nesta máquina e a pdfminer.six devolve outro texto, então o PDF não foi cortado"}], norma)
                continue
            linhas = linhas_do_pdf(bruto)
        else:
            texto = Path(arquivo).read_text(encoding="utf-8")
            linhas, tinha_integra = linhas_do_md(texto)
            if not tinha_integra:
                excecoes += _com_origem([{"tipo": "sem_integra", "linha": None, "anexada_ao_artigo": None,
                                          "motivo": 'a página não tem a linha "Integra:", o corte usou o arquivo desde o 8º caractere'}], norma)
            inicio = texto.find("Observações:")
            observacao = texto[inicio:texto.find("Ementa:")]
            if re.search(r"^Revogad[oa] (?:em \S+ )?pel[oa]\b", observacao, re.M):   # "Revogado pelo Decreto", "Revogada em 30/12/2023 pela Lei"
                da_norma = "revogado"
        tolerante = not any(_ALTERA.search(x) for x in linhas)
        cortados, recusadas = cortar(linhas, tolerante=tolerante)
        if not cortados:
            recusadas.append({"tipo": "norma_sem_artigos", "linha": None, "anexada_ao_artigo": None,
                              "motivo": "nenhuma linha Art. 1 achada, a norma não gerou registro"})
        registros += _registros(norma, cortados, da_norma)
        excecoes += _com_origem(recusadas, norma)
    return registros, excecoes


def _sem_espaco(texto: str) -> str:
    return re.sub(r"\s+", "", texto.replace("\xa0", " "))


def conferir_contra_original(registros: list[dict], raiz: str | Path) -> list[dict]:
    """Os registros cujo texto, sem espaços, não é trecho contíguo do arquivo original lido de novo (pelo caminho de leitura próprio)."""
    raiz = Path(raiz)
    cache: dict[str, str] = {}

    def original(arquivo: str) -> str:
        if arquivo not in cache:
            caminho = raiz / arquivo
            if arquivo.endswith(".htm"):
                bruto = caminho.read_bytes().decode("cp1252")
                bruto = re.sub(r"<(style|head)[\s\S]*?</\1>", "", bruto)
                bruto = html.unescape(re.sub(r"<[^>]+>", " ", bruto))
            elif arquivo.endswith(".pdf"):
                bruto = texto_do_pdf(caminho) or ""
            else:
                bruto = caminho.read_text(encoding="utf-8")
            cache[arquivo] = _sem_espaco(bruto)
        return cache[arquivo]

    return [r for r in registros if _sem_espaco(r["texto"]) not in original(r["arquivo_origem"])]


def gravar(registros: list[dict], caminho: str | Path) -> None:
    parte = Path(str(caminho) + ".parte")
    with open(parte, "w", encoding="utf-8") as fo:
        for r in registros:
            fo.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(parte, caminho)


def principal(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("raiz", help="a pasta do portfólio, com modelos_contagem/ e decretos_contagem/")
    p.add_argument("--saida", required=True)
    p.add_argument("--excecoes", required=True)
    a = p.parse_args(argv)
    registros, excecoes = cortar_a_pasta(a.raiz)
    falhas = conferir_contra_original(registros, a.raiz)
    gravar(registros, a.saida)
    Path(a.excecoes).write_text(json.dumps(excecoes, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(registros)} artigos gravados em {a.saida}, {len(excecoes)} exceções em {a.excecoes}, "
          f"{len(falhas)} registros que não são trecho do original")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(principal())
