# agents/verifier.py
import json
from typing import Dict, Any, List, Optional
from jsonschema import validate, ValidationError


class Verifier:
    def __init__(self):
        pass

    def _sanitize_tool_result(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """
        Return a sanitized shallow copy of a tool result.
        - Remove 'raw' by default (caller controls inclusion).
        - Normalize weather fields and repository items.
        - Coerce numeric types where appropriate.
        """
        if not isinstance(result, dict):
            return {}

        sanitized: Dict[str, Any] = dict(result)  # shallow copy

        # Normalize repository items if present (GitHub)
        if "items" in sanitized and isinstance(sanitized["items"], list):
            clean_items = []
            for it in sanitized["items"]:
                if not isinstance(it, dict):
                    continue
                # prefer normalized keys, fall back to raw keys
                name = it.get("name") or it.get("full_name") or ""
                url = it.get("url") or it.get("html_url") or ""
                # stars may be under different keys
                stars = it.get("stars")
                if stars is None:
                    stars = it.get("stargazers_count") or it.get("watchers_count") or 0
                try:
                    stars = int(stars or 0)
                except Exception:
                    stars = 0
                description = (it.get("description") or "").strip()
                clean_items.append({
                    "name": name,
                    "url": url,
                    "stars": stars,
                    "description": description
                })
            sanitized["items"] = clean_items

        # Normalize weather fields
        if "temperature" in sanitized:
            try:
                sanitized["temperature"] = float(sanitized["temperature"]) if sanitized["temperature"] is not None else None
            except Exception:
                sanitized["temperature"] = None

        if "humidity" in sanitized:
            try:
                sanitized["humidity"] = int(sanitized["humidity"]) if sanitized["humidity"] is not None else None
            except Exception:
                sanitized["humidity"] = None

        if "condition" in sanitized:
            cond = sanitized.get("condition")
            sanitized["condition"] = cond.strip() if isinstance(cond, str) else cond

        if "location" in sanitized:
            loc = sanitized.get("location")
            sanitized["location"] = loc.strip() if isinstance(loc, str) else loc

        return sanitized

    def assemble_final(self, plan: Dict[str, Any], exec_results: List[Dict[str, Any]], include_raw: bool = False) -> Dict[str, Any]:
        """
        Build the final structured output from execution results.
        - include_raw: when True, keep the 'raw' field inside tool results; otherwise remove it.
        """
        repos: List[Dict[str, Any]] = []
        weather_info: Dict[str, Any] = {}

        # First sanitize each tool result
        sanitized_exec: List[Dict[str, Any]] = []
        for res in exec_results:
            res_copy = dict(res)
            result = res_copy.get("result")
            if isinstance(result, dict):
                sanitized = self._sanitize_tool_result(result)
                # include raw only when explicitly requested
                if include_raw and "raw" in result:
                    sanitized["raw"] = result.get("raw")
                res_copy["result"] = sanitized
            sanitized_exec.append(res_copy)

        # Build final from sanitized execution
        for res in sanitized_exec:
            if res.get("status") != "success":
                continue
            tool = (res.get("tool") or "").lower()
            result = res.get("result") or {}

            # GitHub results
            if "github" in tool or tool.startswith("github"):
                items = result.get("items", [])
                for it in items:
                    repos.append({
                        "name": it.get("name"),
                        "url": it.get("url"),
                        "stars": int(it.get("stars") or 0),
                        "description": it.get("description", "")
                    })

            # Weather results
            if "weather" in tool or tool.startswith("get_current") or "get_current" in tool:
                weather_info = {
                    "location": result.get("location"),
                    "temperature": result.get("temperature"),
                    "condition": result.get("condition"),
                    "humidity": result.get("humidity")
                }

        final = {
            "details": [
                {
                    "repositories": repos,
                    "weather_info": weather_info
                }
            ],
            "result_summary": f"Found {len(repos)} repositories and fetched weather for {weather_info.get('location')}"
        }
        return final

    def validate_against_schema(self, plan_schema: Dict[str, Any], final_obj: Dict[str, Any]) -> (bool, Optional[str]): # type: ignore
        if not plan_schema:
            return True, None
        try:
            validate(instance=final_obj, schema=plan_schema)
            return True, None
        except ValidationError as e:
            return False, str(e)

    def verify(self, plan: Dict[str, Any], exec_results: List[Dict[str, Any]], include_raw: bool = False) -> Dict[str, Any]:
        """
        Assemble and validate final output.
        - include_raw: pass True to keep raw API responses in the assembled result (for debugging).
        Returns the final object or a dict with validation info if validation fails.
        """
        final_obj = self.assemble_final(plan, exec_results, include_raw=include_raw)
        ok, err = self.validate_against_schema(plan.get("output_schema", {}), final_obj)
        if not ok:
            return {"validation": "failed", "error": err, "assembled": final_obj}
        return final_obj