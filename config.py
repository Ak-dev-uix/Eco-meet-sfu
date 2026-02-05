"""
SFU Server Configuration
"""
import os
from pathlib import Path
from typing import List
from pydantic import BaseModel
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables"""
    
    # Server Configuration
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    
    # Room Configuration
    max_participants: int = 50
    room_code_length: int = 8
    
    # CORS Configuration
    allowed_origins: List[str] = [
        "http://localhost:3000",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ]
    
    # TURN Server Configuration
    turn_server_url: str = ""
    turn_username: str = ""
    turn_credential: str = ""
    
    # STUN Server
    stun_server_url: str = "stun:stun.l.google.com:19302"
    
    # JWT Secret
    jwt_secret: str = "your-super-secret-jwt-key-change-in-production"
    
    # Logging
    log_level: str = "INFO"
    
    # File paths
    base_dir: Path = Path(__file__).parent
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# Media Codecs Configuration
MEDIA_CODECS = {
    "audio": [
        {
            "kind": "audio",
            "mimeType": "audio/opus",
            "clockRate": 48000,
            "channels": 2,
            "parameters": {
                "minptime": "10",
                "useinbandfec": "1"
            }
        }
    ],
    "video": [
        {
            "kind": "video",
            "mimeType": "video/VP8",
            "clockRate": 90000,
            "parameters": {
                "x-google-start-bitrate": "1000",
                "x-google-max-bitrate": "3000"
            }
        },
        {
            "kind": "video",
            "mimeType": "video/VP9",
            "clockRate": 90000,
            "parameters": {
                "profile-id": "2",
                "x-google-start-bitrate": "1000",
                "x-google-max-bitrate": "3000"
            }
        },
        {
            "kind": "video",
            "mimeType": "video/H264",
            "clockRate": 90000,
            "parameters": {
                "packetization-mode": "1",
                "level-asymmetry-allowed": "1",
                "x-google-start-bitrate": "1000"
            }
        }
    ]
}

# ICE Servers Configuration
def get_ice_servers() -> List[dict]:
    """Get ICE servers configuration for WebRTC"""
    servers = [
        {"urls": "stun:stun.l.google.com:19302"},
        {"urls": "stun:stun1.l.google.com:19302"},
        {"urls": "stun:stun2.l.google.com:19302"},
    ]
    
    # Add TURN server if configured
    settings = Settings()
    if settings.turn_server_url:
        servers.append({
            "urls": settings.turn_server_url,
            "username": settings.turn_username,
            "credential": settings.turn_credential
        })
    
    return servers


# Create settings instance
settings = Settings()
