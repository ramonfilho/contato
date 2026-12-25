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
      var certo = c.value !== '' || form.elements.papel.value !== c.getAttribute('data-exigida-por');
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

  // Compras parecidas de outros órgãos: a página já está na tela, e a busca de fora entra no lugar da mensagem de espera. Os cartões só aparecem quando a ordem
  // deles está decidida (conferirDocumentos), e a mensagem fica até lá.
  function procurarDeFora(form) {
    var espera = $('.espera', form), botao = $('button', form), aviso = $('.br-message', form), inicio = Date.now();
    if (aviso) aviso.remove();
    var parar = espera ? contarFrases($('span', espera), espera) : function () {};
    if (espera) espera.hidden = false;
    if (botao) botao.hidden = true;
    form.setAttribute('aria-busy', 'true');
    var dados = new URLSearchParams(new FormData(form));
    dados.append('pedaco', '1');
    fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error('resposta ' + r.status);
      return r.text();
    }).then(function (html) {
      var novo = new DOMParser().parseFromString(html, 'text/html').getElementById('de-fora');
      if (!novo) throw new Error('sem o pedaco');
      conferirDocumentos(novo, inicio, function () {
        parar();
        trocarNoLugar(form, novo);
        ligarDeFora(novo);
      });
    }).catch(function () {
      parar();
      form.removeAttribute('aria-busy');
      if (espera) espera.hidden = true;
      if (botao) botao.hidden = false;
    });
  }
  // O pedaço que chega empurra o que está abaixo dele. Se o mouse ou o foco está ali, a página rola o mesmo tanto, e o que a pessoa ia clicar continua debaixo
  // do mouse.
  function trocarNoLugar(velho, novo) {
    var abaixo = [], foco = document.activeElement;
    for (var e = velho.nextElementSibling; e; e = e.nextElementSibling) abaixo.push(e);
    var usado = abaixo.filter(function (e) { return e.matches(':hover') || e.contains(foco); })[0], antes = usado && usado.getBoundingClientRect().top;
    velho.replaceWith(novo);
    if (usado) window.scrollBy({ top: usado.getBoundingClientRect().top - antes, behavior: 'instant' });
  }
  function ligarDeFora(form) {
    if (!form || !form.matches('form[data-de-fora]')) return;
    form.addEventListener('submit', function (e) { e.preventDefault(); procurarDeFora(form); });
    if (form.getAttribute('data-de-fora') === 'ja') procurarDeFora(form);
  }
  ligarDeFora($('#de-fora'));

  // Compras de outros órgãos: o sistema abre o documento de até 10 delas, uma de cada vez, e a página pergunta o que já se sabe. Quando `mostrar` vem, os cartões
  // ainda não estão na tela: eles aparecem assim que se acha a primeira igual que tem o documento, ou aos 20 s, com as que têm na frente, depois as que ainda
  // podem ter. Dali em diante só muda a etiqueta de cada cartão. O que se acha depois entre as escondidas é oferecido, e só entra na lista quando a pessoa pede.
  // Nem aí sai a compra que ela marcou.
  function conferirDocumentos(raiz, inicio, mostrar) {
    var form = $('form[data-conferir]', raiz);
    if (!form) { if (mostrar) mostrar(); return; }
    var lista = $('.compras-parecidas', raiz), etiquetas = todos('[data-documento]', raiz), sinal = $('[data-sinal]', raiz), cartoes = lista ? todos('.compra', lista) : [];
    var quantas = cartoes.filter(function (c) { return !c.hidden; }).length, vez = 0, daPessoa = !form.hasAttribute('data-arruma'), teto = null;
    inicio = inicio || Date.now();
    function tem(cartao) { return $('[data-documento]', cartao).getAttribute('data-tem'); }
    function semSaber(cartao) { return !tem(cartao); }
    function relacao(cartao) { return cartao.getAttribute('data-relacao'); }
    function serve(cartao) { return tem(cartao) === 'sim' && relacao(cartao) !== 'nenhuma'; }
    function lugar(cartao) {
      return relacao(cartao) === 'nenhuma' ? 9 : (tem(cartao) === 'sim' ? 0 : tem(cartao) === 'nao' ? 6 : tem(cartao) ? 4 : 2) + (relacao(cartao) === 'parecida' ? 1 : 0);
    }
    // quantas das escondidas têm o documento e cabem no lugar de uma que não tem, sem tirar a que a pessoa marcou
    function paraOferecer() {
      var saem = cartoes.filter(function (c) { return !c.hidden && !serve(c) && !(daPessoa && $('input', c).checked); });
      return Math.min(saem.length, cartoes.filter(function (c) { return c.hidden && serve(c); }).length);
    }
    // nada do que falta saber tira a primeira do lugar: já há uma igual que tem o documento, ou uma parecida e nenhuma igual por conferir. A que não tem relação
    // com o pedido fica sempre no fim, e por isso não segura ninguém
    function decidida() {
      var servem = cartoes.filter(serve), faltam = cartoes.filter(function (c) { return semSaber(c) && relacao(c) !== 'nenhuma'; });
      return !faltam.length || servem.some(function (c) { return relacao(c) !== 'parecida'; }) || (servem.length > 0 && !faltam.some(function (c) { return relacao(c) === 'igual'; }));
    }
    function arrumar() {
      var marcada = $('input:checked', lista), dela = daPessoa && marcada ? marcada.closest('.compra') : null;
      var ordem = cartoes.slice().sort(function (a, b) { return lugar(a) - lugar(b) || cartoes.indexOf(a) - cartoes.indexOf(b); }), vistas = ordem.slice(0, quantas);
      if (dela && vistas.indexOf(dela) < 0) vistas[quantas - 1] = dela;
      vistas.concat(ordem.filter(function (c) { return vistas.indexOf(c) < 0; })).forEach(function (c) { c.hidden = vistas.indexOf(c) < 0; lista.appendChild(c); });
      $('input[name="vistas"]', raiz).value = vistas.map(function (c) { return $('input', c).value; }).join(' ');
      if (daPessoa) return;
      var melhor = vistas.filter(function (c) { return relacao(c) === 'igual' && tem(c) !== 'nao'; })[0];
      if (melhor) $('input', melhor).checked = true;
      else if (marcada) marcada.checked = false;
      $('input[name="sugerida"]', raiz).value = melhor ? $('input', melhor).value : '';
    }
    function pintar(acabou) {
      etiquetas.forEach(function (p) {
        var agora = p.getAttribute('data-tem') || (acabou ? 'falhou' : 'vendo');
        todos('[data-quando]', p).forEach(function (e) { e.hidden = e.getAttribute('data-quando') !== agora; });
      });
      if (!sinal) return;
      var achadas = paraOferecer(), vistas = cartoes.filter(function (c) { return !c.hidden; });
      var qual = achadas ? 'achou' : !acabou ? 'conferindo' : vistas.every(function (c) { return tem(c) === 'nao'; }) ? 'nenhuma' : '';
      todos('[data-quando]', sinal).forEach(function (e) { e.hidden = e.getAttribute('data-quando') !== qual; });
      if (achadas) $('[data-quantas]', sinal).textContent = sinal.getAttribute(achadas > 1 ? 'data-varias' : 'data-uma').replace('{n}', achadas);
    }
    // depois que os cartões aparecem, falta saber dos que estão à vista e, até haver uma para cada lugar, dos escondidos
    function falta() {
      if (!lista) return etiquetas.some(function (p) { return !p.getAttribute('data-tem'); });
      return cartoes.some(function (c) { return !c.hidden && semSaber(c); }) || (cartoes.filter(serve).length < quantas && cartoes.some(semSaber));
    }
    function aparecer() {
      if (!mostrar) return;
      clearTimeout(teto);
      if (lista) arrumar();
      var entra = mostrar;
      mostrar = null;
      pintar(!falta());
      entra();
    }
    function seguir() {
      if (mostrar && (!lista || decidida())) aparecer();
      var acabou = Date.now() - inicio > 150000 || !falta();
      pintar(acabou);
      if (!acabou) setTimeout(perguntar, mostrar ? 2000 : 3000);
    }
    function perguntar() {
      if (!mostrar && !form.isConnected) return;
      var dados = new URLSearchParams(new FormData(form)), controle = new AbortController(), corte = setTimeout(function () { controle.abort(); }, 8000);
      dados.append('vez', String(vez++));
      fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin', signal: controle.signal }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error('resposta ' + r.status);
        return r.json();
      }).then(function (sabidas) {
        etiquetas.forEach(function (p) {
          var chave = p.getAttribute('data-documento');
          // null: o portal não deixou abrir esta compra, e não se vai saber agora
          if (Object.prototype.hasOwnProperty.call(sabidas, chave)) p.setAttribute('data-tem', sabidas[chave] === null ? 'falhou' : sabidas[chave] ? 'sim' : 'nao');
        });
      }).catch(function () {}).then(function () { clearTimeout(corte); seguir(); });
    }
    if (lista) {
      // o clique na compra que já vem marcada não muda nada na opção, mas é escolha da pessoa como qualquer outro
      ['click', 'change'].forEach(function (qual) { lista.addEventListener(qual, function (e) { if (e.target.closest('.compra')) daPessoa = true; }); });
      $('[data-mostrar]', sinal).addEventListener('click', function () {
        var antes = cartoes.filter(function (c) { return !c.hidden; });
        arrumar();
        pintar(Date.now() - inicio > 150000 || !falta());
        $('input', cartoes.filter(function (c) { return !c.hidden && antes.indexOf(c) < 0; })[0]).focus();
      });
    }
    if (mostrar) teto = setTimeout(aparecer, Math.max(0, 20000 - (Date.now() - inicio)));
    seguir();
  }
  todos('form[data-conferir]').forEach(function (form) { conferirDocumentos(form.parentNode); });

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
      if (pagina) ligarDeFora($('#de-fora'));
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
