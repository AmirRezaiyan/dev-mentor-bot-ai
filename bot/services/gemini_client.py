import asyncio
import logging
import importlib
from asgiref.sync import sync_to_async
from django.conf import settings

logger = logging.getLogger(__name__)

_genai_mod = None
_import_errs = []
for mod_path in ("google.genai", "google_genai", "google.generativeai", "google.generativeai_v1"):
    try:
        mod = importlib.import_module(mod_path)
        _genai_mod = mod
        break
    except Exception as exc:
        _import_errs.append((mod_path, exc))

API_KEY = getattr(settings, "GEMINI_API_KEY", None)
DEFAULT_MODEL = getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")

if API_KEY:
    logger.info("Gemini API key appears configured (will attempt calls).")
else:
    logger.info("Gemini API key not configured; AI calls will likely be rejected or limited.")

if _genai_mod and API_KEY:
    try:
        configure = getattr(_genai_mod, "configure", None)
        if callable(configure):
            configure(api_key=API_KEY)
    except Exception:
        logger.debug("genai configure failed; will try client-based creation")


async def call_gemini(
    prompt: str,
    preferred_model: str | None = None,
    *,
    telegram_id: int | None = None,
) -> str:
    """
    Robust wrapper supporting several genai SDK shapes.
    Returns raw text or an error message.
    """
    if telegram_id is not None:
        from bot.services.ai_rate_limit_service import (
            AI_RATE_LIMIT_MESSAGE,
            AI_RATE_LIMIT_UNAVAILABLE_MESSAGE,
            allow_ai_request,
        )

        allowed = await allow_ai_request(telegram_id)
        if allowed is False:
            return AI_RATE_LIMIT_MESSAGE
        if allowed is None:
            return AI_RATE_LIMIT_UNAVAILABLE_MESSAGE

    if _genai_mod is None:
        msgs = ", ".join([p for p, _ in _import_errs])
        return f"⚠️ Gemini SDK not available ({msgs}). Set GEMINI_API_KEY and install google.genai." \
               " Ensure your environment has a supported SDK."

    model = preferred_model or DEFAULT_MODEL
    timeout_seconds = getattr(settings, "AI_REQUEST_TIMEOUT", 12)
    timeout_ms = max(1, int(timeout_seconds * 1000))

    def _sync_call():
        client = None
        try:
            mod = _genai_mod

            Client = getattr(mod, "Client", None)
            if Client:
                client_kwargs = {"http_options": {"timeout": timeout_ms}}
                if API_KEY:
                    client_kwargs["api_key"] = API_KEY
                client = Client(**client_kwargs)
                models_attr = getattr(client, "models", None)
                generate_content = getattr(models_attr, "generate_content", None)
                if not callable(generate_content):
                    raise RuntimeError(
                        "Google Gen AI Client does not expose models.generate_content"
                    )
                resp = generate_content(model=model, contents=[prompt])
                text = getattr(resp, "text", None)
                if text:
                    return text.strip()
                gens = getattr(resp, "generations", None)
                if gens:
                    return getattr(gens[0], "text", str(gens[0])).strip()
                return str(resp)

            try:
                models_attr = getattr(mod, "models", None)
                if models_attr and hasattr(models_attr, "generate_content"):
                    resp = models_attr.generate_content(model=model, contents=[prompt])
                    text = getattr(resp, "text", None)
                    if text:
                        return text.strip()
                    gens = getattr(resp, "generations", None)
                    if gens:
                        return getattr(gens[0], "text", str(gens[0])).strip()
                    return str(resp)
            except Exception:
                pass

            if hasattr(mod, "generate_text"):
                resp = mod.generate_text(model=model, prompt=prompt)
                return getattr(resp, "text", str(resp)).strip()
            if hasattr(mod, "generate"):
                resp = mod.generate(model=model, prompt=prompt)
                return getattr(resp, "text", str(resp)).strip()

            for name in ("generate_text", "generate_content", "generate"):
                fn = getattr(mod, name, None)
                if callable(fn):
                    try:
                        resp = fn(model=model, prompt=prompt)
                        return getattr(resp, "text", str(resp)).strip()
                    except TypeError:
                        try:
                            resp = fn(prompt)
                            return getattr(resp, "text", str(resp)).strip()
                        except Exception:
                            pass

            return "⚠️ هیچ متد سازگاری برای تولید متن در SDK یافت نشد."

        except Exception as exc:
            logger.exception("Gemini generation failed: %s", exc)
            return f"⚠️ خطا در فراخوانی Gemini: {exc}"
        finally:
            close = getattr(client, "close", None) if client is not None else None
            if callable(close):
                try:
                    close()
                except Exception:
                    logger.warning("Failed to close Gemini SDK client", exc_info=True)

    try:
        result = await asyncio.wait_for(
            sync_to_async(_sync_call, thread_sensitive=False)(),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError:
        logger.warning("Gemini generation timed out after %s seconds", timeout_seconds)
        return "⚠️ Gemini request timed out."
    return result
