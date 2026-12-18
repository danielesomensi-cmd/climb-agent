"""A340 — MCP connector: the user's own LLM drives climb-agent.

A remote MCP server at ``/mcp`` inside the FastAPI app, off unless
``MCP_ENABLED=1``. Design, rules (R1-R12) and rollout: ``docs/CONNECTOR.md``.

The contract: an external LLM can only trigger operations a user can already do
on their plan. Every tool goes through ``internal.InternalApi`` (an in-process
call to a closed list of our own routes) or ``context`` (two reads that have no
route). Nothing here writes state, generates plan content or calls a model.
"""
