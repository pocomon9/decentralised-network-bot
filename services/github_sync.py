import base64
import json
from typing import Any, Optional

import aiohttp

from config.settings import get_settings


class GitHubDataSync:
    """Sync and edit college/community/network data in a private GitHub repository using GITHUB_TOKEN."""

    def __init__(self, token: Optional[str] = None, repo: Optional[str] = None) -> None:
        settings = get_settings()
        self.token = token or settings.github_token
        self.repo = repo or settings.github_data_repo

    @property
    def is_configured(self) -> bool:
        return bool(self.token and self.repo and "/" in self.repo)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def get_json_file(self, path: str) -> tuple[Optional[Any], Optional[str]]:
        if not self.is_configured:
            return None, None
        url = f"https://api.github.com/repos/{self.repo}/contents/{path}"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=self._headers(), timeout=15) as resp:
                if resp.status == 404:
                    return None, None
                resp.raise_for_status()
                payload = await resp.json()
                raw = base64.b64decode(payload["content"]).decode("utf-8")
                return json.loads(raw), payload.get("sha")

    async def put_json_file(self, path: str, data: Any, commit_message: str) -> bool:
        if not self.is_configured:
            return False
        _, sha = await self.get_json_file(path)
        url = f"https://api.github.com/repos/{self.repo}/contents/{path}"
        encoded = base64.b64encode(
            json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        ).decode("ascii")
        body: dict[str, Any] = {
            "message": commit_message,
            "content": encoded,
        }
        if sha:
            body["sha"] = sha
        async with aiohttp.ClientSession() as session:
            async with session.put(url, headers=self._headers(), json=body, timeout=20) as resp:
                return resp.status in (200, 201)
