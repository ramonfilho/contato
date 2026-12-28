"""A Lambda carga-mapa-compras-copia: a cópia noturna dos contratos e das compras do cliente, FORA da rede privada (18/12/2026).

Entrada: o relógio das 23:50 de Brasília chama com {"op": "copiar"} (o conteúdo é ignorado, salvo as duas operações à mão abaixo).
O que acontece: a função do banco do piloto e a da captação ficam as duas na rede privada e uma não alcança a outra
(endpoint de VPC e NAT são recurso pago). Esta função não tem rede privada e não abre banco nenhum. Ela lê da
contato-venda-banco, em páginas pequenas, a operação contratos.ler_do_cliente (só leitura), e manda tudo o que leu à
carga-mapa-compras-banco, na operação contratos_do_cliente.gravar, que grava só o que mudou. A cidade e o nome das duas funções vêm de
instancias/compras.toml ([cliente], [captacao] e [piloto]), e os CNPJs dos órgãos vêm do banco do piloto (orgaos_do_cliente.listar). O papel dela só pode chamar
essas duas funções. Desde 20/12/2026 (item 0.1.14) ela copia também as compras dos órgãos da lista (contato/compras_da_copia.py), lidas
da mesma lista da captação, e o leitor de compras do portal federal deixou de ter relógio. Se a leitura passar do tempo ou o pedido não couber no limite de uma Lambda, nada é gravado e a noite
seguinte tenta de novo.
Desde 22/12/2026 (item 0.1.4, Decisão 91) a mesma noite calcula o vetor de sentido de cada compra nova ou mudada (contato/vetor_de_sentido.py,
preencher), e manda gravar na função do banco. Desde a Decisão 118 o vetor sai do modelo aberto da função carga-mapa-compras-sentido, que
o papel desta função pode chamar (compras_copia.tf), em vez do Titan V2 do Bedrock, que tinha cota 0. Essa parte roda mesmo quando a cópia
falha, e o erro dela sobe junto no fim.
Desde 27/12/2026 a mesma noite manda a função do banco pôr na tabela resposta_guardada_do_modelo os nomes das palavras que Contagem já comprou, que vêm no pacote
(contato/dados/nomes_da_coisa.jsonl), e a primeira busca por uma delas não espera o modelo. É uma chamada só, e a noite em que nada mudou não grava nada.
De 5 em 5 minutos o relógio a chama com {"op": "copias_do_sentido.acordar"}, e a publicação também: ela só manda os toques que mantêm 5 cópias acordadas
das funções que o servidor espera (contato/copias_do_sentido.py), sem copiar nada. No mesmo toque ela confere se alguma página
passou de 3 segundos nos últimos 5 minutos e manda o e-mail (contato/aviso_de_lentidao.py).
Duas operações à mão, pela API da Lambda com a permissão do IAM (nenhuma tem endereço público):
- {"op": "vetor_de_sentido.preencher"}: só a parte dos vetores, para a primeira carga e para refazer depois de uma falha;
- {"op": "vetor_de_sentido.calcular", "textos": [...], "tipo": "query" ou "passage"}: os vetores de até 64 textos, sem gravar nada, para
  a prova no Mac (scripts/prova_da_busca_por_sentido.py). O tipo é opcional: "query" (o padrão) para o pedido e "passage" para o objeto
  da compra.
Saída: {"ok": true, "op": "copiar", "resultado": {as contagens da rodada, e "vetores"}}. Quando falha, a função levanta o erro (a
invocação fica marcada como falha no CloudWatch), com o motivo sem segredo. As operações à mão devolvem {"ok": ..., "op", "resultado"}.
"""
from __future__ import annotations

import os
import sys

from carga_mapa import rodada
from contato import aviso_de_lentidao, compras_contratos, config, copias_do_sentido, nuvem, vetor_de_sentido
from contato.guarda import sem_senha
from contato.lambdas import falha, ok
from contato.nova_tentativa import registro_na_captacao
from contato.porta_do_cpf import para_o_log

INSTANCIA = "compras"
OP_PREENCHER = "vetor_de_sentido.preencher"
OP_CALCULAR = "vetor_de_sentido.calcular"
OP_ACORDAR = "copias_do_sentido.acordar"    # o toque de 5 em 5 minutos (compras_toque.tf)
OP_NOMES = "respostas_guardadas.guardar_os_nomes_prontos"     # da função do banco


def _ao_piloto() -> compras_contratos.Pedir:
    funcao = (config.carregar(INSTANCIA).dados.get("piloto") or {}).get("funcao_do_banco")
    if not funcao:
        raise compras_contratos.CopiaFalhou(f"a configuracao da instancia {INSTANCIA} nao tem [piloto].funcao_do_banco")
    return compras_contratos._pedir_a(funcao)


def _programa(evento: object) -> str | None:
    """Só a cópia deixa a linha da rodada. O toque de 5 em 5 minutos e as duas operações dos vetores não são rodada de programa agendado."""
    op = evento.get("op") if isinstance(evento, dict) else None
    return None if op in (OP_ACORDAR, OP_CALCULAR, OP_PREENCHER) else "carga-mapa-compras-copia"


def _linhas(resposta: dict) -> tuple[int, int]:
    """Lidas são os contratos e as compras que a captação devolveu, e gravadas o que entrou ou mudou no piloto."""
    r = resposta.get("resultado", resposta)
    compras = r.get("compras") or {}
    return (rodada.soma(r, "contratos_lidos") + rodada.soma(compras, "compras_lidas", "de_orgao_fora_da_lista_lidas"),
            rodada.soma(r, "contratos_novos", "contratos_mudados") + rodada.soma(compras, "novas", "mudadas", "de_fora_mudadas"))


@rodada.registrada(_programa, _linhas, registro_na_captacao)
def handler(evento: object = None, contexto: object = None) -> dict:
    os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
    op = evento.get("op") if isinstance(evento, dict) else None
    if op == OP_ACORDAR:                     # a recusa da AWS sobe como erro, para acender o alarme desta função. A AWS não repete a chamada (compras_copia.tf)
        aviso_de_lentidao.conferir()         # antes dos toques, para a recusa da AWS não calar o aviso. Ele nunca levanta
        return ok(op, copias_do_sentido.acordar())
    if op == OP_CALCULAR:
        try:
            if not {"op", "textos"} <= set(evento) <= {"op", "textos", "tipo"}:
                raise vetor_de_sentido.VetorInvalido(f"{OP_CALCULAR} recebe textos e, se quiser, tipo")
            return ok(op, vetor_de_sentido.calcular(evento["textos"], tipo=evento.get("tipo", vetor_de_sentido.TIPO_PEDIDO)))
        except (vetor_de_sentido.VetorInvalido, nuvem.NuvemErro) as erro:
            return falha(op, erro)
    if op == OP_PREENCHER:
        try:
            return ok(op, vetor_de_sentido.preencher(_ao_piloto()))
        except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo
            return falha(op, erro)
    erros: list[str] = []
    resultado: dict = {}
    try:
        resultado = compras_contratos.rotina(INSTANCIA)
    except Exception as erro:  # noqa: BLE001 - os vetores ainda rodam, e o erro sobe no fim
        # O texto inteiro, sem o corte de 500 da resposta: as até 50 chaves que faltaram vão na linha da rodada (itens 0.1.18 e 0.1.19).
        erros.append(sem_senha(f"{type(erro).__name__}: {erro}"))
        resultado = dict(getattr(erro, "resultado_da_rodada", None) or {})
    try:
        resultado["vetores"] = vetor_de_sentido.preencher(_ao_piloto())
    except Exception as erro:  # noqa: BLE001 - o erro sobe no fim, junto com o da cópia
        erros.append(f"vetores: {falha(OP_PREENCHER, erro)['erro']}")
    try:
        resultado["nomes_prontos"] = _ao_piloto()(OP_NOMES, {})
    except Exception as erro:  # noqa: BLE001 - o erro sobe no fim. Sem os nomes prontos, a busca pergunta ao modelo, como antes
        erros.append(f"nomes prontos: {falha(OP_NOMES, erro)['erro']}")
    if erros:
        motivo = " | ".join(erros)
        print(para_o_log(f"[compras-copia] {motivo}"), file=sys.stderr, flush=True)
        raise rodada.com_contagens(RuntimeError(motivo), resultado)
    return ok("copiar", resultado)
