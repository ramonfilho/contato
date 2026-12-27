"""Separa o texto do PDF de uma compra em partes (passo 0, item 0.1.3 do fluxo da compra, 19/12/2026).

Entrada: o texto de UM arquivo da compra, com as páginas separadas por \\f. É a mesma forma em que o leitor do PNCP guarda o texto
(contato/referencia_ao_plano.py, texto_do_pdf) e em que a migração 0013 o grava em texto_do_documento_da_compra.texto.
O que acontece:
1- O texto vira linhas, sem o cabeçalho e o rodapé que se repetem, e cada linha em que um documento pode começar vira uma borda possível
   (contato/bordas_do_documento.py): o título, a numeração que volta ao 1, o contador de páginas, a página que vem depois das assinaturas e o alto de
   cada página.
2- Cada trecho entre duas bordas tem os assuntos de que trata (contato/assuntos_do_documento.py), tirados do que a Lei 14.133 manda cada documento trazer.
3- O programa escolhe, para o arquivo inteiro, os cortes de menor custo. Um trecho custa quando traz assunto estranho ao tipo dele, quando falta assunto do
   tipo, quando começa numa borda fraca e quando tem dentro dele uma borda forte. O título só ajuda a achar a borda, porque cada órgão o escreve de um jeito.
4- A parte escolhida é "segura" quando nada nela pede dúvida, e "duvidosa", com o motivo, nos outros casos. Só a segura chega ao redator, que escreve o documento
   de compra novo. É duvidosa a folha de rosto, a que trata de poucos assuntos do tipo, a que tem página sem texto no corpo, a do arquivo publicado pela metade,
   a segunda cópia do mesmo documento e a última de um texto cortado no teto do banco.
Saída: lista de Parte (tipo, pagina_inicial, pagina_final contadas de 1, título como está no documento, separacao e o motivo da dúvida). As partes cobrem o arquivo
inteiro, em ordem. A que começa no meio de uma página traz só o texto dela, e o que vem antes fica com a parte anterior.
Nada aqui chama rede, banco ou modelo: é texto entrando e lista saindo.

Versão 4 (25/12/2026). Até a versão 3 a parte era reconhecida pela forma do título, e duas conferências seguidas acharam formas que a regra não conhecia. A medida
passou a ser o gabarito das compras, conferido por três leituras que não usam estas regras e, onde elas divergiam, a olho
(tests/fixtures/separacao_das_compras/, medido por scripts/gabarito_da_separacao.py).
O que é só de um arquivo antigo não vira regra: fica na lista de contato/correcao_das_partes.py, com as páginas conferidas a olho.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace

from contato.assuntos_do_documento import (ANEXO, ATA_DE_REGISTRO_DE_PRECOS, COM_ASSUNTOS, EDITAL, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, NAO_IDENTIFICADA,
                                           TERMO_DE_REFERENCIA, TIPO_DO_ASSUNTO, TIPOS_DO_CORTE, assuntos_de, custos, dobra, fala_de_si_como_edital,
                                           objeto_no_arquivo, quantos_proprios)
from contato.bordas_do_documento import LETRAS_DA_FOLHA_DE_ROSTO, Borda, Leitura, bordas_de

CONTRATO = "contrato"   # o contrato assinado de um órgão (a busca fora de Contagem, 19/12/2026). A separação nunca produz este tipo.
TIPOS = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO, MINUTA_DE_CONTRATO, ATA_DE_REGISTRO_DE_PRECOS, CONTRATO, ANEXO, NAO_IDENTIFICADA)
PRINCIPAIS = (EDITAL, TERMO_DE_REFERENCIA, ESTUDO_TECNICO)   # os que o redator lê
_NOMES = {EDITAL: "edital", TERMO_DE_REFERENCIA: "termo de referência", ESTUDO_TECNICO: "estudo técnico", MINUTA_DE_CONTRATO: "contrato", ATA_DE_REGISTRO_DE_PRECOS: "ata de registro de preços"}

VERSAO_DA_REGRA = "4"            # sobe quando uma regra de separação muda: o banco guarda a versão que separou cada documento

SEGURA = "segura"
DUVIDOSA = "duvidosa"

CARACTERES_DE_PAGINA_SEM_TEXTO = 40
# O que faz a parte valer. Na base de 24/12/2026 o menor edital, termo ou estudo de verdade tem 4.760 letras, e a maior folha de rosto ou anexo sozinho com o nome de um
# deles tem 1.442. O edital trata de 7 ou mais dos 13 assuntos dele em 197 de cada 198 modelos, e o termo e o estudo com título podem ser curtos.
MINIMO_DE_LETRAS = 2_500
MINIMO_DE_ASSUNTOS = {EDITAL: 6, TERMO_DE_REFERENCIA: 3, ESTUDO_TECNICO: 4, MINUTA_DE_CONTRATO: 4, ATA_DE_REGISTRO_DE_PRECOS: 4}
SEMELHANCA_DA_COPIA = 0.8        # a fração das palavras que duas partes do mesmo tipo têm em comum para uma ser a cópia da outra
# Quanto do objeto da compra o arquivo tem de trazer para ser dela: mais que esta fração das palavras próprias do objeto. Quem chama diz a fração.
FRACAO_DO_OBJETO = 1 / 3         # as compras de Contagem, que têm a lista de correções para o que a regra errar
# As compras de outros órgãos não têm a lista, e o arquivo trocado é raro (1 em 99 no grupo de 25/12/2026). A exigência menor barra menos documento certo: 4 de 149 em vez de 8 na
# medida da entrega ao redator (contato/entrega_do_edital_de_fora.py), e 4 de 270 em vez de 6 no gabarito. De cada 100 trocados ela pega 91 ou 92, em vez de 94 a 96.
FRACAO_DO_OBJETO_DE_FORA = 1 / 4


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


def paginas_do_texto(texto: str) -> list[str]:
    """As páginas do texto, separadas por \\f. O \\f final (que o pdfminer e o pdftotext deixam) não vira página vazia."""
    paginas = texto.split("\f")
    if len(paginas) > 1 and not paginas[-1].strip():
        paginas.pop()
    return paginas


_LIXO_DE_FONTE = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\ufffd]|\(cid:\d+\)")
FRACAO_DE_LIXO_DA_PAGINA_ILEGIVEL = 0.02


def pagina_ilegivel(pagina: str) -> bool:
    """A página cujo texto é lixo: o PDF com fonte sem mapa de caracteres (Type 3) devolve símbolos de controle e "(cid:N)" no lugar das letras.
    Na base e nas compras de outros órgãos medidas em 25/12/2026 as páginas ruins têm 4% ou mais deles. As que têm até 1% só perderam uma ligadura ("des(cid:415)nados")
    e se leem."""
    sem_espaco = re.sub(r"\s", "", pagina)
    return len(sem_espaco) >= CARACTERES_DE_PAGINA_SEM_TEXTO and len(_LIXO_DE_FONTE.findall(pagina)) / len(sem_espaco) >= FRACAO_DE_LIXO_DA_PAGINA_ILEGIVEL


def _pagina_sem_texto(pagina: str) -> bool:
    return len(re.sub(r"\s", "", pagina)) < CARACTERES_DE_PAGINA_SEM_TEXTO or pagina_ilegivel(pagina)


# ---------- o corte de menor custo

# Os custos ficam na escala dos assuntos: um assunto que quase nenhum documento do tipo traz custa 1,4.
CUSTO_DE_CADA_DOCUMENTO = 1.5
FORCA_DA_BORDA_CERTA = 6.0         # a borda com menos força que esta custa a diferença
MAIOR_FORCA = 8.0
CUSTO_DO_MEIO_DA_PAGINA = 1.0
CUSTO_DO_TITULO_DE_OUTRO_DOCUMENTO = 5.0   # o termo que começa num título de edital
CUSTO_DO_TITULO_QUE_NAO_BATE = 3.0         # o termo que começa no título de um modelo, e o modelo que começa no título de um termo
CUSTO_DE_REPETIR_O_TIPO = 3.0              # dois editais seguidos no mesmo arquivo são raros
CUSTO_DO_DOCUMENTO_CURTO = 2.0
CUSTO_DE_NAO_IDENTIFICAR = 1.0
# Quanto da força pesa quando a borda fica dentro de um documento, em vez de abrir outro
PESO_DO_TITULO_PRINCIPAL = 1.4             # o título forte de um edital, termo, estudo, contrato ou ata
PESO_DA_BORDA_SEM_NOME = 0.6
PESO_ENTRE_ANEXOS = 0.35
PESO_DA_CAPA_DO_EDITAL = 0.3               # o título do edital abaixo da capa dele
ASSUNTOS_DE_UM_DOCUMENTO_INTEIRO = {EDITAL: 6, TERMO_DE_REFERENCIA: 5, ESTUDO_TECNICO: 5, MINUTA_DE_CONTRATO: 5, ATA_DE_REGISTRO_DE_PRECOS: 4, ANEXO: 0, NAO_IDENTIFICADA: 0}
FORCA_DO_TITULO = 5.0                      # a do título em maiúsculas no alto da página
LETRAS_POR_ASSUNTO = 1_500                 # do documento curto se espera um assunto próprio a cada tantas letras
MAXIMO_QUE_FALTA_COM_TITULO = 2.0          # quando o título diz o tipo, a falta de assunto próprio pesa no máximo isto


@dataclass(slots=True)
class _Trecho:
    """Um pedaço do arquivo, da borda `de` até antes da borda `ate`, com o tipo que o corte escolheu."""
    tipo: str
    de: int
    ate: int
    assuntos: int
    letras: int


def _custo_de_ficar_dentro(borda: Borda, tipo: str) -> float:
    """O custo de um documento do tipo dado ter a borda dentro dele."""
    forca = min(borda.forca, MAIOR_FORCA)
    if forca <= 0 or borda.dono == tipo and borda.tipo not in COM_ASSUNTOS:
        return 0.0                 # "ANEXO I DO TERMO DE REFERÊNCIA" fica dentro do termo
    if borda.tipo == tipo:
        return 0.0 if tipo in COM_ASSUNTOS else forca * PESO_ENTRE_ANEXOS
    if tipo not in COM_ASSUNTOS:
        return forca if borda.tipo in COM_ASSUNTOS else forca * PESO_ENTRE_ANEXOS
    if borda.tipo is None:
        return forca if borda.na_secao_1 else forca * PESO_DA_BORDA_SEM_NOME
    return forca * PESO_DO_TITULO_PRINCIPAL if borda.tipo in COM_ASSUNTOS and borda.forca >= 5 else forca


def _custo_de_comecar(borda: Borda, tipo: str, primeira: bool) -> float:
    """O custo de um documento do tipo dado começar na borda."""
    custo = 0.0 if primeira else CUSTO_DE_CADA_DOCUMENTO + max(0.0, FORCA_DA_BORDA_CERTA - borda.forca) + (0.0 if borda.no_alto else CUSTO_DO_MEIO_DA_PAGINA)
    if borda.tipo and borda.forca > 0 and borda.tipo != tipo:
        if borda.tipo in COM_ASSUNTOS:
            custo += CUSTO_DO_TITULO_DE_OUTRO_DOCUMENTO if tipo in COM_ASSUNTOS else CUSTO_DO_TITULO_QUE_NAO_BATE
        elif tipo in COM_ASSUNTOS:
            custo += CUSTO_DO_TITULO_QUE_NAO_BATE
    return custo + (CUSTO_DE_NAO_IDENTIFICAR if tipo == NAO_IDENTIFICADA else 0.0)


def _corta(leitura: Leitura, bordas: list[Borda]) -> tuple[list[_Trecho], list[int]]:
    """Os trechos que explicam o arquivo com o menor custo, e as letras de cada borda até a seguinte. A conta anda da primeira borda à última: o melhor corte até cada
    borda, para cada tipo de documento que acaba nela, sai dos melhores cortes até as bordas de antes."""
    tipos, total = range(len(TIPOS_DO_CORTE)), len(bordas)
    custo_do_assunto = custos()
    fins = [borda.linha for borda in bordas[1:]] + [len(leitura.linhas)]
    dobrados = [" ".join(leitura.dobradas[borda.linha:fim]) for borda, fim in zip(bordas, fins, strict=True)]
    assuntos, letras = [assuntos_de(d) for d in dobrados], [len(d) for d in dobrados]
    # a soma, até cada borda, do custo de as bordas de antes ficarem dentro de um documento do tipo
    dentro = [[0.0] * (total + 1) for _ in tipos]
    for t in tipos:
        for j, borda in enumerate(bordas):
            dentro[t][j + 1] = dentro[t][j] + _custo_de_ficar_dentro(borda, TIPOS_DO_CORTE[t])
    melhor = [[float("inf")] * len(tipos) for _ in range(total + 1)]
    veio_de: list[list[tuple | None]] = [[None] * len(tipos) for _ in range(total + 1)]
    precisa = [ASSUNTOS_DE_UM_DOCUMENTO_INTEIRO[tipo] for tipo in TIPOS_DO_CORTE]
    for i, borda in enumerate(bordas):
        outro_documento = borda.na_secao_1 or borda.recontagem       # aqui dois documentos seguidos do mesmo tipo são possíveis
        comeco, anterior = [], []
        for t in tipos:
            custo, q = 0.0, -1
            if i > 0:
                custo, q = min((melhor[i][x] + (CUSTO_DE_REPETIR_O_TIPO if x == t and TIPOS_DO_CORTE[t] in COM_ASSUNTOS and not outro_documento else 0.0), x) for x in tipos)
            comeco.append(custo + _custo_de_comecar(borda, TIPOS_DO_CORTE[t], i == 0))
            anterior.append(q)
        titulo_diz = [borda.tipo == tipo and borda.forca > 0 for tipo in TIPOS_DO_CORTE]
        achados, estranho, proprios, titulo_abaixo, soma_de_letras = 0, [0.0] * len(tipos), [0] * len(tipos), [0.0] * len(tipos), 0
        for j in range(i, total):
            seguinte = bordas[j]
            if j > i and seguinte.tipo in COM_ASSUNTOS and seguinte.dono is None:
                t = TIPOS_DO_CORTE.index(seguinte.tipo)
                if not titulo_diz[t]:       # o título do tipo está abaixo do começo do trecho: o documento começa ali, e não aqui
                    peso = PESO_DA_CAPA_DO_EDITAL if seguinte.tipo == EDITAL and i == 0 else 1.0
                    titulo_abaixo[t] = max(titulo_abaixo[t], min(seguinte.forca, MAIOR_FORCA) * peso)
            novos = assuntos[j] & ~achados
            achados |= novos
            while novos:
                a = novos.bit_length() - 1
                novos ^= 1 << a
                proprios[TIPO_DO_ASSUNTO[a]] += 1
                for t in tipos:
                    estranho[t] += custo_do_assunto[t][a]
            soma_de_letras += letras[j]
            esperados, chegada, origem = soma_de_letras / LETRAS_POR_ASSUNTO, melhor[j + 1], veio_de[j + 1]
            for t in tipos:
                falta = max(0.0, min(precisa[t], esperados) - proprios[t])
                if titulo_diz[t]:
                    falta = min(falta, MAXIMO_QUE_FALTA_COM_TITULO)
                custo = comeco[t] + estranho[t] + falta + titulo_abaixo[t] + dentro[t][j + 1] - dentro[t][i + 1]
                if soma_de_letras < MINIMO_DE_LETRAS and TIPOS_DO_CORTE[t] in COM_ASSUNTOS:
                    custo += CUSTO_DO_DOCUMENTO_CURTO
                if custo < chegada[t]:
                    chegada[t] = custo
                    origem[t] = (i, anterior[t], achados, soma_de_letras)
    trechos, j, t = [], total, min(tipos, key=lambda x: melhor[total][x])
    while j > 0:
        i, q, achados, soma_de_letras = veio_de[j][t]
        trechos.append(_Trecho(TIPOS_DO_CORTE[t], i, j, achados, soma_de_letras))
        j, t = i, q
    return _separa_os_dois_do_mesmo_tipo(leitura, bordas, trechos[::-1]), letras


_PALAVRA = re.compile(r"[a-z]{4,}")


def _sao_copias(umas: set[str], outras: set[str]) -> bool:
    return bool(umas) and len(umas.intersection(outras)) >= SEMELHANCA_DA_COPIA * len(umas.union(outras))


def _separa_os_dois_do_mesmo_tipo(leitura: Leitura, bordas: list[Borda], trechos: list[_Trecho]) -> list[_Trecho]:
    """Dois documentos do mesmo tipo em seguida saem do corte como um só, porque os assuntos são os mesmos. Eles são partidos onde a numeração volta ao 1, quando o texto se repete
    (é a segunda cópia) ou quando há ali o título do tipo e os dois lados são documentos inteiros (o estudo de cada órgão que participa da compra). O edital fica de fora da segunda
    conta: o de obras de Contagem abre com um quadro-resumo de quatro páginas, que fala de todos os assuntos e traz o título outra vez no fim."""
    linhas = [borda.linha for borda in bordas] + [len(leitura.linhas)]

    def texto(de: int, ate: int) -> str:
        return " ".join(leitura.dobradas[linhas[de]:linhas[ate]])

    def sao_dois(trecho: _Trecho, q: int) -> bool:
        antes, depois = texto(trecho.de, q), texto(q, trecho.ate)
        if _sao_copias(set(_PALAVRA.findall(antes)), set(_PALAVRA.findall(depois))):
            return True
        inteiro = ASSUNTOS_DE_UM_DOCUMENTO_INTEIRO[trecho.tipo]
        return (trecho.tipo != "edital" and bordas[q].tipo == trecho.tipo and bordas[q].forca >= FORCA_DO_TITULO and bordas[q].no_alto and bordas[q].dono is None
                and all(quantos_proprios(assuntos_de(lado), trecho.tipo) >= inteiro for lado in (antes, depois)))

    prontos: list[_Trecho] = []
    for trecho in trechos:
        onde = next((q for q in range(trecho.de + 1, trecho.ate) if trecho.tipo in PRINCIPAIS and bordas[q].na_secao_1 and sao_dois(trecho, q)), None)
        if onde is None:
            prontos.append(trecho)
        else:
            prontos.extend(_Trecho(trecho.tipo, de, ate, assuntos_de(texto(de, ate)), len(texto(de, ate))) for de, ate in ((trecho.de, onde), (onde, trecho.ate)))
    return prontos


# ---------- o que faz a parte duvidosa

def _paginas_que_faltam_no_corpo(paginas: list[str], leitura: Leitura, parte: Parte) -> list[int]:
    """As páginas sem texto legível que tiram um pedaço do documento: depois delas a numeração das seções segue a de antes. A folha de rosto só com o título, a folha em branco do
    fim e a página de um anexo, depois das assinaturas, não tiram."""
    primeira, ultima = parte.pagina_inicial, parte.pagina_final
    faltam = [n for n in range(primeira, ultima + 1) if _pagina_sem_texto(paginas[n - 1])]
    if ultima > primeira and faltam and faltam[0] == primeira and parte.titulo and parte.comeca_em is None:
        faltam = faltam[1:]
    if not faltam or faltam[0] == ultima > primeira:
        return []
    da_parte = [(leitura.pagina_de[k] + 1, secao) for k, secao in enumerate(leitura.secoes) if secao and primeira <= leitura.pagina_de[k] + 1 <= ultima]
    antes, depois = [s for pagina, s in da_parte if pagina < faltam[0]], [s for pagina, s in da_parte if pagina > faltam[0]]
    if antes and not depois and _esta_assinada(leitura, max(primeira, faltam[0] - 3), faltam[0] - 1):
        return []
    if not antes or not depois:
        return faltam
    ate_ali, salto = max(antes[-12:]), 3 + 3 * len(faltam)       # em cada página que falta podem caber umas três seções
    segue = sum(1 for a, b in zip(depois[:12], depois[1:12]) if ate_ali < a < b and b[0] - ate_ali[0] <= salto and a[0] >= 2)
    return faltam if segue >= 2 else []


def _esta_assinada(leitura: Leitura, de: int, ate: int) -> bool:
    """As páginas de `de` a `ate`, contadas de 1, trazem as assinaturas."""
    linhas = [k for pagina in range(de - 1, ate) if pagina in leitura.inicio for k in (leitura.inicio[pagina], leitura.fim[pagina])]
    return bool(linhas) and leitura.esta_assinado(linhas[0], linhas[-1])


def _acaba_antes(leitura: Leitura, parte: Parte) -> str | None:
    """O arquivo foi publicado pela metade: o contador da última página diz que faltam duas ou mais, e as assinaturas não chegaram."""
    if parte.pagina_final != leitura.numero_de_paginas:
        return None
    onde = next((i for i in range(parte.pagina_final - 1, parte.pagina_inicial - 2, -1) if leitura.contadores[i]), None)
    if onde is None:
        return None
    numero, total = leitura.contadores[onde][0] + parte.pagina_final - 1 - onde, leitura.contadores[onde][1]
    if total - numero < 2 or _esta_assinada(leitura, max(parte.pagina_inicial, parte.pagina_final - 1), parte.pagina_final):
        return None
    return f"o arquivo publicado acaba na página {numero} de {total}"


def _duvidas(paginas: list[str], leitura: Leitura, bordas: list[Borda], trecho: _Trecho, parte: Parte, letras: list[int]) -> list[str]:
    """Por que a parte não pode ser dada como segura. Lista vazia é a parte segura."""
    borda, tipo = bordas[trecho.de], trecho.tipo
    if tipo == NAO_IDENTIFICADA:
        ilegiveis = [n for n in range(parte.pagina_inicial, parte.pagina_final + 1) if _pagina_sem_texto(paginas[n - 1])]
        return ["nem o título nem os assuntos dizem que documento é", *([_sem_texto(ilegiveis)] if ilegiveis else [])]
    titulo_diz, duvidas = borda.tipo == tipo, []
    if tipo in PRINCIPAIS:
        # as letras do documento até o primeiro anexo dele
        anexo = next((q for q in range(trecho.de + 1, trecho.ate) if bordas[q].sinal == "anexo" and bordas[q].forca >= 5 and bordas[q].tipo != tipo), trecho.ate)
        corpo = sum(letras[trecho.de:anexo])
        if corpo < MINIMO_DE_LETRAS:
            duvidas.append(f"a parte é só a folha de rosto ou um texto curto demais: tem {corpo} letras")
        if tipo == EDITAL and not fala_de_si_como_edital(trecho.assuntos):
            duvidas.append("o texto não fala de si como edital: pode ser errata, ratificação, ata da sessão ou outro documento que cita o número da compra")
    elif tipo != ANEXO and trecho.letras <= LETRAS_DA_FOLHA_DE_ROSTO:
        duvidas.append(f"a parte é só a folha de rosto: tem {trecho.letras} letras")
    if tipo in MINIMO_DE_ASSUNTOS and not (titulo_diz and tipo != EDITAL and borda.forca >= 3):
        proprios = quantos_proprios(trecho.assuntos, tipo)
        if proprios < MINIMO_DE_ASSUNTOS[tipo] - (1 if titulo_diz else 0):
            duvidas.append(f"o texto trata de {proprios} dos assuntos de um documento deste tipo ({_NOMES[tipo]}), e isso é pouco")
    faltam = _paginas_que_faltam_no_corpo(paginas, leitura, parte)
    if faltam:
        duvidas.append(_sem_texto(faltam))
    pela_metade = _acaba_antes(leitura, parte) if tipo in PRINCIPAIS else None
    return duvidas + ([pela_metade] if pela_metade else [])


def _sem_texto(paginas: list[int]) -> str:
    return f"{len(paginas)} página(s) sem texto legível (escaneada sem leitura ou fonte sem mapa de caracteres), a primeira é a {paginas[0]}"


def _marca_as_copias(partes: list[Parte], texto: str) -> list[Parte]:
    """A parte principal que repete o texto de outra do mesmo tipo no mesmo arquivo é a segunda cópia dela, e só a primeira vale."""
    vistas: list[tuple[Parte, set[str]]] = []
    prontas = []
    for parte in partes:
        if parte.tipo in PRINCIPAIS and parte.separacao == SEGURA and sum(p.tipo == parte.tipo for p in partes) > 1:
            palavras = set(_PALAVRA.findall(dobra(texto_da_parte(texto, parte))))
            igual = next((outra for outra, dela in vistas if outra.tipo == parte.tipo and _sao_copias(palavras, dela)), None)
            vistas.append((parte, palavras))
            if igual:
                parte = replace(parte, separacao=DUVIDOSA, motivo=f"é outra cópia da parte que começa na página {igual.pagina_inicial}")
        prontas.append(parte)
    return prontas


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
    leitura = Leitura(paginas)
    bordas = bordas_de(leitura)
    if not bordas:      # nenhuma linha com três letras: é imagem sem leitura
        return [Parte(NAO_IDENTIFICADA, 1, len(paginas), None, DUVIDOSA, f"{len(paginas)} página(s) sem texto legível")]
    trechos, letras = _corta(leitura, bordas)
    partes: list[Parte] = []
    for ordem, trecho in enumerate(trechos):
        borda = bordas[trecho.de]
        inicial = borda.pagina + 1 if ordem else 1
        comeca_em, seguinte = partes[-1].acaba_em if partes else None, bordas[trecho.ate] if trecho.ate < len(bordas) else None
        divide = seguinte is not None and (seguinte.corta or seguinte.pagina + 1 == inicial)
        if trecho.tipo == ANEXO and borda.tipo != ANEXO:
            trecho.tipo = NAO_IDENTIFICADA     # sem título, o que não é edital, termo, estudo, contrato nem ata pode ser qualquer papel do processo
        parte = Parte(trecho.tipo, inicial, len(paginas) if seguinte is None else seguinte.pagina + 1 if divide else max(inicial, seguinte.pagina), borda.titulo, SEGURA, None,
                      comeca_em, leitura.lugares[seguinte.linha] if divide else None)
        duvidas = _duvidas(paginas, leitura, bordas, trecho, parte, letras)
        if cortado and seguinte is None:
            duvidas.append("o texto do arquivo foi cortado no teto do banco, e o fim desta parte ficou de fora")
        partes.append(replace(parte, separacao=DUVIDOSA, motivo="; ".join(duvidas)) if duvidas else parte)
    return _marca_as_copias(partes, texto)


def esta_inteiro(tipo: str, texto: str) -> bool:
    """O texto de uma parte segura é o documento inteiro: trata dos assuntos dele e começa na seção 1. O termo de uma folha e a parte que só repete um pedaço
    do documento não passam. Vale para os três tipos de PRINCIPAIS."""
    leitura = Leitura(paginas_do_texto(texto))
    primeira = next((secao for secao in leitura.secoes if secao), None)
    return quantos_proprios(assuntos_de(" ".join(leitura.dobradas)), tipo) >= ASSUNTOS_DE_UM_DOCUMENTO_INTEIRO[tipo] and (primeira is None or primeira[0] == 1)


def de_outra_compra(objeto: str | None, texto: str, fracao: float = FRACAO_DO_OBJETO) -> str | None:
    """O motivo da dúvida quando o arquivo não fala do objeto da compra, ou None. Ele fala quando um trecho curto traz mais que a `fracao` das palavras raras do objeto: um terço em
    Contagem, e FRACAO_DO_OBJETO_DE_FORA na compra de outro órgão. Sem objeto, ou com um objeto só de palavras comuns, não há o que conferir."""
    juntas, raras = objeto_no_arquivo(objeto, texto) if len(texto) >= MINIMO_DE_LETRAS else (0, 0)      # o arquivo curto pode não dizer o objeto
    if not raras or juntas > raras * fracao:
        return None
    return f"o arquivo parece ser de outra compra: traz {juntas} das {raras} palavras próprias do objeto desta"


def confere_com_o_objeto(partes: list[Parte], objeto: str | None, texto: str, fracao: float = FRACAO_DO_OBJETO) -> list[Parte]:
    """Nenhuma parte do arquivo de outra compra é segura."""
    motivo = de_outra_compra(objeto, texto, fracao) if any(p.separacao == SEGURA for p in partes) else None
    return partes if motivo is None else [replace(p, separacao=DUVIDOSA, motivo=motivo) if p.separacao == SEGURA else p for p in partes]


def texto_da_parte(texto: str, parte: Parte) -> str:
    """O texto das páginas da parte (para a IA ler só ela). As páginas voltam separadas por \\f, como entraram, e a página dividida com a parte
    vizinha volta só com o pedaço desta."""
    paginas = paginas_do_texto(texto)[parte.pagina_inicial - 1:parte.pagina_final]
    if parte.acaba_em is not None:   # antes do corte do começo: numa parte de uma página só, os dois lugares contam da mesma página inteira
        paginas[-1] = paginas[-1][:parte.acaba_em]
    if parte.comeca_em is not None:
        paginas[0] = paginas[0][parte.comeca_em:]
    return "\f".join(paginas)
