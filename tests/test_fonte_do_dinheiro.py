"""A fonte do dinheiro sai da lista oficial, e nunca do que está escrito ao lado do código da verba (contato/fonte_do_dinheiro.py, 31/12/2026).

O caso: "1131.10.301.0016.2110.33903000/2027" punha 2027 na coluna Fonte do papel que se assina. O código em texto livre já tinha sido reprovado cinco vezes, cada vez com outra escrita. Por isso a prova é
da regra: toda entrada por onde uma verba chega à compra recebe a lista inteira de escritas, com a lei do orçamento de verdade, e o teste lê o PDF. Quem achar outra escrita a põe em DEPOIS.
O texto dos documentos fica em tests/test_fonte_no_texto_dos_documentos.py, para os dois correrem ao mesmo tempo."""
from __future__ import annotations

import json
import re

import pytest

from contato import acesso_do_piloto as acesso
from contato import (
    complemento_do_pedido,
    db,
    dotacao_da_compra,
    leitura_do_termo,
    orcamento_da_prefeitura,
    verba_da_compra,
)
from tests.test_compra_em_andamento import abrir, banco, certo, piloto, quem  # noqa: F401
from tests.test_dotacao_da_compra import confirma, documento, guardado, os_papeis
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

# três códigos da Saúde: o que tem várias fontes na lei de 2026, o que tem uma, e o de um crédito aberto depois dela
VARIAS, UMA, FORA = "1131.10.301.0016.2110.33903000", "1131.10.302.0017.2111.33903000", "1131.10.301.0016.2999.33903000"
OUTRA = "1131.10.302.0017.2112.33903900"
DEPOIS = (
    "/2027", " - 2027", " 2027", "-2027", ".2027", "–2027", " | 2027", ", 2027", "; 2027", ": 2027", "(2027)", " (2027)", " (exercício 2027)", " exercício 2027", " - exercício de 2027", " / exercício financeiro 2027",
    " do orçamento de 2027", " ano 2027", " - 2026/2027", " 2026 e 2027", "/27", ".01500702/2027", ".01500702 2027", " fonte 2027",          # o ano
    " 31/12/2026", " - 31.12.2026", " de 31 de dezembro de 2026", " 2026-12-31", " 31122026",          # a data
    " R$ 1.500,00", " - R$ 250.000,00", " 1.500,00", " - 2500,00", " valor 9800",          # o valor
    " processo 123/2026", " - processo nº 1500/2026", " processo SEI 1250.01.0001904/2026-40", " PED-2026-339015", " - 0012026",          # o processo
    " (31) 3391-5600", " - 3391-5600", " 33915600", " - 31988887777", " tel. 3352 1700",          # o telefone
    " ficha 245", " - 245", " código reduzido 1023", " CEP 32013-650", " - 32013650", " matrícula 01345938", " - 01561088", " - 12 meses",          # os outros números das compras publicadas
    "\n2027", "\n\n2027", "\nExercício: 2027", "\nFonte: 2027", "\t2027", "\n- 2027",          # a quebra de linha
    f" e {OUTRA}/2027", f"/2027 e {OUTRA}", f" - 2027\n{OUTRA} - 2027")          # dois códigos na mesma frase


def _a_lei() -> dict[str, set[str]]:
    guardado, saem = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text()), {}
    for l in (dict(zip(guardado["campos"], x, strict=True)) for x in guardado["anos"]["2026"]):
        saem.setdefault(orcamento_da_prefeitura.codigo(l), set()).add(l["fonte"])
    return saem


LEI = _a_lei()


@pytest.fixture
def real(com_precos, banco, quem):  # noqa: F811
    """A lei do orçamento de verdade, e o cadastro de quem assina."""
    LIDOS.clear()
    with db.escrever(banco):
        orcamento_da_prefeitura.carregar(banco)
        banco.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123'")


def na_requisicao(banco, quem, codigo, termo=f"A despesa corre pela dotação {VARIAS}. A vigência é de 12 meses."):  # noqa: F811
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, {"codigo": codigo})
    return ate_a_requisicao(quem, termo=termo, compra=nova)


LIDOS: dict[str, list[str]] = {}          # o que já foi lido nesta compra, e o teste seguinte começa do zero


def confere_as_fontes(banco, site, compra, onde) -> list[str]:  # noqa: F811
    """Lê todo PDF que a compra já tem. A fonte de cada código, na frase e na coluna Fonte, é uma das que a lei traz para ele ou nenhuma. Volta as fontes da coluna.
    Os PDFs saem do campo da verba e dos textos guardados. Quando uma escrita deixa os dois iguais ao que já foi lido nesta compra, os PDFs são os mesmos, e não se abrem de novo."""
    de_agora = banco.execute("SELECT DISTINCT ON (assunto, item_id) assunto, valor, confirmado FROM complemento_do_pedido WHERE processo_id = %s ORDER BY assunto, item_id, id DESC", (compra,)).fetchall()
    estado = json.dumps([dict(l) for l in de_agora], default=str) + guardado(banco, compra)
    if estado in LIDOS:
        return LIDOS[estado]
    papeis, coluna = os_papeis(site, compra), []
    for tipo, texto in papeis.items():
        for codigo, fonte in re.findall(r"(?<![\d.])(\d{4}\.\d\d\.\d{3}\.\d{4}\.\d{4}\.\d{8})((?:\.\d+)*)", texto):
            assert fonte == "" or fonte[1:] in LEI.get(codigo, ()), (onde, tipo, codigo, fonte)
    if "requisicao" in papeis:
        tabela = papeis["requisicao"].split("Elemento da despesa Fonte", 1)[1][:600]
        linhas = re.findall(r"(\d{4}) [^\d]*?(?:33903000|33903900|material de consumo|serviços de empresa)(?: (\d{4,8})(?! \d{4} \d{8}))?", tabela)
        assert linhas, (onde, tabela)
        coluna = [fonte for _, fonte in linhas]
        for acao, fonte in linhas:
            assert fonte == "" or any(fonte in f for c, f in LEI.items() if c.split(".")[4] == acao), (onde, acao, fonte)
    LIDOS[estado] = coluna
    return coluna


def do_formulario(corpo: str) -> dict[str, str]:
    """A resposta que a página mandaria sem ninguém mexer em nada."""
    marcada = re.search(r'name="dotacao" type="radio" value="([^"]*)" checked', corpo)
    return {"dotacao": marcada[1] if marcada else "", "dotacao_mais": re.search(r'name="dotacao_mais" value="([^"]*)"', corpo)[1]}


def guarda(site, compra, campos, pessoa="saude"):  # noqa: F811
    return site.abre(pessoa, "/completar", campos={"processo": str(compra), "so": "verba", "acao": "verba", **campos})


def verbas(quem, compra):  # noqa: F811
    return [v["codigo"] for v in certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["pedido"]["dotacao"]["verbas"]]


# ---- a busca, no Complete o pedido e em Trocar a verba

@pytest.mark.parametrize("codigo", [VARIAS, UMA, FORA])
def test_o_que_vem_depois_do_codigo_na_busca_nao_vira_fonte(banco, quem, real, site, codigo):  # noqa: F811
    compra, gravou = na_requisicao(banco, quem, f"{VARIAS}.01500702"), 0
    for x in DEPOIS:
        r = guarda(site, compra, {"dotacao": "outra", "dotacao_mais": codigo + x.replace("|", " ")})
        assert r["statusCode"] in (303, 400), x
        if r["statusCode"] == 303:
            gravou += 1
            [posta] = verbas(quem, compra)
            assert posta.removeprefix(codigo).lstrip(".") in ("", *LEI.get(codigo, ())), (x, posta)
            assert codigo != UMA or posta == f"{UMA}.{next(iter(LEI[UMA]))}", "a fonte que é uma só entra sozinha"
        confere_as_fontes(banco, site, compra, x)
    assert gravou >= 20, "a regra não é recusar tudo"


def test_no_complete_o_pedido_a_mesma_regra(banco, quem, real, site):  # noqa: F811
    compra = abrir(quem["saude"])
    corpo = site.pagina("saude", "/completar", f"processo={compra}")
    valor = lambda nome: (re.search(rf'name="{nome}"[^>]*value="([^"]*)"', corpo) or re.search(rf'name="{nome}"[^>]*>([^<]*)', corpo))[1]          # noqa: E731
    comum = {"processo": str(compra), "acao": "confirmar", "plano": "sim", "endereco": "Rua das Flores, 10", "prioridade": "média", "vinculo": "", "cada_dias": "30", **{n: valor(n) for n in ("motivo", "data", "partes", "prazo_dias")}}
    gravou = 0
    for x in DEPOIS:
        r = site.abre("saude", "/completar", campos={**comum, "dotacao": "outra", "dotacao_mais": VARIAS + x.replace("|", " ")})
        assert r["statusCode"] in (303, 400), x
        gravou += r["statusCode"] == 303
        confere_as_fontes(banco, site, compra, x)
    assert gravou >= 20
    assert confere_as_fontes(banco, site, ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=compra), "a compra inteira")


# ---- o que já estava gravado, e o que o sistema lê sozinho

@pytest.mark.parametrize("valor", [{"codigo": f"{VARIAS}.2027"}, {"codigo": VARIAS, "fonte": "2027"}, {"codigo": f"{VARIAS}/2027"}, {"codigo": f"{UMA}.2026", "outras": [{"codigo": f"{FORA} - Fonte 2027"}]}])
def test_a_compra_de_antes_com_o_ano_gravado_como_fonte_nao_o_imprime(banco, quem, real, site, valor):  # noqa: F811
    compra = na_requisicao(banco, quem, f"{VARIAS}.01500702", termo=f"A despesa corre pela dotação {VARIAS}.2027. A vigência é de 12 meses.")
    with db.escrever(banco):
        banco.execute("UPDATE parte_do_documento SET texto = replace(texto, %s, %s) WHERE processo_id = %s", (verba_da_compra.MARCA, f"{VARIAS}.2027", compra))          # o texto de antes da marca
        banco.execute("UPDATE complemento_do_pedido SET valor = %s WHERE processo_id = %s AND assunto = 'dotacao'", (json.dumps(valor), compra))
    confere_as_fontes(banco, site, compra, valor)
    assert "2027" not in " ".join(verbas(quem, compra))
    # a página pede a fonte que falta, e guardar sem mexer em nada também não traz o ano de volta
    corpo = site.pagina("saude", "/completar", f"processo={compra}&so=verba")
    assert "Fonte do dinheiro" in corpo.split("<template", 1)[0] and "2027" not in json.dumps(do_formulario(corpo))
    assert guarda(site, compra, do_formulario(corpo))["statusCode"] == 303
    confere_as_fontes(banco, site, compra, valor)


def test_a_compra_sem_o_campo_passa_o_codigo_dos_documentos_sem_o_que_vem_do_lado(banco, quem, real, site):  # noqa: F811
    compra = na_requisicao(banco, quem, f"{VARIAS}.01500702")
    for x in DEPOIS:
        with db.escrever(banco):
            banco.execute("DELETE FROM complemento_do_pedido WHERE processo_id = %s AND assunto = 'dotacao'", (compra,))
            banco.execute("UPDATE parte_do_documento p SET texto = %s FROM documento_do_processo d WHERE d.id = p.documento_id AND d.tipo = 'termo_de_referencia' AND p.processo_id = %s",
                          (f"A despesa corre pela dotação {VARIAS}{x}. A vigência é de 12 meses.", compra))
        with acesso.acao_do_usuario(banco, quem["saude"]) as a:
            assert complemento_do_pedido.dos_documentos_para_o_campo(a, quem["saude"], compra, "saude", []), x
        confere_as_fontes(banco, site, compra, x)


def test_o_que_o_redator_escreve_ou_copia_da_compra_de_modelo_e_o_termo_pronto():
    """O texto do redator e o copiado de outra compra guardam a marca, e a verba sai do campo. O termo trazido pronto passa pelo mesmo leitor."""
    um = {"valor": {"codigo": f"{VARIAS}.01600000"}, "confirmado": True}
    for x in DEPOIS:
        guardada = verba_da_compra.parte_para_guardar({"titulo": "O dinheiro", "texto": f"A despesa corre pela dotação {VARIAS}{x}.", "quadros": [{"titulo": "Q", "cabeca": ["a"], "linhas": [[f"{VARIAS}{x}"]]}]}, [um["valor"]])
        na_tela = verba_da_compra.parte_na_tela(guardada, um)
        for texto in (na_tela["texto"], na_tela["quadros"][0]["linhas"][0][0]):
            assert VARIAS in texto and set(re.findall(rf"{re.escape(VARIAS)}\.(\d{{8}})", texto)) == {"01600000"}, (x, texto)
        lido = leitura_do_termo.codigo_da_dotacao.codigos(f"Dotação: {VARIAS}{x}")
        assert lido and all(c[31:] in ("", *LEI[VARIAS]) for c in lido if c.startswith(VARIAS)), (x, lido)


def test_a_sugestao_ja_vem_com_a_fonte_da_lei_e_sem_clique_nenhum(quem, real, site):  # noqa: F811
    compra = abrir(quem["saude"])
    corpo = site.pagina("saude", "/completar", f"processo={compra}")
    campos = do_formulario(corpo)
    assert campos["dotacao_mais"] == "" and campos["dotacao"][31:] in LEI[campos["dotacao"][:30]] and "Fonte do dinheiro" not in corpo.split("<template", 1)[0]
    assert guarda(site, compra, campos)["statusCode"] == 303 and verbas(quem, compra) == [campos["dotacao"]]


# ---- a escolha na lista

def test_a_pessoa_escolhe_na_lista_e_o_numero_escrito_so_deixa_a_opcao_marcada(quem, real, banco, site):  # noqa: F811
    compra = na_requisicao(banco, quem, f"{VARIAS}.01500702")
    abre = lambda procura: site.pagina("saude", "/completar", f"processo={compra}&so=verba&procura={procura}").split("<template", 1)[0]          # noqa: E731
    marcadas = lambda corpo: re.findall(r'<option value="(\d*)" selected', corpo)          # noqa: E731
    sem = abre(VARIAS)
    assert "fontes para este código" in sem and marcadas(sem) == [] and do_formulario(sem)["dotacao_mais"] == f"{VARIAS}~"
    assert all(f'<option value="{f}">' in sem for f in LEI[VARIAS]) and '<option value="2600">2600 Transferências Fundo a Fundo' in sem
    assert do_formulario(abre(f"{VARIAS}.1600"))["dotacao_mais"] == f"{VARIAS}.{next(f for f in LEI[VARIAS] if f[1:5] == '1600')}", "a fonte da lei escrita de outro jeito já vem marcada"
    assert do_formulario(abre(UMA))["dotacao_mais"] == f"{UMA}.{next(iter(LEI[UMA]))}"
    fora = abre(FORA)
    assert "Este código não está na lei do orçamento que o sistema tem." in fora and marcadas(fora) == []
    sobra = abre(f"{VARIAS}.22600000")          # o dinheiro que sobrou do ano anterior, como nas compras publicadas
    assert marcadas(sobra) == [] and '<option value="22600000">' in sobra and "O número 22600000 não está na lei do orçamento para este código. Escolha a fonte na lista." in sobra
    for dita, fica in ((f"{FORA}~2600", f"{FORA}.2600"), (f"{VARIAS}~22600000", f"{VARIAS}.22600000"), (f"{VARIAS}/2027~01600000", f"{VARIAS}.01600000"), (f"{VARIAS}.01600000~", VARIAS), (f"{FORA}~", FORA)):
        assert guarda(site, compra, {"dotacao": "outra", "dotacao_mais": dita})["statusCode"] == 303 and verbas(quem, compra) == [fica]
        campos = do_formulario(site.pagina("saude", "/completar", f"processo={compra}&so=verba"))
        assert guarda(site, compra, campos)["statusCode"] == 303 and verbas(quem, compra) == [fica], "abrir a página e guardar de novo não muda a fonte"
    guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{VARIAS}~22600000"})
    [linha] = [q["linhas"] for q in documento(quem["saude"], compra)[1]["previsao"]["quadros"] if q["titulo"] == "Dotação orçamentária"][0]
    assert linha[3] == "22600000" and linha[1].startswith("2110 ") and linha[2] == "material de consumo", "a outra fonte da mesma ação leva os nomes que estão na lei"
    recusa = guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{FORA}~2027"})
    assert recusa["statusCode"] == 400 and "não está na lista oficial" in recusa["body"] and verbas(quem, compra) == [f"{VARIAS}.22600000"]


# números de oito algarismos que não são fonte de VARIAS nem de UMA. Quase todos passam pela tabela do Tesouro, que só olha quatro algarismos deles (conferência de 01/01/2027)
PARECIDOS = (
    "0150/2026", "0160/2026", "0162/2026", "0170/2026", "0154/2025", "0266/2026", "0275/2027", "1150/2026", "1171/2026", "2150/2026", "3170/2025", "0189/2026",          # o processo
    "31/12/2026", "01.01.2027", "20261231", "15-02-2026", "2027-01-04",          # a data
    "3250-0123", "3260-0180", "3160-0456", "2160-0100", "3275-1234", "3950-1234", "3262-1010", "3391-5600", "02660123", "32500123",          # o telefone
    "32600-180", "32604-115", "32660-020", "31710-400", "32621-030", "32631-210", "32700-050", "32752-160", "32013-650", "32600180")          # o CEP
SO_NUMEROS = [re.sub(r"\D", "", x) for x in PARECIDOS]


def test_so_a_fonte_que_a_lei_traz_para_o_codigo_vem_escolhida():
    from contato import fonte_do_dinheiro as f
    assert len(set(SO_NUMEROS)) >= 30 and all(len(n) == 8 for n in SO_NUMEROS) and sum(bool(f.oficial(n)) for n in SO_NUMEROS) >= 25, "a prova é com o número que a tabela aceita"
    lei = [f"{c}.{x}" for c, fontes in LEI.items() for x in fontes]
    for codigo, fontes in LEI.items():
        da_lei = f.da_lei(codigo, lei)
        assert set(da_lei) == fontes and all(f.escolher(x, da_lei) == x for x in fontes), codigo
        for n in SO_NUMEROS:
            assert f.escolher(n, da_lei) in ("", *fontes), (codigo, n)
    for n in SO_NUMEROS:
        assert f.escolher(n, sorted(LEI[VARIAS])) == "" == f.escolher(n, []), n


def test_o_numero_parecido_aparece_na_lista_e_nunca_ja_escolhido(quem, real, banco, site):  # noqa: F811
    """Pela página que abre com o código escrito num texto, e pelo envio direto. Quem guarda sem escolher não põe o número no papel."""
    from contato import fonte_do_dinheiro as f
    compra = na_requisicao(banco, quem, f"{VARIAS}.01500702")
    vistos = 0
    for n in SO_NUMEROS:
        for codigo in (VARIAS, UMA, FORA):
            corpo = site.pagina("saude", "/completar", f"processo={compra}&so=verba&procura={codigo}.{n}").split("<template", 1)[0]
            marcadas, unica = re.findall(r'<option value="(\d*)" selected', corpo), next(iter(LEI[UMA]))
            assert n not in marcadas and do_formulario(corpo)["dotacao_mais"] in (f"{codigo}~", codigo, *([f"{UMA}~{unica}", f"{UMA}.{unica}"] if codigo == UMA else [])), (n, codigo)
            if f.oficial(n):
                vistos += 1
                assert f'<option value="{n}">' in corpo and (codigo == FORA or f"O número {n} não está na lei" in corpo), (n, codigo)
        for codigo in (VARIAS, FORA):
            if guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{codigo} - {n}"})["statusCode"] == 303:
                assert verbas(quem, compra) == [codigo], n
    assert vistos >= 75
    guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{VARIAS} - {SO_NUMEROS[0]}"})
    assert confere_as_fontes(banco, site, compra, "o número parecido") == [""]
    assert guarda(site, compra, {"dotacao": "outra", "dotacao_mais": f"{VARIAS}~{SO_NUMEROS[0]}"})["statusCode"] == 303, "escolhido na lista, vale"


def test_a_lista_oficial():
    from contato import fonte_do_dinheiro as f
    da_lei = set().union(*LEI.values())
    assert len(f.DO_TESOURO) == 98 and len(da_lei) == 63 and all(f.oficial(x) == x for x in da_lei), "toda fonte da lei passa"
    assert [f.oficial(x) for x in ("1500", "1.500.000", "22600000", "2600", 1500, "", None)] == ["1500", "01500000", "22600000", "2600", "1500", "", ""]
    assert not [n for n in range(2000, 2100) if f.oficial(n)] and not [n for n in ("33915600", "01345938", "01561088", "32013650", "31122026", "150", "15000", "21000000", "2260000000") if f.oficial(n)]
    assert f.da_lei("1131.10.301.0016.2110.33903025", [f"{VARIAS}.01600000", f"{UMA}.01500000"]) == ["01600000"]
    assert [f.escolher(x, ["01600000"]) for x in ("2027", "1600", "2600", "22600000", "")] == ["01600000", "01600000", "01600000", "", "01600000"]
    assert [f.escolher(x, ["01500000", "21600000"]) for x in ("2027", "1600", "2600", "")] == ["", "21600000", "", ""] and f.escolher("1500", []) == ""


def test_o_numero_ao_lado_do_codigo_no_texto_e_recusado_e_nao_some():
    um = {"valor": {"codigo": f"{VARIAS}.01600000"}, "confirmado": True}
    for x in ("/2027", " - 2027", ".2027", " - 245", " - 3391"):
        with pytest.raises(dotacao_da_compra.DotacaoInvalida):
            dotacao_da_compra.do_texto(um, f"A dotação é a {verba_da_compra.MARCA}.", f"A dotação é a {VARIAS}{x}.")
