"""桌面/网页端的承载层（3.63.0）。

分两件事，各自独立可用：

- `shell.py`：pywebview 原生窗口。它不生成 HTML，只做「起服务 → 等就绪 →
  开窗 → 关窗即退」，页面本身仍由 FastAPI 那一端提供（见
  `scripts/taxapi/app.py`）。这样做的原因是 `frontend/index.html` 现在是
  一整块带 23 条 `/api/*` 调用的前端脚本，服务端逐块改写它会把已经钉住的
  转义面/取消面/委托面全部推翻（尺在 `tests/test_frontend_attr_escape.py`）。
- `pages.py`：FastHTML 侧的服务端渲染页面，承载壳之外的入口（浏览器直接
  访问时的骨架页）。

窗口里跑的是 http://127.0.0.1:{port}，不是 file://，所以前端的相对路径
`/api/...` 天然可用，不需要给它注入 base 标签。
"""
