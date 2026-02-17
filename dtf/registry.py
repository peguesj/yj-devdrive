"""YAML category loader and system-capability filter.

Loads category YAML files from the categories/ directory, validates them
against _schema.json, and converts to frozen CategoryDefinition dataclasses.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml

from dtf.types import (
    CachePath,
    CategoryDefinition,
    CleanCommand,
    Severity,
    SystemInfo,
)

_CATEGORIES_DIR = Path(__file__).parent / "categories"
_SCHEMA_PATH = _CATEGORIES_DIR / "_schema.json"


def _load_schema() -> dict[str, object]:
    """Load and cache the JSON Schema for category files."""
    with open(_SCHEMA_PATH) as f:
        return json.load(f)


def load_category_file(path: Path) -> CategoryDefinition:
    """Load a single YAML file, validate it, and return a CategoryDefinition.

    Args:
        path: Path to a .yaml category definition file.

    Returns:
        A frozen CategoryDefinition dataclass.

    Raises:
        jsonschema.ValidationError: If the YAML does not conform to the schema.
        yaml.YAMLError: If the file is not valid YAML.
        FileNotFoundError: If the file does not exist.
    """
    schema = _load_schema()

    with open(path) as f:
        data = yaml.safe_load(f)

    jsonschema.validate(instance=data, schema=schema)

    # Convert raw dicts to frozen dataclasses
    paths = tuple(
        CachePath(
            pattern=p["pattern"],
            expand_home=p.get("expand_home", True),
            description=p.get("description", ""),
        )
        for p in data.get("paths", [])
    )

    commands = tuple(
        CleanCommand(
            command=c["command"],
            check_command=c.get("check_command", ""),
            description=c.get("description", ""),
            requires_sudo=c.get("requires_sudo", False),
        )
        for c in data.get("commands", [])
    )

    return CategoryDefinition(
        name=data["name"],
        description=data["description"],
        severity=Severity(data["severity"]),
        paths=paths,
        commands=commands,
        requires=tuple(data.get("requires", [])),
        tags=tuple(data.get("tags", [])),
        enabled=data.get("enabled", True),
    )


def load_all_categories(
    categories_dir: Path | None = None,
) -> tuple[CategoryDefinition, ...]:
    """Load all .yaml files from the categories directory.

    Skips files that start with ``_`` (schema, etc.) and silently skips files
    that fail validation (logged but not fatal).

    Args:
        categories_dir: Directory containing YAML category files.
                        Defaults to the built-in ``dtf/categories/`` directory.

    Returns:
        A tuple of CategoryDefinition objects sorted by name.
    """
    cat_dir = categories_dir or _CATEGORIES_DIR
    categories: list[CategoryDefinition] = []

    if not cat_dir.is_dir():
        return ()

    for yaml_file in sorted(cat_dir.glob("*.yaml")):
        if yaml_file.name.startswith("_"):
            continue
        try:
            category = load_category_file(yaml_file)
            categories.append(category)
        except (
            jsonschema.ValidationError,
            yaml.YAMLError,
            FileNotFoundError,
            KeyError,
            ValueError,
        ) as exc:
            # Log but do not crash -- one bad YAML should not block everything
            import sys

            print(
                f"[DTF] Warning: skipping {yaml_file.name}: {exc}",
                file=sys.stderr,
            )

    return tuple(categories)


def filter_by_system(
    categories: tuple[CategoryDefinition, ...] | list[CategoryDefinition],
    system_info: SystemInfo,
) -> tuple[CategoryDefinition, ...]:
    """Filter categories to those whose requirements are met by the system.

    A category passes if:
    - It has no ``requires`` entries, OR
    - Every entry in ``requires`` appears in system_info.runtimes or
      system_info.package_managers.
    - The category is ``enabled``.

    Args:
        categories: Categories to filter.
        system_info: Detected system capabilities.

    Returns:
        Tuple of categories whose requirements are satisfied.
    """
    available_tools: frozenset[str] = frozenset(
        list(system_info.runtimes) + list(system_info.package_managers)
    )

    result: list[CategoryDefinition] = []
    for cat in categories:
        if not cat.enabled:
            continue
        if cat.requires and not all(req in available_tools for req in cat.requires):
            continue
        result.append(cat)

    return tuple(result)
