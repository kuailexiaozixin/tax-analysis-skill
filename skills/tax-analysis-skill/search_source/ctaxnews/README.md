# 中国税务报（ctaxnews）

## 提供什么参考

《中国税务报》是税务系统官方媒体，刊载政策解读、评论与事件时间线，用于理解政策背景与实务动向。内容不作为新的法律依据；涉及效力与时效须回官方源（国家法律法规数据库、税务总局、财政部）核验。

## 适用什么问题

| 问题 | 检索方法 |
|---|---|
| 了解某政策的解读与背景 | 按关键词检索，结果自带摘要，一般无需逐篇打开 |
| 找特定解读或公告文章 | 按标题或文号定位 |
| 浏览某栏目文章 | 按栏目清单翻页 |
| 读某篇文章全文 | 打开文章详情页读取 |

## 使用限制

- 检索接口单次返回条数有限，翻页无效；命中更多时只返回前若干条并标注结果不完整，不得据此认定没有更多文件。
- 检索索引存在滞后，时效性内容须与官方源核验。
- 文号、长短语常不被检索索引覆盖，按文号检索可能无结果；此类查询应改用官方源。
- 标题带失效、废止标记的文章，其标记作为时效线索，最终以官方文件为准。

## 检索命令

```bash
python fetch.py --session tax search "增值税" [-n 20] [--max-len 8000] [--out result.json]
python fetch.py --session tax doc "增值税小规模纳税人" [--max-len 8000]
python fetch.py --session tax list "https://www.ctaxnews.com.cn/csxw/node_16.html" [--pages 2]
python fetch.py --session tax read "https://www.ctaxnews.com.cn/law/<文章页>" [--max-len 12000]
```

前置：先运行 `scripts/shell.py` 开启并保持浏览窗口。
