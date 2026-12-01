"""Asks Claude for a second look at the data. Claude only reads and answers: the request carries no tools, so it can't
move money, post to Tally, send email or change any file. A person reads the answer and decides.

Settings live in Streamlit Secrets, never in this public repo:

    [anthropic]
    api_key = "sk-ant-..."
    model = "claude-opus-5-5"        # optional

Without a key the app works exactly as before: no second-look tab, and nothing is sent anywhere.
Data goes to Anthropic's API only when someone presses Run or Ask.
"""
from __future__ import annotations

DEFAULT_MODEL = "claude-opus-5-5"
# USD per million tokens for the default model (input, output, cache write, cache read), for the cost shown on the page
PRICE = {"claude-opus-5-5": (4.00, 20.00, 5.00, 0.20)}


def config(st) -> dict:
    try:
        a = dict(st.secrets.get("anthropic", {}))
    except Exception:
        a = {}
    return dict(key=str(a.get("api_key", "")).strip(), model=str(a.get("model", "") or DEFAULT_MODEL).strip())


def ready(cfg: dict) -> bool:
    return bool(cfg.get("key"))


def _cost(model: str, usage) -> float:
    pin, pout, pwrite, pread = PRICE.get(model, PRICE[DEFAULT_MODEL])
    g = lambda k: float(getattr(usage, k, 0) or 0)  # noqa: E731
    return (g("input_tokens") * pin + g("output_tokens") * pout + g("cache_creation_input_tokens") * pwrite
            + g("cache_read_input_tokens") * pread) / 1e6


def _ask_claude(cfg: dict, context: str, task: str, schema, effort: str, max_tokens: int):
    """One request: the data as a cached system block, the task as the user turn, the answer as validated JSON.
    Returns (parsed answer or None, meta dict, error message or "")."""
    import anthropic

    client = anthropic.Anthropic(api_key=cfg["key"], timeout=300.0, max_retries=2)
    meta = dict(model=cfg["model"], tokens=0, cost_usd=0.0, served_by=cfg["model"])
    try:
        with client.beta.messages.stream(
            model=cfg["model"],
            max_tokens=max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",                      # if the model declines, the API retries on a fallback model
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            system=[{"type": "text", "text": context, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": task}],
            output_format=schema,
        ) as stream:
            msg = stream.get_final_message()
    except anthropic.AuthenticationError:
        return None, meta, "The Anthropic API key in the app's Secrets was rejected. Check [anthropic] api_key."
    except anthropic.PermissionDeniedError:
        return None, meta, "This API key isn't allowed to use that model."
    except anthropic.NotFoundError:
        return None, meta, f"The model {cfg['model']} wasn't found. Check [anthropic] model in Secrets."
    except anthropic.RateLimitError:
        return None, meta, "Claude is busy right now (rate limit). Try again in a minute."
    except anthropic.APIStatusError as e:
        return None, meta, f"Claude's API returned an error ({e.status_code}). Try again shortly."
    except anthropic.APIConnectionError:
        return None, meta, "Couldn't reach Claude's API (network). Try again shortly."
    except Exception as e:  # e.g. an answer that didn't fit the format
        return None, meta, f"Claude's answer couldn't be read ({type(e).__name__}). Try again."
    u = msg.usage
    meta.update(tokens=int((u.input_tokens or 0) + (u.output_tokens or 0) + (u.cache_read_input_tokens or 0)
                           + (u.cache_creation_input_tokens or 0)),
                cost_usd=round(_cost(cfg["model"], u), 4), served_by=msg.model)
    if msg.stop_reason == "refusal":
        return None, meta, "Claude declined to answer this one."
    if msg.stop_reason == "max_tokens":
        return None, meta, "Claude ran out of room before finishing. Try again."
    if msg.parsed_output is None:
        return None, meta, "Claude's answer didn't come back in the expected format. Try again."
    return msg.parsed_output, meta, ""


def review(cfg: dict, context: str):
    from recon.second_look import REVIEW_TASK, Review
    return _ask_claude(cfg, context, REVIEW_TASK, Review, effort="high", max_tokens=32000)


def ask(cfg: dict, context: str, question: str):
    from recon.second_look import ASK_TASK, Answer
    return _ask_claude(cfg, context, f"{ASK_TASK}\n{question.strip()[:1000]}", Answer, effort="medium", max_tokens=16000)
