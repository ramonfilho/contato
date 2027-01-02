"""MUDANÇAS 14 e 15. A ordem das 5 perguntas e a Decisão 386, sem IA.

14 ordem    primeiro o que muda quantidade e preço, depois o que a lei, o decreto ou o formulário exige, e por último o resto.
            Vale na hora de cortar em 5 e na hora de numerar. Troca o fecha() da lista_curta.py, que ordenava só pelo assunto.
15 exigido  o lugar aberto que é exigido e não tem pergunta ganha uma. Com a lista cheia, sai a pergunta do resto.
            Se as 5 são de quantidade, preço ou exigido, o ponto entra em uma delas, com "Informe também".
O que é exigido vem da tabela CAMPOS do conferidor (confere/regua.py), que segue o_que_e_exigido.txt.
"""
import re

import textos as tx  # noqa: F401
import lista_curta
import regua

LUGAR = re.compile(r'\[ABERTO(?: (\d+))?: ?([^\]]*)\]')
# reprova na hora por outra regra do guia: o caminho da compra (parte 5, item 3), o fabricante (a2) e a aprovação de quem está fora do plano
TAMBEM_EXIGE = r'já se gastou|já gastou|gasto (?:de|do|em|no) (?:\d{4}|ano)|mesmo ramo|fabricante|fora do plano|cabe o pregão|modalidade|não admite pregão'
# o que entra no preço da empresa, mesmo quando a IA chamou a pergunta de objeto ou de prazo
MUDA_O_PRECO = r'preço|custo|frete|combustível|quilomet|R\$|porte das|árvores têm'
PERGUNTA = {
    'previsão no plano anual': ('objeto', 'A compra está no plano de contratações anual? (a) sim (b) não, e será pedida a aprovação do Secretário de Planejamento'),
    'custo de alugar ou assinar': ('preço', 'Qual é o custo da outra opção, de comprar ou de alugar, pelo mesmo período? (a) informo agora (b) será feita pesquisa'),
    'valores e fontes da pesquisa de preços': ('preço', 'De onde vieram os preços, em que data, e quantos valem por item? (a) três ou mais, informando quais (b) menos de três, com justificativa'),
    'dotação': ('verba', 'Qual é a dotação desta compra, com a natureza da despesa e a fonte?'),
    'preço ou valor': ('preço', 'Qual é o preço de cada item e o valor total?'),
    'conta da quantidade': ('quantidade', 'Como se chegou à quantidade de cada item? Informe os números.'),
    'quantidade': ('quantidade', 'Qual é a quantidade de cada item?'),
    'prazo do contrato': ('prazo', 'Por quanto tempo vale o contrato? (a) 12 meses (b) outro prazo'),
    'prazo de entrega ou de início': ('prazo', 'Em quanto tempo a empresa entrega ou começa, depois da ordem da prefeitura? (a) informo o prazo em dias úteis (b) informo a data'),
    'cronograma': ('objeto', 'Como a entrega se divide? (a) de uma vez só (b) em partes, informando quantas e de quanto em quanto tempo'),
    'local e horário': ('objeto', 'Em que lugar, dias e horário a prefeitura recebe a entrega ou o serviço?'),
    'prazo de pagamento': ('prazo', 'Em quanto tempo a prefeitura paga, depois da nota fiscal? (a) 30 dias corridos (b) outro prazo'),
}
JUNTA = {'previsão no plano anual': 'se a compra está no plano anual', 'dotação': 'a dotação, com a natureza e a fonte', 'prazo do contrato': 'o prazo do contrato',
         'prazo de entrega ou de início': 'o prazo de entrega ou de início', 'cronograma': 'como a entrega se divide', 'local e horário': 'o lugar, os dias e o horário de recebimento',
         'prazo de pagamento': 'o prazo de pagamento', 'preço ou valor': 'o preço de cada item', 'quantidade': 'a quantidade de cada item', 'conta da quantidade': 'a conta da quantidade',
         'custo de alugar ou assinar': 'o custo da outra opção', 'valores e fontes da pesquisa de preços': 'as fontes e as datas dos preços'}


def _lugares(docs):
    """(documento, número ou None, rótulo, o que vem antes na linha) de cada lugar aberto."""
    for d, t in docs.items():
        for m in LUGAR.finditer(t):
            yield d, int(m.group(1)) if m.group(1) else None, ' '.join(m.group(2).split()), t[t.rfind('\n', 0, m.start()) + 1:m.start()]


def campo(rotulo, frase, doc):
    nome, exige, _, padrao = regua.campo_do(rotulo, frase, doc)
    if nome is None and re.search(r'hor[áa]rio', rotulo, re.I) and doc == 'termo':      # "horário de recebimento" escrito de outro jeito
        return 'local e horário', 'sim', r'local|endere|hor[áa]rio'
    return nome, exige, padrao


def ordem(p, docs):
    """0 muda quantidade ou preço, 1 é exigido, 2 é o resto."""
    if p[1] in ('quantidade', 'preço') or re.search(MUDA_O_PRECO, p[2], re.I) and p[1] in ('prazo', 'objeto'):
        return 0
    if re.search(TAMBEM_EXIGE, p[2], re.I) or any(n == p[0] and campo(r, f, d)[1] == 'sim' for d, n, r, f in _lugares(docs)):
        return 1
    return 2


def fecha(documentos, lista):
    """O mesmo contrato do fecha() da lista_curta.py: (documentos, lista final, o que mudou)."""
    perguntas, vistos = [], set()
    for p in lista_curta.le(lista):
        if p[0] not in vistos:
            vistos.add(p[0])
            perguntas.append(p)
    perguntas.sort(key=lambda p: (ordem(p, documentos), lista_curta.ORDEM.index(p[1])))
    ficam, saem = perguntas[:lista_curta.MAXIMO], perguntas[lista_curta.MAXIMO:]
    novo, sem_pergunta = {p[0]: i for i, p in enumerate(ficam, 1)}, set()

    def troca(m):
        n = int(m.group(1))
        if n in novo:
            return f'[ABERTO {novo[n]}: '
        if n not in vistos:
            sem_pergunta.add(n)
        return '[ABERTO: '

    documentos = {k: lista_curta.ABERTO.sub(troca, t) for k, t in documentos.items()}
    return documentos, ''.join(f'{i}. {p[2]}\n' for i, p in enumerate(ficam, 1)), {
        'perguntas_da_ia': len(perguntas), 'cortadas_pelo_programa': [p[1] + ': ' + p[2] for p in saem], 'assuntos': [p[1] for p in ficam], 'abertos_que_perderam_o_numero': sorted(sem_pergunta)}


lista_curta.fecha = fecha


def faltam(docs, textos_das_perguntas):
    """{campo exigido: [(documento, rótulo)]} dos lugares abertos sem pergunta que nenhuma pergunta cobre."""
    saida = {}
    for d, n, r, f in _lugares(docs):
        nome, exige, padrao = campo(r, f, d)
        if n or exige != 'sim' or nome == 'motivo do fabricante' or 'campo fixo' in r:
            continue
        if padrao and any(re.search(padrao, q, re.I) for q in textos_das_perguntas) and nome != 'local e horário':
            continue
        if nome == 'local e horário' and any(re.search(r'hor[áa]rio' if re.search(r'hor[áa]rio', r, re.I) else r'local|lugar|endere', q, re.I) for q in textos_das_perguntas):
            continue
        if nome == 'previsão no plano anual' and (regua.diz_do_plano(docs[d], regua.NO_PLANO) or regua.diz_do_plano(docs[d], regua.FORA_DO_PLANO)):
            continue        # o estudo já diz se está no plano, e o número da linha não é exigido
        saida.setdefault(nome, []).append((d, r))
    return saida


ROTULO = {'horário': 'horário de recebimento', 'local e horário': 'local e horário de recebimento', 'prazo de entrega ou de início': 'prazo de entrega', 'prazo do contrato': 'prazo do contrato',
          'prazo de pagamento': 'prazo de pagamento', 'preço ou valor': 'valor total', 'dotação': 'dotação', 'cronograma': 'cronograma da entrega'}


def escondidos(docs, pergs):
    """A frase que diz "a combinar" ou "conforme a necessidade" no lugar do dado, e o termo que não fala de horário, ganham o lugar aberto."""
    if 'termo' not in docs:
        return docs, pergs, []
    achados, feitos = [], []
    regua.confere_escondidos(docs['termo'].split('\n'), 'termo', [p['texto'] for p in pergs], lambda regra, gravidade, trecho, explicacao, chave: achados.append((trecho, chave)))
    for trecho, chave in achados:
        t, nome = docs['termo'], chave.replace('escondido ', '').replace('falta ', '')
        if chave.startswith('falta'):       # o termo não fala de horário: o lugar vai para a linha do local
            m = re.search(r'(?mi)^\s*\d[\d.]*\.? [^|\n]*\b(?:local|locais|endereço|entregue|executado)\b[^|\n]*\.$', t)
            if not m or re.search(r'digital|eletrônic|site', m.group()):
                continue
            fim = m.end()
        else:
            i = t.find(trecho[:120])
            if i < 0:
                continue
            ponto = re.search(r'[.;](?=\s|$)|$', t[i + len(trecho[:120]):], re.M)
            fim = i + len(trecho[:120]) + ponto.end()
        docs['termo'] = t[:fim].rstrip() + f" {'O' if nome not in ('dotação',) else 'A'} {ROTULO[nome]} é: [ABERTO: {ROTULO[nome]}]." + t[fim:]
        feitos.append({'documento': 'termo', 'frase': trecho[:160], 'lugar': ROTULO[nome]})
    return docs, pergs, feitos


def exigido(docs, pergs):
    """Dá pergunta a cada campo exigido que ficou aberto. pergs é a lista de {'n', 'assunto', 'texto'}. Devolve (docs, pergs, registro)."""
    feitos = []
    for nome, onde in faltam(docs, [p['texto'] for p in pergs]).items():
        assunto, texto = PERGUNTA[nome]
        saiu = None
        if len(pergs) >= lista_curta.MAXIMO:
            menores = [p for p in pergs if ordem((p['n'], p['assunto'], p['texto']), docs) == 2]
            if menores:
                saiu = menores[-1]
                pergs.remove(saiu)
                docs = {d: re.sub(rf"\[ABERTO {saiu['n']}: ?", '[ABERTO: ', t) for d, t in docs.items()}
        if len(pergs) < lista_curta.MAXIMO:
            n, como = max([p['n'] for p in pergs] + [100]) + 1, 'pergunta nova'
            pergs.append({'n': n, 'assunto': assunto, 'texto': texto})
        else:
            do_assunto = [p for p in pergs if p['assunto'] == assunto] or [p for p in pergs if p['assunto'] not in ('quantidade', 'preço')] or pergs
            p, como = do_assunto[-1], 'entrou em outra pergunta'
            p['texto'] += ('' if p['texto'][-1] in '.?!' else '.') + f' Informe também {JUNTA[nome]}.'
            n = p['n']
        for d, r in onde:
            docs[d] = re.sub(r'\[ABERTO: ?' + re.escape(r) + r'\]', f'[ABERTO {n}: {r}]', docs[d])
        feitos.append({'campo': nome, 'lugares': [r for _, r in onde], 'como': como, 'saiu': saiu and saiu['texto']})
    return docs, pergs, feitos
