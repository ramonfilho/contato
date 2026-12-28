"""O redator sem modelo de verdade: a estrutura, a conferência, a leitura, a correção por frase e a queda no meio."""
import re

import pytest

from contato import modelo, redator
from contato import redator_conferencia as c
from contato import redator_leitura as l
from contato import redator_vicios as v

COMPRA = {"secretaria": "Secretaria Municipal de Saúde", "titulo": "Ração para os cães", "itens": [{"texto": "ração seca para cães", "quantidade": "2400", "unidade": "quilograma", "tipo": "material"}],
          "entrega": {"local": "Centro de Zoonoses", "prazo": "15 dias corridos"}, "linha_do_plano": "linha 214 do plano de 2027"}
USO = modelo.Uso(entrada=1, saida=1, cache_lidos=0, cache_escritos_5m=0, cache_escritos_1h=0)
INVENTADA = "Hoje o centro recebe doações de ração toda semana."


class Falso:
    """Responde como o modelo: escreve uma invenção na parte 2, a leitura a acusa, e a correção a tira. `cai` são as chamadas em que o serviço falha."""
    def __init__(self, cai=()):
        self.cai, self.tarefas = set(cai), []

    def escrever(self, sistema, entrada, *, tarefa):
        self.tarefas.append(tarefa)
        if len(self.tarefas) in self.cai:
            raise redator.ServicoForaDoAr("fora do ar", 0.0)
        if tarefa == "redacao_decide":
            texto = '{"objeto": "Compra de ração.", "solucao": "Ração seca em 77 lotes. Entrega parcelada.", "divisao": "item único", "garantia": {"medida": "12 meses", "origem": "praxe"},' \
                    '"requisitos": [{"exigencia": "embalagem", "medida": "saco de 15 kg", "confere": "pesagem", "origem": "usual"}]}'
        elif tarefa.startswith("redacao_escreve"):
            texto = "\n".join(f"=== PARTE {n} ===\nA ração vai alimentar os cães do centro. {INVENTADA if n == '2' else ''} A entrega sai em 15 dias corridos e a troca em 5 dias úteis."
                              for n in re.findall(r"(?m)^PARTE (\d+):", entrada))
        elif "\nAS EXIGÊNCIAS" in entrada:
            primeira = re.search(r"(?m)^(\d+)", entrada).group(1)
            texto = "\n".join(f"E{n} sim {primeira}" for n in re.findall(r"(?m)^E(\d+) ", entrada))
        elif tarefa == "redacao_le":
            texto = "\n".join(f"{n} S | que o centro recebe doações" if t == INVENTADA else f"{n} D" for n, t in re.findall(r"(?m)^(\d+)\. (.+)$", entrada))
        else:
            texto = "\n".join(f"{n} | A doação não garantiria a quantidade." for n in re.findall(r"(?m)^(\d+) \|", entrada))
        return redator.Resposta(texto, USO)


def escrever(escritor, prontas=None, **mais):
    gravadas = {}
    r = redator.Redacao("estudo_tecnico", COMPRA, escritor, lambda p, e: gravadas.__setitem__(p.ordem, (p.estado, list(e))), dormir=lambda s: None, **mais)
    return r, r.escrever(prontas), gravadas


def test_a_frase_inventada_sai_e_o_resto_da_parte_fica_igual():
    r, resumo, gravadas = escrever(Falso())
    texto = r.partes[1].texto
    assert INVENTADA not in texto and "A doação não garantiria a quantidade." in texto and texto.startswith("A ração vai alimentar os cães do centro.")
    assert any("ninguém informou que o centro recebe doações" in a["porque"] for a in resumo["feito_pelo_sistema"]) and sum(not a.get("do_sistema") for p in r.partes for a in p.avisos) <= 2          # a pessoa só lê o que depende dela, e o resto fica no bloco fechado
    assert all(estado == "pronta" for estado, _ in gravadas.values()) and not resumo["sem_lugar"]
    assert "77" not in r.decisoes["solucao"] and "Entrega parcelada." in r.decisoes["solucao"]


def test_o_prazo_da_praxe_entra_com_o_aviso_e_o_do_pedido_nao():
    _, resumo, _ = escrever(Falso())
    todos = resumo["feito_pelo_sistema"]
    porques = [a["porque"] for a in todos if a["trecho"] == "5 dias úteis"]
    assert len(porques) == 1 and "Contagem mais usa" in porques[0]          # uma vez só no documento, e não em cada parte
    assert all(a["trecho"] != "15 dias corridos" for a in todos)


def test_a_queda_no_meio_espera_e_tenta_de_novo_sozinha():
    _, resumo, _ = escrever(Falso(cai=(1, 4)))
    assert resumo["quedas"] == 2 and resumo["escritas"] == resumo["partes"]


def test_quem_recomeca_escreve_so_as_partes_que_faltam():
    r, _, _ = escrever(Falso())
    prontas = {p.ordem: {"chave": p.chave, "estado": p.estado, "texto": p.texto, "quadros": p.quadros, "avisos": p.avisos, "exigencias": p.exigencias} for p in r.partes}
    prontas[3]["estado"] = "fila"
    escritor = Falso()
    _, resumo, _ = escrever(escritor, prontas)
    assert resumo["escritas"] == 1 and escritor.tarefas.count("redacao_escreve") == 1 and not resumo["sem_lugar"]


def test_o_servico_que_nao_volta_sobe_quando_o_tempo_acaba():
    with pytest.raises(redator.ServicoForaDoAr):
        escrever(Falso(cai=range(1, 999)), resta=lambda: 30)


def test_o_campo_sem_nome_e_achado_e_o_que_entra_no_lugar_diz_o_que_falta():
    fatos = c.Fatos(["Prazo: 15 dias corridos"], 2026)
    texto = "O prazo da troca é de [FALTA: texto]. A dotação é [FALTA: a dotação orçamentária]. A garantia é de 7 meses."
    assert [p.tipo for p in c.problemas(texto, fatos)] == ["campo", "numero"]
    limpo, _ = c.limpar(texto, fatos)
    assert '[FALTA: o dado em "O prazo da troca é de"]' in limpo and '[FALTA: quantos meses em "A garantia é de"]' in limpo and c.problemas(limpo, fatos) == []
    assert c.problemas("[FALTA: a garantia mínima. Sugestão: 12 meses]", fatos) == []


def test_as_frases_saem_numeradas_com_o_texto_fixo_marcado():
    p = redator.Parte(1, "objeto", "OBJETO", frases=["A despesa corre pela dotação da secretaria."],
                      texto="Compra do art. 6º da lei. Vale para todos os cães.\n\nA despesa corre pela dotação da secretaria.\n\n- Item da lista com seis palavras.",
                      quadros=[{"titulo": "Q", "cabeca": ["a"], "linhas": [["célula com mais de quatro palavras"]]}])
    f = l.frases([p])
    assert [(x.paragrafo, x.fixa) for x in f] == [(1, False), (1, False), (2, True), (3, False), (0, False)] and f[0].texto == "Compra do art. 6º da lei."
    l.trocar([p], {2: "", 4: "Outra coisa.", 5: "nova"}, f)
    assert p.texto == "Compra do art. 6º da lei.\n\nA despesa corre pela dotação da secretaria.\n\n- Outra coisa." and p.quadros[0]["linhas"] == [["nova"]]


def test_a_leitura_nao_aceita_fonte_que_nao_existe_nem_frase_pulada():
    p = redator.Parte(1, "objeto", "OBJETO", texto="A primeira frase tem cinco palavras. A segunda frase também tem. A terceira frase também tem.")
    f = l.frases([p])
    lida = l.ler("1 F9\n2 S | que atrasou\nE1 sim 2\nE2 não | falta o custo\nE3 sim 88", f, [{"id": "a"}, {"id": "b"}, {"id": "c"}], quantas_fontes=3)
    assert [x.n for x in lida.sem_veredito] == [1, 3] and lida.sem_origem[0].afirma == "que atrasou"
    assert lida.respondidas["a"].n == 2 and lida.faltam == {"b": "falta o custo"} and "c" not in lida.respondidas


def test_a_correcao_diz_que_a_frase_esta_boa_que_ela_sai_ou_a_troca():
    assert l.ler_correcao("1 | ok\n2 | Sai.\n3 | Frase nova.\n9 | x", {1: "", 2: "", 3: "", 4: ""}) == {1: None, 2: "", 3: "Frase nova."}


def test_a_compra_de_outra_cidade_nao_e_fonte_do_que_se_diz_da_secretaria():
    daqui, de_fora = (redator.Redacao("estudo_tecnico", COMPRA, Falso(), lambda p, e: None, antigo=t) for t in ("Prefeitura Municipal de Contagem. O canil é da saúde.", "Prefeitura de Betim. O canil é da saúde."))
    daqui._decidir()
    de_fora._decidir()
    assert "TEXTO DA COMPRA ESCOLHIDA" in daqui.sistema_da_leitura and "TEXTO DA COMPRA ESCOLHIDA" not in de_fora.sistema_da_leitura
    assert "O canil" in "".join(de_fora._trechos(de_fora.partes[:1], leve=False))


def test_a_frase_com_campo_que_nao_existe_sai_e_a_sugestao_com_fonte_fica():
    r, _, _ = escrever(Falso())
    p = r.partes[1]
    p.texto = "A entrega é única. O peso é de [FALTA: o peso de cada saco]. A troca sai em [FALTA: o prazo da troca. Sugestão: 5 dias úteis]."
    r._limpar(p)
    assert p.texto == "A entrega é única. A troca sai em 5 dias úteis."
    p.texto = "A entrega é única.\n\n[FALTA: a conta das quantidades, com o número de idosos]"          # o que o modelo abriu e a limpeza não pegou para na última barreira
    p.estado, p.avisos = "pronta", []
    assert redator.redator_fim.sem_campo(r) == 1 and p.texto == "A entrega é única.\n\nA secretaria junta ao processo a conta das quantidades, com o número de idosos."
    assert [a["porque"] for a in p.avisos] == ["Confira: junte ao processo a conta das quantidades, com o número de idosos."]


def test_a_equipe_de_planejamento_e_o_sigilo_estao_no_estudo():
    r = redator.Redacao("estudo_tecnico", {**COMPRA, "responsavel": {"nome": "Servidora Teste", "cargo": "Analista", "matricula": "0"}}, Falso(), lambda p, e: None)
    fim = next(p for p in r.partes if p.chave == "responsavel_pela_elaboracao")
    assert r._pelo_programa(fim) and "Decreto municipal 832/2023" in fim.texto and "Servidora Teste" in fim.texto and "[FALTA:" not in fim.texto and "- Área técnica: ____" in fim.texto
    assert redator.SIGILO in next(p for p in r.partes if p.chave == "viabilidade").frases
    r.compra = {**r.compra, "equipe": [{"area": "Área técnica", "nome": "Servidor Teste Dois", "cargo": "Engenheiro", "matricula": "1"}]}
    assert r._pelo_programa(fim) and "Área técnica: Servidor Teste Dois, Engenheiro, 1" in fim.texto and "[FALTA:" not in fim.texto


# a frase cortada no meio e emendada na outra ("conforme o mA assistência técnica"), que saiu em 8 dos 36 documentos de 27/12/2026

def test_a_frase_trocada_entra_no_lugar_mesmo_quando_o_texto_mudou_depois_da_numeracao():
    parte = redator.Parte(1, "objeto", "Objeto", texto="O atestado é medida pela prova. A manutenção será feita conforme o manual. A assistência técnica fica em Contagem.")
    numeradas = l.frases([parte])
    parte.texto = parte.texto.replace("medida pela prova", "conferido na entrega, com a nota")
    l.trocar([parte], {2: "A manutenção segue o manual do fabricante."}, numeradas)
    assert parte.texto == "O atestado é conferido na entrega, com a nota. A manutenção segue o manual do fabricante. A assistência técnica fica em Contagem."


def test_a_troca_de_palavra_de_graca_nao_corta_a_frase_que_a_leitura_corrige():
    class ComFalaDoPrograma(Falso):
        def escrever(self, sistema, entrada, *, tarefa):
            r = super().escrever(sistema, entrada, tarefa=tarefa)
            return redator.Resposta(r.texto.replace("A ração vai alimentar", "A medida pela prova é o peso, e a prova usa a ficha desta compra e a praxe de Contagem. A ração vai alimentar"), USO) if tarefa.startswith("redacao_escreve") else r
    r, _, _ = escrever(ComFalaDoPrograma())
    texto = next(p.texto for p in r.partes if p.ordem == 2)
    assert v.pedacos_soltos(texto) == [] and "A doação não garantiria a quantidade." in texto and "15 dias corridos" in texto


def test_o_programa_acha_a_frase_cortada_e_nao_acusa_a_sigla_nem_o_endereco():
    for cortada in ("feitas conforme o mA assistência técnica será prestada", "antes da contratação.atação. Esse teste", "durante os 12 meses. meses. Sem eles", "no recebiNão se exige amostra", "no contrato.A secretaria"):
        assert v.pedacos_soltos(cortada), cortada
    assert v.pedacos_soltos("Ruído de 30 a 130 dBA, com pH 7. O art. 18 e o inc. IV valem em www.gov.br/compras.") == []
