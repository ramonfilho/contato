"""A leitura forte do documento pronto (contato/redator_leitura_forte.py), com um modelo de mentira e o banco com o usuário do ar.

Os sete pontos: a chave desligada não muda nada, o estudo sozinho e o termo com o estudo ao lado, a troca por programa, o campo em aberto com a pergunta, a segunda leitura só do que mudou,
o passo próprio com a página dizendo "conferindo" e a volta para a conferência de hoje quando a leitura falha, e a parte fixa primeiro com o custo gravado. E os dois casos da pessoa."""
import json
import re
from types import SimpleNamespace

import pytest

from contato import redator_conferencia, redator_leitura_forte as forte
from contato.lambdas import redator as na_nuvem
from tests.test_redator_na_nuvem import PARTE, banco, caso, certo, piloto, quem, resposta  # noqa: F401

DE_HOJE, FORTE = "Você é a última leitura de um documento de contratação", "Você é a última leitura de um documento de uma compra pública"
LETRA = "A cláusula {} explica o cuidado do item na sala de espera."


def _escreve(achados):
    """O modelo de mentira que escreve um parágrafo só de cada parte e, na leitura forte, devolve o que `achados(volta, pedido)` mandar."""
    def responde(pedido, sistema):
        if sistema.startswith(FORTE):
            volta = 2 if "segunda e última volta" in pedido else 1
            dito = achados(volta, pedido)
            return dito if isinstance(dito, str) else json.dumps({"p": dito}, ensure_ascii=False)
        if "Escreva só as partes abaixo" in pedido:
            return "\n".join(PARTE.format(n) + "\n\n" + LETRA.format(chr(64 + int(n))) for n in re.findall(r"PARTE (\d+): ", pedido)) or "{}"
        return resposta(pedido)
    return responde


def _fortes(caso):  # noqa: F811
    return [p for p in caso.mentira.pedidos if "<pedido_e_respostas_do_servidor>" in p]


def _com_a_letra(caso):  # noqa: F811
    return {p["ordem"]: p for p in certo("documento.ler", **caso.compra)["partes"] if "A cláusula " in (p["texto"] or "")}


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setenv(na_nuvem.LEITURA_FORTE, "1")


def _troca(trecho, novo, **mais):
    return {"n": 3, "c": "contradiz", "q": "a sala de espera não existe neste órgão", "l": [[trecho, novo]], **mais}


def test_desligada_nada_muda_e_a_leitura_de_hoje_roda(caso):  # noqa: F811
    assert na_nuvem.os.environ.get(na_nuvem.LEITURA_FORTE) is None
    assert caso.rodar()["situacao"] == "pronto" and caso.seguintes == [] and _fortes(caso) == []


def test_o_passo_proprio_troca_o_trecho_grava_o_custo_e_a_pagina_diz_que_confere(caso, banco, ligada):  # noqa: F811
    vistas, alvo = [], {}

    def achados(volta, pedido):
        vistas.append((volta, certo("documento.ler", **caso.compra).get("conferindo")))
        if volta == 1:
            alvo.update(ordem=min(_com_a_letra(caso)))
            letra = LETRA.format(chr(64 + alvo["ordem"]))
            return [_troca(letra, letra.replace("sala de espera", "sala de atendimento"))]
        return []
    caso.mentira.responde = _escreve(achados)
    assert caso.rodar() == {"situacao": "continua", "etapa": 2} and caso.seguintes[0]["leitura"] == "forte" and _fortes(caso) == []
    assert not certo("documento.ler", **caso.compra).get("conferindo")
    assert caso.rodar(evento=caso.seguintes[0])["situacao"] == "pronto"
    parte = certo("documento.ler", **caso.compra)["partes"][alvo["ordem"] - 1]
    assert "sala de atendimento" in parte["texto"] and any(a["porque"].startswith("O sistema reescreveu este trecho") for a in parte["avisos"])
    assert vistas == [(1, True), (2, True)] and not any(p.startswith(DE_HOJE) for p in caso.mentira.pedidos)
    primeira, segunda = _fortes(caso)
    assert "<estudo>" in primeira and "trocas_feitas" in segunda and "<estudo>" not in segunda
    linhas = banco.execute("SELECT tarefa, count(*) AS n FROM chamada_de_ia WHERE tarefa = %s GROUP BY 1", (forte.TAREFA,)).fetchall()
    assert [(l["tarefa"], l["n"]) for l in linhas] == [(forte.TAREFA, 2)]


def test_a_leitura_que_falha_deixa_o_documento_sair_como_hoje_e_a_que_caiu_nao_paga_de_novo(caso, ligada, monkeypatch):  # noqa: F811
    sistemas = []
    de_antes = _escreve(lambda volta, pedido: "isto não é o combinado")
    caso.mentira.responde = lambda pedido, sistema: sistemas.append(sistema[:90]) or de_antes(pedido, sistema)
    caso.rodar()
    r = caso.rodar(evento=caso.seguintes[0])
    assert r["situacao"] == "pronto" and sum(s.startswith(FORTE) for s in sistemas) == 1 and any(s.startswith(DE_HOJE) for s in sistemas)


def test_a_leitura_que_morreu_no_meio_so_usa_a_resposta_que_ja_foi_paga(caso, ligada, monkeypatch):  # noqa: F811
    caso.mentira.responde = _escreve(lambda volta, pedido: [])
    caso.rodar()
    inteiro = na_nuvem.redator.Redacao.escrever
    with monkeypatch.context() as m, pytest.raises(na_nuvem.DocumentoParou):
        m.setattr(na_nuvem.redator.Redacao, "escrever", lambda self, p: (inteiro(self, p), (_ for _ in ()).throw(na_nuvem.DocumentoParou("a função morreu")))[0])
        caso.rodar(evento=caso.seguintes[0])
    antes = len(_fortes(caso))
    certo("documento.retomar", usuario_id=caso.compra["usuario_id"], processo_id=caso.compra["processo_id"], tipo=caso.compra["tipo"])
    assert caso.rodar()["situacao"] in ("continua", "pronto")
    if caso.seguintes[1:]:
        caso.rodar(evento=caso.seguintes[-1])
    assert len(_fortes(caso)) == antes == 1


def test_a_pessoa_corrige_enquanto_a_leitura_corre_o_texto_dela_fica_e_o_apontamento_vira_aviso(caso, ligada):  # noqa: F811
    feito = {}

    def achados(volta, pedido):
        if volta == 2:
            return []
        dela, outra = sorted(_com_a_letra(caso))[:2]
        p = certo("documento.ler", **caso.compra)["partes"][dela - 1]
        certo("documento.corrigir_parte", **caso.compra, ordem=dela, texto=p["texto"] + "\n\nTexto da pessoa.", sobre=p["id"])
        feito.update(dela=dela, outra=outra)
        return [_troca(LETRA.format(chr(64 + n)), LETRA.format(chr(64 + n)).replace("sala de espera", "sala de atendimento")) for n in (dela, outra)]
    caso.mentira.responde = _escreve(achados)
    caso.rodar()
    assert caso.rodar(evento=caso.seguintes[0])["situacao"] == "pronto"
    partes = {p["ordem"]: p for p in certo("documento.ler", **caso.compra)["partes"]}
    dela, outra = partes[feito["dela"]], partes[feito["outra"]]
    assert dela["por"] == "pessoa" and dela["texto"].endswith("Texto da pessoa.") and "sala de espera" in dela["texto"]
    assert any(a["porque"].startswith("Confira: a sala de espera não existe") for a in dela["avisos"])
    assert "sala de atendimento" in outra["texto"] and outra["por"] == "sistema"


def test_o_termo_so_comeca_com_o_estudo_aprovado(caso):  # noqa: F811
    r = certo("documento.comecar", usuario_id=caso.compra["usuario_id"], processo_id=caso.compra["processo_id"], tipo="termo_de_referencia")
    assert "nao pode ser escrito agora" in r["recusado"]


# ---- a troca e a pergunta, sem banco

def _parte(texto, ordem=1, quadros=()):
    return SimpleNamespace(ordem=ordem, chave="objeto", titulo="Objeto", texto=texto, quadros=list(quadros), avisos=[], exigencias=[], frases=[], estado="pronta")


def _r(partes, tipo="estudo_tecnico", estudo=None):
    fatos = redator_conferencia.Fatos(["A compra tem 10 cadeiras e a entrega leva 30 dias.", "Prazo de 30 dias."], 2026)
    return SimpleNamespace(tipo=tipo, partes=partes, compra={"itens": [{"texto": "cadeira de rodas", "quantidade": 10}]}, ficha={"regras": {}, "decide": {}}, estudo=estudo, fatos=fatos, ano=2026,
                           so_dela=redator_conferencia.Antigo(""), da_pessoa=[], campos_da_leitura=set(), trocar_no_banco=None, gravar=lambda p, e: None)


def _fontes(r):
    return forte.Fontes(forte.numeros("10 cadeiras 30 dias"), forte.numeros("5 dias, art. 41"), r.fatos, r.so_dela, set())


@pytest.mark.parametrize("texto, trecho, novo, mais, porque", [
    ("Entrega em 30 dias. Entrega em 30 dias.", "Entrega em 30 dias.", "Entrega em 30 dias úteis.", {}, "aparece 2 vezes"),
    ("A garantia segue o art. 40 da Lei 14.133/2021.", "segue o art. 40 da Lei 14.133/2021", "é de 30 dias", {}, "some do documento a citação art. 40"),
    ("A garantia segue o art. 40 da Lei 14.133/2021.", "segue o art. 40", "segue o art. 41", {"z": 1}, ""),
    ("A entrega é na sede.", "na sede", "na sede em 77 dias", {}, "número sem origem"),
    ("A entrega é na sede.", "na sede", "na sede em 30 dias", {}, ""),
    ("São 10 cadeiras.", "10 cadeiras", "10 cadeiras, em 2 entregas de 5", {"k": [["2*5", "11"]]}, "a conta não fecha"),
    ("A entrega é na sede.", "na sede", "[FALTA: o endereço]", {}, "sem a pergunta"),
    ("A entrega é na sede.", "na sede", "[FALTA: o endereço]", {"g": "Onde é a entrega?"}, ""),
    ("O prazo é o do edital.", "O prazo é o do edital.", "", {"a": "art. 6º"}, "a lei exige"),
])
def test_a_troca_so_entra_quando_o_programa_deixa(texto, trecho, novo, mais, porque):
    r = _r([_parte(texto)])
    x = forte.ler_resposta(json.dumps({"p": [_troca(trecho, novo, **mais)]}))[0]
    recusado = forte.recusa(x, r.partes, _fontes(r))
    assert (porque in recusado) if porque else recusado == ""


def test_o_que_so_a_prefeitura_sabe_vira_campo_com_a_pergunta_e_a_sugestao_so_com_fonte():
    r = _r([_parte("A entrega é na sede. O fiscal confere na hora.")])
    achados = forte.ler_resposta(json.dumps({"p": [
        _troca("na sede", "[FALTA: o endereço da entrega]", g="Onde é a entrega?", r="Na sede da rua Principal"),
        _troca("na hora", "em [FALTA: o prazo da conferência]", g="Em quantos dias o fiscal confere?", r="5 dias", f="art. 140 da Lei 14.133/2021")]}))
    assert len(forte._por(r, r.partes, achados, _fontes(r))) == 2
    com, sem = sorted((a["porque"] for a in r.partes[0].avisos), key=len, reverse=True)
    assert "Sugestão do sistema: 5 dias. Fonte: art. 140" in com and sem == "Pergunta à secretaria: Onde é a entrega?"
    assert r.campos_da_leitura == {"[FALTA: o endereço da entrega]", "[FALTA: o prazo da conferência]"}


def test_o_termo_vai_com_o_estudo_aprovado_ao_lado_e_a_parte_fixa_e_sempre_a_mesma():
    termo, estudo = _r([_parte("O termo.")], "termo_de_referencia", "O estudo aprovado."), _r([_parte("O estudo.")])
    assert "<estudo_aprovado>\nO estudo aprovado." in forte.entrada(termo, termo.partes, "") and "estudo_aprovado" not in forte.entrada(estudo, estudo.partes, "")
    assert forte.sistema().startswith(FORTE) and forte.lei_de_toda_compra() in forte.sistema() and "cadeira" not in forte.sistema()


# ---- os defeitos da prova de 28/12/2026, 05:33

SACO = {"exigencia": "Tamanho do saco", "medida": "15 a 25 kg", "confere": "conferência do fiscal", "origem": "a compra anterior de Contagem deste objeto"}


def _com_quadro(texto, requisitos=(SACO,), frases=()):
    p = _parte(texto, quadros=[{"titulo": "Requisitos técnicos", "cabeca": ["Exigência", "Medida", "Como se confere", "De onde vem a medida"], "linhas": [[q["exigencia"], q["medida"], q["confere"], q["origem"]] for q in requisitos]}])
    p.frases = list(frases)
    r = _r([p])
    r.ficha = {"regras": {}, "decide": {"requisitos": [dict(q) for q in requisitos]}}
    r.guardadas = []
    r.guardar_ficha = lambda nova: r.guardadas.append(nova) or nova
    return r


def _da_ficha(r, **mais):
    f = _fontes(r)
    f.decide, f.regras = json.loads(json.dumps([r.ficha["decide"], r.ficha["regras"]]))
    for k, v in mais.items():
        setattr(f, k, v)
    return f


def _um(*lugares, **mais):
    return forte.ler_resposta(json.dumps({"p": [{"n": 3, "q": "o quadro limita o saco e a embalagem diz que o tamanho do saco é livre", "l": [list(x) for x in lugares], **mais}]}))


LIVRE = ("Tamanho do saco | 15 a 25 kg", "Tamanho do saco | livre, com preço por quilograma")


def test_o_quadro_o_texto_e_a_ficha_mudam_juntos():
    r = _com_quadro("O tamanho do saco vai de 15 a 25 kg.")
    assert len(forte._por(r, r.partes, _um(LIVRE, ("vai de 15 a 25 kg", "é livre")), _da_ficha(r))) == 2
    p, dele = r.partes[0], r.ficha["decide"]["requisitos"][0]
    assert p.texto == "O tamanho do saco é livre." and p.quadros[0]["linhas"][0][1] == dele["medida"] == "livre, com preço por quilograma"
    assert p.quadros[0]["linhas"][0][3] == dele["origem"] == "condição fixada neste estudo" and r.guardadas[0]["decide"]["requisitos"][0] == dele


@pytest.mark.parametrize("requisito, lugares, mais", [
    ({**SACO, "origem": "corrigido por uma pessoa no estudo"}, [LIVRE, ("vai de 15 a 25 kg", "é livre")], {}),          # a pessoa corrigiu o requisito
    (SACO, [("vai de 15 a 25 kg", "é livre")], {}),          # o quadro ficou esquecido
    (SACO, [LIVRE], {}),          # o texto ficou esquecido
    (SACO, [LIVRE, ("vai de 15 a 25 kg", "é livre"), ("Frase da prefeitura que não muda nunca aqui.", "Outra.")], {}),
    (SACO, [LIVRE, ("vai de 15 a 25 kg", "é livre")], {"e": ["O saco tem de 15 a 25 kg"]}),          # o estudo aprovado diz o mesmo
])
def test_o_problema_muda_em_todos_os_lugares_ou_em_nenhum(requisito, lugares, mais):
    texto = "O tamanho do saco vai de 15 a 25 kg.\n\nFrase da prefeitura que não muda nunca aqui."
    r = _com_quadro(texto, [requisito], ["Frase da prefeitura que não muda nunca aqui."])
    achados = _um(*lugares, **mais)
    assert forte._por(r, r.partes, achados, _da_ficha(r, estudo="Parte 3. O saco tem de 15 a 25 kg.")) == [] and all(x.recusa for x in achados)
    assert r.partes[0].texto == texto and r.partes[0].quadros[0]["linhas"][0][1] == "15 a 25 kg" and r.guardadas == []


def test_o_prazo_que_mora_na_frase_da_prefeitura_muda_na_regra_da_ficha():
    fixa = "O bem que parar é consertado no local ou trocado por outro igual em até 24 horas, contados do chamado."
    r = _com_quadro(fixa, frases=[fixa])
    r.ficha["regras"] = {"troca": {"texto": "O bem que parar é consertado ou trocado por outro igual em até 24 horas do chamado", "valor": "24 horas", "origem": "o que Contagem mais usa"}}
    assert forte._por(r, r.partes, _um(("em até 24 horas, contados do chamado", "em até [FALTA: o prazo do conserto], contado do chamado"), g=["Em quanto tempo?"]), _da_ficha(r))
    assert r.partes[0].texto == fixa.replace("24 horas", "[FALTA: o prazo do conserto]") and forte.regras_da_leitura(r.ficha)["troca"]["valor"] == "[FALTA: o prazo do conserto]"


def test_a_troca_que_cria_problema_sem_conserto_e_desfeita_e_o_trecho_nao_achado_tem_outra_chance():
    r = _com_quadro("A garantia é de 30 dias. O fiscal confere a cadeira na sede.")
    r.resta, r.fora_do_ar, r.so_a_guardada, r.modelo_da, r.abrir_lei, r.guardar_leitura, r.leitura_guardada = lambda: 900, RuntimeError, False, lambda t: ("m",), None, None, None
    falas = [{"p": [{"q": "a", "l": [["é de 30 dias", "é de 30 dias corridos"]]}, {"q": "b", "s": 3, "l": [["O gestor confere a cadeira", "A fiscal confere a cadeira"]]}, {"q": "c", "l": [["nada disto existe", "x"]]}]},
             {"p": [{"n": 1, "q": "criou outro", "l": [["trecho que não existe", "y"]]}, {"n": 2, "q": "b", "l": [["O fiscal confere a cadeira", "A fiscal confere a cadeira"]]}]}]
    pedidos = []
    r.perguntar_uma_vez = lambda texto, *_: pedidos.append(texto) or json.dumps(falas[len(pedidos) - 1])
    feito = forte.conferir(r, r.partes)
    assert r.partes[0].texto == "A garantia é de 30 dias. A fiscal confere a cadeira na sede." and "trechos_nao_achados" in pedidos[1]
    assert [x["problema"] for x in feito["nao_achados"]] == ["c"] and feito["inteiros"] == 1 and {x["problema"] for x in feito["ficaram"]} == {"a", "c", "criou outro"}


def test_cada_campo_leva_a_sua_pergunta_e_o_numero_do_documento_passa_nas_duas_conferencias():
    r = _r([_parte("Os teores são estes. O total é o do pedido.")])
    f = _fontes(r)
    f.numeros |= forte.numeros("R$ 110.239,80")
    dois = _um(("são estes", "são [FALTA: proteína] e [FALTA: gordura]"), g=["Qual a proteína?", "Qual a gordura?"])
    assert len(forte._por(r, r.partes, dois, f)) == 1 and [a["porque"] for a in r.partes[0].avisos] == ["Pergunta à secretaria: Qual a proteína?", "Pergunta à secretaria: Qual a gordura?"]
    assert forte.recusa(_um(("é o do pedido", "é de R$ 110.239,80"))[0], r.partes, f) == ""


def test_o_artigo_longo_chega_inteiro_ou_diz_que_foi_cortado():
    assert forte.artigo_inteiro("a; " * 1200).count("a;") == 1200 and "[o sistema cortou o artigo aqui: ele tem 8999 letras" in forte.artigo_inteiro("a; " * 3000)


def test_o_que_ficou_aparece_do_mais_grave_ao_menos_e_o_resto_vai_para_a_lista_fechada():
    from contato import redator_fim, tela_do_documento
    r = _r([_parte("Um. Dois. Três.")])
    ficaram = [{"trecho": t, "problema": f"problema {t}", "recusa": "x", "ordem": 1, "grupo": n, "gravidade": n} for n, t in enumerate(("Um", "Dois", "Três"), 1)]
    forte.avisar_o_que_ficou(r, r.partes, {"ficaram": ficaram})
    redator_fim.so_o_que_e_da_pessoa(r)
    assert [a["trecho"] for a in r.partes[0].avisos if not a.get("do_sistema")] == ["Dois", "Três"]
    pagina = tela_do_documento._relatorio([{"ordem": 1, "avisos": r.partes[0].avisos, "exigencias": []}])
    assert "Outros pontos para conferir (1)" in pagina and pagina.index("problema Três") < pagina.index("problema Dois") < pagina.index("Outros pontos") < pagina.index("problema Um")


def test_o_leitor_do_termo_recebe_o_estudo_com_as_tabelas():
    r = _r([_parte("O termo.")], "termo_de_referencia", "O estudo aprovado.")
    r.estudo_com_tabelas = "O estudo aprovado.\nTabela: Requisitos técnicos\nTamanho do saco | livre"
    assert "Tamanho do saco | livre\n</estudo_aprovado>" in forte.entrada(r, r.partes, "")
