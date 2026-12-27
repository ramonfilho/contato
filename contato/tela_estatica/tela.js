/* Movimento e pequenos apoios da tela do piloto. Sem biblioteca. Tudo que a página faz sem este arquivo continua funcionando. */
(function () {
  'use strict';
  var reduz = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // Números do resumo contam até o valor (a ideia do Count Up do site). Com movimento reduzido o número já vem pronto.
  function reais(centavos) {
    var v = (centavos / 100).toFixed(2).split('.');
    return 'R$ ' + v[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + v[1];
  }
  if (!reduz) {
    todos('[data-count],[data-moeda]').forEach(function (el) {
      var moeda = el.hasAttribute('data-moeda');
      var alvo = Number(moeda ? el.getAttribute('data-moeda') : el.getAttribute('data-count'));
      if (!isFinite(alvo) || alvo <= 0) return;
      var inicio = null, duracao = 900;
      function passo(t) {
        if (inicio === null) inicio = t;
        var f = Math.min(1, (t - inicio) / duracao), e = 1 - Math.pow(1 - f, 3), v = Math.round(alvo * e);
        el.textContent = moeda ? reais(v) : v.toLocaleString('pt-BR');
        if (f < 1) requestAnimationFrame(passo);
      }
      requestAnimationFrame(passo);
    });
  }

  // A mesma limpeza de `limpo`, em contato/tela_do_piloto.py: o invisível some, e o que vale por espaço vira um espaço só. As duas listas vêm do
  // servidor, na marca deste script (contato/caracteres_dos_campos.py), e nada aqui depende da tabela de caracteres do navegador.
  var expressao = function (lista, depois) {
    var faixas = (lista || '').split(' ').filter(Boolean).map(function (f) { return '\\u{' + f.split('-').join('}-\\u{') + '}'; });
    return new RegExp(faixas.length ? '[' + faixas.join('') + ']' + depois : '(?!)', 'gu');
  };
  var marca = document.currentScript || document.createElement('script');
  var INVISIVEIS = expressao(marca.getAttribute('data-somem'), ''), ESPACOS = expressao(marca.getAttribute('data-viram-espaco'), '+');
  var limpo = function (texto) { return texto.replace(INVISIVEIS, '').replace(ESPACOS, ' ').replace(/^ | $/g, ''); };

  // Formulário com senha: a página confere antes de enviar o que o servidor recusaria, porque a senha digitada não volta na resposta dele. Cada campo com
  // data-erro (a frase da recusa) diz a regra dele: o e-mail (data-email, a do servidor), a senha repetida (data-igual-a) e a secretaria do perfil
  // Secretaria (data-exigida-por). O e-mail que já está na lista de usuários da página também para (data-email-repetido). O campo obrigatório só com espaço ou marca invisível conta como vazio.
  todos('form').forEach(function (form) {
    var campos = todos('[data-erro]', form);
    if (!campos.length) return;
    var erro = function (c) {
      var certo = c.value !== '' || !form.elements.papel || (c.getAttribute('data-exigida-por') || '').split(' ').indexOf(form.elements.papel.value) < 0;
      if (c.hasAttribute('data-igual-a')) certo = c.value === form.elements[c.getAttribute('data-igual-a')].value;
      if (c.hasAttribute('data-email')) {
        var email = limpo(c.value).toLowerCase();
        certo = new RegExp(c.getAttribute('data-email')).test(email);
        if (todos('[data-email-cadastrado]').some(function (u) { return u.textContent === email; })) return c.getAttribute('data-email-repetido');
      }
      return certo ? '' : c.getAttribute('data-erro');
    };
    var solta = function () { campos.forEach(function (c) { c.setCustomValidity(''); }); };
    form.addEventListener('input', solta);
    form.addEventListener('change', solta);
    form.addEventListener('submit', function (e) {
      todos('input[required]:not([type=password])', form).forEach(function (c) { if (!limpo(c.value)) c.value = ''; });
      campos.forEach(function (c) { c.setCustomValidity(erro(c)); });
      if (form.reportValidity()) return;
      e.preventDefault();
      e.stopImmediatePropagation();
    }, true);
  });

  // Carregando: ao filtrar, ordenar ou trocar de página, a tabela vira linhas-esqueleto até a nova página chegar.
  var area = $('#area');
  function carregando() { if (area) area.setAttribute('aria-busy', 'true'); }
  var filtros = $('#filtros');
  if (filtros) filtros.addEventListener('submit', carregando);
  todos('[data-carrega]').forEach(function (a) { a.addEventListener('click', function (e) {
    if (!e.ctrlKey && !e.metaKey && !e.shiftKey) carregando(); }); });
  window.addEventListener('pageshow', function () { if (area) area.setAttribute('aria-busy', 'false'); });

  // Pedido: a lista fechada mostra só o começo do item do catálogo, e o texto inteiro do escolhido fica embaixo dela quando não cabe.
  function mostrarInteiro(lista) {
    var texto = document.createElement('p'), regua = document.createElement('canvas').getContext('2d');
    texto.className = 'ajuda';
    texto.setAttribute('data-item-de', lista.id);
    lista.insertAdjacentElement('afterend', texto);
    function mostrar() {
      if (!lista.isConnected) { window.removeEventListener('resize', mostrar); return; }
      texto.textContent = lista.options[lista.selectedIndex].text;
      regua.font = getComputedStyle(lista).font;
      texto.hidden = regua.measureText(texto.textContent).width + 32 <= lista.clientWidth;      // 32: a seta e a borda da lista
    }
    lista.addEventListener('change', mostrar);
    window.addEventListener('resize', mostrar);
    mostrar();
  }
  todos('select[data-inteiro]').forEach(mostrarInteiro);
  window.addEventListener('pageshow', function () { window.dispatchEvent(new Event('resize')); });

  // Pedido: quem sai do campo do texto, ou do campo Trocar por outro item, dispara a consulta só daquela linha. Saem até `data-pedido` consultas ao
  // mesmo tempo, e a linha lenta não segura a seguinte. A que falha é refeita 2 vezes. Se não volta, o Abrir pedido procura o item no servidor, que
  // o mostra antes de gravar. Abrir pedido com linha sem resposta espera a linha e não envia nada: a pessoa confere o item e clica de novo.
  var pedido = $('form[data-pedido]');
  if (pedido) {
    var fila = [], correndo = 0, voltando = 0, querAbrir = false, liberado = 0, esperada = null, estado = $('[data-estado]', pedido);
    var campo = function (linha, letra) { return $('[name="' + letra + '_' + linha.getAttribute('data-linha') + '"]', linha); };
    var procurado = function (linha) { return limpo(campo(linha, 'b').value) || limpo(campo(linha, 't').value); };
    var dizer = function (linha, atributo) {      // a frase leva o número da linha para quem ouve a tela
      return '<p class="ajuda"><span class="sr-only">Linha ' + linha.getAttribute('data-linha') + ': </span>' + pedido.getAttribute(atributo) + '</p>';
    };
    var segurar = function (lugar, altura) {
      var celula = getComputedStyle(lugar).display === 'table-cell';
      lugar.style.height = celula ? altura : '';
      lugar.style.minHeight = celula ? '' : altura;
    };
    var andar = function () {
      while (fila.length && correndo < Number(pedido.getAttribute('data-pedido'))) consultar(fila.shift());
      if (querAbrir && !fila.length && !correndo && !voltando) {
        querAbrir = false;
        liberado = Date.now() + 1000;      // o clique ou o Enter repetido não abre com o item que acabou de aparecer
        if (esperada) esperada.scrollIntoView({ block: 'nearest' });
        esperada = null;
        estado.textContent = pedido.getAttribute('data-confira');
      }
    };
    var consultar = function (linha) {
      var q = procurado(linha), lugar = $('[data-item]', linha);
      correndo += 1;
      function acabar() { linha.pedindo = null; correndo -= 1; if (procurado(linha) !== q) pedirItem(linha); andar(); }
      if (!q) { acabar(); return; }
      if (linha.pedindo !== q) { linha.pedindo = q; linha.tentativas = 0; }
      (function () {
        var controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 8000);
        var dados = new URLSearchParams({ token: $('[name="token"]', pedido).value, acao: 'linha', n: linha.getAttribute('data-linha'), q: q, item: linha.item || '' });
        fetch(pedido.action, { method: 'POST', body: dados, credentials: 'same-origin', signal: controle.signal }).then(function (r) {
          if (!r.ok || r.redirected) throw new Error('resposta ' + r.status);      // a sessão que venceu leva à página de entrada
          return r.text();
        }).then(function (html) {
          clearTimeout(corte);
          if (procurado(linha) === q) {
            lugar.innerHTML = html;
            todos('select[data-inteiro]', lugar).forEach(mostrarInteiro);
            linha.item = '';
            linha.semResposta = false;
            segurar(lugar, '');
          }
          acabar();
        }).catch(function () {
          clearTimeout(corte);
          linha.tentativas += 1;
          if (linha.tentativas < 3 && procurado(linha) === q) {      // enquanto espera para refazer, a vaga é de outra linha
            correndo -= 1;
            voltando += 1;
            setTimeout(function () { voltando -= 1; fila.push(linha); andar(); }, 1000);
            andar();
            return;
          }
          if (procurado(linha) === q) { lugar.innerHTML = dizer(linha, 'data-sem-resposta'); linha.semResposta = true; }
          acabar();
        });
      })();
    };
    var pedirItem = function (linha) {
      var q = procurado(linha), lugar = $('[data-item]', linha), gerou = campo(linha, 'a');
      if (gerou && gerou.value === q && !linha.pedindo) return;       // o item na tela já é o deste texto
      // A linha não encolhe na espera: o botão não foge do clique que tirou o foco do campo. A altura da célula de tabela já é a mínima. No celular a
      // célula é um bloco, e com altura fixa a frase ficaria por cima do campo seguinte.
      segurar(lugar, q ? lugar.offsetHeight + 'px' : '');
      lugar.innerHTML = q ? dizer(linha, 'data-espera') : '';
      if (linha.pedindo || !q) return;      // a consulta que corre pede de novo ao acabar
      linha.pedindo = q;
      linha.tentativas = 0;
      fila.push(linha);
      andar();
    };
    var linhas = todos('tr[data-linha]', pedido);
    linhas.forEach(function (linha) {
      ['t', 'b'].forEach(function (letra) {
        campo(linha, letra).addEventListener('change', function () {
          estado.textContent = '';
          if (letra === 't') campo(linha, 'b').value = '';      // o texto novo não fica com o item da troca do texto velho
          pedirItem(linha);
        });
      });
      var guardado = $('input[name^="i_"]', linha);      // a página que voltou com erro: o item que a pessoa já tinha escolhido
      linha.item = guardado ? guardado.value : '';
      if (procurado(linha)) pedirItem(linha);
    });
    window.addEventListener('online', function () { linhas.forEach(function (l) { if (l.semResposta) { l.semResposta = false; pedirItem(l); } }); });
    // Enter passa ao campo seguinte, e nunca abre o pedido sem a pessoa clicar.
    pedido.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' || !e.target.matches('input, select')) return;
      e.preventDefault();
      var campos = todos('input:not([type="hidden"]), select, .acoes button', pedido);
      campos[campos.indexOf(e.target) + 1].focus();
    });
    pedido.addEventListener('submit', function (e) {
      if (Date.now() < liberado) { e.preventDefault(); return; }
      if (!fila.length && !correndo && !voltando) return;
      e.preventDefault();
      querAbrir = true;
      esperada = esperada || linhas.filter(function (l) { return l.pedindo; })[0];
      estado.textContent = pedido.getAttribute('data-terminando');
    });
  }

  // Retorno das ações: o aviso curto depois de exportar. data-aviso é só deste uso, e a frase de recusa de um campo fica em data-erro.
  // a lista abre na hora em que a pessoa escolhe o tipo. No voltar do navegador, a escolha volta a ser a da lista que está na tela
  todos('select[data-abre-ao-escolher]').forEach(function (s) {
    s.addEventListener('change', function () { s.form.submit(); });
    window.addEventListener('pageshow', function () { s.form.reset(); });
  });

  function aviso(texto) {
    var lugar = $('.avisos'); if (!lugar) return;
    var el = document.createElement('div'); el.className = 'aviso'; el.textContent = texto; lugar.appendChild(el);
    setTimeout(function () { el.classList.add('saindo'); setTimeout(function () { el.remove(); }, 300); }, 3500);
  }
  todos('a[data-aviso]').forEach(function (a) { a.addEventListener('click', function () { aviso(a.getAttribute('data-aviso')); }); });

  // A frase da espera muda com o tempo. Os segundos e os textos vêm da página, em data-frases, e `ja` são os segundos que a pessoa já esperou.
  // Devolve a função que para a troca.
  function contarFrases(frase, dono, ja) {
    var relogios = [];
    JSON.parse(dono.getAttribute('data-frases') || '[]').forEach(function (f) {
      if (f[0] <= (ja || 0)) frase.textContent = f[1];
      else relogios.push(setTimeout(function () { frase.textContent = f[1]; }, (f[0] - (ja || 0)) * 1000));
    });
    return function () { relogios.forEach(clearTimeout); };
  }

  // Compras parecidas de outros órgãos: a página já está na tela, e a busca de fora entra no lugar da mensagem de espera quando responde. Enquanto ela corre, o
  // lugar dos cartões fica guardado, e por isso nada do que está na página anda quando eles entram.
  // Devolve a promessa de que a resposta já entrou, ou não veio.
  function procurarDeFora(form) {
    var lugar = $('.lugar-dos-cartoes', form), espera = $('.espera', lugar), botao = $('button[type="submit"]', form), aviso = $('.br-message', form);
    if (aviso) aviso.remove();
    var parar = contarFrases($('span', espera), espera);
    function esperando(sim) {
      lugar.hidden = !sim;
      if (botao) botao.hidden = sim;
      form.setAttribute('aria-busy', sim ? 'true' : 'false');
    }
    esperando(true);
    var dados = new URLSearchParams(new FormData(form));
    dados.append('pedaco', '1');
    return fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error('resposta ' + r.status);
      return r.text();
    }).then(function (html) {
      var novo = new DOMParser().parseFromString(html, 'text/html').getElementById('de-fora');
      if (!novo) throw new Error('sem o pedaco');
      parar();
      if (!form.isConnected) return;      // uma busca nova já trocou a lista
      semEmpurrar(form, function () {
        form.replaceWith(novo);
        // o lugar continua embaixo dos cartões, sem aparecer: a altura é a mesma da espera, também quando a janela muda de largura
        if ($('.compra', novo)) { lugar.setAttribute('aria-hidden', 'true'); novo.appendChild(lugar); }
      });
      ligarDeFora(novo);
      conferirDocumentos(novo);
    }).catch(function () {
      parar();
      semEmpurrar(form, function () { esperando(false); });
    });
  }
  // Muda `pedaco` sem tirar do lugar o que está abaixo dele e debaixo do mouse ou do foco: se a altura mudou, a página rola a diferença. Só é preciso quando a busca
  // não trouxe os 3 cartões, porque o lugar deles já estava guardado.
  function semEmpurrar(pedaco, mudar) {
    var foco = document.activeElement, usado = todos('.compra, button, a, textarea, select', $('#conteudo') || document).filter(function (e) {
      return pedaco.compareDocumentPosition(e) === 4 && (e.matches(':hover') || e === foco || (e.matches('.compra') && e.contains(foco)));
    })[0], antes = usado && usado.getBoundingClientRect().top;
    mudar();
    if (usado) window.scrollBy({ top: usado.getBoundingClientRect().top - antes, behavior: 'instant' });
  }
  // `depois` roda quando a página já não tem pedido de outros órgãos no caminho.
  function ligarDeFora(form, depois) {
    depois = depois || function () {};
    if (!form || !form.matches('form[data-de-fora]')) { depois(); return; }
    form.addEventListener('submit', function (e) { e.preventDefault(); procurarDeFora(form); });
    if (form.getAttribute('data-de-fora') === 'ja') { procurarDeFora(form).then(depois); return; }
    // o botão espera a pessoa. Se a página não veio de uma busca, os nomes da coisa são pedidos já, e a busca de fora não os espera depois do clique
    var nomes = form.elements.nomes;
    if (!nomes || nomes.value) { depois(); return; }
    var dados = new URLSearchParams(new FormData(form));
    dados.set('acao', 'nomes');
    fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (d) { nomes.value = d.nomes; }).catch(function () {}).then(depois);
  }

  // A etiqueta de cada compra de Contagem que a busca ainda não disse: a mesma coisa que o pedido, parecida ou sem relação. A pergunta sai por último, para não tomar o lugar da
  // busca de outros órgãos, e a resposta só mostra a etiqueta no lugar já guardado dela: nada anda, e nada muda de seleção. Se não vier, o cartão fica como está.
  var aoEtiquetar = null;      // refaz a frase de baixo das compras de fora, que depende das de Contagem
  function pedirRelacoes() {
    var lista = $('#lista'), form = $('#lista form[data-relacoes]');
    if (!form) return;
    var dados = new URLSearchParams(new FormData(form));
    form.remove();             // uma pergunta por lista
    lista.etiquetando = true;
    fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error('resposta ' + r.status);
      return r.json();
    }).then(function (ditas) {
      todos('li.compra', lista).forEach(function (c) {
        var lugar = $('[data-lugar-da-relacao]', c), qual = lugar && ditas[$('input', c).value];
        if (!qual) return;
        c.setAttribute('data-relacao', qual);
        todos('[data-qual]', lugar).forEach(function (e) { e.hidden = e.getAttribute('data-qual') !== qual; });
      });
    }).catch(function () {}).then(function () { lista.etiquetando = false; if (aoEtiquetar) aoEtiquetar(); });
  }
  // Nenhuma compra de fora serve de modelo. Qual frase diz isso depende das de Contagem que têm o documento: se uma é a mesma coisa que o pedido ou parecida, a frase aponta para
  // ela. Enquanto a etiqueta delas não chega, nenhuma frase aparece, e a que ficou sem etiqueta ainda pode servir.
  function comoDizerQueNadaServe() {
    var lista = $('#lista'), de = todos('#lista li.compra[data-com-documento]').map(function (c) { return c.getAttribute('data-relacao'); });
    if (de.every(function (r) { return r === 'nenhuma'; })) return 'nada';
    var sem = !de.some(function (r) { return r === 'igual' || r === 'parecida'; }), falta = lista.etiquetando || $('#lista form[data-relacoes]');
    return sem && falta ? '' : 'so-contagem';
  }
  function dizer(sinal, qual) { todos('[data-quando]', sinal).forEach(function (e) { e.hidden = e.getAttribute('data-quando').split(' ').indexOf(qual) < 0; }); }

  // Compras de outros órgãos: os cartões já estão na tela, na ordem final. O sistema abre o documento de cada uma, e a página pergunta o que já se sabe e troca só a
  // etiqueta de cada cartão. Se nenhuma da mesma coisa que está à vista tem o documento e outra compra tem, a frase abaixo delas diz, e só o clique no botão a põe na
  // lista. Nenhuma vem selecionada: assim que a função diz que a escolha está decidida, porque nenhuma que vem antes pode ter o documento, e a pessoa ainda não escolheu, a página
  // seleciona essa. As outras seguem sendo conferidas, e a selecionada não troca mais sem o clique.
  function conferirDocumentos(raiz) {
    var form = $('form[data-conferir]', raiz), sinal = $('[data-sinal]', raiz);
    if (!form) {               // a busca de fora não trouxe compra nenhuma: só há a frase a dizer
      aoEtiquetar = sinal && function () { dizer(sinal, comoDizerQueNadaServe()); };
      if (sinal) aoEtiquetar();
      return;
    }
    var lista = $('.compras-parecidas', raiz), etiquetas = todos('[data-documento]', raiz), cartoes = lista ? todos('.compra', lista) : [];
    var reserva = cartoes.filter(escondida), clicou = $('input[name="clicou"]', raiz), sozinha = $('input[name="sozinha"]', raiz), inicio = Date.now(), preparo = inicio;
    var escolha = {};          // o que a função diz da seleção: decidida, e a chave da compra, ou nula quando nenhuma das que estão à vista serve
    function tem(cartao) { return $('[data-documento]', cartao).getAttribute('data-tem'); }
    function relacao(cartao) { return cartao.getAttribute('data-relacao'); }
    function igual(cartao) { return relacao(cartao) === 'igual'; }
    function serve(cartao) { return tem(cartao) === 'sim' && (igual(cartao) || relacao(cartao) === 'parecida'); }
    function aVista(cartao) { return !cartao.hidden; }
    function escondida(cartao) { return cartao.hidden; }
    function semSaber(cartao) { return !tem(cartao); }
    // a que já se sabe que não serve de modelo: não tem o documento, ou o modelo disse que não tem relação com o pedido
    function naoServe(cartao) { return tem(cartao) === 'nao' || relacao(cartao) === 'nenhuma'; }
    function opcao(cartao) { return $('input', cartao); }
    // uma da mesma coisa que o pedido, à vista, já tem o documento? Só ela dispensa as de reserva: a parecida que tem pode ser de outra coisa
    function basta() { return cartoes.filter(aVista).some(function (c) { return igual(c) && serve(c); }); }
    // os cartões que dão o lugar às achadas: os que não têm o documento nem estão selecionados
    function lugares() { return cartoes.filter(aVista).filter(function (c) { return !opcao(c).checked && !serve(c); }); }
    // as de reserva que têm o documento. As parecidas esperam até se saber que nenhuma da mesma coisa tem
    function paraOferecer(acabou) {
      if (basta() || (!acabou && cartoes.filter(aVista).some(semSaber))) return [];
      var outras = reserva.filter(escondida), servem = outras.filter(serve), iguais = servem.filter(igual);
      var faltaIgual = !acabou && outras.some(function (c) { return semSaber(c) && igual(c); });
      return (iguais.length ? iguais : faltaIgual ? [] : servem).slice(0, lugares().length);
    }
    // falta saber das que estão à vista e, enquanto nenhuma da mesma coisa tem o documento, das de reserva
    function falta() {
      if (!lista) return etiquetas.some(function (p) { return !p.getAttribute('data-tem'); });
      return cartoes.filter(aVista).some(semSaber) || (!basta() && reserva.some(semSaber) && reserva.filter(serve).length < 3);
    }
    function pintar(acabou) {
      etiquetas.forEach(function (p) {
        var agora = p.getAttribute('data-tem') || (acabou ? 'falhou' : 'vendo');
        todos('[data-quando]', p).forEach(function (e) { e.hidden = e.getAttribute('data-quando') !== agora; });
      });
      if (!sinal) return;
      var novas = paraOferecer(acabou), vistas = cartoes.filter(aVista), nenhuma = vistas.every(naoServe);
      var conferindo = acabou || vistas.some(semSaber) ? '' : 'conferindo-mais';
      // outra compra ainda pode servir: a que já se sabe que serve, ou, enquanto a conferência corre, a que não se abriu
      var resta = reserva.filter(escondida).some(function (c) { return serve(c) || (!acabou && semSaber(c) && !naoServe(c)); });
      dizer(sinal, novas.length ? 'achou' : !nenhuma ? conferindo : !resta ? comoDizerQueNadaServe() : acabou ? '' : 'conferindo');
      if (novas.length) $('[data-quantas]', sinal).textContent = sinal.getAttribute('data-' + (nenhuma ? relacao(novas[0]) : 'outra') + (novas.length > 1 ? '-n' : '')).replace('{n}', novas.length);
    }
    // a pessoa já escolheu: clicou numa de fora, ou marcou uma de Contagem que não veio marcada
    function elaEscolheu() {
      return clicou.value || todos('#lista input[name="escolha"]:checked').some(function (i) { return !cartoes.some(function (c) { return c.contains(i); }) && !i.defaultChecked; });
    }
    // Fica selecionada a que a função disse ou, no fim da conferência e no clique em Pôr na lista, a primeira que tem o documento, com a da mesma coisa antes da parecida. Só esta
    // função seleciona sem o clique da pessoa, o servidor fica sabendo qual foi, e a que ela selecionou só troca com `doClique`
    function selecionar(doClique) {
      var marcada = $('input:checked', lista);
      if (!sinal.hasAttribute('data-seleciona') || elaEscolheu() || (sozinha.value && !doClique) || (marcada && marcada.value !== sozinha.value)) return;
      if ($('#lista .lista-antiga:not([hidden])')) return;      // a lista na tela ficou de outro pedido, e fica sem nenhuma selecionada
      var servem = cartoes.filter(aVista).filter(serve), dita = servem.filter(function (c) { return !doClique && opcao(c).value === escolha.chave; })[0];
      var qual = dita || servem.filter(igual)[0] || servem[0];
      if (!qual) return;
      opcao(qual).checked = true;
      sozinha.value = opcao(qual).value;
      semRecusa();
    }
    function semRecusa() { cartoes.forEach(function (c) { opcao(c).setCustomValidity(''); }); }
    function acabou() { return Date.now() - inicio > 150000 || !falta(); }
    function perguntar() {
      if (!form.isConnected) return;
      var dados = new URLSearchParams(new FormData(form)), controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 8000);
      // o servidor manda preparar de novo quando a vez é ímpar: uma vez a cada 6 segundos, também quando a página pergunta mais depressa
      var preparar = Date.now() - preparo > 5500;
      if (preparar) preparo = Date.now();
      dados.append('vez', preparar ? '1' : '0');
      fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin', signal: controle.signal }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error('resposta ' + r.status);
        return r.json();
      }).then(function (sabidas) {
        escolha = sabidas.escolha || escolha;
        etiquetas.forEach(function (p) {
          var chave = p.getAttribute('data-documento');
          // null: o portal não deixou abrir esta compra, e não se vai saber agora
          if (Object.prototype.hasOwnProperty.call(sabidas, chave)) p.setAttribute('data-tem', sabidas[chave] === null ? 'falhou' : sabidas[chave] ? 'sim' : 'nao');
        });
      }).catch(function () {}).then(function () { clearTimeout(corte); seguir(); });
    }
    function mostrar(doClique) {
      var fim = acabou();
      pintar(fim);
      if (lista && (fim || (escolha.decidida && escolha.chave))) selecionar(doClique);
      return fim;
    }
    // a seleção espera pela resposta: a página ainda não selecionou, a pessoa não escolheu, e uma das que estão à vista pode servir
    function comPressa() {
      return lista && sinal.hasAttribute('data-seleciona') && !escolha.decidida && !sozinha.value && !elaEscolheu() && cartoes.filter(aVista).some(function (c) { return relacao(c) && !naoServe(c); });
    }
    function seguir() { if (!mostrar()) setTimeout(perguntar, comPressa() ? 1500 : 3000); }
    if (sinal) aoEtiquetar = function () { if (raiz.isConnected) pintar(acabou()); };
    if (lista) {
      // o clique na compra que já está selecionada não muda nada na opção, mas é escolha da pessoa como qualquer outro. Abrir uma compra para ler não é
      ['click', 'change'].forEach(function (qual) { lista.addEventListener(qual, function (e) { if (e.target.closest('label, input')) { clicou.value = '1'; semRecusa(); } }); });
      // a barra de espaço na que já está selecionada também é escolha, e o navegador não avisa de outro jeito
      lista.addEventListener('keydown', function (e) { if (e.key === ' ' && e.target.matches('input')) clicou.value = '1'; });
      // quem aperta o botão sem compra selecionada lê a frase da página, e não a do navegador
      lista.addEventListener('invalid', function (e) { e.target.setCustomValidity(sinal.getAttribute('data-sem-escolha')); }, true);
      $('[data-mostrar]', sinal).addEventListener('click', function () {
        // cada uma entra no lugar de um dos cartões de lugares(). Os outros ficam onde estão
        var novas = paraOferecer(acabou()), saem = lugares().slice(-novas.length);
        novas.forEach(function (nova, n) { lista.insertBefore(nova, saem[n]); nova.hidden = false; saem[n].hidden = true; });
        cartoes = todos('.compra', lista);
        $('input[name="vistas"]', raiz).value = cartoes.filter(aVista).map(function (c) { return opcao(c).value; }).join(' ');
        mostrar(true);
        if (novas.length) opcao(novas[0]).focus();
      });
    }
    seguir();
  }
  todos('form[data-conferir]').forEach(function (form) { conferirDocumentos(form.parentNode); });
  ligarDeFora($('#de-fora'), pedirRelacoes);

  // Compras parecidas de Contagem: a página abre com a frase de espera, e a lista entra no lugar quando a busca responde. As frases e os
  // segundos de cada uma vêm da página (FRASES_DA_ESPERA). Nada aqui diz que a busca falhou.
  var espera = $('#carregando'), pararFrases = null;
  function esperando(sim, ja) {
    var lista = $('#lista'), frase = $('.espera span', espera);
    if (pararFrases) pararFrases();
    pararFrases = null;
    espera.hidden = !sim;
    frase.textContent = '';
    if (sim) pararFrases = contarFrases(frase, $('[data-frases]', espera), ja);
    if (lista) { lista.hidden = sim; lista.setAttribute('aria-busy', sim ? 'true' : 'false'); }
  }
  // Pede a busca por até 20 s. Aos 12 s sai um segundo pedido, só pelas palavras, sem largar o completo: a resposta dele fica guardada e entra aos
  // 20 s se a completa não vier. O pedido que cai é refeito a cada 2 s, e a cada meio segundo depois dos 17 s, até os 20 s. `pronto` recebe a
  // página que voltou, e `nada` roda quando nenhuma voltou. A busca nova encerra a anterior, para a resposta velha não entrar por cima. A busca que
  // começou no clique e não acabou conta o tempo desde o clique (data-ja-esperou).
  var encerrarBusca = null;
  function pedirBusca(form, marca, pronto, nada) {
    var ja = Number(form.getAttribute('data-ja-esperou')) || 0;
    var inicio = Date.now() - ja * 1000, controle = new AbortController(), guardada = null, acabou = false;
    form.removeAttribute('data-ja-esperou');
    if (encerrarBusca) encerrarBusca();
    function encerrar() {
      acabou = true;
      clearTimeout(segundo);
      clearTimeout(corte);
      controle.abort();
      encerrarBusca = null;
    }
    function mostrar(pagina) {
      encerrar();
      if (pagina) pronto(pagina); else if (nada) nada();
      esperando(false);
      if (pagina) ligarDeFora($('#de-fora'), pedirRelacoes);
    }
    function pedir(soPalavras) {
      if (acabou) return;
      var dados = new URLSearchParams(new FormData(form));
      dados.append(marca, '1');
      if (soPalavras) dados.append('so_palavras', '1');
      fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin', signal: controle.signal }).then(function (r) {
        if (!r.ok && r.status !== 400) throw new Error('resposta ' + r.status);
        return r.text();
      }).then(function (html) {
        if (acabou) return;
        var pagina = new DOMParser().parseFromString(html, 'text/html');
        if (!pagina.getElementById('lista') || $('form[data-lista]', pagina)) throw new Error('sem a lista');
        if (soPalavras) guardada = pagina; else mostrar(pagina);
      }).catch(function () { if (!acabou) setTimeout(function () { pedir(soPalavras); }, Date.now() - inicio < 17000 ? 2000 : 500); });
    }
    var segundo = setTimeout(function () { pedir(true); }, 12000 - ja * 1000), corte = setTimeout(function () { mostrar(guardada); }, 20000 - ja * 1000);
    encerrarBusca = encerrar;
    esperando(true, ja);
    pedir(false);
  }
  // O aviso de que a selecionada não tem o documento só vale enquanto ela é a marcada.
  function avisoDaSelecionada() {
    var aviso = $('#lista [data-da-selecionada]'), marcada = $('#lista input[name="escolha"]:checked');
    if (aviso) aviso.hidden = !marcada || marcada.value !== aviso.getAttribute('data-da-selecionada');
  }
  if (espera) {
    document.addEventListener('change', function (e) { if (e.target.name === 'escolha') avisoDaSelecionada(); });
    var porVir = $('form[data-lista]'), outroTexto = $('form.procurar');
    var trocar = function (pagina, seletor) {
      var novo = $(seletor, pagina), velho = $(seletor);
      if (novo && velho) velho.replaceWith(novo);
    };
    if (porVir) {
      var primeira = function () { pedirBusca(porVir, 'pedaco', function (pagina) { trocar(pagina, '#lista'); }); };
      porVir.addEventListener('submit', function (e) { e.preventDefault(); primeira(); });
      primeira();
    }
    // Procurar de novo troca a lista e o rodapé, que leva o texto novo. Se a busca não volta, a lista que estava na tela continua nela, com a
    // frase que diz a que pedido ela responde e sem compra selecionada, porque o texto do pedido já é outro.
    if (outroTexto) outroTexto.addEventListener('submit', function (e) {
      e.preventDefault();
      pedirBusca(outroTexto, 'refaz', function (pagina) { trocar(pagina, '#lista'); trocar(pagina, '.rodape-da-escolha'); }, function () {
        var frase = $('#lista .lista-antiga');
        if (!frase) return;
        frase.hidden = false;
        todos('#lista input[name="escolha"]').forEach(function (i) { i.checked = false; });
        avisoDaSelecionada();
      });
    });
  }

  // O clique em Compras parecidas, na página dos processos: a frase da espera entra no lugar da tabela na mesma hora, e o endereço pedido já traz a
  // lista (lista=1), num pedido só. Abrir em outra aba segue pelo endereço comum. A tabela volta quando a pessoa volta para cá, ou se a página não vier.
  var molde = $('#molde-compras-parecidas'), principal = $('#conteudo');
  if (molde && principal) document.addEventListener('click', function (e) {
    var link = e.target.closest('a[href*="/compras-parecidas?"]');
    if (!link || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    var guardado = document.createDocumentFragment(), rolagem = window.scrollY;
    while (principal.firstChild) guardado.appendChild(principal.firstChild);
    principal.appendChild(molde.content.cloneNode(true));
    var bloco = $('.carregando', principal), parar = contarFrases($('.espera span', bloco), $('[data-frases]', bloco));
    bloco.hidden = false;
    window.scrollTo(0, 0);
    principal.focus({ preventScroll: true });
    function voltar() {
      parar();
      clearTimeout(desiste);
      window.removeEventListener('pageshow', voltar);
      principal.textContent = '';
      principal.appendChild(guardado);
      window.scrollTo(0, rolagem);
    }
    var desiste = setTimeout(voltar, 30000);
    window.addEventListener('pageshow', voltar);
    // o navegador desenha a espera antes de o pedido sair
    requestAnimationFrame(function () { setTimeout(function () { location.assign(link.href + '&lista=1'); }, 0); });
  });
  // O endereço da página fica sem o lista=1: recarregar, guardar ou mandar o endereço abre a página na hora, com a espera.
  if (location.search.indexOf('&lista=1') > 0) history.replaceState(null, '', location.href.replace('&lista=1', ''));

  // O caminho do site até o sistema fecha depois de uns 20 segundos sem pedido, e abrir outra vez custa 0,4 s ao pedido seguinte. Quem volta a mexer na
  // página já o abre, com um pedido leve, antes de clicar.
  var logo = $('a.logo'), ultimoPedido = Date.now();
  if (logo) ['pointermove', 'pointerdown', 'keydown'].forEach(function (gesto) {
    document.addEventListener(gesto, function () {
      if (Date.now() - ultimoPedido < 20000) return;
      ultimoPedido = Date.now();
      fetch(logo.href + 'no-ar', { credentials: 'same-origin', cache: 'no-store' }).catch(function () {});
    }, { passive: true });
  });

  // Fornecedores: ao abrir uma empresa, os contratos dela em outros órgãos são buscados uma vez e entram abaixo dos da prefeitura. O pedido que
  // cai é refeito a cada 2 s, por até 20 s. Se nada volta, fica o botão, que leva à página da empresa.
  function buscarOutros(lugar) {
    var espera = $('.espera', lugar), botao = $('a', lugar), inicio = Date.now();
    var controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 20000);
    function esperar(sim) { espera.hidden = !sim; botao.hidden = sim; lugar.setAttribute('aria-busy', sim ? 'true' : 'false'); }
    esperar(true);
    (function pedir() {
      fetch(lugar.getAttribute('data-outros') + '&pedaco=1', { credentials: 'same-origin', signal: controle.signal }).then(function (r) {
        if (!r.ok) throw new Error('resposta ' + r.status);
        return r.text();
      }).then(function (html) {
        var novo = $('.outros-orgaos', new DOMParser().parseFromString(html, 'text/html'));
        if (!novo) throw new Error('sem o pedaco');
        clearTimeout(corte);
        lugar.replaceWith(novo);
      }).catch(function () {
        if (!controle.signal.aborted && Date.now() - inicio < 18000) { setTimeout(pedir, 2000); return; }
        clearTimeout(corte);
        esperar(false);
      });
    })();
  }
  todos('[data-outros]').forEach(function (lugar) {
    var empresa = lugar.closest('details'), pedido = false;
    empresa.addEventListener('toggle', function () { if (empresa.open && !pedido) { pedido = true; buscarOutros(lugar); } });
  });

  // O sistema caiu: a página pergunta sozinha e abre o destino quando ele volta. Depois de 1 minuto, a frase diz que está fora do ar.
  todos('[data-volta]').forEach(function (bloco) {
    var inicio = Date.now(), frase = $('.espera span', bloco);
    setTimeout(function () { frase.textContent = bloco.getAttribute('data-fora'); }, 60000);
    function outraVez() { setTimeout(perguntar, Date.now() - inicio < 60000 ? 3000 : 10000); }
    function perguntar() {
      var controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 30000);
      fetch(bloco.getAttribute('data-verifica'), { credentials: 'same-origin', cache: 'no-store', signal: controle.signal }).then(function (r) {
        clearTimeout(corte);
        if (r.status >= 500) outraVez(); else location.replace(bloco.getAttribute('data-volta'));
      }).catch(function () { clearTimeout(corte); outraVez(); });
    }
    outraVez();
  });

  // Menu lateral como gaveta no celular.
  var botao = $('.menu-botao'), veu = $('.veu');
  function gaveta(abre) {
    document.body.classList.toggle('menu-aberto', abre);
    if (botao) botao.setAttribute('aria-expanded', abre ? 'true' : 'false');
    if (veu) veu.hidden = !abre;
    if (abre) { var p = $('.lateral a'); if (p) p.focus(); } else if (botao) botao.focus();
  }
  if (botao) botao.addEventListener('click', function () { gaveta(!document.body.classList.contains('menu-aberto')); });
  if (veu) veu.addEventListener('click', function () { gaveta(false); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && document.body.classList.contains('menu-aberto')) gaveta(false); });
})();
