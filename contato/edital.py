"""O edital e a minuta do contrato, montados a partir do termo de referência aprovado, dos preços e do pedido.

Para que serve: o setor de compras aperta um botão e recebe os dois textos prontos. Entrada: a compra (compra.ler), as partes do termo (documento.ler) e quem faz a chamada do modelo.
O que acontece: 1- contato/leitura_do_termo.py acha no termo o que é copiado e o que é preenchido, e o modelo só aponta o que o programa não achou; 2- contato/regras_do_edital.py
calcula a data da disputa, a participação da micro empresa e o intervalo dos lances; 3- o texto padrão da secretaria é preenchido e numerado (contato/texto_do_edital.py);
4- contato/edital_conferencia.py confere a lei, o que não pode vir de outra compra e se os dois textos dizem a mesma coisa; 5- cada parte é gravada assim que fica pronta.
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

from contato import edital_conferencia as confere
from contato import leitura_do_termo, modelo, quebras_do_texto, redator
from contato import regras_do_edital as regras
from contato import texto_do_edital as te
from contato.redator_conferencia import FALTA, simples

EDITAL, MINUTA = "edital", "minuta_do_contrato"
redator.DAS_TAREFAS.setdefault("edital_le", (modelo.HAIKU, "low"))        # a única chamada: aponta onde o termo diz cada coisa, e não escreve nada
NOMES = {EDITAL: ("edital", "Redator do edital"), MINUTA: ("minuta do contrato", "Redator da minuta do contrato")}
CAPA, FECHO, TERMO = "capa", "assinaturas", "anexo_termo_de_referencia"
NUMEROS_DA_CAPA = {"numero_do_edital": "o número do edital", "numero_do_processo": "o número do processo", "numero_da_disputa": "o número do pregão", "pregoeiro": "o nome do pregoeiro"}
FAMILIAS = {"pregao_licitacao": {"quem": "Secretaria Municipal de Licitação e Contratos", "plataforma": "Licitar Digital", "site": "https://licitar.digital/", "disputa": "pregão eletrônico"},
            "pregao_saude": {"quem": "Secretaria Municipal de Saúde", "plataforma": "Portal de Compras Públicas", "site": "https://www.portaldecompraspublicas.com.br/", "disputa": "pregão eletrônico"},
            "concorrencia_obras": {"quem": "Secretaria Municipal de Obras e Serviços Urbanos", "plataforma": "Portal de Compras Públicas", "site": "https://www.portaldecompraspublicas.com.br/",
                                   "disputa": "concorrência eletrônica"}}
REMETE_AO_TERMO = {"pregao_saude": ("obrigacoes_do_contratante", "obrigacoes_do_contratado", "execucao", "garantia", "gestao")}      # o edital da Saúde cita o termo em vez de copiar
COM_MULTA_PROPRIA = ("pregao_saude", "concorrencia_obras")
NIVEL_DO_BLOCO = {EDITAL: {"execucao": 1, "pagamento": 1, "garantia": 1, "gestao": 1, "multas": 3}, MINUTA: {"multas": 2}}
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
                    "unitario": p.get("unitario"), "total": p.get("total")})
    return sai


def _sem_pedaco(linhas: Sequence[tuple[str, str]], no_lugar: str) -> list[tuple[str, str]]:
    """As linhas que vieram do termo, com os restos de tabela trocados por uma linha só, que diz onde o quadro está inteiro."""
    ruins = {n for n, _ in quebras_do_texto.achar([m + t for m, (_, t) in zip(te.numerar(1, [n for n, _ in linhas]), linhas, strict=True)], com_quadro=True)}
    return [(nivel, no_lugar if n in ruins else t) for n, (nivel, t) in enumerate(linhas, 1) if n not in ruins or n - 1 not in ruins]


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
    hoje: date = field(default_factory=date.today)
    resta: Callable[[], float] = lambda: 1e9
    dormir: Callable[[float], None] = time.sleep
    anotar: Callable[[str, redator.Resposta | None, str | None], None] = lambda tarefa, resposta, erro: None
    chamadas: int = 0
    quedas: int = 0

    def __post_init__(self) -> None:
        self.familia = familia_da_compra(self.compra)
        self.natureza = natureza(self.compra)
        self.leitura = leitura_do_termo.pelo_programa(self.termo, self.compra)
        self.itens = itens_com_valor(self.compra)
        self.calendario = regras.calendario(self.hoje, self.natureza)
        self.nao_faz = o_que_nao_faz(self.tipo, self.compra, self.leitura, self.antigo)
        self.partes = [redator.Parte(n, chave, titulo) for n, (chave, titulo) in enumerate(self._plano(), 1)]

    # --- a estrutura, que sai antes de qualquer chamada -------------------------------------------------------------------------------------------------
    def _plano(self) -> list[tuple[str, str]]:
        rp = self.leitura.fatos["rp"]
        if self.nao_faz:
            return [(FORA_DO_PREGAO, "O que o sistema faz nesta compra")]
        if self.tipo == MINUTA:
            nomes = [(s.chave, s.titulo) for s in te.familia("minuta_pregao")]
            return nomes + ([(s.chave, s.titulo) for s in te.familia("ata_pregao")] if rp else [])
        corpo = [(s.chave, s.titulo) for s in te.familia(self.familia) if te.vale(s.cond, self._fatos())]
        anexos = [(TERMO, "Anexos do edital")] + ([(s.chave, s.titulo) for s in te.familia("anexos_pregao")] if self.familia != "concorrencia_obras" else [])
        return [(CAPA, "Capa e resumo da licitação"), *corpo, (FECHO, "Data e assinaturas"), *anexos]

    def _fatos(self) -> dict[str, bool]:
        f = {**self.leitura.fatos, **{f"tem.{b}": bool(self.leitura.blocos.get(b)) for b in leitura_do_termo.BLOCOS}}
        criterio = simples((self.leitura.valores.get("criterio") or ("",))[0])
        f["global"] = bool(re.search(r"global|grupo", criterio))
        f["por_lote"] = not f["global"] and "lote" in criterio
        f["por_item"] = not f["global"] and not f["por_lote"]
        f[self.natureza] = True
        f["multa_propria"] = self.familia in COM_MULTA_PROPRIA
        f["vigencia"] = "vigencia" in self.leitura.valores
        f["cota"] = any(p.regime == "cota" for p in regras.participacao(self.itens, self.natureza, self.calendario.publicacao))
        total, ano = float((self.compra.get("precos") or {}).get("total") or 0), self.calendario.publicacao.year
        f["grande_vulto"] = total > GRANDE_VULTO
        limite, _ = regras.DO_ART_75_I[max(a for a in regras.DO_ART_75_I if a <= ano)]
        f["equipamento_sus"] = self.familia == "pregao_saude" and self.natureza == regras.BENS and total > limite / 2 and bool(_DO_SUS.search(simples(self._objeto())))      # o inciso II é metade do I
        return f

    def _objeto(self) -> str:
        return (self.leitura.valores.get("objeto") or ("",))[0] or str(self.compra.get("titulo") or "").strip(" .")

    # --- os valores ------------------------------------------------------------------------------------------------------------------------------------
    def _campos(self) -> dict[str, str]:
        f, v, familia = self._fatos(), {k: x[0] for k, x in self.leitura.valores.items()}, FAMILIAS[self.familia]
        precos, entrega = self.compra.get("precos") or {}, self.compra.get("entrega") or {}
        alvo = "global" if f["global"] else "lote" if f["por_lote"] else "item"
        objeto = self._objeto()
        indice = _INDICE_DE_OBRA.search(self.antigo) if self.familia == "concorrencia_obras" else None
        fechou = [a["feito_em"] for a in self.compra.get("andamentos") or [] if a.get("etapa") == "pesquisa-de-precos" and a.get("acao") == "aprovou"]
        base = precos.get("data_base") or (fechou[-1] if fechou else "")          # sem data própria, vale o dia em que o setor de compras fechou a pesquisa de preços
        return {"objeto": objeto[:1].lower() + objeto[1:] if objeto[:2] != objeto[:2].upper() else objeto, "quem_licita": familia["quem"], "plataforma": familia["plataforma"],
                "secretaria": str(self.compra.get("secretaria_nome") or self.compra.get("secretaria") or ""), "criterio": f"menor preço {'global' if f['global'] else 'por ' + alvo}",
                "preco_da_proposta": "menor valor global, com os valores unitários e totais dos itens" if f["global"] else f"menor valor unitário e total do {alvo}",
                "valor_total": regras.reais_por_extenso(float(precos["total"])) if precos.get("total") else "", "intervalo": regras.intervalo_entre_lances(self.itens, "global" if f["global"] else "item"),
                "data_base": regras.por_extenso(date.fromisoformat(str(base)[:10])) if re.match(r"\d{4}-\d\d-\d\d", str(base)) else str(base), "indice": regras.IPCA,
                "indice_de_obra": indice.group(1).strip() if indice else "", "dotacao": str(self.compra.get("dotacao") or v.get("dotacao") or ""), "vigencia": v.get("vigencia") or "",
                "prazo_de_execucao": v.get("prazo_de_entrega") or "", "capacidade_instalada": v.get("capacidade_instalada") or "", "gestor": entrega.get("gestor") or "", "fiscal": entrega.get("fiscal") or ""}

    def _blocos(self) -> dict[str, list[tuple[str, str]]]:
        titulos = {b: next((p.titulo for p in self.leitura.paragrafos if p.n in ns), "") for b, ns in self.leitura.blocos.items() if ns}
        sai = {}
        for b in leitura_do_termo.BLOCOS:
            base = NIVEL_DO_BLOCO[self.tipo].get(b, 2 if self.tipo == EDITAL else 1)
            linhas = leitura_do_termo.linhas_do_bloco(self.leitura, b, base)
            onde = f"a seção “{titulos.get(b, '')}” do Termo de Referência" + (", Anexo I deste Edital" if self.tipo == EDITAL else "")
            if linhas and self.tipo == EDITAL and b in REMETE_AO_TERMO.get(self.familia, ()):
                linhas = [(str(base), f"Conforme {onde}.")]
            sai[b] = _sem_pedaco(linhas, f"Aqui vale o quadro que está n{onde}.")
        if self.tipo == MINUTA and self.familia in COM_MULTA_PROPRIA:        # a minuta repete as multas que o texto padrão da secretaria fixa no edital
            sai["multas"] = [("2", x.texto) for s in te.familia(self.familia) if s.chave == "sancoes" for x in s.linhas if confere.fixa_multa(x.texto)]
        sai["participacao"] = regras.linhas_da_participacao(regras.participacao(self.itens, self.natureza, self.calendario.publicacao), self.calendario.publicacao)
        return sai

    # --- as partes que o programa escreve sozinho ----------------------------------------------------------------------------------------------------------
    def _capa(self, campos: Mapping[str, str]) -> tuple[str, list[dict[str, Any]]]:
        f, familia, c = self._fatos(), FAMILIAS[self.familia], self.calendario
        ja = self.compra.get("capa") or {}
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
        ps = regras.participacao(self.itens, self.natureza, c.publicacao)
        diz = {"exclusivo": "Só micro e pequena empresa", "cota": "Ampla, com cota de até 25% para micro e pequena empresa", "ampla": "Ampla", "sem_valor": "Depende do valor estimado"}
        itens = [[i["numero"], i["texto"], f"{redator._quantidade(i['quantidade'])} {i['unidade']}" if i["quantidade"] is not None else "", regras.reais(float(i["unitario"])) if i["unitario"] else "",
                  regras.reais(float(i["total"])) if i["total"] else "", diz[p.regime] + (f": {redator._quantidade(p.reservada)} reservadas" if p.reservada else "")] for i, p in zip(self.itens, ps, strict=True)]
        quadros = [{"titulo": "Resumo da licitação", "cabeca": ["O que é", "Neste edital"], "linhas": resumo}]
        if itens:
            quadros.append({"titulo": "Itens e participação", "cabeca": ["Item", "Descrição", "Quantidade", "Preço estimado", "Total estimado", "Participação"], "linhas": itens})
        return "\n\n".join(texto), quadros

    def _anexos(self) -> str:
        nomes = ["Anexo I: Termo de Referência, aprovado nesta mesma compra", "Anexo II: modelo de proposta comercial", "Anexo III: declaração unificada", "Anexo IV: declaração do porte da empresa",
                 "Anexo V: minuta do contrato" + (" e da ata de registro de preços" if self.leitura.fatos["rp"] else "")]
        if self.familia == "concorrencia_obras":
            nomes = ["Anexo I: Projeto Básico e projetos de engenharia, aprovados nesta mesma compra", "Anexo II: planilha orçamentária e demais planilhas do projeto", "Anexo III: proposta de desconto e preço", "Anexo IV: minuta do contrato"]
        return "Fazem parte deste Edital, como se nele estivessem escritos:\n\n" + "\n\n".join("- " + n + "." for n in nomes)

    def _tabela_do_contrato(self) -> list[dict[str, Any]]:
        return [{"titulo": "Itens do contrato", "cabeca": ["Item", "Descrição", "Quantidade", "Preço unitário", "Total"],
                 "linhas": [[i["numero"], i["texto"], f"{redator._quantidade(i['quantidade'])} {i['unidade']}" if i["quantidade"] is not None else "", "R$ ________", "R$ ________"] for i in self.itens]}] if self.itens else []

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
            return primeira + len(prontas)
        if self.tipo == MINUTA:
            proxima = entra("minuta_pregao", 1)
            if fatos["rp"]:
                entra("ata_pregao", proxima)
            sai["objeto"] = (sai["objeto"][0], self._tabela_do_contrato(), sai["objeto"][2])
            return sai
        texto, quadros = self._capa(campos)
        sai[CAPA] = (texto, quadros, [(t, False) for t in texto.split("\n\n")])
        entra(self.familia, 2)
        fecho = "Contagem, na data da assinatura eletrônica.\n\nAutoridade competente, em conformidade com o art. 6º da Lei Federal nº 14.133/2021: ________________\n\nCiente do(a) Pregoeiro(a) designado(a) para a condução do certame, conforme o Decreto Municipal nº 847/2023 e o art. 8º da Lei Federal nº 14.133/2021: ________________"
        sai[FECHO] = (fecho, [], [(t, True) for t in fecho.split("\n\n")])
        sai[TERMO] = (self._anexos(), [], [(t, True) for t in self._anexos().split("\n\n")])
        if self.familia != "concorrencia_obras":
            entra("anexos_pregao", 1)
            sai["anexo_modelo_de_proposta"] = (sai["anexo_modelo_de_proposta"][0], self._tabela_do_contrato(), sai["anexo_modelo_de_proposta"][2])
        for chave, bloco in (("execucao", "execucao"), ("medicao_e_pagamento", "pagamento")):
            if chave in sai and bloco not in REMETE_AO_TERMO.get(self.familia, ()):
                sai[chave] = (sai[chave][0], self.leitura.quadros.get(bloco) or [], sai[chave][2])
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
        if faltam and not self.nao_faz and (buracos := self.leitura.faltam()) and self.escritor is not None and self.leitura.paragrafos:
            for p in faltam:
                p.estado = "escrevendo"
            leitura_do_termo.completar(self.leitura, self.perguntar(leitura_do_termo.pedido(self.leitura, buracos), "edital_le", leitura_do_termo.INSTRUCOES), buracos)
        prontas = self.montar()
        self.padrao = {k: [x for x in v[2]] for k, v in prontas.items()}
        for p in faltam:
            p.texto, p.quadros, _ = prontas[p.chave]
        so_dela = confere.Origem(self.termo, self.compra, self.antigo, self.familia, self.hoje.year)
        achados = {p.ordem: so_dela.limpar(p, {t for t, padrao in prontas[p.chave][2] if padrao}) for p in faltam}
        lei, sem_lugar = ([], []) if self.nao_faz else confere.conferir_a_lei(self.tipo, self.familia, self.partes, self._fatos(), self.natureza)
        por: dict[int, list[dict[str, Any]]] = {}
        for e in lei:
            por.setdefault(e["onde"]["ordem"], []).append({k: e[k] for k in ("id", "texto", "fonte")})
        for p in faltam:
            p.avisos, p.exigencias, p.estado = achados[p.ordem], por.get(p.ordem, []), "pronta"
            self.gravar(p, p.exigencias)
        divergem = [] if self.nao_faz else confere.comparar({self.tipo: [p.dados() | {"quadros": p.quadros} for p in self.partes], "outro": list(self.outro)}) if self.outro else []
        campos = [c for p in self.partes for c in FALTA.findall(p.texto + " ".join(str(c) for q in p.quadros for l in q["linhas"] for c in l))]
        return {"partes": len(self.partes), "escritas": len(faltam), "chamadas": self.chamadas, "quedas": self.quedas, "cumpridas": lei, "sem_lugar": sem_lugar, "divergem": divergem, "quebras": confere.quebras(self.partes),
                "nao_faz": self.nao_faz[0] if self.nao_faz else None,
                "corrigidos": sum(len(p.avisos) for p in self.partes), "faltas": len(campos), "campos": campos, "padrao": self.quanto_e_padrao()}

    def quanto_e_padrao(self) -> float:
        """A parte das letras que veio do texto padrão da prefeitura, sem os campos. O resto veio do termo, dos preços ou de uma regra."""
        linhas = [x for v in self.padrao.values() for x in v]
        return sum(len(t) for t, padrao in linhas if padrao) / max(1, sum(len(t) for t, _ in linhas))
