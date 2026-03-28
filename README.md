# FinChat Bot - React UI

A financial chatbot with a React frontend that connects to Alpha Vantage market data.

## Project Structure

```
.
├── main.py          # Original CLI chatbot
├── server.py        # FastAPI backend server
├── .env             # API keys (create this file)
├── requirements.txt # Python dependencies
└── frontend/        # React frontend application
```

## Setup Instructions

### 1. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 2. Install Frontend Dependencies

```bash
cd frontend
npm install
```

### 3. Configure API Keys

Create a `.env` file in the project root with your API keys:

```bash
OPENAI_API_KEY=sk-...your-openai-api-key
ALPHA_VANTAGE_API_KEY=...your-alpha-vantage-key
```

**Get your API keys:**
- OpenAI: https://platform.openai.com/api-keys
- Alpha Vantage: https://www.alphavantage.co/support/#api-key

## Running the Application

### Start the Backend Server

```bash
python server.py
```

The server will start on `http://localhost:8000`

### Start the Frontend (in a new terminal)

```bash
cd frontend
npm run dev
```

The frontend will start on `http://localhost:5173` (or next available port)

## Features

- **Real-time Chat Interface**: Modern chat UI for interacting with the financial chatbot
- **Conversation State**: Maintains conversation context across multiple messages
- **Stock Data**: Connects to Alpha Vantage for real-time stock market data
- **Responsive Design**: Works on desktop and mobile devices
- **Dark Theme**: Easy on the eyes for extended use

## Usage Examples

Try asking questions like:
- "What's the current price of AAPL?"
- "Get me a quote for GOOGL"
- "Show me market data for MSFT"

## API Endpoints

- `POST /api/chat` - Send a chat message
  - Request: `{ "message": "string", "conversation_id": "string|null" }`
  - Response: `{ "response": "string", "conversation_id": "string" }`

- `GET /api/health` - Health check endpoint

## Architecture

```
┌─────────────┐     HTTP      ┌─────────────┐          ┌──────────────┐
│  React UI   │ ◄───────────► │  FastAPI    │ ────────►│ Alpha Vantage│
│  (port 5173)│               │  (port 8000)│          │   REST API   │
└─────────────┘               └─────────────┘          └──────────────┘
                                     │
                                     ▼
                               ┌─────────────┐
                               │  OpenAI API │
                               │  (GPT-4o)   │
                               └─────────────┘
```
