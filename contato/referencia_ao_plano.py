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
do Word e ZIP pelos PDF e DOCX de dentro. O OCR não entra aqui (decisão 5 do desenho, que é do Ramon).
A página escaneada (23/12/2026): a decisão é página a página, e não pela média do arquivo. Página com menos de 50 caracteres sem espaço é
página sem texto. O PDF em que nenhuma página tem texto é "escaneado", como antes. No PDF misto (páginas de texto e páginas escaneadas) o
texto das páginas que o têm vale, e as páginas sem texto que mostram conteúdo saem em TextoLido.paginas_sem_texto, para a leitura de
imagem ler só elas. Mostra conteúdo a página com imagem em pelo menos 10% da área que não seja folha em branco escaneada, ou com letras
desenhadas em curvas. No ZIP vale o mesmo: o PDF escaneado ao lado de um PDF de texto entra com as páginas vazias, no lugar delas.
O ZIP com mais documentos do que a leitura abre (24/12/2026): TextoLido.documentos_de_fora conta os que ficaram sem ler (os que passam de
MAXIMO_NO_ZIP, os grandes demais, os de Word antigo, os RAR de dentro e o que um ZIP de dentro tem de escaneado ou não abre), para quem grava marcar o texto
como cortado. Antes eles sumiam sem aviso.
"""
from __future__ import annotations

import contextlib
import io
import re
import unicodedata
import zipfile
import zlib
from collections.abc import Callable, Iterator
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
CARACTERES_DA_PAGINA_COM_TEXTO = 50   # sem espaço: abaixo disso a página é sem texto
# O que separa a página escaneada da folha em branco, medido em 23/12/2026 nas 353 arquivos de Contagem guardadas no Mac. Área da imagem: o
# brasão do timbre cobre 1% da página, e a menor imagem com tabela cobre 21%. Peso da imagem, em bytes do arquivo por ponto: as folhas em
# branco escaneadas têm até 0,0011, e as páginas com texto têm 0,016 ou mais. O escâner que separa a página em fundo e máscara de letras
# (o Mask do PDF) guarda o texto na máscara: até 0,00005 na folha em branco (com o fundo em até 0,0052) e 0,0005 ou mais com texto.
AREA_MINIMA_DA_IMAGEM = 0.10
BYTES_POR_PONTO_DA_IMAGEM = 0.0025
BYTES_POR_PONTO_DO_FUNDO = 0.01
BYTES_POR_PONTO_DA_MASCARA = 0.0001
CURVAS_DE_LETRA = 100   # a página de texto convertido em curvas tem 1.474 e 2.447 curvas, e as outras páginas sem texto têm até 8
MAXIMO_NO_ZIP = 20  # arquivos de dentro de um ZIP que a leitura abre
DO_DOCX = "word/document.xml"   # o que faz de um ZIP um DOCX
DO_WORD_ANTIGO = (b"\xd0\xcf\x11\xe0", b"{\\rtf")   # o começo do .doc de 97 a 2003 e o do RTF
DOCUMENTOS_DE_DENTRO = (".pdf", ".docx", ".doc", ".odt", ".rtf", ".zip", ".rar", ".7z")   # o que tem texto a ler: planilha, desenho e foto não contam
MAXIMO_DENTRO_DO_ZIP_BYTES = 20 * 1024 * 1024
MAXIMO_DO_ZIP_ABERTO_BYTES = 60 * 1024 * 1024
NIVEIS_DE_ZIP = 3   # o ZIP publicado, o ZIP de dentro dele e mais um. O que está abaixo disso não é aberto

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
class PaginaSemTexto:
    pagina: int                  # a página no texto juntado, a partir de 1
    de_dentro: str | None = None   # o nome do PDF de dentro do ZIP, ou None quando o arquivo é o próprio PDF
    pagina_de_dentro: int = 0    # a página nesse PDF, a partir de 1 (0 quando o arquivo é o próprio PDF)


@dataclass(frozen=True)
class TextoLido:
    situacao: str | None   # ESCANEADO ou FORMATO_NAO_LIDO quando não há texto a procurar, senão None
    texto: str
    paginas_sem_texto: tuple[PaginaSemTexto, ...] = ()   # as do arquivo misto, que a leitura de imagem precisa ler
    documentos_de_fora: int = 0   # os de dentro do ZIP que a leitura não abriu


def aviso_dos_de_fora(documentos: int) -> str | None:
    """O motivo que fica no arquivo cujo ZIP ou RAR tem documento que a leitura não abriu."""
    return f"{documentos} documento(s) de dentro do arquivo compactado ficaram sem ler" if documentos else None


def documentos_sem_ler(nomes: list[str], lidos: list[str]) -> int:
    """Quantos documentos com texto de dentro do ZIP ou do RAR a leitura não abriu. Não contam a planilha, a trava do Word ("~$nome.docx"), a pasta do
    macOS nem o Word que está ao lado do PDF de mesmo nome já lido, porque é o mesmo documento."""
    ja_lidos = {n.lower() for n in lidos}
    sem_extensao = {n.rsplit(".", 1)[0] for n in ja_lidos}
    return sum(1 for n in (nome.lower() for nome in nomes)
               if n.endswith(DOCUMENTOS_DE_DENTRO) and n not in ja_lidos and not n.rsplit("/", 1)[-1].startswith(("~$", ".")) and not n.startswith("__macosx/")
               and not (n.endswith((".doc", ".docx", ".odt", ".rtf")) and n.rsplit(".", 1)[0] in sem_extensao))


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


def paginas_do_texto(texto: str) -> list[str]:
    """As páginas do texto da pdfminer, que termina cada uma com \\f."""
    return (texto[:-1] if texto.endswith("\f") else texto).split("\f")


def pagina_tem_texto(pagina: str) -> bool:
    return len(re.sub(r"\s", "", pagina)) >= CARACTERES_DA_PAGINA_COM_TEXTO


def _imagens_e_curvas(caixa, imagens: list) -> int:
    """Junta em `imagens` as da página, inclusive as de dentro de figura, e conta as curvas (linha reta e retângulo não contam)."""
    from pdfminer.layout import LTCurve, LTFigure, LTImage
    curvas = 0
    for x in caixa:
        if isinstance(x, LTImage):
            imagens.append(x)
        elif isinstance(x, LTFigure):
            curvas += _imagens_e_curvas(x, imagens)
        elif type(x) is LTCurve:
            curvas += 1
    return curvas


def _bytes_por_ponto(fluxo, largura: int, altura: int) -> float:
    return len(fluxo.get_rawdata() or b"") / max(1, largura * altura)


def _mostra_conteudo(pagina) -> bool:
    """A página sem texto tem o que ler por imagem? Folha em branco escaneada e página só com o brasão não têm."""
    from pdfminer.pdftypes import PDFStream, resolve1
    imagens: list = []
    if _imagens_e_curvas(pagina, imagens) >= CURVAS_DE_LETRA:
        return True
    area_da_pagina = max(1.0, pagina.width * pagina.height)
    if sum(i.width * i.height for i in imagens) < AREA_MINIMA_DA_IMAGEM * area_da_pagina:
        return False
    mascaras = [m for i in imagens if isinstance(m := resolve1(i.stream.get("Mask")), PDFStream)]
    for m in mascaras:
        if _bytes_por_ponto(m, int(resolve1(m.get("Width")) or 0), int(resolve1(m.get("Height")) or 0)) >= BYTES_POR_PONTO_DA_MASCARA:
            return True
    corte = BYTES_POR_PONTO_DO_FUNDO if mascaras else BYTES_POR_PONTO_DA_IMAGEM
    grandes = [i for i in imagens if i.width * i.height >= AREA_MINIMA_DA_IMAGEM * area_da_pagina] or imagens
    return any(_bytes_por_ponto(i.stream, *(int(resolve1(n) or 0) for n in i.srcsize)) >= corte for i in grandes)


def paginas_escaneadas(corpo: bytes, paginas: list[int]) -> list[int]:
    """Das páginas sem texto de um PDF (números a partir de 1), as que mostram conteúdo. A que não dá para conferir conta como escaneada,
    porque ler uma página à toa custa segundos, e deixar de ler perde o texto sem aviso."""
    try:
        from pdfminer.high_level import extract_pages      # o pacote da função de outros órgãos não leva a pdfminer (scripts/aws/requisitos_edital.txt)
        layout = extract_pages(io.BytesIO(corpo), page_numbers=[p - 1 for p in paginas], laparams=None)
        return [p for p, pagina in zip(paginas, layout, strict=True) if _mostra_conteudo(pagina)]
    except Exception:  # noqa: BLE001 - a pdfminer não veio no pacote, ou leu o texto e recusou a conferência da imagem
        return list(paginas)


def _texto_do_docx(corpo: bytes) -> str:
    from contato.fontes.pncp_assinatura import texto_docx
    try:
        with zipfile.ZipFile(io.BytesIO(corpo)) as arquivo:
            return texto_docx(arquivo)
    except (zipfile.BadZipFile, KeyError, OSError):
        raise ArquivoIlegivel("o DOCX nao abriu") from None


@dataclass
class LimiteDoZip:
    """O que ainda se pode abrir de um arquivo publicado. É uma conta só para todos os ZIPs, um dentro do outro (25/12/2026)."""
    arquivos: int = MAXIMO_NO_ZIP
    bytes: int = MAXIMO_DO_ZIP_ABERTO_BYTES
    nivel: int = 1

    def abre_outro(self) -> bool:
        return self.nivel < NIVEIS_DE_ZIP

    def cabe(self, tamanho: int) -> bool:
        """Gasta um lugar da conta com um arquivo de dentro, e diz se ele pode ser aberto."""
        self.arquivos -= 1
        if self.arquivos < 0 or tamanho > min(MAXIMO_DENTRO_DO_ZIP_BYTES, self.bytes):
            return False
        self.bytes -= tamanho
        return True

    @contextlib.contextmanager
    def um_nivel_abaixo(self) -> Iterator[None]:
        self.nivel += 1
        try:
            yield
        finally:
            self.nivel -= 1


def texto_do_arquivo(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_do_pdf, doc: Callable[[bytes], str] | None = None) -> TextoLido:
    """O texto de um PDF, de um DOCX ou dos PDF e DOCX de dentro de um ZIP, também quando estão num ZIP dentro dele (24/12/2026), até NIVEIS_DE_ZIP e com
    os mesmos limites de quantidade e de tamanho somados. Imagem escaneada e formato desconhecido vêm sem texto. O arquivo misto vem com o texto que tem e
    com a lista das páginas que a leitura de imagem precisa ler. Ela não alcança o ZIP de dentro: a página sem texto dele fica vazia no lugar dela, não entra
    na lista, e o documento conta como um que ficou sem ler. Com `doc`, quem lê o Word antigo e o RTF, eles também são lidos, e sem ele são formato não lido."""
    if corpo[:4] == b"%PDF":
        texto = pdf(corpo)
        paginas = paginas_do_texto(texto)
        vazias = [n for n, p in enumerate(paginas, 1) if not pagina_tem_texto(p)]
        if len(vazias) == len(paginas):
            return TextoLido(ESCANEADO, texto)
        return TextoLido(None, texto, tuple(PaginaSemTexto(n) for n in paginas_escaneadas(corpo, vazias)) if vazias else ())
    if doc is not None and corpo.startswith(DO_WORD_ANTIGO):
        try:
            return TextoLido(None, doc(corpo))
        except ValueError as erro:
            raise ArquivoIlegivel(str(erro)) from None
    if corpo[:2] != b"PK":
        return TextoLido(FORMATO_NAO_LIDO, "")
    try:
        arquivo = zipfile.ZipFile(io.BytesIO(corpo))
    except zipfile.BadZipFile:
        raise ArquivoIlegivel("o ZIP nao abriu") from None
    with arquivo:
        if DO_DOCX in arquivo.namelist():
            return TextoLido(None, _texto_do_docx(corpo))
        soltos = sorted((i.filename, i.file_size) for i in arquivo.infolist() if i.filename.lower().endswith((".pdf", ".docx")) and not i.is_dir())
        if sum(tamanho for _, tamanho in soltos[:MAXIMO_NO_ZIP]) > MAXIMO_DO_ZIP_ABERTO_BYTES:
            return TextoLido(FORMATO_NAO_LIDO, "")
        partes, de_fora = _os_de_dentro(arquivo, pdf, doc, LimiteDoZip())
    if any(p.situacao is None and p.texto.strip() for _, p in partes):
        # O pdfminer termina cada PDF com \f. Os textos entram crus e o \f de página só entra onde falta, para não nascer uma página
        # vazia entre dois PDFs (35 páginas em vez de 34, 20/12/2026) nem sumir a página vazia de verdade que um PDF tenha no fim.
        # O PDF escaneado de dentro entra com as páginas vazias dele, para a leitura de imagem pôr o texto no lugar.
        junto = ""
        sem_texto: list[PaginaSemTexto] = []
        for caminho, p in sorted(partes, key=lambda parte: parte[0]):
            if p.situacao == ESCANEADO:
                dele = range(1, len(paginas_do_texto(p.texto)) + 1) if p.texto else range(0)
            elif p.situacao is None and p.texto.strip():
                dele = [s.pagina for s in p.paginas_sem_texto]
            else:
                continue
            junto += ("\f" if junto and not junto.endswith("\f") else "") + p.texto
            antes = junto.count("\f") - p.texto.count("\f")
            sem_texto.extend(PaginaSemTexto(antes + n, caminho[0], n) for n in dele if len(caminho) == 1)
        return TextoLido(None, junto, tuple(sem_texto), de_fora)
    return TextoLido(ESCANEADO if any(p.situacao == ESCANEADO for _, p in partes) else FORMATO_NAO_LIDO, "")


def _os_de_dentro(arquivo: zipfile.ZipFile, pdf: Callable[[bytes], str], doc: Callable[[bytes], str] | None, limite: LimiteDoZip,
                  antes: tuple[str, ...] = ()) -> tuple[list[tuple[tuple[str, ...], TextoLido]], int]:
    """Os PDF e DOCX (e, com `doc`, o Word antigo e o RTF) do ZIP e dos ZIPs de dentro dele, cada um com o caminho de nomes até ele, e quantos documentos ficaram
    sem ler. Os ZIPs de dentro são os últimos a gastar o limite, e assim nada do que está solto deixa de ser lido por causa deles. O de dentro que não abre
    conta como não lido, sem derrubar o que está ao lado, e o Word antigo com um PDF ou DOCX de mesmo nome ao lado fica de fora, porque é o mesmo documento."""
    infos = sorted((i for i in arquivo.infolist() if not i.is_dir()), key=lambda i: (i.filename.lower().endswith(".zip"), i.filename))
    novos = {i.filename.lower().rsplit(".", 1)[0] for i in infos if i.filename.lower().endswith((".pdf", ".docx"))}
    antigos = {i.filename for i in infos if doc is not None and i.filename.lower().endswith((".doc", ".rtf")) and i.filename.lower().rsplit(".", 1)[0] not in novos}
    partes: list[tuple[tuple[str, ...], TextoLido]] = []
    lidos, sem_ler = [], 0
    for info in infos:
        e_zip, e_antigo = info.filename.lower().endswith(".zip"), info.filename in antigos
        if not (info.filename.lower().endswith((".pdf", ".docx")) or e_antigo or e_zip and limite.abre_outro()) or not limite.cabe(info.file_size):
            continue
        corpo, caminho, faltou = arquivo.read(info), (*antes, info.filename), 0
        try:
            if corpo[:2] != b"PK":
                lido = None if e_zip else texto_do_arquivo(corpo, pdf=pdf, doc=doc)
                dele = [] if lido is None or antes and lido.situacao == ESCANEADO else [(caminho, lido)]
                faltou = int(bool(antes and dele and dele[0][1].paginas_sem_texto))
            else:
                with zipfile.ZipFile(io.BytesIO(corpo)) as outro:
                    if DO_DOCX in outro.namelist():
                        dele = [(caminho, TextoLido(None, _texto_do_docx(corpo)))]
                    elif limite.abre_outro():
                        with limite.um_nivel_abaixo():
                            dele, faltou = _os_de_dentro(outro, pdf, doc, limite, caminho)
                    else:
                        dele = []
        except (zipfile.BadZipFile, zlib.error, RuntimeError) as erro:      # o ZIP com senha levanta RuntimeError, e ArquivoIlegivel é um deles
            if e_zip or e_antigo:
                continue
            raise ArquivoIlegivel(str(erro)) from None
        if dele:
            partes += dele
            sem_ler += faltou
            lidos.append(info.filename)
    return partes, sem_ler + documentos_sem_ler([i.filename for i in infos], lidos)


def situacao_e_referencias(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_do_pdf) -> tuple[str, list[Referencia]]:
    """A situação do arquivo (citou, nao_citou, escaneado ou formato_nao_lido) e as citações dele. Levanta ArquivoIlegivel quando não abre."""
    lido = texto_do_arquivo(corpo, pdf=pdf)
    if lido.situacao is not None:
        return lido.situacao, []
    achadas = achar_referencias(lido.texto)
    return (CITOU if achadas else NAO_CITOU), achadas


def situacao_referencias_e_texto(corpo: bytes, *, pdf: Callable[[bytes], str] = texto_do_pdf) -> tuple[str, list[Referencia], TextoLido]:
    """O mesmo de `situacao_e_referencias`, mais o texto do arquivo (vazio quando o arquivo não tem texto), para a busca da tela, com as
    páginas que só a leitura de imagem lê."""
    lido = texto_do_arquivo(corpo, pdf=pdf)
    if lido.situacao is not None:
        return lido.situacao, [], TextoLido(lido.situacao, "")
    achadas = achar_referencias(lido.texto)
    return (CITOU if achadas else NAO_CITOU), achadas, lido
