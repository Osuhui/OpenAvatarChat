import asyncio
import threading
import time
from typing import Dict, Optional, cast, Union, Tuple
from uuid import uuid4

import numpy as np
from loguru import logger
from pydantic import BaseModel, Field
import gradio
from fastapi import FastAPI

from chat_engine.common.client_handler_base import ClientHandlerBase, ClientSessionDelegate
from chat_engine.common.engine_channel_type import EngineChannelType
from chat_engine.common.handler_base import HandlerDataInfo, HandlerDetail, HandlerBaseInfo
from chat_engine.contexts.handler_context import HandlerContext
from chat_engine.contexts.session_context import SessionContext
from chat_engine.data_models.chat_data.chat_data_model import ChatData
from chat_engine.data_models.chat_data_type import ChatDataType
from chat_engine.data_models.chat_engine_config_data import HandlerBaseConfigModel, ChatEngineConfigModel
from chat_engine.data_models.chat_signal import ChatSignal
from chat_engine.data_models.runtime_data.data_bundle import DataBundleDefinition, DataBundleEntry, VariableSize, DataBundle
from chat_engine.common.handler_base import HandlerDataInfo

from .audio_io import AudioIO
from .video_io import VideoIO
from .renderer import VideoRenderer


class DesktopClientSessionDelegate(ClientSessionDelegate):
    def __init__(self):
        self.timestamp_generator = None
        self.data_submitter = None
        self.shared_states = None
        self.output_queues = {
            EngineChannelType.AUDIO: asyncio.Queue(),
            EngineChannelType.VIDEO: asyncio.Queue(),
            EngineChannelType.TEXT: asyncio.Queue(),
        }
        self.input_data_definitions: Dict[EngineChannelType, DataBundleDefinition] = {}
        self.modality_mapping = {
            EngineChannelType.AUDIO: ChatDataType.MIC_AUDIO,
            EngineChannelType.TEXT: ChatDataType.HUMAN_TEXT,
        }
        self.video_data_type = ChatDataType.CAMERA_VIDEO

    def set_video_data_type(self, video_data_type: ChatDataType):
        if video_data_type in (ChatDataType.CAMERA_VIDEO, ChatDataType.SCREEN_VIDEO):
            self.video_data_type = video_data_type

    async def get_data(self, modality: EngineChannelType, timeout: Optional[float] = 0.1) -> Optional[ChatData]:
        data_queue = self.output_queues.get(modality)
        if data_queue is None:
            return None
        if timeout is not None and timeout > 0:
            try:
                data = await asyncio.wait_for(data_queue.get(), timeout)
            except asyncio.TimeoutError:
                return None
        else:
            data = await data_queue.get()
        return data

    def put_data(self, modality: EngineChannelType, data: Union[np.ndarray, str],
                 timestamp: Optional[Tuple[int, int]] = None, samplerate: Optional[int] = None, loopback: bool = False):
        if timestamp is None:
            timestamp = self.get_timestamp()
        if self.data_submitter is None:
            return
        definition = self.input_data_definitions.get(modality)
        if modality == EngineChannelType.VIDEO:
            chat_data_type = self.video_data_type
        else:
            chat_data_type = self.modality_mapping.get(modality)
        if chat_data_type is None or definition is None:
            return
        data_bundle = DataBundle(definition)
        if modality == EngineChannelType.AUDIO:
            data_bundle.set_main_data(data.squeeze()[np.newaxis, ...])
        elif modality == EngineChannelType.VIDEO:
            data_bundle.set_main_data(data[np.newaxis, ...])
        elif modality == EngineChannelType.TEXT:
            data_bundle.add_meta('human_text_end', True)
            data_bundle.add_meta('speech_id', str(uuid4()))
            data_bundle.set_main_data(data)
        else:
            return
        chat_data = ChatData(
            source="client",
            type=chat_data_type,
            data=data_bundle,
            timestamp=timestamp,
        )
        self.data_submitter.submit(chat_data)
        if loopback:
            self.output_queues[modality].put_nowait(chat_data)

    def get_timestamp(self):
        return self.timestamp_generator()

    def emit_signal(self, signal: ChatSignal):
        pass

    def clear_data(self):
        for data_queue in self.output_queues.values():
            while not data_queue.empty():
                data_queue.get_nowait()


class ClientDesktopConfigModel(HandlerBaseConfigModel, BaseModel):
    camera_index: int = Field(default=0)
    input_sample_rate: int = Field(default=16000)
    output_sample_rate: int = Field(default=24000)
    fps: int = Field(default=30)


class ClientDesktopContext(HandlerContext):
    def __init__(self, session_id: str):
        super().__init__(session_id) if isinstance(session_id, str) else super().__init__(session_id.session_info.session_id)
        self.config: Optional[ClientDesktopConfigModel] = None
        self.client_session_delegate: Optional[DesktopClientSessionDelegate] = None
        self.audio_io: Optional[AudioIO] = None
        self.video_io: Optional[VideoIO] = None
        self.renderer: Optional[VideoRenderer] = None


class ClientHandlerDesktop(ClientHandlerBase):
    def __init__(self):
        super().__init__()
        self.engine_config = None
        self.handler_config = None
        self.output_bundle_definitions: Dict[EngineChannelType, DataBundleDefinition] = {}
        self.input_thread = None
        self.output_thread = None
        self.running = False

    def get_handler_info(self) -> HandlerBaseInfo:
        return HandlerBaseInfo(
            config_model=ClientDesktopConfigModel,
            client_session_delegate_class=DesktopClientSessionDelegate,
        )

    def prepare_definitions(self):
        audio_output_definition = DataBundleDefinition()
        audio_output_definition.add_entry(DataBundleEntry.create_audio_entry(
            "mic_audio",
            1,
            16000,
        ))
        audio_output_definition.lockdown()
        self.output_bundle_definitions[EngineChannelType.AUDIO] = audio_output_definition

        video_output_definition = DataBundleDefinition()
        video_output_definition.add_entry(DataBundleEntry.create_framed_entry(
            "camera_video",
            [VariableSize(), VariableSize(), VariableSize(), 3],
            0,
            30
        ))
        video_output_definition.lockdown()
        self.output_bundle_definitions[EngineChannelType.VIDEO] = video_output_definition

        text_output_definition = DataBundleDefinition()
        text_output_definition.add_entry(DataBundleEntry.create_text_entry(
            "human_text",
        ))
        text_output_definition.lockdown()
        self.output_bundle_definitions[EngineChannelType.TEXT] = text_output_definition

    def load(self, engine_config: ChatEngineConfigModel, handler_config: Optional[HandlerBaseConfigModel] = None):
        self.engine_config = engine_config
        self.handler_config = cast(ClientDesktopConfigModel, handler_config)
        self.prepare_definitions()

    async def handle(self, context: HandlerContext, inputs: ChatData,
                     output_definitions: Dict[ChatDataType, HandlerDataInfo]):
        """Handle incoming data - desktop client acts as pass-through I/O"""
        pass

    def create_context(self, session_context: SessionContext, handler_config: Optional[HandlerBaseConfigModel] = None) -> HandlerContext:
        context = ClientDesktopContext(session_context.session_info.session_id)
        context.config = self.handler_config or handler_config
        context.client_session_delegate = DesktopClientSessionDelegate()
        context.audio_io = AudioIO(
            input_sample_rate=self.handler_config.input_sample_rate,
            output_sample_rate=self.handler_config.output_sample_rate
        )
        context.video_io = VideoIO(
            camera_index=self.handler_config.camera_index,
            fps=self.handler_config.fps
        )
        context.renderer = VideoRenderer()
        return context

    def start_context(self, session_context: SessionContext, context: HandlerContext):
        desktop_context = cast(ClientDesktopContext, context)
        desktop_context.audio_io.start_input()
        desktop_context.audio_io.start_output()
        desktop_context.video_io.start_capture()
        desktop_context.renderer.create_window()
        self.running = True

        # Start input thread
        self.input_thread = threading.Thread(target=self._input_loop, args=(desktop_context,), daemon=True)
        self.input_thread.start()

        # Start output thread
        self.output_thread = threading.Thread(target=self._output_loop, args=(desktop_context,), daemon=True)
        self.output_thread.start()

        logger.info("Desktop client context started")

    def _input_loop(self, context: ClientDesktopContext):
        """Loop to capture input and send to engine"""
        while self.running:
            # Audio input
            audio_data = context.audio_io.get_audio_data(timeout=0.01)
            if audio_data is not None:
                context.client_session_delegate.put_data(
                    EngineChannelType.AUDIO,
                    audio_data,
                    samplerate=context.audio_io.input_sample_rate
                )

            # Video input
            video_frame = context.video_io.get_video_frame(timeout=0.01)
            if video_frame is not None:
                context.client_session_delegate.put_data(
                    EngineChannelType.VIDEO,
                    video_frame
                )

            time.sleep(0.01)  # Small delay

    def _output_loop(self, context: ClientDesktopContext):
        """Loop to receive output and render/play"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._async_output_loop(context))
        finally:
            loop.close()

    async def _async_output_loop(self, context: ClientDesktopContext):
        """Async loop for output"""
        while self.running:
            # Audio output
            audio_data = await context.client_session_delegate.get_data(EngineChannelType.AUDIO, timeout=0.01)
            if audio_data and audio_data.type == ChatDataType.AVATAR_AUDIO:
                audio_array = audio_data.data.get_main_data()
                context.audio_io.put_audio_data(audio_array.squeeze())

            # Video output
            video_data = await context.client_session_delegate.get_data(EngineChannelType.VIDEO, timeout=0.01)
            if video_data and video_data.type == ChatDataType.AVATAR_VIDEO:
                video_frame = video_data.data.get_main_data()
                # Assuming frame is [1, H, W, 3]
                frame = video_frame[0]
                context.renderer.put_frame(frame)

            await asyncio.sleep(0.01)

    def destroy_context(self, session_context: SessionContext, context: HandlerContext):
        desktop_context = cast(ClientDesktopContext, context)
        self.running = False
        if self.input_thread:
            self.input_thread.join(timeout=1.0)
        if self.output_thread:
            self.output_thread.join(timeout=1.0)
        desktop_context.audio_io.stop()
        desktop_context.video_io.stop()
        desktop_context.renderer.stop()
        logger.info("Desktop client context destroyed")

    def destroy(self):
        pass

    def get_handler_detail(self, session_context: SessionContext,
                           context: HandlerContext) -> HandlerDetail:
        inputs = {
            ChatDataType.AVATAR_AUDIO: HandlerDataInfo(
                type=ChatDataType.AVATAR_AUDIO
            ),
            ChatDataType.AVATAR_VIDEO: HandlerDataInfo(
                type=ChatDataType.AVATAR_VIDEO
            ),
        }
        outputs = {
            ChatDataType.MIC_AUDIO: HandlerDataInfo(
                type=ChatDataType.MIC_AUDIO,
                definition=self.output_bundle_definitions.get(EngineChannelType.AUDIO)
            ),
            ChatDataType.CAMERA_VIDEO: HandlerDataInfo(
                type=ChatDataType.CAMERA_VIDEO,
                definition=self.output_bundle_definitions.get(EngineChannelType.VIDEO)
            ),
            ChatDataType.HUMAN_TEXT: HandlerDataInfo(
                type=ChatDataType.HUMAN_TEXT,
                definition=self.output_bundle_definitions.get(EngineChannelType.TEXT)
            ),
        }
        return HandlerDetail(
            inputs=inputs,
            outputs=outputs
        )

    def on_setup_app(self, app: FastAPI, ui: gradio.blocks.Block, parent_block: Optional[gradio.blocks.Block] = None):
        """Setup web app (not needed for desktop mode)"""
        logger.info("Desktop client does not require web app setup")
        pass

    def on_setup_session_delegate(self, session_context: SessionContext, handler_context: HandlerContext,
                                  session_delegate: ClientSessionDelegate):
        """Setup session delegate"""
        desktop_context = cast(ClientDesktopContext, handler_context)
        desktop_context.client_session_delegate = cast(DesktopClientSessionDelegate, session_delegate)
        logger.info("Session delegate setup complete")