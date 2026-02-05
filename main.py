# main.py
from dotenv import load_dotenv
load_dotenv()

import os
import json
from typing import Optional

# Flask WSGI app will be created as `flask_app`.
# The module-level name `app` will be the ASGI wrapper so `uvicorn main:app` works.
from flask import Flask, request, jsonify

# LLM and agents/tools imports (unchanged)
from llm.gemini_client import GeminiClient
from agents.planner import Planner
from agents.executor import Executor
from agents.verifier import Verifier
from tools.github_tool import GitHubTool
from tools.weather_tool import WeatherTool

# Create the Flask WSGI app
flask_app = Flask(__name__)

# LLM client (defensive: allow missing keys)
try:
    llm = GeminiClient(api_key=os.getenv("GEMINI_API_KEY"), model=os.getenv("GEMINI_MODEL"))
except Exception:
    llm = None

planner = Planner(llm) # type: ignore

# Tool instances
github_tool = GitHubTool(token=os.getenv("GITHUB_TOKEN"))
weather_tool = WeatherTool(api_key=os.getenv("OPENWEATHER_API_KEY"))

TOOLS = {
    # GitHub variants
    "github_search": github_tool.search_repositories,
    "github_search_repos": github_tool.search_repositories,
    "github_search_repositories": github_tool.search_repositories,
    "github_api_search_repositories": github_tool.search_repositories,
    "github": github_tool.search_repositories,

    # Weather variants
    "weather_api": weather_tool.get_current,
    "get_weather": weather_tool.get_current,
    "weather_lookup": weather_tool.get_current,
    "weather_api_get_current": weather_tool.get_current,
    "weather": weather_tool.get_current,
    "weather_get_current_weather": weather_tool.get_current,
    "get_current_weather": weather_tool.get_current,
}

executor = Executor(TOOLS)

# If your Verifier expects an llm, pass it; otherwise keep no-arg.
try:
    verifier = Verifier()  # if Verifier signature is Verifier(llm)
except TypeError:
    verifier = Verifier()     # fallback if Verifier() expects no args

# Route definitions use flask_app
@flask_app.route("/task", methods=["POST"])
def handle_task():
    payload = request.json or {}
    task = payload.get("task", "")
    if not task:
        return jsonify({"error": "no task provided"}), 400

    try:
        plan = planner.plan(task)
        print("Planner produced plan:", json.dumps(plan, indent=2))
    except Exception as e:
        return jsonify({"error": "planner_failed", "exception": str(e)}), 500

    print("Executor tool registry keys:", list(TOOLS.keys()))
    exec_results = executor.execute_plan(plan)

    try:
        final = verifier.verify(plan, exec_results)
    except Exception as e:
        final = {"error": "verifier_failed", "exception": str(e), "partial": exec_results}

    return jsonify({"plan": plan, "execution": exec_results, "final": final})


# --- ASGI wrapper export so `uvicorn main:app` works ---
# Wrap the Flask WSGI app as ASGI and assign to module-level name `app`.
# This keeps `flask_app` for python main.py and exposes `app` for uvicorn.
try:
    from asgiref.wsgi import WsgiToAsgi
    app = WsgiToAsgi(flask_app)  # module-level `app` is ASGI callable
except Exception:
    # If asgiref is not installed, keep `app` pointing to the WSGI Flask app
    # so python main.py still works; uvicorn main:app will fail until asgiref is installed.
    app = flask_app  # fallback; prefer installing asgiref for uvicorn usage

# When run directly, start the Flask dev server using flask_app
if __name__ == "__main__":
    # Use Flask dev server for local development
    flask_app.run(host="127.0.0.1", port=8000, debug=False)