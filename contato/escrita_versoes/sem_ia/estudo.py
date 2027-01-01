"""Monta o estudo técnico preliminar, na ordem do guia do Decreto Municipal nº 832/2023, com as 13 partes da lei."""
import re

import blocos as b
import frase_da_solucao as frase
from documento import escreve
from leitura import maiuscula, minuscula, ponto
from mudancas import ATE, M
from numeros import data_br, dinheiros


def sem_equipe_propria(c):
    """Mudança 3: o texto não põe na boca do pedido o que ele não disse."""
    if M < 3:
        return 'O pedido parte de que a prefeitura não faz este serviço com a equipe que tem.'
    f = next((f for f in c.frases_do_motivo() if re.search(r'independente|sem vínculo|isent', f)), '')
    return f'Não serve aqui, por este motivo: {minuscula(f)}' if f else 'O pedido não traz equipe própria para este serviço.'


def opcoes(c):
    """As saídas possíveis, por tipo de compra. O custo só aparece quando a entrada traz."""
    e, d = c.e, c.dados
    motivo = ' '.join(c.frases_do_motivo())
    sem_equipe = next((f for f in c.frases_do_motivo() if re.search(r'não tem (?:técnico|médico|ferramenta|equipe)|não tem ferramenta|depende[mr]? d', f)), '')
    O = []
    compra_ou_aluga = bool(e.norma(r'comprar com alugar')) or (c.tipo == 'bem' and d.get('duravel') and c.familia == 'eletro')
    if c.tipo == 'bem':
        if c.familia == 'software':
            O.append(('Usar programa gratuito ou ficar como está', 'Não tem gasto com licença. Mas mantém o problema descrito na parte 2.'))
            O.append(('Assinar o programa por período', 'O gasto é menor no começo e se repete enquanto durar o uso. Quando a assinatura acaba, o uso acaba.'))
            O.append(('Comprar a licença', 'O gasto é maior no começo, e o direito de uso fica com a prefeitura, como o pedido descreve.'))
        else:
            if d.get('duravel'):
                O.append(('Continuar com o que existe ou consertar', 'Só serve quando o equipamento atual ainda cumpre a função e chega para todos. O motivo da compra, na parte 2, mostra que não é o caso.'))
                O.append(('Alugar', 'O gasto se repete todo mês, e o bem volta para o dono no fim.' if compra_ou_aluga else 'O equipamento é de uso pessoal e se ajusta ao corpo de cada um. Por isso o aluguel não serve.'))
            else:
                O.append(('Usar o estoque', 'Só serve quando há sobra. O motivo da compra, na parte 2, mostra que a prefeitura precisa repor o produto.'))
                O.append(('Alugar ou consertar', 'Não existe para este objeto, porque ele se gasta no uso.'))
            if c.srp:
                O.append(('Comprar tudo de uma vez', 'Exige lugar para guardar a quantidade inteira e dinheiro para pagar tudo no começo. O que sobrar pode vencer.' if d.get('validade') else 'Exige lugar para guardar a quantidade inteira e dinheiro para pagar tudo no começo.'))
                O.append(('Registrar preços e comprar aos poucos', 'A prefeitura pede conforme o consumo, paga só o que pedir e não fica obrigada a comprar tudo.'))
            elif c.unica:
                O.append(('Registrar preços para comprar aos poucos', 'Serve quando a necessidade se repete e a quantidade não é certa. Aqui a quantidade é certa, e a entrega é uma só.'))
                O.append(('Comprar uma vez, com entrega única', 'Atende toda a necessidade com um contrato e uma conferência.'))
            else:
                O.append(('Registrar preços para comprar aos poucos', 'Serve quando não se sabe quanto e quando comprar. Aqui a quantidade e as datas são certas.'))
                O.append(('Comprar com entregas em data certa', 'O fornecedor sabe quanto e quando entregar, e a prefeitura não precisa guardar tudo.'))
    elif c.credenciamento:
        O.append(('Fazer com equipe própria', 'Depende de pessoal, lugar e equipamento. ' + (sem_equipe or sem_equipe_propria(c))))
        O.append(('Contratar uma empresa só, por pregão', 'A prefeitura fica presa a uma empresa e à capacidade dela.'))
        O.append(('Credenciar todas as que cumprem as exigências', 'Várias empresas atendem ao mesmo tempo, em condições iguais. Se uma falta, outra atende.'))
    elif c.tipo == 'locacao':
        O.append(('Comprar', 'O bem fica com a prefeitura, que paga tudo no começo e assume manutenção, seguro, reserva e venda no fim da vida.'))
        O.append(('Alugar', 'O gasto é mensal. A manutenção e a troca do que parar ficam com a empresa.'))
    else:
        propria = 'Depende de pessoal, material e equipamento próprios. '
        if e.compra_do_bem and e.compra_do_bem.texto:
            propria = 'A prefeitura compra os bens, contrata o pessoal e assume manutenção, seguro e reserva. ' + e.compra_do_bem.texto
        elif sem_equipe:
            propria += sem_equipe
        else:
            propria += sem_equipe_propria(c)
        O.append(('Fazer com equipe própria', propria))
        if c.srp:
            O.append(('Contratar uma quantidade fixa', 'Serve quando se sabe quanto vai ser usado. Aqui a demanda muda ao longo do ano e vem de mais de um órgão.' if c.varias else 'Serve quando se sabe quanto vai ser usado. Aqui a demanda muda ao longo do ano.'))
            O.append(('Registrar preços e pedir conforme a necessidade', 'A prefeitura paga só o que pedir, e cada órgão usa a parte dele.' if c.varias else 'A prefeitura paga só o que pedir.'))
        else:
            O.append(('Contratar empresa especializada', 'A empresa entra com pessoal, material e equipamento, e a prefeitura paga pelo que for feito e aceito.'))
    return O, compra_ou_aluga


def mesmo_tipo(c, texto):
    """A compra parecida é do mesmo tipo de objeto, pela lista? Sem tipo, a resposta é não."""
    import lista_por_objeto as L
    nome = L.tipo_da_lista([texto], c.tipo)[0]
    return nome != 'sem tipo na lista' and nome == L.tipo_da_lista([i.texto for i in c.e.itens], c.tipo)[0]


def mercado(c):
    e = c.e
    O, compra_ou_aluga = opcoes(c)
    o = [f'Foram vistas {["", "uma opção", "duas opções", "três opções", "quatro opções"][len(O)]}.', b.lista([f'{n}. {t}' for n, t in O])]
    escolhida = O[-1][0]
    o.append(f'A opção escolhida é a última: {minuscula(escolhida)}. ' + motivo_da_escolha(c))
    if compra_ou_aluga:
        o += comprar_ou_alugar(c)
    elif M >= 4 and c.familia == 'software' and c.tipo == 'bem':
        custo = c.q.aberto('custo da assinatura', 'aluguel', 'Quanto custaria assinar as licenças pelo mesmo período, em vez de comprar? O estudo precisa comparar os dois custos.')
        o.append(f'Comparação dos custos. Comprar custa {c.total_texto.split(" (")[0]}. Assinar pelo mesmo período custaria {custo}.')
    p = e.parecida
    d_parecida = data_br(p['data_dela'].texto) if p.get('data_dela') else None
    # a compra parecida é sempre mais antiga. Se não for, pode ser a própria compra, e não entra
    if p.get('compra') and p['compra'].texto and not (d_parecida and d_parecida >= e.data):
        quando = f', de {p["data_dela"].texto.rstrip(".")}' if p.get('data_dela') and p['data_dela'].texto else ''
        org = f', {p["orgao"].texto.rstrip(".")}' if p.get('orgao') and p['orgao'].texto else ''
        dif = p.get('o_que_ela_tem_de_diferente')
        serve = ('Ela serve de exemplo da forma de contratar, porque o objeto é outro.' if dif and re.search(r'outro assunto|(?:serviço|produto|objeto) é', dif.texto) else
                 'Ela mostra que há empresas que atendem este tipo de objeto.')
        if M >= 3:
            serve = ('O objeto é do mesmo tipo, e ela mostra que há empresas para ele.' if mesmo_tipo(c, p['compra'].texto) else
                     'O objeto é outro. Ela só serve de exemplo da forma de contratar.')
        o.append(f'Compra parecida encontrada: {p["compra"].texto.rstrip(".")}{org}{quando}. {serve} O que muda em relação a ela: {minuscula(ponto(dif.texto)) if dif and dif.texto else "nada anotado."}')
    else:
        o.append('Nenhuma compra parecida e mais antiga foi encontrada na base de compras de Contagem.')
    return o


def motivo_da_escolha(c):
    tec = {'bem': 'No lado técnico, ela entrega o produto com a especificação que o pedido descreve.',
           'servico': 'No lado técnico, ela põe no serviço quem já tem pessoal e equipamento para ele.',
           'locacao': 'No lado técnico, ela garante bem em condição de uso o tempo todo, porque a empresa troca o que parar.'}[c.tipo]
    if c.sem_custo:
        eco = 'No lado econômico, ela não custa nada para a prefeitura.'
    elif c.srp:
        eco = 'No lado econômico, a disputa baixa o preço, e a prefeitura só paga o que pedir.'
    elif c.credenciamento:
        eco = 'No lado econômico, o preço é igual para todos, e a prefeitura só paga o atendimento feito.'
    else:
        eco = 'No lado econômico, a disputa entre empresas baixa o preço, e o pagamento só sai depois da entrega aceita.'
    return tec + ' ' + (ATE >= 2 and frase.lado_economico(c) or eco)


def comprar_ou_alugar(c):
    """Art. 44 da Lei 14.133: compara os custos quando dá para comprar ou alugar."""
    e, q = c.e, c.q
    total = c.total_texto.split(' (')[0] if not c.preco_diverge else c.total_texto
    o = ['Comparação entre comprar e alugar (Lei nº 14.133/2021, art. 44).']
    if c.tipo == 'bem':
        custo = q.aberto('custo do aluguel', 'aluguel', 'Quanto custaria alugar em vez de comprar? A lei pede essa comparação (Lei 14.133, art. 44).')
        o[0] += f' Comprar custa {total}. Alugar custaria {custo}. O uso se repete e o bem dura vários anos. Por isso a compra é a opção indicada, se o custo do aluguel confirmar.'
    else:
        if e.compra_do_bem and e.compra_do_bem.texto:
            anual = 'por ano' in e.compra_do_bem.texto and (c.meses or 0) == 12
            menor = anual and c.totais and max(c.totais) < max(dinheiros(e.compra_do_bem.texto))
            fim = ('Contratar é mais vantajoso, porque custa menos por ano e já inclui a manutenção e a reserva.' if menor else
                   'A opção mais vantajosa é ' + q.aberto('comprar ou contratar', 'aluguel', 'Comparados os custos, o que é mais vantajoso (Lei 14.133, art. 44)?', ['Comprar', 'Contratar']) + '.')
            o[0] += f' {e.compra_do_bem.texto} Contratar custa {total}. {fim}'
        else:
            custo = q.aberto('custo da compra', 'aluguel', 'Quanto custaria comprar os bens em vez de alugar? A lei pede essa comparação (Lei 14.133, art. 44).')
            fala = 'em sigilo' if c.sigilo else total
            o[0] += f' Alugar tem o custo da parte 7{"" if not c.sigilo else ", que está em sigilo"}. Comprar custaria {custo}.' if fala == 'em sigilo' else f' Alugar custa {total}. Comprar custaria {custo}.'
            o[0] += ' Na compra, a prefeitura paga tudo no começo e assume a manutenção, o seguro e a reserva. No aluguel, isso fica com a empresa. Por isso o aluguel é a opção indicada, se o custo da compra confirmar.'
    return o


def parcelamento(c):
    n = len(c.e.itens)
    base = '(Lei nº 14.133/2021, art. 40, V, "b")' if c.tipo == 'bem' else '(Lei nº 14.133/2021, art. 47, II)'
    if c.credenciamento:
        return [f'O objeto é dividido entre todos os credenciados, e cada um atende uma parte da demanda. Com isso não há concentração em uma empresa só {base}.']
    if c.lotes:
        grupos = {l: [i for i in c.e.itens if i.texto.startswith(f'Lote {l}')] for l in c.lotes}
        d = '. '.join(f'O lote {l} tem {len(g)} {"item" if len(g) == 1 else "itens"}' for l, g in grupos.items())
        return [f'A compra é dividida em {len(c.lotes)} lotes. {d}. Cada lote junta bens do mesmo tipo de uso, que a mesma empresa fornece e mantém. Empresas diferentes podem ganhar lotes diferentes {base}.',
                'Dividir cada lote por item daria mais contratos para fiscalizar e mais de uma empresa para consertar bens parecidos.']
    if n > 1 and c.tipo == 'bem' and c.familia == 'software':
        return [f'A compra é dividida por item. São {n} licenças diferentes, e empresas diferentes podem vender cada uma {base}.']
    if n > 1:
        return [f'A compra é dividida por item. São {n} itens, cada um com uso próprio, e uma empresa pode ganhar um item sem ganhar os outros. Isso aumenta a disputa e não atrapalha a execução {base}.']
    if c.tipo == 'bem':
        r = 'Há um item só, de um único tipo de produto. Dividir a quantidade entre empresas daria lotes e entregas diferentes do mesmo produto, sem ganho.'
        if getattr(c, 'cotas', ''):
            r = f'Há um item só, de um único tipo de produto. A quantidade é dividida para a pequena empresa entrar: {c.cotas}. Dividir mais não traria ganho.'
        elif any('cota de até 25%' in t for t in c.forma_textos):
            r = 'Há um item só, de um único tipo de produto. A quantidade é dividida em cota principal e cota de até 25% para pequena empresa, porque o produto permite. Fora isso, dividir mais não traria ganho.'
        return [f'{r} {base}'.replace('. (', ' (') + '.']
    razao = {'auditoria': 'As etapas dependem uma da outra, e um só responsável precisa responder pelo resultado.',
             'transporte': 'Uma empresa só cuida das rotas, da reserva e do controle das viagens. Com mais de uma, a rota se quebra e a fiscalização dobra.',
             'limpeza': 'O serviço é o mesmo em todos os lugares. Dividir por lugar daria muitos contratos pequenos, com mais custo de fiscalização.'}.get(
                 c.familia, 'O serviço é um só, feito do mesmo jeito do começo ao fim. Dividir daria mais contratos para fiscalizar, sem ganho de preço.')
    return [f'A compra não é dividida. {razao[:-1]} {base}.']


def correlatas(c):
    t = c.e.depende_de_outro_pedido
    cita = re.search(r'contrato (?:de [\wÀ-ú ]+? )?(?:nº )?(\d{3}/\d{4})[^.]*(?:está acabando|está no fim|vence)', c.e.motivo.texto)
    if M >= 5 and cita:
        return [f'O motivo cita o contrato {cita.group(1)}. As duas contratações se ligam: a data do fim dele precisa combinar com o começo desta.']
    if M >= 5 and (cita := next((f for f in c.frases_do_motivo() if re.search(r'precisa antes d', f)), '')):
        return [f'Outra contratação depende desta. {cita}']
    if t.texto:
        resto = re.sub(r'^não\.?\s*', '', t.texto, flags=re.I).strip()
        if re.match(r'não\b', t.texto, re.I):
            return ['O pedido não depende de outra contratação.' + (f' {resto}' if resto else ' A secretaria informou que não há vínculo com outro pedido.')]
        return [ponto(maiuscula(t.texto)) + ' As duas contratações precisam andar juntas.']
    c.q.faz('correlatas', 'Alguma outra compra ou contrato da secretaria se liga a esta?', ['Não', 'Sim: ____'])
    return ['O pedido não aponta outra contratação ligada a esta, nem outra de que ela dependa.']


def resultados(c):
    fs = c.frases_do_motivo()
    o = [ATE >= 2 and frase.resultado(c) or 'O resultado principal é resolver o problema descrito na parte 2.']
    medida = {'bem': f'toda a quantidade pedida entregue, no prazo e com a especificação aceita pelo fiscal',
              'servico': 'todo serviço pedido feito no prazo e aceito pelo fiscal, com registro',
              'locacao': 'todos os bens à disposição durante o aluguel, com troca rápida do que parar'}[c.tipo]
    itens = [f'Como se mede: {medida}' if ATE < 2 else frase.como_se_mede(c)]
    if c.sem_custo:
        itens.append('Dinheiro: o problema se resolve sem gasto da prefeitura')
    elif ATE >= 2 and c.credenciamento:
        itens.append('Dinheiro: pagar o mesmo valor a todos os credenciados, e só pelo atendimento feito')
    elif c.sigilo or c.preco_diverge:
        itens.append('Dinheiro: contratar por preço igual ou menor que o estimado na parte 7')
    else:
        itens.append(f'Dinheiro: contratar por preço igual ou menor que {c.total_texto.split(" (")[0]}')
    itens.append({'bem': 'Pessoal: a equipe trabalha com o material de que precisa e não perde tempo com compra de última hora',
                  'servico': 'Pessoal: os servidores ficam nas tarefas deles, e a execução fica com a empresa',
                  'locacao': 'Pessoal: a equipe não cuida de conserto nem de reserva, que ficam com a empresa'}[c.tipo])
    itens.append({'bem': 'Material: a compra segue o consumo previsto, para não faltar nem sobrar' if not c.unica else ('Material: a quantidade sai certa depois da resposta sobre a conta, para não sobrar nem faltar' if ATE >= 2 and re.search(r'memoria|conta|quantidade0|media', ' '.join(c.q.todas)) else 'Material: a quantidade é a do pedido, sem sobra para guardar'),
                  'servico': 'Material: a prefeitura não precisa comprar nem guardar material e equipamento do serviço',
                  'locacao': 'Material: a prefeitura não fica com bem velho para vender ou descartar'}[c.tipo])
    return o + [b.lista(itens)]


def providencias(c):
    itens = ['Escolher o gestor e o fiscal do contrato e avisar cada um das tarefas dele, antes de assinar (Decreto Municipal nº 847/2023, art. 8º, § 1º)',
             'Conferir se o fiscal conhece o objeto. Se não conhecer, dar orientação antes do início']
    if not c.sem_custo:
        itens.append('Confirmar a verba no momento da contratação' if c.srp else 'Confirmar a reserva da verba')
    if c.tipo == 'bem' and c.familia == 'software':
        itens.append('Deixar pronto o servidor que recebe o programa e fazer cópia dos dados antes da instalação')
    elif c.tipo == 'bem':
        itens.append('Preparar o lugar de guarda, com espaço para cada entrega')
    elif c.familia == 'auditoria':
        itens.append('Separar os documentos e as informações de que o serviço depende')
    elif c.tipo == 'locacao':
        itens.append('Preparar o lugar que recebe os bens e a vistoria de entrada')
    elif c.credenciamento:
        itens.append('Preparar o controle da divisão da demanda entre os credenciados')
    else:
        itens.append('Avisar os lugares e as pessoas que recebem o serviço e combinar o calendário com a empresa')
    if c.familia == 'jardim' or c.familia == 'residuo':
        itens.append('Conferir se há autorização ambiental a pedir')
    if c.fora_do_plano:
        itens.append('Obter a aprovação do Secretário Municipal de Planejamento e Gestão, porque a compra está fora do plano anual')
    return ['Antes de assinar o contrato, a prefeitura precisa:', b.lista(itens)]


def conclusao(c):
    conta = 'a quantidade tem a conta que a explica' if not re.search(r'memoria|conta|volume|quantidade0|media', ' '.join(c.q.todas)) else 'a conta da quantidade espera a resposta da lista do que conferir'
    pend = 'As perguntas da lista do que conferir precisam de resposta antes da aprovação.'
    return [f'A contratação é adequada para atender a necessidade descrita na parte 2, e é viável. A solução existe no mercado, {conta}, e a forma de contratar tem base na lei. {pend}'] + b.assinatura(c) + b.aprovacao('Aprovado pela autoridade competente')


def introducao(c):
    F = {True: 'credenciamento', False: 'pregão eletrônico' if c.licitacao else c.e.forma}[c.credenciamento]
    return [f'Este estudo técnico preliminar trata {c.do_objeto}, {c.para}.',
            f'Ele mostra o problema, compara as soluções e dá base ao termo de referência (Lei nº 14.133/2021, art. 18, § 1º, e Decreto Municipal nº 832/2023, art. 6º). A contratação prevista é por {F}' + (', com registro de preços.' if c.srp else '.')]


def necessidade(c):
    o = b.necessidade(c)
    if c.e.prioridade.texto:
        o.append(f'A prioridade do pedido é {c.e.prioridade.texto.rstrip(".")}.')
    if c.e.data_em_que_precisa.texto:
        o.append(f'O objeto precisa estar pronto em {c.e.data_em_que_precisa.texto.rstrip(".")}.')
    return o


def quantidades(c):
    q = [('A quantidade de cada item está na tabela.' if len(c.e.itens) > 1 else 'A quantidade está na tabela.'), b.tabela(c, com_preco=False)]
    q += b.memoria(c)
    if c.srp:
        q.append('A quantidade é a máxima da ata. A compra de todos os órgãos junta em uma disputa só ajuda a baixar o preço.' if c.varias else 'A quantidade é a máxima da ata. O pedido do período inteiro em uma disputa só ajuda a baixar o preço.')
    elif not c.unica and not c.escopo:
        q.append('A quantidade do período inteiro mostra aos interessados quanto a prefeitura vai precisar.' if ATE >= 2 and c.credenciamento and not c.sem_custo else 'Juntar a necessidade do período inteiro em uma contratação só ajuda a baixar o preço.' if not c.sem_custo else 'As áreas entram na mesma contratação para resolver o problema de uma vez.')
    return q


def monta(c):
    P = [('INTRODUÇÃO', introducao(c)), ('DA JUSTIFICATIVA DA NECESSIDADE DE CONTRATAÇÃO', necessidade(c)),
         ('REQUISITOS DA CONTRATAÇÃO', b.requisitos_do_objeto(c) + (b.fabricante(c) if c.tipo == 'bem' else []) + b.habilitacao_tecnica(c)),
         ('LEVANTAMENTO DE MERCADO', mercado(c)),
         ('DESCRIÇÃO DA SOLUÇÃO COMO UM TODO', b.solucao(c, no_termo=False) + b.execucao_prazo(c) + b.vigencia(c) + b.garantia_do_objeto(c)),
         ('ESTIMATIVA DAS QUANTIDADES', quantidades(c)), ('ESTIMATIVA DO PREÇO DA CONTRATAÇÃO', b.estimativa(c)),
         ('JUSTIFICATIVA PARA PARCELAMENTO', parcelamento(c)), ('CONTRATAÇÕES CORRELATAS E INTERDEPENDENTES', correlatas(c)),
         ('ALINHAMENTO COM O PLANO DE CONTRATAÇÕES ANUAL', b.plano(c, no_termo=False)), ('DEMONSTRAÇÃO DOS RESULTADOS PRETENDIDOS', resultados(c)),
         ('PROVIDÊNCIAS PRÉVIAS AO CONTRATO', providencias(c)), ('IMPACTOS AMBIENTAIS', [t for t in c.dados['impacto']] + ([frase.eletronico(c).strip()] if ATE >= 2 and frase.eletronico(c) else [])), ('VIABILIDADE DA CONTRATAÇÃO', conclusao(c))]
    return escreve('ESTUDO TÉCNICO PRELIMINAR', [f'Objeto: {c.objeto}.', f'Órgão: {c.quem}.'], P)
