import asyncio
import json
import statistics
import time
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.ai.extraction.engine import extract_order_from_transcript
from app.database.seed import seed_database
from app.database.session import Base
from app.models import Restaurant
from sqlalchemy import select


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
EVAL_DATASET_PATH = ROOT_DIR / "fixtures" / "multilingual_eval_100.json"


def _effective_mods(item: dict) -> set[str]:
    mods = {c.strip().casefold() for c in (item.get("customizations") or []) if str(c).strip()}
    for note in (item.get("notes") or "").split(";"):
        if note.strip():
            mods.add(note.strip().casefold())
    return mods


def _canonical_signature(items: list[dict]) -> list[tuple[str, int, tuple[str, ...]]]:
    rows = []
    for it in items:
        code = it["item_code"]
        qty = int(it["quantity"])
        mods = tuple(sorted(_effective_mods(it)))
        rows.append((code, qty, mods))
    return sorted(rows)


def _evaluate_dataset(dataset: list[dict], tmp_db_path: Path) -> dict:
    async_url = f"sqlite+aiosqlite:///{tmp_db_path.as_posix()}"
    engine = create_async_engine(async_url, echo=False, future=True, connect_args={"check_same_thread": False})
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)

    async def _run() -> dict:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_maker() as db:
            await seed_database(db)
            rest = (await db.execute(select(Restaurant))).scalars().first()
            assert rest is not None

            latencies_ms: list[float] = []
            exact_matches = 0
            total_expected_items = 0
            matched_item_codes = 0
            exact_qty_items = 0
            total_expected_custs = 0
            matched_custs = 0
            correction_cases = 0
            correction_exact = 0
            duplicate_cases = 0
            clarification_expected = 0
            clarification_predicted = 0
            clarification_exact = 0
            failures: list[dict] = []

            by_dialect: dict[str, dict[str, int]] = {}

            for case in dataset:
                dialect = case["dialect_tag"]
                by_dialect.setdefault(dialect, {"total": 0, "exact": 0})
                by_dialect[dialect]["total"] += 1

                t0 = time.perf_counter()
                res = await extract_order_from_transcript(
                    db,
                    restaurant_id=rest.id,
                    transcript=case["transcript"],
                    language=case["language"],
                    existing_items=None,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                latencies_ms.append(elapsed_ms)

                exp_sig = _canonical_signature(case["expected_items"])
                act_sig = _canonical_signature(res["items"])
                exp_unavail = sorted(case["expected_unavailable_codes"])
                act_unavail = sorted(u["item_code"] for u in res.get("unavailable_items", []))
                exp_clar = bool(case["expected_requires_clarification"])
                act_clar = bool(res.get("requires_clarification"))

                if exp_clar:
                    clarification_expected += 1
                if act_clar:
                    clarification_predicted += 1
                if exp_clar == act_clar:
                    clarification_exact += 1

                is_exact = (exp_sig == act_sig) and (exp_unavail == act_unavail) and (exp_clar == act_clar)
                if is_exact:
                    exact_matches += 1
                    by_dialect[dialect]["exact"] += 1
                else:
                    failures.append(
                        {
                            "id": case["id"],
                            "dialect": dialect,
                            "category": case["category"],
                            "transcript": case["transcript"],
                            "expected": exp_sig,
                            "actual": act_sig,
                            "exp_clar": exp_clar,
                            "act_clar": act_clar,
                            "exp_unavail": exp_unavail,
                            "act_unavail": act_unavail,
                        }
                    )

                if case.get("has_correction"):
                    correction_cases += 1
                    if is_exact:
                        correction_exact += 1

                # Duplicate extraction check: extra unexpected quantities/lines when not clarify/service
                exp_total_qty = sum(i["quantity"] for i in case["expected_items"])
                act_total_qty = sum(i["quantity"] for i in res["items"])
                if not exp_clar and act_total_qty > exp_total_qty:
                    duplicate_cases += 1

                # Granular item, quantity, and customization recall
                act_pool = list(res["items"])
                for exp_it in case["expected_items"]:
                    total_expected_items += 1
                    exp_code = exp_it["item_code"]
                    exp_qty = int(exp_it["quantity"])
                    exp_mods = {c.strip().casefold() for c in exp_it.get("customizations", [])}
                    total_expected_custs += len(exp_mods)

                    # Match candidate line by code + closest mod overlap
                    cands = [x for x in act_pool if x["item_code"] == exp_code]
                    if cands:
                        matched_item_codes += 1
                        best = max(cands, key=lambda c: len(_effective_mods(c) & exp_mods))
                        act_pool.remove(best)
                        if int(best["quantity"]) == exp_qty:
                            exact_qty_items += 1
                        matched_custs += len(_effective_mods(best) & exp_mods)

        await engine.dispose()
        n = len(dataset)
        sorted_lat = sorted(latencies_ms)
        p95_idx = min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))
        return {
            "total_conversations": n,
            "exact_order_accuracy": round(exact_matches / n, 4),
            "exact_matches": exact_matches,
            "menu_item_accuracy": round(matched_item_codes / max(1, total_expected_items), 4),
            "quantity_accuracy": round(exact_qty_items / max(1, total_expected_items), 4),
            "customization_accuracy": round(matched_custs / max(1, total_expected_custs), 4) if total_expected_custs else 1.0,
            "correction_handling_accuracy": round(correction_exact / max(1, correction_cases), 4) if correction_cases else 1.0,
            "duplicate_extraction_rate": round(duplicate_cases / n, 4),
            "clarification_rate_predicted": round(clarification_predicted / n, 4),
            "clarification_accuracy": round(clarification_exact / n, 4),
            "mean_latency_ms": round(statistics.mean(latencies_ms), 2),
            "p95_latency_ms": round(sorted_lat[p95_idx], 2),
            "by_dialect": by_dialect,
            "failures": failures,
        }

    return asyncio.run(_run())


def test_multilingual_benchmark_dataset_100_plus(tmp_path: Path):
    dataset = json.loads(EVAL_DATASET_PATH.read_text(encoding="utf-8"))
    assert len(dataset) >= 100

    metrics = _evaluate_dataset(dataset, tmp_path / "ai_benchmark.db")
    print("\n=== DETERMINISTIC MULTILINGUAL AI BENCHMARK (TEXT ONLY, NO LIVE STT/LLM) ===")
    print(json.dumps({k: v for k, v in metrics.items() if k != "failures"}, indent=2, ensure_ascii=False))
    if metrics["failures"]:
        print("FAILURES:", json.dumps(metrics["failures"], indent=2, ensure_ascii=False))

    assert metrics["exact_order_accuracy"] >= 0.85, f"Too many extraction misses: {metrics['failures']}"
    assert metrics["duplicate_extraction_rate"] <= 0.05
