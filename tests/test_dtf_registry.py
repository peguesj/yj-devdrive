"""Tests for dtf.registry: YAML loading, schema validation, system filtering."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from dtf.registry import filter_by_system, load_all_categories, load_category_file
from dtf.types import (
    CategoryDefinition,
    Severity,
    SystemInfo,
)


# ---------------------------------------------------------------------------
# load_category_file() tests
# ---------------------------------------------------------------------------


class TestLoadCategoryFile:
    """Tests for load_category_file()."""

    def test_load_valid_minimal(self, yaml_categories_dir: Path):
        """A valid YAML with required fields should produce a CategoryDefinition."""
        cat = load_category_file(yaml_categories_dir / "python.yaml")
        assert isinstance(cat, CategoryDefinition)
        assert cat.name == "Python"
        assert cat.description == "Python caches"
        assert cat.severity == Severity.safe

    def test_paths_parsed(self, yaml_categories_dir: Path):
        """Paths should be parsed into CachePath tuples."""
        cat = load_category_file(yaml_categories_dir / "python.yaml")
        assert len(cat.paths) == 1
        assert cat.paths[0].pattern == "**/__pycache__"
        assert cat.paths[0].description == "bytecode"
        assert cat.paths[0].expand_home is True  # default

    def test_commands_parsed(self, yaml_categories_dir: Path):
        """Commands should be parsed into CleanCommand tuples."""
        cat = load_category_file(yaml_categories_dir / "python.yaml")
        assert len(cat.commands) == 1
        assert cat.commands[0].command == "pip cache purge"
        assert cat.commands[0].check_command == "command -v pip"

    def test_tags_parsed(self, yaml_categories_dir: Path):
        """Tags should be parsed as a tuple of strings."""
        cat = load_category_file(yaml_categories_dir / "python.yaml")
        assert cat.tags == ("dev",)

    def test_requires_parsed(self, yaml_categories_dir: Path):
        """Requires should be parsed as a tuple of strings."""
        cat = load_category_file(yaml_categories_dir / "node.yaml")
        assert cat.requires == ("node",)

    def test_enabled_default(self, yaml_categories_dir: Path):
        """Enabled should default to True when not specified."""
        cat = load_category_file(yaml_categories_dir / "python.yaml")
        assert cat.enabled is True

    def test_load_invalid_raises_validation_error(self, yaml_categories_dir: Path):
        """A YAML missing required fields should raise jsonschema.ValidationError."""
        import jsonschema

        with pytest.raises(jsonschema.ValidationError):
            load_category_file(yaml_categories_dir / "invalid.yaml")

    def test_load_nonexistent_raises_file_not_found(self, tmp_path: Path):
        """A nonexistent file should raise FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            load_category_file(tmp_path / "does_not_exist.yaml")

    def test_load_invalid_yaml_raises(self, tmp_path: Path):
        """Malformed YAML should raise a yaml.YAMLError."""
        cat_dir = tmp_path / "cat"
        cat_dir.mkdir()

        # Write the schema so load_category_file can find it.
        # Actually, load_category_file uses the _SCHEMA_PATH from the
        # dtf/categories/ directory, so we only need a bad YAML file.
        bad_yaml = tmp_path / "bad.yaml"
        bad_yaml.write_text("{{{{invalid yaml content::::")

        with pytest.raises(yaml.YAMLError):
            load_category_file(bad_yaml)

    def test_load_with_all_optional_fields(self, tmp_path: Path):
        """A YAML with every optional field populated should parse correctly."""
        # We need to use the real schema from the package for validation
        cat_file = tmp_path / "full.yaml"
        cat_file.write_text(
            "name: Full Category\n"
            "description: All fields populated\n"
            "severity: dangerous\n"
            "requires: [docker, python]\n"
            "tags: [dev, container]\n"
            "enabled: false\n"
            "paths:\n"
            "  - pattern: '/var/lib/docker'\n"
            "    expand_home: false\n"
            "    description: Docker data\n"
            "  - pattern: '~/.docker'\n"
            "commands:\n"
            "  - command: 'docker system prune -af'\n"
            "    check_command: 'command -v docker'\n"
            "    description: Prune Docker\n"
            "    requires_sudo: true\n"
        )
        cat = load_category_file(cat_file)
        assert cat.name == "Full Category"
        assert cat.severity == Severity.dangerous
        assert cat.requires == ("docker", "python")
        assert cat.tags == ("dev", "container")
        assert cat.enabled is False
        assert len(cat.paths) == 2
        assert cat.paths[0].expand_home is False
        assert cat.paths[1].expand_home is True  # default
        assert len(cat.commands) == 1
        assert cat.commands[0].requires_sudo is True

    def test_additional_properties_rejected(self, tmp_path: Path):
        """YAML with extra unknown properties should fail schema validation."""
        import jsonschema

        cat_file = tmp_path / "extra.yaml"
        cat_file.write_text(
            "name: Extra\n"
            "description: Has extra field\n"
            "severity: safe\n"
            "unknown_field: bad\n"
        )
        with pytest.raises(jsonschema.ValidationError):
            load_category_file(cat_file)


# ---------------------------------------------------------------------------
# load_all_categories() tests
# ---------------------------------------------------------------------------


class TestLoadAllCategories:
    """Tests for load_all_categories()."""

    def test_loads_valid_files_only(self, yaml_categories_dir: Path):
        """Should load python.yaml and node.yaml, skip invalid.yaml and _hidden.yaml."""
        cats = load_all_categories(yaml_categories_dir)
        names = {c.name for c in cats}
        assert "Python" in names
        assert "Node" in names
        assert "Bad" not in names
        assert "Hidden" not in names

    def test_result_is_tuple(self, yaml_categories_dir: Path):
        """Return type should be a tuple of CategoryDefinition."""
        cats = load_all_categories(yaml_categories_dir)
        assert isinstance(cats, tuple)
        for cat in cats:
            assert isinstance(cat, CategoryDefinition)

    def test_sorted_by_name(self, yaml_categories_dir: Path):
        """Categories should be sorted alphabetically by name."""
        cats = load_all_categories(yaml_categories_dir)
        names = [c.name for c in cats]
        assert names == sorted(names)

    def test_nonexistent_directory_returns_empty(self, tmp_path: Path):
        """A nonexistent directory should return an empty tuple."""
        result = load_all_categories(tmp_path / "nonexistent")
        assert result == ()

    def test_empty_directory_returns_empty(self, tmp_path: Path):
        """A directory with no .yaml files should return an empty tuple."""
        empty_dir = tmp_path / "empty_cats"
        empty_dir.mkdir()
        result = load_all_categories(empty_dir)
        assert result == ()

    def test_skips_underscore_prefixed_files(self, yaml_categories_dir: Path):
        """Files starting with _ should be ignored (schema, hidden, etc.)."""
        cats = load_all_categories(yaml_categories_dir)
        for cat in cats:
            assert cat.name != "Hidden"

    def test_graceful_skip_on_validation_error(self, yaml_categories_dir: Path):
        """Invalid files should be skipped with a warning, not crash."""
        # invalid.yaml exists in yaml_categories_dir and is missing 'severity'
        cats = load_all_categories(yaml_categories_dir)
        # Should still load the valid files
        assert len(cats) == 2

    def test_default_directory(self):
        """Calling with None should use the built-in categories directory."""
        # This exercises the real dtf/categories/ directory
        cats = load_all_categories(None)
        # The built-in directory has many files; just check it returns something
        assert isinstance(cats, tuple)
        assert len(cats) > 0

    def test_only_yaml_files_loaded(self, yaml_categories_dir: Path):
        """Non-.yaml files should be ignored."""
        # Add a .txt file to the directory
        (yaml_categories_dir / "notes.txt").write_text("not a category")
        (yaml_categories_dir / "readme.md").write_text("# Readme")
        cats = load_all_categories(yaml_categories_dir)
        # Should still be just python and node
        assert len(cats) == 2


# ---------------------------------------------------------------------------
# filter_by_system() tests
# ---------------------------------------------------------------------------


class TestFilterBySystem:
    """Tests for filter_by_system()."""

    def test_no_requirements_passes(
        self,
        safe_category: CategoryDefinition,
        full_system_info: SystemInfo,
    ):
        """Categories with no 'requires' should always pass."""
        result = filter_by_system((safe_category,), full_system_info)
        assert safe_category in result

    def test_met_requirements_passes(
        self,
        cautious_category: CategoryDefinition,
        full_system_info: SystemInfo,
    ):
        """Categories whose requirements are satisfied should pass."""
        # cautious_category requires "node", full_system_info has "node" in runtimes
        result = filter_by_system((cautious_category,), full_system_info)
        assert cautious_category in result

    def test_unmet_requirements_filtered(
        self,
        cautious_category: CategoryDefinition,
        minimal_system_info: SystemInfo,
    ):
        """Categories with unmet requirements should be filtered out."""
        # cautious_category requires "node", minimal_system_info has no runtimes
        result = filter_by_system((cautious_category,), minimal_system_info)
        assert cautious_category not in result

    def test_disabled_category_filtered(
        self,
        disabled_category: CategoryDefinition,
        full_system_info: SystemInfo,
    ):
        """Disabled categories should be filtered out regardless of requirements."""
        result = filter_by_system((disabled_category,), full_system_info)
        assert disabled_category not in result

    def test_mixed_categories(
        self,
        all_categories: tuple[CategoryDefinition, ...],
        full_system_info: SystemInfo,
    ):
        """Mixed batch: enabled+met pass, disabled or unmet don't."""
        result = filter_by_system(all_categories, full_system_info)
        names = {c.name for c in result}
        # safe_category (no requires) -> passes
        assert "Python Cache" in names
        # cautious_category (requires node) -> passes (node in runtimes)
        assert "Node Modules" in names
        # dangerous_category (requires docker) -> passes (docker in runtimes)
        assert "Docker Volumes" in names
        # disabled_category -> filtered
        assert "Disabled Cache" not in names

    def test_requirement_in_package_managers(self):
        """Requirements can be met by package_managers, not just runtimes."""
        cat = CategoryDefinition(
            name="Homebrew",
            description="Homebrew caches",
            severity=Severity.safe,
            requires=("brew",),
        )
        system = SystemInfo(
            package_managers=("brew",),
            runtimes=(),
        )
        result = filter_by_system((cat,), system)
        assert cat in result

    def test_partial_requirements_filtered(self):
        """If only some requirements are met, category should be filtered."""
        cat = CategoryDefinition(
            name="Test",
            description="Needs both",
            severity=Severity.safe,
            requires=("node", "docker"),
        )
        system = SystemInfo(
            runtimes=("node",),  # has node but not docker
            package_managers=(),
        )
        result = filter_by_system((cat,), system)
        assert cat not in result

    def test_empty_input(self, full_system_info: SystemInfo):
        """Empty categories list should return empty tuple."""
        result = filter_by_system((), full_system_info)
        assert result == ()

    def test_accepts_list_input(
        self,
        safe_category: CategoryDefinition,
        full_system_info: SystemInfo,
    ):
        """Should accept a list as well as a tuple."""
        result = filter_by_system([safe_category], full_system_info)
        assert safe_category in result

    def test_returns_tuple(
        self,
        safe_category: CategoryDefinition,
        full_system_info: SystemInfo,
    ):
        """Return type should always be a tuple."""
        result = filter_by_system((safe_category,), full_system_info)
        assert isinstance(result, tuple)
