import time
from typing import Dict, Any, List, Callable, Optional


class Executor:
    def __init__(self, tools: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]]):
        """
        tools: mapping from planner tool name -> callable that accepts params dict and returns dict
        """
        self.tools = tools

    def execute_plan(self, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Execute each step in the planner's plan.
        Returns a list of execution results with status and result or error.
        """
        steps = plan.get("steps", []) or []
        execution_results: List[Dict[str, Any]] = []

        for step in steps:
            step_id = step.get("id")
            tool_name = step.get("tool")
            params = step.get("params", {}) or {}

            print(f"Executor: executing step {step_id} tool: {tool_name} params: {params}")
            tool_fn = self.tools.get(tool_name)
            if tool_fn is None:
                # record skipped step with reason
                print(f"Executor: no tool specified for '{tool_name}'")
                execution_results.append({
                    "step_id": step_id,
                    "tool": tool_name,
                    "status": "skipped",
                    "result": None,
                    "reason": "no tool specified"
                })
                continue

            try:
                # call the tool; allow it to raise for non-2xx responses
                result = tool_fn(params)
                execution_results.append({
                    "step_id": step_id,
                    "tool": tool_name,
                    "status": "success",
                    "result": result
                })
                print(f"Executor: step {step_id} success")
            except Exception as e:
                # capture error and continue
                print(f"Executor: step {step_id} failed: {e}")
                execution_results.append({
                    "step_id": step_id,
                    "tool": tool_name,
                    "status": "error",
                    "result": None,
                    "exception": str(e)
                })
                # optional: small backoff before next step
                time.sleep(0.5)

        return execution_results