import numpy as np
import queue
from loguru import logger

try:
    from PyQt6.QtWidgets import QApplication, QWidget, QLabel
    from PyQt6.QtGui import QPixmap, QImage
    from PyQt6.QtCore import Qt, QTimer, QPoint
    import sys
    PYQT_AVAILABLE = True
except Exception as e:
    logger.warning(f"PyQt6 not available: {e}")
    PYQT_AVAILABLE = False


class PetWindow:
    """Headless pet window for environments without display"""
    def __init__(self):
        self.video_queue = queue.Queue()
        logger.info("Pet window (headless mode) created")

    def put_frame(self, frame):
        """Put a frame to display"""
        while not self.video_queue.empty():
            try:
                self.video_queue.get_nowait()
            except queue.Empty:
                break
        self.video_queue.put(frame)

    def close(self):
        """Close the window"""
        pass

    def show(self):
        """Show the window"""
        pass


class PyQtPetWindow:
    """Full-featured PyQt6 window for graphical display"""
    def __init__(self):
        self.qwidget = QWidget()
        self.qwidget.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.qwidget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.qwidget.setWindowTitle("Desktop Pet")

        self.label = QLabel(self.qwidget)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.video_queue = queue.Queue()
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(33)  # ~30 FPS

        self.dragging = False
        self.drag_position = QPoint()

        # Set initial size
        self.qwidget.resize(400, 300)

    def update_frame(self):
        """Update the displayed frame"""
        try:
            frame = self.video_queue.get_nowait()
            if frame is not None:
                height, width = frame.shape[:2]
                if len(frame.shape) == 3 and frame.shape[2] == 3:
                    bytes_per_line = 3 * width
                    q_img = QImage(frame.data, width, height, bytes_per_line, QImage.Format.Format_RGB888)
                else:
                    bytes_per_line = width
                    q_img = QImage(frame.data, width, height, bytes_per_line, QImage.Format.Format_Grayscale8)
                pixmap = QPixmap.fromImage(q_img)
                self.label.setPixmap(pixmap.scaled(self.qwidget.size(), Qt.AspectRatioMode.KeepAspectRatio))
                self.label.resize(self.qwidget.size())
        except queue.Empty:
            pass

    def put_frame(self, frame):
        """Put a frame to display"""
        while not self.video_queue.empty():
            try:
                self.video_queue.get_nowait()
            except queue.Empty:
                break
        self.video_queue.put(frame)

    def show(self):
        self.qwidget.show()

    def close(self):
        self.timer.stop()
        self.qwidget.close()


class VideoRenderer:
    """Renderer for displaying avatar video"""
    def __init__(self):
        self.app = None
        self.window = None
        self.use_pyqt = PYQT_AVAILABLE

    def init_app(self):
        """Initialize PyQt application if not already"""
        if self.use_pyqt:
            try:
                from PyQt6.QtWidgets import QApplication
                import sys
                self.app = QApplication.instance() or QApplication(sys.argv)
            except Exception as e:
                logger.warning(f"Failed to initialize PyQt app: {e}")
                self.use_pyqt = False

    def create_window(self):
        """Create the pet window"""
        if self.use_pyqt:
            try:
                self.init_app()
                self.window = PyQtPetWindow()
                self.window.show()
                logger.info("PyQt6 Pet window created")
            except Exception as e:
                logger.warning(f"Failed to create PyQt window: {e}, falling back to headless mode")
                self.window = PetWindow()
                self.use_pyqt = False
        else:
            self.window = PetWindow()
            logger.info("Headless pet window created")

    def put_frame(self, frame):
        """Display a frame in the window"""
        if self.window:
            # Convert to uint8 if needed
            if frame.dtype != np.uint8:
                frame = (np.clip(frame, 0, 1) * 255).astype(np.uint8)
            self.window.put_frame(frame)

    def run_app(self):
        """Run the PyQt event loop (blocking)"""
        if self.app and self.use_pyqt:
            try:
                self.app.exec()
            except Exception as e:
                logger.error(f"Error running app: {e}")

    def stop(self):
        """Stop the renderer"""
        if self.window:
            self.window.close()
            self.window = None
        logger.info("Video renderer stopped")
