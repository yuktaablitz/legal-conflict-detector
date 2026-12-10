"""One chat call for the whole app.

Uses Google Gemini when GEMINI_API_KEY is set (environment or Streamlit secrets), which is how the hosted demo runs.
Otherwise it uses a local model through Ollama (OLLAMA_MODEL, default "mistral"), as in local development.
"""

import os


def _secret(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st

        return st.secrets.get(name, default)
    except Exception:
        return default


def backend_name() -> str:
    return f"Gemini ({_secret('GEMINI_MODEL', 'gemini-2.5-flash')})" if _secret("GEMINI_API_KEY") else \
        f"Ollama ({os.getenv('OLLAMA_MODEL', 'mistral')}, local)"


def chat(prompt: str) -> str:
    key = _secret("GEMINI_API_KEY")
    if key:
        from google import genai

        client = genai.Client(api_key=key)
        response = client.models.generate_content(model=_secret("GEMINI_MODEL", "gemini-2.5-flash"), contents=prompt)
        return response.text.strip()

    import ollama

    response = ollama.chat(model=os.getenv("OLLAMA_MODEL", "mistral"), messages=[{"role": "user", "content": prompt}])
    return response["message"]["content"].strip()
