import json
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_URL = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
MODEL_NAME = re.compile(r"models/(gemini-[a-z0-9]+(?:[.-][a-z0-9]+)*)")
SPECIALIZED_MODELS = {"audio", "computer", "embedding", "image", "live", "tts"}


class GeminiError(ValueError):
    pass


class ModelUnavailable(GeminiError):
    pass


def _http_error(error):
    code = error.code
    with error:
        try:
            details = json.loads(error.read(8192)).get("error", {})
        except (OSError, AttributeError, ValueError):
            details = {}
    if not isinstance(details, dict):
        details = {}
    message = str(details.get("message", "")).lower()
    if code in (401, 403) or (code == 400 and "api key" in message):
        return GeminiError("Gemini отклонил ключ. Проверьте его в настройках.")
    if code == 429:
        return ModelUnavailable("Лимит Gemini исчерпан.")
    if code == 404 or code in (500, 502, 503, 504):
        return ModelUnavailable(f"Модель Gemini недоступна (HTTP {code}).")
    if code == 400 and any(
        field in message
        for field in (
            "response schema",
            "response_schema",
            "response mime",
            "response_mime_type",
            "responsejsonschema",
            "structured output",
            "json mode",
            "not supported for this model",
        )
    ):
        return ModelUnavailable("Модель не поддерживает параметры запроса.")
    return GeminiError(f"Gemini вернул ошибку {code}.")


def _request(url, api_key, deadline, payload=None, timeout=12):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise GeminiError("Gemini не ответил вовремя.")
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, data=data)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    request.add_unredirected_header("x-goog-api-key", api_key)
    try:
        with urlopen(request, timeout=min(remaining, timeout)) as response:
            result = json.load(response)
    except HTTPError as error:
        raise _http_error(error) from None
    except TimeoutError:
        raise ModelUnavailable("Gemini не ответил вовремя.") from None
    except (URLError, OSError):
        raise GeminiError("Не удалось связаться с Gemini.") from None
    except ValueError:
        raise GeminiError("Gemini вернул нечитаемый ответ.") from None
    if not isinstance(result, dict):
        raise GeminiError("Gemini вернул нечитаемый ответ.")
    return result


def _model_priority(model):
    parts = model.split("-")
    return (
        model != DEFAULT_MODEL,
        bool({"preview", "exp", "experimental"} & set(parts)),
        "flash" not in parts,
        "lite" not in parts,
    )


def _list_models(api_key, deadline, images=False):
    models = set()
    page_token = ""
    seen_tokens = set()
    while True:
        params = {"pageSize": 100}
        if page_token:
            params["pageToken"] = page_token
        result = _request(f"{API_URL}?{urlencode(params)}", api_key, deadline)
        try:
            for item in result.get("models", []):
                match = MODEL_NAME.fullmatch(item.get("name", ""))
                if match and "generateContent" in item.get("supportedGenerationMethods", []):
                    model = match[1]
                    if images and ("image" in model.split("-") or "nano-banana" in model):
                        models.add(model)
                    elif (
                        not images
                        and "nano-banana" not in model
                        and not SPECIALIZED_MODELS.intersection(model.split("-"))
                    ):
                        models.add(model)
        except (AttributeError, TypeError):
            raise GeminiError("Gemini вернул нечитаемый список моделей.") from None
        page_token = result.get("nextPageToken")
        if not page_token or page_token in seen_tokens:
            break
        seen_tokens.add(page_token)
    return sorted(models, key=lambda model: (_model_priority(model), model))


def generate_text(api_key, payload):
    api_key = api_key.strip()
    if not api_key or any(not 33 <= ord(char) <= 126 for char in api_key):
        raise GeminiError("Введите ключ Gemini без пробелов и недопустимых символов.")
    deadline = monotonic() + 30
    models = _list_models(api_key, deadline)
    if not models:
        raise GeminiError("Для этого ключа Gemini не вернул текстовых моделей.")

    last_error = None
    for model in models:
        try:
            result = _request(f"{API_URL}/{model}:generateContent", api_key, deadline, payload)
        except ModelUnavailable as error:
            last_error = error
            continue
        try:
            parts = result["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        except (AttributeError, IndexError, KeyError, TypeError):
            text = ""
        if not text.strip():
            raise GeminiError("Gemini не вернул текст.")
        return text, model

    raise GeminiError(f"Не удалось получить ответ ни от одной модели. {last_error}")


def check_key(api_key):
    payload = {"contents": [{"parts": [{"text": "Ответь одним словом: ок."}]}]}
    _, model = generate_text(api_key, payload)
    return model


def generate_image(api_key, prompt):
    import base64

    deadline = monotonic() + 100
    models = _list_models(api_key, deadline, images=True)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    reason = "Для этого ключа нет доступных моделей иллюстрации."
    for model in models:
        try:
            result = _request(f"{API_URL}/{model}:generateContent", api_key, deadline, payload, timeout=90)
        except ModelUnavailable as error:
            reason = (
                "Исчерпан лимит на иллюстрации Gemini. Можно задать текстовый вопрос."
                if "Лимит" in str(error)
                else str(error)
            )
            continue
        try:
            for part in result["candidates"][0]["content"]["parts"]:
                inline = part.get("inlineData", {})
                if inline.get("mimeType") in ("image/png", "image/jpeg", "image/webp") and not part.get(
                    "thought"
                ):
                    return "Иллюстрация к фрагменту", model, base64.b64decode(inline["data"], validate=True)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError):
            pass
        raise GeminiError("Gemini не прислал иллюстрацию. Попробуйте другой фрагмент.")
    raise GeminiError(reason)
