"""O percurso de tests/test_campos_limpos.py passa por todo campo que o código das telas escreve, e a senha é o único campo que não se limpa.

Entrada: a caminhada inteira das três pessoas (quem não entrou, o setor de compras e a secretaria), feita uma vez para os dois testes. Nenhum formulário é enviado de novo aqui."""
import re
from urllib.parse import urlencode

import pytest

from contato import falta_no_pedido, tela_das_intencoes, tela_de_quem_pede
from contato import tela_do_piloto as tela
from tests.test_campos_limpos import FONTES, SUJO, _sem_numero, _todos, con  # noqa: F401 - con é o banco de teste, que o pytest entrega pelo nome

ANDADAS = []          # o que a caminhada achou. Ela leva minutos, e os dois testes só olham


@pytest.fixture
def achados(con, monkeypatch):  # noqa: F811
    if not ANDADAS:
        ANDADAS.extend(achado for v in _todos(con, monkeypatch) for achado in v.vistos.values())
    return ANDADAS


# o campo que o código escreve por um nome guardado, e o nome que chega à página. O número do item some dos dois lados
ESCRITOS_POR_NOME = {"{CAMPO}": {tela_das_intencoes.CAMPO}, "{QUEM_PEDE}": {falta_no_pedido.QUEM_PEDE}, "{QUEM_PEDE}_{c}": {f"{falta_no_pedido.QUEM_PEDE}_{c}" for c, _, _ in tela_de_quem_pede.CAMPOS},
                     "v{n}ok": {"vnok"}, "v{n}pede": {"vnpede"}}


def test_nenhum_campo_escrito_no_codigo_das_telas_ficou_fora_do_percurso(achados):
    no_percurso = {_sem_numero(campo) for _, _, valores, _ in achados for campo in valores}
    no_codigo = set()
    for arquivo in FONTES:
        texto = arquivo.read_text(encoding="utf-8")
        no_codigo |= {re.sub(r"\{n\}$", "n", nome) for nome in re.findall(r'<(?:input|textarea|select|button)\b[^>]*?\bname="([^"]+)"', texto)}
        no_codigo |= set(re.findall(r'_campo_select\("[^"]+", "([^"]+)"', texto))
    assert ESCRITOS_POR_NOME.keys() <= no_codigo
    no_codigo = {certo for nome in no_codigo for certo in ESCRITOS_POR_NOME.get(nome, {nome})}
    assert no_codigo - no_percurso - {"{nome}", "{k}", "{_e(k)}", "{c}", "{id_}", "v{v["} - {"volta", "v_n"} == set()    # os seis são moldes, e os nomes que eles recebem estão no percurso
    # v_n são as opções à vista da linha do pedido: elas só movem a lista do item no navegador, e o servidor não as lê
    # volta é a página em que a pessoa estava quando a sessão acabou. Ninguém a escreve, e quem a confere é tests/test_pacote_de_interface.py


def test_a_senha_nunca_e_limpa_e_os_outros_campos_sempre(achados):
    for _metodo, _acao, valores, senhas in achados:
        sujos = {k: SUJO(x or "x") for k, x in valores.items()}
        lidos = tela._formulario({"body": urlencode(sujos)}, 10**6)
        assert {k for k in lidos if lidos[k] == sujos[k]} == senhas == set(valores).intersection(tela.CAMPOS_CRUS)
        # o texto de uma parte de documento é o único que guarda a quebra de linha, e cada linha dele sai limpa
        como = lambda k: tela.limpo_com_linhas if k in tela.CAMPOS_COM_LINHAS else tela.limpo  # noqa: E731
        assert all(lidos[k] == como(k)(x or "x") for k, x in valores.items() if k not in senhas)
