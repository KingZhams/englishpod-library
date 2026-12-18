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

      // 明确命中带 dialogue/scenario/roleplay 的容器
      if (/(dialogue|dialog|scenario|roleplay|scene|convo|chat)/i.test(id + ' ' + cls)) {
        return cur;
      }

      // 命中常见的卡片/板块容器（排除包含多个主模块的大容器）
      if (
        tag === 'SECTION' ||
        tag === 'ARTICLE' ||
        tag === 'DETAILS' ||
        tag === 'LI' ||
        /(^|\s)(card|panel|box|section|block|tile|item|mode-card|speak-card|feature-card|sub-card)(\s|$)/i.test(cls) ||
        /(card|panel|section|block)/i.test(cls)
      ) {
        // 确保不是整个视图容器（避免把整个口语页都隐藏了）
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

    // 1. 先按 ID / class 直接隐藏明确命名了情景对话的区块（若存在）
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

    // 2. 用 TreeWalker 遍历所有包含“情景对话”的文本节点，确保不漏任何标签结构
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
    var hits = [];
    var t;
    while ((t = walker.nextNode())) {
      if (!t.nodeValue || t.nodeValue.indexOf(KEYWORD) === -1) continue;
      var p = t.parentElement;
      if (!p) continue;
      var pTag = p.tagName;
      if (pTag === 'SCRIPT' || pTag === 'STYLE' || pTag === 'NOSCRIPT' || pTag === 'TEXTAREA') continue;
      // 跳过纯长文说明段落，只处理标题、标签、按钮、短卡片文案
      if ((t.nodeValue || '').trim().length > 40) continue;
      hits.push(p);
    }

    for (var i = 0; i < hits.length; i++) {
      var el = hits[i];
      if (!el || !el.isConnected) continue;

      // 情况 A：可点击的导航项 / Tab / 按钮（含侧边栏、顶部二级栏、口语模式切换按钮）
      var interactive = findClosestInteractive(el);
      if (interactive) {
        var active = isActiveItem(interactive);
        hideLinkedPanel(interactive);
        hideEl(interactive);
        if (active) activateFallbackSibling(interactive);
        continue;
      }

      // 情况 B：板块 / 卡片容器
      var card = findSectionCard(el);
      if (card) {
        hideEl(card);
        continue;
      }

      // 情况 C：兜底——隐藏自身所在的小行/标题元素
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
