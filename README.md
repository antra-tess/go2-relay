# Go2 WebSocket Relay

A lightweight WebSocket relay server for Unitree Go2 robot control across NAT boundaries.

## Purpose

Enables remote control of a Go2 robot when:
- Robot is behind NAT (home network, cellular)
- Control clients are on remote servers
- No port forwarding is possible

Both the robot-side bridge and remote clients connect **outbound** to this relay.

## Architecture

```
Home/Field                          Cloud (Railway)              Remote Bot Server
┌─────────────┐                ┌─────────────┐                ┌─────────────┐
│   Robot     │                │   Relay     │                │  MCP Server │
│   + Local   │──outbound WSS──│   Server    │──outbound WSS──│             │
│   Bridge    │                │             │                │             │
└─────────────┘                └─────────────┘                └─────────────┘
```

## Deploy to Railway

1. Create new project in Railway
2. Connect this GitHub repo
3. Set environment variable: `GO2_RELAY_SECRET` (a secure random string)
4. Deploy!

Railway auto-detects Python and uses the Procfile.

## Protocol

### Authentication (first message)

```json
{
  "type": "auth",
  "token": "your-secret-here",
  "role": "robot",      // or "client"
  "robot_id": "go2-home"
}
```

### Message Flow

- **Robot → Relay → Clients**: State updates, command responses
- **Client → Relay → Robot**: Commands

All messages are forwarded as-is between matched robot/client pairs.

## Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `GO2_RELAY_SECRET` | Shared auth token | Yes |
| `PORT` | Server port (Railway sets this) | No (default: 8080) |

## Local Development

```bash
pip install -r requirements.txt
GO2_RELAY_SECRET=test-secret python relay_server.py
```

## Security Notes

- Always use a strong random secret in production
- Railway provides automatic HTTPS/WSS
- The relay only forwards messages, doesn't parse commands
