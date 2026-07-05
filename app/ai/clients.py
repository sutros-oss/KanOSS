import os

from openai import AsyncOpenAI

replic_ai = AsyncOpenAI(
    api_key=os.getenv("AI_INTEGRATIONS_OPENAI_API_KEY", "missing-key"),
    base_url=os.getenv("AI_INTEGRATIONS_OPENAI_BASE_URL"),
)

# The JS version wraps fetch to strip leading whitespace from minimax/openrouter
# responses before the OpenAI SDK parses them. httpx/json.loads (used here) already
# tolerate leading whitespace, so no equivalent wrapper is needed.
minimax_ai = AsyncOpenAI(
    api_key=os.getenv("MINIMAX_KEY", "missing-key"),
    base_url="https://openrouter.ai/api/v1",
)

AI_MODEL = "minimax/minimax-m2.5"
