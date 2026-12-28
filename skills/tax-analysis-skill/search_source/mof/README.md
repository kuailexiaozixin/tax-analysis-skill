# 财政部（mof）

## 提供哪类依据

财政部税政司与关税司的官方发布，是税收政策与关税文件的权威来源，效力层级与税务总局公告相当，可作为分析依据。税政司侧重税制改革与税收政策，关税司侧重关税与进出口税则。

## 适用什么问题

| 问题 | 检索方法 |
|---|---|
| 找财政部税收政策公告 | 按关键词检索，可限定税政司或关税司 |
| 查进出口税则、关税政策 | 限定关税司检索 |
| 手上只有文号或标题 | 按标题或文号定位 |
| 读文件正文与附件 | 打开详情页读取，含正文、文号与税率表等附件 |

## 使用限制

- 检索结果总数为上游的近似值，仅作量级参考，不作精确条数。
- 上游偶发服务不可用，重试一次后仍失败即如实记录，不静默、不伪造结果。
- 正文为空而只有附件时，须标注正文可能在附件（如 PDF）中，不以空正文作答。

## 检索命令

```bash
python fetch.py --session tax search "增值税" [-n 10] [--channel szs|gss|all|税政司|关税司] [--page 1] [--pages 3] [--out result.json]
python fetch.py --session tax doc "关于调整消费税征收环节等有关事项的公告" [--channel szs]
python fetch.py --session tax list "https://szs.mof.gov.cn/zhengcefabu/"
python fetch.py --session tax read "https://szs.mof.gov.cn/zhengcefabu/<文件页>" [--max-len 12000]
```

前置：先运行 `scripts/shell.py` 开启并保持浏览窗口。
