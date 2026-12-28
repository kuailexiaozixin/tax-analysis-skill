# 税屋（shui5）

## 提供什么参考

税屋网刊载实务解读、案例、问答与地方口径，是实务线索来源。内容可作为发现问题的线索，不作为正式依据；结论须回官方源（国家法律法规数据库、税务总局、财政部）核验，冲突以官方口径为准。

## 适用什么问题

| 问题 | 检索方法 |
|---|---|
| 找实务解读、案例、问答 | 按关键词检索，返回标题、链接、日期、栏目 |
| 按文号找文件 | 按文号定位，支持多种书写形式 |
| 浏览某栏目或标签 | 按栏目清单翻页 |
| 读某篇实务文章全文 | 打开文章详情页读取，长文自动拼接续页 |

## 使用限制

- 标题带失效、废止、修订标记的文章，其标记作时效线索；正文中的「税屋提示」失效说明一并提取，最终以官方文件为准。
- 检索只返回条目信息，正文须单独读取。
- 站点设访问频控，命中后按配置冷却再试，仍受限则如实记录。

## 检索命令

```bash
python fetch.py --session tax search "关键词" [-n 10] [--page 0] [--pages 1] [--out result.json]
python fetch.py --session tax doc "财税[2019]13号" [-n 20] [--body-n 5]
python fetch.py --session tax list "https://www.shui5.cn/article/<栏目>/" --pages 2
python fetch.py --session tax read "https://www.shui5.cn/article/<文章页>" [--max-len 12000]
```

前置：先运行 `scripts/shell.py` 开启并保持浏览窗口。
