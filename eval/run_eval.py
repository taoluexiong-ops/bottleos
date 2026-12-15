"""BottleOS Stage 1 Sample Wine Menu benchmark runner (#13 fixed: isolated outputs + non-zero exit on failures)."""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent / "services" / "api"
sys.path.insert(0, str(API_DIR))

from httpx import ASGITransport, AsyncClient  # noqa: E402
from app.main import app  # noqa: E402

SUPPORTED_INPUT_SUFFIXES = {".txt", ".csv", ".xlsx", ".xls", ".pdf", ".jpg", ".jpeg", ".png", ".webp"}


async def run_benchmark(
    provider: str,
    country: str,
    dataset_dir: Path,
    output_dir: Path,
) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p
        for p in dataset_dir.glob("*")
        if p.is_file()
        and not p.name.startswith(".")
        and p.suffix.lower() in SUPPORTED_INPUT_SUFFIXES
    )
    print(f"[BottleOS Eval] provider={provider} | country={country} | files={len(files)}")
    if not files:
        print("No sample wine menus found in eval/datasets/. Drop .txt/.csv/.xlsx/.pdf/.jpg/.png files there.")
        return 0

    failures = 0
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://eval") as client:
        for path in files:
            start = time.perf_counter()
            if path.suffix.lower() == ".txt":
                resp = await client.post(
                    "/api/v1/ingest/parse",
                    data={"text": path.read_text(encoding="utf-8"), "country_code": country},
                    headers={"X-LLM-Provider": provider, "X-Dev-Tier": "beta"},
                )
            else:
                resp = await client.post(
                    "/api/v1/ingest/parse",
                    data={"country_code": country},
                    files={"file": (path.name, path.read_bytes())},
                    headers={"X-LLM-Provider": provider, "X-Dev-Tier": "beta"},
                )
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            if resp.status_code != 200:
                failures += 1
                print(f"  [FAIL] {path.name}: HTTP {resp.status_code} - {resp.text}")
                continue
            body = resp.json()
            tb = body["tier_breakdown"]
            print(
                f"  [OK] {path.name} ({elapsed_ms}ms) -> total={body['total_count']} "
                f"(T1={tb['tier1_count']}, T2={tb['tier2_count']}, T3={tb['tier3_count']}, OOS={tb['out_of_scope_count']})"
            )
            out_path = output_dir / f"{path.stem}.{provider}.parsed.json"
            out_path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")

    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BottleOS wine menu evaluation")
    parser.add_argument("--provider", choices=["gemini", "openai", "mock"], default="gemini")
    parser.add_argument("--country", default="CN")
    parser.add_argument("--dataset-dir", type=Path, default=Path(__file__).parent / "datasets")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).parent / "outputs")
    args = parser.parse_args()
    exit_code = asyncio.run(run_benchmark(args.provider, args.country, args.dataset_dir, args.output_dir))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
