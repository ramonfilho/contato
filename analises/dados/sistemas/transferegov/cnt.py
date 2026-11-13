import json,urllib.request,time
H="https://api-publica.transferegov.gestao.gov.br/especiais/"
eps="plano-trabalho-analise-historico-especiais programas-especiais planos-acao-especiais planos-acao-historico-especiais beneficiarios-especiais planos-trabalho-especiais planos-trabalho-analises-especiais relatorios-gestao-novos-especiais relatorios-gestao-analise-especiais relatorios-gestao-documento-liquidacao-especiais relatorios-gestao-especiais empenhos-especiais documentos-habeis-especiais ordens-pagamentos-ordens-bancarias-especiais executores-especiais meta-especiais finalidade-especiais gestao-financeira-lancamentos-especiais gestao-financeira-subtransacoes-especiais orgaos-analises-pendentes-especiais planos-trabalho-historico saldo-conta-gestao-financeira-especiais devolucao-especiais".split()
for e in eps:
    for q in ["", "?tamanho_da_pagina=1"]:
        try:
            r=urllib.request.Request(H+e+q,headers={"User-Agent":"Mozilla/5.0"})
            d=json.load(urllib.request.urlopen(r,timeout=60))
            print(e,q,"total_items=",d.get('total_items'),"page_size=",d.get('page_size'))
        except Exception as x: print(e,q,"ERR",x)
        time.sleep(0.3)
