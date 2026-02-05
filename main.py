"""
ECO-MEET SFU Server
Multi-user video conferencing SFU server with WebRTC signaling

Features:
- Room management with unique room URLs
- WebSocket-based real-time signaling
- Multiple participants support (up to 50)
- Chat functionality
- Mute/unmute controls
- Screen sharing support
- Iframe-ready for embedding
"""
import asyncio
import logging
import sys
import os
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import settings, get_ice_servers
from models import (
    RoomCreate, RoomResponse, RoomInfo, ParticipantJoin, ParticipantResponse,
    ParticipantInfo, ChatMessage, HealthCheck, APIResponse
)
from services import room_service, ws_manager

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Startup time for uptime calculation
STARTUP_TIME = datetime.utcnow()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler"""
    logger.info("Starting ECO-MEET SFU Server...")
    logger.info(f"Max participants per room: {settings.max_participants}")
    logger.info(f"CORS origins: {settings.allowed_origins}")
    
    yield
    
    logger.info("Shutting down ECO-MEET SFU Server...")


# Create FastAPI application
app = FastAPI(
    title="ECO-MEET SFU Server",
    description="Multi-user video conferencing SFU server with WebRTC signaling",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# CORS middleware for iframe embedding
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =====================
# Health & Info Routes
# =====================

@app.get("/", response_class=HTMLResponse)
async def root():
    """Root endpoint - API info"""
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>ECO-MEET SFU Server</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 40px; background: #1a1a2e; color: #eee; }
            h1 { color: #10b981; }
            .info { background: #16213e; padding: 20px; border-radius: 10px; margin: 20px 0; }
            a { color: #10b981; }
        </style>
    </head>
    <body>
        <h1>🚀 ECO-MEET SFU Server</h1>
        <div class="info">
            <h2>API Endpoints:</h2>
            <ul>
                <li><a href="/api/docs">📚 API Documentation</a></li>
                <li><a href="/health">❤️ Health Check</a></li>
                <li>POST /api/rooms/create - Create a new room</li>
                <li>GET /api/rooms/{room_id} - Get room info</li>
                <li>POST /api/rooms/{room_id}/join - Join a room</li>
                <li>WS /ws/{room_id}/{participant_id} - WebSocket connection</li>
            </ul>
        </div>
        <p>Version 1.0.0</p>
    </body>
    </html>
    """


@app.get("/health", response_model=HealthCheck)
async def health_check():
    """Health check endpoint"""
    uptime = (datetime.utcnow() - STARTUP_TIME).total_seconds()
    stats = room_service.get_room_stats()
    ws_stats = ws_manager.get_stats()
    
    return HealthCheck(
        status="healthy",
        version="1.0.0",
        active_rooms=stats["active_rooms"],
        total_participants=stats["total_participants"],
        uptime_seconds=uptime,
    )


@app.get("/api")
async def api_info():
    """API information"""
    return {
        "name": "ECO-MEET SFU Server",
        "version": "1.0.0",
        "description": "Multi-user video conferencing SFU server",
        "endpoints": {
            "health": "/health",
            "docs": "/api/docs",
            "rooms": {
                "create": "POST /api/rooms/create",
                "get": "GET /api/rooms/{room_id}",
                "join": "POST /api/rooms/{room_id}/join",
                "leave": "POST /api/rooms/{room_id}/leave/{participant_id}",
                "participants": "GET /api/rooms/{room_id}/participants",
                "end": "POST /api/rooms/{room_id}/end",
            },
            "websocket": "WS /ws/{room_id}/{participant_id}",
        }
    }


# =====================
# Room Routes
# =====================

from api.rooms import router as rooms_router
app.include_router(rooms_router, prefix="/api/rooms")


# =====================
# WebSocket Routes
# =====================

class WebSocketMessage(BaseModel):
    """WebSocket message model"""
    type: str
    data: dict = {}


@app.websocket("/ws/{room_id}/{participant_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str, participant_id: str):
    """
    WebSocket endpoint for real-time communication.
    
    Supports:
    - webrtc-offer/answer/candidate: WebRTC signaling
    - chat: Chat messages
    - mute: Mute/unmute controls
    - hand-raise: Hand raise notification
    - screen-share: Screen sharing status
    - ping/pong: Keep-alive
    """
    try:
        # Get participant info
        participant = room_service.get_participant(participant_id)
        if not participant:
            await websocket.close(code=4004)
            return
        
        room = room_service.get_room(room_id)
        if not room:
            await websocket.close(code=4004)
            return
        
        # Update socket ID
        participant["socket_id"] = str(id(websocket))
        
        # Connect to WebSocket manager
        connection = await ws_manager.connect(
            websocket=websocket,
            participant_id=participant_id,
            room_id=room_id,
            display_name=participant["display_name"],
        )
        
        # Update participant state
        room_service.update_participant_state(participant_id, participant["state"].CONNECTED)
        
        # Send welcome message
        await ws_manager.send_message(participant_id, {
            "type": "connected",
            "data": {
                "participant_id": participant_id,
                "room_id": room_id,
                "ice_servers": get_ice_servers(),
                "message": "Connected to SFU server"
            }
        })
        
        # Get existing participants and send notification
        existing_participants = room_service.get_room_participants(room_id)
        for pid in existing_participants:
            if pid != participant_id:
                # Notify existing participants about new peer
                await ws_manager.send_message(pid, {
                    "type": "peer-joined",
                    "data": {
                        "participant_id": participant_id,
                        "display_name": participant["display_name"],
                        "is_host": participant_id == room["host_id"],
                    }
                })
        
        # Start receiving messages
        await ws_manager.receive_loop(participant_id)
        
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: {participant_id}")
        room_service.update_participant_state(participant_id, participant["state"].DISCONNECTED)
        ws_manager.disconnect(participant_id)
        
        # Notify other participants
        await ws_manager.broadcast_to_room(
            room_id,
            {
                "type": "peer-left",
                "data": {"participant_id": participant_id}
            }
        )
        
    except Exception as e:
        logger.error(f"WebSocket error for {participant_id}: {e}")
        ws_manager.disconnect(participant_id)


# =====================
# Iframe Embed Routes
# =====================

@app.get("/embed/{room_id}", response_class=HTMLResponse)
async def embed_room(room_id: str):
    """
    Iframe-ready room embed page.
    
    Usage: &lt;iframe src="https://your-server.com/embed/ROOM_ID"&gt;&lt;/iframe&gt;
    """
    room = room_service.get_room(room_id)
    
    if not room:
        return HTMLResponse(content="""
        <div style="display: flex; justify-content: center; align-items: center; 
                    height: 100vh; background: #1a1a2e; color: white; font-family: Arial;">
            <div style="text-align: center;">
                <h2 style="color: #ef4444;">Room Not Found</h2>
                <p>This room does not exist or has ended.</p>
            </div>
        </div>
        """)
    
    if room["status"] == "ended":
        return HTMLResponse(content="""
        <div style="display: flex; justify-content: center; align-items: center; 
                    height: 100vh; background: #1a1a2e; color: white; font-family: Arial;">
            <div style="text-align: center;">
                <h2 style="color: #f59e0b;">Room Ended</h2>
                <p>This meeting has ended.</p>
            </div>
        </div>
        """)
    
    # Return iframe-ready HTML that connects to your frontend
    return HTMLResponse(content=f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>ECO-MEET - {room['room_name']}</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{ 
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: #1a1a2e;
                color: white;
                overflow: hidden;
            }}
            #app {{ width: 100vw; height: 100vh; }}
            .loading {{
                display: flex; justify-content: center; align-items: center;
                height: 100vh; flex-direction: column; gap: 20px;
            }}
            .spinner {{
                width: 50px; height: 50px; border: 4px solid #16213e;
                border-top: 4px solid #10b981; border-radius: 50%;
                animation: spin 1s linear infinite;
            }}
            @keyframes spin {{ 0% {{ transform: rotate(0deg); }} 100% {{ transform: rotate(360deg); }} }}
        </style>
    </head>
    <body>
        <div id="app">
            <div class="loading">
                <div class="spinner"></div>
                <p>Connecting to meeting...</p>
            </div>
        </div>
        <script>
            // Room configuration for iframe embedding
            window.ECOMEET_CONFIG = {{
                roomId: "{room_id}",
                serverUrl: window.location.origin,
                iframeMode: true
            }};
            
            // Load your meeting app here
            // This should connect to the WebSocket and render the video interface
            console.log('ECO-MEET Room: {room_id}');
            console.log('Server:', window.location.origin);
        </script>
    </body>
    </html>
    """)


@app.get("/room/{room_id}", response_class=HTMLResponse)
async def room_page(room_id: str):
    """
    Standalone room page.
    
    Usage: https://your-server.com/room/ROOM_ID
    """
    room = room_service.get_room(room_id)
    
    if not room:
        return HTMLResponse(content="""
        <div style="display: flex; justify-content: center; align-items: center; 
                    height: 100vh; background: #1a1a2e; color: white; font-family: Arial;">
            <div style="text-align: center;">
                <h2 style="color: #ef4444;">Room Not Found</h2>
                <p>This room does not exist.</p>
            </div>
        </div>
        """)
    
    return HTMLResponse(content=f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>{room['room_name']} - ECO-MEET</title>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <script src="https://cdn.tailwindcss.com"></script>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css">
        <style>
            body {{ background: #1a1a2e; color: white; }}
            .video-tile {{ aspect-ratio: 16/9; background: #16213e; }}
            .glass-panel {{ background: rgba(22, 33, 62, 0.8); backdrop-filter: blur(10px); }}
        </style>
    </head>
    <body>
        <!-- Room content will be loaded here -->
        <div id="loadingOverlay" class="fixed inset-0 bg-emerald-900 flex items-center justify-center z-50">
            <div class="text-center">
                <i class="fas fa-video text-6xl text-emerald-400 mb-4 animate-pulse"></i>
                <p class="text-xl">Connecting to meeting...</p>
            </div>
        </div>
        
        <!-- Meeting UI -->
        <div id="meetingUI" class="hidden">
            <!-- Header -->
            <div class="glass-panel fixed top-0 left-0 right-0 p-4 z-40">
                <div class="flex justify-between items-center">
                    <h1 class="text-xl font-bold text-emerald-400">{room['room_name']}</h1>
                    <div class="flex items-center gap-4">
                        <span id="participantCount" class="text-emerald-300">
                            <i class="fas fa-users mr-2"></i>1
                        </span>
                        <span id="meetingTimer" class="text-emerald-300 font-mono">00:00:00</span>
                    </div>
                </div>
            </div>
            
            <!-- Video Grid -->
            <div id="videoGrid" class="grid gap-4 p-4 pt-20" 
                 style="grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));">
                <!-- Local Video -->
                <div class="video-tile relative rounded-xl overflow-hidden">
                    <video id="localVideo" autoplay muted playsinline 
                           class="w-full h-full object-cover"></video>
                    <div class="camera-off-overlay absolute inset-0 hidden">
                        <div class="flex flex-col items-center justify-center h-full">
                            <i class="fas fa-user text-4xl text-emerald-200 mb-2"></i>
                            <span>You</span>
                        </div>
                    </div>
                    <div class="absolute bottom-3 left-3 glass-panel px-3 py-1.5 rounded-xl">
                        <span class="text-white text-sm font-medium">You</span>
                    </div>
                </div>
            </div>
            
            <!-- Controls -->
            <div class="fixed bottom-0 left-0 right-0 glass-panel p-4 z-40">
                <div class="flex justify-center items-center gap-4">
                    <button id="micBtn" class="w-12 h-12 rounded-full bg-emerald-600 hover:bg-emerald-500 
                                               flex items-center justify-center transition">
                        <i class="fas fa-microphone text-xl"></i>
                    </button>
                    <button id="cameraBtn" class="w-12 h-12 rounded-full bg-emerald-600 hover:bg-emerald-500 
                                                   flex items-center justify-center transition">
                        <i class="fas fa-video text-xl"></i>
                    </button>
                    <button id="screenBtn" class="w-12 h-12 rounded-full bg-gray-600 hover:bg-gray-500 
                                                   flex items-center justify-center transition">
                        <i class="fas fa-desktop text-xl"></i>
                    </button>
                    <button id="leaveBtn" class="w-12 h-12 rounded-full bg-red-600 hover:bg-red-500 
                                                   flex items-center justify-center transition">
                        <i class="fas fa-phone-slash text-xl"></i>
                    </button>
                </div>
            </div>
        </div>
        
        <script>
            // Configuration
            const CONFIG = {{
                roomId: "{room_id}",
                serverUrl: window.location.origin,
                wsUrl: `ws://${{window.location.host}}/ws/{room_id}/`
            }};
            
            console.log('ECO-MEET Room:', CONFIG.roomId);
            console.log('Server URL:', CONFIG.serverUrl);
            
            // Meeting logic will be implemented here
            // Connect to WebSocket and handle media
        </script>
    </body>
    </html>
    """)


# =====================
# Utility Routes
# =====================

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler"""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"success": False, "message": "Internal server error"}
    )


# =====================
# Run Server
# =====================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
