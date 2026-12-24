"""A comparação entre fontes: a peça única que procura, numa fonte, a cópia do contrato de outra fonte (15/12/2026).

Palavras do Ramon. Em 12/12/2026 às 16:08:21: "Se é contrato, tem que ficar na mesma tabela dos outros contratos,
diferenciando por fonte." Em 14/12/2026: "Parece que a gente tá falando Minas, Minas, como se alguma coisa fosse ser
feita só para Minas no sistema, o que na minha visão não é verdade." Em 15/12/2026 às 11:04:49: "Independente da fonte,
se o contrato é repetido, não justifica re-classificar ele."

Até 15/12/2026 o comparador morava dentro do leitor do primeiro tribunal (contato/tce_mg.py), com a outra fonte
escrita no SQL, e a fila dele não olhava os contratos suspeitos de produto nosso. Este módulo é o comparador de
qualquer par de fontes. O par (a fonte comparada e a fonte onde a cópia é procurada) é um valor, e a lista dos pares
mora só em PARES, abaixo. Nenhum comando daqui traz o nome de uma fonte.

Entrada: o par e o limite da fatia. Os dois lados saem da tabela comum publicacao, etapa contrato, pelos campos que
toda fonte grava nela: cnpj_orgao, assinada_em, valor_final e objeto, e, para o contrato de órgão sem CNPJ, a cidade
(ibge e municipio), o nome do órgão e o fornecedor_cnpj. O contrato suspeito de produto nosso é o que a busca por
palavras gravou em contrato_potencial.

O que acontece, em comparar:
1- A fila. Na frente vêm os suspeitos da fonte que ainda não têm resultado para o par. Só com so_suspeitos = false, e
   depois de os suspeitos acabarem, a fatia é completada com o resto dos contratos da fonte, lidos na ordem da chave
   a partir de depois_de (uma janela de tamanho fixo, que pula o contrato já comparado). A chamada do relógio, depois
   dos suspeitos novos de todos os pares, procura de novo os que saíram como nao_tem há mais de
   DIAS_ATE_PROCURAR_DE_NOVO dias, do resultado mais antigo para o mais novo, porque a cópia pode chegar à outra
   fonte depois da comparação.
2- A busca dos candidatos. O contrato é procurado só no CNPJ do órgão dele e na janela de DIAS_DE_TOLERANCIA dias da
   assinatura dele. A busca anda em blocos de CONTRATOS_POR_BUSCA contratos, um comando por bloco, e as janelas do
   mesmo órgão que se encostam viram uma só. Assim uma fatia com suspeitos de anos diferentes não lê os anos do meio.
   O contrato que chegou sem o CNPJ do órgão é procurado, desde 15/12/2026, na mesma cidade e no mesmo fornecedor, na
   mesma janela, com um segundo comando por bloco.
3- As réguas. Desde 15/12/2026 o contrato de outro fornecedor é recusado antes de tudo, com a matriz e a filial
   valendo como o mesmo fornecedor (a raiz do CNPJ). Depois vêm a assinatura a até 31 dias e o valor dentro de 1%
   (mesmo_valor) ou o objeto com 5 palavras em comum e 80% das palavras do texto mais curto (mesmo_objeto). Quando um
   dos lados veio sem fornecedor, o valor e o objeto têm de bater juntos. O contrato de órgão sem CNPJ passa por réguas
   mais apertadas (casar_sem_cnpj): o nome do órgão tem de concordar, e o objeto só vale quando o fornecedor tem um
   contrato só ali. Só recebe orgao_sem_cnpj, sem busca, o contrato que também veio sem a
   cidade, sem o fornecedor ou sem a data de assinatura. O contrato sem data de assinatura não casa.
4- O tempo. Cada comando tem teto no banco (TETO_DO_COMANDO_MS, e menos quando a chamada já gastou tempo), nenhuma
   busca nova começa depois de SEM_BUSCA_NOVA_DEPOIS_DE_S, e o que não coube fica na fila para a chamada seguinte.
5- A gravação. O resultado de cada contrato vai, numa transação só, direto para a tabela
   comparacao_do_contrato_com_outra_fonte (contato/contrato_entre_fontes.py), que é o único lugar do resultado.

Com refazer_resultado a fila é outra: só os contratos que já saíram com aquele resultado, por posição. É como os
contratos comparados antes de 15/12/2026 passam pelas réguas novas sem a fonte inteira passar de novo: tem refaz as
ligações, e orgao_sem_cnpj refaz os contratos de órgão sem CNPJ.

Saída: as contagens da fatia (comparadas, tem, nao_tem, orgao_sem_cnpj, mesmo_valor, mesmo_objeto), quantos contratos
lidos ficaram para a chamada seguinte, quantos suspeitos ainda estão sem resultado (suspeitos_por_comparar) e proxima,
a posição em que o resto da fonte continua (nula quando só os suspeitos andam ou quando o resto acabou).

Quem usa o resultado: a fila do modelo (contato/classificacao_do_contrato.py), que segura o contrato de fonte que está
em PARES até ele ter o resultado de todos os pares da fonte dele, e a conferência de vencimento (contato/situacao.py).
"""
from __future__ import annotations

import datetime as dt
import re
import time
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

import psycopg

from contato import contrato_entre_fontes, db

# A lista dos pares: (a fonte comparada, a fonte onde a cópia é procurada). É o único lugar do sistema que diz qual
# fonte se compara com qual. O leitor de uma fonte nova ganha a comparação com uma linha aqui, e a outra fonte que não
# for a do primeiro par pede um índice por órgão e assinatura como o da migração 0020. A busca do contrato de órgão sem
# CNPJ já tem índice para qualquer fonte (migração 0026).
PARES: tuple[tuple[str, str], ...] = (
    ("tce_mg", "pncp"),  # o arquivo do Tribunal de Contas de Minas, procurado no Portal Nacional de Contratações Públicas
)

MAXIMO_POR_CHAMADA = 500
MAXIMO_DE_CNPJS_DO_CLIENTE = 200
LIMITE_PADRAO = 200           # 200 contratos por chamada, como o relógio de 12/12/2026
CONTRATOS_POR_BUSCA = 50      # contratos em cada comando de busca dos candidatos
DIAS_DE_TOLERANCIA = 31
TOLERANCIA_DE_VALOR = 0.01
PALAVRAS_EM_COMUM = 5
# A parte das palavras do texto mais curto que tem de estar no outro. Era metade até 15/12/2026. Nos 319 suspeitos
# ligados até aquele dia, os oito pares certos que só o objeto liga têm 98% ou mais.
PARTE_DO_OBJETO = 0.8
# O contrato de órgão sem CNPJ. O mesmo fornecedor assina contratos diferentes na mesma cidade com o mesmo texto: na
# medição de 15/12/2026, em 719 suspeitos com CNPJ conhecido, 26 pares de contratos diferentes do mesmo fornecedor
# tinham 80% das palavras em comum. Por isso o objeto só liga quando os dois limites abaixo também valem.
DIAS_DO_OBJETO_SEM_CNPJ = 3         # a distância entre as assinaturas (os pares certos lidos tinham 0 ou 1 dia)
CANDIDATOS_DO_OBJETO_SEM_CNPJ = 1   # quantos contratos do fornecedor com aquele órgão a janela pode ter
# A cópia pode chegar à outra fonte dias depois da comparação. Por isso a chamada do relógio procura de novo, quando
# sobra lugar na fatia, o suspeito que saiu como nao_tem há mais destes dias.
DIAS_ATE_PROCURAR_DE_NOVO = 1
# As palavras que o nome de qualquer órgão da cidade pode ter, e que por isso não dizem qual órgão é.
PALAVRAS_DE_QUALQUER_ORGAO = frozenset({"municipal", "municipais", "municipio", "dos", "das"})
# Os tetos (o incidente de 12/12/2026: chamadas passaram dos 15 s da função do banco, e cada chamada cortada deixava a
# leitura rodando no banco). O statement_timeout corta no banco o comando que passa do teto. O teto de cada comando é o
# menor entre TETO_DO_COMANDO_MS e o que falta para PRAZO_DA_CHAMADA_S, então a chamada inteira termina antes dos 15 s
# da função. Dentro da transação que grava, idle_in_transaction_session_timeout encerra a sessão parada.
TETO_DO_COMANDO_MS = 10_000
MENOR_TETO_MS = 500
PRAZO_DA_CHAMADA_S = 13.0
SEM_BUSCA_NOVA_DEPOIS_DE_S = 6.0
SEM_CONTAGEM_DEPOIS_DE_S = 9.0
TETO_PARADA_NA_TRANSACAO_MS = 3_000

_NOME_DE_FONTE = re.compile(r"^[a-z][a-z0-9_]*$")  # a mesma regra da coluna fonte (migração 0023)
_PALAVRA = re.compile(r"[a-z0-9]{3,}")


class PedidoInvalido(ValueError):
    """O pedido fora da regra: par que não está em PARES, limite fora da faixa ou argumento com o tipo errado."""


def conferir_os_pares(pares: Sequence[tuple[str, str]]) -> None:
    """Levanta PedidoInvalido se algum par da lista não puder ir para a tabela da comparação."""
    for par in pares:
        if len(par) != 2 or not all(isinstance(nome, str) and _NOME_DE_FONTE.fullmatch(nome) for nome in par):
            raise PedidoInvalido(f"par fora da regra do nome de fonte: {par!r}")
        if par[0] == par[1]:
            raise PedidoInvalido(f"a fonte não se compara com ela mesma: {par!r}")
    if len(set(pares)) != len(pares):
        raise PedidoInvalido("par repetido na lista de pares")


def colunas_dos_pares() -> tuple[list[str], list[str]]:
    """A lista de pares em duas colunas alinhadas (as fontes comparadas e as fontes procuradas), para entrar como
    parâmetro num comando. Quem pergunta "esta fonte se compara?" lê daqui, e não da tabela da comparação."""
    return [fonte for fonte, _ in PARES], [outra for _, outra in PARES]


# ---------------------------------------------------------------------------------------------------------
# As réguas. Vieram de contato/tce_mg.py, e em 15/12/2026 ganharam o fornecedor. Palavras do Ramon, naquele dia às
# 11:53:49: "contrato único é contado uma vez só, independente da fonte."


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _data_iso(texto: Any) -> dt.date | None:
    if not isinstance(texto, str) or len(texto) != 10:
        return None
    try:
        return dt.date.fromisoformat(texto)
    except ValueError:
        return None


def palavras(texto: str | None) -> set[str]:
    """As palavras de 3 letras ou mais do texto, sem acento e em minúsculas."""
    return set(_PALAVRA.findall(_sem_acento(texto or "").lower()))


def objetos_parecidos(a: str | None, b: str | None) -> bool:
    """A régua B: pelo menos PALAVRAS_EM_COMUM em comum e PARTE_DO_OBJETO das palavras do texto mais curto."""
    pa, pb = palavras(a), palavras(b)
    return len(pa & pb) >= max(PALAVRAS_EM_COMUM, PARTE_DO_OBJETO * min(len(pa), len(pb)))


def valores_parecidos(a: float | None, b: float | None) -> bool:
    """A régua A: a diferença dentro de TOLERANCIA_DE_VALOR do maior dos dois."""
    if a is None or b is None:
        return False
    a, b = float(a), float(b)
    maior = max(abs(a), abs(b))
    return abs(a - b) <= TOLERANCIA_DE_VALOR * maior if maior else True


def _quem_fornece(linha: Mapping[str, Any]) -> str:
    """O que identifica o fornecedor da linha: a raiz do CNPJ (os 8 primeiros dígitos, iguais na matriz e nas filiais)
    ou, no CPF, o documento inteiro. Vazio quando a linha veio sem fornecedor."""
    documento = linha.get("fornecedor_cnpj") or ""
    return documento[:8] if len(documento) == 14 else documento


def mesmo_fornecedor(contrato: Mapping[str, Any], candidato: Mapping[str, Any]) -> bool | None:
    """Se os dois lados têm o mesmo fornecedor, com matriz e filial valendo como o mesmo. Nulo quando um dos lados veio
    sem fornecedor."""
    do_contrato, do_candidato = _quem_fornece(contrato), _quem_fornece(candidato)
    return do_contrato == do_candidato if do_contrato and do_candidato else None


def casar(contrato: Mapping[str, Any], candidatos: Sequence[Mapping[str, Any]]) -> tuple[str, str] | None:
    """A chave do candidato que é a cópia do contrato, e a régua que casou. O contrato e os candidatos trazem os campos
    da tabela comum (fornecedor_cnpj, assinada_em, valor_final, objeto), e os candidatos já são do mesmo CNPJ de órgão.

    O contrato de outro fornecedor é outro contrato, e sai antes das réguas (15/12/2026: 33 dos 319 suspeitos ligados
    apontavam para o contrato de outro fornecedor, que só tinha o valor ou o texto parecido). Quando um dos lados veio
    sem fornecedor, o valor só liga junto com o objeto.

    A régua A (mesmo_valor) vem antes da régua B (mesmo_objeto), e nas duas vale a assinatura mais próxima. No empate
    de dia, a régua A fica com o valor mais próximo, depois com o texto de mais palavras em comum, e por fim com a
    menor chave, para a mesma entrada dar sempre a mesma cópia. A régua B não desempata: dois contratos do mesmo
    fornecedor, do mesmo dia e com o mesmo texto-padrão deixam dúvida, e na dúvida o resultado é não achar."""
    assinatura = _data_iso(contrato.get("assinada_em"))
    if assinatura is None:
        return None
    valor, texto = contrato.get("valor_final"), palavras(contrato.get("objeto"))
    pelo_valor, pelo_objeto = [], []
    for c in candidatos:
        data, fornecedor = _data_iso(c.get("assinada_em")), mesmo_fornecedor(contrato, c)
        dias = DIAS_DE_TOLERANCIA + 1 if data is None else abs((data - assinatura).days)
        if dias > DIAS_DE_TOLERANCIA or fornecedor is False:
            continue
        chave, texto_parecido = str(c["chave_origem"]), objetos_parecidos(contrato.get("objeto"), c.get("objeto"))
        if valores_parecidos(valor, c.get("valor_final")) and (fornecedor or texto_parecido):
            distancia = abs(float(valor) - float(c["valor_final"]))
            pelo_valor.append((dias, distancia, -len(texto & palavras(c.get("objeto"))), chave))
        elif fornecedor and texto_parecido:
            pelo_objeto.append((dias, chave))
    if pelo_valor:
        return min(pelo_valor)[-1], "mesmo_valor"
    do_dia_mais_proximo = [chave for dias, chave in pelo_objeto if dias == min(pelo_objeto)[0]]
    return (do_dia_mais_proximo[0], "mesmo_objeto") if len(do_dia_mais_proximo) == 1 else None


# O contrato que chegou sem o CNPJ do órgão (15/12/2026).


def tem_os_campos_sem_cnpj(contrato: Mapping[str, Any]) -> bool:
    """O contrato sem CNPJ do órgão traz o que a busca pela cidade e pelo fornecedor pede."""
    return bool(contrato.get("ibge") and contrato.get("fornecedor_cnpj") and _data_iso(contrato.get("assinada_em")))


def _palavras_do_orgao(nome: str | None, cidade: set[str]) -> set[str]:
    """As palavras que dizem qual é o órgão, sem o nome da cidade e sem as que qualquer órgão dela tem. O nome que só
    diz "Município de Tal" é o da prefeitura."""
    todas = palavras(nome)
    return (todas - cidade - PALAVRAS_DE_QUALQUER_ORGAO) or ({"prefeitura"} if "municipio" in todas else set())


def mesmo_orgao_pelo_nome(contrato: Mapping[str, Any], candidato: Mapping[str, Any]) -> bool:
    """O nome do órgão do contrato e o do candidato têm em comum mais da metade das palavras do nome mais curto. O
    candidato vale pelo órgão, pela unidade dele ou pelos dois juntos, porque a autarquia pode publicar como unidade
    da prefeitura. Sem o nome da cidade em nenhum dos lados a resposta é não: a cidade sozinha pareceria o órgão."""
    cidade = palavras(contrato.get("municipio")) | palavras(candidato.get("municipio"))
    if not cidade:
        return False
    do_contrato = _palavras_do_orgao(contrato.get("orgao"), cidade)
    orgao, unidade = candidato.get("orgao") or "", candidato.get("unidade") or ""
    for nome in (orgao, unidade, f"{orgao} {unidade}"):
        do_candidato = _palavras_do_orgao(nome, cidade)
        if 2 * len(do_contrato & do_candidato) > min(len(do_contrato), len(do_candidato)):
            return True
    return False


def casar_sem_cnpj(contrato: Mapping[str, Any], candidatos: Sequence[Mapping[str, Any]]) -> tuple[str, str] | None:
    """A chave do candidato que é a cópia do contrato de órgão sem CNPJ, e a régua que casou. Os candidatos são da mesma
    cidade e do mesmo fornecedor, de qualquer órgão dela, e só contam os assinados na janela pelo órgão de mesmo nome.

    O valor liga quando os dois lados publicaram um valor e ele é igual até 1%. Se o valor bate em contratos de dois
    órgãos, há dúvida e o contrato não é ligado. O objeto só liga o contrato que é o único daquele fornecedor com
    aquele órgão na janela, com a assinatura a até DIAS_DO_OBJETO_SEM_CNPJ dias. Na dúvida o resultado é não achar,
    porque ligar o contrato errado tira um contrato da conta."""
    assinatura = _data_iso(contrato.get("assinada_em"))
    if assinatura is None:
        return None
    perto = []
    for c in candidatos:
        data = _data_iso(c.get("assinada_em"))
        dias = DIAS_DE_TOLERANCIA + 1 if data is None else abs((data - assinatura).days)
        if dias <= DIAS_DE_TOLERANCIA and mesmo_orgao_pelo_nome(contrato, c):
            perto.append((dias, str(c["chave_origem"]), c))
    perto.sort(key=lambda item: item[:2])
    valor = contrato.get("valor_final")
    pelo_valor = [item for item in perto if valor and item[2].get("valor_final")
                  and valores_parecidos(valor, item[2]["valor_final"])]
    if pelo_valor:
        um_orgao_so = len({c.get("cnpj_orgao") for _, _, c in pelo_valor}) == 1
        return (pelo_valor[0][1], "mesmo_valor") if um_orgao_so else None
    if (1 <= len(perto) <= CANDIDATOS_DO_OBJETO_SEM_CNPJ and perto[0][0] <= DIAS_DO_OBJETO_SEM_CNPJ
            and objetos_parecidos(contrato.get("objeto"), perto[0][2].get("objeto"))):
        return perto[0][1], "mesmo_objeto"
    return None


# ---------------------------------------------------------------------------------------------------------
# A fila, a busca dos candidatos e a gravação. A fonte e a outra fonte entram sempre como valor.

_T = contrato_entre_fontes.TABELA
_CAMPOS_DO_CONTRATO = ("p.chave_origem, p.cnpj_orgao, p.orgao, p.ibge, p.municipio, p.fornecedor_cnpj, p.assinada_em, "
                       "p.valor_final, p.objeto")


def _sem_resultado(linha: str) -> str:
    """O contrato da linha de apelido `linha` ainda não tem resultado para o par."""
    return (f"NOT EXISTS (SELECT 1 FROM {_T} v WHERE v.fonte = {linha}.fonte AND v.chave_origem = {linha}.chave_origem "
            "AND v.outra_fonte = %(outra_fonte)s::text)")


# Os suspeitos que saíram como nao_tem para o par antes da hora antes_de (a hora gravada tem formato e fuso fixos), do
# resultado mais antigo para o mais novo. Com uma chamada por noite (23/12/2026) a fila é maior que a fatia, e na ordem
# da chave a fatia pegaria sempre os mesmos contratos. O limite fica dentro da lista das chaves, como em _COM_O_RESULTADO.
_NAO_TEM_DE_ANTES = (
    f"SELECT {_CAMPOS_DO_CONTRATO} FROM (SELECT v.chave_origem, v.comparado_em FROM (SELECT DISTINCT m.chave_origem "
    f"FROM contrato_potencial m WHERE m.fonte = %(fonte)s::text) m JOIN {_T} v ON v.fonte = %(fonte)s::text "
    "AND v.chave_origem = m.chave_origem AND v.outra_fonte = %(outra_fonte)s::text "
    f"WHERE v.resultado = '{contrato_entre_fontes.NAO_TEM}' AND v.comparado_em < %(antes_de)s::text "
    "ORDER BY v.comparado_em, v.chave_origem LIMIT %(limite)s::integer) s "
    "JOIN publicacao p ON p.fonte = %(fonte)s::text AND p.chave_origem = s.chave_origem "
    "WHERE p.etapa = 'contrato' ORDER BY s.comparado_em, p.chave_origem"
)
# Os suspeitos da fonte, na ordem da chave. A leitura parte de contrato_potencial pela chave primária dela (fonte,
# chave_origem, produto), e o contrato com dois produtos sai uma vez só. {filtro} deixa só os que estão sem resultado.
_SUSPEITOS = (
    f"SELECT {_CAMPOS_DO_CONTRATO} FROM (SELECT DISTINCT m.chave_origem FROM contrato_potencial m "
    "WHERE m.fonte = %(fonte)s::text AND m.chave_origem > %(depois_de)s::text {filtro}) s "
    "JOIN publicacao p ON p.fonte = %(fonte)s::text AND p.chave_origem = s.chave_origem "
    "WHERE p.etapa = 'contrato' ORDER BY p.chave_origem LIMIT %(limite)s::integer"
)
# Os contratos da fonte que já saíram com um resultado para o par, na ordem da chave, para só eles serem refeitos. Entra
# o contrato que é suspeito e também o que tem a cópia suspeita, porque a ligação é lida nos dois sentidos: o suspeito
# da outra fonte usa a data de fim do contrato que está ligado a ele (contato/situacao.py). O limite fica dentro da
# lista das chaves: com ele do lado de fora o banco anda pela publicacao inteira da fonte e passa do teto do comando
# (medido na nuvem em 15/12/2026: cortado aos 12 s de um jeito, e 1,1 s do outro).
_COM_O_RESULTADO = (
    f"SELECT {_CAMPOS_DO_CONTRATO} FROM (SELECT achados.chave_origem FROM ("
    f"SELECT v.chave_origem FROM contrato_potencial m JOIN {_T} v "
    "ON v.fonte = m.fonte AND v.chave_origem = m.chave_origem AND v.outra_fonte = %(outra_fonte)s::text "
    "WHERE m.fonte = %(fonte)s::text AND v.chave_origem > %(depois_de)s::text AND v.resultado = %(resultado)s::text "
    f"UNION SELECT v.chave_origem FROM contrato_potencial m JOIN {_T} v "
    "ON v.outra_fonte = m.fonte AND v.chave_origem_na_outra_fonte = m.chave_origem AND v.fonte = %(fonte)s::text "
    "WHERE m.fonte = %(outra_fonte)s::text AND v.chave_origem > %(depois_de)s::text "
    "AND v.resultado = %(resultado)s::text) achados ORDER BY achados.chave_origem LIMIT %(limite)s::integer) s "
    "JOIN publicacao p ON p.fonte = %(fonte)s::text AND p.chave_origem = s.chave_origem "
    "WHERE p.etapa = 'contrato' ORDER BY p.chave_origem"
)
_SUSPEITOS_POR_COMPARAR = (
    "SELECT COUNT(DISTINCT m.chave_origem) FROM contrato_potencial m "
    "JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem "
    f"WHERE m.fonte = %(fonte)s::text AND p.etapa = 'contrato' AND {_sem_resultado('m')}"
)
# O resto da fonte: uma janela de tamanho fixo na ordem da chave primária da publicacao. O comando lê sempre limite
# linhas, com ou sem resultado, e por isso não passa por todos os contratos já comparados para achar os que faltam.
_JANELA = (
    f"SELECT {_CAMPOS_DO_CONTRATO}, EXISTS (SELECT 1 FROM {_T} v WHERE v.fonte = p.fonte "
    "AND v.chave_origem = p.chave_origem AND v.outra_fonte = %(outra_fonte)s::text) AS ja_comparado "
    "FROM publicacao p WHERE p.fonte = %(fonte)s::text AND p.etapa = 'contrato' "
    "AND p.chave_origem > %(depois_de)s::text ORDER BY p.chave_origem LIMIT %(limite)s::integer"
)
# Os contratos de um cliente (a lista de CNPJs dos órgãos dele e, para o contrato que veio sem CNPJ, a cidade), na ordem
# da chave, sem o filtro de suspeito de produto. {filtro} deixa só os que estão sem resultado para o par. Passo 7 do
# piloto de compras (18/12/2026): o índice idx_publicacao_orgao serve a lista de CNPJs e o idx_publicacao_ibge a cidade.
_DO_CLIENTE = (
    f"SELECT {_CAMPOS_DO_CONTRATO} FROM publicacao p WHERE p.fonte = %(fonte)s::text AND p.etapa = 'contrato' "
    "AND (p.cnpj_orgao = ANY(%(cnpjs)s::text[]) OR (p.cnpj_orgao IS NULL AND p.ibge = %(ibge)s::text)) "
    "AND p.chave_origem > %(depois_de)s::text {filtro} ORDER BY p.chave_origem LIMIT %(limite)s::integer"
)
# Os candidatos de um bloco de contratos: os contratos da outra fonte do mesmo CNPJ, assinados dentro da janela de cada
# um. {outra_fonte} entra no texto como valor entre aspas, já conferido contra PARES e contra a regra do nome de fonte:
# com o valor no texto o banco consegue usar o índice parcial dos contratos daquela fonte por órgão e assinatura (o da
# migração 0020 serve o Portal), o que ele não faz quando a fonte chega como parâmetro de um comando preparado.
_CANDIDATOS = (
    "SELECT c.chave_origem, c.cnpj_orgao, c.fornecedor_cnpj, c.assinada_em, c.valor_final, c.objeto "
    "FROM unnest(%(cnpjs)s::text[], %(de)s::text[], %(ate)s::text[]) AS j(cnpj, de, ate) "
    "JOIN publicacao c ON c.cnpj_orgao = j.cnpj AND c.assinada_em >= j.de AND c.assinada_em <= j.ate "
    "WHERE c.fonte = {outra_fonte} AND c.etapa = 'contrato'"
)
# Os candidatos dos contratos de órgão sem CNPJ: os contratos da outra fonte na mesma cidade e com o mesmo fornecedor,
# de qualquer órgão dela, na mesma janela de datas. O índice da migração 0026 serve qualquer fonte procurada.
_CANDIDATOS_SEM_CNPJ = (
    "SELECT c.chave_origem, c.cnpj_orgao, c.orgao, c.unidade, c.ibge, c.municipio, c.fornecedor_cnpj, c.assinada_em, "
    "c.valor_final, c.objeto "
    "FROM unnest(%(cidades)s::text[], %(fornecedores)s::text[], %(de)s::text[], %(ate)s::text[]) "
    "AS j(ibge, fornecedor_cnpj, de, ate) JOIN publicacao c ON c.ibge = j.ibge "
    "AND c.fornecedor_cnpj = j.fornecedor_cnpj AND c.assinada_em >= j.de AND c.assinada_em <= j.ate "
    "WHERE c.fonte = {outra_fonte} AND c.etapa = 'contrato'"
)


def _com_a_outra_fonte(consulta: str, outra_fonte: str) -> str:
    if not isinstance(outra_fonte, str) or not _NOME_DE_FONTE.fullmatch(outra_fonte):
        raise PedidoInvalido("outra_fonte fora da regra do nome de fonte")
    return consulta.format(outra_fonte=f"'{outra_fonte}'")


def consulta_dos_candidatos(outra_fonte: str) -> str:
    """O comando da busca dos candidatos pelo CNPJ do órgão, com a outra fonte escrita como valor."""
    return _com_a_outra_fonte(_CANDIDATOS, outra_fonte)


def consulta_dos_candidatos_sem_cnpj(outra_fonte: str) -> str:
    """O comando da busca dos candidatos pela cidade e pelo fornecedor, com a outra fonte escrita como valor."""
    return _com_a_outra_fonte(_CANDIDATOS_SEM_CNPJ, outra_fonte)


def janelas(contratos: Sequence[Mapping[str, Any]], campos: Sequence[str] = ("cnpj_orgao",)) -> list[tuple[str, ...]]:
    """As janelas de busca de um bloco: os valores de campos (o CNPJ do órgão, ou a cidade e o fornecedor), de e até,
    com DIAS_DE_TOLERANCIA dias para cada lado da assinatura de cada contrato. As janelas da mesma chave que se encostam
    viram uma só, e as que não se encostam ficam separadas, sem ler o período entre elas. O contrato sem algum dos
    campos ou sem data não gera janela."""
    folga = dt.timedelta(days=DIAS_DE_TOLERANCIA)
    por_chave: dict[tuple[str, ...], list[tuple[dt.date, dt.date]]] = {}
    for contrato in contratos:
        data = _data_iso(contrato.get("assinada_em"))
        chave = tuple(contrato.get(campo) for campo in campos)
        if all(chave) and data is not None:
            por_chave.setdefault(chave, []).append((data - folga, data + folga))
    saida = []
    for chave in sorted(por_chave):
        intervalos = sorted(por_chave[chave])
        de, ate = intervalos[0]
        for inicio, fim in intervalos[1:]:
            if inicio <= ate:
                ate = max(ate, fim)
            else:
                saida.append((*chave, de.isoformat(), ate.isoformat()))
                de, ate = inicio, fim
        saida.append((*chave, de.isoformat(), ate.isoformat()))
    return saida


class _Tempo:
    """O tempo de uma chamada: quanto já gastou, e o teto que cada comando recebe no banco."""

    def __init__(self, con: db.Conexao, relogio):
        self.con, self.relogio, self.inicio = con, relogio, relogio()

    def gasto(self) -> float:
        return self.relogio() - self.inicio

    def por_o_teto(self) -> None:
        falta_ms = int((PRAZO_DA_CHAMADA_S - self.gasto()) * 1000)
        self.con.execute(f"SET statement_timeout = {max(MENOR_TETO_MS, min(TETO_DO_COMANDO_MS, falta_ms))}")

    def ler(self, consulta: str, valores: Mapping[str, Any]) -> list[dict]:
        self.por_o_teto()
        return [dict(zip(linha.keys(), linha)) for linha in self.con.execute(consulta, valores).fetchall()]


def _contagem_vazia() -> dict:
    return {"comparadas": 0, **{r: 0 for r in contrato_entre_fontes.RESULTADOS},
            **{r: 0 for r in contrato_entre_fontes.REGRAS}, "ficaram_para_a_proxima": 0}


def _comparar_o_par(con: db.Conexao, tempo: _Tempo, fonte: str, outra_fonte: str, limite: int,
                    depois_de: str | None, so_suspeitos: bool, refazer: bool, refazer_resultado: str | None,
                    de_novo: bool = False, do_cliente: Mapping[str, Any] | None = None) -> dict:
    """Uma fatia de um par. Com limite zero só conta os suspeitos que faltam. Com de_novo a fila é a dos suspeitos que
    saíram como nao_tem há mais de DIAS_ATE_PROCURAR_DE_NOVO dias, e não conta os que faltam. Com do_cliente (os campos
    cnpjs e ibge) a fila é a dos contratos do cliente, suspeitos ou não, por posição: sem refazer só os que estão sem
    resultado para o par, e com refazer todos."""
    antes_de = dt.datetime.now(db.FUSO) - dt.timedelta(days=DIAS_ATE_PROCURAR_DE_NOVO)
    valores = {"fonte": fonte, "outra_fonte": outra_fonte, "depois_de": depois_de or "", "limite": limite,
               "antes_de": antes_de.isoformat(timespec="seconds"), "resultado": refazer_resultado}
    contagem = _contagem_vazia()
    refazer = refazer or refazer_resultado is not None
    com_posicao = refazer or not so_suspeitos  # a chamada anda por posição (depois_de) e devolve proxima
    fila: list[tuple[dict, bool, bool]] = []    # (o contrato, veio da leitura por posição, pular sem comparar)
    cheia = False
    if do_cliente is not None:
        com_posicao = True
        if limite > 0:
            filtro = "" if refazer else "AND " + _sem_resultado("p")
            lidos = tempo.ler(_DO_CLIENTE.format(filtro=filtro),
                              {**valores, "cnpjs": list(do_cliente["cnpjs"]), "ibge": do_cliente["ibge"]})
            fila = [(contrato, True, False) for contrato in lidos]
            cheia = len(lidos) == limite
    elif limite > 0 and refazer:
        todos = _SUSPEITOS.format(filtro="") if so_suspeitos else _JANELA
        lidos = tempo.ler(_COM_O_RESULTADO if refazer_resultado is not None else todos, valores)
        fila = [(contrato, True, False) for contrato in lidos]
        cheia = len(lidos) == limite
    elif limite > 0:
        consulta = _NAO_TEM_DE_ANTES if de_novo else _SUSPEITOS.format(filtro="AND " + _sem_resultado("m"))
        pendentes = tempo.ler(consulta, {**valores, "depois_de": ""})
        fila = [(contrato, False, False) for contrato in pendentes]
        vagas = limite - len(pendentes)
        if not so_suspeitos and vagas > 0:  # o resto da fonte só entra quando os suspeitos não enchem a fatia
            na_frente = {contrato["chave_origem"] for contrato in pendentes}
            janela = tempo.ler(_JANELA, {**valores, "limite": vagas})
            fila += [(contrato, True, bool(contrato["ja_comparado"]) or contrato["chave_origem"] in na_frente)
                     for contrato in janela]
            cheia = len(janela) == vagas
        elif not so_suspeitos:
            cheia = True  # os suspeitos encheram a fatia, e o resto continua de onde estava
    agora = db.agora_iso()
    linhas: list[dict] = []
    andou_ate = depois_de or ""
    julgados = 0
    cortou = False
    for inicio in range(0, len(fila), CONTRATOS_POR_BUSCA):
        bloco = fila[inicio:inicio + CONTRATOS_POR_BUSCA]
        a_julgar = [contrato for contrato, _, pular in bloco if not pular]
        a_buscar = janelas(a_julgar)
        candidatos: dict[str, list[dict]] = {}
        if a_buscar:
            if tempo.gasto() >= SEM_BUSCA_NOVA_DEPOIS_DE_S:
                cortou = True
                break
            achados = tempo.ler(consulta_dos_candidatos(outra_fonte),
                                {"cnpjs": [j[0] for j in a_buscar], "de": [j[1] for j in a_buscar],
                                 "ate": [j[2] for j in a_buscar]})
            for candidato in achados:
                candidatos.setdefault(candidato["cnpj_orgao"], []).append(candidato)
        sem_cnpj = janelas([c for c in a_julgar if not c["cnpj_orgao"]], ("ibge", "fornecedor_cnpj"))
        da_cidade: dict[tuple[str, str], list[dict]] = {}
        if sem_cnpj:
            if tempo.gasto() >= SEM_BUSCA_NOVA_DEPOIS_DE_S:
                cortou = True
                break
            achados = tempo.ler(consulta_dos_candidatos_sem_cnpj(outra_fonte),
                                {"cidades": [j[0] for j in sem_cnpj], "fornecedores": [j[1] for j in sem_cnpj],
                                 "de": [j[2] for j in sem_cnpj], "ate": [j[3] for j in sem_cnpj]})
            for candidato in achados:
                da_cidade.setdefault((candidato["ibge"], candidato["fornecedor_cnpj"]), []).append(candidato)
        for contrato, por_posicao, pular in bloco:
            julgados += 1
            if por_posicao:
                andou_ate = contrato["chave_origem"]
            if pular:
                continue
            chave = regra = None
            if not contrato["cnpj_orgao"] and not tem_os_campos_sem_cnpj(contrato):
                resultado = contrato_entre_fontes.ORGAO_SEM_CNPJ
            else:
                if contrato["cnpj_orgao"]:
                    casou = casar(contrato, candidatos.get(contrato["cnpj_orgao"], []))
                else:
                    casou = casar_sem_cnpj(contrato,
                                           da_cidade.get((contrato["ibge"], contrato["fornecedor_cnpj"]), []))
                resultado = contrato_entre_fontes.TEM if casou else contrato_entre_fontes.NAO_TEM
                if casou:
                    chave, regra = casou
                    contagem[regra] += 1
            contagem[resultado] += 1
            linhas.append({"fonte": fonte, "chave_origem": contrato["chave_origem"], "outra_fonte": outra_fonte,
                           "resultado": resultado, "chave_origem_na_outra_fonte": chave, "regra_que_casou": regra,
                           "comparado_em": agora})
    contagem["comparadas"] = len(linhas)
    contagem["ficaram_para_a_proxima"] = sum(1 for _, _, pular in fila[julgados:] if not pular)
    if linhas:
        tempo.por_o_teto()
        with db.escrever(con), con.cursor() as cursor:
            con.execute(f"SET LOCAL idle_in_transaction_session_timeout = {int(TETO_PARADA_NA_TRANSACAO_MS)}")
            contrato_entre_fontes.gravar(cursor, linhas)
    por_comparar = None
    if not de_novo and do_cliente is None and tempo.gasto() < SEM_CONTAGEM_DEPOIS_DE_S:
        try:
            tempo.por_o_teto()
            por_comparar = int(con.execute(_SUSPEITOS_POR_COMPARAR, valores).fetchone()[0])
        except psycopg.errors.QueryCanceled:  # a contagem não coube no teto: o resultado já está gravado
            por_comparar = None
    proxima = andou_ate if com_posicao and (cortou or cheia) else None
    return {"fonte": fonte, "outra_fonte": outra_fonte, **contagem, "suspeitos_por_comparar": por_comparar,
            "proxima": proxima}


def comparar(con: db.Conexao, fonte: Any = None, outra_fonte: Any = None, *, limite: Any = None,
             depois_de: Any = None, so_suspeitos: Any = True, refazer: Any = False, refazer_resultado: Any = None,
             cnpjs: Any = None, ibge: Any = None, relogio=time.monotonic) -> dict:
    """Compara uma fatia de contratos de uma fonte com os contratos da outra fonte do par e grava o resultado de cada
    um na tabela da comparação.

    Sem fonte e sem outra_fonte, a chamada passa por todos os pares de PARES, na ordem da lista, dentro do mesmo
    limite e do mesmo tempo (é a chamada do relógio). Depois dos suspeitos novos de todos os pares, ela completa a
    fatia com os que saíram como nao_tem há mais de DIAS_ATE_PROCURAR_DE_NOVO dias, porque a cópia pode ter chegado
    depois. Com as duas, só aquele par, que tem de estar em PARES.

    limite é quantos contratos a fatia lê (até MAXIMO_POR_CHAMADA, padrão LIMITE_PADRAO). Com so_suspeitos = true, que
    é o padrão, só os suspeitos de produto nosso sem resultado entram, a chamada seguinte pega os que continuam sem
    resultado, e proxima volta nula. Com so_suspeitos = false os suspeitos continuam na frente, e a fatia é completada
    com o resto dos contratos da fonte depois de depois_de: proxima é a posição da chamada seguinte, ou nula quando o
    resto acabou. Com refazer = true a fatia anda por posição e compara de novo o contrato que já tem resultado. Com
    refazer_resultado (tem, nao_tem ou orgao_sem_cnpj) ela anda do mesmo jeito, só pelos contratos que já saíram com
    aquele resultado e que são suspeitos ou têm a cópia suspeita. O resultado novo entra no lugar do antigo: a ligação
    que a régua de hoje recusa sai, e a que muda de cópia é trocada. Repetir a rodada não grava linha a mais. depois_de,
    so_suspeitos = false, refazer e refazer_resultado pedem o par.

    cnpjs (a lista de CNPJs dos órgãos de um cliente) troca a fila pela dos contratos desse cliente, suspeitos ou não, e
    ibge (a cidade) junta a ela o contrato que veio sem CNPJ de órgão. É o passo 7 do piloto de compras de Contagem
    (18/12/2026), e a lista vem da configuração da instância, nunca do código. Pede o par, e não se junta com
    so_suspeitos = false nem com refazer_resultado. A fatia anda por posição (depois_de e proxima) e, sem refazer, só
    pega o contrato que ainda está sem resultado para o par.

    Devolve as contagens somadas, suspeitos_por_comparar (nulo quando a contagem não coube no tempo), proxima e
    por_par, com as mesmas contagens de cada par. O teto de cada comando volta ao padrão da sessão no fim, mesmo
    quando um comando é cortado."""
    conferir_os_pares(PARES)
    if (fonte is None) != (outra_fonte is None):
        raise PedidoInvalido("fonte e outra_fonte vêm juntas, ou nenhuma das duas")
    if limite is not None and (isinstance(limite, bool) or not isinstance(limite, int)
                               or not 1 <= limite <= MAXIMO_POR_CHAMADA):
        raise PedidoInvalido(f"limite tem de ser inteiro entre 1 e {MAXIMO_POR_CHAMADA}")
    if depois_de is not None and not isinstance(depois_de, str):
        raise PedidoInvalido("depois_de tem de ser a chave em texto, ou nulo")
    if not all(isinstance(valor, bool) for valor in (so_suspeitos, refazer)):
        raise PedidoInvalido("so_suspeitos e refazer têm de ser true ou false")
    if refazer_resultado is not None and refazer_resultado not in contrato_entre_fontes.RESULTADOS:
        raise PedidoInvalido(f"refazer_resultado tem de ser um destes: {', '.join(contrato_entre_fontes.RESULTADOS)}")
    if refazer_resultado is not None and (refazer or not so_suspeitos):
        raise PedidoInvalido("refazer_resultado não se junta com refazer nem com so_suspeitos = false")
    if cnpjs is not None or ibge is not None:
        if (not isinstance(cnpjs, list) or not cnpjs or len(cnpjs) > MAXIMO_DE_CNPJS_DO_CLIENTE
                or not all(isinstance(c, str) and c.isdigit() and len(c) == 14 for c in cnpjs)):
            raise PedidoInvalido(f"cnpjs tem de ser uma lista de 1 a {MAXIMO_DE_CNPJS_DO_CLIENTE} CNPJs de 14 dígitos")
        if ibge is not None and (not isinstance(ibge, str) or not ibge.isdigit() or len(ibge) != 7):
            raise PedidoInvalido("ibge tem de ser o código da cidade, 7 dígitos em texto, ou nulo")
        if fonte is None or not so_suspeitos or refazer_resultado is not None:
            raise PedidoInvalido("cnpjs pede o par, e não se junta com so_suspeitos = false nem com refazer_resultado")
    if fonte is None:
        if depois_de is not None or not so_suspeitos or refazer or refazer_resultado is not None:
            raise PedidoInvalido("depois_de, so_suspeitos = false, refazer e refazer_resultado pedem o par")
        escolhidos = list(PARES)
    elif (fonte, outra_fonte) not in PARES:
        raise PedidoInvalido(f"o par {fonte!r} e {outra_fonte!r} não está na lista de pares da comparação")
    else:
        escolhidos = [(fonte, outra_fonte)]
    do_cliente = {"cnpjs": cnpjs, "ibge": ibge} if cnpjs is not None else None
    resta = limite or LIMITE_PADRAO
    tempo = _Tempo(con, relogio)
    por_par = []
    try:
        for a_fonte, a_outra in escolhidos:
            do_par = _comparar_o_par(con, tempo, a_fonte, a_outra, max(resta, 0), depois_de, so_suspeitos, refazer,
                                     refazer_resultado, do_cliente=do_cliente)
            resta -= do_par["comparadas"] + do_par["ficaram_para_a_proxima"]
            por_par.append(do_par)
        for do_par in por_par if fonte is None else ():  # o relógio: depois dos suspeitos novos de todos os pares
            if resta > 0 and tempo.gasto() < SEM_BUSCA_NOVA_DEPOIS_DE_S:
                outra_vez = _comparar_o_par(con, tempo, do_par["fonte"], do_par["outra_fonte"], resta, None, True, False,
                                            None, de_novo=True)
                resta -= outra_vez["comparadas"] + outra_vez["ficaram_para_a_proxima"]
                do_par.update({campo: do_par[campo] + outra_vez[campo] for campo in _contagem_vazia()})
    finally:
        if not con.closed:
            con.execute("RESET statement_timeout")
    total = _contagem_vazia()
    for do_par in por_par:
        for campo in total:
            total[campo] += do_par[campo]
    faltam = [do_par["suspeitos_por_comparar"] for do_par in por_par]
    return {**total, "suspeitos_por_comparar": None if None in faltam else sum(faltam),
            "proxima": por_par[0]["proxima"] if len(por_par) == 1 else None, "por_par": por_par}
