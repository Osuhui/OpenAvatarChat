import numpy as np
import threading
import queue
from loguru import logger

try:
    import cv2
    CV2_AVAILABLE = True
except:
    CV2_AVAILABLE = False
    logger.warning("opencv not available for video capture")


class VideoIO:
    def __init__(self, camera_index=0, fps=30):
        self.camera_index = camera_index
        self.fps = fps
        self.cap = None
        self.video_queue = queue.Queue()
        self.running = False
        self.thread = None
        self.available = CV2_AVAILABLE

    def start_capture(self):
        """Start video capture from camera"""
        if not self.available:
            logger.warning("opencv not available, skipping video capture")
            return
        if self.cap is not None:
            return

        self.cap = cv2.VideoCapture(self.camera_index)
        if not self.cap.isOpened():
            logger.error(f"Failed to open camera {self.camera_index}")
            self.available = False
            return

        self.cap.set(cv2.CAP_PROP_FPS, self.fps)
        self.running = True

        def capture_loop():
            while self.running:
                try:
                    ret, frame = self.cap.read()
                    if ret:
                        # Convert BGR to RGB
                        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        self.video_queue.put(frame_rgb.astype(np.float32) / 255.0)  # Normalize to 0-1
                    else:
                        logger.warning("Failed to capture frame")
                except Exception as e:
                    logger.error(f"Error during video capture: {e}")
                    break

        self.thread = threading.Thread(target=capture_loop, daemon=True)
        self.thread.start()
        logger.info("Video capture started")

    def get_video_frame(self, timeout=0.1):
        """Get video frame from queue"""
        try:
            return self.video_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop(self):
        """Stop video capture"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.0)
        if self.cap:
            self.cap.release()
            self.cap = None
        logger.info("Video capture stopped")