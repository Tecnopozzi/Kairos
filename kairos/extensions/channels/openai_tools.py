"""Validation and bounded RAM accounting for the Chat Completions tool protocol."""
from __future__ import annotations

import json
import re
import sys
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def validate_tools(tools: Any) -> str | None:
    if not isinstance(tools, list):
        return 'tools must be a list'
    names = set()
    keywords = {'type', 'properties', 'required', 'additionalProperties', 'items', 'enum', 'const',
        'description', 'title', 'default', 'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum',
        'multipleOf', 'minLength', 'maxLength', 'pattern', 'minItems', 'maxItems', 'uniqueItems',
        'minProperties', 'maxProperties', 'anyOf', 'oneOf', 'allOf', 'not', 'prefixItems',
        'contains', 'minContains', 'maxContains', 'if', 'then', 'else', 'dependentRequired',
        'dependentSchemas', 'patternProperties', 'propertyNames'}
    def schema_supported(schema):
        if isinstance(schema, bool):
            return True
        if not isinstance(schema, dict) or set(schema) - keywords:
            return False
        for key in ('properties', 'patternProperties', 'dependentSchemas'):
            if key in schema and not all(schema_supported(v) for v in schema[key].values()):
                return False
        for key in ('items', 'additionalProperties', 'not', 'contains', 'if', 'then', 'else', 'propertyNames'):
            if key in schema and not schema_supported(schema[key]):
                return False
        for key in ('anyOf', 'oneOf', 'allOf', 'prefixItems'):
            if key in schema and not all(schema_supported(v) for v in schema[key]):
                return False
        return True
    for tool in tools:
        if not isinstance(tool, dict) or set(tool) != {'type', 'function'} or tool['type'] != 'function':
            return 'Only function tools are supported'
        fn = tool['function']
        if not isinstance(fn, dict) or set(fn) - {'name', 'description', 'parameters', 'strict'}:
            return 'Unsupported function definition'
        name = fn.get('name')
        if not isinstance(name, str) or re.fullmatch(r'[A-Za-z0-9_-]{1,64}', name) is None:
            return 'Invalid function name'
        if name in names:
            return 'Duplicate client function name'
        names.add(name)
        if not isinstance(fn.get('description', ''), str):
            return 'Function description must be text'
        if 'strict' in fn and fn['strict'] is not False:
            return 'strict:true is not supported in this slice'
        schema = fn.get('parameters', {'type': 'object', 'properties': {}})
        try:
            Draft202012Validator.check_schema(schema)
            if not isinstance(schema, dict) or schema.get('type') != 'object' or not schema_supported(schema):
                return 'Unsupported function parameter schema'
        except (SchemaError, TypeError, AttributeError):
            return 'Invalid function parameter schema'
    return None


def normalize_messages(messages: Any) -> list[dict] | None:
    if not isinstance(messages, list) or not messages:
        return None
    normalized = []
    for original in messages:
        if not isinstance(original, dict):
            return None
        message = {k: v for k, v in original.items() if v is not None or k == 'content'}
        if 'name' in message and not isinstance(message['name'], str):
            return None
        role = message.get('role')
        if role in ('system', 'developer', 'user', 'assistant') and isinstance(message.get('content'), list):
            parts = message['content']
            if any(not isinstance(part, dict) or set(part) != {'type', 'text'}
                   or part['type'] != 'text' or not isinstance(part['text'], str) for part in parts):
                return None
            message['content'] = '\n'.join(part['text'] for part in parts)
        if role == 'assistant' and message.get('tool_calls'):
            if set(message) - {'role', 'content', 'tool_calls', 'name'} or message.get('content') not in (None, ''):
                return None
            calls = message['tool_calls']
            if not isinstance(calls, list) or len(calls) != 1:
                return None
            call = calls[0]
            if (not isinstance(call, dict) or set(call) != {'id', 'type', 'function'}
                    or call.get('type') != 'function' or not isinstance(call.get('id'), str)):
                return None
            fn = call['function']
            if (not isinstance(fn, dict) or set(fn) != {'name', 'arguments'}
                    or not all(isinstance(fn[k], str) for k in fn)):
                return None
            message['content'] = None
        elif role == 'tool':
            message.pop('name', None)
            if (set(message) != {'role', 'tool_call_id', 'content'}
                    or not isinstance(message['tool_call_id'], str) or not isinstance(message['content'], str)):
                return None
        elif (not isinstance(role, str) or role not in {'system', 'developer', 'user', 'assistant'}
                or set(message) - {'role', 'content', 'name'}
                or not isinstance(message.get('content'), str)):
            return None
        normalized.append(message)
    return normalized


def retained_bytes(*objects: Any) -> int:
    """Measure the retained object graph once, including Unicode, raw results and receipts."""
    seen = set()
    def size(value):
        if id(value) in seen:
            return 0
        seen.add(id(value))
        total = sys.getsizeof(value)
        if isinstance(value, dict):
            total += sum(size(k) + size(v) for k, v in value.items())
        elif isinstance(value, (tuple, list, set)):
            total += sum(size(v) for v in value)
        elif hasattr(value, '__dict__'):
            total += size(vars(value))
        return total
    return sum(size(value) for value in objects)
