#!/usr/bin/env python3
"""
muse_audit_diag.py — AI エージェントのワークスペース横断診断スクリプト（読み取り専用）

「エージェントを使い込むほど重くなる」問題を実測するためのチェックツール。
定義ファイル・スキル定義・定期ジョブ（cron）の投影ファイル・人物インデックス等を走査し、
肥大・重複・陳腐化の候補を Markdown レポートとして出力する。ファイルは一切変更しない。

使い方:
    python3 muse_audit_diag.py
        [--home ~] [--workspace ~/workspace]
        [--legacy-term 旧プロジェクト名] [--ignore-regex '旧名\\s*XXX|~/XXX']
        [--def-files IDENTITY.md,SOUL.md,USER.md,MEMORY.md,AGENTS.md,TOOLS.md]

注意:
    - cron のファイル走査は「投影ファイル」（エクスポートやコピー）の残骸・複製を含む。
      実在する有効ジョブの判定は、必ず実行基盤側の一覧（例: cron.list）を正とすること。
    - 文字数は Python の len()（Unicode コードポイント数）で数える。
      `wc -m` はロケールによってバイト数が混入し、比較に使えない。
"""
from __future__ import annotations
import argparse, os, re, glob, json
from pathlib import Path
from datetime import datetime

# 閾値（全体最適の目安。環境に合わせて調整可）
LIMITS = {
    "def_total_chars": 18000,       # 定義ファイル合計の目安上限
    "skill_md_chars": 2000,         # 3層化後の SKILL.md 目安
    "cron_body_chars": 2500,        # スクリプト外出し検討ライン
    "people_index_lines": 60,       # 階層化後の目安行数
    "changelog_ratio": 0.15,        # スキル本文内の変更履歴占有率の警告ライン
}

# 汎用の陳腐化パターン（プロジェクト固有の旧称は --legacy-term で渡す）
GENERIC_STALE_PATTERNS = [
    (r"実測[：:]\s*未測定", "未測定の予測→実測ブロック"),
    (r"TODO|TBD|XXX", "プレースホルダの残存"),
]


def build_stale_checks(legacy_terms: list[str], ignore_res: list[re.Pattern]):
    """旧称は行単位で検査し、意図的な注記（ignore 正規表現に当たる行）を除外する。"""
    checks = list(GENERIC_STALE_PATTERNS)

    def legacy_hit(txt: str, term: str) -> bool:
        for line in txt.splitlines():
            if term.lower() in line.lower():
                if any(rx.search(line) for rx in ignore_res):
                    continue
                return True
        return False

    for term in legacy_terms:
        checks.append((term, f"旧名称 {term} の残存", legacy_hit))
    return checks


def read_safe(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except Exception:
        return ""


def scan_definitions(home: Path, def_files: list[str], checks) -> list[dict]:
    res = []
    for name in def_files:
        p = home / name
        txt = read_safe(p)
        stale = []
        for item in checks:
            if len(item) == 3:
                pat, label, fn = item
                if fn(txt, pat):
                    stale.append(label)
            else:
                pat, label = item
                if re.search(pat, txt):
                    stale.append(label)
        res.append({
            "file": name, "exists": p.exists(),
            "chars": len(txt), "lines": len(txt.splitlines()),
            "stale_hits": stale,
        })
    return res


def scan_skills(skills_dir: Path) -> list[dict]:
    res = []
    if not skills_dir.exists():
        return res
    for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
        txt = read_safe(skill_md)
        name = skill_md.parent.name
        has_fm = txt.startswith("---\n")
        has_refs = (skill_md.parent / "references").exists()
        has_cl = (skill_md.parent / "CHANGELOG.md").exists()
        cl_match = re.search(r"(?m)^##\s*(?:変更履歴|変更記録|CHANGELOG|改訂履歴).*$", txt)
        cl_ratio = (len(txt) - cl_match.start()) / max(len(txt), 1) if cl_match else 0.0
        issues = []
        if not has_fm:
            issues.append("frontmatter欠落")
        if len(txt) > LIMITS["skill_md_chars"]:
            issues.append(f"肥大({len(txt)}字 > {LIMITS['skill_md_chars']})")
        if not has_refs and len(txt) > 3000:
            issues.append("references未分離")
        if not has_cl and cl_ratio > 0:
            issues.append("CHANGELOG未分離")
        if cl_ratio > LIMITS["changelog_ratio"]:
            issues.append(f"履歴占有率{cl_ratio:.0%}")
        res.append({"skill": name, "chars": len(txt), "issues": issues})
    return res


def format_cron_projection_warning(scanned_count: int) -> str:
    return (
        f"[注意] ファイル走査による cron 検出件数: {scanned_count} 件\n"
        "※ 投影ファイルには停止済み・単発ジョブの残骸や複製が含まれます。\n"
        "※ 実在する有効ジョブ数および設定漏れの正本判定は、必ず実行基盤側の一覧を参照してください。"
    )


def scan_crons(ws: Path) -> list[dict]:
    cron_files = list(ws.glob("goals/*/crons/**/*.md")) + list(ws.glob("cron.d/**/*.md"))
    res = []
    anchors = {}
    for p in sorted(cron_files):
        txt = read_safe(p)
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", txt, re.S)
        if not m:
            continue
        ym, body = m.group(1), m.group(2)
        jid = (re.search(r"^id:\s*(.+)$", ym, re.M) or [None, p.stem])[1].strip()
        enabled = (re.search(r"^enabled:\s*(.+)$", ym, re.M) or [None, "?"])[1].strip()
        has_timeout = bool(re.search(r"^timeout_secs:", ym, re.M))
        has_deliv = bool(re.search(r"^delivery:", ym, re.M))
        time_m = re.search(r"^\s*(?:time|at):\s*(.+)$", ym, re.M)
        anchor = time_m.group(1).strip() if time_m else "-"
        if enabled == "true" and anchor != "-":
            hhmm = anchor[-8:-3] if len(anchor) >= 8 else anchor
            anchors.setdefault(hhmm, []).append(jid)
        issues = []
        if enabled == "false":
            issues.append("無効ゾンビ候補")
        if enabled == "true" and not has_timeout:
            issues.append("timeout未設定")
        if enabled == "true" and not has_deliv:
            issues.append("delivery未設定")
        if len(body) > LIMITS["cron_body_chars"]:
            issues.append(f"長文・スクリプト化候補({len(body)}字)")
        res.append({"id": jid, "enabled": enabled, "chars": len(body), "anchor": anchor, "issues": issues})
    res.append({"_anchors": anchors})
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="AI エージェントのワークスペース横断診断（読み取り専用）")
    ap.add_argument("--home", default=str(Path.home()), help="定義ファイルのあるホームディレクトリ")
    ap.add_argument("--workspace", default=None, help="ワークスペース（既定: <home>/workspace）")
    ap.add_argument("--skills-dir", default=None, help="カスタムスキルの置き場（既定: <workspace>/custom-skills）")
    ap.add_argument("--def-files", default="IDENTITY.md,SOUL.md,USER.md,MEMORY.md,AGENTS.md,TOOLS.md,PROACTIVE_PREFERENCES.md",
                    help="診断対象の定義ファイル（カンマ区切り）")
    ap.add_argument("--legacy-term", action="append", default=[], help="旧称・旧プロジェクト名（複数指定可）")
    ap.add_argument("--ignore-regex", action="append", default=[],
                    help="旧称の意図的な注記を除外する正規表現（複数指定可）")
    args = ap.parse_args()

    home = Path(args.home).expanduser()
    ws = Path(args.workspace).expanduser() if args.workspace else home / "workspace"
    skills_dir = Path(args.skills_dir).expanduser() if args.skills_dir else ws / "custom-skills"
    ignore_res = [re.compile(rx, re.IGNORECASE) for rx in args.ignore_regex]
    checks = build_stale_checks(args.legacy_term, ignore_res)

    print(f"# ワークスペース構成診断レポート ({datetime.now():%Y-%m-%d %H:%M})\n")

    defs = scan_definitions(home, [s.strip() for s in args.def_files.split(",") if s.strip()], checks)
    total = sum(d["chars"] for d in defs)
    print(f"## 1. 定義ファイル（合計 {total:,} 字 / 目安 {LIMITS['def_total_chars']:,} 字以下）")
    for d in defs:
        warn = " ⚠️ " + ", ".join(d["stale_hits"]) if d["stale_hits"] else ""
        print(f"- {d['file']}: {d['chars']:,} 字 ({d['lines']} 行){warn}")
    print()

    skills = scan_skills(skills_dir)
    print(f"## 2. カスタムスキル診断（全 {len(skills)} 件）")
    for s in skills:
        if s["issues"]:
            print(f"- {s['skill']}: {s['chars']:,} 字 — {', '.join(s['issues'])}")
    print()

    crons = scan_crons(ws)
    anchors = crons[-1].get("_anchors", {}) if crons else {}
    print(f"## 3. cron 診断（ファイル走査の検出 {len(crons) - 1} 件）")
    print(format_cron_projection_warning(len(crons) - 1))
    for c in crons[:-1]:
        if c["issues"]:
            print(f"- {c['id']}: {c['chars']:,} 字 — {', '.join(c['issues'])}")
    dup = {k: v for k, v in anchors.items() if len(v) > 1}
    if dup:
        print(f"- 同時刻アンカー重複: {dup}")
    print()

    idx = home / "memory" / "people" / "INDEX.md"
    if idx.exists():
        lines = len(read_safe(idx).splitlines())
        flag = " ⚠️ 階層化候補" if lines > LIMITS["people_index_lines"] else ""
        print(f"## 4. people/INDEX.md: {lines} 行（目安 {LIMITS['people_index_lines']} 行以下）{flag}")


if __name__ == "__main__":
    main()
