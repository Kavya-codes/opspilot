"""UNTESTED in the build sandbox (no network). Real Gemini/Groq clients that map HTTP 429 -> RateLimited.
Set GEMINI_API_KEY / GROQ_API_KEY and model names via env. Check each SDK's current docs for model names."""
import os
from .llm import LLMRouter, RateLimited

def _gemini():
    from google import genai
    from google.genai import errors
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
    def call(prompt):
        try:
            return client.models.generate_content(model=model, contents=prompt).text
        except errors.APIError as e:
            if getattr(e, "code", None) == 429:
                raise RateLimited() from e
            raise
    return call

def _groq():
    import groq
    client = groq.Groq(api_key=os.environ["GROQ_API_KEY"])
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
    def call(prompt):
        try:
            r = client.chat.completions.create(model=model, messages=[{"role": "user", "content": prompt}])
            return r.choices[0].message.content
        except groq.RateLimitError as e:
            raise RateLimited() from e
    return call

def build_router():
    providers = []
    if os.getenv("GEMINI_API_KEY"):
        providers.append(("gemini", _gemini()))
    if os.getenv("GROQ_API_KEY"):
        providers.append(("groq", _groq()))
    return LLMRouter(providers)       # empty router => deterministic templates (still works)
