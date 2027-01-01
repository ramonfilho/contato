"""Monta o termo de referência em um dos quatro formatos: lei, Saúde, TransCon e Obras (licitação de serviço)."""
import blocos as b
import textos_fixos as f
from blocos import sub
from documento import escreve
from leitura import minuscula

FIM = ('fim_sub',)


def lei(c):
    """As dez partes do art. 6º, XXIII, na ordem da lei, e as que os termos de Contagem costumam trazer depois."""
    P = [('CONDIÇÕES GERAIS DA CONTRATAÇÃO', b.objeto_natureza(c) + [sub('PRAZO DO CONTRATO E PRORROGAÇÃO')] + b.vigencia(c) + ([FIM, sub('PLANO DE CONTRATAÇÕES ANUAL')] + b.plano(c) if b.plano(c) else [])),
         ('FUNDAMENTAÇÃO E DESCRIÇÃO DA NECESSIDADE DA CONTRATAÇÃO', b.fundamentacao(c) + b.memoria(c)),
         ('DESCRIÇÃO DA SOLUÇÃO COMO UM TODO CONSIDERADO O CICLO DE VIDA DO OBJETO', b.solucao(c)),
         ('REQUISITOS DA CONTRATAÇÃO', b.requisitos_do_objeto(c) + (b.fabricante(c) if c.tipo == 'bem' else []) + b.sustentabilidade(c) + b.subcontratacao(c) + b.consorcio(c) + b.garantia_do_contrato(c)),
         ('MODELO DE EXECUÇÃO DO OBJETO', b.execucao_prazo(c) + b.execucao_local(c) + b.execucao_rotina(c)
          + ([sub('GARANTIA DO OBJETO')] + b.garantia_do_objeto(c) + [FIM] if b.garantia_do_objeto(c) else [])),
         ('MODELO DE GESTÃO DO CONTRATO', b.gestao(c)),
         ('CRITÉRIOS DE MEDIÇÃO E DE PAGAMENTO', b.medicao(c) + [sub('RECEBIMENTO')] + b.recebimento(c) + ([FIM, sub('PAGAMENTO')] + b.pagamento(c) if not c.sem_custo else [])),
         ('FORMA E CRITÉRIOS DE SELEÇÃO DO FORNECEDOR E FORMA DE FORNECIMENTO', b.selecao(c) + [f'Forma de fornecimento. {c.cronograma}'] + ([] if c.credenciamento or c.inexigibilidade else b.proposta(c)) + [sub('HABILITAÇÃO')] + b.habilitacao(c)),
         ('ESTIMATIVAS DO VALOR DA CONTRATAÇÃO', b.estimativa(c)),
         ('ADEQUAÇÃO ORÇAMENTÁRIA', b.verba(c)),
         ('INFRAÇÕES E SANÇÕES ADMINISTRATIVAS', b.sancoes(c)),
         ('OBRIGAÇÕES DAS PARTES', ['A prefeitura tem estas obrigações:', b.obrigacoes_da_prefeitura(c), f'{"O proprietário" if c.tipo == "imovel" else "A empresa"} tem estas obrigações:', b.obrigacoes_da_empresa(c)])]
    if c.srp:
        P.append(('GERENCIAMENTO DA ATA DE REGISTRO DE PREÇOS', b.ata(c)))
    P.append(('DO REAJUSTE', b.reajuste(c)))
    P.append(('RESPONSÁVEL PELA ELABORAÇÃO E APROVAÇÃO', b.assinatura(c) + b.aprovacao('Aprovado pelo ordenador da despesa')))
    return P


def saude(c):
    gestao = [f.SAUDE_GESTAO[0], b.PESSOAS] + f.SAUDE_GESTAO[1:]
    forma = b.selecao(c)
    if not c.inexigibilidade:
        forma = forma + f.SAUDE_PROPOSTA + ([f.SAUDE_FICHA] if c.tipo == 'bem' else [])
    vedacoes = f.SAUDE_VEDACOES
    return [('OBJETO', b.objeto_natureza(c)),
            ('DA JUSTIFICATIVA DA NECESSIDADE DA CONTRATAÇÃO E DESCRIÇÃO DA SOLUÇÃO', b.fundamentacao(c) + b.memoria(c) + b.plano(c) + [sub('DESCRIÇÃO DA SOLUÇÃO COMO UM TODO')] + b.solucao(c)),
            ('REQUISITOS DA CONTRATAÇÃO', b.requisitos_do_objeto(c) + (b.fabricante(c) if c.tipo == 'bem' else []) + b.garantia_do_objeto(c) + b.sustentabilidade(c)),
            ('FORMA E CRITÉRIOS DE SELEÇÃO DO FORNECEDOR', forma + [sub('HABILITAÇÃO')] + b.habilitacao(c)),
            ('EXECUÇÃO DO OBJETO', b.execucao_prazo(c) + b.execucao_local(c) + b.execucao_rotina(c) + [sub('RECEBIMENTO')] + b.recebimento(c)),
            ('GESTOR E FISCAL DA CONTRATAÇÃO', gestao),
            ('DAS CONDIÇÕES GERAIS', [sub('DO PRAZO DE VIGÊNCIA')] + b.vigencia(c) + [FIM, sub('DA MEDIÇÃO E DAS CONDIÇÕES DE PAGAMENTO')] + b.medicao(c) + f.SAUDE_PAGAMENTO
             + [FIM, sub('DAS VEDAÇÕES')] + vedacoes + b.consorcio(c) + b.garantia_do_contrato(c) + [FIM, sub('DO REAJUSTE')] + b.reajuste(c)),
            ('OBRIGAÇÕES ESPECÍFICAS DAS PARTES', [sub('OBRIGAÇÕES DO CONTRATANTE'), 'O contratante tem estas obrigações:', ('lista', f.saude_contratante(c)), FIM,
                                                 sub('OBRIGAÇÕES DA CONTRATADA'), 'A contratada tem estas obrigações:', ('lista', f.saude_contratada(c))]),
            ('DAS SANÇÕES ADMINISTRATIVAS', f.SAUDE_SANCOES),
            ('ESTIMATIVA DO VALOR DA CONTRATAÇÃO', b.estimativa(c)),
            ('ADEQUAÇÃO ORÇAMENTÁRIA', b.verba(c)),
            ('RESPONSÁVEL PELA ELABORAÇÃO', b.assinatura(c)),
            ('DE ACORDO DA SUPERINTENDÊNCIA', b.aprovacao('De acordo')),
            ('CIENTE DA SUBSECRETARIA', b.aprovacao('Ciente')),
            ('APROVAÇÃO DO ORDENADOR DA DESPESA', b.aprovacao('Aprovado pelo ordenador da despesa'))]


def transcon(c):
    lotes = ('A disputa é por item. Cada item pode ficar com uma empresa diferente.' if len(c.e.itens) > 1 else 'Há um item só, e por isso não há divisão em lotes.')
    requisitos = b.requisitos_do_objeto(c)
    if c.licitacao:
        requisitos = requisitos + ['Do consórcio. ' + b.consorcio(c)[0]]
    requisitos = requisitos + ['Da subcontratação. ' + b.subcontratacao(c)[0], 'Da sustentabilidade. ' + b.sustentabilidade(c)[0].replace('Cuidado com o ambiente. ', '')]
    if c.tipo == 'bem':
        requisitos.append('Da indicação de fabricante ou modelo. ' + b.fabricante(c)[0])
    requisitos += ['Da exigência de carta de solidariedade. Não será exigida a apresentação de carta de solidariedade na presente contratação.',
                   'Da garantia da contratação. ' + b.garantia_do_contrato(c)[0]] + ['Da garantia do objeto. ' + x for x in b.garantia_do_objeto(c)]
    forma = ['Da forma de seleção e do critério de julgamento da proposta. ' + b.selecao(c)[0]] + b.selecao(c)[1:] + f.TRANSCON_PROPOSTA + ['Não será exigida a apresentação de amostras nessa contratação.']
    contratacao = ['Do prazo do contrato e da prorrogação. ' + b.vigencia(c)[0]] + ['Encerrado o procedimento de contratação, o vencedor será convocado para firmar o contrato, aceitar ou retirar o instrumento equivalente, no prazo de 5 (cinco) dias úteis, de acordo com o art. 90 da Lei nº 14.133/2021.',
                                   'Do reajuste. ' + b.reajuste(c)[0], 'Do agrupamento de itens em lotes. ' + lotes, *['Do plano de contratações anual. ' + x for x in b.plano(c)]]
    P = [('OBJETO', b.objeto_natureza(c)), ('DA CONTRATAÇÃO', contratacao),
         ('JUSTIFICATIVA DA CONTRATAÇÃO E DESCRIÇÃO DA SOLUÇÃO', b.fundamentacao(c) + b.memoria(c) + [sub('DESCRIÇÃO DA SOLUÇÃO COMO UM TODO')] + b.solucao(c)),
         ('REQUISITOS DA CONTRATAÇÃO', requisitos), ('FORMA E CRITÉRIOS DE SELEÇÃO DO FORNECEDOR', forma),
         ('DA QUALIFICAÇÃO TÉCNICO-OPERACIONAL E TÉCNICO-PROFISSIONAL', b.habilitacao(c)[:2] + b.habilitacao_tecnica(c))]
    if b.habilitacao_economica(c):
        P.append(('DA HABILITAÇÃO ECONÔMICO-FINANCEIRA', b.habilitacao_economica(c)))
    return P + [('EXECUÇÃO DO OBJETO', b.execucao_prazo(c) + b.execucao_local(c) + b.execucao_rotina(c) + [sub('CONDIÇÕES DE RECEBIMENTO')] + b.recebimento(c)),
                ('GESTÃO E FISCALIZAÇÃO DA CONTRATAÇÃO', [b.PESSOAS] + f.TRANSCON_GESTAO), ('CONDIÇÕES GERAIS', b.medicao(c) + f.TRANSCON_PAGAMENTO),
                ('OBRIGAÇÕES ESPECÍFICAS DAS PARTES', [sub('DO CONTRATANTE'), 'O Contratante tem estas obrigações:', ('lista', f.TRANSCON_CONTRATANTE), FIM, sub('DO CONTRATADO'), 'O Contratado tem estas obrigações:', ('lista', f.TRANSCON_CONTRATADO)]),
                ('SANÇÕES ADMINISTRATIVAS', f.TRANSCON_SANCOES), ('ESTIMATIVA DO VALOR DA CONTRATAÇÃO', b.estimativa(c)), ('ADEQUAÇÃO ORÇAMENTÁRIA', b.verba(c)),
                ('DAS VEDAÇÕES', f.TRANSCON_VEDACOES), ('RESPONSÁVEL PELA ELABORAÇÃO E APROVAÇÃO', b.assinatura(c) + b.aprovacao('Aprovado pela autoridade competente'))]


def obras(c):
    """O formato não tem título para solução, gestão nem verba. Elas entram como subparte, onde o conteúdo já mora."""
    return [('OBJETO', b.objeto_natureza(c)),
            ('JUSTIFICATIVA DA NECESSIDADE DA CONTRATAÇÃO', b.fundamentacao(c) + b.memoria(c) + b.plano(c) + [sub('DESCRIÇÃO DA SOLUÇÃO COMO UM TODO')] + b.solucao(c)),
            ('REQUISITOS DA CONTRATAÇÃO', b.requisitos_do_objeto(c) + [sub('MODALIDADE E CRITÉRIO DE JULGAMENTO')] + b.selecao(c) + b.consorcio(c)
             + [FIM, sub('PRAZOS DE EXECUÇÃO E VIGÊNCIA DO CONTRATO')] + b.execucao_prazo(c) + b.vigencia(c)
             + [FIM, sub('EXECUÇÃO DO SERVIÇO')] + b.execucao_local(c) + b.execucao_rotina(c)
             + [FIM, sub('PARCELAMENTO')] + [parcelamento(c)]
             + [FIM, sub('ESTIMATIVA DO VALOR DA CONTRATAÇÃO')] + b.estimativa(c) + [FIM, sub('ADEQUAÇÃO ORÇAMENTÁRIA')] + b.verba(c)),
            ('DOCUMENTOS DE HABILITAÇÃO', f.OBRAS_HABILITACAO[:1] + b.habilitacao_tecnica(c) + f.OBRAS_HABILITACAO[1:] + f.OBRAS_ECONOMICA),
            ('PROPOSTA DE PREÇOS', f.OBRAS_PROPOSTA), ('MEDIÇÕES E PAGAMENTOS', b.medicao(c) + f.OBRAS_PAGAMENTO), ('REAJUSTAMENTO', b.reajuste(c) + f.OBRAS_REAJUSTE),
            ('OBRIGAÇÕES DA CONTRATADA', ['A contratada tem estas obrigações:', ('lista', f.OBRAS_CONTRATADA)]),
            ('OBRIGAÇÕES DO CONTRATANTE', ['O contratante tem estas obrigações:', ('lista', f.OBRAS_CONTRATANTE), sub('GESTÃO E FISCALIZAÇÃO DO CONTRATO')] + b.gestao(c)),
            ('GARANTIA À EXECUÇÃO', f.OBRAS_GARANTIA), ('ALTERAÇÕES DO CONTRATO', f.OBRAS_ALTERACOES), ('SUBCONTRATAÇÃO', b.subcontratacao(c)), ('PENALIDADES', f.OBRAS_PENALIDADES),
            ('RECEBIMENTO PROVISÓRIO E DEFINITIVO DOS SERVIÇOS', b.recebimento(c)),
            ('NORMAS AMBIENTAIS E PATRIMÔNIO ARTÍSTICO, HISTÓRICO, CULTURAL E PAISAGÍSTICO', f.OBRAS_AMBIENTE + b.sustentabilidade(c)),
            ('DOCUMENTOS TÉCNICOS', [('lista', [f'{a.nome[:1].upper()}{a.nome[1:]}.' for a in c.e.anexos if not a.nao_publicado]) if c.e.anexos else 'Não há documento técnico anexo.'] + b.assinatura(c) + b.aprovacao('Aprovado pelo ordenador da despesa'))]


def parcelamento(c):
    import estudo
    return ' '.join(estudo.parcelamento(c))


FORMATOS = {'lei': lei, 'saude': saude, 'transcon': transcon, 'obras': obras}


def monta(c):
    cab = [f'Objeto: {c.objeto}.', f'Órgão: {c.quem}.']
    return escreve('TERMO DE REFERÊNCIA', cab, FORMATOS[c.formato](c))
