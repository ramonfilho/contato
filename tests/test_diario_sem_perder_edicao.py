"""Nenhuma edição do diário do Tribunal de Contas se perde quando ele recusa uma busca ou o site inteiro (26/12/2026, conferência do pacote 428).

O defeito que ele barra: a leitura da noite faz quatro buscas, e uma edição pode aparecer numa só. A busca recusada em duas noites descansa 7 dias, e as outras
seguem e gravam decisões novas. O começo do período pedido vem da decisão mais nova guardada, então ele andava, e quando a busca voltava os dias em que ela
faltou já tinham saído do período.
Entrada: um diário de mentira com uma edição por dia útil, cada uma achada por uma busca só, e as noites em que ele recusa. O que acontece: a função de
verdade (contato/atualizacao_da_noite.py, atualiza_decisoes) roda noite por noite, com o dia de hoje andando. Saída: as edições que nenhuma noite leu, que têm de ser
nenhuma. O caso com nome é o da conferência: a edição de 10/02 que só a busca recusada em 11 e 12/02 acha."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from contato import atualizacao_da_noite as an
from contato import db
from contato import decisoes_atualizacao as da
from tests.test_recusas_no_banco import BancoDasMarcas

COMECO = dt.date(2027, 2, 1)
BUSCAS = (*da.TERMOS_DE_CONTAGEM, *da.TERMOS_DO_RESTO_DE_MINAS)


class Diario:
    """edicoes diz de cada edição a data e a única busca que a acha. recusa(busca, dia) diz se o diário recusa aquela busca naquela noite."""

    def __init__(self, edicoes: dict[int, tuple[dt.date, str]], recusa) -> None:
        self.edicoes, self.recusa, self.hoje, self.periodos = edicoes, recusa, COMECO, []

    def busca(self, termo, inicio, fim):
        if self.recusa(termo, self.hoje):
            raise da.doc.Bloqueio("HTTP 403 em https://doc.tce.mg.gov.br/")
        de, ate = (dt.datetime.strptime(dia, "%d/%m/%Y").date() for dia in (inicio, fim))
        self.periodos.append((self.hoje, termo, de))
        yield 1, 1, 1, [{"secao": "Coordenadoria de Registro", "edicao": n, "data": f"{dia:%d/%m/%Y}"}
                        for n, (dia, quem) in self.edicoes.items() if quem == termo and de <= dia <= ate and dia < self.hoje]


@pytest.fixture
def noites(tmp_path, monkeypatch):
    """Roda uma noite por dia, do COMECO em diante, e devolve as edições lidas e o arquivo de estado no fim."""
    def roda(diario: Diario, quantas: int) -> tuple[set[int], dict]:
        guardadas = [{"tribunal": "TCE-MG", "numero": "1", "chave": "velha", "data": "2027-01-23", "decisao": "", "resultado": ""}]
        marcas, lidas = BancoDasMarcas(), set()

        def textos(cliente, edicoes, trabalho, limite_s=0, recusas=None):
            for velho in (trabalho / "txt").glob("*.txt"):      # cada noite é um contêiner novo, com a pasta vazia
                velho.unlink()
            (trabalho / "txt").mkdir(parents=True, exist_ok=True)
            for n in edicoes:
                (trabalho / "txt" / f"{n}.txt").write_text("x")
            return {"baixadas": len(edicoes), "bloqueio": None, "falhas": []}

        def linhas(pasta, datas, leituras):
            achadas = sorted(int(p.stem) for p in pasta.glob("*.txt"))
            lidas.update(achadas)
            return [{"tribunal": "TCE-MG", "numero": str(n), "chave": f"edição {n}", "data": diario.edicoes[n][0].isoformat(), "decisao": "", "resultado": "",
                     "grupo": "x", "de_contagem": False} for n in achadas], {}

        monkeypatch.setattr(da, "textos_das_edicoes", textos)
        monkeypatch.setattr(da, "linhas_da_pasta", linhas)
        monkeypatch.setattr(da, "processos_com_ementa_da_pasta", lambda *a: set())
        monkeypatch.setattr(da, "para_gravar", lambda novas: novas)
        monkeypatch.setattr(da, "baixa_csv_se_mudou", lambda estado, abre=None: (None, estado))
        monkeypatch.setattr(an, "classifica_e_grava", lambda pedir, novas, *a, **k: guardadas.extend(novas) or ({}, {"novas": len(novas)}, []))
        pedir = lambda op, argumentos: {"decisoes": list(guardadas)} if op == "decisoes.chaves" else marcas(op, argumentos)  # noqa: E731
        for n in range(quantas):
            diario.hoje = COMECO + dt.timedelta(days=n)
            # cada noite começa uns segundos antes da véspera, e o descanso de 7 dias acaba na oitava noite
            hora = dt.datetime.combine(diario.hoje, dt.time(0, 31), db.FUSO) - dt.timedelta(seconds=n)
            monkeypatch.setattr(db, "agora_iso", lambda hora=hora: hora.isoformat(timespec="seconds"))
            an.atualiza_decisoes(pedir, tmp_path, diario.hoje, cliente=diario, modo="regra", chave_do_modelo=lambda: "")
        return lidas, json.loads((tmp_path / an.ARQUIVO_DO_LIDO_ATE).read_text(encoding="utf-8"))
    return roda


def test_a_edicao_que_so_a_busca_recusada_acha_e_lida_quando_ela_volta(noites):
    """O caso 1.3 da conferência: a busca recusada em 11 e 12/02 voltava em 20/02 pedindo de 11/02 em diante, por causa de uma decisão de 18/02."""
    primeira, segunda = BUSCAS[:2]
    edicoes = {28010: (dt.date(2027, 2, 10), primeira), 28018: (dt.date(2027, 2, 18), segunda)}
    diario = Diario(edicoes, lambda busca, dia: busca == primeira and dia in (dt.date(2027, 2, 11), dt.date(2027, 2, 12)))
    lidas, estado = noites(diario, 25)
    assert lidas == {28010, 28018}
    da_primeira = [(hoje.day, de) for hoje, busca, de in diario.periodos if busca == primeira]
    assert [dia for dia, _ in da_primeira if 10 <= dia <= 21] == [10, 20, 21]                # ela faltou de 11 a 19
    volta = dict(da_primeira)[20]
    assert volta == next(de for hoje, busca, de in diario.periodos if busca == segunda and hoje.day == 12) == dt.date(2027, 2, 3)      # e volta pedindo desde a falta
    assert estado == {"tce_mg": "2027-02-25"}                                                 # com ela de volta, o período anda e nada fica guardado


UMA, TODAS = BUSCAS[:1], BUSCAS


@pytest.mark.parametrize("quais, quantas_noites", [(UMA, 2), (UMA, 9), (UMA, 16), (TODAS, 1), (TODAS, 5), (TODAS, 8), (TODAS, 12)],
                         ids=lambda valor: valor if isinstance(valor, int) else "uma_busca" if len(valor) == 1 else "o_site_inteiro")
def test_nenhuma_edicao_se_perde_com_o_diario_recusando_varias_noites(noites, quais, quantas_noites):
    dias = [COMECO + dt.timedelta(days=n) for n in range(-5, 45)]
    edicoes = {28000 + n: (dia, BUSCAS[n % 4]) for n, dia in enumerate(d for d in dias if d.weekday() < 5)}
    de, ate = COMECO + dt.timedelta(days=10), COMECO + dt.timedelta(days=10 + quantas_noites)
    lidas, estado = noites(Diario(edicoes, lambda busca, dia: busca in quais and de <= dia < ate), 60)
    assert set(edicoes) - lidas == set()
    assert estado == {"tce_mg": (COMECO + dt.timedelta(days=59)).isoformat()}
