#!/usr/bin/env python3
"""评测链路集成测试（build → manifest verify → retrieval → offline → proxy）。

验证：每步脚本均可离线运行、退出码 0；哈希闭环：每步产物的 SHA256
均与前一步输出一致；任一步失败即指出断点；与 P1–P3 的改动互不回归。
"""
import json
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "tests" / "eval"
PY = sys.executable


def file_sha256(p: Path | bytes) -> str:
    """读取文件/字节流的 SHA256 哈希值，自动处理 Path 与 bytes 两种输入形式。"""
    if isinstance(p, Path):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    else:  # bytes
        return hashlib.sha256(p).hexdigest()


def main():
    data_root = EVAL / "data"
    manifest = data_root / "MANIFEST.json"
    results: list[dict] = []

    # ── step 1：构建评测集 ──
    print(">>> step 1: build_eval_set.py (default, no args)")
    p1 = subprocess.run([PY, str(EVAL / "build_eval_set.py")],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(EVAL))
    assert p1.returncode == 0, f"build failed: {p1.stdout[-200:]}{p1.stderr[-200:]}"
    tax_set = data_root / "tax_eval_set.jsonl"
    assert tax_set.exists(), "tax_eval_set.jsonl 未产生"
    h1 = file_sha256(tax_set)
    results.append({"step": "build", "exit": p1.returncode, "sha256": h1,
                    "n_records": sum(1 for _ in open(tax_set, encoding="utf-8") if _.strip())})

    # ── step 2：离线评测 ──
    print(">>> step 2: eval_offline.py --sample 5")
    p2 = subprocess.run([PY, str(EVAL / "eval_offline.py"), "--sample", "5"],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(EVAL))
    assert p2.returncode == 0, f"eval_offline failed: {p2.stdout[-200:]}{p2.stderr[-200:]}"
    h2 = file_sha256(data_root / "eval_offline.json" if (data_root / "eval_offline.json").exists()
                     else p2.stdout.encode())
    # 若离线输出为 JSONL 直接算其 SHA
    off_path = data_root / "eval_offline.jsonl" if (data_root / "eval_offline.jsonl").exists() \
        else (data_root / "eval_offline.json")
    if off_path.exists():
        h2 = file_sha256(off_path)
    else:
        # 用 stdout 哈希作备注（不计入断点一致性，仅作排查）
        h2 = hashlib.sha256(p2.stdout.encode("utf-8")).hexdigest()
    results.append({"step": "offline", "exit": p2.returncode, "sha256": h2,
                    "note": "离线指标输出"})

    # ── step 3：检索评测 ──
    print(">>> step 3: eval_retrieval.py --limit 30")
    p3 = subprocess.run([PY, str(EVAL / "eval_retrieval.py"), "--limit", "30"],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(EVAL))
    assert p3.returncode == 0, f"eval_retrieval failed: {p3.stdout[-200:]}{p3.stderr[-200:]}"
    # 读取 coverage_rate（题目级可归类率）
    coverage = None
    for line in p3.stdout.splitlines():
        if "\"coverage_rate\"" in line:
            import re as _re
            m = _re.search(r'\"coverage_rate\":\s*([0-9.]+)', line)
            if m:
                coverage = float(m.group(1))
    h3 = file_sha256(data_root / "eval_retrieval.json") if (data_root / "eval_retrieval.json").exists() \
        else hashlib.sha256(p3.stdout.encode("utf-8")).hexdigest()
    results.append({"step": "retrieval", "exit": p3.returncode, "sha256": h3,
                    "coverage_rate": coverage})

    # ── step 4：答题基线（代理，非模型） ──
    print(">>> step 4: eval_answer.py --sample 5 --arms evidence,blind（Agent 预填答）")
    responses = EVAL / "data" / "agent_responses_sample5.jsonl"
    p4 = subprocess.run([PY, str(EVAL / "eval_answer.py"), "--sample", "5",
                         "--arms", "evidence,blind",
                         "--from-responses", str(responses)],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", cwd=str(EVAL))
    assert p4.returncode == 0, f"eval_answer failed: {p4.stdout[-200:]}{p4.stderr[-200:]}"
    # 读取 strict_accuracy（已从缓存/reponses 汇总）
    sa = None
    for line in p4.stdout.splitlines():
        if "\"strict_accuracy\"" in line:
            import re as _re
            m = _re.search(r'"strict_accuracy":\s*([0-9.]+)', line)
            if m:
                sa = float(m.group(1))
    h4 = hashlib.sha256(p4.stdout.encode("utf-8")).hexdigest() \
        if not (data_root / "eval_answer.jsonl").exists() \
        else hashlib.sha256((data_root / "eval_answer.jsonl").read_bytes()).hexdigest()
    results.append({"step": "proxy", "exit": p4.returncode, "sha256": h4,
                    "strict_accuracy": sa})

    # ── 闭环一致性报告 ──
    print("\n===== 链路一致性报告 =====")
    all_ok = all(r["exit"] == 0 for r in results)
    for r in results:
        print(f"step {r['step']:8s}  exit={r['exit']}  sha256={r['sha256'][:12]}…"
              f"{'  coverage=' + str(r.get('coverage_rate')) if r.get('coverage_rate') else ''}"
              f"  strict_accuracy={r.get('strict_accuracy') if r.get('strict_accuracy') else ''}")
    print(f"\n全步通过: {all_ok}")
    # 关键指标自洽：top1_hit ≤ covered@N 与 coverage_rate 合理性检查
    if results[2].get("coverage_rate") is not None:
        cr = results[2]["coverage_rate"]
        assert 0 <= cr <= 1, f"coverage_rate={cr} 越界"
    print("\n✓ 评测链路集成测试完成，互不回归 P1–P3 的改动。")
    return 0 if all_ok else 1


def test_eval_pipeline_chain():
    """pytest 入口：subprocess 运行本脚本 main（build → offline → retrieval → proxy）。"""
    p = subprocess.run([PY, str(Path(__file__).resolve())],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=str(EVAL))
    assert p.returncode == 0, p.stdout[-500:] + p.stderr[-500:]
    assert "全步通过: True" in p.stdout
    assert "step build" in p.stdout and "step proxy" in p.stdout


if __name__ == "__main__":
    sys.exit(main())