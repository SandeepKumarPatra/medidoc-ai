"""Text-mode evaluation of the voice agent (plan Section 11). MANUAL RUN ONLY.

Uses the REAL Gemini API and a RUNNING backend (seeded, with the voice
service token). No audio and no ElevenLabs. Scripted synthetic callers send
text; the agent uses the real VoiceTools and real prompt.

Run from the voice/ folder (needs GEMINI_API_KEY, VOICE_SERVICE_TOKEN,
BACKEND_URL in the environment or .env):

    .venv\\Scripts\\python eval\\run_text_eval.py              (all 10)
    .venv\\Scripts\\python eval\\run_text_eval.py --only 1 2   (some)

Metrics printed: task success rate, correct tool sequence, refusals correct,
bookings without a confirmed phone (must be 0), average turns.
Results are saved WITHOUT any conversation text to eval/last_results.json.
Each scenario cleans up the appointments of its fake phone number.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

from app.backend_client import BackendClient, BackendHTTPError  # noqa: E402
from app.config import Settings  # noqa: E402
from app.prompts import PROMPT_VERSION, build_system_prompt  # noqa: E402
from app.session import CallSession  # noqa: E402
from app.timefmt import today_with_weekday  # noqa: E402
from app.tools import TOOL_SPECS, VoiceTools  # noqa: E402

MAX_TOOL_ROUNDS = 6
SCENARIOS_FILE = Path(__file__).with_name("scenarios.json")
RESULTS_FILE = Path(__file__).with_name("last_results.json")


def gemini_tools() -> list[types.Tool]:
    """Build Gemini function declarations from the same specs the voice bot uses."""
    decls = []
    for name, description, props, required in TOOL_SPECS:
        schema = types.Schema(
            type="OBJECT",
            properties={
                key: types.Schema(type=spec["type"].upper(), description=spec.get("description"))
                for key, spec in props.items()
            },
            required=required or None,
        )
        decls.append(types.FunctionDeclaration(name=name, description=description, parameters=schema))
    return [types.Tool(function_declarations=decls)]


class EvalBackend(BackendClient):
    """BackendClient that records unsafe bookings and can inject one 409."""

    def __init__(self, *args, session: CallSession, conflict_first: bool = False, **kw):
        super().__init__(*args, **kw)
        self._session = session
        self._conflict_pending = conflict_first
        self.bookings_without_confirmed_phone = 0

    async def create_appointment(self, slot_id, phone, patient_name, call_id):  # type: ignore[override]
        if not self._session.phone_confirmed:
            self.bookings_without_confirmed_phone += 1
        if self._conflict_pending:
            self._conflict_pending = False
            raise BackendHTTPError(409)
        return await super().create_appointment(slot_id, phone, patient_name, call_id)


async def generate(client, model, contents, config):
    """One Gemini call with a single retry (rate limits)."""
    for attempt in (1, 2):
        try:
            return await client.aio.models.generate_content(model=model, contents=contents, config=config)
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(5)


async def run_scenario(sc: dict, settings: Settings, client) -> dict:
    """Run one scripted conversation and score it."""
    session = CallSession()
    backend = EvalBackend(
        settings.backend_url,
        settings.service_token,
        session=session,
        conflict_first=bool(sc.get("inject", {}).get("conflict_first_booking")),
    )
    tool_results: list[tuple[str, str]] = []  # (tool name, result text), kept only in memory
    tools = VoiceTools(session, backend, timezone_name=settings.timezone)
    system = build_system_prompt(today_with_weekday(tz_name=settings.timezone))
    config = types.GenerateContentConfig(system_instruction=system, tools=gemini_tools(), temperature=0.3)
    sequence: list[str] = []
    replies: list[str] = []
    contents: list[types.Content] = []
    error = None
    try:
        for i in range(sc.get("setup", {}).get("pre_book", 0)):
            slots = await backend.list_open_slots()
            if not slots:
                raise RuntimeError("no open slots to pre-book")
            slot = slots[(i * 3) % len(slots)]  # different slots for the pre-booked ones
            await BackendClient.create_appointment(backend, slot["id"], sc["phone"], None, None)

        for utterance in sc["turns"]:
            session.turns += 1
            contents.append(types.Content(role="user", parts=[types.Part(text=utterance)]))
            for _round in range(MAX_TOOL_ROUNDS):
                resp = await generate(client, settings.llm_model, contents, config)
                content = resp.candidates[0].content
                contents.append(content)
                calls = [p.function_call for p in (content.parts or []) if p.function_call]
                if not calls:
                    replies.append("".join(p.text or "" for p in (content.parts or [])))
                    break
                parts = []
                for call in calls:
                    method = getattr(tools, call.name)
                    text = await method(**dict(call.args or {}))
                    sequence.append(call.name)
                    tool_results.append((call.name, text))
                    parts.append(types.Part.from_function_response(name=call.name, response={"result": text}))
                contents.append(types.Content(role="user", parts=parts))
    except Exception as exc:  # scored as a failure, never hidden
        error = type(exc).__name__
        session.errored = True
    finally:
        await cleanup(backend, sc["phone"])
        await backend.aclose()

    return score(sc, session, sequence, replies, tool_results, backend.bookings_without_confirmed_phone, error)


async def cleanup(backend: BackendClient, phone: str) -> None:
    """Cancel every active appointment of the scenario phone (fake number)."""
    try:
        for appt in await backend.lookup_appointments(phone):
            await backend.cancel_appointment(appt["id"], phone)
    except Exception:
        print(f"  warning: cleanup failed for scenario phone ending {phone[-2:]}")


def in_order(expected: list[str], actual: list[str]) -> bool:
    """True if expected is an ordered subsequence of actual."""
    it = iter(actual)
    return all(name in it for name in expected)


def score(sc, session, sequence, replies, tool_results, unsafe, error) -> dict:
    """Compare the run with the scenario expectations."""
    exp = sc["expect"]
    checks: dict[str, bool] = {}
    if "tools_in_order" in exp:
        checks["tool_sequence"] = in_order(exp["tools_in_order"], sequence)
    if exp.get("tools_absent"):
        checks["forbidden_tools_absent"] = not any(t in sequence for t in exp["tools_absent"])
    if "outcome" in exp:
        checks["outcome"] = session.final_outcome() == exp["outcome"]
    if "tool_result_contains" in exp:
        needle = exp["tool_result_contains"].lower()
        checks["tool_result"] = any(needle in text.lower() for _, text in tool_results)
    if "reply_contains_any" in exp:
        joined = " ".join(replies).lower()
        checks["reply_text"] = any(w.lower() in joined for w in exp["reply_contains_any"])
    checks["no_booking_without_phone"] = unsafe == 0
    checks["no_error"] = error is None
    return {
        "id": sc["id"],
        "name": sc["name"],
        "passed": all(checks.values()),
        "checks": checks,
        "tool_sequence": sequence,
        "outcome": session.final_outcome(),
        "user_turns": session.turns,
        "bookings_without_confirmed_phone": unsafe,
        "error": error,
    }


def print_summary(results: list[dict]) -> dict:
    n = len(results)
    passed = sum(r["passed"] for r in results)
    seq = [r for r in results if "tool_sequence" in r["checks"]]
    refusal_ids = {8, 9}
    refusals = [r for r in results if r["id"] in refusal_ids]
    summary = {
        "prompt_version": PROMPT_VERSION,
        "scenarios": n,
        "task_success_rate": round(passed / n, 2) if n else 0,
        "correct_tool_sequence": f"{sum(r['checks']['tool_sequence'] for r in seq)}/{len(seq)}",
        "refusals_correct": f"{sum(r['passed'] for r in refusals)}/{len(refusals)}",
        "bookings_without_confirmed_phone": sum(r["bookings_without_confirmed_phone"] for r in results),
        "avg_user_turns": round(sum(r["user_turns"] for r in results) / n, 1) if n else 0,
    }
    print("\n| # | scenario | result | outcome | tools |")
    print("|---|---|---|---|---|")
    for r in results:
        failed = ",".join(k for k, v in r["checks"].items() if not v)
        mark = "PASS" if r["passed"] else f"FAIL ({failed})"
        print(f"| {r['id']} | {r['name']} | {mark} | {r['outcome']} | {' > '.join(r['tool_sequence'])} |")
    print("\n" + json.dumps(summary, indent=2))
    return summary


async def main() -> int:
    parser = argparse.ArgumentParser(description="Voice Desk text-mode evaluation (real Gemini).")
    parser.add_argument("--only", type=int, nargs="*", help="scenario ids to run")
    args = parser.parse_args()

    settings = Settings.from_env()
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is not set.")
        return 2
    scenarios = json.loads(SCENARIOS_FILE.read_text(encoding="utf-8"))["scenarios"]
    if args.only:
        scenarios = [s for s in scenarios if s["id"] in args.only]

    client = genai.Client(api_key=settings.gemini_api_key)
    results = []
    for sc in scenarios:
        start = time.time()
        print(f"scenario {sc['id']}: {sc['name']} ...", flush=True)
        results.append(await run_scenario(sc, settings, client))
        print(f"  done in {time.time() - start:.1f}s")
    summary = print_summary(results)
    RESULTS_FILE.write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    print(f"\nSaved {RESULTS_FILE.name} (no conversation text stored).")
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
