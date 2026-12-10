"""AI Usage Monitor - Python tracking client (single file, standard library only).

Records token usage for every model call and sends it to the AI Usage Monitor
(http://127.0.0.1:3099/api/events by default). It never raises into your code and never
blocks it: events go out on a background thread, and if the dashboard is down they are
appended to ~/.local/share/ai-usage/spool/ and imported when it comes back.

Two ways to use it:

    import ai_usage
    ai_usage.install(project="vr-construction")      # patch the SDKs: openai, groq, anthropic,
                                                     # google.generativeai, google.genai, ollama
    with ai_usage.tag(feature="planner"):             # optional: label calls made in this block
        client.chat.completions.create(...)

    ai_usage.record(provider="replicate", model="firtoz/trellis", seconds=41.2)   # by hand

SDKs imported after install() are patched as soon as they are imported. Streaming calls
are not counted automatically; record them by hand from the final message.

Settings (environment): AI_USAGE_URL, AI_USAGE_PROJECT, AI_USAGE_FEATURE,
AI_USAGE_SPOOL (directory), AI_USAGE_DISABLED=1. Only token counts and model names are
sent, never prompts, responses or keys.
"""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import functools
import importlib.abc
import json
import os
import queue
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone

__all__ = ["install", "record", "tag", "flush", "from_openai", "from_anthropic", "from_gemini", "from_ollama"]

URL = os.environ.get("AI_USAGE_URL", "http://127.0.0.1:3099/api/events")
SPOOL_DIR = os.environ.get("AI_USAGE_SPOOL", os.path.expanduser("~/.local/share/ai-usage/spool"))
DISABLED = os.environ.get("AI_USAGE_DISABLED") == "1"

_project = os.environ.get("AI_USAGE_PROJECT") or os.path.basename(os.getcwd()) or "unknown"
_feature = contextvars.ContextVar("ai_usage_feature", default=os.environ.get("AI_USAGE_FEATURE"))
_suppress = contextvars.ContextVar("ai_usage_suppress", default=False)
_q: "queue.Queue[dict | None]" = queue.Queue(maxsize=5000)
_worker: threading.Thread | None = None
_lock = threading.Lock()


# --------------------------------------------------------------------------- sending
def _spool(events: list[dict]) -> None:
    """Append ``events`` to this process's spool file, for the monitor to import later."""
    try:
        os.makedirs(SPOOL_DIR, exist_ok=True)
        with open(os.path.join(SPOOL_DIR, f"py-{os.getpid()}.jsonl"), "a", encoding="utf-8") as f:
            for ev in events:
                f.write(json.dumps(ev) + "\n")
    except Exception:
        pass


def _post(events: list[dict]) -> bool:
    """Send ``events`` to the monitor. Returns whether it took them."""
    try:
        req = urllib.request.Request(URL, data=json.dumps(events).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


def _run() -> None:
    """The sender thread: batch queued events and post them (spooling what fails) until told to stop."""
    while True:
        ev = _q.get()
        if ev is None:
            return
        batch = [ev]
        while len(batch) < 100:
            try:
                nxt = _q.get_nowait()
            except queue.Empty:
                break
            if nxt is None:
                _q.put(None)
                break
            batch.append(nxt)
        if not _post(batch):
            _spool(batch)


def _ensure_worker() -> None:
    """Start the sender thread if it isn't running."""
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, name="ai-usage", daemon=True)
            _worker.start()


def flush(timeout: float = 3.0) -> None:
    """Send what is queued (called automatically at exit). Anything left is spooled."""
    deadline = time.time() + timeout
    while not _q.empty() and time.time() < deadline:
        time.sleep(0.05)
    left = []
    while True:
        try:
            ev = _q.get_nowait()
        except queue.Empty:
            break
        if ev is not None:
            left.append(ev)
    if left:
        _spool(left)


atexit.register(flush)


def record(provider: str, model: str, *, input_tokens: int = 0, output_tokens: int = 0,
           cached_input_tokens: int = 0, audio_input_tokens: int = 0, reasoning_tokens: int = 0,
           seconds: float = 0, requests: int = 1, ok: bool = True, feature: str | None = None,
           project: str | None = None, cost_usd: float | None = None, meta: dict | None = None) -> None:
    """Queue one usage event. input_tokens is the whole prompt (cached/audio are part of it)."""
    if DISABLED:
        return
    try:
        ev = {
            "event_uid": str(uuid.uuid4()),
            "ts": datetime.now(timezone.utc).isoformat(),
            "project": project or _project,
            "feature": feature or _feature.get(),
            "provider": provider, "model": str(model or "unknown"),
            "input_tokens": int(input_tokens or 0), "output_tokens": int(output_tokens or 0),
            "cached_input_tokens": int(cached_input_tokens or 0), "audio_input_tokens": int(audio_input_tokens or 0),
            "reasoning_tokens": int(reasoning_tokens or 0), "seconds": float(seconds or 0),
            "requests": int(requests), "ok": bool(ok),
        }
        if cost_usd is not None:
            ev["cost_usd"] = float(cost_usd)
        if meta:
            ev["meta"] = meta
        _ensure_worker()
        _q.put_nowait(ev)
    except Exception:
        pass


@contextlib.contextmanager
def tag(feature: str | None = None):
    """Label every call made inside the block: with ai_usage.tag(feature="planner"): ..."""
    tok = _feature.set(feature)
    try:
        yield
    finally:
        _feature.reset(tok)


# --------------------------------------------------------------------------- usage extractors
def _g(obj, *names, default=0):
    """Read a field from an SDK object or a dict, trying several names."""
    for n in names:
        if obj is None:
            return default
        v = obj.get(n) if isinstance(obj, dict) else getattr(obj, n, None)
        if v is not None:
            return v
    return default


def from_openai(resp) -> dict:
    """Token counts from an OpenAI-style response (OpenAI, Groq): input, output and cached input."""
    u = _g(resp, "usage", default=None)
    if u is None:
        return {}
    pd = _g(u, "prompt_tokens_details", default=None)
    cd = _g(u, "completion_tokens_details", default=None)
    return {
        "input_tokens": _g(u, "prompt_tokens", "input_tokens"),
        "output_tokens": _g(u, "completion_tokens", "output_tokens"),
        "cached_input_tokens": _g(pd, "cached_tokens") if pd is not None else 0,
        "audio_input_tokens": _g(pd, "audio_tokens") if pd is not None else 0,
        "reasoning_tokens": _g(cd, "reasoning_tokens") if cd is not None else 0,
    }


def from_anthropic(msg) -> dict:
    """Token counts from an Anthropic message: input, output, cache reads and writes."""
    u = _g(msg, "usage", default=None)
    if u is None:
        return {}
    cache_read = _g(u, "cache_read_input_tokens") or 0
    cache_write = _g(u, "cache_creation_input_tokens") or 0
    return {
        "input_tokens": (_g(u, "input_tokens") or 0) + cache_read + cache_write,
        "cached_input_tokens": cache_read,
        "output_tokens": _g(u, "output_tokens") or 0,
    }


def from_gemini(resp) -> dict:
    """google.generativeai and google.genai responses (usage_metadata), or REST JSON (usageMetadata)."""
    u = _g(resp, "usage_metadata", "usageMetadata", default=None)
    if u is None:
        return {}
    thoughts = _g(u, "thoughts_token_count", "thoughtsTokenCount") or 0
    audio = 0
    for d in _g(u, "prompt_tokens_details", "promptTokensDetails", default=None) or []:
        mod = str(_g(d, "modality", default="")).upper()
        if mod.endswith("AUDIO"):
            audio += _g(d, "token_count", "tokenCount") or 0
    return {
        "input_tokens": _g(u, "prompt_token_count", "promptTokenCount") or 0,
        "cached_input_tokens": _g(u, "cached_content_token_count", "cachedContentTokenCount") or 0,
        "audio_input_tokens": audio,
        # Gemini bills thinking tokens as output; candidates_token_count leaves them out.
        "output_tokens": (_g(u, "candidates_token_count", "candidatesTokenCount") or 0) + thoughts,
        "reasoning_tokens": thoughts,
    }


def from_ollama(resp) -> dict:
    """Token counts from an Ollama response."""
    return {"input_tokens": _g(resp, "prompt_eval_count") or 0, "output_tokens": _g(resp, "eval_count") or 0}


# --------------------------------------------------------------------------- SDK patching
def _provider_from_base_url(client, default: str) -> str:
    """The provider an OpenAI-compatible ``client`` talks to, from its base URL, else ``default``."""
    try:
        base = str(getattr(client, "base_url", "") or "")
    except Exception:
        base = ""
    b = base.lower()
    if "groq.com" in b:
        return "groq"
    if "x.ai" in b:
        return "xai"
    if "api.openai.com" in b or not b:
        return default
    if ":11434" in b or "ollama" in b:
        return "ollama"
    if "generativelanguage.googleapis.com" in b:
        return "google"
    if "anthropic.com" in b:
        return "anthropic"
    return "other"


def _wrap(cls, name: str, provider_of, model_of, extract, is_async: bool) -> None:
    """Patch method ``name`` of ``cls`` to record each call's usage (``provider_of``, ``model_of``, ``extract`` read it)."""
    orig = getattr(cls, name, None)
    if orig is None or getattr(orig, "__ai_usage__", False):
        return

    def note(self, args, kwargs, resp, ok):
        """Record one finished call (``ok``: it returned ``resp``) unless it streamed or recording is suppressed."""
        try:
            if _suppress.get() or kwargs.get("stream"):
                return
            usage = extract(resp) if ok else {}
            record(provider_of(self), model_of(self, args, kwargs, resp), ok=ok, **usage)
        except Exception:
            pass

    if is_async:
        @functools.wraps(orig)
        async def wrapper(self, *args, **kwargs):
            """Call the patched method and record its usage."""
            try:
                resp = await orig(self, *args, **kwargs)
            except Exception:
                note(self, args, kwargs, None, False)
                raise
            note(self, args, kwargs, resp, True)
            return resp
    else:
        @functools.wraps(orig)
        def wrapper(self, *args, **kwargs):
            """Call the patched method and record its usage."""
            try:
                resp = orig(self, *args, **kwargs)
            except Exception:
                note(self, args, kwargs, None, False)
                raise
            note(self, args, kwargs, resp, True)
            return resp
    wrapper.__ai_usage__ = True
    setattr(cls, name, wrapper)


def _kw_model(self, args, kwargs, resp):
    """The model a call named, else the one its response names."""
    return kwargs.get("model") or _g(resp, "model", default=None) or "unknown"


def _patch_openai_like(mod_name: str, default_provider: str) -> None:
    """Patch the chat and responses methods of SDK ``mod_name`` (openai, groq)."""
    mod = sys.modules.get(mod_name)
    if mod is None:
        return
    try:
        comp = __import__(f"{mod_name}.resources.chat.completions", fromlist=["Completions"])
    except Exception:
        return
    if default_provider == "openai":   # the OpenAI SDK is also pointed at Groq, Ollama, LM Studio ...
        prov = lambda self: _provider_from_base_url(getattr(self, "_client", None), default_provider)
    else:
        prov = lambda self: default_provider
    _wrap(getattr(comp, "Completions", None), "create", prov, _kw_model, from_openai, False)
    _wrap(getattr(comp, "AsyncCompletions", None), "create", prov, _kw_model, from_openai, True)
    try:
        emb = __import__(f"{mod_name}.resources.embeddings", fromlist=["Embeddings"])
        _wrap(getattr(emb, "Embeddings", None), "create", prov, _kw_model, from_openai, False)
        _wrap(getattr(emb, "AsyncEmbeddings", None), "create", prov, _kw_model, from_openai, True)
    except Exception:
        pass


def _patch_anthropic() -> None:
    """Patch the Anthropic SDK's messages.create."""
    try:
        m = __import__("anthropic.resources.messages", fromlist=["Messages"])
    except Exception:
        return
    prov = lambda self: "anthropic"
    _wrap(getattr(m, "Messages", None), "create", prov, _kw_model, from_anthropic, False)
    _wrap(getattr(m, "AsyncMessages", None), "create", prov, _kw_model, from_anthropic, True)


def _patch_generativeai() -> None:
    """Patch google.generativeai's GenerativeModel.generate_content."""
    gm = sys.modules.get("google.generativeai")
    cls = getattr(gm, "GenerativeModel", None) if gm else None
    if cls is None:
        return
    model = lambda self, a, k, r: str(getattr(self, "model_name", "") or "unknown")
    _wrap(cls, "generate_content", lambda s: "google", model, from_gemini, False)
    _wrap(cls, "generate_content_async", lambda s: "google", model, from_gemini, True)


def _patch_genai() -> None:
    """Patch google.genai's Models.generate_content."""
    try:
        m = __import__("google.genai.models", fromlist=["Models"])
    except Exception:
        return
    _wrap(getattr(m, "Models", None), "generate_content", lambda s: "google", _kw_model, from_gemini, False)
    _wrap(getattr(m, "AsyncModels", None), "generate_content", lambda s: "google", _kw_model, from_gemini, True)


def _patch_ollama() -> None:
    """Patch the Ollama client's chat and generate (sync and async)."""
    m = sys.modules.get("ollama")
    if m is None:
        return
    for cls_name, is_async in (("Client", False), ("AsyncClient", True)):
        cls = getattr(m, cls_name, None)
        for meth in ("chat", "generate", "embed"):
            _wrap(cls, meth, lambda s: "ollama", _kw_model, from_ollama, is_async)


_PATCHERS = {
    "openai": lambda: _patch_openai_like("openai", "openai"),
    "groq": lambda: _patch_openai_like("groq", "groq"),
    "anthropic": _patch_anthropic,
    "google.generativeai": _patch_generativeai,
    "google.genai": _patch_genai,
    "ollama": _patch_ollama,
}


class _PostImportHook(importlib.abc.MetaPathFinder):
    """Patches an SDK right after it is first imported, so install() costs nothing up front."""

    def find_spec(self, name, path, target=None):
        """Patch SDK ``name`` right after it is imported; other modules are left to the next finder."""
        if name not in _PATCHERS:
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(name, path, target)
            if spec is not None and spec.loader is not None and hasattr(spec.loader, "exec_module"):
                loader, orig = spec.loader, spec.loader.exec_module

                def exec_module(module, _orig=orig, _name=name):
                    """Run the module, then patch it."""
                    _orig(module)
                    try:
                        _PATCHERS[_name]()
                    except Exception:
                        pass

                try:
                    loader.exec_module = exec_module
                except Exception:
                    return None
                return spec
        return None


_installed = False


def install(project: str | None = None) -> None:
    """Patch every supported SDK (already imported or imported later). Safe to call twice."""
    global _project, _installed
    if project:
        _project = project
    if DISABLED or _installed:
        return
    _installed = True
    for name, patch in _PATCHERS.items():
        if name in sys.modules:
            try:
                patch()
            except Exception:
                pass
    sys.meta_path.insert(0, _PostImportHook())
