"""Readers for file-native protocol documents."""

from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, ScalarNode


YAML_MAPPING_TAG = "tag:yaml.org,2002:map"


class DuplicateKeyError(ValueError):
    """A YAML mapping declares the same key more than once."""

    def __init__(
        self, key: Any, line: int | None = None, column: int | None = None
    ):
        self.key = key
        self.line = line
        self.column = column
        super().__init__(self._message())

    def _message(self) -> str:
        if self.line is None:
            return f"duplicate key: {self.key!r}"
        return f"line {self.line}, column {self.column}: duplicate key: {self.key!r}"

    def add_line_offset(self, offset: int) -> None:
        if self.line is not None and offset:
            self.line += offset
            self.args = (self._message(),)


class _InvalidMappingKeyError(ValueError):
    """A non-string YAML key, with its original token and source location."""

    def __init__(self, key: Any, token: str, line: int, column: int):
        self.key = key
        self.token = token
        self.line = line
        self.column = column
        super().__init__(self._message())

    def _message(self) -> str:
        return (
            f"line {self.line}, column {self.column}: frontmatter keys must be strings; "
            f"token {self.token!r} resolves to {self.key!r}"
        )

    def add_line_offset(self, offset: int) -> None:
        if offset:
            self.line += offset
            self.args = (self._message(),)


class _YamlSyntaxError(yaml.YAMLError):
    """Normalized YAML syntax failure with a stable source location."""

    def __init__(
        self, problem: str, line: int, column: int, *, frontmatter: bool
    ) -> None:
        self.problem = problem
        self.line = line
        self.column = column
        message = f"line {line}, column {column}: {problem}"
        if frontmatter:
            message += (
                ". inspect indentation and YAML punctuation at this location; "
                "quote ambiguous scalar text such as values containing ': '"
            )
        super().__init__(message)


def _strict_loader(base_loader: type) -> type:
    """Give either safe parser its own strict mapping constructor."""

    class StrictLoader(base_loader):
        pass

    def construct_text(loader: StrictLoader, node: ScalarNode) -> str:
        # YAML escapes can introduce lone surrogates even in a valid UTF-8 file.
        value = loader.construct_scalar(node)
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise yaml.constructor.ConstructorError(
                None, None, "YAML string contains a surrogate that cannot be encoded as UTF-8",
                node.start_mark,
            ) from error
        return value

    StrictLoader.add_constructor("tag:yaml.org,2002:str", construct_text)

    def construct_unique_mapping(
        loader: StrictLoader, node: MappingNode, deep: bool = False
    ) -> dict[Any, Any]:
        seen: set[str] = set()
        for key_node, _ in node.value:
            key = loader.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                token = (
                    key_node.value
                    if isinstance(key_node, ScalarNode)
                    else f"<{key_node.id}>"
                )
                raise _InvalidMappingKeyError(
                    key,
                    token,
                    key_node.start_mark.line + 1,
                    key_node.start_mark.column + 1,
                )
            if key in seen:
                raise DuplicateKeyError(
                    key,
                    key_node.start_mark.line + 1,
                    key_node.start_mark.column + 1,
                )
            seen.add(key)
        return base_loader.construct_mapping(loader, node, deep=deep)

    StrictLoader.add_constructor(YAML_MAPPING_TAG, construct_unique_mapping)
    # PyYAML's native scalar constructors can fail outside YAMLError for
    # malformed explicit tags. Normalize only those known constructor failures,
    # at their source node; unrelated loader/programming failures still escape.
    for tag, failures in (
        ("bool", (KeyError,)),
        ("int", (IndexError, ValueError)),
        ("float", (IndexError, ValueError)),
        ("timestamp", (AttributeError, ValueError)),
    ):
        full_tag = "tag:yaml.org,2002:" + tag
        constructor = base_loader.yaml_constructors[full_tag]

        def construct_scalar(
            loader, node, constructor=constructor, failures=failures, tag=tag
        ):
            try:
                return constructor(loader, node)
            except failures as error:
                raise yaml.constructor.ConstructorError(
                    None, None,
                    f"invalid YAML {tag} scalar {node.value!r}: {error}",
                    node.start_mark,
                ) from error

        StrictLoader.add_constructor(full_tag, construct_scalar)
    return StrictLoader


_PythonStrictLoader = _strict_loader(yaml.SafeLoader)
_C_SAFE_LOADER = getattr(yaml, "CSafeLoader", None)
_StrictLoader = _strict_loader(_C_SAFE_LOADER) if _C_SAFE_LOADER else _PythonStrictLoader


def load_yaml_strict(source: str) -> Any:
    """Load safe YAML while rejecting duplicate mapping keys."""

    return _load_yaml_strict(source, line_offset=0)


def _load_yaml_strict(source: str, *, line_offset: int) -> Any:
    try:
        return _parse_yaml_strict(source)
    except (DuplicateKeyError, _InvalidMappingKeyError) as error:
        error.add_line_offset(line_offset)
        raise
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        problem = getattr(error, "problem", None)
        if mark is None or not problem:
            raise
        raise _YamlSyntaxError(
            problem,
            mark.line + 1 + line_offset,
            mark.column + 1,
            frontmatter=bool(line_offset),
        ) from error


def _parse_yaml_strict(source: str) -> Any:

    # LibYAML and PyYAML's Python parser disagree on some valid and invalid
    # syntax. Keep the Python parser for those syntax families; use C for the
    # common plain block form, retrying Python if C alone rejects it.
    if _C_SAFE_LOADER is None or not issubclass(_StrictLoader, _C_SAFE_LOADER):
        return yaml.load(source, Loader=_PythonStrictLoader)
    sensitive = "![]{}&*?|>\\'\"%@`#"
    if any(char in source for char in sensitive) or not source.replace("\n", "").isprintable():
        return yaml.load(source, Loader=_PythonStrictLoader)
    try:
        return yaml.load(source, Loader=_StrictLoader)
    except DuplicateKeyError:
        raise
    except (yaml.YAMLError, ValueError):
        return yaml.load(source, Loader=_PythonStrictLoader)


def load_frontmatter(path: Path, root: Path | None = None) -> dict[str, Any]:
    """Load YAML frontmatter, returning an empty object when none is present."""
    metadata, _ = load_frontmatter_and_body(path, root)
    return metadata


def load_frontmatter_and_body(
    path: Path, root: Path | None = None
) -> tuple[dict[str, Any], str]:
    """Load YAML frontmatter and the Markdown body from one context file."""
    try:
        text = _read_text(path, root)
    except (OSError, UnicodeError) as error:
        raise ValueError(f"invalid Markdown: {error}") from error
    return parse_frontmatter(text)


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split decoded context text into frontmatter and body; the one rule for every reader."""
    if text.startswith("\ufeff"):
        raise ValueError(
            "line 1: repeated UTF-8 BOM; remove extra leading BOMs (at most one is allowed)"
        )
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    try:
        closing_index = next(
            index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---"
        )
    except StopIteration as error:
        raise ValueError("frontmatter has no closing delimiter") from error
    try:
        value = _load_yaml_strict(
            "\n".join(lines[1:closing_index]), line_offset=1
        )
    except DuplicateKeyError:
        raise
    except yaml.YAMLError as error:
        raise ValueError(f"invalid frontmatter YAML: {error}") from error
    if value is None:
        return {}, "\n".join(lines[closing_index + 1 :])
    if not isinstance(value, dict):
        raise ValueError("frontmatter must be an object")
    return value, "\n".join(lines[closing_index + 1 :])


def _read_text(path: Path, root: Path | None) -> str:
    path = Path(path)
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError) as error:
        raise ValueError(f"cannot resolve source path: {error}") from error
    if root is not None and not resolved.is_relative_to(Path(root).resolve()):
        raise ValueError("source path resolves outside workspace root")
    return resolved.read_text(encoding="utf-8-sig")
