"""O texto do Word antigo (.doc de 97 a 2003) e do RTF, só com a biblioteca do Python (25/12/2026).

Para que serve: há órgão que publica o edital e o termo em .doc, e a entrega das compras de outros órgãos não os lia. A função dela na nuvem é um zip sem
programa instalado, e por isso não pode usar o catdoc, que o leitor de imagem da noite chama para os .doc de Contagem (contato/leitura_de_imagem.py).
Quem usa: contato/entrega_do_edital_de_fora.py, por contato/referencia_ao_plano.py.
Como se prova: tests/test_texto_do_doc.py. Nos 14 arquivos de verdade das medidas de 25/12/2026 (12 .doc e 2 RTF) saem de 91% a 100% das palavras que o textutil
do Mac tira, e as que faltam são as do cabeçalho e do rodapé, que ele inclui.

Entrada: os bytes do arquivo.
O que acontece no .doc: ele é um arquivo OLE2, uma pasta com fluxos dentro. O fluxo WordDocument tem o texto em pedaços, e a tabela dos pedaços (Clx, no fluxo
0Table ou 1Table) diz a ordem deles, onde cada um começa e se cada letra ocupa 1 byte (cp1252) ou 2 (UTF-16). Só sai o corpo do documento, sem o cabeçalho,
o rodapé e as notas, que vêm depois dele. O formato é o do documento [MS-DOC] da Microsoft.
O que acontece no RTF: os comandos viram quebra de linha, de página ou letra, e as listas de fontes, cores, figuras e cabeçalhos ficam de fora.
Saída: o texto, com \\n no fim de cada parágrafo e de cada célula de tabela e \\f na quebra de página. Levanta NaoEDoc quando o arquivo não é um dos dois, está
quebrado, tem senha ou é de um Word anterior ao 97.
"""
from __future__ import annotations

import re
import struct

OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
RTF = b"{\\rtf"
FIM, LIVRE = 0xFFFFFFFE, 0xFFFFFFFF
NFIB_DO_97 = 0x00C1
COM_SENHA, NA_TABELA_1 = 0x0100, 0x0200
MAXIMO_DE_LETRAS = 6_000_000


class NaoEDoc(ValueError):
    """O arquivo não é um .doc ou um RTF que se consiga ler."""


def texto(corpo: bytes) -> str:
    if corpo[:5] == RTF:
        return _do_rtf(corpo)
    if corpo[:8] != OLE2:
        raise NaoEDoc("nao e um .doc nem um RTF")
    try:
        return _limpo(_do_word(_Ole(corpo)))
    except (struct.error, IndexError, KeyError, OverflowError) as erro:
        raise NaoEDoc(f"o .doc esta quebrado ({type(erro).__name__})") from None


class _Ole:
    """Os fluxos de um arquivo OLE2, pelo nome."""

    def __init__(self, corpo: bytes) -> None:
        self.corpo = corpo
        self.setor, self.setorzinho = 1 << struct.unpack_from("<H", corpo, 0x1E)[0], 1 << struct.unpack_from("<H", corpo, 0x20)[0]
        if self.setor not in (512, 4096) or self.setorzinho != 64:
            raise NaoEDoc("o arquivo OLE2 tem setores de outro tamanho")
        self.quantos = len(corpo) // self.setor + 1
        comeco_da_pasta, _, self.corte, da_mini, _, da_lista, _ = struct.unpack_from("<7I", corpo, 0x30)
        onde = [s for s in struct.unpack_from("<109I", corpo, 0x4C) if s < FIM - 3]
        while da_lista < FIM - 3 and len(onde) <= self.quantos:
            mais = struct.unpack(f"<{self.setor // 4}I", self._um(da_lista))
            onde += [s for s in mais[:-1] if s < FIM - 3]
            da_lista = mais[-1]
        self.fat = [n for s in onde for n in struct.unpack(f"<{self.setor // 4}I", self._um(s))]
        pasta = self._cadeia(comeco_da_pasta)
        self.fluxos: dict[str, tuple[int, int]] = {}
        raiz = (FIM, 0)
        for i in range(0, len(pasta) - 127, 128):
            letras, tipo = struct.unpack_from("<HB", pasta, i + 64)
            comeco, tamanho = struct.unpack_from("<II", pasta, i + 116)
            if tipo == 5:
                raiz = comeco, tamanho
            elif tipo == 2:
                self.fluxos.setdefault(pasta[i:i + max(0, min(letras, 64) - 2)].decode("utf-16-le", "replace"), (comeco, tamanho))
        self.mini = self._cadeia(raiz[0])
        mini_fat = self._cadeia(da_mini)
        self.mini_fat = struct.unpack(f"<{len(mini_fat) // 4}I", mini_fat)

    def _um(self, setor: int) -> bytes:
        return self.corpo[(setor + 1) * self.setor:(setor + 2) * self.setor].ljust(self.setor, b"\0")

    def _cadeia(self, setor: int) -> bytes:
        partes: list[bytes] = []
        while setor < FIM - 3 and len(partes) <= self.quantos:      # a cadeia que dá a volta em si mesma para no tamanho do arquivo
            partes.append(self._um(setor))
            setor = self.fat[setor]
        return b"".join(partes)

    def fluxo(self, nome: str) -> bytes:
        setor, tamanho = self.fluxos[nome]
        if tamanho >= self.corte:
            return self._cadeia(setor)[:tamanho]
        partes: list[bytes] = []
        while setor < FIM - 3 and len(partes) * self.setorzinho < tamanho:
            partes.append(self.mini[setor * self.setorzinho:(setor + 1) * self.setorzinho])
            setor = self.mini_fat[setor]
        return b"".join(partes)[:tamanho]


def _do_word(ole: _Ole) -> str:
    if "WordDocument" not in ole.fluxos:
        raise NaoEDoc("o arquivo OLE2 nao e um documento do Word")
    word = ole.fluxo("WordDocument")
    versao, marcas = struct.unpack_from("<H", word, 2)[0], struct.unpack_from("<H", word, 0x0A)[0]
    if marcas & COM_SENHA:
        raise NaoEDoc("o .doc tem senha")
    if versao < NFIB_DO_97:
        raise NaoEDoc("o .doc e de um Word anterior ao 97")
    do_corpo, (onde, tamanho) = struct.unpack_from("<I", word, 0x4C)[0], struct.unpack_from("<II", word, 0x01A2)
    clx = ole.fluxo("1Table" if marcas & NA_TABELA_1 else "0Table")[onde:onde + tamanho]
    i = 0
    while clx[i] == 1:                                              # as marcas de formatação que vêm antes da tabela dos pedaços
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if clx[i] != 2:
        raise NaoEDoc("o .doc nao tem a tabela dos pedacos")
    tabela = clx[i + 5:i + 5 + struct.unpack_from("<I", clx, i + 1)[0]]
    quantos = (len(tabela) - 4) // 12
    limites = struct.unpack_from(f"<{quantos + 1}I", tabela, 0)
    partes, falta = [], min(do_corpo, MAXIMO_DE_LETRAS)
    for n in range(quantos):
        letras = min(limites[n + 1] - limites[n], falta)
        if letras <= 0:
            break
        marcado = struct.unpack_from("<I", tabela, 4 * (quantos + 1) + 8 * n + 2)[0]
        inicio = marcado & 0x3FFFFFFF
        if marcado & 0x40000000:
            partes.append(word[inicio // 2:inicio // 2 + letras].decode("cp1252", "replace"))
        else:
            partes.append(word[inicio:inicio + 2 * letras].decode("utf-16-le", "replace"))
        falta -= letras
    return "".join(partes)


def _limpo(bruto: str) -> str:
    """As letras de controle do Word viram quebras, e do campo (número de página, sumário, endereço) fica só o que aparece na página."""
    saida: list[str] = []
    campos: list[bool] = []                                         # um por campo aberto: ainda na instrução dele, que não aparece?
    for pedaco in re.split("([\x13\x14\x15])", bruto):
        if pedaco == "\x13":
            campos.append(True)
        elif pedaco in ("\x14", "\x15"):
            if campos:
                campos.pop()
            if pedaco == "\x14":
                campos.append(False)
        elif not any(campos):
            saida.append(pedaco)
    junto = "".join(saida).translate({0x07: "\n", 0x0B: "\n", 0x0D: "\n", 0x0E: "\n", 0x1E: "-", 0x1F: None, 0xA0: " "})
    return re.sub("[\x00-\x08\x10-\x1f]", "", junto)


_DO_RTF = re.compile(rb"\\([a-zA-Z]{1,32})(-?\d{1,10})?[ ]?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
_FORA_DO_TEXTO = frozenset((b"fonttbl", b"colortbl", b"stylesheet", b"info", b"pict", b"object", b"header", b"headerl", b"headerr", b"headerf", b"footer", b"footerl", b"footerr",
                            b"footerf", b"footnote", b"themedata", b"colorschememapping", b"datastore", b"latentstyles", b"listtable", b"listoverridetable", b"rsidtbl",
                            b"generator", b"xmlnstbl", b"fldinst", b"filetbl", b"revtbl", b"pgptbl", b"bkmkstart", b"bkmkend"))
_QUEBRAS = {b"par": "\n", b"line": "\n", b"sect": "\n", b"row": "\n", b"cell": "\n", b"nestcell": "\n", b"page": "\f", b"tab": "\t", b"emdash": "-", b"endash": "-", b"bullet": "•",
            b"lquote": "'", b"rquote": "'", b"ldblquote": '"', b"rdblquote": '"'}


def _do_rtf(corpo: bytes) -> str:
    saida: list[str] = []
    grupos: list[tuple[bool, int]] = []
    fora, pula, faltam = False, 1, 0                                # o grupo não é texto, quantas letras seguem cada \u, e quantas dessas ainda faltam pular
    for achado in _DO_RTF.finditer(corpo):
        palavra, numero, letra, simbolo, chave, solto = achado.groups()
        if chave == b"{":
            grupos.append((fora, pula))
        elif chave == b"}":
            fora, pula = grupos.pop() if grupos else (False, 1)
        elif simbolo == b"*" or palavra in _FORA_DO_TEXTO:
            fora = True
        elif palavra == b"uc":
            pula = int(numero or 1)
        elif palavra == b"bin":
            raise NaoEDoc("o RTF traz um pedaco binario")
        elif fora:
            continue
        elif palavra == b"u":
            codigo = int(numero or 0) % 65536
            saida.append(chr(codigo) if not 0xD800 <= codigo < 0xE000 else "")
            faltam = pula
        elif palavra in _QUEBRAS:
            saida.append(_QUEBRAS[palavra])
        elif letra or simbolo or solto:
            escrito = bytes([int(letra, 16)]).decode("cp1252", "replace") if letra else {b"~": " ", b"_": "-", b"-": ""}.get(simbolo, simbolo.decode("cp1252", "replace")) \
                if simbolo else solto.decode("cp1252", "replace")
            pulados = min(faltam, len(escrito))
            faltam -= pulados
            saida.append(escrito[pulados:])
        if len(saida) > MAXIMO_DE_LETRAS:
            break
    return "".join(saida)
