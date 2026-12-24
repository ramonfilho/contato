"""O texto que vai ao banco nunca acaba no começo de um CPF (contato/corte_na_gravacao.py). Todo CPF daqui é inventado."""
from __future__ import annotations

import ast
import contextlib
import re
import time
from pathlib import Path

import pytest

from contato import compra_de_fora, depois_do_texto_novo, documentos_da_compra, orgaos_do_cliente, partes_no_banco, porta_do_cpf, processo_da_compra
from contato.corte_na_gravacao import corta_para_gravar

RAIZ = Path(__file__).resolve().parents[1]
A, B, C, D = "123", "456", "789", "09"
NUMEROS = [f"{A}.{B}.{C}-" + D, A + B + C + D, f"{A} {B} {C} {D}", f"{A}.{B}.\n        {C}-" + D, " ".join(A + B + C + D), "CPF 123.4a6.789-09", "CPF: 123 IDA 45 67"]


def _cortados(tamanho: int):
    for numero in NUMEROS:
        for dentro in range(1, len(numero)):
            yield ("palavra da Joana de Teste " * (tamanho // 20 + 1))[:tamanho - dentro - 1] + " " + numero + " e mais palavras no fim do texto"


ONDE = {
    "a funcao": (400, lambda t: corta_para_gravar(t, 400)),
    "o titulo e o motivo do documento": (120, lambda t: documentos_da_compra._texto(t, 120)),
    "o texto do documento": (1_500_000, documentos_da_compra.texto_guardado),
    "o titulo e o motivo da parte": (300, lambda t: partes_no_banco._texto_ou_nulo(t, "titulo", 300)),
    "o objeto e o orgao da compra de fora": (2000, lambda t: compra_de_fora._texto(t, "objeto", 2000)),
}


@pytest.mark.parametrize("onde", ONDE)
def test_o_corte_na_gravacao_nao_guarda_o_comeco_do_cpf(onde):
    tamanho, corta = ONDE[onde]
    casos = list(_cortados(tamanho))
    for texto in casos[::7] if tamanho > 10_000 else casos:
        guardado = corta(texto)
        assert texto.startswith(guardado) and tamanho - 40 < len(guardado) <= tamanho and not re.search(r"\d", guardado), guardado[-60:]


def test_o_objeto_do_orgao_de_fora_da_lista():
    inteiros = [" ".join(numero.split()) for numero in NUMEROS]      # esta leitura junta os espaços antes de cortar, e às vezes o número cabe
    for texto in _cortados(600):
        objeto = orgaos_do_cliente.compra_de_fora({"numeroControlePNCP": "18715508000131-1-000001/2026", "orgaoEntidade": {"cnpj": "18715508000131"},
                                                   "objetoCompra": texto})["objeto"]
        assert not re.search(r"\d", objeto) or any(numero in objeto for numero in inteiros), objeto[-60:]


def test_o_que_foi_gravado_antes_do_conserto_sai_sem_o_comeco_do_cpf():
    """A prova do órgão, com 160 letras do objeto, e o motivo da parte, com 60 do título: a frase não tem tamanho fixo."""
    for texto in _cortados(160):
        for prova in (f"3 contrato(s) do cliente têm este órgão como fornecedor, por exemplo tce:1/2026 (Casa): {texto[:160]}",
                      f"a compra 1/2026 do órgão cita a prefeitura: {texto[:160]} (https://pncp.gov.br/app/editais/1)"):
            limpa = orgaos_do_cliente._prova_sem_ponta(prova)
            assert len(limpa) == len(prova) and not re.search(r"\d", limpa.split("palavra", 1)[1].split(" (http")[0]), limpa[-80:]
    for texto in _cortados(60):
        limpo = partes_no_banco._motivo_sem_ponta(f"há linha com cara de título dentro da parte, na página 12: {texto[:60]}")
        assert "página 12: " in limpo and not re.search(r"\d", porta_do_cpf.texto_sem_cpf(limpo.split("12: ")[1])), limpo
    for motivo in ("a parte acaba na página 12", None, "há linha com cara de título dentro da parte, na página 3: ANEXO 4"):
        assert partes_no_banco._motivo_sem_ponta(motivo) == motivo


def test_o_titulo_digitado_que_o_navegador_cortou(monkeypatch):
    gravados = []
    monkeypatch.setattr(processo_da_compra.acesso_do_piloto, "acao_do_usuario", lambda *_: contextlib.nullcontext())
    monkeypatch.setattr(processo_da_compra, "_abrir_em", lambda a, **k: gravados.append(k["titulo"]) or 1)
    abrir = lambda titulo: processo_da_compra.abrir(None, 1, sistema="s", secretaria="s", referencia="r", titulo=titulo)  # noqa: E731
    for texto in _cortados(300):
        abrir(texto[:300])
        assert len(texto[:300].strip()) < 300 or not re.search(r"\d", gravados[-1]), gravados[-1][-40:]
    abrir("Papel com 44 folhas de tamanho A4")
    assert gravados[-1] == "Papel com 44 folhas de tamanho A4"


def test_o_corte_fora_de_cpf_e_o_mesmo_de_antes():
    fins = ("R$ 1.234.567,89 no total", "processo 0001234-56.2023 da casa", "24/12/2026 às 10 horas", "CNPJ 12.345.678/0001-95 da firma", "FORMATO: A4 com 500 folhas",
            f"CPF {NUMEROS[0]} e depois 150 unidades de caderno")
    for fim in fins:
        texto = "palavra " * 40 + fim
        inicio = len(texto) - (26 if fim.startswith("CPF") else len(fim))
        for tamanho in range(inicio, len(texto) + 2):
            assert corta_para_gravar(texto, tamanho) == texto[:tamanho], (fim, tamanho)


def test_as_duas_contas_do_texto_guardado_dao_o_mesmo():
    """As partes saem do texto como o banco o guarda, e a medida confere o md5 dele: o corte tem de ser um só."""
    texto = "x " * 749_997 + NUMEROS[0] + " fim"
    assert len(texto) > documentos_da_compra.MAXIMO_DO_TEXTO == depois_do_texto_novo.MAXIMO_DO_TEXTO
    inicio = time.process_time()
    guardado = documentos_da_compra.texto_guardado(texto)
    assert guardado == "x " * 749_997 and documentos_da_compra.texto_guardado(guardado) == guardado
    assert time.process_time() - inicio < 1


# ---------- a causa: ninguém corta por fora

GRAVAM = ("documentos_da_compra", "partes_no_banco", "partes_do_documento_da_compra", "referencia_ao_plano", "compra_de_fora", "orgaos_do_cliente",
          "leitura_de_imagem", "depois_do_texto_novo", "banco_do_piloto", "compras_contratos", "processo_da_compra", "compras_para_escolher",
          "fila_da_leitura_de_imagem", "pagamentos_do_municipio", "secretaria_do_plano", "decisoes_no_banco", "normas_por_artigo", "compras_da_copia", "vetor_de_sentido",
          "registro", "atualizacao_da_noite", "partes_no_banco")
# o corte que não passa pela função, e por quê
POR_FORA = {
    ("documentos_da_compra", "MAXIMO_DE_PALAVRAS_NOVAS"): "lista de palavras", ("referencia_ao_plano", "MAXIMO_NO_ZIP"): "lista de arquivos",
    ("leitura_de_imagem", "MAXIMO_NO_ZIP"): "lista de arquivos", ("processo_da_compra", "TAMANHO_DO_TITULO"): "título montado com o catálogo federal",
    ("processo_da_compra", "TAMANHO_DO_TITULO - 20"): "o mesmo título", ("compras_para_escolher", "TAMANHO_DO_TEXTO[1]"): "resposta à tela, e não gravação",
    ("fila_da_leitura_de_imagem", "60"): "nome do método",
    ("pagamentos_do_municipio", "MAXIMO_DE_RECUSADAS_NO_ALARME"): "lista de linhas", ("pagamentos_do_municipio", "MAXIMO_DE_NAPS"): "lista de números",
}
# o erro da venda e o da rodada, que passam por sem_senha
POR_FORA |= {("registro", "TAMANHO_MAXIMO_ERRO_DA_RODADA"): "erro da rodada, que nenhuma operação do sistema de compras devolve"}
JA_LIMPAM = {"para_o_log", "corta_sem_cpf", "texto_sem_cpf", "cpf_mal_lido_com_bolinhas"}


SO_ERRO = {("registro", "80"), ("registro", "300")}      # mensagem que diz o nome do programa ou a recusa da função


def _comeca_limpo(no: ast.AST) -> bool:
    return isinstance(no, ast.Call) and getattr(no.func, "id", "") in JA_LIMPAM


def test_quem_grava_so_corta_pela_funcao():
    achados = set()
    for nome in GRAVAM:
        for n in ast.walk(ast.parse((RAIZ / f"contato/{nome}.py").read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Subscript) or not isinstance(n.slice, ast.Slice) or n.slice.lower is not None or n.slice.upper is None or _comeca_limpo(n.value):
                continue
            corte = ast.unparse(n.slice.upper)
            if corte.isdigit() and int(corte) >= 60 and (nome, corte) not in SO_ERRO or re.match("maximo|tamanho|corte", corte, re.IGNORECASE):
                achados.add((nome, corte))
    assert achados == set(POR_FORA), "corte novo: use corta_para_gravar, ou diga em POR_FORA por que não é texto que se grava"
