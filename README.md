# ECO-MEET SFU Server

A Python-based SFU (Selective Forwarding Unit) server for multi-user video conferencing, built with FastAPI and WebSockets.

## Features

- 🚀 **Multi-user Support** - Up to 50 participants per room
- 🎥 **Video & Audio** - WebRTC-based media streaming
- 🖥️ **Screen Sharing** - Support for screen share tracks
- 💬 **Chat** - Real-time chat within meetings
- 🔇 **Mute Controls** - Audio and video mute/unmute
- 🙋 **Hand Raise** - Virtual hand raise feature
- 🌐 **Iframe Ready** - Easy embedding with auto-generated room URLs
- 🔗 **CORS Enabled** - Works with any frontend
- ⚡ **Real-time Signaling** - WebSocket-based communication

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    ECO-MEET SFU SERVER                      │
│                                                             │
│  ┌─────────────┐    WebSocket    ┌─────────────────────┐   │
│  │   Client 1  │ ◄────────────► │   Signaling Server  │   │
│  │  (Browser)  │                │   (FastAPI + WS)    │   │
│  └──────┬──────┘                └──────────┬──────────┘   │
│         │                                   │              │
│         │ WebRTC                           │              │
│         ▼                                   │              │
│  ┌─────────────┐                            │              │
│  │   TURN      │ ◄──────────────────────────┘              │
│  │   Server    │                                            │
│  └─────────────┘                                            │
│                                                             │
│  Each user sends 1 stream → SFU → SFU forwards to N-1 users │
└─────────────────────────────────────────────────────────────┘
```

## Quick Start

### 1. Install Dependencies

```bash
cd eco-meet-sfu
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your configuration
```

### 3. Run Server

```bash
# Development
python main.py

# Or with uvicorn
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 4. Test

Open browser to `http://localhost:8000`

## API Endpoints

### Room Management

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/rooms/create` | Create a new room |
| GET | `/api/rooms/{room_id}` | Get room information |
| POST | `/api/rooms/{room_id}/join` | Join a room |
| POST | `/api/rooms/{room_id}/leave/{participant_id}` | Leave a room |
| GET | `/api/rooms/{room_id}/participants` | List participants |
| POST | `/api/rooms/{room_id}/end` | End room (host) |

### Chat

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/rooms/{room_id}/chat` | Send message |
| GET | `/api/rooms/{room_id}/chat` | Get chat history |

### WebSocket

| Endpoint | Description |
|----------|-------------|
| `WS /ws/{room_id}/{participant_id}` | Real-time connection |

### WebSocket Message Types

**Client → Server:**
- `ping` - Keep-alive
- `chat` - Chat message
- `mute` - Mute/unmute audio/video
- `hand-raise` - Toggle hand raise
- `screen-share` - Screen share status
- `webrtc-offer` - WebRTC offer
- `webrtc-answer` - WebRTC answer
- `webrtc-candidate` - ICE candidate
- `leave` - Leave room

**Server → Client:**
- `connected` - Connection confirmed
- `peer-joined` - New participant joined
- `peer-left` - Participant left
- `peer-muted` - Participant muted
- `webrtc-offer` - WebRTC offer received
- `webrtc-answer` - WebRTC answer received
- `webrtc-candidate` - ICE candidate received
- `chat-message` - Chat message
- `hand-raised` - Hand raise notification
- `room-ended` - Room ended by host

## Iframe Integration

### Embed a Room

```html
<iframe 
    src="https://your-server.com/embed/ROOM_ID"
    width="100%" 
    height="600px"
    frameborder="0"
    allow="camera; microphone; fullscreen; display-capture"
></iframe>
```

### Standalone Room URL

```
https://your-server.com/room/ROOM_ID
```

## Room URL Structure

Rooms are created with random 8-character codes:

```
# Create room
POST /api/rooms/create
{
    "room_name": "My Meeting",
    "host_name": "John"
}

# Response
{
    "success": true,
    "room_id": "ABCD1234",
    "room_url": "/room/ABCD1234",
    "host_token": "xxx"
}

# Join room
POST /api/rooms/ABCD1234/join
{
    "participant_id": "user123",
    "display_name": "Jane"
}
```

## Deployment

### Vercel (Serverless)

Vercel has limitations with WebSockets. For production:

1. **Use Vercel** for REST API endpoints
2. **Use a separate service** (Railway, Render, Heroku) for WebSocket server
3. **Or use a WebSocket service** (Pusher, Ably, PubNub)

```bash
# Deploy to Vercel
vercel --prod
```

### Railway (Recommended for WebSockets)

```bash
# Install Railway CLI
npm i -g @railway/cli

# Login and deploy
railway login
railway init
railway up
```

### Render

1. Connect your GitHub repository
2. Set build command: `pip install -r requirements.txt`
3. Set start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. Deploy

### Docker

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

```bash
docker build -t eco-meet-sfu .
docker run -p 8000:8000 eco-meet-sfu
```

## Production Considerations

### TURN Server (Required for NAT/Firewall)

For production, configure a TURN server:

```env
TURN_SERVER_URL=turn:your-turn-server.com:3478
TURN_USERNAME=your-username
TURN_CREDENTIAL=your-password
```

Use [Coturn](https://github.com/coturn/coturn) for self-hosted TURN.

### Scaling

For high-scale deployments:

1. **Multiple Workers**: Run multiple server instances behind a load balancer
2. **Redis**: Use Redis for shared state between instances
3. **CDN**: Use CDN for static assets
4. **Load Balancer**: Distribute WebSocket connections

### Security

1. **Enable HTTPS** in production
2. **Use JWT tokens** for authentication
3. **Rate limiting** on API endpoints
4. **Validate all inputs**
5. **CORS configuration** for allowed origins

## Project Structure

```
eco-meet-sfu/
├── main.py                 # FastAPI application
├── config.py               # Configuration settings
├── requirements.txt        # Python dependencies
├── vercel.json            # Vercel deployment config
├── README.md              # This file
├── api/
│   ├── __init__.py
│   └── rooms.py           # REST API routes
├── models/
│   └── __init__.py        # Pydantic models
├── services/
│   ├── __init__.py
│   ├── room_service.py    # Room/participant management
│   └── websocket_manager.py # WebSocket handling
└── sfu-room-client.js     # Frontend client (for integration)
```

## Frontend Integration

### Use the Provided Client

1. Copy `sfu-room-client.js` to your frontend
2. Include it in your HTML
3. Initialize with your server URL:

```javascript
const roomManager = new SFURoomManager({
    serverUrl: 'https://your-sfu-server.com'
});
```

### Custom Implementation

1. Create room via API
2. Join room via API
3. Connect to WebSocket
4. Handle media with WebRTC
5. Send/receive signaling messages

## Troubleshooting

### WebSocket Connection Failed
- Check server is running
- Verify CORS settings
- Check firewall/port settings

### Video Not Showing
- Check browser permissions for camera/mic
- Verify ICE servers configuration
- Check network connectivity

### Poor Video Quality
- Configure TURN server for NAT traversal
- Adjust bandwidth settings
- Use wired network when possible

### Room Not Found
- Verify room ID is correct
- Check room hasn't ended
- Ensure room was created successfully

## License

MIT License - Feel free to use and modify!

## Contributing

Pull requests are welcome. For major changes, please open an issue first.
