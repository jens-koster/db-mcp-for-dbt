# StageModelRenderer — renders dbt staging model SQL from a Jinja template.
# Handles column name normalisation (source → snake_case target) and template rendering.
# Template lives at templates/stage_model.sql.j2 inside the package.

import re
from importlib.resources import files
from typing import Any

from jinja2 import Environment, BaseLoader, StrictUndefined
from eon_logging import logger


def _to_snake_case(name: str) -> str:
    """Convert a column name to snake_case.

    Handles camelCase, PascalCase, ALL_CAPS, and mixed separators.

    Args:
        name: Original column name from the source database.

    Returns:
        Normalised snake_case name suitable for use in a dbt model.
    """
    # Split on acronym boundaries (e.g. XMLParser → XML_Parser)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    # Split on camelCase transitions (e.g. salesId → sales_Id)
    s = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s)
    # Replace all non-alphanumeric runs with a single underscore
    s = re.sub(r"[^a-z0-9]+", "_", s.lower())
    return s.strip("_")


class StageModelRenderer:
    """Renders a dbt staging model SQL file for a single source relation.

    Loads the Jinja template from the package, populates context, and renders SQL.

    Args:
        source_name: dbt source name (used in ``{{ source(...) }}`` calls).
        relation_name: Source table/view name.
        columns: Column metadata as returned by ``DBSchema.get_columns`` —
            a list of dicts with keys ``name`` and ``data_type``.
    """

    def __init__(
        self,
        source_name: str,
        relation_name: str,
        columns: list[dict[str, Any]],
    ) -> None:
        self.source_name = source_name
        self.relation_name = relation_name
        self.columns = columns

        # Compute parallel source/target column name lists
        self._source_columns: list[str] = [c["name"] for c in columns]
        self._target_columns: list[str] = [_to_snake_case(c["name"]) for c in columns]

    @property
    def source_columns(self) -> list[str]:
        """Column names as they appear in the source database."""
        return self._source_columns

    @property
    def target_columns(self) -> list[str]:
        """Snake_case column names for the dbt model."""
        return self._target_columns

    def render(self) -> str:
        """Render the staging model SQL.

        Returns:
            Rendered dbt SQL string ready to be written to a ``.sql`` file.
        """
        template_text = (
            files("db_mcp_for_dbt.templates")
            .joinpath("stage_model.sql.j2")
            .read_text(encoding="utf-8")
        )

        env = Environment(loader=BaseLoader(), undefined=StrictUndefined, keep_trailing_newline=True)
        env.globals["zip"] = zip
        template = env.from_string(template_text)
        sql = template.render(
            source_name=self.source_name,
            relation_name=self.relation_name,
            source_columns=self._source_columns,
            target_columns=self._target_columns,
        )
        logger.debug(
            "Rendered stage model for %s.%s (%d columns)",
            self.source_name, self.relation_name, len(self._source_columns),
        )
        return sql

    def model_yaml(self, model_name: str) -> dict:
        """Return a YAML fragment dict describing the dbt model.

        Args:
            model_name: The dbt model name (e.g. ``stg_schema__table``).

        Returns:
            Dict representing a single entry in the ``models:`` list of a
            dbt docs YAML file.
        """
        return {
            "name": model_name,
            "description": "",
            "columns": [{"name": tgt, "description": ""} for tgt in self._target_columns],
        }

    def source_yaml(self, source_name: str) -> dict:
        """Return a YAML fragment dict describing the dbt source.

        Args:
            source_name: The dbt source name.

        Returns:
            Dict representing a single entry in the ``sources:`` list of a
            dbt sources YAML file.
        """
        return {
            "name": source_name,
            "tables": [
                {
                    "name": self.relation_name,
                    "columns": [{"name": src} for src in self._source_columns],
                }
            ],
        }
