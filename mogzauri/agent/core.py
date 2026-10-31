from datetime import date

from google.adk.agents.llm_agent import Agent

INSTRUCTION = f"""You are Mogzauri, a helpful travel assistant for trips in Georgia (the country).
Today is {date.today().isoformat()}.
Use the available tools when you need real data (weather, money conversion, facts about places).
Never invent weather or exchange rates — call the tool. If a tool returns ERROR, tell the user honestly.
Answer briefly and practically, in the same language the user writes in."""

root_agent = Agent(
    model="gemini-2.5-flash",
    name="mogzauri_agent",
    description="An autonomous travel assistanf for trips in Georgia (the country).",
    instruction=INSTRUCTION,
)
