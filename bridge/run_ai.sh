#!/bin/sh
# Runs one AI request on the seat pool: run_ai.sh <dir> <job id> <claude path>
# No tools, no MCP servers, no settings and no saved session.
set -u
DIR="$1"; ID="$2"; CLAUDE="$3"
mkdir -p "$DIR/empty" && cd "$DIR/empty" || exit 1
if "$CLAUDE" -p --model haiku --tools "" --strict-mcp-config --setting-sources "" --disable-slash-commands \
    --no-session-persistence --output-format text < "$DIR/$ID.prompt" > "$DIR/$ID.part" 2> "$DIR/$ID.err"; then
  mv "$DIR/$ID.part" "$DIR/$ID.out"
else
  touch "$DIR/$ID.failed"
  exit 1
fi
