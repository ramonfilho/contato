/* As páginas de uma compra (contato/tela_da_compra.py, tela_do_documento.py e tela_dos_precos.py). Sem este arquivo tudo continua funcionando pelos endereços: ele abre no
   lugar o que o servidor abriria noutra página, mostra a escrita acontecendo e guarda a altura da página de onde a pessoa veio. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // ---- as perguntas que mexem no preço chegam de 12 a 18 segundos depois de o pedido abrir. A página pergunta a cada 3, por até 1 minuto, e depois para. Ninguém espera por elas
  var procuraMedidas = function (f, chegaram) {
    var ate = Date.now() + 60000, daVez = null, vai = function () {
      if (Date.now() >= ate) { return; }
      var pede = new URLSearchParams(), corta = daVez = new AbortController(); pede.set('acao', 'medidas');
      ['token', 'processo'].forEach(function (n) { pede.set(n, f.elements[n].value); });
      var deNovo = function () { if (Date.now() < ate) { setTimeout(vai, 3000); } else { chegaram(''); } };
      setTimeout(function () { corta.abort(); }, 10000);
      fetch(f.action, { method: 'POST', body: pede, credentials: 'same-origin', signal: corta.signal }).then(function (r) {
        if (r.status === 202) { deNovo(); return null; }
        return (r.ok ? r.text() : Promise.resolve('')).then(chegaram);
      }).catch(deNovo);
    };
    // quem envia ou sai da página encerra a procura. Cortada pela troca de página, ela virava erro no Safari
    var para = function () { ate = 0; if (daVez) { daVez.abort(); } };
    f.addEventListener('submit', para); window.addEventListener('pagehide', para);
    setTimeout(vai, 1000);
  };
  // quem confirmou o pedido antes de elas chegarem encontra as perguntas na página da compra, embaixo do que completa o pedido. A frase troca no mesmo lugar, e a página só muda no clique
  var depois = $('form[data-medidas-da-compra]');
  if (depois) {
    procuraMedidas(depois, function (html) {
      var frase = $('[data-estado]', depois), abre = document.createElement('button');
      frase.textContent = html ? 'Falta responder o que muda o preço. ' : '';
      if (!html) { return; }
      abre.type = 'button'; abre.className = 'abre'; abre.textContent = 'Ver as perguntas';
      abre.addEventListener('click', function () { frase.insertAdjacentHTML('beforebegin', html); frase.outerHTML = '<div class="acoes"><button class="br-button primary" type="submit" name="acao" value="precos">Guardar as respostas</button></div>'; $('input[type="text"]', depois).focus(); });
      frase.appendChild(abre);
    });
  }

  // ---- complete o pedido: a soma dos tamanhos ao vivo, e a linha do plano e a dotação que o modelo escolhe sem travar a página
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
    // quem escreve o número da outra linha, ou o código da outra dotação, já escolheu a opção "outra". Sem isto, o que ela escreveu se perdia calado, e valia a sugestão
    completar.addEventListener('input', function (e) {
      var de = /^(plano|dotacao)_outra$/.exec(e.target.name || '');
      if (de && e.target.value.trim()) { $('input[name="' + de[1] + '"][value="outra"]', completar).checked = true; }
    });
    todos('[data-enderecos]', completar).forEach(function (b) { b.hidden = false; });      // sem JavaScript os botões não fazem nada, e ficam escondidos
    completar.addEventListener('click', function (e) {
      var outro = e.target.closest('[data-endereco]'), campo = completar.elements.endereco;
      if (outro) { var antes = campo.value; campo.value = outro.textContent; outro.textContent = antes; campo.focus(); }      // troca os dois, e o de antes continua à mão
    });
    // o que chega depois não mexe no que a pessoa está usando: a parte onde está o mouse ou o cursor, ou a primeira à vista, fica no mesmo lugar da janela
    var estado = $('[data-estado]', completar), frase = document.createElement('span'), rato = null;
    estado.textContent = ''; estado.appendChild(frase);
    var diz = function (texto) { frase.textContent = texto; };
    document.addEventListener('pointermove', function (e) { rato = e.pointerType === 'mouse' ? e.target : null; }, { passive: true });
    var parado = function (muda) {
      var parte = function (el) { return el && el.closest ? el.closest('[data-completar]>[data-assunto],[data-completar]>.acoes') : null; };
      var vista = function (el) { var r = el && el.getBoundingClientRect(); return r && r.bottom > 0 && r.top < innerHeight; };
      var usa = [parte(rato), parte(document.activeElement)].concat(todos('[data-assunto],.acoes', completar)).filter(vista)[0];
      if (!usa) { muda(); return; }
      var nome = usa.getAttribute('data-assunto'), onde = function () { return $(nome ? '[data-assunto="' + nome + '"]' : '.acoes', completar).getBoundingClientRect().top; }, antes = onde();
      var acerta = function () { window.scrollBy({ top: onde() - antes, behavior: 'instant' }); };
      muda(); acerta(); requestAnimationFrame(acerta);      // o interface.js veste os campos novos logo depois, e eles ainda mudam uns pontos
    };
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
      procuraMedidas(completar, function (html) { chegou = html; cabe(); if (chegou) { avisa(); } });
    }
    if (completar.hasAttribute('data-perguntar')) {
      var mexeu = {};
      // quem está escrevendo quando a resposta chega não perde o que escreveu
      ['input', 'change'].forEach(function (quando) {
        completar.addEventListener(quando, function (e) { var f = e.target.closest('[data-assunto]'); if (f) { mexeu[f.getAttribute('data-assunto')] = 1; } });
      });
      diz('O sistema está escrevendo o motivo e comparando o pedido com o plano anual e com as dotações. Você já pode confirmar.');
      // quem confirma antes da resposta espera por ela no mesmo clique, por até 1 segundo, e a compra segue com a linha conferida
      var lendo = true, apertou = null, segue = function () { if (!lendo) { return; } lendo = false; if (apertou) { completar.requestSubmit(apertou); } };
      completar.addEventListener('submit', function (e) {
        if (!lendo) { return; }
        e.preventDefault(); e.stopImmediatePropagation();
        if (!apertou) { setTimeout(segue, 1000); apertou = e.submitter || $('[type="submit"]', completar); diz('Terminando de conferir o plano anual. A página segue sozinha.'); }
      }, true);
      var envio = new URLSearchParams(); envio.set('acao', 'modelo');
      ['token', 'processo'].forEach(function (n) { envio.set(n, completar.elements[n].value); });
      fetch(completar.action, { method: 'POST', body: envio, credentials: 'same-origin' }).then(function (r) { return r.ok ? r.text() : ''; }).then(function (html) {
        var caixa = document.createElement('div'); caixa.innerHTML = html;
        parado(function () {
          todos('[data-assunto]', caixa).forEach(function (novo) {
            var nome = novo.getAttribute('data-assunto'), velho = $('[data-assunto="' + nome + '"]', completar);
            if (velho && !mexeu[nome]) { velho.replaceWith(novo); }
          });
          diz(html ? 'O motivo, a linha do plano e a dotação estão prontos para você conferir.' : '');
        });
      }).catch(function () { diz(''); }).then(segue);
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
  // o envio de dentro de um item leva o filtro junto, e a lista volta como estava
  document.addEventListener('submit', function (e) {
    var filtra = $('[data-so-atencao][aria-pressed=true]');
    if (!filtra || !e.target.closest('.lista-precos') || e.target.elements.atencao) return;
    var campo = document.createElement('input');
    campo.type = 'hidden'; campo.name = 'atencao'; campo.value = '1';
    e.target.appendChild(campo);
  }, true);
  // os preços: cada chamada confere os itens que cabem em 20 segundos, e a seguinte continua de onde ela parou. A chamada que cai é feita de novo, e quem espera não faz nada.
  function preparaOsPrecos(url, diz, fim) {
    var prontos = 0, paradas = 0, quedas = 0;
    (function pede() {
      fetch(url, { credentials: 'same-origin', keepalive: true }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error('sem resposta');
        return r.json();
      }).then(function (d) {
        prontos += d.prontos;
        paradas = d.prontos ? 0 : paradas + 1;
        if (!d.faltam || paradas > 1) { fim(!d.faltam); return; }
        diz(prontos);
        setTimeout(pede, paradas ? 1000 : 0);      // o modelo fora do ar: mais uma chamada, e a página abre com a pesquisa do próprio banco
      }).catch(function () {
        quedas += 1;
        if (quedas > 2) { fim(false); return; }
        diz(0);
        setTimeout(pede, 3000);
      });
    })();
  }
  // a busca do modelo corre enquanto a pessoa confere o pedido. A resposta fica guardada no servidor, e a página não usa nada dela
  var busca = $('[data-adianta]');
  if (busca) { fetch(busca.getAttribute('data-adianta'), { credentials: 'same-origin', keepalive: true }).catch(function () { return null; }); }
  // o que o sistema está fazendo sozinho: a página manda começar o que falta, pergunta o que mudou, e abre de novo quando chega a vez da pessoa
  (function () {
    var caixa = $('[data-acompanha]');
    if (!caixa) return;
    var indo = false, vezes = 0, ultimo = '', saindo = false, daVez = null;
    // quem clicou noutra página não é trazido de volta por esta. A pergunta no ar é encerrada antes: cortada pela troca de página, ela vira erro no Safari
    var para = function () { saindo = true; if (daVez) { daVez.abort(); } };
    window.addEventListener('beforeunload', para); window.addEventListener('pagehide', para);
    // com o JavaScript de pé quem começa é a página, e o botão só aparece se três chamadas não saírem
    var esconde = function () { var f = $('[data-segue]', caixa); if (f) f.hidden = indo || vezes < 3; };
    var comeca = function () {
      var f = $('[data-segue]', caixa);
      if (f && !indo && vezes < 3) {
        indo = true; vezes += 1;
        var envio = new URLSearchParams(); envio.set('pedaco', '1');
        ['token', 'processo', 'acao'].forEach(function (n) { envio.set(n, f.elements[n].value); });
        fetch(f.action, { method: 'POST', body: envio, credentials: 'same-origin', keepalive: true }).catch(function () { return null; }).then(function () { indo = false; esconde(); });
      }
      esconde();
    };
    // quem está escrevendo num campo não perde o que escreveu: a página só abre de novo depois
    var ocupada = function () { var a = document.activeElement; return !!(a && a.matches('input:not([type="hidden"]), textarea, select')) || todos('input:not([type="hidden"]), textarea').some(function (c) { return c.value !== c.defaultValue; }); };
    var pergunta = function () {
      // quem clicou em Trocar o modelo vê a espera no lugar da página: nada anda embaixo dela, e a pergunta volta quando a página voltar
      if (!document.contains(caixa)) { setTimeout(pergunta, 3000); return; }
      var antes = caixa.getAttribute('data-momento');
      daVez = new AbortController();
      fetch(caixa.getAttribute('data-acompanha'), { credentials: 'same-origin', headers: { accept: 'application/json' }, signal: daVez.signal }).then(function (r) {
        if (!r.ok || r.redirected) throw new Error('sem resposta');
        return r.json();
      }).then(function (d) {
        if (!document.contains(caixa)) { setTimeout(pergunta, 3000); return; }
        if ((!d.html || d.momento !== antes) && !ocupada()) { if (!saindo) { location.reload(); } return; }
        if (d.html && d.html !== ultimo) {
          var novo = document.createElement('div'); novo.innerHTML = d.html; ultimo = d.html; novo = novo.firstElementChild;
          caixa.replaceWith(novo); caixa = novo;
        }
        comeca();
        setTimeout(pergunta, 3000);
      }).catch(function () { setTimeout(pergunta, 6000); });
    };
    comeca(); setTimeout(pergunta, 2000);
  })();
  var procura = $('[data-procura-os-precos]'), adianta = $('[data-adianta-os-precos]');
  if (procura) {
    var frase = $('[data-frase]', procura);
    preparaOsPrecos(procura.getAttribute('data-prepara'), function (prontos) {
      frase.textContent = prontos ? frase.getAttribute('data-andou').replace('{n}', prontos) : frase.getAttribute('data-demora');
    }, function () { location.replace(procura.getAttribute('data-procura-os-precos') + location.hash); });
  } else if (adianta) {
    // a compra aberta já deixa os preços prontos, sem espera nem aviso. Depois de prontos, esta aba não pergunta de novo
    var endereco = adianta.getAttribute('data-adianta-os-precos'), jaFoi = false;
    try { jaFoi = sessionStorage.getItem(endereco) === 'prontos'; } catch (e) { jaFoi = false; }
    if (!jaFoi) preparaOsPrecos(endereco, function () {}, function (tudo) { try { if (tudo) sessionStorage.setItem(endereco, 'prontos'); } catch (e) { return; } });
  }

  // ---- a escrita: o relógio anda sozinho, e a página pergunta o que mudou de 2 em 2 segundos
  var painel = $('[data-escrita]');
  if (!painel) return;
  var segundos = Number(painel.getAttribute('data-segundos')) || 0, desde = Date.now() - segundos * 1000, ultima = Number(painel.getAttribute('data-ultima')) || 0;
  var relogio = $('[data-relogio]', painel), conta = $('[data-conta]', painel), progresso = $('progress', painel), demora = $('[data-demora]', painel), falhas = 0;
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
      if (demora) demora.hidden = !d.demora || d.teto;
      painel.querySelectorAll('[data-teto]').forEach(function (e) { e.hidden = !d.teto; });
      painel.querySelectorAll('[data-sem-teto]').forEach(function (e) { e.hidden = d.teto; });
      progresso.max = Math.max(1, d.todas);
      progresso.value = d.prontas;
      // a lista das partes acabou de chegar, ou a escrita terminou: a página abre de novo, inteira, com os botões da hora
      if (d.terminou || !d.partes.every(poe)) return location.reload();
      setTimeout(pergunta, 2000);
    }).catch(function () {
      falhas += 1;                                    // sem internet, ou o sistema voltando: a escrita segue no servidor, e a página só pergunta mais devagar
      setTimeout(pergunta, Math.min(15000, 2000 * falhas));
    });
  }
  setTimeout(pergunta, 1000);
})();
