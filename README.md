# Customer Support MCP Server

MCP server for Zendesk, Freshdesk, and Intercom integration.

## Features

- Zendesk ticket management
- Freshdesk support operations
- Intercom live chat
- Unified support dashboard

## Setup

### Prerequisites
- Python 3.10+
- [FastMCP](https://github.com/jlowin/fastmcp)

### Installation

```bash
pip install -r requirements.txt
```

### Configuration

Copy the environment variables template and fill in your API credentials:

```bash
cp .env.example .env
# Edit .env with your API keys
```

### Running the Server

```bash
python server.py
```

## Environment Variables

See `server.py` for the required environment variables for each integration.

## License

MIT License - Microbiocol AI

## Author

Built by [Microbiocol AI](https://microbiocol.com)
