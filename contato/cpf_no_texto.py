"""Tira o CPF que o órgão escreveu dentro do nome da empresa ou do objeto da compra e do contrato (23/12/2026).

Para que serve: nenhuma tela nem resposta do sistema de compras mostra o CPF de uma pessoa. A razão social do microempreendedor costuma
terminar com o CPF do dono, e o objeto às vezes cita o CPF de quem foi contratado.
Entrada: o texto como a fonte escreveu. Vale qualquer separador entre os grupos (ponto, traço, espaço, barra ou nenhum).
O que acontece:
- sem_cpf, para o objeto: o CPF vira "[CPF oculto]". O número com a forma ddd.ddd.ddd e mais dois dígitos sai sempre. Nas outras formas ele só
  sai quando os dígitos verificadores conferem, porque o objeto traz número de elevador, de processo e de emenda com 11 algarismos.
- nome_sem_cpf, para o nome: o número sai, com a palavra CPF que vier antes. Aqui os dígitos verificadores não contam: na amostra de
  23/12/2026 (1% dos contratos do país), todo número de 11 algarismos em nome vinha logo depois do nome de uma pessoa, até os digitados errado.
- cpf_com_bolinhas, para o trecho do edital na tela: a regra do objeto, sem mudar o tamanho do texto. O texto guardado não muda.
- cpf_mal_lido_com_bolinhas, para o texto de página escaneada: a de cima e mais o CPF que a leitura de imagem errou. Some o número logo depois da
  palavra CPF (mesmo com algarismo a menos ou letra no meio), o que sobra dele depois de letras soltas ("CPF: 123 IDA 98 22"), o de 10 a 12
  algarismos colado ao nome na assinatura digital ("JOANA:123..."), o de 11 depois do nome em maiúsculas, dois-pontos e espaço, e o que tem a
  forma de CPF com um algarismo a menos ou uma letra no fim. O CNPJ, o valor em reais, a data e o número de lei depois da palavra CPF ficam, e
  também o telefone e o processo escritos depois de dois-pontos.
- nomes_limpos, para as consultas: os nomes da tabela que mudam, para a busca e a ordem usarem o nome já limpo.
Saída: o texto sem o CPF. O CNPJ e o começo de CNPJ que abre o nome do microempreendedor ficam.
Quem usa: a aba de fornecedores, a busca geral, as compras parecidas, a base de leitura, o processo e as leituras por página.
Como se prova: tests/test_cpf_no_texto.py. Só a biblioteca padrão."""
from __future__ import annotations

import json
import re
from typing import Any

# até 3 separadores entre os grupos. A quebra de linha com o recuo da linha seguinte conta como um só. Valem também o sinal de menos, o hífen
# invisível, o espaço de largura zero, o ponto do meio e o traço baixo
ENTRE = r"(?:[^\S\n]*+\n\s*+|[\s./\-_\u00ad\u00b7\u200b\u2010-\u2015\u2212]){0,3}"
_CPF = rf"(?<!\d)\d{{3}}{ENTRE}\d{{3}}{ENTRE}\d{{3}}{ENTRE}\d{{2}}(?!\d)"
# os 11 algarismos escritos um a um, com espaço entre todos. Só somem quando os verificadores conferem
_UM_A_UM = re.compile(r"(?<!\d)(?<!\d[ .])\d(?:\s{1,60}(?:[.\-/\u2010-\u2015\u2212]\s{0,60})?\d){10}(?!\s?\d)")
_NO_OBJETO = re.compile(_CPF)
_NO_NOME = re.compile(rf"(?:\bCPF\b[\s:.\-]*(?:N[ºo°.]*)?[\s:.\-]*)?{_CPF}", re.IGNORECASE)
_FORMA_DE_CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}\D+\d{2}")
# o filtro do banco, mais largo que a regra: quem decide é nome_sem_cpf
_TALVEZ = "([0-9][^0-9]{0,3}){10}[0-9]"
OCULTO = "[CPF oculto]"
FOLGA = 24   # quem corta um trecho lê estes caracteres a mais de cada lado: o CPF partido pelo corte também é visto inteiro


def _digitos_conferem(digitos: str) -> bool:
    for n in (9, 10):
        resto = sum(int(d) * peso for d, peso in zip(digitos[:n], range(n + 1, 1, -1), strict=True)) * 10 % 11 % 10
        if resto != int(digitos[n]):
            return False
    return True


def _verificadores_conferem(achado: str) -> bool:
    digitos = re.sub(r"\D", "", achado)
    return len(set(digitos)) > 1 and _digitos_conferem(digitos)


def _e_cpf(achado: str) -> bool:
    digitos = re.sub(r"\D", "", achado)
    # todos os algarismos iguais é o espaço em branco do modelo de edital (o CNPJ de zeros), e os verificadores dele conferem
    return len(set(digitos)) > 1 and (bool(_FORMA_DE_CPF.fullmatch(achado)) or _digitos_conferem(digitos))


def sem_cpf(texto: Any) -> Any:
    """O objeto sem CPF. O que não é texto (o objeto nulo) volta como veio."""
    if not isinstance(texto, str):
        return texto
    return _NO_OBJETO.sub(lambda m: OCULTO if _e_cpf(m.group()) else m.group(), texto)


def cpf_com_bolinhas(texto: str) -> str:
    """A mesma regra do objeto, com cada algarismo do CPF trocado por uma bolinha. O tamanho do texto não muda, e por isso o lugar da palavra em
    destaque e o corte do trecho continuam valendo."""
    return _NO_OBJETO.sub(lambda m: re.sub(r"\d", "•", m.group()) if _e_cpf(m.group()) else m.group(), texto)


# a palavra CPF, também como a leitura de imagem a erra (CPE, GPF), e o que pode vir entre ela e o número
_ROTULO = re.compile(r"(?<![^\W\d_])(?:[Cc]\.?\s?[Pp]\.?\s?[Ff]|[CG]P[FE])(?![^\W\d_]| oculto\])")
_ENTRE_ROTULO_E_NUMERO = re.compile(r"(?:[^\w\n]|_|\b(?:n\.?[ºo°]?|º|sob|o|a|do|da|de|MF|CNPJ|RG|n[uú]mero|inscrit[oa])\b){0,30}", re.IGNORECASE)
_SUJEIRA = re.compile(r"(?:[\W_]{0,6}[^\W\d_]{1,4}){0,2}[\W_]{0,6}(?=\d{3})")   # palavra curta mal lida ou linha nova: só vale antes de três algarismos
_NAO_E_CPF = re.compile(r"\d{2}\.?\d{3}\.?\d{3}\s?/|\d{14}|\d{2}/\d{2}/\d{2}|\d{1,2}\.\d{3}/\d{2}"
                        r"|\d{1,4}/(?:19|20)\d{2}(?![\d./\-]|\s?\d)")   # CNPJ, data, número de lei e número com o ano
_SEPARADOR_MAL_LIDO = re.compile(r"[\W_]{0,4}(?:[^\W\d_](?![^\W\d_]))?[\W_]{0,3}(?=\d)")
_ASSINATURA = re.compile(r"([^\W\d_]{1,40}):([^\S\n]{0,3})(\d{10,12})(?!\d)")   # o certificado digital escreve sem espaço depois dos dois-pontos
_NAO_E_NOME = frozenset(["tel", "telefone", "telefones", "fone", "fax", "cel", "celular", "whatsapp", "zap", "contato", "processo", "protocolo", "sei", "contrato", "edital", "nota", "empenho", "pedido", "codigo", "código", "numero", "número", "conta", "agencia", "agência", "matricula", "matrícula", "id", "nire", "cep", "cnpj", "inscricao", "inscrição", "referencia", "referência", "fabril", "fabricante"])
_NUNCA_E_CPF = frozenset(["nire", "referencia", "referência", "fabril", "fabricante"])   # o NIRE tem 11 algarismos, e a referência do fabricante pode ter
_DE_TELEFONE = frozenset(["tel", "telefone", "telefones", "fone", "fax", "cel", "celular", "whatsapp", "zap", "contato"])
_TELEFONE = re.compile(r"[1-9][1-9]9\d{8}")   # o celular com DDD: o único telefone de 11 algarismos
_PROCESSO = re.compile(r"(?:199\d|20[0-3]\d)\d{7}|\d{7}(?:199\d|20[0-3]\d)|000\d{8}")   # com o ano no começo ou no fim, ou com zeros à esquerda
_FORMA_MAL_LIDA = re.compile(r"(?<![\d.,])(?:\d{3}[.,]\s?\d{3}[.,]\s?\d{2,3}|\d{2}[.,]\d{3}[.,]\d{3}|\d{3}[.,]\d{2}[.,]\d{3})"
                             r"\s?[\-\u2010-\u2015]\s?[\dOoIlSsBZ%]{1,2}(?!\w)")


def _fim_do_numero(texto: str, comeco: int) -> int:
    """Onde acaba o CPF mal lido que começa em `comeco`: até 11 algarismos, com até uma letra solta entre eles. Menos de três não é CPF."""
    fim, algarismos = comeco, 0
    while fim < len(texto):
        grupo = re.compile(r"\d+").match(texto, fim)
        algarismos, fim = algarismos + len(grupo.group()), grupo.end()
        entre = _SEPARADOR_MAL_LIDO.match(texto, fim)
        if algarismos >= 11 or not entre or (algarismos >= 9 and "\n" in entre.group()) or "\n\n" in entre.group():
            break
        fim = entre.end()
    return fim if algarismos >= 3 else comeco


# o que sobra do CPF depois de letras: só no campo preenchido ("CPF:"), ou quando o número já tinha começado, e sem linha em branco no meio
_CAMPO = re.compile(r"\s{0,2}[:;]")
_ENTRE_AS_SOBRAS = re.compile(r"(?!\D{0,30}\n\s*\n)\D{1,30}(?=\d)")
_OUTRO_CAMPO = re.compile(
    r"R\$|[§%]|\b(?:RG|CNPJ|CEP|CRC|CREA|CAU|OAB|CI|MASP|SSP|NIRE|UF|nasc\w*|data|dia|tel\w*|fone|fax|cel\w*|whatsapp|contato|matr[ií]c\w*|mat|processo|proc|"
    r"protocolo|preg[aã]o|edital|contrato|ata|lei|decreto|portaria|art\w*|inciso|item|itens|lote|p[aá]g\w*|fls?|folhas?|valor|total|quantidade|qtde?|"
    r"rua|av|avenida|pra[cç]a|rodovia|bairro|n|n[ºo°]|n[uú]mero|conta|ag[eê]ncia|banco|inscri\w*|identidade|carteira|prazo|dias?|anos?|meses|"
    r"horas?|vias?|c[oó]pias?|unidades?)\b", re.IGNORECASE)
_NUMERO_INTEIRO = re.compile(r"\d{2}/\d{2}/\d{2,4}|\d{1,3}(?:\.\d{3})*,\d{2}(?!\d)|\d{4,}/\d{2}|\d{12,}"
                             r"|\d{1,2}\s?[+(]|\(?\d{2}\)\s?\d|\d{4,5}[\s\-]\d{4}(?!\d)|\d{4,7}[.\-]\d{2,6}[./]\d{2,4}"
                             r"|\d{1,3}\s?(?:\([^)\n]{1,20}\)\s?)?(?:dias?|m[eê]s(?:es)?|anos?|horas?|vias?|c[oó]pias?|unidades?|reais)\b", re.IGNORECASE)
# data, dinheiro, processo com o ano, CNPJ, telefone, número de processo e quantidade com a unidade


def _sobras(texto: str, rotulo: int, ate: int, *, no_campo: bool = False) -> list[tuple[int, int]]:
    """Os algarismos do CPF que ficaram depois de letras ("CPF: 123 IDA 98 22"). `rotulo` é onde acaba a palavra CPF, e `ate`, onde acaba o pedaço
    já achado (o próprio `rotulo`, quando nenhum foi). Para no CPF completo, na linha em branco, em outro campo e no número que tem outra forma. `no_campo`
    diz que o texto já começa dentro do campo."""
    if ate == rotulo and not no_campo and not _CAMPO.match(texto, rotulo):
        return []
    lugares, algarismos = [], sum(ch.isdigit() or ch == "•" for ch in texto[rotulo:ate])
    while algarismos < 11:
        entre = _ENTRE_AS_SOBRAS.match(texto, ate)
        if not entre or _OUTRO_CAMPO.search(entre.group()) or _ROTULO.search(entre.group()) or _NAO_E_CPF.match(texto, entre.end()) \
                or _NUMERO_INTEIRO.match(texto, entre.end()):
            break
        algarismos += entre.group().count("•")   # o pedaço que já virou bolinhas: passar a regra duas vezes dá o mesmo que uma
        if algarismos >= 11:
            break
        ate = re.compile(r"\d+").match(texto, entre.end()).end()
        algarismos += ate - entre.end()
        if algarismos > 12:   # número comprido demais para ser o resto do CPF
            break
        lugares.append((entre.end(), ate))
    return lugares


def tem_a_palavra_cpf(texto: str) -> bool:
    return bool(_ROTULO.search(texto))


def ponta_com_bolinhas(trecho: str) -> str:
    """O trecho cortado como se a palavra CPF tivesse ficado logo antes do corte: somem os algarismos da ponta que podem ser o resto dele."""
    comeco = re.compile(r"\d*").match(trecho).end()
    letras = list(trecho)
    for inicio, fim in [(0, comeco), *_sobras(trecho, 0, comeco, no_campo=True)]:
        letras[inicio:fim] = "•" * (fim - inicio)
    return "".join(letras)


def _da_assinatura(m: re.Match) -> bool:
    """Se o número depois dos dois-pontos é o CPF de quem assina, e não o telefone ou o processo da palavra que vem antes."""
    palavra, espaco, numero = m.groups()
    da_lista = palavra.lower() in _NAO_E_NOME
    if espaco:
        return not da_lista and palavra.isupper() and len(numero) == 11
    if not da_lista:
        return True
    if len(numero) != 11 or palavra.lower() in _NUNCA_E_CPF:
        return False
    return not (_TELEFONE if palavra.lower() in _DE_TELEFONE else _PROCESSO).fullmatch(numero)


def cpf_mal_lido_com_bolinhas(texto: str, *, sem_rotulo: bool = False) -> str:
    """cpf_com_bolinhas e mais o CPF que a leitura de imagem errou. O tamanho do texto também não muda. Com `sem_rotulo`, a palavra CPF foi posta
    por quem chama e não está na página: o que vem depois de letras só some quando ela é seguida de dois-pontos."""
    # os CPFs certos são achados no texto original: a regra do mal lido, ao esconder um pedaço deles, deixaria o resto à vista
    lugares = [m.span() for m in _NO_OBJETO.finditer(texto) if _e_cpf(m.group())]
    lugares += [m.span() for m in _UM_A_UM.finditer(texto) if _verificadores_conferem(m.group())]
    lugares += [m.span() for m in _FORMA_MAL_LIDA.finditer(texto)]
    lugares += [m.span(3) for m in _ASSINATURA.finditer(texto) if _da_assinatura(m)]
    for rotulo in _ROTULO.finditer(texto):
        entre = _ENTRE_ROTULO_E_NUMERO.match(texto, rotulo.end())
        comeco = entre.end()
        if not texto[comeco:comeco + 1].isdigit():
            sujeira = _SUJEIRA.match(texto, rotulo.end())
            comeco = sujeira.end() if sujeira else len(texto)
        if "•" in texto[rotulo.end():comeco]:      # o número já virou bolinhas: falta só o que sobrou dele
            comeco = len(texto)
        if comeco >= len(texto):
            lugares += _sobras(texto, rotulo.end(), rotulo.end())
        elif not _NAO_E_CPF.match(texto, comeco):
            fim = _fim_do_numero(texto, comeco)
            lugares.append((comeco, fim))
            if not sem_rotulo or _CAMPO.match(texto, rotulo.end()):
                lugares += _sobras(texto, rotulo.end(), fim if fim > comeco else rotulo.end())
    pedacos, ate = [], 0
    for inicio, fim in sorted(lugares):
        if fim > ate:
            inicio = max(inicio, ate)
            pedacos += [texto[ate:inicio], re.sub(r"\d", "•", texto[inicio:fim])]
            ate = fim
    return cpf_com_bolinhas("".join([*pedacos, texto[ate:]]))


def nome_sem_cpf(nome: Any) -> Any:
    """O nome da empresa sem CPF. O nome sem CPF volta igual."""
    if not isinstance(nome, str) or not _NO_NOME.search(nome):
        return nome
    return " ".join(_NO_NOME.sub(" ", nome).split()).strip(" -:,./")


def nomes_limpos(con: Any) -> str:
    """Os nomes de contrato_do_cliente que mudam, num JSON {nome da fonte: nome limpo}, para o parâmetro de NOME_LIMPO."""
    crus = [l["fornecedor"] for l in con.execute(
        "SELECT DISTINCT fornecedor FROM contrato_do_cliente WHERE fornecedor ~ %s", (_TALVEZ,)).fetchall()]
    return json.dumps({cru: nome_sem_cpf(cru) for cru in crus if nome_sem_cpf(cru) != cru})


# A expressão do nome limpo numa consulta sobre contrato_do_cliente com o apelido k. O parâmetro nomes_limpos sai da função acima.
NOME_LIMPO = "COALESCE(%(nomes_limpos)s::jsonb ->> k.fornecedor, k.fornecedor)"
