"""
Data Models for SFU Server
"""
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class RoomStatus(str, Enum):
    """Room status enum"""
    CREATED = "created"
    ACTIVE = "active"
    ENDED = "ended"


class ParticipantState(str, Enum):
    """Participant connection state"""
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    FAILED = "failed"


class MediaType(str, Enum):
    """Media track type"""
    AUDIO = "audio"
    VIDEO = "video"
    SCREEN_SHARE = "screen_share"


class RoomCreate(BaseModel):
    """Request model for creating a room"""
    room_name: str = Field(..., min_length=1, max_length=100)
    host_name: str = Field(..., min_length=1, max_length=50)
    max_participants: Optional[int] = Field(default=50, ge=2, le=100)
    is_recording_enabled: Optional[bool] = False


class RoomResponse(BaseModel):
    """Response model for room creation"""
    success: bool
    room_id: str
    room_url: str
    host_token: str
    message: str


class RoomInfo(BaseModel):
    """Room information model"""
    room_id: str
    room_name: str
    status: RoomStatus
    host_id: str
    max_participants: int
    current_participants: int
    created_at: datetime
    started_at: Optional[datetime] = None


class ParticipantJoin(BaseModel):
    """Request model for participant joining"""
    participant_id: str
    display_name: str
    avatar_url: Optional[str] = None


class ParticipantInfo(BaseModel):
    """Participant information model"""
    participant_id: str
    socket_id: str
    display_name: str
    avatar_url: Optional[str] = None
    is_audio_muted: bool = False
    is_video_muted: bool = False
    is_screen_sharing: bool = False
    joined_at: datetime
    state: ParticipantState = ParticipantState.CONNECTING


class ParticipantResponse(BaseModel):
    """Response model for participant data"""
    success: bool
    participant: ParticipantInfo
    room_info: RoomInfo
    ice_servers: List[dict]
    existing_participants: List[ParticipantInfo]
    token: str


class ChatMessage(BaseModel):
    """Chat message model"""
    id: str
    room_id: str
    sender_id: str
    sender_name: str
    message: str
    timestamp: datetime


class ChatMessageSend(BaseModel):
    """Request model for sending chat message"""
    message: str = Field(..., min_length=1, max_length=500)


class WebRTCOffer(BaseModel):
    """WebRTC offer model"""
    offer: dict
    participant_id: str
    media_types: List[str] = ["audio", "video"]


class WebRTCAnswer(BaseModel):
    """WebRTC answer model"""
    answer: dict
    participant_id: str


class ICECandidate(BaseModel):
    """ICE candidate model"""
    candidate: dict
    participant_id: str


class TrackInfo(BaseModel):
    """Media track information"""
    track_id: str
    media_type: MediaType
    peer_id: str
    is_muted: bool = False


class RoomState(BaseModel):
    """Complete room state model"""
    room: RoomInfo
    participants: List[ParticipantInfo]
    chat_history: List[ChatMessage]


class APIResponse(BaseModel):
    """Generic API response"""
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None


class HealthCheck(BaseModel):
    """Health check response"""
    status: str
    version: str
    active_rooms: int
    total_participants: int
    uptime_seconds: float
