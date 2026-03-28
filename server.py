import asyncio
import os
from dotenv import load_dotenv
from typing import Dict, Optional
import json
from contextlib import asynccontextmanager
import httpx

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

from openai import OpenAI

# Load environment variables from .env file
load_dotenv()

# Get API keys from environment variables
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ALPHA_VANTAGE_API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY", "6E5LFDJ23KE1F4LH")

client = OpenAI(api_key=OPENAI_API_KEY)

# Store active chat sessions
chat_sessions: Dict[str, "ChatSession"] = {}


class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None


class ChatResponse(BaseModel):
    response: str
    conversation_id: str


class ChatSession:
    def __init__(self):
        self.messages: list = []

    async def get_stock_quote(self, symbol: str) -> dict:
        """Fetch stock quote from Alpha Vantage API"""
        async with httpx.AsyncClient() as http_client:
            response = await http_client.get(
                "https://www.alphavantage.co/query",
                params={
                    "function": "GLOBAL_QUOTE",
                    "symbol": symbol,
                    "apikey": ALPHA_VANTAGE_API_KEY
                }
            )
            data = response.json()
            if "Global Quote" in data:
                quote = data["Global Quote"]
                return {
                    "symbol": quote.get("01. symbol", symbol),
                    "price": quote.get("05. price", "N/A"),
                    "open": quote.get("02. open", "N/A"),
                    "high": quote.get("03. high", "N/A"),
                    "low": quote.get("04. low", "N/A"),
                    "previous_close": quote.get("10. previous close", "N/A"),
                    "change": quote.get("09. change", "N/A"),
                    "change_percent": quote.get("10. change percent", "N/A"),
                    "volume": quote.get("06. volume", "N/A"),
                    "latest_day": quote.get("07. latest trading day", "N/A"),
                }
            return {"error": "Could not fetch quote", "symbol": symbol}

    async def ask_llm(self, user_question: str) -> str:
        """Process a user question through the LLM with stock tools"""
        # Add user message to history
        self.messages.append({"role": "user", "content": user_question})

        # Define tools for OpenAI
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "get_stock_quote",
                    "description": "Get real-time stock quote for a given symbol. Use this when user asks about stock prices, quotes, or market data.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "symbol": {
                                "type": "string",
                                "description": "Stock ticker symbol (e.g., AAPL, GOOGL, MSFT)"
                            }
                        },
                        "required": ["symbol"]
                    }
                }
            }
        ]

        response = client.chat.completions.create(
            model="gpt-4o",
            messages=self.messages,
            tools=tools,
            tool_choice="auto"
        )

        assistant_message = response.choices[0].message

        # Check for tool calls
        while assistant_message.tool_calls:
            # Add assistant message with tool calls to history
            self.messages.append({
                "role": "assistant",
                "content": assistant_message.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    }
                    for tc in assistant_message.tool_calls
                ]
            })

            # Execute each tool call
            for tool_call in assistant_message.tool_calls:
                function_name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
                except json.JSONDecodeError:
                    args = {}

                if function_name == "get_stock_quote":
                    result = await self.get_stock_quote(args.get("symbol", "UNKNOWN"))
                    output_text = json.dumps(result, indent=2)
                else:
                    output_text = f"Unknown function: {function_name}"

                # Add tool result to messages
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": output_text
                })

            # Get next response from LLM
            response = client.chat.completions.create(
                model="gpt-4o",
                messages=self.messages,
                tools=tools,
                tool_choice="auto"
            )

            assistant_message = response.choices[0].message

        # Add final assistant response to history
        self.messages.append({"role": "assistant", "content": assistant_message.content})

        return assistant_message.content


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Clean up chat sessions on shutdown"""
    yield
    chat_sessions.clear()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/api/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    """Handle chat messages"""
    try:
        if request.conversation_id and request.conversation_id in chat_sessions:
            session = chat_sessions[request.conversation_id]
        else:
            session = ChatSession()
            chat_sessions[request.conversation_id or str(id(session))] = session

        response_text = await session.ask_llm(request.message)

        conv_id = request.conversation_id or str(id(session))

        return ChatResponse(
            response=response_text,
            conversation_id=conv_id
        )
    except Exception as e:
        import traceback
        print(f"Error: {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
