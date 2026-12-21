#!/bin/sh
# CI's check of a personal instance as an agent reaches it (ci.yml, `personal`): with the MCP server and the token
# `louvre up` wrote into OpenCode's configuration, publish a page, and read it back.
set -eu

config="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/opencode.json"
# OpenCode 2's shape, `mcp.servers`, which `louvre up` writes for a new configuration, or 1's.
server='(.mcp.servers.louvre // .mcp.louvre)'
url="$(jq -r "$server.url" "$config")"
authorization="$(jq -r "$server.headers.Authorization" "$config")"

call() {
    curl -fsS "$url" -H "Authorization: $authorization" -H "Content-Type: application/json" \
        -H "Accept: application/json, text/event-stream" \
        -d "{\"jsonrpc\": \"2.0\", \"id\": 1, \"method\": \"tools/call\", \"params\": $1}"
}

publish='{"name": "artifact_publish", "arguments":
    {"title": "From CI", "content_type": "text/markdown", "content": "# It works"}}'
call "$publish" | jq -e '.result.isError != true'
call '{"name": "artifact_list", "arguments": {}}' | jq -e '.result.content[0].text | contains("From CI")'
