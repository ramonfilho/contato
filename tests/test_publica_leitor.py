"""A rodada do leitor do Portal que o scripts/publica.py chama ele mesmo (23/12/2026), em vez de esperar até 15 minutos pela do
relógio. O leitor é de mentira, e nenhum teste chama a nuvem."""
import base64
import json

import pytest

from tests.test_publica import (  # noqa: F401
    RELOGIO_DO_LEITOR,
    T0,
    Mundo,
    Resposta,
    _vez_da_contagem_do_teste,
    eventos,
    publica,
    rodada_do_leitor,
)

DE_VERDADE = getattr(publica, "motivo_para_nao_chamar", None)
CHAMADA = "rodada-que-o-programa-chamou"
DO_RELOGIO = "6a6b1913-560f-4221-a178-c98015c81d77"  # a rodada do relógio que o eventos() de test_publica.py escreve
LENTO = publica.LEITOR_LENTO


@pytest.fixture(autouse=True)
def _com_a_chamada(_vez_da_contagem_do_teste, monkeypatch):  # noqa: F811
    monkeypatch.setattr(publica, "motivo_para_nao_chamar", DE_VERDADE)


def relogio_de(nome, expressao="rate(1 hour)"):
    return {nome: {"expressao": expressao, "fuso": None, "alvo": f"arn:aws:lambda:us-east-1:123456789012:function:{nome}"}}


class ComLeitor(Mundo):
    """O mundo de mentira com um leitor que pode ser chamado. A rodada chamada leva `leva_s`, e o registro dela só aparece
    depois da chamada. Antes disso o registro mostra o que `registro` trouxer."""

    def __init__(self, falhas=0, leva_s=28, resposta=None, por_funcao=None, sem_cauda=False, **kw):
        kw.setdefault("registro", [[]])
        super().__init__(**kw)
        self.falhas, self.leva_s, self.resposta, self.sem_cauda = falhas, leva_s, resposta, sem_cauda
        self.por_funcao = por_funcao or {}

    def __call__(self, args):
        args = [str(a) for a in args]
        if args[:3] == ["aws", "lambda", "invoke"] and publica.FUNCAO_LEITOR in args:
            self.chamadas.append(args)
            if self.resposta is not None:
                return self.resposta
            self.relogio += self.leva_s
            linhas = [[ts, m.replace(DO_RELOGIO, CHAMADA)] for ts, m in eventos(falhas=self.falhas, duracao_ms=self.leva_s * 1000)]
            self.registro = [linhas]
            cauda = base64.b64encode(f"END RequestId: {CHAMADA}\n{linhas[-1][1]}".encode()).decode()
            corpo = {"errorMessage": "falhou", "errorType": "RuntimeError"} if self.falhas else {"modalidades": []}
            return Resposta(json.dumps(corpo) + json.dumps({"StatusCode": 200, **({} if self.sem_cauda else {"LogResult": cauda})}))
        if args[:2] == ["aws", "logs"] and publica.porteiro.FILTRO in args:
            funcao = args[args.index("--log-group-name") + 1].rsplit("/", 1)[1]
            if funcao in self.por_funcao:
                self.chamadas.append(args)
                return Resposta(json.dumps(self.por_funcao[funcao]))
        return super().__call__(args)

    def chamou_o_leitor(self):
        return [c for c in self.chamou("aws", "lambda", "invoke") if publica.FUNCAO_LEITOR in c]


def test_o_programa_chama_a_rodada_e_confere_a_que_ele_chamou_sem_esperar_o_relogio():
    mundo = ComLeitor()
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    assert len(mundo.chamou_o_leitor()) == 1
    assert mundo.relogio < 60  # os 28 s da rodada e os 5 s da publicação, em vez de até 15 minutos
    assert "O relógio do leitor segue ligado e chama a função" in mundo.texto
    assert "O programa chama agora uma rodada do leitor" in mundo.texto and "terminou em 28 s, sem falha" in mundo.texto


def test_a_chamada_usa_o_perfil_dos_agentes_e_espera_mais_que_o_limite_da_funcao():
    mundo = ComLeitor()
    mundo.roda_o_programa()
    (c,) = mundo.chamou_o_leitor()
    assert c[c.index("--profile") + 1] == "agentes" and int(c[c.index("--cli-read-timeout") + 1]) > 600
    assert publica.FUNCAO_LEITOR in c and c[c.index("--payload") + 1] == "{}"


def test_rodada_chamada_que_falha_reprova_a_publicacao_como_a_do_relogio():
    mundo = ComLeitor(falhas=2)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert "A rodada teve 2 falhas" in mundo.texto and len(mundo.chamou_o_leitor()) == 1


@pytest.mark.parametrize("resposta", [Resposta("", 254, "AccessDeniedException"), Resposta("", 255, "Read timeout on endpoint")])
def test_chamada_que_falha_volta_a_esperar_o_relogio_sem_repetir(resposta):
    mundo = ComLeitor(resposta=resposta, registro=[[], [], eventos(com_fim=False), eventos()])
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    assert len(mundo.chamou_o_leitor()) == 1
    assert "espera a rodada do relógio, como antes" in mundo.texto and mundo.relogio >= 45


def test_resposta_sem_o_nome_da_rodada_confere_a_primeira_depois_da_publicacao():
    mundo = ComLeitor(sem_cauda=True)
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    assert "sem dizer qual foi a rodada" in mundo.texto


def test_so_a_rodada_chamada_serve_quando_a_do_relogio_aparece_junto():
    antes = [[T0 + 1000, "START RequestId: outra Version: $LATEST"], [T0 + 2000, "REPORT RequestId: outra\tDuration: 9.00 ms\t"]]
    chamada = [[ts + 5000, m.replace(DO_RELOGIO, CHAMADA)] for ts, m in eventos()]
    assert publica.acha_rodada(antes + chamada, T0, CHAMADA)["pedido"] == CHAMADA
    assert publica.acha_rodada(antes, T0, CHAMADA) is None and publica.acha_rodada(antes, T0)["pedido"] == "outra"


@pytest.mark.parametrize("opcoes, trecho", [
    ({"leitores": [rodada_do_leitor(903, pedido="anterior") + rodada_do_leitor(3, duracao_s=None)]},
     "carga-mapa-laco-pncp tem uma rodada em andamento"),
    ({"leitores": [rodada_do_leitor(880)]}, "carga-mapa-laco-pncp tem uma rodada em andamento ou perto demais"),
    ({"leitores": [[]]}, "não mostra nenhuma rodada recente"),
    ({"relogios": {}}, "o relógio dele não está ligado"),
    ({"leitores": [rodada_do_leitor(850)]}, "perto demais"),  # faltam 50 s para a do relógio
    ({"arquivos": ["carga_mapa/terraform/laco.tf"]}, "só a rodada do relógio prova os dois"),
    ({"relogios": {**RELOGIO_DO_LEITOR, **relogio_de(LENTO)}, "por_funcao": {LENTO: rodada_do_leitor(20, None, "lento")}},
     f"{LENTO} tem uma rodada em andamento"),
    # O leitor lento começa em 400 s, antes da rodada seguinte do relógio (600 s): a rodada a mais esconderia dele essa hora.
    ({"relogios": {**RELOGIO_DO_LEITOR, **relogio_de(LENTO)}, "por_funcao": {LENTO: rodada_do_leitor(3200, 60, "lento")}},
     f"{LENTO} tem uma rodada em andamento ou perto demais"),
])
def test_sem_espaco_livre_o_programa_nao_chama_e_espera_o_relogio(opcoes, trecho):
    mundo = ComLeitor(registro=[[], eventos(com_fim=False), eventos()], **opcoes)
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    assert mundo.chamou_o_leitor() == [] and trecho in mundo.texto and "espera a do relógio, porque" in mundo.texto


def test_leitor_lento_longe_nao_segura_a_chamada():
    mundo = ComLeitor(relogios={**RELOGIO_DO_LEITOR, **relogio_de(LENTO)}, por_funcao={LENTO: rodada_do_leitor(1500, 60, "lento")})
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    assert len(mundo.chamou_o_leitor()) == 1


def test_rodada_do_relogio_que_ja_comecou_e_a_conferida():
    mundo = ComLeitor(registro=[eventos(com_fim=False), eventos()])
    assert mundo.roda_o_programa() == publica.CERTO
    assert mundo.chamou_o_leitor() == [] and "ela já começou depois da publicação" in mundo.texto


def test_registro_dos_relogios_que_nao_se_le_espera_o_relogio():
    class SemRelogios(ComLeitor):
        def __call__(self, args):
            if [str(a) for a in args[:3]] == ["aws", "scheduler", "list-schedules"]:
                return Resposta("", 254, "AccessDenied")
            return super().__call__(args)

    mundo = SemRelogios(registro=[[], eventos()])
    assert mundo.roda_o_programa() == publica.CERTO, mundo.texto
    assert mundo.chamou_o_leitor() == [] and "não conseguiu ler a lista dos relógios" in mundo.texto


def test_pr_fora_do_caminho_do_leitor_e_relogio_pausado_nao_chamam():
    for opcoes in ({"arquivos": ["docs/x.md"]}, {"laco": "DISABLED"}):
        mundo = ComLeitor(**opcoes)
        assert mundo.roda_o_programa() == publica.CERTO
        assert mundo.chamou_o_leitor() == []


def test_ctrl_c_durante_a_chamada_diz_que_a_rodada_continua_na_nuvem():
    class Interrompe(ComLeitor):
        def __call__(self, args):
            if publica.FUNCAO_LEITOR in args and "invoke" in args:
                raise KeyboardInterrupt
            return super().__call__(args)

    mundo = Interrompe()
    assert mundo.roda_o_programa() == publica.INTERROMPIDO
    assert "a rodada do leitor do Portal que ele chamou continua na nuvem" in mundo.saida[-1]


def test_relogio_que_chama_outra_funcao_reprova_na_hora():
    outro = {publica.FUNCAO_LEITOR: relogio_de("carga-mapa-outra")["carga-mapa-outra"]}
    mundo = ComLeitor(relogios=outro)
    assert mundo.roda_o_programa() == publica.FALHOU
    assert mundo.chamou_o_leitor() == [] and "não chama a função do leitor (ele chama carga-mapa-outra)" in mundo.texto


def test_a_folga_do_leitor_lento_e_a_do_codigo_dele():
    from carga_mapa import leitor_lento
    assert publica.FOLGA_DO_LEITOR_LENTO_S == leitor_lento.FOLGA_S
