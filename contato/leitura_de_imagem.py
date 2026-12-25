"""A leitura de imagem dos documentos das compras, no Fargate, com a chave desligada até o Ramon ver o custo (19/12/2026).

Entrada: a fila da leitura de imagem no banco do piloto (contato/fila_da_leitura_de_imagem.py, migração 0023), pela operação
leitura_de_imagem.pendentes da carga-mapa-compras-banco. Na fila está o arquivo que a função dos leitores não lê: o PDF escaneado,
o maior que 20 MiB, o que a pdfminer recusa, o de texto com fonte quebrada ou ilegível, o Word antigo (.doc) e o .rar.
O que acontece, um arquivo por vez, do mais antigo para o mais novo:
1- Baixa o arquivo inteiro do portal federal (até 100 MiB), com o mesmo robô honesto da função dos leitores: User-Agent
   carga-mapa/1.0, 3 s entre pedidos e parada no primeiro HTTP 401, 403, 429, 451 ou 5xx e na primeira página de verificação. A recusa é
   contada no arquivo (leitura_de_imagem.anotar_recusa, 25/12/2026), e na rodada seguinte ele é o último da fila. Na segunda recusa, noutra
   rodada, ele vai para a lista recusados_pelo_portal de leitura_de_imagem.contar, e a rodada segue nos outros. Até ali toda noite parava no mesmo
   arquivo, e os escaneados de trás não eram lidos. A regra inteira está em contato/recusa_do_portal.py, e vale também para a retomada do passo 2.2.
2- Tira o texto do PDF pelo mesmo caminho do Mac (scripts/texto_do_portal.py): o pdftotext, quando o arquivo tem texto de verdade,
   com OCR só nas páginas ruins, e o OCR do arquivo inteiro quando não tem. O OCR é o tesseract com o idioma por, em 150 dpi e cinza,
   uma página por vez. A página que sai com menos de 0,25 de legibilidade é lida de novo girada em 180, 90 e 270 graus, e fica a
   versão mais legível (a página girada do documento 1 da compra 184/2026 saía ilegível sem isso). O giro é feito aqui, em Python,
   na imagem PGM que o pdftoppm escreve. A página quase vazia de um PDF com texto também vai ao OCR (o anexo escaneado no fim de
   um edital digitado), o que o Mac não faz.
   O Word antigo (.doc de 97 a 2003) vai pelo catdoc, que dá o mesmo texto do textutil do Mac. O .rar é aberto pelo bsdtar, que o
   copia para um .tar, e os PDFs, DOCX e DOC de dentro são lidos como os do ZIP (19/12/2026).
   A leitura girada só troca a em pé quando a legibilidade sobe pelo menos 0,04 (GANHO_MINIMO_DO_GIRO, 23/12/2026). Antes qualquer
   ganho trocava, e a página em pé de 3.796 caracteres saía com os 2.190 da leitura a 90 graus por 0,027 de ganho.
2.1- O arquivo misto (23/12/2026, páginas de texto e páginas escaneadas, no PDF ou no ZIP) entra na fila como "escaneado", e aqui só as
   páginas sem texto vão ao OCR. O texto das outras é o da pdfminer, letra por letra, o mesmo que a função dos leitores já gravou.
2.2- A segunda leitura só dos números (23/12/2026, Decisão 190): com o texto do arquivo pronto, cada página que passou pelo OCR é desenhada de
   novo em 300 pontos, sem as bordas das tabelas, e lida outra vez (contato/conferencia_dos_numeros.py). O texto não muda. O número em que as
   duas leituras discordam vai ao banco ao lado do texto. Ela só começa depois da primeira leitura do arquivo inteiro e para quando o tempo da
   rodada acaba: o arquivo é gravado do mesmo jeito, com a página que faltou anotada como pendente. Depois da fila do dia, com o tempo que
   sobra, a rodada retoma as pendentes das outras noites, até a última ser conferida. As páginas lidas antes de 23/12/2026 não têm essa
   anotação e nunca são retomadas (Decisão 186).
3- Manda o texto ao banco (documentos_da_compra.gravar_texto, com o método), e o banco só guarda se o texto for bom e não for pior
   que o guardado. O texto guardado passa por contato/depois_do_texto_novo.py. A fila recebe o resultado (lido, ilegivel,
   sem_leitor ou falhou), as páginas, as páginas que passaram pelo OCR e os segundos.
Tetos, para o custo não fugir: a rodada para em TEMPO_MAXIMO_S (55 minutos) e em TETO_DE_PAGINAS_COM_OCR (1.500 páginas), e o
arquivo de mais de MAXIMO_DE_PAGINAS_POR_ARQUIVO (600) fica sem leitor. Uma rodada por vez, pela trava "leitura_de_imagem" do banco.
A compra de teste (23/12/2026): a chave TESTE-<cnpj>-1-<sequencial>-<ano> aponta a compra real <cnpj>-1-<sequencial>/<ano>, e o arquivo
baixado é o dela, no mesmo endereço do portal. O texto fica na compra de teste, que a operação dado_de_teste.apagar leva inteira. É a
prova no ar com um arquivo escaneado de verdade. A chave de compra real segue o caminho de sempre.
A chave: sem LEITURA_DE_IMAGEM_LIGADA=1 no ambiente, o programa sai sem baixar nada e sem chamar o banco.
Saída: um JSON no log com as contagens da rodada. O código de saída é 1 quando o portal recusou o robô e a rodada parou, e 3 quando um arquivo foi
para a lista dos recusados e a rodada seguiu.

Rodar à mão (no contêiner): python -m contato.leitura_de_imagem
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from contato import conferencia_dos_numeros as conferencia
from contato import depois_do_texto_novo
from contato import documentos_da_compra_leitor as leitor
from contato import qualidade_do_texto as qualidade
from contato import recusa_do_portal
from contato import referencia_ao_plano as regra
from contato.fontes.pncp_assinatura import url_arquivo
from contato.porta_do_cpf import para_o_log

CHAVE_LIGADA = "LEITURA_DE_IMAGEM_LIGADA"
CHAVE_TEMPO = "LEITURA_DE_IMAGEM_TEMPO_S"
CHAVE_TETO = "LEITURA_DE_IMAGEM_TETO_PAGINAS"
NOME_DA_TRAVA = "leitura_de_imagem"
SAIDA_COM_AVISO = 3               # a rodada terminou, e o alarme da tarefa parada leva o aviso por e-mail (carga_mapa/terraform/alerta.tf)
CHAVE_DE_TESTE = re.compile(r"^TESTE-(\d{14})-1-(\d+)-(\d{4})$")   # a chave de dado_de_teste não aceita barra: o ano vem depois de hífen
SEGUNDOS_DA_TRAVA = 1200          # o máximo que a trava do banco aceita
RESERVA_DA_TRAVA_S = 240.0        # renova a trava quando sobra menos que isso
TEMPO_MAXIMO_S = 3300.0           # 55 minutos por rodada
TETO_DE_PAGINAS_COM_OCR = 1500    # o atraso de hoje (1.655 páginas) cabe em duas rodadas
MAXIMO_DE_PAGINAS_POR_ARQUIVO = 600
MAXIMO_DO_ARQUIVO_BYTES = 100 * 1024 * 1024   # o maior arquivo de 2026 de Contagem tem 27,7 MiB
MAXIMO_DO_TEXTO = 1_500_000       # o mesmo teto de contato/documentos_da_compra.py (o teste confere), para o pedido caber na função
MAXIMO_NO_ZIP = regra.MAXIMO_NO_ZIP
LIMITE_DE_ESCRITA_BYTES = 3 * MAXIMO_DO_ARQUIVO_BYTES   # nenhum programa escreve arquivo maior: o .rar que abre demais para no meio
DE_DENTRO = (".pdf", ".docx", ".doc")   # o que é lido dentro do ZIP e do RAR
OLE2 = b"\xd0\xcf\x11\xe0"              # o começo do Word antigo (.doc)
LOTE = 20
MARGEM_DO_ARQUIVO_S = 120.0       # baixar e começar a ler um arquivo
SEGUNDOS_POR_COMANDO = 300
RESOLUCAO = "150"
PAGINA_QUASE_VAZIA = 40           # caracteres sem espaço: abaixo disso a página do PDF com texto vai ao OCR
PROGRAMAS_DO_OCR = ("pdfinfo", "pdftotext", "pdftoppm", "tesseract")
PROGRAMAS = (*PROGRAMAS_DO_OCR, "catdoc", "bsdtar")
# os nomes dos métodos são os do script do Mac (scripts/texto_do_portal.py), para a coluna metodo do banco ter um nome por caminho
METODO_PDFTOTEXT_COM_OCR = "pdftotext+ocr_das_paginas_ilegiveis"
METODO_OCR = "tesseract_por_0_90_180_270"
METODO_MISTO = "pdfminer+ocr_das_paginas_sem_texto"
METODO_ZIP = "arquivo_compactado"
METODO_DOC = "catdoc_doc"   # o Mac lê o .doc pelo textutil ("textutil_doc"), que só existe no macOS
OP_PENDENTES = "leitura_de_imagem.pendentes"
OP_CONCLUIR = "leitura_de_imagem.concluir"
OP_ANOTAR_RECUSA = "leitura_de_imagem.anotar_recusa"
OP_GRAVAR_TEXTO = "documentos_da_compra.gravar_texto"
OP_NUMEROS_PENDENTES = "leitura_de_imagem.numeros_pendentes"
OP_PAGINAS_PENDENTES = "leitura_de_imagem.paginas_pendentes"
OP_COMPLETAR = "leitura_de_imagem.completar_numeros"
PAGINAS_POR_GRAVACAO = 20         # a retomada grava de 20 em 20 páginas: a tarefa que cai no meio não perde as já conferidas

Pedir = Callable[[str, dict], Any]
Roda = Callable[[list[str]], subprocess.CompletedProcess]


class SemLeitor(RuntimeError):
    """O arquivo é de um formato que a nuvem não lê (imagem solta, planilha) ou passa dos tetos de um arquivo."""


class TempoAcabou(RuntimeError):
    """A rodada chegou ao fim do tempo no meio de um arquivo. O arquivo fica na fila para a rodada seguinte."""


class TetoDePaginas(RuntimeError):
    """O arquivo não cabe no que sobra do teto de páginas da rodada. Fica na fila para a rodada seguinte."""


def _limita_a_escrita() -> None:
    """Roda no processo novo, antes do programa: o sistema para o programa que escreve arquivo maior que LIMITE_DE_ESCRITA_BYTES."""
    _, duro = resource.getrlimit(resource.RLIMIT_FSIZE)
    teto = LIMITE_DE_ESCRITA_BYTES if duro == resource.RLIM_INFINITY else min(LIMITE_DE_ESCRITA_BYTES, duro)
    resource.setrlimit(resource.RLIMIT_FSIZE, (teto, teto))


def roda_de_verdade(comando: list[str]) -> subprocess.CompletedProcess:
    """Roda um programa do sistema com um núcleo só para o OCR (o Fargate tem 1 vCPU), com tempo máximo e com teto de escrita."""
    return subprocess.run(comando, capture_output=True, encoding="utf-8", errors="replace", env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                          timeout=SEGUNDOS_POR_COMANDO, check=False,
                          preexec_fn=_limita_a_escrita)   # o preexec_fn é seguro aqui: a leitura de imagem roda numa linha de execução só


# ---------- a imagem da página, girada em Python ----------

CABECALHO_PGM = re.compile(rb"^P5\s+(\d+)\s+(\d+)\s+(\d+)\s")


def girar(pgm: bytes, graus: int) -> bytes:
    """Gira a imagem PGM em cinza (8 bits) em 90, 180 ou 270 graus no sentido do relógio, sem biblioteca de imagem."""
    achou = CABECALHO_PGM.match(pgm)
    if not achou or int(achou.group(3)) > 255:
        raise ValueError("a imagem nao e um PGM de 8 bits")
    largura, altura = int(achou.group(1)), int(achou.group(2))
    dados = pgm[achou.end():achou.end() + largura * altura]
    if len(dados) != largura * altura:
        raise ValueError("a imagem PGM esta cortada")
    if graus == 180:
        return b"P5\n%d %d\n255\n" % (largura, altura) + dados[::-1]
    if graus == 90:     # a linha nova r é a coluna r de baixo para cima
        linhas = [dados[c::largura][::-1] for c in range(largura)]
    elif graus == 270:  # a linha nova r é a coluna (largura - 1 - r) de cima para baixo
        linhas = [dados[largura - 1 - c::largura] for c in range(largura)]
    else:
        raise ValueError("so 90, 180 e 270 graus")
    return b"P5\n%d %d\n255\n" % (altura, largura) + b"".join(linhas)


# ---------- o texto do PDF ----------

@dataclass(frozen=True)
class PaginaDeImagem:
    """Uma página do texto que veio do OCR, para a segunda leitura achar a imagem dela."""
    pagina: int   # a posição no texto da leitura, a partir de 1
    pdf: Path
    no_pdf: int   # a página dentro do PDF (outra, no arquivo de dentro do ZIP)
    giro: int     # o giro da primeira leitura
    dentro: tuple[str, ...] = ()   # os nomes de dentro do ZIP ou do RAR até o PDF. É dado para achar o arquivo, nunca caminho no disco


@dataclass
class Leitura:
    texto: str
    metodo: str
    paginas: int
    paginas_com_ocr: int
    giros: int = 0   # leituras a mais por causa do giro
    cortado: bool = False   # a leitura parou no teto do texto (MAXIMO_DO_TEXTO), e o resto do arquivo ficou sem ler
    de_imagem: list[PaginaDeImagem] = field(default_factory=list)   # as páginas em que o texto é o do OCR
    documentos_de_fora: int = 0   # os de dentro do ZIP ou do RAR que a leitura não abriu (24/12/2026): passam de MAXIMO_NO_ZIP ou do tamanho


def _teto(teto_do_texto: int | None) -> int:
    return MAXIMO_DO_TEXTO if teto_do_texto is None else teto_do_texto


def paginas_do_pdf(pdf: Path, roda: Roda) -> int:
    achou = re.search(r"Pages:\s+(\d+)", roda(["pdfinfo", str(pdf)]).stdout)
    if achou:
        return int(achou.group(1))
    return max(1, roda(["pdftotext", "-layout", str(pdf), "-"]).stdout.count("\f"))


def ocr_da_pagina(pdf: Path, p: int, pasta: Path, roda: Roda, giro_do_texto: dict[str, int] | None = None) -> tuple[str, int]:
    """OCR de uma página em 150 dpi. Com menos de 0,25 de legibilidade, tenta 180, 90 e 270 graus e fica com a mais legível.

    giro_do_texto, quando vem, recebe o giro de cada texto lido, para a segunda leitura usar o mesmo."""
    base = pasta / f"p{p}"
    roda(["pdftoppm", "-r", RESOLUCAO, "-gray", "-f", str(p), "-l", str(p), "-singlefile", str(pdf), str(base)])
    imagem = pasta / f"p{p}.pgm"

    def le(caminho: Path) -> str:
        lido = roda(["tesseract", str(caminho), "-", "-l", "por", "--psm", "3"]).stdout
        if giro_do_texto is not None:
            giro_do_texto.setdefault(lido.strip(), int(caminho.stem.partition("_")[2] or 0))
        return lido

    melhor, giros = le(imagem), 0
    if not imagem.exists():
        return melhor.strip(), 0
    piso_da_girada = qualidade.legibilidade(melhor) + qualidade.GANHO_MINIMO_DO_GIRO   # conta sempre a partir da leitura em pé
    for giro in qualidade.GIROS:
        if qualidade.legibilidade(melhor) >= qualidade.LEGIBILIDADE_DO_GIRO:
            break
        girada = pasta / f"p{p}_{giro}.pgm"
        girada.write_bytes(girar(imagem.read_bytes(), giro))
        lida = le(girada)
        giros += 1
        girada.unlink(missing_ok=True)
        if qualidade.legibilidade(lida) >= piso_da_girada and qualidade.legibilidade(lida) > qualidade.legibilidade(melhor):
            melhor = lida
    imagem.unlink(missing_ok=True)
    return melhor.strip(), giros


class SegundaLeituraFalhou(RuntimeError):
    """Um programa falhou ou demorou demais na segunda leitura. A página fica pendente e é tentada noutra noite."""


def segunda_leitura(pagina: PaginaDeImagem, pasta: Path, roda: Roda) -> str | None:
    """A página em 300 pontos, no giro da primeira leitura e sem as bordas das tabelas, lida de novo. None quando ela é grande demais."""
    base = pasta / "segunda"
    imagem = pasta / "segunda.pgm"
    try:
        roda(["pdftoppm", "-r", conferencia.RESOLUCAO, "-gray", "-f", str(pagina.no_pdf), "-l", str(pagina.no_pdf), "-singlefile",
              str(pagina.pdf), str(base)])
        if not imagem.exists():
            raise SegundaLeituraFalhou("a imagem da pagina nao saiu")
        if imagem.stat().st_size > conferencia.MAXIMO_DE_PONTOS:   # um byte por ponto
            return None
        pgm = imagem.read_bytes()
        imagem.write_bytes(conferencia.apagar_bordas(girar(pgm, pagina.giro) if pagina.giro else pgm))
        lida = roda(["tesseract", str(imagem), "-", "-l", "por", "--psm", "3", "--dpi", conferencia.RESOLUCAO])
        if lida.returncode != 0:
            raise SegundaLeituraFalhou(f"o tesseract saiu com o codigo {lida.returncode}")
        return lida.stdout.strip()
    except (subprocess.TimeoutExpired, ValueError) as erro:
        raise SegundaLeituraFalhou(type(erro).__name__) from None
    finally:
        imagem.unlink(missing_ok=True)


@dataclass
class Conferidas:
    """O resultado da segunda leitura de um grupo de páginas."""
    conferidas: list[dict] = field(default_factory=list)
    numeros: list[dict] = field(default_factory=list)
    grandes: list[int] = field(default_factory=list)      # não dá para conferir
    falharam: list[int] = field(default_factory=list)
    sem_tempo: list[int] = field(default_factory=list)    # nem começaram: ficam para outra noite sem contar tentativa


def _conferir_paginas(alvos: list[tuple[PaginaDeImagem, str, int]], pasta: Path, roda: Roda, vigia: Callable[[], None]) -> Conferidas:
    """A segunda leitura de cada página, com o texto da primeira e a posição onde ele começa no texto do arquivo."""
    c = Conferidas()
    for ordem, (alvo, texto, inicio) in enumerate(alvos):
        try:
            vigia()
        except TempoAcabou:
            c.sem_tempo = [a.pagina for a, _, _ in alvos[ordem:]]
            break
        try:
            segunda = segunda_leitura(alvo, pasta, roda)
            achados = [] if segunda is None else conferencia.divergencias(texto, segunda)
        except Exception as erro:  # noqa: BLE001 - a segunda leitura nunca derruba a primeira nem as outras páginas
            print(para_o_log(f"[leitura-de-imagem] a segunda leitura falhou ({type(erro).__name__}: {para_o_log(erro)[:120]})"), file=sys.stderr, flush=True)
            c.falharam.append(alvo.pagina)
            continue
        if segunda is None:
            c.grandes.append(alvo.pagina)
            continue
        c.conferidas.append({"pagina": alvo.pagina, "inicio": inicio, "fim": inicio + len(texto)})
        c.numeros += [{"pagina": alvo.pagina, **a, **({} if a["inicio"] is None else {"inicio": inicio + a["inicio"], "fim": inicio + a["fim"]})}
                      for a in achados]
    return c


def conferir_numeros(texto: str, de_imagem: list[PaginaDeImagem], pasta: Path, roda: Roda, vigia: Callable[[], None],
                     cortado: bool = False, sha: str = "") -> dict | None:
    """A conferência que vai ao banco com o texto (o formato está na migração 0046). None quando nenhuma página dele veio do OCR.

    A página em que o tempo acabou ou a leitura falhou vai para paginas_pendentes, com o caminho da imagem dela, e uma das noites seguintes
    a retoma. Não tem conferência, e não volta, a folha grande demais e a última página do texto cortado no teto, em que a segunda
    leitura acharia os números que o corte tirou."""
    paginas = texto.split("\f")
    inicios = [0]
    for p in paginas:
        inicios.append(inicios[-1] + len(p) + 1)
    alvos = {a.pagina: a for a in sorted(de_imagem, key=lambda x: x.pagina) if a.pagina <= len(paginas)}
    if not alvos:
        return None
    sem = [len(paginas)] if cortado and alvos.pop(len(paginas), None) else []
    c = _conferir_paginas([(a, paginas[p - 1], inicios[p - 1]) for p, a in alvos.items()], pasta, roda, vigia)
    if len(c.numeros) > conferencia.MAXIMO_DE_NUMEROS:   # o que passa do teto do pedido sai, com as páginas dele
        corte = c.numeros[conferencia.MAXIMO_DE_NUMEROS]["pagina"]
        sem += [p["pagina"] for p in c.conferidas if p["pagina"] >= corte]
        c.conferidas = [p for p in c.conferidas if p["pagina"] < corte]
        c.numeros = [n for n in c.numeros if n["pagina"] < corte]
    return {"arquivo_sha256": sha, "paginas_conferidas": c.conferidas, "paginas_sem_conferencia": sorted(sem + c.grandes), "numeros": c.numeros,
            "paginas_pendentes": [{"pagina": p, "no_pdf": alvos[p].no_pdf, "giro": alvos[p].giro, "dentro": list(alvos[p].dentro),
                                   "tentativas": int(p in c.falharam)} for p in sorted(c.falharam + c.sem_tempo)]}


def texto_do_pdf(pdf: Path, pasta: Path, roda: Roda, teto_de_paginas: int, vigia: Callable[[], None],
                 teto_do_texto: int | None = None) -> Leitura:
    """O texto do PDF pelo pdftotext, com OCR nas páginas ruins ou quase vazias, ou pelo OCR inteiro quando o PDF não tem texto.

    Desde 20/12/2026 o OCR para quando o texto juntado chega no teto do texto (MAXIMO_DO_TEXTO, ou o que sobra dele no ZIP): a página
    que começa depois do teto seria cortada antes de ir ao banco, e lê-la era tempo de máquina à toa. A leitura sai com cortado."""
    teto = _teto(teto_do_texto)
    n = paginas_do_pdf(pdf, roda)
    if n > MAXIMO_DE_PAGINAS_POR_ARQUIVO:
        raise SemLeitor(f"o PDF tem {n} paginas, mais que o teto de {MAXIMO_DE_PAGINAS_POR_ARQUIVO} por arquivo")
    t = roda(["pdftotext", "-layout", str(pdf), "-"]).stdout
    corpo = t.replace("\f", "").strip()
    paginas = t.rstrip("\f").split("\f") if t.strip() else [""] * n
    if len(corpo) >= 150 * max(1, t.count("\f")) or (len(corpo) >= 3000 and qualidade.legibilidade(t) > 0.15):
        # a mesma regra de texto_do_pdf do Mac para a página que vai ao OCR (lixo acima de 0,3 em página de 150 caracteres ou mais,
        # ou "(cid:"), mais a página quase vazia (o anexo escaneado no fim de um edital digitado)
        ruins = [i for i, p in enumerate(paginas) if qualidade.lixo(p) > qualidade.LIXO_MAXIMO and len(p.strip()) >= 150
                 or "(cid:" in p or len(re.sub(r"\s", "", p)) < PAGINA_QUASE_VAZIA]
        if not ruins:
            return Leitura(t.rstrip("\f"), "pdftotext", len(paginas), 0)
        if len(ruins) > teto_de_paginas:
            raise TetoDePaginas(f"{len(ruins)} paginas para o OCR")
        giros, feitas, cortado = 0, 0, False
        de_imagem: list[PaginaDeImagem] = []
        inicio, contadas = 0, 0   # inicio: onde a página i começa no texto juntado, com as páginas de antes já trocadas pelo OCR
        for i in ruins:
            inicio += sum(len(p) + 1 for p in paginas[contadas:i])
            contadas = i
            if inicio >= teto:
                cortado = True
                break
            vigia()
            giro_do_texto: dict[str, int] = {}
            nova, g = ocr_da_pagina(pdf, i + 1, pasta, roda, giro_do_texto)
            giros += g
            feitas += 1
            if qualidade.legibilidade(nova) > qualidade.legibilidade(paginas[i]) + 0.02 \
                    or qualidade.lixo(nova) < qualidade.lixo(paginas[i]) - 0.1:
                paginas[i] = nova
                de_imagem.append(PaginaDeImagem(i + 1, pdf, i + 1, giro_do_texto.get(nova, 0)))
        return Leitura("\f".join(paginas), METODO_PDFTOTEXT_COM_OCR, len(paginas), feitas, giros, cortado, de_imagem)
    if n > teto_de_paginas:
        raise TetoDePaginas(f"{n} paginas para o OCR")
    lidas, giros, tamanho, cortado = [], 0, 0, False   # tamanho: o do texto juntado até aqui
    de_imagem = []
    for p in range(1, n + 1):
        if tamanho >= teto:
            cortado = True
            break
        vigia()
        giro_do_texto = {}
        texto, g = ocr_da_pagina(pdf, p, pasta, roda, giro_do_texto)
        de_imagem.append(PaginaDeImagem(p, pdf, p, giro_do_texto.get(texto, 0)))
        tamanho += len(texto) + (1 if lidas else 0)
        lidas.append(texto)
        giros += g
    return Leitura("\f".join(lidas), METODO_OCR, len(lidas), len(lidas), giros, cortado, de_imagem)


# um arquivo de dentro do ZIP ou do RAR: o nome de dentro, o tamanho aberto e como ler os bytes
Membro = tuple[str, int, Callable[[], bytes]]


def _formato_bate(nome: str, corpo: bytes) -> bool:
    """O arquivo de dentro só é lido quando o começo dele confirma a extensão. O arquivo de trava do Word ("~$nome.docx", de 162
    bytes, que veio no RAR da compra 117/2026) fica de fora em vez de derrubar o arquivo inteiro."""
    nome = nome.lower()
    return ((nome.endswith(".pdf") and corpo[:4] == b"%PDF") or (nome.endswith((".docx", ".zip")) and corpo[:4] == b"PK\x03\x04")
            or (nome.endswith(".doc") and corpo[:4] == OLE2))


def _escolhidos(nomes: list[str]) -> list[str]:
    """Os nomes de dentro que são lidos: PDF, DOCX e DOC, em ordem, até MAXIMO_NO_ZIP. O Word com um PDF de mesmo nome ao lado
    fica de fora, porque é o mesmo documento (o RAR da compra 117/2026 traz o .doc, os .docx e os PDFs assinados de cada um)."""
    lidos = [n for n in nomes if n.lower().endswith(DE_DENTRO)]
    pdfs = {n.lower().removesuffix(".pdf") for n in lidos if n.lower().endswith(".pdf")}
    return sorted(n for n in lidos if n.lower().endswith(".pdf") or n.lower().rsplit(".", 1)[0] not in pdfs)[:MAXIMO_NO_ZIP]


def _texto_dos_de_dentro(tipo: str, membros: list[Membro], pasta: Path, roda: Roda, teto_de_paginas: int,
                         vigia: Callable[[], None], teto_do_texto: int | None, limite: regra.LimiteDoZip) -> Leitura:
    """Junta o texto dos PDFs, DOCX e DOC de dentro do ZIP ou do RAR. O nome de dentro nunca vira caminho no disco. Desde 20/12/2026
    o arquivo de dentro só é lido enquanto o texto juntado não chega no teto do texto, e cada um recebe o que sobra do teto.
    Desde 25/12/2026 o ZIP que está dentro também é aberto, depois de tudo o que está solto. O que vem dos ZIPs de dentro gasta o `limite`, o mesmo do leitor do
    dia, e o de dentro que não abre conta como não lido, sem derrubar o que está ao lado."""
    teto = _teto(teto_do_texto)
    por_nome = {nome: (tamanho, ler) for nome, tamanho, ler in membros}
    soltos = _escolhidos(list(por_nome))
    zips = sorted(n for n in por_nome if n.lower().endswith(".zip")) if limite.abre_outro() else []
    if not soltos and not zips:
        raise SemLeitor(f"o {tipo} nao tem PDF, DOCX nem DOC")
    if sum(por_nome[n][0] for n in soltos) > 3 * MAXIMO_DO_ARQUIVO_BYTES:
        raise SemLeitor(f"o {tipo} aberto passa do teto")
    partes: list[Leitura] = []
    lidos: list[str] = []
    sobra = teto_de_paginas
    juntado, cortado = 0, False   # juntado: o tamanho do texto dos de dentro já lidos, com o separador de página entre eles
    for numero, nome in enumerate([*soltos, *zips]):
        resta = teto - (juntado + 1 if juntado else 0)
        if resta <= 0:
            cortado = True
            break
        tamanho, ler = por_nome[nome]
        if tamanho > MAXIMO_DO_ARQUIVO_BYTES or (nome in zips or limite.nivel > 1) and not limite.cabe(tamanho):
            continue
        dentro = ler()
        if not _formato_bate(nome, dentro):
            continue
        pasta_de_dentro = pasta / f"z{numero}"
        pasta_de_dentro.mkdir()
        try:
            with limite.um_nivel_abaixo() if nome in zips else contextlib.nullcontext():
                parte = texto_do_arquivo(dentro, pasta_de_dentro, roda, sobra, vigia, resta, limite)
        except SemLeitor:
            if nome not in zips:
                raise
            continue
        parte.de_imagem = [replace(x, dentro=(nome, *x.dentro)) for x in parte.de_imagem]
        sobra -= parte.paginas_com_ocr
        partes.append(parte)
        lidos.append(nome)
        cortado = cortado or parte.cortado
        if parte.texto.strip():
            juntado += len(parte.texto) + (1 if juntado else 0)
    if not partes and not soltos:
        raise SemLeitor(f"o {tipo} so tem ZIP que nao abre")
    com_texto = [p for _, p in sorted(zip(lidos, partes, strict=True), key=lambda par: par[0]) if p.texto.strip()]      # na ordem dos nomes, com o ZIP de dentro no lugar dele
    de_imagem, antes = [], 0   # antes: as páginas dos arquivos de dentro que vêm antes no texto juntado
    for parte in com_texto:
        de_imagem += [replace(x, pagina=x.pagina + antes) for x in parte.de_imagem]
        antes += parte.texto.count("\f") + 1
    return Leitura("\f".join(p.texto for p in com_texto), METODO_ZIP,
                   sum(p.paginas for p in partes), sum(p.paginas_com_ocr for p in partes), sum(p.giros for p in partes), cortado, de_imagem,
                   regra.documentos_sem_ler(list(por_nome), lidos) + sum(p.documentos_de_fora for p in partes))


def texto_do_doc(corpo: bytes, pasta: Path, roda: Roda) -> Leitura:
    """O Word antigo pelo catdoc: o texto de 8 bits do Word vem em cp1252 (o padrão do Windows em português) e sai em UTF-8, um
    parágrafo por linha (-w), como o textutil do Mac. O Word com senha sai com o código 69 e fica sem leitor."""
    doc = pasta / "arquivo.doc"
    doc.write_bytes(corpo)
    try:
        lido = roda(["catdoc", "-s", "cp1252", "-d", "utf-8", "-w", str(doc)])
    finally:
        doc.unlink(missing_ok=True)
    if lido.returncode != 0:
        raise SemLeitor(f"o catdoc nao leu o .doc (codigo {lido.returncode}: {para_o_log(lido.stderr.strip())[:120]})")
    return Leitura(lido.stdout, METODO_DOC, 1, 0)


def texto_do_rar(corpo: bytes, pasta: Path, roda: Roda, teto_de_paginas: int, vigia: Callable[[], None],
                 teto_do_texto: int | None = None, limite: regra.LimiteDoZip | None = None) -> Leitura:
    """O .rar pelo bsdtar: ele copia o RAR inteiro para um .tar (nada é extraído com o nome de dentro), o Python lê o .tar e os
    arquivos de dentro seguem como os do ZIP. O teto de escrita da roda_de_verdade para o RAR que abre demais."""
    rar, tar = pasta / "arquivo.rar", pasta / "arquivo.tar"
    rar.write_bytes(corpo)
    try:
        feito = roda(["bsdtar", "--format", "pax", "-cf", str(tar), f"@{rar}"])
        rar.unlink()
        if feito.returncode == -signal.SIGXFSZ:
            raise SemLeitor("o RAR aberto passa do teto")
        if feito.returncode != 0:
            raise SemLeitor(f"o RAR nao abre (codigo {feito.returncode}: {para_o_log(feito.stderr.strip())[:120]})")
        try:
            with tarfile.open(tar) as arquivo:
                membros = [(m.name, m.size, lambda m=m: arquivo.extractfile(m).read()) for m in arquivo.getmembers() if m.isfile()]
                return _texto_dos_de_dentro("RAR", membros, pasta, roda, teto_de_paginas, vigia, teto_do_texto, limite or regra.LimiteDoZip())
        except tarfile.TarError:
            raise SemLeitor("o RAR nao abre") from None
    finally:
        rar.unlink(missing_ok=True)
        tar.unlink(missing_ok=True)


def texto_do_arquivo(corpo: bytes, pasta: Path, roda: Roda, teto_de_paginas: int, vigia: Callable[[], None],
                     teto_do_texto: int | None = None, limite: regra.LimiteDoZip | None = None) -> Leitura:
    """PDF, DOCX, DOC antigo, e ZIP ou RAR com PDF, DOCX ou DOC dentro. O arquivo é dado de terceiro: só é lido, nunca executado,
    e o nome de dentro do ZIP e do RAR nunca vira caminho no disco. O OCR para no teto do texto (MAXIMO_DO_TEXTO, se nulo). O `limite` é o que ainda se pode
    abrir, quando o arquivo veio de um ZIP que está dentro de outro."""
    if corpo[:4] == b"%PDF":
        pdf = pasta / "arquivo.pdf"
        pdf.write_bytes(corpo)
        lida = None
        try:
            lida = texto_do_pdf(pdf, pasta, roda, teto_de_paginas, vigia, teto_do_texto)
            return lida
        finally:
            if lida is None or not lida.de_imagem:   # com página de imagem o PDF fica para a segunda leitura, e a pasta do arquivo o leva
                pdf.unlink(missing_ok=True)
    if corpo[:4] == b"PK\x03\x04":
        try:
            arquivo = zipfile.ZipFile(io.BytesIO(corpo))
        except zipfile.BadZipFile:
            raise SemLeitor("o ZIP nao abre") from None
        with arquivo:
            if "word/document.xml" in arquivo.namelist():
                try:
                    lido = regra.texto_do_arquivo(corpo)
                except regra.ArquivoIlegivel as erro:
                    raise SemLeitor(str(erro)) from None
                return Leitura(lido.texto, "docx", 1, 0)
            membros = [(i.filename, i.file_size, lambda i=i: arquivo.read(i)) for i in arquivo.infolist() if not i.is_dir()]
            return _texto_dos_de_dentro("ZIP", membros, pasta, roda, teto_de_paginas, vigia, teto_do_texto, limite or regra.LimiteDoZip())
    if corpo[:4] == OLE2:
        return texto_do_doc(corpo, pasta, roda)
    if corpo[:4] == b"Rar!":
        return texto_do_rar(corpo, pasta, roda, teto_de_paginas, vigia, teto_do_texto, limite)
    raise SemLeitor("formato que a nuvem nao le")


def texto_do_misto(corpo: bytes, pasta: Path, roda: Roda, teto_de_paginas: int, vigia: Callable[[], None]) -> Leitura | None:
    """O texto do arquivo misto: o da pdfminer, com o OCR só nas páginas sem texto (contato/referencia_ao_plano.py diz quais). Devolve
    None quando o arquivo não é misto, ou quando o texto das outras páginas não é bom (fonte quebrada), e aí vale o caminho de sempre."""
    try:
        lido = regra.texto_do_arquivo(corpo)
    except regra.ArquivoIlegivel:
        return None
    if lido.situacao is not None or not lido.paginas_sem_texto or not qualidade.nota(lido.texto).bom:
        return None
    if len(lido.paginas_sem_texto) > teto_de_paginas:
        raise TetoDePaginas(f"{len(lido.paginas_sem_texto)} paginas para o OCR")
    paginas = lido.texto.split("\f")
    pdf, aberto = pasta / "misto.pdf", None   # o nome de dentro do ZIP nunca vira caminho no disco
    de_imagem: list[PaginaDeImagem] = []
    feitas, giros, cortado = 0, 0, False
    try:
        for p in lido.paginas_sem_texto:
            if sum(len(x) + 1 for x in paginas[:p.pagina - 1]) >= MAXIMO_DO_TEXTO:
                cortado = True
                break
            vigia()
            if feitas == 0 or aberto != p.de_dentro:
                if not any(x.pdf == pdf for x in de_imagem):   # o PDF com página de imagem fica para a segunda leitura
                    pdf.unlink(missing_ok=True)
                pdf = pasta / f"misto_{feitas}.pdf"
                pdf.write_bytes(corpo if p.de_dentro is None else _pdf_de_dentro(corpo, list(p.de_dentro), pasta, roda) or b"")
                aberto = p.de_dentro
            giro_do_texto: dict[str, int] = {}
            nova, g = ocr_da_pagina(pdf, p.pagina_de_dentro or p.pagina, pasta, roda, giro_do_texto)
            giros += g
            feitas += 1
            if len(re.sub(r"\s", "", nova)) > len(re.sub(r"\s", "", paginas[p.pagina - 1])) and qualidade.lixo(nova) <= qualidade.LIXO_MAXIMO:
                paginas[p.pagina - 1] = nova
                de_imagem.append(PaginaDeImagem(p.pagina, pdf, p.pagina_de_dentro or p.pagina, giro_do_texto.get(nova, 0),
                                                p.de_dentro or ()))
    finally:
        if not any(x.pdf == pdf for x in de_imagem):
            pdf.unlink(missing_ok=True)
    return Leitura("\f".join(paginas), METODO_MISTO, len(regra.paginas_do_texto(lido.texto)), feitas, giros, cortado, de_imagem, lido.documentos_de_fora)


# ---------- a rodada ----------

class Trava:
    """A trava do banco que deixa uma rodada por vez. Vale até 1200 s e é renovada (soltar e pegar de novo) entre páginas."""

    def __init__(self, pedir: Pedir, dono: str, relogio: Callable[[], float]) -> None:
        self._pedir, self.dono, self._relogio = pedir, dono, relogio
        self._ate = 0.0

    def pegar(self) -> bool:
        pegou = self._pedir("trava_do_leitor.pegar", {"nome": NOME_DA_TRAVA, "dono": self.dono, "segundos": SEGUNDOS_DA_TRAVA})["pegou"]
        if pegou:
            self._ate = self._relogio() + SEGUNDOS_DA_TRAVA
        return bool(pegou)

    def renovar_se_preciso(self) -> None:
        if self._relogio() + RESERVA_DA_TRAVA_S < self._ate:
            return
        self.soltar()
        if not self.pegar():
            raise TempoAcabou("outra rodada pegou a trava da leitura de imagem")

    def soltar(self) -> None:
        self._pedir("trava_do_leitor.soltar", {"nome": NOME_DA_TRAVA, "dono": self.dono})
        self._ate = 0.0


def _concluir(pedir: Pedir, doc: Mapping[str, Any], situacao: str, resultado: str, **medidas: Any) -> None:
    pedir(OP_CONCLUIR, {"chave_compra": doc["chave_compra"], "sequencial_documento": doc["sequencial_documento"], "situacao": situacao,
                        "resultado": para_o_log(resultado)[:300], **{k: v for k, v in medidas.items() if v is not None}})


def compra_no_portal(chave: str) -> tuple[str, int, int] | None:
    """O CNPJ, o sequencial e o ano da compra no portal: a própria compra, ou a real que a compra de teste aponta. None fora dos dois."""
    achou = leitor.CHAVE_DA_COMPRA.match(chave) or CHAVE_DE_TESTE.match(chave)
    return (achou.group(1), int(achou.group(2)), int(achou.group(3))) if achou else None


def _ler_um(doc: Mapping[str, Any], pedir: Pedir, buscar: leitor.Buscar, ritmo: leitor.Ritmo, roda: Roda, teto_de_paginas: int,
            vigia: Callable[[], None], relogio: Callable[[], float], recusas: recusa_do_portal.Recusas, r: dict) -> None:
    no_portal = compra_no_portal(doc["chave_compra"])
    if no_portal is None:
        _concluir(pedir, doc, "sem_leitor", "a chave da compra esta fora do formato do portal")
        r["sem_leitor"] += 1
        return
    cnpj, sequencial, ano = no_portal
    ritmo.esperar()
    r["pedidos"] += 1
    try:
        codigo, corpo, grande = buscar(url_arquivo(cnpj, ano, sequencial, doc["sequencial_documento"]), MAXIMO_DO_ARQUIVO_BYTES)
    except (urllib.error.URLError, TimeoutError, OSError) as erro:
        ritmo.respondeu()
        _concluir(pedir, doc, "falhou", leitor.motivo_sem_resposta(erro))
        r["falhas"] += 1
        return
    ritmo.respondeu()
    leitor._conferir(f"o arquivo {doc['sequencial_documento']} da compra", codigo, corpo)   # a recusa sobe, e `rodar` decide se a rodada segue
    recusas.leu()
    if codigo != 200:
        _concluir(pedir, doc, "falhou", f"HTTP {codigo}")
        r["falhas"] += 1
        return
    if grande:
        _concluir(pedir, doc, "sem_leitor", f"passa de {MAXIMO_DO_ARQUIVO_BYTES // (1024 * 1024)} MiB")
        r["sem_leitor"] += 1
        return
    r["bytes_baixados"] += len(corpo)
    inicio = relogio()
    numeros = None
    with tempfile.TemporaryDirectory(prefix="leitura-de-imagem-") as tmp:
        try:
            lida = texto_do_misto(corpo, Path(tmp), roda, teto_de_paginas, vigia) if doc.get("motivo") == regra.ESCANEADO else None
            if lida is None:
                lida = texto_do_arquivo(corpo, Path(tmp), roda, teto_de_paginas, vigia)
        except SemLeitor as erro:
            _concluir(pedir, doc, "sem_leitor", str(erro))
            r["sem_leitor"] += 1
            return
        except subprocess.TimeoutExpired:
            _concluir(pedir, doc, "falhou", f"um programa passou de {SEGUNDOS_POR_COMANDO} s")
            r["falhas"] += 1
            return
        except (TempoAcabou, TetoDePaginas):
            raise
        except Exception as erro:  # noqa: BLE001 - o arquivo estranho vira falha dele (até 3 tentativas), e não para a fila
            _concluir(pedir, doc, "falhou", f"a leitura falhou ({type(erro).__name__})")
            r["falhas"] += 1
            return
        # 20/12/2026: o corte daqui (ou a leitura que parou no teto) vai ao banco, que grava truncado, em vez de sumir
        limpo = lida.texto.replace("\x00", "")
        texto = limpo[:MAXIMO_DO_TEXTO]
        cortado = lida.cortado or len(limpo) > len(texto)
        if lida.de_imagem and qualidade.nota(texto).bom:   # o texto ruim não entra no banco, e a segunda leitura dele seria tempo à toa
            numeros = conferir_numeros(texto, lida.de_imagem, Path(tmp), roda, vigia, cortado, hashlib.sha256(corpo).hexdigest())
    segundos = round(relogio() - inicio, 1)
    r["paginas"] += lida.paginas
    r["paginas_com_ocr"] += lida.paginas_com_ocr
    r["giros"] += lida.giros
    r["segundos_de_leitura"] = round(r["segundos_de_leitura"] + segundos, 1)
    medidas = {"metodo": lida.metodo, "paginas": lida.paginas, "paginas_com_ocr": lida.paginas_com_ocr, "segundos": segundos}
    if numeros is not None:
        r["paginas_conferidas"] += len(numeros["paginas_conferidas"])
        r["paginas_sem_conferencia"] += len(numeros["paginas_sem_conferencia"])
        r["paginas_pendentes"] += len(numeros["paginas_pendentes"])
        r["numeros_em_duvida"] += len(numeros["numeros"])
    if not texto.strip():
        _concluir(pedir, doc, "ilegivel", "nenhum texto saiu do arquivo", **medidas)
        r["ilegiveis"] += 1
        return
    # as chaves cortado_na_leitura e conferencia_dos_numeros só vão quando existem, e o pedido sem elas fica igual ao de antes
    g = pedir(OP_GRAVAR_TEXTO, {"chave_compra": doc["chave_compra"], "sequencial_documento": doc["sequencial_documento"],
                                "texto": texto, "metodo": lida.metodo, **({"cortado_na_leitura": True} if cortado or lida.documentos_de_fora else {}),
                                **({} if numeros is None else {"conferencia_dos_numeros": numeros})})
    medidas["legibilidade"] = g.get("legibilidade")
    if g.get("gravado"):
        falhas = depois_do_texto_novo.rodar(pedir, doc["chave_compra"], doc["sequencial_documento"], texto)["falhas"]
        r["falhas_depois_do_texto"] += len(falhas)
        resultado = ", ".join(["texto gravado", *([f"cortado no teto de {MAXIMO_DO_TEXTO} caracteres"] if cortado else []),
                               *([regra.aviso_dos_de_fora(lida.documentos_de_fora)] if lida.documentos_de_fora else [])])
        _concluir(pedir, doc, "lido", resultado, **medidas)
        r["lidos"] += 1
    elif g.get("bom"):
        _concluir(pedir, doc, "lido", f"o texto guardado ja era melhor: {g.get('motivo_da_guarda', '')}", **medidas)
        r["lidos"] += 1
    else:
        _concluir(pedir, doc, "ilegivel", f"o texto do OCR nao e bom ({g.get('motivo')})", **medidas)
        r["ilegiveis"] += 1


def _pdf_de_dentro(corpo: bytes, dentro: list[str], pasta: Path, roda: Roda) -> bytes | None:
    """O PDF que está no caminho de nomes de dentro do ZIP ou do RAR. None quando ele não está mais lá."""
    for nome in dentro:
        if corpo[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(corpo)) as arquivo:
                if nome not in arquivo.namelist():
                    return None
                corpo = arquivo.read(nome)
        elif corpo[:4] == b"Rar!":
            rar, tar = pasta / "retomada.rar", pasta / "retomada.tar"
            rar.write_bytes(corpo)
            try:
                if roda(["bsdtar", "--format", "pax", "-cf", str(tar), f"@{rar}"]).returncode != 0:
                    return None
                with tarfile.open(tar) as arquivo:
                    membro = next((m for m in arquivo.getmembers() if m.isfile() and m.name == nome), None)
                    if membro is None:
                        return None
                    corpo = arquivo.extractfile(membro).read()
            finally:
                rar.unlink(missing_ok=True)
                tar.unlink(missing_ok=True)
        else:
            return None
    return corpo if corpo[:4] == b"%PDF" else None


def _retomar_um(doc: Mapping[str, Any], pedir: Pedir, buscar: leitor.Buscar, ritmo: leitor.Ritmo, roda: Roda, vigia: Callable[[], None],
                recusas: recusa_do_portal.Recusas, r: dict) -> bool:
    """A segunda leitura das páginas pendentes de um arquivo já lido. O texto guardado não muda. Devolve False quando o tempo acabou."""
    quem = {"chave_compra": doc["chave_compra"], "sequencial_documento": doc["sequencial_documento"]}
    falta = pedir(OP_PAGINAS_PENDENTES, quem)
    paginas = falta["paginas"]

    def gravar(c: Conferidas) -> None:
        g = pedir(OP_COMPLETAR, {**quem, "md5_do_texto": falta["md5_do_texto"], "paginas_conferidas": c.conferidas, "numeros": c.numeros,
                                 "paginas_sem_conferencia": c.grandes, "paginas_que_falharam": c.falharam})
        if g["gravado"]:
            r["retomadas"] += len(c.conferidas)
            r["numeros_em_duvida"] += len(c.numeros)
            r["falhas_na_retomada"] += len(c.falharam)

    todas = [p["pagina"] for p in paginas]
    no_portal = compra_no_portal(doc["chave_compra"])
    if not paginas or no_portal is None:
        return True
    cnpj, sequencial, ano = no_portal
    ritmo.esperar()
    r["pedidos"] += 1
    try:
        codigo, corpo, grande = buscar(url_arquivo(cnpj, ano, sequencial, doc["sequencial_documento"]), MAXIMO_DO_ARQUIVO_BYTES)
    except (urllib.error.URLError, TimeoutError, OSError):
        ritmo.respondeu()
        gravar(Conferidas(falharam=todas))
        return True
    ritmo.respondeu()
    leitor._conferir(f"o arquivo {doc['sequencial_documento']} da compra, na segunda leitura dos números", codigo, corpo)
    recusas.leu()
    if codigo != 200 or grande:
        gravar(Conferidas(falharam=todas))
        return True
    r["bytes_baixados"] += len(corpo)
    if hashlib.sha256(corpo).hexdigest() != falta["arquivo_sha256"]:   # o portal trocou o arquivo: a imagem de hoje não é a do texto guardado
        gravar(Conferidas(grandes=todas))
        return True
    with tempfile.TemporaryDirectory(prefix="segunda-leitura-") as tmp:
        pdfs: dict[tuple[str, ...], Path | None] = {}
        for i in range(0, len(paginas), PAGINAS_POR_GRAVACAO):
            alvos, sumiram = [], []
            for p in paginas[i:i + PAGINAS_POR_GRAVACAO]:
                dentro = tuple(p["dentro"])
                if dentro not in pdfs:
                    try:
                        pdf = _pdf_de_dentro(corpo, p["dentro"], Path(tmp), roda)
                    except (zipfile.BadZipFile, tarfile.TarError, subprocess.TimeoutExpired, OSError):
                        pdf = None
                    pdfs[dentro] = None if pdf is None else Path(tmp) / f"r{len(pdfs)}.pdf"
                    if pdf is not None:
                        pdfs[dentro].write_bytes(pdf)
                if pdfs[dentro] is None:
                    sumiram.append(p["pagina"])
                else:
                    alvos.append((PaginaDeImagem(p["pagina"], pdfs[dentro], p["no_pdf"], p["giro"]), p["texto"], p["inicio"]))
            c = _conferir_paginas(alvos, Path(tmp), roda, vigia)
            c.falharam += sumiram
            gravar(c)
            if c.sem_tempo:
                return False
    return True


def _segue_depois_da_recusa(doc: Mapping[str, Any], erro: leitor.FonteRecusou, pedir: Pedir, recusas: recusa_do_portal.Recusas, r: dict) -> bool:
    """Conta a recusa no arquivo e diz se a rodada segue no próximo. Quando ela para, quem chama deixa a recusa subir."""
    de_quem = {"chave_compra": doc["chave_compra"], "sequencial_documento": doc["sequencial_documento"]}
    leitor.anotar_recusa(pedir, OP_ANOTAR_RECUSA, de_quem, erro)
    r["arquivos_recusados"].append({**de_quem, "recusas": erro.recusas, "motivo": para_o_log(erro.motivo)})
    r["foram_para_a_lista_dos_recusados"] += erro.na_lista
    return recusas.segue(erro.na_lista, erro.do_robo)


def _retomar(pedir: Pedir, buscar: leitor.Buscar, ritmo: leitor.Ritmo, roda: Roda, vigia: Callable[[], None], cabe: Callable[[], bool],
             lidos_hoje: set[tuple[str, int]], recusas: recusa_do_portal.Recusas, r: dict) -> None:
    """Depois da fila do dia, com o tempo que sobra: as páginas que ficaram sem a segunda leitura noutra noite, do texto mais antigo ao mais
    novo. A página de antes da migração 0046 não está nessa lista (Decisão 186). A que falhou hoje espera a noite seguinte."""
    for doc in pedir(OP_NUMEROS_PENDENTES, {})["documentos"]:
        if (doc["chave_compra"], doc["sequencial_documento"]) in lidos_hoje:
            continue
        if not cabe():
            break
        try:
            vigia()
            if not _retomar_um(doc, pedir, buscar, ritmo, roda, vigia, recusas, r):
                break
        except TempoAcabou:
            break
        except leitor.FonteRecusou as erro:
            if not _segue_depois_da_recusa(doc, erro, pedir, recusas, r):
                raise
        except Exception as erro:  # noqa: BLE001 - a retomada de um arquivo não para a dos outros
            r["falhas_na_retomada"] += 1
            print(para_o_log(f"[leitura-de-imagem] a retomada falhou ({type(erro).__name__}: {para_o_log(erro)[:120]})"), file=sys.stderr, flush=True)


def rodar(pedir: Pedir, *, buscar: leitor.Buscar | None = None, roda: Roda = roda_de_verdade, dormir: Callable[[float], None] = time.sleep,
          relogio: Callable[[], float] = time.monotonic, tempo_s: float = TEMPO_MAXIMO_S, teto_de_paginas: int = TETO_DE_PAGINAS_COM_OCR,
          dono: str | None = None, recusou_o_anterior: bool = False) -> dict:
    """Uma rodada: pega a trava, lê a fila em lotes até acabar, até o tempo ou até o teto de páginas, e solta a trava. `recusou_o_anterior` diz que o
    último pedido da etapa de antes foi recusado pelo mesmo portal."""
    buscar = buscar or leitor.buscar_do_portal
    ritmo = leitor.Ritmo(dormir, relogio)
    recusas = recusa_do_portal.Recusas(recusou_o_anterior)
    fim = relogio() + tempo_s
    r: dict[str, Any] = {"pendentes_no_inicio": None, "documentos": 0, "lidos": 0, "ilegiveis": 0, "sem_leitor": 0, "falhas": 0,
                         "pedidos": 0, "bytes_baixados": 0, "paginas": 0, "paginas_com_ocr": 0, "giros": 0, "segundos_de_leitura": 0.0,
                         "paginas_conferidas": 0, "paginas_sem_conferencia": 0, "numeros_em_duvida": 0, "paginas_pendentes": 0,
                         "retomadas": 0, "falhas_na_retomada": 0, "arquivos_recusados": [], "foram_para_a_lista_dos_recusados": 0,
                         "falhas_depois_do_texto": 0, "parou_por": None}
    trava = Trava(pedir, dono or f"leitura-de-imagem-{os.getpid()}-{time.time_ns()}", relogio)
    if not trava.pegar():
        r["parou_por"] = "trava"
        return r

    def vigia() -> None:
        if relogio() >= fim:
            raise TempoAcabou("a rodada chegou ao fim do tempo")
        trava.renovar_se_preciso()

    vistos: set[tuple[str, int]] = set()
    try:
        while r["parou_por"] is None:
            lote = pedir(OP_PENDENTES, {"limite": LOTE})
            if r["pendentes_no_inicio"] is None:
                r["pendentes_no_inicio"] = lote["total_pendentes"]
            novos = [d for d in lote["documentos"] if (d["chave_compra"], d["sequencial_documento"]) not in vistos]
            if not novos:
                r["parou_por"] = "fila_vazia"
                break
            for doc in novos:
                vistos.add((doc["chave_compra"], doc["sequencial_documento"]))
                if relogio() + MARGEM_DO_ARQUIVO_S >= fim:
                    r["parou_por"] = "tempo"
                    break
                sobra = teto_de_paginas - r["paginas_com_ocr"]
                if sobra <= 0:
                    r["parou_por"] = "teto_de_paginas"
                    break
                trava.renovar_se_preciso()
                r["documentos"] += 1
                try:
                    _ler_um(doc, pedir, buscar, ritmo, roda, sobra, vigia, relogio, recusas, r)
                except leitor.FonteRecusou as erro:
                    r["documentos"] -= 1   # o portal não o entregou: ele não foi lido
                    if not _segue_depois_da_recusa(doc, erro, pedir, recusas, r):
                        raise
                except TempoAcabou:
                    r["documentos"] -= 1   # o arquivo fica na fila, para a rodada seguinte
                    r["parou_por"] = "tempo"
                    break
                except TetoDePaginas as erro:
                    r["documentos"] -= 1
                    if r["paginas_com_ocr"] == 0:   # nem numa rodada inteira ele cabe
                        _concluir(pedir, doc, "sem_leitor", f"passa do teto de {teto_de_paginas} paginas por rodada ({erro})")
                        r["sem_leitor"] += 1
                        r["documentos"] += 1
                        continue
                    r["parou_por"] = "teto_de_paginas"
                    break
        if r["parou_por"] != "tempo":
            _retomar(pedir, buscar, ritmo, roda, vigia, lambda: relogio() + MARGEM_DO_ARQUIVO_S < fim, vistos, recusas, r)
    except leitor.FonteRecusou as erro:
        r["parou_por"] = "recusa"
        r["recusa"] = para_o_log(erro)[:300]
    finally:
        try:
            trava.soltar()
        except Exception as erro:  # noqa: BLE001 - a trava vence sozinha, e soltar não pode esconder o resultado
            print(para_o_log(f"[leitura-de-imagem] a trava nao foi solta ({type(erro).__name__}): vence sozinha"), file=sys.stderr, flush=True)
    return r


def ligada(ambiente: Mapping[str, str] | None = None) -> bool:
    return (os.environ if ambiente is None else ambiente).get(CHAVE_LIGADA) == "1"


def main(argv: list[str] | None = None, ambiente: Mapping[str, str] | None = None) -> int:
    ambiente = os.environ if ambiente is None else ambiente
    if not ligada(ambiente):
        print(para_o_log(json.dumps({"leitura_de_imagem": "desligada", "motivo": f"{CHAVE_LIGADA} nao e 1: nada foi baixado nem lido"})), flush=True)
        return 0
    faltam = [p for p in PROGRAMAS if shutil.which(p) is None]
    if faltam:
        print(para_o_log(json.dumps({"leitura_de_imagem": "sem_programa", "faltam": faltam})), file=sys.stderr, flush=True)
        return 2
    from contato import compras_leitor, config  # só aqui: a chave desligada não lê configuração nem abre a AWS
    cliente = compras_leitor.cliente_da_config(config.carregar("compras"))
    pedir = compras_leitor.pedir_ao_piloto(cliente["funcao_do_banco"])
    r = rodar(pedir, tempo_s=float(ambiente.get(CHAVE_TEMPO) or TEMPO_MAXIMO_S),
              teto_de_paginas=int(ambiente.get(CHAVE_TETO) or TETO_DE_PAGINAS_COM_OCR))
    print(para_o_log(json.dumps({"leitura_de_imagem": r}, ensure_ascii=False)), flush=True)
    if r["parou_por"] == "recusa":
        return 1
    return SAIDA_COM_AVISO if r["foram_para_a_lista_dos_recusados"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
