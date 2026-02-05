import os
import requests
from typing import Dict, Any, Optional


class GitHubTool:
    def __init__(self, token: Optional[str] = None):
        self.token = token or os.getenv("GITHUB_TOKEN")

    def _headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/vnd.github.v3+json"}
        if self.token:
            headers["Authorization"] = f"token {self.token}"
        return headers

    def search_repositories(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Search GitHub repositories and return a normalized result matching the planner schema.

        Expected params:
          - q or query: search query (required)
          - sort: sort field (default "stars")
          - order: "desc" or "asc" (default "desc")
          - per_page: number of results (default 2)

        Returns:
          {
            "items": [
              {
                "full_name": str,
                "html_url": str,
                "stargazers_count": int,
                "description": str
              },
              ...
            ],
            "raw": <original_api_response>
          }

        Raises RuntimeError on HTTP errors and ValueError for missing params.
        """
        q = params.get("q") or params.get("query")
        if not q:
            raise ValueError("GitHub search requires 'q' or 'query' parameter")

        url = "https://api.github.com/search/repositories"
        request_params = {
            "q": q,
            "sort": params.get("sort", "stars"),
            "order": params.get("order", "desc"),
            "per_page": int(params.get("per_page", 2)),
        }

        resp = requests.get(url, headers=self._headers(), params=request_params, timeout=15)
        try:
            resp.raise_for_status()
        except Exception as e:
            # include status and body for easier debugging
            raise RuntimeError(f"GitHub API error: {resp.status_code} {resp.text}") from e

        data = resp.json()
        items = data.get("items", [])
        normalized = []
        for it in items:
            normalized.append({
            "name": it.get("full_name"),
            "url": it.get("html_url"),
            "stars": int(it.get("stargazers_count") or 0),
            "description": it.get("description") or ""
        })
            
        return {"items": normalized, "raw": data}
