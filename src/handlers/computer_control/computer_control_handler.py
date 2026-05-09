import re
import subprocess
import pyautogui
import time
from typing import Optional
from loguru import logger
from pydantic import BaseModel, Field

from chat_engine.common.handler_base import HandlerBase, HandlerDataInfo, HandlerDetail, HandlerBaseInfo
from chat_engine.contexts.handler_context import HandlerContext
from chat_engine.data_models.chat_data.chat_data_model import ChatData
from chat_engine.data_models.chat_data_type import ChatDataType
from chat_engine.data_models.chat_engine_config_data import HandlerBaseConfigModel
from chat_engine.data_models.runtime_data.data_bundle import DataBundleDefinition


class ComputerControlConfigModel(HandlerBaseConfigModel, BaseModel):
    enabled: bool = Field(default=True)


class ComputerControlHandler(HandlerBase):
    def __init__(self):
        super().__init__()
        self.config = None

    def get_handler_info(self) -> HandlerBaseInfo:
        return HandlerBaseInfo(
            config_model=ComputerControlConfigModel,
        )

    def load(self, engine_config, handler_config: Optional[HandlerBaseConfigModel] = None):
        self.config = handler_config

    def create_context(self, session_context):
        return HandlerContext(session_context.session_id)

    def start_context(self, context):
        pass

    async def handle(self, data: ChatData):
        if data.type == ChatDataType.AVATAR_TEXT:
            text = data.data.get_main_data()
            logger.info(f"Computer control received text: {text}")
            self.execute_command(text)

    def execute_command(self, text: str):
        """Parse and execute computer commands"""
        text = text.lower().strip()

        # Open browser
        if re.search(r'打开浏览器|open browser', text):
            try:
                subprocess.run(['start', 'chrome'], shell=True)  # Windows
                logger.info("Opened browser")
            except:
                try:
                    subprocess.run(['xdg-open', 'https://www.google.com'])  # Linux
                except:
                    logger.error("Failed to open browser")

        # Open WeChat (assuming it's installed)
        elif re.search(r'打开微信|open wechat', text):
            try:
                subprocess.run(['start', 'wechat'], shell=True)  # Windows
                logger.info("Opened WeChat")
            except:
                logger.error("Failed to open WeChat")

        # Send message (simplified, assumes WeChat is open)
        elif re.search(r'发送消息|send message', text):
            # This is very basic, in reality need more sophisticated automation
            pyautogui.write("Hello from AI!", interval=0.1)
            pyautogui.press('enter')
            logger.info("Sent message")

        # General command execution (dangerous, limit to safe commands)
        elif text.startswith('run '):
            cmd = text[4:].strip()
            # Only allow safe commands
            safe_cmds = ['notepad', 'calc', 'explorer']
            if cmd in safe_cmds:
                try:
                    subprocess.run([cmd], shell=True)
                    logger.info(f"Executed command: {cmd}")
                except:
                    logger.error(f"Failed to execute: {cmd}")
            else:
                logger.warning(f"Unsafe command blocked: {cmd}")

        else:
            logger.info(f"No matching command for: {text}")

    def get_handler_detail(self) -> HandlerDetail:
        input_definition = DataBundleDefinition()
        input_definition.add_entry(DataBundleDefinition.create_text_entry("avatar_text"))
        input_definition.lockdown()

        return HandlerDetail(
            input_data_types=[ChatDataType.AVATAR_TEXT],
            output_data_types=[],
            data_bundle_definitions={"input": input_definition},
        )

    def destroy_context(self, context):
        pass

    def destroy(self):
        pass