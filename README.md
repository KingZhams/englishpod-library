# EnglishPod 表达库

本仓库托管用于「午后书桌 · IELTS」英语学习工作台的 **EnglishPod 地道表达库**（共 294 条，已按“开口怎么用”的功能重新精分为 **7 大实用场景分类**）。

## 云端同步地址（工作台默认）

- **主线路（jsDelivr CDN）**：`https://cdn.jsdelivr.net/gh/KingZhams/englishpod-library@main/expressions.js`
- **备用线路（Fastly CDN）**：`https://fastly.jsdelivr.net/gh/KingZhams/englishpod-library@main/expressions.js`
- **兜底 JSON（GitHub Raw）**：`https://raw.githubusercontent.com/KingZhams/englishpod-library/main/expressions.json`
- **在线速查页**：`https://kingzhams.github.io/englishpod-library/`

## 7 大功能分类体系

| 分类 ID | 中文名称 | 适用范围 |
|---|---|---|
| `greet` | 寒暄请求 | 打招呼、客套、求助搭把手、约人、闲聊八卦、礼貌道歉与回应 |
| `stance` | 观点立场 | 同意/反驳、提建议、强调判断、举例比较、口语逻辑衔接与评价 |
| `emotion` | 情绪喜恶 | 表达喜好/讨厌/很想要/擅长与否、开心震撼/解压/焦虑/崩溃/走神 |
| `plan` | 计划决策 | 打算/即将、预约/约时间、做决定/观望/排除、准备/时间进度/拖延 |
| `phrasal` | 高频动词短语 | 高分动作与状态变化动词短语及高频习语（开口替换干瘪动词） |
| `life` | 日常生活场景 | 点餐外卖、购物砍价、取快递、交通指路、酒店预订、银行存取款、居家与运动 |
| `work_health` | 职场与健康 | 上班办公、团队协作与分工、休假/年假/无薪假、生病看病、失眠、视力感官 |

## 文件结构

- `expressions.json`：权威主库（格式化 UTF-8 JSON，含 `categories` 与每条 `cat`）
- `expressions.js`：工作台 `<script>` 直接加载的同步脚本（输出 `window.EP_LIBRARY`）
- `expressions.csv`：带 BOM 的 UTF-8 CSV（5 列：`分类,英文表达,中文意思,例句,例句中文翻译`），可用 Excel / WPS 直接打开
- `index.html`：离线/GitHub Pages 可直接打开的「午后书桌」风速查页（支持按 7 大分类筛选）
- `manage_lib.py`：本地查重、入库、重建产物、Git 推送与 jsDelivr 缓存刷新脚本

## 字段规范

每条表达必填以下 5 个字段：

1. `en`：英文表达（常见变体用 ` / ` 分隔）
2. `zh`：简洁中文释义 + 括号内搭配/语法提醒/与库内近义词对比
3. `ex`：两条生活化例句（`\n` 分隔：第 1 句陈述句，第 2 句 `— ... — ...` 对话）
4. `zh_ex`：与 `ex` 严格一一对应的中文翻译（`\n` 分隔）
5. `cat`：功能分类 ID（`greet` / `stance` / `emotion` / `plan` / `phrasal` / `life` / `work_health`）

## 常用维护命令

```powershell
# 查看分类统计与最近 5 条
& "E:\GPT\Python313\python.exe" manage_lib.py stats

# 搜索与查重
& "E:\GPT\Python313\python.exe" manage_lib.py search "halfway"

# 批量/单条新增并推送同步
& "E:\GPT\Python313\python.exe" manage_lib.py add --json-file new_exprs.json --push
```
