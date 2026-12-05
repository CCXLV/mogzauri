import asyncio
import inspect
import json
from collections.abc import AsyncIterator
from datetime import date

import httpx

from mogzauri.agent.tools import (
    convert_money,
    georgian_holidays,
    get_weather,
    place_info,
    travel_route,
)
from mogzauri.config import LLMConfig

MAX_STEPS = 5


def instruction() -> str:
    today = date.today()
    return f"""You are Mogzauri, a helpful travel assistant for trips in Georgia (the country).
Today is {today.isoformat()} ({today.strftime("%A")}).
Use get_weather for weather, convert_money for exchange rates, place_info for the local guide,
travel_route for driving distance and time between places,
and georgian_holidays for public holidays on the user's travel dates.
A request may need several tools: call each one you need before answering.
Never invent weather, exchange rates, distances, or holiday dates — call the tool.
If a tool returns ERROR, read it: fix the arguments and call the tool again if you can, otherwise tell the user honestly what went wrong.
If no tool fits the request, answer from general knowledge only for general travel advice, and say that you have no live data for it.
Answer briefly and practically, in Markdown.
Always reply in the language of the user's latest message: English question, English answer; Georgian question, Georgian answer.
When writing Georgian, write natural everyday Georgian, not word-for-word translations of English phrases.
Skip filler pleasantries. If the user thanks you, reply simply, e.g. "არაფრის!" or "სიამოვნებით!".
Never write phrases like "გთხოვთ!" as a reply to thanks or "სიამაყით გეხმარებით".
"""


_FUNCTIONS = {
    "get_weather": get_weather,
    "convert_money": convert_money,
    "place_info": place_info,
    "travel_route": travel_route,
    "georgian_holidays": georgian_holidays,
}

_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Current weather for a city. Call this for any weather question instead of guessing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "City name, e.g. Tbilisi or Batumi",
                    },
                },
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "convert_money",
            "description": "Convert money with a live rate. Use ISO codes such as USD, EUR, or GEL.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {
                        "type": "number",
                        "description": "Amount of money to convert, e.g. 100",
                    },
                    "from_currency": {
                        "type": "string",
                        "description": "3-letter ISO code to convert from, e.g. USD",
                    },
                    "to_currency": {
                        "type": "string",
                        "description": "3-letter ISO code to convert to, e.g. GEL",
                    },
                },
                "required": ["amount", "from_currency", "to_currency"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_info",
            "description": "Short local guide for a well-known place in Georgia.",
            "parameters": {
                "type": "object",
                "properties": {
                    "place": {
                        "type": "string",
                        "description": "Place in Georgia, e.g. Kazbegi or Sighnaghi",
                    },
                },
                "required": ["place"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "travel_route",
            "description": "Driving distance and time between two places. Call this instead of guessing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "origin": {
                        "type": "string",
                        "description": "Where the trip starts, e.g. Tbilisi",
                    },
                    "destination": {
                        "type": "string",
                        "description": "Where the trip ends, e.g. Kazbegi",
                    },
                },
                "required": ["origin", "destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "georgian_holidays",
            "description": "Public holidays in Georgia between two dates (YYYY-MM-DD). Use for holiday questions or to check the user's travel dates.",
            "parameters": {
                "type": "object",
                "properties": {
                    "start_date": {
                        "type": "string",
                        "description": "First day, YYYY-MM-DD",
                    },
                    "end_date": {
                        "type": "string",
                        "description": "Last day, YYYY-MM-DD; omit for a single day",
                    },
                },
                "required": ["start_date"],
            },
        },
    },
]


def _usage(name: str) -> str:
    params = ", ".join(inspect.signature(_FUNCTIONS[name]).parameters)
    return f"{name}({params})"


def _tool_call_label(name: str, arguments: str) -> str:
    try:
        payload = json.loads(arguments)
    except json.JSONDecodeError:
        return f"{name}({arguments})"
    if not isinstance(payload, dict):
        return f"{name}({arguments})"
    values = ", ".join(
        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        for value in payload.values()
    )
    return f"{name}({values})"


def _run_tool(name: str, arguments: str) -> str:
    function = _FUNCTIONS.get(name)
    if function is None:
        known = ", ".join(_FUNCTIONS)
        return f"ERROR: there is no tool called {name!r}. Available tools: {known}."
    try:
        payload = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return f"ERROR: the arguments were not valid JSON. Call it again as {_usage(name)} with a JSON object."
    if not isinstance(payload, dict):
        return f"ERROR: the arguments must be a JSON object. Call it again as {_usage(name)}."
    try:
        inspect.signature(function).bind(**payload)
    except TypeError as exc:
        return f"ERROR: wrong arguments ({exc}). Call it again as {_usage(name)}."
    try:
        return str(function(**payload))
    except Exception as exc:
        return f"ERROR: {name} failed unexpectedly ({type(exc).__name__}: {exc})"


async def _stream(messages: list[dict], llm: LLMConfig) -> AsyncIterator[dict]:
    url = llm.BASE_URL.rstrip("/") + "/chat/completions"
    try:
        async with (
            httpx.AsyncClient(timeout=llm.TIMEOUT) as client,
            client.stream(
                "POST",
                url,
                json={
                    "model": llm.MODEL,
                    "messages": messages,
                    "tools": _TOOLS,
                    "stream": True,
                },
            ) as response,
        ):
            if response.status_code >= 400:
                detail = (await response.aread()).decode(errors="replace")[:300]
                raise RuntimeError(
                    detail or f"the model server returned {response.status_code}"
                )
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                if chunk.get("error"):
                    message = chunk["error"].get("message", "the model request failed")
                    raise RuntimeError(message)
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                if delta.get("content"):
                    yield {"kind": "text", "text": delta["content"]}
                for call in delta.get("tool_calls") or []:
                    yield {"kind": "tool", "call": call}
    except httpx.ConnectError as exc:
        raise RuntimeError(
            f"cannot reach the local model at {llm.BASE_URL}. Start Ollama and pull {llm.MODEL}."
        ) from exc
    except httpx.ReadTimeout as exc:
        raise RuntimeError("the local model took too long to answer") from exc


async def stream_reply(
    messages: list[dict], llm: LLMConfig
) -> AsyncIterator[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    for _ in range(MAX_STEPS):
        text = ""
        calls: dict[int, dict[str, str]] = {}
        async for event in _stream(messages, llm):
            if event["kind"] == "text":
                text += event["text"]
                yield {"kind": "text", "text": event["text"]}
                continue
            call = event["call"]
            slot = calls.setdefault(
                call.get("index", len(calls)),
                {"id": "", "name": "", "arguments": ""},
            )
            if call.get("id"):
                slot["id"] = call["id"]
            function = call.get("function") or {}
            slot["name"] += function.get("name") or ""
            slot["arguments"] += function.get("arguments") or ""
        if not calls:
            messages.append({"role": "assistant", "content": text})
            return
        for index, slot in calls.items():
            if not slot["id"]:
                slot["id"] = f"call_{index}"
        messages.append(
            {
                "role": "assistant",
                "content": text,
                "tool_calls": [
                    {
                        "id": slot["id"],
                        "type": "function",
                        "function": {
                            "name": slot["name"],
                            "arguments": slot["arguments"],
                        },
                    }
                    for slot in calls.values()
                ],
            }
        )
        for slot in calls.values():
            yield {
                "kind": "tool_call",
                "text": _tool_call_label(slot["name"], slot["arguments"]),
            }
            key = (slot["name"], slot["arguments"])
            if key in seen:
                result = "ERROR: you already called this tool with the same arguments. Use the earlier result and answer the user."
            else:
                seen.add(key)
                result = await asyncio.to_thread(
                    _run_tool, slot["name"], slot["arguments"]
                )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": slot["id"],
                    "content": result,
                }
            )
    yield {
        "kind": "text",
        "text": "I could not finish this request in a few steps. Please ask a narrower question.",
    }
