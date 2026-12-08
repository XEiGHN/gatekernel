"""examples/live_adapter.py — Stdlib-only LLM adapter for gatekernel (OpenAI / Gemini / Ollama).

Usage:
    python3 examples/live_adapter.py --provider ollama --model llama3 --prompt "Summarize Policy POL-2026-04 Section 14.2."

All three providers are called through their OpenAI-compatible chat completions endpoint.
API keys are read from the environment (OPENAI_API_KEY or GEMINI_API_KEY); Ollama needs none.
Set LLM_API_URL to override the endpoint for any provider.
"""
import argparse
import json
import os
import urllib.request

from gatekernel import EnvironmentalKernel, RuleVerifier, Session, load_rules_file

PROVIDERS = {
    "gemini": {
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "key_env": "GEMINI_API_KEY",
        "model": "gemini-2.5-flash",
    },
    "openai": {
        "url": "https://api.openai.com/v1/chat/completions",
        "key_env": "OPENAI_API_KEY",
        "model": "gpt-4o-mini",
    },
    "ollama": {
        "url": "http://localhost:11434/v1/chat/completions",
        "key_env": None,
        "model": "llama3",
    },
}


def make_generate(provider: str, model: str):
    cfg = PROVIDERS[provider]
    url = os.getenv("LLM_API_URL", cfg["url"])
    headers = {"Content-Type": "application/json"}
    if cfg["key_env"]:
        key = os.getenv(cfg["key_env"], "")
        if not key:
            raise SystemExit(f"Set {cfg['key_env']} to use the {provider} provider.")
        headers["Authorization"] = f"Bearer {key}"

    def live_generate(context: str, prompt: str) -> str:
        payload = json.dumps({
            "model": model,
            "messages": [
                {"role": "system", "content": context},
                {"role": "user", "content": prompt},
            ],
        }).encode()
        req = urllib.request.Request(url, data=payload, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())["choices"][0]["message"]["content"]

    return live_generate


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one gated LLM step through gatekernel.")
    parser.add_argument("--provider", choices=sorted(PROVIDERS), default="ollama")
    parser.add_argument("--model", help="Model name (defaults to a sensible model for the provider).")
    parser.add_argument("--prompt", required=True, help="Prompt to send to the model.")
    parser.add_argument("--rules", default="rules/example_rules.json", help="Path to a JSON rules file.")
    parser.add_argument("--db", default="gatekernel_live.db", help="Path to the SQLite audit database.")
    args = parser.parse_args()

    generate = make_generate(args.provider, args.model or PROVIDERS[args.provider]["model"])
    kernel = EnvironmentalKernel(args.db)
    verifier = RuleVerifier(kernel, rules=load_rules_file(args.rules))
    session = Session(kernel, verifier)
    session.boot(budget_chars=2000)
    print(json.dumps(session.step(generate, args.prompt), indent=2))


if __name__ == "__main__":
    main()
