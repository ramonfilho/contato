"""O leitor único da noite, às 00:30 (item 0.1.15, 20/12/2026): contato/leitor_da_noite.py e o Terraform dele.

Quatro garantias: a leitura de texto vem antes da leitura de imagem, a falha numa compra não para a fila, o tempo-limite cobre as duas
etapas e nenhuma compra é lida duas vezes na mesma noite. O banco, o portal e o OCR são de mentira, e nenhum teste abre a internet nem a AWS."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from contato import documentos_da_compra_leitor as leitor
from contato import leitor_da_noite as noite
from contato import leitura_de_imagem as li
from tests.test_recusas_no_banco import BancoDasMarcas

RAIZ = Path(__file__).resolve().parent.parent
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
LEITURA_TF = (TERRAFORM / "compras_leitura_de_imagem.tf").read_text(encoding="utf-8")
LEITOR_TF = (TERRAFORM / "compras_leitor.tf").read_text(encoding="utf-8")
CLIENTE = {"cnpjs": ["18715508000131"], "espera_da_lista_com_erro_dias": 7}


def chaves(n: int) -> list[str]:
    return [f"18715508000131-1-{i}/2026" for i in range(1, n + 1)]


class Mundo:
    """O banco e o relógio de mentira: o banco devolve sempre as mesmas compras como pendentes (como faz com a que falhou sem resposta)."""

    def __init__(self, compras: list[str]) -> None:
        self.compras = compras
        self.agora = 0.0
        self.pedidos: list[str] = []
        self.trava_livre = True
        self.da_carga = 0
        self.argumentos: list[dict] = []
        self.marcas = BancoDasMarcas()
        self.por_refazer: list[dict] = [{"documentos": 0, "mudaram": 0, "faltam": 0}]   # uma resposta por pedido de refazer as partes, e a última se repete

    def relogio(self) -> float:
        return self.agora

    def pedir(self, op: str, argumentos: dict):
        self.pedidos.append(op)
        if op == "trava_do_leitor.pegar":
            pegou, self.trava_livre = self.trava_livre, False
            return {"pegou": pegou, "dono": "outro"}
        if op == "trava_do_leitor.soltar":
            self.trava_livre = True
            return {}
        if op == leitor.OP_PENDENTES:
            self.argumentos.append(argumentos)
            return {"total_pendentes": len(self.compras), "da_carga": self.da_carga, "compras": [{"chave_compra": c, "arquivos_lidos": []} for c in self.compras]}
        if op.startswith("recusas_do_portal."):
            return self.marcas(op, argumentos)
        if op == leitor.OP_MEDIR_TEXTOS:
            return {"medidos": 0, "ruins": 0, "faltam": 0}
        if op == leitor.OP_REFAZER_PARTES:
            resposta = self.por_refazer.pop(0) if len(self.por_refazer) > 1 else self.por_refazer[0]
            if isinstance(resposta, Exception):
                raise resposta
            self.agora += resposta.get("segundos", 0)
            return resposta
        raise AssertionError(f"pedido inesperado: {op}")


@pytest.fixture
def mundo():
    return Mundo(chaves(4))


def liga(monkeypatch, mundo: Mundo, *, segundos_por_compra: float = 1.0, falha_em: set[str] | None = None,
         recusa_em: str | None = None, na_lista: bool = False) -> dict:
    visto: dict = {"ordem": [], "lidas": [], "imagem": []}

    if na_lista:      # outra noite já teve a recusa desta compra
        noite.recusas_no_banco.NoBanco(mundo.pedir, noite.recusas_no_banco.DOCUMENTOS).recusou(recusa_em, "HTTP 500")
        mundo.marcas.passam_os_dias()

    def ler_compra(chave, compra, pedir, buscar, ritmo, prazo, r, recusas):
        visto["ordem"].append("texto")
        visto["lidas"].append(chave)
        mundo.agora += segundos_por_compra
        if chave == recusa_em:
            if not recusas.recusou(chave, "HTTP 500"):
                raise leitor.FonteRecusou("HTTP 500")
            return False
        recusas.entregou(chave)
        if chave in (falha_em or set()):
            raise RuntimeError("o banco recusou a compra")
        r["compras_gravadas"] += 1
        return True

    def imagem(pedir, **kwargs):
        visto["ordem"].append("imagem")
        visto["imagem"].append(kwargs)
        return {"parou_por": "fila_vazia", "documentos": 0}

    monkeypatch.setattr(leitor, "_ler_compra", ler_compra)
    monkeypatch.setattr(li, "rodar", imagem)
    return visto


def roda(mundo: Mundo, **kwargs) -> dict:
    return noite.rodar(mundo.pedir, CLIENTE, relogio=mundo.relogio, dormir=lambda s: None, dono="teste", **kwargs)


def test_a_leitura_de_texto_vem_antes_da_leitura_de_imagem(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo)
    r = roda(mundo)
    assert visto["ordem"] == ["texto"] * 4 + ["imagem"]
    assert r["arquivos"]["compras_lidas"] == 4 and r["imagem"]["parou_por"] == "fila_vazia"
    # a trava do leitor fecha antes da imagem, que usa a dela
    assert mundo.pedidos.index("trava_do_leitor.soltar") < len(mundo.pedidos) and mundo.trava_livre


def test_uma_falha_numa_compra_nao_para_a_fila(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo, falha_em={chaves(4)[1]})
    r = roda(mundo)
    assert visto["lidas"] == chaves(4)
    assert r["arquivos"]["falhas"] == 1 and r["arquivos"]["compras_lidas"] == 3
    assert r["arquivos"]["compras_com_falha"][0]["chave_compra"] == chaves(4)[1]
    assert visto["ordem"][-1] == "imagem" and r["recusa"] is False


def test_o_banco_fora_do_ar_para_depois_de_cinco_falhas_seguidas_e_a_imagem_ainda_roda(monkeypatch):
    mundo = Mundo(chaves(9))
    visto = liga(monkeypatch, mundo, falha_em=set(chaves(9)))
    r = roda(mundo)
    assert len(visto["lidas"]) == noite.FALHAS_SEGUIDAS_PARA_PARAR and r["arquivos"]["parou_por"] == "falhas_seguidas"
    assert visto["ordem"][-1] == "imagem"


def test_a_recusa_do_portal_para_a_leitura_de_imagem(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo, recusa_em=chaves(4)[1])
    r = roda(mundo)
    assert visto["lidas"] == chaves(4)[:2] and r["recusa"] is True and visto["imagem"] == []
    assert r["arquivos"]["parou_por"] == "recusa" and r["imagem"]["motivo"] == "recusa"
    assert mundo.trava_livre


def test_a_compra_que_foi_para_a_lista_dos_recusados_nao_tira_a_leitura_de_imagem_da_noite(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo, recusa_em=chaves(4)[1], na_lista=True)
    r = roda(mundo)
    assert visto["lidas"] == chaves(4) and r["recusa"] is False and len(visto["imagem"]) == 1
    assert (r["arquivos"]["parou_por"], r["arquivos"]["compras_lidas"], list(r["arquivos"]["entraram_na_lista"])) == ("fila_vazia", 3, [chaves(4)[1]])


def test_a_compra_recusada_no_fim_da_etapa_conta_como_a_anterior_do_primeiro_arquivo_escaneado(monkeypatch, mundo):
    """O portal é o mesmo: duas recusas seguidas param a noite, também quando elas caem uma em cada etapa."""
    for qual, seguida in ((3, True), (1, False)):
        mundo.marcas = BancoDasMarcas()
        visto = liga(monkeypatch, mundo, recusa_em=chaves(4)[qual], na_lista=True)
        roda(mundo)
        assert [i["recusou_o_anterior"] for i in visto["imagem"]] == [seguida]


@pytest.mark.parametrize("arquivos, imagem, saida", [
    ({"entraram_na_lista": {"a": "marca"}}, {}, 3), ({"entraram_na_lista": {}}, {"entraram_na_lista": {"a#1": "marca"}}, 3),
    ({"entraram_na_lista": {}}, {"entraram_na_lista": {}}, 0), (None, None, 0)])
def test_a_compra_ou_o_arquivo_que_foi_para_a_lista_dos_recusados_sai_com_o_aviso(monkeypatch, arquivos, imagem, saida):
    monkeypatch.setattr(noite, "rodar", lambda pedir, cliente, **k: {"recusa": False, "arquivos": arquivos, "imagem": imagem})
    assert noite.main([], {noite.CHAVE_LIGADO: "1"}) == saida


def test_o_email_do_alarme_diz_em_que_campo_esta_cada_aviso():
    """O alarme mandava procurar só no aviso das fontes, e o item recusado está em outro campo (conferência de 24/12/2026)."""
    texto = (Path(__file__).resolve().parents[1] / "carga_mapa" / "terraform" / "alerta.tf").read_text(encoding="utf-8")
    linha = next(l for l in texto.splitlines() if "A linha de JSON leitor_da_noite" in l).lower()
    for etapa, campo in (("fontes", "aviso"), ("arquivos e em imagem", "entraram_na_lista")):
        assert f"em {etapa}, no campo {campo}" in linha
    assert "recusas_do_portal.lista" in linha and "entraram_na_lista" in noite._resultado_dos_arquivos()


def test_nenhuma_compra_e_lida_duas_vezes_na_mesma_noite(monkeypatch, mundo):
    # o banco devolve as mesmas 4 compras a cada pedido (a que falhou sem resposta volta sem espera), e a rodada tem de acabar
    visto = liga(monkeypatch, mundo)
    r = roda(mundo)
    assert sorted(visto["lidas"]) == sorted(set(visto["lidas"])) == sorted(chaves(4))
    assert r["arquivos"]["parou_por"] == "fila_vazia" and r["compras_vistas"] == 4
    assert mundo.pedidos.count(leitor.OP_PENDENTES) == 3   # o primeiro conta a carga, o segundo lote lê, o terceiro só traz repetida


def test_o_lote_pedido_cresce_com_as_compras_ja_vistas(monkeypatch, mundo):
    liga(monkeypatch, mundo)
    pedidos: list[int] = []
    original = mundo.pedir
    mundo.pedir = lambda op, a: (pedidos.append(a["limite"]) if op == leitor.OP_PENDENTES else None, original(op, a))[1]
    roda(mundo)
    assert pedidos == [1, noite.LOTE_DE_COMPRAS, noite.LOTE_DE_COMPRAS + 4]   # o 1 é a contagem da carga


def test_a_etapa_da_fila_saiu_da_noite(monkeypatch, mundo):
    """A fila dos pedidos sem nada parecido (item 0.1.13) saiu em 22/12/2026 ("Fila de pedidos: eu nunca aceitei essa arquitetura.")."""
    visto = liga(monkeypatch, mundo)
    r = roda(mundo)
    assert "fila" not in r and visto["ordem"][-1] == "imagem"
    for nome in ("TEMPO_DA_FILA_S", "FALTA_DA_FILA", "fila_nao_ligada", "AtenderFila"):
        assert not hasattr(noite, nome), nome
    with pytest.raises(TypeError):
        roda(mundo, atender_fila=lambda pedir, prazo, vistas: {})


def test_o_tempo_limite_cobre_as_duas_etapas(monkeypatch):
    mundo = Mundo(chaves(50))
    visto = liga(monkeypatch, mundo, segundos_por_compra=100.0)
    # total de 2.000 s: a leitura de arquivos para 600 s antes do fim (a reserva da imagem), e a imagem recebe só o que sobra
    r = roda(mundo, tempo_s=2000.0, tempo_dos_arquivos_s=5000.0)
    assert r["arquivos"]["parou_por"] == "tempo" and mundo.agora <= 2000.0 - noite.RESERVA_DA_IMAGEM_S + 100
    assert visto["imagem"] and visto["imagem"][0]["tempo_s"] <= 2000.0 - mundo.agora + 1e-9
    assert visto["imagem"][0]["tempo_s"] >= noite.RESERVA_DA_IMAGEM_S - 100
    assert r["segundos"] <= 2000.0


def test_o_teto_da_etapa_dos_arquivos_vale_mesmo_com_tempo_de_sobra(monkeypatch):
    mundo = Mundo(chaves(50))
    visto = liga(monkeypatch, mundo, segundos_por_compra=100.0)
    r = roda(mundo, tempo_s=10000.0, tempo_dos_arquivos_s=1000.0)
    assert r["arquivos"]["parou_por"] == "tempo" and mundo.agora <= 1000.0 + 100
    assert visto["imagem"][0]["tempo_s"] == li.TEMPO_MAXIMO_S   # a imagem tem o teto dela quando sobra tempo


def test_sem_tempo_para_a_imagem_ela_diz_que_o_tempo_acabou(monkeypatch):
    mundo = Mundo(chaves(5))
    visto = liga(monkeypatch, mundo, segundos_por_compra=500.0)
    r = roda(mundo, tempo_s=1000.0, com_imagem=False)
    assert visto["imagem"] == [] and r["imagem"]["motivo"] == "desligada"
    mundo2 = Mundo(chaves(1))
    visto2 = liga(monkeypatch, mundo2, segundos_por_compra=950.0)
    r2 = roda(mundo2, tempo_s=1000.0)
    assert visto2["imagem"] == [] and r2["imagem"]["parou_por"] == "tempo"


def test_outra_rodada_com_a_trava_deixa_a_etapa_dos_arquivos_de_fora_e_a_imagem_roda(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo)
    mundo.trava_livre = False
    r = roda(mundo)
    assert visto["lidas"] == [] and r["arquivos"]["parou_por"] == "trava" and visto["ordem"] == ["imagem"]


def test_a_chave_desligada_nao_le_configuracao_nem_baixa_nada(capsys):
    assert noite.main([], {}) == 0 and noite.main([], {noite.CHAVE_LIGADO: "0"}) == 0
    assert "desligado" in json.loads(capsys.readouterr().out.splitlines()[0])["leitor_da_noite"]


# ---------- o Terraform ----------

def test_o_relogio_das_00_30_sobe_o_leitor_unico_e_o_das_05_30_dos_documentos_saiu():
    assert 'default     = "cron(30 0 * * ? *)"' in LEITURA_TF.split('variable "horario_leitura_de_imagem"')[1].split("\n}\n")[0]
    assert '"python", "-m", "contato.leitor_da_noite"' in LEITURA_TF and "contato.leitura_de_imagem" not in LEITURA_TF.split("container_definitions")[1]
    assert 'resource "aws_scheduler_schedule" "compras_leitor_documentos"' not in LEITOR_TF and "horario_leitor_documentos" not in LEITOR_TF
    assert 'jsonencode({ op = "compras.documentos" })' not in LEITOR_TF


def _minuto(tf: str, variavel: str) -> int | None:
    """O minuto do dia (0 a 1439) do cron `cron(M H * * ? *)` de uma variável de horário, ou None quando a variável não existe mais."""
    if f'variable "{variavel}"' not in tf:
        return None
    achou = re.search(r'default\s*=\s*"cron\((\d+) (\d+) \* \* \? \*\)"', tf.split(f'variable "{variavel}"')[1].split("\n}\n")[0])
    assert achou, variavel
    return int(achou.group(2)) * 60 + int(achou.group(1))


def _timeout_s(tf: str, recurso: str) -> int:
    return int(re.search(r"timeout\s*=\s*(\d+)", tf.split(f'resource "aws_lambda_function" "{recurso}"')[1].split("\n}\n")[0]).group(1))


def test_toda_entrada_de_compras_roda_antes_do_leitor_da_noite_com_folga_para_o_tempo_limite_da_copia():
    """Ordem da madrugada (20/12/2026): a compra que o portal mostra até as 23:15 entra no banco do piloto e é lida às 00:30 da mesma noite (a que aparece depois espera cerca de 25 horas). Só olha as entradas que existem,
    então continua valendo quando o PR 229 tirar os relógios das compras do portal (a cópia passa a trazer as compras)."""
    copia_tf = (TERRAFORM / "compras_copia.tf").read_text(encoding="utf-8")
    funcoes_tf = (TERRAFORM / "compras_funcoes.tf").read_text(encoding="utf-8")
    leitor = _minuto(LEITURA_TF, "horario_leitura_de_imagem")
    assert leitor == 30   # 00:30 do dia seguinte: 1470 minutos contando desde a meia-noite anterior
    fim_da_noite = 24 * 60 + leitor
    copia = _minuto(funcoes_tf, "horario_rotinas_compras")
    assert copia is not None
    entradas = [(copia, _timeout_s(copia_tf, "compras_copia"), "copia")]
    for variavel in ("horario_leitor_compras", "horario_leitor_compras_continuacao"):
        minuto = _minuto(LEITOR_TF, variavel)
        if minuto is not None:
            entradas.append((minuto, _timeout_s(LEITOR_TF, "compras_leitor"), variavel))
    assert _timeout_s(copia_tf, "compras_copia") <= 600   # 420 s na main, 600 s depois do PR 229
    for minuto, timeout, nome in entradas:
        assert 12 * 60 <= minuto < 24 * 60, f"{nome} tem de rodar na noite anterior, antes da meia-noite"
        assert minuto + timeout / 60 + 30 <= fim_da_noite, f"{nome} nao deixa 30 min de folga antes do leitor"
    # entre si, cada entrada espera a anterior acabar (mesma trava e mesmos dados)
    entradas.sort()
    # a cópia é a última (hora de corte: o que a captação lê depois dela entra só na noite seguinte)
    assert entradas[-1][2] == "copia"
    for (m1, t1, n1), (m2, _, n2) in zip(entradas, entradas[1:]):
        assert m1 + t1 / 60 <= m2, f"{n2} comeca antes de {n1} acabar"
    assert "aws_scheduler_schedule" in LEITURA_TF and 'resource "aws_scheduler_schedule" "compras_leitor_documentos"' not in LEITOR_TF


def test_o_tempo_total_do_terraform_e_o_do_codigo_e_o_papel_chama_o_banco_e_so_o_prefixo_do_estado():
    total = LEITURA_TF.split('variable "leitor_da_noite_tempo_s"')[1].split("\n}\n")[0]
    assert f"default     = {int(noite.TEMPO_TOTAL_S)}" in total
    # 45 min dos arquivos e 55 da leitura de imagem cabem no total, e os 5 que eram da fila (saiu em 22/12/2026) ficam de folga
    assert noite.TEMPO_DOS_ARQUIVOS_S + li.TEMPO_MAXIMO_S + 300 == noite.TEMPO_TOTAL_S
    assert 'tostring(var.leitor_da_noite_tempo_s)' in LEITURA_TF and 'var.leitor_da_noite_ligado ? "1" : "0"' in LEITURA_TF
    papel = LEITURA_TF.split('data "aws_iam_policy_document" "leitura_de_imagem"')[1].split("\n}\n")[0]
    # o banco do piloto e, desde 23/12/2026, a função de São Paulo que repassa o pedido ao diário do TCE-MG (Decisão 174)
    # a terceira é a função do banco da captação, que guarda a linha de cada rodada (item 0.1.18)
    assert papel.count('"lambda:InvokeFunction"') == 3 and "RegistraARodadaNaCaptacao" in papel and "local.nome_compras_banco" in papel and "[local.arn_diario_de_minas]" in papel
    # desde 22/12/2026 (a atualização das fontes): só o prefixo atualizacao_das_fontes/ do balde, e a chave do modelo só com ele ligado
    assert re.findall(r'"arn:aws:s3:::[^"]*"', papel) == ['"arn:aws:s3:::${local.balde}/atualizacao_das_fontes/*"', '"arn:aws:s3:::${local.balde}"']
    assert '"atualizacao_das_fontes/*"' in papel and "s3:DeleteObject" not in papel
    assert 'var.classificacao_das_decisoes == "regra_e_par" ? [1] : []' in papel
    agenda = LEITURA_TF.split('resource "aws_scheduler_schedule" "compras_leitura_de_imagem"')[1].split("\n}\n")[0]
    assert "var.leitor_da_noite_ligado" in agenda and "maximum_retry_attempts = 0" in agenda



# ---------- a etapa 0: a atualização das fontes (22/12/2026, Decisões 97 e 98) ----------

def test_a_atualizacao_das_fontes_vem_primeiro_e_recebe_o_teto_dela(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo)
    recebido = []

    def fontes(segundos):
        recebido.append(segundos)
        visto["ordem"].append("fontes")
        return {"situacao": "rodou", "aviso": []}

    r = roda(mundo, atualizar_fontes=fontes)
    assert visto["ordem"][0] == "fontes" and visto["ordem"][-1] == "imagem" and recebido == [noite.TEMPO_DAS_FONTES_S]
    assert r["fontes"]["situacao"] == "rodou" and r["arquivos"]["compras_lidas"] == 4
    assert roda(Mundo(chaves(1)))["fontes"] == {"situacao": "desligada"}


def test_a_queda_da_atualizacao_das_fontes_vira_aviso_e_a_noite_segue(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo)

    def fontes(segundos):
        raise RuntimeError("o S3 não respondeu")

    r = roda(mundo, atualizar_fontes=fontes)
    assert r["fontes"]["situacao"] == "erro" and r["fontes"]["aviso"] and visto["ordem"] == ["texto"] * 4 + ["imagem"]


def test_o_aviso_das_fontes_sai_com_codigo_3(monkeypatch, capsys):
    from contato import atualizacao_da_noite, compras_leitor, config
    monkeypatch.setattr(config, "carregar", lambda instancia: None)
    monkeypatch.setattr(compras_leitor, "cliente_da_config", lambda cfg: {"funcao_do_banco": "f"})
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao: "pedir")
    pedidos = {}

    def rodar(pedir, cliente, **kw):
        pedidos.update(kw)
        return {"fontes": kw["atualizar_fontes"](900.0) if kw["atualizar_fontes"] else None, "recusa": False}

    monkeypatch.setattr(noite, "rodar", rodar)
    monkeypatch.setattr(atualizacao_da_noite, "rodar_na_nuvem", lambda pedir, ambiente, tempo_s: {"aviso": ["decreto novo"], "tempo": tempo_s})
    ambiente = {noite.CHAVE_LIGADO: "1", li.CHAVE_LIGADA: "0", atualizacao_da_noite.CHAVE_LIGADA: "1"}
    assert noite.main([], ambiente) == noite.SAIDA_COM_AVISO
    monkeypatch.setattr(atualizacao_da_noite, "rodar_na_nuvem", lambda pedir, ambiente, tempo_s: {"aviso": []})
    assert noite.main([], ambiente) == 0
    # a recusa do diário do TCE-MG com a chave da Decisão 113 vai para a nota, e a nota não pede alarme
    monkeypatch.setattr(atualizacao_da_noite, "rodar_na_nuvem",
                        lambda pedir, ambiente, tempo_s: {"aviso": [], "nota": ["diário do TCE-MG recusou: HTTP 403"]})
    assert noite.main([], ambiente) == 0
    assert noite.main([], {noite.CHAVE_LIGADO: "1", li.CHAVE_LIGADA: "0"}) == 0 and pedidos["atualizar_fontes"] is None


def test_o_terraform_liga_a_atualizacao_das_fontes_com_a_classificacao_pela_regra_e_pelo_par():
    container = LEITURA_TF.split("container_definitions")[1]
    for nome in ("ATUALIZACAO_DAS_FONTES_LIGADA", "ATUALIZACAO_BALDE", "CLASSIFICACAO_DAS_DECISOES", "AVISO_DE_NORMA_DE_FORA",
                 "DIARIO_DO_TCE_MG_BLOQUEADO_SEM_ALARME"):
        assert f'name = "{nome}"' in container
    assert "default     = false" in LEITURA_TF.split('variable "diario_do_tce_mg_bloqueado_sem_alarme"')[1].split("\n}\n")[0]
    assert 'default     = "regra_e_par"' in LEITURA_TF.split('variable "classificacao_das_decisoes"')[1].split("\n}\n")[0]
    assert "default     = true" in LEITURA_TF.split('variable "aviso_de_norma_de_fora"')[1].split("\n}\n")[0]
    assert "default     = true" in LEITURA_TF.split('variable "atualizacao_das_fontes_ligada"')[1].split("\n}\n")[0]


# ---------- a carga das compras de 2024 e 2025 (Decisões 134 e 166) ----------

def noite_de(ano: int, mes: int, dia: int, hora: int = 0) -> dt.datetime:
    return dt.datetime(ano, mes, dia, hora, 31, tzinfo=noite.FUSO)


@pytest.mark.parametrize("faltam, quando, teto", [
    (458, noite_de(2026, 12, 28), 10800),        # a carga começou
    (1, noite_de(2026, 12, 31), 10800),          # falta uma
    (0, noite_de(2026, 12, 31), 2700),           # acabou: volta sozinho
    (458, noite_de(2026, 12, 28, 14), 2700),     # a rodada à mão, de dia
    (458, noite_de(2027, 1, 1), 2700),
    (458, noite_de(2027, 1, 4), 2700),
    (458, noite_de(2027, 1, 5), 10800),
    (458, noite_de(2027, 1, 31), 10800),
    (458, noite_de(2027, 2, 1), 2700),           # o fim de garantia
])
def test_o_teto_da_etapa_1_e_de_3_horas_so_durante_a_carga(monkeypatch, faltam, quando, teto):
    mundo = Mundo(chaves(400))
    mundo.da_carga = faltam
    visto = liga(monkeypatch, mundo, segundos_por_compra=60.0)
    r = roda(mundo, agora=quando)
    assert r["carga"]["teto_dos_arquivos_s"] == teto and r["arquivos"]["parou_por"] == "tempo"
    assert teto - 600 <= 60 * len(visto["lidas"]) <= teto
    assert visto["imagem"][0]["tempo_s"] == li.TEMPO_MAXIMO_S     # a leitura de imagem não perde os 55 minutos


def test_de_1_a_4_de_janeiro_a_carga_espera_e_a_compra_nova_e_lida(monkeypatch, mundo):
    mundo.da_carga = 458
    liga(monkeypatch, mundo)
    r = roda(mundo, agora=noite_de(2027, 1, 2))
    assert r["carga"]["pausada"] is True and r["arquivos"]["compras_lidas"] == 4
    assert all(a["com_carga"] is False for a in mundo.argumentos[1:]) and "com_carga" not in mundo.argumentos[0]
    mundo.argumentos.clear()
    roda(mundo, agora=noite_de(2027, 1, 5))
    assert all("com_carga" not in a for a in mundo.argumentos)


def test_a_etapa_1_da_carga_acaba_antes_do_relogio_das_4_horas():
    assert 30 * 60 + noite.TEMPO_DAS_FONTES_S + noite.TEMPO_DOS_ARQUIVOS_NA_CARGA_S <= 3 * 3600 + 45 * 60


def test_o_banco_que_nao_conta_a_carga_deixa_o_teto_de_sempre(monkeypatch, mundo):
    liga(monkeypatch, mundo)
    primeira = iter([True])

    def pedir(op, argumentos):
        if op == leitor.OP_PENDENTES and next(primeira, False):
            raise RuntimeError("fora do ar")
        return mundo.pedir(op, argumentos)

    r = noite.rodar(pedir, CLIENTE, relogio=mundo.relogio, dormir=lambda s: None, dono="teste", agora=noite_de(2026, 12, 28))
    assert r["carga"]["teto_dos_arquivos_s"] == noite.TEMPO_DOS_ARQUIVOS_S and "fora do ar" in r["carga"]["erro"]
    assert r["arquivos"]["compras_lidas"] == 4


# ---------- a regra nova da separação no que já estava separado, e a lista das compras sem termo (24/12/2026) ----------

def test_a_noite_refaz_as_partes_da_regra_velha_antes_da_fila_e_depois_faz_um_pedido_so(monkeypatch, mundo):
    visto = liga(monkeypatch, mundo)
    mundo.por_refazer = [{"documentos": 12, "mudaram": 5, "faltam": 9}, {"documentos": 9, "mudaram": 0, "faltam": 0}]
    r = roda(mundo)["arquivos"]
    assert (r["partes_conferidas"], r["partes_refeitas"], r["partes_por_refazer"]) == (21, 5, 0) and "erro_nas_partes" not in r
    pedidos = [p for p in mundo.pedidos if p in (leitor.OP_REFAZER_PARTES, leitor.OP_PENDENTES)]
    # o primeiro pedido da fila só conta a carga. Os outros vêm depois das partes, porque a fila pergunta quais compras têm termo seguro
    assert pedidos[:4] == [leitor.OP_PENDENTES, leitor.OP_REFAZER_PARTES, leitor.OP_REFAZER_PARTES, leitor.OP_PENDENTES]
    assert pedidos.count(leitor.OP_REFAZER_PARTES) == 2 and visto["lidas"] == chaves(4)
    seguinte = Mundo(chaves(4))
    roda(seguinte)
    assert seguinte.pedidos.count(leitor.OP_REFAZER_PARTES) == 1


@pytest.mark.parametrize("resposta", [RuntimeError("operacao desconhecida"), {"documentos": 0, "mudaram": 0, "faltam": 3}])
def test_refazer_que_falha_ou_que_nao_avanca_nao_segura_a_leitura_da_noite(monkeypatch, mundo, resposta):
    # a função do banco de antes da publicação não conhece a operação, e o documento que ela recusa não pode repetir para sempre
    visto = liga(monkeypatch, mundo)
    mundo.por_refazer = [resposta]
    r = roda(mundo)
    assert visto["lidas"] == chaves(4) and visto["ordem"][-1] == "imagem" and mundo.pedidos.count(leitor.OP_REFAZER_PARTES) == 1
    if isinstance(resposta, Exception):
        assert r["arquivos"]["erro_nas_partes"] == "RuntimeError: operacao desconhecida"
    else:
        assert r["arquivos"]["partes_por_refazer"] == 3


def test_refazer_para_quando_o_tempo_da_etapa_acaba_e_a_noite_seguinte_continua(monkeypatch):
    mundo = Mundo([])
    liga(monkeypatch, mundo)
    mundo.por_refazer = [{"documentos": 5, "mudaram": 5, "faltam": 900, "segundos": 20.0}]
    r = roda(mundo, tempo_s=2000.0, tempo_dos_arquivos_s=200.0)["arquivos"]
    assert r["partes_por_refazer"] == 900 and mundo.agora <= 200.0 - leitor.MARGEM_DA_MEDIDA_S + 20


def test_so_o_disparo_a_mao_pede_de_novo_a_lista_das_compras_sem_termo(monkeypatch, mundo):
    instante = "2026-12-26T10:00:00-03:00"
    liga(monkeypatch, mundo)
    roda(mundo)
    assert not any("sem_termo_lidas_antes_de" in a for a in mundo.argumentos)
    outro = Mundo(chaves(2))
    roda(outro, sem_termo_antes_de=instante)
    assert [a.get("sem_termo_lidas_antes_de") for a in outro.argumentos[1:]] == [instante] * (len(outro.argumentos) - 1) and len(outro.argumentos) > 1


def sem_configuracao(monkeypatch) -> None:
    from contato import compras_leitor, config
    monkeypatch.setattr(config, "carregar", lambda instancia: None)
    monkeypatch.setattr(compras_leitor, "cliente_da_config", lambda cfg: {"funcao_do_banco": "f"})
    monkeypatch.setattr(compras_leitor, "pedir_ao_piloto", lambda funcao: "pedir")


@pytest.mark.parametrize("ambiente, esperado", [({}, None), ({noite.CHAVE_SEM_TERMO: ""}, None),
                                                ({noite.CHAVE_SEM_TERMO: "2026-12-26T10:00:00-03:00"}, "2026-12-26T10:00:00-03:00")])
def test_o_instante_do_disparo_a_mao_chega_a_rodada_pela_variavel(monkeypatch, ambiente, esperado):
    visto = {}
    monkeypatch.setattr(noite, "rodar", lambda pedir, cliente, **k: visto.update(k) or {"recusa": False})
    sem_configuracao(monkeypatch)
    assert noite.main([], {noite.CHAVE_LIGADO: "1", li.CHAVE_LIGADA: "0", **ambiente}) == 0
    assert visto["sem_termo_antes_de"] == esperado


def test_a_regra_nova_que_nao_chegou_aos_textos_aparece_na_linha_da_rodada_sem_mudar_a_saida(monkeypatch):
    from carga_mapa import rodada
    erros = []
    monkeypatch.setattr(noite, "rodar", lambda pedir, cliente, **k: {"recusa": False, "arquivos": {"erro_nas_partes": "RuntimeError: statement timeout"}})
    sem_configuracao(monkeypatch)

    def registrada(programa, funcao, linhas, registro):
        try:
            return funcao()
        except Exception as erro:
            erros.append(str(erro))
            raise

    monkeypatch.setattr(rodada, "rodar", registrada)
    assert noite.main([], {noite.CHAVE_LIGADO: "1", li.CHAVE_LIGADA: "0"}) == 0
    assert erros == ["a regra nova da separação não chegou a todos os textos: RuntimeError: statement timeout"]
