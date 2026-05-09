# OpenAvatarChat Desktop Implementation Guide

## Overview
This document describes the desktop application implementation for OpenAvatarChat, converting it from a web-based application to a standalone desktop application.

## Architecture

### Desktop Framework Stack
- **Framework**: PyQt6 (GUI) / headless fallback with threading
- **Audio I/O**: sounddevice + numpy (PortAudio)
- **Video I/O**: OpenCV + threading
- **Configuration**: YAML via dynaconf (same as web)
- **Desktop Automation**: pyautogui, subprocess

### Handler Pipeline
```
[Audio Input] → VAD → ASR → [Text Processing]
                              ↓
                            LLM
                              ↓
                  [Response Generation]
                              ↓
                  TTS → [Audio Output]
                         [Video Avatar]
                        [Display Window]
```

## Core Components

### 1. Audio I/O (`src/handlers/client/desktop_client/audio_io.py`)
- **Purpose**: Capture microphone audio and play TTS output
- **Key Classes**: AudioIO
- **Key Methods**:
  - `start_input()`: Begin microphone capture at 16kHz
  - `start_output()`: Begin audio playback at 24kHz
  - `get_audio_data()`: Retrieve captured audio chunks
  - `put_audio_data()`: Queue audio for playback
- **Graceful Fallback**: Returns silence if sounddevice unavailable

### 2. Video I/O (`src/handlers/client/desktop_client/video_io.py`)
- **Purpose**: Capture webcam video frames
- **Key Classes**: VideoIO
- **Key Methods**:
  - `start_capture()`: Launch capture thread at specified FPS
  - `get_video_frame()`: Retrieve latest frame from queue
  - `stop_capture()`: Gracefully shutdown capture
- **Threading**: Daemon thread for continuous capture

### 3. Renderer (`src/handlers/client/desktop_client/renderer.py`)
- **Purpose**: Display avatar video in desktop window
- **Key Classes**:
  - `PetWindow`: Minimal queue-based frame display (headless)
  - `PyQtPetWindow`: Full PyQt6 with frameless window, drag support
  - `VideoRenderer`: Manager class handling display lifecycle
- **Features**:
  - Frameless window support
  - Draggable positioning (desktop pet mode)
  - 30 FPS frame update
  - Graceful fallback on PyQt6 unavailability

### 4. Desktop Handler (`src/handlers/client/desktop_client/desktop_handler.py`)
- **Purpose**: Main handler integrating audio/video I/O with ChatEngine
- **Key Classes**:
  - `DesktopClientSessionDelegate`: Manages I/O queues for session
  - `ClientDesktopContext`: Holds session state (audio_io, video_io, renderer)
  - `ClientHandlerDesktop`: Main handler implementing ClientHandlerBase
- **Key Methods**:
  - `load()`: Initialize handler with config
  - `create_context()`: Instantiate I/O devices per session
  - `start_context()`: Launch input/output threads
  - `_input_loop()`: Capture audio/video, submit to ChatEngine
  - `_async_output_loop()`: Receive avatar data, play audio/display video
  - `get_handler_detail()`: Return handler I/O capabilities

### 5. Computer Control (`src/handlers/computer_control/computer_control_handler.py`)
- **Purpose**: Execute automation commands from LLM output
- **Current Commands**:
  - 打开浏览器 (Open browser)
  - 打开微信 (Open WeChat)
  - 发送消息 (Send message)
- **Technologies**: pyautogui, subprocess
- **Future**: Expand command set, add safety guards

## Configuration Files

### `config/chat_desktop_minimal.yaml`
Minimal configuration for testing framework:
- DesktopClient handler only
- No AI processing (for isolated testing)
- Fast startup (~2 seconds)

### `config/chat_desktop_core.yaml`
Core AI pipeline without avatar:
- DesktopClient + VAD + ASR + LLM + TTS
- No avatar rendering (faster)
- Good for voice-based testing

### `config/chat_with_desktop_full.yaml`
Full featured desktop application:
- DesktopClient + All handlers + LiteAvatar
- Complete end-to-end chat with avatar
- Longer startup (models download ~300MB-1.5GB first run)

## Session Initialization Flow

```python
# 1. Load configuration
with open('config/chat_desktop_minimal.yaml') as f:
    config_dict = yaml.safe_load(f)
engine_config = ChatEngineConfigModel(**config_dict['default']['chat_engine'])

# 2. Initialize ChatEngine
chat_engine = ChatEngine()
chat_engine.initialize(engine_config)

# 3. Get registered handler
desktop_client = chat_engine.handler_manager.handler_registries.get("DesktopClient")

# 4. Create session
session_id = str(uuid4())
session_info = SessionInfoData(session_id=session_id, timestamp_base=16000)
chat_engine.create_client_session(session_info, desktop_client.handler)

# 5. Session operational - events loop running
```

## Implementation Details

### Audio Sample Rates
- **Input**: 16kHz (SenseVoice ASR requirement)
- **Output**: 24kHz (CosyVoice TTS default)
- **Conversion**: Handled by handlers transparently

### Video Frame Rates
- **Capture**: 30 FPS (configurable)
- **Avatar**: 25 FPS (LiteAvatar default)
- **Display**: 30 FPS (PyQt6 timer)

### Handler Lifecycle
1. **Registration**: Handler discovered and registered during `initialize()`
2. **Load**: Handler loads during `load_handlers()` (models downloaded)
3. **Create Context**: New context created per session in `create_context()`
4. **Start Context**: Input/output threads launched in `start_context()`
5. **Destroy Context**: Resources cleaned up in `destroy_context()`

## Running the Desktop Application

### Basic Usage
```bash
cd /data/OpenAvatarChat
uv run python src/demo.py --config config/chat_desktop_minimal.yaml --mode desktop
```

### With AI Processing
```bash
uv run python src/demo.py --config config/chat_desktop_core.yaml --mode desktop
```

### With Full Avatar
```bash
uv run python src/demo.py --config config/chat_with_desktop_full.yaml --mode desktop
```

## Error Handling

### Graceful Fallbacks
- **No sounddevice**: Returns silence, application continues
- **No PyQt6**: Uses headless PetWindow for frame management
- **No camera**: Application handles gracefully
- **Model download failures**: Handler initialization fails, logged

### Session Isolation
Each session gets its own:
- AudioIO instance
- VideoIO instance
- Renderer instance
- Input/output thread pair

## Performance Considerations

### Threading Model
- **Input Thread**: Continuously captures audio/video, submits to ChatEngine queue
- **Output Thread**: Polls ChatEngine queue, plays audio, displays video
- **Main Thread**: Idle, waiting for KeyboardInterrupt

### Resource Usage
- **Memory**: ~500MB baseline (varies with models)
- **CPU**: ~20-30% during capture/playback (depends on video codec)
- **GPU**: Optional, enabled via config (`use_gpu: True`)

## Future Enhancements

### Phase 1: Integration Testing
- [ ] Verify microphone capture works
- [ ] Test TTS audio output
- [ ] Full end-to-end chat pipeline

### Phase 2: GUI & Windows Support
- [ ] System tray icon
- [ ] Settings dialog
- [ ] Multi-window support
- [ ] Windows installer (MSI)

### Phase 3: Desktop Pet Features
- [ ] Screen corner anchoring
- [ ] Custom avatar animations
- [ ] Screen sharing integration
- [ ] Notification system

### Phase 4: Automation Expansion
- [ ] App launching with parameters
- [ ] Clipboard integration
- [ ] Window management
- [ ] System command execution

## Dependencies

### System Packages (Linux)
```bash
apt-get install libportaudio2 portaudio19-dev
```

### Python Packages (key)
- PyQt6==6.7.1 (GUI, optional)
- sounddevice==0.5.5 (audio I/O)
- opencv-python==4.9.0.80 (video capture)
- pyautogui==0.9.54 (automation)
- funasr==1.3.1 (ASR models)
- onnxruntime==1.26.0 (model inference)

## Troubleshooting

### Application hangs on startup
- Models downloading (check `/tmp/desktop_test.log`)
- CPU under heavy load (press Ctrl+C to exit)

### No audio/video
- Check hardware availability (`lsusb`, `arecord -l`)
- Verify permissions for audio device
- Check configuration `camera_index`, sample rates

### Session not created
- Verify config file exists and is valid YAML
- Check handler module path is correct
- Look for ImportError in logs

## Testing Checklist

- [x] Handler registration works
- [x] Session creation successful
- [x] Configuration loading from YAML
- [x] Graceful fallbacks for missing libraries
- [x] Minimal configuration runs without errors
- [ ] Audio capture functional
- [ ] Voice output working
- [ ] LLM response generation
- [ ] Avatar rendering
- [ ] Full chat pipeline end-to-end
