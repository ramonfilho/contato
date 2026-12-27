"""Nenhum caminho do sistema de compras fala com um modelo com um CPF dentro do pedido (27/12/2026). O teste olha o que sai pela rede, e não o que cada tela limpou antes:
quem fala com o modelo passa pela regra (contato/porta_do_cpf.py) na última linha antes de mandar. Arquivo novo que fale com um modelo reprova aqui até entrar numa das listas."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import classificador_das_decisoes as classificador
from contato import juiz_da_base_de_leitura as juiz
from contato import vetor_de_sentido
from contato.lambdas import redator as funcao

RAIZ = Path(__file__).parent.parent
FALA = re.compile(r"\.messages\.(?:create|stream|parse|batches)\b|[\"']x-api-key[\"']|\.invoke_model\(|\.converse\(|\.create_model_invocation_job\(|\{\"op\": \"vetores\"")
DE_COMPRAS = {"contato/juiz_da_base_de_leitura.py", "contato/classificador_das_decisoes.py", "contato/lambdas/redator.py", "contato/vetor_de_sentido.py"}       # os provados aqui embaixo
DE_OUTROS_SISTEMAS = {
    "carga_mapa/sentido/sentido.py": "é o modelo do sentido, que roda na nossa própria função: quem manda o texto a ele é contato/vetor_de_sentido.py, provado aqui",
    "contato/nuvem.py": "a chamada ao Bedrock, que hoje ninguém do sistema de compras usa (o teste do fim deste arquivo cobra isso)",
    "contato/modelo.py": "o sistema de venda: os contatos de prefeitura", "contato/fontes/pncp_assinatura.py": "o sistema de venda", "contato/fontes/portal_prefeitura.py": "o sistema de venda",
    "carga_mapa/rota_do_modelo.py": "a captação: a descrição de contrato público, na leitura de hora em hora", "carga_mapa/lote_modelo.py": "a captação", "carga_mapa/ensaio_em_lote.py": "ensaio da captação, no Mac",
}


def _cpf() -> str:
    n = [int(d) for d in "123456780"]
    for _ in range(2):
        resto = sum(d * p for d, p in zip(n, range(len(n) + 1, 1, -1), strict=True)) % 11
        n.append(0 if resto < 2 else 11 - resto)
    return "".join(map(str, n))


CPF = _cpf()
FORMAS = [CPF, f"{CPF[:3]}.{CPF[3:6]}.{CPF[6:9]}-{CPF[9:]}"]
FRASE = "Compra de cadeiras para a servidora de CPF {}, com entrega em 30 dias."


def _sem_cpf(mandado: str) -> None:
    assert "Compra de cadeiras" in mandado and not any(forma in mandado for forma in FORMAS) and CPF not in re.sub(r"\D", "", mandado)


@pytest.mark.parametrize("forma", FORMAS)
def test_o_que_sai_pela_rede_nunca_leva_cpf(forma, monkeypatch):
    texto, mandados = FRASE.format(forma), []

    def rede(requisicao, timeout):
        mandados.append(json.loads(requisicao.data))
        return io.BytesIO(json.dumps({"stop_reason": "end_turn", "usage": {}, "content": [{"type": "text", "text": "ok"}]}).encode())
    pedido = {"model": juiz.MODELO, "system": texto, "messages": [{"role": "user", "content": texto}, {"role": "user", "content": [{"type": "text", "text": texto}]}]}
    juiz.chamar("k", pedido, rede)
    classificador.chama("k", {**pedido, "model": classificador.PAR[0], "system": [{"type": "text", "text": texto}]}, rede)

    class Cliente:
        api_key = "k"

        @property
        def messages(self):
            return SimpleNamespace(stream=lambda **campos: mandados.append(campos) or (_ for _ in ()).throw(funcao.SemTempo("basta o pedido")))
    escritor = funcao.EscritorDaChavePaga(Cliente, SimpleNamespace(gravar=lambda: None, documento="d"), lambda: 900.0)
    for tarefa in funcao.TIPOS:
        with pytest.raises(funcao.SemTempo):
            escritor.escrever(texto, texto, tarefa=tarefa)
    mandados.append(vetor_de_sentido.texto_do_vetor(texto))
    assert len(mandados) == 3 + len(funcao.TIPOS)
    for mandado in mandados:
        _sem_cpf(json.dumps(mandado, ensure_ascii=False))


def test_todo_arquivo_que_fala_com_um_modelo_esta_provado_ou_e_de_outro_sistema():
    falam, usam_o_bedrock = set(), set()
    for pasta in ("contato", "carga_mapa"):
        for arquivo in (RAIZ / pasta).rglob("*.py"):
            linhas = "\n".join(l for l in arquivo.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))
            nome = str(arquivo.relative_to(RAIZ))
            if FALA.search(linhas):
                falam.add(nome)
            if "invocar_modelo(" in linhas and nome != "contato/nuvem.py":
                usam_o_bedrock.add(nome)
    assert falam == DE_COMPRAS | set(DE_OUTROS_SISTEMAS) and usam_o_bedrock == set()
