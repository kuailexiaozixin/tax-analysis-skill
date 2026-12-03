"""命令行端（3.63.0 内嵌）。

`app.py` 是从参考仓 `tax-analysis-cli` 逐字搬来的 22 枚命令，只换了引导头部：
三仓那层 `engine.py` 负责「把 runtime/ 快照塞进 sys.path + configure(ENGINE_ROOT)」，
母技能里前者由 `scripts/core/tax_srcpath.py` 承担、引擎根就是本仓库根。

调用形态是裸脚本，不需要装包：

    python scripts/taxcli/app.py classify "研发费用加计扣除比例是多少"
    python scripts/taxcli/app.py calc run 从价计征 --params @params.json

退出码：0 成功 / 2 参数不合法 / 3 取不到（找不到法规、没有这个模板）/ 1 其他。
判据与用例见 `tests/test_cli_embedded.py`，命令说明见 `references/commands.md`。
"""
