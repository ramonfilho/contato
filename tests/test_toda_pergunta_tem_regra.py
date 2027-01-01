"""Nenhuma pergunta à IA do sistema de compras existe sem dizer o que guarda, com que chave e quando vence (Decisão 327, 27/12/2026)."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from contato import respostas_guardadas as porta

RAIZ = Path(__file__).resolve().parents[1]
# da venda e da captação, fora do sistema de compras, e quem só transporta a pergunta ou calcula o vetor, que não se paga por pergunta
DE_FORA = {"contato/modelo.py", "contato/nuvem.py", "contato/vetor_de_sentido.py", "contato/copias_do_sentido.py", "contato/fontes/pncp_assinatura.py", "contato/fontes/portal_prefeitura.py"}
SINAL = re.compile(r"api\.anthropic\.com|\"messages\"|messages\.create|invocar_modelo\(|invoke_model|anthropic\.com/v1|\.chamar\(cfg")
INSTRUCAO = re.compile(r"(SISTEMA|INSTRUCAO|PERGUNTA_AO_MODELO|BLOCO_FIXO)")


def perguntas(arquivo: str, codigo: str) -> set[str]:
    """arquivo:nome de cada instrução escrita no arquivo e de cada função que monta ou manda uma pergunta. Vazio quando o arquivo não fala com um modelo."""
    if not SINAL.search(codigo):
        return set()
    arvore = ast.parse(codigo)
    nomes = {alvo.id for no in arvore.body if isinstance(no, ast.Assign) for alvo in no.targets if isinstance(alvo, ast.Name) and INSTRUCAO.match(alvo.id)}
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.ClassDef)) and (SINAL.search(ast.get_source_segment(codigo, no) or "") or any(isinstance(n, ast.Name) and n.id == "URL" for n in ast.walk(no))):
            nomes.add(no.name)
    return {f"{arquivo}:{n}" for n in nomes}


def sem_regra(achadas: set[str]) -> set[str]:
    onde = {o for r in (*porta.NA_PORTA.values(), *porta.FORA_DA_PORTA.values()) for o in r.onde}
    return {a for a in achadas if a not in onde and a.partition(":")[0] not in onde}


def do_codigo() -> set[str]:
    arquivos = {str(a.relative_to(RAIZ)): a.read_text(encoding="utf-8") for a in (RAIZ / "contato").rglob("*.py")}
    return {p for nome, codigo in arquivos.items() if nome not in DE_FORA for p in perguntas(nome, codigo)}


def test_toda_pergunta_do_codigo_tem_regra():
    assert sem_regra(do_codigo()) == set(), "escreva em contato/respostas_guardadas.py o que esta pergunta guarda, com que chave e quando vence"


@pytest.mark.parametrize("codigo", [
    'def f(chave):\n    return chamar(chave, {"model": "m", "messages": []})\n',
    'URL = "https://api.anthropic.com/v1/messages"\ndef f():\n    return urlopen(URL)\n',
    'def f(cliente):\n    return cliente.messages.create(model="m")\n',
    'SISTEMA_NOVO = "Diga"\ndef f():\n    return {"messages": []}\n'])
def test_a_pergunta_nova_de_mentira_reprova(codigo):
    assert sem_regra(perguntas("contato/pergunta_nova.py", codigo))
    assert not sem_regra(perguntas("contato/redator.py", codigo))      # o arquivo do redator já está na lista, com o motivo


def test_a_instrucao_nova_num_arquivo_que_ja_pergunta_tambem_reprova():
    juiz = (RAIZ / "contato/juiz_da_base_de_leitura.py").read_text(encoding="utf-8") + '\nSISTEMA_NOVO = "Diga"\n'
    assert sem_regra(perguntas("contato/juiz_da_base_de_leitura.py", juiz)) == {"contato/juiz_da_base_de_leitura.py:SISTEMA_NOVO"}


# as que não estavam nas 25 do desenho: duas que este teste achou no código, as três da lei, a prova da chave do redator e a dos tipos, que a pesquisa de preços ganhou em 28/12/2026
ALEM_DAS_25 = {"tipos_do_item", "escolha_do_redator", "linha_do_plano_pela_leitura", "fatos_da_compra", "obrigacoes_da_compra", "leitura_do_artigo", "prova_da_chave"}


def test_as_25_do_desenho_e_as_outras_que_o_codigo_mostrou_dizem_tudo():
    # 24, e não 25: a segunda leitura das compras saiu em 31/12/2026, quando o programa passou a decidir as claras e a IA só as dúvidas
    assert len(set(porta.NA_PORTA) - ALEM_DAS_25) == 7 and len(set(porta.FORA_DA_PORTA) - ALEM_DAS_25) == 17 and ALEM_DAS_25 <= {*porta.NA_PORTA, *porta.FORA_DA_PORTA}
    assert set(porta.NA_PORTA).isdisjoint(porta.FORA_DA_PORTA)
    for nome, r in {**porta.NA_PORTA, **porta.FORA_DA_PORTA}.items():
        assert r.guarda and r.chave and r.vence and r.onde and r.alcance in (porta.COMPRA, porta.PREFEITURA, porta.TODOS), nome
        assert (r.dias is None) == (not re.match(r"\d+ dias?", r.vence)) and (r.dias is None or r.vence.startswith(f"{r.dias} dia")), nome
    assert all(r.motivo for r in porta.FORA_DA_PORTA.values()) and all(r.campos and r.passo for r in porta.NA_PORTA.values())


def test_quem_esta_na_porta_passa_mesmo_por_ela():
    """Por perguntar_uma_vez, ou por primeiras, que a pesquisa de preços usa dentro da função do banco."""
    chamadas = set()
    for a in (RAIZ / "contato").rglob("*.py"):
        for n in ast.walk(ast.parse(a.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and any(getattr(f, "attr", getattr(f, "id", "")) in ("perguntar_uma_vez", "primeiras") for f in (n.func, *n.args)):
                chamadas |= {x.value for x in n.args if isinstance(x, ast.Constant) and isinstance(x.value, str)}
    assert chamadas == set(porta.NA_PORTA)


def test_so_a_porta_grava_na_tabela_das_respostas():
    """Quem grava por fora troca a resposta que vale para todas as prefeituras. A tabela só recebe INSERT e UPDATE de contato/respostas_guardadas.py, que não troca a que vale."""
    grava = re.compile(r"(?i)(insert\s+into|update|delete\s+from|truncate)\s+(only\s+)?resposta_guardada_do_modelo\b")
    por_fora = [str(a.relative_to(RAIZ)) for pasta in ("contato", "scripts", "carga_mapa") for a in sorted((RAIZ / pasta).rglob("*.py")) if grava.search(a.read_text(encoding="utf-8"))]
    assert por_fora == ["contato/respostas_guardadas.py"], "use guardar, de contato/respostas_guardadas.py, com o assunto em NA_PORTA"
