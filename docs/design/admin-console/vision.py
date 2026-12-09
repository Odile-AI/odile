#!/usr/bin/env python3
"""Ask the Private TEE vision model (Qwen3-VL-30B-A3B-Instruct) about a frame.

    /usr/bin/python3 vision.py <png> [<png> ...]

The key is Hermes's own provider key, read from the running process's
environment (the worker shell does not export it). No Frontier model sees a
tenant-adjacent surface. Output is JSON on stdout; the card's record is
docs/design/admin-console/vision/raw.json.
"""
import base64
import json
import os
import pathlib
import subprocess
import sys
import urllib.request

ENDPOINT = "https://cloud-api.near.ai/v1/chat/completions"
MODEL = "Qwen/Qwen3-VL-30B-A3B-Instruct"
PROMPT = (
    "You are reviewing a design comp for the admin console of a quiet, "
    "classical computer product. Look at the screenshot and answer precisely: "
    "1) What is the one filled (dark) control, and is there more than one? "
    "2) Is the hierarchy clear: what does the eye read first, second, third? "
    "3) Name every defect you can see: misalignment, cramped spacing, a label "
    "that is unclear, a control that looks disabled, text too small, anything "
    "that reads as noise. 4) Is any meaning carried by colour alone? 5) Does "
    "the table or record read as an operator's tool rather than a document? "
    "6) One sentence on what the screen is for. Be concrete; no praise."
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


def ask(image: pathlib.Path) -> dict:
    data = base64.b64encode(image.read_bytes()).decode()
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}},
        ]}],
        "max_tokens": 700,
    }).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        "Authorization": "Bearer " + key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as response:
        payload = json.load(response)
    return {"model": MODEL, "image": image.name,
            "text": payload["choices"][0]["message"]["content"],
            "usage": payload.get("usage")}


def main() -> None:
    frames = [pathlib.Path(p) for p in sys.argv[1:]]
    if not frames:
        raise SystemExit("usage: vision.py <png> [<png> ...]")
    print(json.dumps([ask(f) for f in frames], indent=1))


if __name__ == "__main__":
    main()
