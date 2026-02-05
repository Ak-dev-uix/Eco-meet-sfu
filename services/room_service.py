"""
Room Management Service
"""
import secrets
import string
from datetime import datetime
from typing import Dict, Optional, List
from models import (
    RoomInfo, RoomStatus, ParticipantInfo, ParticipantState,
    ChatMessage, RoomCreate
)


class RoomService:
    """Service for managing rooms"""
    
    def __init__(self):
        # In-memory storage (use Redis for production)
        self._rooms: Dict[str, dict] = {}
        self._participants: Dict[str, dict] = {}
        self._participant_to_room: Dict[str, str] = {}
    
    def generate_room_code(self, length: int = 8) -> str:
        """Generate a random room code"""
        alphabet = string.ascii_uppercase + string.digits
        return ''.join(secrets.choice(alphabet) for _ in range(length))
    
    def create_room(self, host_id: str, host_name: str, room_name: str, 
                   max_participants: int = 50) -> dict:
        """Create a new room"""
        room_id = self.generate_room_code()
        
        room = {
            "room_id": room_id,
            "room_name": room_name,
            "host_id": host_id,
            "status": RoomStatus.ACTIVE,
            "max_participants": max_participants,
            "created_at": datetime.utcnow(),
            "started_at": datetime.utcnow(),
            "chat_history": [],
            "tracks": {},  # track_id -> {peer_id, media_type, muted}
        }
        
        self._rooms[room_id] = room
        
        # Create host participant
        participant = {
            "participant_id": host_id,
            "socket_id": "",
            "display_name": host_name,
            "avatar_url": None,
            "is_audio_muted": False,
            "is_video_muted": False,
            "is_screen_sharing": False,
            "joined_at": datetime.utcnow(),
            "state": ParticipantState.CONNECTED,
            "is_host": True,
        }
        
        self._participants[host_id] = participant
        self._participant_to_room[host_id] = room_id
        
        return room
    
    def get_room(self, room_id: str) -> Optional[dict]:
        """Get room by ID"""
        return self._rooms.get(room_id)
    
    def get_room_info(self, room_id: str) -> Optional[RoomInfo]:
        """Get room information"""
        room = self.get_room(room_id)
        if not room:
            return None
        
        return RoomInfo(
            room_id=room["room_id"],
            room_name=room["room_name"],
            status=room["status"],
            host_id=room["host_id"],
            max_participants=room["max_participants"],
            current_participants=self.get_participant_count(room_id),
            created_at=room["created_at"],
            started_at=room.get("started_at"),
        )
    
    def end_room(self, room_id: str) -> bool:
        """End a room"""
        room = self.get_room(room_id)
        if not room:
            return False
        
        room["status"] = RoomStatus.ENDED
        
        # Disconnect all participants
        for participant_id in list(self._participants.keys()):
            if self._participant_to_room.get(participant_id) == room_id:
                self._participant_to_room.pop(participant_id, None)
        
        return True
    
    def delete_room(self, room_id: str) -> bool:
        """Delete a room"""
        if room_id not in self._rooms:
            return False
        
        # Remove all participants from room
        for participant_id in list(self._participants.keys()):
            if self._participant_to_room.get(participant_id) == room_id:
                self._participants.pop(participant_id, None)
                self._participant_to_room.pop(participant_id, None)
        
        # Remove room
        self._rooms.pop(room_id, None)
        
        return True
    
    def add_participant(self, room_id: str, participant_id: str, 
                       display_name: str, socket_id: str,
                       avatar_url: Optional[str] = None) -> Optional[dict]:
        """Add a participant to a room"""
        room = self.get_room(room_id)
        if not room:
            return None
        
        # Check if room is full
        if self.get_participant_count(room_id) >= room["max_participants"]:
            return None
        
        # Check if participant already in room
        if participant_id in self._participants:
            existing = self._participants[participant_id]
            existing["socket_id"] = socket_id
            existing["state"] = ParticipantState.CONNECTED
            return existing
        
        participant = {
            "participant_id": participant_id,
            "socket_id": socket_id,
            "display_name": display_name,
            "avatar_url": avatar_url,
            "is_audio_muted": False,
            "is_video_muted": False,
            "is_screen_sharing": False,
            "joined_at": datetime.utcnow(),
            "state": ParticipantState.CONNECTING,
            "is_host": participant_id == room["host_id"],
        }
        
        self._participants[participant_id] = participant
        self._participant_to_room[participant_id] = room_id
        
        return participant
    
    def remove_participant(self, participant_id: str) -> Optional[dict]:
        """Remove a participant from their room"""
        participant = self._participants.get(participant_id)
        if not participant:
            return None
        
        room_id = self._participant_to_room.get(participant_id)
        
        # Remove from room
        self._participant_to_room.pop(participant_id, None)
        self._participants.pop(participant_id, None)
        
        # Remove participant's tracks
        if room_id and room_id in self._rooms:
            room = self._rooms[room_id]
            tracks_to_remove = [
                track_id for track_id, track_info in room["tracks"].items()
                if track_info.get("peer_id") == participant_id
            ]
            for track_id in tracks_to_remove:
                room["tracks"].pop(track_id, None)
        
        # If host left, end room
        if participant.get("is_host") and room_id:
            self.end_room(room_id)
        
        return participant
    
    def get_participant(self, participant_id: str) -> Optional[dict]:
        """Get participant by ID"""
        return self._participants.get(participant_id)
    
    def get_participant_count(self, room_id: str) -> int:
        """Get number of participants in a room"""
        return sum(
            1 for pid in self._participant_to_room.keys()
            if self._participant_to_room.get(pid) == room_id
        )
    
    def get_room_participants(self, room_id: str) -> List[dict]:
        """Get all participants in a room"""
        return [
            self._participants[pid]
            for pid in self._participant_to_room.keys()
            if self._participant_to_room.get(pid) == room_id
        ]
    
    def get_all_participants(self) -> List[dict]:
        """Get all participants"""
        return list(self._participants.values())
    
    def update_participant_state(self, participant_id: str, 
                                state: ParticipantState) -> Optional[dict]:
        """Update participant connection state"""
        participant = self._participants.get(participant_id)
        if participant:
            participant["state"] = state
        return participant
    
    def update_participant_mute(self, participant_id: str, 
                               media_type: str, muted: bool) -> Optional[dict]:
        """Update participant mute state"""
        participant = self._participants.get(participant_id)
        if participant:
            if media_type == "audio":
                participant["is_audio_muted"] = muted
            elif media_type == "video":
                participant["is_video_muted"] = muted
        return participant
    
    def add_chat_message(self, room_id: str, sender_id: str, 
                        sender_name: str, message: str) -> ChatMessage:
        """Add a chat message to the room"""
        room = self.get_room(room_id)
        if not room:
            raise ValueError("Room not found")
        
        chat_message = ChatMessage(
            id=secrets.token_hex(8),
            room_id=room_id,
            sender_id=sender_id,
            sender_name=sender_name,
            message=message,
            timestamp=datetime.utcnow(),
        )
        
        room["chat_history"].append(chat_message.model_dump())
        
        # Keep only last 100 messages
        if len(room["chat_history"]) > 100:
            room["chat_history"] = room["chat_history"][-100:]
        
        return chat_message
    
    def get_chat_history(self, room_id: str) -> List[ChatMessage]:
        """Get chat history for a room"""
        room = self.get_room(room_id)
        if not room:
            return []
        
        return [ChatMessage(**msg) for msg in room["chat_history"]]
    
    def add_track(self, room_id: str, track_id: str, 
                 peer_id: str, media_type: str) -> dict:
        """Add a track to the room"""
        room = self.get_room(room_id)
        if not room:
            raise ValueError("Room not found")
        
        track = {
            "track_id": track_id,
            "peer_id": peer_id,
            "media_type": media_type,
            "muted": False,
        }
        
        room["tracks"][track_id] = track
        return track
    
    def remove_track(self, room_id: str, track_id: str) -> bool:
        """Remove a track from the room"""
        room = self.get_room(room_id)
        if not room:
            return False
        
        if track_id in room["tracks"]:
            del room["tracks"][track_id]
            return True
        return False
    
    def get_room_tracks(self, room_id: str) -> List[dict]:
        """Get all tracks in a room"""
        room = self.get_room(room_id)
        if not room:
            return []
        
        return list(room["tracks"].values())
    
    def get_room_stats(self) -> dict:
        """Get room statistics"""
        active_rooms = sum(
            1 for room in self._rooms.values()
            if room["status"] == RoomStatus.ACTIVE
        )
        
        return {
            "total_rooms": len(self._rooms),
            "active_rooms": active_rooms,
            "total_participants": len(self._participants),
        }


# Singleton instance
room_service = RoomService()
