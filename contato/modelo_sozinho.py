"""O sistema escolhe sozinho a compra que serve de modelo, e a secretaria não passa pela tela de escolha (31/12/2026).

Para que serve: a compra que o sistema já trazia escolhida era a que quase todos confirmavam, e a página pedia só o clique. Agora ele fica com ela, e a pessoa que quiser outra a troca na etapa Modelo.
Entrada: a fonte da tela (contato/tela_do_piloto.py), quem está com a página da compra aberta, o número da compra e a hora em que a página abriu.
Processamento: vale a mesma que a página do modelo traria escolhida. Primeiro a que é a mesma coisa em Contagem. Sem ela, a que é a mesma coisa em outro órgão, com o documento já conferido. Sem nenhuma
das duas, os documentos saem sem modelo.
Saída: verdadeiro quando não há mais o que esperar, e falso enquanto a busca não terminou, para a página perguntar de novo.
Quem chama: a página da compra (contato/tela_da_compra.py), que pergunta pelo compra.js. A escolha que uma pessoa fez enquanto isso vale mais que esta (compras_para_escolher.escolher, sozinho=True)."""
from __future__ import annotations

import os
import sys
import time
from typing import Any

from contato import etapas_da_compra as etapas
from contato import tela_compras_parecidas as parecidas
from contato.porta_do_cpf import para_o_log

PACIENCIA_S = 40.0          # a busca de Contagem leva uns 2 segundos, e a de outros órgãos pode passar de 10. Daqui em diante a compra segue sem modelo, e a pessoa ainda pode escolher um


def escolher(tela: Any, fonte: Any, cascata: dict[str, Any], numero: int, desde: str) -> bool:
    """`desde` é a hora em que a página abriu, em segundos, como ela a manda de volta. Sem uma hora que se entenda, o prazo já passou."""
    usuario = cascata["usuario"]
    compra = fonte.compra(usuario["id"], numero)
    s = etapas.situar(compra) if compra else None
    if s is None or s["momento"] != "escolhendo" or not etapas.e_a_vez_de(usuario, compra, s):
        return True
    p = fonte.pedido_para_escolher(usuario["id"], numero, None, None)
    if not p["achou"] or p["estado"]["situacao"] != "perguntar":
        return True
    texto = parecidas._para_fora(" ".join(p["texto"].split())[:parecidas.TAMANHO_DO_TEXTO], p["texto"])
    achou = _achar(tela, fonte, cascata, p, texto) if len(texto) >= 3 else {"origem": "sem_modelo", "mostradas": []}
    if achou is None:
        if time.time() - (float(desde) if desde.isdigit() else 0.0) < PACIENCIA_S:
            return False
        achou = {"origem": "sem_modelo", "mostradas": []}
    # sem `sugerida`: a pessoa não viu lista nenhuma, e esta escolha não conta como sugestão que ela aceitou
    fonte.gravar_escolha(usuario["id"], numero, {"tipo": p["tipo"], "texto_buscado": texto or "sem texto", "sozinho": True, **achou})
    return True


def _achar(tela: Any, fonte: Any, cascata: dict[str, Any], p: dict[str, Any], texto: str) -> dict[str, Any] | None:
    """O que gravar, ou None enquanto não se sabe se alguma serve."""
    try:
        lista = fonte.tres_compras(cascata["usuario"]["id"], p["tipo"], texto, p["processo"]["secretaria"])
    except tela.FonteIndisponivel as falha:
        if "palavra que a busca entenda" in str(falha):
            return {"origem": "sem_modelo", "mostradas": []}
        print(para_o_log(f"[tela-do-piloto] modelo sozinho: a busca caiu: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
        return None
    if lista["modelo_disse"] == "falhou":
        return None
    igual = next((c for c in lista["compras"] if c["chave_compra"] == lista["sugerida"]), None)
    if igual:
        # a lista inteira vai junto, porque é ela que o Trocar abre
        return {"origem": "contagem", "chave_compra": igual["chave_compra"], "linhas": igual["linhas_da_mesma_compra"], "mostradas": [c["chave_compra"] for c in lista["compras"]]}
    funcao = os.environ.get(parecidas.VARIAVEL_FUNCAO_DE_FORA, "")
    return _de_outro_orgao(fonte, cascata, funcao, p["tipo"], texto) if funcao else {"origem": "sem_modelo", "mostradas": []}


def _de_outro_orgao(fonte: Any, cascata: dict[str, Any], funcao: str, tipo: str, texto: str) -> dict[str, Any] | None:
    """A que a página escolheria sozinha: a mesma coisa que o pedido, com o documento aberto e conferido. O que a função já abriu fica guardado nela, e a pergunta seguinte continua dali."""
    achadas = parecidas.buscar_de_fora(texto, funcao, tipo, None, prefeitura=(cascata.get("prefeitura") or {}).get("slug", ""), guarda=fonte.respostas_guardadas(cascata["usuario"]["id"]))
    if achadas["situacao"] == "falhou" or achadas.get("sem_o_modelo"):
        return None
    a_conferir = parecidas._para_conferir([c for c in achadas["compras"] if c["tem_o_documento"] is not False])
    if achadas["so_proximas"] or not a_conferir:
        return {"origem": "sem_modelo", "mostradas": []}
    _, escolha = parecidas.conferidas(funcao, a_conferir, tipo, None, na_tela=a_conferir)
    if not escolha or not escolha.get("decidida"):
        parecidas.adiantar_os_textos(funcao, a_conferir, tipo, parecidas._para_conferir(achadas["reserva"]), None)
        return None
    c = next((c for c in achadas["compras"] if c["chave_compra"] == escolha.get("chave")), None)
    if c is None:
        return {"origem": "sem_modelo", "mostradas": []}
    return {"origem": "outro_orgao", "chave_compra": c["chave_compra"], "linhas": c["linhas_da_mesma_compra"], "objeto": c["objeto"], "orgao": c["orgao"], "mostradas": [c["chave_compra"]]}
