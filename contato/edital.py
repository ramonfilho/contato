"""O edital e a minuta do contrato, montados a partir do termo de referência aprovado, dos preços e do pedido.

Para que serve: o setor de compras aperta um botão e recebe os dois textos prontos. Entrada: a compra (compra.ler), as partes do termo (documento.ler) e quem faz a chamada do modelo.
O que acontece: 1- contato/leitura_do_termo.py acha no termo o que é copiado e o que é preenchido, e o modelo só aponta o que o programa não achou. Dela sai a ficha da compra (contato/ficha_do_termo.py), e é dela que os dois textos leem; 2- contato/regras_do_edital.py
calcula a data da disputa, a participação da micro empresa e o intervalo dos lances; 3- o texto padrão da secretaria é preenchido e numerado (contato/texto_do_edital.py), e o
que é técnico não se reescreve: o termo aprovado vai inteiro como Anexo I, letra por letra, e o edital e o contrato apontam o item dele (contato/anexo_do_termo.py). O dado que mudou depois
da aprovação sai com o valor de agora no corpo, e a página diz que o termo precisa voltar (contato/troca_do_dado.py);
4- contato/edital_conferencia.py confere a lei, o que não pode vir de outra compra e se o termo, o edital e a minuta dizem a mesma coisa; 5- cada parte é gravada assim que fica pronta.
Escrever de novo uma parte só é o mesmo caminho: a parte que o banco já tem pronta não é tocada. Quem chama usa os mesmos nomes de redator.Redacao: partes e escrever().
Saída: as partes gravadas e o resumo. Quem usa: a função do redator na nuvem e scripts/edital/prova_no_mac.py. Como se prova: tests/test_edital.py.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from contato import anexo_do_termo as anexo
from contato import edital_conferencia as confere
from contato import entre_documentos, ficha_guardada, leitura_do_termo, modelo, problemas_do_edital, redator, regras_do_termo, regras_por_tipo
from contato import regras_do_edital as regras
from contato import texto_do_edital as te
from contato.redator_palavras import FALTA, simples

EDITAL, MINUTA = "edital", "minuta_do_contrato"
redator.DAS_TAREFAS.setdefault("edital_le", (modelo.HAIKU, "low"))        # aponta onde o termo diz cada coisa, e não escreve nada
redator.DAS_TAREFAS.setdefault("edital_regras", (modelo.HAIKU, "low"))           # lê no termo a habilitação, o que vai com a proposta e se o contrato é contínuo (contato/regras_do_termo.py)
redator.DAS_TAREFAS.setdefault("edital_regras_de_novo", (redator.MODELO, "low"))  # a segunda leitura, só quando a primeira deixa dúvida
NOMES = {EDITAL: ("edital", "Redator do edital"), MINUTA: ("minuta do contrato", "Redator da minuta do contrato")}
CAPA, FECHO, TERMO = "capa", "assinaturas", "anexo_termo_de_referencia"
NUMEROS_DA_CAPA = {"numero_do_edital": "o número do edital", "numero_do_processo": "o número do processo", "numero_da_disputa": "o número do pregão", "pregoeiro": "o nome do pregoeiro"}
FAMILIAS = {"pregao_licitacao": {"quem": "Secretaria Municipal de Licitação e Contratos", "plataforma": "Licitar Digital", "site": "https://licitar.digital/", "disputa": "pregão eletrônico"},
            "pregao_saude": {"quem": "Secretaria Municipal de Saúde", "plataforma": "Portal de Compras Públicas", "site": "https://www.portaldecompraspublicas.com.br/", "disputa": "pregão eletrônico"},
            "concorrencia_obras": {"quem": "Secretaria Municipal de Obras e Serviços Urbanos", "plataforma": "Portal de Compras Públicas", "site": "https://www.portaldecompraspublicas.com.br/",
                                   "disputa": "concorrência eletrônica"}}
LISTAS_DO_TERMO = {"qualificacao_tecnica": ("tecnica", "Os documentos de qualificação técnica são estes, nas condições {onde}:"), "documentos_da_proposta": ("proposta", "Os documentos são estes, nas condições {onde}:")}
REMISSOES = {        # bloco: (o nível, a frase que aponta o item do termo). O que é técnico fica num lugar só, o Anexo I
    "execucao": ("1", "O prazo, o lugar, as etapas e as condições de entrega ou de execução do objeto, com a garantia dele quando houver, são os {onde}."),
    "pagamento": ("1", "A medição, o recebimento provisório e o definitivo, a liquidação e o pagamento seguem as regras {onde}."),
    "obrigacoes_do_contratante": ("2", "São obrigações do contratante, além das que a lei e {este} trazem, as {onde}."),
    "obrigacoes_do_contratado": ("2", "São obrigações do contratado, além das que a lei e {este} trazem, as {onde}."),
    "gestao": ("1", "A gestão e a fiscalização do contrato seguem as regras {onde} e o Decreto Municipal nº 847/2023."),
}
ANEXO_DO = {EDITAL: ", Anexo I deste Edital", MINUTA: ", anexo a este contrato"}
COM_MULTA_PROPRIA = ("pregao_saude", "concorrencia_obras")
NIVEL_DO_BLOCO = {EDITAL: {"garantia": 1, "multas": 3}, MINUTA: {"multas": 2}}
BLOCO_DA_PARTE = {"habilitacao": ("qualificacao_tecnica",), "medicao_e_pagamento": ("pagamento",), "gestao_e_fiscalizacao": ("gestao",), "sancoes": ("multas",), "apresentacao_da_proposta": ("documentos_da_proposta",),
                  "aceitabilidade_da_proposta_vencedora": ("documentos_da_proposta",), "termo_de_contrato": ("subcontratacao",), "responsabilidade_das_partes": ("obrigacoes_do_contratante", "obrigacoes_do_contratado"),
                  "obrigacoes": ("obrigacoes_do_contratante", "obrigacoes_do_contratado")}          # de que bloco do termo sai cada parte, para o aviso cair na parte certa
FALTAS = {"valor_total": "o valor estimado da compra, que vem da pesquisa de preços", "data_base": "a data do orçamento estimado", "dotacao": "a dotação orçamentária", "vigencia": "o prazo de vigência do contrato",
          "intervalo": "o intervalo mínimo entre os lances, que depende do valor estimado", "indice_de_obra": "o índice de reajuste da obra", "prazo_de_execucao": "o prazo de execução da obra",
          "servicos_relevantes": "os serviços de maior relevância do projeto", "servicos_relevantes_com_quantidade": "os serviços de maior relevância e a quantidade mínima de cada um",
          "capacidade_instalada": "como a unidade vai operar o equipamento, com a equipe, a sala, a energia e a manutenção", "gestor": "o nome do gestor do contrato", "fiscal": "o nome do fiscal do contrato", "objeto": "o objeto da licitação"}
GRANDE_VULTO = 200_000_000.0                  # o art. 6º, XXII. O decreto federal só sobe esse número, e com o da lei a exigência nunca escapa
_DO_SUS = re.compile(r"\b(?:tomograf|ressonancia|raios?[- ]x|ultrass|mamograf|eletrocardiog|ecocardiog|endoscop|desfibrilador|ventilador(?:es)? pulmonar|hemodialise|monitor(?:es)? multiparametr|"
                     r"equipamentos? (?:medic|hospitalar|biomedic|odontolog|de diagnostico|de terapia|de fisioterapia))")
_INDICE_DE_OBRA = re.compile(r"(?i)[ií]ndices?\s+(?:constantes\s+)?d[aoe]s?\s+((?:FGV|INCC|SINAPI|SICRO|DNIT)[^.;]{0,80})")


def familia_da_compra(compra: Mapping[str, Any]) -> str:
    quem = simples(str(compra.get("secretaria_nome") or compra.get("secretaria") or ""))
    if "saude" in quem:
        return "pregao_saude"
    return "concorrencia_obras" if "obras" in quem and natureza(compra) == regras.OBRA else "pregao_licitacao"


def natureza(compra: Mapping[str, Any]) -> str:
    n = redator.natureza(compra)
    return {"obra": regras.OBRA, "servico": regras.SERVICO}.get(n, regras.BENS)


_JA = "O sistema escreveu o estudo, o termo de referência e a pesquisa de preços desta compra, e ainda não escreve "
NAO_FAZ = {          # o que este sistema ainda não escreve: a frase que a pessoa lê, e o texto que ela põe no lugar
    "dispensa": (_JA + "o aviso da dispensa nem o contrato dela, que continuam no modelo da prefeitura.", "o aviso da dispensa"),
    "credenciamento": (_JA + "o edital de credenciamento nem o termo que o credenciado assina, que continuam no modelo da prefeitura.", "o edital de credenciamento"),
    "inexigibilidade": (_JA + "os documentos da inexigibilidade, que continuam no modelo da prefeitura.", "a justificativa da inexigibilidade"),
    "obra": (_JA + "o edital nem o contrato de obra e de serviço de engenharia, que continuam no modelo da Secretaria de Obras.", "o edital da obra"),
    "criterio": (_JA + "o edital de maior desconto, de técnica e preço nem de leilão, que continuam no modelo da prefeitura.", "o edital"),
    "contrato_de_obra": ("O sistema escreveu o edital da concorrência, e ainda não escreve o contrato de obra, que continua no modelo da Secretaria de Obras.", "o contrato da obra")}
DA_MINUTA = {"dispensa": "o contrato da dispensa", "credenciamento": "o termo do credenciamento", "inexigibilidade": "o contrato da inexigibilidade", "obra": "o contrato da obra", "criterio": "o contrato"}
FORA_DO_PREGAO = "fora_do_pregao"
_CREDENCIA = (r"\bcredenciar\b|(?:por meio d[eo]|mediante|por|modalidade(?: de)?|procedimento(?: auxiliar)?(?: d[eo])?|edital de|chamamento publico para(?: o)?) credenciamento|"
              r"credenciamento de (?:empresas?|pessoas?|prestador\w*|profissionais|clinicas|laboratorios|leiloeir\w+|interessad\w+)")
_FORMAS = (("credenciamento", _CREDENCIA),
           ("dispensa", r"dispensa (?:de licitacao|eletronica|em razao do valor|por valor)|contratacao direta|aviso de dispensa"), ("inexigibilidade", r"inexigibilidade"))
_NO_ALTO = (("credenciamento", r"credenciamento n|edital de credenciamento|chamamento publico"), ("dispensa", r"aviso de (?:contratacao direta|dispensa)|dispensa (?:eletronica|de licitacao|n)"),
            ("inexigibilidade", r"inexigibilidade"))
_OUTRO_CRITERIO = r"maior desconto|tecnica e preco|melhor tecnica|maior retorno economico|maior lance"


def o_que_nao_faz(tipo: str, compra: Mapping[str, Any], leitura: leitura_do_termo.Leitura, antigo: str = "") -> tuple[str, str] | None:
    """(a frase, o texto que falta) quando a compra pede um documento que o sistema ainda não escreve, ou nada. Vale o nome da compra, depois o termo, e o modelo escolhido só quando o termo não diz."""
    ps, titulo = leitura.paragrafos, simples(str(compra.get("titulo") or ""))
    de_obras = familia_da_compra(compra) == "concorrencia_obras"
    caso = next((nome for nome, _ in _FORMAS if re.match(rf"(?:{nome}|{nome[:9]}\w* de)\b", titulo)), None)
    if caso is None and (natureza(compra) == regras.OBRA or leitura.fatos.get("engenharia")):
        caso = ("contrato_de_obra" if tipo == MINUTA else None) if de_obras else "obra"
        return NAO_FAZ[caso] if caso == "contrato_de_obra" else (NAO_FAZ[caso][0], DA_MINUTA[caso] if tipo == MINUTA else NAO_FAZ[caso][1]) if caso else None
    if caso is None and not leitura_do_termo.pede(ps, r"\bpregao\b"):
        caso = next((nome for nome, padrao in _FORMAS if leitura_do_termo.pede(ps, padrao)), None) or next((nome for nome, padrao in _NO_ALTO if re.search(padrao, simples(antigo[:900]))), None)
    if caso is None and leitura_do_termo.pede(ps, _OUTRO_CRITERIO) and not leitura_do_termo.pede(ps, r"menor preco"):
        caso = "criterio"
    return (NAO_FAZ[caso][0], DA_MINUTA[caso] if tipo == MINUTA else NAO_FAZ[caso][1]) if caso else None


def itens_com_valor(compra: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Os itens do pedido com o preço da pesquisa. O casamento é pelo id do item, e pela ordem quando o preço veio sem id."""
    precos = (compra.get("precos") or {}).get("itens") or []
    por_id = {p["item_id"]: p for p in precos if p.get("item_id") is not None}
    sai = []
    for n, i in enumerate(compra.get("itens") or [], 1):
        p = por_id.get(i.get("id")) or (precos[n - 1] if not por_id and n <= len(precos) else {})
        sai.append({"numero": str(n), "texto": i.get("texto") or i.get("descricao") or "", "quantidade": i.get("quantidade"), "unidade": i.get("unidade") or "unidade", "codigo": i.get("codigo"),
                    "unitario": p.get("unitario") or _unitario(p.get("total"), i.get("quantidade")), "total": p.get("total")})
    return sai


def _unitario(total: Any, quantidade: Any) -> float | None:
    """O preço de cada unidade, quando a pesquisa só trouxe o total e a conta fecha em centavos. Abaixo de um real ele tem quatro casas, como na pesquisa de preços."""
    if not total or not quantidade or float(quantidade) <= 0:
        return None
    preco = float(total) / float(quantidade)
    preco = round(preco, 2 if preco >= 1 else 4)
    return preco if abs(preco * float(quantidade) - float(total)) < 0.01 else None


@dataclass
class RedacaoDoEdital:
    """Uma rodada num dos dois documentos. `gravar(parte, exigencias)` leva a parte ao banco e levanta redator.Parar quando o documento não é mais desta rodada."""
    tipo: str
    compra: Mapping[str, Any]
    escritor: redator.Escritor | None
    gravar: Callable[[redator.Parte, list[dict[str, Any]]], None]
    termo: Sequence[Mapping[str, Any]] = ()
    antigo: str = ""                                # a compra que serviu de modelo: só diz o índice da obra, e nunca entra no texto
    outro: Sequence[Mapping[str, Any]] = ()         # as partes prontas do outro documento (o edital, para a minuta, e o contrário)
    guardada: Mapping[str, Any] = field(default_factory=dict)       # a ficha da compra que está no banco (contato/ficha_guardada.py). Ela preenche o que a leitura do termo não achou
    mudancas: Sequence[Mapping[str, Any]] = ()      # o que já mudou nela: o corpo do edital e a minuta dizem o valor de agora
    hoje: date = field(default_factory=date.today)
    resta: Callable[[], float] = lambda: 1e9
    dormir: Callable[[float], None] = time.sleep
    anotar: Callable[[str, redator.Resposta | None, str | None], None] = lambda tarefa, resposta, erro: None
    chamadas: int = 0
    quedas: int = 0

    def __post_init__(self) -> None:
        self.familia = familia_da_compra(self.compra)
        self.natureza = natureza(self.compra)
        self.termo_com_a_ficha = ficha_guardada.levar(self.termo, self.guardada, self.mudancas)         # para o corpo. O anexo sai de self.termo, o aprovado
        self.leitura = leitura_do_termo.pelo_programa(self.termo_com_a_ficha, self.compra)
        self.corrigidos: dict[str, list[dict[str, str]]] = {}
        self.do_termo: dict[str, Any] = {}          # as regras que só o termo diz (contato/regras_do_termo.py). Vazio enquanto ninguém leu: o edital não escreve regra nenhuma delas
        self.itens = itens_com_valor(self.compra)
        # o edital nunca aceita preço acima do maior que a pesquisa achou: o que passa baixa até ele, e a diferença para o termo segura o documento
        self.acima = entre_documentos.acima_da_pesquisa(self.compra)
        self.compra = entre_documentos.com_o_teto(self.compra)
        # o edital sai depois do termo: com a data dele, o limite da microempresa é o mesmo nos dois (R$ 80 mil até 31/12/2026, e outro em 2027)
        self.calendario = regras.calendario(max(self.hoje, regras_por_tipo.data_do_documento(self.compra)) if self.compra.get("data_do_documento") else self.hoje, self.natureza)
        self._le_a_ficha()
        self.nao_faz = o_que_nao_faz(self.tipo, self.compra, self.leitura, self.antigo)
        self.partes = [redator.Parte(n, chave, titulo) for n, (chave, titulo) in enumerate(self._plano(), 1)]

    # --- a estrutura, que sai antes de qualquer chamada -------------------------------------------------------------------------------------------------
    def _plano(self) -> list[tuple[str, str]]:
        rp = self.leitura.fatos["rp"]
        if self.nao_faz:
            return [(FORA_DO_PREGAO, "O que o sistema faz nesta compra")]
        if self.tipo == MINUTA:
            return [(s.chave, s.titulo) for nome in self._anexos_do_contrato(rp) for s in te.familia(nome)]
        corpo = [(s.chave, s.titulo) for s in te.familia(self.familia) if te.vale(s.cond, self._fatos())]
        anexos = [(TERMO, "Anexos do edital"), *((chave, titulo) for chave, titulo, _, _ in anexo.partes(self.termo))] + ([(s.chave, s.titulo) for s in te.familia("anexos_pregao")] if self.familia != "concorrencia_obras" else [])
        return [(CAPA, "Capa e resumo da licitação"), *corpo, (FECHO, "Data e assinaturas"), *anexos]

    def _anexos_do_contrato(self, rp: bool) -> list[str]:
        """Com o contrato trocado pela nota de empenho, o registro de preços leva só a ata."""
        return ["ata_pregao"] if rp and self._diz("instrumento") else ["minuta_pregao", *(["ata_pregao"] if rp else [])]

    def _diz(self, chave: str, campo: str = "valor") -> str:
        return self.ficha["regras"].get(chave, {}).get(campo, "")

    def participacao(self) -> list[regras.Participacao]:
        """A conta da lei, item por item. O termo só muda a conta com o motivo do art. 49, e responde sozinho enquanto o item não tem valor."""
        conta = regras.participacao(self.itens, self.natureza, self.calendario.publicacao, self._parte())
        if "motivo_do_art_49" in self.do_termo:
            return [regras.Participacao("ampla", p.numero, p.quantidade, None) for p in conta]
        return regras.pelo_termo(conta, self._diz("participacao"), self._parte()) if self._diz("participacao") and any(p.regime == "sem_valor" for p in conta) else conta

    def _parte(self) -> float:
        """A parte da cota: a que o termo escreve, até o teto de 25% da lei."""
        do_termo = float(self._diz("participacao", "parte") or 0)
        return do_termo if 0 < do_termo < regras.COTA else regras.COTA

    def _linhas_das_tabelas(self) -> list[leitura_do_termo.Paragrafo]:
        """Cada linha dos quadros do termo, com o número do último parágrafo da parte em que ela está."""
        fim = {p.chave: p.n for p in self.leitura.paragrafos}
        return [leitura_do_termo.Paragrafo(fim[t["chave"]], t["chave"], t["titulo"], 1, " | ".join(str(c) for c in linha)) for t in self.termo_com_a_ficha if t["chave"] in fim for q in t.get("quadros") or [] for linha in q["linhas"]]

    def _le_a_ficha(self) -> None:
        self.ficha = ficha_guardada.no_edital(self.leitura, self.compra, self.guardada, self.mudancas)
        r, f, b = self.do_termo, self.leitura.fatos, self.leitura.blocos
        if r and "sem_leitura" not in r:
            f |= {"continuado": "continuo" in r, "planilha": "planilha" in r, "sem_economica": "economica_dispensada" in r, "sem_tecnica": not r["tecnica"]}
        for bloco, (lista, _) in LISTAS_DO_TERMO.items():          # sem leitura não há documento nenhum: o texto só aponta o termo
            b[bloco] = sorted({x["p"] for x in r.get(lista) or []})
        if not f.get("continuado"):
            self.ficha["regras"].pop("prorrogacao", None)          # o art. 107 só deixa prorrogar por dez anos o que é contínuo
        if "parcelada" not in r or self._diz("entregas") == "entrega única":
            self.ficha["contradicoes"] = [c for c in self.ficha.get("contradicoes") or [] if c[0] != "a forma da entrega"]
        self.termo_disse = dict(self.ficha["regras"].get("participacao") or {})
        if not self.termo_disse and (p := next((p for p in self.leitura.paragrafos if re.search(r"(?:participacao|licitacao|disputa)[^.;]{0,60}nao (?:sera|e) exclusiv", simples(p.texto))), None)):
            self.termo_disse = {"valor": "ampla", "texto": p.texto, "parte": "0.0"}
        conta = self.participacao()
        self.outra_participacao = bool(self.termo_disse.get("valor")) and self.termo_disse["valor"] not in {p.regime for p in conta}
        self.limite_antigo = self._usa_o_limite_antigo(conta)
        if self.termo_disse and "sem_valor" not in {p.regime for p in conta}:          # os dois textos e a conferência leem a mesma resposta
            vale = next(x for x in ("cota", "exclusivo", "ampla") if x in {p.regime for p in conta})
            self.ficha["regras"]["participacao"] = {**self.termo_disse, "valor": vale, "origem": "Lei Complementar nº 123/2006, com o valor de cada item", "parte": str(self._parte() if vale == "cota" else 0.0)}
        for k in [k for k in self.ficha["regras"] if k.startswith("multa_")]:
            self.ficha["regras"].pop(k)
        self.multas_do_termo = sorted({m for p in self.leitura.paragrafos if p.n in set(b.get("multas") or []) for m in regras.POR_DIA.findall(simples(p.texto))})
        b["multas"] = []          # a multa é a do decreto do município, escrita no texto padrão

    def _usa_o_limite_antigo(self, conta: Sequence[regras.Participacao]) -> bool:
        """O termo abriu a compra a todos só porque o valor passava do limite de R$ 80.000,00, e o limite que vale no dia da publicação é outro."""
        so_pelo_valor = re.search(r"80\.000|(?:ultrapassa|supera|excede|superior a|acima d)[^.;]{0,40}(?:limite|valor|r\$)", simples(self.termo_disse.get("texto", "")))
        return self.termo_disse.get("valor") == "ampla" and bool(so_pelo_valor) and self.calendario.publicacao.year > 2026 and any(p.regime == "exclusivo" for p in conta)

    def linhas_dos_itens(self) -> list[dict[str, Any]]:
        """Os itens como a empresa disputa. O item com cota vira duas linhas, cada uma com a sua quantidade, porque cada cota tem julgamento próprio."""
        diz = {"exclusivo": "Só micro e pequena empresa", "cota": "Ampla", "ampla": "Ampla", "sem_valor": "Depende do valor estimado"}
        sai = []
        for i, p in zip(self.itens, self.participacao(), strict=True):
            preco = float(i["unitario"]) if i["unitario"] else None
            linhas = [(i["numero"], i["quantidade"], float(i["total"]) if i["total"] else None, diz[p.regime])]
            if p.reservada:
                resto = float(p.quantidade or 0) - p.reservada
                linhas = [(f"{i['numero']}, cota principal", resto, preco and preco * resto, "Ampla"), (f"{i['numero']}, cota reservada", p.reservada, preco and preco * p.reservada, diz["exclusivo"])]
            sai += [{**i, "numero": n, "quantos": regras.quantos(redator._quantidade(q), i["unidade"]) if q is not None else "", "preco": regras.preco(preco) if preco else "",
                     "soma": regras.reais(t) if t else "", "quem": quem} for n, q, t, quem in linhas]
        return sai

    def _fatos(self) -> dict[str, bool]:
        f = {**self.leitura.fatos, **{f"tem.{b}": bool(self.leitura.blocos.get(b)) for b in leitura_do_termo.BLOCOS}}
        criterio = simples((self.leitura.valores.get("criterio") or ("",))[0])
        f["global"] = bool(re.search(r"global|grupo", criterio))
        f["por_lote"] = not f["global"] and "lote" in criterio
        f["por_item"] = not f["global"] and not f["por_lote"]
        f[self.natureza] = True
        f["multa_propria"], f["outra_multa"] = True, any(m != "0,5" for m in self.multas_do_termo)
        f["sem_economica"], f["sem_tecnica"], f["por_escopo"] = bool(f.get("sem_economica")), bool(f.get("sem_tecnica")), not f.get("continuado")
        f["sigilo"] = False          # o preço sai na capa de todo edital que o sistema escreve
        f["tecnica_no_termo"] = not f["sem_tecnica"] and not f["tem.qualificacao_tecnica"]
        f["vigencia"] = "vigencia" in self.leitura.valores
        regimes = {p.regime for p in self.participacao()}
        f["cota"], f["exclusivo"], f["beneficio"] = "cota" in regimes, "exclusivo" in regimes, bool(regimes.intersection(("cota", "exclusivo")))
        f["sem_contrato"], f["prorrogavel"], f["regime_do_termo"] = bool(self._diz("instrumento")), bool(self._diz("prorrogacao")) and not self._diz("instrumento"), bool(self._diz("regime"))
        f["dedicacao"] = bool(f.get("dedicacao") or self._diz("repactuacao"))          # a mão de obra que o termo corrige pela convenção é repactuada nos dois textos
        f["planilha"] = bool(f.get("planilha") or f.get("dedicacao"))          # quem vende hora de gente mostra a conta dela
        total, ano = float((self.compra.get("precos") or {}).get("total") or 0), self.calendario.publicacao.year
        f["fala_em_sigilo"] = any(re.search(r"(?:pesquisa|orcamento|valores de referencia|precos)[^.;]{0,120}(?:sigil|restrit|acesso restrito)|(?:sigil|restrit|restring)[^.;]{0,120}(?:pesquisa de precos|orcamento|valores de referencia)", simples(p.texto)) for p in self.leitura.paragrafos)
        f["grande_vulto"] = total > GRANDE_VULTO
        limite = regras.valor_do_art_75_i(ano)[0]
        f["equipamento_sus"] = self.familia == "pregao_saude" and self.natureza == regras.BENS and total > limite / 2 and bool(_DO_SUS.search(simples(self._objeto())))      # o inciso II é metade do I
        return f

    def _objeto(self) -> str:
        return re.sub(r"(?i),?\s*(?:conforme|segundo|de acordo com)\s+(?:as\s+)?(?:condi|especifica|quantid|exig)[^.]*termo de refer[eê]ncia$", "", (self.leitura.valores.get("objeto") or ("",))[0]) or str(self.compra.get("titulo") or "").strip(" .")

    # --- os valores ------------------------------------------------------------------------------------------------------------------------------------
    def _campos(self) -> dict[str, str]:
        f, v, familia = self._fatos(), {k: x[0] for k, x in self.leitura.valores.items()}, FAMILIAS[self.familia]
        precos, entrega = self.compra.get("precos") or {}, self.compra.get("entrega") or {}
        alvo = "global" if f["global"] else "lote" if f["por_lote"] else "item"
        objeto, tudo = self._objeto(), simples(" ".join(p.texto for p in self.leitura.paragrafos))
        indice = _INDICE_DE_OBRA.search(self.antigo) if self.familia == "concorrencia_obras" else None
        participam = [str(self.compra.get("secretaria_nome") or self.compra.get("secretaria") or ""), *self.ficha["participantes"]]
        participam = list(dict.fromkeys(x for x in participam if x))
        designa = "a ser designado pela autoridade máxima da secretaria antes da assinatura, conforme o art. 8º do Decreto Municipal nº 847/2023"
        fechou = [a["feito_em"] for a in self.compra.get("andamentos") or [] if a.get("etapa") == "pesquisa-de-precos" and a.get("acao") == "aprovou"]
        pesquisados = sorted(str(i["pesquisado_em"]) for i in precos.get("itens") or [] if i.get("pesquisado_em"))
        base = precos.get("data_base") or "-".join(reversed(self._diz("data_base").split("/"))) or (fechou or pesquisados or [""])[-1]          # sem data no termo, vale o dia em que o setor de compras fechou a pesquisa de preços
        minusculo = objeto[:1].lower() + objeto[1:] if objeto[:2] != objeto[:2].upper() else objeto
        return {"objeto": minusculo, "o_objeto": regras.com_artigo(minusculo), "objeto_da_ata": regras.sem_o_registro(minusculo), "assina": "assinar a ata de registro de preços" if f["rp"] else "assinar o contrato",
                "quem_analisa": self._quem_analisa(), "forma_do_recebimento": "de forma sumária" if self.natureza == regras.BENS else "por termo detalhado", "quem_licita": familia["quem"], "plataforma": familia["plataforma"],
                "secretaria": str(self.compra.get("secretaria_nome") or self.compra.get("secretaria") or ""), "criterio": f"menor preço {'global' if f['global'] else 'por ' + alvo}",
                "preco_da_proposta": "menor valor global, com os valores unitários e totais dos itens" if f["global"] else f"menor valor unitário e total do {alvo}",
                "valor_total": regras.reais_por_extenso(float(precos["total"])) if precos.get("total") else "", "intervalo": regras.intervalo_entre_lances(self.itens if any(i["total"] for i in self.itens) or not f["global"] else [{"total": precos.get("total")}], "global" if f["global"] else "item"),
                "data_base": regras.por_extenso(date.fromisoformat(str(base)[:10])) if re.match(r"\d{4}-\d\d-\d\d", str(base)) else str(base), "indice": regras.IPCA,
                "indice_de_obra": indice.group(1).strip() if indice else "", "dotacao": str(self.compra.get("dotacao") or v.get("dotacao") or ""), "vigencia": v.get("vigencia") or "",
                "prazo_de_execucao": v.get("prazo_de_entrega") or "", "capacidade_instalada": v.get("capacidade_instalada") or "", "gestor": self._diz("gestor", "texto") or str(entrega.get("gestor") or "") or designa, "fiscal": self._diz("fiscal", "texto") or str(entrega.get("fiscal") or "") or designa,
                "garantia": self._diz("garantia_da_contratacao", "texto") or "até 5% do valor inicial do contrato, no percentual do Termo de Referência", "amostra": self._diz("amostra") or "no prazo e no lugar que o Termo de Referência marca",
                "pagamento": self._diz("pagamento") or "30 (trinta) dias, contados da apresentação da nota fiscal", "regime_de_execucao": self._diz("regime"),
                "tipo_da_prova": "se submeterá à prova de conceito" if re.search(r"prova de conceito", tudo) and not re.search(r"\bamostras?\b", tudo) else "se submeterá ao exame de conformidade" if "exame de conformidade" in tudo and not re.search(r"\bamostras?\b", tudo) else "apresentará a amostra",
                "impedimento": self._diz("impedimento") or "até 3 (três) anos", "inidoneidade": self._diz("inidoneidade") or "no mínimo 3 (três) e no máximo 6 (seis) anos",
                "participantes": f"{'Participam' if len(participam) > 1 else 'Participa'} a {', a '.join(participam[:-1]) + ' e a ' if len(participam) > 1 else ''}{participam[-1]}."}

    def _quem_analisa(self) -> str:
        """Quem analisa a amostra e onde ela é entregue, com as palavras do termo. O que ele não diz a empresa lê na convocação."""
        quem, onde = (self.do_termo.get(k, {}).get("trecho", "").strip(" .") for k in ("quem_avalia_a_amostra", "onde_entrega_a_amostra"))
        ditas = [x[:1].upper() + x[1:] + "." for x in dict.fromkeys((quem, onde)) if x]
        falta = " e ".join(nome for nome, x in (("o endereço da entrega", onde), ("quem fará a análise", quem)) if not x)
        return " ".join([*ditas, *([f"A convocação informará {falta}."] if falta else [])])

    def _pregoeiro(self) -> str:
        """Quem é do setor de compras, já sugerido: a pessoa que cuidou desta compra por último, ou a primeira do cadastro."""
        return next((str(x) for x in self.compra.get("setor_de_compras") or [] if x), "")

    def _blocos(self) -> dict[str, list[tuple[str, str]]]:
        """O que entra no lugar de cada bloco: a remissão ao item do termo, com os dados da ficha que o edital e o contrato dizem por extenso, e as multas, que se copiam inteiras."""
        l, sai, este = self.leitura, {}, "este Edital" if self.tipo == EDITAL else "o Edital"
        for b in leitura_do_termo.BLOCOS:
            base = NIVEL_DO_BLOCO[self.tipo].get(b, 2 if self.tipo == EDITAL else 1)
            itens = anexo.itens_do_bloco(self.termo, l.paragrafos, l.blocos.get(b) or [])
            if b in LISTAS_DO_TERMO:
                lista, frase = LISTAS_DO_TERMO[b]
                docs = self.do_termo.get(lista) or []
                sai[b] = [("2", frase.format(onde=anexo.nomear(itens) + ANEXO_DO[self.tipo] if itens else "do Termo de Referência" + ANEXO_DO[self.tipo])), *(("a", d["documento"][:1].upper() + d["documento"][1:] + (";" if n < len(docs) else ".")) for n, d in enumerate(docs, 1))] if docs else []
            elif b in REMISSOES:
                nivel, frase = REMISSOES[b]
                sai[b] = [(nivel if self.tipo == EDITAL else "1", frase.format(onde=anexo.nomear(itens) + ANEXO_DO[self.tipo], este=este))] if itens else []
            else:
                sai[b] = leitura_do_termo.linhas_do_bloco(l, b, base)
        if sai["execucao"]:
            sai["execucao"] += [("1", t) for t in ([f"O prazo é de {self._diz('prazo')}, contado como diz esse item."] if self._diz("prazo") else []) + self._uma_resposta_so()]
        if sai["pagamento"]:
            sai["pagamento"] += [("1", t) for t in ([f"O pagamento será feito em até {self._diz('pagamento')}."] if self._diz("pagamento") else []) + self._como_se_paga()]
        if sai["gestao"] and self.tipo == EDITAL:
            sai["gestao"] += [("2", f"{nome} do contrato: {self._campos()[papel]}.") for papel, nome in (("gestor", "Gestor"), ("fiscal", "Fiscal"))]
        if sai["qualificacao_tecnica"] and any(p.regime == "cota" for p in self.participacao()) and re.search(r"atestad[^.;]{0,300}\d ?%", simples(" ".join(p.texto for p in l.paragrafos))):
            sai["qualificacao_tecnica"].append(("2", "Para quem disputa a cota reservada, a quantidade mínima do atestado é calculada sobre a quantidade da cota."))
        if self.tipo == MINUTA:        # a minuta repete as multas que o texto padrão fixa no edital
            sai["multas"] = [("2", x.texto) for s in te.familia(self.familia) if s.chave == "sancoes" for x in s.linhas if (x.id or "").startswith("multa-") and te.vale(x.cond, self._fatos())]
        sai["participacao"] = regras.linhas_da_participacao(self.participacao(), self.calendario.publicacao, float(self._diz("participacao", "parte") or 0))
        if "motivo_do_art_49" in self.do_termo and self.natureza == regras.BENS:
            sai["participacao"].append(("2", f"Não há cota nem item exclusivo, pelo motivo do art. 49 da Lei Complementar nº 123/2006 que o Termo de Referência traz: “{self.do_termo['motivo_do_art_49']['trecho'].rstrip('.')}”."))
        if self.limite_antigo:
            sai["participacao"].append(("2", "Havendo divergência com o limite de valor citado no Termo de Referência, prevalece o desta cláusula."))
        elif self.outra_participacao:
            sai["participacao"].append(("2", "Havendo divergência com o Termo de Referência sobre quem participa, prevalece esta cláusula."))
        return sai

    def _uma_resposta_so(self) -> list[str]:
        """O termo que dá duas respostas para a mesma coisa: o edital diz qual vale. Vale o prazo que pesa menos para a empresa, porque a dúvida do texto não pode punir ninguém."""
        sai = []
        for o_que, respostas, _ in self.ficha["contradicoes"]:
            if o_que == "a forma da entrega":
                sai.append("Cada ordem de fornecimento é entregue de uma vez só. As ordens são emitidas conforme a necessidade, e é por elas que a entrega é parcelada.")
            else:
                prazo = respostas[-1] if "aviso" in o_que else respostas[0]          # vale o que pesa menos para a empresa
                sai.append(f"Para {o_que}, prevalece o prazo de {prazo.replace('uteis', 'úteis')}.")
        return sai

    def _como_se_paga(self) -> list[str]:
        """A conta do pagamento que o termo manda fazer, e o que falta nele quando deixa para o contrato dizer a parte de cada etapa."""
        sai = [self._diz("medicao", "texto")] if self._diz("medicao", "texto") else []
        if not self._etapas() and any(re.search(r"(?:contrato|edital)[^.;]{0,30}\b(?:atribui|fixa|defin|estabelec|indica)\w*[^.;]{0,30}etapa|parcela[^.;]{0,60}que o contrato", simples(p.texto)) for p in self.leitura.paragrafos):
            sai.append("O preço de cada unidade contratada é pago numa parcela só, depois do recebimento definitivo de todas as etapas dela. Etapa isolada não dá direito a pagamento.")
        return sai

    def _etapas(self) -> list[dict[str, Any]]:
        """Os quadros do termo que dizem a parte do preço de cada etapa."""
        return [q for p in self.termo_com_a_ficha for q in p.get("quadros") or [] if re.search(r"etapa|parcela", simples(" ".join(map(str, q["cabeca"])))) and any("%" in str(c) for linha in q["linhas"] for c in linha)]

    def _anota(self, onde: str, avisos: Sequence[dict[str, str]]) -> None:
        ja = self.corrigidos.setdefault(onde, [])
        ja += [a for a in avisos if a not in ja]

    def _do_termo_a_pessoa(self) -> list[dict[str, str]]:
        """O que o termo diz e a pessoa precisa saber: a decisão que não bate com a conta, e a obrigação com duas respostas."""
        sai = []
        nomes = {"exclusivo": "só micro e pequena empresa", "cota": "com cota reservada", "ampla": "ampla", "sem_valor": "sem valor estimado"}
        if self.outra_participacao and not self.limite_antigo:
            sai.append({"trecho": self.termo_disse["texto"][:500], "porque": f"Pelo valor e pela quantidade, a participação é {' e '.join(dict.fromkeys(nomes[p.regime] for p in self.participacao()))} (Lei Complementar nº 123/2006, arts. 48 e 49). O edital segue a lei."})
        if f"{', '.join(self.multas_do_termo)}" not in ("", "0,5"):
            sai.append({"trecho": f"O termo diz multa de {' e '.join(self.multas_do_termo)}% por dia de atraso.", "porque": regras.LETRA_DA_MULTA + " O edital segue o decreto."})
        if self.tipo == EDITAL and (quem := self._pregoeiro()):
            sai.append({"trecho": f"Pregoeiro(a): {quem}.", "porque": "O nome veio do cadastro do setor de compras. Se outra pessoa conduzir a disputa, troque na capa."})
        if aviso := regras.aviso_do_limite(self.calendario.publicacao):
            sai.append(aviso)
        for o_que, respostas, onde in self.ficha["contradicoes"]:
            sai.append({"trecho": f"O termo dá {len(respostas)} respostas para {o_que}: {' e '.join(respostas)} (seção {onde}).", "porque": "O edital diz qual vale: o prazo que pesa menos para a empresa."})
        if self.limite_antigo:
            sai.append({"trecho": self._diz("participacao", "texto")[:500], "porque": "O limite da compra só para micro e pequena empresa mudou em 01/01/2027 (Lei Complementar nº 238/2026), e o termo usa o antigo. O edital segue a lei do dia da publicação."})
        return sai

    # --- as partes que o programa escreve sozinho ----------------------------------------------------------------------------------------------------------
    def _capa(self, campos: Mapping[str, str]) -> tuple[str, list[dict[str, Any]]]:
        f, familia, c = self._fatos(), FAMILIAS[self.familia], self.calendario
        ja = {"pregoeiro": self._pregoeiro(), **{k: v for k, v in (self.compra.get("capa") or {}).items() if v}}
        num = {k: str(ja.get(k) or f"[FALTA: {nome if k != 'numero_da_disputa' else 'o número da ' + familia['disputa'].split()[0] if familia['disputa'].startswith('concorr') else nome}]") for k, nome in NUMEROS_DA_CAPA.items()}
        objeto = campos["objeto"] or f"[FALTA: {FALTAS['objeto']}]"
        texto = [f"EDITAL DE LICITAÇÃO Nº {num['numero_do_edital']}", f"PROCESSO LICITATÓRIO Nº {num['numero_do_processo']}", f"{familia['disputa'].upper()} Nº {num['numero_da_disputa']}",
                 f"Pregoeiro(a): {num['pregoeiro']}" if familia["disputa"].startswith("preg") else f"Agente de contratação: {num['pregoeiro']}", f"Objeto: {objeto}.",
                 f"A Prefeitura do Município de Contagem, Minas Gerais, com sede à Praça Presidente Tancredo Neves, número 200, Bairro Camilo Alves, inscrita no CNPJ número 18.715.508/0001-31, por meio da {familia['quem']}, "
                 f"torna pública a abertura, no dia {regras.por_extenso(c.disputa)}, às {regras.ABERTURA}, da licitação na modalidade {familia['disputa']}, do tipo menor preço"
                 + (", para registro de preços" if f["rp"] else "") + ", regida pela Lei Federal nº 14.133/2021, pela Lei Complementar nº 123/2006, pelo Decreto Municipal nº 973/2023"
                 + (", pelo Decreto Municipal nº 846/2023" if f["rp"] else "") + " e pelas demais condições fixadas neste Edital.",
                 "Se não houver expediente na data marcada, a sessão fica para o primeiro dia útil seguinte, no mesmo horário. A referência de tempo é o horário de Brasília."]
        resumo = [["Secretaria que pede", campos["secretaria"]], ["Critério de julgamento", campos["criterio"][:1].upper() + campos["criterio"][1:]], ["Modo de disputa", "Aberto"],
                  ["Tempo de disputa", "Dez minutos, com prorrogação automática quando houver lance nos últimos dois minutos"], ["Registro de preços", "Sim" if f["rp"] else "Não"],
                  ["Valor estimado", campos["valor_total"] or f"[FALTA: {FALTAS['valor_total']}]"], ["Intervalo mínimo entre os lances", campos["intervalo"] or f"[FALTA: {FALTAS['intervalo']}]"],
                  ["Plataforma da disputa", f"{familia['plataforma']} ({familia['site']})"], *regras.linhas_do_calendario(c)]
        if self._diz("prazo"):
            resumo.append(["Prazo de entrega", f"{self._diz('prazo')}, contados como diz o Termo de Referência, Anexo I"])
        if f["rp"]:
            resumo.append(["Órgãos que compram por esta ata", campos["participantes"].split(" ", 2)[2].rstrip(".")])
        if f["amostra"]:
            resumo.append(["Amostra", f"Exigida da primeira colocada, {campos['amostra']}"])
        if self.leitura.blocos.get("documentos_da_proposta"):
            resumo.append(["Documentos com a proposta readequada, só do primeiro colocado", ", ".join(d["documento"] for d in self.do_termo["proposta"])])
        if f["garantia_exigida"]:
            resumo.append(["Garantia da contratação", campos["garantia"][:1].upper() + campos["garantia"][1:]])
        itens = [[i["numero"], i["texto"], i["quantos"], i["preco"], i["soma"], i["quem"]] for i in self.linhas_dos_itens()]
        quadros = [{"titulo": "Resumo da licitação", "cabeca": ["O que é", "Neste edital"], "linhas": resumo}]
        if itens:
            quadros.append({"titulo": "Itens e participação", "cabeca": ["Item", "Descrição", "Quantidade", "Preço estimado", "Total estimado", "Participação"], "linhas": itens})
        return "\n\n".join(texto), quadros

    def _anexos(self) -> str:
        nomes = ["Anexo I: Termo de Referência, aprovado nesta mesma compra e transcrito inteiro neste Edital", "Anexo II: modelo de proposta comercial", "Anexo III: declaração unificada", "Anexo IV: declaração do porte da empresa",
                 "Anexo V: " + ("minuta da ata de registro de preços. A minuta do contrato não se aplica, porque a nota de empenho substitui o contrato (art. 95 da Lei nº 14.133/2021)" if self.leitura.fatos["rp"] and self._diz("instrumento") else "minuta do contrato" + (" e da ata de registro de preços" if self.leitura.fatos["rp"] else ""))]
        if self.familia == "concorrencia_obras":
            nomes = ["Anexo I: Projeto Básico e projetos de engenharia, aprovados nesta mesma compra", "Anexo II: planilha orçamentária e demais planilhas do projeto", "Anexo III: proposta de desconto e preço", "Anexo IV: minuta do contrato"]
        return "Fazem parte deste Edital, como se nele estivessem escritos:\n\n" + "\n\n".join("- " + n + "." for n in nomes)

    def _tabela_dos_precos(self, com_marca: bool) -> list[dict[str, Any]]:
        """A tabela que a empresa preenche na proposta e que o contrato repete com o preço dela. Marca só se pede de bem."""
        if not self.itens:
            return []
        marca = ["Marca e fabricante"] if com_marca and self.natureza == regras.BENS else []
        return [{"titulo": "Itens do contrato", "cabeca": ["Item", "Descrição", "Quantidade", *marca, "Preço unitário", "Total"],
                 "linhas": [[i["numero"], i["texto"], i["quantos"], *("________________" for _ in marca), "R$ ________", "R$ ________"] for i in self.linhas_dos_itens()]}]

    def montar(self) -> dict[str, tuple[str, list[dict[str, Any]], list[tuple[str, bool]]]]:
        """{chave: (texto, quadros, parágrafos com a marca de texto padrão)}. A ordem da parte é o número da seção."""
        if self.nao_faz:
            frase, falta = self.nao_faz
            linhas = [frase, f"[FALTA: {falta}, no modelo da prefeitura]"]
            return {FORA_DO_PREGAO: ("\n\n".join(linhas), [], [(t, True) for t in linhas])}
        fatos, campos, blocos = self._fatos(), self._campos(), self._blocos()
        sai: dict[str, tuple[str, list[dict[str, Any]], list[tuple[str, bool]]]] = {}

        def entra(nome: str, primeira: int) -> int:
            prontas = te.montar(nome, fatos, campos, blocos, faltas=FALTAS, primeira=primeira)
            for p in prontas:
                sai[p.chave] = (p.texto, [], p.linhas)
                self._anota(p.chave, p.corrigidas)
            return primeira + len(prontas)
        if self.tipo == MINUTA:
            proxima = 1
            for nome in self._anexos_do_contrato(fatos["rp"]):
                proxima = entra(nome, proxima)
            for chave, titulo in (("objeto", "Itens do contrato"), ("ata_partes", "Preços registrados")):
                if chave in sai:
                    sai[chave] = (sai[chave][0], [q | {"titulo": titulo} for q in self._tabela_dos_precos(True)], sai[chave][2])
            if self._etapas() and "medicao_e_pagamento" in sai:
                sai["medicao_e_pagamento"] = (sai["medicao_e_pagamento"][0], self._etapas(), sai["medicao_e_pagamento"][2])
            return sai
        texto, quadros = self._capa(campos)
        sai[CAPA] = (texto, quadros, [(t, False) for t in texto.split("\n\n")])
        entra(self.familia, 2)
        fecho = "Contagem, na data da assinatura eletrônica.\n\nAutoridade competente, em conformidade com o art. 6º da Lei Federal nº 14.133/2021: ________________\n\nCiente do(a) Pregoeiro(a) designado(a) para a condução do certame, conforme o Decreto Municipal nº 847/2023 e o art. 8º da Lei Federal nº 14.133/2021: ________________"
        sai[FECHO] = (fecho, [], [(t, True) for t in fecho.split("\n\n")])
        sai[TERMO] = (self._anexos(), [], [(t, True) for t in self._anexos().split("\n\n")])
        if self.familia != "concorrencia_obras":
            entra("anexos_pregao", 1)
            sai["anexo_modelo_de_proposta"] = (sai["anexo_modelo_de_proposta"][0], self._tabela_dos_precos(True), sai["anexo_modelo_de_proposta"][2])
        for chave, _, do_termo, quadros in anexo.partes(self.termo):
            sai[chave] = (do_termo, quadros, [(do_termo, False)])
        return sai

    # --- a rodada ----------------------------------------------------------------------------------------------------------------------------------------
    def perguntar(self, entrada: str, tarefa: str, sistema: str) -> str:
        """Uma chamada ao modelo. O que passa sozinho espera e tenta de novo, enquanto houver tempo."""
        espera = 2.0
        while True:
            try:
                r = self.escritor.escrever(sistema, entrada, tarefa=tarefa)
            except redator.ServicoForaDoAr as erro:
                self.quedas += 1
                self.anotar(tarefa, None, str(erro))
                pausa = min(erro.espera or espera, 30.0)
                if self.resta() < pausa + 60:
                    raise
                self.dormir(pausa)
                espera *= 2
                continue
            self.chamadas += 1
            self.anotar(tarefa, r, None)
            return r.texto

    def escrever(self, ja_prontas: Mapping[int, Mapping[str, Any]] | None = None) -> dict[str, Any]:
        """Escreve toda parte que não está pronta e devolve o resumo. `ja_prontas` é o que o banco tem, por ordem."""
        for p in self.partes:
            feita = (ja_prontas or {}).get(p.ordem)
            if feita and feita.get("estado") == "pronta" and feita.get("chave") == p.chave:
                p.texto, p.quadros, p.avisos, p.estado = feita.get("texto") or "", list(feita.get("quadros") or []), list(feita.get("avisos") or []), "pronta"
                p.exigencias = list(feita.get("exigencias") or [])
        faltam = [p for p in self.partes if p.estado != "pronta"]
        if faltam and not self.nao_faz and self.escritor is not None and self.leitura.paragrafos:
            for p in faltam:
                p.estado = "escrevendo"
            self.do_termo = regras_do_termo.perguntar(self.leitura.paragrafos, self.perguntar, self._linhas_das_tabelas())
            buracos = self.leitura.faltam()
            if buracos:
                leitura_do_termo.completar(self.leitura, self.perguntar(leitura_do_termo.pedido(self.leitura, buracos), "edital_le", leitura_do_termo.INSTRUCOES), buracos)
            self._le_a_ficha()
        prontas = self.montar()
        self.padrao = {k: [x for x in v[2]] for k, v in prontas.items()}
        for p in faltam:
            p.texto, p.quadros, _ = prontas[p.chave]
        so_dela = confere.Origem(self.termo_com_a_ficha, self.compra, self.antigo, self.familia, self.hoje.year)
        achados = {p.ordem: [] if p.chave.startswith(anexo.PREFIXO) else so_dela.limpar(p, {t for t, padrao in prontas[p.chave][2] if padrao}) for p in faltam}
        divergem = [] if self.nao_faz else confere.comparar_os_tres(self.ficha, self.tipo, self.partes, self.outro, self.itens, self.termo, self.leitura) + entre_documentos.no_edital(self.acima, self.participacao(), self.termo)
        if not self.nao_faz:
            self._anota(self.partes[0].chave, self._do_termo_a_pessoa())
            self._segura(divergem, faltam)
        for p in faltam:
            achados[p.ordem] += [a for b in (p.chave, *BLOCO_DA_PARTE.get(p.chave, ())) for a in self.corrigidos.get(b, [])]
        lei, sem_lugar = ([], []) if self.nao_faz else confere.conferir_a_lei(self.tipo, self.familia, self.partes, self._fatos(), self.natureza)
        if self.tipo == MINUTA and self.partes[0].chave.startswith("ata"):
            sem_lugar = []                    # sem termo de contrato (art. 95), as cláusulas do art. 92 estão no edital e no termo, e a ata não as repete
        por: dict[int, list[dict[str, Any]]] = {}
        for e in lei:
            por.setdefault(e["onde"]["ordem"], []).append({k: e[k] for k in ("id", "texto", "fonte")})
        for p in faltam:
            p.avisos, p.exigencias, p.estado = achados[p.ordem], por.get(p.ordem, []), "pronta"
            self.gravar(p, p.exigencias)
        problemas = [] if self.nao_faz else self._procura_os_27()
        corpo = [p for p in self.partes if not p.chave.startswith(anexo.PREFIXO)]          # o campo que falta no anexo é do termo, e se preenche lá
        campos = [c for p in corpo for c in FALTA.findall(p.texto + " ".join(str(c) for q in p.quadros for l in q["linhas"] for c in l))]
        return {"partes": len(self.partes), "escritas": len(faltam), "chamadas": self.chamadas, "quedas": self.quedas, "cumpridas": lei, "sem_lugar": sem_lugar, "divergem": divergem, "reprovado": bool(divergem), "quebras": confere.quebras(corpo),
                "nao_faz": self.nao_faz[0] if self.nao_faz else None, "problemas": problemas,
                "corrigidos": sum(len(p.avisos) for p in self.partes), "faltas": len(campos), "campos": campos, "padrao": self.quanto_e_padrao()}

    def _procura_os_27(self) -> list[dict[str, Any]]:
        """Os 27 problemas da leitura feita por gente, procurados neste documento pronto (contato/problemas_do_edital.py)."""
        meu, outro = [{"chave": p.chave, "titulo": p.titulo, "texto": p.texto, "quadros": p.quadros} for p in self.partes], list(self.outro)
        doc = problemas_do_edital.das_partes(meu, outro, self.compra, anexo.PREFIXO) if self.tipo == EDITAL else problemas_do_edital.das_partes(outro, meu, self.compra, anexo.PREFIXO)
        lugares = (problemas_do_edital.CORPO, problemas_do_edital.TERMO) if self.tipo == EDITAL else (problemas_do_edital.MINUTA,)
        return [a.dados() for a in problemas_do_edital.procurar(doc) if a.onde in lugares]

    def _segura(self, divergem: Sequence[Mapping[str, str]], faltam: Sequence[redator.Parte]) -> None:
        """O que ainda diverge vira um campo no texto, com os dois trechos. O campo segura o envio até alguém acertar. No edital ele fica na capa, e segura só a publicação."""
        onde = self.partes[0] if self.tipo == EDITAL else self.partes[-1]
        if onde not in faltam:
            return
        for d in divergem:
            lados = " e ".join(f"{ {'termo': 'o termo', EDITAL: 'o edital', MINUTA: 'a minuta', 'pedido': 'o pedido'}.get(k, k)} diz {str(v)[:160]}" for k, v in d.items() if k not in ("o_que", "entre"))
            onde.texto += f"\n\n[FALTA: acertar {d['o_que']}, porque {re.sub(r'[][]', '', lados)}]"

    def quanto_e_padrao(self) -> float:
        """A parte das letras que veio do texto padrão da prefeitura, sem os campos. O resto veio do termo, dos preços ou de uma regra."""
        linhas = [x for v in self.padrao.values() for x in v]
        return sum(len(t) for t, padrao in linhas if padrao) / max(1, sum(len(t) for t, _ in linhas))
