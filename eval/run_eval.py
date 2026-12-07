"""BottleOS Stage 1 Sample Wine Menu benchmark runner (wired to /api/v1/ingest/parse in Sprint 2)."""

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BottleOS wine menu evaluation")
    parser.add_argument("--provider", choices=["gemini", "openai", "mock"], default="gemini")
    parser.add_argument("--dataset-dir", type=Path, default=Path(__file__).parent / "datasets")
    args = parser.parse_args()

    files = sorted(p for p in args.dataset_dir.glob("*") if not p.name.startswith("."))
    print(f"[BottleOS Eval] provider={args.provider} | datasets_found={len(files)}")
    if not files:
        print("No sample wine menus found in eval/datasets/ yet. Add PDF/Excel/TXT/Image files to evaluate.")


if __name__ == "__main__":
    main()
