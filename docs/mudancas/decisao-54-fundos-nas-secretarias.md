## Sem tag, 20/12/2026, estendida em 21/12/2026 (branch decisao-54-fundos-nas-secretarias)

**Os fundos e os órgãos de Contagem passam a ser ligados à secretaria certa quando há fonte pública clara.**
Decisão 54 do Ramon, 20/12/2026: "Decisão 54, sim." (Fundo Municipal de Saúde na Saúde e Fundo Municipal de Educação na Educação). Ordem dele de
21/12/2026: "As secretarias já vão cadastradas aqui. Na implantação a gente só muda coisas pontuais que forem necessárias, como as do checklist."
Antes, o cadastro do piloto só reconhecia o nome que a secretaria tem no cadastro, e os contratos e as compras que traziam outro nome (fundo,
nome cortado em 50 letras, nome antigo, sigla na frente) só apareciam ao perfil central.

- A ligação usa o que já existia: a coluna `secretaria.apelidos`, comparada sem acento, sem maiúscula e com a pontuação virando espaço. A migração
  `contato/migracoes_compras/0036_secretarias_e_fundos_de_contagem.sql` (antes `0038_fundos_de_saude_e_educacao_nas_secretarias.sql`, ainda não
  aplicada no ar) cadastra a Chefia de Gabinete e o IPREVICON (indireta), acrescenta os apelidos sem tirar nem repetir nenhum e pode rodar de novo.
  `contato/dados/cadastro_do_piloto_de_compras.json` (agora com 31 secretarias) leva os mesmos apelidos, na mesma ordem.
- Número: 0036, o próximo livre da main (a 0035 é a dos itens do pedido). Não há reserva antecipada de número, e a pasta é contínua de 1 a 36.
- Ligados com fonte (portal da prefeitura, a página de cada secretaria): FMIC e FUMPAC na Cultura e Fundo Municipal de Saneamento na Obras (a
  competência da secretaria cita o fundo), e os dois fundos da Decisão 54. Com fonte fraca, mantidos e levados ao checklist: FUMHIS na Habitação (a
  página só diz "monitorar os recursos" do fundo) e Fundo Municipal de Controle Interno na Controladoria (a página só traz o fundo como item de
  menu, sem texto de competência).
  Ligados pelo nome: "Obras e Serviços Urbanos" na Obras (a página da Obras usa esse nome na estrutura), as variações da Transcon, da Funec e do
  Conparq, os nomes cortados e os nomes antigos (Meio Ambiente, Desenvolvimento Social, Trabalho e Segurança Alimentar, Planejamento, Direitos
  Humanos, Esporte, Lazer e Juventude, Governo, Licitações e Contratos), o erro de digitação "ADMINISTRCAO" e o Instituto de Previdência na IPREVICON.
  Cada nome ligado está na lista de `tests/test_secretarias_de_contagem.py`.
- Sem fonte clara, NÃO ligados (ficam só para a central e viram linha do checklist de implantação): "Unidade Única", a Prefeitura inteira, FMAS,
  FMSAN, o fundo de previdência PREVICON, "Desenvolvimento Urbano e H...", o fundo de Desenvolvimento Econômico, o do Consumidor, o do Idoso, o
  FUNTURC, o FMTRS e a CONTERRA.
- Fontes: https://portal.contagem.mg.gov.br/portal/secretarias (lista oficial, com a Lei Complementar 380/2025), e as páginas de cada secretaria em
  https://portal.contagem.mg.gov.br/portal/secretarias/33/ (Cultura), /47/ (Obras), /6/ (Habitação), /40/ (Controladoria), /46/ (Saúde), /4/
  (Educação), /36/ (Desenvolvimento Social), /35/ (Desenvolvimento Econômico), /38/ (Direitos Humanos), /51/ (Esporte e Lazer), /2/ (Administração),
  /63/ (IPREVICON) e /61/ (organograma). A lei em texto não foi achada fora do portal.
- Números na cópia local de 18/12/2026 (2.105 contratos com CNPJ de empresa e sem cópia absorvida, e 270 compras): com dono, os contratos eram 619
  na main, 1.268 no PR 239 e 1.882 agora, e as compras 98, 99 e 180. A Obras passou de 19 para 126 contratos (o nome "Obras e Serviços Urbanos" tem 102 contratos na cópia local e 101 entre os 2.105 que o sistema mostra, porque um deles, do TCE-MG, não tem CNPJ de empresa), a Transcon de 0 para 178, a Funec de 5
  para 87 e a Cultura de 113 para 124. A central continua com 2.105 contratos, 1.145 empresas e 270 compras, e 223 contratos e 90 compras seguem só com ela.
- Nenhum contrato foi alterado (a ligação é feita na leitura), nenhum usuário foi criado e o banco do ar não foi tocado.
- Testes: `tests/test_secretarias_de_contagem.py` (cada secretaria vê os seus, nenhuma vê os de outra, a central vê o total, as dúvidas só a central,
  e a migração dá o mesmo resultado do arquivo) e `tests/test_fundos_nas_secretarias.py`.
