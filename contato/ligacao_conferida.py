"""A ligação da linha do plano anual a uma compra, contrato ou ata, com "certa" só quando a prova fecha (item 9 do sistema 1, 18/12/2026).

Para que serve: o painel do plano por secretaria precisa dizer, para cada uma das 580 linhas do plano de Contagem, o que a atendeu. A conferência
às cegas de 18/12/2026 achou só 5 acertos em 20 ligações "prováveis", e o erro mais comum foi ligar compra ou ata sem secretaria ("Unidade Única")
por classe ou por valor próximo. Por isso esta peça separa dois estados e grava a prova de cada um:
- certa: o edital cita a linha (contato/ligacao_pela_prova.py), OU objeto, secretaria e valor fecham juntos.
- a_confirmar: a linha tem o assunto do alvo, mas ao menos um dos três não fecha. O motivo de cada um que falhou fica gravado. Nunca conta como certa.
A peça não decide se uma linha está "atrasada": isso é decisão do Ramon e vem depois.

Entrada: as linhas do plano (item_do_plano_anual com a secretaria lida do PDF), as compras, os contratos e as atas do banco do piloto, e as
ligações que a carga única já gravou (servem de exemplo do que cada linha atende).
Processamento, para cada alvo e cada linha, em três conferências:
1- objeto: lido por pessoa na carga única (como = "carga"), ou, na rotina da noite (como = "regra"), pelo vocabulário de compras
   (contato/vocabulario_de_objeto.py: o assunto do objeto é o da classe da linha) ou pela parecença com um objeto que a carga já ligou à mesma linha.
2- secretaria: a da linha contra a do alvo (contato.ligacao_do_plano.comparar_secretarias). Só "mesma" fecha. Nome vazio, genérico ("Unidade Única",
   a ata, que não traz secretaria) ou diferente não fecha. A secretaria é pista e nunca filtro: a linha com a secretaria errada continua candidata, a confirmar.
3- valor: o valor da linha contra o do alvo, dentro de TOLERANCIA_DO_VALOR. Contrato com mais de 18 meses também é comparado pelo valor de cada
   ano da duração ORIGINAL (vigencia_inicio a vigencia_fim: os aditivos esticam o prazo e o campo valor não os soma). Vários contratos da mesma linha, da
   mesma secretaria, fecham juntos quando a soma cabe na tolerância (o caso do transporte escolar).
Na rotina, o alvo precisa fechar o objeto e mais uma conferência para gravar alguma coisa. O alvo que fecha em duas ou mais linhas ao mesmo tempo vira a confirmar em todas ("duas linhas cabem"). Cada alvo guarda até MAXIMO_DE_LINHAS_A_CONFIRMAR linhas a confirmar.
Saída: ligações (situacao, como, pontos de 0 a 3 por conferência fechada, motivo e prova em JSON) na tabela ligacao_do_plano_anual, sem DELETE: a que a
rodada de hoje não traz mais fica com `vigente` falso, e a segunda rodada seguida muda 0. O alvo que nenhuma linha atende fica em alvo_sem_ligacao com o motivo.
O edital que cita a linha tem a vez primeiro e nunca é sobrescrito aqui.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from contato import db
from contato import ligacao_do_plano as base
from contato import vocabulario_de_objeto as vocab

COMO_DA_CARGA = "carga"
COMO_DA_REGRA = "regra"
COMO_DA_PROVA_ESCRITA = ("edital", "grupo", "identificador")
ESTADOS = ("certa", "a_confirmar")
TOLERANCIA_DO_VALOR = 0.10          # diferença relativa que ainda conta como valor fechado (pergunta aberta ao Ramon: 10% é escolha desta peça)
MESES_DE_UM_ANO = 18                # até 18 meses de contrato conta como um ano de valor
EXEMPLO_MINIMO = 0.50               # cosseno mínimo entre o objeto novo e um objeto que a carga já ligou à linha
MAXIMO_DE_LINHAS_A_CONFIRMAR = 3    # linhas a confirmar que um alvo da rotina recebe
PONTOS_MINIMOS_DA_REGRA = 2        # objeto mais secretaria, ou objeto mais valor, para a rotina da noite gravar a confirmar
TETO_DO_OBJETO = 600
FALHAS = ("secretaria_do_alvo_desconhecida", "secretaria_da_linha_desconhecida", "secretaria_parecida", "secretaria_diferente", "valor_fora",
          "valor_do_alvo_ausente", "valor_da_linha_ausente", "objeto_so_pelo_vocabulario", "duas_linhas_cabem", "edital_cita_o_plano_de_outro_ano", "ligada_por_contrato_de_mesmo_objeto_e_valor")
TEXTO_DA_FALHA = {
    "secretaria_do_alvo_desconhecida": "o alvo não traz secretaria (vazia ou genérica), então a secretaria não fecha",
    "secretaria_da_linha_desconhecida": "a linha do plano não traz secretaria",
    "secretaria_parecida": "a secretaria é só parecida",
    "secretaria_diferente": "a secretaria do alvo é outra",
    "valor_fora": "o valor está fora da tolerância",
    "valor_do_alvo_ausente": "o alvo não traz valor",
    "valor_da_linha_ausente": "a linha não traz valor",
    "duas_linhas_cabem": "duas ou mais linhas cabem igualmente",
    "edital_cita_o_plano_de_outro_ano": "o edital da compra cita o plano de outro ano",
    "objeto_so_pelo_vocabulario": "o assunto fecha só pelo vocabulário de compras, sem nenhuma palavra do objeto no nome da classe da linha",
    "ligada_por_contrato_de_mesmo_objeto_e_valor": "a compra herda a ligação do contrato de mesmo objeto e valor",
}


@dataclass(frozen=True)
class Linha:
    id_pca: str
    numero_item: int
    ano: int
    secretaria: str | None
    classe: str
    valor: float | None
    data: str | None = None
    cnpj: str = ""
    descricao: str = ""

    @property
    def chave(self) -> tuple[str, int]:
        return (self.id_pca, self.numero_item)


@dataclass(frozen=True)
class Alvo:
    tipo: str                      # compra, contrato ou ata
    chave: str
    fonte: str
    secretaria: str | None
    objeto: str | None
    valor: float | None
    meses: int | None = None       # duração ORIGINAL do contrato, em meses
    data: str | None = None        # publicada_em, assinada_em
    inicio: str | None = None
    fim: str | None = None         # fim da vigência corrigido pelos aditivos
    cnpj: str = ""
    orgao: str | None = None
    planos_citados: tuple[str, ...] = ()   # id_pca que o edital da compra cita

    @property
    def chave_completa(self) -> tuple[str, str, str]:
        return (self.tipo, self.fonte, self.chave)

    @property
    def ano(self) -> int | None:
        return base._ano_de(self.data) or base._ano_de(self.inicio)

    def valores(self) -> list[tuple[str, float]]:
        if not self.valor:
            return []
        saida = [("total", float(self.valor))]
        if self.tipo == "contrato" and self.meses and self.meses > MESES_DE_UM_ANO:
            saida.append(("por_ano", float(self.valor) / max(1, round(self.meses / 12))))
        return saida


@dataclass(frozen=True)
class ObjetoLido:
    confere: bool
    como: str                      # leitura, vocabulario ou exemplo
    detalhe: dict = field(default_factory=dict)
    forte: bool = True             # falso: o vocabulário fechou o assunto, mas nenhuma palavra do objeto aparece no nome da classe. Fica a confirmar


@dataclass
class Veredito:
    linha: Linha
    alvo: Alvo
    situacao: str                  # certa ou a_confirmar
    como: str                      # carga ou regra
    objeto: ObjetoLido
    conferencias: dict
    falhas: list[str]
    pontos: int
    extra: dict = field(default_factory=dict)

    def prova(self) -> dict:
        motivo = {"regra": self.como, "situacao": self.situacao, "objeto": {"fecha": self.objeto.confere, "como": self.objeto.como,
                                                                           **self.objeto.detalhe},
                  **self.conferencias, "falhas": list(self.falhas), **self.extra}
        if self.falhas:
            motivo["por_que_a_confirmar"] = "; ".join(TEXTO_DA_FALHA[f] for f in self.falhas)
        return motivo


# ---------------------------------------------------------------------------------------------------------
# As três conferências.

def conferir_secretaria(linha: Linha, alvo: Alvo) -> tuple[str, str | None]:
    """(resultado, falha). Só "mesma" fecha. Quando o nome do alvo vem vazio ou genérico, a falha diz que é o alvo, e não a linha, que não traz secretaria."""
    r = base.comparar_secretarias(linha.secretaria, alvo.secretaria)
    if r == "mesma":
        return r, None
    if r == "desconhecida":
        da_linha = base._raizes_da_unidade(linha.secretaria)
        return r, "secretaria_do_alvo_desconhecida" if da_linha is not None else "secretaria_da_linha_desconhecida"
    return r, "secretaria_parecida" if r == "parecida" else "secretaria_diferente"


def _diferenca(a: float, b: float) -> float:
    return abs(a - b) / b if b else math.inf


def conferir_valor(linha: Linha, alvo: Alvo, valor_do_alvo: float | None = None) -> tuple[dict, str | None]:
    """O valor da linha contra o do alvo. `valor_do_alvo` troca o valor do alvo (a soma dos contratos da linha). Devolve o que foi comparado e a falha."""
    if not linha.valor:
        return {"da_linha": linha.valor, "fecha": False}, "valor_da_linha_ausente"
    candidatos = [("soma", float(valor_do_alvo))] if valor_do_alvo else alvo.valores()
    if not candidatos:
        return {"da_linha": linha.valor, "do_alvo": None, "fecha": False}, "valor_do_alvo_ausente"
    base_valor, v = min(candidatos, key=lambda c: _diferenca(c[1], linha.valor))
    d = _diferenca(v, linha.valor)
    fecha = d <= TOLERANCIA_DO_VALOR
    return ({"da_linha": linha.valor, "do_alvo": round(v, 2), "base_do_alvo": base_valor, "diferenca": round(d, 4),
             "tolerancia": TOLERANCIA_DO_VALOR, "fecha": fecha}, None if fecha else "valor_fora")


def avaliar(linha: Linha, alvo: Alvo, objeto: ObjetoLido, como: str, *, valor_do_alvo: float | None = None, extra: dict | None = None) -> Veredito:
    """A linha contra o alvo, dado que o objeto já foi lido. Certa só sem nenhuma falha."""
    resultado, falha_da_secretaria = conferir_secretaria(linha, alvo)
    valor, falha_do_valor = conferir_valor(linha, alvo, valor_do_alvo)
    falhas = [f for f in (falha_da_secretaria, falha_do_valor) if f]
    if not objeto.forte:
        falhas.append("objeto_so_pelo_vocabulario")
    falhas.extend((extra or {}).get("falhas_extras", ()))
    conferencias = {"secretaria": {"da_linha": linha.secretaria, "do_alvo": alvo.secretaria, "resultado": resultado, "fecha": falha_da_secretaria is None},
                    "valor": valor}
    pontos = int(objeto.confere) + int(falha_da_secretaria is None) + int(falha_do_valor is None)
    situacao = "certa" if not falhas else "a_confirmar"
    extra_limpo = {k: v for k, v in (extra or {}).items() if k != "falhas_extras"}
    return Veredito(linha, alvo, situacao, como, objeto, conferencias, falhas, pontos, extra_limpo)


# ---------------------------------------------------------------------------------------------------------
# O objeto: o que a carga ligou serve de exemplo, e o vocabulário de compras diz se o assunto é o da classe.

class Exemplos:
    """Os objetos que a carga única já ligou a cada linha, em vetores com peso pela raridade da palavra."""

    def __init__(self, linhas: Iterable[Linha], ligados: Iterable[tuple[tuple[str, int], str, str]]):
        """`ligados`: (linha, chave do alvo, objeto) do que a carga ligou."""
        self.linhas = {l.chave: l for l in linhas}
        guardados = [(k, c, o) for k, c, o in ligados if k in self.linhas and vocab.palavras(o)]
        textos = [frozenset(vocab.palavras(o)) for _, _, o in guardados]
        self._total = len(textos) + 1
        self._vistas = Counter(p for t in textos for p in t)
        self.por_linha: dict[tuple[str, int], list[tuple[dict[str, float], str]]] = defaultdict(list)
        for k, c, o in guardados:
            self.por_linha[k].append((self.vetor(o), c))

    def vetor(self, texto: str | None) -> dict[str, float]:
        v = {p: math.log(self._total / (1 + self._vistas.get(p, 0))) + 0.1 for p in set(vocab.palavras(texto))}
        norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {p: x / norma for p, x in v.items()}

    def parecenca(self, linha: Linha, vetor: dict[str, float], chave_do_proprio_alvo: str | None = None) -> tuple[float, str | None]:
        melhor, quem = 0.0, None
        for e, chave in self.por_linha.get(linha.chave, ()):
            if chave == chave_do_proprio_alvo:
                continue
            s = sum(x * e.get(p, 0.0) for p, x in vetor.items())
            if s > melhor:
                melhor, quem = s, chave
        return melhor, quem


_PALAVRAS_FRACAS = frozenset(vocab.palavras("servicos contratacao empresa especializada aquisicao fornecimento prestacao materiais material registro precos eventual futura "
                                            "equipamentos necessidades municipal municipio contagem sistema geral"))
_UNIDADE = re.compile(r"\b(secretaria|fundo|autarquia|diretoria|superintendencia|fundacao|companhia)\b( municipal)?( (de|do|da|dos|das))?( [a-z]{3,}){1,3}")
_GENERICA = re.compile(r"\b(outros|outras|diversos|diversas|miscelanea|n c|nao classificad)")


def _sem_a_unidade(objeto: str | None) -> str:
    """O objeto sem o nome da unidade que compra ("para a Secretaria Municipal de Educação"), que não diz o que se compra."""
    return _UNIDADE.sub(" ", vocab.texto_plano(objeto))


def _classe_generica(classe: str | None) -> bool:
    """A classe "OUTROS SERVIÇOS DIVERSOS" ou "ITENS DIVERSOS" não diz o que se compra: o vocabulário não fecha o objeto com ela."""
    return bool(_GENERICA.search(vocab.texto_plano(classe)))


def objeto_pela_regra(linha: Linha, alvo: Alvo, exemplos: Exemplos | None, vetor: dict[str, float] | None) -> ObjetoLido:
    """O objeto fecha quando o assunto é o da classe da linha (vocabulário) ou repete o de um objeto que a carga ligou à linha."""
    comuns = frozenset() if _classe_generica(linha.classe) else vocab.conceitos_do_objeto(_sem_a_unidade(alvo.objeto)) & vocab.conceitos_da_classe(linha.classe)
    if comuns:
        em_comum = sorted((set(vocab.palavras(_sem_a_unidade(alvo.objeto))) & set(vocab.palavras(linha.classe))) - _PALAVRAS_FRACAS)
        return ObjetoLido(True, "vocabulario", {"conceitos": sorted(vocab._CONCEITOS[i][1].pattern[:50] for i in comuns), "palavras_em_comum": em_comum},
                          forte=bool(em_comum))
    if exemplos is not None and vetor is not None:
        s, quem = exemplos.parecenca(linha, vetor, alvo.chave)
        if s >= EXEMPLO_MINIMO:
            return ObjetoLido(True, "exemplo", {"parecido_com": quem, "cosseno": round(s, 3)})
    return ObjetoLido(False, "regra", {})


def _ordem(v: Veredito) -> tuple:
    sec = v.conferencias["secretaria"]["resultado"]
    d = v.conferencias["valor"].get("diferenca")
    return (v.pontos, sec == "mesma", -(d if d is not None else 99.0), v.objeto.como == "exemplo")


def ligar_alvo(alvo: Alvo, linhas: Sequence[Linha], exemplos: Exemplos | None) -> list[Veredito]:
    """A rotina da noite para um alvo: compara com TODAS as linhas do ano dele, a secretaria só como pista."""
    vetor = exemplos.vetor(alvo.objeto) if exemplos is not None else None
    candidatos: list[Veredito] = []
    for linha in linhas:
        if alvo.ano is not None and alvo.tipo != "contrato" and linha.ano != alvo.ano:
            continue
        if alvo.tipo == "contrato" and not _vale_no_ano(alvo, linha.ano):
            continue
        objeto = objeto_pela_regra(linha, alvo, exemplos, vetor)
        if not objeto.confere:
            continue
        extra: dict[str, Any] = {}
        if alvo.planos_citados and linha.id_pca not in alvo.planos_citados:
            extra = {"falhas_extras": ["edital_cita_o_plano_de_outro_ano"], "planos_citados_no_edital": list(alvo.planos_citados)}
        v = avaliar(linha, alvo, objeto, COMO_DA_REGRA, extra=extra)
        if v.pontos >= PONTOS_MINIMOS_DA_REGRA:   # só o assunto igual não basta: secretaria ou valor também tem de fechar
            candidatos.append(v)
    certas = [v for v in candidatos if v.situacao == "certa"]
    if len(certas) > 1:
        for v in certas:
            v.situacao = "a_confirmar"
            v.falhas.append("duas_linhas_cabem")
            v.extra["linhas_que_cabem"] = sorted(c.linha.numero_item for c in certas)
    candidatos.sort(key=_ordem, reverse=True)
    saida = [v for v in candidatos if v.situacao == "certa"]
    saida += [v for v in candidatos if v.situacao != "certa"][:MAXIMO_DE_LINHAS_A_CONFIRMAR]
    return saida


def _vale_no_ano(alvo: Alvo, ano: int) -> bool:
    """O contrato vale no ano do plano: começou até o fim do ano e o fim da vigência corrigida não é anterior ao começo do ano."""
    inicio = (alvo.inicio or alvo.data or "")[:10]
    fim = (alvo.fim or "")[:10]
    if not inicio and not fim:
        return True
    return (not inicio or inicio <= f"{ano}-12-31") and (not fim or fim >= f"{ano}-01-01")


# ---------------------------------------------------------------------------------------------------------
# A carga única: o objeto veio lido por pessoa, e a conferência de secretaria e valor é a mesma da rotina.

def avaliar_da_carga(linha: Linha, alvo: Alvo, nota: str, origem: str, valor_do_alvo: float | None = None, extra: dict | None = None) -> Veredito:
    objeto = ObjetoLido(True, "leitura", {"nota": (nota or "")[:TETO_DO_OBJETO], "origem": origem})
    return avaliar(linha, alvo, objeto, COMO_DA_CARGA, valor_do_alvo=valor_do_alvo, extra=extra)


def fechar_por_soma(vereditos: list[Veredito]) -> list[Veredito]:
    """Os contratos da mesma linha que só fecham juntos: vários contratos da mesma secretaria, todos com a secretaria igual à da linha, cuja soma
    cabe na tolerância. Cada um vira certa, com a soma e os irmãos na prova. Só mexe nos que falham apenas pelo valor."""
    por_linha: dict[tuple[str, int], list[Veredito]] = defaultdict(list)
    for v in vereditos:
        if v.alvo.tipo == "contrato" and v.falhas == ["valor_fora"] and v.alvo.valores():
            por_linha[v.linha.chave].append(v)
    for grupo in por_linha.values():
        if len(grupo) < 2:
            continue
        soma = sum(min(v.alvo.valores(), key=lambda c: _diferenca(c[1], v.linha.valor or 1))[1] for v in grupo)
        if _diferenca(soma, grupo[0].linha.valor or 0) <= TOLERANCIA_DO_VALOR:
            for v in grupo:
                novo = avaliar(v.linha, v.alvo, v.objeto, v.como, valor_do_alvo=soma,
                               extra={**v.extra, "soma_dos_contratos": {"chaves": sorted(g.alvo.chave for g in grupo), "valor": round(soma, 2)}})
                v.situacao, v.conferencias, v.falhas, v.pontos, v.extra = novo.situacao, novo.conferencias, novo.falhas, novo.pontos, novo.extra
    return vereditos


# ---------------------------------------------------------------------------------------------------------
# O banco do piloto.

def ler_linhas(con: db.Conexao, cnpj: str) -> list[Linha]:
    """As linhas vivas do plano, de todos os anos que o banco leu, com a secretaria do cadastro (lida do PDF) e, sem ela, a do portal."""
    consulta = (
        "SELECT i.id_pca, i.numero_item, i.ano, COALESCE(s.nome, NULLIF(TRIM(i.unidade_requisitante), '')), i.classe_nome, i.valor_total, "
        "i.data_desejada, i.cnpj_orgao, i.descricao FROM item_do_plano_anual i "
        "LEFT JOIN secretaria_do_item_do_plano si ON si.id_pca = i.id_pca AND si.numero_item = i.numero_item "
        "LEFT JOIN secretaria s ON s.id = si.secretaria_id WHERE i.cnpj_orgao = %s AND i.retirado_em IS NULL ORDER BY i.id_pca, i.numero_item")
    with db.escrever(con):   # o cadastro de secretarias tem regra de acesso por linha, e a carga diz quem é dentro da transação
        con.execute("SELECT set_config('app.papel', 'carga', true)")
        return [Linha(r[0], int(r[1]), int(r[2]), r[3], r[4] or "", r[5], r[6], r[7], r[8] or "") for r in (tuple(x) for x in con.execute(consulta, (cnpj,)).fetchall())]


def _meses(inicio: str | None, fim: str | None) -> int | None:
    try:
        a, b = dt.date.fromisoformat((inicio or "")[:10]), dt.date.fromisoformat((fim or "")[:10])
    except ValueError:
        return None
    return max(1, round((b - a).days / 30.44))


def ler_alvos(con: db.Conexao) -> list[Alvo]:
    """Compras não canceladas, contratos que ninguém absorveu e não foram cancelados, e atas não canceladas, dos órgãos que o banco do piloto lista como
    incluídos (tabela orgao_do_cliente: a lista vive no banco e cresce sozinha, sem número fixo no código) e dos contratos do Diário Oficial, que não trazem CNPJ.
    O alvo de um órgão (a Transcon, a Funec, um fundo) liga a linha do plano de outro (o da Prefeitura), por isso o alvo não é filtrado pelo CNPJ do plano. A compra traz os planos que o edital cita (referencia_ao_plano_na_compra)."""
    citados: dict[str, set[str]] = defaultdict(set)
    for chave, id_pca in (tuple(r) for r in con.execute(
            "SELECT chave_compra, id_pca FROM referencia_ao_plano_na_compra WHERE vigente AND id_pca IS NOT NULL").fetchall()):
        citados[chave].add(id_pca)
    alvos: list[Alvo] = []
    for r in (tuple(x) for x in con.execute(
            "SELECT chave_origem, unidade, objeto, valor_final, valor_estimado, publicada_em, cnpj_orgao, orgao, ano_da_compra FROM compra_publicada_do_orgao "
            "WHERE cancelada = 0 AND cnpj_orgao IN (SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido') ORDER BY chave_origem").fetchall()):
        data = r[5] or (f"{r[8]}-01-01" if r[8] else None)
        alvos.append(Alvo("compra", r[0], "pncp", r[1], r[2], r[3] or r[4], None, data, None, None, r[6], r[7], tuple(sorted(citados.get(r[0], ())))))
    for r in (tuple(x) for x in con.execute(
            "SELECT fonte, chave_origem, secretaria, objeto, valor, assinada_em, vigencia_inicio, vigencia_fim, fim_da_vigencia_corrigido, cnpj_orgao, orgao "
            "FROM contrato_do_cliente WHERE cancelada = 0 AND absorvido_por_fonte IS NULL AND COALESCE(rescindido, 0) = 0 "
            "AND (cnpj_orgao IS NULL OR cnpj_orgao IN (SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido')) ORDER BY fonte, chave_origem").fetchall()):
        alvos.append(Alvo("contrato", r[1], r[0], r[2], r[3], r[4], _meses(r[6], r[7]), r[5], r[6], r[8] or r[7], r[9], r[10]))
    for r in (tuple(x) for x in con.execute(
            "SELECT fonte, chave_origem, objeto, assinada_em, cnpj_orgao FROM ata_do_cliente WHERE cancelada = 0 "
            "AND (cnpj_orgao IS NULL OR cnpj_orgao IN (SELECT cnpj FROM orgao_do_cliente WHERE situacao = 'incluido')) ORDER BY fonte, chave_origem").fetchall()):
        alvos.append(Alvo("ata", r[1], r[0], None, r[2], None, None, r[3], None, None, r[4] or ""))
    return alvos




# ---------- a gravação, sem DELETE ----------

@dataclass
class Gravacao:
    gravadas: int = 0
    mudadas: int = 0
    aposentadas: int = 0
    puladas_por_prova_escrita: int = 0
    certas: int = 0
    a_confirmar: int = 0


def _json(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def gravar(con: db.Conexao, vereditos: Sequence[Veredito], cnpj: str, como: str, aposentar: bool, agora: str | None = None,
           ate_as_chaves: Iterable[tuple[str, str, str]] | None = None) -> Gravacao:
    """Grava por INSERT ... ON CONFLICT UPDATE. Nunca toca a linha que o edital, o grupo ou o identificador ligaram (a prova escrita vence), e aposenta
    (vigente = falso) o que a rodada de hoje não traz mais, só quando `aposentar` e só entre os alvos em `ate_as_chaves` (todos, quando vem nulo). Repetir muda 0."""
    from contato.banco_do_piloto import agora_iso
    agora = agora or agora_iso()
    g = Gravacao()
    with db.escrever(con):
        existentes = {tuple(r[:5]): (r[5], r[6], r[7], r[8], r[9]) for r in (tuple(x) for x in con.execute(
            "SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo, l.situacao, l.como, l.pontos, l.prova, l.vigente "
            "FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item "
            "WHERE i.cnpj_orgao = %s", (cnpj,)).fetchall())}
        mantidas = set()
        for v in vereditos:
            chave = (v.linha.id_pca, v.linha.numero_item, v.alvo.tipo, v.alvo.chave, v.alvo.fonte)
            antes = existentes.get(chave)
            if antes and antes[1] in COMO_DA_PROVA_ESCRITA and antes[4]:
                g.puladas_por_prova_escrita += 1
                mantidas.add(chave)
                continue
            if antes and antes[1] == COMO_DA_CARGA and como == COMO_DA_REGRA and antes[4]:
                mantidas.add(chave)   # a carga lida por pessoa não é regravada pela rotina
                continue
            mantidas.add(chave)
            prova = _json(v.prova())
            g.gravadas += 1
            g.certas += v.situacao == "certa"
            g.a_confirmar += v.situacao != "certa"
            if antes and antes[:5] == (v.situacao, como, v.pontos, prova, True):
                continue
            g.mudadas += 1
            con.execute(
                "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, motivo, prova, "
                "vigente, calculada_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s) "
                "ON CONFLICT (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo) DO UPDATE SET situacao = EXCLUDED.situacao, "
                "como = EXCLUDED.como, pontos = EXCLUDED.pontos, motivo = EXCLUDED.motivo, prova = EXCLUDED.prova, vigente = TRUE, "
                "calculada_em = EXCLUDED.calculada_em WHERE ligacao_do_plano_anual.como NOT IN ('edital', 'grupo', 'identificador')",
                (*chave, v.situacao, como, v.pontos, prova, prova, agora))
        if aposentar:
            escopo = None if ate_as_chaves is None else {(t, f, c) for t, f, c in ate_as_chaves}
            for chave, (_, como_antes, _, _, vigente) in existentes.items():
                if como_antes == como and vigente and chave not in mantidas and (escopo is None or (chave[2], chave[4], chave[3]) in escopo):
                    g.aposentadas += con.execute(
                        "UPDATE ligacao_do_plano_anual SET vigente = FALSE, calculada_em = %s WHERE id_pca = %s AND numero_item = %s "
                        "AND tipo_alvo = %s AND chave_alvo = %s AND fonte_do_alvo = %s AND como = %s", (agora, *chave, como)).rowcount
    return g


# ---------------------------------------------------------------------------------------------------------
# A rotina da noite: só o que ainda não tem ligação.

def _normalizado(texto: str | None) -> str:
    return re.sub(r"\s+", " ", vocab.texto_plano(texto))[:200]


@dataclass
class ResultadoDaRotina:
    alvos_novos: int = 0
    ligados: int = 0
    sem_ligacao: dict[str, int] = field(default_factory=dict)
    gravacao: Gravacao = field(default_factory=Gravacao)
    vereditos: list[Veredito] = field(default_factory=list)
    sem_ligacao_por_alvo: dict[tuple[str, str, str], tuple[str, str]] = field(default_factory=dict)


def _ja_tem_ligacao(con: db.Conexao, cnpj: str) -> set[tuple[str, str, str]]:
    """Os alvos que a prova escrita ou a carga já ligaram: a rotina não os refaz."""
    return {(r[0], r[1], r[2]) for r in (tuple(x) for x in con.execute(
        "SELECT DISTINCT l.tipo_alvo, l.fonte_do_alvo, l.chave_alvo FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i "
        "ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND l.vigente "
        "AND l.como IN ('edital', 'grupo', 'identificador', 'carga')", (cnpj,)).fetchall())}


def _exemplos(con: db.Conexao, cnpj: str, linhas: Sequence[Linha], alvos: Mapping[tuple[str, str, str], Alvo]) -> Exemplos:
    ligados = []
    for r in (tuple(x) for x in con.execute(
            "SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.fonte_do_alvo, l.chave_alvo FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i "
            "ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND l.vigente AND l.como = 'carga' "
            "ORDER BY 1, 2, 3, 4, 5", (cnpj,)).fetchall()):
        a = alvos.get((r[2], r[3], r[4]))
        if a and a.objeto:
            ligados.append(((r[0], int(r[1])), a.chave, a.objeto))
    return Exemplos(linhas, ligados)


def ligar_os_novos(con: db.Conexao, cnpj: str, agora: str | None = None) -> ResultadoDaRotina:
    """A rotina da noite. Entra: os alvos sem ligação de prova escrita nem de carga. Acontece: cada um é comparado com todas as linhas do ano dele, e o
    resultado grava a prova. Sai: certa, a confirmar ou o motivo de não ter linha."""
    linhas = ler_linhas(con, cnpj)
    if not linhas:   # o órgão que não publicou plano (a Câmara, um fundo) não tem linha para ligar, e não mexe no que o órgão do plano gravou
        return ResultadoDaRotina(sem_ligacao={"orgao_sem_plano_lido": 1})
    todos = {a.chave_completa: a for a in ler_alvos(con)}
    ligados = _ja_tem_ligacao(con, cnpj)
    ordem = {"contrato": 0, "compra": 1, "ata": 2}   # o contrato vai primeiro: a compra de mesmo objeto e valor herda a ligação dele na mesma rodada
    novos = [a for k, a in sorted(todos.items(), key=lambda kv: (ordem[kv[0][0]], kv[0])) if k not in ligados]
    exemplos = _exemplos(con, cnpj, linhas, todos)
    r = ResultadoDaRotina(alvos_novos=len(novos))
    sem = Counter()
    por_contrato = defaultdict(list)
    for a in todos.values():
        if a.tipo == "contrato" and a.valor:
            por_contrato[(_normalizado(a.objeto), round(a.valor, 2))].append(a)
    for a in novos:
        achados = ligar_alvo(a, linhas, exemplos)
        if a.tipo == "compra" and a.valor:
            # a compra que gerou um contrato de mesmo objeto e valor herda as linhas dele, a confirmar
            herdadas = _linhas_do_contrato(con, por_contrato.get((_normalizado(a.objeto), round(a.valor, 2)), ()), cnpj, r.vereditos)
            for linha_id, contrato in herdadas:
                linha = next((l for l in linhas if l.chave == linha_id), None)
                if linha and all(v.linha.chave != linha_id for v in achados):
                    objeto = ObjetoLido(True, "contrato_de_mesmo_objeto", {"contrato": contrato.chave, "fonte_do_contrato": contrato.fonte})
                    achados.append(avaliar(linha, a, objeto, COMO_DA_REGRA, extra={"falhas_extras": ["ligada_por_contrato_de_mesmo_objeto_e_valor"]}))
        if not achados:
            sem["nenhuma_linha_com_o_assunto"] += 1
            r.sem_ligacao_por_alvo[a.chave_completa] = ("nenhuma_linha_com_o_assunto", "nenhuma linha do plano do ano tem o assunto do objeto junto com a secretaria ou o valor")
            continue
        r.ligados += 1
        r.vereditos.extend(achados)
    r.sem_ligacao = dict(sem)
    r.gravacao = gravar(con, r.vereditos, cnpj, COMO_DA_REGRA, True, agora, ate_as_chaves=[a.chave_completa for a in novos])
    _gravar_sem_ligacao(con, r.sem_ligacao_por_alvo, {v.alvo.chave_completa for v in r.vereditos}, agora)
    return r


def _linhas_do_contrato(con: db.Conexao, contratos: Iterable[Alvo], cnpj: str, da_rodada: Sequence[Veredito] = ()) -> list[tuple[tuple[str, int], Alvo]]:
    saida = []
    for c in contratos:
        for v in da_rodada:
            if v.alvo.chave_completa == c.chave_completa:
                saida.append((v.linha.chave, c))
        for r in (tuple(x) for x in con.execute(
                "SELECT l.id_pca, l.numero_item FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i ON i.id_pca = l.id_pca AND "
                "i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND l.vigente AND l.tipo_alvo = 'contrato' AND l.fonte_do_alvo = %s "
                "AND l.chave_alvo = %s AND l.como IN ('carga', 'edital', 'grupo', 'identificador') ORDER BY 1, 2", (cnpj, c.fonte, c.chave)).fetchall()):
            saida.append(((r[0], int(r[1])), c))
    return saida


def _gravar_sem_ligacao(con: db.Conexao, sem: Mapping[tuple[str, str, str], tuple[str, str]], ligados: set[tuple[str, str, str]],
                        agora: str | None) -> int:
    from contato.banco_do_piloto import agora_iso
    agora = agora or agora_iso()
    mudadas = 0
    with db.escrever(con):
        antes = {(r[0], r[1], r[2]): (r[3], r[4], r[5]) for r in (tuple(x) for x in con.execute(
            "SELECT tipo_alvo, fonte_do_alvo, chave_alvo, motivo, detalhe, vigente FROM alvo_sem_ligacao").fetchall())}
        for chave, (motivo, detalhe) in sem.items():
            if antes.get(chave) == (motivo, detalhe, True):
                continue
            mudadas += 1
            con.execute(
                "INSERT INTO alvo_sem_ligacao (tipo_alvo, fonte_do_alvo, chave_alvo, motivo, detalhe, vigente, calculada_em) "
                "VALUES (%s, %s, %s, %s, %s, TRUE, %s) ON CONFLICT (tipo_alvo, fonte_do_alvo, chave_alvo) DO UPDATE SET motivo = EXCLUDED.motivo, "
                "detalhe = EXCLUDED.detalhe, vigente = TRUE, calculada_em = EXCLUDED.calculada_em", (*chave, motivo, detalhe, agora))
        for chave, (_, _, vigente) in antes.items():
            if vigente and chave not in sem:
                mudadas += con.execute(
                    "UPDATE alvo_sem_ligacao SET vigente = FALSE, calculada_em = %s WHERE tipo_alvo = %s AND fonte_do_alvo = %s AND chave_alvo = %s",
                    (agora, *chave)).rowcount
    return mudadas


# ---------------------------------------------------------------------------------------------------------
# A carga única, a rotina do órgão, a contagem e a prova de uma linha.

ENTRADA = {"id_pca", "numero_item", "tipo", "fonte", "chave", "nota", "origem"}
MAXIMO_DE_ENTRADAS = 5000


class CargaInvalida(ValueError):
    pass


def validar_entradas(entradas: Any) -> list[dict]:
    if not isinstance(entradas, list) or len(entradas) > MAXIMO_DE_ENTRADAS:
        raise CargaInvalida(f"entradas tem de ser uma lista de ate {MAXIMO_DE_ENTRADAS}")
    for e in entradas:
        if not isinstance(e, dict) or set(e) != ENTRADA:
            raise CargaInvalida(f"toda entrada traz exatamente {sorted(ENTRADA)}")
        if e["tipo"] not in ("compra", "contrato", "ata") or isinstance(e["numero_item"], bool) or not isinstance(e["numero_item"], int):
            raise CargaInvalida("tipo de compra, contrato ou ata, e numero_item inteiro")
        if not all(isinstance(e[c], str) and e[c] for c in ("id_pca", "fonte", "chave", "origem")) or not isinstance(e["nota"], str):
            raise CargaInvalida("id_pca, fonte, chave e origem sao textos, e a nota tambem")
    return entradas


def carregar(con: db.Conexao, cnpj: str, entradas: Any, agora: str | None = None) -> dict:
    """A carga única. Entra: o que a leitura (pessoa ou agente) ligou, uma entrada por (linha, alvo), com a nota do objeto lido e a origem da leitura.
    Acontece: cada entrada é conferida de novo contra o banco (secretaria e valor), então a carga nunca afirma "certa" sozinha. Sai: ligações como = carga,
    certas ou a confirmar com o motivo. Pode ser repetida e enviada em partes: repetir muda 0, e a entrada que sumiu do arquivo é aposentada
    só quando o arquivo vem inteiro (`completa`) e não quando vem em partes (veja carregar_em_partes)."""
    entradas = validar_entradas(entradas)
    linhas = {l.chave: l for l in ler_linhas(con, cnpj)}
    alvos = {a.chave_completa: a for a in ler_alvos(con)}
    vereditos: list[Veredito] = []
    sem_alvo = sem_linha = 0
    for e in entradas:
        linha, alvo = linhas.get((e["id_pca"], e["numero_item"])), alvos.get((e["tipo"], e["fonte"], e["chave"]))
        if linha is None:
            sem_linha += 1
        elif alvo is None:
            sem_alvo += 1
        else:
            vereditos.append(avaliar_da_carga(linha, alvo, e["nota"], e["origem"]))
    fechar_por_soma(vereditos)
    g = gravar(con, vereditos, cnpj, COMO_DA_CARGA, False, agora)
    return {"entradas": len(entradas), "gravadas": g.gravadas, "mudadas": g.mudadas, "certas": g.certas, "a_confirmar": g.a_confirmar,
            "puladas_por_prova_escrita": g.puladas_por_prova_escrita, "sem_alvo_no_banco": sem_alvo, "sem_linha_no_banco": sem_linha}


def aposentar_a_carga_que_sumiu(con: db.Conexao, cnpj: str, mantidas: Iterable[tuple[str, int, str, str, str]], agora: str | None = None) -> int:
    """Depois da última parte: a ligação de carga que o arquivo inteiro não traz mais fica com vigente = falso, e a da regra que a carga cobriu também."""
    from contato.banco_do_piloto import agora_iso
    agora = agora or agora_iso()
    mantidas = {tuple(m) for m in mantidas}
    n = 0
    with db.escrever(con):
        for r in (tuple(x) for x in con.execute(
                "SELECT l.id_pca, l.numero_item, l.tipo_alvo, l.chave_alvo, l.fonte_do_alvo FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i "
                "ON i.id_pca = l.id_pca AND i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND l.como = 'carga' AND l.vigente", (cnpj,)).fetchall()):
            if tuple(r) not in mantidas:
                n += con.execute("UPDATE ligacao_do_plano_anual SET vigente = FALSE, calculada_em = %s WHERE id_pca = %s AND numero_item = %s "
                                 "AND tipo_alvo = %s AND chave_alvo = %s AND fonte_do_alvo = %s", (agora, *r)).rowcount
        n += con.execute(
            "UPDATE ligacao_do_plano_anual r SET vigente = FALSE, calculada_em = %s WHERE r.como = 'regra' AND r.vigente AND EXISTS ("
            "SELECT 1 FROM ligacao_do_plano_anual c WHERE c.como = 'carga' AND c.vigente AND c.tipo_alvo = r.tipo_alvo AND c.chave_alvo = r.chave_alvo "
            "AND c.fonte_do_alvo = r.fonte_do_alvo)", (agora,)).rowcount
    return n


def contar(con: db.Conexao, cnpj: str) -> dict:
    """Só lê. Por ano do plano: as linhas com ligação certa, só a confirmar e sem ligação, e as ligações por situação e regra."""
    por_linha = {}
    for r in (tuple(x) for x in con.execute(
            "SELECT i.ano, i.id_pca, i.numero_item, "
            "MAX(CASE WHEN l.situacao = 'certa' THEN 3 WHEN l.situacao = 'a_confirmar' THEN 2 WHEN l.situacao = 'duvida' THEN 1 ELSE 0 END) "
            "FROM item_do_plano_anual i LEFT JOIN ligacao_do_plano_anual l ON l.id_pca = i.id_pca AND l.numero_item = i.numero_item AND l.vigente "
            "WHERE i.cnpj_orgao = %s AND i.retirado_em IS NULL GROUP BY 1, 2, 3", (cnpj,)).fetchall()):
        por_linha.setdefault(int(r[0]), Counter())[{3: "com_ligacao_certa", 2: "so_a_confirmar", 1: "so_duvida", 0: "sem_ligacao"}[int(r[3])]] += 1
    ligacoes = [{"tipo_alvo": r[0], "situacao": r[1], "como": r[2], "ligacoes": int(r[3])} for r in (tuple(x) for x in con.execute(
        "SELECT l.tipo_alvo, l.situacao, l.como, COUNT(*) FROM ligacao_do_plano_anual l JOIN item_do_plano_anual i ON i.id_pca = l.id_pca "
        "AND i.numero_item = l.numero_item WHERE i.cnpj_orgao = %s AND l.vigente GROUP BY 1, 2, 3 ORDER BY 1, 2, 3", (cnpj,)).fetchall())]
    sem = {r[0]: int(r[1]) for r in (tuple(x) for x in con.execute(
        "SELECT motivo, COUNT(*) FROM alvo_sem_ligacao WHERE vigente GROUP BY 1 ORDER BY 1").fetchall())}
    return {"cnpj": cnpj, "linhas_por_ano": {str(a): dict(c) for a, c in sorted(por_linha.items())}, "ligacoes": ligacoes, "alvos_sem_ligacao": sem}


def da_linha(con: db.Conexao, id_pca: str, numero_item: int) -> dict:
    """Só lê. Cada ligação vigente da linha, com a situação, de onde veio e a prova (JSON já lido)."""
    saida = []
    for r in (tuple(x) for x in con.execute(
            "SELECT tipo_alvo, fonte_do_alvo, chave_alvo, situacao, como, pontos, prova, motivo FROM ligacao_do_plano_anual "
            "WHERE id_pca = %s AND numero_item = %s AND vigente ORDER BY situacao, tipo_alvo, chave_alvo", (id_pca, numero_item)).fetchall()):
        try:
            prova = json.loads(r[6] or r[7])
        except (TypeError, ValueError):
            prova = {"texto": r[6] or r[7]}
        saida.append({"tipo_alvo": r[0], "fonte_do_alvo": r[1], "chave_alvo": r[2], "situacao": r[3], "como": r[4], "pontos": r[5], "prova": prova})
    return {"id_pca": id_pca, "numero_item": numero_item, "ligacoes": saida}


def ligar_o_orgao(con: db.Conexao, cnpj: str, agora: str | None = None) -> dict:
    """O passo da noite de um órgão. Só lê e grava no banco do piloto, sem modelo e sem rede."""
    r = ligar_os_novos(con, cnpj, agora)
    return {"alvos_novos": r.alvos_novos, "ligados": r.ligados, "ligacoes": r.gravacao.gravadas, "certas": r.gravacao.certas,
            "a_confirmar": r.gravacao.a_confirmar, "mudadas": r.gravacao.mudadas, "aposentadas": r.gravacao.aposentadas,
            "sem_ligacao": r.sem_ligacao}
