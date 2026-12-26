"""O leitor de pregão, concorrência e inexigibilidade (09/12/2026): a rodada das sete modalidades (cinco até 20/12/2026), sem rede.

O PNCP é uma fonte falsa que separa a lista do dia por modalidade, como o Portal devolve, e o banco é o BancoMemoria
do leitor, com uma anotação de cada linha que a rodada mandou gravar.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.parse
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import armazem as arm  # noqa: E402
from carga_mapa import evento, laco  # noqa: E402
from carga_mapa import publicacao as leitor  # noqa: E402
from tests.test_carga_mapa import PASTA, FonteFalsa, cliente_de  # noqa: E402
from tests.test_publicacao import AGORA, item  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
NOMES = {6: "Pregão - Eletrônico", 7: "Pregão - Presencial", 4: "Concorrência - Eletrônica",
         5: "Concorrência - Presencial", 9: "Inexigibilidade", 8: "Dispensa", 12: "Credenciamento", 3: "Concurso"}
HOJE = "2026-12-08"  # o dia de AGORA
FUNCAO = "leitor-pregao-concorrencia-inexigibilidade"


class FontePorModalidade(FonteFalsa):
    """A lista do dia separada por modalidade. A modalidade em `fora` responde 503, como o Portal fora do ar."""

    def __init__(self, itens: list[dict], fora: set[int] | None = None) -> None:
        super().__init__(itens)
        self.fora = set(fora or ())

    def __call__(self, url: str) -> tuple[int, bytes]:
        self.urls.append(url)
        consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        modalidade = int(consulta["codigoModalidadeContratacao"][0])
        if modalidade in self.fora:
            return 503, b""
        pagina, tamanho = int(consulta["pagina"][0]), int(consulta["tamanhoPagina"][0])
        dia = consulta["dataInicial"][0]
        do_dia = [i for i in self.itens
                  if i["modalidadeId"] == modalidade and i["dataPublicacaoPncp"][:10].replace("-", "") == dia]
        fatia = do_dia[(pagina - 1) * tamanho:pagina * tamanho]
        if not fatia:
            return 204, b""
        total = -(-len(do_dia) // tamanho)
        return 200, json.dumps({"data": fatia, "totalRegistros": len(do_dia), "totalPaginas": total}).encode()


class BancoQueAnota(leitor.BancoMemoria):
    """O banco em memória do leitor, guardando cada linha de publicação que a rodada mandou gravar."""

    def __init__(self) -> None:
        super().__init__()
        self.linhas: list[dict] = []

    def gravar_publicacoes(self, lista: list[dict]) -> int:
        self.linhas.extend(lista)
        return super().gravar_publicacoes(lista)


def aviso(n: int, modalidade: int, dia: str = HOJE, aberto: bool = True) -> dict:
    """Um aviso de compra da modalidade, com a proposta ainda aberta quando `aberto`."""
    return item(n, dia, modalidadeId=modalidade, modalidadeNome=NOMES[modalidade],
                dataEncerramentoProposta="2026-12-20T09:00:00" if aberto else None)


def marcar_completos(memoria: leitor.BancoMemoria, *menos: tuple[int, str]) -> None:
    """Põe no registro, como completos (zero de zero), os dias fechados que o teste não quer reler."""
    for modalidade in laco.MODALIDADES_OUTRAS:
        for data in laco.dias_fechados(AGORA):
            if (modalidade, data.isoformat()) not in menos:
                memoria.gravar_leituras([leitor.leitura(data.strftime("%Y%m%d"), modalidade, 0)])


def rodada(fonte, tmp_path, memoria, agora=AGORA, **config) -> tuple[dict, evento.PublicadorMemoria, list[dict]]:
    cfg = laco.Config(modalidades=laco.MODALIDADES_OUTRAS, grava_publicacao=True, **config)
    publicador = evento.PublicadorMemoria()
    log: list[str] = []
    resultado = laco.rodar_outras_modalidades(cfg, cliente_de(fonte), arm.ArmazemPasta(str(tmp_path)), publicador,
                                              agora, lambda: True, memoria, registrar=log.append)
    return resultado, publicador, [json.loads(linha) for linha in log]


def modalidades_pedidas(fonte: FonteFalsa) -> set[int]:
    return {int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["codigoModalidadeContratacao"][0])
            for url in fonte.urls}


def test_os_codigos_das_sete_modalidades_sao_os_conferidos_no_portal_e_a_dispensa_fica_fora():
    assert laco.MODALIDADES_OUTRAS == (6, 7, 4, 5, 9, 12, 3) and laco.MODALIDADE_DO_LACO == 8
    assert laco.MODALIDADE_DO_LACO not in laco.MODALIDADES_OUTRAS
    assert laco.Config().modalidades == (laco.MODALIDADE_DO_LACO,)  # o laço de 15 minutos continua só com a dispensa
    cfg = laco.config_do_ambiente({"CARGA_MODALIDADES": "6,7,4,5,9,12,3", "CARGA_PEDIDOS_RODADA": "45"})
    assert (cfg.modalidades, cfg.pedidos_rodada, cfg.avisa_compra_aberta) == ((6, 7, 4, 5, 9, 12, 3), 45, True)
    assert laco.config_do_ambiente({}).pedidos_rodada == 60


def test_a_rodada_le_as_sete_modalidades_grava_so_a_publicacao_e_nao_manda_evento(tmp_path):
    itens = [aviso(m * 10 + n, m) for m in laco.MODALIDADES_OUTRAS for n in range(2)] + [aviso(80, 8)]
    fonte, memoria = FontePorModalidade(itens), BancoQueAnota()
    marcar_completos(memoria)
    resultado, publicador, log = rodada(fonte, tmp_path, memoria)

    assert resultado["erros"] == [] and resultado["sem_vez"] == [] and resultado["publicacoes"] == 14
    assert sorted(resultado["ordem"]) == sorted(laco.MODALIDADES_OUTRAS)
    assert modalidades_pedidas(fonte) == set(laco.MODALIDADES_OUTRAS)  # a dispensa não é pedida ao Portal
    assert {linha["modalidade"] for linha in memoria.linhas} == set(laco.MODALIDADES_OUTRAS)
    assert {linha["etapa"] for linha in memoria.linhas} == {"compra"} and len(memoria.linhas) == 14
    assert {linha["modalidade_nome"] for linha in memoria.linhas} == {NOMES[m] for m in laco.MODALIDADES_OUTRAS}
    # a compra aberta entra na conta e não vira o evento compra.aberta
    assert publicador.entradas == []
    for resumo in resultado["modalidades"]:
        assert (resumo["novos"], resumo["abertas"], resumo["eventos"], resumo["publicacoes"]) == (
            2, 2, 0, 2)
        assert resumo["fim"] is True and resumo["releitura"]["erro"] is None
    for modalidade in laco.MODALIDADES_OUTRAS:
        # o cursor, o registro de leitura e o arquivo bruto são de cada modalidade
        assert arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_estado("publicacao", modalidade))["dia"] == "20261208"
        (do_dia,) = [linha for linha in memoria.ler_leituras("pncp", f"compra/{modalidade}", HOJE)
                     if linha["dia"] == HOJE]
        assert do_dia["total_fonte"] == 2 and laco.completo(do_dia)
        assert list(Path(tmp_path).rglob(f"dt={HOJE}/modalidade={modalidade}/*.json"))
    assert arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_estado("publicacao", 8)) is None
    assert not list(Path(tmp_path).rglob("modalidade=8/*.json"))
    # o log tem uma linha por modalidade na primeira volta, uma na conferência e a linha da rodada no fim
    assert all(linha["leitor"] == "pregao_concorrencia_inexigibilidade" for linha in log)
    assert log[-1]["rodada"]["publicacoes"] == 14 and log[-1]["rodada"]["pedidos"] == resultado["pedidos"]
    assert log[-1]["rodada"]["teto_de_pedidos"] == 60
    # em cada volta, o menor e o maior total que o Portal declarou para cada dia da modalidade
    assert len(log) == 15 and all(linha["declarados"] == {"20261208": [2, 2]} for linha in log[:-1])


def test_a_modalidade_que_abre_a_rodada_muda_a_cada_hora():
    primeiras = [laco.ordem_da_rodada(laco.MODALIDADES_OUTRAS, AGORA + timedelta(hours=h))[0] for h in range(len(laco.MODALIDADES_OUTRAS))]
    assert sorted(primeiras) == sorted(laco.MODALIDADES_OUTRAS)
    assert laco.ordem_da_rodada((), AGORA) == []
    for h in range(len(laco.MODALIDADES_OUTRAS)):
        ordem = laco.ordem_da_rodada(laco.MODALIDADES_OUTRAS, AGORA + timedelta(hours=h))
        assert sorted(ordem) == sorted(laco.MODALIDADES_OUTRAS)  # toda modalidade entra em toda rodada


def test_o_teto_de_pedidos_para_a_rodada_sem_erro_e_a_rodada_seguinte_continua_do_cursor(tmp_path):
    primeira = laco.ordem_da_rodada(laco.MODALIDADES_OUTRAS, AGORA)[0]
    itens = [aviso(n, primeira) for n in range(240)]  # 5 páginas de 50 na modalidade que abre a rodada
    fonte, memoria = FontePorModalidade(itens), BancoQueAnota()
    marcar_completos(memoria)
    resultado, _, _ = rodada(fonte, tmp_path, memoria, pedidos_rodada=5)
    assert resultado["erros"] == [] and resultado["pedidos"] == 5 and resultado["teto_de_pedidos"] == 5
    assert len(resultado["sem_vez"]) == len(laco.MODALIDADES_OUTRAS) - 1 and primeira not in resultado["sem_vez"]
    assert len(memoria.linhas) == 200  # as quatro primeiras páginas de hoje entraram antes de o teto chegar
    assert resultado["modalidades"][0]["fim"] is False and "releitura" not in resultado["modalidades"][0]

    # a rodada seguinte, com o teto normal, continua do cursor: nada do que já entrou é gravado de novo
    resultado, _, _ = rodada(fonte, tmp_path, memoria, pedidos_rodada=60)
    assert resultado["erros"] == [] and resultado["sem_vez"] == [] and resultado["pedidos"] <= 60
    assert len(memoria.linhas) == 240 and len({linha["chave_origem"] for linha in memoria.linhas}) == 240
    assert all(resumo["fim"] for resumo in resultado["modalidades"])


def test_o_portal_fora_numa_modalidade_vira_erro_e_as_outras_continuam(tmp_path):
    itens = [aviso(m, m) for m in laco.MODALIDADES_OUTRAS]
    fonte, memoria = FontePorModalidade(itens, fora={7}), BancoQueAnota()
    marcar_completos(memoria)
    resultado, _, log = rodada(fonte, tmp_path, memoria)
    assert len(resultado["erros"]) == 1 and resultado["erros"][0].startswith("modalidade 7: PNCP publicacao")
    assert {linha["modalidade"] for linha in memoria.linhas} == set(laco.MODALIDADES_OUTRAS) - {7}
    assert [linha["modalidade"] for linha in log if "erro" in linha] == [7]
    assert arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_estado("publicacao", 7)).keys() == {"recusados"}  # o cursor não andou


def test_a_conferencia_dos_30_dias_traz_o_dia_fechado_que_falta_na_primeira_carga(tmp_path):
    fechado = "2026-12-01"
    itens = [aviso(n, 6, fechado) for n in range(3)]
    fonte, memoria = FontePorModalidade(itens), BancoQueAnota()
    marcar_completos(memoria, (6, fechado))  # o registro não tem linha do pregão eletrônico nesse dia
    resultado, publicador, log = rodada(fonte, tmp_path, memoria)
    assert resultado["erros"] == [] and resultado["publicacoes"] == 3 and publicador.entradas == []
    (do_pregao,) = [resumo for resumo in resultado["modalidades"] if resumo["modalidade"] == 6]
    assert do_pregao["publicacoes"] == 0 and do_pregao["releitura"]["publicacoes"] == 3
    assert do_pregao["releitura"]["dias"] == [fechado] and do_pregao["releitura"]["abertas"] == 3
    (linha,) = [linha for linha in memoria.ler_leituras("pncp", "compra/6", fechado) if linha["dia"] == fechado]
    assert linha["total_fonte"] == 3 and laco.completo(linha)
    assert [linha["modalidade"] for linha in log if "releitura" in linha and "rota" not in linha].count(6) == 1


def test_a_dispensa_na_configuracao_deste_leitor_e_recusada(tmp_path):
    cfg = laco.Config(modalidades=(6, 8), grava_publicacao=True)
    with pytest.raises(RuntimeError, match="dispensa"):
        laco.rodar_outras_modalidades(cfg, cliente_de(FontePorModalidade([])), arm.ArmazemPasta(str(tmp_path)),
                                      evento.PublicadorMemoria(), AGORA, lambda: True, BancoQueAnota())


def test_o_credenciamento_e_o_concurso_so_gravam_a_publicacao_e_nenhum_dos_dois_vira_o_evento_compra_aberta(tmp_path):
    """Item 0.1.16 (Decisão 37): as duas modalidades novas entram na rodada de hora em hora, com cursor e registro de
    leitura próprios, e o laço de 15 minutos (o único que avisa) continua só com a dispensa."""
    assert {12, 3} <= set(laco.MODALIDADES_OUTRAS) and laco.Config().modalidades == (8,)
    assert 12 not in laco.config_do_ambiente({}).modalidades and 3 not in laco.config_do_ambiente({}).modalidades
    itens = [aviso(120 + n, 12) for n in range(3)] + [aviso(30, 3)]
    fonte, memoria = FontePorModalidade(itens), BancoQueAnota()
    marcar_completos(memoria)
    resultado, publicador, _ = rodada(fonte, tmp_path, memoria)
    assert resultado["erros"] == [] and publicador.entradas == []
    assert sorted((linha["modalidade"], linha["modalidade_nome"]) for linha in memoria.linhas) == [
        (3, "Concurso"), (12, "Credenciamento"), (12, "Credenciamento"), (12, "Credenciamento")]
    por_modalidade = {r["modalidade"]: r for r in resultado["modalidades"]}
    assert (por_modalidade[12]["novos"], por_modalidade[12]["eventos"]) == (3, 0)
    assert (por_modalidade[3]["novos"], por_modalidade[3]["eventos"]) == (1, 0)
    for modalidade in (12, 3):
        assert arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_estado("publicacao", modalidade))["dia"] == "20261208"


def test_o_terraform_cria_o_leitor_com_relogio_de_hora_em_hora_teto_alarme_e_chave_para_desligar():
    terraform = PASTA / "terraform"
    tf = (terraform / "outras_modalidades.tf").read_text(encoding="utf-8")
    assert f'nome_outras_modalidades = "${{var.prefixo}}-{FUNCAO}"' in tf
    funcao = re.search(r'resource "aws_lambda_function" "outras_modalidades" \{(.+?)\n\}', tf, re.DOTALL).group(1)
    assert 'command = ["carga_mapa.laco.handler_outras_modalidades"]' in funcao
    assert re.search(r"timeout\s*=\s*900\b", funcao) and re.search(r"image_uri\s*=\s*var\.imagem_laco_uri", funcao)
    assert re.search(r"CARGA_MODALIDADES\s*=\s*var\.modalidades_pregao_concorrencia_inexigibilidade", funcao)
    assert re.search(r"CARGA_PEDIDOS_RODADA\s*=\s*tostring\(var\.pedidos_pregao_concorrencia_inexigibilidade\)", funcao)
    assert re.search(r"CARGA_FUNCAO_BANCO\s*=\s*var\.funcao_banco", funcao)
    assert re.search(r'CARGA_GRAVA_MARCA\s*=\s*var\.grava_marca \? "1" : "0"', funcao)  # a busca dos produtos
    assert "CARGA_GRAVA_CONTRATOS" not in funcao  # este leitor não lê a lista de contratos
    relogio = re.search(r'resource "aws_scheduler_schedule" "outras_modalidades" \{(.+?)\n\}', tf, re.DOTALL).group(1)
    assert re.search(r"schedule_expression\s*=\s*var\.horario_pregao_concorrencia_inexigibilidade", relogio)
    assert re.search(r'state\s*=\s*local\.outras_modalidades_ligado \? "ENABLED" : "DISABLED"', relogio)
    assert "maximum_retry_attempts = 0" in relogio
    assert re.search(r"outras_modalidades_ligado\s*=\s*var\.leitor_pregao_concorrencia_inexigibilidade_ligado && "
                     r"var\.grava_publicacao", tf)
    alarme = re.search(r'resource "aws_cloudwatch_metric_alarm" "outras_modalidades_com_erro" \{(.+?)\n\}', tf,
                       re.DOTALL).group(1)
    assert "aws_lambda_function.outras_modalidades[0].function_name" in alarme and '"Errors"' in alarme
    assert re.search(r"evaluation_periods\s*=\s*3\b", alarme) and re.search(r"datapoints_to_alarm\s*=\s*2\b", alarme)
    variaveis = (terraform / "variables.tf").read_text(encoding="utf-8")
    assert re.search(r'variable "leitor_pregao_concorrencia_inexigibilidade_ligado" \{[^}]*default\s*=\s*true',
                     variaveis, re.DOTALL)
    assert re.search(r'variable "modalidades_pregao_concorrencia_inexigibilidade" \{[^}]*default\s*=\s*"6,7,4,5,9,12,3"',
                     variaveis, re.DOTALL)
    assert re.search(r'variable "pedidos_pregao_concorrencia_inexigibilidade" \{[^}]*default\s*=\s*60\b', variaveis,
                     re.DOTALL)
    assert re.search(r'variable "horario_pregao_concorrencia_inexigibilidade" \{[^}]*default\s*=\s*"rate\(1 hour\)"',
                     variaveis, re.DOTALL)
    laco_tf = (terraform / "laco.tf").read_text(encoding="utf-8")
    assert "aws_cloudwatch_log_group.outras_modalidades.arn" in laco_tf  # o papel escreve no log da função nova
    assert laco_tf.count("aws_lambda_function.outras_modalidades[0]") == 2  # a rodada sem repetição e o relógio
    assert laco_tf.count("CARGA_MODALIDADES ") == 2  # o laço e a reserva continuam com a variável deles, a da dispensa
    workflow = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    assert FUNCAO in workflow  # a publicação mostra a função nova no que ficou no ar


# ---------- a queda do Portal no meio do dia (12/12/2026): o lote parcial do leitor de hora em hora ----------


class FontePorModalidadeQueCai(FontePorModalidade):
    """O Portal que responde 503 numa página de uma modalidade (pares (modalidade, página)), até o teste tirar a marca."""

    def __init__(self, itens: list[dict], cai: set[tuple[int, int]]) -> None:
        super().__init__(itens)
        self.cai = set(cai)

    def __call__(self, url: str) -> tuple[int, bytes]:
        consulta = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        par = (int(consulta["codigoModalidadeContratacao"][0]), int(consulta["pagina"][0]))
        if par in self.cai:
            self.urls.append(url)
            return 503, b""
        return super().__call__(url)


def paginas_pedidas(fonte: FonteFalsa, modalidade: int, dia: str, desde: int = 0) -> list[int]:
    """As páginas pedidas ao Portal de uma modalidade num dia (AAAAMMDD), a partir do pedido de número `desde`."""
    consultas = [urllib.parse.parse_qs(urllib.parse.urlsplit(url).query) for url in fonte.urls[desde:]]
    return [int(c["pagina"][0]) for c in consultas
            if int(c["codigoModalidadeContratacao"][0]) == modalidade and c["dataInicial"][0] == dia]


def test_o_dia_aberto_recusado_de_novo_continua_no_erro_da_rodada_do_leitor_de_hora_em_hora(tmp_path):
    fonte, memoria = FontePorModalidade([], fora={7}), BancoQueAnota()
    marcar_completos(memoria)
    dia = f"dia {AGORA:%Y%m%d} "
    fonte_de_um_dia = lambda url: fonte(url) if f"dataInicial={AGORA:%Y%m%d}&" in url or "codigoModalidadeContratacao=7&" not in url else (204, b"")  # noqa: E731
    for _ in range(3):
        resultado, _, _ = rodada(fonte_de_um_dia, tmp_path, memoria)
        assert len(resultado["erros"]) == 1 and resultado["erros"][0].startswith("modalidade 7: ") and dia in resultado["erros"][0]
    da_7 = next(r for r in resultado["modalidades"] if r["modalidade"] == 7)
    assert len(da_7["dias"]) == 2 and da_7["fim"]                       # ontem e anteontem foram lidos, e a conferência dos dias fechados não espera


def cursor_de(tmp_path, modalidade: int) -> dict:
    return arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_estado("publicacao", modalidade))


def test_o_portal_que_cai_no_meio_do_dia_deixa_as_paginas_lidas_gravadas_e_a_rodada_seguinte_continua_dali(tmp_path):
    primeira = laco.ordem_da_rodada(laco.MODALIDADES_OUTRAS, AGORA)[0]
    itens = [aviso(n, primeira) for n in range(240)]  # 5 páginas de 50 em hoje, e a página 3 responde 503
    fonte, memoria = FontePorModalidadeQueCai(itens, cai={(primeira, 3)}), BancoQueAnota()
    marcar_completos(memoria)
    resultado, _, log = rodada(fonte, tmp_path, memoria)
    (resumo,) = [r for r in resultado["modalidades"] if r["modalidade"] == primeira]
    # as páginas 1 e 2 foram para o banco e para o cursor, em vez de se perderem com a queda na página 3
    assert (resumo["novos"], resumo["publicacoes"], resumo["fim"]) == (100, 100, False)
    assert "pagina 3" in resumo["erro"] and "releitura" not in resumo
    assert cursor_de(tmp_path, primeira)["pagina"] == 2
    assert len([linha for linha in memoria.linhas if linha["modalidade"] == primeira]) == 100
    # a rodada que andou não termina como erro, e as outras modalidades foram lidas até o fim
    assert resultado["erros"] == [] and resultado["publicacoes"] == 100
    assert all(r["fim"] for r in resultado["modalidades"] if r["modalidade"] != primeira)
    assert [linha["modalidade"] for linha in log if linha.get("erro")] == [primeira]

    # o Portal volta: a rodada seguinte continua da página 2, sem voltar à primeira, e nada falta nem se repete
    fonte.cai.clear()
    pedidas_antes = len(fonte.urls)
    resultado, _, _ = rodada(fonte, tmp_path, memoria)
    assert resultado["erros"] == [] and all(r["fim"] for r in resultado["modalidades"])
    pedidas = paginas_pedidas(fonte, primeira, HOJE.replace("-", ""), pedidas_antes)
    assert pedidas == [2, 5, 4, 3, 2]
    assert cursor_de(tmp_path, primeira)["pagina"] == 5
    assert len(memoria.linhas) == 240 and len({linha["chave_origem"] for linha in memoria.linhas}) == 240


def test_o_portal_fora_desde_a_primeira_pagina_continua_erro_da_rodada_e_nao_grava_cursor(tmp_path):
    primeira = laco.ordem_da_rodada(laco.MODALIDADES_OUTRAS, AGORA)[0]
    itens = [aviso(n, primeira) for n in range(60)]
    fonte, memoria = FontePorModalidadeQueCai(itens, cai={(primeira, 1)}), BancoQueAnota()
    marcar_completos(memoria)
    resultado, _, _ = rodada(fonte, tmp_path, memoria)
    # sem nenhuma página lida não há o que gravar: o erro sobe como antes, e as outras modalidades continuam
    assert len(resultado["erros"]) == 1 and resultado["erros"][0].startswith(f"modalidade {primeira}: PNCP publicacao")
    assert cursor_de(tmp_path, primeira).keys() == {"recusados"} and memoria.linhas == []
    assert sorted(r["modalidade"] for r in resultado["modalidades"]) == sorted(set(laco.MODALIDADES_OUTRAS) - {primeira})


def test_a_conferencia_dos_30_dias_guarda_o_lote_parcial_quando_o_portal_cai_e_continua_da_pagina_gravada(tmp_path):
    fechado = "2026-12-01"
    itens = [aviso(n, 6, fechado) for n in range(600)]  # 12 páginas de 50 num dia fechado, e a página 4 responde 503
    fonte, memoria = FontePorModalidadeQueCai(itens, cai={(6, 4)}), BancoQueAnota()
    marcar_completos(memoria, (6, fechado))
    resultado, _, _ = rodada(fonte, tmp_path, memoria)
    (do_pregao,) = [r for r in resultado["modalidades"] if r["modalidade"] == 6]
    releitura = do_pregao["releitura"]
    # as páginas 1 a 3 do lote de 10 foram gravadas e viraram cursor, e a página 4 ganhou as 2 tentativas a mais
    assert (releitura["publicacoes"], releitura["novas_tentativas"], releitura["dias"]) == (150, 2, [fechado])
    assert "pagina 4" in releitura["erro"] and resultado["erros"] == []
    guardado = arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_releitura("publicacao", 6))
    assert guardado["cursores"][fechado]["pagina"] == 3
    (linha,) = [linha for linha in memoria.ler_leituras("pncp", "compra/6", fechado) if linha["dia"] == fechado]
    assert (linha["total_fonte"], laco.completo(linha)) == (600, False)

    # o Portal volta: a conferência seguinte continua da página 3, sem voltar à primeira, e o dia fecha inteiro
    fonte.cai.clear()
    pedidas_antes = len(fonte.urls)
    resultado, _, _ = rodada(fonte, tmp_path, memoria)
    (do_pregao,) = [r for r in resultado["modalidades"] if r["modalidade"] == 6]
    assert do_pregao["releitura"]["erro"] is None and do_pregao["releitura"]["dias"] == [fechado]
    assert sorted(set(paginas_pedidas(fonte, 6, fechado.replace("-", ""), pedidas_antes))) == list(range(3, 14))  # a 12, a última, vem cheia, e a 13 diz que a lista acabou
    guardado = arm.ler_json(arm.ArmazemPasta(str(tmp_path)), arm.chave_releitura("publicacao", 6))
    assert fechado not in guardado["cursores"] and fechado in guardado["relidos"]
    (linha,) = [linha for linha in memoria.ler_leituras("pncp", "compra/6", fechado) if linha["dia"] == fechado]
    assert laco.completo(linha)
    assert len(memoria.linhas) == 600 and len({linha["chave_origem"] for linha in memoria.linhas}) == 600
