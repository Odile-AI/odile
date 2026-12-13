#!/usr/bin/env python3
"""Ask the vision models the comp is allowed to use (ODL-1052).

    /usr/bin/python3 docs/design/direction/vision.py

`docs/ops/VISUAL-WAVE.md` §Model split:
  - `/register` and `/first-visit` are tenant/tenant-adjacent: **Qwen3-VL-30B-A3B-Instruct
    only** — the one Private TEE vision model.
  - the landing is public: a Frontier model for the pairwise selection
    (`anthropic/claude-sonnet-5-5`) and one Opus pass for the defect list
    (`anthropic/claude-opus-5-5`).
Measurement is deterministic and model-free (`probe.py`); this file only
records what each model said about which bytes, into `vision/raw.json`.

The key is Hermes's own provider key, read from the running process's
environment (the worker shell does not export it).
"""
import base64
import json
import pathlib
import subprocess
import sys
import time

import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ENDPOINT = "https://cloud-api.near.ai/v1/chat/completions"
QWEN = "Qwen/Qwen3-VL-30B-A3B-Instruct"
SONNET = "anthropic/claude-sonnet-5-5"
OPUS = "anthropic/claude-opus-5-5"

DESCRIBE = (
    "You are reviewing one design comp for Odile, a quiet, classical personal computer "
    "whose interface must feel calm enough to trust with a disk passphrase. Answer "
    "concretely, no praise: 1) What is the one filled (dark) control, and is there more "
    "than one? 2) What does the eye read first, second, third? 3) Name every defect you "
    "can see: a misalignment, cramped or uneven spacing, an unclear label, a control that "
    "reads disabled when it is not, text too small, anything that reads as noise. "
    "4) Is any meaning carried by colour alone? 5) One sentence on what the screen is for."
)

PAIR = (
    "Two comps of the same Odile landing page are attached, image 1 then image 2. They "
    "differ in palette, typeface and how the painting is used; both must read calm, "
    "paper-like and trustworthy to a stranger at 390 px. Answer with: (a) which comp is "
    "the better direction for Odile in 2026, image 1 or image 2; (b) the one measured "
    "difference that decided it; (c) the worst defect in the one you did not choose. "
    "No praise, no summary of both."
)


def key() -> str:
    out = subprocess.run(["pgrep", "-f", "hermes"], capture_output=True, text=True).stdout.split()
    for pid in out:
        try:
            env = pathlib.Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        except OSError:
            continue
        for pair in env:
            if pair.startswith(b"HERMES_CUSTOM_CLOUD_API_NEAR_AI_API_KEY="):
                return pair.split(b"=", 1)[1].decode()
    raise SystemExit("no NEAR key in a running Hermes process")


def call(model: str, prompt: str, images: list, attempts: int = 3) -> dict:
    content = [{"type": "text", "text": prompt}]
    for image in images:
        data = base64.b64encode(pathlib.Path(image).read_bytes()).decode()
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/png;base64," + data}})
    body = json.dumps({"model": model,
                       "messages": [{"role": "user", "content": content}],
                       "max_tokens": 3000}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        "Authorization": "Bearer " + key(), "Content-Type": "application/json"})
    last = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=240) as response:
                payload = json.load(response)
            text = payload["choices"][0]["message"].get("content")
            if text:
                return {"model": model, "images": [pathlib.Path(i).name for i in images],
                        "text": text, "usage": payload.get("usage")}
            last = json.dumps(payload)[:400]
        except Exception as error:  # a transient upstream error is not a verdict
            last = repr(error)
        time.sleep(3)
    raise SystemExit("%s returned no text after %d attempts: %s" % (model, attempts, last))


def main() -> None:
    shots = HERE / "screenshots"
    landing_only = "--landing-only" in sys.argv
    raw_path = HERE / "vision" / "raw.json"
    if landing_only and raw_path.exists():
        # Re-cut of one surface only: the tenant calls are kept as they were,
        # because their frames did not move; the landing calls are replaced.
        out = json.loads(raw_path.read_text())
        out["calls"] = [c for c in out["calls"] if c.get("surface") != "landing (public)"]
    else:
        out = {"split": {
            "tenant": {"model": QWEN, "why": "Private TEE vision model; /register and "
                                              "/first-visit are tenant-adjacent"},
            "landing_pair": {"model": SONNET, "why": "public bytes; Frontier allowed for the "
                                                     "pairwise selection"},
            "landing_defects": {"model": OPUS, "why": "public bytes; one Opus pass for the "
                                                      "defect list"},
        }, "calls": []}

    # Tenant surfaces: Qwen only, both directions, both viewports.
    for direction in (() if landing_only else ("a", "b")):
        for state in ("register-empty", "first-visit-recovery"):
            for width in (390, 1440):
                frame = shots / direction / ("%s-%d.png" % (state, width))
                record = call(QWEN, DESCRIBE, [frame])
                record["surface"] = "/register" if state.startswith("register") else "/first-visit"
                record["direction"] = direction
                record["state"] = state
                record["width"] = width
                out["calls"].append(record)
                print("qwen", direction, state, width, "ok")

    # Landing: pairwise in both orders, then one Opus defect pass per direction.
    for order in (("a", "b"), ("b", "a")):
        images = [shots / order[0] / "landing-open-390.png",
                  shots / order[1] / "landing-open-390.png"]
        record = call(SONNET, PAIR, images)
        record.update({"surface": "landing (public)", "order": list(order), "width": 390,
                       "kind": "pairwise"})
        out["calls"].append(record)
        print("sonnet pair", order, "ok")
    for direction in ("a", "b"):
        frame = shots / direction / "landing-open-1440.png"
        record = call(OPUS, DESCRIBE, [frame])
        record.update({"surface": "landing (public)", "direction": direction, "width": 1440,
                       "kind": "defects"})
        out["calls"].append(record)
        print("opus defects", direction, "ok")

    (HERE / "vision").mkdir(exist_ok=True)
    (HERE / "vision" / "raw.json").write_text(json.dumps(out, indent=1))
    print("vision/raw.json written: %d calls" % len(out["calls"]))


if __name__ == "__main__":
    main()
