#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any


DEFAULT_KEYS = [
    "metrics_sql",
    "age_subgroup_sql",
    "gender_subgroup_sql",
    "comorbidity_subgroup_sql",
    "life_table_sql",
]


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Compare cohort SQL benchmark before/after results. "
            "Use --before-json and run fresh after measurement by default."
        )
    )
    p.add_argument(
        "--before-json",
        required=True,
        help="Path to benchmark_cohort_sql.py JSON output captured before tuning.",
    )
    p.add_argument(
        "--after-json",
        default="",
        help="Path to existing after JSON. If omitted, benchmark runs now.",
    )
    p.add_argument(
        "--save-after-json",
        default="",
        help="Save newly measured after JSON to this path.",
    )
    p.add_argument(
        "--save-compare-json",
        default="",
        help="Save compare result JSON to this path.",
    )
    p.add_argument("--runs", type=int, default=3, help="Number of runs per SQL key.")
    p.add_argument("--readmit-days", type=int, default=30)
    p.add_argument("--age-threshold", type=int, default=65)
    p.add_argument("--los-threshold", type=int, default=7)
    p.add_argument("--gender", default="all", choices=["all", "M", "F"])
    p.add_argument("--icu-only", action="store_true")
    p.add_argument("--entry-filter", default="all", choices=["all", "er", "non_er"])
    p.add_argument(
        "--outcome-filter", default="all", choices=["all", "survived", "expired"]
    )
    p.add_argument("--keys", nargs="*", default=DEFAULT_KEYS)
    return p.parse_args()


def _bootstrap_imports(repo_root: Path) -> None:
    backend_root = repo_root / "text-to-sql" / "backend"
    sys.path.insert(0, str(backend_root))


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_benchmark(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    _bootstrap_imports(repo_root)
    from app.api.routes.cohort import CohortParams, _cohort_sql_bundle
    from app.services.oracle.executor import execute_sql

    params = CohortParams(
        readmit_days=args.readmit_days,
        age_threshold=args.age_threshold,
        los_threshold=args.los_threshold,
        gender=args.gender,
        icu_only=args.icu_only,
        entry_filter=args.entry_filter,
        outcome_filter=args.outcome_filter,
    )
    sqls = _cohort_sql_bundle(params)

    report: dict[str, Any] = {
        "params": params.model_dump(),
        "runs": int(args.runs),
        "results": {},
    }

    for key in args.keys:
        if key not in sqls:
            report["results"][key] = {"error": "missing_sql_key"}
            continue
        timings_ms: list[float] = []
        row_counts: list[int] = []
        for _ in range(max(1, int(args.runs))):
            t0 = time.perf_counter()
            out = execute_sql(sqls[key])
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            timings_ms.append(elapsed_ms)
            row_counts.append(len(out.get("rows") or []))
        report["results"][key] = {
            "timings_ms": [round(v, 2) for v in timings_ms],
            "median_ms": round(statistics.median(timings_ms), 2),
            "mean_ms": round(sum(timings_ms) / len(timings_ms), 2),
            "row_counts": row_counts,
        }
    return report


def _to_float(v: Any) -> float:
    try:
        return float(v)
    except Exception:
        return 0.0


def _build_compare(
    before_payload: dict[str, Any],
    after_payload: dict[str, Any],
    keys: list[str],
) -> dict[str, Any]:
    before_results = before_payload.get("results") if isinstance(before_payload, dict) else {}
    after_results = after_payload.get("results") if isinstance(after_payload, dict) else {}

    rows: list[dict[str, Any]] = []
    before_total = 0.0
    after_total = 0.0

    for key in keys:
        before_item = before_results.get(key, {}) if isinstance(before_results, dict) else {}
        after_item = after_results.get(key, {}) if isinstance(after_results, dict) else {}

        before_median = _to_float(before_item.get("median_ms"))
        after_median = _to_float(after_item.get("median_ms"))
        delta_ms = round(after_median - before_median, 2)
        improve_pct = round(((before_median - after_median) / before_median) * 100.0, 2) if before_median > 0 else None

        before_total += before_median
        after_total += after_median

        rows.append(
            {
                "key": key,
                "before_median_ms": round(before_median, 2),
                "after_median_ms": round(after_median, 2),
                "delta_ms": delta_ms,
                "improvement_pct": improve_pct,
            }
        )

    total_delta = round(after_total - before_total, 2)
    total_improve_pct = (
        round(((before_total - after_total) / before_total) * 100.0, 2)
        if before_total > 0
        else None
    )

    return {
        "before_params": before_payload.get("params"),
        "after_params": after_payload.get("params"),
        "keys": keys,
        "rows": rows,
        "summary": {
            "before_total_median_ms": round(before_total, 2),
            "after_total_median_ms": round(after_total, 2),
            "delta_total_ms": total_delta,
            "improvement_total_pct": total_improve_pct,
        },
    }


def _print_markdown_table(compare: dict[str, Any]) -> None:
    rows = compare.get("rows") or []
    print("| SQL Key | Before (ms) | After (ms) | delta_ms | improvement_pct |")
    print("|---|---:|---:|---:|---:|")
    for row in rows:
        improve = row.get("improvement_pct")
        improve_text = "-" if improve is None else f"{improve:.2f}%"
        print(
            f"| {row.get('key')} | "
            f"{row.get('before_median_ms'):.2f} | "
            f"{row.get('after_median_ms'):.2f} | "
            f"{row.get('delta_ms'):.2f} | "
            f"{improve_text} |"
        )

    s = compare.get("summary") or {}
    print()
    print(
        "TOTAL: "
        f"before={s.get('before_total_median_ms', 0.0):.2f} ms, "
        f"after={s.get('after_total_median_ms', 0.0):.2f} ms, "
        f"delta={s.get('delta_total_ms', 0.0):.2f} ms, "
        f"improve={s.get('improvement_total_pct', 0.0):.2f}%"
    )


def main() -> int:
    args = _parse_args()
    repo_root = Path(__file__).resolve().parents[2]

    before_path = Path(args.before_json).expanduser().resolve()
    before_payload = _read_json(before_path)

    if args.after_json:
        after_path = Path(args.after_json).expanduser().resolve()
        after_payload = _read_json(after_path)
    else:
        after_payload = _run_benchmark(args, repo_root)
        if args.save_after_json:
            _write_json(Path(args.save_after_json).expanduser().resolve(), after_payload)

    compare = _build_compare(before_payload, after_payload, list(args.keys))
    _print_markdown_table(compare)
    print()
    print(json.dumps(compare, ensure_ascii=False, indent=2))

    if args.save_compare_json:
        _write_json(Path(args.save_compare_json).expanduser().resolve(), compare)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
