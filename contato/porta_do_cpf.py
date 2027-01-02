"""A porta por onde sai todo texto do sistema de compras (24/12/2026): a resposta da função do banco, a da função dos outros órgãos e o log.

Para que serve: nenhuma saída mostra o CPF que está num documento ou num campo escrito por pessoa. Antes cada saída chamava a regra por conta
própria, e a que nascia sem ela mostrava o CPF. Agora a operação nova já nasce com a regra, e quem precisa do texto cru entra em FORA com o motivo.
Entrada: a resposta de uma operação (dicionários, listas e textos).
O que acontece: cada texto passa por cpf_mal_lido_com_bolinhas (contato/cpf_no_texto.py). Ficam de fora os campos de código (CODIGOS), porque uma
chave trocada não acharia mais a linha dela, o texto que é um código inteiro (resumo, vetor ou endereço) e o que está em FORA e CAMPOS_FORA.
Saída: a mesma resposta, sem o CPF. O texto guardado no banco não muda.
Quem usa: contato/lambdas/compras_banco.py (executar, por onde a tela também passa), contato/lambdas/compras_leitor.py,
contato/entrega_do_edital_de_fora.py e os avisos de log (para_o_log).
Como se prova: tests/test_porta_do_cpf.py."""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from contato.cpf_no_texto import ENTRE, cpf_mal_lido_com_bolinhas

# operação da função do banco que devolve o texto como ele é, e por quê
FORA = {
    "leitura_de_imagem.paginas_pendentes": "a segunda leitura compara o texto cru com a imagem, pela posição de cada algarismo. Só o programa da leitura a chama",
    "exigencias.textos": "são as exigências que a equipe escreveu, sem dado de pessoa, e o programa que as confere compara letra por letra",
}
# campo do primeiro nível, ou de dentro de um campo do primeiro nível, com o texto que a própria pessoa digitou e relê na tela, ou o do catálogo federal
CAMPOS_FORA = {
    "compras_para_escolher.pedido": {"texto": "o pedido que o servidor digitou, na caixa em que ele o edita",
                                     "texto_buscado": "o mesmo pedido, como ele o deixou na escolha anterior"},
    "pedido.encaixar": {"texto": "a linha do pedido que ele acabou de digitar", "descricao": "o catálogo federal, sem dado de pessoa"},
    "pedido.candidatos": {"descricao": "o catálogo federal, sem dado de pessoa"},
    "pedido.medidas": {"descricao": "o catálogo federal, sem dado de pessoa"},
    "catalogo.buscar": {"descricao": "o catálogo federal, sem dado de pessoa"},
    "busca.buscar": {"termo": "o que ele digitou na busca"},
}
CODIGOS = frozenset(
    "numero numero_da_compra processo linhas_da_mesma_compra linhas_da_escolha mostradas sugerida escolha_do_juiz proxima depois_de cnpj cnpjs cnpj_orgao "
    "orgaos id_pca run_id hash_do_texto impressao_digital arquivo_sha256 md5_do_texto vetor vetores vetor_do_pedido link links link_do_portal "
    "link_do_sistema_de_origem endereco codigo codigo_item naps dono versao_da_regra".split())
# os números em dúvida já saem limpos de com_trecho (contato/numeros_em_duvida.py), que lê a página inteira em volta de cada um
_JA_LIMPOS = frozenset(("numeros_em_duvida", "numeros_em_duvida_fora_do_trecho", "numeros_em_duvida_fora_dos_trechos"))
_E_CODIGO = re.compile(r"[0-9a-f]{32}|[0-9a-f]{64}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|https?://\S+|[A-Za-z0-9+/=_\-]{200,}")
# operação: {campo: os tamanhos em que esse campo é cortado antes de ir ao banco}. O campo que sai com um deles pode ter perdido o fim de um CPF, e o
# banco não guarda o resto. O título do processo e a descrição do catálogo ficam de fora: o fim deles é a medida ou o código do produto
_PARTE = {"titulo": (160, 300), "motivo": (300,), "texto": (1_500_000,)}
_DOCUMENTO = {"titulo": (120,), "motivo": (300,)}
CORTES_GUARDADOS: dict[str, dict[str, tuple[int, ...]]] = {
    "base_de_leitura.buscar": {"titulo_do_documento": (120,), "titulo_da_parte": (160, 300), "objeto": (2000,), "orgao": (200,), "unidade": (200,)},
    # o pedido guardado perde o espaço do fim na gravação: o corte que cai num espaço deixa 499
    "compras_para_escolher.modelo": {**_PARTE, "texto_buscado": (499, 500, 1998, 1999, 2000)}, "partes_do_documento_da_compra.buscar": _PARTE,
    "documentos_da_compra.citacoes": {"linha": (400,)}, "leitura.pagina": {**_DOCUMENTO, "lista_motivo": (300,), "linha": (400,), "objeto": (2000,), "orgao": (200,), "unidade": (200,)},
    "leitura_de_imagem.pendentes": _DOCUMENTO, "leitura_de_imagem.saidas": {**_DOCUMENTO, "motivo_da_saida": (300,)},
}
_COMECO_DE_CPF = re.compile(rf"(?<!\d)(?:\d{{3}}{ENTRE}(?:\d{{3}}{ENTRE}(?:\d{{3}}{ENTRE}\d?|\d{{0,2}})|\d{{0,2}})|\d{{1,2}}\s?)\Z")
_ALGARISMO = re.compile(r"\d")
_DOCUMENTO_DE_PESSOA = re.compile(r"\d{11}")


def texto_sem_cpf(texto: str) -> str:
    return texto if not _ALGARISMO.search(texto) or _E_CODIGO.fullmatch(texto) else cpf_mal_lido_com_bolinhas(texto)


def pedido_sem_cpf(pedido: Any) -> Any:
    """O pedido que vai a um modelo, com texto_sem_cpf em todo texto dele, em qualquer nível. Quem manda pela rede passa por aqui na última linha antes de mandar, mesmo
    com o texto já limpo antes (tests/test_o_modelo_nunca_ve_cpf.py cobra isso de todo arquivo que fala com um modelo)."""
    if isinstance(pedido, str):
        return texto_sem_cpf(pedido)
    if isinstance(pedido, Mapping):
        return {campo: pedido_sem_cpf(valor) for campo, valor in pedido.items()}
    return [pedido_sem_cpf(valor) for valor in pedido] if isinstance(pedido, (list, tuple)) else pedido


def ponta_do_corte(texto: str) -> str:
    """O texto que já chegou cortado, sem o começo de CPF que o corte deixou no fim: até 10 algarismos que podem ser os primeiros de um."""
    return _COMECO_DE_CPF.sub(lambda m: _ALGARISMO.sub("•", m.group()), texto)


def corta_sem_cpf(texto: str, tamanho: int) -> str:
    """O corte certo: a regra lê o texto inteiro, e só depois ele é cortado."""
    return texto_sem_cpf(texto)[:tamanho]


def _e_campo_de_codigo(campo: Any, valor: Any) -> bool:
    if not isinstance(campo, str) or not (campo in CODIGOS or campo.startswith("chave")):
        return False
    return isinstance(valor, str) or isinstance(valor, (list, tuple)) and not any(isinstance(v, Mapping) for v in valor)


def _limpa(valor: Any, livres: Mapping[str, str], cortes: Mapping[str, tuple[int, ...]], nivel: int) -> Any:
    if isinstance(valor, str):
        return texto_sem_cpf(valor)
    if isinstance(valor, Mapping):
        return {c: v if c in _JA_LIMPOS or _e_campo_de_codigo(c, v) or (nivel < 3 and c in livres and isinstance(v, str))
                else _do_fornecedor(v) if c == "fornecedor_cnpj"
                else ponta_do_corte(texto_sem_cpf(v)) if isinstance(v, str) and len(v) in cortes.get(c, ())
                else _limpa(v, livres, cortes, nivel + 1) for c, v in valor.items()}
    if hasattr(valor, "keys"):      # a linha do banco (contato/db.py, Linha)
        return {c: _limpa({c: valor[c]}, livres, cortes, nivel)[c] for c in valor.keys()}
    if isinstance(valor, (list, tuple)):
        return type(valor)(_limpa(v, livres, cortes, nivel) for v in valor)
    return valor


def _do_fornecedor(documento: Any) -> Any:
    """O documento de quem vendeu: o CNPJ fica, e o de pessoa, com 11 algarismos, some mesmo quando os verificadores não conferem."""
    if not isinstance(documento, str) or not _DOCUMENTO_DE_PESSOA.fullmatch(re.sub(r"\D", "", documento)):
        return documento
    return _ALGARISMO.sub("•", documento)


def resposta_sem_cpf(resposta: Any, op: str = "") -> Any:
    """A resposta de uma operação sem CPF em nenhum texto. A operação que está em FORA volta como veio."""
    return resposta if op in FORA else _limpa(resposta, CAMPOS_FORA.get(op, {}), CORTES_GUARDADOS.get(op, {}), 0)


def para_o_log(aviso: Any) -> str:
    """O aviso que vai ao registro da função, sem CPF. O erro de uma biblioteca pode repetir o texto que ela recebeu."""
    return cpf_mal_lido_com_bolinhas(str(aviso))
