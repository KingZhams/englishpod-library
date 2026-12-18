/* KJ Desk 工作台自定义脚本补丁（云端构建时会自动内联注入 web/index.html 底部）
 * 常用容器 ID：#topbar, #main, #view-home, #side-nav, #speak-main,
 *   #read-passage-card, #read-side, #view-checkin, #view-settings, #bottomnav, #modal-box
 * 常用全局提示函数：toast(msg, ms)
 * 建议把 DOM 调整放在 DOMContentLoaded 或安全的异步检查中，避免阻塞首屏渲染。
 */
