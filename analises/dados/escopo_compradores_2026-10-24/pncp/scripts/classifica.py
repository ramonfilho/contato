#!/usr/bin/env python3
"""Regras de classificacao da tarefa 03 (quem compra no PNCP), 24/10/2026.
produto(desc) devolve os grupos de produto que o objeto da compra descreve, so pelo texto do objeto.
comprador(item, receita) devolve o tipo de comprador pelo CNPJ: municipal pelo cadastro da Receita
(regras de orgaos_contagem.py, com subdivisao mais fina), e estadual, federal ou outro pela esfera e
pelo poder que o PNCP devolve, mais o nome.
"""
import re, unicodedata, sys
sys.path.insert(0, "/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados/sistemas/cnpj")
import orgaos_contagem as oc


def conserta(s):
    s = s or ""
    if "Ã" in s:
        try:
            s = s.encode("latin1").decode("utf8")
        except Exception:
            pass
    return s


def nz(s):
    s = conserta(s)
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower().split())


SOFT = r"sistema|software|plataforma|licenc|solucao|aplicativo|\bapp\b|saas|nuvem|web\b|digital|locacao de (uso|sistema|software|licen)|servico[s]? de (tecnologia|ti)\b|ferramenta"
TREINO = re.compile(r"\binscric|\bcursos?\b|seminario|congresso|masterclass|imersao|palestra|workshop|capacitacao de (servidores|gestores|agentes)|participacao (de|em|no|na)|forum\b|simposio|encontro (nacional|estadual|mineiro)")
VISAO = re.compile(r"camera|videomonitoramento|cftv|leitura (automatica )?de placa|\blpr\b|reconhecimento facial|cerco eletronico|drone|radar|visao computacional|imagem|raio-?x|mamografia|tomografia|cerebral|laudo")
EDU = re.compile(r"robotica|kit[s]? (educacion|pedagog|didatic)|material (didatico|pedagogico|escolar)|mobiliario|lousa|tela interativa|laboratorio (maker|de robotica)|chromebook|tablet|notebook|computador")

G = {
    "G1_atendimento_chatbot_whatsapp": re.compile(
        r"chat ?bot|assistente virtual|atendente virtual|atendimento virtual|agente virtual|agente[s]? de (ia|inteligencia)|robo de atendimento|"
        r"(atendimento|autoatendimento|comunicacao|mensage\w*|canal|central)\W+(\w+\W+){0,8}whats ?app|whats ?app\W+(\w+\W+){0,8}(atendimento|chat|api|business|mensage\w*|automati\w*)|"
        r"api oficial do whats|whats ?app business|atendimento automatizado|atendimento automatico|omni ?channel|omnicanal|multicanal de atendimento|"
        r"autoatendimento\W+(\w+\W+){0,6}(whats|chat|virtual|digital|online|web|portal|aplicativo)"),
    "G2_central_voz_ura": re.compile(
        r"\bura\b(?=.*(telefon|pabx|voip|ramal|call|voz|0800|atendimento))|unidade de resposta audivel|(central|atendimento|servico) telefonic\w*\W+(\w+\W+){0,10}(inteligencia artificial|\bia\b|virtual|automati\w*|ura\b)|"
        r"call ?cent(er|re)|contact ?cent(er|re)|central de atendimento ao (cidadao|usuario|contribuinte)|voz\W+(\w+\W+){0,6}inteligencia artificial"),
    "G3_ouvidoria_esic_satisfacao": re.compile(
        r"ouvidoria|\be-? ?sic\b|servico de informacao ao cidadao|lei de acesso a informacao|pesquisa[s]? de satisfacao|carta de servicos|avaliacao de satisfacao"),
    "G4_agendamento_lembrete": re.compile(
        r"(agendamento|marcacao|confirmacao|lembrete|notificac\w*|aviso\w*)s?\W+(\w+\W+){0,4}(consulta|exame|paciente|cirurgia|procedimento)|absenteismo|no-? ?show|"
        r"(sms|mensage\w*|whats ?app|notificac\w*)\W+(\w+\W+){0,10}(paciente|consulta|exame|ubs|usuarios? do sus)|"
        r"sistema de agendamento|agendamento (online|eletronico|digital|web|virtual|de atendimento|de servicos)"),
    "G5_transcricao_ata": re.compile(
        r"transcri\w*\W+(\w+\W+){0,8}(sess\w*|audio|atas?\b|reuni\w*|audienc\w*|fala|voz|video|gravac\w*)|(sess\w*|audio|reuni\w*|audienc\w*|gravac\w*)\W+(\w+\W+){0,8}transcri|"
        r"degravac|taquigraf|estenotip|ata[s]? (eletronica|automatizada|automatica|digital)|elaboracao (automatica |automatizada )?de atas|redacao de atas|legislativ\w*\W+(\w+\W+){0,6}inteligencia artificial"),
    "G6_protocolo_processo_digital": re.compile(
        r"protocolo[s]? (eletronico|digital|online|web|integrado)|processo[s]? (administrativo[s]? )?(digita(l|is)|eletronico[s]?)\W+(\w+\W+){0,3}(sistema|software|plataforma|gestao|tramit)|"
        r"(sistema|software|plataforma|solucao)\W+(\w+\W+){0,6}(processo[s]? (administrativo[s]? )?(digita(l|is)|eletronico[s]?)|protocolo)|"
        r"tramitacao (eletronica|digital|de processos|de documentos)|gestao (eletronica )?(de )?documento[s]?|gestao documental|\bged\b|\becm\b|\bbpm\b"),
    "G7_divida_ativa_cobranca": re.compile(
        r"divida ativa|recuperacao de (credito|receita)[s]? (tributari|fisca)|cobranca (administrativa|amigavel|extrajudicial)|protesto (de|das) (cda|certidoes de divida)|negativacao"),
    "G8_ia_generativa_servidor": re.compile(
        r"chat ?gpt|openai|copilot|gemini|\bclaude\b|\bllm\b|ia generativa|inteligencia artificial generativa|modelo[s]? de linguagem|"
        r"assistente[s]? (de|com|baseado em) (ia|inteligencia)|(licenc\w*|assinatura[s]?)\W+(\w+\W+){0,6}(inteligencia artificial|\bia\b)"),
}
IA = re.compile(r"inteligencia artificial|\bia\b|machine learning|aprendizado de maquina|chat ?gpt|copilot|gemini|\bllm\b")


BOILER = re.compile(r"independente(mente)? de (sua )?transcric\w*|sem necessidade de transcric\w*|dispensada a transcric\w*")


def produto(desc):
    t = BOILER.sub(" ", nz(desc))
    out = []
    if TREINO.search(t) and not re.search(r"licenc|locacao de (sistema|software)|implantacao|sistema de|software|plataforma", t):
        return out, t
    for g, rx in G.items():
        if rx.search(t):
            if g in ("G3_ouvidoria_esic_satisfacao", "G6_protocolo_processo_digital", "G7_divida_ativa_cobranca") and not re.search(SOFT + r"|automat|inteligencia|\bia\b|e-?sic", t):
                continue
            if g == "G8_ia_generativa_servidor" and (VISAO.search(t) or EDU.search(t)):
                continue
            out.append(g)
    # IA em qualquer software, fora visao computacional, kit escolar e treino
    if IA.search(t) and re.search(SOFT + r"|servico|contratacao", t) and not VISAO.search(t) and not EDU.search(t):
        out.append("G9_qualquer_software_com_ia")
    return out, t


RX_HOSP = re.compile(r"HOSPITAL|PRONTO SOCORRO|\bUPA\b|SANTA CASA|MATERNIDADE|POLICLINICA")
RX_EDU = re.compile(r"EDUCA|ESCOLA|FUNDEB|ENSINO|UNIVERSIDADE|FACULDADE|CRECHE")
RX_SEC = re.compile(r"SECRETARIA")
RX_EMP = re.compile(r"COMPANHIA|EMPRESA|\bS/?A\b|\bS\.A\.?\b|\bCIA\b|LTDA|EMPREENDIMENTOS|URBANIZADORA|TRANSPORTES|DESENVOLVIMENTO")
RX_CONS = re.compile(r"CONSORCIO|\bCIS[A-Z]*\b|\bCIM[A-Z]*\b|ASSOCIACAO DOS MUNICIPIOS|\bAMM\b")
RX_CONSELHO_PROF = re.compile(r"CONSELHO (REGIONAL|FEDERAL)|ORDEM DOS ADVOGADOS|\bOAB\b|\bCREA\b|\bCRM\b|\bCRC\b|\bCORECON|\bCRF\b|\bCRO\b|\bCREF\b|\bCRP\b|\bCRESS\b")
RX_UNIV = re.compile(r"UNIVERSIDADE|INSTITUTO FEDERAL|CENTRO FEDERAL DE EDUCACAO|CEFET|FACULDADE|UNIMONTES|UEMG")
RX_TRIB = re.compile(r"TRIBUNAL|JUSTICA|MINISTERIO PUBLICO|PROCURADORIA|DEFENSORIA|ASSEMBLEIA|SENADO|CAMARA DOS DEPUTADOS")
RX_SAUDE_EST = re.compile(r"HOSPITAL|FHEMIG|HEMOMINAS|SAUDE|FUNED|EBSERH")


def municipal_fino(r):
    c = oc.classifica(r)
    nome = oc.norm(r.get("razao_social"))
    if c == "fundo_outro":
        if RX_EDU.search(nome):
            return "fundo_educacao"
        if re.search(r"CRIANCA|ADOLESCENTE|INFANCIA|\bFIA\b", nome):
            return "fundo_crianca"
        if re.search(r"PREVID", nome):
            return "rpps"
        return "fundo_outro"
    if c in ("exec_outro", "autarquia_outra", "orgao_autonomo", "fundacao"):
        if RX_HOSP.search(nome):
            return "hospital_municipal"
        if RX_EDU.search(nome):
            return "educacao_municipal"
        if RX_SEC.search(nome):
            return "secretaria_cnpj_proprio"
        return {"exec_outro": "exec_outro", "autarquia_outra": "autarquia_outra", "orgao_autonomo": "autarquia_outra", "fundacao": "fundacao_municipal"}[c]
    return c


def comprador(it, receita):
    """Devolve (grupo, tipo). grupo: municipal, estadual, federal, consorcio, outro."""
    cnpj = (it.get("orgao_cnpj") or "").zfill(14)
    nome = oc.norm(conserta(it.get("orgao_nome")))
    esf = it.get("esfera_id")
    pod = it.get("poder_id")
    r = receita.get(cnpj)
    if r is not None:
        t = municipal_fino(r)
        if t == "consorcio":
            return "consorcio", "consorcio"
        return "municipal", t
    if RX_CONS.search(nome):
        return "consorcio", "consorcio"
    if esf == "M":
        if RX_EMP.search(nome):
            return "municipal", "empresa_publica_municipal"
        if RX_HOSP.search(nome):
            return "municipal", "hospital_municipal"
        if re.search(r"CAMARA", nome):
            return "municipal", "camara"
        if re.search(r"PREFEITURA|^MUNICIPIO", nome):
            return "municipal", "prefeitura"
        if re.search(r"FUNDO .*SAUDE|FUNDO DE SAUDE", nome):
            return "municipal", "fundo_saude"
        return "municipal", "municipal_fora_do_cadastro"
    if esf == "E":
        if pod == "L" or re.search(r"ASSEMBLEIA|TRIBUNAL DE CONTAS", nome):
            return "estadual", "estadual_legislativo_e_tce"
        if pod == "J" or RX_TRIB.search(nome):
            return "estadual", "estadual_justica_mp_defensoria"
        if RX_UNIV.search(nome):
            return "estadual", "estadual_universidade"
        if RX_EMP.search(nome) or re.search(r"CEMIG|COPASA|CODEMIG|PRODEMGE|GASMIG|BDMG|MGI\b", nome):
            return "estadual", "estadual_empresa"
        if RX_SAUDE_EST.search(nome):
            return "estadual", "estadual_saude"
        return "estadual", "estadual_executivo_outro"
    if esf == "F":
        if RX_CONSELHO_PROF.search(nome):
            return "federal", "conselho_profissional"
        if pod == "J" or RX_TRIB.search(nome):
            return "federal", "federal_justica_mp"
        if RX_UNIV.search(nome):
            return "federal", "federal_universidade_if"
        if RX_EMP.search(nome) or re.search(r"CORREIOS|CAIXA ECONOMICA|BANCO DO BRASIL|EBSERH|PETROBRAS|SERPRO|DATAPREV", nome):
            return "federal", "federal_empresa"
        return "federal", "federal_executivo_outro"
    if RX_CONSELHO_PROF.search(nome):
        return "federal", "conselho_profissional"
    return "outro", "outro_" + (esf or "sem_esfera")
