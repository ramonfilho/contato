"""Baixar os documentos da compra: um em PDF, ou todos os prontos num arquivo só, para a pessoa pôr no SEI (27/12/2026).

Entrada: GET /documento/baixar?processo=N&tipo=T, com T de um documento, mapa_de_precos ou todos.
Processamento: o banco devolve a compra e as partes, três documentos por vez, e contato/documento_em_pdf.py escreve cada PDF na hora. Nada fica guardado, e por isso o PDF é sempre
o texto de agora. "Todos" leva só o que já foi enviado ou aprovado, porque o rascunho não vai para o processo oficial. O rascunho se baixa na página dele.
Saída: o PDF, ou um .zip com os PDFs numerados na ordem do processo. O documento que ainda não existe leva a pessoa à página dele, que diz o que falta.
"""
from __future__ import annotations

import base64
import importlib
import io
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from contato import documento_em_pdf as papel
from contato import etapas_da_compra as etapas
from contato import tela_da_compra as tc
from contato import tela_do_documento

TODOS = "todos"


def prefeitura_no_papel(cascata: dict) -> str:
    nome = cascata.get("prefeitura", {}).get("nome") or "Contagem"
    return f'Prefeitura Municipal de {re.sub(r"^(prefeitura (municipal )?(de|do|da) )", "", nome, flags=re.IGNORECASE)}'


def _tela_dos_precos() -> Any:
    """A página que monta a tabela da pesquisa. Sem ela neste sistema, o mapa de preços não aparece para baixar."""
    pagina = importlib.import_module("contato.tela_dos_precos")
    return pagina if hasattr(pagina, "tabela_do_processo") else None


def prontos(compra: dict) -> list[str]:
    """O que o botão de baixar todos leva agora, na ordem do processo."""
    def vai(tipo: str) -> bool:
        if tipo == papel.MAPA:
            return bool(compra["precos"]) and _tela_dos_precos() is not None and not papel.e_rascunho(compra, tipo)
        return tipo == "pedido" or (tipo in compra["documentos"] and not papel.e_rascunho(compra, tipo))
    return [tipo for tipo in papel.NA_ORDEM if vai(tipo)]


def _um(fonte: Any, usuario_id: int, compra: dict, cascata: dict, tipo: str) -> bytes | None:
    numero, prefeitura = compra["processo"]["id"], prefeitura_no_papel(cascata)
    if tipo == papel.MAPA:
        pagina = _tela_dos_precos()
        pesquisa = fonte.precos(usuario_id, numero) if pagina and compra["precos"] else None
        return papel.mapa(compra, pagina.tabela_do_processo(cascata, compra, pesquisa), prefeitura=prefeitura) if pesquisa else None
    if tipo == "pedido":
        return papel.pdf({"compra": compra, "partes": tela_do_documento._do_pedido(compra)}, tipo, prefeitura=prefeitura)
    lido = fonte.documento(usuario_id, numero, tipo)
    if lido is None or lido["documento"] is None or lido["documento"]["estado"] != "pronto":
        return None
    return papel.pdf(lido, tipo, prefeitura=prefeitura)


def arquivo(tela: Any, nome: str, tipo: str, dados: bytes) -> dict:
    """O nome vai duas vezes no cabeçalho, porque só a segunda forma aceita acento."""
    simples = re.sub(r"[^A-Za-z0-9._ -]", "_", nome)
    r = tela._resposta(200, base64.b64encode(dados).decode("ascii"),
                       extra={"content-type": tipo, "content-disposition": f"attachment; filename=\"{simples}\"; filename*=UTF-8''{quote(nome)}"})
    return {**r, "isBase64Encoded": True}


def juntos(pdfs: list[tuple[str, bytes]]) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_STORED) as z:      # o PDF já vem comprimido
        for n, (tipo, dados) in enumerate(pdfs, 1):
            z.writestr(f"{n} {papel.NO_PAPEL[tipo]}.pdf", dados)
    return saida.getvalue()


def atender(tela: Any, metodo: str, consulta: dict[str, str], campos: dict[str, str], fonte: Any, usuario_id: int, ler_cascata: Any, segredo: str, base: str) -> dict:
    numero, tipo = tc.numero_da_compra(consulta), consulta.get("tipo", "")
    with ThreadPoolExecutor(3) as fila:
        espera_a_casa = fila.submit(ler_cascata)
        compra = fonte.compra(usuario_id, numero) if numero is not None else None
        cascata = espera_a_casa.result()
        if metodo != "GET" or compra is None or tipo not in (TODOS, *papel.NA_ORDEM):
            return tc.nao_achou(tela, base, cascata)
        quais = prontos(compra) if tipo == TODOS else [tipo]
        feitos = list(fila.map(lambda t: _um(fonte, usuario_id, compra, cascata, t), quais))
    referencia = compra["processo"]["referencia"].replace("/", "-")
    if tipo == TODOS:
        return arquivo(tela, f"Documentos - {referencia}.zip", "application/zip", juntos([(t, d) for t, d in zip(quais, feitos, strict=True) if d]))
    if feitos[0] is None:
        return tela._redireciona(base, f"{tc.PRECOS if tipo == papel.MAPA else tc.DOCUMENTO}?processo={numero}" + ("" if tipo == papel.MAPA else f"&tipo={tipo}"))
    rascunho = " (rascunho)" if papel.e_rascunho(compra, tipo) else ""
    return arquivo(tela, f"{papel.NO_PAPEL[tipo]} - {referencia}{rascunho}.pdf", "application/pdf", feitos[0])


def bloco_de_baixar(base: str, compra: dict) -> str:
    """O pé da lista de documentos da compra: o botão que baixa todos os prontos, e quais são."""
    vao = [etapas.NOMES_DOS_DOCUMENTOS[t][0] if t != papel.MAPA else "Mapa de preços" for t in prontos(compra)]
    quais = f'{", ".join(vao[:-1])} e {vao[-1]}' if len(vao) > 1 else vao[0]
    dito = f'{"Vão" if len(vao) > 1 else "Vai"} em PDF, para pôr no SEI: {quais}. O que ainda não foi enviado fica de fora.'
    return f'<div class="baixar-todos"><p>{tc._e(dito)}</p>{tc.botao_de_baixar(base, compra, TODOS, "Baixar todos os prontos", "Documentos baixados.")}</div>'
