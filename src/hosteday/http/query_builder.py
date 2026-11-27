"""Laravel-compatible query parameter builder with strict filter validation."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

from hosteday.config.hosteday_option_keys import HostedayOptionKeys

FILTERS_QUERY_KEY = "filters"
MAX_FILTERS = 20
MAX_FILTER_VALUES = 100
_FILTER_FIELD_PATTERN = re.compile(r"^[a-zA-Z0-9_]+$")


class QueryBuilder:
    """Builds validated HosteDay resource URLs and Laravel bracket-syntax query parameters."""

    @classmethod
    def build_resource_query_parameters(
        cls,
        *,
        query_parameters: Mapping[str, Any] | None = None,
        search: str | None = None,
        filters: Mapping[str, Any] | None = None,
        relation_field: str | None = None,
        relation_value: Any = None,
    ) -> dict[str, Any] | None:
        clean_search = search.strip() if search is not None else None
        clean_relation_field = relation_field.strip() if relation_field is not None else None

        has_relation_field = bool(clean_relation_field)
        has_relation_value = relation_value is not None and (
            not isinstance(relation_value, str) or bool(relation_value.strip())
        )

        if has_relation_field != has_relation_value:
            raise ValueError("relation_field and relation_value must be provided together.")

        result: dict[str, Any] = dict(query_parameters) if query_parameters else {}

        if clean_search:
            result[HostedayOptionKeys.SEARCH] = clean_search

        normalized_filters = cls.normalize_filters(filters)
        if normalized_filters is not None:
            result[FILTERS_QUERY_KEY] = normalized_filters

        if has_relation_field and clean_relation_field is not None:
            result[HostedayOptionKeys.RELATION_FIELD] = clean_relation_field
            result[HostedayOptionKeys.RELATION_VALUE] = (
                relation_value.strip() if isinstance(relation_value, str) else relation_value
            )

        return result or None

    @classmethod
    def normalize_filters(cls, filters: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if not filters:
            return None

        if len(filters) > MAX_FILTERS:
            raise ValueError(f"A maximum of {MAX_FILTERS} filters is allowed.")

        normalized: dict[str, Any] = {}
        for raw_field, raw_value in filters.items():
            field = str(raw_field).strip()
            if not field or not _FILTER_FIELD_PATTERN.match(field):
                raise ValueError(
                    "Filter field names may contain letters, numbers, and underscores only."
                )

            value = cls._normalize_filter_value(field, raw_value)
            if value is not None:
                normalized[field] = value

        return normalized or None

    @classmethod
    def _normalize_filter_value(cls, field: str, value: Any) -> Any:
        if value is None:
            return None

        if isinstance(value, (list, tuple, set, frozenset)):
            if len(value) > MAX_FILTER_VALUES:
                raise ValueError(
                    f"A maximum of {MAX_FILTER_VALUES} values is allowed per filter ({field})."
                )
            values: list[Any] = []
            for item in value:
                normalized_item = cls._normalize_filter_scalar(field, item)
                if normalized_item is not None and not any(
                    type(existing) is type(normalized_item) and existing == normalized_item
                    for existing in values
                ):
                    values.append(normalized_item)
            return values or None

        return cls._normalize_filter_scalar(field, value)

    @staticmethod
    def _normalize_filter_scalar(field: str, value: Any) -> str | int | float | bool | None:
        if value is None:
            return None

        if isinstance(value, str):
            clean = value.strip()
            return clean if clean else None

        if isinstance(value, (bool, int, float)):
            return value

        raise ValueError(
            f"Filter values for '{field}' must be strings, numbers, booleans, or lists of them."
        )

    @classmethod
    def append_id_to_url(cls, base_url: str, resource_id: Any) -> str:
        """Appends ``resource_id`` as a single percent-encoded final path segment."""
        clean_id = str(resource_id).strip()
        if not clean_id:
            raise ValueError("The resource ID cannot be empty.")

        parsed = urlsplit(base_url)
        trimmed_path = parsed.path.rstrip("/")
        encoded_id = quote(clean_id, safe="")
        new_path = f"{trimmed_path}/{encoded_id}"
        return urlunsplit((parsed.scheme, parsed.netloc, new_path, parsed.query, ""))

    @classmethod
    def flatten_query_parameters(
        cls,
        url_with_existing_query: str,
        query_parameters: Mapping[str, Any] | None,
    ) -> tuple[str, list[tuple[str, str]]]:
        """Merges existing URL query parameters with Laravel bracket-encoded parameters."""
        parsed = urlsplit(url_with_existing_query)
        base_without_query = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))

        existing_pairs = parse_qsl(parsed.query, keep_blank_values=False)
        if not query_parameters:
            return base_without_query, existing_pairs

        new_pairs: list[tuple[str, str]] = []
        overridden_keys: set[str] = set()

        for key, value in query_parameters.items():
            pairs_for_key: list[tuple[str, str]] = []
            cls._append_query_param(pairs_for_key, str(key), value)
            for k, _ in pairs_for_key:
                overridden_keys.add(k)
            new_pairs.extend(pairs_for_key)

        merged: list[tuple[str, str]] = [
            (k, v) for (k, v) in existing_pairs if k not in overridden_keys
        ]
        merged.extend(new_pairs)
        return base_without_query, merged

    @classmethod
    def _append_query_param(
        cls,
        result: list[tuple[str, str]],
        key: str,
        value: Any,
    ) -> None:
        if value is None:
            return

        clean_key = key.strip()
        if not clean_key:
            raise ValueError("Query parameter names cannot be empty.")

        if isinstance(value, Mapping):
            for nested_key_raw, nested_value in value.items():
                nested_key = str(nested_key_raw).strip()
                if not nested_key:
                    raise ValueError("Nested query parameter names cannot be empty.")
                cls._append_query_param(result, f"{clean_key}[{nested_key}]", nested_value)
            return

        if isinstance(value, Iterable) and not isinstance(value, (str, bytes, bytearray)):
            items: list[str] = []
            for item in value:
                if item is None:
                    continue
                if isinstance(item, Mapping) or (
                    isinstance(item, Iterable) and not isinstance(item, (str, bytes, bytearray))
                ):
                    raise ValueError("Query parameter lists may contain scalar values only.")
                items.append(cls._stringify_value(item))
            for item_str in items:
                result.append((f"{clean_key}[]", item_str))
            return

        result.append((clean_key, cls._stringify_value(value)))

    @staticmethod
    def _stringify_value(value: Any) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        return str(value)
