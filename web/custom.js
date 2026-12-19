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

/* ==================== 首页「今日格言」扩充词库补丁（共 60 句双语格言） ==================== */
(function () {
  var QUOTES = [
    { en: 'Small daily improvements over time lead to stunning results.', cn: '日复一日的微小进步，终将带来惊人的成果。', by: 'Robin Sharma' },
    { en: 'Clarity comes from engagement, not thought.', cn: '清晰来自投入行动，而非空想。', by: 'Marie Forleo' },
    { en: 'We are what we repeatedly do. Excellence, then, is not an act, but a habit.', cn: '我们反复做的事造就了我们；卓越不是一次行为，而是一种习惯。', by: 'Will Durant' },
    { en: 'The limits of my language mean the limits of my world.', cn: '我的语言的界限，就是我的世界的界限。', by: 'Ludwig Wittgenstein' },
    { en: 'How we spend our days is, of course, how we spend our lives.', cn: '我们如何度过每一天，就是我们如何度过一生。', by: 'Annie Dillard' },
    { en: 'Discipline is choosing between what you want now and what you want most.', cn: '自律，是在眼下想要和最想要之间做出选择。', by: 'Abraham Lincoln' },
    { en: 'Do something today that your future self will thank you for.', cn: '今天做一件让未来的自己感谢的事。', by: 'Sean Patrick Flanery' },
    { en: 'A different language is a different vision of life.', cn: '多一门语言，就多一种看待世界的方式。', by: 'Federico Fellini' },
    { en: 'Action is the foundational key to all success.', cn: '行动是一切成功的基石。', by: 'Pablo Picasso' },
    { en: 'It does not matter how slowly you go as long as you do not stop.', cn: '只要不停下脚步，走得慢一点也无妨。', by: 'Confucius' },
    { en: 'Simplicity is the ultimate sophistication.', cn: '至繁归于至简。', by: 'Leonardo da Vinci' },
    { en: 'What you do every day matters more than what you do once in a while.', cn: '每天坚持做的事，比偶尔做一次的事更重要。', by: 'Gretchen Rubin' },
    { en: 'Start where you are. Use what you have. Do what you can.', cn: '从你所在之处出发，善用手头所有，竭尽所能。', by: 'Arthur Ashe' },
    { en: 'The secret of getting ahead is getting started.', cn: '领先一步的秘诀，就是立刻开始。', by: 'Mark Twain' },
    { en: 'Luck is what happens when preparation meets opportunity.', cn: '所谓运气，不过是充分准备与机会相遇的瞬间。', by: 'Seneca' },
    { en: 'Stay hungry, stay foolish.', cn: '求知若饥，虚心若愚。', by: 'Steve Jobs' },
    { en: 'Energy flows where attention goes.', cn: '注意力投向哪里，能量就流向哪里。', by: 'Tony Robbins' },
    { en: 'Done is better than perfect.', cn: '完成比完美更重要。', by: 'Sheryl Sandberg' },
    { en: 'One language sets you in a corridor for life. Two languages open every door along the way.', cn: '一门语言为你铺就人生长廊，两门语言为你推开沿途的每一扇门。', by: 'Frank Smith' },
    { en: 'Success is the sum of small efforts, repeated day in and day out.', cn: '成功，就是日复一日微小努力的累积。', by: 'Robert Collier' },
    { en: 'Knowledge speaks, but wisdom listens.', cn: '知识善于言说，智慧善于倾听。', by: 'Jimi Hendrix' },
    { en: 'You do not rise to the level of your goals. You fall to the level of your systems.', cn: '你不会凭空达到目标的高度，而是会落到日常系统的水平。', by: 'James Clear' },
    { en: 'The best time to plant a tree was 20 years ago. The second best time is now.', cn: '种一棵树最好的时间是二十年前，其次是现在。', by: 'Proverb' },
    { en: 'Patience is bitter, but its fruit is sweet.', cn: '耐心虽苦，其果却甜。', by: 'Jean-Jacques Rousseau' },
    { en: 'Make each day your masterpiece.', cn: '把每一天，都当作自己的代表作来过。', by: 'John Wooden' },
    { en: 'Courage doesn’t always roar. Sometimes courage is the quiet voice saying, I will try again tomorrow.', cn: '勇气并非总是震耳欲聋，有时只是轻声告诉自己：明天再试一次。', by: 'Mary Anne Radmacher' },
    { en: 'Focus on being productive instead of busy.', cn: '专注于高效产出，而不是盲目忙碌。', by: 'Tim Ferriss' },
    { en: 'Reading is to the mind what exercise is to the body.', cn: '阅读之于心灵，犹如运动之于身体。', by: 'Joseph Addison' },
    { en: 'Well begun is half done.', cn: '良好的开端是成功的一半。', by: 'Aristotle' },
    { en: 'Great things are done by a series of small things brought together.', cn: '伟大的成就，都是由一系列微小的事情汇聚而成。', by: 'Vincent van Gogh' },
    { en: 'To have another language is to possess a second soul.', cn: '掌握另一门语言，就如同拥有第二个灵魂。', by: 'Charlemagne' },
    { en: 'Keep your face always toward the sunshine—and shadows will fall behind you.', cn: '永远面朝阳光，阴影自会落在身后。', by: 'Walt Whitman' },
    { en: 'Consistency beats intensity.', cn: '细水长流的坚持，胜过一时兴起的猛冲。', by: 'Bruce Lee' },
    { en: 'Every expert was once a beginner.', cn: '每一位高手，都曾是初学者。', by: 'Helen Hayes' },
    { en: 'Little by little, a little becomes a lot.', cn: '点滴积累，终成江海。', by: 'Tanzanian Proverb' },
    { en: 'Quiet the mind, and the soul will speak.', cn: '让心静下来，灵魂自会发声。', by: 'Ma Jaya Sati Bhagavati' },
    { en: 'He who knows no foreign languages knows nothing of his own.', cn: '不懂外语的人，也无法真正理解自己的母语。', by: 'Goethe' },
    { en: 'Language is the road map of a culture.', cn: '语言是一门文化的路线图。', by: 'Rita Mae Brown' },
    { en: 'Great works are performed not by strength, but by perseverance.', cn: '伟大的成就并非靠一时蛮力，而是靠持之以恒。', by: 'Samuel Johnson' },
    { en: 'An investment in knowledge pays the best interest.', cn: '对知识的投资，总能带来最丰厚的回报。', by: 'Benjamin Franklin' },
    { en: 'Learning never exhausts the mind.', cn: '学习永远不会让心智枯竭。', by: 'Leonardo da Vinci' },
    { en: 'Reading maketh a full man; conference a ready man; and writing an exact man.', cn: '读书使人充实，讨论使人机智，写作使人准确。', by: 'Francis Bacon' },
    { en: 'Every artist was first an amateur.', cn: '每一位大师，最初都曾是门外汉。', by: 'Ralph Waldo Emerson' },
    { en: 'Do what you can, with what you have, where you are.', cn: '立足当下，用你所拥有的，做你力所能及的事。', by: 'Theodore Roosevelt' },
    { en: 'It always seems impossible until it is done.', cn: '事情做成之前，看起来总是遥不可及。', by: 'Nelson Mandela' },
    { en: 'Nothing will work unless you do.', cn: '除非你付诸行动，否则一切都不会奏效。', by: 'Maya Angelou' },
    { en: 'Nothing in life is to be feared, it is only to be understood.', cn: '生活中没有什么值得畏惧，只需要去理解。', by: 'Marie Curie' },
    { en: 'A goal without a plan is just a wish.', cn: '没有计划的目标，不过是一个愿望。', by: 'Antoine de Saint-Exupéry' },
    { en: 'Clarity about what matters provides clarity about what does not.', cn: '想清楚什么最重要，自然就看清了什么不必在意。', by: 'Cal Newport' },
    { en: 'First say to yourself what you would be; and then do what you have to do.', cn: '先告诉自己你想成为什么样的人，然后去做你该做的事。', by: 'Epictetus' },
    { en: 'Waste no more time arguing about what a good man should be. Be one.', cn: '别再把时间浪费在争论好人该是什么样，直接去做那样的人。', by: 'Marcus Aurelius' },
    { en: 'It is not that I am so smart, it is just that I stay with problems longer.', cn: '并不是我有多聪明，只是我愿意和问题多待一会儿。', by: 'Albert Einstein' },
    { en: 'The first principle is that you must not fool yourself—and you are the easiest person to fool.', cn: '第一原则是绝不要欺骗自己，而你自己恰恰是最容易被骗的人。', by: 'Richard Feynman' },
    { en: 'Pain is inevitable. Suffering is optional.', cn: '痛楚难以避免，而磨难可以选择。', by: 'Haruki Murakami' },
    { en: 'Somewhere, something incredible is waiting to be known.', cn: '在某个地方，总有不可思议的事物正等待被发现。', by: 'Carl Sagan' },
    { en: 'Even the darkest night will end and the sun will rise.', cn: '再漫长的黑夜终会过去，太阳依然会升起。', by: 'Victor Hugo' },
    { en: 'Let everything happen to you: beauty and terror. Just keep going. No feeling is final.', cn: '让一切发生在你身上吧，无论美好还是畏惧；只管向前走，没有任何感受是终点。', by: 'Rainer Maria Rilke' },
    { en: 'The future belongs to those who believe in the beauty of their dreams.', cn: '未来属于那些相信梦想之美的人。', by: 'Eleanor Roosevelt' },
    { en: 'A journey of a thousand miles begins with a single step.', cn: '千里之行，始于足下。', by: 'Laozi' },
    { en: 'Without accumulating small steps, one cannot reach a thousand miles.', cn: '不积跬步，无以至千里；不积小流，无以成江海。', by: 'Xunzi' }
  ];

  window.KJ_EXTRA_QUOTES = QUOTES;
  var STORAGE_KEY = 'kj_custom_quote_state_v2';
  var isApplying = false;

  function todayStr() {
    var d = new Date();
    var m = String(d.getMonth() + 1);
    var day = String(d.getDate());
    return d.getFullYear() + '-' + (m.length < 2 ? '0' + m : m) + '-' + (day.length < 2 ? '0' + day : day);
  }

  function makeShuffledBag(len, excludeIdx) {
    var arr = [];
    for (var i = 0; i < len; i++) {
      if (i !== excludeIdx) arr.push(i);
    }
    for (var j = arr.length - 1; j > 0; j--) {
      var k = Math.floor(Math.random() * (j + 1));
      var tmp = arr[j];
      arr[j] = arr[k];
      arr[k] = tmp;
    }
    return arr;
  }

  function saveState(st) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(st));
    } catch (e) {}
  }

  function loadState() {
    var today = todayStr();
    var st = null;
    try {
      st = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    } catch (e) {}
    if (!st || typeof st !== 'object' || typeof st.idx !== 'number' || st.idx < 0 || st.idx >= QUOTES.length) {
      var hash = 0;
      for (var i = 0; i < today.length; i++) hash = (hash * 31 + today.charCodeAt(i)) % 1000003;
      var first = hash % QUOTES.length;
      st = { day: today, idx: first, bag: makeShuffledBag(QUOTES.length, first) };
      saveState(st);
      return st;
    }
    if (st.day !== today) {
      var bag = Array.isArray(st.bag)
        ? st.bag.filter(function (x) { return typeof x === 'number' && x >= 0 && x < QUOTES.length; })
        : [];
      if (!bag.length) bag = makeShuffledBag(QUOTES.length, st.idx);
      st.idx = bag.shift();
      st.day = today;
      st.bag = bag;
      saveState(st);
    }
    return st;
  }

  var state = loadState();

  function pickNextIdx() {
    var bag = Array.isArray(state.bag)
      ? state.bag.filter(function (x) { return typeof x === 'number' && x >= 0 && x < QUOTES.length; })
      : [];
    if (!bag.length) bag = makeShuffledBag(QUOTES.length, state.idx);
    state.idx = bag.shift();
    state.day = todayStr();
    state.bag = bag;
    saveState(state);
    return state.idx;
  }

  function findQuoteCard() {
    var root = document.getElementById('view-home') || document.getElementById('main') || document.body;
    if (!root || !document.createTreeWalker) return null;

    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var labelEl = null;
    var node;
    while ((node = walker.nextNode())) {
      var val = (node.nodeValue || '').trim();
      if (!val || (val.indexOf('今日格言') === -1 && val.indexOf('每日格言') === -1) || val.length > 24) continue;
      var p = node.parentElement;
      if (!p) continue;
      var tag = p.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;
      if (p.closest && p.closest('#sec-daily')) continue;
      labelEl = p;
      break;
    }
    if (!labelEl) return null;

    var cur = labelEl;
    var card = null;
    var depth = 0;
    while (cur && cur !== root && cur !== document.body && depth < 6) {
      if (cur.querySelector('#dash-sentence') || cur.querySelector('#hm-notes')) break;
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
      var blocks = [];
      var candidates = card.querySelectorAll('blockquote, p, div, span');
      for (var i = 0; i < candidates.length; i++) {
        var el = candidates[i];
        if (el === labelEl || el.contains(labelEl) || labelEl.contains(el)) continue;
        if (el.closest('button') || el.querySelector('button')) continue;
        if (el.getAttribute('data-kj-quote-btn') === '1') continue;
        if (el.children.length > 0 && el.tagName !== 'BLOCKQUOTE' && el.getAttribute('data-kj-quote-slot') !== '1') continue;
        var t = (el.textContent || '').trim();
        if (!t || t.indexOf('今日格言') !== -1 || t.indexOf('每日格言') !== -1) continue;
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
        blocks[0].setAttribute('data-kj-quote-slot', '1');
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
      isApplying = true;
      try {
        var next = pickNextIdx();
        renderQuoteIntoCard(card, labelEl, next);
      } finally {
        isApplying = false;
      }
    }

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

    if (card.hasAttribute('onclick')) {
      card.addEventListener(
        'click',
        function (e) {
          if (e.target && e.target.closest && e.target.closest('a, [data-kj-quote-btn="1"]')) return;
          switchNext(e);
        },
        true
      );
      return;
    }

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = '换一句';
    btn.title = '随机切换（共 ' + QUOTES.length + ' 句不重复轮播）';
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
    if (isApplying) return;
    var found = findQuoteCard();
    if (!found) return;
    isApplying = true;
    try {
      wireSwitchButton(found.card, found.labelEl);
      var q = QUOTES[state.idx % QUOTES.length];
      var curText = found.card.textContent || '';
      if (
        found.card.getAttribute('data-kj-quote-idx') !== String(state.idx) ||
        (q && curText.indexOf(q.en) === -1 && curText.indexOf(q.cn) === -1)
      ) {
        renderQuoteIntoCard(found.card, found.labelEl, state.idx);
      }
    } finally {
      isApplying = false;
    }
  }

  window.kjNextQuote = function () {
    var found = findQuoteCard();
    if (!found) return;
    isApplying = true;
    try {
      renderQuoteIntoCard(found.card, found.labelEl, pickNextIdx());
    } finally {
      isApplying = false;
    }
  };

  var qTimer = null;
  function scheduleQuoteApply() {
    if (isApplying || qTimer) return;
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

/* ==================== 首页「能力雷达」板块隐藏补丁 ==================== */
(function () {
  var KEYWORDS = ['能力雷达', '能力雷达图', '英语能力雷达'];
  var PROTECTED_IDS = {
    topbar: 1,
    main: 1,
    'view-home': 1,
    'sec-dashboard': 1,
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
  var OTHER_MODULE_MARKERS = ['今日格言', '今日一句', '今日任务', '学习任务', '最近收藏', '我的收藏'];

  function isProtected(el) {
    if (!el || el.nodeType !== 1) return true;
    if (el === document.body || el === document.documentElement) return true;
    if (el.id && PROTECTED_IDS[el.id]) return true;
    return false;
  }

  function containsOtherModules(el) {
    if (!el) return false;
    if (el.querySelector('#dash-sentence, #hm-notes, #exam-body, #hm-quote, #home-quote')) {
      return true;
    }
    var txt = el.textContent || '';
    for (var i = 0; i < OTHER_MODULE_MARKERS.length; i++) {
      if (txt.indexOf(OTHER_MODULE_MARKERS[i]) !== -1) return true;
    }
    return false;
  }

  function hideEl(el) {
    if (!el || isProtected(el)) return;
    if (el.getAttribute('data-kj-hidden-radar') === '1' && el.style.display === 'none') return;
    el.setAttribute('data-kj-hidden-radar', '1');
    el.style.setProperty('display', 'none', 'important');
  }

  function findRadarCard(startEl, scopeRoot) {
    var cur = startEl;
    var best = null;
    var depth = 0;
    while (cur && cur !== scopeRoot && !isProtected(cur) && depth < 8) {
      if (containsOtherModules(cur)) break;

      var tag = cur.tagName;
      var cls = typeof cur.className === 'string' ? cur.className : '';
      var id = cur.id || '';

      if (best && cur.children.length > 1 && /(grid|row|col|wrap|layout|list)/i.test(cls)) {
        break;
      }

      var nestedCards = cur.querySelectorAll('.card, .hm-card, section, article');
      if (nestedCards.length > 1) {
        break;
      }

      if (
        /(radar)/i.test(id + ' ' + cls) ||
        tag === 'SECTION' ||
        tag === 'ARTICLE' ||
        /(^|\s)(card|hm-card|panel|box|section|block|tile|widget|bento-card|bento-item|dash-card)(\s|$)/i.test(cls) ||
        /(card|panel|section|widget|hm-box|hm-mod|bento)/i.test(cls)
      ) {
        best = cur;
      }

      cur = cur.parentElement;
      depth++;
    }

    if (
      best &&
      best.parentElement &&
      !isProtected(best.parentElement) &&
      !containsOtherModules(best.parentElement) &&
      best.parentElement !== scopeRoot &&
      best.parentElement.children.length === 1
    ) {
      best = best.parentElement;
    }

    return best;
  }

  function hideHomeRadar() {
    var root =
      document.getElementById('sec-dashboard') ||
      document.getElementById('view-home') ||
      document.getElementById('main') ||
      document.body;
    if (!root || !document.createTreeWalker) return;

    var excludedSelector = '#sec-speak, #sec-read, #sec-daily, #sec-listen, #sec-favorites, #view-checkin, #view-settings';

    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var hits = [];
    var node;
    while ((node = walker.nextNode())) {
      var val = (node.nodeValue || '').trim();
      if (!val || val.length > 30) continue;
      var matched = false;
      for (var k = 0; k < KEYWORDS.length; k++) {
        if (val.indexOf(KEYWORDS[k]) !== -1) {
          matched = true;
          break;
        }
      }
      if (!matched) continue;
      var p = node.parentElement;
      if (!p) continue;
      var tag = p.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT') continue;
      if (p.closest && p.closest(excludedSelector)) continue;
      hits.push(p);
    }

    for (var i = 0; i < hits.length; i++) {
      var card = findRadarCard(hits[i], root);
      if (card) {
        hideEl(card);
      } else if (!isProtected(hits[i])) {
        hideEl(hits[i]);
      }
    }

    var named = root.querySelectorAll('[id*="radar" i], [class*="radar" i]');
    for (var j = 0; j < named.length; j++) {
      var el = named[j];
      if (isProtected(el)) continue;
      if (el.closest && el.closest(excludedSelector)) continue;
      var box = findRadarCard(el, root) || el;
      if (!containsOtherModules(box)) {
        hideEl(box);
      }
    }
  }

  var rTimer = null;
  function scheduleHideRadar() {
    if (rTimer) return;
    rTimer = setTimeout(function () {
      rTimer = null;
      hideHomeRadar();
    }, 40);
  }

  function initRadarHide() {
    hideHomeRadar();
    setTimeout(hideHomeRadar, 120);
    setTimeout(hideHomeRadar, 500);
    setTimeout(hideHomeRadar, 1500);

    document.addEventListener('click', scheduleHideRadar, true);

    if (typeof MutationObserver !== 'undefined' && document.body) {
      var obs = new MutationObserver(function (mutations) {
        for (var i = 0; i < mutations.length; i++) {
          var m = mutations[i];
          if (m.type === 'childList') {
            scheduleHideRadar();
            return;
          }
          if (m.type === 'attributes' && m.target && m.target.getAttribute('data-kj-hidden-radar') !== '1') {
            scheduleHideRadar();
            return;
          }
        }
      });
      obs.observe(document.body, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['class', 'style', 'hidden']
      });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initRadarHide);
  } else {
    initRadarHide();
  }
})();
