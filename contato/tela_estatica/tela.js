/* Movimento e pequenos apoios da tela do piloto. Sem biblioteca. Tudo que a página faz sem este arquivo continua funcionando. */
(function () {
  'use strict';
  var reduz = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  // O que esta aba guarda é de quem escreveu. Quando outra pessoa entra, tudo sai antes de qualquer parte da página ler. Este arquivo roda antes do compra.js e do pacote de interface.
  try {
    var daVez = document.body.getAttribute('data-ui-usuario'), deAntes = sessionStorage.getItem('pessoa-da-aba');
    if (daVez && deAntes && deAntes !== daVez) Object.keys(sessionStorage).forEach(function (k) { if (/^(ui|completar|lista):/.test(k)) sessionStorage.removeItem(k); });
    if (daVez) sessionStorage.setItem('pessoa-da-aba', daVez);
  } catch (erro) { /* o navegador não deixa guardar nada */ }
  // O clique que tira a pessoa de um campo ainda não acabou quando a página fica sabendo da saída. O que muda a altura da página espera o botão do mouse soltar, senão o botão
  // que ela está apertando foge do clique. No motor do Safari, o clique que começa num lugar e acaba em outro não chega.
  var apertado = false, depois = [], relogio = 0;
  var depoisDoClique = function (faz) { if (apertado) depois.push(faz); else faz(); };
  window.addEventListener('pointerdown', function (e) { apertado = e.button === 0; if (apertado) clearTimeout(relogio); }, true);      // o botão direito abre o menu do computador, e o soltar dele pode não chegar aqui
  ['pointerup', 'pointercancel', 'keydown', 'blur'].forEach(function (gesto) { window.addEventListener(gesto, function (e) {
    if (gesto === 'blur' && e.target !== window) return;
    clearTimeout(relogio);      // o relógio de um clique não solta nada no meio do clique seguinte
    relogio = setTimeout(function () { apertado = false; depois.splice(0).forEach(function (faz) { faz(); }); }, 30);
  }, true); });

  // A página que se troca sozinha (o fim da escrita e o sistema que voltou) não passa na frente da pessoa: a troca cancelava o link ou o envio em que ela tinha acabado de
  // clicar. Enquanto ela aperta alguma coisa, espera a página do clique dela, responde a uma pergunta, usa o menu do celular ou escreve num campo, a troca fica para depois.
  var troca = null, pedida = false;
  function ocupada() {
    var campo = document.activeElement;
    return apertado || !!$('.ui-barra-do-topo, [data-ui-esperando], dialog[open], .menu-aberto, .da-compra .carregando')
      || (!!campo && campo.matches('textarea, input[type=search], input[type=text]') && !!campo.value);
  }
  function trocar() {
    pedida = !ocupada();
    if (pedida) troca(); else setTimeout(trocar, 250);
  }
  window.trocaSozinha = function (faz) { troca = faz; trocar(); };
  // a página nova já foi pedida e ainda não chegou: o que a pessoa aperta agora ainda é desta. A troca para, e volta a esperar a vez dela
  ['pointerdown', 'keydown'].forEach(function (gesto) { window.addEventListener(gesto, function () {
    if (!pedida) return;
    pedida = false;
    window.stop();
    setTimeout(trocar, 250);
  }, true); });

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

  // O pacote de interface (interface.js) cuida do que toda tela tem: a espera do botão, o clique repetido, a frase embaixo do campo errado e os avisos. Sem ele, estas chamadas não fazem nada.
  var nada = function () {};
  var UI = window.UI || { prende: nada, solta: nada, aviso: nada, erroNo: nada, tiraErro: nada, fala: nada };

  // A regra de cada campo com data-erro (a frase da recusa): o e-mail (data-email, a regra do servidor), a senha repetida (data-igual-a), a secretaria do perfil Secretaria
  // (data-exigida-por) e o dia (data-dia). O e-mail que já está na lista de usuários da página também para (data-email-repetido). Aqui a frase só entra na validade do campo, a cada
  // mudança. Quem a mostra, embaixo do campo, é o pacote de interface. O campo obrigatório só com espaço ou marca invisível conta como vazio.
  function diaQueExiste(texto) {
    var p = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(texto), d = p && new Date(p[3], p[2] - 1, p[1]);
    return !!d && d.getDate() === Number(p[1]) && d.getMonth() === p[2] - 1;
  }
  // lidos antes de o pacote de interface dividir a lista em páginas: o e-mail que está na página 3 também conta
  var emails = todos('[data-email-cadastrado]').map(function (u) { return u.textContent; });
  function ligaAsRegras(form) {
    var campos = todos('[data-erro], [minlength]', form);
    if (!campos.length) return;
    var erro = function (c) {
      var valor = limpo(c.value), certo = true;
      if (c.hasAttribute('data-exigida-por')) certo = valor !== '' || c.getAttribute('data-exigida-por').split(' ').indexOf(form.elements.papel.value) < 0;
      else if (!c.value) return '';
      if (c.minLength > 0 && c.value.length < c.minLength) return c.getAttribute('data-errado');      // a senha que o navegador preencheu sozinho também conta
      if (c.hasAttribute('data-igual-a')) certo = c.value === form.elements[c.getAttribute('data-igual-a')].value;
      if (c.hasAttribute('data-dia')) certo = diaQueExiste(valor);
      if (c.hasAttribute('data-email')) {
        certo = new RegExp(c.getAttribute('data-email')).test(valor.toLowerCase());
        if (emails.indexOf(valor.toLowerCase()) >= 0) return c.getAttribute('data-email-repetido');
      }
      return certo ? '' : c.getAttribute('data-erro');
    };
    var conferir = function () { campos.forEach(function (c) {
      c.setCustomValidity(erro(c));
      if (c.validity.valid && (c.hasAttribute('data-igual-a') || c.hasAttribute('data-exigida-por'))) UI.tiraErro(c);      // quem consertou foi o outro campo
    }); };
    ['input', 'change'].forEach(function (gesto) { form.addEventListener(gesto, conferir); });
    form.addEventListener('click', function () {      // o Enter também passa por aqui, porque o navegador o transforma em clique no botão
      todos('input[required]:not([type=password])', form).forEach(function (c) { if (c.value && !limpo(c.value)) c.value = ''; });
      conferir();
    }, true);
    conferir();
  }
  todos('form').forEach(ligaAsRegras);
  // quem sai da senha pelo Tab passa pelo botão Mostrar, e a frase do erro sai quando a pessoa deixa o botão
  document.addEventListener('focusout', function (e) {
    var senha = e.target.uiDaSenha;
    if (senha && e.relatedTarget !== senha) depoisDoClique(function () { if (senha.value && !senha.validity.valid) UI.erroNo(senha, senha.validationMessage); });
  });
  // as barras do dia entram sozinhas, e quem as escreve não fica com duas
  function ligaODia(c) { c.addEventListener('input', function (e) {
    if ((e.inputType || '').indexOf('delete') === 0) return;
    c.value = c.value.replace(/\/{2,}/g, '/');
    if (/^(\d{2}|\d{1,2}\/\d{2})$/.test(c.value)) c.value += '/';
  }, true); }
  todos('input[data-dia]').forEach(ligaODia);
  // o pedaço da página que chega depois, como os preços de dentro de um item, ganha as mesmas regras
  document.addEventListener('ui:chegou', function (e) { todos('form', e.target).forEach(ligaAsRegras); todos('input[data-dia]', e.target).forEach(ligaODia); });

  // A lista que abre, no lugar de <select data-em-lista>: o item do catálogo, que não cabe numa linha, e a secretaria, que a pessoa acha digitando (data-digita, a frase do campo
  // vazio). O <select> continua no formulário, escondido, e é o valor dele que vai no envio. Sem este arquivo, é ele que aparece.
  var LIGACOES = ['a', 'e', 'o', 'da', 'das', 'de', 'do', 'dos'];
  function palavras(texto) { return limpo(texto).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').split(/[^a-z0-9]+/).filter(Boolean); }
  // "saude" acha Saúde, "educ" acha Educação, e "licitação" acha Licitações, que só muda no fim
  function casa(pedaco, palavra) {
    var n = 0;
    while (n < pedaco.length && pedaco[n] === palavra[n]) n += 1;
    return palavra.indexOf(pedaco) >= 0 || n >= Math.max(5, pedaco.length - 3);
  }
  function emLista(select) {
    var digita = select.getAttribute('data-digita'), rotulo = $('label[for="' + select.id + '"]'), caixa = document.createElement('div'), lista = document.createElement('ul');
    var campo = document.createElement(digita ? 'input' : 'button'), recado = document.createElement('p'), exige = select.required, ativa = null, andou = false, nossa = false;
    var opcoes = todos('option', select).filter(function (o) { return o.value; });
    function por(quem, atributos) { Object.keys(atributos).forEach(function (a) { quem.setAttribute(a, atributos[a]); }); }
    var itens = opcoes.map(function (o, k) {
      var item = lista.appendChild(document.createElement('li'));
      por(item, { id: select.id + '-opcao-' + k, role: 'option' });
      item.textContent = o.text;
      return item;
    }), vistas = itens;
    caixa.className = 'lista-que-abre';
    por(rotulo, { id: select.id + '-rotulo', 'for': select.id + '-campo' });
    por(lista, { id: select.id + '-opcoes', role: 'listbox', 'aria-labelledby': rotulo.id });
    por(campo, { id: select.id + '-campo', type: digita ? 'text' : 'button', role: 'combobox', 'aria-haspopup': 'listbox', 'aria-expanded': 'false', 'aria-controls': lista.id });
    if (digita) por(campo, { 'aria-autocomplete': 'list', autocomplete: 'off', spellcheck: 'false', placeholder: digita });
    else campo.setAttribute('aria-labelledby', rotulo.id + ' ' + campo.id);
    por(recado, { 'class': 'ajuda', role: 'status' });
    lista.hidden = true;
    [campo, lista, recado].forEach(function (e) { caixa.appendChild(e); });
    select.required = false;      // o campo escondido não pode segurar o envio: quem segura, com a frase, é o que aparece
    select.hidden = true;
    select.setAttribute('data-ui-nativo', '');      // o pacote de interface não põe a lista dele por cima desta
    select.insertAdjacentElement('afterend', caixa);

    function escolhida() { return itens[opcoes.indexOf(select.options[select.selectedIndex])]; }
    // o que já está à vista fora da lista (data-ja-a-vista) não se repete nela, e sem nada de dentro dela escolhido o campo mostra a frase de data-vazio
    function naLista(item) { return !opcoes[itens.indexOf(item)].hasAttribute('data-ja-a-vista'); }
    // o que o campo mostra: o nome inteiro da escolhida, ou o que a pessoa está digitando
    function mostrar(digitando) {
      var e = escolhida(), texto = e && naLista(e) ? e.textContent : select.getAttribute('data-vazio') || '';
      caixa.hidden = !itens.some(naLista);
      if (!digita) campo.textContent = texto; else if (!digitando) campo.value = texto;
      itens.forEach(function (i) { i.setAttribute('aria-selected', i === e ? 'true' : 'false'); });
      cobrar();
    }
    // por que o campo ainda não serve. O pacote de interface mostra a frase embaixo dele, quando a pessoa sai ou envia
    function cobrar() {
      if (!digita || !exige) return;
      campo.setCustomValidity(select.value ? '' : select.getAttribute(!campo.value ? 'data-falta' : achadas().length ? 'data-varias' : 'data-nenhuma'));
      if (select.value) UI.tiraErro(campo);
    }
    function marcar(item, rolar) {
      if (ativa) ativa.classList.remove('ativa');
      ativa = item;
      campo.setAttribute('aria-activedescendant', item ? item.id : '');
      if (!item) return;
      item.classList.add('ativa');
      if (rolar) item.scrollIntoView({ block: 'nearest' });
    }
    function abrir(quais) {
      vistas = quais.filter(naLista);
      itens.forEach(function (i) { i.hidden = vistas.indexOf(i) < 0; });
      lista.hidden = !vistas.length;
      campo.setAttribute('aria-expanded', lista.hidden ? 'false' : 'true');
      andou = false;
      lista.scrollIntoView({ block: 'nearest' });
      marcar(vistas.indexOf(escolhida()) < 0 ? vistas[0] : escolhida(), true);
    }
    function fechar() { lista.hidden = true; campo.setAttribute('aria-expanded', 'false'); marcar(null); }
    function gravar(item) {
      var valor = item ? opcoes[itens.indexOf(item)].value : '';
      if (select.value === valor) return false;
      select.value = valor;
      nossa = true;
      select.dispatchEvent(new Event('change', { bubbles: true }));
      nossa = false;
      return true;
    }
    select.uiMostra = mostrar;
    select.addEventListener('change', function () { if (!nossa) mostrar(); });      // o rascunho que voltou escolhe pelo select
    function escolher(item) {
      if (!gravar(item)) select.dispatchEvent(new Event('confirmou', { bubbles: true }));      // quem clica no item que já estava também escolheu
      mostrar();
      recado.textContent = '';
      fechar();
    }
    function achadas() {
      var pedacos = palavras(campo.value).filter(function (p) { return LIGACOES.indexOf(p) < 0; });
      return itens.filter(function (i) { return pedacos.every(function (p) { return palavras(i.textContent).some(function (w) { return casa(p, w); }); }); });
    }
    if (digita) campo.addEventListener('input', function () {
      var quais = achadas();
      gravar(campo.value && quais.length === 1 ? quais[0] : null);      // a única que serve já fica escolhida, sem clique
      mostrar(true);
      recado.textContent = quais.length ? '' : select.getAttribute('data-nenhuma');
      abrir(quais);
    });
    campo.addEventListener('blur', function () {
      fechar();
      if (!digita) return;
      depoisDoClique(function () { if (document.activeElement !== campo) recado.textContent = ''; });
      if (select.value || !campo.value) mostrar(); else cobrar();
    });
    campo.addEventListener('click', function () {
      if (!lista.hidden) { if (!digita) fechar(); return; }
      campo.focus();      // o Safari não põe o foco no botão clicado
      if (digita) campo.select();
      abrir(itens);
    });
    campo.addEventListener('keydown', function (e) {
      var aberta = !lista.hidden, passo = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (passo) {
        e.preventDefault();
        if (!aberta) { abrir(itens); return; }
        andou = true;
        marcar(vistas[Math.max(0, Math.min(vistas.length - 1, vistas.indexOf(ativa) + passo))], true);
      } else if (aberta && (e.key === 'Enter' || (e.key === ' ' && !digita))) {
        e.preventDefault();
        escolher(ativa);
      } else if (aberta && e.key === 'Escape') { e.preventDefault(); fechar(); } else if (aberta && e.key === 'Tab' && andou) escolher(ativa);
    });
    // no botão, a barra de espaço que escolhe não vale também como clique, que abriria a lista de novo
    if (!digita) campo.addEventListener('keyup', function (e) { if (e.key === ' ' && lista.hidden) e.preventDefault(); });
    lista.addEventListener('mousedown', function (e) { e.preventDefault(); });      // o foco fica no campo, e a lista não fecha antes do clique
    lista.addEventListener('mousemove', function (e) { var item = e.target.closest('li'); if (item && item !== ativa) marcar(item); });
    lista.addEventListener('click', function (e) { var item = e.target.closest('li'); if (item) escolher(item); });
    mostrar();
  }
  todos('.campo-select select[data-em-lista]').forEach(emLista);

  // Quem muda uma linha da lista (bloquear, trocar a senha) volta para ela como estava: a busca, os filtros, a ordem e a página ficam no endereço, e o do envio vem sem eles.
  todos('table[data-ui-tabela][id]').forEach(function (tabela) {
    var chave = 'lista:' + location.pathname + '#' + tabela.id, meus = function () {
      return Array.from(new URLSearchParams(location.search)).filter(function (p) { return p[0].indexOf(tabela.id + '-') === 0; });
    }, guardados = [];
    try { guardados = JSON.parse(sessionStorage.getItem(chave)) || []; sessionStorage.removeItem(chave); } catch (e) { /* o navegador não deixa guardar */ }
    if (guardados.length && !meus().length) {
      var aqui = new URL(location.href);
      guardados.forEach(function (p) { aqui.searchParams.set(p[0], p[1]); });
      history.replaceState(history.state, '', aqui.href);
    }
    document.addEventListener('submit', function (e) {
      if (e.target.closest('#' + tabela.id)) try { sessionStorage.setItem(chave, JSON.stringify(meus())); } catch (x) { /* o navegador não deixa guardar */ }
    }, true);
  });

  // O nome comprido que não cabe no campo de uma linha, como o de uma secretaria no celular, aparece inteiro embaixo dele. Quem ouve a tela já ouve o campo.
  // O lugar do maior nome da lista já fica guardado: se a página crescesse na saída do campo, o botão de baixo fugiria do mouse no meio do clique (27/12/2026).
  document.addEventListener('ui:pronto', function () {
    var regua = document.createElement('canvas').getContext('2d');
    todos('.br-input :is(.ui-escolha-campo, .lista-que-abre > input), .br-input > input:disabled').forEach(function (campo) {
      var inteiro = document.createElement('p'), caixa = campo.closest('.ui-escolha, .lista-que-abre'), largura = 0;
      function guardarOLugar() {
        var estilo = getComputedStyle(campo), cabe = campo.clientWidth - parseFloat(estilo.paddingLeft) - parseFloat(estilo.paddingRight), maior = '', dele = 0;
        regua.font = estilo.font;
        (caixa ? todos('select option', caixa.parentNode) : []).forEach(function (o) {
          var dela = o.value ? regua.measureText(o.text).width : 0;
          if (dela > cabe && dela > dele) { maior = o.text; dele = dela; }
        });
        inteiro.style.minHeight = '';
        inteiro.textContent = maior;
        if (maior) inteiro.style.minHeight = inteiro.offsetHeight + 'px';
      }
      function ver() {      // o espaço que não quebra segura o lugar, porque o parágrafo vazio some da página
        inteiro.textContent = campo.value && campo.scrollWidth > campo.clientWidth + 1 ? campo.value : inteiro.style.minHeight ? '\u00a0' : '';
      }
      function medir(deNovo) {      // o campo dentro de um painel fechado só tem largura quando ele abre
        if (!campo.clientWidth || (campo.clientWidth === largura && deNovo !== true)) return;
        largura = campo.clientWidth;
        guardarOLugar();
        ver();
      }
      inteiro.className = 'ajuda nome-inteiro';
      inteiro.setAttribute('aria-hidden', 'true');
      (caixa || campo).after(inteiro);
      if (campo.form) campo.form.addEventListener('change', function () { setTimeout(ver, 0); });
      if (window.ResizeObserver) new ResizeObserver(function () { requestAnimationFrame(medir); }).observe(campo); else window.addEventListener('resize', medir);
      if (document.fonts) document.fonts.ready.then(function () { medir(true); });
      medir();
    });
  });

  // Pedido: quem para de digitar por meio segundo, com 3 letras ou mais, aperta Enter ou sai do campo do texto dispara a consulta só daquela linha. Saem até `data-pedido` consultas ao mesmo tempo, e a linha lenta não segura a seguinte. A que falha é
  // refeita 2 vezes. Se não volta, a linha diz isso, e a pessoa procura outro termo ou segue com o texto dela. A troca do item só acontece quando ela pede, no botão Procurar, no Enter,
  // na lista ou no botão de continuar sem item, e o texto do pedido não muda.
  // O pedido nunca abre com a sugestão da busca (28/12/2026), e das opções à vista nenhuma vem escolhida (01/01/2027). Enquanto uma linha procura o item ou espera a escolha da pessoa, o
  // botão Abrir pedido diz qual é e não aceita o clique. Quando não falta nada, ele abre no primeiro. Cada item entra uma vez só no pedido.
  var pedido = $('form[data-pedido]');
  if (pedido) {
    var fila = [], correndo = 0, acertos = 0, abrir = $('button[value="abrir"]', pedido), noBotao = abrir.textContent, linhas = [], SEM_ITEM = 'nenhum', PAROU_DE_DIGITAR = 500, LETRAS_PARA_PROCURAR = 3;
    var secretaria = $('select[name="secretaria"]', pedido);      // só quem pede por mais de uma secretaria tem o campo
    var campo = function (linha, letra) { return $('[name="' + letra + '_' + linha.getAttribute('data-linha') + '"]', linha); };
    var texto = function (linha) { return limpo(campo(linha, 't').value); };
    var doItem = function (linha) { return $('[data-item]', linha); };
    var daTroca = function (linha) { return $('[data-procurado]', linha); };      // o campo de Procurar outro, que só existe depois da primeira resposta
    var doTexto = function (linha) { return campo(linha, 'b').value || texto(linha); };      // de onde sai a lista da linha: o nome que trocou o item, ou o texto
    // o item que a linha já tem, guardado ou na lista que está na tela. O da lista de um texto velho não segue para o texto novo
    var itemDela = function (linha) {
      var gerou = campo(linha, 'a');
      return linha.item || (gerou && gerou.value === doTexto(linha) ? campo(linha, 'i').value : '');
    };
    // o que a consulta da linha pede: o texto dela, o nome que já trocou o item e o que a pessoa acabou de mandar procurar
    var pergunta = function (linha) { return texto(linha) && new URLSearchParams({ t: texto(linha), b: campo(linha, 'b').value, p: linha.procura || '' }).toString(); };
    var frase = function (linha, atributo) {      // a frase leva o número da linha para quem ouve a tela
      return '<p class="ajuda"><span class="sr-only">Linha ' + linha.getAttribute('data-linha') + ': </span>' + pedido.getAttribute(atributo) + '</p>';
    };
    var recado = function (linha, dito) { $('[data-recado]', linha).textContent = dito; };
    var segurar = function (lugar, altura) {
      var celula = getComputedStyle(lugar).display === 'table-cell';
      lugar.style.height = celula ? altura : '';
      lugar.style.minHeight = celula ? '' : altura;
    };
    // o texto comprido quebra em linhas, e o campo cresce com ele
    var crescer = function (linha) {
      var c = campo(linha, 't');
      c.style.height = 'auto';
      c.style.height = c.scrollHeight + c.offsetHeight - c.clientHeight + 'px';
    };
    // Quem escolheu o item da linha vai em c_n: o selo do sistema, que o servidor escreve junto com a escolha dele, ou a marca dela, que leva o texto. Vazio, ninguém escolheu ainda.
    var escolhido = function (linha) {
      var c = campo(linha, 'c'), dela = 'pessoa:';
      if (!c || !c.value || !campo(linha, 'i').value) return false;
      return c.value.indexOf(dela) ? campo(linha, 'a').value === texto(linha) : c.value === dela + texto(linha);
    };
    var marcar = function (linha) {
      campo(linha, 'c').value = 'pessoa:' + texto(linha);
      linha.unico = false;
    };
    // O número da linha está no nome dos campos dela, nas ligações entre eles e no que diz quem ouve a tela. Quando uma linha de cima é eliminada, ele muda em tudo isso, e a resposta que
    // saiu com o número de antes também passa para o de agora.
    var numerar = function (linha, n) {
      linha.setAttribute('data-linha', n);
      todos('*', linha).forEach(function (e) {
        ['id', 'name', 'for', 'aria-labelledby', 'aria-controls', 'aria-activedescendant'].forEach(function (a) {
          var era = e.getAttribute(a), fica = era && era.replace(/(^| )([a-z])_\d+/g, '$1$2_' + n);
          if (fica !== era) e.setAttribute(a, fica);
        });
        if (e.matches('.sr-only, .ui-erro span')) e.textContent = e.textContent.replace(/(linha )\d+/i, '$1' + n);
      });
    };
    var pensando = function (linha) { return linha.pensa === texto(linha); };      // a escolha do modelo para este texto ainda não chegou
    // Sem a resposta da IA (Decisão 1409): o aviso fica na linha com o item do programa marcado, que vale como escolha da pessoa no Abrir pedido. Os segundos passam, e no fim o botão
    // do aviso aceita o clique. O aviso sai quando ela escolhe um item ou quando a IA responde.
    var avisar = function (linha) {
      var aviso = $('.sem-ia', doItem(linha)), b = aviso && $('button', aviso), ate = b && Date.now() + 1000 * b.getAttribute('data-tenta-de-novo'), relogio;
      if (!aviso) return;
      var conta = function () {
        var falta = Math.ceil((ate - Date.now()) / 1000);
        b.disabled = falta > 0;
        $('[data-em-quanto]', aviso).textContent = falta > 120 ? 'em ' + Math.ceil(falta / 60) + ' minutos' : falta > 0 ? 'em ' + falta + (falta > 1 ? ' segundos' : ' segundo') : 'agora';
        if (falta <= 0 || !aviso.isConnected) clearInterval(relogio);
      };
      relogio = setInterval(conta, 1000);
      conta();
      linha.unico = 'programa';
      b.addEventListener('click', function () {
        clearInterval(relogio);
        UI.prende(b);
        linha.escolhendo = null;
        pedirEscolha(linha, true);
      });
    };
    // As opções da busca ficam à vista quando a escolha do modelo não chega. Nenhuma vem escolhida, a não ser com o aviso da IA sem resposta (`falha`), que marca a primeira.
    // Quando é uma só (linha.unico), ela vale como escolha da pessoa no Abrir pedido.
    var mostrarOpcoes = function (linha, falha) {
      var molde = $('template[data-por-confirmar]', doItem(linha)), lista = campo(linha, 'i');
      if (molde) {
        molde.replaceWith(molde.content.cloneNode(true));
        numerar(linha, linha.getAttribute('data-linha'));
        todos('[data-a-vista] input', doItem(linha)).forEach(function (r) {
          Array.prototype.forEach.call(lista.options, function (o) { if (o.value === r.value) o.setAttribute('data-ja-a-vista', ''); });
        });
        lista.value = linha.valor = falha ? $('[data-a-vista] input', doItem(linha)).value : '';
        refletir(linha);
      }
      linha.unico = !$('[data-a-vista]', doItem(linha));
      if (!falha || !lista.options) return;      // sem item do catálogo na linha, não há o que a IA escolher
      var velho = $('.sem-ia', doItem(linha));
      if (velho) velho.remove();
      doItem(linha).prepend($('[data-molde-sem-ia="' + falha + '"]', pedido).content.cloneNode(true));
      campo(linha, 'f').value = falha;
      avisar(linha);
    };
    // A linha mostra o item que ela tem: a marca nas opções à vista, o nome no campo da lista ou a frase de que ela segue com o texto. O escolhido aparece uma vez só.
    // A frase e o Voltar atrás só vêm depois que a pessoa escolhe. Antes o botão da linha sem item no catálogo já nascia apertado, e o clique nele não mudava nada na tela (02/01/2027).
    var seguiuComOTexto = function (linha) { return linha.dela === 1 && campo(linha, 'i').value === SEM_ITEM; };
    var refletir = function (linha) {
      var lugar = doItem(linha), lista = campo(linha, 'i'), aceita = seguiuComOTexto(linha), sozinho = $('[data-segue-sozinho]', lugar);
      todos('[data-a-vista] input', lugar).forEach(function (r) { r.checked = r.value === lista.value; });
      if (lista.uiMostra) lista.uiMostra();
      $('[data-segue-com-o-texto]', lugar).hidden = !aceita;
      if (sozinho) sozinho.hidden = aceita;
      $('[data-outro-item]', lugar).textContent = pedido.getAttribute(aceita ? 'data-voltar-atras' : lista.options || lista.value.indexOf(':') > 0 ? 'data-sem-este' : 'data-mesmo-assim');
    };
    // O que falta na linha para o pedido abrir: "texto" (ela escreveu, e a procura ainda não saiu), "procura", "termo" (o nome escrito em Procurar outro termo), "escolha" ou nada.
    var oQueFalta = function (linha) {
      if (!texto(linha)) return '';
      if (texto(linha) !== linha.lido) return 'texto';
      if (linha.procura || linha.pedindo) return 'procura';
      if (!escolhido(linha) && pensando(linha) && !$('[data-a-vista]', doItem(linha))) return 'procura';
      if (porProcurar(linha)) return 'termo';
      return (escolhido(linha) || linha.unico) && !dona(linha) ? '' : 'escolha';
    };
    // O que a linha põe no pedido, para não entrar duas vezes: o número do catálogo ou, sem número, o texto dela.
    var chave = function (linha, valor) { return valor === SEM_ITEM ? 'texto:' + texto(linha).toLowerCase() : valor; };
    // A linha que já tem o item desta, ou o que a pessoa quer pôr nela. Quem o teve primeiro fica com ele, mas o que só o programa marcou, sem a IA, dá lugar ao que ela escolheu.
    var dona = function (linha, valor) {
      var qual = valor ? chave(linha, valor) : linha.chave;
      var cede = function (l) { return l.unico === 'programa'; };
      return qual && linhas.filter(function (l) { return l !== linha && l.chave === qual && (valor ? !cede(l) : cede(l) === cede(linha) ? l.vez < linha.vez : cede(linha)); })[0];
    };
    // O botão Abrir pedido deixa de aceitar o clique, ou volta a aceitar, na hora. A frase dele e o aviso de item repetido esperam o clique acabar: o Safari perde o clique quando o texto
    // que a pessoa aperta é trocado ou quando o botão sai do lugar.
    var rever = function () {
      linhas.forEach(function (l) {
        var i = campo(l, 'i'), tem = texto(l) && texto(l) === l.lido && !l.pedindo && i && i.value && (escolhido(l) || l.unico) ? chave(l, i.value) : '';
        if (tem !== l.chave) { l.chave = tem; l.vez = acertos += 1; }
      });
      if (!abrir.hasAttribute('data-ui-esperando')) {      // com ele, o pedido já saiu
        if (primeiraFalta()) abrir.setAttribute('aria-disabled', 'true'); else abrir.removeAttribute('aria-disabled');
      }
      depoisDoClique(mostrarOQueFalta);
    };
    // primeiro a secretaria, depois a linha que espera a pessoa, e por último a que o sistema ainda procura
    var primeiraFalta = function () {
      if (secretaria && !secretaria.value) return ['secretaria', secretaria.parentNode];
      var faltas = linhas.map(function (l) { return [oQueFalta(l), l]; }).filter(function (f) { return f[0]; });
      return faltas.filter(function (f) { return f[0] === 'escolha' || f[0] === 'termo'; })[0] || faltas[0];
    };
    var mostrarOQueFalta = function () {
      linhas.forEach(function (l) {
        var outra = dona(l) || l.recusado && dona(l, l.recusado), dito = $('[data-repetido]', l);
        var sem = (dona(l) ? campo(l, 'i').value : l.recusado) === SEM_ITEM;
        var aviso = outra ? pedido.getAttribute(sem ? 'data-texto-repetido' : 'data-item-repetido').replace('{n}', outra.getAttribute('data-linha')) : '';
        if (!aviso) { if (dito) dito.remove(); return; }
        if (!dito) {
          dito = document.createElement('p');
          dito.setAttribute('data-repetido', '');
          doItem(l).insertBefore(dito, $('.acoes-da-linha', l));
        }
        if (dito.textContent !== aviso) dito.textContent = aviso;
      });
      if (abrir.hasAttribute('data-ui-esperando')) return;
      var falta = primeiraFalta(), escrito = falta ? pedido.getAttribute('data-botao-' + falta[0]).replace('{n}', falta[1].getAttribute('data-linha')) : noBotao;
      if (abrir.textContent !== escrito) abrir.textContent = escrito;
    };
    // O clique chegou, e a tela já pode mudar: o botão diz o que falta. A resposta é a linha que falta, ou nada.
    var conferir = function () {
      rever();
      mostrarOQueFalta();
      return !abrir.hasAttribute('data-ui-esperando') && (primeiraFalta() || [])[1];
    };
    var andar = function () {
      while (fila.length && correndo < Number(pedido.getAttribute('data-pedido'))) consultar(fila.shift());
      rever();
    };
    // O que o servidor manda serve também sem este arquivo. Aqui a lista vira a que abre, e o campo da troca sai do envio, porque quem o lê é a página.
    var arrumar = function (linha) {
      todos('select[data-em-lista]', doItem(linha)).forEach(emLista);
      if (!daTroca(linha)) return;
      daTroca(linha).removeAttribute('name');
      $('[data-outro-item]', linha).hidden = false;
      refletir(linha);
    };
    // De quem é o item da linha (linha.dela). 0: do sistema. 1: ela o escolheu para este texto. 2: ela o escolheu e depois mudou o texto, e a linha espera ela conferir.
    // O rascunho guarda também o item, o nome que o trocou e de quem ele é (e_n, que não vai no envio). Texto com cara de CPF não fica guardado no computador.
    var guardar = function (linha) {
      var c = campo(linha, 'e'), item = campo(linha, 'i'), tem = [campo(linha, 'b').value, item && (linha.dela || escolhido(linha)) ? item.value : '', linha.dela];
      if (linha.dela === 1 && item) linha.escolhidos.set(texto(linha), tem);
      c.value = texto(linha) ? JSON.stringify([texto(linha)].concat(tem)) : '';
      c.dispatchEvent(new Event('input', { bubbles: true }));
    };
    var antesDe = function (linha) { return JSON.parse(campo(linha, 'e').value || '[]'); };      // [texto, nome que trocou, item, de quem ele é]
    var guardada = function (linha) {      // o mesmo, sem o texto: o que está guardado, se é deste texto, ou o que ela escolheu para ele antes de o mudar
      var g = antesDe(linha);
      return g.length && g[0] === texto(linha) ? g.slice(1) : linha.escolhidos.get(texto(linha)) || ['', '', 0];
    };
    var sugestao = function (linha) { return $('[data-sugestao-do-sistema]', linha); };
    // Ela escolheu um item, mesmo que seja o que já estava. A última escolha é a que vale: a procura que ainda corre, a que não voltou e o nome que ficou escrito não a trocam mais.
    var escolheu = function (linha) {
      var c = daTroca(linha);
      linha.mexeu = true;
      linha.dela = 1;
      linha.item = linha.pedindo ? campo(linha, 'i').value : '';      // com a consulta do texto novo na rua, a lista sai da tela, e é daqui que o item dela volta
      linha.semResposta = false;
      c.removeAttribute('name');
      c.setAttribute('data-procurado', limpo(c.value));
      if (linha.procura) UI.solta($('[data-procurar]', linha));
      linha.procura = '';
      recado(linha, '');
      marcar(linha);
      guardar(linha);
      var aviso = $('.sem-ia', doItem(linha));
      if (aviso) depoisDoClique(function () { aviso.remove(); });      // ela decidiu, e a linha não muda de altura no meio do clique
      var s = sugestao(linha), qual = s && s.getAttribute('data-sugestao-do-sistema');
      if (s && (!qual || qual === campo(linha, 'i').value)) s.remove();
      rever();
    };
    // Ela quer este item na linha. Se ele já está em outra, a linha fica como estava e diz em qual.
    var trocarPor = function (linha, valor) {
      var lista = campo(linha, 'i'), lugar = doItem(linha), antes = linha.valor || '', trocou = $('[data-trocou]', lugar), recusa = dona(linha, valor);
      linha.recusado = recusa ? valor : '';
      lista.value = recusa ? antes : valor;
      if (recusa) { refletir(linha); rever(); return; }
      if (valor === SEM_ITEM) linha.volta = { para: pergunta(linha), valor: antes, marca: campo(linha, 'c').value, dela: linha.dela, semResposta: linha.semResposta };
      linha.valor = valor;
      if (trocou) {
        trocou.hidden = valor === SEM_ITEM || !antes || antes === valor;
        $('span', trocou).textContent = pedido.getAttribute('data-trocado');
      }
      campo(linha, 'a').value = doTexto(linha);
      escolheu(linha);
      refletir(linha);
    };
    // Voltar atrás: a linha fica com o que tinha antes do clique. Sem isso guardado, porque a página foi aberta de novo, ou com o item de um texto que já mudou, a pessoa escolhe outra vez.
    var voltarAtras = function (linha) {
      var v = linha.volta, lista = campo(linha, 'i');
      if (!v || v.dela === 2 || v.para !== pergunta(linha)) v = { valor: lista.options ? '' : SEM_ITEM, marca: '', dela: 0 };
      lista.value = linha.valor = v.valor;
      campo(linha, 'c').value = v.marca;
      linha.dela = v.dela;
      linha.mexeu = !!v.dela;
      linha.semResposta = v.semResposta || false;
      linha.item = '';
      linha.volta = null;
      linha.escolhidos.delete(texto(linha));
      if (!escolhido(linha) && !pensando(linha)) mostrarOpcoes(linha);
      linha.unico = linha.unico && !!lista.value;
      refletir(linha);
      guardar(linha);
      rever();
    };
    // A resposta que chega depois de ela ter escolhido não troca nada: vira uma sugestão embaixo do item, e só o clique dela troca, nesta compra (Decisões 328 e 331).
    // Quando o texto mudou depois da escolha e o modelo não deu resposta, no lugar da sugestão a linha diz isso e pede para ela conferir o item (28/12/2026).
    var sugerir = function (linha, html) {
      var caixa = document.createElement('div'), velha = sugestao(linha);
      caixa.innerHTML = html;
      var novo = $('[name^="i_"]', caixa), primeira = $('[data-a-vista] input', caixa), valor = novo ? novo.value || primeira && primeira.value || '' : '', achou = valor.indexOf(':') > 0;
      if (velha) velha.remove();
      if (achou && valor === campo(linha, 'i').value && linha.dela === 2) marcar(linha);      // para o texto novo o sistema escolheu o mesmo item que já era dela
      if (novo && novo.value && novo.value === campo(linha, 'i').value && !linha.dela) campo(linha, 'c').value = $('[name^="c_"]', caixa).value;      // o sistema escolheu o que já estava na linha
      if (achou ? valor === campo(linha, 'i').value : linha.dela !== 2) return;
      caixa.innerHTML = frase(linha, achou ? 'data-sugere' : 'data-texto-mudou');
      var p = caixa.firstElementChild;
      var botao = function (dito, faz) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'br-button secondary small';
        b.textContent = pedido.getAttribute(dito);
        b.addEventListener('click', faz);
        p.append(' ', b);
      };
      p.setAttribute('data-sugestao-do-sistema', achou ? valor : '');
      if (achou) {
        p.append(' ' + Array.prototype.filter.call(novo.options, function (o) { return o.value === valor; })[0].text + '.');
        botao('data-sugere-trocar', function () {
          if (dona(linha, valor)) { trocarPor(linha, valor); return; }
          porItem(linha, html);
          trocarPor(linha, valor);
        });
      }
      // o item é o que ela escolheu para o texto de antes, e o pedido espera ela dizer se ele fica
      if (!escolhido(linha)) botao('data-ficar', function () { p.remove(); trocarPor(linha, campo(linha, 'i').value); });
      doItem(linha).insertBefore(p, $('.acoes-da-linha', linha));
    };
    var porItem = function (linha, html) {
      var lugar = doItem(linha), noItem = lugar.contains(document.activeElement), dita = sugestao(linha);
      lugar.innerHTML = html;
      numerar(linha, linha.getAttribute('data-linha'));
      arrumar(linha);
      var gerou = campo(linha, 'a').value, achada = linha.procura && gerou === linha.procura;
      campo(linha, 'b').value = gerou === texto(linha) ? '' : gerou;
      linha.valor = campo(linha, 'i').value;
      linha.recusado = '';
      linha.unico = false;
      if (achada) linha.dela = linha.valor ? 1 : 0;      // a troca que ela pediu foi achada, ou trouxe opções para ela escolher
      if (linha.dela === 1) marcar(linha);
      if (dita && linha.dela === 2) lugar.insertBefore(dita, $('.acoes-da-linha', lugar));      // a procura que não acha nada não leva embora o que a linha dizia do texto novo
      linha.item = linha.procura = '';
      linha.semResposta = false;
      segurar(lugar, '');
      // quem mandou procurar segue no teclado: no campo, se a procura não achou, ou no item que chegou
      if (noItem) ($('details[open] input', lugar) || $('.lista-que-abre > button', lugar) || $('summary', lugar)).focus();
      avisarDoCpf();
      guardar(linha);
      avisar(linha);
    };
    var semResposta = function (linha) {
      if (linha.procura) {      // a troca não voltou, e a linha fica com o item de antes
        daTroca(linha).setAttribute('data-procurado', linha.procura);
        linha.semResposta = linha.procura;
        recado(linha, pedido.getAttribute('data-troca-sem-resposta'));
        UI.solta($('[data-procurar]', linha));
        linha.procura = '';
      } else {
        doItem(linha).innerHTML = semCatalogo.innerHTML.split('{n}').join(linha.getAttribute('data-linha'));
        daTroca(linha).value = doTexto(linha);      // procurar o mesmo texto de novo é um clique
        daTroca(linha).setAttribute('data-procurado', doTexto(linha));
        campo(linha, 'i').value = linha.valor = linha.item || '';      // o item que ela já tinha escolhido para este texto continua, e a linha diz qual é
        campo(linha, 'a').value = doTexto(linha);
        if (linha.item && linha.dela === 1) marcar(linha);
        var continua = $('[data-item-continua]', doItem(linha)), item = linha.item ? linha.item.split(':') : [];
        continua.hidden = !item[1];
        continua.textContent = pedido.getAttribute('data-item-continua').replace('{item}', (item[0] === 'servico' ? 'Serviço ' : 'Material ') + item[1]);
        arrumar(linha);
        linha.semResposta = true;
      }
    };
    // A escolha do modelo sai junto com a consulta da linha e chega em seguida. Ela troca a sugestão se a pessoa ainda não mexeu no item: nem escolheu outro, nem está com o foco nele, nem
    // procurou por outro nome. Se ela já mexeu, a escolha do modelo entra como sugestão, com um clique. Se ela falha ou demora, a linha avisa e marca o primeiro item da busca, a não ser que o
    // item já seja dela. `linha.escolha` é null enquanto não há resposta, e vazia quando o modelo não deu nenhuma. `linha.falha` diz se a pergunta caiu ou passou do tempo.
    var trocarPelaEscolha = function (linha) {
      if (linha.escolha === null || linha.pedindo) return;
      depoisDoClique(function () {
        var html = linha.escolha;
        if (html === null || linha.pedindo || linha.escolhendo !== texto(linha)) return;
        var dela = linha.mexeu || porProcurar(linha) || campo(linha, 'b').value || !linha.deNovo && doItem(linha).contains(document.activeElement);      // quem pediu outra resposta à IA está com o foco no botão
        if (dela && !campo(linha, 'i')) return;      // o catálogo não deu resposta, e o item dela ainda não voltou à tela
        linha.escolha = null;
        linha.pensa = '';
        var aviso = dela && $('.sem-ia', doItem(linha));
        if (aviso) aviso.remove();
        if (dela) sugerir(linha, html); else if (html) porItem(linha, html);
        if (!escolhido(linha) && !linha.dela && !linha.semResposta && !sugestao(linha) && !(html && linha.unico)) mostrarOpcoes(linha, linha.falha);      // a escolha do modelo não veio
        andar();
      });
    };
    // A escolha vai para a linha assim que chega, se a pessoa ainda não mexeu nela.
    var pedirEscolha = function (linha, deNovo) {
      var q = texto(linha);
      if (linha.escolhendo === q) return;
      linha.escolhendo = linha.pensa = q;
      linha.escolha = null;
      linha.mexeu = !!linha.dela;
      linha.deNovo = deNovo;
      linha.falha = '';
      var controle = new AbortController(), falha = '';
      setTimeout(function () { controle.abort(); }, 1000 * pedido.getAttribute('data-corte-da-ia'));
      fetch(pedido.action, { method: 'POST', credentials: 'same-origin', signal: controle.signal,
        body: new URLSearchParams({ t: q, token: $('[name="token"]', pedido).value, acao: 'escolher', n: linha.getAttribute('data-linha'), trouxe: linha.dela === 2 || deNovo ? '1' : '' }) }).then(function (r) {
        if (!r.ok || deNovo && r.status !== 200) falha = 'erro';
        return r.status === 200 && !r.redirected ? r.text() : '';
      }).catch(function () { falha = controle.signal.aborted ? 'sem_resposta' : 'erro'; return ''; }).then(function (html) {
        if (linha.escolhendo !== q) return;
        linha.falha = falha;
        linha.escolha = html;
        trocarPelaEscolha(linha);
      });
    };
    var consultar = function (linha) {
      var q = pergunta(linha), levou = itemDela(linha), controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 8000);
      correndo += 1;
      linha.controle = controle;
      // o texto que mudou no meio da consulta pede outra, e o item que ela escolheu nesse meio-tempo também: a resposta saiu com o item de antes, e passaria por cima da escolha dela
      function acabar(resposta) {
        clearTimeout(corte);
        if (linha.fora) {      // a linha foi eliminada, e a resposta dela não serve para mais nada
          correndo -= 1;
          andar();
          return;
        }
        var mudou = pergunta(linha) !== q || !!linha.item && linha.item !== levou;
        if (!mudou) resposta(linha);
        linha.pedindo = null;
        correndo -= 1;
        // a linha que voltou sem ninguém ter escolhido, e a que mudou de texto depois da escolha dela, com esta consulta já na rua
        var semDono = !linha.semResposta && !escolhido(linha) && !linha.dela && !$('[data-a-vista]', doItem(linha));
        if (mudou && linha.digitando) linha.lido = '';      // ela voltou a digitar: esta resposta não serve, e a busca sai quando ela parar
        else if (mudou) pedirItem(linha); else if (q && (linha.dela === 2 || semDono && !campo(linha, 'b').value)) pedirEscolha(linha);
        if (!mudou && q && semDono && !pensando(linha)) mostrarOpcoes(linha, linha.falha);      // o modelo já respondeu a este texto, e não há outra escolha a esperar
        trocarPelaEscolha(linha);
        andar();
      }
      if (!q) { acabar(function () {}); return; }
      if (linha.pedindo !== q) { linha.pedindo = q; linha.tentativas = 0; }
      if (linha.dela === 2 || !itemDela(linha) && !linha.procura && !campo(linha, 'b').value) pedirEscolha(linha);
      var dados = new URLSearchParams(q);
      dados.append('token', $('[name="token"]', pedido).value);
      dados.append('acao', 'linha');
      dados.append('n', linha.getAttribute('data-linha'));
      dados.append('item', itemDela(linha));
      dados.append('a', doTexto(linha));
      fetch(pedido.action, { method: 'POST', body: dados, credentials: 'same-origin', signal: controle.signal }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error('resposta ' + r.status);      // a sessão que venceu leva à página de entrada
        return r.text();
      }).then(function (html) {
        depoisDoClique(function () { acabar(function () { porItem(linha, html); }); });
      }).catch(function () {
        linha.tentativas += 1;
        if (linha.fora || linha.tentativas >= 3 || pergunta(linha) !== q) { acabar(semResposta); return; }
        clearTimeout(corte);
        correndo -= 1;      // enquanto espera para refazer, a vaga é de outra linha
        setTimeout(function () { if (!linha.fora) fila.push(linha); andar(); }, 1000);
        andar();
      });
    };
    var pedirItem = function (linha) {
      var q = pergunta(linha), lugar = doItem(linha), gerou = campo(linha, 'a'), corria = linha.pedindo;
      linha.lido = texto(linha);
      if (!linha.procura && gerou && !corria && gerou.value === doTexto(linha)) {       // o item na tela já é o deste texto, ou o do nome que ela procurou
        if (linha.dela === 2) { guardar(linha); pedirEscolha(linha); }      // e o texto mudou depois da escolha: só falta o que o modelo diz dele
        rever();
        return;
      }
      if (q && !corria) { linha.pedindo = q; linha.tentativas = 0; }
      // A linha não encolhe na espera: o botão não foge do clique que tirou o foco do campo. A altura da célula de tabela já é a mínima. No celular a
      // célula é um bloco, e com altura fixa a frase ficaria por cima do campo seguinte.
      if (!linha.procura) depoisDoClique(function () {
        if (pergunta(linha) !== q || (q && !linha.pedindo)) return;      // o texto já é outro, ou a resposta chegou antes
        segurar(lugar, q ? lugar.offsetHeight + 'px' : '');
        lugar.innerHTML = q ? frase(linha, 'data-espera') : '';
        if (!q) avisarDoCpf();
      });
      rever();
      if (corria || !q) return;      // a consulta que corre pede de novo ao acabar
      fila.push(linha);
      andar();
    };
    var procurarOutro = function (linha) {
      linha.procura = limpo(daTroca(linha).value);
      if (!linha.procura) { daTroca(linha).focus(); return; }
      if (linha.semResposta === true && linha.procura === doTexto(linha)) { tentarDeNovo(linha); return; }
      linha.mexeu = true;
      linha.semResposta = false;
      recado(linha, pedido.getAttribute('data-espera'));
      UI.prende($('[data-procurar]', linha));
      pedirItem(linha);
    };
    // a linha que ficou sem resposta é consultada outra vez, com o que ela já tinha
    var tentarDeNovo = function (linha) {
      linha.procura = '';
      linha.semResposta = false;
      linha.item = campo(linha, 'i').value;
      linha.escolhendo = null;
      doItem(linha).innerHTML = '';
      pedirItem(linha);
    };
    // o nome que está escrito em Procurar outro termo, com o painel aberto, e ninguém mandou procurar
    var porProcurar = function (linha) {
      var c = daTroca(linha);
      return c && !linha.procura && c.closest('details').open && limpo(c.value) && limpo(c.value) !== c.getAttribute('data-procurado');
    };
    var cpf = $('[data-aviso-do-cpf]');
    var avisarDoCpf = function () { cpf.hidden = !$('[data-tem-cpf]', pedido); };
    var ligar = function (linha) {
      var t = campo(linha, 't'), e = document.createElement('input');
      linhas.push(linha);
      linha.escolhidos = new Map();
      linha.escolha = null;
      linha.dela = campo(linha, 'b').value ? 1 : 0;
      e.type = 'text';
      e.name = 'e_' + linha.getAttribute('data-linha');
      e.hidden = e.disabled = true;
      t.before(e);      // antes do texto: quando o rascunho volta, o item já está guardado na hora em que o texto o pede
      crescer(linha);
      t.addEventListener('input', function () {
        crescer(linha);
        [t, e].forEach(function (c) { c.toggleAttribute('data-ui-nao-guarda', /\d{3}\.?\d{3}\.?\d{3}-?\d{2}/.test(t.value)); });
        clearTimeout(linha.pausa);
        linha.digitando = texto(linha) !== linha.lido;
        if (!linha.digitando) trocarPelaEscolha(linha);      // o texto voltou a ser o que já foi procurado, e a resposta que chegou nesse meio-tempo entra
        else if (texto(linha).length >= LETRAS_PARA_PROCURAR) linha.pausa = setTimeout(function () {
          if (linha.fora) return;
          lerOTexto();
          linha.digitado = texto(linha);
          if (linha.pedindo && linha.pedindo !== pergunta(linha)) linha.controle.abort();      // a busca do texto de antes não segura a deste
        }, PAROU_DE_DIGITAR);
      });
      // o pacote de interface devolveu o que estava guardado: na página que voltou com erro, o texto já está no campo, e só isto diz de quem é o item
      e.addEventListener('change', function () {
        var antes = antesDe(linha);
        if (!antes.length || antes[0] !== texto(linha)) return;
        linha.dela = antes[3] || 0;
        if (daTroca(linha)) refletir(linha);
        if (linha.dela === 2) pedirEscolha(linha);
      });
      var lerOTexto = function () {
        var g = guardada(linha), antes = antesDe(linha);
        linha.digitando = false;
        linha.procura = linha.recusado = '';
        linha.semResposta = false;
        var velha = antes[0] !== texto(linha) && sugestao(linha);
        if (velha) depoisDoClique(function () { velha.remove(); });      // ela falava do texto de antes, e sai sem tirar do lugar o botão que a pessoa aperta
        // o item que ela escolheu para o texto de antes continua na linha, e o do texto novo chega como sugestão
        if (antes[3] && !g[1] && texto(linha)) {
          g = [antes[1], antes[2], 2];
          linha.escolhendo = null;
        }
        linha.dela = g[2] || 0;
        campo(linha, 'b').value = g[0];
        linha.item = g[1];
        if (!texto(linha)) { guardar(linha); linha.escolhendo = null; }      // a linha que ela deixou em branco não tem mais item nenhum
        pedirItem(linha);
      };
      t.addEventListener('change', function () {
        clearTimeout(linha.pausa);
        if (linha.digitado === texto(linha) && linha.lido === texto(linha)) return;      // a busca já saiu quando ela parou de digitar
        lerOTexto();
      });
      var guardado = campo(linha, 'i');      // a página que voltou com erro: o item que a pessoa já tinha escolhido
      linha.item = linha.valor = guardado ? guardado.value : '';
      linha.lido = linha.chave = '';
      linha.vez = 0;
      arrumar(linha);
      cobrar(linha);
      if (texto(linha)) pedirItem(linha);
    };
    todos('tr[data-linha]', pedido).forEach(ligar);
    var medir = function () { linhas.forEach(crescer); };
    window.addEventListener('resize', medir);
    if (document.fonts) document.fonts.ready.then(medir);
    window.addEventListener('online', function () {
      linhas.forEach(function (l) { if (l.semResposta === true) tentarDeNovo(l); else if (l.semResposta) procurarOutro(l); });
    });
    var semCatalogo = $('template[data-sem-resposta]', pedido), maisUma = $('[data-mais-uma]', pedido), linhaNova = $('template[data-molde]', pedido);
    var contar = function () {
      $('[name="linhas"]', pedido).value = linhas.length;
      maisUma.hidden = linhas.length >= Number(pedido.getAttribute('data-teto'));
    };
    var acrescentar = function () {
      var n = linhas.length + 1;
      linhaNova.insertAdjacentHTML('beforebegin', linhaNova.innerHTML.split('{n}').join(n));
      ligar(linhaNova.previousElementSibling);
      contar();
    };
    // A linha sai da página, e as de baixo sobem com o que têm. Sem ela, não sobra campo para o envio nem para o rascunho, e a consulta dela que ainda corre é largada.
    var eliminar = function (linha) {
      var vaga = linhas.indexOf(linha);
      if (linhas.length === 1) acrescentar();      // a página precisa de uma linha para escrever, e a nova nasce vazia
      linha.fora = true;
      linha.escolhendo = null;
      if (linha.controle) linha.controle.abort();
      fila = fila.filter(function (l) { return l !== linha; });
      ['t', 'n'].forEach(function (letra) { UI.tiraErro(campo(linha, letra)); });
      linhas.splice(vaga, 1);
      linha.remove();
      linhas.forEach(function (l, k) { numerar(l, k + 1); });
      todos('.ui-resumo li:not(.ui-corrigido) a', pedido).forEach(function (a) {      // a caixa do alto, com o que falta em cada linha
        a.textContent = a.textContent.replace(/(linha )(\d+)/, function (tudo, antes, n) { return antes + (n > vaga + 1 ? n - 1 : n); });
      });
      todos('main .br-message .message-title').forEach(function (titulo) {      // o aviso do servidor, no alto da página, que pode citar mais de uma linha
        var vazio = false;
        titulo.textContent = titulo.textContent.replace(/(as linhas|linha) (\d+(?:(?:, | e )\d+)*)/g, function (tudo, antes, quais) {
          var ficam = quais.match(/\d+/g).map(Number).filter(function (n) { return n !== vaga + 1; }).map(function (n) { return n > vaga + 1 ? n - 1 : n; });
          vazio = vazio || !ficam.length;
          return (ficam.length > 1 ? 'as linhas ' + ficam.slice(0, -1).join(', ') + ' e ' : antes === 'as linhas' ? 'a linha ' : 'linha ') + ficam[ficam.length - 1];
        });
        if (vazio) titulo.closest('.br-message').remove();      // ele falava só da linha que saiu
      });
      contar();
      linhas.forEach(cobrar);
      avisarDoCpf();
      pedido.dispatchEvent(new Event('input', { bubbles: true }));      // o rascunho é guardado de novo, sem ela
      if ($('.ui-sentada', pedido)) window.dispatchEvent(new Event('resize'));      // a frase que fica por cima da página acompanha o campo que subiu
      UI.fala(pedido.getAttribute('data-eliminada').replace('{n}', vaga + 1));
      andar();      // o pedido não espera mais por esta linha
    };
    pedido.addEventListener('click', function (e) {
      var botao = e.target.closest('[data-eliminar]');
      if (!botao || e.detail > 1) return;      // o segundo clique de um clique duplo cai no botão da linha que subiu
      var vaga = linhas.indexOf(botao.closest('tr'));
      eliminar(linhas[vaga]);
      if (!e.detail) campo(linhas[Math.min(vaga, linhas.length - 1)], 't').focus();      // pelo teclado, a pessoa segue na linha que ficou no lugar dela
    });
    if (maisUma) maisUma.addEventListener('click', function (e) {
      e.preventDefault();
      acrescentar();
      campo(linhas[linhas.length - 1], 't').focus();
    });
    // o rascunho guardado neste computador pode ter mais linhas do que a página traz. Elas nascem aqui, e o pacote de interface as preenche em seguida
    try {
      var nome = pedido.getAttribute('data-ui-rascunho'), guardados = JSON.stringify(UI.oQueVolta(pedido));
      var quantas = Math.max.apply(null, (guardados.match(/"[tn]_\d+","texto","[^"]/g) || []).map(function (c) { return parseInt(c.slice(3), 10); }).concat(0));
      while (!maisUma.hidden && linhas.length < quantas) acrescentar();
      // no Editar pedido a página traz as linhas gravadas, e a que ela eliminou no rascunho não volta
      while (nome !== 'pedido' && quantas && linhas.length > quantas) { linhas.pop().remove(); contar(); }
    } catch (erro) { /* o navegador não deixa guardar nada, e não há rascunho */ }
    pedido.addEventListener('click', function (e) {
      var resumo = e.target.closest('summary');
      if (resumo) requestAnimationFrame(function () { if (resumo.parentNode.open) $('input', resumo.parentNode).focus(); });      // o campo da troca já abre pronto para escrever
      var outro = e.target.closest('[data-outro-item]');
      if (outro && e.detail < 2) (seguiuComOTexto(outro.closest('tr')) ? voltarAtras : trocarPor)(outro.closest('tr'), SEM_ITEM);      // o segundo clique de um clique duplo não desfaz o primeiro
      var botao = e.target.closest('[data-procurar]');
      if (!botao) return;
      e.preventDefault();
      botao.focus();      // o Safari não põe o foco no botão clicado
      procurarOutro(botao.closest('tr'));
    });
    // a escolha numa das opções à vista ou na lista. "confirmou" é o clique no item que já estava
    ['change', 'confirmou'].forEach(function (gesto) { pedido.addEventListener(gesto, function (e) {
      if (e.target.matches('[data-a-vista] input, [name^="i_"]')) trocarPor(e.target.closest('tr'), e.target.value);
    }); });
    // o clique na opção que o programa já tinha marcado, sem a IA, também é a escolha dela, e nele não há troca para a linha perceber
    pedido.addEventListener('click', function (e) {
      var l = e.target.type === 'radio' && e.target.closest('tr');
      if (l && l.unico && e.target.value === campo(l, 'i').value) trocarPor(l, e.target.value);
    });
    pedido.addEventListener('toggle', rever, true);      // o nome escrito em Procurar outro termo só conta com o painel aberto
    // Enter procura, no campo da troca. Nos outros passa ao campo seguinte, e nunca abre o pedido sem a pessoa clicar.
    pedido.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' || e.defaultPrevented || e.isComposing || !e.target.matches('input, select, textarea')) return;
      e.preventDefault();
      if (e.target.hasAttribute('data-procurado')) { procurarOutro(e.target.closest('tr')); return; }
      var campos = todos('[name^="t_"], [name^="n_"], [name^="u_"], .mais-linhas button:not([hidden]), .acoes button', pedido);
      campos[campos.indexOf(e.target.uiSelect || e.target) + 1].focus();      // uiSelect: a unidade, que se escolhe escrevendo
    });
    // A linha pela metade para aqui, com a frase no campo que falta. Se fosse ao servidor, a página voltaria procurando de novo o item de todas as linhas.
    // Quem lê o número é o servidor. Aqui só passa o que tem algarismo diferente de zero e não tem letra.
    function cobrar(linha) {
      var quantas = limpo(campo(linha, 'n').value), n = linha.getAttribute('data-linha');
      $('[data-eliminar]', linha).hidden = !texto(linha) && !quantas;
      var falta = !texto(linha) ? (quantas ? 't' : '') : /^[\d., ]*[1-9][\d., ]*$/.test(quantas) ? '' : 'n';
      ['t', 'n'].forEach(function (letra) {
        campo(linha, letra).setCustomValidity(letra === falta ? pedido.getAttribute('data-falta-' + letra).replace('{n}', n) : '');
        if (letra !== falta) UI.tiraErro(campo(linha, letra));
      });
      if (linhas[0] !== linha) return;
      // o pedido sem nada escrito também para aqui, no primeiro campo
      if (!linhas.some(function (l) { return texto(l) || limpo(campo(l, 'n').value); })) campo(linha, 't').setCustomValidity(pedido.getAttribute('data-falta-tudo'));
    }
    ['input', 'change'].forEach(function (gesto) { pedido.addEventListener(gesto, function (e) {
      var linha = e.target.closest('tr[data-linha]');
      if (linha) cobrar(linha);
      if (linha !== linhas[0]) cobrar(linhas[0]);
      rever();
    }); });
    abrir.addEventListener('click', function (e) {
      linhas.forEach(cobrar);      // o valor que entrou sem aviso, como o que o navegador preenche sozinho
      linhas.forEach(function (l) { if (texto(l) !== l.lido) pedirItem(l); });
      var falta = conferir();
      if (!falta || secretaria && falta === secretaria.parentNode) return;      // sem a secretaria, o pacote de interface leva ao campo dela e diz a frase
      e.preventDefault();      // o botão diz qual linha falta, e ela vem para a janela
      falta.scrollIntoView({ block: 'nearest' });
      UI.fala(abrir.textContent);
    }, true);
    pedido.addEventListener('submit', function (e) {
      if (conferir()) { e.preventDefault(); return; }
      linhas.forEach(function (l) {
        if (texto(l) && !escolhido(l)) marcar(l);      // o único item que a linha mostra, e ela clicou com ele à vista
        l.escolhendo = null;      // o pedido saiu como está na tela, e a resposta do modelo que ainda falta não muda mais nada
      });
    });
    rever();
  }

  // Quem sai do sistema não deixa rascunho neste computador, a não ser o do Novo pedido, nem o que foi escrito no último instante.
  todos('form[data-ui-sair]').forEach(function (f) { f.addEventListener('submit', function () {
    todos('form[data-ui-rascunho]').forEach(function (r) { if (r.hasAttribute('data-ui-abre-vazio')) { if (r.uiGuardaRascunho) r.uiGuardaRascunho(); } else if (r.uiApagaRascunho) r.uiApagaRascunho(); });      // o Novo pedido fica guardado, e volta pela lista Compras
    try { Object.keys(sessionStorage).forEach(function (k) { if (/^(completar|lista):/.test(k)) sessionStorage.removeItem(k); }); } catch (erro) { /* o navegador não deixa guardar nada */ }
  }); });

  // a lista abre na hora em que a pessoa escolhe o tipo. No voltar do navegador, a escolha volta a ser a da lista que está na tela
  todos('select[data-abre-ao-escolher]').forEach(function (s) {
    s.addEventListener('change', function () { s.form.requestSubmit(); });
    window.addEventListener('pageshow', function () { s.form.reset(); });
  });

  // A planilha chegou: o botão, que esperou por ela (data-ui-baixa), volta ao normal, e o aviso diz o que veio. Se ela não veio (uiVeio falso), o pacote de interface já disse isso ao lado do botão.
  function avisaQueBaixou(a) {
    new MutationObserver(function () { if (!a.hasAttribute('data-ui-esperando') && a.uiVeio) UI.aviso(a.getAttribute('data-aviso')); }).observe(a, { attributes: true, attributeFilter: ['data-ui-esperando'] });
  }
  todos('a[data-aviso]').forEach(avisaQueBaixou);
  document.addEventListener('ui:chegou', function (e) { todos('a[data-aviso]', e.target).forEach(avisaQueBaixou); });      // o painel da lista das compras

  // A frase da espera muda com o tempo. Os segundos e os textos vêm da página, em data-frases, e `ja` são os segundos que a pessoa já esperou.
  // Devolve a função que para a troca.
  function contarFrases(frase, dono, ja) {
    var relogios = [];
    JSON.parse(dono.getAttribute('data-frases') || '[]').forEach(function (f) {
      if (f[0] <= (ja || 0)) frase.textContent = f[1];
      else relogios.push(setTimeout(function () { frase.textContent = f[1]; }, (f[0] - (ja || 0)) * 1000));
    });
    // depois de 10 segundos a pessoa vê quantos já passaram. Quem ouve a tela fica só com as frases
    var conta = document.createElement('span'), inicio = Date.now() - (ja || 0) * 1000;
    conta.className = 'ui-conta';
    conta.setAttribute('aria-hidden', 'true');
    var cada = setInterval(function () {
      var s = Math.round((Date.now() - inicio) / 1000);
      if (s >= 10) { conta.textContent = s + ' segundos'; if (!conta.isConnected) frase.after(conta); }
    }, 1000);
    return function () { relogios.forEach(clearTimeout); clearInterval(cada); conta.remove(); };
  }

  // O pedaço que cai é pedido de novo sozinho, a cada 2 segundos, enquanto não passam 18 segundos do começo. `pedir` recebe o sinal que corta a espera em `ate` milissegundos.
  function insistir(pedir, ate) {
    var inicio = Date.now(), controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, ate);
    function vez() {
      return pedir(controle.signal).catch(function (erro) {
        if (controle.signal.aborted || Date.now() - inicio >= 18000) throw erro;
        return new Promise(function (segue) { setTimeout(segue, 2000); }).then(vez);
      });
    }
    return vez().then(function (html) { clearTimeout(corte); return html; }, function (erro) { clearTimeout(corte); throw erro; });
  }
  // Esgotadas as tentativas, a frase diz no próprio lugar o que houve e o que ficou guardado (data-falhou). O resto da página segue igual, e nada é pedido à pessoa.
  function dizerNoLugar(lugar, antesDe) {
    var frase = $('.recado-da-busca', lugar) || lugar.insertBefore(document.createElement('p'), antesDe);
    frase.className = 'recado-da-busca';
    frase.setAttribute('role', 'status');
    frase.textContent = lugar.getAttribute('data-falhou');
  }

  // Compras parecidas de outros órgãos: a página já está na tela, e a busca de fora entra no lugar da mensagem de espera quando responde. Enquanto ela corre, o
  // lugar dos cartões fica guardado, e por isso nada do que está na página anda quando eles entram.
  // Devolve a promessa de que a resposta já entrou, ou não veio.
  function procurarDeFora(form) {
    var lugar = $('.lugar-dos-cartoes', form), espera = $('.espera', lugar), botao = $('button[type="submit"]', form), aviso = $('.br-message, .recado-da-busca', form);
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
    return insistir(function (sinal) {
      return fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin', signal: sinal }).then(function (r) {
        if (!r.ok) throw new Error('resposta ' + r.status);
        return r.text();
      }).then(function (html) {
        var novo = new DOMParser().parseFromString(html, 'text/html').getElementById('de-fora');
        if (!novo || novo.matches('form')) throw new Error('sem as compras');      // o formulário de volta quer dizer que a busca caiu no servidor
        return novo;
      });
    }, 40000).then(function (novo) {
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
      semEmpurrar(form, function () { esperando(false); dizerNoLugar(form, botao); });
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
      UI.tiraErro(opcao(qual));      // quem apertou o botão antes, sem escolha, tinha lido a frase no primeiro cartão
    }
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
      ['click', 'change'].forEach(function (qual) { lista.addEventListener(qual, function (e) { if (e.target.closest('label, input')) clicou.value = '1'; }); });
      // a barra de espaço na que já está selecionada também é escolha, e o navegador não avisa de outro jeito
      lista.addEventListener('keydown', function (e) { if (e.key === ' ' && e.target.matches('input')) clicou.value = '1'; });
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
  // segundos de cada uma vêm da página (FRASES_DA_ESPERA). Enquanto o sistema insiste, nada aqui diz que a busca falhou.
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
  // Sem resposta nenhuma aos 20 s, a página volta para a pessoa, com o botão aceso, e o sistema segue procurando sozinho por mais 20 s, sem cobrir a tela (`calada`). A lista que
  // chega depois entra sozinha. Se a pessoa já marcou uma compra ou abriu uma para ler, a lista dela fica, e um botão traz a nova.
  var encerrarBusca = null;
  function pedirBusca(form, marca, pronto, nada, calada) {
    var pedido = function () { return new URLSearchParams(new FormData(form)).toString(); }, este = pedido();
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
    function dizer(qual) {      // o recado no alto da lista. As frases vêm da página
      var lista = $('#lista'), recado = $('.recado-da-busca', lista) || lista.insertBefore(document.createElement('p'), lista.firstChild);
      recado.className = 'recado-da-busca';
      recado.setAttribute('role', 'status');
      recado.textContent = espera.getAttribute(qual) + (qual === 'data-parou' && $('li.compra', lista) ? ' ' + espera.getAttribute('data-segue') : '');
      return recado;
    }
    function mostrar(pagina) {
      encerrar();
      if (calada) {
        depoisDoClique(function () {
          if (encerrarBusca) return;      // a pessoa já mandou procurar outra vez
          if (!pagina || pedido() !== este) { dizer(pagina ? 'data-mudou' : 'data-parou'); return; }
          if (!$('#lista input[name="escolha"]:checked, #lista details[open]')) {
            pronto(pagina);
            UI.aviso(espera.getAttribute('data-chegou'));
            ligarDeFora($('#de-fora'), pedirRelacoes);
            return;
          }
          semEmpurrar($('.recado-da-busca', $('#lista')), function () {
            var ver = document.createElement('button');
            ver.type = 'button';
            ver.className = 'br-button secondary small';
            ver.textContent = espera.getAttribute('data-ver');
            ver.addEventListener('click', function () {
              pronto(pagina);
              ligarDeFora($('#de-fora'), pedirRelacoes);
            });
            dizer('data-chegou').appendChild(ver);
          });
        });
        return;
      }
      if (pagina) pronto(pagina); else if (nada) nada();
      esperando(false);
      if (pagina) { ligarDeFora($('#de-fora'), pedirRelacoes); return; }
      pedirBusca(form, marca, pronto, null, true);
      dizer('data-continua');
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
    if (!calada) esperando(true, ja);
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
    // O botão só acende com o pedido mudado, porque o mesmo pedido traria a mesma lista.
    if (outroTexto) {
      var refazer = $('button[type="submit"]', outroTexto), campos = todos('textarea, select', outroTexto), buscado = campos.map(function (c) {
        return limpo(c.options ? (todos('option', c).filter(function (o) { return o.defaultSelected; })[0] || c.options[0]).value : c.defaultValue);
      }).join('\n');
      var escrito = function () { return campos.map(function (c) { return limpo(c.value); }).join('\n'); };
      var acender = function () { refazer.disabled = escrito() === buscado || !limpo($('textarea', outroTexto).value); };
      ['input', 'change'].forEach(function (gesto) { outroTexto.addEventListener(gesto, acender); });
      window.addEventListener('pageshow', acender);
      acender();
      outroTexto.addEventListener('submit', function (e) {
        var pedida = escrito();
        e.preventDefault();
        UI.prende(refazer);
        pedirBusca(outroTexto, 'refaz', function (pagina) {
          trocar(pagina, '#lista');
          trocar(pagina, '.rodape-da-escolha');
          UI.solta(refazer);
          buscado = pedida;
          acender();
        }, function () {
          var frase = $('#lista .lista-antiga');
          UI.solta(refazer);
          if (!frase) return;
          frase.hidden = false;
          todos('#lista input[name="escolha"]').forEach(function (i) { i.checked = false; });
          avisoDaSelecionada();
        });
      });
    }
  }

  // O clique em Compras parecidas, na página dos processos: a frase da espera entra no lugar da tabela na mesma hora, e o endereço pedido já traz a
  // lista (lista=1), num pedido só. Abrir em outra aba segue pelo endereço comum. A tabela volta quando a pessoa volta para cá, ou se a página não vier.
  var molde = $('#molde-compras-parecidas'), principal = $('#conteudo');
  if (molde && principal) document.addEventListener('click', function (e) {
    var link = e.target.closest('a[href*="/compras-parecidas?"]');
    if (!link || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    // na página da compra, a trilha e as 9 etapas continuam no alto: a espera entra depois da faixa
    var guardado = document.createDocumentFragment(), rolagem = window.scrollY, fita = $('.da-compra > .fita', principal), casa = fita ? fita.parentNode : principal;
    while (casa.lastChild !== fita) guardado.insertBefore(casa.lastChild, guardado.firstChild);
    casa.appendChild(molde.content.cloneNode(true));
    var bloco = $('.carregando', principal), parar = contarFrases($('.espera span', bloco), $('[data-frases]', bloco));
    bloco.hidden = false;
    window.scrollTo(0, 0);
    principal.focus({ preventScroll: true });
    function voltar() {
      parar();
      clearTimeout(desiste);
      window.removeEventListener('pageshow', voltar);
      while (casa.lastChild !== fita) casa.removeChild(casa.lastChild);
      casa.appendChild(guardado);
      window.scrollTo(0, rolagem);
    }
    var desiste = setTimeout(voltar, 30000);
    window.addEventListener('pageshow', voltar);
    // o navegador desenha a espera antes de o pedido sair
    requestAnimationFrame(function () { setTimeout(function () { location.assign(link.href + '&lista=1'); }, 0); });
  });
  // O endereço da página fica sem o lista=1: recarregar, guardar ou mandar o endereço abre a página na hora, com a espera.
  if (location.search.indexOf('&lista=1') > 0) history.replaceState(null, '', location.href.replace('&lista=1', ''));

  // A página de uma empresa mora no mesmo endereço da lista de fornecedores. Ela não toma o lugar da lista na memória do pacote de interface, e o Voltar leva à lista como estava.
  if (/[?&]empresa=/.test(location.search)) try {
    var lugares = sessionStorage.getItem('ui:lugares');
    window.addEventListener('pagehide', function () { if (lugares) sessionStorage.setItem('ui:lugares', lugares); });
  } catch (erro) { /* o navegador não deixa guardar nada */ }

  // O caminho do site até o sistema fecha depois de uns 20 segundos sem pedido, e abrir outra vez custa 0,4 s ao pedido seguinte. Quem volta a mexer na
  // página já o abre, com um pedido leve, antes de clicar. O endereço sai do da entrada, porque o site troca o do logotipo no caminho, e "/inicio" virava "/iniciono-ar", que não existe.
  var seResponde = (document.body.getAttribute('data-entrar') || '').replace(/entrar$/, 'no-ar'), ultimoPedido = Date.now();
  if (seResponde) ['pointermove', 'pointerdown', 'keydown'].forEach(function (gesto) {
    document.addEventListener(gesto, function () {
      if (Date.now() - ultimoPedido < 20000) return;
      ultimoPedido = Date.now();
      fetch(seResponde, { credentials: 'same-origin', cache: 'no-store' }).catch(function () {});
    }, { passive: true });
  });

  // Fornecedores: ao abrir uma empresa, os contratos dela em outros órgãos são buscados uma vez e entram abaixo dos da prefeitura. O pedido que
  // cai é refeito a cada 2 s, por até 20 s. Se nada volta, a frase diz isso ali mesmo, com o botão que leva à página da empresa, e a busca recomeça sozinha quando a empresa é aberta outra vez.
  function buscarOutros(lugar) {
    var espera = $('.espera', lugar), botao = $('a', lugar), dito = $('.recado-da-busca', lugar);
    if (dito) dito.remove();
    function esperar(sim) { espera.hidden = !sim; botao.hidden = sim; lugar.setAttribute('aria-busy', sim ? 'true' : 'false'); }
    esperar(true);
    return insistir(function (sinal) {
      return fetch(lugar.getAttribute('data-outros') + '&pedaco=1', { credentials: 'same-origin', signal: sinal }).then(function (r) {
        if (!r.ok) throw new Error('resposta ' + r.status);
        return r.text();
      }).then(function (html) {
        var novo = $('.outros-orgaos', new DOMParser().parseFromString(html, 'text/html'));
        if (!novo) throw new Error('sem o pedaco');
        return novo;
      });
    }, 20000).then(function (novo) { lugar.replaceWith(novo); }, function () {
      esperar(false);
      dizerNoLugar(lugar, botao);
      throw new Error('os contratos de outros órgãos não chegaram');
    });
  }
  todos('[data-outros]').forEach(function (lugar) {
    var empresa = lugar.closest('details'), pedido = false;
    empresa.addEventListener('toggle', function () { if (empresa.open && !pedido) { pedido = true; buscarOutros(lugar).catch(function () { pedido = false; }); } });
  });

  // Pergunta sozinha se o sistema já responde, de 3 em 3 segundos no primeiro minuto e de 10 em 10 depois. Quando ele responde, `segue` roda uma vez.
  function quandoResponder(endereco, segue) {
    var inicio = Date.now();
    function outraVez() { setTimeout(perguntar, Date.now() - inicio < 60000 ? 3000 : 10000); }
    function perguntar() {
      var controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 30000);
      fetch(endereco, { credentials: 'same-origin', cache: 'no-store', signal: controle.signal }).then(function (r) { return r.status < 500; }, function () { return false; }).then(function (responde) {
        clearTimeout(corte);
        if (responde) segue(); else outraVez();
      });
    }
    outraVez();
  }

  // O pacote de interface guarda o que a pessoa escreveu antes de cada envio. `caiu` faz o formulário voltar preenchido quando ela o abre outra vez, e por isso quem sai da
  // página que está esperando também acha o texto lá.
  function marcarOEnvio(como) {
    try {
      var envio = JSON.parse(sessionStorage.getItem('ui:envio'));
      if (envio) sessionStorage.setItem('ui:envio', JSON.stringify(Object.assign(envio, como)));
    } catch (erro) { /* o navegador não deixa guardar nada */ }
  }
  // O clique dado com a sessão velha leva 403, e nada é gravado. `entrou` devolve o texto no formulário, como na volta da entrada, por quantas páginas a pessoa passar antes dele.
  // Só quem escreveu recebe: o pacote joga o envio fora quando a pessoa é outra.
  if ($('[data-envio-recusado]')) marcarOEnvio({ entrou: true });

  // O envio que não foi confirmado nem depois das 3 vezes abre a página que mostra o que ficou gravado. Quando o formulário não está nela (o pedido novo abre a lista das compras),
  // a pessoa lê o que aconteceu e onde está o que ela escreveu. O pacote liga depois deste arquivo: se o formulário está na página, ele já o devolveu preenchido, com a frase dele, e o
  // envio não está mais guardado.
  document.addEventListener('ui:pronto', function () { try {
    var semResposta = !$('[data-volta]') && JSON.parse(sessionStorage.getItem('ui:envio'));
    if (semResposta && semResposta.semResposta) {
      var nova = $("#conteudo a[href$='/pedido']");
      marcarOEnvio({ semResposta: false });
      UI.aviso('O sistema não confirmou o seu envio. Veja nesta página se ele foi gravado. Se não foi, o que você escreveu está guardado, e volta quando você abrir '
        + (nova ? nova.textContent.trim() : 'o formulário') + '.', { tipo: 'atencao' });
    }
  } catch (erro) { /* o navegador não deixa guardar nada */ } });

  // O sistema caiu: a página espera e abre o destino quando ele volta. A que guarda um envio (#reenvio) manda de novo o que a pessoa escreveu, com o mesmo número, e o
  // banco grava uma vez só. Depois de 1 minuto, a frase diz que o sistema está fora do ar.
  todos('[data-volta]').forEach(function (bloco) {
    var frase = $('.espera span', bloco), guardado = $('#reenvio', bloco), destino = bloco.getAttribute('data-volta');
    var demora = setTimeout(function () { frase.textContent = bloco.getAttribute('data-fora'); }, 60000);
    marcarOEnvio(bloco.hasAttribute('data-sem-confirmacao') ? { caiu: true, semResposta: true } : { caiu: true });
    quandoResponder(bloco.getAttribute('data-verifica'), function () {
      if (!guardado) { window.trocaSozinha(function () { location.replace(destino); }); return; }      // a troca não passa na frente do clique da pessoa
      clearTimeout(demora);
      frase.textContent = guardado.getAttribute('data-enviando');
      marcarOEnvio({ passou: false });       // continua marcado como caído: só a página do acerto apaga o envio guardado, e qualquer outra resposta devolve o texto ao formulário
      HTMLFormElement.prototype.submit.call(guardado);
    });
    window.addEventListener('pageshow', function (e) { if (e.persisted) location.replace(destino); });      // quem chega aqui pelo Voltar não manda outra vez
  });

  // O formulário que envia sem sair da página (data-ui-envia: os que levam senha ou arquivo) espera do mesmo jeito, com tudo o que a pessoa escreveu ainda nele, e sai de novo
  // sozinho. Enquanto espera, nada muda nele, porque o banco reconhece o envio repetido pelo conteúdo. O campo reenvio diz ao servidor quantas vezes a página já mandou sozinha.
  var quemEnviou = null, sozinho = false;
  document.addEventListener('submit', function (e) {
    quemEnviou = e.submitter;
    var vezes = $('[name=reenvio]', e.target);
    if (vezes && !sozinho) vezes.remove();
  }, true);
  new MutationObserver(function () {
    var faixa = $('[data-ui-do-envio]'), forma = faixa && !faixa.esperando && faixa.closest('[data-sai-sozinho]');
    if (!forma || faixa.textContent.indexOf(forma.getAttribute('data-sai-sozinho')) < 0) return;
    faixa.esperando = true;
    var botao = quemEnviou && quemEnviou.form === forma ? quemEnviou : null, vezes = $('[name=reenvio]', forma), partes = Array.prototype.filter.call(forma.children, function (p) { return p !== faixa; });
    if (!vezes) {
      vezes = forma.appendChild(document.createElement('input'));
      vezes.type = 'hidden';
      vezes.name = 'reenvio';
    }
    vezes.value = Number(vezes.value) + 1;
    partes.forEach(function (p) { p.inert = true; });
    if (botao) UI.prende(botao);
    quandoResponder(seResponde, function () {
      partes.forEach(function (p) { p.inert = false; });
      if (botao) UI.solta(botao);
      sozinho = true;
      forma.requestSubmit(botao);
      sozinho = false;
    });
  }).observe(document.body, { childList: true, subtree: true });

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
