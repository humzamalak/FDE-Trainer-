# Model Context Protocol (MCP)
<!-- minutes: 45 -->

**MCP** is an open protocol that connects AI applications (clients like Claude, IDEs, agents) to tools and data (servers). Write a tool server once; any MCP client can use it. Think of it like a standard driver interface, or like the Kubernetes CSI for storage.

## The parts

- **Host / client**: the AI application.
- **Server**: exposes capabilities:
  - **Tools**: functions the model can call (`get_budget`, `submit_job`).
  - **Resources**: data the client can read (files, records).
  - **Prompts**: reusable prompt templates.
- **Transport**: `stdio` (local process) or streamable HTTP (remote).
- **Messages**: JSON-RPC 2.0. Requests have `jsonrpc`, `id`, `method`, `params`. Responses have `result` or `error`.

## A minimal server (Python SDK, FastMCP)

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("project-budgets")


@mcp.tool()
def project_budget(project: str) -> dict:
    """Return the monthly budget and spend for a cloud project."""
    return {"project": project, "budget": 500, "spent": 312.4}


if __name__ == "__main__":
    mcp.run()  # stdio transport by default
```

The function name, type hints and docstring become the tool's schema and description.

## FDE relevance

Customers will ask you to connect the AI to their systems: ServiceNow, SharePoint, Jira, internal APIs, databases. MCP servers are a clean way to do it. **Security still applies**: authentication (OAuth for remote servers), least privilege, approval for write actions, and only install servers you trust.

:::exercise Handle a JSON-RPC request
Write `handle(request, tools)`. `request` is a dict. `tools` is a dict name → function.

- If `method` is `"tools/list"`: return `{"jsonrpc": "2.0", "id": ID, "result": {"tools": [sorted tool names]}}`.
- If `method` is `"tools/call"`: `params` has `name` and `arguments`. Return `{"jsonrpc": "2.0", "id": ID, "result": {"content": RESULT}}`.
- Unknown method: return `{"jsonrpc": "2.0", "id": ID, "error": {"code": -32601, "message": "Method not found"}}`.
- Unknown tool: `error` with code `-32602` and message `"Unknown tool: NAME"`.
--- starter ---
def handle(request, tools):
    pass
--- tests ---
tools = {"budget": lambda project: 500 if project == "clear" else 0, "echo": lambda text: text}
assert handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, tools) == {"jsonrpc": "2.0", "id": 1, "result": {"tools": ["budget", "echo"]}}
assert handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "budget", "arguments": {"project": "clear"}}}, tools) == {"jsonrpc": "2.0", "id": 2, "result": {"content": 500}}
assert handle({"jsonrpc": "2.0", "id": 3, "method": "nope"}, tools)["error"]["code"] == -32601
r = handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "rm", "arguments": {}}}, tools)
assert r["error"] == {"code": -32602, "message": "Unknown tool: rm"}
--- solution ---
def handle(request, tools):
    base = {"jsonrpc": "2.0", "id": request.get("id")}
    method = request.get("method")
    if method == "tools/list":
        return {**base, "result": {"tools": sorted(tools)}}
    if method == "tools/call":
        params = request.get("params", {})
        name = params.get("name")
        if name not in tools:
            return {**base, "error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        return {**base, "result": {"content": tools[name](**params.get("arguments", {}))}}
    return {**base, "error": {"code": -32601, "message": "Method not found"}}
:::

:::written Do it for real: build an MCP server
On your machine: `pip install mcp`. Build an MCP server with 2 tools that are useful in your job (for example: read a job queue's status from a sample file, and look up a project budget from a CSV). Connect it to Claude Desktop. Paste the code and describe one conversation where the model used both tools.
--- rubric ---
- Working FastMCP (or SDK) server with two tools that have clear names, types and docstrings
- Tools are read-only or have approval for writes; inputs validated
- Explains how it is registered in the client config
- Shows an example conversation using the tools
- Mentions what would change for a remote/production server (auth, logging, least privilege)
--- model ---
An example. Your tools will differ.

```py
import csv, json
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("cluster-helper")

@mcp.tool()
def queue_status(partition: str) -> dict:
    '''Jobs running and waiting in one partition of the cluster. Read-only.'''
    data = json.load(open("queue_sample.json"))
    if partition not in data:
        raise ValueError(f"Unknown partition. Known: {sorted(data)}")
    return data[partition]

@mcp.tool()
def project_budget(project_code: str) -> dict:
    '''GPU hours used and left for one project code, for example GEN-17. Read-only.'''
    for row in csv.DictReader(open("budgets.csv")):
        if row["code"] == project_code.upper():
            return row
    raise ValueError("No such project code")

if __name__ == "__main__":
    mcp.run()
```

**Registration:** an entry under `mcpServers` in the Claude Desktop config file, with the command `python` and the path of the script. Then restart the app.

**Conversation:** "Can GEN-17 run a 200 GPU-hour job on the gpu partition today?" The model called `project_budget("GEN-17")` (340 hours left), then `queue_status("gpu")` (12 jobs waiting), and answered that the budget is enough but the queue is long.

**For production:** run it as a remote server with authentication per user, log every call, keep tools read-only or ask for approval before a write, and give the server only the access it needs.
:::

:::quiz
Q: What message format does MCP use?
- [ ] gRPC
- [x] JSON-RPC 2.0
- [ ] SOAP
Q: An MCP "tool" is…
- [x] a function the model can ask the client to call
- [ ] a prompt template
- [ ] a vector database
:::

:::cards MCP
What is MCP in one line? :: An open protocol that connects AI clients to tool and data servers; write a server once, any client can use it.
Three things an MCP server can expose :: Tools (functions to call), resources (data to read), prompts (reusable templates).
Two MCP transports :: `stdio` for a local process; streamable HTTP for a remote server.
Which message format does MCP use? :: JSON-RPC 2.0: requests have `jsonrpc`, `id`, `method`, `params`; responses have `result` or `error`.
In FastMCP, where does a tool's schema come from? :: The function name, type hints and docstring.
Security checklist for MCP servers :: Auth (OAuth for remote), least privilege, approval for writes, install only servers you trust.
:::
