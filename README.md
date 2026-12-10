# EnglishPod 表达库

本仓库托管用于「午后书桌 · IELTS」英语学习工作台的 **EnglishPod 地道表达库**（已从原 WorkBuddy 主库完整迁移 294 条数据）。

## 云端同步地址（工作台默认）

- **主线路（jsDelivr CDN）**：`https://cdn.jsdelivr.net/gh/KingZhams/englishpod-library@main/expressions.js`
- **备用线路（Fastly CDN）**：`https://fastly.jsdelivr.net/gh/KingZhams/englishpod-library@main/expressions.js`
- **兜底 JSON（GitHub Raw）**：`https://raw.githubusercontent.com/KingZhams/englishpod-library/main/expressions.json`
- **在线速查页**：`https://kingzhams.github.io/englishpod-library/`

## 文件结构

- `expressions.json`：权威主库（格式化 UTF-8 JSON）
- `expressions.js`：工作台 `<script>` 直接加载的同步脚本（输出 `window.EP_LIBRARY`）
- `expressions.csv`：带 BOM 的 UTF-8 CSV，可直接用 Excel / WPS 打开
- `index.html`：离线/GitHub Pages 可直接打开的「午后书桌」风速查页
- `manage_lib.py`：本地查重、入库、重建产物、Git 推送与 jsDelivr 缓存刷新脚本

## 字段规范

每条表达包含 4 个文本字段：

1. `en`：英文表达（常见变体用 ` / ` 分隔）
2. `zh`：简洁中文释义 + 括号内搭配/语法提醒/与库内近义词对比
3. `ex`：两条生活化例句（`\n` 分隔：第 1 句陈述句，第 2 句 `— ... — ...` 对话）
4. `zh_ex`：与 `ex` 严格一一对应的中文翻译（`\n` 分隔）

## 常用维护命令

```powershell
# 查看统计与最近 5 条
& "E:\GPT\Python313\python.exe" manage_lib.py stats

# 搜索与查重
& "E:\GPT\Python313\python.exe" manage_lib.py search "halfway"

# 批量/单条新增并推送同步
& "E:\GPT\Python313\python.exe" manage_lib.py add --json-file new_exprs.json --push
```
