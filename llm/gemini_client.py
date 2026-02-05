from typing import Optional, Dict, Any, List
import os
import json
import requests
import inspect
from google import genai


class GeminiClient:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY not set in environment or constructor.")

        # Initialize SDK client
        self.client = genai.Client(api_key=self.api_key)

        # Accept either "models/..." or short model names
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")

        # Try to list models and normalize model name if possible
        try:
            available_raw = list(self.client.models.list())
            available: List[str] = []
            for m in available_raw:
                # m may be an object with .name or a dict; guard types
                name = None
                if hasattr(m, "name"):
                    name = getattr(m, "name")
                elif isinstance(m, dict) and "name" in m:
                    name = m.get("name")
                if isinstance(name, str):
                    available.append(name)

            if available:
                if self.model not in available:
                    # try to match by suffix safely
                    for mname in available:
                        if isinstance(mname, str) and mname.endswith(self.model):
                            self.model = mname
                            break
                if self.model not in available:
                    # warn and fallback to first available
                    print(f"[WARNING] Configured model '{self.model}' not in available list.")
                    print("Available models:", available)
                    self.model = available[0]
                    print(f"[INFO] Falling back to '{self.model}'")
        except Exception:
            # Listing may fail for some keys; continue and surface errors on generate
            pass

        # Inspect SDK method signature to know accepted parameter names
        try:
            sig = inspect.signature(self.client.models.generate_content)
            self._accepted_params = set(sig.parameters.keys())
        except Exception:
            self._accepted_params = set()

    def _sdk_call(self, kwargs: Dict[str, Any]):
        """Call the SDK generate_content with kwargs and return response object."""
        return self.client.models.generate_content(**kwargs)

    def _extract_text(self, response: Any) -> str:
        """Normalize different response shapes to a string (never returns None)."""
        # Preferred: response.text
        text = getattr(response, "text", None)
        if isinstance(text, str) and text:
            return text

        # Try candidates -> content -> parts -> text
        candidates = getattr(response, "candidates", None)
        if candidates:
            try:
                cand = candidates[0]
                content = None
                if isinstance(cand, dict):
                    content = cand.get("content")
                else:
                    content = getattr(cand, "content", None)
                if content:
                    parts = content.get("parts") if isinstance(content, dict) else getattr(content, "parts", None)
                    if parts and len(parts) > 0:
                        first = parts[0]
                        if isinstance(first, dict):
                            return first.get("text", "") or ""
                        return getattr(first, "text", "") or ""
            except Exception:
                pass

        # Try response.output or dict shapes
        out = getattr(response, "output", None)
        if isinstance(out, dict) and "text" in out:
            return out.get("text", "") or ""
        if isinstance(response, dict) and "output" in response and isinstance(response["output"], dict):
            return response["output"].get("text", "") or ""

        # Last resort: stringify the response
        try:
            return str(response) or ""
        except Exception:
            return ""

    def generate(
        self,
        prompt: str,
        max_output_tokens: int = 512,
        temperature: float = 0.0,
        **kwargs
    ) -> str:
        """
        Generate text from Gemini model.
        Adapts to multiple SDK signatures and falls back to REST if needed.
        Always returns a string (may be empty).
        """
        gen_cfg = {"maxOutputTokens": int(max_output_tokens), "temperature": float(temperature)}

        # Candidate variants to try (ordered)
        try_variants = [
            # 1) generation_config dict style
            {"model": self.model, "contents": prompt, "generation_config": gen_cfg, **kwargs},
            # 2) camelCase flat fields
            {"model": self.model, "contents": prompt, "maxOutputTokens": int(max_output_tokens), "temperature": float(temperature), **kwargs},
            # 3) snake_case flat fields
            {"model": self.model, "contents": prompt, "max_output_tokens": int(max_output_tokens), "temperature": float(temperature), **kwargs},
            # 4) minimal call
            {"model": self.model, "contents": prompt, **kwargs},
        ]

        last_exc: Optional[Exception] = None
        for variant in try_variants:
            # Filter to accepted params if we inspected the signature
            call_kwargs = variant
            if self._accepted_params:
                call_kwargs = {k: v for k, v in variant.items() if k in self._accepted_params}
                # Map 'contents' -> 'prompt' if needed
                if "contents" not in call_kwargs and "prompt" in self._accepted_params:
                    call_kwargs["prompt"] = variant.get("contents")

            try:
                resp = self._sdk_call(call_kwargs)
                return self._extract_text(resp)
            except TypeError as te:
                # signature mismatch; try next variant
                last_exc = te
                continue
            except Exception as e:
                # other runtime errors; record and continue to try other variants
                last_exc = e
                continue

        # SDK attempts failed; fallback to REST v1 generateContent
        try:
            return self._rest_generate(prompt, max_output_tokens, temperature)
        except Exception as e:
            raise RuntimeError(f"Gemini generate failed (SDK attempts): {last_exc}; REST fallback error: {e}")

    def _rest_generate(self, prompt: str, max_output_tokens: int, temperature: float) -> str:
        """
        Fallback REST call to v1 generateContent endpoint using API key.
        Tries both 'models/<name>' and plain '<name>' model paths.
        """
        model = self.model
        model_path = model if model.startswith("models/") else f"models/{model}"

        base = "https://generativelanguage.googleapis.com/v1"
        headers = {"Content-Type": "application/json"}
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": int(max_output_tokens), "temperature": float(temperature)}
        }

        # First attempt with model_path
        url = f"{base}/{model_path}:generateContent?key={self.api_key}"
        resp = requests.post(url, headers=headers, json=body, timeout=60)
        try:
            resp.raise_for_status()
        except Exception as e:
            # If first attempt failed and model_path differs from plain model, try plain model
            if model_path != model:
                url2 = f"{base}/{model}:generateContent?key={self.api_key}"
                resp2 = requests.post(url2, headers=headers, json=body, timeout=60)
                try:
                    resp2.raise_for_status()
                    data = resp2.json()
                    # parse candidates
                    if "candidates" in data and data["candidates"]:
                        cand = data["candidates"][0]
                        content = cand.get("content") if isinstance(cand, dict) else None
                        if content and isinstance(content, dict):
                            parts = content.get("parts")
                            if parts and isinstance(parts, list) and len(parts) > 0:
                                return parts[0].get("text", "") or ""
                    return json.dumps(data, ensure_ascii=False)
                except Exception:
                    raise RuntimeError(f"REST generate failed: {e}; second attempt: {resp2.text}")
            raise RuntimeError(f"REST generate failed: {e}; response: {resp.text}")

        data = resp.json()
        if "candidates" in data and data["candidates"]:
            cand = data["candidates"][0]
            content = cand.get("content") if isinstance(cand, dict) else None
            if content and isinstance(content, dict):
                parts = content.get("parts")
                if parts and isinstance(parts, list) and len(parts) > 0:
                    return parts[0].get("text", "") or ""
        return json.dumps(data, ensure_ascii=False)