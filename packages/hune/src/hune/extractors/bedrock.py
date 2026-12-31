"""LLM extractor on Amazon Bedrock (Converse API with structured outputs).

The schema guarantees the shape of the answer, never its truth. The pipeline therefore checks
that each quote exists in the source, and the domain pack checks each entity.

A failed call raises: the pipeline sets the segment aside and tries it again at the next run.
A call that runs away is different: a model that thinks until `max_tokens` will do so again with
the same input. It is counted in `usage["runaway"]` and raises `Runaway`: the pipeline sets no
draft, keeps a marker with the ceiling, and shows the count in the digest (ADR 0007, ADR 0010). It
is paid for again only when the model, the prompt or the schema changes, or the ceiling is raised.
`max_calls` is a ceiling per run, against a replay or a loop that would cost more than expected.
"""

from __future__ import annotations

import html
import json
import logging
from typing import Any

from hune.core.contracts import Segment, fingerprint
from hune.core.ports import DomainPack, Draft, Postponed, Runaway

log = logging.getLogger(__name__)


class BedrockExtractor:
    costly = True

    def __init__(
        self,
        model_id: str,
        region: str | None = None,
        max_tokens: int = 4000,
        effort: str | None = None,
        max_calls: int | None = None,
        client: Any | None = None,
    ) -> None:
        if client is None:
            import boto3
            from botocore.config import Config

            # The first call with a new schema compiles a grammar, which can take about 90 s.
            config = Config(read_timeout=180, retries={"mode": "adaptive", "max_attempts": 4})
            # Without a region, boto3 reads AWS_REGION or the profile.
            client = boto3.client("bedrock-runtime", region_name=region, config=config)
        self._client = client
        self._model_id = model_id
        self.max_tokens = max_tokens
        # Reasoning effort of the model. None leaves the default of the model, which thinks
        # before it answers on recent Claude models: its thinking counts in `max_tokens`.
        self._effort = effort
        self._max_calls = max_calls
        self.version = f"bedrock:{model_id}" + (f":{effort}" if effort else "")
        self.usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "runaway": 0}

    def extract(self, segment: Segment, pack: DomainPack) -> list[Draft]:
        if self._max_calls is not None and self.usage["calls"] >= self._max_calls:
            raise Postponed(f"ceiling of {self._max_calls} calls reached")
        schema = json.dumps(dict(pack.schema), sort_keys=True)
        output: dict[str, Any] = {
            "textFormat": {
                "type": "json_schema",
                "structure": {
                    "jsonSchema": {"name": f"{pack.name}_{fingerprint(schema)}", "schema": schema}
                },
            }
        }
        if self._effort:
            output["effort"] = self._effort
        self.usage["calls"] += 1
        response = self._client.converse(
            modelId=self._model_id,
            system=[{"text": pack.prompt}],
            messages=[{"role": "user", "content": [{"text": _describe(segment)}]}],
            inferenceConfig={"maxTokens": self.max_tokens},
            outputConfig=output,
        )
        used = response.get("usage", {})
        self.usage["input_tokens"] += used.get("inputTokens", 0)
        self.usage["output_tokens"] += used.get("outputTokens", 0)
        if response["stopReason"] == "max_tokens":
            self.usage["runaway"] += 1
            # The pipeline warns again with the source and the URL, which only it knows.
            log.info(
                "answer cut at %d tokens: no draft for segment %s",
                self.max_tokens,
                segment.fingerprint,
            )
            raise Runaway(self.max_tokens)
        if response["stopReason"] != "end_turn":
            raise RuntimeError(f"incomplete answer from the model: {response['stopReason']}")
        blocks = response["output"]["message"]["content"]
        text = "".join(block["text"] for block in blocks if "text" in block)
        return [_to_draft(claim) for claim in json.loads(text)["claims"]]


def _describe(segment: Segment) -> str:
    """The text is escaped, so that it cannot close its own tag and pass for instructions."""

    def safe(text: str) -> str:
        return html.escape(text, quote=False)

    return (
        f"<date>{segment.when.at.date()}</date>\n"
        f"<heading>{safe(segment.context or '')}</heading>\n"
        f"<text>{safe(segment.text)}</text>"
    )


def _to_draft(claim: dict[str, Any]) -> Draft:
    fields = {"type", "entity", "quote", "related", "status", "occurred_on"}
    known = {k: v for k, v in claim.items() if k in fields}
    known["quote"] = html.unescape(known.get("quote") or "")
    attributes = {k: v for k, v in claim.items() if k not in fields}
    return Draft(**known, attributes=attributes)
