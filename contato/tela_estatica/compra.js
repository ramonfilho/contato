/* As páginas de uma compra (contato/tela_da_compra.py, tela_do_documento.py, tela_dos_precos.py, tela_das_liberacoes.py e tela_do_publicar.py). Sem este arquivo tudo continua funcionando pelos endereços: ele abre no
   lugar o que o servidor abriria noutra página, mostra a escrita acontecendo e guarda a altura da página de onde a pessoa veio. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var trocaSozinha = window.trocaSozinha || function (troca) { troca(); };      // do tela.js: a troca que ninguém pediu espera o clique da pessoa

  // ---- as perguntas que mexem no preço chegam de 12 a 18 segundos depois de o pedido abrir. A página pergunta a cada 3, por até 1 minuto, e depois para. Ninguém espera por elas
  var perguntaAteChegar = function (f, acao, cada, chegaram) {
    var ate = Date.now() + 60000, daVez = null, vai = function () {
      if (Date.now() >= ate) { return; }
      var pede = new URLSearchParams(), corta = daVez = new AbortController(); pede.set('acao', acao);
      ['token', 'processo'].forEach(function (n) { if (f.elements[n]) { pede.set(n, f.elements[n].value); } });
      var deNovo = function () { if (Date.now() < ate) { setTimeout(vai, cada); } else { chegaram(''); } };
      setTimeout(function () { corta.abort(); }, 10000);
      fetch(f.action, { method: 'POST', body: pede, credentials: 'same-origin', signal: corta.signal }).then(function (r) {
        if (r.status === 202) { deNovo(); return null; }
        return (r.ok ? r.text() : Promise.resolve('')).then(chegaram);
      }).catch(deNovo);
    };
    // quem envia ou sai da página encerra a procura. Cortada pela troca de página, ela virava erro no Safari
    var para = function () { ate = 0; if (daVez) { daVez.abort(); } };
    document.addEventListener('submit', function (e) { if (!e.defaultPrevented) { para(); } }); window.addEventListener('pagehide', para);
    setTimeout(vai, 1000);
  };
  // o que chega depois não mexe no que a pessoa está usando: a parte onde está o mouse ou o cursor, ou a primeira à vista, fica no mesmo lugar da janela
  var rato = null;
  document.addEventListener('pointermove', function (e) { rato = e.pointerType === 'mouse' ? e.target : null; }, { passive: true });
  var parado = function (f, muda) {
    var parte = function (el) { var p = el && el.closest ? el.closest('[data-assunto],.acoes,section') : null; return p && !p.contains(f) ? p : null; };
    var vista = function (el) { var r = el && el.getBoundingClientRect(); return r && r.bottom > 0 && r.top < innerHeight; };
    var usa = [parte(rato), parte(document.activeElement)].concat(todos('[data-assunto],.acoes', f)).filter(vista)[0];
    if (!usa) { muda(); return; }
    var nome = usa.getAttribute('data-assunto'), onde = function () { return (nome ? $('[data-assunto="' + nome + '"]', f) : usa).getBoundingClientRect().top; }, antes = onde();
    var acerta = function () { window.scrollBy({ top: onde() - antes, behavior: 'instant' }); };
    muda(); acerta(); requestAnimationFrame(acerta);      // o interface.js veste os campos novos logo depois, e eles ainda mudam uns pontos
  };
  // ---- a verba da compra: a primeira é uma das opções, e as outras vêm da lista da lei do orçamento, que já está na página. A busca corre aqui mesmo, sem pedir nada ao servidor. O modelo troca este
  // campo quando responde, e por isso nada aqui se prende a um elemento. Cada mudança avisa o formulário, que guarda o rascunho
  var daVerba = function (el) { return el.closest && el.closest('[data-da-verba]'); };
  var semAcento = function (t) { return String(t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase(); };
  var leiDoOrcamento = null;
  var aLei = function () {
    var onde = $('[data-lei-do-orcamento]');
    if (!leiDoOrcamento) { leiDoOrcamento = (onde ? JSON.parse(onde.textContent) : []).map(function (l) { return { codigo: l[0], nome: l[1] + '. ' + l[2].charAt(0).toUpperCase() + l[2].slice(1), busca: semAcento(l.join(' ')), numeros: l[0].replace(/\D/g, '') }; }); }
    return leiDoOrcamento;
  };
  var escolhidasDaVerba = function (f) { return f.elements_mais.value ? f.elements_mais.value.split('|') : []; };
  var campoDaVerba = function (el) { var f = daVerba(el); f.elements_mais = $('[name="dotacao_mais"]', f); return f; };
  // a fonte do dinheiro sai da lista oficial, e nunca do que está escrito ao lado do código. Na resposta ela vem depois do sinal ~ (contato/fonte_do_dinheiro.py)
  var temAFonte = function (s, x) { return Array.prototype.some.call(s.options, function (o) { return x && o.value === x; }); };
  var marcaAFonte = function (li, fonte) {
    var s = $('[data-fonte]', li); s.value = temAFonte(s, fonte) ? fonte : ''; li.setAttribute('data-verba', li.getAttribute('data-verba').split('~')[0] + '~' + s.value);
  };
  // o número escrito ao lado do código só vem marcado quando a lei o traz para aquele código. O outro de oito algarismos pode ser fonte ou processo: entra no alto da lista, e a pessoa o escolhe
  var poeAEscrita = function (li, codigo, escrita) {
    var s = $('[data-fonte]', li), daLei = aLei().filter(function (v) { return v.codigo.indexOf(codigo + '.') === 0; }).map(function (v) { return v.codigo.split('.').pop(); });
    var iguais = daLei.filter(function (f) { return f === escrita || f.slice(1, 5) === escrita; }), marca = iguais.length === 1 ? iguais[0] : '', nova = marca || escrita;
    if (nova.length === 8 && !temAFonte(s, nova) && temAFonte(s, nova.slice(1, 5))) {
      var grupo = document.createElement('optgroup'); grupo.label = 'A que você escreveu'; grupo.appendChild(new Option(nova, nova)); s.options[0].after(grupo);
    }
    marcaAFonte(li, marca);
  };
  var linhaDaVerba = function (f, v, botao) {
    var li = $('[data-molde-da-verba]', f).content.firstElementChild.cloneNode(true), b = $('button', li);
    li.setAttribute('data-verba', v.codigo); $('[data-nome]', li).textContent = v.nome; $('[data-codigo]', li).textContent = v.codigo.split('~')[0];
    if (!v.pergunta || botao) { $('[data-da-fonte]', li).remove(); } else { poeAEscrita(li, v.codigo.split('~')[0], v.codigo.split('~')[1]); if (v.naLei) { $('[data-aviso-da-fonte]', li).textContent = 'Use quando o dinheiro é de outra fonte, como o que sobrou de anos anteriores.'; } }
    if (botao) { b.textContent = botao; b.removeAttribute('data-tira-a-verba'); b.setAttribute('data-poe-a-verba', ''); }
    b.setAttribute('aria-label', (botao || 'Tirar') + ' a verba ' + v.codigo);
    return li;
  };
  var mudouAVerba = function (f, lista) { f.elements_mais.value = lista.join('|'); f.elements_mais.dispatchEvent(new Event('input', { bubbles: true })); };
  var procuraDaVerba = function (f) {
    var campo = $('#procura-a-verba', f), achadas = $('[data-achadas]', f), dito = campo.value.trim(), numeros = dito.replace(/\D/g, ''), diz = function (t) { var li = document.createElement('li'); li.className = 'dita'; li.textContent = t; achadas.appendChild(li); };
    achadas.textContent = '';
    if (dito.length < 2) { return; }
    var marcada = $('[name="dotacao"]:checked', f), ja = escolhidasDaVerba(f).concat(marcada ? [marcada.value] : []), porCodigo = numeros.length > 2 && !/[a-z]{3}/i.test(dito), palavras = semAcento(dito).split(/\s+/);
    var todas = aLei().filter(function (v) { return ja.indexOf(v.codigo) < 0 && (porCodigo ? v.numeros.indexOf(numeros) >= 0 : palavras.every(function (p) { return v.busca.indexOf(p) >= 0; })); });
    // o código inteiro, com a fonte que a lei não tem, o ano ou outra coisa escrita depois dele: valem as linhas que a lei tem para ele
    var inteiro = porCodigo && numeros.length > 23, doCodigo = [];
    if (inteiro) { [25, 23].forEach(function (n) { if (!doCodigo.length) { doCodigo = aLei().filter(function (v) { return v.numeros.indexOf(numeros.slice(0, n)) === 0; }); } }); }
    if (!todas.length) { todas = doCodigo.filter(function (v) { return ja.indexOf(v.codigo) < 0; }); }
    todas.slice(0, 8).forEach(function (v) { achadas.appendChild(linhaDaVerba(f, v, 'Usar')); });
    if (todas.length > 8) { diz('Há mais ' + (todas.length - 8) + '. Escreva mais uma palavra ou mais números.'); }
    // a lei não traz o crédito aberto depois dela, e a do ano novo pode não ter chegado: o código inteiro ainda pode ser usado
    var sem = dito.replace(/[|~]/g, ' ');
    if (doCodigo.length) { sem = doCodigo[0].codigo.split('.').slice(0, -1).join('.'); achadas.appendChild(linhaDaVerba(f, { codigo: sem + '~' + numeros.slice(25), nome: 'Outra fonte. ' + doCodigo[0].nome, naLei: true }, 'Usar')); }
    else if (!todas.length && porCodigo && numeros.length >= 18 && !ja.some(function (c) { return c.split('~')[0] === sem; })) {
      diz('Este código não está na lei do orçamento que o sistema tem. Confira os números antes de usar.');
      achadas.appendChild(linhaDaVerba(f, { codigo: sem + '~' + numeros.slice(25), nome: 'Fora da lista' }, 'Usar'));
    }
    else if (!todas.length) { diz(ja.some(function (c) { return porCodigo && c.replace(/\D/g, '').indexOf(numeros) >= 0; }) ? 'Esta verba já está na compra.' : 'Nenhuma verba desta secretaria tem isso. Tente outra palavra, como o nome do serviço.'); }
  };
  var abreABusca = function (f, abre) {
    $('[data-busca-da-verba]', f).hidden = !abre; $('[data-procura-a-verba]', f).hidden = abre;
    if (abre) { setTimeout(function () { $('#procura-a-verba', f).focus(); }, 0); }      // no Safari, o clique na opção ainda leva o cursor para ela depois deste aviso
  };
  document.addEventListener('input', function (e) { if (e.target.id === 'procura-a-verba') { procuraDaVerba(campoDaVerba(e.target)); } });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' || e.target.id !== 'procura-a-verba') { return; }
    e.preventDefault();          // Enter na busca não envia o pedido. Com um resultado só, ele é escolhido
    var achados = todos('[data-poe-a-verba]', daVerba(e.target)), daLei = achados.filter(function (b) { return b.closest('[data-verba]').getAttribute('data-verba').indexOf('~') < 0; }), unico = daLei.length ? daLei : achados;
    if (unico.length === 1) { unico[0].click(); }
  });
  document.addEventListener('change', function (e) {
    if (e.target.matches('[data-lista-das-verbas] [data-fonte]')) {
      var linha = e.target.closest('[data-verba]'), campo = campoDaVerba(linha); marcaAFonte(linha, e.target.value);
      mudouAVerba(campo, todos('[data-lista-das-verbas] [data-verba]', campo).map(function (li) { return li.getAttribute('data-verba'); })); return;
    }
    if (e.target.name !== 'dotacao' || !daVerba(e.target)) { return; }
    var f = campoDaVerba(e.target), v = e.target.value;
    $('[data-mais-verbas]', f).hidden = v === 'registro';
    mudouAVerba(f, escolhidasDaVerba(f).filter(function (c) { return c !== v; })); todos('[data-lista-das-verbas] [data-verba="' + v + '"]', f).forEach(function (li) { li.remove(); });
    if (v === 'outra' && !escolhidasDaVerba(f).length) { abreABusca(f, true); }
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-procura-a-verba],[data-poe-a-verba],[data-tira-a-verba]');
    if (!b) { return; }
    var f = campoDaVerba(b), li = b.closest('[data-verba]'), codigo = li && li.getAttribute('data-verba');
    if (b.hasAttribute('data-procura-a-verba')) { abreABusca(f, true); return; }
    if (b.hasAttribute('data-poe-a-verba')) {
      var pergunta = codigo.indexOf('~') >= 0, naLei = pergunta && aLei().some(function (v) { return v.codigo.indexOf(codigo.split('~')[0] + '.') === 0; });
      var posta = linhaDaVerba(f, { codigo: codigo, nome: $('[data-nome]', li).textContent, pergunta: pergunta, naLei: naLei }); $('[data-lista-das-verbas]', f).appendChild(posta); codigo = posta.getAttribute('data-verba');
      $('#procura-a-verba', f).value = ''; $('[data-achadas]', f).textContent = '';
      mudouAVerba(f, escolhidasDaVerba(f).concat([codigo])); abreABusca(f, false); ($('[data-fonte]', posta) || $('[data-procura-a-verba]', f)).focus();
      return;
    }
    li.remove(); mudouAVerba(f, escolhidasDaVerba(f).filter(function (c) { return c !== codigo; })); $('[data-procura-a-verba]', f).focus();
    var marcada = $('[name="dotacao"]:checked', f);
    if (marcada && marcada.value === 'outra' && !escolhidasDaVerba(f).length) { abreABusca(f, true); }
  });
  // o código da lei do orçamento anterior, que saiu da lista do ano, é reconhecido enquanto a pessoa escreve. A lista vem na própria página (tela_do_complemento._do_orcamento)
  document.addEventListener('input', function (e) {
    var parte = e.target.closest && e.target.closest('[data-assunto="dotacao"]'), onde = parte && $('[data-de-antes]', parte);
    if (!onde || e.target.type !== 'text') { return; }
    var numeros = e.target.value.replace(/\D/g, '').slice(0, 23), saiu = numeros.length === 23 && onde.getAttribute('data-de-antes').split(' ').indexOf(numeros) >= 0;
    var campo = e.target.closest('.br-input');
    if (saiu && campo && campo.nextElementSibling !== onde) { campo.after(onde); }
    onde.textContent = saiu ? onde.getAttribute('data-frase') : '';
  });
  // mexer é escrever, escolher ou clicar num campo, mesmo na opção que já estava marcada, que não avisa a página. O que a pessoa mexeu, ou o campo em que ela está, nenhuma resposta do sistema troca
  var aoMexer = function (f, faz) {
    ['input', 'change', 'click'].forEach(function (quando) {
      f.addEventListener(quando, function (e) { if (quando !== 'click' || e.target.closest('input,select,textarea,label')) { faz(e.target); } });
    });
  };
  var usando = function (parte) { return parte.contains(document.activeElement); };
  // o campo está diferente do que veio do servidor
  var diferente = function (c) {
    if (c.type === 'radio' || c.type === 'checkbox') { return c.checked !== c.defaultChecked; }
    if (c.options) { return c.selectedIndex !== Math.max(0, todos('option', c).findIndex(function (o) { return o.defaultSelected; })); }
    return c.type !== 'hidden' && c.value !== c.defaultValue;
  };
  // o quadro que nenhuma resposta do sistema troca: espera a lista das três, ou a pessoa mexe nele. O cursor sozinho não diz isso, porque no Safari o botão e a opção clicados não ficam com ele. Por isso contam também o formulário
  // aberto, o texto ou a marca diferente do que veio do servidor e o botão apertado agora
  var emUso = function (quadro) {
    return usando(quadro) || quadro.matches(':active') || !!$('[data-as-tres],form.devolver:not([hidden]),form.campos-da-etapa:not([hidden])', quadro)
      || todos('input,select,textarea', quadro).some(function (c) { return c.name && diferente(c); });
  };
  // as três compras que podem servir de modelo (contato/modelo_em_tres.py): a página as pede assim que abre, e elas entram com a melhor já escolhida. Ninguém espera por elas para usar o resto
  todos('[data-as-tres]').forEach(function (lugar) {
    var f = lugar.closest('form'), ate = Date.now() + 60000, daVez = null;
    var deNovo = function () { if (Date.now() < ate) { setTimeout(pede, 1000); } };
    var pede = function () {
      if (Date.now() >= ate) { return; }
      var corta = daVez = new AbortController(), dados = new URLSearchParams();
      dados.set('acao', 'as_tres'); dados.set('escolhida', lugar.getAttribute('data-escolhida') || '');
      if (lugar.hasAttribute('data-obriga')) { dados.set('obriga', '1'); }
      ['token', 'processo'].forEach(function (n) { dados.set(n, f.elements[n].value); });
      setTimeout(function () { corta.abort(); }, 10000);
      fetch(lugar.getAttribute('data-as-tres'), { method: 'POST', body: dados, credentials: 'same-origin', signal: corta.signal }).then(function (r) {
        if (r.status !== 200) { deNovo(); return null; }
        return r.text().then(function (html) {
          parado(f, function () { if (html) { lugar.innerHTML = html; } else { lugar.remove(); } });
          var segue = $('[data-com-as-tres]', f);
          if (segue && html) { segue.hidden = false; } else if (segue) { location.reload(); }      // outra pessoa já escolheu
        });
      }).catch(deNovo);
    };
    var para = function () { ate = 0; if (daVez) { daVez.abort(); } };      // cortada pela troca de página, a busca virava erro no Safari
    document.addEventListener('submit', function (e) { if (!e.defaultPrevented) { para(); } }); window.addEventListener('pagehide', para);
    pede();
  });
  // quando o sistema anda com a compra sozinho, só o que mudou é trocado, e o quadro em uso fica como está
  function trocaOQueMudou() {
    var corta = new AbortController();      // quem sai da página encerra a busca. Cortada pela troca de página, ela virava erro no Safari
    window.addEventListener('pagehide', function () { corta.abort(); });
    fetch(location.pathname + location.search, { credentials: 'same-origin', signal: corta.signal }).then(function (r) { return r.ok ? r.text() : ''; }).then(function (html) {
      var nova = new DOMParser().parseFromString(html, 'text/html');
      ['nav.etapas', '.fita', '.cabeca-compra', '#responder', '#forma', '[aria-labelledby="h-etapas"]', '[aria-labelledby="h-docs"]', '[aria-labelledby="h-itens"]', '[aria-labelledby="h-hist"]'].forEach(function (onde) {
        var velha = $(onde), outra = nova.querySelector(onde);
        if (velha && outra && !emUso(velha)) { velha.replaceWith(document.importNode(outra, true)); }
      });
    }).catch(function () {});
  }
  // quem confirmou o pedido antes de elas chegarem encontra as perguntas na página da compra, embaixo do que completa o pedido. A frase troca no mesmo lugar, e a página só muda no clique
  var depois = $('form[data-medidas-da-compra]');
  if (depois) {
    perguntaAteChegar(depois, 'medidas', 3000, function (html) {
      var frase = $('[data-estado]', depois), abre = document.createElement('button');
      frase.textContent = html ? 'Falta responder o que muda o preço. ' : '';
      if (!html) { return; }
      abre.type = 'button'; abre.className = 'abre'; abre.textContent = 'Ver as perguntas';
      abre.addEventListener('click', function () { frase.insertAdjacentHTML('beforebegin', html); frase.outerHTML = '<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="precos">Guardar as respostas</button></div>'; $('input[type="text"]', depois).focus(); });
      frase.appendChild(abre);
    });
  }

  // o aviso de pedido aberto sai do canto da janela, onde cobria um campo, e fica no lugar dele, no alto da página
  var lugarDoAviso = $('[data-lugar-do-aviso]');
  if (lugarDoAviso) { document.addEventListener('DOMContentLoaded', function () { var casa = $('.ui-avisos'); if (casa) { lugarDoAviso.appendChild(casa); } }); }

  // ---- complete o pedido: a soma dos tamanhos ao vivo, e a verba que o modelo escolhe sem travar a página
  var completar = $('form[data-completar]');
  if (completar) {
    var valor = function (t) { return parseFloat(String(t).replace(/\./g, '').replace(',', '.')) || 0; };
    var somar = function () {
      todos('[data-total]', completar).forEach(function (f) {
        var soma = todos('[data-parte]', f).reduce(function (s, i) { return s + valor(i.value); }, 0), total = valor(f.getAttribute('data-total'));
        $('[data-soma]', f).textContent = soma === total ? 'O total fecha com o pedido: ' + f.getAttribute('data-total') + '.'
          : soma === 0 ? 'Sem quantidades, o item segue sem divisão.' : 'A soma deu ' + String(soma).replace('.', ',') + ', e o pedido é de ' + f.getAttribute('data-total') + '.';
      });
    };
    completar.addEventListener('input', somar); somar();
    todos('[data-enderecos]', completar).forEach(function (b) { b.hidden = false; });      // sem JavaScript os botões não fazem nada, e ficam escondidos
    completar.addEventListener('click', function (e) {
      var outro = e.target.closest('[data-endereco]'), campo = completar.elements.endereco;
      if (outro) { var antes = campo.value; campo.value = outro.textContent; outro.textContent = antes; campo.focus(); }      // troca os dois, e o de antes continua à mão
    });
    var estado = $('[data-estado]', completar), frase = document.createElement('span');
    estado.textContent = ''; estado.appendChild(frase);
    var diz = function (texto) { frase.textContent = texto; };
    // as perguntas que mexem no preço entram no fim da página só quando esse fim está fora da janela. Com ele à vista, a frase do pé avisa, e a pessoa abre quando quiser
    if (completar.hasAttribute('data-medidas')) {
      var chegou = '', aviso = document.createElement('span');
      estado.appendChild(aviso);
      var entra = function () { estado.insertAdjacentHTML('beforebegin', chegou); chegou = ''; aviso.textContent = ''; };
      var cabe = function () { if (chegou && estado.getBoundingClientRect().top > innerHeight) { entra(); } };
      ['scroll', 'resize'].forEach(function (quando) { window.addEventListener(quando, cabe, { passive: true }); });
      var avisa = function () {
        var caixa = document.createElement('div'), abre = document.createElement('button'); caixa.innerHTML = chegou;
        var uma = todos('input', caixa).length === 1;
        abre.type = 'button'; abre.className = 'abre'; abre.textContent = uma ? 'Ver a pergunta' : 'Ver as perguntas';
        abre.addEventListener('click', function () { entra(); $('[data-assunto="preco"] input', completar).focus(); });
        aviso.textContent = uma ? ' Uma pergunta muda o preço. ' : ' Algumas perguntas mudam o preço. '; aviso.appendChild(abre);
      };
      perguntaAteChegar(completar, 'medidas', 3000, function (html) { chegou = html; cabe(); if (chegou) { avisa(); } });
    }
    // a página recusada e o rascunho voltam com o que a pessoa escreveu, e isso já é dela. O que o pacote de interface devolveu antes deste arquivo ligar também: o campo está diferente do que veio do servidor
    var mexeu = {}, dela = function (el) { var f = el.closest('[data-assunto]'); if (f) { mexeu[f.getAttribute('data-assunto')] = 1; } };
    ((completar.getAttribute('data-mexeu') || '') + (completar.hasAttribute('data-recusada') ? ' entrega variacao preco' : '')).split(' ').forEach(function (nome) { mexeu[nome] = 1; });
    var campos = function (r) { return todos('input,select,textarea', r).filter(function (c) { return c.name && c.closest('[data-assunto]'); }); };
    var devolvidos = campos(completar).filter(diferente); devolvidos.forEach(dela);
    // o envio que caiu volta pelo pacote, que liga depois deste arquivo e avisa cada campo mexido (aoMexer). Com o rascunho na página, a frase é uma só: a do servidor, que sabe se a confirmação entrou
    document.addEventListener('ui:pronto', function () {
      var doPacote = completar.previousElementSibling;
      if (doPacote && doPacote.classList.contains('ui-faixa') && $('[data-rascunho]')) { doPacote.remove(); }
    });

    // ---- o rascunho: o que a pessoa escreveu vai para o banco 2 segundos depois de ela parar, a cada 10 segundos se ela não para, e ao sair da página, só com as partes em que ela mexeu. Entre uma gravação e outra há pelo menos 10
    // segundos, e por isso são no máximo 6 por minuto. A cópia da aba cobre a página que recarrega antes de a última gravação chegar ao banco, e leva o número da pessoa: outra não a recebe
    var COPIA = 'completar:' + completar.getAttribute('data-de-quem') + ':' + completar.elements.processo.value, PAUSA = 2000, ENTRE = 10000;
    var visto = completar.elements.visto;      // não vem nos segundos da publicação em que a função do banco ainda é a de antes
    var escrito = function () {
      var s = new URLSearchParams();
      campos(completar).forEach(function (c) {
        if (mexeu[c.closest('[data-assunto]').getAttribute('data-assunto')] && (c.type !== 'radio' || c.checked)) { s.set(c.name, c.type === 'checkbox' && !c.checked ? '0' : c.value); }
      });
      return s.toString();
    };
    // o que já chegou diferente do que veio do servidor (o navegador devolve o texto ao recarregar) é mais novo do que o rascunho do banco, e vai para lá como se a pessoa tivesse acabado de escrever
    var guardado = devolvidos.length ? null : escrito(), marcado = null, ultima = 0, indo = false, enviou = false, semGravar = 0;      // semGravar é a hora da primeira mudança que ainda não foi para o banco
    try {
      var copia = JSON.parse(sessionStorage.getItem(COPIA)); sessionStorage.removeItem(COPIA);
      if (copia && Date.now() - copia.quando < 60000 && copia.escrito !== guardado) {
        new URLSearchParams(copia.escrito).forEach(function (v, nome) {
          campos(completar).filter(function (c) { return c.name === nome; }).forEach(function (c) {
            if (c.type === 'radio') { c.checked = c.value === v; } else if (c.type === 'checkbox') { c.checked = v === '1'; } else { c.value = v; }
            dela(c);
          });
        });
        guardado = null; somar();
        if (visto && copia.visto) { visto.value = copia.visto; }      // o que ela escreveu é de antes desta página, e a confirmação da colega ainda não foi vista
      }
    } catch (erro) { /* o navegador não deixa guardar nada na aba, e fica o rascunho do banco */ }
    var guarda = function (saindo) {
      clearTimeout(marcado); marcado = null; semGravar = 0;
      var agora = escrito();
      if (enviou || agora === guardado) { return; }
      if (saindo === true) { try { sessionStorage.setItem(COPIA, JSON.stringify({ escrito: agora, quando: Date.now(), visto: visto ? visto.value : '' })); } catch (erro) { /* idem */ } } else if (indo) { marca(); return; }
      var pede = new URLSearchParams(agora); pede.set('acao', 'rascunho');
      ['token', 'processo'].forEach(function (n) { pede.set(n, completar.elements[n].value); });
      ultima = Date.now(); indo = true; guardado = agora;
      fetch(completar.action, { method: 'POST', body: pede, credentials: 'same-origin', keepalive: true, headers: { 'x-requested-with': 'interface' } }).then(function (r) {
        // a sessão acabou: o aviso é o de toda página, que guarda o texto na aba e leva à entrada
        if (r.status === 401 && window.UI) { guardado = null; window.UI.carrega(document.createElement('div'), completar.action); return true; }
        return r.ok && !r.redirected;      // quem é levado a outra página não teve o texto gravado
      }, function () { return false; }).then(function (foi) { indo = false; if (!foi) { guardado = null; marca(); } });
    };
    var marca = function () {
      var agora = Date.now(); semGravar = semGravar || agora;
      clearTimeout(marcado); marcado = setTimeout(guarda, Math.max(Math.min(PAUSA, semGravar + ENTRE - agora), ultima + ENTRE - agora));
    };
    if (guardado === null) { marca(); }
    aoMexer(completar, function (el) { dela(el); marca(); });
    completar.addEventListener('submit', function (e) { setTimeout(function () { if (!e.defaultPrevented) { enviou = true; clearTimeout(marcado); } }, 0); });
    window.addEventListener('pageshow', function (e) { if (e.persisted) { enviou = false; } });
    window.addEventListener('pagehide', function () { guarda(true); });
    document.addEventListener('visibilitychange', function () { if (document.hidden && Date.now() - ultima >= ENTRE) { guarda(); } });      // o celular pode fechar a página escondida sem avisar

    if (completar.hasAttribute('data-perguntar')) {
      if (!mexeu.dotacao) { diz('O sistema ainda está comparando o pedido com as verbas da secretaria. Você já pode confirmar.'); }
      // quem sai da página larga a resposta, e o servidor termina e grava a verba do mesmo jeito. O pedido novo tem 0,3 segundo para sair do navegador antes disso
      var sai = new AbortController(), desde = Date.now(), larga = function () { sai.abort(); };
      completar.addEventListener('submit', function (e) { if (!e.defaultPrevented) { setTimeout(larga, Math.max(0, desde + 300 - Date.now())); } });
      window.addEventListener('pagehide', larga);
      var envio = new URLSearchParams(); envio.set('acao', 'modelo');
      ['token', 'processo'].forEach(function (n) { envio.set(n, completar.elements[n].value); });
      fetch(completar.action, { method: 'POST', body: envio, credentials: 'same-origin', signal: sai.signal })
        .then(function (r) { return r.ok ? r.text() : ''; }).then(function (html) {
        var caixa = document.createElement('div'); caixa.innerHTML = html;
        parado(completar, function () {
          var nova = $('[data-assunto="dotacao"]', caixa), velha = $('[data-assunto="dotacao"]', completar), troca = nova && velha && !mexeu.dotacao && !usando(velha);
          if (troca) { velha.replaceWith(nova); }
          diz(troca ? 'A verba está pronta para você conferir.' : '');
        });
      }).catch(function () { diz(''); });
    }
  }

  // ---- abrir e fechar no lugar: corrigir uma parte, devolver com o motivo, preencher o responsável e o prazo
  function mostra(id, abre) {
    var forma = document.getElementById(id), parte = forma && forma.closest('.parte');
    if (!forma) return false;
    forma.hidden = !abre;
    if (parte) $('.miolo', parte).hidden = abre;
    todos('[data-abre="' + id + '"]').forEach(function (b) { b.setAttribute('aria-expanded', String(abre)); });
    if (abre) {
      var campo = $('textarea, input:not([type=hidden])', forma);
      forma.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      if (campo) campo.focus({ preventScroll: true });
    }
    return true;
  }
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var abre = e.target.closest('[data-abre]'), fecha = e.target.closest('[data-fecha]');
    if (abre) {
      var alvo = document.getElementById(abre.getAttribute('data-abre'));
      if (alvo && mostra(alvo.id, alvo.hidden || !!abre.closest('.barra-da-leitura'))) e.preventDefault();
    } else if (fecha) {
      var forma = document.getElementById(fecha.getAttribute('data-fecha'));
      forma.reset();
      mostra(forma.id, false);
      var quem = $('[data-abre="' + forma.id + '"]');
      if (quem) quem.focus();
    } else if (e.target.closest('[data-primeira-falta]')) {
      e.preventDefault();
      var falta = $('.falta-dado');
      if (falta) { falta.scrollIntoView({ block: 'center', behavior: 'smooth' }); falta.tabIndex = -1; falta.focus({ preventScroll: true }); }
    }
  });

  // ---- voltar: a página de onde a pessoa veio abre na mesma altura. O pacote de interface guarda um lugar por endereço, e só vale o da mesma compra e do mesmo documento
  todos('a[data-de-volta]').forEach(function (a) {
    var lugar;
    try { lugar = (JSON.parse(sessionStorage.getItem('ui:lugares')) || {})[a.pathname]; } catch (erro) { return; }
    if (!lugar || !lugar.url) return;
    var pedido = new URL(a.href).searchParams, guardado = new URL(lugar.url).searchParams, serve = true;
    pedido.forEach(function (valor, nome) { if (guardado.get(nome) !== valor) serve = false; });
    if (serve) a.setAttribute('data-ui-voltar', '');
  });

  // ---- a barra que acompanha a leitura some quando os mesmos botões aparecem no fim do documento
  var barra = $('[data-barra]'), fim = $('#fim');
  if (barra && fim && 'IntersectionObserver' in window) {
    new IntersectionObserver(function (vistos) { barra.classList.toggle('no-fim', vistos[0].isIntersecting); }, { rootMargin: '0px 0px -40px 0px' }).observe(fim);
  }

  // ---- a pesquisa de preços: o filtro no lugar, e a primeira busca, que é pedida com a página já na tela
  document.addEventListener('click', function (e) {
    var botao = e.target.closest('[data-so-atencao]');
    if (!botao || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    var liga = botao.getAttribute('aria-pressed') !== 'true', endereco = new URL(location.href);
    document.getElementById(botao.getAttribute('data-so-atencao')).classList.toggle('so-atencao', liga);
    botao.setAttribute('aria-pressed', String(liga));
    if (liga) endereco.searchParams.set('atencao', '1'); else endereco.searchParams.delete('atencao');
    history.replaceState(history.state, '', endereco);
  });
  // a tabela do processo vai com as linhas e as colunas: a cópia é da parte da página, e o editor do processo cola uma tabela
  document.addEventListener('click', function (e) {
    var botao = e.target.closest('[data-copia-a-tabela]');
    if (!botao) return;
    var faixa = document.createRange(), escolhido = getSelection(), diz = botao.parentNode.querySelector('[role=status]');
    faixa.selectNodeContents(document.getElementById(botao.getAttribute('data-copia-a-tabela')));
    escolhido.removeAllRanges();
    escolhido.addRange(faixa);
    var foi = document.execCommand('copy');
    if (foi) escolhido.removeAllRanges();
    diz.textContent = foi ? botao.getAttribute('data-copiado') : 'A tabela está selecionada. Aperte Command e C, ou Ctrl e C.';
  });
  // o último dia para a empresa responder muda também dentro do texto do pedido
  function acertaOPrazo(campo) {
    var texto = document.getElementById(campo.getAttribute('data-prazo-do-pedido')), velho = campo.getAttribute('data-no-texto');
    if (!/^\d{2}\/\d{2}\/\d{4}$/.test(campo.value) || campo.value === velho || texto.value.indexOf(velho) < 0) return;
    texto.value = texto.value.replace(velho, campo.value);
    campo.setAttribute('data-no-texto', campo.value);
  }
  ['input', 'change', 'focusout'].forEach(function (quando) {
    document.addEventListener(quando, function (e) { if (e.target.matches && e.target.matches('[data-prazo-do-pedido]')) acertaOPrazo(e.target); });
  });
  // os preços de dentro do item chegam quando a pessoa aperta a linha dele, com o mouse, o dedo ou o teclado
  function chegaODentro(item) {
    var lugar = item && $('[data-dentro]', item);
    if (!lugar) return;
    var url = lugar.getAttribute('data-dentro');
    lugar.removeAttribute('data-dentro');
    window.UI.carrega(lugar, url);
  }
  document.addEventListener('pointerdown', function (e) { chegaODentro(e.target.closest('.item-preco')); });
  document.addEventListener('toggle', function (e) { if (e.target.open) chegaODentro(e.target.closest('.item-preco')); }, true);
  // quem respondeu se escolhe na lista das empresas consultadas, e o nome só se escreve quando é outra
  function quemRespondeu(lista) {
    var caixa = $('[data-so-outra]', lista.form), nome = $('input', caixa);
    caixa.hidden = lista.value !== '-';
    nome.required = !caixa.hidden;
  }
  document.addEventListener('change', function (e) { if (e.target.matches('[data-quem-respondeu]')) quemRespondeu(e.target); });
  // o botão de gravar a mudança só acende quando o texto não é mais o que está gravado
  function acendeSeMudou(forma) {
    var campo = $('textarea', forma), botao = $('button[type=submit]', forma), igual = campo.value.trim() === campo.defaultValue.trim();
    botao.disabled = igual;
    if (igual) botao.title = forma.getAttribute('data-so-se-mudar'); else botao.removeAttribute('title');
  }
  document.addEventListener('input', function (e) { var forma = e.target.closest('[data-so-se-mudar]'); if (forma) acendeSeMudou(forma); });
  window.addEventListener('pageshow', function () { todos('[data-so-se-mudar]').forEach(acendeSeMudou); });
  // a obra: Chegou tudo liga os cinco papéis num clique, e desliga quando a pessoa tira um deles. Depois de salvar, a folha baixa sozinha, uma vez só: recarregar a página não a baixa de novo
  document.addEventListener('change', function (e) {
    var forma = e.target.closest('.papeis-da-obra'), tudo = forma && $('[data-todos-os-papeis]', forma);
    if (!tudo) return;
    if (e.target === tudo) todos('[data-um-papel]', forma).forEach(function (c) { c.checked = tudo.checked; });
    else tudo.checked = todos('[data-um-papel]', forma).every(function (c) { return c.checked; });
  });
  document.addEventListener('ui:pronto', function () {
    var folha = $('[data-baixa-sozinho]');
    if (!folha) return;
    history.replaceState(history.state, '', location.href.replace(/&baixar=1/, ''));
    folha.click();
  });
  // copiar um texto da página, e levar a empresa consultada ao lugar de anotar a resposta
  document.addEventListener('click', function (e) {
    var copia = e.target.closest('[data-copia]'), responde = e.target.closest('[data-responde]');
    if (copia) {
      var texto = document.getElementById(copia.getAttribute('data-copia')), diz = copia.parentNode.querySelector('[role=status]');
      todos('[data-prazo-do-pedido="' + texto.id + '"]').forEach(acertaOPrazo);
      texto.focus({ preventScroll: true });
      texto.select();
      if (!document.execCommand('copy') && navigator.clipboard) navigator.clipboard.writeText(texto.value);
      copia.focus({ preventScroll: true });
      diz.textContent = copia.getAttribute('data-copiado');
      setTimeout(function () { diz.textContent = ''; }, 6000);
    } else if (responde && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      var forma = document.getElementById(responde.getAttribute('data-onde')).nextElementSibling;
      e.preventDefault();
      forma.elements.da_lista.value = responde.getAttribute('data-responde');
      quemRespondeu(forma.elements.da_lista);
      forma.scrollIntoView({ block: 'center', behavior: 'smooth' });
      forma.elements.valor.focus({ preventScroll: true });
    }
  });
  // o arquivo da proposta: o nome aparece, dá para tirar, e o que não serve nem sai da página
  function tamanho(arquivo) {      // para cima, na primeira casa: o arquivo que passa do limite nunca aparece com o tamanho do limite
    return arquivo.size < 1e6 ? Math.max(1, Math.round(arquivo.size / 1000)) + ' KB' : (Math.ceil(arquivo.size / 1e5) / 10).toFixed(1).replace('.', ',') + ' MB';
  }
  function escolheu(caixa, frase) {
    var campo = $('input[type=file]', caixa), arquivo = campo.files[0], nome = $('[data-nome]', caixa), tira = $('[data-tira-arquivo]', caixa);
    if (arquivo && !frase) {
      if (arquivo.size > Number(caixa.getAttribute('data-limite'))) frase = caixa.getAttribute('data-grande').replace('{tamanho}', tamanho(arquivo));
      else if (!/\.(pdf|png|jpe?g)$/i.test(arquivo.name)) frase = caixa.getAttribute('data-outro-tipo');
      if (frase) { campo.value = ''; arquivo = null; }
    }
    if (!caixa.vazio) caixa.vazio = nome.textContent;
    nome.textContent = arquivo ? arquivo.name + ' (' + tamanho(arquivo) + ')' : frase || caixa.vazio;
    caixa.classList.toggle('com-arquivo', !!arquivo);
    caixa.classList.toggle('com-erro', !!frase);
    tira.hidden = !arquivo;
  }
  function ligaArquivo(caixa) {
    var campo = $('input[type=file]', caixa);
    if (caixa.vazio) return;      // a caixa que ficou na página quando o resto trocou em volta dela já está ligada
    caixa.vazio = $('[data-nome]', caixa).textContent;
    campo.addEventListener('change', function () { escolheu(caixa); });
    $('[data-tira-arquivo]', caixa).addEventListener('click', function () {
      campo.value = '';
      escolheu(caixa);
      campo.focus();
    });
    if (campo.files.length) escolheu(caixa);
  }
  function ligaODentro(lugar) {
    todos('[data-arquivo]', lugar).forEach(ligaArquivo);
    todos('[data-so-se-mudar]', lugar).forEach(acendeSeMudou);
  }
  ligaODentro(document);
  document.addEventListener('ui:chegou', function (e) { ligaODentro(e.target); });
  // o envio de dentro de um item leva o filtro junto, e a lista volta como estava. A espera que já acabou também vai, e a página não procura tudo de novo
  function leva(forma, nome) {
    if (forma.elements[nome]) return;
    var campo = document.createElement('input');
    campo.type = 'hidden'; campo.name = nome; campo.value = '1';
    forma.appendChild(campo);
  }
  document.addEventListener('submit', function (e) {
    if ($('[data-so-atencao][aria-pressed=true]') && e.target.closest('.lista-precos')) leva(e.target, 'atencao');
    if ($('#lista-dos-precos') && /[?&]procura=1/.test(location.search)) leva(e.target, 'procura');
  }, true);
  // os preços: cada chamada confere os itens que cabem em 20 segundos, e a seguinte continua de onde ela parou. A chamada que cai é feita de novo, e quem espera não faz nada.
  // Com para() valendo, a chamada seguinte não sai
  function preparaOsPrecos(url, diz, fim, para) {
    var prontos = 0, paradas = 0, quedas = 0;
    (function pede() {
      if (para && para()) { fim(false, prontos); return; }
      fetch(url, { credentials: 'same-origin', keepalive: true }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error('sem resposta');
        return r.json();
      }).then(function (d) {
        prontos += d.prontos;
        if (d.esperando && !d.prontos) { setTimeout(pede, 2000); return; }      // outra página está conferindo estes itens: esta espera, e o modelo não é pago de novo
        paradas = d.prontos ? 0 : paradas + 1;
        if (!d.faltam || paradas > 1) { fim(!d.faltam, prontos); return; }
        diz(prontos);
        setTimeout(pede, paradas ? 1000 : 0);      // o modelo fora do ar: mais uma chamada, e a página abre com a pesquisa do próprio banco
      }).catch(function () {
        quedas += 1;
        if (quedas > 2) { fim(false, prontos); return; }
        diz(0);
        setTimeout(pede, 3000);
      });
    })();
  }
  // a lista abre inteira na hora, e a linha de cada item recebe o preço dele quando fica pronto. A página não abre de novo: quem já está num item, ou escrevendo, continua onde estava
  var procura = $('[data-prepara]'), adianta = $('[data-adianta-os-precos]'), lugar = procura || $('[data-completa]'), pedida = 0, proxima = 0, partes = {};
  function chegou(lugar) { lugar.dispatchEvent(new CustomEvent('ui:chegou', { bubbles: true })); }
  function poeOPreco(html) {
    var molde = document.createElement('template');
    molde.innerHTML = html;
    var novo = molde.content.firstElementChild, item = document.getElementById(novo.id), celulas = todos('.celula', item);
    // o provisório que ainda não se completou fica como está
    if (!item.hasAttribute('data-procurando') && (!item.hasAttribute('data-provisorio') || novo.hasAttribute('data-provisorio'))) return;
    todos('.celula', novo).forEach(function (celula, i) { celulas[i].innerHTML = celula.innerHTML; });      // a linha é a mesma: o foco e o clique que já começou nela continuam valendo
    item.removeAttribute('data-procurando');
    ['data-atencao', 'data-provisorio'].forEach(function (nome) { item.toggleAttribute(nome, novo.hasAttribute(nome)); });
    if (escreve(item)) return;      // ela está escrevendo dentro dele: o preço da linha troca, e o que há dentro fica até ela gravar
    if (item.open) { trocaODentro(item, novo.lastElementChild); return; }
    item.lastElementChild.replaceWith(novo.lastElementChild);
    chegou(item.lastElementChild);
  }
  var CAMPOS = 'textarea, select[name], input:not([type=hidden])';
  function mudou(c) {
    if (c.type === 'file') return c.files.length > 0;
    if (c.tagName !== 'SELECT') return c.value !== c.defaultValue;
    var veio = todos('option[selected]', c).pop() || c.options[0];
    return !!veio && c.value !== veio.value;
  }
  function escreve(lugar) { return todos(CAMPOS, lugar).some(mudou); }
  // o que chegou entra em volta do que ela escreve. A caixa do campo com texto dela, ou com o cursor, não sai da página: ficam o cursor, o acento pela metade e o arquivo escolhido.
  // O par de cada campo se acha pelo id. Se o que ela escreveu não tem lugar no que chegou, nada troca até ela gravar, e a volta é falsa
  function entraEmVolta(velho, novo) {
    var fica = new Map(), caixas = [], cabe = true;
    function parDe(c) { return c.id && $('[id="' + c.id + '"]', novo); }
    function caixaDe(c, raiz) { while (c.parentNode !== raiz && !c.parentNode.matches('form, .pedir-dentro')) c = c.parentNode; return c; }
    todos(CAMPOS, velho).forEach(function (c) {
      var par = parDe(c), dela = mudou(c), caminho = [];
      if (!dela && c !== document.activeElement) return;
      var a = caixaDe(c, velho), b = par && caixaDe(par, novo), caixa = a;
      for (; b && a !== velho && b !== novo && a.tagName === b.tagName; a = a.parentNode, b = b.parentNode) caminho.push([b, a]);
      if (a !== velho || b !== novo) { if (dela) cabe = false; return; }
      caminho.forEach(function (p) { fica.set(p[0], p[1]); });
      caixas.push(caixa);
    });
    if (!cabe) return false;
    if (!caixas.length) { velho.replaceWith(novo); return true; }
    caixas.forEach(function (caixa) {
      todos('textarea, input:not([type=hidden]):not([type=file])', caixa).forEach(function (c) {
        var par = parDe(c), dela = mudou(c), dizia = c.value, de = c.selectionStart, ate = c.selectionEnd;
        if (!par) return;
        c.defaultValue = par.defaultValue;
        if (!dela && c.value !== par.value) c.value = par.value;
        if (c.value !== dizia && c === document.activeElement) c.setSelectionRange(de, ate);
      });
    });
    (function troca(a, b) {
      var chegam = Array.from(b.childNodes), ficam = chegam.map(function (n) { return fica.get(n); });
      Array.from(a.childNodes).forEach(function (n) { if (ficam.indexOf(n) < 0) n.remove(); });
      var antesDe = a.firstChild;
      chegam.forEach(function (n, i) {
        if (!ficam[i]) { a.insertBefore(n, antesDe); return; }
        if (caixas.indexOf(ficam[i]) < 0) troca(ficam[i], n);
        antesDe = ficam[i].nextSibling;
      });
    })(velho, novo);
    return true;
  }
  // o item que ela abriu antes da hora guarda a frase da espera até o que há dentro chegar, e aí troca de uma vez só
  function trocaODentro(item, lugar) {
    var url = lugar.getAttribute('data-dentro');
    function poe() { if (entraEmVolta(item.lastElementChild, lugar)) chegou(item.lastElementChild); }      // ela pode ter começado a escrever enquanto a resposta vinha
    if (!url) { poe(); return; }      // com o último preço, o que há dentro já vem na mesma resposta
    fetch(url, { credentials: 'same-origin' }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error('resposta ' + r.status);
      return r.text();
    }).then(function (html) {
      lugar.innerHTML = html;
      lugar.removeAttribute('data-dentro');
      semSairDoLugar(poe);
    }).catch(function () {
      var foco = document.activeElement;
      if (escreve(item) || item.contains(foco) && foco.matches(CAMPOS)) return;      // a resposta caiu com ela escrevendo: o que há dentro fica até ela gravar
      semSairDoLugar(poe);
      chegaODentro(item);      // a sessão que venceu e a rede que caiu ficam com o aviso de toda página
    });
  }
  function oQueDiz(parte, dizia) { return todos('a, button', parte).filter(function (b) { return b.textContent.trim() === dizia; })[0]; }
  function trocaAParte(nome, html) {
    var parte = $('[data-muda="' + nome + '"]'), foco = document.activeElement;
    if (!parte || partes[nome] === html) return;
    partes[nome] = html;
    var dizia = parte.contains(foco) && foco.textContent.trim();
    parte.innerHTML = html;
    chegou(parte);
    var volta = dizia && oQueDiz(parte, dizia);
    if (volta) volta.focus({ preventScroll: true });
  }
  // o que a pessoa está usando fica na mesma altura da janela quando algo cresce acima dele: o campo em que ela escreve, o que está debaixo do mouse, o que tem o foco ou o primeiro
  // item que aparece. O botão da parte que mudou é outro com o mesmo nome
  function semSairDoLugar(muda) {
    function alto(e) { return (e.matches('[data-muda]') && e.firstElementChild || e).getBoundingClientRect().top; }      // a parte que muda não tem caixa própria, e vale o começo do que há nela
    function aparece(e) { return alto(e) < innerHeight && e.getBoundingClientRect().bottom > 0; }
    var foco = document.activeElement, mouse = $('.item-preco:hover') || $('[data-muda] a:hover, [data-muda] button:hover') || $('[data-muda]:hover');
    foco = foco && foco.closest('.item-preco, [data-muda]') && aparece(foco) ? foco : null;
    var guia = foco && foco.matches('input, textarea, select') ? foco : mouse || foco;
    if (!guia && scrollY > 0) guia = todos('.item-preco').filter(aparece)[0];
    if (!guia) { muda(); return false; }
    var parte = guia.closest('[data-muda]'), dizia = guia.textContent.trim(), antes = alto(guia), antesDaParte = parte && alto(parte);
    function volta() {
      var anda = alto(guia) - antes, cabe = document.documentElement.scrollHeight - innerHeight - scrollY;
      if (anda > cabe) document.body.style.paddingBottom = (parseFloat(getComputedStyle(document.body).paddingBottom) || 0) + anda - cabe + 'px';      // a página curta não tinha para onde rolar
      scrollBy(0, anda);
    }
    muda();
    if (!guia.isConnected) guia = oQueDiz(parte, dizia) || (antes = antesDaParte, parte);
    volta();
    Promise.resolve().then(function () { Promise.resolve().then(volta); });
    requestAnimationFrame(volta);      // o que chegou ainda monta as tabelas e os campos dele, e a janela só é pintada depois disto
    return true;
  }
  function trazOsPrecos(fim) {
    var esperam = todos('.item-preco[data-procurando], .item-preco[data-provisorio]').map(function (i) { return i.id.slice(5); }).join('-'), vez = ++pedida;
    var url = lugar.getAttribute('data-chegaram') + '&esperam=' + esperam + (fim ? '&procura=1' : ''), conta = $('[data-muda=conta]');
    clearTimeout(proxima);
    fetch(url, { credentials: 'same-origin' }).then(function (r) {
      if (r.redirected && conta) { window.UI.carrega(conta, url); return null; }      // a sessão venceu: o aviso é o de toda página
      if (!r.ok) throw new Error('resposta ' + r.status);
      return r.json();
    }).then(function (d) {
      if (!d || vez !== pedida) return;
      var usa = semSairDoLugar(function () { d.itens.forEach(poeOPreco); Object.keys(d.partes).forEach(function (nome) { trocaAParte(nome, d.partes[nome]); }); });
      if (d.faltam) proxima = setTimeout(function () { trazOsPrecos(fim); }, fim ? 0 : 2000);
      else if (d.abre && !usa && !$('.item-preco[open]')) document.getElementById('item-' + d.abre).open = true;      // quem só esperou vê a página como ela abre pronta, no primeiro item que falta resolver
    }).catch(function () {
      if (vez !== pedida) return;
      if (fim) demora();
      proxima = setTimeout(function () { trazOsPrecos(fim); }, 3000);
    });
  }
  // o modelo caiu e há preço provisório na lista: a página tenta de novo mais tarde, e troca o preço quando ele se completa. Com a página escondida, ou a pessoa escrevendo num desses
  // itens, ela espera a próxima vez. Quem começa a escrever no meio de uma tentativa para a tentativa ali
  function escreveNumProvisorio() { return todos('.item-preco[data-provisorio]').some(escreve); }
  function completaDepois(espera) {
    if (!lugar) return;
    setTimeout(function () {
      if (!$('.item-preco[data-provisorio]')) return;
      if (document.hidden || escreveNumProvisorio()) { completaDepois(espera); return; }
      preparaOsPrecos(lugar.getAttribute('data-prepara') || lugar.getAttribute('data-completa'), function () {}, function (tudo, prontos) {
        if (tudo || prontos) trazOsPrecos(true);
        if (!tudo) completaDepois(escreveNumProvisorio() ? espera : Math.min(espera * 2, 600000));
      }, escreveNumProvisorio);
    }, espera);
  }
  function demora() { var conta = $('[data-muda=conta]'); if (conta) conta.textContent = conta.getAttribute('data-demora'); }
  if (procura) {
    proxima = setTimeout(function () { trazOsPrecos(); }, 2000);
    preparaOsPrecos(procura.getAttribute('data-prepara'), function (prontos) { if (prontos) trazOsPrecos(); else demora(); }, function (tudo) {
      if (!tudo) {
        var aqui = new URL(location.href);
        aqui.searchParams.set('procura', '1');
        history.replaceState(history.state, '', aqui);
        completaDepois(Number(lugar.getAttribute('data-completa-em')));
      }
      trazOsPrecos(true);
    });
  } else if (lugar) {
    completaDepois(Number(lugar.getAttribute('data-completa-em')));
  } else if (adianta) {
    // a compra aberta já deixa os preços prontos, sem espera nem aviso. Depois de prontos, esta aba não pergunta de novo
    var endereco = adianta.getAttribute('data-adianta-os-precos'), jaFoi = false;
    try { jaFoi = sessionStorage.getItem(endereco) === 'prontos'; } catch (e) { jaFoi = false; }
    if (!jaFoi) preparaOsPrecos(endereco, function () {}, function (tudo) { if (tudo) trocaOQueMudou(); try { if (tudo) sessionStorage.setItem(endereco, 'prontos'); } catch (e) { return; } });
  }

  // ---- o registro de uma liberação: o botão diz o que vai ser gravado, e fica apagado, com o motivo ao lado, enquanto falta o que aquela resposta precisa
  todos('form[data-liberar]').forEach(function (forma) {
    var botao = $('button[type=submit]', forma), diz = $('[data-o-que-falta]', forma), caixa = $('[data-caixa-do-texto]', forma);
    var valor = function (nome) { var c = forma.elements[nome]; return c ? (c.type === 'file' ? c.files.length : c.value.trim()) : ''; };
    var de = { numero: 'numero', texto: 'texto_da_liberacao', arquivo: 'arquivo' };
    function olha() {
      var r = $('input[name=resposta]:checked', forma), pede = r.getAttribute('data-pede'), rotulo = r.getAttribute('data-rotulo');
      var falta = (pede && !pede.split('|').some(function (p) { return valor(de[p]); })) || !valor('dia');
      // o texto só é escrito quando muda: trocar o que está dentro do botão enquanto o mouse aperta faz o Safari perder o clique, e esta conta roda também na saída do campo
      if (botao.textContent !== r.getAttribute('data-botao')) botao.textContent = r.getAttribute('data-botao');
      botao.disabled = !!falta;
      diz.textContent = falta ? (valor('dia') ? r.getAttribute('data-dica') : 'Escreva o dia.') : '';
      caixa.hidden = !rotulo;
      if (rotulo) $('label', caixa).textContent = rotulo;
    }
    forma.addEventListener('input', olha);
    forma.addEventListener('change', olha);
    forma.addEventListener('click', function (e) { if (e.target.closest('[data-tira-arquivo]')) setTimeout(olha, 0); });
    olha();
  });
  // ---- os números do fim: o botão acende quando todos estão escritos e alguma coisa mudou
  todos('form[data-acende]').forEach(function (forma) {
    var botao = $('button[type=submit]', forma), diz = $('[data-o-que-falta]', forma), campos = todos('input:not([type=hidden])', forma);
    var agora = function () { return campos.map(function (c) { return c.value.trim(); }).join('|'); }, primeira = agora(), jaGravado = !!$('[data-fecha]', forma);
    function olha() {
      var vazio = campos.filter(function (c) { return !c.value.trim(); })[0], igual = jaGravado && agora() === primeira;
      botao.disabled = !!vazio || igual;
      diz.textContent = vazio ? vazio.getAttribute('data-falta') || 'Escreva o dia da disputa.' : '';
    }
    forma.addEventListener('input', olha);
    forma.addEventListener('change', olha);
    forma.addEventListener('reset', function () { setTimeout(olha, 0); });
    olha();
  });

  // ---- as respostas do termo e do estudo (contato/tela_das_respostas.py): cada uma grava no clique, ou quando a pessoa sai do campo, e a página troca só o que mudou. Uma vai de cada vez, na ordem em
  // que a pessoa respondeu, e a que não chegou é mandada de novo sozinha. O botão de enviar espera a última, e só manda quando o que está na tela é o que está guardado
  var respostas = document.getElementById('respostas');
  if (respostas) {
    var fila = [], indoAgora = false, querEnviar = null, podeEnviar = false, abreDeNovo = false, tentativas = 0, estadoDela = $('[data-estado-da-resposta]'), visto = respostas.elements.vistos;
    var dizDela = function (texto) { estadoDela.textContent = texto; estadoDela.closest('section').hidden = !texto && !$('.pergunta,.confira,.campo-fixo', estadoDela.closest('section')); };
    // a resposta não entrou, ou o texto mudou sem a pessoa ler: o envio que esperava não sai, e ela vê por quê
    var avisa = function (texto) {
      var esperava = querEnviar; querEnviar = null;
      dizDela(texto + (esperava ? ' O documento ainda não foi enviado. Confira e envie.' : ''));
      if (esperava) { estadoDela.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
    };
    var dono = function (el) { return el.closest && el.closest('[data-da-resposta]'); };
    var pedidoDela = function (quais) {
      var pede = new URLSearchParams();
      ['token', 'processo', 'de', 'tipo', 'acao', 'vistos'].forEach(function (n) { if (respostas.elements[n]) { pede.set(n, respostas.elements[n].value); } });
      pede.set('sobre', respostas.getAttribute('data-ultima') || '0');
      quais.forEach(function (qual) {
        todos('[data-da-resposta="' + qual + '"]').forEach(function (el) {
          (el.matches('fieldset') ? todos('input,textarea', el) : [el]).forEach(function (c) { if (c.type !== 'radio' || c.checked) { pede.set(c.name, c.value); } });
        });
      });
      return pede;
    };
    // o pedaço novo entra sem tirar o cursor nem o que a pessoa está escrevendo em outro campo dele
    var trocaPedaco = function (velho, html, acabou) {
      var molde = document.createElement('template'), ativo = document.activeElement, dentro = velho.contains(ativo) && ativo.id, marca = null, escritos = {};
      try { marca = dentro && [ativo.selectionStart, ativo.selectionEnd]; } catch (erro) { /* o campo de escolha não tem cursor */ }
      todos('input[type="text"],textarea', velho).forEach(function (c) { if (c.value !== c.defaultValue && !(acabou && dono(c).getAttribute('data-da-resposta') === acabou && c.id !== dentro)) { escritos[c.id] = c; } });
      molde.innerHTML = html;
      var novo = molde.content.firstElementChild;
      Object.keys(escritos).forEach(function (id) { var c = molde.content.getElementById(id); if (c) { c.value = escritos[id].value; c.hidden = escritos[id].hidden; } });
      velho.replaceWith(novo);
      var volta = dentro && document.getElementById(dentro);
      if (volta) { volta.hidden = false; volta.focus({ preventScroll: true }); if (marca && marca[0] !== null) { try { volta.setSelectionRange(marca[0], marca[1]); } catch (erro) { /* idem */ } } }
    };
    var recebe = function (d, qual) {
      if (d.abre) { abreDeNovo = true; return; }
      visto.value = d.vistos; respostas.setAttribute('data-ultima', Math.max(d.ultima, Number(respostas.getAttribute('data-ultima')) || 0));
      d.partes.forEach(function (p) { var velha = document.getElementById('parte-' + p.ordem); if (velha && $('.corrigir', velha) && $('.corrigir', velha).hidden) { trocaPedaco(velha, p.html, qual); } });
      Object.keys(d.perguntas).forEach(function (id) { var velha = document.getElementById(id); if (velha && (id === qual || d.aviso)) { trocaPedaco(velha, d.perguntas[id], qual); } });
      // a pergunta que não existe mais sai da página, e o recado traz o que a pessoa tinha escrito nela
      todos('.pergunta', respostas).forEach(function (velha) { if (!d.perguntas[velha.id]) { velha.remove(); } });
      $('[data-quantas]').textContent = d.quantas; if (d.aviso) { avisa(d.aviso); } else { dizDela(''); }
      todos('[data-o-que-falta]').forEach(function (e) { e.textContent = d.falta; });
      todos('[data-envia]').forEach(function (b) { b.disabled = d.preso; b.form.elements.sobre.value = respostas.getAttribute('data-ultima'); });
      var doDado = document.getElementById('o-dado-mudou');
      if (doDado) { doDado.innerHTML = d.do_dado; }
      if (d.preso && querEnviar) { querEnviar = null; (d.do_dado ? doDado : estadoDela.closest('section')).scrollIntoView({ block: 'center', behavior: 'smooth' }); }
    };
    var manda = function () {
      if (indoAgora) { return; }
      if (!fila.length) {
        var botao = querEnviar; querEnviar = null;
        // com o texto escrito de novo, o envio leva a marca da página velha, e a resposta dele é a página nova com o aviso
        if (botao && !botao.disabled) { podeEnviar = true; botao.form.requestSubmit(botao); podeEnviar = false; } else if (abreDeNovo) { location.reload(); }
        return;
      }
      var qual = fila[0], corta = new AbortController(), relogio = setTimeout(function () { corta.abort(); }, 20000), demora = setTimeout(function () { dizDela('Guardando a sua resposta. Você pode continuar.'); }, 1500);
      var acabou = function () { clearTimeout(relogio); clearTimeout(demora); indoAgora = false; };
      indoAgora = true;
      fetch(respostas.action, { method: 'POST', body: pedidoDela([qual]), credentials: 'same-origin', signal: corta.signal, headers: { 'x-requested-with': 'interface' } }).then(function (r) {
        if (r.status === 401 && window.UI) { window.UI.carrega(document.createElement('div'), respostas.action); return null; }      // a sessão acabou: o aviso é o de toda página
        if (!r.ok && r.status !== 403) { throw new Error(r.status); }
        return r.json();
      }).then(function (d) {
        acabou();
        if (!d) { return; }
        tentativas = 0;
        // a pessoa mexeu de novo na mesma resposta enquanto esta ia: ela já está outra vez na fila
        fila.shift();
        if (d.partes || d.abre) { recebe(d, fila.indexOf(qual) < 0 ? qual : ''); } else { avisa(d.aviso || ''); }
        manda();
      }).catch(function () {
        acabou(); tentativas += 1;
        dizDela('O sistema está guardando a sua resposta. Você pode continuar.');
        setTimeout(manda, Math.min(15000, 1000 * tentativas));
      });
    };
    var guardaResposta = function (el) {
      var d = dono(el), qual = d && d.getAttribute('data-da-resposta');
      if (!qual) { return; }
      if (fila.indexOf(qual, indoAgora ? 1 : 0) < 0) { fila.push(qual); }
      manda();
    };
    document.addEventListener('change', function (e) {
      var d = dono(e.target);
      if (!d) { return; }
      if (e.target.type === 'radio') {
        var pede = e.target.getAttribute('data-pede').split(' ');
        todos('[data-campo]', d).forEach(function (c) { c.hidden = pede.indexOf(c.getAttribute('data-campo')) < 0; });
        var primeiro = todos('[data-campo]:not([hidden]) input', d).filter(function (c) { return !c.value; })[0];
        if (primeiro) { primeiro.focus(); }
      }
      guardaResposta(e.target);
    });
    document.addEventListener('keydown', function (e) {
      if (!dono(e.target) || e.target.type === 'radio') { return; }
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.target.blur(); }
      if (e.key === 'Escape') { e.target.value = e.target.defaultValue; e.target.blur(); }
    });
    // o "Mudar" da sugestão abre o campo no lugar dele, e quem sai sem mudar nada o fecha
    document.addEventListener('click', function (e) {
      var muda = e.target.closest('[data-muda]'), campo = muda && document.getElementById(muda.getAttribute('data-muda'));
      if (!campo || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) { return; }
      e.preventDefault(); muda.hidden = true; campo.hidden = false; campo.focus(); campo.select();
    });
    document.addEventListener('focusout', function (e) {
      var muda = e.target.id && $('[data-muda="' + e.target.id + '"]');
      if (muda && e.target.value === e.target.defaultValue) { muda.hidden = false; e.target.hidden = true; }
    });
    window.addEventListener('submit', function (e) {
      if (e.target === respostas) { e.preventDefault(); e.stopImmediatePropagation(); return; }
      if (podeEnviar || !e.target.querySelector('[data-envia]')) { return; }
      // o campo que a pessoa vê com um texto que não foi guardado, como o que o sistema recusou, vai de novo antes do envio
      todos('[data-da-resposta] input[type="text"],[data-da-resposta] textarea,input[data-da-resposta],textarea[data-da-resposta]').forEach(function (c) {
        var qual = dono(c).getAttribute('data-da-resposta');
        if (c.value !== c.defaultValue && !c.hidden && !c.closest('[data-campo][hidden]') && fila.indexOf(qual) < 0) { fila.push(qual); }
      });
      if (!fila.length) { return; }
      e.preventDefault(); e.stopImmediatePropagation();
      querEnviar = e.submitter || $('[data-envia]', e.target); dizDela('Guardando a sua resposta. O envio sai em seguida.'); manda();
    }, true);
    // quem sai da página no meio leva a resposta para o banco mesmo assim
    window.addEventListener('pagehide', function () {
      var ativo = dono(document.activeElement);
      if (ativo && document.activeElement.type !== 'radio' && document.activeElement.value !== document.activeElement.defaultValue) { fila.push(ativo.getAttribute('data-da-resposta')); }
      if (fila.length) { fetch(respostas.action, { method: 'POST', body: pedidoDela(fila), credentials: 'same-origin', keepalive: true, headers: { 'x-requested-with': 'interface' } }).catch(function () {}); }
    });
  }

  // ---- o estudo que ainda espera os preços: a página pergunta, e abre de novo sozinha quando ele começa a ser escrito
  var nasce = $('[data-espera-o-texto]');
  if (nasce) {
    var vePronto = function () {
      if (document.hidden) { setTimeout(vePronto, 5000); return; }
      fetch(nasce.getAttribute('data-espera-o-texto'), { credentials: 'same-origin', headers: { accept: 'application/json' } }).then(function (r) {
        if (!r.ok || r.redirected) { throw new Error(r.status); }
        return r.json();
      }).then(function (d) { if (d.existe) { trocaSozinha(function () { location.reload(); }); } else { setTimeout(vePronto, 5000); } }).catch(function () { setTimeout(vePronto, 15000); });
    };
    setTimeout(vePronto, 3000);
  }

  // ---- a escrita: o relógio anda sozinho, e a página pergunta o que mudou de 2 em 2 segundos
  var painel = $('[data-escrita]');
  if (!painel) return;
  var segundos = Number(painel.getAttribute('data-segundos')) || 0, desde = Date.now() - segundos * 1000, ultima = Number(painel.getAttribute('data-ultima')) || 0;
  var relogio = $('[data-relogio]', painel), conta = $('[data-conta]', painel), progresso = $('progress', painel), demorando = $('[data-demora]', painel), falhas = 0;
  // Depois de 60 segundos sem parte nova a página diz que está demorando, mesmo que o servidor ainda não tenha percebido ou nem responda. Sem parte pronta, conta do começo da escrita.
  var prontas = progresso.value, parteEm = prontas ? Date.now() : desde, noServidor = !!demorando && !demorando.hidden, noTeto = !!painel.querySelector('[data-teto]:not([hidden])'), naTela = null;
  function confereDemora() { if (demorando) demorando.hidden = noTeto || !(noServidor || Date.now() - parteEm > 60000); }
  function anda() {
    var s = Math.max(0, Math.floor((Date.now() - desde) / 1000));
    relogio.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  }
  setInterval(anda, 1000);
  function poe(parte) {
    var velha = document.getElementById('parte-' + parte.ordem);
    if (!velha) return false;
    var molde = document.createElement('template');
    molde.innerHTML = parte.html;
    velha.replaceWith(molde.content);
    var item = $('.indice a[href="#parte-' + parte.ordem + '"]');
    if (item) item.parentNode.className = $('#parte-' + parte.ordem).className.replace('parte ', '');
    return true;
  }
  function pergunta() {
    fetch(painel.getAttribute('data-escrita') + '&depois_de=' + ultima, { credentials: 'same-origin', headers: { accept: 'application/json' } }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error(r.status);
      return r.json();
    }).then(function (d) {
      falhas = 0;
      desde = Date.now() - d.segundos * 1000;       // o relógio é o do servidor
      ultima = Math.max(ultima, d.ultima);
      conta.textContent = d.todas ? d.prontas + ' de ' + d.todas + ' partes prontas.' : 'Separando as partes.';
      if (d.prontas !== prontas) { prontas = d.prontas; parteEm = Date.now(); }
      noServidor = d.demora;
      var guardadas = $('[data-guardadas]');          // a resposta que saiu junto com a página chega depois dela
      if (guardadas && d.guardadas !== undefined && d.guardadas !== naTela) { guardadas.innerHTML = naTela = d.guardadas; }
      noTeto = d.teto;
      confereDemora();
      painel.querySelectorAll('[data-teto]').forEach(function (e) { e.hidden = !d.teto; });
      painel.querySelectorAll('[data-sem-teto]').forEach(function (e) { e.hidden = d.teto; });
      progresso.max = Math.max(1, d.todas);
      progresso.value = d.prontas;
      // a lista das partes acabou de chegar, ou a escrita terminou: a página abre de novo, inteira, com os botões da hora
      if (d.terminou || !d.partes.every(poe)) return trocaSozinha(function () { location.reload(); });
      setTimeout(pergunta, 2000);
    }).catch(function () {
      falhas += 1;                                    // sem internet, ou o sistema voltando: a escrita segue no servidor, e a página só pergunta mais devagar
      confereDemora();
      setTimeout(pergunta, Math.min(15000, 2000 * falhas));
    });
  }
  setTimeout(pergunta, 1000);
})();
