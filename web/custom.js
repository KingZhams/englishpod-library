/* KJ Desk 工作台自定义脚本补丁（云端构建时会自动内联注入 web/index.html 底部）
 * 常用容器 ID：#topbar, #main, #view-home, #side-nav, #speak-main,
 *   #read-passage-card, #read-side, #view-checkin, #view-settings, #bottomnav, #modal-box
 * 常用全局提示函数：toast(msg, ms)
 * 建议把 DOM 调整放在 DOMContentLoaded 或安全的异步检查中，避免阻塞首屏渲染。
 */
(function () {
  var KEYWORD = '情景对话';
  var PROTECTED_IDS = {
    topbar: 1,
    main: 1,
    'view-home': 1,
    'view-speak': 1,
    'view-read': 1,
    'side-nav': 1,
    'speak-main': 1,
    'read-passage-card': 1,
    'read-side': 1,
    'view-checkin': 1,
    'view-settings': 1,
    bottomnav: 1,
    'modal-mask': 1,
    'modal-box': 1
  };

  function isProtected(el) {
    if (!el || el.nodeType !== 1) return true;
    if (el === document.body || el === document.documentElement) return true;
    if (el.id && PROTECTED_IDS[el.id]) return true;
    return false;
  }

  function isHidden(el) {
    if (!el || el.nodeType !== 1) return true;
    return (
      el.getAttribute('data-kj-hidden-dialogue') === '1' ||
      (el.style && el.style.display === 'none')
    );
  }

  function hideEl(el) {
    if (!el || isProtected(el)) return false;
    if (el.getAttribute('data-kj-hidden-dialogue') === '1' && el.style.display === 'none') {
      return false;
    }
    el.setAttribute('data-kj-hidden-dialogue', '1');
    el.style.setProperty('display', 'none', 'important');
    return true;
  }

  function isActiveItem(el) {
    if (!el || el.nodeType !== 1) return false;
    var cls = typeof el.className === 'string' ? el.className : '';
    return (
      /(^|\s)(active|on|selected|current|is-active)(\s|$)/i.test(cls) ||
      el.getAttribute('aria-selected') === 'true' ||
      el.getAttribute('aria-current') === 'page'
    );
  }

  function activateFallbackSibling(el) {
    var parent = el && el.parentElement;
    if (!parent) return;
    var siblings = parent.children;
    for (var i = 0; i < siblings.length; i++) {
      var sib = siblings[i];
      if (sib === el || isHidden(sib)) continue;
      if ((sib.textContent || '').indexOf(KEYWORD) !== -1) continue;
      if (typeof sib.click === 'function') {
        try {
          sib.click();
        } catch (e) {}
        return;
      }
    }
  }

  function hideLinkedPanel(el) {
    if (!el || el.nodeType !== 1) return;
    var attrs = ['aria-controls', 'data-target', 'data-panel', 'data-view', 'data-tab', 'href'];
    for (var i = 0; i < attrs.length; i++) {
      var val = el.getAttribute(attrs[i]);
      if (!val) continue;
      var id = val.replace(/^#/, '').trim();
      if (!id || PROTECTED_IDS[id]) continue;
      var panel = document.getElementById(id);
      if (panel && !isProtected(panel)) {
        hideEl(panel);
      }
    }
  }

  function findClosestInteractive(el) {
    var cur = el;
    var depth = 0;
    while (cur && !isProtected(cur) && depth < 6) {
      var tag = cur.tagName;
      var cls = typeof cur.className === 'string' ? cur.className : '';
      var hasClick =
        tag === 'BUTTON' ||
        tag === 'A' ||
        cur.getAttribute('role') === 'tab' ||
        cur.getAttribute('role') === 'button' ||
        cur.hasAttribute('onclick') ||
        cur.hasAttribute('data-tab') ||
        cur.hasAttribute('data-mode') ||
        cur.hasAttribute('data-speak') ||
        cur.hasAttribute('data-sub') ||
        /(^|\s)(tab|tab-btn|nav-item|side-item|menu-item|pill|chip|seg-btn|sub-tab|mode-btn|speak-tab)(\s|$)/i.test(cls);
      if (hasClick) {
        var txt = (cur.textContent || '').trim();
        if (txt.length <= 60) return cur;
      }
      cur = cur.parentElement;
      depth++;
    }
    return null;
  }

  function findSectionCard(el) {
    var cur = el;
    var best = null;
    var depth = 0;
    while (cur && !isProtected(cur) && depth < 8) {
      var tag = cur.tagName;
      var cls = typeof cur.className === 'string' ? cur.className : '';
      var id = cur.id || '';

      if (/(dialogue|dialog|scenario|roleplay|scene|convo|chat)/i.test(id + ' ' + cls)) {
        return cur;
      }

      if (
        tag === 'SECTION' ||
        tag === 'ARTICLE' ||
        tag === 'DETAILS' ||
        tag === 'LI' ||
        /(^|\s)(card|panel|box|section|block|tile|item|mode-card|speak-card|feature-card|sub-card)(\s|$)/i.test(cls) ||
        /(card|panel|section|block)/i.test(cls)
      ) {
        var childCards = cur.querySelectorAll('.card, .panel, section, article');
        var navBtns = cur.querySelectorAll('button, [role="tab"]');
        if (childCards.length <= 2 && navBtns.length <= 6) {
          best = cur;
          break;
        }
      }
      cur = cur.parentElement;
      depth++;
    }
    return best;
  }

  function hideDialogueNodes() {
    if (!document.body || !document.createTreeWalker) return;

    var named = document.querySelectorAll(
      '[id*="dialogue" i], [id*="scenario" i], [id*="roleplay" i], [data-mode*="dialogue" i], [data-tab*="dialogue" i], [data-sub*="dialogue" i], [data-mode*="scenario" i], [data-tab*="scenario" i], [data-mode*="roleplay" i]'
    );
    for (var n = 0; n < named.length; n++) {
      var node = named[n];
      if (isProtected(node)) continue;
      var wasActive = isActiveItem(node);
      hideLinkedPanel(node);
      hideEl(node);
      if (wasActive) activateFallbackSibling(node);
    }

    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
    var hits = [];
    var t;
    while ((t = walker.nextNode())) {
      if (!t.nodeValue || t.nodeValue.indexOf(KEYWORD) === -1) continue;
      var p = t.parentElement;
      if (!p) continue;
      var pTag = p.tagName;
      if (pTag === 'SCRIPT' || pTag === 'STYLE' || pTag === 'NOSCRIPT' || pTag === 'TEXTAREA') continue;
      if ((t.nodeValue || '').trim().length > 40) continue;
      hits.push(p);
    }

    for (var i = 0; i < hits.length; i++) {
      var el = hits[i];
      if (!el || !el.isConnected) continue;

      var interactive = findClosestInteractive(el);
      if (interactive) {
        var active = isActiveItem(interactive);
        hideLinkedPanel(interactive);
        hideEl(interactive);
        if (active) activateFallbackSibling(interactive);
        continue;
      }

      var card = findSectionCard(el);
      if (card) {
        hideEl(card);
        continue;
      }

      var fallback = el;
      if (
        fallback.parentElement &&
        !isProtected(fallback.parentElement) &&
        (fallback.parentElement.textContent || '').trim().length <= 50
      ) {
        fallback = fallback.parentElement;
      }
      hideEl(fallback);
    }
  }

  var timer = null;
  function scheduleClean() {
    if (timer) return;
    timer = setTimeout(function () {
      timer = null;
      hideDialogueNodes();
    }, 30);
  }

  function init() {
    hideDialogueNodes();
    setTimeout(hideDialogueNodes, 120);
    setTimeout(hideDialogueNodes, 500);
    setTimeout(hideDialogueNodes, 1500);

    document.addEventListener(
      'click',
      function () {
        scheduleClean();
        setTimeout(hideDialogueNodes, 120);
      },
      true
    );

    if (typeof MutationObserver !== 'undefined' && document.body) {
      var observer = new MutationObserver(function (mutations) {
        for (var i = 0; i < mutations.length; i++) {
          var m = mutations[i];
          if (m.type === 'childList') {
            scheduleClean();
            return;
          }
          if (m.type === 'attributes' && m.target && m.target.getAttribute('data-kj-hidden-dialogue') !== '1') {
            scheduleClean();
            return;
          }
        }
      });
      observer.observe(document.body, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['class', 'style', 'hidden']
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

/* ==================== 首页「今日格言」扩充词库补丁 ==================== */
(function () {
  var QUOTES = [
    { en: 'Small daily improvements over time lead to stunning results.', cn: '日复一日的微小进步，终将带来惊人的成果。', by: 'Robin Sharma' },
    { en: 'Clarity comes from engagement, not thought.', cn: '清晰来自投入行动，而非空想。', by: 'Marie Forleo' },
    { en: 'We are what we repeatedly do. Excellence, then, is not an act, but a habit.', cn: '我们反复做的事造就了我们。因此，卓越不是一种行为，而是一种习惯。', by: 'Will Durant' },
    { en: 'The limits of my language mean the limits of my world.', cn: '我的语言的界限，意味着我的世界的界限。', by: 'Ludwig Wittgenstein' },
    { en: 'How we spend our days is, of course, how we spend our lives.', cn: '我们如何度过每一天，就是我们如何度过一生。', by: 'Annie Dillard' },
    { en: 'Discipline is choosing between what you want now and what you want most.', cn: '自律，是在眼下想要和最想要之间做出选择。', by: 'Abraham Lincoln' },
    { en: 'Do something today that your future self will thank you for.', cn: '今天做一件让未来的自己感谢的事。', by: 'Sean Patrick Flanery' },
    { en: 'A different language is a different vision of life.', cn: '一门不同的语言，就是一种看待人生的新视角。', by: 'Federico Fellini' },
    { en: 'Action is the foundational key to all success.', cn: '行动是一切成功的基石。', by: 'Pablo Picasso' },
    { en: 'It does not matter how slowly you go as long as you do not stop.', cn: '只要不停下脚步，走得多慢都没有关系。', by: 'Confucius' },
    { en: 'Simplicity is the ultimate sophistication.', cn: '至繁归于至简。', by: 'Leonardo da Vinci' },
    { en: 'What you do every day matters more than what you do once in a while.', cn: '每天坚持做的事，比偶尔做一次的事更重要。', by: 'Gretchen Rubin' },
    { en: 'Start where you are. Use what you have. Do what you can.', cn: '从你所在之处开始，善用你所拥有的，尽你所能去做。', by: 'Arthur Ashe' },
    { en: 'The secret of getting ahead is getting started.', cn: '领先一步的秘诀，就是立刻开始。', by: 'Mark Twain' },
    { en: 'Luck is what happens when preparation meets opportunity.', cn: '所谓运气，就是准备充分时恰好遇上机会。', by: 'Seneca' },
    { en: 'Stay hungry, stay foolish.', cn: '求知若饥，虚心若愚。', by: 'Steve Jobs' },
    { en: 'Energy flows where attention goes.', cn: '注意力投向哪里，能量就流向哪里。', by: 'Tony Robbins' },
    { en: 'Done is better than perfect.', cn: '完成比完美更重要。', by: 'Sheryl Sandberg' },
    { en: 'One language sets you in a corridor for life. Two languages open every door along the way.', cn: '一门语言为你铺就人生走廊，两门语言为你推开沿途的每一扇门。', by: 'Frank Smith' },
    { en: 'Success is the sum of small efforts, repeated day in and day out.', cn: '成功是日复一日微小努力的总和。', by: 'Robert Collier' },
    { en: 'Knowledge speaks, but wisdom listens.', cn: '知识善于言说，智慧善于倾听。', by: 'Jimi Hendrix' },
    { en: 'You do not rise to the level of your goals. You fall to the level of your systems.', cn: '你不会凭空达到目标的高度，而是会落到自己日常系统的水平。', by: 'James Clear' },
    { en: 'The best time to plant a tree was 20 years ago. The second best time is now.', cn: '种一棵树最好的时间是二十年前，其次是现在。', by: 'Proverb' },
    { en: 'Patience is bitter, but its fruit is sweet.', cn: '耐心虽苦，其果却甜。', by: 'Jean-Jacques Rousseau' },
    { en: 'Make each day your masterpiece.', cn: '把每一天都过成你的杰作。', by: 'John Wooden' },
    { en: 'Courage doesn’t always roar. Sometimes courage is the quiet voice saying, I will try again tomorrow.', cn: '勇气并非总是震耳欲聋，有时它只是轻声告诉自己：明天再试一次。', by: 'Mary Anne Radmacher' },
    { en: 'Focus on being productive instead of busy.', cn: '专注于高效产出，而不是盲目忙碌。', by: 'Tim Ferriss' },
    { en: 'Reading is to the mind what exercise is to the body.', cn: '阅读之于心灵，犹如运动之于身体。', by: 'Joseph Addison' },
    { en: 'Well begun is half done.', cn: '良好的开端是成功的一半。', by: 'Aristotle' },
    { en: 'Great things are done by a series of small things brought together.', cn: '伟大的成就，都是由一系列微小的事情汇聚而成。', by: 'Vincent van Gogh' },
    { en: 'To have another language is to possess a second soul.', cn: '掌握另一门语言，就如同拥有第二个灵魂。', by: 'Charlemagne' },
    { en: 'Keep your face always toward the sunshine—and shadows will fall behind you.', cn: '永远面朝阳光，阴影自会落在身后。', by: 'Walt Whitman' },
    { en: 'Consistency beats intensity.', cn: '细水长流的坚持，胜过一时兴起的猛冲。', by: 'Bruce Lee' },
    { en: 'Every expert was once a beginner.', cn: '每一位高手，都曾是初学者。', by: 'Helen Hayes' },
    { en: 'Little by little, a little becomes a lot.', cn: '点滴积累，终成江海。', by: 'Tanzanian Proverb' },
    { en: 'Quiet the mind, and the soul will speak.', cn: '让心静下来，灵魂自会发声。', by: 'Ma Jaya Sati Bhagavati' }
  ];

  var STORAGE_KEY = 'kj_custom_quote_state_v1';

  function todayStr() {
    var d = new Date();
    var m = String(d.getMonth() + 1);
    var day = String(d.getDate());
    return d.getFullYear() + '-' + (m.length < 2 ? '0' + m : m) + '-' + (day.length < 2 ? '0' + day : day);
  }

  function defaultIdxForToday() {
    var s = todayStr();
    var hash = 0;
    for (var i = 0; i < s.length; i++) {
      hash = (hash * 31 + s.charCodeAt(i)) % 1000003;
    }
    return hash % QUOTES.length;
  }

  function getCurrentIdx() {
    try {
      var raw = sessionStorage.getItem(STORAGE_KEY);
      if (raw) {
        var st = JSON.parse(raw);
        if (st && st.day === todayStr() && typeof st.idx === 'number' && st.idx >= 0 && st.idx < QUOTES.length) {
          return st.idx;
        }
      }
    } catch (e) {}
    return defaultIdxForToday();
  }

  function setCurrentIdx(idx) {
    var next = ((idx % QUOTES.length) + QUOTES.length) % QUOTES.length;
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ day: todayStr(), idx: next }));
    } catch (e) {}
    return next;
  }

  function findQuoteCard() {
    var root = document.getElementById('view-home') || document.getElementById('main') || document.body;
    if (!root || !document.createTreeWalker) return null;

    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var labelEl = null;
    var node;
    while ((node = walker.nextNode())) {
      var val = (node.nodeValue || '').trim();
      if (!val || val.indexOf('今日格言') === -1 || val.length > 24) continue;
      var p = node.parentElement;
      if (!p) continue;
      var tag = p.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;
      labelEl = p;
      break;
    }
    if (!labelEl) return null;

    var cur = labelEl;
    var card = null;
    var depth = 0;
    while (cur && cur !== root && cur !== document.body && depth < 6) {
      var cls = typeof cur.className === 'string' ? cur.className : '';
      var id = cur.id || '';
      if (
        /(quote|motto)/i.test(id + ' ' + cls) ||
        /(^|\s)(card|hm-card|panel|box|banner|hero-quote|quote-box|motto-box)(\s|$)/i.test(cls) ||
        cur.tagName === 'SECTION' ||
        cur.tagName === 'ARTICLE'
      ) {
        card = cur;
        break;
      }
      cur = cur.parentElement;
      depth++;
    }
    if (!card) card = labelEl.parentElement;
    if (!card || card === root || card === document.body) return null;
    return { card: card, labelEl: labelEl };
  }

  function renderQuoteIntoCard(card, labelEl, idx) {
    var q = QUOTES[idx];
    if (!q || !card) return;

    // 优先匹配已有的语义化子元素，完全保留原卡片样式
    var enEl = card.querySelector(
      '[id*="quote-en" i], [id*="motto-en" i], [class*="quote-en" i], [class*="motto-en" i], .hm-q-en, .q-en, blockquote, .quote-text, .motto-text'
    );
    var cnEl = card.querySelector(
      '[id*="quote-cn" i], [id*="quote-zh" i], [id*="motto-cn" i], [class*="quote-cn" i], [class*="motto-cn" i], .hm-q-cn, .q-cn, .quote-cn, .motto-cn'
    );
    var byEl = card.querySelector(
      '[id*="quote-by" i], [id*="quote-author" i], [id*="motto-by" i], [class*="quote-by" i], [class*="quote-author" i], .hm-q-by, .q-by, .author, cite'
    );

    if (enEl && cnEl) {
      enEl.textContent = q.en;
      cnEl.textContent = byEl ? q.cn : q.cn + '  — ' + q.by;
      if (byEl) byEl.textContent = '— ' + q.by;
    } else if (enEl && byEl) {
      enEl.innerHTML =
        '<div>' + q.en + '</div>' +
        '<div style="font-size:12.5px;opacity:.78;margin-top:4px;font-family:inherit;font-style:normal">' + q.cn + '</div>';
      byEl.textContent = '— ' + q.by;
    } else {
      // 通用结构回退：扫描卡片内除标题与按钮外的文字块
      var blocks = [];
      var candidates = card.querySelectorAll('blockquote, p, div, span');
      for (var i = 0; i < candidates.length; i++) {
        var el = candidates[i];
        if (el === labelEl || el.contains(labelEl) || labelEl.contains(el)) continue;
        if (el.closest('button') || el.querySelector('button')) continue;
        if (el.getAttribute('data-kj-quote-btn') === '1') continue;
        if (el.children.length > 0 && el.tagName !== 'BLOCKQUOTE') continue;
        var t = (el.textContent || '').trim();
        if (!t || t.indexOf('今日格言') !== -1) continue;
        blocks.push(el);
      }

      if (blocks.length >= 3) {
        blocks[0].textContent = q.en;
        blocks[1].textContent = q.cn;
        blocks[2].textContent = '— ' + q.by;
      } else if (blocks.length === 2) {
        var secondTxt = (blocks[1].textContent || '').trim();
        if (/^[—\-·]/.test(secondTxt) && secondTxt.length <= 36) {
          blocks[0].textContent = q.en + '\n' + q.cn;
          blocks[0].style.whiteSpace = 'pre-line';
          blocks[1].textContent = '— ' + q.by;
        } else {
          blocks[0].textContent = q.en;
          blocks[1].textContent = q.cn + '  — ' + q.by;
        }
      } else if (blocks.length === 1) {
        blocks[0].innerHTML =
          '<div style="font-family:var(--font-en,Georgia,serif);line-height:1.55">' + q.en + '</div>' +
          '<div style="font-size:12.5px;color:var(--text-2,#666);margin-top:4px;line-height:1.5">' + q.cn + '</div>' +
          '<div style="font-size:11.5px;color:var(--text-3,#999);margin-top:4px">— ' + q.by + '</div>';
      }
    }

    card.setAttribute('data-kj-quote-idx', String(idx));
  }

  function wireSwitchButton(card, labelEl) {
    if (card.getAttribute('data-kj-quote-wired') === '1') return;
    card.setAttribute('data-kj-quote-wired', '1');

    function switchNext(e) {
      if (e) {
        e.preventDefault();
        e.stopImmediatePropagation();
      }
      var cur = getCurrentIdx();
      var next = setCurrentIdx(cur + 1);
      renderQuoteIntoCard(card, labelEl, next);
    }

    // 优先接管卡片内已有的「换一句 / 刷新」按钮
    var btns = card.querySelectorAll('button, a, [role="button"]');
    var existingBtn = null;
    for (var i = 0; i < btns.length; i++) {
      var txt = ((btns[i].textContent || '') + ' ' + (btns[i].getAttribute('title') || '')).trim();
      if (/换一句|换一条|下一句|刷新|切换/.test(txt)) {
        existingBtn = btns[i];
        break;
      }
    }

    if (existingBtn) {
      existingBtn.addEventListener('click', switchNext, true);
      return;
    }

    // 若原卡片没有切换按钮，在标题行右侧补一个轻量「换一句」按钮
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = '换一句';
    btn.setAttribute('data-kj-quote-btn', '1');
    btn.style.cssText =
      'margin-left:auto;border:1px solid var(--line,rgba(0,0,0,.14));background:transparent;' +
      'color:var(--text-3,#7a746b);border-radius:999px;padding:2px 9px;font-size:11.5px;' +
      'line-height:1.5;cursor:pointer;flex:none;';
    btn.addEventListener('click', switchNext);

    var headerRow = labelEl.parentElement;
    if (headerRow && headerRow !== card && headerRow.children.length <= 4) {
      headerRow.style.display = 'flex';
      headerRow.style.alignItems = 'center';
      headerRow.style.gap = '8px';
      headerRow.appendChild(btn);
    } else if (labelEl.tagName === 'H3' || labelEl.tagName === 'H4' || labelEl.tagName === 'DIV') {
      labelEl.style.display = 'flex';
      labelEl.style.alignItems = 'center';
      labelEl.style.gap = '8px';
      labelEl.appendChild(btn);
    } else {
      card.appendChild(btn);
    }
  }

  function applyHomeQuotes() {
    var found = findQuoteCard();
    if (!found) return;
    wireSwitchButton(found.card, found.labelEl);
    var idx = getCurrentIdx();
    if (found.card.getAttribute('data-kj-quote-idx') !== String(idx)) {
      renderQuoteIntoCard(found.card, found.labelEl, idx);
    }
  }

  var qTimer = null;
  function scheduleQuoteApply() {
    if (qTimer) return;
    qTimer = setTimeout(function () {
      qTimer = null;
      applyHomeQuotes();
    }, 60);
  }

  function initQuotes() {
    applyHomeQuotes();
    setTimeout(applyHomeQuotes, 150);
    setTimeout(applyHomeQuotes, 600);
    setTimeout(applyHomeQuotes, 1500);

    document.addEventListener('click', scheduleQuoteApply, true);

    if (typeof MutationObserver !== 'undefined' && document.body) {
      var obs = new MutationObserver(function () {
        scheduleQuoteApply();
      });
      obs.observe(document.body, { childList: true, subtree: true });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initQuotes);
  } else {
    initQuotes();
  }
})();
