from chat_engine.chat_engine import ChatEngine
import gradio as gr
import os
import argparse
import sys

import gradio
import uvicorn
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from loguru import logger

from engine_utils.directory_info import DirectoryInfo
from service.service_utils.logger_utils import config_loggers
from service.service_utils.service_config_loader import load_configs
from service.service_utils.ssl_helpers import create_ssl_context

project_dir = DirectoryInfo.get_project_dir()
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", type=str, help="service host address")
    parser.add_argument("--port", type=int, help="service host port")
    parser.add_argument("--config", type=str, default="config/chat_with_openai_compatible_bailian_cosyvoice.yaml", help="config file to use")
    parser.add_argument("--env", type=str, default="default", help="environment to use in config file")
    parser.add_argument("--mode", type=str, default="web", choices=["web", "desktop"], help="run mode: web or desktop")
    return parser.parse_args()


class OpenAvatarChatWebServer(uvicorn.Server):

    def __init__(self, chat_engine: ChatEngine, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.chat_engine = chat_engine
    
    async def shutdown(self, sockets=None):
        logger.info("Start normal shutdown process")
        self.chat_engine.shutdown()
        await super().shutdown(sockets)


def setup_demo():
    app = FastAPI()

    css = """

    .app {
        @media screen and (max-width: 768px) {
            padding: 8px !important;
        }
    }
    footer {
        display: none !important;
    }
    """
    with gr.Blocks(css=css) as gradio_block:
        with gr.Column():
            with gr.Group() as rtc_container:
                pass
    gradio.mount_gradio_app(app, gradio_block, "/gradio")
    return app, gradio_block, rtc_container


def main():
    args = parse_args()
    logger_config, service_config, engine_config = load_configs(args)

    # 设置modelscope的默认下载地址
    if not os.path.isabs(engine_config.model_root):
        os.environ['MODELSCOPE_CACHE'] = os.path.join(DirectoryInfo.get_project_dir(),
                                                      engine_config.model_root.replace('models', ''))

    config_loggers(logger_config)
    chat_engine = ChatEngine()

    if args.mode == "web":
        demo_app, ui, parent_block = setup_demo()
        chat_engine.initialize(engine_config, app=demo_app, ui=ui, parent_block=parent_block)

        ssl_context = create_ssl_context(args, service_config)

        uvicorn_config = uvicorn.Config(demo_app, host=service_config.host, port=service_config.port, **ssl_context)
        server = OpenAvatarChatWebServer(chat_engine, uvicorn_config)
        server.run()
    elif args.mode == "desktop":
        from uuid import uuid4
        from chat_engine.data_models.session_info_data import SessionInfoData
        
        chat_engine.initialize(engine_config)
        
        # Get the desktop client handler
        desktop_client = chat_engine.handler_manager.handler_registries.get("DesktopClient")
        if desktop_client is None or desktop_client.handler is None:
            logger.error("Desktop client handler not found")
            sys.exit(1)
        
        # Create session info
        session_id = str(uuid4())
        session_info = SessionInfoData(session_id=session_id, timestamp_base=16000)
        
        # Create a session
        chat_engine.create_client_session(session_info, desktop_client.handler)
        logger.info(f"Desktop session created: {session_id}")
        
        # Run in event loop
        try:
            import time
            while True:
                time.sleep(0.1)
        except KeyboardInterrupt:
            logger.info("Shutting down desktop mode")
        finally:
            chat_engine.stop_session(session_id)
            chat_engine.shutdown()


if __name__ == "__main__":
    main()
