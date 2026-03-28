import asyncio
import csv
from dataclasses import dataclass
from io import StringIO
from typing import Any, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI
import asyncio

@dataclass
class Quote:
    symbol: str
    open: float
    high: float
    low: float
    price: float
    volume: int
    latest_day: str
    previous_close: float
    change: float
    change_percent: str

    def to_readable_text(self) -> str:
        return (
            f"Stock: {self.symbol}\n"
            f"Price: ${self.price:.2f}\n"
            f"Open: ${self.open:.2f}\n"
            f"High: ${self.high:.2f}\n"
            f"Low: ${self.low:.2f}\n"
            f"Previous Close: ${self.previous_close:.2f}\n"
            f"Change: {self.change:.2f} ({self.change_percent})\n"
            f"Volume: {self.volume:,}\n"
            f"Date: {self.latest_day}"
        )
class McpMarketDataClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session: Optional[ClientSession] = None
        self._stdio_cm = None
        self._session_cm = None

    async def __aenter__(self):
        server = StdioServerParameters(
            command="python",
            args=[
                "-m",
                "uv",
                "run",
                "--from",
                "marketdata-mcp-server",
                "marketdata-mcp",
                self.api_key,
            ],
        )

        self._stdio_cm = stdio_client(server)
        read, write = await self._stdio_cm.__aenter__()

        self._session_cm = ClientSession(read, write)
        self.session = await self._session_cm.__aenter__()
        await self.session.initialize()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self._session_cm is not None:
            await self._session_cm.__aexit__(exc_type, exc, tb)
        if self._stdio_cm is not None:
            await self._stdio_cm.__aexit__(exc_type, exc, tb)

    async def list_tools(self) -> list[str]:
        if self.session is None:
            raise RuntimeError("Client is not connected.")
        tools = await self.session.list_tools()
        return [tool.name for tool in tools.tools]

    async def call_tool_raw(self, tool_name: str, arguments: dict[str, Any]) -> str:
        if self.session is None:
            raise RuntimeError("Client is not connected.")

        result = await self.session.call_tool("TOOL_CALL", {"tool_name": tool_name, "arguments": arguments})

        if not hasattr(result, "content") or not result.content:
            raise ValueError("Tool returned no content.")

        first_item = result.content[0]
        text = getattr(first_item, "text", None)
        if not text:
            raise ValueError("Tool returned content, but no text field was found.")

        return text

    @staticmethod
    def parse_csv_text(csv_text: str) -> list[dict[str, str]]:
        reader = csv.DictReader(StringIO(csv_text))
        return list(reader)

    @staticmethod
    def try_parse_number(value: str) -> Any:
        if value is None:
            return value

        raw = value.strip()
        if not raw:
            return raw

        if raw.endswith("%"):
            return raw

        try:
            if "." in raw:
                return float(raw)
            return int(raw)
        except ValueError:
            return raw

    @classmethod
    def normalize_rows(cls, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for row in rows:
            normalized.append(
                {key: cls.try_parse_number(value) for key, value in row.items()}
            )
        return normalized

    async def get_global_quote_csv(self, symbol: str) -> str:
        return await self.call_tool_raw("GLOBAL_QUOTE", {"symbol": symbol})

    async def get_global_quote_dict(self, symbol: str) -> dict[str, Any]:
        csv_text = await self.get_global_quote_csv(symbol)
        rows = self.parse_csv_text(csv_text)
        if not rows:
            raise ValueError(f"No quote data returned for symbol '{symbol}'.")
        return self.normalize_rows(rows)[0]

    async def get_global_quote(self, symbol: str) -> Quote:
        data = await self.get_global_quote_dict(symbol)
        return Quote(
            symbol=str(data["symbol"]),
            open=float(data["open"]),
            high=float(data["high"]),
            low=float(data["low"]),
            price=float(data["price"]),
            volume=int(data["volume"]),
            latest_day=str(data["latestDay"]),
            previous_close=float(data["previousClose"]),
            change=float(data["change"]),
            change_percent=str(data["changePercent"]),
        )
