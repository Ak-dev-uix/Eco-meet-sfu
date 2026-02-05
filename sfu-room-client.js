/**
 * ECO-MEET SFU Client
 * Frontend client for connecting to the Python SFU server
 * 
 * Usage:
 * 1. Copy this file to your frontend project
 * 2. Import and initialize SFURoomManager
 * 3. Connect to your SFU server URL
 */

class SFURoomManager {
    constructor(options = {}) {
        this.serverUrl = options.serverUrl || window.location.origin;
        this.roomId = null;
        this.participantId = null;
        this.displayName = '';
        this.socket = null;
        this.localStream = null;
        this.peerConnections = {};
        this.remoteStreams = {};
        this.isMicOn = true;
        this.isCameraOn = true;
        this.isScreenSharing = false;
        this.meetingStartTime = null;
        this.timerInterval = null;

        // ICE servers (will be fetched from server)
        this.iceServers = [];

        this.init();
    }

    async init() {
        // Get room code from URL
        const urlParams = new URLSearchParams(window.location.search);
        this.roomId = urlParams.get('code');

        if (!this.roomId) {
            console.error('No room code provided');
            window.location.href = authManager.getPaths().dashboard;
            return;
        }

        // Check authentication
        if (!authManager.isAuthenticated()) {
            window.location.href = authManager.getPaths().login;
            return;
        }

        // Load room data and join
        await this.loadRoomData();
        await this.joinRoom();

        // Setup UI event listeners
        this.setupEventListeners();

        // Hide loading overlay
        document.getElementById('loadingOverlay')?.classList.add('hidden');

        // Start meeting timer
        this.startMeetingTimer();
    }

    async loadRoomData() {
        try {
            const { data, error } = await supabase
                .storage
                .from(STORAGE_BUCKETS.ROOMS)
                .download(`${this.roomId}/room.json`);

            if (error) throw error;

            this.roomData = JSON.parse(await data.text());
            
            // Update UI
            const roomTitle = document.getElementById('roomTitle');
            if (roomTitle) roomTitle.textContent = this.roomData.roomName;
            
            const roomCodeDisplay = document.getElementById('roomCodeDisplay');
            if (roomCodeDisplay) roomCodeDisplay.textContent = this.roomId;

            const shareRoomCode = document.getElementById('shareRoomCode');
            if (shareRoomCode) shareRoomCode.value = this.roomId;

            // Update room status
            await this.updateRoomStatus(ROOM_STATUS.ACTIVE);

            console.log('Room data loaded:', this.roomData);
        } catch (error) {
            console.error('Error loading room data:', error);
            alert('Room not found. Redirecting to dashboard...');
            window.location.href = authManager.getPaths().dashboard;
        }
    }

    async joinRoom() {
        try {
            // Get user profile
            const userProfile = await authManager.getUserProfile();
            this.participantId = authManager.getCurrentUser().id;
            this.displayName = userProfile?.displayName || 'Anonymous';

            // Join room via API
            const response = await fetch(`${this.serverUrl}/api/rooms/${this.roomId}/join`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    participant_id: this.participantId,
                    display_name: this.displayName,
                    avatar_url: userProfile?.profileImage || null,
                }),
            });

            if (!response.ok) {
                const error = await response.json();
                throw new Error(error.detail || 'Failed to join room');
            }

            const data = await response.json();

            // Store ICE servers
            this.iceServers = data.ice_servers || [];

            // Connect to WebSocket
            await this.connectWebSocket();

            // Add existing participants to UI
            if (data.existing_participants) {
                data.existing_participants.forEach(participant => {
                    this.addRemoteParticipantUI(participant);
                });
            }

            console.log('Joined room successfully');
        } catch (error) {
            console.error('Error joining room:', error);
            alert('Failed to join meeting. Please try again.');
            window.location.href = authManager.getPaths().dashboard;
        }
    }

    async connectWebSocket() {
        return new Promise((resolve, reject) => {
            const wsUrl = `${this.serverUrl.replace('http', 'ws')}/ws/${this.roomId}/${this.participantId}`;
            this.socket = new WebSocket(wsUrl);

            this.socket.onopen = async () => {
                console.log('WebSocket connected');

                // Request local media
                await this.setupMedia();

                // Setup peer connections for existing participants
                const participants = roomService?.get_participants?.() || [];
                for (const participant of participants) {
                    if (participant.participant_id !== this.participantId) {
                        await this.createPeerConnection(participant.participant_id);
                    }
                }

                resolve();
            };

            this.socket.onmessage = (event) => {
                const message = JSON.parse(event.data);
                this.handleSocketMessage(message);
            };

            this.socket.onclose = (event) => {
                console.log('WebSocket closed:', event.code, event.reason);
                this.handleDisconnect();
            };

            this.socket.onerror = (error) => {
                console.error('WebSocket error:', error);
                reject(error);
            };
        });
    }

    async setupMedia() {
        try {
            // Get user media
            this.localStream = await navigator.mediaDevices.getUserMedia({
                video: {
                    width: { ideal: 1280 },
                    height: { ideal: 720 },
                    frameRate: { max: 24 },
                },
                audio: {
                    echoCancellation: true,
                    noiseSuppression: true,
                },
            });

            // Display local video
            const localVideo = document.getElementById('localVideo');
            if (localVideo) {
                localVideo.srcObject = this.localStream;
                const playPromise = localVideo.play();
                if (playPromise) {
                    playPromise.catch(err => console.log('Autoplay prevented:', err));
                }
            }

            // Update local user name
            const localUserName = document.getElementById('localUserName');
            if (localUserName) {
                localUserName.textContent = this.displayName;
            }

            console.log('Local media setup complete');
        } catch (error) {
            console.error('Error setting up media:', error);
            alert('Could not access camera and microphone. Please check permissions.');
        }
    }

    handleSocketMessage(message) {
        console.log('Socket message:', message.type, message.data);

        switch (message.type) {
            case 'connected':
                // Successfully connected
                console.log('Connected to SFU server');
                break;

            case 'peer-joined':
                // New peer joined
                this.addRemoteParticipantUI(message.data);
                // Create offer for new peer
                this.createPeerConnection(message.data.participant_id);
                break;

            case 'peer-left':
                // Peer left
                this.removeRemoteParticipantUI(message.data.participant_id);
                this.closePeerConnection(message.data.participant_id);
                break;

            case 'peer-muted':
                // Peer muted/unmuted
                this.handlePeerMute(message.data);
                break;

            case 'webrtc-offer':
                // Received WebRTC offer
                this.handleOffer(message.data);
                break;

            case 'webrtc-answer':
                // Received WebRTC answer
                this.handleAnswer(message.data);
                break;

            case 'webrtc-candidate':
                // Received ICE candidate
                this.handleCandidate(message.data);
                break;

            case 'chat-message':
                // Chat message
                this.addChatMessage(message.data);
                break;

            case 'hand-raised':
                // Hand raise notification
                this.handleHandRaise(message.data);
                break;

            case 'room-ended':
                // Room ended by host
                alert(message.data.message);
                this.leaveRoom();
                break;

            case 'pong':
                // Keep-alive response
                break;

            default:
                console.log('Unknown message type:', message.type);
        }
    }

    async createPeerConnection(peerId) {
        const pc = new RTCPeerConnection({
            iceServers: this.iceServers,
        });

        // Add local tracks
        if (this.localStream) {
            this.localStream.getTracks().forEach(track => {
                pc.addTrack(track, this.localStream);
            });
        }

        // Handle ICE candidates
        pc.onicecandidate = (event) => {
            if (event.candidate) {
                this.sendSocketMessage({
                    type: 'webrtc-candidate',
                    data: {
                        to: peerId,
                        candidate: event.candidate,
                    },
                });
            }
        };

        // Handle remote tracks
        pc.ontrack = (event) => {
            console.log('Remote track from:', peerId, event.track.kind);
            const stream = event.streams[0];
            this.addRemoteStream(peerId, stream);
        };

        // Handle connection state
        pc.onconnectionstatechange = () => {
            console.log(`Connection state with ${peerId}:`, pc.connectionState);
        };

        this.peerConnections[peerId] = pc;

        // Create and send offer
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);

        this.sendSocketMessage({
            type: 'webrtc-offer',
            data: {
                to: peerId,
                offer: pc.localDescription,
            },
        });

        return pc;
    }

    async handleOffer(data) {
        const { from, offer } = data;

        // Create or get peer connection
        let pc = this.peerConnections[from];
        if (!pc) {
            pc = await this.createPeerConnection(from);
        }

        // Set remote description
        await pc.setRemoteDescription(new RTCSessionDescription(offer));

        // Create and send answer
        const answer = await pc.createAnswer();
        await pc.setLocalDescription(answer);

        this.sendSocketMessage({
            type: 'webrtc-answer',
            data: {
                to: from,
                answer: pc.localDescription,
            },
        });
    }

    async handleAnswer(data) {
        const { from, answer } = data;
        const pc = this.peerConnections[from];

        if (pc) {
            await pc.setRemoteDescription(new RTCSessionDescription(answer));
        }
    }

    async handleCandidate(data) {
        const { from, candidate } = data;
        const pc = this.peerConnections[from];

        if (pc) {
            await pc.addIceCandidate(new RTCIceCandidate(candidate));
        }
    }

    addRemoteParticipantUI(participant) {
        const videoGrid = document.getElementById('videoGrid');
        if (!videoGrid) return;

        const existingTile = document.getElementById(`video-tile-${participant.participant_id}`);
        if (existingTile) return;

        const videoTile = document.createElement('div');
        videoTile.id = `video-tile-${participant.participant_id}`;
        videoTile.className = 'video-tile aspect-video relative bg-emerald-900/50 rounded-xl overflow-hidden';
        videoTile.innerHTML = `
            <div id="video-container-${participant.participant_id}" 
                 class="w-full h-full flex items-center justify-center">
                <i class="fas fa-user text-emerald-400 text-4xl"></i>
            </div>
            <div class="camera-off-overlay absolute inset-0 hidden" id="overlay-${participant.participant_id}">
                <div class="flex flex-col items-center justify-center h-full">
                    <div class="w-20 h-20 rounded-full bg-emerald-800 flex items-center justify-center mb-2">
                        <i class="fas fa-user text-3xl text-emerald-200"></i>
                    </div>
                    <span class="text-white font-medium">${participant.display_name}</span>
                </div>
            </div>
            <div class="absolute bottom-3 left-3 glass-panel px-3 py-1.5 rounded-xl">
                <span class="text-white text-sm font-medium" id="name-${participant.participant_id}">
                    ${participant.display_name}
                </span>
            </div>
            <div class="absolute top-3 right-3 hidden" id="hand-indicator-${participant.participant_id}">
                <i class="fas fa-hand-paper text-yellow-400 text-xl"></i>
            </div>
        `;

        videoGrid.appendChild(videoTile);

        // Update participant count
        this.updateParticipantCount();
    }

    addRemoteStream(peerId, stream) {
        this.remoteStreams[peerId] = stream;

        const videoTile = document.getElementById(`video-tile-${peerId}`);
        if (!videoTile) return;

        // Check if video already exists
        let video = document.getElementById(`remote-video-${peerId}`);
        if (!video) {
            video = document.createElement('video');
            video.id = `remote-video-${peerId}`;
            video.autoplay = true;
            video.playsInline = true;
            video.className = 'w-full h-full object-cover';

            const container = document.getElementById(`video-container-${peerId}`);
            if (container) {
                container.innerHTML = '';
                container.appendChild(video);
            }
        }

        video.srcObject = stream;

        const playPromise = video.play();
        if (playPromise) {
            playPromise.catch(err => console.log('Autoplay prevented:', err));
        }

        // Hide camera off overlay
        const overlay = document.getElementById(`overlay-${peerId}`);
        if (overlay) {
            overlay.classList.add('hidden');
        }
    }

    removeRemoteParticipantUI(peerId) {
        const videoTile = document.getElementById(`video-tile-${peerId}`);
        if (videoTile) {
            videoTile.remove();
        }

        delete this.remoteStreams[peerId];

        // Update participant count
        this.updateParticipantCount();
    }

    closePeerConnection(peerId) {
        const pc = this.peerConnections[peerId];
        if (pc) {
            pc.close();
            delete this.peerConnections[peerId];
        }
    }

    handlePeerMute(data) {
        const { participant_id, media_type, muted } = data;
        const overlay = document.getElementById(`overlay-${participant_id}`);

        if (media_type === 'video' && muted) {
            if (overlay) overlay.classList.remove('hidden');
        } else if (media_type === 'video' && !muted) {
            if (overlay) overlay.classList.add('hidden');
        }
    }

    handleHandRaise(data) {
        const { participant_id, raised } = data;
        const indicator = document.getElementById(`hand-indicator-${participant_id}`);
        if (indicator) {
            if (raised) {
                indicator.classList.remove('hidden');
            } else {
                indicator.classList.add('hidden');
            }
        }
    }

    setupEventListeners() {
        // Mic toggle
        const micBtn = document.getElementById('micBtn');
        if (micBtn) {
            micBtn.addEventListener('click', () => this.toggleMic());
        }

        // Camera toggle
        const cameraBtn = document.getElementById('cameraBtn');
        if (cameraBtn) {
            cameraBtn.addEventListener('click', () => this.toggleCamera());
        }

        // Screen share
        const screenBtn = document.getElementById('screenBtn');
        if (screenBtn) {
            screenBtn.addEventListener('click', () => this.toggleScreenShare());
        }

        // Leave room
        const leaveBtn = document.getElementById('leaveBtn');
        if (leaveBtn) {
            leaveBtn.addEventListener('click', () => this.leaveRoom());
        }

        // Chat form
        const chatForm = document.getElementById('chatForm');
        if (chatForm) {
            chatForm.addEventListener('submit', async (e) => {
                e.preventDefault();
                await this.sendChatMessage();
            });
        }
    }

    async toggleMic() {
        if (!this.localStream) return;

        const audioTrack = this.localStream.getAudioTracks()[0];
        if (audioTrack) {
            audioTrack.enabled = !audioTrack.enabled;
            this.isMicOn = audioTrack.enabled;

            const micBtn = document.getElementById('micBtn');
            if (micBtn) {
                micBtn.classList.toggle('bg-red-600', !this.isMicOn);
                micBtn.classList.toggle('bg-emerald-600', this.isMicOn);
                micBtn.innerHTML = this.isMicOn 
                    ? '<i class="fas fa-microphone text-xl"></i>'
                    : '<i class="fas fa-microphone-slash text-xl"></i>';
            }

            // Notify server
            this.sendSocketMessage({
                type: 'mute',
                data: {
                    media_type: 'audio',
                    muted: !this.isMicOn,
                },
            });
        }
    }

    async toggleCamera() {
        if (!this.localStream) return;

        const videoTrack = this.localStream.getVideoTracks()[0];
        if (videoTrack) {
            videoTrack.enabled = !videoTrack.enabled;
            this.isCameraOn = videoTrack.enabled;

            const cameraBtn = document.getElementById('cameraBtn');
            const localVideo = document.getElementById('localVideo');

            if (cameraBtn) {
                cameraBtn.classList.toggle('bg-red-600', !this.isCameraOn);
                cameraBtn.classList.toggle('bg-emerald-600', this.isCameraOn);
                cameraBtn.innerHTML = this.isCameraOn
                    ? '<i class="fas fa-video text-xl"></i>'
                    : '<i class="fas fa-video-slash text-xl"></i>';
            }

            if (localVideo) {
                if (this.isCameraOn) {
                    localVideo.classList.remove('hidden');
                } else {
                    localVideo.classList.add('hidden');
                }
            }

            // Notify server
            this.sendSocketMessage({
                type: 'mute',
                data: {
                    media_type: 'video',
                    muted: !this.isCameraOn,
                },
            });
        }
    }

    async toggleScreenShare() {
        try {
            if (!this.isScreenSharing) {
                const screenStream = await navigator.mediaDevices.getDisplayMedia({
                    video: true,
                });

                const screenTrack = screenStream.getVideoTracks()[0];

                // Replace video track in all peer connections
                Object.keys(this.peerConnections).forEach(peerId => {
                    const sender = this.peerConnections[peerId]
                        .getSenders()
                        .find(s => s.track?.kind === 'video');
                    if (sender) {
                        sender.replaceTrack(screenTrack);
                    }
                });

                // Replace local video
                const localVideo = document.getElementById('localVideo');
                if (localVideo) {
                    localVideo.srcObject = screenStream;
                }

                // Handle screen share stop
                screenTrack.onended = () => {
                    this.stopScreenShare();
                };

                this.isScreenSharing = true;
                const screenBtn = document.getElementById('screenBtn');
                if (screenBtn) {
                    screenBtn.classList.add('active', 'bg-emerald-600');
                    screenBtn.innerHTML = '<i class="fas fa-stop-circle text-xl"></i>';
                }

                // Notify server
                this.sendSocketMessage({
                    type: 'screen-share',
                    data: {
                        sharing: true,
                    },
                });
            } else {
                this.stopScreenShare();
            }
        } catch (error) {
            console.error('Screen share error:', error);
        }
    }

    async stopScreenShare() {
        if (!this.isScreenSharing) return;

        // Get camera stream back
        const cameraStream = await navigator.mediaDevices.getUserMedia({ video: true });
        const cameraTrack = cameraStream.getVideoTracks()[0];

        // Replace video track in all peer connections
        Object.keys(this.peerConnections).forEach(peerId => {
            const sender = this.peerConnections[peerId]
                .getSenders()
                .find(s => s.track?.kind === 'video');
            if (sender) {
                sender.replaceTrack(cameraTrack);
            }
        });

        // Replace local video
        const localVideo = document.getElementById('localVideo');
        if (localVideo) {
            localVideo.srcObject = this.localStream;
        }

        this.isScreenSharing = false;
        const screenBtn = document.getElementById('screenBtn');
        if (screenBtn) {
            screenBtn.classList.remove('active', 'bg-emerald-600');
            screenBtn.innerHTML = '<i class="fas fa-desktop text-xl"></i>';
        }

        // Notify server
        this.sendSocketMessage({
            type: 'screen-share',
            data: {
                sharing: false,
            },
        });
    }

    async sendChatMessage() {
        const input = document.getElementById('chatInput');
        const message = input?.value.trim();

        if (!message || !this.socket) return;

        this.sendSocketMessage({
            type: 'chat',
            data: { message },
        });

        // Add to local chat
        this.addChatMessage({
            sender_id: this.participantId,
            sender_name: this.displayName,
            message,
            timestamp: new Date().toISOString(),
        });

        if (input) input.value = '';
    }

    addChatMessage(data) {
        const chatMessages = document.getElementById('chatMessages');
        if (!chatMessages) return;

        // Remove placeholder
        const placeholder = chatMessages.querySelector('.text-center');
        if (placeholder) placeholder.remove();

        const isOwn = data.sender_id === this.participantId;

        const messageDiv = document.createElement('div');
        messageDiv.className = `chat-message ${isOwn ? 'own' : ''} p-3`;

        const time = new Date(data.timestamp).toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
        });

        messageDiv.innerHTML = `
            <div class="flex items-start gap-3">
                <div class="w-8 h-8 rounded-full overflow-hidden bg-emerald-200 flex-shrink-0 flex items-center justify-center">
                    <i class="fas fa-user text-emerald-600 text-sm"></i>
                </div>
                <div class="flex-1 min-w-0">
                    <div class="flex items-center gap-2 mb-1">
                        <span class="font-medium text-emerald-900 text-sm">${data.sender_name}</span>
                        <span class="text-emerald-600/60 text-xs">${time}</span>
                    </div>
                    <p class="text-emerald-800 text-sm break-words">${data.message}</p>
                </div>
            </div>
        `;

        chatMessages.appendChild(messageDiv);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    sendSocketMessage(message) {
        if (this.socket && this.socket.readyState === WebSocket.OPEN) {
            this.socket.send(JSON.stringify(message));
        }
    }

    updateParticipantCount() {
        const count = Object.keys(this.remoteStreams).length + 1;
        const countElement = document.getElementById('participantCount');
        if (countElement) {
            countElement.innerHTML = `<i class="fas fa-users mr-2"></i>${count}`;
        }
    }

    startMeetingTimer() {
        let seconds = 0;
        this.timerInterval = setInterval(() => {
            seconds++;
            const hours = Math.floor(seconds / 3600);
            const minutes = Math.floor((seconds % 3600) / 60);
            const secs = seconds % 60;

            const timerElement = document.getElementById('meetingTimer');
            if (timerElement) {
                timerElement.textContent = 
                    `${hours.toString().padStart(2, '0')}:${minutes.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
            }

            // Update room activity
            this.updateRoomActivity();
        }, 1000);
    }

    async updateRoomActivity() {
        try {
            if (this.roomData) {
                this.roomData.lastActiveAt = new Date().toISOString();
                await supabase
                    .storage
                    .from(STORAGE_BUCKETS.ROOMS)
                    .upload(`${this.roomId}/room.json`, JSON.stringify(this.roomData), {
                        contentType: 'application/json',
                        upsert: true,
                    });
            }
        } catch (error) {
            console.error('Error updating room activity:', error);
        }
    }

    async updateRoomStatus(status) {
        try {
            if (this.roomData) {
                this.roomData.status = status;
                await supabase
                    .storage
                    .from(STORAGE_BUCKETS.ROOMS)
                    .upload(`${this.roomId}/room.json`, JSON.stringify(this.roomData), {
                        contentType: 'application/json',
                        upsert: true,
                    });
            }
        } catch (error) {
            console.error('Error updating room status:', error);
        }
    }

    handleDisconnect() {
        console.log('Disconnected from server');
        // Could show reconnection UI here
    }

    async leaveRoom() {
        try {
            // Stop all media tracks
            if (this.localStream) {
                this.localStream.getTracks().forEach(track => track.stop());
            }

            // Close all peer connections
            Object.values(this.peerConnections).forEach(pc => pc.close());
            this.peerConnections = {};

            // Disconnect WebSocket
            if (this.socket) {
                this.sendSocketMessage({ type: 'leave', data: {} });
                this.socket.close();
            }

            // Stop timer
            if (this.timerInterval) {
                clearInterval(this.timerInterval);
            }

            // Update room status
            await this.updateRoomStatus(ROOM_STATUS.ENDED);

            // Leave via API
            await fetch(
                `${this.serverUrl}/api/rooms/${this.roomId}/leave/${this.participantId}`,
                { method: 'POST' }
            );

            // Redirect to dashboard
            window.location.href = authManager.getPaths().dashboard;
        } catch (error) {
            console.error('Error leaving room:', error);
            window.location.href = authManager.getPaths().dashboard;
        }
    }
}

// Export for use
window.SFURoomManager = SFURoomManager;
