import asyncio
import csv
from dataclasses import dataclass
from io import StringIO
from typing import Any, Optional
import os
import re
import json
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI
import asyncio
from McpMarketDataClient import McpMarketDataClient, Quote
import json
import asyncio
from openai import OpenAI

client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))


ACTUAL_MCP_TOOL_NAME = "get_stock_quote"


async def get_stock_quote_via_mcp(symbol: str) -> dict:
    async with McpMarketDataClient("6E5LFDJ23KE1F4LH") as mcp_client:
        quote = await mcp_client.get_global_quote(symbol)
        return {
            "symbol": quote.symbol,
            "price": quote.price,
            "open": quote.open,
            "high": quote.high,
            "low": quote.low,
            "previous_close": quote.previous_close,
            "change": quote.change,
            "change_percent": quote.change_percent,
            "volume": quote.volume,
            "latest_day": quote.latest_day,
        }

def extract_names(tool_list_result) -> list[str]:
    """
    Extract tool names from MCP TOOL_LIST response.
    Handles:
    - JSON structuredContent
    - JSON inside text
    - plain text fallback
    """

    # 1️⃣ Try structuredContent (best case)
    if getattr(tool_list_result, "structuredContent", None):
        data = tool_list_result.structuredContent

        if isinstance(data, dict) and "tools" in data:
            return [t["name"] for t in data["tools"] if "name" in t]

    # 2️⃣ Extract raw text
    text_parts = []
    for item in getattr(tool_list_result, "content", []) or []:
        txt = getattr(item, "text", None)
        if txt:
            text_parts.append(txt)

    full_text = "\n".join(text_parts).strip()

    if not full_text:
        return []

    # 3️⃣ Try parse as JSON directly
    try:
        data = json.loads(full_text)
        if isinstance(data, dict) and "tools" in data:
            return [t["name"] for t in data["tools"] if "name" in t]
    except:
        pass

    # 4️⃣ Try regex for JSON-like "name": "XYZ"
    names = re.findall(r'"name"\s*:\s*"([^"]+)"', full_text)
    if names:
        return list(set(names))

    # 5️⃣ Fallback: uppercase tool names (Alpha Vantage style)
    lines = full_text.splitlines()
    candidates = []

    for line in lines:
        line = line.strip()

        # Match typical tool names like GLOBAL_QUOTE, RSI, etc.
        if re.match(r"^[A-Z0-9_]+$", line):
            candidates.append(line)

    return list(set(candidates))

async def build_openai_tools(session):
    tools_result = await session.call_tool("TOOL_LIST", {})
    tool_names = extract_names(tools_result)

    openai_tools = []

    for name in tool_names:
        schema_result = await session.call_tool("TOOL_GET", {"tool_name": name})

        input_schema = None
        description = f"Alpha Vantage tool {name}"

        # 1. Try structuredContent first
        structured = getattr(schema_result, "structuredContent", None)
        if isinstance(structured, dict):
            description = structured.get("description", description)
            input_schema = structured.get("inputSchema")

        # 2. Fallback: parse JSON from text
        if input_schema is None:
            text_parts = []
            for item in getattr(schema_result, "content", []) or []:
                txt = getattr(item, "text", None)
                if txt:
                    text_parts.append(txt)

            raw_text = "\n".join(text_parts).strip()

            if raw_text:
                try:
                    data = json.loads(raw_text)
                    if isinstance(data, dict):
                        description = data.get("description", description)
                        input_schema = data.get("inputSchema")
                except Exception:
                    pass

        # 3. Validate / repair schema for OpenAI
        if not isinstance(input_schema, dict) or input_schema.get("type") != "object":
            input_schema = {
                "type": "object",
                "properties": {},
                "additionalProperties": True
            }

        if "properties" not in input_schema or not isinstance(input_schema["properties"], dict):
            input_schema["properties"] = {}

        if "required" in input_schema and not isinstance(input_schema["required"], list):
            input_schema["required"] = []

        openai_tools.append({
            "type": "function",
            "name": name,
            "description": description,
            "parameters": input_schema
        })

    return openai_tools



class ChatSession:
    def __init__(self):
        self.conversation_id = None

    async def ask_llm(self, user_question: str) -> str:
        async with McpMarketDataClient(api_key="6E5LFDJ23KE1F4LH") as mcp_client:
            openai_tools = await build_openai_tools(mcp_client.session)

            request_args = {
                "model": "gpt-5.4",
                "input": user_question,
                "tools": openai_tools,
                "store": True,  # keep response available for continued state
            }

            # Reuse the same conversation on later turns
            if self.conversation_id:
                request_args["conversation"] = self.conversation_id

            response = client.responses.create(**request_args)

            # Save the conversation id after the first turn
            if getattr(response, "conversation", None):
                # depending on SDK shape this may be a string or object
                self.conversation_id = (
                    response.conversation
                    if isinstance(response.conversation, str)
                    else response.conversation.id
                )

            while True:
                function_calls = [
                    item for item in response.output
                    if item.type == "function_call"
                ]

                if not function_calls:
                    return response.output_text

                tool_outputs = []

                for call in function_calls:
                    args = json.loads(call.arguments) if call.arguments else {}

                    # Call the actual MCP tool requested by the model
                    result = await mcp_client.session.call_tool(call.name, args)

                    text_parts = []
                    for item in getattr(result, "content", []) or []:
                        txt = getattr(item, "text", None)
                        if txt:
                            text_parts.append(txt)

                    output_text = "\n".join(text_parts).strip()

                    tool_outputs.append({
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": output_text
                    })

                next_args = {
                    "model": "gpt-5.4",
                    "input": tool_outputs,
                }

                # Continue within the same conversation
                if self.conversation_id:
                    next_args["conversation"] = self.conversation_id
                else:
                    next_args["previous_response_id"] = response.id

                response = client.responses.create(**next_args)

                if getattr(response, "conversation", None):
                    self.conversation_id = (
                        response.conversation
                        if isinstance(response.conversation, str)
                        else response.conversation.id
                    )


async def main():
    chat = ChatSession()

    print("Ask anything:")
    while True:
        user_input = input("> ").strip()
        if user_input == "":
            break

        answer = await chat.ask_llm(user_input)
        print(answer)


if __name__ == "__main__":
    asyncio.run(main())