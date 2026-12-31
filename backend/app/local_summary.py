"""Optional local wording aid. No record values, secrets or write tools."""

import json
import os
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hypothesis: str = Field(min_length=5, max_length=400)
    check: str = Field(min_length=5, max_length=400)


def explain(report):
    name = os.getenv("OLLAMA_MODEL", "").strip()
    if not name:
        return
    base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    try:
        url = urlparse(base)
        if (
            url.scheme != "http"
            or url.hostname not in ("localhost", "127.0.0.1", "host.docker.internal")
            or url.username
            or url.password
            or url.path
            or url.query
            or url.fragment
        ):
            raise ValueError("Local host required")
        # Only application-defined rule names and canonical field keys enter the prompt.
        prompt = (
            f"Rule: {report['type']}. Agreeing fields: {report['supporting']}. Conflicts: {report['conflicts']}. "
            "State one possible explanation and one manual verification step. Do not infer missing values or claim any action was taken."
        )
        client = HTTPConnection(url.hostname, url.port or 11434, timeout=10)
        try:
            client.request(
                "POST",
                "/api/generate",
                body=json.dumps(
                    {
                        "model": name,
                        "prompt": prompt,
                        "stream": False,
                        "format": Explanation.model_json_schema(),
                        "options": {"temperature": 0, "num_predict": 180},
                    }
                ),
                headers={"Content-Type": "application/json"},
            )
            response = client.getresponse()
            if response.status != 200:
                raise ValueError("Local model unavailable")
            result = Explanation.model_validate_json(json.loads(response.read(65536))["response"])
        finally:
            client.close()
        report.update(
            mode="Local Ollama · " + name,
            suspected_cause=result.hypothesis,
            recommendation=result.check,
        )
    except (ValueError, TypeError, KeyError, OSError, HTTPException):
        report["limitations"].append(
            "Local inference unavailable or invalid. Showing the rule-based summary."
        )
