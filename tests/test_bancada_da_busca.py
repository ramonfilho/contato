"""A bancada que mede a busca das compras parecidas no Mac, antes de publicar (scripts/bancada_da_busca, Decisão 233): a conta e o conjunto de resposta
conhecida, os conjuntos fechados, a cópia da base com a conferência dela, a versão rodada num processo à parte e o arquivo da medida.
O ar é um segundo esquema do Postgres de teste, o vetor é inventado e o programa do Claude é um roteiro que escolhe pela palavra em comum. Nada sai para a rede."""
from __future__ import annotations

import base64
import gzip
import itertools
import json
import random
import re
import shutil
import stat
import struct
import sys
import threading
import time
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

from contato import acesso_do_piloto as acesso
from contato import db, documentos_da_compra, vetor_de_sentido
from contato.lambdas import compras_banco
from scripts.bancada_da_busca import __main__ as comando
from scripts.bancada_da_busca import conjuntos, conta, copia, medida, relatorio, roda, versoes
from tests.conftest import url_admin_teste
from tests.migracoes_reservadas import espera_as_reservadas
from tests.test_base_de_leitura import EDITAL, FORA, MUNICIPIO, TR, _compra_com_partes, _parte, _texto
from tests.vizinhos import TempoDoModulo

RAIZ = Path(__file__).resolve().parents[1]
K = conta._k
CHAVE = re.compile(r"\d{14}-1-\d{6}/\d{4}")


# ------------------------------------------------------------------------------------------------------------------------------- a conta

def test_o_conjunto_conhecido_bate_e_pega_o_erro_de_24_de_dezembro(monkeypatch):
    """O programa antigo só tirava a compra à parte pelo nome do campo, e a que vinha como valor contava como certa."""
    from scripts.bancada_da_busca import compras
    conta.confere_o_conhecido()
    monkeypatch.setattr(compras, "_lugar", lambda campos, marcas: "a_parte" if compras.A_PARTE.intersection(campos) else "parecidas" if compras.PARECIDAS.intersection(campos) else "certas")
    with pytest.raises(conta.GabaritoEstranho, match="resposta conhecida"):
        conta.confere_o_conhecido()


@pytest.mark.parametrize("como", [
    {"a_parte": [K(2)]}, {"nao_vale": {"motivo": "outro público", "compras": [K(2)]}}, {"quase_iguais": [{"chave_da_compra": K(2), "situacao": "a_parte"}]},
    {"outras_do_mesmo_objeto": [{"linhas_da_compra": [K(2)], "situacao": "À parte"}]}, {"aceitas": [{"chave": K(2), "status": "não vale"}]},
    {"outras": {K(2): "a_parte"}}, {"outras": {K(2): {"situacao": "nao_vale"}}}])
def test_a_compra_a_parte_sai_venha_como_nome_ou_como_valor(como):
    assert conta.separa({"chave_da_compra": K(1), **como}) == {"certas": [K(1)], "aceitas": [], "a_parte": [K(2)], "parecidas": []}


def test_a_que_vale_fica_ao_lado_e_a_citada_numa_frase_nao_conta():
    separado = conta.separa({"conjunto": "compra_real", "chave_da_compra": K(1), "linhas_da_compra": [K(1), K(11)], "titulos_dos_documentos": [{"chave": K(1), "situacao": "citou"}],
                             "quase_iguais": [{"chave_da_compra": K(2), "situacao": "vale", "motivo": f"é a {K(3)} com outro número"}]})
    assert separado == {"certas": [K(1), K(11)], "aceitas": [K(2)], "a_parte": [], "parecidas": []}


@pytest.mark.parametrize(("gabarito", "motivo"), [
    ({"chave_da_compra": K(1), "outras_do_mesmo_objeto": [{"chave_da_compra": K(2)}]}, "não diz se vale"),
    ({"chave_da_compra": K(1), "campo_novo": [K(2)]}, "campo_novo"),
    ({"certas": [K(1)], "a_parte": [K(1)]}, "à parte"),
    ({"conjunto": "compra_real", "chave_da_compra": "nenhuma"}, "compra_real"),
    ({"conjunto": "nunca_comprada", "certas": [K(1)]}, "nunca_comprada"),
    ({"aceitas": [K(1)]}, "não diz qual é a certa"),
    ({"conjunto": "nunca_comprada", "parecidas": [K(1)], "a_parte": [K(1)]}, "nas parecidas e nas que ficam à parte")])
def test_gabarito_que_a_conta_nao_entende_para_em_vez_de_virar_certa(gabarito, motivo):
    with pytest.raises(conta.GabaritoEstranho, match=motivo):
        conta.separa(gabarito)


def test_o_gabarito_que_nao_fala_de_parecida_nao_vira_certo_nem_errado(pasta):
    """O gabarito dos 22 pedidos de coisa nunca comprada do conjunto de 122 é de antes da Decisão 169 e não tem o campo das parecidas. A bancada lia isso como "não há", e contava 18 de 22."""
    nunca = {"conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "quase_iguais": []}
    diz = lambda **mais: conta.separa({**nunca, **mais})["parecidas"]
    assert diz() is None and diz(parecidas=None) is None and diz(parecidas=[]) == [] and diz(parecidas=[{"chave_da_compra": K(3)}]) == [K(3)] and diz(detalhes={"Parecidas": []}) == []
    assert conta.separa({"certas": [K(1)]})["parecidas"] == []            # na compra real ninguém precisa dizer
    (pasta / "p.json").write_text(json.dumps([{"n": n, "pedido": f"coisa que ninguém comprou {n}"} for n in (1, 2, 3)]))
    (pasta / "g.json").write_text(json.dumps([{"n": 1, **nunca}, {"n": 2, **nunca, "parecidas": []}, {"n": 3, **nunca, "parecidas": [K(3)]}]))
    resumo = conjuntos.guardar("tres", "fixo", pasta / "p.json", pasta / "g.json")
    assert [resumo[f"nunca_comprada_{x}"] for x in ("sem_gabarito", "sem_parecida", "com_parecida")] == [1, 1, 1]
    calado, sem, com = conjuntos.abrir("tres")["casos"]
    tela = lambda caso, disse, primeira=9: conta.julga(caso, {"cartoes": [[K(primeira)], [K(8)], [K(7)]], "lista": [], "selecionada": None, "disse": disse})
    for disse in ("nenhuma", "parecida", "escolheu", "falhou"):
        soma = conta.soma([tela(calado, disse)])
        assert soma["sem_gabarito"] == 1 and conta.contra_a_regua(soma)["nunca_compradas"] is None
    regua = conta.contra_a_regua(conta.soma([tela(calado, "nenhuma"), tela(sem, "nenhuma"), tela(com, "parecida", 3)]))["nunca_compradas"]
    assert (regua["certos"], regua["de"]) == (2, 2)
    # a medida lista o pedido, e ele não entra em número nenhum
    linhas = [*_linhas(*[1] * 10), tela(sem, "nenhuma"), tela(calado, "nenhuma"), {**tela(calado, "parecida"), "n": "7"}]
    texto = relatorio.texto(_uma_medida(versoes=[_versao("versão medida", "b", linhas, [2.0])], comparacao=None, e_o_do_ar=True))
    assert "- Fora da conta, sem gabarito: 2 pedidos (1, 7). O gabarito não diz se Contagem tem compra parecida." in texto and "- Nas nunca compradas: são 1 de 1." in texto


def test_o_conjunto_guardado_pela_bancada_antiga_e_recusado(pasta):
    """Ela gravava a mesma lista vazia para o gabarito que diz que não há parecida e para o que não diz nada."""
    conjuntos.guardar("antigo", "fixo", *_conjunto(pasta, 1))
    conjunto = conjuntos.abrir("antigo")
    conjuntos.gravar_de_uma_vez(conjuntos._arquivo("antigo"), gzip.compress(json.dumps({k: v for k, v in conjunto.items() if k != "formato"}).encode()))
    with pytest.raises(conjuntos.ConjuntoRecusado, match="bancada mais antiga"):
        conjuntos.abrir("antigo")


def test_a_compra_fora_da_copia_sai_da_conta():
    caso = {"n": "1", "certas": [K(1)], "aceitas": [], "a_parte": [], "parecidas": []}
    resposta = {"cartoes": [[K(5)]], "lista": [[K(5)]], "selecionada": None, "disse": "nenhuma"}
    assert conta.julga(caso, resposta, {K(5)})["tipo"] == "fora_da_base" and conta.julga(caso, resposta, {K(1)})["certa_nas_3"] is None
    # a que deu origem saiu da base, mas outra que vale está nela, ou outra publicação da mesma compra: o pedido continua
    assert conta.julga({**caso, "aceitas": [K(5)]}, resposta, {K(5)})["aceita_nas_3"] == 1
    assert conta.julga(caso, resposta, {K(5)}, {K(5): K(1), K(1): K(1)})["certa_nas_3"] == 1


def test_o_cartao_vale_pela_compra_que_ele_mostra():
    """Uma versão que juntasse compras diferentes num cartão acertaria mais só por juntar. Quem diz o que é a mesma compra é a base do dia."""
    caso = {"n": "1", "certas": [K(1)], "aceitas": [K(3)], "a_parte": [K(2)], "parecidas": []}
    julga = lambda *cartoes, compra_de=None: conta.julga(caso, {"cartoes": list(cartoes), "lista": list(cartoes), "selecionada": cartoes[0], "disse": "escolheu"}, compra_de=compra_de)
    junta = julga([K(2), K(1)], [K(8), K(1)], [K(9)])
    assert (junta["certa_nas_3"], junta["aceita_nas_3"], junta["certa_na_lista"], junta["aceita_selecionada"], junta["a_parte_em_primeiro"]) == (None, None, None, False, True)
    assert junta["cartoes_que_juntam_outra"] == 2
    # a republicação que a base do dia junta vale, mesmo quando a versão não a juntou, e mesmo quando o gabarito a deixou à parte, porque é a própria certa
    base = {K(1): K(1), K(11): K(1), K(2): K(1), K(31): K(3), K(3): K(3)}
    assert julga([K(11)], [K(8)], [K(9)], compra_de=base)["certa_nas_3"] == 1 and julga([K(8)], [K(31)], [K(9)], compra_de=base)["aceita_nas_3"] == 2
    republicada = julga([K(1), K(11)], [K(8)], [K(9)], compra_de=base)
    assert republicada["cartoes_que_juntam_outra"] == 0 and republicada["aceita_selecionada"]
    deixada = julga([K(2)], [K(8)], [K(9)], compra_de=base)
    assert (deixada["certa_nas_3"], deixada["aceita_selecionada"], deixada["a_parte_em_primeiro"]) == (1, True, False) and deixada["a_parte_que_sao_certas"] == 1


def test_trocar_a_publicacao_por_outra_da_mesma_compra_nao_muda_a_conta():
    """A propriedade que faltava nas duas primeiras versões. Qualquer publicação do gabarito ou da resposta pode virar outra da mesma compra, e a linha do pedido é a mesma."""
    sorteio, base = random.Random(398), {K(n): K(n - n % 3) for n in range(3, 45)}                         # 14 compras, com três publicações cada uma
    irma = lambda k: sorteio.choice([x for x, compra in base.items() if compra == base[k]])
    algumas = lambda ate: sorteio.sample(sorted(base), sorteio.randint(0, ate))
    vistas = set()
    for _ in range(400):
        caso = {"n": "1", "certas": algumas(1), "aceitas": algumas(2), "a_parte": algumas(4), "parecidas": algumas(2)}
        cartoes = [[k] for k in sorteio.sample(sorted(base), 3)]
        resposta = {"cartoes": cartoes, "lista": cartoes + [[k] for k in algumas(6)], "selecionada": sorteio.choice([None, *cartoes]), "disse": sorteio.choice(["escolheu", "parecida", "nenhuma"])}
        outra = {k: [[irma(p) for p in c] for c in v] if k in ("cartoes", "lista") else [irma(v[0])] if k == "selecionada" and v else v for k, v in resposta.items()}
        linha = conta.julga(caso, resposta, compra_de=base)
        assert conta.julga({k: v if k == "n" else [irma(p) for p in v] for k, v in caso.items()}, outra, compra_de=base) == linha
        vistas.add((linha["tipo"], linha.get("aceita_nas_3"), linha["a_parte_em_primeiro"]))
    assert len(vistas) > 8                                    # o sorteio passou por certa em cada lugar, por à parte em primeiro e pelos outros tipos


def test_a_conta_recusa_numero_de_publicacao():
    """Compra só se compara com compra. Comparar com o número dava "diferente" calado, e era assim que uma conta nova podia nascer com a regra errada."""
    from scripts.bancada_da_busca import compras
    base = compras.Compras({K(2): K(1)})
    assert base.da(K(2)) == base.da(K(1)) != base.da(K(3)) and "9999" not in repr(base.da(K(1)))
    ninguem = frozenset()
    for errada in (lambda: base.da(K(1)) == K(1), lambda: K(1) in base.de([K(2)]) or base.da(K(1)) in [K(1)], lambda: compras.Resposta((K(1),), (), None, "nenhuma", 0),
                   lambda: compras.Resposta((), (), K(1), "nenhuma", 0), lambda: compras.Gabarito("1", ninguem, frozenset({K(1)}), ninguem, ninguem, 0)):
        with pytest.raises(TypeError, match="passe a publicação por Compras"):
            errada()


def _linhas(*lugares):
    """Um pedido de compra real por lugar em que a certa saiu (None fora das 3), selecionada quando está em primeiro."""
    return [{"n": str(i), "tipo": "certa", "disse": "escolheu", "leu": 20, "a_parte_em_primeiro": False, "cartoes_que_juntam_outra": 0, "a_parte_que_sao_certas": 0, "certa_na_lista": 1, "aceita_na_lista": 1,
             "certa_nas_3": x, "aceita_nas_3": x, "certa_selecionada": x == 1, "aceita_selecionada": x == 1} for i, x in enumerate(lugares, 1)]


def _nunca_compradas(*disse, parecida_em=()):
    """Um pedido de coisa nunca comprada por resposta do modelo. Os primeiros têm parecida em Contagem, e `parecida_em` diz em que cartão cada uma saiu (None fora das 3)."""
    comum = {"leu": 20, "a_parte_em_primeiro": False, "cartoes_que_juntam_outra": 0, "a_parte_que_sao_certas": 0}
    return [{"n": f"nunca {i}", "tipo": "nenhuma", "disse": d, **comum} if i > len(parecida_em) else
            {"n": f"nunca {i}", "tipo": "parecida", "disse": d, **comum, "parecida_na_lista": 1, "parecida_nas_3": parecida_em[i - 1], "parecida_selecionada": False} for i, d in enumerate(disse, 1)]


# o lote 17 na tarde de 24/12/2026, pela página no ar: 30 compras reais e 10 coisas nunca compradas, 7 delas com parecida em Contagem
DA_TARDE = [*_linhas(*[1] * 27, 2, None, None), *_nunca_compradas("parecida", "nenhuma", "nenhuma", "nenhuma", "parecida", "nenhuma", "nenhuma", *["nenhuma"] * 3, parecida_em=(1, None, None, None, None, None, 1))]


def test_a_regua_do_acerto_e_a_decisao_117():
    """O certo em 9 de cada 10 pedidos. A bancada usava "9 de 10 certo e 10 de 10 entre as opções", que é de outra tela, e reprovava o lote 17 com 28 e 27 de 30."""
    regua = lambda *linhas: conta.contra_a_regua(conta.soma(linhas))
    reais = regua(*DA_TARDE)["compras_reais"]
    assert reais["resultado"] == conta.PASSA and reais["contas"]["entre_as_3"] == {"certos": 28, "de": 30, "pede": 27, "passa": True}
    assert regua(*_linhas(*[1] * 26, *[None] * 4))["compras_reais"]["resultado"] == conta.NAO_PASSA
    # ela não diz o que é receber o certo, e quando as três leituras não concordam nenhuma é escolhida
    so_no_cartao = _linhas(*[1] * 9, None)
    so_no_cartao[0]["aceita_selecionada"] = False
    assert regua(*so_no_cartao)["compras_reais"]["resultado"] == conta.DEPENDE and [c["passa"] for c in regua(*so_no_cartao)["compras_reais"]["contas"].values()] == [True, True, False]
    assert regua() == {"resultado": None, "compras_reais": None, "nunca_compradas": None, "soma_que_nao_decide": None}
    assert all(conta._nove_de_dez(certos, de)["passa"] == (certos >= conta._nove_de_dez(certos, de)["pede"]) for de in range(1, 131) for certos in range(de + 1))


def test_na_coisa_nunca_comprada_o_certo_e_mostrar_a_parecida_quando_ha_uma():
    """"Óbvio que quando não tem mostra as parecidas." A bancada dava por certa a resposta "nenhuma" também nos 7 pedidos em que Contagem tem parecida, e contava 8 onde a página acertou 5."""
    regua = lambda *linhas: conta.contra_a_regua(conta.soma(linhas))
    r = regua(*DA_TARDE)
    assert r["nunca_compradas"] == {"resultado": conta.NAO_PASSA, "certos": 5, "de": 10, "pede": 9, "passa": False}
    # a soma vai ao lado, sem resultado nenhum, e os dois números não se misturam
    assert r["soma_que_nao_decide"] == {"entre_as_3": {"certos": 33, "de": 40}, "em_primeiro": {"certos": 32, "de": 40}, "ja_selecionada": {"certos": 32, "de": 40}}
    assert r["compras_reais"] == regua(*_linhas(*[1] * 27, 2, None, None))["compras_reais"]
    certos = lambda disse, **parecida: regua(*_nunca_compradas(disse, **parecida))["nunca_compradas"]["certos"]
    assert certos("nenhuma") == 1 and certos("parecida") == certos("escolheu") == 0                                              # sem parecida em Contagem, só "nenhuma"
    assert [certos("nenhuma", parecida_em=(onde,)) for onde in (None, 1, 3)] == [0, 1, 1] == [certos("parecida", parecida_em=(onde,)) for onde in (None, 1, 3)]      # com ela, só a parecida na tela
    assert regua(*_nunca_compradas(*["nenhuma"] * 9, "parecida"))["nunca_compradas"]["resultado"] == conta.PASSA and regua(*_nunca_compradas("nenhuma"))["soma_que_nao_decide"] is None


def test_o_resultado_depende_da_decisao_281_quando_os_numeros_nao_concordam():
    """O Ramon ainda não respondeu se os pedidos de coisa nunca comprada entram nos 9 em 10, nem se basta a certa estar entre as 3. Enquanto isso, só há veredito quando dá no mesmo."""
    resultado = lambda *linhas: conta.contra_a_regua(conta.soma(linhas))["resultado"]
    passa, nao_passa, so_entre_as_3 = _linhas(*[1] * 10), _linhas(*[None] * 10), _linhas(*[1] * 8, 2, 3)
    nunca, nunca_mal = _nunca_compradas(*["nenhuma"] * 10), _nunca_compradas(*["parecida"] * 10)
    assert (resultado(*passa), resultado(*passa, *nunca)) == (conta.PASSA, conta.PASSA) and (resultado(*nao_passa), resultado(*nao_passa, *nunca_mal)) == (conta.NAO_PASSA, conta.NAO_PASSA)
    assert {resultado(*passa, *nunca_mal), resultado(*nao_passa, *nunca), resultado(*so_entre_as_3), resultado(*so_entre_as_3, *nunca), resultado(*DA_TARDE)} == {"DEPENDE DA DECISÃO 281"}
    assert resultado(*nunca) is None                          # sem compra real na conta não há o que decidir


def _a_trava_deixa(texto):
    """Como o roteiro da publicação (dados/roda_lote_fila.sh, fora do repositório) lê a medida em 24/12/2026: as linhas embaixo de RESULTADO até a primeira vazia, pelo começo delas ou pelo
    que vem depois dos dois-pontos. Quem mudar o texto do arquivo e quebrar a leitura dele fica sabendo aqui."""
    linhas, ditos = texto.splitlines(), []
    for linha in itertools.takewhile(str.strip, linhas[linhas.index("RESULTADO") + 1:]):
        for parte in (linha, linha.partition(":")[2]):
            v = re.sub(r"^[\W\d_]+", "", "".join(c for c in unicodedata.normalize("NFKD", parte) if not unicodedata.combining(c)).lower())
            if re.match(r"(?:nao (?:passa|passou|podem?)\b|reprov|barrad|depende\b|duvida|sem (?:estimativa|medida)\b)", v):
                ditos.append("pela decisao 238 pode subir com o numero anotado" in v)
                break
            if re.match(r"(?:passa|passou|aprovad[oa]|podem? subir)\b", v):
                ditos.append(True)
                break
    return any(ditos) and all(ditos)


def test_a_trava_da_publicacao_so_deixa_o_que_passa():
    certas, nunca = _linhas(*[1] * 10), _nunca_compradas(*["nenhuma"] * 10)
    medida_de = lambda linhas, segundos=(2.0, 2.2), do_ar=(2.8, 3.2), **mais: relatorio.texto(_uma_medida(versoes=[_versao("versão do ar", "a", linhas, list(do_ar)), _versao("versão medida", "b", linhas, list(segundos))],
                                                                                                         comparacao=conta.compara(linhas, linhas), **mais))
    calado = [{"n": "9", "tipo": "sem_gabarito", "disse": "nenhuma", "leu": 20, "a_parte_em_primeiro": False, "cartoes_que_juntam_outra": 0, "a_parte_que_sao_certas": 0}]
    for texto, deixa in ((medida_de(certas), True), (medida_de([*certas, *nunca]), True), (medida_de([*certas, *nunca, *calado]), True), (medida_de(certas, (2.0, 3.1)), True),
                         (medida_de(DA_TARDE), False), (medida_de(_linhas(*[None] * 10)), False), (medida_de([*_linhas(*[None] * 10), *nunca]), False), (medida_de(_linhas(*[1] * 8, 2, 3)), False),
                         (medida_de(nunca), False), (medida_de(calado), False), (medida_de(certas, (3.2, 3.1)), False), (medida_de(certas, (2.0, 21.0)), False), (medida_de(certas, calibracao=None), False)):
        assert _a_trava_deixa(texto) is deixa, texto.split("RESULTADO\n")[1].split("\n\n")[0]


def test_o_arquivo_traz_a_decisao_117_com_os_dois_numeros_separados():
    texto = relatorio.texto(_uma_medida(versoes=[_versao("versão medida", "b", DA_TARDE, [2.0])], comparacao=None, e_o_do_ar=True))
    assert ("RESULTADO\n- Acerto, pela Decisão 117, o certo em 9 de cada 10 pedidos: DEPENDE DA DECISÃO 281. Os números abaixo levam a vereditos diferentes, e o Ramon ainda não respondeu quais deles valem.\n"
            "- Nas compras reais: são 28 entre as 3 opções, 27 no primeiro cartão e 27 já selecionadas, de 30. A régua pede 27, e a versão passa nas três leituras.\n"
            "- Nas nunca compradas: são 5 de 10. A régua pediria 9, e a versão não passa.\n"
            "- A soma dos dois não decide nada: são 33 entre as 3 opções, 32 no primeiro cartão e 32 já selecionadas, de 40.\n") in texto
    for frase in ('a peça fica pronta quando o redator recebe o certo em 9 de cada 10 pedidos?"', "22/12/2026 às 17:28:06",
                  '"117: o certo é a resposta devolver nenhuma e ir buscar em fontes fora, correto? E sim por enquanto, se não chegar uma arquitetura superior logo acima."',
                  "22/12/2026 às 17:37:57, Decisão 117, entrada 1297 do registro de decisões", "ela não diz se o certo é estar entre as 3, no primeiro cartão ou já vir selecionada",
                  "As duas dúvidas são a Decisão 281, aberta com o Ramon", '"Óbvio que quando não tem mostra as parecidas. Do contrário pra q elas serviriam?" (Ramon, 23/12/2026 às 12:47:27, Decisão 169'):
        assert frase in texto, frase
    assert re.search(r"compras reais, certa entre as 3 opções +28 de 30, PASSA +27 de 30\n", texto) and re.search(r"\n +nunca compradas +5 de 10, NÃO PASSA +9 de 10\n", texto)
    assert re.search(r"a soma dos dois, que não decide nada +33, 32, 32 de 40\n", texto) and "10 de 10" not in texto and "não tem entrada" not in texto
    # e o conjunto que só tem um dos dois tipos não traz a linha do outro, nem a soma
    so_reais = relatorio.texto(_uma_medida(versoes=[_versao("versão medida", "b", _linhas(1, 1), [2.0])], comparacao=None, e_o_do_ar=True))
    assert "Nas nunca compradas" not in so_reais and "A soma dos dois" not in so_reais and "sem gabarito" not in so_reais


def test_o_que_cada_conjunto_pode_decidir():
    """O fixo decide se um pacote sobe, pela régua das compras reais. O fecho da busca para o teste de janeiro só sai de conjunto inédito."""
    do_conjunto = lambda linhas=None, **mais: next(x for x in relatorio.texto(_uma_medida(**({"versoes": [_versao("versão medida", "b", linhas, [2.0])], "comparacao": None, "e_o_do_ar": True} if linhas else {}), **mais)).splitlines()
                                                   if x.startswith("Conjunto:"))
    assert "É fixo: decide se um pacote sobe, pela régua das compras reais, e compara versões. O fecho da busca para o teste de janeiro só sai de conjunto inédito." in do_conjunto()
    assert "É inédito, conferido agora" in do_conjunto(inedito=True) and "só de conjunto assim sai o fecho da busca para o teste de janeiro" in do_conjunto(inedito=True)
    assert "Não decide se a versão sobe: a parecida já foi usada (x.json): 1 pedido (2)." in do_conjunto(inedito=True, por_que_nao_decide=["a parecida já foi usada (x.json): 1 pedido (2)"])
    assert "Não decide se a versão sobe: nenhuma compra real entrou na conta." in do_conjunto(_nunca_compradas("nenhuma"))
    veredito = lambda **mais: {k: v for k, v in _uma_medida(**mais)["resultado"].items() if k in ("decide", "pode_fechar_a_busca")}
    assert veredito() == {"decide": True, "pode_fechar_a_busca": False} and veredito(inedito=True) == {"decide": True, "pode_fechar_a_busca": True}
    assert veredito(inedito=True, por_que_nao_decide=["x"]) == {"decide": False, "pode_fechar_a_busca": False}


def test_outra_compra_do_mesmo_objeto_tambem_e_certa():
    """Decisão 133. Em 24/12/2026 o arquivo dizia NÃO PASSA para uma versão com 8 certas pela compra de origem e 2 por outra que vale, em 10."""
    linhas = []
    for i in range(1, 11):
        caso = {"n": str(i), **conta.separa({"conjunto": "compra_real", "chave_da_compra": K(i), "outras_do_mesmo_objeto": [{"chave_da_compra": K(100 + i), "situacao": "vale"}]})}
        primeira = K(100 + i) if i > 8 else K(i)
        linhas.append(conta.julga(caso, {"cartoes": [[primeira], [K(500 + i)], [K(600 + i)]], "lista": [], "selecionada": [primeira], "disse": conta.IGUAL}))
    soma = conta.soma(linhas)
    assert conta.contra_a_regua(soma)["compras_reais"]["resultado"] == conta.PASSA and conta.contra_a_regua(soma, "certa")["compras_reais"]["resultado"] == conta.NAO_PASSA
    texto = relatorio.texto(_uma_medida(versoes=[_versao("versão medida", "b", linhas, [2.0])], comparacao=None, e_o_do_ar=True))
    # os dois números, a frase do Ramon, e o veredito pela que vale
    assert "o certo em 9 de cada 10 pedidos: PASSA.\n- Nas compras reais: são 10 entre as 3 opções, 10 no primeiro cartão e 10 já selecionadas, de 10. A régua pede 9, e a versão passa nas três leituras.\n" in texto
    assert "Se o mesmo objeto implicar em um documento que seja realmente parecido, sim." in texto and "23/12/2026 às 07:45:55, Decisão 133" in texto
    assert re.search(r"compras reais, certa no primeiro cartão +10 de 10, PASSA +9 de 10", texto)
    assert re.search(r"só com a compra que deu origem ao pedido +versão medida\n +certa entre as 3 opções +8 de 10\n +certa no primeiro cartão +8 de 10", texto)


def test_o_tempo_acima_de_3_segundos_e_a_decisao_238():
    limite = conta.contra_o_limite_do_tempo
    assert limite([2.0, 3.0])["resultado"] == conta.PASSA and limite([2.0, 3.0])["barrada"] is False
    um = limite([2.0, 3.01])
    assert (um["resultado"], um["acima_de_3_s"], um["barrada"]) == (conta.NAO_PASSA, 1, None)           # sem outra versão, só o número a anotar
    assert limite([2.0, 3.01], [2.0, 3.5])["barrada"] is False and limite([3.2, 3.01], [2.0, 3.5])["barrada"] is True
    assert limite([2.0, 20.1], [3.5, 3.5])["barrada"] is True                                           # acima de 20 s não sobe, nem com menos pedidos lentos
    # contra uma versão que não está no ar não há o que a decisão diga, e só acima de 20 s fica barrada
    assert limite([3.2, 3.01], [2.0, 3.5], False)["barrada"] is None and limite([2.0, 20.1], [3.5, 3.5], False)["barrada"] is True and limite([], [2.0])["barrada"] is None
    assert "pode subir com o número anotado, 1 de 2 entre 3 e 20 segundos, contra 1 na versão do ar" in relatorio.texto(_medida_com_tempo([2.0, 3.5], [2.0, 3.1]))
    assert "fica barrada, porque são 2 de 2 entre 3 e 20 segundos, contra 1 na versão do ar" in relatorio.texto(_medida_com_tempo([2.0, 3.5], [3.2, 3.1]))
    assert "fica barrada, com 1 pedido acima de 20 segundos" in relatorio.texto(_medida_com_tempo([2.0, 3.5], [2.0, 21.0]))
    # contra uma versão escolhida à mão, que pode não ser a do ar, sai o número, e nunca "pode subir"
    for da_nova in ([2.0, 3.1], [3.2, 3.1]):
        a_mao = relatorio.texto(_medida_com_tempo([2.0, 3.5], da_nova, escolhido_a_mao=True))
        assert "pode subir" not in a_mao and "barrada" not in a_mao and f"O número a anotar, pela Decisão 238, é {sum(s > 3 for s in da_nova)} de 2 entre 3 e 20 segundos, contra 1 na " in a_mao


def test_ganhou_e_perdeu_contra_o_ar():
    c = conta.compara(_linhas(1, 2, None, 1), _linhas(1, 1, 3, 2))
    assert c["certa_em_primeiro"] == {"ganhou": ["2"], "perdeu": ["4"], "chance_do_acaso": 1.0} and c["certa_entre_as_3"]["ganhou"] == ["3"]
    assert conta.chance(15, 3) == pytest.approx(0.0075, abs=1e-4) and conta.chance(0, 0) == 1.0


# -------------------------------------------------------------------------------------------------------------------- os conjuntos fechados

@pytest.fixture
def pasta(tmp_path, monkeypatch):
    for nome, valor in (("DADOS", tmp_path), ("PASTA", tmp_path / "bancada"), ("FECHADA", tmp_path / "bancada" / "nao_abrir"), ("USADAS", tmp_path / "bancada" / "compras_usadas.txt")):
        monkeypatch.setattr(conjuntos, nome, valor)
    return tmp_path


NA_COPIA = lambda n: f"{MUNICIPIO}-1-{(n - 1) % 4 + 1:06d}/2026"      # uma compra que a cópia inventada tem, com documento


def _conjunto(pasta, *certas, texto="comprar lanche inventado", chave=K):
    (pasta / "p.json").write_text(json.dumps([{"n": i, "pedido": f"{texto} {i}", "tipo": "edital", "forma": ""} for i, _ in enumerate(certas, 1)]))
    (pasta / "g.json").write_text(json.dumps({"feito_em": "hoje", "pedidos": [{"n": i, "certas": [chave(c)]} for i, c in enumerate(certas, 1)]}))
    return pasta / "p.json", pasta / "g.json"


def test_o_conjunto_guardado_nao_mostra_pedido_nem_compra(pasta):
    resumo = conjuntos.guardar("prova-a", "fixo", *_conjunto(pasta, 1, 2))
    assert resumo["pedidos"] == resumo["de_compra_real"] == 2 and "lanche" not in json.dumps(resumo) and K(1) not in json.dumps(resumo)
    (arquivo,) = conjuntos.FECHADA.glob("*")
    assert b"lanche" not in arquivo.read_bytes() and "nao_abrir" in (conjuntos.PASTA / "LEIA_ANTES.txt").read_text()
    aberto = conjuntos.abrir("prova-a")
    assert aberto["casos"][0] == {"n": "1", "pedido": "comprar lanche inventado 1", "tipo": "edital", "forma": None, "secretaria": None, "certas": [K(1)], "aceitas": [], "a_parte": [], "parecidas": []}
    with pytest.raises(conjuntos.ConjuntoRecusado, match="não se troca"):
        conjuntos.guardar("prova-a", "fixo", *_conjunto(pasta, 3))


def test_o_inedito_recusa_compra_usada_e_decide_uma_versao_so(pasta):
    base = {K(n): K(n) for n in range(1, 8)}
    with pytest.raises(conjuntos.ConjuntoRecusado, match="lista das compras usadas"):
        conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5), compra_de=base)
    conjuntos.guardar("prova-a", "fixo", *_conjunto(pasta, 1, 2))
    with pytest.raises(conjuntos.ConjuntoRecusado, match="rode antes o comando copiar"):
        conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5, texto="outro pedido"))
    with pytest.raises(conjuntos.ConjuntoRecusado, match=r"a compra certa já foi usada \(o conjunto prova-a\): 1 pedido \(2\)") as erro:
        conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5, 2, texto="outro pedido"), compra_de=base)
    assert K(2) not in str(erro.value) and "outro pedido" not in str(erro.value)
    origem = _conjunto(pasta, 5, 6, texto="outro pedido")
    conjuntos.guardar("novo", "inedito", *origem, compra_de=base)
    decide = lambda nome, commit: not conjuntos.por_que_nao_decide(conjuntos.abrir(nome), commit, base)
    # os dois arquivos de origem estão em texto aberto, e enquanto existirem quem constrói pode ter lido
    assert not decide("novo", "abc")
    for arquivo in origem:
        arquivo.unlink()
    assert decide("novo", "abc")
    conjuntos.anotar_medida("novo", "abc", Path("medida.txt"))
    assert decide("novo", "abc") and not decide("novo", "def") and decide("prova-a", "abc") and decide("prova-a", "def")      # o fixo decide pacote quantas vezes for preciso


@pytest.mark.parametrize(("fonte", "o_que"), [(fonte, o_que) for fonte in ("a lista das usadas", "o conjunto antigo", "provas/antiga.json", "provas/linhas.jsonl", "provas/enorme.json", "provas/sem_numero.json", "quem_escreve/rascunho.json")
                                              for o_que in ("certa", "que vale", "parecida", "texto") if (fonte, o_que) != ("a lista das usadas", "texto")])
def test_o_que_ja_foi_visto_tira_o_inedito_ao_guardar_e_ao_medir(pasta, fonte, o_que):
    """As três conferências acharam o mesmo defeito em lugares diferentes. Aqui estão todos: cada fonte, com a outra publicação da certa, da que vale ou da parecida, ou o texto escrito de
    outro jeito, na hora de guardar o conjunto e depois de ele guardado."""
    base = {K(n): K(n - n % 2) for n in range(2, 60)}                                                       # duas publicações por compra: a 10 e a 11, a 20 e a 21
    pares = {"certa": (K(11), "um pedido antigo"), "que vale": (K(21), "um pedido antigo"), "parecida": (K(53), "um pedido antigo"), "texto": (K(41), "PEDIDO  novo, com acentuacao")}
    motivo = {"certa": "a compra certa já foi usada", "que vale": "outra compra que vale já foi usada", "parecida": "a parecida já foi usada", "texto": "o texto já apareceu"}[o_que]
    qual = "2" if o_que == "parecida" else "1"
    (pasta / "provas").mkdir()
    trabalho = pasta / "quem_escreve"
    trabalho.mkdir()
    origem = trabalho / "p.json", trabalho / "g.json"

    def guardar(nome, tipo, *pedidos):
        origem[0].write_text(json.dumps([{"n": n, "pedido": pedido} for n, (pedido, _) in enumerate(pedidos, 1)]))
        origem[1].write_text(json.dumps([{"n": n, **gabarito} for n, (_, gabarito) in enumerate(pedidos, 1)]))
        conjuntos.guardar(nome, tipo, *origem, compra_de=base)
        for arquivo in origem:
            arquivo.unlink()

    def usar():
        """Devolve o arquivo que apaga o uso."""
        chave, pedido = pares[o_que]
        registro = {"n": 1, "pedido": pedido, "certas": [chave]}
        if fonte == "a lista das usadas":
            conjuntos.somar_usadas({chave}, "à mão")
            return conjuntos.USADAS
        if fonte == "o conjunto antigo":
            guardar("antigo", "fixo", (pedido, {"certas": [chave]}))
            return conjuntos._arquivo("antigo")
        arquivo = pasta / fonte
        arquivo.write_text({"linhas.jsonl": lambda: json.dumps(registro) + "\nisto não é JSON\n", "enorme.json": lambda: json.dumps({"n": 1, "pedidos": [registro], "resto": "x" * 16_000_000}),
                            "sem_numero.json": lambda: json.dumps({"linhas": [{"nome": "caso 1", "texto": pedido, "aceitas": [chave]}]})}.get(arquivo.name, lambda: json.dumps([registro]))())
        return arquivo
    novo = lambda: guardar("novo", "inedito", ("pedido novo, com acentuação", {"certas": [K(10)], "outras_do_mesmo_objeto": [{"chave": K(20), "situacao": "vale"}, {"chave": K(30), "situacao": "não vale"}]}),
                           ("coisa que ninguém comprou", {"conjunto": "nunca_comprada", "parecidas": [K(52)]}))
    guardar("outro", "fixo", ("um pedido que não tem nada com isso", {"certas": [K(50)]}))
    uso = usar()
    with pytest.raises(conjuntos.ConjuntoRecusado, match=rf"{motivo} \({fonte}\): 1 pedido \({qual}\)") as erro:
        novo()
    assert K(10) not in str(erro.value) and "acentua" not in str(erro.value)
    uso.unlink()
    for arquivo in origem:
        arquivo.unlink()
    novo()
    motivos = lambda commit="abc": conjuntos.por_que_nao_decide(conjuntos.abrir("novo"), commit, base)
    assert motivos() == []
    uso = usar()
    assert motivos() == [f"{motivo} ({fonte}): 1 pedido ({qual})"]
    uso.unlink()
    assert motivos() == []


@pytest.mark.parametrize("no_novo", ["certas", "aceitas", "parecidas"])
@pytest.mark.parametrize("no_antigo", ["certas", "aceitas", "parecidas"])
def test_a_regra_do_inedito_e_uma_so_para_toda_compra_do_gabarito(pasta, no_antigo, no_novo):
    """A certa, a que vale e a parecida são a resposta que o pedido espera. A parecida já usada passava, e o conjunto dizia que decidia."""
    gabarito = lambda lugar, chave, outra: {"n": 1, **{"certas": {"certas": [chave]}, "aceitas": {"certas": [outra], "aceitas": [chave]}, "parecidas": {"conjunto": "nunca_comprada", "parecidas": [chave]}}[lugar]}
    base = {**{K(n): K(n) for n in range(1, 9)}, K(2): K(1)}
    for nome, tipo, dado in (("antigo", "fixo", gabarito(no_antigo, K(1), K(5))), ("novo", "inedito", gabarito(no_novo, K(2), K(7)))):
        (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": f"pedido do {nome}"}]))
        (pasta / "g.json").write_text(json.dumps([dado]))
        if nome == "antigo":
            conjuntos.guardar(nome, tipo, pasta / "p.json", pasta / "g.json", compra_de=base)
    with pytest.raises(conjuntos.ConjuntoRecusado, match={"certas": "a compra certa", "aceitas": "outra compra que vale", "parecidas": "a parecida"}[no_novo] + r" já foi usada \(o conjunto antigo\): 1 pedido"):
        conjuntos.guardar("novo", "inedito", pasta / "p.json", pasta / "g.json", compra_de=base)


@pytest.mark.parametrize("registro", [
    lambda texto: [{"rot": "A1", "forma": "curta", "texto": texto, "votos": []}], lambda texto: {"telas": [{"caixa": {"texto_na_caixa": texto}, "cartoes": []}]},
    lambda texto: {"digitados": ["outro texto", texto]}, lambda texto: {"rodada": {"1": texto}}, lambda texto: texto])
def test_o_texto_do_pedido_e_procurado_em_todo_campo(pasta, registro):
    """Cada rodada de dezembro de 2026 deu um nome ao campo do pedido. Cinco arquivos da pasta de dados tinham pedidos guardados sem nenhum dos campos que a procura conhecia, e ela nem os abria."""
    base, solto = {K(n): K(n) for n in range(1, 9)}, pasta / "rodada" / "saidas.json"
    solto.parent.mkdir()
    conjuntos.guardar("algum", "fixo", *_conjunto(pasta, 1))
    guardar = lambda: conjuntos.guardar("novo", "inedito", *_conjunto(pasta, 5, 6, texto="locar tendas, com montagem"), compra_de=base)
    visto = "o texto já apareceu (rodada/saidas.json): 1 pedido (2)"
    solto.write_text(json.dumps(registro("Locar tendas com montágem 2")))
    with pytest.raises(conjuntos.ConjuntoRecusado, match=re.escape(visto)):
        guardar()
    solto.unlink()
    guardar()
    for origem in ("p.json", "g.json"):
        (pasta / origem).unlink()
    motivos = lambda: conjuntos.por_que_nao_decide(conjuntos.abrir("novo"), "abc", base)
    assert motivos() == []
    solto.write_text(json.dumps(registro("LOCAR TENDAS com montagem (2)")))
    assert motivos() == [visto]
    solto.write_text(json.dumps(registro("alguém pediu para locar tendas, com montagem 2, e a página respondeu")))      # no meio de outro texto não conta
    assert motivos() == []


def test_o_que_nao_foi_visto_continua_inedito(pasta):
    """A compra que o gabarito antigo diz que não vale, a que está numa lista sem pedido nenhum e a parecida que ninguém usou não tiram o inédito."""
    conjuntos.guardar("visto", "fixo", *_conjunto(pasta, 1))
    (pasta / "antiga.json").write_text(json.dumps([{"n": "s1", "chave_da_compra": K(6), "outras_do_mesmo_objeto": [{"chave": K(8), "situacao": "não vale"}], "a_parte": [K(9)]}]))
    (pasta / "lista_de_contratos.json").write_text(json.dumps([{"chave_da_compra": K(10), "objeto": "uma lista de compras, sem pedido nenhum"}]))
    (pasta / "p.json").write_text(json.dumps([{"n": n, "pedido": f"outro texto {n}"} for n in range(1, 5)]))
    (pasta / "g.json").write_text(json.dumps([*({"n": n, "certas": [K(k)]} for n, k in ((1, 8), (2, 9), (3, 10))), {"n": 4, "conjunto": "nunca_comprada", "parecidas": [K(11)]}]))
    conjuntos.guardar("novo", "inedito", pasta / "p.json", pasta / "g.json", compra_de={K(n): K(n) for n in range(1, 12)})
    # a lista que quem constrói abre e soma não mostra as compras do conjunto fechado
    assert not {K(8), K(9), K(10), K(11)} & set(conjuntos.usadas()) and not conjuntos.USADAS.exists()


def test_o_gabarito_que_poe_a_mesma_compra_nos_dois_lados_e_recusado(pasta):
    """Em 7 dos 122 pedidos da prova de 23/12/2026 o gabarito deixava à parte outra publicação da certa. Quem escreveu precisa ver isso ao guardar."""
    (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": "café"}, {"n": 2, "pedido": "ambulância"}]))
    (pasta / "g.json").write_text(json.dumps([{"n": 1, "certas": [K(1)], "a_parte": [K(3)]}, {"n": 2, "chave_da_compra": K(5), "quase_iguais": [{"chave": K(6), "situacao": "a_parte"}]}]))
    with pytest.raises(conjuntos.ConjuntoRecusado, match=r"outra publicação da própria compra certa, ou da parecida, em 1 pedido \(2\)"):
        conjuntos.guardar("pares", "fixo", pasta / "p.json", pasta / "g.json", compra_de={K(6): K(5), K(5): K(5)})
    # a mesma regra na parecida: a deixada à parte que é a própria parecida é recusada, e na medida vale como ela
    caso = {"n": "1", **conta.separa({"conjunto": "nunca_comprada", "parecidas": [K(7)], "a_parte": [K(8)]})}
    assert conta.julga(caso, {"cartoes": [[K(8)]], "disse": "parecida"}, compra_de={K(8): K(7)})["parecida_nas_3"] == 1 and conta.julga(caso, {"cartoes": [[K(8)]], "disse": "parecida"})["parecida_nas_3"] is None
    assert conjuntos.nomes() == [] and conjuntos.guardar("pares", "fixo", pasta / "p.json", pasta / "g.json", compra_de={K(n): K(n) for n in range(1, 7)})["pedidos"] == 2


def test_pedido_sem_gabarito_e_recusado(pasta):
    pedidos, gabarito = _conjunto(pasta, 1, 2)
    gabarito.write_text(json.dumps([{"n": 1, "certas": [K(1)]}]))
    with pytest.raises(conjuntos.ConjuntoRecusado, match="1 pedidos não têm gabarito"):
        conjuntos.guardar("prova-a", "fixo", pedidos, gabarito)


# ------------------------------------------------------------------------------------------------------------------------------- a base

OBJETOS = ("Aquisição de café torrado e moído", "Locação de ambulância com motorista", "Reforma do telhado da escola municipal", "Contratação de show de música para o aniversário da cidade",
           "Aquisição de papel sulfite", "Serviço de vigilância armada")


def _vetor(texto: str) -> list[float]:
    """Um vetor inventado, sempre o mesmo para o mesmo texto. As palavras em comum aproximam."""
    soma = [0.0] * vetor_de_sentido.DIMENSOES
    for palavra in texto.lower().split():
        r = random.Random(palavra)
        soma = [s + r.gauss(0, 1) for s in soma]
    tamanho = sum(s * s for s in soma) ** 0.5
    return [s / tamanho for s in soma]


def _funcao_do_vetor(_funcao, evento):
    vetores = [base64.b64encode(struct.pack(f"<{vetor_de_sentido.DIMENSOES}f", *_vetor(t))).decode() for t in evento["textos"]]
    return {"ok": True, "modelo": vetor_de_sentido.MODELO, "dimensoes": vetor_de_sentido.DIMENSOES, "vetores": vetores, "ms": 5.0}


def _preencher(con):
    vetor_de_sentido.preencher(lambda op, a: compras_banco.executar(con, op, a), _funcao_do_vetor)


@pytest.fixture
def ar_url(novo_banco_url):
    return novo_banco_url()


CPF = "529.982.247-" + "25"      # inventado, e partido para a trava de dado pessoal da CI não o ler como um de verdade


@pytest.fixture
def no_ar(ar_url):
    """O banco do ar, de mentira: cada documento cita o número da compra dele, em duas partes que dividem a página 3, e cada parte
    traz só o pedaço dela, como a regra da separação grava desde 25/12/2026."""
    con = db.conectar("compras", ar_url, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 20)
    for n, objeto in enumerate(OBJETOS, 1):
        fim, comeco = f"fim do edital {n} ", f"ANEXO I {n} CPF {CPF}"
        _compra_com_partes(con, MUNICIPIO, n, objeto, _parte(EDITAL, 1, [f"EDITAL Processo {n}/2026 " + _texto(n, 60), "clausulas", fim]), _parte(TR, 3, [comeco, _texto(100 + n, 60)]))
        con.execute("UPDATE texto_do_documento_da_compra SET texto = replace(texto, %s || E'\\f' || %s, %s) WHERE texto LIKE '%%' || %s || '%%'", (fim, comeco, fim + comeco, fim))
    _compra_com_partes(con, FORA, 90, "Compra de outro município", _parte(TR, 1, [_texto(90, 30)]))
    con.execute("UPDATE parte_do_documento_da_compra SET vigente = FALSE WHERE chave_compra = %s", (f"{MUNICIPIO}-1-000006/2026",))       # um texto que ficou sem partes
    _preencher(con)
    con.execute("DELETE FROM vetor_de_sentido_da_compra WHERE chave_compra = %s", (f"{MUNICIPIO}-1-000005/2026",))                       # uma compra que ainda não tem vetor
    yield con
    con.close()


def _ar(con, troca=None):
    def invocar(evento):
        op, argumentos = evento["op"], {k: v for k, v in evento.items() if k != "op"}
        if troca and op == "partes_do_documento_da_compra.buscar":
            chave = argumentos["chave_compra"]
            return {"ok": True, "resultado": {**invocar_de_verdade({**argumentos, "chave_compra": troca(chave)}, op), "chave_compra": chave}}
        return {"ok": True, "resultado": invocar_de_verdade(argumentos, op)}

    def invocar_de_verdade(argumentos, op):
        return json.loads(json.dumps(compras_banco.executar(con, op, argumentos)))
    return copia.Ar(invocar)


@pytest.fixture
def copiada(no_ar, novo_banco_url):
    """copiada(ar) devolve a conexão da cópia montada, com os vetores."""
    abertas = []

    def montar(ar, ate=None):
        url = novo_banco_url()
        con = db.conectar("compras", url, pasta_migracoes=compras_banco.PASTA)
        abertas.append(con)

        def outra():
            abertas.append(db.conectar("compras", url, migrar_ao_abrir=False))
            return abertas[-1]
        if ate is not None:
            assert copia.montar(con, ar, outra, ate) is False
        assert copia.montar(con, ar, outra, time.time() + 60) is True
        assert copia.juntar_publicacoes(con) == con.execute("SELECT count(*) FROM compra_publicada_do_orgao").fetchone()[0]      # na base inventada cada compra saiu uma vez
        _preencher(con)
        pendentes = copia.pendentes_no_ar(ar)
        con.execute("DELETE FROM vetor_de_sentido_da_compra WHERE chave_compra = ANY(%s)", (pendentes,))
        assert "tabelas limpas depois da carga, como as do ar" in _nao_batem(copia.conferir(con, ar, pendentes))      # a cópia recém-carregada é mais lenta, e não passa
        copia.arrumar(con)
        return con, pendentes
    yield montar
    for con in abertas:
        con.close()


def _listas(no_ar, con):
    pedidos = [{"usuario_id": 1, "tipo": TR, "objeto": texto, "vetor_do_pedido": _funcao_do_vetor("", {"textos": [texto]})["vetores"][0]} for texto in ("café moído", "show no aniversário")]
    return [tuple(copia._lista(compras_banco.executar(c, "compras_para_escolher.candidatas", p)) for c in (no_ar, con)) for p in pedidos]


def _nao_batem(itens):
    return [i["o_que"] for i in itens if not i["bate"]]


def test_a_copia_confere_e_da_as_mesmas_listas_do_ar(no_ar, copiada):
    ar = _ar(no_ar)
    con, pendentes = copiada(ar, ate=0)                      # a primeira chamada acaba o tempo antes de ler os documentos, e a segunda continua
    assert pendentes == [f"{MUNICIPIO}-1-000005/2026"]
    itens = copia.conferir(con, ar, pendentes, _listas(no_ar, con))
    assert _nao_batem(itens) == [] and itens[-1]["maior_diferenca_da_nota"] == 0
    textos = lambda c: c.execute("SELECT chave_compra, texto FROM texto_do_documento_da_compra ORDER BY 1").fetchall()
    # o texto inteiro volta igual, com a página dividida uma vez só, e o texto sem partes entra vazio, para o número de documentos ser o mesmo
    coberto = lambda t: t.replace(CPF, "•••.•••.•••-••")
    assert {tuple(l) for l in textos(con)} == {(k, "" if k.endswith("000006/2026") else coberto(t)) for k, t in textos(no_ar)}
    assert con.execute("SELECT count(*) FROM vetor_de_sentido_da_compra").fetchone()[0] == len(OBJETOS) - 1      # as 4 de Contagem e a de fora com parte e vetor


def test_so_o_empate_da_nota_troca_a_ordem():
    lista = [("a", 0.5, ["a"], {}, "x"), ("b", 0.4999, ["b"], {}, "y"), ("c", 0.3, ["c"], {}, "z")]
    assert copia.mesma_lista(lista, [lista[1], lista[0], lista[2]]) and not copia.mesma_lista(lista, [lista[0], lista[2], lista[1]])
    assert not copia.mesma_lista(lista, [lista[0], lista[1], ("c", 0.3, ["c"], {}, "outro texto")]) and not copia.mesma_lista(lista, lista[:2])


def test_texto_trocado_depois_da_chegada_nao_passa(no_ar, copiada):
    ar = _ar(no_ar)
    con, pendentes = copiada(ar)
    con.execute("UPDATE parte_do_documento_da_compra SET texto = (SELECT texto FROM parte_do_documento_da_compra WHERE chave_compra = %s AND ordem = 1) WHERE chave_compra = %s AND ordem = 1",
                (f"{MUNICIPIO}-1-000001/2026", f"{MUNICIPIO}-1-000002/2026"))
    ruins = _nao_batem(copia.conferir(con, ar, pendentes))
    assert ruins[0] == "partes com o texto que chegou para aquela compra" and ruins[-1] == "amostra lida de novo do ar, com o mesmo texto"
    assert ruins[1:-1] == ["documentos com o texto inteiro das partes"]


TAMANHO_E_SOMA = "documentos com o mesmo tamanho e a mesma soma que o banco"


def _sem_a_operacao_nova(con):
    """O ar de antes de documentos_da_compra.somas_dos_textos: recusa a operação, e a leitura de imagem mostra o texto cru de todos os arquivos."""
    completo = _ar(con)._invocar

    def invocar(evento):
        if evento["op"] == "documentos_da_compra.somas_dos_textos":
            return {"ok": False, "erro": f"EventoInvalido: operacao '{evento['op']}' fora de ['toque']"}
        if evento["op"] == "leitura_de_imagem.saidas":
            linhas = con.execute("SELECT chave_compra, sequencial_documento, md5(texto) AS md5, length(texto) AS caracteres FROM texto_do_documento_da_compra").fetchall()
            return {"ok": True, "resultado": {"documentos": [{"chave_compra": l["chave_compra"], "sequencial_documento": l["sequencial_documento"],
                                                              "texto": {"md5": l["md5"], "caracteres": l["caracteres"]}} for l in linhas]}}
        return completo(evento)
    return copia.Ar(invocar)


@pytest.mark.parametrize("ar_de", (_ar, _sem_a_operacao_nova))
def test_documento_que_perdeu_texto_nao_passa_e_a_conta_diz_quantos(no_ar, copiada, ar_de):
    ar = ar_de(no_ar)
    con, pendentes = copiada(ar)
    assert _nao_batem(copia.conferir(con, ar, pendentes)) == []
    con.execute("UPDATE texto_do_documento_da_compra SET texto = left(texto, -7) WHERE chave_compra IN (%s, %s)", (f"{MUNICIPIO}-1-000001/2026", f"{MUNICIPIO}-1-000002/2026"))
    ruins = [i for i in copia.conferir(con, ar, pendentes) if not i["bate"]]
    assert [i["o_que"].startswith(TAMANHO_E_SOMA) for i in ruins] == [False, True]
    assert ruins[0]["o_que"] == "documentos com o texto inteiro das partes" and ruins[0]["no_ar"] - ruins[0]["na_copia"] == 2
    assert ruins[1]["o_que"].endswith("diferem 2)")


def test_texto_do_banco_que_a_copia_nao_tem_nao_passa(no_ar, copiada):
    """O banco guarda mais do que as partes trazem: só a soma contra o banco vê."""
    ar = _ar(no_ar)
    con, pendentes = copiada(ar)
    no_ar.execute("UPDATE texto_do_documento_da_compra SET texto = texto || ' clausula que parte nenhuma traz' WHERE chave_compra = %s", (f"{MUNICIPIO}-1-000001/2026",))
    ruins = _nao_batem(copia.conferir(con, ar, pendentes))
    assert len(ruins) == 1 and ruins[0].startswith(TAMANHO_E_SOMA) and ruins[0].endswith("diferem 1)")


def test_as_somas_do_banco_sao_as_da_copia_em_paginas_e_sem_texto(no_ar, monkeypatch):
    monkeypatch.setattr(documentos_da_compra, "LIMITE_DAS_SOMAS", 2)
    pedir = _ar(no_ar)
    chegaram, depois = [], None
    while True:
        r = pedir("documentos_da_compra.somas_dos_textos", **({"depois_de": depois} if depois else {}))
        chegaram += r["textos"]
        depois = r["proxima"]
        if depois is None:
            break
    assert len(chegaram) == 6 and all(set(t) == {"chave_compra", "sequencial_documento", "caracteres", "md5"} for t in chegaram)
    assert copia.soma(f"a {CPF}\fb") == documentos_da_compra.soma_do_texto("a •••.•••.•••-••\fb")


def test_texto_de_outra_compra_na_chegada_nao_passa(no_ar, copiada):
    """O erro da cópia de 24/12/2026: cada compra com o texto da seguinte. A contagem e o resumo batem, e o número dentro do documento denuncia."""
    seguinte = lambda chave: f"{MUNICIPIO}-1-{int(chave[17:23]) % 5 + 1:06d}/2026" if chave.startswith(MUNICIPIO) and not chave.endswith("000006/2026") else chave
    ar = _ar(no_ar, seguinte)
    con, pendentes = copiada(ar)
    ruins = _nao_batem(copia.conferir(con, ar, pendentes))
    assert ruins[0].startswith(TAMANHO_E_SOMA) and ruins[1:] == ["compras com documento que cita o número delas (e o de outra, sorteada)"]


def test_a_base_que_mudou_durante_a_copia_nao_passa(no_ar, copiada):
    ar = _ar(no_ar)
    con, pendentes = copiada(ar)
    _compra_com_partes(no_ar, MUNICIPIO, 70, "Compra que entrou no meio da cópia", _parte(TR, 1, ["Processo 70/2026 " + _texto(70, 30)]))
    assert "a base do ar não mudou durante a cópia" in _nao_batem(copia.conferir(con, ar, pendentes))


def test_o_objeto_que_mudou_no_meio_da_copia_nao_passa(no_ar, copiada):
    """A troca do objeto não muda contagem nenhuma, e só aparece quando as linhas são lidas de novo no fim."""
    ar = _ar(no_ar)
    con, pendentes = copiada(ar)
    no_ar.execute("UPDATE compra_publicada_do_orgao SET objeto = 'Aquisição de drones' WHERE chave_origem = %s", (f"{MUNICIPIO}-1-000003/2026",))
    assert _nao_batem(copia.conferir(con, ar, pendentes)) == ["tabelas lidas de novo no fim, com as mesmas linhas da chegada"]


def test_a_juncao_da_base_segue_a_regra_da_pagina(no_ar):
    """A republicação com o ano novo e o objeto redigitado é a mesma compra. O outro lote, a de outro ano com outra modalidade e a de outro órgão não são."""
    no_ar.execute(copia._TABELAS_DA_BANCADA)
    novas = [(201, MUNICIPIO, 2026, "15", "081/2026", "Pregão - Eletrônico", "[Portal] - Aquisição de cadeiras escolares para o lote 1"),
             (202, MUNICIPIO, 2027, "0015", "81/2026", "Pregão - Eletrônico", "Aquisição de cadeiras  escolares para o lote 1."),
             (203, MUNICIPIO, 2026, "15", "081/2026", "Pregão - Eletrônico", "Aquisição de cadeiras escolares para o lote 2"),
             (204, MUNICIPIO, 2025, "15", "081/2026", "Dispensa", "Aquisição de cadeiras escolares para o lote 1"),
             (205, FORA, 2026, "15", "081/2026", "Pregão - Eletrônico", "Aquisição de cadeiras escolares para o lote 1")]
    modelo = dict(no_ar.execute("SELECT * FROM compra_publicada_do_orgao ORDER BY chave_origem LIMIT 1").fetchone())
    geradas = {l[0] for l in no_ar.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'compra_publicada_do_orgao' AND is_generated = 'ALWAYS'").fetchall()}
    for n, cnpj, ano, numero, processo, modalidade, objeto in novas:
        linha = {**{k: v for k, v in modelo.items() if k not in geradas}, "chave_origem": f"{cnpj}-1-{n:06d}/{ano}", "cnpj_orgao": cnpj, "ano_da_compra": ano, "numero_da_compra": numero,
                 "processo": processo, "modalidade_nome": modalidade, "objeto": objeto}
        copia._inserir(no_ar, "compra_publicada_do_orgao", [linha])
    assert copia.juntar_publicacoes(no_ar) == no_ar.execute("SELECT count(*) FROM compra_publicada_do_orgao").fetchone()[0] - 1
    base = copia.juncao(no_ar)
    chave = lambda n, ano=2026, cnpj=MUNICIPIO: f"{cnpj}-1-{n:06d}/{ano}"
    assert base[chave(202, 2027)] == base[chave(201)] == chave(201) and len({base[chave(201)], base[chave(203)], base[chave(204, 2025)], base[chave(205, cnpj=FORA)]}) == 4


def test_o_ar_so_recebe_operacao_que_le(no_ar):
    ar = _ar(no_ar)
    with pytest.raises(copia.CopiaErrada, match="só leem"):
        ar("vetor_de_sentido.gravar", vetores=[])
    assert ar.chamadas == 0 and all(op in compras_banco.OPERACOES for op in copia.SO_LEITURA)
    grande = copia.Ar(lambda e: {"ok": False, "erro": "Function.ResponseSizeTooLarge"} if "sequencial_documento" not in e and e.get("com_texto") is not False
                      else {"ok": True, "resultado": json.loads(json.dumps(compras_banco.executar(no_ar, e["op"], {k: v for k, v in e.items() if k != "op"})))})
    assert len(grande.partes(f"{MUNICIPIO}-1-000001/2026")) == 2 and grande.chamadas == 3      # a resposta grande demais é lida documento por documento


def test_o_numero_da_compra_no_documento():
    compra = {"processo": "061/2024", "numero_da_compra": "00044", "ano_da_compra": 2026}
    assert copia.numeros_da_compra(compra) == [("61", "2024"), ("44", "2026")]
    assert copia.cita("PROCESSO Nº 0061 / 24", [("61", "2024")]) and not copia.cita("PROCESSO Nº 161/2024 e 61/2025", [("61", "2024")])


# -------------------------------------------------------------------------------------------------------- a versão, num processo à parte

CLAUDE_FALSO = '''#!{python}
"""Escolhe a candidata com mais palavras do pedido, no formato que a página pede, e conta quantas vezes foi chamado."""
import json, os, sys, uuid
a = sys.argv
assert os.environ["CLAUDE_CODE_DISABLE_THINKING"] == "1" and os.environ["CLAUDE_CODE_MAX_RETRIES"] == "0" and not any(k.startswith(("ANTHROPIC", "AWS")) for k in os.environ)
extra = json.loads(os.environ["CLAUDE_CODE_EXTRA_BODY"])
assert extra["thinking"] == {{"type": "disabled"}} and extra["max_tokens"] > 0
pergunta = sys.stdin.read()
assert pergunta.startswith("Pedido: ") and not any("Pedido: " in x for x in a), "o pedido apareceu na linha de comando"
modelo = a[a.index("--model") + 1]
diz = lambda texto: print(json.dumps({{"type": "result", "is_error": False, "result": texto, "duration_api_ms": 400, "stop_reason": "end_turn", "modelUsage": {{modelo: {{}}}},
                                      "usage": {{"input_tokens": 900, "output_tokens": 60, "output_tokens_details": {{"thinking_tokens": {pensa}}}}}}}))
if "Candidatas:" not in pergunta:          # os nomes da coisa: o que vem antes do para quê
    open(os.path.join({pasta!r}, uuid.uuid4().hex), "w").close()
    nome = " ".join(p for p in pergunta.removeprefix("Pedido: ").split(" para ")[0].split(" no ")[0].split() if p.lower() != "comprar")
    diz(f"EDITAL: {{nome}}\\nPOPULAR: {{nome}}\\nOUTRO: {{nome}}\\nCOMUM: {{nome}}")
    sys.exit()
pedido, _, resto = pergunta.removeprefix("Pedido: ").partition("\\n\\nCandidatas:\\n")
candidatas = [linha.split(". ", 1) for linha in resto.splitlines() if ". " in linha]
sem = lambda x: set(__import__("unicodedata").normalize("NFKD", x).encode("ascii", "ignore").decode().lower().split())
comum = lambda t: len({{p for p in sem(t).intersection(sem(pedido)) if len(p) > 3}} - {{"para"}})
numero, objeto = max(candidatas, key=lambda c: comum(c[1]))
resultado = "igual" if comum(objeto) >= 2 else "diferente"
open(os.path.join({pasta!r}, uuid.uuid4().hex), "w").close()
if "IGUAIS:" in sys.argv[sys.argv.index("--system-prompt") + 1]:
    diz(f"O PEDIDO QUER: x\\nIGUAIS: {{numero if resultado == 'igual' else 'nenhuma'}}\\nPARECIDAS: {{numero if resultado == 'parecida' else 'nenhuma'}}")
else:
    diz(f"PEDIDO: x\\nMAIS PRÓXIMA: {{numero}}\\nELA COMPRA: y\\nDIFERENÇA: nada\\nRESULTADO: {{resultado}}")
'''


@pytest.fixture
def tarefa(no_ar, ar_url, tmp_path):
    (tmp_path / "chamadas").mkdir()

    def claude(pensa=0):
        programa = tmp_path / "claude"
        programa.write_text(CLAUDE_FALSO.format(python=sys.executable, pasta=str(tmp_path / "chamadas"), pensa=pensa))
        programa.chmod(programa.stat().st_mode | stat.S_IXUSR)
        return str(programa)
    pedidos = [{"n": "1", "pedido": "Comprar café torrado  para a copa", "tipo": TR, "forma": None, "secretaria": None},
               {"n": "2", "pedido": "show de música no aniversário", "tipo": EDITAL, "forma": "licitacao", "secretaria": "saude"},
               {"n": "3", "pedido": "submarino oceânico", "tipo": TR, "forma": None, "secretaria": None}]
    return {"banco": ar_url, "usuario_id": 1, "respostas": str(tmp_path / "respostas"), "claude": claude(), "ate": time.time() + 120, "pedidos": pedidos, "claude_que_pensa": claude}


def _com_vetores(tarefa):
    """O que versoes.Vetores faz, com o vetor inventado no lugar do modelo."""
    eventos = versoes.rodar(RAIZ, {**tarefa, "claude_que_pensa": None, "modo": "eventos"})
    return {**tarefa, "claude_que_pensa": None, "vetores": {e["resumo"]: {"resposta": _funcao_do_vetor("", e["evento"]), "ms": 20.0} for e in eventos}}, {e["n"]: e for e in eventos}


def test_a_versao_responde_pela_mesma_porta_da_pagina_e_a_resposta_do_modelo_e_guardada(tarefa, tmp_path):
    pronta, eventos = _com_vetores(tarefa)
    assert eventos["1"]["evento"] == {"op": "vetores", "tipo": "query", "textos": ["comprar café torrado para a copa"]}
    r = {linha["n"]: linha for linha in versoes.rodar(RAIZ, {**pronta, "modo": "acerto"}, 2)}
    cafe, show = f"{MUNICIPIO}-1-000001/2026", f"{MUNICIPIO}-1-000004/2026"
    assert (r["1"]["cartoes"][0], r["1"]["selecionada"], r["1"]["disse"]) == ([cafe], [cafe], "escolheu") and len(r["1"]["cartoes"]) == 3      # as mais perto do pedido comprido completam as 3
    assert r["2"]["cartoes"][0] == [show] and r["3"]["disse"] == "nenhuma" and r["3"]["selecionada"] is None and r["3"]["cartoes"] == [] and [cafe] in r["1"]["lista"]
    feitas = len(list((tmp_path / "chamadas").iterdir()))
    # em cada pedido, 5 respostas com os nomes da coisa, 3 da escolha e 5 da que diz todas as iguais. A busca curta que tem o nome da coisa faz mais 2, da relação, e a que não
    # tem nenhuma com o nome faz mais 4, das duas primeiras que só estão perto.
    assert feitas == 3 * (5 + 3 + 5) + 2 + 4 and versoes.rodar(RAIZ, {**pronta, "modo": "acerto"}) and len(list((tmp_path / "chamadas").iterdir())) == feitas      # a mesma pergunta não se repete


def test_o_tempo_sai_do_codigo_da_versao(tarefa, tmp_path):
    pronta, _ = _com_vetores(tarefa)
    pronta["sabido"] = pronta["pedidos"][0]
    versoes.rodar(RAIZ, {**pronta, "modo": "acerto", "pedidos": pronta["pedidos"][:1]})
    feitas = len(list((tmp_path / "chamadas").iterdir()))
    primeira, *medidas = versoes.rodar(RAIZ, {**pronta, "modo": "banco"})
    assert primeira["primeira_busca_ms"] > 0 and [op.rsplit(".", 1)[-1] for op, _ in medidas[0]["chamadas"]] == ["preparar", "candidatas", "cartoes", "ler"]      # o que o modelo já disse dos nomes. O pedido comprido não pergunta a relação
    chamadas = lambda **ms: {m["n"]: [[op, ms.get(op.rsplit(".", 1)[-1], 5.0)] for op, _ in m["chamadas"]] for m in medidas}
    espera = lambda vetor, modelo: {n: {"vetor": vetor, "modelo": modelo} for n in "123"}
    # os nomes da coisa correm junto com o vetor e o preparo, e os cartões junto com a escolha
    for linha in versoes.rodar(RAIZ, {**pronta, "modo": "espera", "chamadas": chamadas(preparar=40.0, candidatas=20.0, cartoes=30.0), "espera": espera(20.0, 400.0)}, 3):
        assert 820 <= linha["total"] < 1900 and linha["banco"] >= 85 and linha["modelo"] >= 395
    for linha in versoes.rodar(RAIZ, {**pronta, "modo": "espera", "chamadas": chamadas(preparar=200.0, candidatas=100.0, cartoes=150.0), "espera": espera(500.0, 1200.0)}, 3):
        assert linha["total"] >= 2495 and linha["total"] < 1200 + linha["vetor"] + linha["banco"] + linha["modelo"]
    # o commit da calibração só tem o banco medido, com as mesmas chamadas nos dois pedidos que acham a compra pelas próprias palavras. E nenhum dos modos do tempo faz pergunta nova: só a do pedido sabido foi feita
    _, *de_referencia = versoes.rodar(RAIZ, {**pronta, "respostas": str(tmp_path / "vazia"), "modo": "banco", "sem_modelo": True})
    assert [[op for op, _ in m["chamadas"]] for m in de_referencia[:2]] == [[op for op, _ in m["chamadas"]] for m in medidas[:2]] and len(list((tmp_path / "chamadas").iterdir())) == feitas


def test_cada_chamada_ao_banco_leva_o_tempo_dela_no_ar():
    """No ar de 24/12/2026 o preparo levou 19 vezes o tempo do Mac, e os cartões 6. Um fator só para o banco inteiro erraria os dois."""
    no_ar, calibracao = {"preparar": 380.0, "candidatas": 60.0, "cartoes": 98.0}, {"preparar": 20.0, "candidatas": 6.0, "cartoes": 17.0}
    tipico = {"preparar": 380.0, "candidatas": 60.0, "cartoes": 90.0}
    estima = lambda no_mac, mediana: medida.estima_chamadas(no_mac, no_ar, tipico, medida.quanto_mudou(mediana, calibracao), calibracao)
    iguais = estima([["preparar", 23.0], ["candidatas", 5.0], ["cartoes", 30.0]], calibracao)
    assert iguais == [["preparar", 380.0], ["candidatas", 60.0], ["cartoes", 98.0]]                     # a versão que não muda o banco leva o tempo que o ar já teve
    # a variação do próprio Mac, de até 20% para cima ou para baixo, não vira mudança da versão
    assert estima([["preparar", 23.0]], {"preparar": 23.9}) == estima([["preparar", 23.0]], {"preparar": 16.8}) == [["preparar", 380.0]] != estima([["preparar", 23.0]], {"preparar": 24.2})
    mudou = estima([["preparar", 44.0], ["nova", 10.0]], {"preparar": 40.0, "nova": 10.0})
    assert mudou[0] == ["preparar", 760.0] and mudou[1][1] == pytest.approx(10 * 530 / 43)              # o dobro no Mac é o dobro no ar, e a chamada nova vai pelo banco inteiro


def test_o_atraso_de_uma_busca_no_ar_nao_cresce_com_o_trabalho_da_chamada():
    """O lote 15 faz numa chamada só o que o 17 faz em três. Multiplicar por 14 uma chamada que já tinha atrasado no ar inventava uma busca de 6,6 s."""
    estima = lambda busca, mac, antes: medida.estima_chamadas([["candidatas", 1.0]], {"candidatas": busca}, {"candidatas": 60.0}, {"candidatas": mac / antes}, {"candidatas": antes})[0][1]
    assert estima(60.0, 84.0, 6.0) == 840.0 and estima(310.0, 84.0, 6.0) == 1090.0                     # os 250 ms de atraso continuam 250
    assert estima(60.0, 3.0, 6.0) == 30.0 and estima(310.0, 3.0, 6.0) == 280.0 and estima(20.0, 3.0, 6.0) == 10.0      # e o tempo nunca fica negativo


def test_o_que_a_bancada_nao_imita_para_a_medida(tarefa, tmp_path):
    pronta, _ = _com_vetores(tarefa)
    with pytest.raises(versoes.Parou, match="vetor que não foi calculado"):
        versoes.rodar(RAIZ, {**pronta, "vetores": {}, "modo": "acerto"})
    with pytest.raises(versoes.Parou, match="pensou"):
        versoes.rodar(RAIZ, {**pronta, "claude": tarefa["claude_que_pensa"](7), "respostas": str(tmp_path / "outras"), "modo": "acerto"})
    vazia = tmp_path / "versao"
    (vazia / "contato").mkdir(parents=True)
    (vazia / "contato" / "__init__.py").write_text("")
    with pytest.raises(versoes.Parou, match="não consegui abrir contato.db"):
        versoes.rodar(vazia, {**pronta, "modo": "acerto"})


def test_a_assinatura_presa_nao_vira_tempo_nem_erro_da_versao(tarefa, tmp_path, monkeypatch):
    """Em 24/12/2026 a assinatura segurou nove perguntas por 50 segundos. A tentativa que falha não conta, e a resposta lenta não muda o acerto."""
    programa = Path(tarefa["claude"])
    de_verdade = programa.read_text()
    programa.write_text(de_verdade.replace("a = sys.argv\n", f"a = sys.argv\nif not os.path.exists({str(tmp_path / 'ja')!r}): open({str(tmp_path / 'ja')!r}, 'w').close(); sys.exit(1)\n", 1)
                        .replace('"duration_api_ms": 400', '"duration_api_ms": 30000'))
    monkeypatch.setattr(roda, "time", TempoDoModulo(sleep=lambda _: None))
    pedido = {"model": "claude-haiku-5-5", "max_tokens": 600, "system": "s", "thinking": {"type": "disabled"}, "messages": [{"role": "user", "content": "Pedido: café torrado\n\nCandidatas:\n1. Aquisição de café torrado\n"}]}
    assert roda.perguntar_ao_claude(str(programa), pedido)["ms"] == 30000 and (tmp_path / "ja").exists()
    with pytest.raises(roda.SemTempo):
        roda.perguntar_ao_claude(str(programa), pedido, time.time() - 1)
    pronta, _ = _com_vetores(tarefa)
    r = {linha["n"]: linha for linha in versoes.rodar(RAIZ, {**pronta, "modo": "acerto"})}
    assert r["1"]["disse"] == "escolheu"                     # 30 s de API não derrubam o acerto
    pronta["sabido"] = pronta["pedidos"][0]
    medidas = versoes.rodar(RAIZ, {**pronta, "modo": "banco"})[1:]
    (linha,) = versoes.rodar(RAIZ, {**pronta, "pedidos": pronta["pedidos"][:1], "modo": "espera", "chamadas": {m["n"]: m["chamadas"] for m in medidas},
                                    "espera": {"1": {"vetor": 1.0, "modelo": 30000.0}}})
    # e na conta do tempo a página não espera o modelo: a pergunta dos nomes para no limite dela, de 4 s, e a lista sai 1 s depois sem a escolha
    assert 950 < linha["modelo"] < 2500 and 4900 < linha["total"] < 7500


def test_a_versao_sem_o_nome_combinado_para(monkeypatch, tmp_path):
    monkeypatch.setitem(roda.PORTAS, "juiz", ("contato.juiz_da_base_de_leitura", ("chamar", "um_nome_que_nao_existe")))
    with pytest.raises(roda.ForaDaBancada, match="um_nome_que_nao_existe"):
        roda.abrir_as_portas(str(RAIZ))


@espera_as_reservadas
def test_a_ficha_da_versao_diz_se_ela_precisa_de_um_clone(tarefa):
    (ficha,) = versoes.processo(sys.executable, "roda.py", {**tarefa, "claude_que_pensa": None, "codigo": str(RAIZ), "pedidos": [], "modo": "ficha"}, RAIZ)
    assert ficha["migracoes_do_codigo"] == ficha["migracoes_do_banco"] and len(ficha["migracoes_do_codigo"]) > 40 and not versoes.precisa_de_clone(ficha)
    ultima = ficha["migracoes_do_codigo"][-1][0]
    com = lambda *novas: {**ficha, "migracoes_do_codigo": [*ficha["migracoes_do_codigo"], *novas]}
    assert versoes.precisa_de_clone(com([ultima + 1, "coluna_nova"])) and versoes.precisa_de_clone({**ficha, "modelo_do_codigo": "outro 1024"})
    assert not versoes.precisa_de_clone({**ficha, "migracoes_do_codigo": ficha["migracoes_do_codigo"][:-3]})      # o commit antigo roda na base mais nova
    # a migração com o número de outra que já está no banco não rodaria na publicação, e o programa antigo media a versão sem ela
    with pytest.raises(versoes.Parou, match="renumere"):
        versoes.precisa_de_clone({**ficha, "migracoes_do_codigo": [*ficha["migracoes_do_codigo"][:-1], [ultima, "coluna_nova"]]})


def _codigo_mudado(tmp_path, nome, **trocas):
    """O código deste commit numa pasta solta, com as trocas {módulo de contato: [(de, para)]}."""
    destino = tmp_path / nome
    shutil.copytree(RAIZ / "contato", destino / "contato", ignore=shutil.ignore_patterns("__pycache__"))
    for outra in ("carga_mapa", "instancias"):
        (destino / outra).symlink_to(RAIZ / outra)
    for modulo, pares in trocas.items():
        arquivo = destino / "contato" / f"{modulo}.py"
        texto = arquivo.read_text()
        for de, para in pares:
            assert de in texto, (modulo, de[:60])
            texto = texto.replace(de, para, 1)
        arquivo.write_text(texto)
    return destino


def test_a_versao_que_junta_compras_diferentes_nao_ganha_acerto(tarefa, tmp_path):
    """A conta de 24/12/2026 aceitava as publicações que a própria versão medida dizia que são da mesma compra. Uma versão que junta tudo do mesmo órgão num
    cartão só acertava também a ambulância e o telhado no pedido de café."""
    pronta, _ = _com_vetores(tarefa)
    junta_tudo = _codigo_mudado(tmp_path, "junta", base_de_leitura=[
        ("igual = next((j for j in irmas if mesma_compra(j, compra)), None)", "igual = next(iter(irmas), None)"),
        ("""irmas = por_numero.setdefault((compra.get("cnpj_orgao"), _numero_sem_enfeite(compra.get("numero_da_compra")),
                                       _numero_sem_enfeite(compra.get("processo"))), [])""", """irmas = por_numero.setdefault(compra.get("cnpj_orgao"), [])""")])
    primeiro = {nome: next(x for x in versoes.rodar(codigo, {**pronta, "modo": "acerto"}) if x["n"] == "1") for nome, codigo in (("hoje", RAIZ), ("junta", junta_tudo))}
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    assert len(primeiro["junta"]["cartoes"][0]) == 5 and primeiro["junta"]["cartoes"][0][0] == chave(1)
    acertou = lambda nome, certa: conta.julga({"n": "1", "certas": [chave(certa)], "aceitas": [], "a_parte": [], "parecidas": []}, primeiro[nome])
    assert [acertou(nome, 1)["certa_nas_3"] for nome in primeiro] == [1, 1]
    assert [acertou("junta", certa)["certa_nas_3"] for certa in (2, 3, 4)] == [None, None, None] and acertou("junta", 2)["cartoes_que_juntam_outra"] == 1


def test_o_erro_do_banco_nao_mostra_o_pedido(tarefa, tmp_path):
    """O Postgres cita o que recebeu, e a mensagem dele trazia o pedido inteiro para o terminal."""
    pronta, _ = _com_vetores(tarefa)
    ruim = _codigo_mudado(tmp_path, "ruim", compras_para_escolher=[("    usuario = _quem_pede(con, usuario_id)\n    lista = base_de_leitura",
                                                                    "    con.execute('SELECT %s::tsquery', ('(' + objeto,))\n    usuario = _quem_pede(con, usuario_id)\n    lista = base_de_leitura")])
    with pytest.raises(versoes.Parou) as erro:
        versoes.rodar(ruim, {**pronta, "modo": "acerto"})
    assert "compras_para_escolher.candidatas recusado: SyntaxError" in str(erro.value) and "café" not in str(erro.value) and "copa" not in str(erro.value)
    assert roda.motivo_sem_o_pedido("EventoInvalido: recebe café") == "EventoInvalido" and "café" not in roda.motivo_sem_o_pedido("comprar café torrado")
    with pytest.raises(versoes.Parou) as erro:
        versoes.processo(sys.executable, "vetores.py", {"codigo": str(tmp_path), "eventos": {"r": {"textos": ["comprar café"]}}})
    assert "café" not in str(erro.value)


def test_o_clone_nao_ganha_o_vetor_que_o_ar_nao_tem(no_ar, ar_url, capsys):
    from scripts.bancada_da_busca import vetores
    sem = f"{MUNICIPIO}-1-000005/2026"
    vetores.das_compras(SimpleNamespace(handler=lambda evento: _funcao_do_vetor("", evento)), ar_url, 60.0, [sem])
    assert json.loads(capsys.readouterr().out) == {"falhas": 0, "faltam": 0, "gravados": 0}
    assert no_ar.execute("SELECT count(*) FROM vetor_de_sentido_da_compra WHERE chave_compra = %s", (sem,)).fetchone()[0] == 0


def test_o_commit_do_ar_e_o_da_ultima_publicacao_verde(monkeypatch):
    pedidos, resposta = [], [json.dumps([{"headSha": "HEAD"}])]
    de_verdade = versoes.subprocess.run

    def run(comando, **opcoes):
        if comando[0] != "gh":
            return de_verdade(comando, **opcoes)
        pedidos.append(comando)
        return versoes.subprocess.CompletedProcess(comando, 0, resposta[0], "")
    monkeypatch.setattr(versoes.subprocess, "run", run)
    assert versoes.no_ar() == versoes.resolver("HEAD") and re.fullmatch(r"[0-9a-f]{40}", versoes.no_ar())
    assert pedidos[0][pedidos[0].index("--workflow") + 1] == "publica.yml" and {"success", "main"} <= set(pedidos[0])
    resposta[0] = "[]"
    with pytest.raises(versoes.Parou, match="--ar"):
        versoes.no_ar()


def test_a_bancada_so_apaga_banco_dela():
    for nome in ("contato_teste", "bancada", "bancada_2026_12_24; DROP", "segunda_busca_2026_12_24"):
        with pytest.raises(versoes.Parou, match="não é um banco da bancada"):
            versoes.apagar(nome)
    assert comando.nome_da_copia("2026-12-24") == "bancada_2026_12_24" and versoes.NOME_DA_COPIA.fullmatch("bancada_2026_12_24_ab12cd3")


# ------------------------------------------------------------------------------------------------------------------ os pedidos conhecidos

def test_os_pedidos_de_resposta_sabida():
    conhecidos = medida.pedidos_conhecidos()
    assert len({p["chave"] for p in conhecidos if p["chave"]}) == 5 and [p["chave"] for p in conhecidos[5:]] == [None, None] and all(len(p["pedido"]) > 20 for p in conhecidos)
    respostas = {p["n"]: {"disse": "escolheu", "cartoes": [[p["chave"]]], "selecionada": [p["chave"]]} if p["chave"] else {"disse": "parecida", "cartoes": [[K(9)]], "selecionada": None}
                 for p in conhecidos}
    assert medida.erros_nos_conhecidos(conhecidos, respostas, {}) == []
    respostas["conhecido 2"]["cartoes"], respostas["nunca 1"]["disse"] = [[K(9)], [conhecidos[1]["chave"]]], "escolheu"
    # a certa juntada no cartão de outra compra também é erro
    respostas["conhecido 3"] = {"disse": "escolheu", "cartoes": [[K(9), conhecidos[2]["chave"]]], "selecionada": [K(9), conhecidos[2]["chave"]]}
    assert medida.erros_nos_conhecidos(conhecidos, respostas, {}) == ["conhecido 2", "conhecido 3", "nunca 1"]


# ------------------------------------------------------------------------------------------------------------------ o arquivo da medida

def _versao(nome, commit, linhas, segundos):
    return {"nome": nome, "commit": commit * 40, "assunto": "um assunto", "banco": "a cópia, sem mudança", "linhas": linhas, "soma": conta.soma(linhas), "custo_por_pedido": 0.0016,
            "tempo": {"mac": {"vetor": 20.0, "banco": 60.0, "primeira_busca": 900.0}, "ar": {
                "segundos": segundos, "vetor_mudou": False, "pergunta_mudou": False, "palpites": 0, "medido_em": "24/12/2026 17:44:00", "carga_do_mac": 4.2}}}


def _uma_medida(**troca):
    ar, nova = _linhas(*[1] * 7, 2, 3, None), _linhas(*[1] * 9, 2)
    versoes_ = troca.pop("versoes", None) or [_versao("versão do ar", "a", ar, [2.8, 3.2]), _versao("versão medida", "b", nova, [2.0, 2.2])]
    if troca.get("calibracao", True) is None:
        for v in versoes_:
            v["tempo"]["ar"] = None
    veredito = conta.resultado(versoes_, not troca.get("escolhido_a_mao"), troca.pop("por_que_nao_decide", []), troca.pop("inedito", False))
    return {"feita_em": "24/12/2026 17:45:10", "bancada": "commit abc1234", "conjunto": {"nome": "prova-a", "pedidos": 10}, "resultado": veredito, "e_o_do_ar": False, "conhecidos": 7,
            "base": {"banco": "bancada_2026_12_24", "quando": "24/12/2026 17:20:00", "commit_do_ar": "a" * 40, "compras_da_prefeitura": 682},
            "calibracao": {"commit": "c" * 40, "quando": "24/12/2026 17:30:00", "pedidos": 40}, "comparacao": conta.compara(ar, nova), "duracao_s": 300, "perguntas": 240,
            "versoes": versoes_, **troca}


def _medida_com_tempo(do_ar, da_nova, **troca):
    ar, nova = _linhas(*[1] * 7, 2, 3, None), _linhas(*[1] * 9, 2)
    return _uma_medida(versoes=[_versao("versão do ar", "a", ar, do_ar), _versao("versão medida", "b", nova, da_nova)], **troca)


def test_o_arquivo_traz_o_commit_a_base_e_o_resultado_contra_as_reguas():
    texto = relatorio.texto(_uma_medida())
    for frase in ("b" * 40, "a" * 40, "bancada_2026_12_24", "conferida em 24/12/2026 17:20:00",
                  "22/12/2026 às 15:33:01", "238: SIM", "24/12/2026 às 15:55:57", "scripts/bancada_da_busca, commit abc1234", "Medida às 24/12/2026 17:44:00, com a carga do Mac em 4,2.", "decide se um pacote sobe", "MEDIDO NO MAC", "ESTIMADO PARA O AR. Não é medida", "acima de 3 s: 1 de 2. NÃO PASSA", "acima de 3 s: 0 de 2. PASSA"):
        assert frase in texto, frase
    assert re.search(r"compras reais, certa entre as 3 opções +9 de 10, PASSA +10 de 10, PASSA +9 de 10", texto) and re.search(r"compras reais, certa no primeiro cartão +7 de 10, NÃO PASSA +9 de 10, PASSA", texto)
    assert "ganhou 2 (8, 9) e perdeu 0. Chance do acaso: 50,0%." in texto
    # a conclusão vem antes dos números
    assert texto.index("RESULTADO\n- Acerto, pela Decisão 117, o certo em 9 de cada 10 pedidos: PASSA.\n- Nas compras reais: são 10 entre as 3 opções, 9 no primeiro cartão e 9 já selecionadas, de 10. A "
                       "régua pede 9, e a versão passa nas três leituras.\n") < texto.index("1. CONTRA A RÉGUA")
    assert "- Contra a versão do ar, no primeiro cartão: ganhou 2 e perdeu 0. A diferença não passa do que o acaso daria." in texto
    assert "\u2014" not in texto and ";" not in texto and not CHAVE.search(texto)
    sem = relatorio.texto(_uma_medida(calibracao=None, inedito=True, por_que_nao_decide=["o conjunto já decidiu outra versão"]))
    assert "ainda não foi calibrada" in sem and "Não decide se a versão sobe: o conjunto já decidiu outra versão." in sem and "rodada que decide" not in sem
    com_palpite = _uma_medida()
    com_palpite["versoes"][1]["tempo"]["ar"]["palpites"] = 2
    assert "palpite" not in texto and relatorio.texto(com_palpite).count(
        "A versão medida tem 2 chamadas ao banco novas ou que mudaram mais de 2 vezes desde a calibração, e o tempo delas no ar é um palpite.") == 2      # no resultado e no tempo
    assert [relatorio._minutos(s) for s in (20, 61, 540)] == ["menos de 1 minuto", "1 minuto", "9 minutos"]
    # a versão escolhida à mão não é chamada de versão do ar, e os avisos ficam junto do resultado
    a_mao = relatorio.texto(_uma_medida(escolhido_a_mao=True, avisos=["a base é a de outro dia."]))
    assert "Commit do ar:" not in a_mao and f"Comparado com: {'a' * 40}" in a_mao and a_mao.index("- AVISO: a base é a de outro dia.") < a_mao.index("1. CONTRA A RÉGUA")


def test_uma_medida_nao_grava_por_cima_de_outra(tmp_path):
    nome = relatorio.nome_do_arquivo("medida", "24/12/2026 17:48:28", "a" * 40, "prova-a")
    assert nome == "medida_2026-12-24_174828_aaaaaaa_prova-a"
    primeira, segunda = (relatorio.gravar({"x": n}, tmp_path, nome, f"medida {n}") for n in (1, 2))
    assert (primeira.read_text(), segunda.read_text(), segunda.name) == ("medida 1", "medida 2", f"{nome}_2.txt") and json.loads(segunda.with_suffix(".json").read_text()) == {"x": 2}


def test_a_linha_do_pacote_no_arquivo_que_a_publicacao_le(tmp_path):
    arquivo, da_medida = tmp_path / "vereditos_do_lote_18.txt", tmp_path / "medida.txt"
    assert relatorio.apontar(arquivo, "394", "a" * 40, da_medida) == f"394 | {'a' * 40} | falta a conferência | {da_medida}"
    arquivo.write_text(f"# lote 18\n394 | {'a' * 7} | conferencia_394.txt | medida_velha.txt\n395 | {'c' * 40} | conferencia_395.txt | não muda acerto nem tempo: só o texto da tela\n")
    relatorio.apontar(arquivo, "394", "a" * 40, da_medida)
    linhas = arquivo.read_text().splitlines()
    assert linhas[1] == f"394 | {'a' * 40} | conferencia_394.txt | {da_medida}" and linhas[0] == "# lote 18" and linhas[2].startswith("395 | ")
    relatorio.apontar(arquivo, "394", "b" * 40, da_medida)      # a conferência era de outro commit, e não vale para este
    assert arquivo.read_text().splitlines()[1] == f"394 | {'b' * 40} | falta a conferência | {da_medida}"
    # a linha do pacote feito em cima de uma junção diz a base, e ela fica quando o commit é o mesmo
    arquivo.write_text(f"403 | {'d' * 7} sobre {'e' * 7} | conferencia_403.txt | medida_velha.txt\n")
    assert relatorio.apontar(arquivo, "403", "d" * 40, da_medida) == f"403 | {'d' * 40} sobre {'e' * 7} | conferencia_403.txt | {da_medida}"
    assert relatorio.apontar(arquivo, "403", "f" * 40, da_medida) == f"403 | {'f' * 40} | falta a conferência | {da_medida}"
    # o formato que dados/roda_lote_fila.sh confere: quatro campos, o número do pacote e o commit
    assert all(len(c) == 4 and re.fullmatch(r"\d+", c[0]) and re.fullmatch(r"[0-9a-f]{7,40}", c[1]) for linha in linhas[1:] if (c := [x.strip() for x in linha.split("|")]))


def test_a_prova_le_a_rodada_do_ar_e_compara(tmp_path):
    cartao = lambda n: {"chave_compra": K(n), "linhas_da_mesma_compra": [K(n), K(n + 100)]}
    registro = {"ms_do_vetor": 500.0, "ms_do_banco": 650.0, "ms_do_modelo": 1200.0, "ms_total": 2350.0}
    linha = {"n": 1, "pedido": "x", "pagina": {"segundos": 2.8, "chaves": [K(1), K(2), K(3)], "selecionada": K(1), "veredito": "escolheu"}, "registro": [{"medida": registro}],
             "direta": {"resultado": {"compras": [cartao(1), cartao(3), cartao(2)], "sugerida": K(1), "modelo_disse": "escolheu", "medida": registro}}}
    (tmp_path / "saidas.jsonl").write_text(json.dumps(linha) + "\n")
    ar = comando.respostas_do_ar(tmp_path / "saidas.jsonl")
    assert ar["1"]["etapas"] == {"vetor": 500.0, "banco": 650.0, "modelo": 1200.0} and ar["1"]["direta"]["selecionada"] == [K(1), K(101)]
    (tmp_path / "outra.jsonl").write_text(json.dumps({**linha, "registro": registro}))
    assert comando.respostas_do_ar(tmp_path / "outra.jsonl") == ar
    pagina, direta = {"1": ar["1"]["pagina"]}, {"1": ar["1"]["direta"]}
    assert comando.concordam(pagina, direta, {}) == {"primeiro_cartao": 1, "as_3_compras": 1, "resposta_do_modelo": 1}
    outra = {"1": {"cartoes": [[K(2)], [K(1)], [K(9)]], "disse": "parecida"}}
    assert comando.concordam(pagina, outra, {}) == {"primeiro_cartao": 0, "as_3_compras": 0, "resposta_do_modelo": 0}
    assert comando.concordam(pagina, outra, {K(9): K(3)})["as_3_compras"] == 1               # a 9 é outra publicação da 3


def test_a_prova_de_um_lote_antigo_nao_troca_a_calibracao(tmp_path):
    rodada = tmp_path / "saidas.jsonl"
    rodada.write_text("\n".join(json.dumps({"n": n, "hora": hora}) for n, hora in ((1, "2026-12-24T12:36:19-03:00"), (2, "2026-12-24T12:44:13-03:00"))))
    assert comando.hora_da_rodada(rodada) == "2026-12-24 12:44:13"
    troca = comando.mais_nova_que_a_guardada
    assert troca(None, "") and troca({"rodada_em": "2026-12-24 12:44:13"}, "2026-12-24 16:38:24") and not troca({"rodada_em": "2026-12-24 16:38:24"}, "2026-12-24 12:44:13")


def test_a_pessoa_espera_tambem_a_tentativa_que_falhou():
    """A página caiu aos 21,3 s e respondeu na segunda vez em 2,1 s. A pessoa esperou 23,4 s."""
    for campo in ("segundos_somados_ate_a_resposta", "segundos_somados_ate_responder"):
        assert comando.espera_da_pessoa({"segundos": 2.1, campo: 23.4, "tentativas": [{}, {}]}, 1) == 23.4
    assert comando.espera_da_pessoa({"segundos": 2.1, "tentativas": [{}]}, 1) == 2.1
    with pytest.raises(versoes.Parou, match="mais de uma tentativa"):
        comando.espera_da_pessoa({"segundos": 2.1, "tentativas": [{}, {}]}, 1)


def test_as_respostas_do_modelo_ficam_comprimidas(tarefa, tmp_path):
    """Elas repetem o pedido, e por isso uma procura de texto na pasta de dados não pode achá-lo."""
    pronta, _ = _com_vetores(tarefa)
    versoes.rodar(RAIZ, {**pronta, "modo": "acerto"})
    arquivos = list((tmp_path / "respostas").rglob("*.json.gz"))
    abertos = [gzip.decompress(a.read_bytes()).decode() for a in arquivos]
    assert len(arquivos) == 45 and sum("RESULTADO" in t for t in abertos) == 15 and all(any(x in t for x in ("RESULTADO", "POPULAR", "IGUAIS")) for t in abertos)
    assert not any(palavra in a.read_bytes() for a in arquivos for palavra in (b"RESULTADO", b"POPULAR", b"IGUAIS"))


# ------------------------------------------------------------------------------------------------------------ de ponta a ponta, sem nuvem

SABIDAS = {21: ("Manutenção preventiva e corretiva dos elevadores do prédio administrativo", "consertar os elevadores do prédio administrativo"),
           22: ("Fornecimento de mudas de árvores nativas, adubo e estacas de madeira", "mudas de árvores nativas para os parques")}


@pytest.fixture
def bancada_montada(no_ar, pasta, tarefa, monkeypatch):
    """Uma cópia de verdade, num banco com data sorteada, da base inventada. O vetor e o Claude são falsos."""
    for n, (objeto, _) in SABIDAS.items():
        _compra_com_partes(no_ar, MUNICIPIO, n, objeto, _parte(TR, 1, [f"Processo {n}/2026 " + _texto(n, 60)]))
    _preencher(no_ar)
    monkeypatch.setattr(versoes, "SERVIDOR", re.sub(r"/[^/]+$", "", url_admin_teste().split("?")[0]))
    monkeypatch.setattr(versoes, "vetores_de", lambda codigo, t: [{"resumo": r, "resposta": _funcao_do_vetor("", e), "ms": 20.0} for r, e in t["eventos"].items()])
    monkeypatch.setattr(versoes, "PROCESSOS", 2)
    monkeypatch.setattr(versoes, "no_ar", lambda: pytest.fail("o teste foi ao GitHub"))
    for modulo, nome, valor in ((medida, "RESPOSTAS", conjuntos.FECHADA / "respostas"), (medida, "EM_ANDAMENTO", conjuntos.FECHADA / "em_andamento"),
                                (comando, "MEDIDAS", conjuntos.PASTA / "medidas"), (comando, "CALIBRACAO", conjuntos.PASTA / "calibracao.json"), (medida, "TEMPOS", conjuntos.FECHADA / "tempos")):
        monkeypatch.setattr(modulo, nome, valor)
    monkeypatch.setattr(medida.shutil, "which", lambda _: tarefa["claude"])
    sabidos = [{"n": f"conhecido {n}", "pedido": pedido, "tipo": TR, "chave": f"{MUNICIPIO}-1-{n:06d}/2026"} for n, (_, pedido) in SABIDAS.items()]
    monkeypatch.setattr(medida, "pedidos_conhecidos", lambda de_verdade=medida.pedidos_conhecidos: sabidos + de_verdade()[5:])
    dia = f"{random.randint(1000, 1999)}-01-01"
    nome = comando.nome_da_copia(dia)
    with versoes.administrador() as admin:
        admin.execute(f'CREATE DATABASE "{nome}"')
    try:
        con = db.conectar("compras", versoes.url_de(nome), pasta_migracoes=compras_banco.PASTA)
        ar = _ar(no_ar)
        assert copia.montar(con, ar, lambda: db.conectar("compras", versoes.url_de(nome), migrar_ao_abrir=False), time.time() + 60)
        copia.juntar_publicacoes(con)
        _preencher(con)
        copia.arrumar(con)
        assert _nao_batem(copia.conferir(con, ar, [])) == []
        con.close()
        yield dia, nome
    finally:
        versoes.apagar(nome)


def _conferida(nome):
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        copia.anotar(con, "conferida", {"formato": copia.FORMATO, "quando": "24/12/2026 17:20:00", "commit_do_ar": "a" * 40, "compras_da_prefeitura": 7, "sem_vetor_no_ar": [], "usuario_id": con.execute(
            "SELECT id FROM usuario WHERE email = %s", (copia.USUARIO_DA_COPIA,)).fetchone()[0], "impressao": copia.impressao(con)})


PREPARO, LISTA, CARTOES = (f"compras_para_escolher.{x}" for x in ("preparar", "candidatas", "cartoes"))


@pytest.fixture
def de_papel(bancada_montada, pasta, monkeypatch, capsys):
    """O comando inteiro na cópia de verdade, com versões de papel: as compras de cada pedido são dadas, e o tempo sai de uma conta, sem relógio. Devolve
    (medir, papel), e em `papel` o teste diz os cartões, os ms de cada chamada ao banco por commit e a carga do Mac."""
    dia, nome = bancada_montada
    _conferida(nome)
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    papel = SimpleNamespace(cartoes=lambda commit, n: [[chave(1)], [chave(2)], [chave(3)]], mac={}, padrao=(17.0, 7.0, 18.0), carga=1.0, medidas_do_banco=0, respostas=0, cronometrados=set())
    conjuntos.guardar("rodada-do-ar", "fixo", *_conjunto(pasta, *range(1, 41), texto="pedido da rodada do ar"))

    def rodar(codigo, tarefa, juntos=1):
        do_mac = dict(zip((PREPARO, LISTA, CARTOES), papel.mac.get(codigo.name, papel.padrao)))
        if tarefa["modo"] in ("banco", "espera"):
            papel.cronometrados |= {p["pedido"].rstrip("0123456789 ") for p in tarefa["pedidos"]}
        if tarefa["modo"] == "banco":                        # cada pedido demora um tanto diferente no banco, como na base de verdade
            papel.medidas_do_banco += 1
            demora = lambda p: papel.carga * (1 + len(p["pedido"]) % 7 / 5 + sum(map(ord, p["pedido"])) % 11 / 10)
            return [{"primeira_busca_ms": 900.0}, *({"n": p["n"], "chamadas": [[op, ms * demora(p)] for op, ms in do_mac.items()]} for p in tarefa["pedidos"])]
        saida = []
        for p in tarefa["pedidos"]:
            if tarefa["modo"] == "acerto":
                sabida = str(p["n"]).startswith("conhecido") and [[chave(int(p["n"].split()[1]))], [chave(1)], [chave(2)]]
                cartoes = sabida or papel.cartoes(codigo.name, p["n"])
                disse, papel.respostas = "nenhuma" if str(p["n"]).startswith("nunca") else "escolheu", papel.respostas + 1
                saida.append({"n": p["n"], "cartoes": cartoes, "lista": cartoes, "selecionada": cartoes[0] if disse == "escolheu" else None, "disse": disse, "custo_usd": 0.0016,
                              "votos": [{"pergunta": "a", "saida": 170 + papel.respostas}]})      # o tamanho da resposta oscila de uma medida para a outra
            else:                                            # o preparo junto com o vetor, a lista, e os cartões junto com o modelo, como a página faz
                ms, espera = dict(tarefa["chamadas"][p["n"]]), tarefa["espera"][p["n"]]
                saida.append({"n": p["n"], "vetor": espera["vetor"], "banco": sum(ms.values()), "modelo": espera["modelo"],
                              "total": max(espera["vetor"], ms[PREPARO]) + ms[LISTA] + max(espera["modelo"], ms[CARTOES])})
        return saida
    monkeypatch.setattr(versoes, "rodar", rodar)
    monkeypatch.setattr(versoes, "extrair", lambda commit, destino: destino / commit[:12])
    monkeypatch.setattr(versoes, "ficha_da_versao", lambda *_: {"migracoes_do_codigo": [[1, "a"]], "migracoes_do_banco": [[1, "a"]], "modelo_do_codigo": "m", "modelo_do_banco": "m"})
    monkeypatch.setattr(versoes.Vetores, "dos_pedidos", lambda _, codigo, tarefa: ({f"r{p['n']}": {"ms": 20.0} for p in tarefa["pedidos"]}, {p["n"]: f"r{p['n']}" for p in tarefa["pedidos"]}))
    monkeypatch.setattr(versoes, "mesma_funcao_do_vetor", lambda a, b: True)
    monkeypatch.setattr(versoes, "no_python_da_nuvem", lambda: None)

    def medir(conjunto, *mais, commit="HEAD", ar="HEAD", no_ar=None):
        """Com `no_ar`, a comparação é com o commit da última publicação. Sem ele, é com um escolhido à mão."""
        capsys.readouterr()
        if no_ar:
            monkeypatch.setattr(versoes, "no_ar", lambda: versoes.resolver(no_ar))
        monkeypatch.setattr(sys, "argv", ["bancada", "medir", "--conjunto", conjunto, "--base", dia, "--commit", commit, *([] if no_ar else ["--ar", ar]), *mais])
        assert comando.main() == 0
        return capsys.readouterr().out
    return medir, papel


def _calibracao(commit, demorada=11):
    """40 buscas do ar, todas de 1,9 s, menos uma de 3,3 s. Em 24/12/2026 a demorada era a décima primeira."""
    normal = {"vetor": 250.0, "modelo": 1200.0, "banco": {PREPARO: 380.0, LISTA: 60.0, CARTOES: 98.0}, "fora": 280.0}
    lenta = {**normal, "banco": {PREPARO: 1016.0, LISTA: 311.0, CARTOES: 150.0}, "fora": 780.0}
    conjuntos.gravar_de_uma_vez(comando.CALIBRACAO, json.dumps({"commit": commit, "quando": "24/12/2026 17:52:58", "pedidos": 40, "conjunto": "rodada-do-ar", "pergunta": None, "saida": 180,
                                                                "banco_do_mac": {PREPARO: 17.0, LISTA: 7.0, CARTOES: 18.0}, "buscas": [lenta if i == demorada else normal for i in range(40)]}).encode())


def test_o_resultado_do_tempo_nao_muda_com_o_tamanho_do_conjunto(de_papel, pasta):
    """O mesmo commit dava NÃO PASSA com 40 pedidos e PASSA com 61 e com 122, porque o conjunto maior pulava as buscas do ar, e a mais lenta ficava de fora. O tempo
    agora não usa pedido nenhum do conjunto: ele sai dos pedidos da rodada do ar."""
    medir, papel = de_papel
    do_tempo = lambda texto: next(linha for linha in texto.splitlines() if linha.startswith("- Tempo, estimado para o ar:"))
    tamanhos = (18, 33, 40, 61, 122)
    for quantos in tamanhos:
        conjuntos.guardar(f"com-{quantos}", "fixo", *_conjunto(pasta, *range(1, quantos + 1), chave=NA_COPIA))
    _calibracao(versoes.resolver("HEAD"))
    assert {"acima de 3 s: 1 de 40" in do_tempo(medir(f"com-{q}")) for q in tamanhos} == {True} and len({do_tempo(medir(f"com-{q}")) for q in tamanhos}) == 1
    # medido de novo em cada conjunto, sem aproveitar o que ficou guardado, ele continua sem ver pedido nenhum do conjunto
    assert len({do_tempo(medir(f"com-{q}", "--refazer-tempo")) for q in tamanhos}) == 1 and papel.cronometrados == {"pedido da rodada do ar"}
    # a versão que mudou o banco também tem um resultado só, e a mais lenta em toda busca não ganha nada com um conjunto maior
    papel.mac[versoes.resolver("HEAD")[:12]] = (30.0, 9.0, 18.0)
    _calibracao(versoes.resolver("HEAD~1"))
    assert len({do_tempo(medir(f"com-{q}", ar="HEAD~1")) for q in tamanhos}) == 1
    papel.mac[versoes.resolver("HEAD")[:12]] = (17.0, 137.0, 18.0)
    _calibracao(versoes.resolver("HEAD~1"), demorada=12)
    textos = [medir(f"com-{q}", no_ar="HEAD~1") for q in tamanhos]
    lentas = {do_tempo(texto) for texto in textos}
    assert all("- AVISO: A versão medida tem 1 chamada ao banco nova ou que mudou mais de 2 vezes desde a calibração" in texto for texto in textos)
    assert len(lentas) == 1 and "fica barrada, porque são 40 de 40 entre 3 e 20 segundos, contra 1 na versão do ar" in lentas.pop()


def test_o_tempo_de_uma_versao_e_medido_uma_vez_so(de_papel, pasta):
    """Medido de novo a cada conjunto, o ruído do Mac daria à mesma versão 3 pedidos acima de 3 s numa medida e 4 na outra."""
    medir, papel = de_papel
    for nome in ("conjunto-um", "conjunto-dois"):
        conjuntos.guardar(nome, "fixo", *_conjunto(pasta, 1, 2, texto=f"pedido {nome}", chave=NA_COPIA))
    _calibracao(versoes.resolver("HEAD~1"))
    primeira, papel.carga = medir("conjunto-um", ar="HEAD~1"), 1.7
    vezes = papel.medidas_do_banco
    segunda = medir("conjunto-dois", ar="HEAD~1")
    da_conta = lambda texto: [linha for linha in texto.splitlines() if "acima de 3 s" in linha or "Medida às" in linha]
    assert vezes == 3 and papel.medidas_do_banco == vezes and da_conta(primeira) == da_conta(segunda)       # a comparada, a medida e a comparada de novo, sem o modelo
    medir("conjunto-dois", "--refazer-tempo", ar="HEAD~1")
    assert papel.medidas_do_banco == 2 * vezes


def test_a_carga_do_mac_nao_entra_na_estimativa(de_papel, pasta):
    """A versão que não mudou nada passava de 1 para 2 pedidos acima de 3 s quando o Mac estava mais lento do que na hora da calibração."""
    medir, papel = de_papel
    conjuntos.guardar("com-40", "fixo", *_conjunto(pasta, *range(1, 41), chave=NA_COPIA))
    _calibracao("c" * 40)                                    # o commit da calibração não é nenhum dos dois que a medida compara
    com_carga = []
    for papel.carga in (1.0, 2.5):
        com_carga.append([linha.split(" Medida às")[0] for linha in medir("com-40", "--refazer-tempo", ar="HEAD~1").splitlines() if "acima de 3 s" in linha])
    assert com_carga[0] == com_carga[1] and all("acima de 3 s: 1 de 40" in linha for linha in com_carga[0])


def test_a_certa_juntada_no_cartao_de_outra_nao_conta_nem_pelo_comando(de_papel, pasta):
    medir, papel = de_papel
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": "café torrado"}, {"n": 2, "pedido": "ambulância com motorista"}]))
    (pasta / "g.json").write_text(json.dumps([{"n": 1, "certas": [chave(1)], "a_parte": [chave(2)]}, {"n": 2, "chave_da_compra": chave(2), "quase_iguais": [{"chave": chave(3), "situacao": "vale"}]}]))
    conjuntos.guardar("dois", "fixo", pasta / "p.json", pasta / "g.json")
    da_nova = {"1": [[chave(2), chave(1)], [chave(3)], [chave(4)]], "2": [[chave(3)], [chave(1)], [chave(4)]]}
    papel.cartoes = lambda commit, n: da_nova[n] if commit == versoes.resolver("HEAD")[:12] and n in da_nova else [[chave(1)], [chave(2)], [chave(3)]]
    texto = medir("dois", ar="HEAD~1")
    # o pedido 1 mostra a à parte com a certa juntada nela, e não acerta. O 2 mostra outra compra do mesmo objeto, que vale
    assert re.search(r"compras reais, certa no primeiro cartão +1 de 2, NÃO PASSA +1 de 2, NÃO PASSA +2 de 2", texto) and re.search(r"\n +certa no primeiro cartão +1 de 2 +0 de 2\n", texto)
    assert "à parte no primeiro cartão: 0 pedidos na versão comparada, 1 pedido na versão medida." in texto and "juntam publicações que a base do dia separa: 0 na versão comparada, 1 na versão medida." in texto


def _a_ultima_medida():
    return json.loads(max(comando.MEDIDAS.glob("medida_*.json"), key=lambda a: (a.stat().st_mtime_ns, a.name)).read_text())


def test_a_republicacao_que_o_gabarito_deixou_a_parte_conta_como_certa(de_papel, bancada_montada, pasta):
    """Nos pedidos 19 e 26 do conjunto de 122, o primeiro cartão era a própria certa, em outra publicação, que o gabarito tinha deixado à parte. A conta dava erro nas duas versões."""
    medir, papel = de_papel
    _, nome = bancada_montada
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": "café torrado"}, {"n": 2, "pedido": "conserto do telhado"}]))
    (pasta / "g.json").write_text(json.dumps([{"n": 1, "certas": [chave(1)], "a_parte": [chave(2)]}, {"n": 2, "certas": [chave(3)], "quase_iguais": [{"chave": chave(4), "situacao": "a_parte"}]}]))
    conjuntos.guardar("pares", "fixo", pasta / "p.json", pasta / "g.json")
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:                                    # a base de hoje junta a 2 com a 1. A 4 continua sendo outra compra
        con.execute("UPDATE bancada_mesma_compra SET compra = %s WHERE chave_compra = %s", (chave(1), chave(2)))
    _conferida(nome)
    papel.cartoes = lambda commit, n: [[chave(4 if n == "2" else 2)], [chave(5)], [chave(6)]]
    texto = medir("pares", ar="HEAD~1")
    soma = _a_ultima_medida()["versoes"][-1]["soma"]["compra_real"]
    assert soma["aceita"] == {"na_lista": 1, "entre_as_3": 1, "em_primeiro": 1, "ja_selecionada": 1} and soma["a_parte_em_primeiro"] == 1
    assert "Em 1 pedido o gabarito deixa à parte uma publicação que, pela base do dia, é a própria compra certa, ou a parecida. Ela conta como certa." in texto


def test_o_inedito_usado_depois_de_guardado_deixa_de_decidir(de_papel, bancada_montada, pasta, monkeypatch):
    """O conjunto era conferido só ao ser guardado. Depois disso alguém ajustava a busca com a mesma compra, e a medida continuava dizendo que era a que decide."""
    medir, _ = de_papel
    dia, nome = bancada_montada
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        con.execute("UPDATE bancada_mesma_compra SET compra = %s WHERE chave_compra = %s", (chave(1), chave(2)))
    _conferida(nome)
    origem = pasta / "p.json", pasta / "g.json"
    origem[0].write_text(json.dumps([{"n": 1, "pedido": "café torrado"}, {"n": 2, "pedido": "submarino oceânico"}]))
    origem[1].write_text(json.dumps([{"n": 1, "certas": [chave(1)]}, {"n": 2, "conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "parecidas": []}]))
    monkeypatch.setattr(sys, "argv", ["bancada", "guardar", "--nome", "novo", "--tipo", "inedito", "--pedidos", str(origem[0]), "--gabarito", str(origem[1]), "--base", dia])
    assert comando.main() == 0
    for arquivo in origem:
        arquivo.unlink()
    decide = lambda: "rodada que decide se a versão sobe" in medir("novo", ar="HEAD~1")
    assert decide()
    # a outra publicação da mesma compra, num arquivo de ajuste, e depois só o texto de um pedido
    (pasta / "ajuste").mkdir()
    ajuste = pasta / "ajuste" / "sorteadas.json"
    for registro, motivo in (({"n": "s1", "certas": [chave(2)]}, "a compra certa já foi usada (ajuste/sorteadas.json): 1 pedido (1)"),
                             ({"n": "s1", "pedido": "Submarino  oceanico."}, "o texto já apareceu (ajuste/sorteadas.json): 1 pedido (2)")):
        ajuste.write_text(json.dumps([registro]))
        assert not decide()
        assert _a_ultima_medida()["resultado"]["por_que_nao_decide"] == [motivo] and f"Não decide se a versão sobe: {motivo}." in medir("novo", ar="HEAD~1")
        ajuste.unlink()
        assert decide() and _a_ultima_medida()["resultado"]["decide"] is True and _a_ultima_medida()["resultado"]["pode_fechar_a_busca"] is True
    # quem ajusta a busca abre a lista das usadas, e as compras do conjunto fechado não aparecem nela
    assert not conjuntos.USADAS.exists() or chave(1) not in conjuntos.USADAS.read_text()


def test_a_conferencia_do_inedito_so_comeca_se_couber_na_chamada(de_papel, bancada_montada, pasta, monkeypatch, capsys):
    """Ela abre todos os JSON da pasta de dados. O comando que chega a 180 segundos vai para segundo plano, e por isso ela espera a chamada seguinte, que já não refaz a medida."""
    _, papel = de_papel
    dia, _ = bancada_montada
    conjuntos.guardar("fixo-um", "fixo", *_conjunto(pasta, 1, chave=NA_COPIA))
    origem = _conjunto(pasta, 21, texto="outro pedido", chave=lambda n: f"{MUNICIPIO}-1-{n:06d}/2026")
    conjuntos.guardar("novo", "inedito", *origem, compra_de=comando._base_do_dia(dia))
    for arquivo in origem:
        arquivo.unlink()
    monkeypatch.setattr(medida, "PRIMEIRO_PASSO_S", 0)
    medir = lambda conjunto, segundos: (monkeypatch.setattr(sys, "argv", ["bancada", "medir", "--conjunto", conjunto, "--base", dia, "--commit", "HEAD", "--ar", "HEAD~1", "--segundos", str(segundos)]), comando.main())[-1]
    pouco = comando.CONFERE_O_INEDITO_S - 3
    assert medir("fixo-um", pouco) == 0 and medir("novo", pouco) == 4
    assert "no passo que confere se o conjunto ainda é inédito. Chame de novo o mesmo comando" in capsys.readouterr().out and len(list(comando.MEDIDAS.glob("*.json"))) == 1
    respondidas = papel.respostas
    assert medir("novo", 150) == 0 and papel.respostas == respondidas and _a_ultima_medida()["resultado"]["pode_fechar_a_busca"] is True


@espera_as_reservadas
def test_o_clone_da_versao_espera_quem_esta_ligado_a_copia(bancada_montada, monkeypatch):
    """O Postgres não clona um banco em que outra sessão está ligada, e a medida do lote 19 caiu com um erro sem explicação enquanto outro agente lia a cópia."""
    _, nome = bancada_montada
    monkeypatch.setattr(versoes, "vetores_de", lambda codigo, t: [{"gravados": 0}])
    clonar = lambda: versoes.montar_clone(nome, versoes.RAIZ, "ab12cd3" + "0" * 33, [])
    publicacoes = lambda con: con.execute("SELECT count(*) FROM bancada_mesma_compra").fetchone()[0]
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        na_copia = publicacoes(con)
        monkeypatch.setattr(versoes, "ESPERA_A_COPIA_S", 0)
        with pytest.raises(versoes.Parou, match=f"outro programa está ligado à cópia {nome}.* Chame de novo o mesmo comando"):
            clonar()
        # quem estava ligado acaba no meio da espera
        monkeypatch.setattr(versoes, "ESPERA_A_COPIA_S", 12)
        acaba = threading.Timer(6, con.close)
        acaba.start()
        feito = clonar()
        acaba.join()
    try:
        with psycopg.connect(versoes.url_de(feito["banco"]), autocommit=True) as con:
            assert feito == {"banco": f"{nome}_ab12cd3", "vetores_refeitos": 0} and publicacoes(con) == na_copia > 0
    finally:
        versoes.apagar(feito["banco"])


def test_a_parecida_ja_usada_nao_entra_em_conjunto_inedito(bancada_montada, pasta, monkeypatch, capsys):
    """Um pedido de ajuste já tinha a compra como certa, e o conjunto em que ela era a parecida entrava como inédito e decidia."""
    dia, nome = bancada_montada
    _conferida(nome)
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    monkeypatch.setattr(versoes, "no_python_da_nuvem", lambda: None)
    (pasta / "ajuste").mkdir()
    (pasta / "ajuste" / "sorteadas.json").write_text(json.dumps([{"n": "s1", "pedido": "um pedido do ajuste", "certas": [chave(2)]}]))
    (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": "coisa que ninguém comprou"}]))
    conjuntos.guardar("algum", "fixo", *_conjunto(pasta / "ajuste", 1))
    monkeypatch.setattr(sys, "argv", ["bancada", "guardar", "--nome", "novo", "--tipo", "inedito", "--pedidos", str(pasta / "p.json"), "--gabarito", str(pasta / "g.json"), "--base", dia])
    for parecida, codigo in ((2, 3), (3, 0)):
        (pasta / "g.json").write_text(json.dumps([{"n": 1, "conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "parecidas": [{"chave_da_compra": chave(parecida)}]}]))
        assert comando.main() == codigo
    assert "a parecida já foi usada (ajuste/sorteadas.json): 1 pedido (1)" in capsys.readouterr().err


def test_a_medida_em_que_nenhum_pedido_entra_na_conta_termina_com_erro(de_papel, bancada_montada, pasta, monkeypatch, capsys):
    """O resultado ficava só com a linha do tempo, que passa, e a trava da publicação deixava subir."""
    _, papel = de_papel
    dia, _ = bancada_montada
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    nunca = {"conjunto": "nunca_comprada", "chave_da_compra": "nenhuma"}
    for nome, gabarito, frase in (("de-fora", [{"certas": [chave(901)]}, {**nunca, "parecidas": [chave(902)]}], "em 2 de 2 a cópia não tem a compra que o gabarito espera, e em 0 o gabarito não diz"),
                                  ("calado", [nunca, nunca], "em 0 de 2 a cópia não tem a compra que o gabarito espera, e em 2 o gabarito não diz"), ("os-dois", [{"certas": [chave(901)]}, nunca], "em 1 de 2 a cópia não tem")):
        (pasta / "p.json").write_text(json.dumps([{"n": n, "pedido": f"pedido {nome} {n}"} for n in (1, 2)]))
        (pasta / "g.json").write_text(json.dumps([{"n": n, **g} for n, g in enumerate(gabarito, 1)]))
        conjuntos.guardar(nome, "fixo", pasta / "p.json", pasta / "g.json")
        monkeypatch.setattr(sys, "argv", ["bancada", "medir", "--conjunto", nome, "--base", dia, "--commit", "HEAD", "--ar", "HEAD~1", "--lote", "18", "--pacote", "394"])
        assert comando.main() == 3
        erro = capsys.readouterr().err
        assert erro.startswith(f"PAREI: nenhum pedido do conjunto {nome} entra na conta") and frase in erro and "nada foi escrito" in erro
        assert not comando.MEDIDAS.exists() and not (pasta / "vereditos_do_lote_18.txt").exists() and conjuntos.abrir(nome)["medidas"] == [] and papel.respostas == papel.medidas_do_banco == 0


def test_o_resultado_vai_em_campos_do_json(de_papel, pasta):
    """A trava da publicação lê o bloco RESULTADO do texto. Os campos do .json saem da mesma conta."""
    medir, papel = de_papel
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    (pasta / "p.json").write_text(json.dumps([{"n": n, "pedido": f"café torrado {n}"} for n in range(1, 11)]))
    (pasta / "g.json").write_text(json.dumps([{"n": n, "certas": [chave(1)]} for n in range(1, 11)]))
    conjuntos.guardar("dez", "fixo", pasta / "p.json", pasta / "g.json")
    hoje, antes = versoes.resolver("HEAD"), versoes.resolver("HEAD~1")
    papel.cartoes = lambda commit, n: [[chave(2)], [chave(1)], [chave(3)]] if commit == hoje[:12] and n in ("1", "2") else [[chave(1)], [chave(2)], [chave(3)]]
    papel.mac[hoje[:12]] = (17.0, 137.0, 18.0)
    _calibracao(antes)
    texto = medir("dez", no_ar="HEAD~1")
    r = _a_ultima_medida()["resultado"]
    assert (r["commit"], r["decide"], r["por_que_nao_decide"], r["pode_fechar_a_busca"]) == (hoje, True, [], False)
    assert r["acerto"]["resultado"] == r["acerto"]["compras_reais"]["resultado"] == conta.DEPENDE and {k: (c["certos"], c["passa"]) for k, c in r["acerto"]["compras_reais"]["contas"].items()} == {
        "entre_as_3": (10, True), "em_primeiro": (8, False), "ja_selecionada": (8, False)} and r["acerto"]["nunca_compradas"] is None
    assert r["tempo"] == {"pedidos": 40, "acima_de_3_s": 40, "acima_de_20_s": 0, "entre_3_e_20_na_outra": 1, "resultado": conta.NAO_PASSA, "barrada": True}
    assert "- Nas compras reais: são 10 entre as 3 opções, 8 no primeiro cartão e 8 já selecionadas, de 10. A régua pede 9, e a versão só passa entre as 3 opções.\n" in texto
    assert ": DEPENDE DA DECISÃO 281. " in texto and "fica barrada" in texto and not _a_trava_deixa(texto)
    # contra uma versão escolhida à mão a Decisão 238 não diz nada
    a_mao = medir("dez", ar="HEAD~1")
    assert _a_ultima_medida()["resultado"]["tempo"]["barrada"] is None and "barrada" not in a_mao and "pode subir" not in a_mao


def test_os_avisos_de_quem_vai_decidir(de_papel, pasta):
    medir, _ = de_papel
    conjuntos.guardar("com-aviso", "fixo", *_conjunto(pasta, 1, chave=NA_COPIA), aviso="o gabarito deste conjunto é de antes da Decisão 133.")
    texto = medir("com-aviso", commit="HEAD~1", ar="HEAD")
    assert "- AVISO: a base é a da cópia bancada_1" in texto and "- AVISO: o gabarito deste conjunto é de antes da Decisão 133." in texto and "- AVISO: o commit medido não tem " in texto
    assert "o commit medido não tem" not in medir("com-aviso", commit="HEAD", ar="HEAD~1")


def test_as_compras_que_ainda_servem_para_um_conjunto_inedito(bancada_montada, pasta, monkeypatch, capsys):
    dia, nome = bancada_montada
    executar = lambda *a: (monkeypatch.setattr(sys, "argv", ["bancada", *a]), monkeypatch.setattr(versoes, "no_python_da_nuvem", lambda: None), comando.main())[-1]
    assert executar("ineditas", "--base", dia) == 3 and "não há cópia conferida" in capsys.readouterr().err
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        con.execute("UPDATE bancada_mesma_compra SET compra = %s WHERE chave_compra = %s", (chave(1), chave(2)))      # a 2 é outra publicação da 1
    _conferida(nome)
    (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": "café"}]))
    (pasta / "g.json").write_text(json.dumps([{"n": 1, "certas": [chave(1)]}]))
    conjuntos.guardar("visto", "fixo", pasta / "p.json", pasta / "g.json")
    # das compras com documento lido, a 1 e a 2 são uma só e já foi usada
    assert executar("ineditas", "--base", dia, "--tamanho", "2", "--gravar") == 0
    saida = capsys.readouterr().out
    lista = json.loads(gzip.decompress(next(conjuntos.FECHADA.rglob("ineditas_*")).read_bytes()))
    assert chave(1) not in saida and [chave(3)] in lista and not {chave(1), chave(2)}.intersection(k for compra in lista for k in compra)
    assert f"{len(lista)} nunca foram a resposta de um pedido" in saida and "As parecidas dos pedidos de coisa nunca comprada também têm de sair delas." in saida and f"Elas dão {len(lista) // 2} conjuntos inéditos de 2 pedidos" in saida
    # e o comando recusa pelo mesmo caminho a outra publicação da usada, e avisa dos arquivos que ficaram em texto aberto
    (pasta / "p.json").write_text(json.dumps([{"n": 1, "pedido": "ambulância"}]))
    for certa, codigo in ((2, 3), (3, 0)):
        (pasta / "g.json").write_text(json.dumps([{"n": 1, "certas": [chave(certa)]}]))
        assert executar("guardar", "--nome", "novo", "--tipo", "inedito", "--pedidos", str(pasta / "p.json"), "--gabarito", str(pasta / "g.json"), "--base", dia) == codigo
    assert f"Apague {(pasta / 'p.json').resolve()}" in capsys.readouterr().out and conjuntos.nomes() == ["novo", "visto"]


@espera_as_reservadas
def test_medir_e_provar_de_ponta_a_ponta(bancada_montada, pasta, monkeypatch, capsys):
    dia, nome = bancada_montada
    pedidos = [{"n": 1, "pedido": "comprar café torrado para a copa", "tipo": TR, "forma": ""}, {"n": 2, "pedido": "show de música no aniversário", "tipo": EDITAL, "forma": "licitacao"},
               {"n": 3, "pedido": "submarino oceânico", "tipo": TR, "forma": ""}]
    chave = lambda n: f"{MUNICIPIO}-1-{n:06d}/2026"
    gabarito = [{"n": 1, "chave_da_compra": chave(1), "quase_iguais": [{"chave_da_compra": chave(2), "situacao": "a_parte"}]}, {"n": 2, "certas": [chave(3)], "a_parte": [chave(4)]},
                {"n": 3, "conjunto": "nunca_comprada", "chave_da_compra": "nenhuma", "parecidas": []}]
    (pasta / "p.json").write_text(json.dumps(pedidos))
    (pasta / "g.json").write_text(json.dumps(gabarito))
    conjuntos.guardar("ponta", "fixo", pasta / "p.json", pasta / "g.json")
    executar = lambda *a: (monkeypatch.setattr(sys, "argv", ["bancada", *a]), monkeypatch.setattr(versoes, "no_python_da_nuvem", lambda: None), comando.main())[-1]

    # sem cópia conferida, nada é medido
    comum = ("--conjunto", "ponta", "--base", dia, "--commit", "HEAD")
    assert executar("medir", *comum, "--ar", "HEAD") == 3 and "não há cópia conferida" in capsys.readouterr().err
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:          # a cópia da bancada antiga, sem a junção das publicações, também não serve
        copia.anotar(con, "conferida", {"quando": "24/12/2026 17:20:00", "impressao": copia.impressao(con)})
    assert executar("medir", *comum, "--ar", "HEAD") == 3
    _conferida(nome)
    # a chamada que não tem tempo para tudo guarda o que fez, e a seguinte continua
    monkeypatch.setattr(medida, "PRIMEIRO_PASSO_S", 0)
    pedido = ("medir", *comum, "--ar", "HEAD~1", "--lote", "18", "--pacote", "394")
    assert executar(*pedido, "--segundos", "28") == 4 and "continua de onde parou" in capsys.readouterr().out and not comando.MEDIDAS.exists()
    (passos,) = medida.EM_ANDAMENTO.iterdir()
    assert {"conta.json.gz"} < {a.name for a in passos.iterdir()} and any(a.name.endswith("_ficha.json.gz") for a in passos.iterdir())
    assert executar(*pedido) == 0 and list(medida.EM_ANDAMENTO.iterdir()) == []
    saida = capsys.readouterr().out
    # a do pedido 1 em primeiro, a do 2 fora do primeiro lugar, porque o modelo aponta a que o gabarito deixa à parte
    assert re.search(r"compras reais, certa no primeiro cartão +1 de 2, NÃO PASSA +1 de 2, NÃO PASSA +2 de 2", saida) and "- Nas nunca compradas: são 1 de 1. A régua pediria 1, e a versão passa." in saida
    assert "à parte no primeiro cartão: 1 pedido na versão comparada, 1 pedido na versão medida." in saida and "É igual." in saida and "ainda não foi calibrada" in saida
    (arquivo,) = comando.MEDIDAS.glob("medida_*.json")
    dados = json.loads(arquivo.read_text())
    assert [x["certa_nas_3"] == 1 for x in dados["versoes"][1]["linhas"] if x["tipo"] == "certa"] == [True, False] and dados["conhecidos"] == 4
    assert not CHAVE.search(arquivo.read_text()) and "submarino oceânico" not in arquivo.read_text()
    assert (pasta / "vereditos_do_lote_18.txt").read_text().split(" | ")[2:] == ["falta a conferência", f"{arquivo.with_suffix('.txt')}\n"]
    assert conjuntos.abrir("ponta")["medidas"][0]["arquivo"] == arquivo.with_suffix(".txt").name

    # a cópia mexida depois de conferida não serve
    with psycopg.connect(versoes.url_de(nome), autocommit=True) as con:
        for sinal in ("x", ""):
            con.execute("UPDATE texto_do_documento_da_compra SET texto = CASE WHEN %s = '' THEN left(texto, -1) ELSE texto || %s END WHERE chave_compra = %s", (sinal, sinal, chave(2)))
            assert (copia.impressao(con) == copia.ficha(con)["conferida"]["impressao"]) == (sinal == "")
            if sinal:
                assert executar("medir", *comum, "--ar", "HEAD") == 3 and "mudou depois de conferida" in capsys.readouterr().err

    # a rodada do ar, de mentira: as mesmas compras, com o tempo do ar
    casos = {c["n"]: c for c in conjuntos.abrir("ponta")["casos"]}
    registro = {"ms_do_vetor": 500.0, "ms_do_preparo": 130.0, "ms_do_banco": 60.0, "ms_dos_cartoes": 80.0, "ms_do_modelo": 1200.0, "ms_total": 1800.0}
    linhas = []
    for n, (primeira, disse) in {"1": (1, "escolheu"), "2": (4, "escolheu"), "3": (1, "nenhuma")}.items():
        outras = [k for k in (1, 2, 3, 4) if k != primeira][:2]
        compras = [{"chave_compra": chave(k), "linhas_da_mesma_compra": [chave(k)]} for k in (primeira, *outras)]
        escolhida = chave(primeira) if disse == "escolheu" else None
        linhas.append({"n": int(n), "pedido": casos[n]["pedido"], "registro": [{"medida": registro}], "pagina": {
            "segundos": 2.2, "chaves": [c["chave_compra"] for c in compras], "selecionada": escolhida, "veredito": disse},
            "direta": {"resultado": {"compras": compras, "sugerida": escolhida, "modelo_disse": disse, "medida": registro}}})
    (pasta / "saidas.jsonl").write_text("\n".join(map(json.dumps, linhas)))
    codigo = executar("provar", *comum, "--saidas", str(pasta / "saidas.jsonl"))
    prova = capsys.readouterr().out
    assert "PROVA DA BANCADA" in prova and (codigo == 0) == ("a calibração do tempo foi guardada" in prova)
    if codigo == 0:                                          # o primeiro cartão do pedido sem parecida depende do vetor inventado
        assert executar("medir", *comum, "--ar", "HEAD") == 0
        saida = capsys.readouterr().out
        assert "ESTIMADO PARA O AR. Não é medida" in saida and "A conta refaz as 3 buscas que o ar fez" in saida
        tempo = json.loads(max(comando.MEDIDAS.glob("medida_*.json"), key=lambda a: a.stat().st_mtime).read_text())["versoes"][0]["tempo"]["ar"]
        # 500 do vetor, a lista, 1.200 do modelo e 400 fora da busca
        assert len(tempo["segundos"]) == 3 and all(2.15 < s < 3.0 for s in tempo["segundos"]) and not tempo["pergunta_mudou"]
    assert "\u2014" not in prova and not CHAVE.search(prova)
