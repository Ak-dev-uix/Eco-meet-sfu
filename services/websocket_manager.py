"""
WebSocket Connection Manager
"""
import json
import asyncio
import logging
from typing import Dict, Set, Optional
from dataclasses import dataclass, field
from datetime import datetime
from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass
class WebSocketConnection:
    """WebSocket connection data"""
    websocket: WebSocket
    participant_id: str
    room_id: str
    display_name: str
    connected_at: datetime = field(default_factory=datetime.utcnow)
    subscriptions: Set[str] = field(default_factory=set)


class WebSocketManager:
    """Manages WebSocket connections for real-time communication"""
    
    def __init__(self):
        # participant_id -> WebSocketConnection
        self._connections: Dict[str, WebSocketConnection] = {}
        # room_id -> Set of participant_ids
        self._room_participants: Dict[str, Set[str]] = {}
        # socket_id -> participant_id (for quick lookup)
        self._socket_to_participant: Dict[str, str] = {}
    
    async def connect(self, websocket: WebSocket, participant_id: str,
                     room_id: str, display_name: str) -> WebSocketConnection:
        """Accept and register a new WebSocket connection"""
        await websocket.accept()
        
        connection = WebSocketConnection(
            websocket=websocket,
            participant_id=participant_id,
            room_id=room_id,
            display_name=display_name,
        )
        
        self._connections[participant_id] = connection
        self._socket_to_participant[id(websocket)] = participant_id
        
        if room_id not in self._room_participants:
            self._room_participants[room_id] = set()
        self._room_participants[room_id].add(participant_id)
        
        logger.info(f"WebSocket connected: {participant_id} in room {room_id}")
        
        return connection
    
    def disconnect(self, participant_id: str) -> Optional[WebSocketConnection]:
        """Disconnect and unregister a WebSocket connection"""
        connection = self._connections.pop(participant_id, None)
        
        if connection:
            socket_id = id(connection.websocket)
            self._socket_to_participant.pop(socket_id, None)
            
            room_id = connection.room_id
            if room_id in self._room_participants:
                self._room_participants[room_id].discard(participant_id)
                if not self._room_participants[room_id]:
                    del self._room_participants[room_id]
        
        logger.info(f"WebSocket disconnected: {participant_id}")
        
        return connection
    
    def get_connection(self, participant_id: str) -> Optional[WebSocketConnection]:
        """Get connection by participant ID"""
        return self._connections.get(participant_id)
    
    def get_room_participants(self, room_id: str) -> Set[str]:
        """Get all participant IDs in a room"""
        return self._room_participants.get(room_id, set())
    
    async def send_message(self, participant_id: str, message: dict) -> bool:
        """Send a message to a specific participant"""
        connection = self.get_connection(participant_id)
        if not connection:
            return False
        
        try:
            await connection.websocket.send_json(message)
            return True
        except Exception as e:
            logger.error(f"Error sending message to {participant_id}: {e}")
            return False
    
    async def broadcast_to_room(self, room_id: str, message: dict,
                               exclude: Optional[Set[str]] = None) -> None:
        """Broadcast a message to all participants in a room"""
        participants = self.get_room_participants(room_id)
        exclude = exclude or set()
        
        tasks = []
        for participant_id in participants:
            if participant_id not in exclude:
                tasks.append(self.send_message(participant_id, message))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def broadcast_to_peers(self, sender_id: str, room_id: str,
                                message: dict) -> None:
        """Broadcast a message to all peers except the sender"""
        await self.broadcast_to_room(room_id, message, exclude={sender_id})
    
    async def handle_message(self, participant_id: str, message: dict) -> dict:
        """Handle an incoming message from a participant"""
        message_type = message.get("type")
        
        if message_type == "ping":
            return {"type": "pong", "timestamp": datetime.utcnow().isoformat()}
        
        elif message_type == "chat":
            return {
                "type": "chat",
                "data": {
                    "sender_id": participant_id,
                    "sender_name": self.get_connection(participant_id).display_name if self.get_connection(participant_id) else "Unknown",
                    "message": message.get("data", {}).get("message", ""),
                    "timestamp": datetime.utcnow().isoformat(),
                }
            }
        
        elif message_type == "mute":
            data = message.get("data", {})
            return {
                "type": "peer-muted",
                "data": {
                    "participant_id": participant_id,
                    "media_type": data.get("media_type", "unknown"),
                    "muted": data.get("muted", False),
                }
            }
        
        elif message_type == "hand-raise":
            connection = self.get_connection(participant_id)
            return {
                "type": "hand-raised",
                "data": {
                    "participant_id": participant_id,
                    "display_name": connection.display_name if connection else "Unknown",
                    "raised": message.get("data", {}).get("raised", True),
                }
            }
        
        elif message_type == "screen-share":
            data = message.get("data", {})
            return {
                "type": "screen-share",
                "data": {
                    "participant_id": participant_id,
                    "sharing": data.get("sharing", False),
                }
            }
        
        elif message_type == "webrtc-offer":
            data = message.get("data", {})
            return {
                "type": "webrtc-offer",
                "data": {
                    "from": participant_id,
                    "to": data.get("to"),
                    "offer": data.get("offer"),
                }
            }
        
        elif message_type == "webrtc-answer":
            data = message.get("data", {})
            return {
                "type": "webrtc-answer",
                "data": {
                    "from": participant_id,
                    "to": data.get("to"),
                    "answer": data.get("answer"),
                }
            }
        
        elif message_type == "webrtc-candidate":
            data = message.get("data", {})
            return {
                "type": "webrtc-candidate",
                "data": {
                    "from": participant_id,
                    "to": data.get("to"),
                    "candidate": data.get("candidate"),
                }
            }
        
        elif message_type == "leave":
            return {
                "type": "peer-left",
                "data": {
                    "participant_id": participant_id,
                }
            }
        
        else:
            logger.warning(f"Unknown message type: {message_type}")
            return {"type": "error", "data": {"message": "Unknown message type"}}
    
    async def receive_loop(self, participant_id: str) -> None:
        """Receive messages from a WebSocket connection"""
        connection = self.get_connection(participant_id)
        if not connection:
            return
        
        try:
            while True:
                data = await connection.websocket.receive_json()
                
                # Process message and get response
                response = await self.handle_message(participant_id, data)
                
                # Route response appropriately
                if response["type"] in ["webrtc-offer", "webrtc-answer", 
                                        "webrtc-candidate"]:
                    # Send to specific peer
                    target_id = response["data"].get("to")
                    if target_id:
                        await self.send_message(target_id, response)
                elif response["type"] == "peer-left":
                    # Broadcast to all
                    await self.broadcast_to_room(connection.room_id, response)
                else:
                    # Broadcast to peers (excluding sender)
                    await self.broadcast_to_peers(
                        participant_id, connection.room_id, response
                    )
        
        except Exception as e:
            logger.error(f"Error in receive loop for {participant_id}: {e}")
        finally:
            self.disconnect(participant_id)
    
    def get_connection_count(self) -> int:
        """Get total number of connections"""
        return len(self._connections)
    
    def get_room_count(self) -> int:
        """Get number of rooms with active connections"""
        return len(self._room_participants)
    
    def get_stats(self) -> dict:
        """Get WebSocket manager statistics"""
        return {
            "total_connections": self.get_connection_count(),
            "active_rooms": self.get_room_count(),
            "connections_per_room": {
                room_id: len(participants)
                for room_id, participants in self._room_participants.items()
            }
        }


# Singleton instance
ws_manager = WebSocketManager()
