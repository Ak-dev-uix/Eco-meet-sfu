"""
Room API Routes
"""
import secrets
import logging
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends
from typing import List, Optional

from models import (
    RoomCreate, RoomResponse, RoomInfo, ParticipantJoin, ParticipantResponse,
    ParticipantInfo, ChatMessage, ChatMessageSend, APIResponse, RoomStatus,
    ParticipantState, MediaType
)
from services import room_service, ws_manager
from config import settings, get_ice_servers, MEDIA_CODECS

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/create", response_model=RoomResponse)
async def create_room(request: RoomCreate):
    """
    Create a new meeting room.
    
    Returns a unique room ID and URL that can be used for iframe embedding.
    """
    try:
        # Generate unique participant/host ID
        host_id = secrets.token_hex(16)
        
        # Create room
        room = room_service.create_room(
            host_id=host_id,
            host_name=request.host_name,
            room_name=request.room_name,
            max_participants=request.max_participants or 50,
        )
        
        # Generate room URL (for iframe embedding)
        room_url = f"/room/{room['room_id']}"
        
        # Generate host token (simplified - use JWT in production)
        host_token = secrets.token_hex(32)
        
        logger.info(f"Room created: {room['room_id']} by {request.host_name}")
        
        return RoomResponse(
            success=True,
            room_id=room["room_id"],
            room_url=room_url,
            host_token=host_token,
            message="Room created successfully. Share the room URL to invite participants."
        )
    
    except Exception as e:
        logger.error(f"Error creating room: {e}")
        raise HTTPException(status_code=500, detail="Failed to create room")


@router.get("/{room_id}", response_model=RoomInfo)
async def get_room(room_id: str):
    """Get room information"""
    room_info = room_service.get_room_info(room_id)
    
    if not room_info:
        raise HTTPException(status_code=404, detail="Room not found")
    
    return room_info


@router.post("/{room_id}/join", response_model=ParticipantResponse)
async def join_room(room_id: str, request: ParticipantJoin):
    """
    Join an existing room.
    
    Returns participant info, room info, and ICE server configuration.
    """
    try:
        # Check if room exists
        room = room_service.get_room(room_id)
        if not room:
            raise HTTPException(status_code=404, detail="Room not found")
        
        # Check if room is active
        if room["status"] == RoomStatus.ENDED:
            raise HTTPException(status_code=400, detail="Room has ended")
        
        # Check if room is full
        if room_service.get_participant_count(room_id) >= room["max_participants"]:
            raise HTTPException(status_code=400, detail="Room is full")
        
        # Generate socket ID (will be updated when WebSocket connects)
        socket_id = ""
        
        # Add participant to room
        participant = room_service.add_participant(
            room_id=room_id,
            participant_id=request.participant_id,
            display_name=request.display_name,
            socket_id=socket_id,
            avatar_url=request.avatar_url,
        )
        
        if not participant:
            raise HTTPException(status_code=500, detail="Failed to join room")
        
        # Get room info
        room_info = room_service.get_room_info(room_id)
        
        # Get existing participants (excluding self)
        existing_participants = [
            ParticipantInfo(**p)
            for p in room_service.get_room_participants(room_id)
            if p["participant_id"] != request.participant_id
        ]
        
        # Generate token (simplified - use JWT in production)
        token = secrets.token_hex(32)
        
        # Get ICE servers
        ice_servers = get_ice_servers()
        
        logger.info(f"Participant {request.display_name} joined room {room_id}")
        
        return ParticipantResponse(
            success=True,
            participant=ParticipantInfo(**participant),
            room_info=room_info,
            ice_servers=ice_servers,
            existing_participants=existing_participants,
            token=token,
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error joining room: {e}")
        raise HTTPException(status_code=500, detail="Failed to join room")


@router.post("/{room_id}/leave/{participant_id}")
async def leave_room(room_id: str, participant_id: str):
    """Leave a room"""
    try:
        participant = room_service.remove_participant(participant_id)
        
        if not participant:
            raise HTTPException(status_code=404, detail="Participant not found")
        
        # Notify other participants via WebSocket
        await ws_manager.broadcast_to_room(
            room_id,
            {
                "type": "peer-left",
                "data": {"participant_id": participant_id}
            }
        )
        
        return APIResponse(
            success=True,
            message="Successfully left the room"
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error leaving room: {e}")
        raise HTTPException(status_code=500, detail="Failed to leave room")


@router.get("/{room_id}/participants", response_model=List[ParticipantInfo])
async def get_participants(room_id: str):
    """Get all participants in a room"""
    room = room_service.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    
    participants = room_service.get_room_participants(room_id)
    return [ParticipantInfo(**p) for p in participants]


@router.post("/{room_id}/mute/{participant_id}")
async def mute_participant(room_id: str, participant_id: str, 
                          media_type: str, muted: bool):
    """Mute/unmute participant's audio or video"""
    try:
        participant = room_service.update_participant_mute(
            participant_id, media_type, muted
        )
        
        if not participant:
            raise HTTPException(status_code=404, detail="Participant not found")
        
        # Notify other participants
        await ws_manager.broadcast_to_room(
            room_id,
            {
                "type": "peer-muted",
                "data": {
                    "participant_id": participant_id,
                    "media_type": media_type,
                    "muted": muted
                }
            }
        )
        
        return APIResponse(
            success=True,
            message=f"Participant {media_type} {'muted' if muted else 'unmuted'}"
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error muting participant: {e}")
        raise HTTPException(status_code=500, detail="Failed to update mute state")


@router.post("/{room_id}/chat", response_model=ChatMessage)
async def send_chat_message(room_id: str, participant_id: str, 
                           request: ChatMessageSend):
    """Send a chat message to the room"""
    try:
        participant = room_service.get_participant(participant_id)
        if not participant:
            raise HTTPException(status_code=404, detail="Participant not found")
        
        message = room_service.add_chat_message(
            room_id=room_id,
            sender_id=participant_id,
            sender_name=participant["display_name"],
            message=request.message,
        )
        
        # Broadcast message to all participants
        await ws_manager.broadcast_to_room(
            room_id,
            {
                "type": "chat-message",
                "data": {
                    "id": message.id,
                    "sender_id": participant_id,
                    "sender_name": participant["display_name"],
                    "message": request.message,
                    "timestamp": message.timestamp.isoformat(),
                }
            }
        )
        
        return message
    
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error sending chat message: {e}")
        raise HTTPException(status_code=500, detail="Failed to send message")


@router.get("/{room_id}/chat", response_model=List[ChatMessage])
async def get_chat_history(room_id: str):
    """Get chat history for a room"""
    room = room_service.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    
    messages = room_service.get_chat_history(room_id)
    return messages


@router.post("/{room_id}/end")
async def end_room(room_id: str):
    """End a room (host only)"""
    try:
        success = room_service.end_room(room_id)
        
        if not success:
            raise HTTPException(status_code=404, detail="Room not found")
        
        # Notify all participants
        await ws_manager.broadcast_to_room(
            room_id,
            {
                "type": "room-ended",
                "data": {"message": "The room has been ended by the host"}
            }
        )
        
        return APIResponse(
            success=True,
            message="Room ended successfully"
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error ending room: {e}")
        raise HTTPException(status_code=500, detail="Failed to end room")


@router.get("/{room_id}/stats")
async def get_room_stats(room_id: str):
    """Get room statistics"""
    room = room_service.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    
    participants = room_service.get_room_participants(room_id)
    tracks = room_service.get_room_tracks(room_id)
    
    return {
        "room_id": room_id,
        "participant_count": len(participants),
        "track_count": len(tracks),
        "active_tracks": sum(1 for t in tracks if not t.get("muted", False)),
    }


@router.get("/{room_id}/rtp-capabilities")
async def get_rtp_capabilities(room_id: str, media_type: str = "video"):
    """Get RTP capabilities for a media type"""
    room = room_service.get_room(room_id)
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")
    
    if media_type not in ["audio", "video"]:
        raise HTTPException(status_code=400, detail="Invalid media type")
    
    return {
        "codecs": MEDIA_CODECS.get(media_type, [])
    }
