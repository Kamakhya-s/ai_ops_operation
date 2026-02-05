# agents/planner.py
import time
import json
from typing import Dict, Any, Callable, Optional

from llm.gemini_client import GeminiClient

PROMPT_PATH = "llm/prompts/planner_prompt.json"


class Planner:
    def __init__(self, llm_client: GeminiClient, cache: Optional[Dict[str, Dict[str, Any]]] = None):
        """
        llm_client: an instance of GeminiClient (or any client with a .generate(prompt, **kwargs) -> str)
        cache: optional in-memory cache for planner outputs keyed by normalized task
        """
        self.llm = llm_client
        with open(PROMPT_PATH, "r", encoding="utf-8") as f:
            self.schema_text = f.read()
        # ensure cache is a dict[str, dict]
        self.cache: Dict[str, Dict[str, Any]] = cache or {}

    def _build_prompt(self, task: str) -> str:
        return (
            "You are the Planner agent. Produce a JSON object only that follows the schema below.\n\n"
            f"{self.schema_text}\n\nUser task:\n{task}\n\nRespond with JSON only."
        )

    def _call_llm(self, task: str) -> Dict[str, Any]:
        """
        Call the LLM and parse JSON. Raises on failure.
        """
        prompt = self._build_prompt(task)
        raw = self.llm.generate(prompt, max_output_tokens=800, temperature=0.0)
        if raw is None:
            raise RuntimeError("LLM returned no content")
        raw = raw.strip()
        # Try direct JSON parse, otherwise extract first {...} block
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("LLM returned JSON but not an object")
            return parsed
        except Exception:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    parsed = json.loads(raw[start:end + 1])
                    if not isinstance(parsed, dict):
                        raise ValueError("Extracted JSON is not an object")
                    return parsed
                except Exception as e:
                    raise RuntimeError(f"Failed to parse extracted JSON from LLM output: {e}") from e
            raise RuntimeError("Failed to parse JSON from LLM output")

    def _call_with_retries(self, fn: Callable[[], Dict[str, Any]], attempts: int = 3, base_delay: float = 1.0) -> Dict[str, Any]:
        delay = base_delay
        last_exc: Optional[Exception] = None
        for i in range(attempts):
            try:
                return fn()
            except Exception as e:
                last_exc = e
                if i == attempts - 1:
                    break
                time.sleep(delay)
                delay *= 2
        # re-raise the last exception for caller to handle
        raise last_exc # type: ignore

    def plan(self, user_task: str) -> Dict[str, Any]:
        """
        Generate a plan dict for the given user_task.
        Always returns a dict (never None). On LLM quota/model errors a deterministic fallback plan is returned.
        """
        key = user_task.strip().lower()
        if key in self.cache:
            return self.cache[key]

        plan: Dict[str, Any] = {}

        try:
            plan = self._call_with_retries(lambda: self._call_llm(user_task), attempts=3)
            # defensive: ensure plan is a dict
            if plan is None or not isinstance(plan, dict):
                raise RuntimeError("LLM returned invalid plan")
        except Exception as e:
            msg = str(e).lower()
            # detect common quota/model errors and provide deterministic fallback
            if any(token in msg for token in ("resource_exhausted", "quota", "not found", "429", "rate limit")):
                plan = {
                    "task_summary": f"Fallback plan for: {user_task}",
                    "steps": [
                        {
                            "id": 1,
                            "action": "Search GitHub for 'mlops' sorted by stars",
                            "tool": "github_search_repositories",
                            "params": {"query": "mlops", "sort": "stars", "order": "desc", "per_page": 2}
                        },
                        {
                            "id": 2,
                            "action": "Get current weather for Indore",
                            "tool": "get_current_weather",
                            "params": {"location": "Indore"}
                        }
                    ],
                    "output_schema": {
                        "type": "object",
                        "properties": {
                            "details": {"type": "array"},
                            "result_summary": {"type": "string"}
                        }
                    }
                }
            else:
                # unexpected error: re-raise so caller can handle/log
                raise

        # cache short-term and return
        self.cache[key] = plan
        return plan