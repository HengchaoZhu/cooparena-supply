# Data handling and security

Use only on a trusted local machine. The server listens on 127.0.0.1 and checks the WebSocket origin. It has no login. All connected tabs share a single game and see each other's messages. Do not expose the port through a proxy or tunnel.

The rule planner runs locally. The browser displays up to 50 chat messages. Reset clears the visible conversation and the server latency buffer. The application does not save chat transcripts to disk. Optional model planners send commands and game context to the configured endpoint. A hybrid planner can forward unrecognized commands. Use only trusted endpoints and HTTPS for remote providers. Do not type personal information into the game.

## Reporting a problem

Use a private channel to contact the maintainers about sensitive issues. Avoid posting live credentials, identifying information or raw traces in a public issue. Reproduce the behavior with synthetic values.
