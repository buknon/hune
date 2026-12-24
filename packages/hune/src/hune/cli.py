"""Command line: collect, facts, digest, run and eval.

Exit codes: 0 when everything was read, 2 when the result is partial (a source failed or stayed
silent, or something was set aside), 1 when the command failed.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from hune.config import ConfigError, build
from hune.core.files import write_atomic
from hune.evaluation import evaluate

log = logging.getLogger("hune")
COMPLETE, FAILED, PARTIAL = 0, 1, 2


def _moment(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hune", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in {
        "collect": "fetch the sources and store what changed",
        "facts": "print the facts known at a given time, as JSON",
        "digest": "write what changed during a period",
        "run": "collect, then digest",
        "eval": "score the extractor against an annotated file",
    }.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("pipeline", type=Path, help="pipeline file (YAML)")
        if name in ("facts", "digest", "run"):
            command.add_argument("--until", type=_moment, help="ISO date, UTC by default")
        if name in ("digest", "run"):
            command.add_argument(
                "--since",
                type=_moment,
                help="default: where the last digest stopped. A digest asked with --since is "
                "a one-off: it is not archived and does not move that mark",
            )
            command.add_argument("--out", type=Path, help="default: standard output")
        if name == "eval":
            command.add_argument("golden", type=Path, help="annotated examples (YAML)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    level = os.environ.get("HUNE_LOG_LEVEL", "WARNING").upper()
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")
    # httpx logs full URLs at INFO level; keep it quiet even when the level is lowered.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        if args.command == "eval":
            pipeline, _ = build(args.pipeline)
            print(evaluate(pipeline.extractor, pipeline.pack, args.golden).report())
            return COMPLETE
        outcome = execute(
            args.command,
            args.pipeline,
            since=getattr(args, "since", None),
            until=getattr(args, "until", None),
        )
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return FAILED
    except Exception:
        log.exception("%s failed", args.command)
        return FAILED
    if getattr(args, "out", None) and outcome.text is not None:
        write_atomic(args.out, outcome.text)
    elif outcome.text is not None:
        print(outcome.text)
    print(json.dumps(outcome.summary, ensure_ascii=False), file=sys.stderr)
    return outcome.code


class Outcome(NamedTuple):
    code: int
    text: str | None  # the digest, or the facts as JSON
    summary: dict[str, object]


def execute(
    command: str,
    pipeline_file: Path,
    since: datetime | None = None,
    until: datetime | None = None,
    env: Mapping[str, str] = os.environ,
) -> Outcome:
    """Run one command and return what it produced. Used by the command line and by AWS Lambda."""
    started = time.monotonic()
    pipeline, renderer = build(pipeline_file, env)
    summary: dict[str, object] = {"command": command, "subject": pipeline.pack.name}
    text = None
    collection = None
    partial = False
    if command in ("collect", "run"):
        collection = pipeline.collect()
        summary["sources"] = {
            k: v.model_dump(exclude_none=True) for k, v in collection.sources.items()
        }
        partial = bool(collection.unread or collection.silent)

    until = until or datetime.now(UTC)
    if command == "facts":
        facts, held = pipeline.facts(until)
        body = {
            "facts": [f.model_dump(mode="json") for f in facts],
            "held": [h.model_dump(mode="json") for h in held],
        }
        text = json.dumps(body, ensure_ascii=False, indent=2)
    elif command in ("digest", "run"):
        start = since or pipeline.journal.last_digest_until() or until - timedelta(hours=24)
        if start >= until:
            raise ConfigError(
                f"nothing to report: the period starts on {start:%Y-%m-%d %H:%M} and ends before. "
                "Pass --since to choose another start"
            )
        view = pipeline.view(start, until, collection)
        text = renderer.render(view, pipeline.pack)
        if since is None:
            summary["archived"] = pipeline.journal.archive(view, text)
        partial = partial or bool(view.unread_sources or view.silent_sources)
        summary |= {
            "since": start.isoformat(),
            "until": until.isoformat(),
            "documents": view.documents,
            "facts": view.facts,
            "changes": len(view.changes),
        }

    partial = partial or bool(pipeline.quarantined or pipeline.postponed)
    summary |= {
        "rejected": dict(pipeline.rejected),
        "set_aside": [q.model_dump() for q in pipeline.quarantined.values()],
        "postponed": pipeline.postponed,
        "runaway": pipeline.runaway,
        "extractor": getattr(pipeline.extractor, "usage", {}),
        "seconds": round(time.monotonic() - started, 1),
        "result": "partial" if partial else "complete",
    }
    return Outcome(PARTIAL if partial else COMPLETE, text, summary)


if __name__ == "__main__":
    sys.exit(main())
