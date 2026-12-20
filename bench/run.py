"""Benchmark runner for SnapText OCR engines (CER, WER, p50/p95 latency)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from statistics import mean, median

import jiwer
from PIL import Image

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.models import CaptureMode, OCROptions
from snaptext.core.normalize import normalize_unicode
from snaptext.engines.factory import build_default_registry

BENCH_DIR = Path(__file__).resolve().parent
DATASET_DIR = BENCH_DIR / "dataset"
RESULTS_DIR = BENCH_DIR / "results"


def _norm_for_eval(text: str) -> str:
    text = normalize_unicode(text, nfc=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return s[idx]


def run_benchmark() -> dict:
    meta_path = DATASET_DIR / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError("Run bench/generate_dataset.py first.")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    cfg = AppConfig(use_gpu=False)
    cm = ConfigManager()
    reg = build_default_registry(cfg, cm)

    pipelines = [
        ("ppocr_vi", "ppocr_vi", {}),
        ("vietocr", "vietocr", {}),
        ("tesseract_vie", "tesseract", {"tesseract_lang": "vie"}),
        ("tesseract_vie_eng", "tesseract", {"tesseract_lang": "vie+eng"}),
        ("winrt", "winrt", {}),
    ]

    summary: dict[str, dict] = {}
    for label, eng_name, extra in pipelines:
        eng = reg.get(eng_name)
        ok, reason = eng.is_available()
        if not ok:
            print(f"[SKIP] {label}: {reason}")
            continue
        eng.warmup()

        all_refs: list[str] = []
        all_hyps: list[str] = []
        latencies: list[float] = []
        per_cat: dict[str, dict] = {}

        for item in meta:
            img = Image.open(DATASET_DIR / item["image"]).convert("RGB")
            ref = _norm_for_eval((DATASET_DIR / item["truth"]).read_text(encoding="utf-8"))
            opts = OCROptions(mode=CaptureMode.TEXT, normalize_nfc=True, preprocess=True, extra=extra)
            res = eng.recognize(img, opts)
            hyp = _norm_for_eval(res.text)

            all_refs.append(ref)
            all_hyps.append(hyp)
            latencies.append(res.elapsed_ms)

            cat = item["category"]
            bucket = per_cat.setdefault(cat, {"refs": [], "hyps": [], "lat": []})
            bucket["refs"].append(ref)
            bucket["hyps"].append(hyp)
            bucket["lat"].append(res.elapsed_ms)

        overall_cer = jiwer.cer(all_refs, all_hyps) * 100.0
        overall_wer = jiwer.wer(all_refs, all_hyps) * 100.0
        cat_metrics = {}
        for cat, b in per_cat.items():
            cat_metrics[cat] = {
                "cer": round(jiwer.cer(b["refs"], b["hyps"]) * 100.0, 2),
                "wer": round(jiwer.wer(b["refs"], b["hyps"]) * 100.0, 2),
                "p50_ms": round(median(b["lat"]), 1),
            }

        summary[label] = {
            "cases": len(all_refs),
            "cer": round(overall_cer, 2),
            "wer": round(overall_wer, 2),
            "mean_ms": round(mean(latencies), 1),
            "p50_ms": round(median(latencies), 1),
            "p95_ms": round(_p95(latencies), 1),
            "by_category": cat_metrics,
        }
        print(
            f"{label:18s} | CER={overall_cer:5.2f}% | WER={overall_wer:5.2f}% | "
            f"p50={median(latencies):6.1f} ms | p95={_p95(latencies):6.1f} ms"
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    _write_markdown(summary, RESULTS_DIR / "summary.md")
    return summary


def _write_markdown(summary: dict[str, dict], out_path: Path) -> None:
    lines = [
        "# SnapText Benchmark Results (44 Screenshots, Laptop CPU)",
        "",
        "| Engine / Pipeline | Overall CER (%) | Overall WER (%) | p50 Latency (ms) | p95 Latency (ms) |",
        "|---|---:|---:|---:|---:|",
    ]
    for label, m in summary.items():
        lines.append(
            f"| `{label}` | {m['cer']:.2f}% | {m['wer']:.2f}% | {m['p50_ms']:.1f} | {m['p95_ms']:.1f} |"
        )
    lines.append("")
    lines.append("## CER (%) by Category")
    lines.append("")
    cats = sorted({c for m in summary.values() for c in m["by_category"]})
    lines.append("| Category | " + " | ".join(f"`{k}`" for k in summary) + " |")
    lines.append("|---|" + "|---:" * len(summary) + "|")
    for cat in cats:
        vals = [f"{summary[k]['by_category'][cat]['cer']:.2f}%" for k in summary]
        lines.append(f"| {cat} | " + " | ".join(vals) + " |")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    run_benchmark()
