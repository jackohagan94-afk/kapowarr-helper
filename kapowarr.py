"""
Kapowarr REST API client.
Uses API key authentication via query parameter.
"""

from __future__ import annotations
import json
import urllib.request
import urllib.parse
import urllib.error

API_TIMEOUT = 60


class KapowarrClient:
    def __init__(self, url: str, api_key: str):
        self.url = url.rstrip("/")
        self.api_key = api_key

    def _request(self, method: str, path: str,
                 data: dict | list | None = None) -> dict:
        url = f"{self.url}{path}"

        parsed = list(urllib.parse.urlparse(url))
        query = dict(urllib.parse.parse_qsl(parsed[4]))
        query["api_key"] = self.api_key
        parsed[4] = urllib.parse.urlencode(query)
        url = urllib.parse.urlunparse(parsed)

        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")

        req = urllib.request.Request(url, data=body, method=method)
        if body:
            req.add_header("Content-Type", "application/json")

        try:
            with urllib.request.urlopen(req, timeout=API_TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return {"error": "InvalidJSON", "result": {"raw": raw[:500]}}
        except urllib.error.HTTPError as e:
            err_body = e.read().decode(errors="replace")[:500]
            try:
                return json.loads(err_body)
            except json.JSONDecodeError:
                return {"error": f"HTTP {e.code}", "result": {"detail": err_body}}
        except Exception as e:
            return {"error": str(e), "result": {}}

    def get_version(self) -> dict:
        return self._request("GET", "/api/system/about")

    def get_volumes(self, query: str | None = None,
                    sort: str | None = None,
                    filter: str | None = None,
                    limit: int = 10000) -> dict:
        params = {}
        if query:
            params["query"] = query
        if sort:
            params["sort"] = sort
        if filter:
            params["filter"] = filter
        params["limit"] = str(limit)
        qs = urllib.parse.urlencode(params)
        path = f"/api/volumes?{qs}"
        return self._request("GET", path)

    def add_volume(self, comicvine_id: int, root_folder_id: int = 1,
                   monitor: bool = True,
                   monitoring_scheme: str = "all",
                   monitor_new_issues: bool = True,
                   volume_folder: str | None = None,
                   special_version: str | None = None,
                   auto_search: bool = False) -> dict:
        body = {
            "comicvine_id": comicvine_id,
            "root_folder_id": root_folder_id,
            "monitor": monitor,
            "monitoring_scheme": monitoring_scheme,
            "monitor_new_issues": monitor_new_issues,
            "auto_search": auto_search,
        }
        if volume_folder is not None:
            body["volume_folder"] = volume_folder
        if special_version is not None:
            body["special_version"] = special_version
        return self._request("POST", "/api/volumes", data=body)

    def get_volume(self, volume_id: int) -> dict:
        return self._request("GET", f"/api/volumes/{volume_id}")

    def delete_volume(self, volume_id: int,
                      delete_folder: bool = False) -> dict:
        params = urllib.parse.urlencode(
            {"delete_folder": "true" if delete_folder else "false"}
        )
        return self._request("DELETE",
                             f"/api/volumes/{volume_id}?{params}")

    def get_stats(self) -> dict:
        return self._request("GET", "/api/volumes/stats")

    def get_settings(self) -> dict:
        return self._request("GET", "/api/settings")

    def update_settings(self, data: dict) -> dict:
        return self._request("PUT", "/api/settings", data=data)

    def get_root_folders(self) -> dict:
        return self._request("GET", "/api/rootfolder")

    def search_volumes(self, query: str) -> dict:
        qs = urllib.parse.urlencode({"query": query})
        return self._request("GET", f"/api/volumes/search?{qs}")

    def get_tasks(self) -> dict:
        return self._request("GET", "/api/system/tasks")

    def trigger_task(self, cmd: str, volume_id: int) -> dict:
        return self._request("POST", "/api/system/tasks", data={
            "cmd": cmd,
            "volume_id": volume_id,
        })
