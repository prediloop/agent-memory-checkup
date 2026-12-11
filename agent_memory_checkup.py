#!/usr/bin/env python3
"""
agent_memory_checkup.py — AI エージェントのワークスペース横断診断スクリプト（読み取り専用）

「エージェントを使い込むほど重くなる」問題を実測するためのチェックツール。
定義ファイル・スキル定義・定期ジョブ（cron）の投影ファイル・人物インデックス等を走査し、
肥大・重複・陳腐化の候補を Markdown レポートとして出力する。ファイルは一切変更しない。

使い方:
    python3 agent_memory_checkup.py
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
import argparse, re
from pathlib import Path
from datetime import datetime

# 出力言語（main() で --lang から設定。既定は英語）
LANG = "en"


def L(ja: str, en: str) -> str:
    """現在の出力言語に応じた文字列を返す。"""
    return ja if LANG == "ja" else en

# 閾値（全体最適の目安。環境に合わせて調整可）
LIMITS = {
    "def_total_chars": 18000,       # 定義ファイル合計の目安上限
    "skill_md_chars": 2000,         # 3層化後の SKILL.md 目安
    "cron_body_chars": 2500,        # スクリプト外出し検討ライン
    "people_index_lines": 60,       # 階層化後の目安行数
    "changelog_ratio": 0.15,        # スキル本文内の変更履歴占有率の警告ライン
}

# 汎用の陳腐化パターン（プロジェクト固有の旧称は --legacy-term で渡す）
# ラベルはキーで持ち、build_stale_checks で現在の言語に解決する
GENERIC_STALE_PATTERNS = [
    (r"実測[：:]\s*未測定", "unmeasured"),
    (r"\b(TODO|TBD|XXX)\b", "placeholder"),
]

STALE_LABELS = {
    "unmeasured": ("未測定の予測→実測ブロック", "stale 'not yet measured' prediction block"),
    "placeholder": ("プレースホルダの残存", "leftover placeholder"),
}


def build_stale_checks(legacy_terms: list[str], ignore_res: list[re.Pattern]):
    """旧称は行単位で検査し、意図的な注記（ignore 正規表現に当たる行）を除外する。"""
    checks = [(pat, L(*STALE_LABELS[key])) for pat, key in GENERIC_STALE_PATTERNS]

    def legacy_hit(txt: str, term: str) -> bool:
        for line in txt.splitlines():
            if term.lower() in line.lower():
                if any(rx.search(line) for rx in ignore_res):
                    continue
                return True
        return False

    for term in legacy_terms:
        checks.append((term, L(f"旧名称 {term} の残存", f"legacy name '{term}' remains"), legacy_hit))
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
            issues.append(L("frontmatter欠落", "missing frontmatter"))
        if len(txt) > LIMITS["skill_md_chars"]:
            issues.append(L(f"肥大({len(txt)}字 > {LIMITS['skill_md_chars']})",
                            f"oversized ({len(txt):,} chars > {LIMITS['skill_md_chars']:,})"))
        if not has_refs and len(txt) > 3000:
            issues.append(L("references未分離", "references not separated"))
        if not has_cl and cl_ratio > 0:
            issues.append(L("CHANGELOG未分離", "CHANGELOG not separated"))
        if cl_ratio > LIMITS["changelog_ratio"]:
            issues.append(L(f"履歴占有率{cl_ratio:.0%}", f"changelog ratio {cl_ratio:.0%}"))
        res.append({"skill": name, "chars": len(txt), "issues": issues})
    return res


def format_cron_projection_warning(scanned_count: int) -> str:
    return L(
        f"[注意] ファイル走査による cron 検出件数: {scanned_count} 件\n"
        "※ 投影ファイルには停止済み・単発ジョブの残骸や複製が含まれます。\n"
        "※ 実在する有効ジョブ数および設定漏れの正本判定は、必ず実行基盤側の一覧を参照してください。",
        f"[Warning] Cron entries found by file scan: {scanned_count}\n"
        "* Projected files may include leftovers and duplicates of stopped or one-off jobs.\n"
        "* For the authoritative count of live jobs and any configuration gaps, always refer to the runtime's own job list.",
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
            time_search = re.search(r"(\d{2}:\d{2})", anchor)
            hhmm = time_search.group(1) if time_search else anchor
            anchors.setdefault(hhmm, []).append(jid)
        issues = []
        if enabled == "false":
            issues.append(L("無効ゾンビ候補", "disabled (zombie candidate)"))
        if enabled == "true" and not has_timeout:
            issues.append(L("timeout未設定", "no timeout set"))
        if enabled == "true" and not has_deliv:
            issues.append(L("delivery未設定", "no delivery set"))
        if len(body) > LIMITS["cron_body_chars"]:
            issues.append(L(f"長文・スクリプト化候補({len(body)}字)",
                            f"long body — script-extraction candidate ({len(body):,} chars)"))
        res.append({"id": jid, "enabled": enabled, "chars": len(body), "anchor": anchor, "issues": issues})
    res.append({"_anchors": anchors})
    return res


def find_synthesis(home: Path, ws: Path) -> Path | None:
    """自動注入要約ファイル ALIGNMENT_SYNTHESIS.md を既知の配置順に探す。

    Muse 固有の配置（dreams/alignment/derived/）を含む。存在しない環境では
    None を返し、呼び出し側は何も報告しない。
    """
    for p in (
        home / "ALIGNMENT_SYNTHESIS.md",
        ws / "ALIGNMENT_SYNTHESIS.md",
        home / "dreams" / "alignment" / "derived" / "ALIGNMENT_SYNTHESIS.md",
    ):
        if p.exists():
            return p
    return None


def main() -> None:
    global LANG
    # --lang を先に読んで、ヘルプ文自体も言語に合わせる
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", choices=["en", "ja"], default="en")
    pre_args, _ = pre.parse_known_args()
    LANG = pre_args.lang

    ap = argparse.ArgumentParser(
        description=L("AI エージェントのワークスペース横断診断（読み取り専用）",
                      "Workspace diagnostic for AI agents (read-only)"))
    ap.add_argument("--home", default=str(Path.home()),
                    help=L("定義ファイルのあるホームディレクトリ", "Home directory containing the definition files"))
    ap.add_argument("--workspace", default=None,
                    help=L("ワークスペース（既定: <home>/workspace）", "Workspace (default: <home>/workspace)"))
    ap.add_argument("--skills-dir", default=None,
                    help=L("カスタムスキルの置き場（既定: <workspace>/custom-skills）",
                           "Custom skills directory (default: <workspace>/custom-skills)"))
    ap.add_argument("--def-files", default="IDENTITY.md,SOUL.md,USER.md,MEMORY.md,AGENTS.md,TOOLS.md,PROACTIVE_PREFERENCES.md",
                    help=L("診断対象の定義ファイル（カンマ区切り）", "Definition files to measure (comma-separated)"))
    ap.add_argument("--legacy-term", action="append", default=[],
                    help=L("旧称・旧プロジェクト名（複数指定可）", "Legacy project/brand name to search for (repeatable)"))
    ap.add_argument("--ignore-regex", action="append", default=[],
                    help=L("旧称の意図的な注記を除外する正規表現（複数指定可）",
                           "Regex for intentional legacy-name notes to exclude (repeatable)"))
    ap.add_argument("--lang", choices=["en", "ja"], default=pre_args.lang,
                    help=L("出力言語（既定: en）", "Output language (default: en)"))
    args = ap.parse_args()
    LANG = args.lang

    home = Path(args.home).expanduser()
    ws = Path(args.workspace).expanduser() if args.workspace else home / "workspace"
    skills_dir = Path(args.skills_dir).expanduser() if args.skills_dir else ws / "custom-skills"
    ignore_res = [re.compile(rx, re.IGNORECASE) for rx in args.ignore_regex]
    checks = build_stale_checks(args.legacy_term, ignore_res)

    print(L(f"# ワークスペース構成診断レポート ({datetime.now():%Y-%m-%d %H:%M})\n",
            f"# Workspace Diagnostic Report ({datetime.now():%Y-%m-%d %H:%M})\n"))

    defs = scan_definitions(home, [s.strip() for s in args.def_files.split(",") if s.strip()], checks)
    total = sum(d["chars"] for d in defs if d["exists"])
    print(L(f"## 1. 定義ファイル（合計 {total:,} 字 / 目安 {LIMITS['def_total_chars']:,} 字以下）",
            f"## 1. Definition files (total {total:,} chars / guideline {LIMITS['def_total_chars']:,} chars or less)"))
    for d in defs:
        if not d["exists"]:
            print(f"- {d['file']}: not found")
            continue
        warn = " ⚠️ " + ", ".join(d["stale_hits"]) if d["stale_hits"] else ""
        print(L(f"- {d['file']}: {d['chars']:,} 字 ({d['lines']} 行){warn}",
                f"- {d['file']}: {d['chars']:,} chars ({d['lines']} lines){warn}"))
    if any(not d["exists"] for d in defs):
        print(L("※ 存在しないファイルは not found と表示し、合計には含めていません。",
                "Note: missing files are shown as 'not found' and excluded from the total."))
    syn = find_synthesis(home, ws)
    if syn is not None:
        syn_txt = read_safe(syn)
        print(L(f"- ALIGNMENT_SYNTHESIS.md（自動注入要約ファイル）: {len(syn_txt):,} 字 ({len(syn_txt.splitlines())} 行) — {syn}",
                f"- ALIGNMENT_SYNTHESIS.md (auto-injected summary file): {len(syn_txt):,} chars ({len(syn_txt.splitlines())} lines) — {syn}"))
    print()

    skills = scan_skills(skills_dir)
    print(L(f"## 2. カスタムスキル診断（全 {len(skills)} 件）",
            f"## 2. Custom skills ({len(skills)} total)"))
    for s in skills:
        if s["issues"]:
            print(L(f"- {s['skill']}: {s['chars']:,} 字 — {', '.join(s['issues'])}",
                    f"- {s['skill']}: {s['chars']:,} chars — {', '.join(s['issues'])}"))
    print()

    crons = scan_crons(ws)
    anchors = crons[-1].get("_anchors", {}) if crons else {}
    print(L(f"## 3. cron 診断（ファイル走査の検出 {len(crons) - 1} 件）",
            f"## 3. Cron check ({len(crons) - 1} found by file scan)"))
    print(format_cron_projection_warning(len(crons) - 1))
    for c in crons[:-1]:
        if c["issues"]:
            print(L(f"- {c['id']}: {c['chars']:,} 字 — {', '.join(c['issues'])}",
                    f"- {c['id']}: {c['chars']:,} chars — {', '.join(c['issues'])}"))
    dup = {k: v for k, v in anchors.items() if len(v) > 1}
    if dup:
        print(L(f"- 同時刻アンカー重複: {dup}", f"- Duplicate anchors at the same time: {dup}"))
    print()

    idx = home / "memory" / "people" / "INDEX.md"
    if idx.exists():
        lines = len(read_safe(idx).splitlines())
        flag = L(" ⚠️ 階層化候補", " ⚠️ tiering candidate") if lines > LIMITS["people_index_lines"] else ""
        print(L(f"## 4. people/INDEX.md: {lines} 行（目安 {LIMITS['people_index_lines']} 行以下）{flag}",
                f"## 4. people/INDEX.md: {lines} lines (guideline {LIMITS['people_index_lines']} lines or less){flag}"))


if __name__ == "__main__":
    main()
