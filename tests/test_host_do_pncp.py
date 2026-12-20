"""O host das chamadas de API ao PNCP (19/12/2026): pncp.gov.br sem www devolve um certificado só do www.pncp.gov.br, e a
conferência do certificado (que nunca se desliga) recusa com "Hostname mismatch". Nenhum teste usa rede."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PASTAS = ("carga_mapa", "contato")
SEM_WWW = re.compile(r"https://pncp\.gov\.br/api/")


def test_nenhuma_chamada_de_api_usa_o_host_sem_www():
    achados = [f"{c.relative_to(RAIZ)}:{n}" for p in PASTAS for c in (RAIZ / p).rglob("*.py")
               for n, linha in enumerate(c.read_text(encoding="utf-8").splitlines(), 1) if SEM_WWW.search(linha)]
    assert achados == []


def test_as_rotas_do_leitor_saem_para_o_host_com_www():
    from carga_mapa import pncp, prorrogacao
    from contato.fontes import pncp_assinatura
    for url in (pncp.BASE, pncp.BASE_CONTRATOS, pncp.BASE_PCA, prorrogacao.ROTA_CONTRATO, prorrogacao.ROTA_COMPRA,
                pncp_assinatura.URL_CONSULTA, pncp_assinatura.URL_BUSCA, pncp_assinatura.URL_COMPRA):
        assert url.startswith("https://www.pncp.gov.br/api/"), url
