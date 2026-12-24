"""O corte do texto que vai ao banco, num lugar só (24/12/2026).

Para que serve: o texto cortado dentro de um CPF deixava no banco o começo do número, que a regra não reconhece mais, porque o resto não existe.
Cada saída precisava saber que aquele campo é cortado e em que tamanho (CORTES_GUARDADOS, em contato/porta_do_cpf.py), e a lista à mão deixava
escapar. Aqui o corte ainda tem o texto inteiro na mão, e por isso o começo de CPF nem chega ao banco.
Entrada: o texto inteiro e o tamanho do campo.
O que acontece: o texto é cortado no tamanho. Quando o corte cai dentro de um CPF, ele recua até antes do número.
Saída: o texto cortado, igual ao de antes em todos os outros casos. O CPF que cabe inteiro continua guardado, e quem o esconde é a porta.
Quem usa: contato/documentos_da_compra.py, contato/partes_no_banco.py, contato/partes_do_documento_da_compra.py, contato/referencia_ao_plano.py,
contato/compra_de_fora.py, contato/orgaos_do_cliente.py, contato/leitura_de_imagem.py e
contato/depois_do_texto_novo.py. CORTES_GUARDADOS continua valendo para o que foi gravado
antes, e para o pedido da página das compras parecidas, que guarda o que o servidor digitou.
Como se prova: tests/test_corte_na_gravacao.py, que também reprova o corte escrito por fora."""
from __future__ import annotations

from contato.cpf_no_texto import cpf_mal_lido_com_bolinhas

VOLTA = 200         # caracteres de cada lado do corte que a regra lê: a palavra CPF, o número e as quebras de linha dentro dele
_SEPARADORES = 60   # entre dois algarismos do mesmo número, com o recuo da linha seguinte


def corta_para_gravar(texto: str, tamanho: int) -> str:
    if len(texto) <= tamanho:
        return texto
    inicio = max(0, tamanho - VOLTA)
    janela = texto[inicio:tamanho + VOLTA]
    limpa, corte = cpf_mal_lido_com_bolinhas(janela), tamanho - inicio
    escondidos = [i for i, (antes, depois) in enumerate(zip(janela, limpa, strict=True)) if antes != depois]
    depois_do_corte = [i for i in escondidos if i >= corte]
    antes_do_corte = [i for i in escondidos if i < corte]
    if not depois_do_corte or not antes_do_corte or not _do_mesmo_numero(janela, antes_do_corte[-1], depois_do_corte[0]):
        return texto[:tamanho]
    comeco = antes_do_corte[-1]
    for i in reversed(antes_do_corte[:-1]):
        if not _do_mesmo_numero(janela, i, comeco):
            break
        comeco = i
    return texto[:inicio + comeco]


def _do_mesmo_numero(texto: str, a: int, b: int) -> bool:
    """Se entre os dois algarismos escondidos não há outro algarismo nem palavra de mais de 3 letras."""
    entre = texto[a + 1:b]
    return len(entre) <= _SEPARADORES and not any(c.isdigit() for c in entre) and sum(c.isalpha() for c in entre) <= 3
