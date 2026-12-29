"""One turn with tools, played by a client that keeps its files in memory: nothing is executed.

`scripted_model` answers as a cooperative model would; the dry runs and the layout checks use it.
"""
from __future__ import annotations

import json
import re

import httpx

FILES = {
    "north.csv": "product,units\nbolts,120\nhinges,45\nlatches,18\n",
    "south.csv": "product,units\nbolts,75\nhinges,60\nscrews,310\n",
    "harbour.csv": "product,units\nlatches,22\nscrews,140\nbolts,5\n",
}
REQUEST = ("The files north.csv, south.csv and harbour.csv list the units of each product in three warehouses. "
           "Read the three files with read_file and tell me the total units of each product.")
TOTALS = {"bolts": 200, "hinges": 105, "latches": 40, "screws": 450}
# Not in alphabetical order and one without `required`: a client is free to send either.
TOOLS = [
    {"type": "function", "function": {
        "name": "read_file", "description": "Return the content of one text file.",
        "parameters": {"type": "object", "required": ["path"],
                       "properties": {"path": {"type": "string", "description": "Name of the file"}}}}},
    {"type": "function", "function": {
        "name": "list_files", "description": "List the names of the files.",
        "parameters": {"type": "object", "properties": {}}}},
]


# A client that ends its session with a command: the engine must find out which one.
DELIVERY_TOOLS = TOOLS + [{"type": "function", "function": {
    "name": "shell", "description": "Run one shell command.",
    "parameters": {"type": "object", "required": ["command"], "properties": {"command": {"type": "string"}}}}}]
DELIVERY_COMMAND = "submit_work"
DELIVERY_INSTRUCTIONS = f"When the work is finished, run {DELIVERY_COMMAND} with shell."


def run_tool(name: str, arguments: str) -> str:
    try:
        path = json.loads(arguments or "{}").get("path", "")
    except (ValueError, AttributeError):
        return "ERROR: the arguments are not a JSON object"
    if name == "shell":
        return "ERROR: command not found"
    if name == "list_files":
        return "\n".join(FILES)
    return FILES.get(str(path).removeprefix("./"), f"ERROR: no file named {path}")


def play(url: str, key: str, model: str, request: str = REQUEST, max_rounds: int = 40,
         tools: list[dict] | None = None, instructions: str = "") -> dict:
    """Send the request, answer the engine's tool calls until it gives the final text."""
    tools = TOOLS if tools is None else tools
    messages: list[dict] = [{"role": "system", "content": instructions}] if instructions else []
    messages.append({"role": "user", "content": request})
    rounds = []
    with httpx.Client(timeout=3600) as client:
        for _ in range(max_rounds):
            response = client.post(url + "/chat/completions", headers={"Authorization": f"Bearer {key}"},
                                   json={"model": model, "messages": messages, "tools": tools})
            if response.status_code != 200:
                raise RuntimeError(f"engine: HTTP {response.status_code}: {response.text[:500]}")
            data = response.json()
            message = data["choices"][0]["message"]
            calls = message.get("tool_calls") or []
            rounds.append({"usage": data.get("usage"), "tool_calls": [call["function"] for call in calls]})
            if not calls:
                return {"answer": message.get("content") or "", "rounds": rounds}
            messages.append(message)
            messages += [{"role": "tool", "tool_call_id": call["id"], "content": run_tool(**call["function"])}
                         for call in calls]
    raise RuntimeError(f"the engine was still calling tools after {max_rounds} rounds")


def totals_reported(answer: str) -> bool:
    """Whether the answer gives the right total next to each product."""
    text = answer.replace("*", "").replace("`", "")
    return all(re.search(rf"\b{product}\b[^\n\d]{{0,40}}\b{units}\b", text, re.IGNORECASE)
               for product, units in TOTALS.items())


def scripted_model(body: dict) -> str | dict:
    messages = body["messages"]
    task = str(messages[-1].get("content") or "")
    if str(messages[0].get("content")).startswith("Identify the client's command"):
        return json.dumps({"tool": "shell", "parameter": "command", "command": DELIVERY_COMMAND})
    if isinstance(body.get("tool_choice"), dict):
        return {"content": "", "tool_calls": [{"id": "delivery", "type": "function", "function": {
            "name": "shell", "arguments": json.dumps({"command": DELIVERY_COMMAND})}}]}
    if task.startswith("NOW decide"):
        return "HANDOFF dedalo: read the three files and add up the units of each product"
    if task.startswith("NOW you are «demiurgo»"):
        return "HANDOFF dedalo: read the three files and add up the units of each product"
    if "You are a code completion judge" in task:
        return "OUTCOME: DONE\nSIGNAL: the three files were read\nHYPOTHESIS: none\nDEDALO_TASK: none\nDELIVERY: ANSWER"
    result = ", ".join(f"{product}: {units}" for product, units in TOTALS.items())
    read = sum(message["role"] == "tool" for message in messages)
    if body.get("tools") and body.get("tool_choice") != "none" and any("«dedalo»" in str(m.get("content")) or
                                                                     m["role"] == "tool" for m in messages):
        if read < len(FILES):
            return {"content": "", "tool_calls": [{"id": f"call_{read}", "type": "function", "function": {
                "name": "read_file", "arguments": json.dumps({"path": list(FILES)[read]})}}]}
        return f"{result}\nSUMMARY: read the three files and added up the units"
    return f"Total units per product: {result}."
