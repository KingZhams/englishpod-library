/* KJ Desk 工作台自定义脚本补丁（云端构建时会自动内联注入 web/index.html 底部）
 * 常用容器 ID：#topbar, #main, #view-home, #side-nav, #speak-main,
 *   #read-passage-card, #read-side, #view-checkin, #view-settings, #bottomnav, #modal-box
 * 常用全局提示函数：toast(msg, ms)
 * 建议把 DOM 调整放在 DOMContentLoaded 或安全的异步检查中，避免阻塞首屏渲染。
 */
(function () {
  var EXACT_RE = /^[^\u4e00-\u9fa5a-zA-Z0-9]*情景对话[^\u4e00-\u9fa5a-zA-Z0-9]*$/;
  var PROTECTED_IDS = {
    topbar: 1,
    main: 1,
    'view-home': 1,
    'view-speak': 1,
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
    if (!el || el === document.body || el === document.documentElement) return true;
    return !!(el.id && PROTECTED_IDS[el.id]);
  }

  function hideEl(el) {
    if (!el || isProtected(el)) return;
    if (el.getAttribute('data-kj-hidden-dialogue') === '1') return;
    el.setAttribute('data-kj-hidden-dialogue', '1');
    el.style.setProperty('display', 'none', 'important');
  }

  function isActiveTab(el) {
    return (
      el.classList.contains('active') ||
      el.classList.contains('on') ||
      el.classList.contains('selected') ||
      el.getAttribute('aria-selected') === 'true'
    );
  }

  function activateFallbackSibling(el) {
    var parent = el.parentElement;
    if (!parent) return;
    var siblings = parent.children;
    for (var i = 0; i < siblings.length; i++) {
      var sib = siblings[i];
      if (sib === el) continue;
      if (sib.getAttribute('data-kj-hidden-dialogue') === '1') continue;
      if (sib.style && sib.style.display === 'none') continue;
      if (typeof sib.click === 'function') {
        sib.click();
        return;
      }
    }
  }

  function hideLinkedPanel(el) {
    var target =
      el.getAttribute('aria-controls') ||
      el.getAttribute('data-target') ||
      el.getAttribute('data-panel') ||
      el.getAttribute('href');
    if (!target) return;
    var id = target.replace(/^#/, '');
    if (id && !PROTECTED_IDS[id]) {
      var panel = document.getElementById(id);
      if (panel) hideEl(panel);
    }
  }

  function findSectionContainer(labelEl, scopeRoot) {
    var cur = labelEl;
    var cardMatch = null;
    while (cur && cur !== scopeRoot && !isProtected(cur)) {
      var tag = cur.tagName;
      var cls = typeof cur.className === 'string' ? cur.className : '';
      if (
        tag === 'SECTION' ||
        tag === 'ARTICLE' ||
        tag === 'DETAILS' ||
        /(^|\s)(card|panel|box|section|block|mode-card|speak-card|feature-card|tile|item)(\s|$)/i.test(cls) ||
        /(card|panel|section|dialogue|scenario)/i.test(cls)
      ) {
        cardMatch = cur;
        break;
      }
      cur = cur.parentElement;
    }
    if (cardMatch && !isProtected(cardMatch)) return cardMatch;

    // 若未命中语义类名，则回退到 scopeRoot 的直接子块（前提是该子块不包含其他标题）
    cur = labelEl;
    while (cur && cur.parentElement && cur.parentElement !== scopeRoot && !isProtected(cur.parentElement)) {
      cur = cur.parentElement;
    }
    if (cur && cur !== scopeRoot && !isProtected(cur)) {
      var headings = cur.querySelectorAll('h1,h2,h3,h4,.card-title,.sec-title,.section-title,.panel-title');
      if (headings.length <= 1) return cur;
    }
    return labelEl;
  }

  function removeDialogueSection() {
    // 1. 隐藏口语练习相关导航/标签页按钮（#speak-main、#side-nav 及含 speak 的容器）
    var scopes = [];
    var speakMain = document.getElementById('speak-main');
    var viewSpeak = document.getElementById('view-speak');
    var sideNav = document.getElementById('side-nav');
    if (speakMain) scopes.push(speakMain);
    if (viewSpeak && viewSpeak !== speakMain) scopes.push(viewSpeak);
    if (sideNav) scopes.push(sideNav);
    if (!scopes.length) {
      var main = document.getElementById('main');
      if (main) scopes.push(main);
    }

    for (var s = 0; s < scopes.length; s++) {
      var root = scopes[s];

      // 1a. 精确匹配按钮 / Tab / 导航项
      var clickables = root.querySelectorAll('button, a, [role="tab"], .tab, .tab-btn, .nav-item, .pill, .chip');
      for (var i = 0; i < clickables.length; i++) {
        var btn = clickables[i];
        var txt = (btn.textContent || '').trim();
        if (txt.length <= 20 && EXACT_RE.test(txt)) {
          var wasActive = isActiveTab(btn);
          hideLinkedPanel(btn);
          hideEl(btn);
          if (wasActive) activateFallbackSibling(btn);
        }
      }

      // 1b. 隐藏口语练习区内的“情景对话”卡片/板块
      if (root.id === 'side-nav') continue;
      var candidates = root.querySelectorAll(
        'h1, h2, h3, h4, h5, summary, legend, .card-title, .sec-title, .section-title, .panel-title, .title, div, span, strong, b, p'
      );
      for (var j = 0; j < candidates.length; j++) {
        var el = candidates[j];
        if (el.getAttribute('data-kj-hidden-dialogue') === '1') continue;
        // 对通用标签只检查叶子节点，避免误伤大容器
        var tag = el.tagName;
        if ((tag === 'DIV' || tag === 'SPAN' || tag === 'P') && el.children.length > 0) continue;
        var text = (el.textContent || '').trim();
        if (text.length <= 20 && EXACT_RE.test(text)) {
          var box = findSectionContainer(el, root);
          hideEl(box);
        }
      }
    }
  }

  var scheduled = false;
  function scheduleClean() {
    if (scheduled) return;
    scheduled = true;
    var raf = window.requestAnimationFrame || function (fn) { return setTimeout(fn, 16); };
    raf(function () {
      scheduled = false;
      removeDialogueSection();
    });
  }

  function init() {
    removeDialogueSection();
    var target = document.getElementById('main') || document.body;
    if (target && typeof MutationObserver !== 'undefined') {
      var observer = new MutationObserver(scheduleClean);
      observer.observe(target, { childList: true, subtree: true });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
