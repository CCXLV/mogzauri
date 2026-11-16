import asyncio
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

MODEL = "openai/gpt-oss-120b"
_URL = "https://api.groq.com/openai/v1/chat/completions"

INSTRUCTION = f"""You are Mogzauri, a helpful travel assistant for trips in Georgia (the country).
Today is {date.today().isoformat()}.
Use get_weather for weather, convert_money for exchange rates, place_info for the local guide,
travel_route for driving distance and time between places,
and georgian_holidays for public holidays on the user's travel dates.
A request may need several tools: call each one you need before answering.
Never invent weather, exchange rates, distances, or holiday dates — call the tool. If a tool returns ERROR, tell the user honestly.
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
                "properties": {"city": {"type": "string"}},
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
                    "amount": {"type": "number"},
                    "from_currency": {"type": "string"},
                    "to_currency": {"type": "string"},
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
                "properties": {"place": {"type": "string"}},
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
                    "origin": {"type": "string"},
                    "destination": {"type": "string"},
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
                    "start_date": {"type": "string"},
                    "end_date": {"type": "string"},
                },
                "required": ["start_date"],
            },
        },
    },
]


def _run_tool(name: str, arguments: str) -> str:
    function = _FUNCTIONS.get(name)
    if function is None:
        return f"ERROR: unknown tool {name}"
    try:
        payload = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return "ERROR: tool arguments were not valid JSON"
    try:
        return str(function(**payload))
    except TypeError as exc:
        return f"ERROR: {exc}"


async def _stream(messages: list[dict], api_key: str) -> AsyncIterator[dict]:
    async with (
        httpx.AsyncClient(timeout=40) as client,
        client.stream(
            "POST",
            _URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": MODEL,
                "messages": messages,
                "tools": _TOOLS,
                "stream": True,
            },
        ) as response,
    ):
        if response.status_code >= 400:
            detail = (await response.aread()).decode(errors="replace")[:300]
            raise RuntimeError(detail or f"Groq returned {response.status_code}")
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line.removeprefix("data:").strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            if chunk.get("error"):
                message = chunk["error"].get("message", "Groq request failed")
                raise RuntimeError(message)
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            if delta.get("content"):
                yield {"kind": "text", "text": delta["content"]}
            for call in delta.get("tool_calls") or []:
                yield {"kind": "tool", "call": call}


async def stream_reply(messages: list[dict], api_key: str) -> AsyncIterator[str]:
    for _ in range(4):
        text = ""
        calls: dict[int, dict[str, str]] = {}
        async for event in _stream(messages, api_key):
            if event["kind"] == "text":
                text += event["text"]
                yield event["text"]
                continue
            call = event["call"]
            slot = calls.setdefault(
                call.get("index", 0),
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
        assistant: dict = {
            "role": "assistant",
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
        if text:
            assistant["content"] = text
        messages.append(assistant)
        for slot in calls.values():
            result = await asyncio.to_thread(_run_tool, slot["name"], slot["arguments"])
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": slot["id"],
                    "content": result,
                }
            )
    yield "I could not finish this request in a few steps. Please ask a narrower question."
