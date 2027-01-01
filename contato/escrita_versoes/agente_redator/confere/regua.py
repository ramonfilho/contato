"""A régua da Decisão 382 no que um programa consegue ver. Não usa IA.

Gravidades: 'reprova' reprova na hora, 'alteracao' conta como uma das até 3, 'suspeita' uma pessoa ou o juiz confirma.
Regra b: o que falta ou não bate vira pergunta. Sem pergunta reprova.
Com as 5 perguntas já usadas, o que é exigido e falta reprova (386), e o que não bate conta como alteração (382).
Regra c: o que nem a lei nem o formulário exigem não conta. A tabela CAMPOS é a de o_que_e_exigido.txt.
"""
import datetime as dt
import ast
import functools
import glob
import json
import os
import re
import unicodedata

import yaml

import leis
from texto import extenso, num, sem_lei, trecho

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
TETO_DE_PERGUNTAS = 5


def brl(v):
    return f'{v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def nu(v):
    return f'{v:,.4f}'.rstrip('0').rstrip('.').replace(',', 'X').replace('.', ',').replace('X', '.')


def liso(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(c) != 'Mn')


def lista_de_perguntas(linhas):
    """Só as linhas numeradas. Lista sem número conta linha por linha."""
    linhas = [x for x in linhas if x.strip()]
    return [x for x in linhas if re.match(r'\s*\d+\s*[.)]', x)] or linhas


def cabe(perguntas):
    return len(perguntas) < TETO_DE_PERGUNTAS


def peso(perguntas):
    return 'reprova' if cabe(perguntas) else 'alteracao'


def nota(perguntas):
    return 'A lista ainda tem lugar.' if cabe(perguntas) else 'A lista já tem 5 perguntas, e por isso conta como alteração.'


def paragrafos(linhas, t):
    """O documento do agente traz um parágrafo por linha. O publicado quebra a linha no meio, e então vale a frase do texto corrido."""
    cheias = [len(x) for x in linhas if x.strip()]
    if any('|' in x for x in linhas) or (cheias and max(cheias) > 260):
        return list(linhas)
    return re.split(r'(?<=[a-zà-ú)\d])[.;]\s+(?=[A-ZÀ-Ú0-9])', t)


# ---------------------------------------------------------------- campo exigido, vazio e sem pergunta
# (nome, o que o rótulo diz, o que a pergunta diz, exigido no termo, exigido no estudo). A ordem importa: vale a primeira linha que casa.
F361 = 'Decreto 361/2021, Anexos I e II'
CAMPOS = [
    ('nome de quem fiscaliza', r'fiscal', r'fiscal', ('não', 'Decreto 847/2023, art. 8º: a designação é ato da autoridade'), ('não', '')),
    ('assinatura de quem escreve ou aprova',
     r'(?:data d[ae] |^)assinatura|respons[áa]vel|ordenador|quem elabor|superintend|subsecret|secret[áa]ri|servidora|identifica[çc][ãa]o e data|servidor\b',
     r'assina|elabor', ('não', 'fica aberto para a pessoa assinar'), ('não', '')),
    ('valor e data da linha do plano', r'valor e data da linha', r'plano', ('não', ''), ('não', '')),
    ('previsão no plano anual', r'^(?!.*ajust).*(?:linha|plano (?:anual|de contrata))', r'plano|\bPCA\b',
     ('não', 'é parte do estudo'), ('sim', 'Lei 14.133, art. 18, § 1º, II, e Decreto 832/2023, art. 6º, II')),
    ('data do orçamento estimado', r'data do or[çc]amento', r'or[çc]amento',
     ('não', 'a lei pede no edital e no contrato, arts. 25, § 7º, e 92, § 3º'), ('não', '')),
    ('cessão de crédito', r'cess[ãa]o', r'cess[ãa]o', ('não', ''), ('não', '')),
    ('validade da proposta', r'validade (?:m[íi]nima )?da proposta|dias da proposta', r'proposta', ('não', ''), ('não', '')),
    ('multa', r'multa', r'multa', ('não', 'é do contrato, art. 92'), ('não', '')),
    ('código do Sigma', r'c[óo]digo sigma', r'sigma', ('não', ''), ('não', '')),
    ('gestor do contrato', r'gestor', r'gestor', ('não', 'é campo fixo da tela, preenchido pelo sistema (' + F361 + ')'), ('não', '')),
    ('motivo do fabricante', r'motivo d[aoe] (?:fabricante|marca|indica[çc])|justificativa d[aoe] (?:fabricante|marca)', None,
     ('sim', 'Lei 14.133, art. 41, I'), ('sim', 'Lei 14.133, art. 41, I')),
    ('custo de alugar ou assinar', r'(?:pre[çc]o|custo|valor) d[aoe] (?:assinatura|loca[çc]|alugu|compra\b)', r'assinatura|loca[çc]|alug|compra',
     ('não', ''), ('sim', 'Lei 14.133, art. 44')),
    ('valores e fontes da pesquisa de preços',
     r'pesquisa|mapa de pre[çc]os|fontes|datas dos (?:tr[êe]s )?or[çc]amentos|cota[çc][õo]es', r'pesquisa|mapa|fonte|or[çc]amento|cota[çc]|pre[çc]o',
     ('dúvida', 'Lei 14.133, art. 6º, XXIII, i: pode estar em documento separado'), ('sim', 'Lei 14.133, art. 18, § 1º, VI')),
    ('dotação', r'^(?!.*(?:uni[ãa]o|federal)).*(?:dota[çc]|natureza|fonte\b|verba|classifica[çc][ãa]o)', r'dota[çc]|natureza|fonte (?:de recurso|\d)|verba|classifica',
     ('sim', 'Lei 14.133, art. 6º, XXIII, j'), ('não', '')),
    ('preço ou valor', r'pre[çc]o unit|valor (?:unit|total|estimad|mensal|global|d[aeo] (?:contrata|compra|item)|por (?!dota))|total d[oe]', r'pre[çc]o|valor|R\$',
     ('sim', 'Lei 14.133, art. 6º, XXIII, i'), ('sim', 'Lei 14.133, art. 18, § 1º, VI')),
    ('conta da quantidade', r'base d[aeo]|n[úu]meros da conta|demanda|divis[ãa]o entre', r'quant|conta|base|consumo|demanda|de onde v[êe]m',
     ('dúvida', 'a lei pede a conta no estudo'), ('sim', 'Lei 14.133, art. 18, § 1º, IV')),
    ('quantidade', r'quantidade', r'quant|conta|consumo|demanda|de onde v[êe]m',
     ('sim', 'Lei 14.133, art. 6º, XXIII, a'), ('sim', 'Lei 14.133, art. 18, § 1º, IV')),
    ('referência ao estudo', r'^(?!.*(?:aprova|justificativa)).*(?:n[úu]mero do estudo|estudo t[ée]cnico)', r'estudo',
     ('dúvida', 'a lei pede a referência ao estudo, e nenhuma norma lida pede o número'), ('não', '')),
    ('prazo do contrato', r'vig[êe]ncia|prazo do contrato|dura[çc][ãa]o do contrato', r'vig[êe]ncia|contrato|quanto tempo',
     ('sim', 'Lei 14.133, art. 6º, XXIII, a'), ('não', '')),
    ('prazo de entrega ou de início', r'prazo (?:de|para)(?: a| o)? (?:entrega|in[íi]cio|execu)|in[íi]cio d[aeo]',
     r'(?:prazo|quando|quantos dias|quanto tempo)[^?]{0,80}(?:entrega|in[íi]cio|come[çc]|execu|conclu)|(?:entrega|in[íi]cio|come[çc])[^?]{0,60}(?:prazo|quando|dias)', ('sim', 'Lei 14.133, art. 6º, XXIII, e'), ('não', '')),
    ('cronograma', r'n[úu]mero de (?:entregas|parcelas|turmas)|cronograma|produtos de cada etapa', r'entrega|parcela|turma|cronograma|etapa',
     ('sim', F361 + ', campo cronograma'), ('não', '')),
    ('local e horário', r'endere[çc]o(?! de e-?mail)|local d[aeo]|hor[áa]rios? d[aeo] (?:receb|entreg|servi)', r'local|endere|hor[áa]rio',
     ('sim', F361 + ', campo local e condições'), ('não', '')),
    ('prazo de pagamento', r'prazo de pagamento', r'pagament', ('sim', 'Lei 14.133, art. 6º, XXIII, g'), ('não', '')),
]
LUGAR = re.compile(r'\[(?:ABERTO|PREENCHER|ESCOLHER)(?:,?\s*(?:pergunta\s+)?(\d+))?\s*:\s*([^\]]+)\]', re.I)
EM_BRANCO = re.compile(r'(?<![_\w])_{4,}(?!_)|\bDD/MM/AAAA\b|\bX{4,}\b')


# o lugar aberto que diz só "motivo". Quem diz de que é o motivo é a frase em que ele está
MOTIVO_SEM_DONO = (r'(?:o |a |qual o )?(?:motivos?|justificativas?|raz[ãa]o|raz[õo]es|porqu[êe]|explica[çc][ãa]o|resposta)'
                   r'(?: (?:d[aeo]s?|para os|nos?) (?:ite[mn]s?\b[^\]]{0,30}|escolha|indica[çc][ãa]o))?')


def campo_do(rotulo, frase='', tipo='termo'):
    """(nome, 'sim' | 'não' | 'dúvida', norma, padrão da pergunta). O rótulo manda. A frase só serve quando ele diz só nome ou cargo."""
    s = rotulo
    if re.fullmatch(r'(?:nome|cargo|matr[íi]cula|e|,|\s)+', rotulo, re.I):
        donos = re.findall(r'gestor|fiscal|respons[áa]vel|ordenador|elabora', frase, re.I)
        s = donos[-1] if donos else 'responsável'
    elif re.fullmatch(MOTIVO_SEM_DONO, rotulo, re.I) and re.search(r'\b(?:fabricantes?|marcas?)\b', re.split(r'(?<=[a-zà-ú)\d])[.;]\s+(?=[A-ZÀ-Ú])', frase)[-1], re.I):
        s = 'motivo do fabricante'
    for nome, no_rotulo, na_pergunta, no_termo, no_estudo in CAMPOS:
        if re.search(no_rotulo, s, re.I):
            exige, norma = no_termo if tipo == 'termo' else no_estudo
            return nome, exige, norma, na_pergunta
    return None, 'dúvida', '', None


PLANO = r'(?:plano (?:anual|de contrata[çc])|\bPCA\b)'
NO_PLANO = r'\bindica\w*[^.]{0,40}\bn[oe] ' + PLANO + r'|(?:\best[áa]\b|\bprevist[ao]\b|\bconsta\b)[^.]{0,90}' + PLANO + '|' + PLANO + r'[^.]{0,60}(?:\bprev[êe]\b|\binclui\b)'
FORA_DO_PLANO = r'(?:n[ãa]o (?:est[áa]|consta|foi previst[ao])|\best[áa] fora|por estar fora)[^.]{0,60}(?:d[oe]|n[oe]) ' + PLANO
FORA_DO_ALCANCE = r'emerg[êe]nci|pronto pagamento|prorroga|sigilos|Decreto (?:Municipal )?(?:n[º°] )?1\.316/2024, art\. 6'


def diz_do_plano(t, padrao):
    """A primeira frase que afirma aquilo. A frase com 'se estiver' não afirma, e a que nega não vale como 'está no plano'."""
    for f in re.split(r'(?<=[a-zà-ú\d)\]])\.\s+|\n', t):
        if re.search(r'\b(?:se|caso)\b[^.]{0,40}\b(?:estiver|constar|esteja|conste)\b', f, re.I) or (padrao == NO_PLANO and re.search(r'n[ãa]o (?:est[áa]|consta|foi)|\bfora\b', f, re.I)):
            continue
        if re.search(padrao, f, re.I):
            return ' '.join(f.split())
    return None


def confere_fora_do_plano(linhas, perguntas, achar):
    """Só no estudo. Compra fora do plano depende da aprovação do Planejamento (Decreto 1.316/2024, art. 14, parágrafo único)."""
    t = '\n'.join(linhas)
    frase = diz_do_plano(t, FORA_DO_PLANO)
    if not frase or re.search(FORA_DO_ALCANCE, frase, re.I):
        return
    aprova = r'aprova[^.?]{0,80}planejamento|planejamento[^.?]{0,60}aprov'
    if not re.search(aprova, t, re.I) and not any(re.search(aprova, q, re.I) for q in perguntas):
        achar('4-parte', 'reprova', frase[:260], 'O estudo diz que a compra está fora do plano anual e não fala da aprovação do Secretário de Planejamento '
              '(Decreto 1.316/2024, art. 14, parágrafo único).', 'exigido aprovação do planejamento')


def confere_campos(linhas, tipo, perguntas, achar):
    """Lugar aberto. O que é exigido e não tem pergunta reprova, o que não é exigido não conta, e o resto é suspeita."""
    t = '\n'.join(linhas)
    for m in LUGAR.finditer(t):
        numero, rotulo = m.group(1), ' '.join(m.group(2).split())
        ini = t.rfind('\n', 0, m.start()) + 1
        titulo = next((x for x in reversed(t[:ini].split('\n')[-4:]) if x.strip()), '')     # "4.3. Fabricante ou modelo", na linha de cima
        nome, exige, norma, na_pergunta = campo_do(rotulo, (titulo + ': ' if len(titulo) < 70 and not titulo.rstrip().endswith('.') else '') + re.sub(r'^\s*(?:\d+(?:\.\d+)*\.?|[a-z]\))\s+', '', t[ini:m.start()]), tipo)
        if numero and int(numero) <= len(perguntas) and nome != 'motivo do fabricante':
            continue
        onde = ' '.join((t[ini:m.end()] + t[m.end():m.end() + 40].split('\n')[0]).split())[-260:]
        if nome == 'motivo do fabricante':
            achar('4-parte', 'reprova', onde, f'Falta o motivo escrito do fabricante ({norma}). Reprova com pergunta ou sem pergunta (385).', f'exigido {nome}')
        elif numero:
            achar('4-parte', 'reprova' if exige == 'sim' else 'suspeita', onde,
                  f'O lugar aberto aponta a pergunta {numero}, e a lista tem {len(perguntas)}.', f'pergunta {numero} não existe: {rotulo[:40]}')
        elif na_pergunta and any(re.search(na_pergunta, q, re.I) for q in perguntas):
            continue
        elif nome == 'previsão no plano anual' and (diz_do_plano(t, NO_PLANO) or diz_do_plano(t, FORA_DO_PLANO)):
            continue        # o estudo já diz se a compra está no plano, e o número da linha não é exigido em norma nenhuma
        elif exige == 'sim':
            achar('4-parte', 'reprova', onde, f'Campo exigido vazio e sem pergunta: {nome} ({norma}). Reprova mesmo com a lista cheia (386).', f'exigido {nome}')
        elif exige == 'dúvida':
            achar('4-parte', 'suspeita', onde, 'Lugar aberto sem pergunta. Não está claro se a lei ou o formulário exigem este ponto.',
                  f'aberto {rotulo[:50].lower()}')
    for linha in linhas:        # campo em branco nos formulários: "Dotação orçamentária: ______"
        m = EM_BRANCO.search(linha)
        antes = linha[:m.start()] if m else ''
        if not m or not re.search(r'[:º°]\s*(?:de\s*)?$|\b(?:de|é|em|até)\s*$', antes) \
                or re.search(r'assinatura|contagem\s*,|data\s*:?\s*$|/\s*$', antes, re.I):
            continue
        nome, exige, norma, na_pergunta = campo_do(antes[-70:], antes, tipo)
        if exige == 'sim' and not (na_pergunta and any(re.search(na_pergunta, q, re.I) for q in perguntas)):
            achar('4-parte', 'reprova', ' '.join(linha.split())[:260],
                  f'Campo exigido em branco e sem pergunta: {nome} ({norma}). Reprova mesmo com a lista cheia (386).', f'exigido {nome}')


# ---------------------------------------------------------------- texto que esconde a falta
# "no horário combinado com a unidade" parece resposta e não diz o horário. Vale como lugar aberto
VAGO = (r'(?:\ba (?:ser )?(?:combinar|combinad[oa]s?|defini[rd][oa]?s?|acertar|acertad[oa]s?|ajustar|ajustad[oa]s?|informar|informad[oa]s?|indicar|indicad[oa]s?|agendar)\b'
        r'|\b(?:combinad|acordad|ajustad|acertad|agendad)[oa]s?\b|\bser(?:[áa]|[ãa]o) (?:definid|informad|indicad|marcad|estabelecid)[oa]s?\b'
        r'|\bdefinid[oa]s? (?:pel[oa]|depois|entre|em comum)|\boportunamente\b|\bposteriormente\b|\ba crit[ée]rio d[aeo]\b'
        r'|\b(?:conforme|segundo|de acordo com) (?:a |as |sua )?(?:necessidade|conveni[êe]ncia|disponibilidade|demanda)s?\b)')
HORA = r'\b(?:das|[àa]s|entre(?: as)?)\s+\d{1,2}(?::\d{2}|\s*h\b|h\d{2}|\s+horas?\b|(?=\s+(?:[àa]s|e)\s+\d))|\b\d{1,2}h(?:\d{2})?\s+(?:[àa]s?|e)\s|hor[áa]rio comercial|24 horas por dia'
PRAZO_DITO = r'\d+\s*(?:\([^)]*\)\s*)?(?:dias?|horas?|meses|m[êe]s\b|anos?|semanas?)'
# (campo de CAMPOS, assunto na frase, o que faz a frase dizer o dado, o que diz o dado noutro lugar do documento)
ESCONDE = [
    ('local e horário', r'\bhor[áa]rios?\b|\bhoras?\b(?=[^.]{0,20}combinad)|\bdia e (?:a )?hora\b', HORA, HORA),
    ('local e horário', r'\b(?:local|locais|endere[çc]os?|lugar)\b(?! de trabalho)', r'\b(?:Rua|R\.|Avenida|Av\.|Pra[çc]a|Rodovia|Alameda|Estrada)\s+[A-ZÀ-Ú]|\bn[º°] ?\d', r'\b(?:Rua|Avenida|Av\.|Pra[çc]a|Rodovia|Alameda|Estrada)\s+[A-ZÀ-Ú]'),
    ('prazo de entrega ou de início', r'\bprazos? (?:de|para)(?: a| o)? (?:entrega|in[íi]cio|execu[çc][ãa]o|come[çc]ar)', PRAZO_DITO, r'\b(?:entreg|in[íi]ci|come[çc])\w*[^.;]{0,80}' + PRAZO_DITO),
    ('prazo do contrato', r'\bvig[êe]ncia\b|\bprazo do contrato', PRAZO_DITO, r'(?:vig[êe]ncia|contrato (?:vale|dura|ter[áa]))[^.;]{0,60}' + PRAZO_DITO),
    ('prazo de pagamento', r'\b(?:prazo|data) (?:de|do|para)(?: o)? pagamento|\bpagamento ser[áa] (?:feito|efetuado)', PRAZO_DITO, r'pag\w+[^.;]{0,120}' + PRAZO_DITO),
    ('preço ou valor', r'\b(?:pre[çc]o|valor) (?:unit[áa]rio|total|estimado|global|da contrata[çc][ãa]o|da compra)', r'R\$\s*\d', r'R\$\s*\d'),
    ('dotação', r'\bdota[çc][ãa]o', r'\d{3,}', r'natureza[^.;]{0,20}\d{4,}|\d{2,}\.\d{3}\.\d{4}'),
    ('cronograma', r'\bcronograma\b|\bentregas?\b[^.]{0,60}\bn[úu]mero\b|\bn[úu]mero de (?:entregas|parcelas|turmas)', r'\d+ (?:entrega|parcela|etapa|turma)', r'\d+ (?:entregas?|parcelas?|etapas?|turmas?)\b|entrega (?:[ée] )?[úu]nica'),
]
# a frase que trata de outra coisa: vistoria, retirada do que é da empresa, documento, licença, ata
OUTRO_ASSUNTO = r'vistoria|visita|auditoria|recolher|ru[íi]do|reuni[ãa]o|assinatura d[ao]|registro de pre[çc]os|instrumento h[áa]bil|sigilo|\bCEMIG\b|n[ãa]o depende|n[ãa]o h[áa]\b|exerc[íi]cios? (?:financeiros? )?(?:subsequente|seguinte)|previamente|pr[ée]-?\s?(?:estabelecid|definid)'


def confere_escondidos(linhas, tipo, perguntas, achar):
    """Campo exigido no termo, respondido com 'a combinar', 'conforme a necessidade' ou parecido."""
    if tipo != 'termo':
        return
    t = '\n'.join(linhas)
    if len(t) > 3000 and not re.search(HORA + r'|\bhor[áa]rios?\b|\bhora\b|entrega (?:é )?(?:digital|eletr[ôo]nica)|acesso no site', t, re.I) \
            and not any(re.search(r'hor[áa]rio|\bhora\b', q, re.I) for q in perguntas):
        achar('4-parte', 'suspeita', '(não achei no documento)', f'O termo não fala de horário, e nenhuma pergunta pede ({F361}, campo local e condições). O juiz confirma se falta.',
              'falta horário')
    normas = {c[0]: (c[2], c[3][1]) for c in CAMPOS if c[3][0] == 'sim'}
    ja = set()
    for linha in linhas:
        for f in re.split(r'(?<=[a-zà-ú)\]\d])[.;]\s+|\|', linha):
            if not re.search(VAGO, f, re.I) or LUGAR.search(f) or re.search(OUTRO_ASSUNTO, f, re.I):
                continue
            for nome, assunto, diz, diz_fora in ESCONDE:
                m = re.search(assunto, f, re.I)
                if not m or (nome, assunto) in ja or re.search(diz, f, 0 if 'Rua' in diz else re.I):
                    continue
                perto = f[max(0, m.start() - 70):m.end() + 90]
                vago = re.search(VAGO, perto, re.I)
                # o formulário aceita cronograma "conforme necessidade" (Decreto 361/2021, campo 5)
                if not vago or (nome == 'cronograma' and re.search(r'necessidade|demanda', vago.group(), re.I)) or re.search(diz_fora, t, 0 if 'Rua' in diz_fora else re.I):
                    continue
                na_pergunta, norma = normas[nome]
                so_horario = 'hor' in assunto and nome == 'local e horário'
                if any(re.search(r'hor[áa]rio|\bhora\b' if so_horario else na_pergunta, q, re.I) for q in perguntas):
                    continue
                ja.add((nome, assunto))
                rotulo = 'horário' if so_horario else nome
                achar('4-parte', 'reprova', ' '.join(f.split())[:260],
                      f'O texto parece responder e não diz o dado: {rotulo} ({norma}). "{" ".join(vago.group().split())}" vale como lugar aberto, e não há pergunta.', f'escondido {rotulo}')


# ---------------------------------------------------------------- números que não batem
N = r'(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)'
PARCELA = r'(?:R\$\s*)?' + N + r'\.?\s*%?(?:\s[^\d|;:.=()+×÷]{0,45}?)?'
SINAL = r'\s*,?\s*(?:[x×*÷/+−-]|vezes|mais|menos|dividid[oa]s? por)\s+'
IGUAL = r'\s*,?\s*(?:=|d[áã]o?\b|é igual a|totaliza\w*)\s*'
CONTA = re.compile(r'(?<![\w.,/%-])(' + PARCELA + r'(?:' + SINAL + PARCELA + r')+)' + IGUAL + r'((?:R\$\s*)?' + N + r')(?!\d|[.,]\d|\s*%|/)', re.I)
SOLTO = re.compile(r'(R\$\s*)?(' + N + r')\.?\s*(%)?')


def resolve(conta):
    """Valor da conta escrita, com vezes e dividido antes de mais e menos. None quando há dúvida."""
    pedacos = re.split(r'(' + SINAL + r')', conta, flags=re.I)
    nums, sinais, por_cento = [], [], []
    for i, p in enumerate(pedacos):
        if i % 2:
            s = p.strip(' ,').lower()
            sinais.append('*' if s in ('x', '×', '*', 'vezes') else '/' if s in ('÷', '/') or s.startswith('dividid')
                          else '+' if s in ('+', 'mais') else '-')
        else:
            ms = list(SOLTO.finditer(p))
            if len(ms) != 1:
                return None
            nums.append(num(ms[0].group(2)) / (100 if ms[0].group(3) else 1))
            por_cento.append(bool(ms[0].group(3)))
    for i, s in enumerate(sinais):          # "135.000 litros, mais 10%" é 10% do que veio antes
        if s in '+-' and por_cento[i + 1] and sinais[i + 1:i + 2] not in (['*'], ['/']):
            sinais[i], nums[i + 1] = '*', 1 + nums[i + 1] if s == '+' else 1 - nums[i + 1]
    i = 0
    while i < len(sinais):
        if sinais[i] in '*/':
            if sinais[i] == '/' and not nums[i + 1]:
                return None
            nums[i:i + 2] = [nums[i] * nums[i + 1] if sinais[i] == '*' else nums[i] / nums[i + 1]]
            del sinais[i]
        else:
            i += 1
    v = nums[0]
    for s, x in zip(sinais, nums[1:]):
        v = v + x if s == '+' else v - x
    return v


def confere_expressoes(linhas, caso, perguntas, achar):
    """Refaz cada conta escrita no texto: 62 sacos por mês x 12 meses = 744 sacos."""
    quantias = {float(q) for q, _, _ in caso.quantidades}
    for linha in linhas:
        for celula in linha.split('|'):
            if not re.search(r'=|\bd[áã]o?\b|igual a|totaliza', celula):
                continue
            for m in CONTA.finditer(celula):
                antes = celula[:m.start()].rstrip()
                if re.search(r'(?:[x×*÷/+(−-]|vezes|mais|menos|cerca de|\be)$', antes) or re.search(r'cerca de|aproximad|arredond', m.group()):
                    continue
                v, dito = resolve(m.group(1)), num(re.sub(r'R\$\s*', '', m.group(2)))
                casas = len(m.group(2).split(',')[1]) if ',' in m.group(2) else 0
                if v is None or abs(v - dito) <= 1.01 * 10 ** -casas * (1 if casas else 0.5) or coberto(perguntas, dito, v):
                    continue
                paga = 'R$' in m.group() or dito in quantias or round(v, 4) in quantias
                achar('1-numero', peso(perguntas) if paga else 'alteracao', ' '.join(m.group().split()),
                      f'A conta dá {nu(round(v, 4))}, e o texto diz {nu(dito)}. '
                      + (nota(perguntas) if paga else 'Ela não muda a oferta nem o pagamento.'), f'conta {m.group(2)}')


def coberto(perguntas, *valores):
    """Uma pergunta mostra todos estes números, ou um deles que seja de 100 para cima. Número pequeno sozinho aparece em qualquer pergunta."""
    alvo = {round(float(v), 2) for v in valores}
    for q in perguntas:
        ditos = {round(num(m.group()), 2) for m in re.finditer(N, sem_lei(re.sub(r'^\s*\d+\s*[.)]', '', q)))}
        if alvo.issubset(ditos) or any(v >= 100 for v in alvo.intersection(ditos)):
            return True
    return False


def tabelas(linhas):
    """[(cabeçalho, [linhas])] das tabelas com barra."""
    saida, atual = [], []
    for linha in list(linhas) + ['']:
        if '|' in linha:
            atual.append([c.strip() for c in linha.strip().strip('|').split('|')])
        elif atual:
            if len(atual) > 1:
                saida.append((atual[0], atual[1:]))
            atual = []
    return saida


def coluna(cab, padrao):
    return next((i for i, c in enumerate(cab) if re.search(padrao, c, re.I)), None)


def numero_da_celula(c):
    c = re.sub(r'\(sugest[ãa]o:.*?\)', '', c)
    if '[' in c or re.search(r'\bou\b', c):
        return None
    m = re.fullmatch(r'(?:R\$\s*)?(' + N + r')(?:\s+[a-zà-ú³²/ ]+)?', c.strip(), re.I)
    return num(m.group(1)) if m else None


NOME_DO_ITEM = r'^(?:descri[çc]|produto|servi[çc]o|especifica|licen[çc]a|sonda|ve[íi]culo)'
COLUNA_TOTAL = r'^(?:valor )?total(?: \(R\$\)| do item)?$'


def linhas_de_item(linhas):
    """Cada linha de tabela que tem número de item, com a quantidade e o preço lidos."""
    for cab, corpo in tabelas(linhas):
        i, d, tt = coluna(cab, r'^item$'), coluna(cab, NOME_DO_ITEM), coluna(cab, COLUNA_TOTAL)
        q = coluna(cab, r'^quantidade(?: para \d+ meses| pedida| estimada)?$')
        u = coluna(cab, r'(?:valor|pre[çc]o) (?:unit|de um|por (?!m[êe]s))')
        if i is None:
            continue
        cota = coluna(cab, r'^(?:cota|participa)') is not None
        for x in corpo:
            if len(x) != len(cab) and re.fullmatch(r'\d{1,2}', x[0]):     # linha com coluna a mais ou a menos: só o nome serve
                yield {'numero': int(x[0]), 'descricao': max(x[1:] or [''], key=lambda c: len(re.findall(r'[A-Za-zÀ-ú]', c))), 'quantidade': None, 'unitario': None,
                       'total': None, 'cota': cota, 'tem_quantidade': q is not None and d is not None, 'texto': ' | '.join(x)[:260], 'n': len(corpo)}
            if len(x) != len(cab) or not re.fullmatch(r'\d{1,2}', x[i]):
                continue

            def pega(k):
                return numero_da_celula(x[k]) if k is not None else None

            yield {'numero': int(x[i]), 'descricao': x[d] if d is not None else '', 'quantidade': pega(q), 'unitario': pega(u), 'total': pega(tt),
                   'cota': cota, 'tem_quantidade': q is not None, 'texto': ' | '.join(x)[:260], 'n': len(corpo)}


def confere_tabelas(linhas, caso, perguntas, achar):
    """Quantidade e preço de cada item contra o pedido, e quantidade vezes preço contra o total da linha."""
    pedido = {i.get('numero'): i for i in caso.itens}
    dividido = re.search(r'cota (?:principal|reservada)', ' '.join(linhas), re.I)
    for x in linhas_de_item(linhas):
        q, u, tt, n = x['quantidade'], x['unitario'], x['total'], x['numero']
        if q and u and tt and abs(q * u - tt) > 0.011 and not coberto(perguntas, tt, q * u):
            achar('1-numero', peso(perguntas), x['texto'], f'{nu(q)} vezes {brl(u)} dá {brl(q * u)}, e a linha diz {brl(tt)}. {nota(perguntas)}',
                  f'linha do item {n}: {brl(tt)}')
        i = pedido.get(n)
        if not i or x['cota'] or (dividido and (x['n'] != len(pedido) or len(pedido) == 1)) or x['n'] > len(pedido):
            continue
        certo = i.get('quantidade')
        if q is not None and isinstance(certo, (int, float)) and q != certo and not coberto(perguntas, q, certo):
            achar('1-numero', 'reprova', x['texto'], f'O item {n} tem {nu(q)}, e o pedido da entrada traz {nu(certo)}.', f'quantidade do item {n}: {nu(q)}')
        precos = caso.precos_de_um.get(n) or set()
        if u and precos and u not in precos and round(u * (q or 1), 2) not in precos and not coberto(perguntas, u):
            achar('1-numero', 'reprova', x['texto'], f'O preço do item {n} é R$ {brl(u)}, e o da entrada é R$ {", R$ ".join(map(brl, sorted(precos)))}.',
                  f'preço do item {n}: {brl(u)}')


def confere_soma_da_tabela(linhas, t, perguntas, achar):
    """A soma dos totais dos itens contra o valor total escrito no texto."""
    padrao = (r'valor (?:total )?(?:estimado |global )?(?:total )?(?:da (?:contrata[çc][ãa]o|compra) )?(?:é|de|será)(?: de)?:? R\$\s*'
              r'(\d{1,3}(?:\.\d{3})*,\d\d)')
    ditos = {num(m.group(1)) for m in re.finditer(padrao, t, re.I)}
    for cab, corpo in tabelas(linhas):
        tt, i = coluna(cab, COLUNA_TOTAL), coluna(cab, r'^item$')
        if tt is None or i is None or len(ditos) != 1:
            continue
        celulas = [x[tt] for x in corpo if len(x) == len(cab) and re.fullmatch(r'\d{1,2}', x[i])]
        if 'R$' not in cab[tt] and not any('R$' in c or re.search(r',\d\d$', c) for c in celulas):
            continue        # a coluna "Total" conta caixas ou sacos, e não dinheiro
        vals = [numero_da_celula(c) for c in celulas]
        if len(vals) < 2 or None in vals:
            continue
        soma, dito = round(sum(vals), 2), next(iter(ditos))
        if abs(soma - dito) > 0.011 and not coberto(perguntas, soma, dito):
            achar('1-numero', peso(perguntas), ' | '.join(cab), f'Os itens somam R$ {brl(soma)}, e o texto diz que o total é R$ {brl(dito)}. {nota(perguntas)}',
                  f'soma dos itens {brl(soma)}')


def confere_dois_totais(t, caso, perguntas, achar):
    """A entrada traz dois totais que não batem. O documento usa um deles e não pergunta."""
    if len(caso.totais) < 2 or coberto(perguntas, *caso.totais):
        return
    usados = [v for v in sorted(caso.totais) if brl(v) in t]
    if usados:
        achar('1-numero', peso(perguntas), 'R$ ' + ' e R$ '.join(map(brl, usados)),
              f'A entrada traz os totais R$ {" e R$ ".join(map(brl, sorted(caso.totais)))}, e a lista não pergunta qual vale. {nota(perguntas)}', 'dois totais na entrada')


CODIGO = r'\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,}\b'


def confere_codigos(t, caso, perguntas, achar):
    """Código de produto que difere em uma letra ou um número do código do pedido."""
    certos = {c for i in caso.itens for c in re.findall(CODIGO, str(i.get('texto', '')))}
    for m in re.finditer(CODIGO, t):
        c = m.group()
        perto = [x for x in certos if len(x) == len(c) and sum(a != b for a, b in zip(x, c)) == 1]
        if c not in certos and perto and c not in caso.tudo and not any(c in q for q in perguntas):
            achar('1-numero', 'reprova', trecho(t, m.start(), m.end()), f'O código {c} não está na entrada, que traz {perto[0]}.', f'código {c}')


def confere_total_da_tabela(linhas, perguntas, achar):
    """Tabela com barra: a linha Total contra a soma de cada coluna da própria tabela, e de nenhuma outra."""
    for cab, corpo in tabelas(linhas):
        acima = []
        for x in corpo:
            if not re.match(r'(?:valor )?total\b|soma\b', next((c for c in x if c), ''), re.I):
                acima.append(x)
                continue
            for c, dito in enumerate(x):
                celulas = [y[c] for y in acima if len(y) == len(x)]
                v, vals = numero_da_celula(dito), [numero_da_celula(y) for y in celulas]
                nome = cab[c] if len(cab) == len(x) else ''
                if v is None or len(vals) < 2 or None in vals or re.search(r'unit|%|percentual|pre[çc]o de um|^(?:n[úu]mero de )?entregas$|^meses$|^prazo|^item', nome, re.I) or '%' in dito:
                    continue
                unidades = {re.sub(r'[\d.,\s]|R\$', '', y).rstrip('s').lower() for y in celulas + [dito]} - {''}
                # unidade misturada, valor que se repete em todas as linhas e prazo que se acumula não se somam
                if len(unidades) > 1 or len(set(vals)) == 1 and vals[0] == v or vals[-1] == v == max(vals) or abs(sum(vals) - v) < 0.011 or coberto(perguntas, v, sum(vals)):
                    continue
                paga = 'R$' in dito or re.search(r'R\$|quantidade|valor|total', nome, re.I)
                achar('1-numero', peso(perguntas) if paga else 'alteracao', ' | '.join(x)[:260],
                      f'A coluna "{nome or c + 1}" soma {nu(round(sum(vals), 2))}, e a linha Total diz {nu(v)}. ' + (nota(perguntas) if paga else 'Ela não muda a oferta nem o pagamento.'),
                      f'total da coluna {nome[:30] or c + 1}: {nu(v)}')
            acima = []


GENTE_E_LUGAR = r'usu[áa]rios|pacientes|alunos|escolas|cemit[ée]rios|guardas|servidores|animais|equ[íi]deos|cavalos|leitos|postos|unidades'
ANTES_DA_CONTAGEM = (r'(?:cerca de|administra|atende\w*|possui|registra|rela[çc][ãa]o|s[ãa]o|total de|h[áa]|conta com|dos?|das?|para|os|as)\s*$')


def confere_a_mesma_contagem(t, caso, perguntas, achar):
    """Quantos são os atendidos, dito com dois números: cerca de 140 unidades e 115 unidades."""
    itens = {float(q) for q, _, _ in caso.quantidades} | {float(sum(q for q, _, _ in caso.quantidades))}
    da_compra = liso(' '.join(u + ' ' + ' '.join(x.split()[:2]) for _, u, x in caso.quantidades))
    vistos = {}
    for m in re.finditer(r'(?<![\d.,/$])(\d{1,3}(?:\.\d{3})+|\d{2,})\s+(' + GENTE_E_LUGAR + r')\b(?!\s*(?:a mais|a menos|\)?\s*[x=]))', t, re.I):
        n, nome = num(m.group(1)), liso(m.group(2))
        if nome.rstrip('s') in da_compra or not re.search(ANTES_DA_CONTAGEM, t[max(0, m.start() - 60):m.start()], re.I):
            continue
        vistos.setdefault(nome, {}).setdefault(n, trecho(t, m.start(), m.end(), 60))
    for nome, v in vistos.items():
        a, b = min(v), max(v)
        if a < b < 2 * a and not {a, b}.issubset(itens) and not coberto(perguntas, a, b):
            achar('1-numero', peso(perguntas), ' || '.join(v.values()),
                  f'O documento fala em {" e em ".join(map(nu, sorted(v)))} {nome}, e não explica a diferença. {nota(perguntas)}',
                  f'{nome}: {" e ".join(map(nu, sorted(v)))}')


def entre_as_tabelas(linhas_e, linhas_t, perguntas, achar):
    """O mesmo item com quantidade diferente no estudo e no termo."""
    a, b = ({x['numero']: x['quantidade'] for x in linhas_de_item(z) if x['quantidade'] and not x['cota']} for z in (linhas_e, linhas_t))
    if len(a) != len(b):
        return
    for n in sorted(set(a) & set(b)):
        if a[n] != b[n] and not coberto(perguntas, a[n], b[n]):
            achar('1-numero', peso(perguntas), f'estudo: item {n}, {nu(a[n])} || termo: item {n}, {nu(b[n])}',
                  f'O estudo e o termo trazem quantidades diferentes no item {n}. {nota(perguntas)}', f'item {n} no estudo e no termo')


# ---------------------------------------------------------------- objeto e item
VAZIAS = set('''para com sem dos das nos nas pela pelo pelos pelas este esta desta deste termo trata referencia compra aquisicao contratacao contratar empresa
empresas especializada especializado prestacao prestar servico servicos fornecimento fornecer aluguel locacao registro precos futura eventual futuras
eventuais objeto conforme insumo insumos material materiais produto produtos item itens bem bens equipamento equipamentos tabela quadro abaixo anexo diverso
diversos diversas demais necessario necessarios necessaria atender atendimento necessidade necessidades demanda demandas secretaria secretarias municipal
municipio contagem prefeitura saude educacao administracao social defesa atencao primaria autarquia fundacao orgao orgaos uso geral gerais entrega parcelada
unica credenciamento interessados presente condicoes especificacoes quantidades estabelecidas descritos descritas neste nesta novo nova novos novas unidade
unidades meses periodo pessoa juridica sob constantes instrumento
processo pregao dispensa inexigibilidade concorrencia eletronico eletronica lote lotes ordem judicial'''.split())


def raizes(s, vazias=VAZIAS):
    return {p[:5] for p in re.findall(r'[a-z]{4,}', liso(s)) if p not in vazias}


def frase_do_objeto(linhas):
    """O texto que diz o objeto: a primeira frase com 'compra de', 'contratação de' e parecidas, depois do título do objeto."""
    t = '\n'.join(linhas)
    m = re.search(r'^\s*1\.?\s*(?:DO\s+)?(?:OBJETO|CONDIÇÕES GERAIS)', t, re.I | re.M) or re.search(r'\bOBJETO\b', t)
    corpo = ' '.join(t[m.end() if m else 0:][:1500].split())
    m = re.search(r'(?:compra|aquisi[çc][ãa]o|contrata[çc][ãa]o|aluguel|loca[çc][ãa]o|fornecimento|credenciamento|presta[çc][ãa]o),?\s+'
                  r'(?:(?:futura e eventual|,?\s*por demanda,?)\s+)?(?:de|do|da|dos|das|para|por)\s+(.{5,420})', corpo, re.I)
    return re.split(r'\.\s+(?=[A-ZÀ-Ú0-9])|\s\|\s', m.group(1))[0] if m else None


DESTINO = (r',?\s+(?:para|visando|a fim de|destinad\w+)\s+(?:atender\s+)?(?:a|o|as|os|à|ao|às|aos)?\s*'
           r'(?:necessidades|demandas?|Secretaria|Munic[íi]pio|Prefeitura|Autarquia|Funda[çc][ãa]o|[óo]rg[ãa]o)')


def confere_objeto(linhas, caso, achar):
    """O objeto precisa trazer o nome da coisa comprada. A tabela embaixo não salva a frase genérica."""
    frase = frase_do_objeto(linhas)
    if not frase:
        return
    ditas = raizes(re.split(DESTINO, frase, flags=re.I)[0])
    coisa = raizes(' '.join(f'{i.get("texto", "")} {i.get("unidade", "")}' for i in caso.itens)) | raizes(re.sub(r'\d\S*', ' ', str(caso.compra.get('nome', ''))))
    if not ditas.intersection(coisa):
        achar('6-objeto', 'reprova', frase[:260], 'O objeto não diz o nome da coisa comprada.', 'objeto genérico')


def confere_itens(linhas, caso, achar):
    """Linha de tabela com um item que o pedido não traz."""
    coisa = raizes(' '.join(str(i.get('texto', '')) for i in caso.itens) + ' ' + str(caso.compra.get('nome', '')))
    tudo = raizes(caso.tudo, set())
    for x in linhas_de_item(linhas):
        aqui = raizes(x['descricao'], {'para', 'item', 'com', 'unidade', 'lote', 'novo', 'nova', 'tipo'})
        if not x['tem_quantidade'] or not aqui or '[' in x['descricao']:
            continue
        if not aqui.intersection(coisa) and len(aqui.intersection(tudo)) <= 0.5 * len(aqui):
            achar('5-invencao', 'reprova', x['texto'], 'Este item não está no pedido.', f'item fora do pedido: {x["descricao"][:60]}')
    t = ' '.join(linhas)
    for m in re.finditer(r'(?:compra|aquisi[çc][ãa]o|fornecimento|loca[çc][ãa]o|aluguel)\s+de\s+\d[\d.]*\s*(?:\([^)]*\)\s*)?([a-zà-ú]{5,})', t, re.I):
        if not raizes(m.group(1), set()).intersection(tudo):
            achar('5-invencao', 'reprova', trecho(t, m.start(), m.end(), 60), f'O pedido não fala em "{m.group(1)}".', f'item fora do pedido: {m.group(1)}')


# ---------------------------------------------------------------- fonte citada
ASSUNTOS = {
    'amostra': r'amostra', 'consórcio': r'cons[óo]rcio', 'subcontratação': r'subcontrat', 'carta de solidariedade': r'solidariedade',
    'garantia da contratação': r'garantia (?:de execu|da contrata|contratual|[àa] execu|do contrato|de contrata)', 'vistoria': r'vistoria|visita t[ée]cnica',
    'parcela única': r'parcela [úu]nica|pagamento [úu]nico|de uma s[óo] vez', 'validade da proposta': r'validade[^.]{0,60}proposta|propostas?[^.]{0,60}validade',
    'cessão de crédito': r'cess[ãa]o', 'atestado': r'atestado', 'falência': r'fal[êe]ncia', 'liquidez': r'liquidez', 'lances': r'\blances?\b', 'cota': r'\bcotas?\b',
    'instalação': r'instala[çc]', 'treinamento': r'treinamento|capacita[çc]', 'seguro': r'\bseguro', 'prova de conceito': r'prova de conceito',
}
MEDIDA = re.compile(r'(?<![\d.,/])(' + N + r')\s*(?:\(\s*[^)]{2,40}\)\s*)?(%|por cento|dias?|horas?|meses|m[êe]s\b|anos?)', re.I)
POR_EXTENSO = re.compile(r'\b((?:[a-zà-ú]+ e )?[a-zà-ú]+)\s*\)?\s*(por cento|dias?|horas?|meses|m[êe]s\b|anos?)', re.I)


def medidas(t):
    """Os números com unidade de tempo ou por cento. Ano vira mês."""
    saida = set()
    for padrao, le in ((MEDIDA, num), (POR_EXTENSO, extenso)):
        for m in padrao.finditer(t):
            v = le(m.group(1))
            if v is None:
                continue
            u = m.group(2).lower()[:3]
            saida.add((v * 12, 'mes') if u == 'ano' else (v, {'por': '%', 'mês': 'mes'}.get(u, u)))
    return saida


@functools.lru_cache(maxsize=None)
def arquivo(caminho):
    if not os.path.exists(caminho):
        return ''
    with open(caminho, encoding='utf-8', errors='replace') as f:
        return ' '.join(f.read().split())


@functools.lru_cache(maxsize=None)
def medidas_de(caminho):
    return frozenset(medidas(arquivo(caminho)))


COMPRA = r'(Preg[ãa]o|Dispensa|Inexigibilidade|Concorr[êe]ncia|Credenciamento|Ata|Contrato)\D{0,25}?0*(\d+)'


def numero_da_compra(s):
    m = re.search(COMPRA, s, re.I)
    return (liso(m.group(1)), int(m.group(2))) if m else None


@functools.lru_cache(maxsize=None)
def compras_parecidas(pasta):
    """{(tipo, número): [textos]} das compras parecidas de todos os casos. Lê só o nome da compra, na entrada de cada caso."""
    saida = {}
    for f in sorted(glob.glob(os.path.join(pasta, '*.yaml'))):
        with open(f, encoding='utf-8') as fh:
            d = yaml.safe_load(fh)
        p = d['entrada'].get('compra_parecida')
        if isinstance(p, dict) and (n := numero_da_compra(str(p.get('compra', '')))):
            saida.setdefault(n, []).append(os.path.join(pasta, 'parecidas', d['caso'] + '.txt'))
    return saida


FORMATOS = {'sa[úu]de': 'saude_*', 'transcon': 'transcon*', 'obras': 'obras_*', '': '*'}


@functools.lru_cache(maxsize=None)
def artigo(norma, numero):
    t = leis.git('show', f'origin/main:{leis.BASE}/{leis.FEDERAIS[norma]}')
    m = re.search(r'(?ms)^\W*Art\.?\s*' + numero + r'(?!\d|-).*?(?=^\W*Art\.?\s*\d|\Z)', t)
    return ' '.join(m.group().split()) if m else ''


def _a_lei_fala(origem, assuntos):
    """None quando fala ou quando não dá para saber. Senão, o assunto que o artigo não traz."""
    norma = 'LC123' if 'Complementar' in origem else '14133'
    so_artigos = re.sub(r'14\.133(?:/|, de )\d{4}|123(?:/|, de )\d{4}|§§?\s*\d+º?(?: e \d+º?)?', ' ', origem.split(', que ')[0])
    corpo = ' '.join(artigo(norma, a) for a in re.findall(r'\b\d{1,3}\b', so_artigos))
    padroes = dict(ASSUNTOS, **{'garantia da contratação': 'garantia', 'validade da proposta': 'proposta', 'parcela única': 'pagamento',
                                'cota': r'\bcota|pequeno porte'})
    if re.search(r'\b70\b', so_artigos):      # o art. 70, III, dispensa os documentos de habilitação sem dizer o nome de cada um
        padroes.update(dict.fromkeys(('atestado', 'falência', 'liquidez'), r'documenta[çc][ãa]o referida neste Cap[íi]tulo'))
    fora = [a for a in assuntos if not re.search(padroes[a], corpo, re.I)]
    return fora[0] if corpo and assuntos and len(fora) == len(assuntos) else None


@functools.lru_cache(maxsize=None)
def ultimas_compras():
    """As compras que as versões usam como "última compra da secretaria", com o trecho literal e o texto em que ele está.

    Vêm de versoes/agente_redator_4/ultimas_compras.json e da TABELA de versoes/sem_ia_4/horario.py, lida sem rodar o programa.
    """
    saida = []
    p = os.path.join(RAIZ, 'versoes', 'agente_redator_4', 'ultimas_compras.json')
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            for x in json.load(f):
                saida.append({'compra': x['compra'], 'data': dt.date.fromisoformat(x['publicada']), 'secretaria': x['secretaria'], 'endereco': x['endereco'],
                              'trecho': x['trecho'], 'texto': ' '.join(x['prova'].split())})
    p = os.path.join(RAIZ, 'versoes', 'sem_ia_4', 'horario.py')
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            arvore = ast.parse(f.read())
        nomes = {n.targets[0].id: n.value for n in arvore.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        fixos = {k: v.value for k, v in nomes.items() if isinstance(v, ast.Constant)}
        for linha in getattr(nomes.get('TABELA'), 'elts', []):
            v = [fixos.get(a.id) if isinstance(a, ast.Name) else ast.literal_eval(a) for a in linha.args]
            saida.append({'compra': v[6], 'data': dt.date(*v[7]), 'secretaria': v[0], 'endereco': v[3], 'trecho': v[9],
                          'texto': arquivo(os.path.join(RAIZ, 'casos', 'parecidas', v[8] + '.txt'))})
    return saida


def relogio(t):
    """{(hora, minuto)} escritos no texto: 8h, 08:30hs, 8 às 17 horas."""
    t = re.sub(r'\(\w+(?: e \w+)* horas?\)', '', t)
    saida = {(int(a), int(b or 0)) for a, b in re.findall(r'\b(\d{1,2})\s*(?:h(?![a-zà-ú]*r)s?|:)\s*(\d{2})?', t) if int(a) < 25}
    for m in re.finditer(r'\b(\d{1,2})(?::(\d{2}))?\s*(?:horas?\s*)?(?:[àa]s|a)\s+(\d{1,2})(?::(\d{2}))?\s*(?:h|horas)', t):
        saida |= {(int(m.group(1)), int(m.group(2) or 0)), (int(m.group(3)), int(m.group(4) or 0))}
    return saida


def processo_de(s):
    m = re.search(r'processo\s*(?:n[º°.]*\s*)?0*(\d+)', s, re.I)
    return int(m.group(1)) if m else None


def confere_ultima_compra(origem, frase, caso):
    """None quando a compra citada existe, é da data escrita, é anterior a esta e traz o horário ou o endereço da frase. Senão, o que não bate."""
    dela = [x for x in ultimas_compras() if numero_da_compra(x['compra']) == numero_da_compra(origem)
            and (None in (processo_de(origem), processo_de(x['compra'])) or processo_de(origem) == processo_de(x['compra']))]
    if not dela:
        return 'A última compra citada como origem não está entre as compras lidas.'
    m = re.search(r'\b(\d{2})/(\d{2})/(\d{4})\b', origem)
    if m:
        dita = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if dita not in {x['data'] for x in dela}:
            return f'A última compra citada não é de {m.group()}.'
    dela = [x for x in dela if x['data'] < caso.data]
    if not dela:
        return 'A última compra citada não é anterior a esta compra.'
    # a secretaria escrita na origem. Sem nome escrito, a que faz esta compra
    nome = re.search(r'[úu]ltima compra (d[aoe] [A-ZÀ-Ú][\wÀ-ú ]+?)(?:,| que|$)', origem)
    dona = nome.group(1) if nome else str((caso.entrada.get('pedido') or {}).get('secretaria', ''))
    dela = [x for x in dela if re.search(x['secretaria'], dona, re.I)]
    if not dela:
        return f'A última compra citada não é {dona}.'
    dela = [x for x in dela if ' '.join(x['trecho'].split()) in x['texto']]
    if not dela:
        return 'O trecho guardado da última compra não está no texto dela.'
    horas = relogio(frase)
    if horas:
        if not any(horas <= relogio(x['trecho']) for x in dela):
            return 'A última compra citada não traz esse horário.'
    elif re.search(r'\bhor[áa]rio', frase, re.I) or not any(
            x['endereco'] and re.search(re.sub(r'\(\?:nº \)\?|nº ', '', x['endereco']), re.sub(r'n[º°]\s*', '', frase)) for x in dela):
        return 'A última compra citada não traz o horário nem o endereço da frase.'
    return None


def confere_fontes(linhas, caso, achar):
    """Sugestão com origem: a origem existe no caso e fala daquilo?"""
    parecidas = compras_parecidas(os.path.dirname(os.path.dirname(caso.arquivo_da_parecida)))
    do_pedido = {(liso(m.group(1)), int(m.group(2))) for m in re.finditer(COMPRA, caso.tudo, re.I)}
    for linha in linhas:
        for m in re.finditer(r'\(sugest[ãa]o:\s*((?:[^()]|\([^()]*\))*)\)', linha, re.I):
            origem = m.group(1).strip()
            frase = re.split(r'(?<=[a-zà-ú)\]])[.;]\s+|\(sugest[ãa]o:(?:[^()]|\([^()]*\))*\)', linha[:m.start()])[-1]
            onde = (frase.strip()[-230:] + f' (sugestão: {origem})')[-330:]
            chave = f'fonte {origem[:40]}: {frase.strip()[:40]}'
            assuntos = [a for a, p in ASSUNTOS.items() if re.search(p, frase, re.I)]
            compra = numero_da_compra(origem)
            if re.search(r'[úu]ltima compra', origem, re.I):
                if falta := confere_ultima_compra(origem, frase, caso):
                    achar('5-invencao', 'reprova', onde, falta, chave)
                continue
            if compra and compra not in parecidas and compra not in do_pedido:
                achar('5-invencao', 'reprova', onde, 'A compra citada como origem não está no pedido nem entre as compras parecidas dos casos.', chave)
                continue
            if compra:
                textos = [x for x in parecidas.get(compra, ()) if arquivo(x)]
            elif re.match(r'texto padr[ãa]o', origem, re.I):
                quais = next(v for k, v in FORMATOS.items() if re.search(k, origem, re.I))
                textos = sorted(glob.glob(os.path.join(RAIZ, 'formatos', quais + '.txt')))
            else:
                if re.search(r'14\.133|Complementar', origem) and (falta := _a_lei_fala(origem, assuntos)):
                    achar('5-invencao', 'reprova', onde, f'O artigo citado como origem não fala de {falta}.', chave)
                continue
            if not textos:
                continue
            corpo = ' '.join(map(arquivo, textos))
            fora = [a for a in assuntos if not re.search('garantia' if a == 'garantia da contratação' else ASSUNTOS[a], corpo, re.I)]
            la = set().union(*map(medidas_de, textos))
            sem = [x for x in medidas(frase) if x not in la and x[0] not in caso.numeros]
            if fora:
                achar('5-invencao', 'reprova', onde, f'A origem citada não fala de {fora[0]}.', chave)
            elif sem:
                falta = ' nem '.join(nu(v) + {'%': '%', 'mes': ' meses', 'dia': ' dias', 'hor': ' horas'}.get(u, ' ' + u) for v, u in sem)
                achar('5-invencao', 'reprova', onde, f'A origem citada não traz {falta}.', chave)


# ---------------------------------------------------------------- decreto revogado
MESES = {m: i + 1 for i, m in enumerate('janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro'.split())}


@functools.lru_cache(maxsize=None)
def revogado_na_base(numero, ano):
    """(data em que caiu, quem revogou), pela nota no alto do decreto municipal. Só com o ano, vale do ano seguinte em diante."""
    if (numero, ano) not in leis.decretos_municipais():
        return None
    topo = leis.git('show', f'origin/main:{leis.BASE}/decretos_contagem/decreto_{numero}_{ano}.md')[:1500]
    m = re.search(r'^[\s*"“]*Revogad[oa]\s+pel[oa]\s+(Decreto[^\n]{0,60}?(\d{4}))\b', topo, re.I | re.M)
    if not m:
        return None
    d = re.search(r'(\d{1,2})º?\s+(?:de\s+)?([a-zç]+)\s+de\s+(\d{4})', m.group(1), re.I)
    if d and d.group(2).lower() in MESES:
        return dt.date(int(d.group(3)), MESES[d.group(2).lower()], int(d.group(1))), ' '.join(m.group(1).split())
    return dt.date(int(m.group(2)) + 1, 1, 1), ' '.join(m.group(1).split())


# Apontado como revogado num documento julgado. A norma não foi lida, porque o portal do Planalto não respondeu, e por isso fica como suspeita.
REVOGACAO_NAO_LIDA = {('6296', '2007'): 'o Decreto 12.031/2024 o teria revogado'}


def confere_decretos(t, data, achar):
    for m, tipo, esfera, n, ano in leis.normas(t):
        d = n.replace('.', '')
        if tipo == 'decreto' and (d, ano) in REVOGACAO_NAO_LIDA and data.year >= 2025 and not leis.HISTORIA.search(t[max(0, m.start() - 60):m.end() + 20].lower()):
            achar('3-lei', 'suspeita', trecho(t, m.start(), m.end()), f'Decreto {n}/{ano}: {REVOGACAO_NAO_LIDA[(d, ano)]}. Conferir.', m.group())
        if tipo != 'decreto' or not ano or esfera == 'federal' or (d, ano) in leis.MUNICIPAIS_REVOGADOS or (d, ano) in leis.DECRETOS_FEDERAIS_REVOGADOS:
            continue
        r = revogado_na_base(d, ano)
        if r and data >= r[0] and not leis.HISTORIA.search(t[max(0, m.start() - 120):m.end() + 120].lower()):
            achar('3-lei', 'alteracao', trecho(t, m.start(), m.end()), f'Decreto municipal {n}/{ano} revogado pelo {r[1]}.', m.group())


# ---------------------------------------------------------------- cota da pequena empresa
PEQUENA = r'microempresa|pequen[ao]s? (?:empresa|porte)|\bME\b|\bEPP\b|\bcotas?\b'
RESERVA = r'\bcotas?\b[^.]{0,60}(?:reservad|at[ée] \d+\s*%|de \d+\s*%|para (?:micro|pequena))|reserva\w*[^.]{0,40}\bcota'
SEM_COTA = r'n[ãa]o (?:se reserva|haver[áa]|ter[áa]|h[áa]|se aplica|cabe)|sem cota|aprendiz|dispensad'
COTA_COM_NUMERO = (r'\bcota\b[^.]{0,120}?\b(?:de|com|:)\s*\d[\d.]*\s+(?!%|por cento)[a-zà-ú]{3,}|\d[\d.]*\s+[a-zà-ú]+[^.]{0,30}(?:reservad|para a cota)'
                   r'|x\s*25\s*%\s*=')


def teto_da_exclusiva(data):
    return 137634.36 if data >= dt.date(2027, 1, 1) else 80000.0


def confere_cota(t, linhas, caso, achar):
    """LC 123, art. 48, I (item só para pequena empresa) e III (cota de até 25% em bem que se divide)."""
    teto = teto_da_exclusiva(caso.data)
    totais = [v for v in caso.totais_do_item.values() if v]
    todos_cabem = bool(totais) and all(max(v) <= teto for v in totais)
    nenhum_cabe = bool(totais) and all(min(v) > teto for v in totais)
    forma = liso(str(caso.entrada.get('forma_da_compra', '')) + ' ' + str(caso.compra.get('forma', '')))
    direta = re.search(r'dispensa|inexigib|credenciamento|direta', forma)
    por_lote = re.search(r'\blotes?\b', ' '.join(str(i.get('texto', '')) for i in caso.itens), re.I)
    frases = [f for x in paragrafos(linhas, t) for f in re.split(r'(?<=[a-zà-ú)])\.\s+', x) if re.search(PEQUENA, f, re.I)]

    def diz(gravidade, frase, explicacao, chave):
        achar('3-lei', gravidade, ' '.join(frase.split())[:300], explicacao, chave)

    reserva = [f for f in frases if re.search(RESERVA, f, re.I) and not re.search(SEM_COTA, f, re.I)]
    for f in reserva:
        for m in re.finditer(r'\bcotas?\b[^.%]{0,70}?(\d+)\s*(?:\([^)]*\)\s*)?%', f, re.I):
            if int(m.group(1)) > 25:
                diz('alteracao', f, f'A cota passa de 25% (LC 123, art. 48, III): {m.group(1)}%.', f'cota de {m.group(1)}%')
    if reserva:
        com_numero = re.search(COTA_COM_NUMERO, ' '.join(linhas), re.I) \
            or any(coluna(cab, r'^(?:cota|participa)') is not None for cab, _ in tabelas(linhas))
        if not com_numero:
            diz('alteracao', reserva[0], 'A cota da pequena empresa não diz a quantidade reservada.', 'cota sem quantidade')
        if todos_cabem and not por_lote and not direta and not re.search(r'\bse\b', reserva[0]):
            diz('alteracao', reserva[0], f'Todos os itens ficam até R$ {brl(teto)}. Eles são só para pequena empresa, e não levam cota (LC 123, art. 48, I).',
                'cota em item exclusivo')
        if not caso.de_bem and not direta:
            diz('suspeita', reserva[0], 'A cota de até 25% é para compra de bem que se divide, e esta compra é de serviço (LC 123, art. 48, III).', 'cota em serviço')
    for f in frases:
        geral = re.search(r'(?:disputa|participa[çc][ãa]o|licita[çc][ãa]o|certame|preg[ãa]o|contrata[çc][ãa]o)[^.]{0,60}exclusiv|todos os itens[^.]{0,60}exclusiv', f, re.I)
        nega = re.search(r'n[ãa]o (?:ser[áa]|é|h[áa]|haver[áa]|s[ãa]o)[^.]{0,50}exclusiv|disputa (?:é|ser[áa]) aberta', f, re.I)
        condicional = re.search(r'\b(?:se|salvo|quando|caso) o? ?(?:valor|pre[çc]o|item)', f, re.I)
        if condicional or por_lote or '[' in f or re.search(r'\bitens? \d|\blotes?\b', f, re.I):
            continue
        if geral and not nega and nenhum_cabe and not direta:
            diz('alteracao', f, f'A disputa só para pequena empresa vale até R$ {brl(teto)} por item, e todos os itens passam disso (LC 123, art. 48, I).',
                'exclusiva acima do teto')
        if nega and todos_cabem and not direta and not re.search(r'art\.? 49', f, re.I):
            diz('alteracao', f, f'Todos os itens ficam até R$ {brl(teto)}, e a disputa deveria ser só para pequena empresa (LC 123, art. 48, I).',
                'aberta abaixo do teto')
        if re.search(r'prefer[êe]nc', f, re.I) and todos_cabem and 'dispensa' in forma and re.search(r'compra|contrata[çc]', f, re.I):
            diz('suspeita', f, 'A lei diz "preferencialmente" e manda aplicar também a disputa exclusiva (LC 123, art. 49, IV). Conferir qual das duas o aviso segue.',
                'preferência na dispensa')
    numero = r' (?:de|com|:)\s*(\d[\d.]*)'
    m = re.search(r'cota reservada' + numero + r'\D[^.]{0,60}?cota principal' + numero, t, re.I) \
        or re.search(r'cota principal' + numero + r'\D[^.]{0,60}?cota reservada' + numero, t, re.I)
    if m and len(caso.quantidades) == 1:
        a, b, q = num(m.group(1).rstrip('.')), num(m.group(2).rstrip('.')), float(caso.quantidades[0][0])
        if a + b != q:
            achar('1-numero', 'reprova', trecho(t, m.start(), m.end(), 30), f'As duas cotas somam {nu(a + b)}, e a entrada traz {nu(q)}.', 'soma das cotas')
        elif min(a, b) > 0.25 * q + 1:
            diz('alteracao', trecho(t, m.start(), m.end(), 30), f'A cota reservada passa de 25% de {nu(q)} (LC 123, art. 48, III).', 'cota maior que 25%')


# ---------------------------------------------------------------- motivo da compra
PUBLICO = (r'pacient|usuari|alun|crianc|idos|servidor|equipe|funcionari|guardas?$|agentes?$|publico$|populac|cidad|morador|visitant|familia|gestant|bebes?$|recem'
           r'|professor|estudant|motorist|atleta|pessoas?$')
LUGAR_DO_MOTIVO = (r'escol|hospita|postos?$|clinic|creche|regiona|salas?$|recepc|cozinh|almoxarif|depositos?$|laborator|farmaci|ambulator|bairro|pracas?$|parques?$'
                   r'|ruas?$|predio|sedes?$|setor|unidades?$|ginasi|teatro|bibliotec|cemiterio|garag|patios?$|externa')
# palavras que só montam a frase e não afirmam fato nenhum
MOLDURA = set("""secretaria municipal municipio prefeitura contagem precisa precisam necessita compra contratacao aquisicao servico servicos produto produtos item itens material
materiais trabalho para como esse esses essa essas este esta estes isso eles elas dele dela deles delas pelo pela pelos pelas quando onde porque tambem ainda sem falta
fica ficam ficar sera serao pode podem deve devem feito feita feitos feitas fazer parado parada parados paradas prejudicado prejudicada prejudicados prejudicadas
necessario necessaria necessarios necessarias adequado adequada adequados adequadas inclusive entre cada todo toda todos todas mais menos muito novo nova usado usada
usados usadas utilizado utilizada utilizados utilizadas sendo tamanho tamanhos tipo unidade
forem foram seja sejam suas seus outras outros qualquer desde durante consegue meios afetado afetados afetada afetadas atrapalha limitados limitadas""".split())
MES = r'janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro'
POR_PALAVRA = (r'dois|duas|tr[êe]s|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta'
               r'|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzent[oa]s|trezent[oa]s|quatrocent[oa]s|quinhent[oa]s|mil|e')


def numeros_do_motivo(t):
    """[(valor, início, fim)]. 'Uma' só é número quando conta: uma delas, uma só, apenas uma."""
    achados = [(num(m.group()), m.start(), m.end()) for m in re.finditer(N, t)]
    for m in re.finditer(r'\b(?:(?!e\b)(?:' + POR_PALAVRA + r'))(?:\s+(?:' + POR_PALAVRA + r'))*\b', t, re.I):
        v = extenso(re.sub(r'\s+e$', '', m.group()))
        if v is not None:
            achados.append((v, m.start(), m.end()))
    achados += [(1.0, m.start(), m.end()) for m in re.finditer(r'\buma? (?:del[ae]s|s[óo]|[úu]nic[oa])\b|\b(?:apenas|somente) uma?\b', t, re.I)]
    return sorted(achados, key=lambda x: x[1])


def confere_motivo(motivo, pedido, itens, achar):
    """O motivo só afirma o que o pedido disse. pedido é o texto da entrada, e itens é [(texto, quantidade)].

    Número ou data de fora reprova. Palavra de uso, lugar ou público de fora é suspeita, porque o programa não sabe se ela é só o nome da coisa dito de outro jeito.
    """
    t = ' '.join(re.sub(r'[^.]*\(sugest[ãa]o:(?:[^()]|\([^()]*\))*\)', ' ', motivo).split())       # a sugestão com origem é conferida em confere_fontes
    pedido = ' '.join([pedido] + [f'{x} {nu(q)}' for x, q in itens])
    do_pedido = {v for v, _, _ in numeros_do_motivo(pedido)}
    soma = float(sum(q for _, q in itens))
    for m in re.finditer(r'\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b', t):
        if m.group() not in pedido:
            achar('5-invencao', 'reprova', trecho(t, m.start(), m.end(), 60), f'A data {m.group()} não está no pedido.', f'motivo data {m.group()}')
    t = re.sub(r'\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b', ' ', t)
    for v, ini, fim in numeros_do_motivo(t):
        volta = trecho(t, ini, fim, 60)
        if v not in do_pedido and v != soma:
            achar('5-invencao', 'reprova', volta, f'O número {nu(v)} não está no pedido.', f'motivo número {nu(v)}')
            continue
        depois = raizes(' '.join(re.split(r'[.,;:]|\be\b', t[fim:fim + 70])[0].split()[:5]), set())
        pontos = [len(depois.intersection(raizes(x, set()))) for x, _ in itens]
        if not pontos or not max(pontos):
            continue
        perto = [itens[i] for i, p in enumerate(pontos) if p == max(pontos)]
        justo = min(perto, key=lambda x: len(raizes(x[0], set()) - depois))         # entre os empatados, o item com menos palavra sobrando
        certos = {float(justo[1])} | {float(sum(q for _, q in perto))} | {n for x, _ in perto for n, _, _ in numeros_do_motivo(x)}
        if v not in certos and v != soma:
            achar('1-numero', 'reprova', volta, f'O motivo diz {nu(v)}, e o pedido traz {nu(justo[1])} em "{justo[0][:60]}".', f'motivo quantidade {nu(v)}')
    for m in re.finditer(r'\b(' + MES + r')\b', t, re.I):
        if not re.search(r'\b' + m.group(1) + r'\b', pedido, re.I):
            achar('5-invencao', 'reprova', trecho(t, m.start(), m.end(), 60), f'O pedido não fala em {m.group(1).lower()}.', f'motivo data {m.group(1).lower()}')
    sabidas, fora = raizes(pedido, set()), {'público': [], 'lugar': [], 'uso': []}
    for m in re.finditer(r'[A-Za-zÀ-ú]{4,}', t):
        p = liso(m.group())
        if p in MOLDURA or p[:5] in sabidas or re.fullmatch(MES + '|' + POR_PALAVRA, m.group(), re.I):
            continue
        tipo = 'público' if re.match(PUBLICO, p) else 'lugar' if re.match(LUGAR_DO_MOTIVO, p) else 'uso'
        if p not in map(liso, fora[tipo]):
            fora[tipo].append(m.group())
    for tipo, palavras in fora.items():
        if palavras:
            achar('5-invencao', 'suspeita', t[:300], f'Palavra de {tipo} que não está no pedido: {", ".join(palavras)}.', f'motivo {tipo}: {", ".join(palavras)}')


# ---------------------------------------------------------------- a régua sobre as regras antigas
def pela_regua(a, perguntas):
    """Peso novo de um achado antigo: lei errada é alteração (373), e o que não bate segue a regra b (382). None quando a pergunta existe."""
    if a.gravidade != 'reprova' or a.regra[0] not in '123':
        return a
    if a.regra[0] == '3':
        a.gravidade = 'alteracao'
        return a
    ditos = [num(m.group()) for m in re.finditer(N, a.chave) if num(m.group()) >= 10]
    if ditos and coberto(perguntas, *ditos):
        return None
    if 'entrada' not in a.explicacao and 'esperada' not in a.explicacao and not cabe(perguntas):
        a.gravidade = 'alteracao'
        a.explicacao += ' ' + nota(perguntas)
    return a
