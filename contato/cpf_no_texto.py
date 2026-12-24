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
- nomes_limpos, para as consultas: os nomes da tabela que mudam, para a busca e a ordem usarem o nome já limpo.
Saída: o texto sem o CPF. O CNPJ e o começo de CNPJ que abre o nome do microempreendedor ficam.
Quem usa: a aba de fornecedores, a busca geral, as compras parecidas, a base de leitura, o processo e as leituras por página.
Como se prova: tests/test_cpf_no_texto.py. Só a biblioteca padrão."""
from __future__ import annotations

import json
import re
from typing import Any

_ENTRE = r"[\s./\-\u2010-\u2015]{0,3}"
_CPF = rf"(?<!\d)\d{{3}}{_ENTRE}\d{{3}}{_ENTRE}\d{{3}}{_ENTRE}\d{{2}}(?!\d)"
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
