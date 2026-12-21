"""Expose an English tool contract while preserving internal Python and stored data."""
from __future__ import annotations

import inspect
from functools import wraps
from typing import Any, Callable, get_type_hints


def model_tool(
    name: str,
    description: str,
    arguments: dict[str, str] | None = None,
    *,
    values: dict[str, dict[str, str]] | None = None,
    records: dict[str, dict[str, str]] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Adapt names at the callable boundary, including signatures read by Agno."""
    arguments = arguments or {}
    values = values or {}
    records = records or {}

    def decorate(original: Callable[..., Any]) -> Callable[..., Any]:
        signature = inspect.signature(original)
        hints = get_type_hints(original)
        parameters = [
            parameter.replace(
                name=arguments.get(parameter.name, parameter.name),
                annotation=hints.get(parameter.name, parameter.annotation),
            )
            for parameter in signature.parameters.values()
        ]
        exposed = signature.replace(parameters=parameters)
        reverse = {public: private for private, public in arguments.items()}

        @wraps(original)
        def call(*args: Any, **kwargs: Any) -> Any:
            # Python callers retain their internal identifiers; only the schema
            # offered to the model uses the public contract.
            kwargs = {arguments.get(key, key): value for key, value in kwargs.items()}
            bound = exposed.bind(*args, **kwargs)
            translated = {}
            for key, value in bound.arguments.items():
                if key in values and isinstance(value, str):
                    value = values[key].get(value, value)
                if key in records and isinstance(value, list):
                    value = [
                        {records[key].get(field, field): item for field, item in row.items()}
                        if isinstance(row, dict) else row
                        for row in value
                    ]
                translated[reverse.get(key, key)] = value
            return original(**translated)

        call.__name__ = name
        call.__doc__ = description
        call.__signature__ = exposed
        call.__annotations__ = {
            arguments.get(key, key): value for key, value in hints.items()
        }
        return call

    return decorate


def model_spec(
    spec: Any,
    arguments: dict[str, str],
    *,
    values: dict[str, dict[str, str]] | None = None,
) -> Any:
    """Adapt a registry schema and its dictionary-based handler together."""
    from copy import deepcopy
    from dataclasses import replace

    values = values or {}
    schema = deepcopy(spec.parameters)
    properties = schema.get('properties', {})
    schema['properties'] = {
        arguments.get(key, key): value for key, value in properties.items()
    }
    if 'required' in schema:
        schema['required'] = [arguments.get(key, key) for key in schema['required']]
    for key, options in values.items():
        if key in schema['properties'] and 'enum' in schema['properties'][key]:
            schema['properties'][key]['enum'] = list(options)
    reverse = {public: private for private, public in arguments.items()}

    def handler(args: dict[str, Any], ctx: Any) -> Any:
        translated = {}
        for key, value in args.items():
            if key in values and isinstance(value, str):
                value = values[key].get(value, value)
            translated[reverse.get(key, key)] = value
        return spec.handler(translated, ctx)

    return replace(spec, parameters=schema, handler=handler)
