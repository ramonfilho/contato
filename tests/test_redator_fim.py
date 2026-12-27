"""Tudo o que o programa percebe tem destino: ele conserta, ou a pessoa vê numa frase com o lugar (contato/redator_fim.py). Os alertas são os 13 que ninguém leu em 27/12/2026."""
from types import SimpleNamespace

import pytest

from contato import redator, redator_ficha, redator_fim
from contato import redator_conferencia as conferencia

ALERTAS = [
    "A linha 278 do plano anual sugerida pelo sistema é da Secretaria Municipal de Administração e trata de equipamento, mas a demanda é da Secretaria Municipal de Saúde. Confirme a linha correta antes de seguir.",
    "Confirme com a CCOAF se o porta-isca com chave cabe no elemento 339030 (material de consumo) ou se deve ser classificado como material permanente.",
    "A linha 523 do PCA 2026 sugerida pelo sistema pertence à Secretaria Municipal de Direitos Humanos e Cidadania, mas quem pede é a Secretaria Municipal de Saúde.",
    "Os fatos não trazem a lista de áreas ou exames que o controle externo deve cobrir. Sem ela, a empresa não consegue cotar com precisão. A secretaria precisa informar essa lista.",
    "Os níveis e volumes de bioquímica e hematologia da compra anterior são materiais de controle interno e não foram trazidos para cá.",
    "Linha do plano de contratações anual: a sugestão do sistema aponta a linha 483, que é da Secretaria Municipal de Habitação. Confirme a linha correta antes de copiá-la para o estudo.",
    "Dotação orçamentária: o elemento 449039 corresponde a outros serviços de terceiros, e esta compra é de equipamento. Confirme com a CCOAF se o elemento de despesa está correto.",
    "A linha 468 do plano de contratações anual sugerida pelo sistema é da Secretaria Municipal de Educação. Confirme a linha certa antes de usar.",
    "A dotação sugerida (1102.08.244.0041.2046.33903900) é de Acolhimento Institucional, mas este serviço é executado na residência do idoso.",
    "A dotação sugerida (1123.12.366.0011.2086.33903900) é da ação de EJA, mas o serviço atende salas do ensino fundamental.",
    "O recebimento provisório é 'ao fim de cada etapa', mas os fatos não definem as etapas. É preciso definir quantas são e o que cada uma entrega.",
    "A garantia de 90 dias vem do usual de Contagem para produto e foi aplicada aqui a sensores usados num serviço. Confirmar se faz sentido para este objeto.",
    "O pedido fala em 'escuta' do barulho. O requisito de não gravar áudio protege a privacidade de alunos e professores e não deve sair da especificação.",
]


def _parte(ordem, chave, titulo, texto, quadros=()):
    return SimpleNamespace(ordem=ordem, chave=chave, titulo=titulo, texto=texto, quadros=list(quadros), avisos=[], exigencias=[], estado="pronta", frases=(), fixas=())


def _redacao(partes, respostas=(), trocas=None, alertas=(), resta=1e9, **mais):
    fila = list(respostas)

    def perguntar(entrada, tarefa, sistema=None):
        r.pedidos.append((tarefa, entrada, sistema))
        if fila and isinstance(fila[0], Exception):
            raise fila.pop(0)
        return fila.pop(0) if fila else "nada"

    def corrigir(_partes, numeradas, motivos):
        r.motivos = {f.texto: motivos[f.n] for f in numeradas if f.n in motivos}
        return {f.n: trocas[f.texto] for f in numeradas if f.n in motivos and f.texto in (trocas or {})}
    r = SimpleNamespace(tipo="estudo_tecnico", natureza="material", ficha={"regras": {"prazo": {"texto": "Prazo da entrega: 15 dias.", "origem": "pedido"}}, "decide": {"alertas": list(alertas)}}, compra={}, estudo=None,
                        partes=partes, alertas=list(alertas), posicoes={}, linhas=["Prazo: 15 dias. Valor de R$ 100,00."], fatos=conferencia.Fatos(["Prazo: 15 dias. Valor de R$ 100,00."], 2026), so_dela=None,
                        resta=lambda: resta, perguntar=perguntar, _corrigir=corrigir, gravar=lambda p, e: r.gravadas.append(p.ordem), pedidos=[], gravadas=[], motivos={}, ja_corrigiu=False, cortes=[], **mais)
    return r


@pytest.mark.parametrize("alerta", ALERTAS)
def test_nenhum_alerta_morre_calado(alerta):
    partes = [_parte(1, "objeto", "OBJETO", "Compra de raticida por R$ 100,00."), _parte(2, "alinhamento_ao_plano_anual", "PLANO", "A compra segue o plano."), _parte(3, "orcamento", "ORÇAMENTO", "A despesa sai da saúde.")]
    [d] = redator_fim.dos_alertas([alerta], partes)
    assert d["destino"] in ("consertado", "aviso") and d["onde"] in ("OBJETO", "PLANO", "ORÇAMENTO") and d["frase"].count(". ") == 0
    if d["destino"] == "aviso":
        assert [a["trecho"] for p in partes for a in p.avisos] == [d["frase"]]


def test_o_alerta_do_plano_conserta_o_texto():
    errada = "A compra está na linha 278 do plano anual."
    partes = [_parte(1, "alinhamento_ao_plano_anual", "PLANO", f"{errada} O valor é de R$ 100,00.")]
    r = _redacao(partes, trocas={errada: "A compra não consta do plano anual."}, alertas=[ALERTAS[0]])
    resumo = redator_fim.conferir(r, redator.ServicoForaDoAr)
    assert partes[0].texto == "A compra não consta do plano anual. O valor é de R$ 100,00."
    assert "linha 278" in r.motivos[errada] and resumo["alertas"][0]["destino"] == "consertado"


def test_a_troca_de_palavra_nao_gasta_modelo_e_a_coluna_da_origem_vai_para_a_tela():
    quadro = {"titulo": "Requisitos técnicos", "cabeca": ["Exigência", "Medida", "Como se confere", redator_fim.ORIGEM],
              "linhas": [["Peso", "no máximo 3 kg", "balança", redator_ficha.DO_ESTUDO], ["Cor", "azul", "visual", "pedido da secretaria"]]}
    partes = [_parte(1, "orcamento", "ORÇAMENTO", "A despesa sai de material de consumo, confirmada pela CCOAF. O valor é de R$ 100,00.", [quadro])]
    r = _redacao(partes)
    resumo = redator_fim.conferir(r, redator.ServicoForaDoAr)
    assert "a confirmar pela CCOAF" in partes[0].texto and redator_fim.ORIGEM not in partes[0].quadros[0]["cabeca"] and partes[0].quadros[0]["linhas"][1] == ["Cor", "azul", "visual"]
    assert [a["trecho"] for a in partes[0].avisos] == ["no máximo 3 kg"] and resumo["vicios"] == [] and resumo["trocadas_de_graca"] == 2


def test_a_leitura_do_fim_conserta_e_le_de_novo_uma_vez_so_o_que_mudou():
    ruim, boa = "A empresa entrega em 15 dias o que ninguém fabrica.", "A empresa entrega em 15 dias."
    partes = [_parte(1, "objeto", "OBJETO", "O valor é de R$ 100,00."), _parte(2, "execucao", "EXECUÇÃO", ruim)]
    linhas = "\n".join(f"{n} | problema número {n} da lista | {boa if n == 2 else 'a pessoa confere'}" for n in (2, 1, 3, 4, 5, 6, 7))
    r = _redacao(partes, respostas=[linhas, "nada"], trocas={ruim: boa})
    resumo = redator_fim.conferir(r, redator.ServicoForaDoAr)
    assert [t for t, _, _ in r.pedidos] == [redator_fim.TAREFA] * 2 and "OBJETO" not in r.pedidos[1][1] and "JÁ ACEITO\n- Prazo da entrega: 15 dias." in r.pedidos[0][2]
    assert partes[1].texto == boa and len(resumo["leitura_final"]["primeira"]) <= redator_fim.NO_MAXIMO and resumo["leitura_final"]["segunda"] == []
    assert r.gravadas == [2]          # a que a conferência não tocou não é gravada de novo


def test_o_conserto_que_traz_dado_novo_nao_entra_e_a_pessoa_ve_o_problema():
    ruim = "A entrega é no prazo que a empresa quiser."
    partes = [_parte(1, "execucao", "EXECUÇÃO", f"{ruim} O valor é de R$ 100,00.")]
    r = _redacao(partes, respostas=["1 | o prazo não tem medida | a entrega é em 45 dias"], trocas={ruim: "A entrega é em até 45 dias corridos."})
    redator_fim.conferir(r, redator.ServicoForaDoAr)
    assert ruim in partes[0].texto and any(a["porque"] == "Confira: o prazo não tem medida." and a["trecho"] == ruim for a in partes[0].avisos)


def test_a_afirmacao_sem_fonte_sai_registrada_e_na_duvida_fica():
    solta, presa = "Há poucos fornecedores capazes de atender.", "Existem diversas marcas no mercado, com muitos fabricantes."
    partes = [_parte(1, "mercado", "MERCADO", f"O valor é de R$ 100,00. {solta}\n\n{presa} Por isso, a disputa é por item.")]
    r = _redacao(partes)
    resumo = redator_fim.conferir(r, redator.ServicoForaDoAr)
    assert solta not in partes[0].texto and presa in partes[0].texto and [c.frase for c in r.cortes] == [solta] and resumo["tiradas_sem_fonte"] == 1
    assert {a["trecho"] for a in partes[0].avisos} == {solta, presa}


def test_a_frase_pronta_entra_direto_e_o_recado_vai_para_a_correcao():
    assert redator_fim.pronta("A contratada descarrega o produto sem custo à parte.", "Também será preciso pessoal.")
    assert not redator_fim.pronta("Retirar as frases 63 a 67, que tratam do atestado.", "A contratada apresenta atestado.")
    assert not redator_fim.pronta("Serão desclassificadas as propostas do art. 59.", "Serão desclassificadas as propostas que:")
    ruim, boa = "Também será preciso pessoal para descarregar os sacos.", "A contratada descarrega os sacos sem custo à parte."
    partes = [_parte(1, "providencias", "PROVIDÊNCIAS", f"{ruim} O valor é de R$ 100,00.")]
    r = _redacao(partes, respostas=[f"1 | a descarga é da contratada | {boa}"])
    redator_fim.conferir(r, redator.ServicoForaDoAr)
    assert partes[0].texto.startswith(boa) and r.motivos == {}


@pytest.mark.parametrize(("respostas", "resta"), [([redator.ServicoForaDoAr("cheio")], 1e9), ([], 10)])
def test_sem_modelo_ou_sem_tempo_o_documento_sai_conferido_pelo_programa(respostas, resta):
    partes = [_parte(1, "mercado", "MERCADO", "Há poucos fornecedores capazes. O valor é de R$ 100,00.")]
    resumo = redator_fim.conferir(_redacao(partes, respostas=respostas, resta=resta), redator.ServicoForaDoAr)
    assert resumo["leitura_final"]["rodou"] is False and resumo["leitura_final"]["porque"]
    assert resumo["vicios"] == [] and resumo["tiradas_sem_fonte"] == 1 and partes[0].avisos[0]["trecho"] == "Há poucos fornecedores capazes."
