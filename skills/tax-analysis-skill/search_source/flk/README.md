# 国家法律法规数据库（flk）

## 提供哪类依据

国家法律法规数据库收录法律、行政法规、司法解释的权威标准文本，效力层级最高。凡涉及条文内容、效力和修订沿革，以此库为准。

## 适用什么问题

| 问题 | 检索方法 |
|---|---|
| 查某部法律的原文 | 按法规名称检索（可设精确匹配） |
| 查条文效力状态 | 读取详情，看时效标注与标题的失效、废止标记；检索时可只取现行有效 |
| 标题检索查不到 | 可开启全文检索：标题无结果时自动转全文检索（默认关闭） |
| 查公布日期与施行日期 | 读取详情元数据 |
| 查修订沿革 | 读取详情的沿革资料 |
| 取可用于引用的全文 | 读取官方文件正文 |
| 保存官方原版文件 | 按法规标识下载官方 docx / pdf |

## 使用限制

- 文件效力以现行有效为准；已废止、尚未生效的文件须明确标注，不得当作现行依据。
- 部分法规页面只显示章条目录，正文在官方文件中；取全文时以官方文件为准，取不到时如实标注为仅有目录，不冒充全文。
- 检索结果计数随每页条数变动；多页拉取时按法规标识去重，计数与去重结果不一致时给出提示。

## 检索命令

```bash
python fetch.py --session tax search "增值税法" [--exact] [--page 1] [--size 20] [--pages 3] [--status 现行有效] [--fulltext] [--fulltext-fallback] [--from 2024-01-01] [--to 2024-12-31] [--sort date|relevance]
python fetch.py --session tax read "<详情页URL 或法规标识>" [--preview]
python fetch.py --session tax download "<详情页URL 或法规标识>" [--format docx|pdf] [--output 路径]
python fetch.py --session tax open "https://flk.npc.gov.cn/"
```

前置：先运行 `scripts/shell.py` 开启并保持浏览窗口。`--out` 须写在子命令之前（`fetch.py --out <路径> search <词>`）。
