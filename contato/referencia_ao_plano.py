"""A regra de texto que acha, no edital ou no termo de referência de uma compra, a linha do plano anual que ela atende (item 9 do sistema 1, pacote 1, 18/12/2026).

Entrada: o texto de um documento da compra (edital, termo de referência, estudo técnico), ou os bytes do arquivo (PDF, DOCX ou ZIP).
O que acontece: os editais de Contagem escrevem a linha do plano em quatro frases, numa lista curta: "ID PCA no PNCP: 18715508000131-0-000001/2026",
"ID do item no PCA: 208", "Classe/Grupo: 2992734560 - CAFÉ, CHÁ E CHOCOLATE" (ou "Classe/Grupo: 160-2026", que é o grupo) e, às vezes,
"Identificador da Futura Contratação: 24-2025". A regra junta as frases que aparecem perto uma da outra (até 800 caracteres de
distância) numa citação, com o identificador do plano, o ano dele, os itens (um, uma faixa como "62 a 67" ou uma lista), o grupo, a classe
e as frases da citação. Citação repetida (o mesmo texto no edital e no termo de referência) vale uma vez.
Privacidade: do documento só sai a citação, nunca o resto do texto. A linha guardada é a das próprias frases da citação, sem o carimbo de
assinatura eletrônica que o PDF põe na margem ("Assinado por ...") e com no máximo 400 caracteres. Nome de servidor não é guardado.
Saída: lista de Referencia. Sem citação, a lista vem vazia. Esta peça não conhece cidade, não abre rede e não chama modelo.

O arquivo vira texto em Python puro: PDF pela pdfminer.six (a mesma biblioteca do leitor do plano, contato/plano_pdf.py), DOCX pelo XML
do Word e ZIP pelos PDF e DOCX de dentro. PDF com menos de 50 caracteres por página é imagem escaneada: o texto não existe e a situação do
arquivo é "escaneado" (OCR não entra, decisão 5 do desenho, que é do Ramon).
"""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from collections.abc import Callable
from dataclasses import dataclass

# As situações de um arquivo lido. As quatro primeiras são finais (o arquivo não é baixado de novo), e "falhou" tenta na rodada seguinte.
CITOU = "citou"
NAO_CITOU = "nao_citou"
ESCANEADO = "escaneado"
FORMATO_NAO_LIDO = "formato_nao_lido"
GRANDE_DEMAIS = "grande_demais"
FALHOU = "falhou"
SITUACOES_DO_ARQUIVO = (CITOU, NAO_CITOU, ESCANEADO, FORMATO_NAO_LIDO, GRANDE_DEMAIS, FALHOU)
SITUACOES_FINAIS = (CITOU, NAO_CITOU, ESCANEADO, FORMATO_NAO_LIDO, GRANDE_DEMAIS)

MAXIMO_DA_LINHA = 400
MAXIMO_DA_FAIXA = 300  # "itens 1 a 5000" é erro de digitação, não citação
CARACTERES_POR_PAGINA_DO_ESCANEADO = 50
MAXIMO_NO_ZIP = 20  # arquivos de dentro de um ZIP que a leitura abre
MAXIMO_DENTRO_DO_ZIP_BYTES = 20 * 1024 * 1024
MAXIMO_DO_ZIP_ABERTO_BYTES = 60 * 1024 * 1024

FRASE_DO_PLANO = re.compile(r"(?i:\bid\s+pca\b[^:0-9]{0,20}:?)\s*([0-9A-Z]{14}-\d-\d{6}/(\d{4}))")
FRASE_DO_ITEM = re.compile(r"(?i:\bid\s+do\s+item\s+(?:no|do)\s+pca\b|\bitens?\s+(?:no|do)\s+pca\b)\s*:?\s*")
FRASE_DA_CLASSE = re.compile(r"(?i:\bclasse\s*/\s*grupo\b)\s*:?\s*")
FRASE_DA_FUTURA = re.compile(r"(?i:\bidentificador\s+da\s+futura\s+contrata\w*)\s*:?\s*")
GRUPO = re.compile(r"(\d{1,6}-\d{4})\b")
CLASSE = re.compile(r"(\d{4,12})\b")
CARIMBO = re.compile(r"\s*Assinado\s+por\b.*$", re.IGNORECASE)
NUMEROS = re.compile(r"\d+")
# A lista de itens é feita de números, vírgula, hífen e as palavras "e", "a", "ao" e "ate". Ponto e vírgula e ponto acabam a lista,
# porque o edital numera a frase seguinte ("... 208; 4. Classe/Grupo: ...") e esse 4 não é item.
LISTA_DE_ITENS = re.compile(r"^(?:\s*(?:\d+|[,-]|\b(?:e|a|ao|ate)\b))*")
FAIXA = re.compile(r"(\d+)\s*(?:a|ao|ate|-)\s*(\d+)")
DISTANCIA_DE_CARACTERES = 800  # entre duas frases da mesma citação, com folga para o cabeçalho e o rodapé de uma quebra de página


@dataclass(frozen=True)
class Referencia:
    id_pca: str | None          # o identificador do plano no portal, como o edital escreve
    ano_do_plano: int | None    # o ano que está no fim do identificador (ou do grupo, quando o edital só cita o grupo)
    itens: tuple[int, ...]      # os números das linhas do plano que o edital cita (vazio quando só cita o grupo)
    grupo_codigo: str | None    # o código da futura contratação, como "24-2025"
    classe_codigo: str | None   # o código da classe do catálogo, como "2992734560"
    linha: str                  # as linhas do edital onde está a citação

    def como_dicionario(self) -> dict:
        return {"id_pca": self.id_pca, "ano_do_plano": self.ano_do_plano, "itens": list(self.itens),
                "grupo_codigo": self.grupo_codigo, "classe_codigo": self.classe_codigo, "linha": self.linha}


class ArquivoIlegivel(RuntimeError):
    """O arquivo é um PDF ou ZIP que a biblioteca não conseguiu abrir (corrompido ou protegido por senha)."""


@dataclass(frozen=True)
class TextoLido:
    situacao: str | None   # ESCANEADO ou FORMATO_NAO_LIDO quando não há texto a procurar, senão None
    texto: str


def _dobra(texto: str) -> str:
    """O texto sem acento e com o mesmo tamanho, para as posições da busca valerem no texto original."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in unicodedata.normalize("NFC", texto))


def itens_de(trecho: str) -> tuple[int, ...]:
    """Os números de item no começo de um trecho: "208", "62 a 67", "62-67", "1, 2 e 3". A lista acaba na primeira palavra ou sinal que não é dela."""
    trecho = _dobra(trecho).lower()
    inicio = LISTA_DE_ITENS.match(trecho)
    trecho = (inicio.group(0) if inicio else "").strip(" ,-")
    achados: list[int] = []
    resto = trecho
    for faixa in FAIXA.finditer(trecho):
        baixo, alto = int(faixa.group(1)), int(faixa.group(2))
        if baixo < alto <= baixo + MAXIMO_DA_FAIXA:
            achados.extend(range(baixo, alto + 1))
            resto = resto.replace(faixa.group(0), " ", 1)
    achados.extend(int(n) for n in NUMEROS.findall(resto))
    return tuple(sorted(set(achados)))


def _limpa(trecho: str) -> str:
    return re.sub(r"\s+", " ", CARIMBO.sub("", trecho)).strip()


@dataclass(frozen=True)
class _Frase:
    inicio: int
    fim: int
    tipo: str      # id_pca, itens, grupo ou classe
    valor: object


def _frases(texto: str) -> list[_Frase]:
    """As frases de citação do texto, cada uma com o começo e o fim dela no texto (só o trecho da frase, nunca a linha toda)."""
    dobrado = _dobra(texto)
    achadas: list[_Frase] = []
    for m in FRASE_DO_PLANO.finditer(dobrado):
        achadas.append(_Frase(m.start(), m.end(), "id_pca", m.group(1)))
    for m in FRASE_DO_ITEM.finditer(dobrado):
        depois = dobrado[m.end():m.end() + 80]
        lista = LISTA_DE_ITENS.match(depois.lower())
        itens = itens_de(depois)
        if itens:
            achadas.append(_Frase(m.start(), m.end() + (lista.end() if lista else 0), "itens", itens))
    for m in FRASE_DA_CLASSE.finditer(dobrado):
        depois = dobrado[m.end():m.end() + 40]
        if g := GRUPO.match(depois):
            achadas.append(_Frase(m.start(), m.end() + g.end(), "grupo", g.group(1)))
        elif c := CLASSE.match(depois):
            achadas.append(_Frase(m.start(), m.end() + c.end(), "classe", c.group(1)))
    for m in FRASE_DA_FUTURA.finditer(dobrado):
        if g := GRUPO.match(dobrado[m.end():m.end() + 40]):
            achadas.append(_Frase(m.start(), m.end() + g.end(), "grupo", g.group(1)))
    return sorted(achadas, key=lambda f: f.inicio)


def achar_referencias(texto: str) -> list[Referencia]:
    """As citações da linha do plano que o texto traz, na ordem em que aparecem e sem repetir."""
    texto = unicodedata.normalize("NFC", texto)
    citacoes: list[list[_Frase]] = []
    for frase in _frases(texto):
        atual = citacoes[-1] if citacoes else None
        if atual is not None and frase.inicio - atual[-1].fim <= DISTANCIA_DE_CARACTERES and not _abre_outra(atual, frase):
            atual.append(frase)
        else:
            citacoes.append([frase])
    vistas: set[tuple] = set()
    achadas: list[Referencia] = []
    for frases in citacoes:
        junto: dict = {}
        for frase in frases:
            junto.setdefault(frase.tipo, frase.valor)
        if not (junto.get("id_pca") or junto.get("itens") or junto.get("grupo")):
            continue  # "Classe/Grupo" sozinha no texto não diz qual linha do plano
        if junto.get("id_pca"):
            ano = int(junto["id_pca"].rsplit("/", 1)[1])
        else:
            ano = int(junto["grupo"].rsplit("-", 1)[1]) if junto.get("grupo") else None
        linha = " | ".join(_limpa(texto[f.inicio:f.fim]) for f in frases)[:MAXIMO_DA_LINHA]
        referencia = Referencia(junto.get("id_pca"), ano, junto.get("itens", ()), junto.get("grupo"), junto.get("classe"), linha)
        chave = (referencia.id_pca, referencia.itens, referencia.grupo_codigo, referencia.classe_codigo)
        if chave not in vistas:
            vistas.add(chave)
            achadas.append(referencia)
    return achadas


def _abre_outra(atual: list[_Frase], frase: _Frase) -> bool:
    """Um plano ou uma lista de itens que o grupo atual já tem abre uma citação nova (dois planos citados um depois do outro)."""
    return frase.tipo in ("id_pca", "itens") and any(f.tipo == frase.tipo for f in atual)


# ---------- do arquivo para o texto ----------

def texto_do_pdf(corpo: bytes) -> str:
    """O texto do PDF pela pdfminer.six, página por página separadas por \\f. Levanta ArquivoIlegivel quando a biblioteca recusa o arquivo."""
    try:
        from pdfminer.high_level import extract_text
        from pdfminer.layout import LAParams
    except ImportError:
        raise ArquivoIlegivel("a biblioteca pdfminer.six nao esta instalada") from None
    try:
        return extract_text(io.BytesIO(corpo), laparams=LAParams())
    except Exception as erro:  # noqa: BLE001 - qualquer recusa da biblioteca (senha, arquivo quebrado) vira falha do arquivo
        raise ArquivoIlegivel(f"a pdfminer recusou o PDF: {type(erro).__name__}") from None


def _e_escaneado(texto: str) -> bool:
    paginas = max(1, texto.count("\f"))
    return len(re.sub(r"\s", "", texto)) / paginas < CARACTERES_POR_PAGINA_DO_ESCANEADO


def _texto_do_docx(corpo: bytes) -> str:
    from contato.fontes.pncp_assinatura import texto_docx
    try:
        with zipfile.ZipFile(io.BytesIO(corpo)) as arquivo:
            return texto_docx(arquivo)
    except (zipfile.BadZipFile, KeyError, OSError):
        raise ArquivoIlegivel("o DOCX nao abriu") from None


def texto_do_arquivo(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_do_pdf) -> TextoLido:
    """O texto de um PDF, de um DOCX ou dos PDF e DOCX de dentro de um ZIP. Imagem escaneada e formato desconhecido vêm sem texto."""
    if corpo[:4] == b"%PDF":
        texto = pdf(corpo)
        return TextoLido(ESCANEADO if _e_escaneado(texto) else None, texto)
    if corpo[:2] != b"PK":
        return TextoLido(FORMATO_NAO_LIDO, "")
    try:
        arquivo = zipfile.ZipFile(io.BytesIO(corpo))
    except zipfile.BadZipFile:
        raise ArquivoIlegivel("o ZIP nao abriu") from None
    with arquivo:
        nomes = arquivo.namelist()
        if "word/document.xml" in nomes:
            return TextoLido(None, _texto_do_docx(corpo))
        infos = [i for i in arquivo.infolist() if i.filename.lower().endswith((".pdf", ".docx")) and not i.is_dir()]
        if not infos or sum(i.file_size for i in infos[:MAXIMO_NO_ZIP]) > MAXIMO_DO_ZIP_ABERTO_BYTES:
            return TextoLido(FORMATO_NAO_LIDO, "")
        partes: list[TextoLido] = []
        for info in sorted(infos, key=lambda i: i.filename)[:MAXIMO_NO_ZIP]:
            if info.file_size > MAXIMO_DENTRO_DO_ZIP_BYTES:
                continue
            partes.append(texto_do_arquivo(arquivo.read(info), pdf=pdf))
    com_texto = [p.texto for p in partes if p.situacao is None and p.texto.strip()]
    if com_texto:
        # O pdfminer termina cada PDF com \f. Os textos entram crus e o \f de página só entra onde falta, para não nascer uma página
        # vazia entre dois PDFs (35 páginas em vez de 34, 20/12/2026) nem sumir a página vazia de verdade que um PDF tenha no fim.
        junto = ""
        for texto in com_texto:
            junto += ("\f" if junto and not junto.endswith("\f") else "") + texto
        return TextoLido(None, junto)
    return TextoLido(ESCANEADO if any(p.situacao == ESCANEADO for p in partes) else FORMATO_NAO_LIDO, "")


def situacao_e_referencias(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_do_pdf) -> tuple[str, list[Referencia]]:
    """A situação do arquivo (citou, nao_citou, escaneado ou formato_nao_lido) e as citações dele. Levanta ArquivoIlegivel quando não abre."""
    lido = texto_do_arquivo(corpo, pdf=pdf)
    if lido.situacao is not None:
        return lido.situacao, []
    achadas = achar_referencias(lido.texto)
    return (CITOU if achadas else NAO_CITOU), achadas


def situacao_referencias_e_texto(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_do_pdf) -> tuple[str, list[Referencia], str]:
    """O mesmo de `situacao_e_referencias`, mais o texto do arquivo (vazio quando o arquivo não tem texto), para a busca da tela."""
    lido = texto_do_arquivo(corpo, pdf=pdf)
    if lido.situacao is not None:
        return lido.situacao, [], ""
    achadas = achar_referencias(lido.texto)
    return (CITOU if achadas else NAO_CITOU), achadas, lido.texto
