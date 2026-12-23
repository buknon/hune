"""Running on AWS: files in an S3 bucket, and the entry point of the Lambda function.

Needs the `aws` extra (boto3). Nothing else in Hune imports this module, except when
HUNE_DATA_DIR is an S3 address.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from hune.cli import FAILED, PARTIAL, execute

log = logging.getLogger("hune")
SNS_LIMIT = 250_000  # bytes: a message cannot exceed 256 KB


class S3Files:
    """The `Files` of `hune.core.files`, in a bucket. A PUT is atomic: no half-written object."""

    def __init__(self, bucket: str, prefix: str = "", client: Any | None = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("s3")
        self._s3 = client
        self._bucket = bucket
        self._prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""

    @classmethod
    def at(cls, address: str, client: Any | None = None) -> S3Files:
        """From an address such as s3://bucket/some/prefix."""
        bucket, _, prefix = address.removeprefix("s3://").partition("/")
        if not bucket:
            raise ValueError(f"'{address}' is not an S3 address: write it as s3://bucket/prefix")
        return cls(bucket, prefix, client)

    def keys(self, prefix: str) -> list[str]:
        pages = self._s3.get_paginator("list_objects_v2").paginate(
            Bucket=self._bucket, Prefix=self._prefix + prefix
        )
        found = [o["Key"] for page in pages for o in page.get("Contents", [])]
        return sorted(key.removeprefix(self._prefix) for key in found)

    def read(self, key: str) -> str | None:
        try:
            answer = self._s3.get_object(Bucket=self._bucket, Key=self._prefix + key)
        except self._s3.exceptions.NoSuchKey:
            return None
        return answer["Body"].read().decode("utf-8")

    def read_many(self, keys: Iterable[str]) -> dict[str, str]:
        keys = list(keys)
        with ThreadPoolExecutor(max_workers=16) as pool:
            texts = dict(zip(keys, pool.map(self.read, keys), strict=True))
        return {key: text for key, text in texts.items() if text is not None}

    def write(self, key: str, text: str) -> None:
        kind = "text/markdown" if key.endswith(".md") else "application/json"
        self._s3.put_object(
            Bucket=self._bucket,
            Key=self._prefix + key,
            Body=text.encode("utf-8"),
            ContentType=f"{kind}; charset=utf-8",
        )

    def describe(self, key: str) -> str:
        return f"s3://{self._bucket}/{self._prefix}{key}"


def handler(event: dict[str, Any], context: object, sns: Any | None = None) -> dict[str, Any]:
    """Collect, write the digest, and send it.

    Environment: HUNE_PIPELINE (pipeline file, relative to the code), HUNE_DATA_DIR (an S3
    address), HUNE_CONTACT, and HUNE_TOPIC_ARN (optional: an SNS topic that receives the digest).

    A partial result is delivered and says so in its subject. A failure raises, so that the
    function is in error and its alarm rings.
    """
    logging.getLogger().setLevel(os.environ.get("HUNE_LOG_LEVEL", "WARNING").upper())
    logging.getLogger("httpx").setLevel(logging.WARNING)
    root = Path(os.environ.get("LAMBDA_TASK_ROOT", "."))
    outcome = execute("run", root / os.environ["HUNE_PIPELINE"])
    print(json.dumps(outcome.summary, ensure_ascii=False))  # one line in the function's log
    if outcome.code == FAILED:
        raise RuntimeError("the run failed")
    topic = os.environ.get("HUNE_TOPIC_ARN")
    if topic and outcome.text:
        if sns is None:
            import boto3

            sns = boto3.client("sns")
        state = "partiel" if outcome.code == PARTIAL else "complet"
        subject = (
            f"Hune {outcome.summary['subject']} {str(outcome.summary['until'])[:10]} : {state}"
        )
        body = outcome.text.encode("utf-8")[:SNS_LIMIT].decode("utf-8", errors="ignore")
        sns.publish(TopicArn=topic, Subject=subject[:100], Message=body)
    return outcome.summary
