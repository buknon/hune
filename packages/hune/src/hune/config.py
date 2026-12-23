"""Reads a pipeline file and builds its components.

What depends on where the pipeline runs comes from the environment:

- HUNE_DATA_DIR: where raw items, extractions, runs and digests are kept. A folder, or an
  S3 address such as s3://bucket/subject
- HUNE_CONTACT: the address sent to the sources in the User-Agent header
- HUNE_LOG_LEVEL: WARNING by default
"""

from __future__ import annotations

import inspect
import os
from collections.abc import Mapping
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hune.connectors.http import PoliteClient
from hune.core.files import Files, LocalFiles
from hune.core.pipeline import Pipeline
from hune.core.ports import Renderer

PLACEHOLDER = "CHANGE-ME"


class ConfigError(ValueError):
    """A mistake in the pipeline file or in the environment, explained in one line."""


def load(name: str) -> Any:
    """Load a component named "package.module:Class"."""
    module, separator, attribute = name.partition(":")
    if not separator:
        raise ConfigError(f"'{name}' is not a component: write it as 'package.module:Class'")
    try:
        return getattr(import_module(module), attribute)
    except (ImportError, AttributeError) as error:
        raise ConfigError(f"cannot load '{name}': {error}") from error


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Component(Strict):
    use: str
    options: dict[str, Any] = Field(default_factory=dict, alias="with")


class HttpOptions(Strict):
    min_interval_seconds: float = 1.0


class Source(Component):
    id: str
    http: HttpOptions | None = None


class PipelineFile(Strict):
    pack: str
    data_dir: str = "data"  # relative to the pipeline file
    contact: str | None = None
    sources: list[Source]
    extractor: Component
    renderer: Component


def _hune_version() -> str:
    try:
        return version("hune")
    except PackageNotFoundError:
        return "dev"


def build(path: Path, env: Mapping[str, str] = os.environ) -> tuple[Pipeline, Renderer]:
    try:
        spec = PipelineFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error.strerror}") from error
    except (yaml.YAMLError, ValidationError) as error:
        raise ConfigError(f"{path} is not a valid pipeline file: {error}") from error
    base = path.resolve().parent
    contact = env.get("HUNE_CONTACT") or spec.contact
    connectors = []
    for source in spec.sources:
        component = load(source.use)
        accepted = inspect.signature(component).parameters
        options = dict(source.options)
        if source.http is not None:
            if not contact or PLACEHOLDER in contact:
                raise ConfigError(
                    "the sources must know who is calling: set HUNE_CONTACT to your address"
                )
            options["client"] = PoliteClient(
                user_agent=f"hune/{_hune_version()} ({contact})",
                min_interval_seconds=source.http.min_interval_seconds,
            )
        if "base_dir" in accepted:
            options["base_dir"] = base
        connectors.append(_make(component, source.use, source_id=source.id, **options))
    pipeline = Pipeline(
        pack=_make(load(spec.pack), spec.pack),
        connectors=connectors,
        extractor=_make(load(spec.extractor.use), spec.extractor.use, **spec.extractor.options),
        files=_files(env.get("HUNE_DATA_DIR"), base / spec.data_dir),
    )
    renderer = _make(load(spec.renderer.use), spec.renderer.use, **spec.renderer.options)
    return pipeline, renderer


def _files(address: str | None, default: Path) -> Files:
    if address and address.startswith("s3://"):
        from hune.aws import S3Files  # boto3 is only needed for S3

        return S3Files.at(address)
    return LocalFiles(Path(address) if address else default)


def _make(component: Any, name: str, /, **options: Any) -> Any:
    try:
        return component(**options)
    except TypeError as error:
        raise ConfigError(f"wrong options for '{name}': {error}") from error
