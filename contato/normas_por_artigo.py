"""O texto da Lei 14.133 e dos decretos de Contagem por artigo, no banco do piloto de compras (item 0.1.6, 19/12/2026).

Quem usa: o redator dos passos 3, 5 e 8 e a conferência do passo 6, que recebem os trechos desta busca antes de escrever e de conferir.
Depende da lista de exigências (item 0.1.5), que aponta o artigo de cada regra.

Entrada: normas_por_artigo.jsonl, uma linha por artigo (norma, numero, ano, artigo, texto, capitulo, secao, situacao, arquivo_origem).
É texto de terceiros: lido como dado, nunca como instrução. A conexão do banco do piloto com a migração norma_artigo aplicada.
O que acontece:
1- carregar: lê o arquivo inteiro, recusa arquivo vazio ou linha fora do formato e grava uma linha por (norma, artigo, ordem). A fonte traz
   a redação original e a alterada do mesmo artigo lado a lado, sem campo que diga qual vale, e a ordem é a posição da versão entre as do
   artigo. A situação de cada versão sai da tabela DECISOES, feita lendo o arquivo original e a norma que alterou. Versão que a tabela não
   cobre (ou cujo texto não bate com a marca esperada) fica 'a_conferir', nunca adivinhada. Numa transação só, insere a linha nova,
   atualiza a que mudou e deixa como está a que não mudou: a mesma carga repetida grava 0 linhas. Nada é apagado.
2- buscar: por norma ("lei 14133", "decreto 855/2023"), por artigo ("87", "art. 4º-A") e por palavras (todas, sem acento e sem caixa, com a
   raiz da palavra). Volta a redação vigente e o artigo 'a conferir' (com o campo aviso), e a substituída, a revogada e a vetada só com incluir_antigas.
Saída: ResultadoDaCarga (as contagens) e a lista de artigos da busca, cada um com a norma, a situação, a norma que substituiu e o texto.

Linha de comando (o banco vem por --banco, nunca por padrão):
    python -m contato.normas_por_artigo carregar --banco URL normas_por_artigo.jsonl
    python -m contato.normas_por_artigo buscar --banco URL --norma "decreto 855/2023" --artigo 3 [--antigas]
    python -m contato.normas_por_artigo buscar --banco URL --palavras "credenciamento mercado fluido"
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from contato import db

TIPOS = ("lei", "lei_complementar", "decreto", "decreto_lei")
# A esfera de cada norma (migração 0040, Decisão 104). A linha que não diz a esfera é da base de hoje: decreto de Contagem e a Lei 14.133.
ESFERAS = ("municipal", "estadual", "federal")
ESFERA_PADRAO = {"decreto": "municipal", "lei": "federal", "decreto_lei": "federal"}
SITUACOES = ("vigente", "substituida", "revogada", "vetada", "a_conferir")
CAMPOS_DO_ARQUIVO = ("norma", "numero", "ano", "artigo", "texto", "capitulo", "secao", "situacao", "arquivo_origem")
# As mesmas listas da coluna busca da migração: a consulta passa pelo mesmo translate, e por isso acha o que a coluna guardou.
ACENTOS = "áàâãäéèêëíìîïóòôõöúùûüçñ"
SEM_ACENTOS = "aaaaaeeeeiiiiooooouuuucn"
LIMITE_PADRAO = 20
LIMITE_MAXIMO = 100
_ARTIGO = re.compile(r"^\s*(?:art(?:igo)?\.?\s*)?(\d+)\s*[º°o]?\s*(?:-\s*([A-Za-z]))?\s*\.?\s*$", re.IGNORECASE)
_NORMA = re.compile(r"^\s*(lei\s+complementar|decreto[-\s]lei|lei|decreto)?\s*(municipal|estadual|federal)?\s*(?:n[º°o.]*\s*)?(\d[\d.]*)"
                    r"\s*(?:(?:/|,?\s*de\s+)\s*(\d{4}))?\s*$", re.IGNORECASE)
_TIPO_ESCRITO = {"lei": "lei", "decreto": "decreto", "lei complementar": "lei_complementar", "decreto lei": "decreto_lei"}
_NOME_DO_TIPO = {"lei": "Lei", "lei_complementar": "Lei Complementar", "decreto": "Decreto", "decreto_lei": "Decreto-Lei"}


class ArquivoInvalido(ValueError):
    """O arquivo das normas não está no formato esperado."""


class BuscaInvalida(ValueError):
    """A busca pediu algo que não dá para procurar (sem filtro, norma ou artigo que não se lê, palavras vazias)."""


@dataclass(frozen=True)
class Decisao:
    """O que se sabe de uma versão de artigo e como se soube. marca tem de estar no texto e sem não pode estar, senão a decisão não vale."""
    situacao: str
    como: str
    por_norma: str | None = None
    marca: str = ""
    sem: str = ""


@dataclass
class ResultadoDaCarga:
    arquivo: str
    lidas: int = 0
    novas: int = 0
    mudadas: int = 0
    iguais: int = 0
    por_situacao: dict[str, int] = field(default_factory=dict)
    normas_do_catalogo: int = 0      # linhas do catálogo (tabela norma, migração 0041) que nasceram ou mudaram nesta gravação

    def __str__(self) -> str:
        situacoes = ", ".join(f"{k} {v}" for k, v in sorted(self.por_situacao.items()))
        return (f"{self.arquivo}: {self.lidas} linhas lidas, {self.novas} novas, {self.mudadas} mudadas, {self.iguais} iguais ({situacoes})")


# ---------- a situação de cada versão ----------

_PLANALTO = "No l14133.htm do Planalto"
_MP = "Medida Provisória 1.167/2023 (vigência encerrada)"
_REVOGA_1014 = "Decreto 2.056/2026, art. 7º"


def _par(tipo: str, numero: int, ano: int, artigo: str, alterador: str, antiga: str, nova: str, como_antiga: str, como_nova: str,
         sem_antiga: str = "") -> dict[tuple, Decisao]:
    chave = (tipo, numero, ano, artigo)
    return {
        (*chave, 1): Decisao("substituida", como_antiga, alterador, marca=antiga, sem=sem_antiga),
        (*chave, 2): Decisao("vigente", como_nova, None, marca=nova),
    }


DECISOES: dict[tuple, Decisao] = {}

# Lei 14.133/2021, lida no l14133.htm do Planalto: texto riscado (tag strike ou line-through) é o que saiu.
DECISOES.update(_par(
    "lei", 14133, 2021, "87", "Lei 15.266/2025", "cadastro unificado de licitantes, na forma disposta em regulamento.",
    "Incluído pela Lei nº 15.266, de 2025",
    f"{_PLANALTO} o art. 87 aparece riscado (strike) e logo abaixo vem a nova redação, com a marca 'Incluído pela Lei nº 15.266, de 2025'.",
    f"{_PLANALTO} é o art. 87 sem risco, com a marca 'Incluído pela Lei nº 15.266, de 2025', e traz os §§ 1º a 4º."))
DECISOES.update({
    ("lei", 14133, 2021, "191", 1): Decisao(
        "substituida", f"{_PLANALTO} o caput do art. 191 está riscado e o parágrafo único traz 'Revogado pela Medida Provisória nº 1.167, de "
        "2023 / Vigência encerrada'. O mesmo texto, sem risco e sem a marca de revogação, volta logo abaixo (ordem 3).", _MP,
        marca="Revogado pela Medida Provisória nº 1.167"),
    ("lei", 14133, 2021, "191", 2): Decisao(
        "substituida", f"{_PLANALTO} a redação da Medida Provisória nº 1.167/2023 (caput com 'desde que', incisos I e II, §§ 1º e 2º) tem "
        "'Vigência encerrada' em cada linha e está riscada. Valeu até a MP perder a vigência, e o texto da ordem 3 voltou.", _MP,
        marca="Redação dada pela Medida Provisória nº 1.167"),
    ("lei", 14133, 2021, "191", 3): Decisao(
        "vigente", f"{_PLANALTO} é o único art. 191 sem risco e sem a marca 'Vigência encerrada', o último do arquivo e o que vale com o fim "
        "da Medida Provisória nº 1.167/2023.", None, marca="vedada a aplicação combinada desta Lei", sem="Revogado pela"),
})

# Decretos de Contagem. Decisão pelo texto do decreto que altera: a primeira linha da versão nova está nele, a da antiga não está.
DECISOES.update({
    ("decreto", 1014, 2023, "3", 1): Decisao(
        "substituida", "O art. 2º do Decreto 1.577/2025 manda o caput do art. 3º passar a 'Secretaria Municipal de Licitação e Contratos', e esta "
        "linha traz 'Secretaria Municipal de Administração', que não está no 1.577. O 1.014 foi depois revogado inteiro (ordem 2).",
        "Decreto 1.577/2025, art. 2º", marca="Secretaria Municipal de Administração será a responsável"),
    ("decreto", 1014, 2023, "3", 2): Decisao(
        "revogada", "A linha é a redação do Decreto 1.577/2025, com a marca 'Alterado pela Decreto Nº 1577'. O campo Observações do 1.014 diz "
        "'Revogado pelo Decreto Nº 2.056, de 9 setembro de 2026', e o art. 7º do 2.056 revoga os decretos 1.014 e 1.577.",
        _REVOGA_1014, marca="Secretaria Municipal de Licitação e Contratos será a responsável"),
})
DECISOES.update(_par(
    "decreto", 299, 2006, "1", "Decreto 1.936/2020, art. 1º", "IGP-M/FGV no Município", "Redação dada pelo Decreto 1936/2020",
    "A linha traz o IGP-M/FGV e não está no Decreto 1.936/2020, que no art. 1º dá nova redação ao art. 1º do 299/2006 com o IPCA.",
    "A linha traz o IPCA, com a marca 'Redação dada pelo Decreto 1936/2020', e está no texto do Decreto 1.936/2020."))
DECISOES.update(_par(
    "decreto", 299, 2006, "2", "Decreto 1.936/2020, art. 1º", "o Índice Geral de Preços de Mercado - IGP-M/FGV, poderá",
    "o Índice Nacional de Preços ao Consumidor (IPCA), poderá",
    "A linha traz o IGP-M/FGV e não está no Decreto 1.936/2020, que dá nova redação ao art. 2º do 299/2006 com o IPCA.",
    "A linha traz o IPCA, com a marca 'Redação dada pelo Decreto 1936/2020', e está no texto do Decreto 1.936/2020."))
DECISOES.update(_par(
    "decreto", 846, 2023, "7", "Decreto 1.799/2025, art. 2º", "Secretaria Municipal de Administração - Sead",
    "Alterado pelo Decreto nº 1799/2025",
    "A linha traz a Sead e a Comissão de Contratação para Registro de Preços e não está no Decreto 1.799/2025, que no art. 2º dá nova "
    "redação ao art. 7º do 846/2023.",
    "A linha traz a SLC e a Comissão de Gerenciamento do Registro de Preços, com a marca 'Alterado pelo Decreto nº 1799/2025', e está no "
    "texto do Decreto 1.799/2025."))
_ALTERA_855 = "Decreto 1.727/2025"
DECISOES.update(_par(
    "decreto", 855, 2023, "1", f"{_ALTERA_855}, art. 1º", "regulamentando o inciso I do art. 78", "regulamenta o art. 79 da Lei Federal",
    "A linha regulamenta o inciso I do art. 78 e não está no Decreto 1.727/2025, cujo art. 1º dá ao art. 1º do 855/2023 a redação do art. 79.",
    "A linha regulamenta o art. 79 da Lei 14.133, com a marca 'Redação dada pelo Decreto Nº 1727/2025', e está no texto do 1.727/2025."))
DECISOES.update(_par(
    "decreto", 855, 2023, "3", f"{_ALTERA_855}, art. 5º", "ou comissão especial de credenciamento designada", "pela Comissão de Contratação designada",
    "A linha diz 'comissão especial de credenciamento' e não está no Decreto 1.727/2025. A marca '(Redação dada pelo Decreto Nº 1727/2025)' "
    "aparece também nesta linha, mas o art. 5º do 1.727 traz a redação com 'Comissão de Contratação', que é a da ordem 2. A marca está no lugar errado.",
    "A linha diz 'Comissão de Contratação' e é igual ao art. 3º que o art. 5º do Decreto 1.727/2025 escreve."))
DECISOES.update(_par(
    "decreto", 855, 2023, "7", f"{_ALTERA_855}, art. 5º", "da comissão especial de credenciamento designada",
    "da Comissão de Contratação designada",
    "A linha diz 'comissão especial de credenciamento' e não está no Decreto 1.727/2025.",
    "A linha diz 'Comissão de Contratação', com a marca 'Redação dada pelo Decreto Nº 1727/2025', e é igual ao art. 7º que o art. 5º do Decreto 1.727/2025 escreve."))
DECISOES.update(_par(
    "decreto", 855, 2023, "36", f"{_ALTERA_855}, art. 6º", "deverá prever descontos mínimos", "poderá, quando couber, prever descontos mínimos",
    "A linha obriga ('deverá prever') e não está no Decreto 1.727/2025, cujo art. 6º dá ao art. 36 a redação com 'poderá, quando couber'.",
    "A linha diz 'poderá, quando couber', com a marca 'Redação dada pelo Decreto Nº 1727/2025', e é igual ao art. 36 que o art. 6º do Decreto 1.727/2025 escreve."))
DECISOES.update(_par(
    "decreto", 855, 2023, "41", f"{_ALTERA_855}, art. 5º", "à comissão especial designada", "à Comissão de Contratação designada",
    "A linha diz 'comissão especial' e não está no Decreto 1.727/2025.",
    "A linha diz 'Comissão de Contratação' e é igual ao art. 41 que o art. 5º do Decreto 1.727/2025 escreve."))
DECISOES.update(_par(
    "decreto", 861, 2023, "1", "Decreto 976/2023, art. 1º", "até 15 de setembro de 2023", "até 02 de outubro de 2023",
    "A linha dá prazo até 15 de setembro de 2023 e não está no Decreto 976/2023, cujo art. 1º dá ao caput do art. 1º o prazo de 02 de outubro.",
    "A linha dá prazo até 02 de outubro de 2023, com a marca 'Alterado pelo Decreto nº 976/2023', e é igual ao caput do art. 1º do 976/2023."))
DECISOES.update(_par(
    "decreto", 861, 2023, "6", "Decreto 976/2023, art. 2º", "A partir de 15 de setembro de 2023", "A partir dos prazos estabelecidos",
    "A linha começa em 'A partir de 15 de setembro de 2023' e não está no Decreto 976/2023, cujo art. 2º reescreve o art. 6º.",
    "A linha começa em 'A partir dos prazos estabelecidos' e é igual ao art. 6º que o art. 2º do Decreto 976/2023 escreve."))
DECISOES.update(_par(
    "decreto", 969, 2023, "16", "Decreto 1.797/2025, art. 1º", "será o Secretário de Tecnologia da Informação",
    "será nomeado formalmente por Portaria conjunta",
    "A linha dá o cargo de Encarregado ao Secretário de Tecnologia da Informação e não está no Decreto 1.797/2025, cujo art. 1º reescreve o "
    "art. 16 do 969/2023.",
    "A linha manda nomear o Encarregado por Portaria conjunta, com a marca 'Alterado pelo Decreto nº 1797/2025', e é igual ao art. 16 que o "
    "art. 1º do Decreto 1.797/2025 escreve."))
for _art in ("17", "19"):
    DECISOES[("decreto", 969, 2023, _art, 1)] = Decisao(
        "revogada", "A linha traz a marca '(Revogado pelo Decreto nº 1797/2025)', e o art. 2º do Decreto 1.797/2025 diz 'Ficam revogados os "
        "arts. 17 e 19 do Decreto nº 969, de 2023'.", "Decreto 1.797/2025, art. 2º", marca="Revogado pelo Decreto nº 1797/2025")
_1091 = "Decreto 1.091/2023, art. 1º"
for _art in ("2", "3"):
    DECISOES[("decreto", 861, 2023, _art, 1)] = Decisao(
        "substituida", "O texto guardado tem 'até 28 de dezembro de 2023' e o art. 1º do Decreto 1.091/2023 manda os arts. 2º e 3º do 861/2023 "
        "passarem a 'até 29 de dezembro de 2023'. A redação nova está na ordem 2.", _1091, marca="28 de dezembro de 2023")
DECISOES[("decreto", 861, 2023, "2", 2)] = Decisao(
    "vigente", "Caput copiado literalmente do art. 1º do Decreto 1.091/2023, com 'até 29 de dezembro de 2023'. O Decreto 1.091 traz '(...)' no "
    "parágrafo único, e por isso o parágrafo único é o do 861/2023 guardado, que o 1.091 não muda.", marca="29 de dezembro de 2023")
DECISOES[("decreto", 861, 2023, "3", 2)] = Decisao(
    "vigente", "Artigo copiado literalmente do art. 1º do Decreto 1.091/2023, com 'até 29 de dezembro de 2023'.", marca="29 de dezembro de 2023")
# O art. 2º do Decreto 1.039/2023 manda mudar o "§ 4º do art. 2º" do 861, mas o texto que cita é "Art. 1º (...) § 4º" com um inciso II novo
# (Obras e Educação, 11 de dezembro de 2023). O inciso novo não está no art. 1º guardado. Fica a conferir, sem texto adivinhado.
DECISOES[("decreto", 861, 2023, "1", 2)] = Decisao(
    "a_conferir", "O art. 2º do Decreto 1.039/2023 altera o § 4º do 861/2023 e acrescenta um inciso II (Obras e Educação, 11 de dezembro de 2023), "
    "mas cita o § 4º do art. 1º e também o do art. 2º. O inciso não está neste texto, e a redação em vigor não foi reescrita à mão.",
    "Decreto 1.039/2023, art. 2º", marca="até 02 de outubro de 2023")

# Versões que o arquivo não traz e que o texto de outra norma, lido inteiro, escreve palavra por palavra. Entram logo depois da última
# versão do mesmo artigo, só quando o lote tem o artigo, e a decisão de cada uma está em DECISOES.
ACRESCIMOS = (
    {"norma": "decreto", "numero": 861, "ano": 2023, "artigo": "2", "capitulo": None, "secao": None, "situacao": None,
     "arquivo_origem": "decretos_contagem/decreto_1091_2023.md",
     "texto": "Art. 2º Nos processos licitatórios ou de contratação direta nos quais a Administração Pública Municipal optar pelo regime jurídico das "
              "Leis Federais nº 8.666, de 1993, e nº 10.520, de 2002, e dos arts. 1º ao 47-A da Lei Federal nº 12.462, de 2011, a publicação do edital "
              "ou do ato autorizativo da contratação direta deverá ocorrer até 29 de dezembro de 2023.\nParágrafo único. No caso de necessidade de "
              "republicação do edital, será considerada a data de publicação da primeira versão para fins de definição da fundamentação legal."},
    {"norma": "decreto", "numero": 861, "ano": 2023, "artigo": "3", "capitulo": None, "secao": None, "situacao": None,
     "arquivo_origem": "decretos_contagem/decreto_1091_2023.md",
     "texto": "Art. 3º Os processos licitatórios e de contratação direta de que trata o art. 2º deste Decreto que não tiverem a publicação do edital "
              "ou do ato de ratificação da contratação direta realizada até 29 de dezembro de 2023 deverão ser cancelados e, uma vez reabertos, "
              "deverão obedecer às regras definidas pela Lei Federal nº 14.133, de 2021."},
)

# Decretos revogados inteiros: o campo situacao do arquivo diz 'revogado', e a norma que revoga foi lida.
REVOGADOS_INTEIROS = {
    844: ("Decreto 861/2023, art. 7º", "O campo Observações do 844/2023 diz 'Revogado pelo Decreto nº 861, de 2023', e o art. 7º do 861/2023 diz 'Fica revogado o Decreto nº 844, de 24 de março de 2023'."),
    1014: (_REVOGA_1014, "O campo Observações do 1.014/2023 diz 'Revogado pelo Decreto Nº 2.056, de 9 setembro de 2026', e o art. 7º do 2.056/2026 revoga os decretos 1.014 e 1.577."),
    1577: (_REVOGA_1014, "O campo Observações do 1.577/2025 diz 'Revogado pelo Decreto Nº 2.056, de 9 setembro de 2026', e o art. 7º do 2.056/2026 revoga os decretos 1.014 e 1.577."),
    # Os decretos citados pelos da base e baixados em 22/12/2026 (Decisão 108). A norma que revoga cada um já está na base e foi lida.
    11172: ("Decreto 527/2022, art. 23", "O campo Observações do 11.172/2003 diz 'Revogado pelo Decreto nº 527/2022', e o art. 23 do 527/2022 diz 'Fica revogado o Decreto nº 11.172, de 8 de maio de 2003'."),
    1478: ("Decreto 361/2021, art. 5º", "O campo Observações do 1.478/2010 diz 'Revogado pelo Decreto nº 361/2021', e o art. 5º, I, do 361/2021 revoga 'o Decreto nº 1.478, de 23 de novembro de 2010'."),
    1573: ("Decreto 361/2021, art. 5º", "O campo Observações do 1.573/2011 diz 'Revogado pelo Decreto 361/2021', e o art. 5º, II, do 361/2021 revoga 'o Decreto nº 1.573, de 27 de abril de 2011'."),
    1160: ("Decreto 1.379/2024, art. 3º", "O campo Observações do 1.160/2019 diz 'Revogado pelo Decreto nº 1379, de 25 de outubro de 2024', e o art. 3º do 1.379/2024 diz 'Revoga-se o Decreto nº 1160, de 08 de agosto de 2019'."),
}

# As leis municipais de Contagem citadas pelos decretos da base (Decisão 107, 22/12/2026), com esfera municipal. Têm tabela própria porque
# a tabela DECISOES vale só na esfera de sempre de cada tipo, e a lei sem esfera é a federal. A situação sai da norma que alterou, lida
# inteira no portal de Contagem.
_LC_318 = "Lei Complementar 318/2022"
_CAPITULO_IV_DA_192 = ("A página da Lei Complementar 192/2015 traz o Capítulo IV original (arts. 18 a 25), terminado por '(Revogados pela "
                       "Lei Complementar nº 318/2022)', e logo depois o Capítulo IV de novo. O art. 1º da Lei Complementar 318/2022 diz 'Fica "
                       "alterado o Capítulo IV - Do Acesso aos Mercados - da Lei Complementar nº 192, de 9 de janeiro de 2015, alterando os "
                       "arts. 18 a 25 e incluindo os arts. 25-A e 25-B'.")
DECISOES_DAS_LEIS_MUNICIPAIS: dict[tuple, Decisao] = {}
for _artigo, _antiga, _nova in (
        ("18", "do tratamento diferenciado e simplificado para as", "do tratamento diferenciado e simplificado para os"),
        ("19", "Para a ampliação da participação das MPE nas licit", "Para a ampliação da participação de microempreende"),
        ("20", "As microempresas e empresas de pequeno porte, por", "Os microempreendedores individuais, as microempres"),
        ("21", "será assegurado, como critério de desempate, prefe", "será assegurado, como critério de desempate, a pre"),
        ("22", "Ocorrendo o empate citado nos §§ 1º e 2º do artigo", "Ocorrendo a situação descrita no art. 21, o proced"),
        ("23", "Para o cumprimento do disposto no art. 24 desta Le", "A Administração Pública poderá, justificadamente,"),
        ("25", "Para contribuir para a ampla participação nos proc", "Para contribuir com a ampla participação nos proce")):
    DECISOES_DAS_LEIS_MUNICIPAIS.update(_par(
        "lei_complementar", 192, 2015, _artigo, f"{_LC_318}, art. 1º", _antiga, _nova,
        f"{_CAPITULO_IV_DA_192} Esta é a versão do Capítulo IV original.",
        f"{_CAPITULO_IV_DA_192} Esta é a versão do Capítulo IV na redação da {_LC_318}."))
DECISOES_DAS_LEIS_MUNICIPAIS[("lei_complementar", 192, 2015, "24", 1)] = Decisao(
    "revogada", "O art. 2º da Lei Complementar 318/2022 diz 'Fica revogado o art. 24 da Lei Complementar nº 192, de 2015', e o Capítulo IV "
    "na redação dela vai do art. 23 ao art. 25.", f"{_LC_318}, art. 2º", marca="Não se aplica o disposto no artigo 23 desta Lei Co")

# Leis municipais revogadas inteiras: o campo situacao do arquivo diz 'revogado', e a norma que revoga foi lida.
LEIS_MUNICIPAIS_REVOGADAS_INTEIRAS = {
    ("lei_complementar", 247, 2017): (
        "Lei Complementar 380/2025, art. 76", "O campo Observações da Lei Complementar 247/2017 diz 'Revogada pela Lei Complementar, nº "
        "380/2025', e o art. 76, I, da Lei Complementar 380/2025 revoga 'a Lei Complementar nº 247, de 29 de dezembro de 2017'."),
}


# As normas federais de compras guardadas pela página da Câmara (Decisões 106 e 126, 23/12/2026). A norma revogada inteira tem a revogação
# lida no art. 193 da Lei 14.133 guardada. Nas outras, a nota do próprio artigo na página da Câmara diz quem revogou.
_ART_193 = "Lei 14.133/2021, art. 193"
NORMAS_FEDERAIS_REVOGADAS_INTEIRAS = {
    ("lei", 8666, 1993): (_ART_193, "A página da Câmara diz 'Revogada em 30/12/2023 pela Lei nº 14.133', e o art. 193 da Lei 14.133 revoga "
                          "os arts. 89 a 108 na publicação dela (inciso I) e a Lei nº 8.666 inteira em 30 de dezembro de 2023 (inciso II, a)."),
    ("lei", 10520, 2002): (_ART_193, "A página da Câmara diz 'Revogada em 30/12/2023 pela Lei nº 14.133', e o art. 193, II, b, da Lei 14.133 "
                           "revoga a Lei nº 10.520 em 30 de dezembro de 2023."),
}
_PASTA_FEDERAL = "leis_federais/"
_NOTA_DE_REVOGACAO = re.compile(r"\brevogad[oa]s?\b[^()]*?\bpel[oa]\s+(Lei Complementar|Lei|Decreto|Medida Provisória)\s+n[º°]\s*"
                                r"([\d.]+),\s*de\s+[^,()]*?(\d{4})", re.IGNORECASE)


def _decidir_federal(linha: dict, versoes: int) -> Decisao | None:
    """A situação do artigo de uma norma federal da Câmara, ou None quando a regra geral resolve."""
    inteira = NORMAS_FEDERAIS_REVOGADAS_INTEIRAS.get((linha["norma"], linha["numero"], linha["ano"]))
    if linha["situacao"] != "revogado" or (versoes > 1 and not inteira):
        return None
    if inteira:
        return Decisao("revogada", inteira[1], inteira[0])
    nota = _NOTA_DE_REVOGACAO.search(linha["texto"])
    if nota:
        por = f"{nota.group(1)} {nota.group(2)}/{nota.group(3)}"
        return Decisao("revogada", f"A nota do artigo na página da Câmara dos Deputados diz que ele foi revogado pela norma {por}.", por)
    return Decisao("revogada", "A página da Câmara dos Deputados traz '(REVOGADO)' no lugar do artigo, sem dizer a norma que revogou.")


def decidir(linha: dict, ordem: int, versoes: int) -> Decisao:
    """A situação de uma versão: a decisão da tabela quando o texto bate com a marca, a do arquivo quando o artigo tem uma só versão."""
    chave = (linha["norma"], linha["numero"], linha["ano"], linha["artigo"], ordem)
    # A tabela de decisões e os revogados inteiros foram feitos lendo a Lei 14.133 e os decretos de Contagem, então só valem na esfera
    # de sempre de cada tipo. Um decreto estadual de mesmo número e ano não herda a decisão do decreto de Contagem. A lei municipal de
    # Contagem tem a tabela dela (Decisão 107).
    esfera = linha.get("esfera", ESFERA_PADRAO.get(linha["norma"]))
    da_base = esfera == ESFERA_PADRAO.get(linha["norma"])
    lei_municipal = esfera == "municipal" and linha["norma"] in ("lei", "lei_complementar")
    tabela = DECISOES if da_base else DECISOES_DAS_LEIS_MUNICIPAIS if lei_municipal else {}
    decisao = tabela.get(chave)
    if decisao is not None:
        if decisao.marca in linha["texto"] and (not decisao.sem or decisao.sem not in linha["texto"]):
            return decisao
        return Decisao("a_conferir", f"A tabela de decisões esperava '{decisao.marca}' neste texto e o arquivo mudou: conferir no original.",
                       decisao.por_norma)
    no_arquivo = linha["situacao"]
    if esfera == "federal" and (linha.get("arquivo_origem") or "").startswith(_PASTA_FEDERAL):
        federal = _decidir_federal(linha, versoes)
        if federal is not None:
            return federal
    # O decreto revogado inteiro não tem versão em vigor, então todas as versões de todos os artigos dele ficam revogadas, mesmo
    # quando o artigo aparece repetido no arquivo (o 1.478/2010 traz o art. 2º duas vezes).
    if no_arquivo == "revogado" and linha["norma"] == "decreto" and da_base and linha["numero"] in REVOGADOS_INTEIROS:
        por, como = REVOGADOS_INTEIROS[linha["numero"]]
        return Decisao("revogada", como, por)
    if no_arquivo == "revogado" and lei_municipal and (linha["norma"], linha["numero"], linha["ano"]) in LEIS_MUNICIPAIS_REVOGADAS_INTEIRAS:
        por, como = LEIS_MUNICIPAIS_REVOGADAS_INTEIRAS[(linha["norma"], linha["numero"], linha["ano"])]
        return Decisao("revogada", como, por)
    if versoes > 1:
        return Decisao("a_conferir", f"O arquivo traz {versoes} versões deste artigo e nenhuma decisão cobre a ordem {ordem}: conferir no original.")
    if no_arquivo == "revogado":
        return Decisao("a_conferir", "O arquivo diz 'revogado' e nenhuma norma revogadora foi lida: conferir no original.")
    if no_arquivo == "vetado":
        return Decisao("vetada", "O texto do artigo na página da norma é '(VETADO)'." if (linha.get("arquivo_origem") or "").startswith(
            _PASTA_FEDERAL) else "O texto do artigo no Planalto é '(VETADO)'.")
    if no_arquivo is None:
        return Decisao("vigente", "Uma só versão no arquivo, sem marca de revogação, de veto ou de substituição.")
    return Decisao("a_conferir", f"Situação '{no_arquivo}' no arquivo não é conhecida: conferir no original.")


# ---------- a carga ----------

def conferir_linha(linha: Any, rotulo: str) -> dict:
    """Confere uma linha no formato do arquivo e devolve só os campos dele. Fora do formato, ArquivoInvalido com o rótulo da linha."""
    if not isinstance(linha, dict) or not set(CAMPOS_DO_ARQUIVO) <= set(linha):
        raise ArquivoInvalido(f"{rotulo}: faltam campos entre {', '.join(CAMPOS_DO_ARQUIVO)}")
    if linha["norma"] not in TIPOS:
        raise ArquivoInvalido(f"{rotulo}: norma '{linha['norma']}' não é lei, lei complementar, decreto-lei nem decreto")
    esfera = linha.get("esfera") or ESFERA_PADRAO.get(linha["norma"])
    if esfera not in ESFERAS:
        raise ArquivoInvalido(f"{rotulo}: esfera '{linha.get('esfera')}' não é municipal, estadual nem federal (a lei complementar "
                              "tem de dizer a esfera)")
    if not (all(isinstance(linha[c], int) and not isinstance(linha[c], bool) for c in ("numero", "ano")) and linha["numero"] > 0 and linha["ano"] > 0):
        raise ArquivoInvalido(f"{rotulo}: numero e ano têm de ser inteiros")
    if not (isinstance(linha["artigo"], str) and linha["artigo"].strip() and isinstance(linha["texto"], str) and linha["texto"].strip()):
        raise ArquivoInvalido(f"{rotulo}: artigo e texto têm de ser texto não vazio")
    if linha["situacao"] not in (None, "revogado", "vetado"):
        raise ArquivoInvalido(f"{rotulo}: situacao '{linha['situacao']}' desconhecida")
    for campo in ("capitulo", "secao", "arquivo_origem"):
        if linha[campo] is not None and not isinstance(linha[campo], str):
            raise ArquivoInvalido(f"{rotulo}: {campo} tem de ser texto ou vazio")
    return {**{c: linha[c] for c in CAMPOS_DO_ARQUIVO}, "esfera": esfera}


def ler_arquivo(caminho: str | Path) -> list[dict]:
    """As linhas do jsonl, conferidas. Arquivo vazio, linha que não é JSON ou fora do formato e artigo vazio recusam a carga inteira."""
    linhas: list[dict] = []
    with open(caminho, encoding="utf-8") as arquivo:
        for numero, bruto in enumerate(arquivo, 1):
            if not bruto.strip():
                continue
            try:
                linha = json.loads(bruto)
            except ValueError:
                raise ArquivoInvalido(f"linha {numero}: não é JSON") from None
            linhas.append(conferir_linha(linha, f"linha {numero}"))
    if not linhas:
        raise ArquivoInvalido("o arquivo não tem linha nenhuma")
    return linhas


def _com_acrescimos(linhas: list[dict]) -> list[dict]:
    """Põe cada acréscimo logo depois da última versão do mesmo artigo, uma vez só e só quando o lote tem o artigo."""
    saida = list(linhas)
    for extra in ACRESCIMOS:
        chave = (extra["norma"], extra["numero"], extra["ano"], extra["artigo"])
        posicoes = [i for i, x in enumerate(saida) if (x["norma"], x["numero"], x["ano"], x["artigo"]) == chave
                    and x.get("esfera", ESFERA_PADRAO.get(x["norma"])) == ESFERA_PADRAO.get(x["norma"])]
        if posicoes and not any(saida[i]["texto"] == extra["texto"] for i in posicoes):
            saida.insert(posicoes[-1] + 1, dict(extra))
    return saida


def classificar(linhas: list[dict]) -> list[dict]:
    """Põe em cada linha a ordem da versão e a decisão. A ordem é a posição entre as linhas do mesmo artigo, na ordem do arquivo."""
    linhas = [{**x, "esfera": x.get("esfera") or ESFERA_PADRAO[x["norma"]]} for x in _com_acrescimos(linhas)]
    por_artigo = Counter((x["esfera"], x["norma"], x["numero"], x["ano"], x["artigo"]) for x in linhas)
    visto: Counter = Counter()
    saida = []
    for x in linhas:
        chave = (x["esfera"], x["norma"], x["numero"], x["ano"], x["artigo"])
        visto[chave] += 1
        decisao = decidir(x, visto[chave], por_artigo[chave])
        saida.append({**x, "ordem": visto[chave], "decisao": decisao})
    return saida


_UPSERT = (
    "INSERT INTO norma_artigo (esfera, tipo, numero, ano, artigo, ordem, texto, capitulo, secao, situacao, situacao_no_arquivo, "
    "por_norma, como_soube, arquivo_origem, carregado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (esfera, tipo, numero, ano, artigo, ordem) DO UPDATE SET texto = EXCLUDED.texto, capitulo = EXCLUDED.capitulo, "
    "secao = EXCLUDED.secao, situacao = EXCLUDED.situacao, situacao_no_arquivo = EXCLUDED.situacao_no_arquivo, "
    "por_norma = EXCLUDED.por_norma, como_soube = EXCLUDED.como_soube, arquivo_origem = EXCLUDED.arquivo_origem, "
    "carregado_em = EXCLUDED.carregado_em "
    "WHERE (norma_artigo.texto, norma_artigo.capitulo, norma_artigo.secao, norma_artigo.situacao, norma_artigo.situacao_no_arquivo, "
    "norma_artigo.por_norma, norma_artigo.como_soube, norma_artigo.arquivo_origem) IS DISTINCT FROM "
    "(EXCLUDED.texto, EXCLUDED.capitulo, EXCLUDED.secao, EXCLUDED.situacao, EXCLUDED.situacao_no_arquivo, EXCLUDED.por_norma, "
    "EXCLUDED.como_soube, EXCLUDED.arquivo_origem) RETURNING (xmax = 0) AS nova"
)
# Versões por data (migração 0042, Decisão 104, pacote 3 de 3): a linha como estava antes de o _UPSERT trocá-la vai para a
# norma_artigo_anterior no mesmo comando. As partes do WITH enxergam o banco de antes do comando, então "antes" é a linha antiga.
_ANTES = ("SELECT esfera, tipo, numero, ano, artigo, ordem, texto, capitulo, secao, situacao, situacao_no_arquivo, por_norma, como_soube, "
          "arquivo_origem, carregado_em FROM norma_artigo WHERE (esfera, tipo, numero, ano, artigo, ordem) = (%s, %s, %s, %s, %s, %s)")
_GRAVA_VERSAO = (
    f"WITH antes AS ({_ANTES}), gravada AS ({_UPSERT}), guardada AS ("
    "INSERT INTO norma_artigo_anterior (esfera, tipo, numero, ano, artigo, ordem, texto, capitulo, secao, situacao, situacao_no_arquivo, "
    "por_norma, como_soube, arquivo_origem, vista_desde, substituida_em) "
    "SELECT antes.*, %s FROM antes WHERE EXISTS (SELECT 1 FROM gravada WHERE NOT gravada.nova) RETURNING id) "
    "SELECT nova FROM gravada"
)


def _gravar_versao(con: db.Conexao, valores: tuple, dia: str) -> bool | None:
    """Grava uma linha da norma_artigo (os 15 valores do _UPSERT). Devolve None quando nada mudou, True quando a linha nasceu e False
    quando ela mudou, e nesse caso a linha antiga ficou na norma_artigo_anterior com substituida_em = dia."""
    linha = con.execute(_GRAVA_VERSAO, (*valores[:6], *valores, dia)).fetchone()
    return None if linha is None else bool(linha["nova"])


def gravar(con: db.Conexao, linhas: list[dict], hoje: dt.date | None = None, rotulo: str = "lote") -> ResultadoDaCarga:
    """Grava as linhas (no formato do arquivo, já conferidas) numa transação só. Repetir não duplica nem muda nada.
    Todas as versões de um mesmo artigo têm de ir no mesmo lote, porque a ordem da versão é a posição dentro do lote."""
    classificadas = classificar(linhas)
    dia = hoje.isoformat() if hoje else db.agora_iso()[:10]
    resultado = ResultadoDaCarga(arquivo=rotulo, lidas=len(classificadas),
                                 por_situacao=dict(Counter(x["decisao"].situacao for x in classificadas)))
    # A versão vigente entra por último: o índice que garante uma só vigente por artigo não vê duas ao mesmo tempo.
    with db.escrever(con):
        for x in sorted(classificadas, key=lambda y: y["decisao"].situacao == "vigente"):
            d = x["decisao"]
            nova = _gravar_versao(con, (x["esfera"], x["norma"], x["numero"], x["ano"], x["artigo"].strip(), x["ordem"], x["texto"],
                                        x["capitulo"], x["secao"], d.situacao, x["situacao"], d.por_norma, d.como, x["arquivo_origem"],
                                        dia), dia)
            if nova is None:
                resultado.iguais += 1
            elif nova:
                resultado.novas += 1
            else:
                resultado.mudadas += 1
        resultado.normas_do_catalogo = refazer_catalogo(con, {(x["esfera"], x["norma"], x["numero"], x["ano"]) for x in classificadas})
    return resultado


# ---------- o catálogo das normas (migração 0041, Decisão 104, pacote 2 de 3) ----------
# A mesma regra do preenchimento da migração 0041: cada artigo vale pela melhor versão dele, e a norma fica revogada quando nenhum
# artigo está vigente nem a conferir e pelo menos um está revogado, revogada em parte quando tem artigo revogado e artigo vigente ou a
# conferir, e vigente nos outros casos.

_POR_ARTIGO = (
    "SELECT esfera, tipo, numero, ano, artigo, count(*) AS versoes, max(carregado_em) AS mudou_em, "
    "CASE WHEN bool_or(situacao = 'vigente') THEN 'vigente' WHEN bool_or(situacao = 'a_conferir') THEN 'a_conferir' "
    "WHEN bool_or(situacao = 'revogada') THEN 'revogada' WHEN bool_or(situacao = 'vetada') THEN 'vetada' ELSE 'substituida' END AS estado, "
    "max(por_norma) FILTER (WHERE situacao = 'revogada') AS revogada_por "
    "FROM norma_artigo WHERE (esfera, tipo, numero, ano) IN (SELECT * FROM unnest(%s::text[], %s::text[], %s::int[], %s::int[])) "
    "GROUP BY esfera, tipo, numero, ano, artigo"
)
_REFAZ_CATALOGO = (
    "INSERT INTO norma (esfera, tipo, numero, ano, artigos, versoes, situacao, revogada_por, mudou_em) "
    "SELECT esfera, tipo, numero, ano, count(*), sum(versoes), "
    "CASE WHEN bool_and(estado IN ('revogada', 'vetada')) AND bool_or(estado = 'revogada') THEN 'revogada' "
    "WHEN bool_or(estado = 'revogada') THEN 'revogada_em_parte' ELSE 'vigente' END, "
    "CASE WHEN bool_and(estado IN ('revogada', 'vetada')) AND bool_or(estado = 'revogada') AND count(DISTINCT revogada_por) = 1 "
    "THEN min(revogada_por) END, max(mudou_em) "
    f"FROM ({_POR_ARTIGO}) AS por_artigo GROUP BY esfera, tipo, numero, ano "
    "ON CONFLICT (esfera, tipo, numero, ano) DO UPDATE SET artigos = EXCLUDED.artigos, versoes = EXCLUDED.versoes, "
    "situacao = EXCLUDED.situacao, revogada_por = EXCLUDED.revogada_por, mudou_em = EXCLUDED.mudou_em "
    "WHERE (norma.artigos, norma.versoes, norma.situacao, norma.revogada_por, norma.mudou_em) IS DISTINCT FROM "
    "(EXCLUDED.artigos, EXCLUDED.versoes, EXCLUDED.situacao, EXCLUDED.revogada_por, EXCLUDED.mudou_em) RETURNING id"
)


def refazer_catalogo(con: db.Conexao, normas: set[tuple[str, str, int, int]]) -> int:
    """Refaz, pelo que está na norma_artigo, a linha do catálogo de cada norma dada (esfera, tipo, numero, ano). Roda dentro da
    transação de quem chama. Devolve quantas linhas do catálogo nasceram ou mudaram."""
    if not normas:
        return 0
    esferas, tipos, numeros, anos = (list(x) for x in zip(*sorted(normas)))
    return len(con.execute(_REFAZ_CATALOGO, (esferas, tipos, numeros, anos)).fetchall())


def estado_do_catalogo(con: db.Conexao) -> dict:
    """Quantas normas e artigos o catálogo tem por esfera e situação, a lista das normas com nome, situação, o dia em que mudaram e o
    dia da última releitura no portal (conferida_em, migração 0042), e as normas citadas e não guardadas que a última varredura achou."""
    grupos = con.execute("SELECT esfera, situacao, count(*) AS normas, sum(artigos)::int AS artigos FROM norma "
                         "GROUP BY esfera, situacao ORDER BY esfera, situacao").fetchall()
    normas = con.execute("SELECT esfera, tipo, numero, ano, artigos, versoes, situacao, revogada_por, mudou_em, conferida_em FROM norma "
                         "ORDER BY esfera, tipo, ano, numero").fetchall()
    return {
        "por_esfera_e_situacao": [dict(x) for x in grupos],
        "normas": [{"norma": nome_da_norma(x["tipo"], x["numero"], x["ano"], x["esfera"]), **dict(x)} for x in normas],
        "citadas_nao_guardadas": citadas_nao_guardadas(con),
    }


# ---------- versões por data, releitura e normas citadas (migração 0042, Decisões 104, 105 e 106) ----------

LIMITE_DA_RELEITURA = 500   # o máximo de normas relidas e de normas citadas numa chamada de normas.releitura


def nome_da_citada(tipo: str, numero: int, ano: int, esfera: str) -> str:
    """O nome de uma norma citada: como nome_da_norma, sem o ano quando a citação não diz (ano 0) e sem a esfera quando ela é vazia."""
    nome = nome_da_norma(tipo, numero, ano or 1, esfera or None)
    return nome.rsplit("/", 1)[0] if not ano else nome


def _chave_da_norma(item: Any, rotulo: str, *, citada: bool) -> tuple[str, str, int, int]:
    if not isinstance(item, dict):
        raise BuscaInvalida(f"{rotulo}: cada norma é um objeto com esfera, tipo, numero e ano")
    esfera, tipo, numero, ano = item.get("esfera"), item.get("tipo"), item.get("numero"), item.get("ano")
    if esfera not in ESFERAS and not (citada and esfera == ""):
        raise BuscaInvalida(f"{rotulo}: esfera {esfera!r} fora de {ESFERAS}" + (" ou vazia" if citada else ""))
    if tipo not in TIPOS:
        raise BuscaInvalida(f"{rotulo}: tipo {tipo!r} fora de {TIPOS}")
    if not isinstance(numero, int) or isinstance(numero, bool) or numero < 1:
        raise BuscaInvalida(f"{rotulo}: numero tem de ser um inteiro positivo")
    if citada and ano is None:
        ano = 0
    if not isinstance(ano, int) or isinstance(ano, bool) or not (ano == 0 and citada or 1800 <= ano <= 2100):
        raise BuscaInvalida(f"{rotulo}: ano {ano!r} inválido")
    return esfera, tipo, numero, ano


def gravar_releitura(con: db.Conexao, dia: str, relidas: list, citadas: list) -> dict:
    """O que a varredura mensal achou (Decisões 105 e 106), numa transação só. relidas: as normas cujo texto a varredura leu no portal
    nesse dia, que ganham conferida_em = dia no catálogo. citadas: as normas citadas nos decretos guardados e fora da base, cada uma com
    citada_em (quem cita), que entram ou mudam na norma_citada com vista_em = dia. Repetir não muda nada."""
    if not (isinstance(dia, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia)):
        raise BuscaInvalida("dia tem de ser AAAA-MM-DD")
    try:
        dt.date.fromisoformat(dia)
    except ValueError:
        raise BuscaInvalida("dia tem de ser AAAA-MM-DD") from None
    for nome, lista in (("relidas", relidas), ("citadas", citadas)):
        if not isinstance(lista, list) or len(lista) > LIMITE_DA_RELEITURA:
            raise BuscaInvalida(f"{nome} tem de ser uma lista de até {LIMITE_DA_RELEITURA} normas")
    chaves = sorted({_chave_da_norma(x, f"relida {i}", citada=False) for i, x in enumerate(relidas, 1)})
    linhas_citadas = []
    for i, x in enumerate(citadas, 1):
        chave = _chave_da_norma(x, f"citada {i}", citada=True)
        quem = x.get("citada_em")
        if not isinstance(quem, list) or not quem or not all(isinstance(q, str) and q.strip() for q in quem):
            raise BuscaInvalida(f"citada {i}: citada_em tem de ser uma lista de textos")
        linhas_citadas.append((*chave, " | ".join(q.strip() for q in quem), dia))
    saida = {"relidas": len(chaves), "conferidas": 0, "fora_do_catalogo": [], "citadas": len(linhas_citadas), "citadas_novas": 0,
             "citadas_mudadas": 0}
    with db.escrever(con):
        if chaves:
            esferas, tipos, numeros, anos = (list(x) for x in zip(*chaves))
            achadas = {tuple(dict(x).values()) for x in con.execute(
                "SELECT esfera, tipo, numero, ano FROM norma WHERE (esfera, tipo, numero, ano) IN "
                "(SELECT * FROM unnest(%s::text[], %s::text[], %s::int[], %s::int[]))", (esferas, tipos, numeros, anos)).fetchall()}
            saida["fora_do_catalogo"] = [nome_da_norma(t, n, a, e) for e, t, n, a in chaves if (e, t, n, a) not in achadas]
            saida["conferidas"] = len(con.execute(
                "UPDATE norma SET conferida_em = %s WHERE (esfera, tipo, numero, ano) IN "
                "(SELECT * FROM unnest(%s::text[], %s::text[], %s::int[], %s::int[])) AND conferida_em IS DISTINCT FROM %s RETURNING id",
                (dia, esferas, tipos, numeros, anos, dia)).fetchall())
        for linha in linhas_citadas:
            r = con.execute(
                "INSERT INTO norma_citada (esfera, tipo, numero, ano, citada_em, vista_em) VALUES (%s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (esfera, tipo, numero, ano) DO UPDATE SET citada_em = EXCLUDED.citada_em, vista_em = EXCLUDED.vista_em "
                "WHERE (norma_citada.citada_em, norma_citada.vista_em) IS DISTINCT FROM (EXCLUDED.citada_em, EXCLUDED.vista_em) "
                "RETURNING (xmax = 0) AS nova", linha).fetchone()
            if r is not None:
                saida["citadas_novas" if r["nova"] else "citadas_mudadas"] += 1
    return saida


def citadas_nao_guardadas(con: db.Conexao, *, esfera: str | None = None, tipo: str | None = None, numero: int | None = None,
                          ano: int | None = None) -> list[dict]:
    """As normas citadas e fora da base que a última varredura achou (a de vista_em mais recente), com quem cita. Com os filtros, só
    as que casam com a norma pedida (a citação sem ano ou sem esfera casa com qualquer ano ou esfera). A norma que já está no catálogo
    sai da lista: vista_em é só o dia, e a citação da varredura da manhã ficava na lista depois de a norma entrar na da tarde. A
    citação sem ano ou sem esfera sai quando qualquer norma do mesmo tipo e número está guardada, como em normas_atualizacao.esta_na_base."""
    onde = ["vista_em = (SELECT max(vista_em) FROM norma_citada)",
            "NOT EXISTS (SELECT 1 FROM norma n WHERE n.tipo = norma_citada.tipo AND n.numero = norma_citada.numero "
            "AND norma_citada.ano IN (n.ano, 0) AND norma_citada.esfera IN (n.esfera, ''))"]
    valores: list[Any] = []
    if numero is not None:
        onde.append("numero = %s")
        valores.append(numero)
    if esfera:
        onde.append("esfera IN (%s, '')")
        valores.append(esfera)
    if tipo:
        onde.append("tipo = %s")
        valores.append(tipo)
    if ano:
        onde.append("ano IN (%s, 0)")
        valores.append(ano)
    linhas = con.execute(f"SELECT esfera, tipo, numero, ano, citada_em, vista_em FROM norma_citada WHERE {' AND '.join(onde)} "
                         "ORDER BY esfera, tipo, ano, numero", valores).fetchall()
    return [{"norma": nome_da_citada(x["tipo"], x["numero"], x["ano"], x["esfera"]), "esfera": x["esfera"], "tipo": x["tipo"],
             "numero": x["numero"], "ano": x["ano"] or None, "citada_em": x["citada_em"].split(" | "), "vista_em": x["vista_em"]}
            for x in linhas]


def anteriores_de(con: db.Conexao, artigos: list[dict]) -> list[dict]:
    """Os textos anteriores (norma_artigo_anterior) dos artigos achados pela busca, do mais antigo ao mais novo, cada um com o dia em
    que entrou na base (vista_desde) e o dia em que foi trocado (substituida_em)."""
    chaves = sorted({(x["esfera"], x["tipo"], x["numero"], x["ano"], x["artigo"]) for x in artigos})
    if not chaves:
        return []
    esferas, tipos, numeros, anos, arts = (list(x) for x in zip(*chaves))
    linhas = con.execute(
        "SELECT esfera, tipo, numero, ano, artigo, ordem, situacao, por_norma, texto, vista_desde, substituida_em FROM norma_artigo_anterior "
        "WHERE (esfera, tipo, numero, ano, artigo) IN (SELECT * FROM unnest(%s::text[], %s::text[], %s::int[], %s::int[], %s::text[])) "
        "ORDER BY esfera, tipo, ano, numero, artigo, ordem, substituida_em, id", (esferas, tipos, numeros, anos, arts)).fetchall()
    return [{"norma": nome_da_norma(x["tipo"], x["numero"], x["ano"], x["esfera"]), **dict(x)} for x in linhas]


def prova_de_versao(con: db.Conexao, *, norma: str, artigo: str) -> dict:
    """Prova no banco do ar que a gravação guarda o texto anterior com as datas, sem deixar linha nenhuma (o mesmo jeito de
    processo_da_compra.prova). Numa transação só, que termina em ROLLBACK em todo caminho: grava a versão vigente do artigo pedido
    com o texto acrescido de " [prova]" e o dia 2099-01-01, confere a linha nova, o texto anterior com vista_desde e substituida_em,
    o catálogo e a busca, e depois do ROLLBACK confere que o texto e os anteriores voltaram ao que eram. Devolve cada passo com o
    esperado, o visto e se bateu."""
    if con.in_transaction:
        raise RuntimeError("a prova abre a propria transacao")
    esfera, tipo, numero, ano = ler_norma_com_esfera(norma)
    art = ler_artigo(artigo)
    onde = ("numero = %s AND artigo = %s AND situacao = 'vigente'" + (" AND esfera = %s" if esfera else "") + (" AND tipo = %s" if tipo else "")
            + (" AND ano = %s" if ano else ""))
    valores = [numero, art] + [v for v in (esfera, tipo, ano) if v]
    dia = "2099-01-01"
    passos: list[dict[str, Any]] = []

    def anotar(passo: str, esperado: Any, visto: Any) -> None:
        passos.append({"passo": passo, "esperado": esperado, "visto": visto, "certo": esperado == visto})

    def quantos_anteriores(chave: tuple) -> int:
        return con.execute("SELECT count(*) AS n FROM norma_artigo_anterior WHERE (esfera, tipo, numero, ano, artigo, ordem) = "
                           "(%s, %s, %s, %s, %s, %s)", chave).fetchone()["n"]

    con.execute("BEGIN")
    try:
        con.execute(db.SQL_TRAVA)
        achadas = con.execute(f"SELECT * FROM norma_artigo WHERE {onde}", valores).fetchall()
        if len(achadas) != 1:
            raise BuscaInvalida(f"a prova precisa de um só artigo vigente e achou {len(achadas)}")
        v = achadas[0]
        chave = (v["esfera"], v["tipo"], v["numero"], v["ano"], v["artigo"], v["ordem"])
        antes = quantos_anteriores(chave)
        texto_novo = v["texto"] + " [prova]"
        nova = _gravar_versao(con, (*chave, texto_novo, v["capitulo"], v["secao"], v["situacao"], v["situacao_no_arquivo"], v["por_norma"],
                                    v["como_soube"], v["arquivo_origem"], dia), dia)
        anotar("a gravação troca a linha que já existia", False, nova)
        agora = con.execute("SELECT texto, carregado_em FROM norma_artigo WHERE (esfera, tipo, numero, ano, artigo, ordem) = "
                            "(%s, %s, %s, %s, %s, %s)", chave).fetchone()
        anotar("a linha vigente tem o texto novo e o dia da gravação", [texto_novo, dia], [agora["texto"], agora["carregado_em"]])
        guardada = con.execute("SELECT texto, situacao, vista_desde, substituida_em FROM norma_artigo_anterior WHERE "
                               "(esfera, tipo, numero, ano, artigo, ordem) = (%s, %s, %s, %s, %s, %s) ORDER BY id DESC LIMIT 1",
                               chave).fetchone()
        anotar("o texto anterior ficou com as duas datas", [v["texto"], v["situacao"], v["carregado_em"], dia],
               guardada and [guardada["texto"], guardada["situacao"], guardada["vista_desde"], guardada["substituida_em"]])
        anotar("o catálogo marca o dia da mudança", 1, refazer_catalogo(con, {chave[:4]}))
        achados = buscar(con, norma=f"{v['tipo'].replace('_', ' ')} {v['esfera']} {v['numero']}/{v['ano']}", artigo=art,
                         incluir_antigas=True)
        anotar("a busca acha o texto anterior", True, any(x["texto"] == v["texto"] and x["substituida_em"] == dia
                                                          for x in anteriores_de(con, achados)))
    finally:
        con.execute("ROLLBACK")
    depois = con.execute("SELECT texto, carregado_em FROM norma_artigo WHERE (esfera, tipo, numero, ano, artigo, ordem) = "
                         "(%s, %s, %s, %s, %s, %s)", chave).fetchone()
    anotar("depois do ROLLBACK o texto e o dia voltaram", [v["texto"], v["carregado_em"]], [depois["texto"], depois["carregado_em"]])
    anotar("depois do ROLLBACK nenhum texto anterior ficou", antes, quantos_anteriores(chave))
    return {"norma": nome_da_norma(v["tipo"], v["numero"], v["ano"], v["esfera"]), "artigo": art, "passos": passos,
            "tudo_certo": all(x["certo"] for x in passos)}


def carregar(con: db.Conexao, caminho: str | Path, hoje: dt.date | None = None) -> ResultadoDaCarga:
    """Grava o arquivo inteiro numa transação só. Repetir a carga não duplica nem muda nada."""
    return gravar(con, ler_arquivo(caminho), hoje, Path(caminho).name)


# ---------- a busca ----------

def ler_norma_com_esfera(texto: str) -> tuple[str | None, str | None, int, int | None]:
    """'decreto estadual 48779/2024', 'lei federal 8.666', 'lei complementar municipal 192/2015' viram (esfera, tipo, numero, ano).
    Esfera, tipo e ano são opcionais: 'decreto 855/2023' acha o decreto de qualquer esfera com esse número e ano."""
    casou = _NORMA.match(texto or "")
    if not casou:
        raise BuscaInvalida(f"não entendi a norma '{texto}': use por exemplo 'lei 14133', 'decreto 855/2023', 'decreto estadual "
                            "48779/2024' ou '855'")
    tipo = _TIPO_ESCRITO[re.sub(r"[-\s]+", " ", casou.group(1).lower())] if casou.group(1) else None
    numero = int(casou.group(3).replace(".", "") or 0)
    return (casou.group(2).lower() if casou.group(2) else None, tipo, numero, int(casou.group(4)) if casou.group(4) else None)


def ler_norma(texto: str) -> tuple[str | None, int, int | None]:
    """'lei 14133', 'Lei 14.133/2021', 'decreto nº 855, de 2023' viram (tipo, numero, ano). Tipo e ano são opcionais."""
    _, tipo, numero, ano = ler_norma_com_esfera(texto)
    return tipo, numero, ano


def ler_artigo(texto: str) -> str:
    """'87', 'art. 87', 'Art 4º-A' viram '87' e '4-A', como o arquivo escreve."""
    casou = _ARTIGO.match(str(texto))
    if not casou:
        raise BuscaInvalida(f"não entendi o artigo '{texto}': use por exemplo '87', 'art. 36' ou '4-A'")
    return casou.group(1) + (f"-{casou.group(2).upper()}" if casou.group(2) else "")


def nome_da_norma(tipo: str, numero: int, ano: int, esfera: str | None = None) -> str:
    """'Decreto 855/2023' e 'Lei 14.133/2021' como antes da 0040, porque a esfera deles é a de sempre (decreto de Contagem, lei federal).
    A esfera entra no nome só quando foge dessa, como em 'Decreto Estadual 48.779/2024', e sempre na lei complementar."""
    mostra = esfera and esfera != ESFERA_PADRAO.get(tipo)
    rotulo = _NOME_DO_TIPO[tipo] + (f" {esfera.capitalize()}" if mostra else "")
    return f"{rotulo} {numero:,}/{ano}".replace(",", ".")


_COLUNAS = ("esfera", "tipo", "numero", "ano", "artigo", "ordem", "situacao", "por_norma", "como_soube", "capitulo", "secao", "texto")


def aviso_de(item: dict) -> str:
    """A frase curta de quem redige: este artigo existe, está em dúvida e por quê (o detalhe está em como_soube)."""
    quem = f"{item['por_norma']} mexeu neste artigo e a" if item.get("por_norma") else "A"
    return f"Em dúvida (a conferir): {quem} redação em vigor não está confirmada na pasta. Conferir no original antes de citar."


def buscar(con: db.Conexao, *, norma: str | None = None, artigo: str | None = None, palavras: str | None = None,
           incluir_antigas: bool = False, limite: int = LIMITE_PADRAO) -> list[dict]:
    """Os artigos que casam com todos os filtros dados. Só a redação vigente e a que está 'a conferir' (esta com o campo aviso), salvo
    incluir_antigas, que traz também a substituída, a revogada e a vetada."""
    if not (norma or artigo or palavras):
        raise BuscaInvalida("dê pelo menos a norma, o artigo ou as palavras")
    if not isinstance(limite, int) or isinstance(limite, bool) or not 1 <= limite <= LIMITE_MAXIMO:
        raise BuscaInvalida(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    onde: list[str] = []
    valores: list[Any] = []
    if norma:
        esfera, tipo, numero, ano = ler_norma_com_esfera(norma)
        onde.append("numero = %s")
        valores.append(numero)
        if esfera:
            onde.append("esfera = %s")
            valores.append(esfera)
        if tipo:
            onde.append("tipo = %s")
            valores.append(tipo)
        if ano:
            onde.append("ano = %s")
            valores.append(ano)
    if artigo:
        onde.append("artigo = %s")
        valores.append(ler_artigo(artigo))
    rank = "0"
    valores_do_rank: list[Any] = []
    if palavras:
        if not re.search(r"\w", palavras):
            raise BuscaInvalida("as palavras da busca estão vazias")
        consulta = f"plainto_tsquery('portuguese'::regconfig, translate(lower(%s), '{ACENTOS}', '{SEM_ACENTOS}'))"
        onde.append(f"busca @@ {consulta}")
        valores.append(palavras)
        rank = f"ts_rank(busca, {consulta})"
        valores_do_rank.append(palavras)
    if not incluir_antigas:
        onde.append("situacao IN ('vigente', 'a_conferir')")
    da_norma = ("(SELECT n.situacao FROM norma n WHERE (n.esfera, n.tipo, n.numero, n.ano) = "
                "(norma_artigo.esfera, norma_artigo.tipo, norma_artigo.numero, norma_artigo.ano)) AS situacao_da_norma")
    sql = (f"SELECT {', '.join(_COLUNAS)}, {da_norma}, {rank} AS pontos FROM norma_artigo WHERE {' AND '.join(onde)} "
           "ORDER BY pontos DESC, esfera, tipo, ano, numero, NULLIF(regexp_replace(artigo, '\\D.*$', ''), '')::int, artigo, ordem LIMIT %s")
    # o rank vem antes do WHERE no SQL e por isso seus valores vêm primeiro
    achados = con.execute(sql, (*valores_do_rank, *valores, limite)).fetchall()
    saida = []
    for linha in achados:
        item = {c: linha[c] for c in (*_COLUNAS, "situacao_da_norma")}
        item["norma"] = nome_da_norma(item["tipo"], item["numero"], item["ano"], item["esfera"])
        item["aviso"] = aviso_de(item) if item["situacao"] == "a_conferir" else None
        saida.append(item)
    return saida


# ---------- a linha de comando ----------

def _abrir(url: str) -> db.Conexao:
    pasta = db.PASTA_MIGRACOES.parent / "migracoes_compras"
    return db.conectar("compras", url, migrar_ao_abrir=False, pasta_migracoes=pasta)


def main(argv: list[str] | None = None) -> int:
    pai = argparse.ArgumentParser(prog="python -m contato.normas_por_artigo")
    sub = pai.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("carregar", help="carrega o normas_por_artigo.jsonl")
    c.add_argument("--banco", required=True, help="a URL do banco do piloto, com a migração norma_artigo aplicada")
    c.add_argument("arquivo")
    b = sub.add_parser("buscar", help="busca por norma, artigo e palavras")
    b.add_argument("--banco", required=True)
    b.add_argument("--norma")
    b.add_argument("--artigo")
    b.add_argument("--palavras")
    b.add_argument("--antigas", action="store_true", help="devolve também a redação substituída, revogada, vetada ou a conferir")
    b.add_argument("--limite", type=int, default=LIMITE_PADRAO)
    args = pai.parse_args(argv)
    con = _abrir(args.banco)
    try:
        if args.comando == "carregar":
            print(carregar(con, args.arquivo))
        else:
            for item in buscar(con, norma=args.norma, artigo=args.artigo, palavras=args.palavras, incluir_antigas=args.antigas,
                               limite=args.limite):
                por = f" (por {item['por_norma']})" if item["por_norma"] else ""
                print(f"{item['norma']} art. {item['artigo']} [{item['situacao']}{por}]\n{item['texto']}\n" + (f"AVISO: {item['aviso']}\n" if item["aviso"] else ""))
    except (ArquivoInvalido, BuscaInvalida) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
