"""Check the AI setup without ever printing the key.

    cd backend
    uv run python -m scripts.ai_check          # which provider/model is active, is a key set?
    uv run python -m scripts.ai_check --ping   # one tiny real Groq call, schema-validated
"""

import asyncio
import sys

from app.ai.client import AIError, GroqProvider
from app.ai.validation import schema_errors
from app.core.config import get_settings


async def main() -> int:
    settings = get_settings()
    key = settings.groq_api_key.get_secret_value() if settings.groq_api_key else ""
    print(f"AI_PROVIDER        = {settings.ai_provider}")
    print(f"GROQ_API_KEY       = {'set (' + str(len(key)) + ' characters)' if key else 'not set'}"
          + ("" if not key or key.startswith("gsk_") else "  ⚠ Groq keys usually start "
             "with gsk_"))
    print(f"GROQ_MODEL         = {settings.groq_model}")
    print(f"active provider    = {settings.active_ai_provider}")
    if "--ping" not in sys.argv:
        return 0
    if settings.active_ai_provider != "groq":
        print("Not pinging: mock mode (set AI_PROVIDER=groq and GROQ_API_KEY in backend/.env).")
        return 1
    provider = GroqProvider(settings)
    try:
        result = await provider.complete_json(
            task="ping",
            system='Reply with JSON only: {"questions": [{"type": "true-false", "prompt": '
                   '"Is the sky blue on a clear day?", "options": ["True", "False"], '
                   '"answer": 0, "explanation": "Sunlight scatters.", "topic": "Science", '
                   '"difficulty": 1}]}',
            user="Return exactly that JSON object.")
    except AIError as error:
        print(f"ping failed: {error.reason}")
        return 1
    problems = schema_errors("quiz", result.data)
    print(f"ping ok: model={result.model} latency={result.latency_ms} ms "
          f"tokens={result.total_tokens} schema={'valid' if not problems else problems}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
