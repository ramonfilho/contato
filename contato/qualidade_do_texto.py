"""A medida do texto de um documento da compra e a guarda que nunca troca um texto por outro pior (19/12/2026).

Entrada: o texto que algum método tirou de um arquivo (pdfminer na função dos leitores, pdftotext ou OCR na leitura de imagem,
pdftotext e tesseract no Mac) e, na guarda, o texto que o banco já tem.
O que acontece:
1- A medida e o comparador do PR 194 (scripts/texto_do_portal.py) moram aqui desde este PR, sem mudar uma linha do corpo, e o
   script do Mac passa a importá-los deste módulo. Assim o Mac e a nuvem rodam o mesmo código e dão a mesma nota ao mesmo texto.
   legibilidade: a parte das palavras que são palavras comuns do português, de 0 a 1 (0,25 a 0,35 no edital bom, 0,10 a 0,15 na
   tabela de preços). lixo: a parte dos caracteres que não é letra, número nem pontuação comum, de 0 a 1 (0,5 a 0,6 no pdftotext
   de fonte Type 3). pagina_ruim, medida (legibilidade, lixo, páginas, páginas ruins e se o texto é ilegível) e deve_enviar (o
   comparador: não troca texto bom por pior e sempre troca um antigo ilegível por um legível).
2- O que só a nuvem precisa, porque só a nuvem lê com a pdfminer:
   fonte_quebrada(texto): a pdfminer escreve a letra sem mapa como "(cid:12)", que tem lixo zero (parêntese, letra, número e
   dois-pontos são caracteres comuns), e por isso a medida do Mac não chama esse texto de ilegível. O pdftotext da fonte Type 3
   escreve caractere de controle. Medido em 19/12/2026 nos 352 PDFs de 2026 de Contagem: os 7 de fonte quebrada têm de 30% a 42%
   dos caracteres em controle no pdftotext e de 83% a 97% das palavras em "(cid:N)" na pdfminer, e todos os outros têm zero. O
   corte é 1% e 2%, longe dos dois lados.
   O piso de legibilidade: o texto só de letras que não formam palavra do português ("ejed sopiqsoas sogãeojadso") tem lixo zero
   e legibilidade perto de zero, e a medida do Mac não o chama de ilegível. Abaixo de 0,05 de legibilidade, num texto de 150
   caracteres ou mais, o texto não é bom. O menor texto bom de Contagem tem 0,12 (a tabela de lances da compra 91/2026).
   O piso não pega a página de cabeça para baixo de verdade: as cinco da compra 184/2026 medem de 0,071 a 0,092 sem o giro, porque
   o tesseract acha "a", "e" e "o" soltos no meio do lixo. Quem conserta essa página é o giro do OCR (ocr_da_pagina, na leitura de
   imagem e no script do Mac), que lê de novo toda página abaixo de 0,25.
3- nota(texto): a medida do Mac, a fonte quebrada e se o texto é bom. Bom é ter letra, não ser ilegível pela medida do Mac, não ter
   fonte quebrada e não ficar abaixo do piso. Nos 376 textos que o Mac mediu em 19/12/2026 a nota e a medida do Mac concordam em
   todos (tests/test_qualidade_do_texto.py).
4- deve_trocar(antigo, novo): a guarda do banco. O texto novo só entra se for bom e, quando já existe texto bom, só se o comparador
   do Mac (deve_enviar) deixar. Texto antigo que não é bom sai pelo texto novo bom, de qualquer tamanho. Texto igual não é regravado.
Saída: números e decisões, sem rede nem banco. Só biblioteca padrão, para o script do Mac poder importar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

PALAVRAS_COMUNS = frozenset(["de", "da", "do", "e", "a", "o", "que", "para", "em", "os", "as", "dos", "das", "com", "por", "uma", "um", "na", "no", "ao", "à", "ser", "se"])
LIXO_MAXIMO = 0.3               # acima disso a página ou o texto é lixo (o texto de fonte Type 3 dá 0,5 a 0,6)
GIROS = (180, 90, 270)          # as rotações tentadas depois de 0 grau
LEGIBILIDADE_MINIMA = 0.15      # abaixo disso o texto novo não entra no lugar de um texto que existe
QUEDA_ACEITA = 0.05             # o novo pode ser um pouco menos legível se for bem maior (leu páginas que faltavam)
ENCOLHIMENTO_ACEITO = 0.9       # o novo precisa ter pelo menos 90% dos caracteres do antigo


def legibilidade(texto: str) -> float:
    palavras = re.findall(r"[a-zà-ú]+", texto.lower())
    return sum(p in PALAVRAS_COMUNS for p in palavras) / (len(palavras) + 5)


def lixo(texto: str) -> float:
    """Parte dos caracteres (sem espaço nem quebra) que não é letra, número nem pontuação comum."""
    c = re.sub(r"\s", "", texto)
    if not c:
        return 1.0
    return 1 - sum(ch.isalnum() or ch in ".,;:-/()%º°ªçãõáéíóúâêôà" for ch in c) / len(c)


def pagina_ruim(pagina: str) -> bool:
    p = pagina.strip()
    return "(cid:" in p or (len(p) >= 150 and (legibilidade(p) < 0.12 or lixo(p) > LIXO_MAXIMO))


def medida(texto: str) -> dict:
    paginas = texto.split("\f")
    ruins = sum(pagina_ruim(p) for p in paginas)
    ilegivel = lixo(texto) > LIXO_MAXIMO or (ruins >= 0.5 * len(paginas) and lixo(texto) > 0.05)
    return {"legibilidade": round(legibilidade(texto), 3), "lixo": round(lixo(texto), 3), "paginas": len(paginas),
            "paginas_ruins": ruins, "ilegivel": ilegivel}


def deve_enviar(antigo: str | None, novo: str) -> tuple[bool, str]:
    """Compara antes de gravar, porque gravar_texto sobrescreve. Sem texto antigo, entra o novo se tem letra."""
    if not novo.strip():
        return False, "texto novo vazio"
    ln = legibilidade(novo)
    if not antigo or not antigo.strip():
        return True, "sem texto antigo"
    la = legibilidade(antigo)
    if medida(antigo)["ilegivel"] and not medida(novo)["ilegivel"]:
        return True, "o texto antigo é ilegível e o novo não"
    if len(novo) < ENCOLHIMENTO_ACEITO * len(antigo):
        return False, f"novo menor ({len(novo)} contra {len(antigo)} caracteres)"
    if ln < LEGIBILIDADE_MINIMA and ln < la:
        return False, f"novo ilegível ({ln:.3f} contra {la:.3f})"
    if ln < la - QUEDA_ACEITA and len(novo) <= len(antigo):
        return False, f"novo menos legível ({ln:.3f} contra {la:.3f}) sem ser maior"
    return True, f"novo melhor ou maior ({ln:.3f} contra {la:.3f}, {len(novo)} contra {len(antigo)} caracteres)"


# ---------- daqui para baixo, o que só a nuvem precisa (item 2 do cabeçalho) ----------

LEGIBILIDADE_DO_PISO = 0.05      # o piso: abaixo disso, em texto de 150 caracteres ou mais, as palavras não são português
TAMANHO_DO_PISO = 150            # o mesmo tamanho a partir do qual pagina_ruim olha a legibilidade
LEGIBILIDADE_DO_GIRO = 0.25      # o 0,25 de ocr_da_pagina do script do Mac: abaixo disso a página do OCR é lida de novo girada
GANHO_MINIMO_DO_GIRO = 0.04      # a leitura girada só troca a em pé quando a legibilidade sobe pelo menos isto (medido em 295 páginas em 23/12/2026)
CID = re.compile(r"\(cid:\d+\)")
CONTROLE = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f\ufffd]")   # sem \t, \n, \f e \r, que todo texto tem
PARTE_MAXIMA_DE_CID = 0.02       # "(cid:N)" sobre as palavras mais os "(cid:N)"
PARTE_MAXIMA_DE_CONTROLE = 0.01  # caracteres de controle sobre todos os caracteres
PALAVRA = re.compile(r"[a-zà-ú]+")


def parte_de_cid(texto: str) -> float:
    cids = len(CID.findall(texto))
    if not cids:
        return 0.0
    return cids / (cids + len(PALAVRA.findall(CID.sub(" ", texto).lower())))


def parte_de_controle(texto: str) -> float:
    return len(CONTROLE.findall(texto)) / len(texto) if texto else 0.0


def fonte_quebrada(texto: str) -> bool:
    return parte_de_cid(texto) > PARTE_MAXIMA_DE_CID or parte_de_controle(texto) > PARTE_MAXIMA_DE_CONTROLE


@dataclass(frozen=True)
class Nota:
    legibilidade: float      # a da medida do Mac, com três casas
    lixo: float              # idem
    paginas: int
    paginas_ruins: int
    ilegivel: bool           # o "ilegivel" da medida do Mac
    fonte_quebrada: bool
    caracteres: int
    bom: bool
    motivo: str | None       # por que não é bom: vazio, fonte_quebrada ou ilegivel. Nulo quando é bom

    def como_dicionario(self) -> dict:
        return {"legibilidade": self.legibilidade, "lixo": self.lixo, "paginas": self.paginas, "paginas_ruins": self.paginas_ruins,
                "ilegivel": self.ilegivel, "fonte_quebrada": self.fonte_quebrada, "caracteres": self.caracteres, "bom": self.bom,
                "motivo": self.motivo}


def nota(texto: str | None) -> Nota:
    texto = texto or ""
    m = medida(texto)
    quebrada = fonte_quebrada(texto)
    if not PALAVRA.search(texto.lower()):
        motivo = "vazio"
    elif quebrada:
        motivo = "fonte_quebrada"
    elif m["ilegivel"] or (len(texto.strip()) >= TAMANHO_DO_PISO and legibilidade(texto) < LEGIBILIDADE_DO_PISO):
        motivo = "ilegivel"
    else:
        motivo = None
    return Nota(m["legibilidade"], m["lixo"], m["paginas"], m["paginas_ruins"], m["ilegivel"], quebrada, len(texto), motivo is None, motivo)


def melhor(*textos: str) -> str:
    """O melhor de vários textos: o bom antes do ruim e, entre iguais nisso, o mais legível. Empate fica com o primeiro."""
    return max(textos, key=lambda t: (nota(t).bom, round(legibilidade(t), 3)))


def deve_trocar(antigo: str | None, novo: str) -> tuple[bool, str]:
    """A guarda do banco: o texto novo entra só se for bom e não for pior que o antigo bom."""
    n = nota(novo)
    if not n.bom:
        return False, f"texto novo não é bom ({n.motivo}, legibilidade {n.legibilidade:.3f}, lixo {n.lixo:.3f})"
    if not antigo or not antigo.strip():
        return True, "sem texto antigo"
    if antigo == novo:
        return False, "texto igual ao que já está guardado"
    a = nota(antigo)
    if not a.bom:
        return True, f"o texto antigo não era bom ({a.motivo}, legibilidade {a.legibilidade:.3f}) e o novo é ({n.legibilidade:.3f})"
    return deve_enviar(antigo, novo)
