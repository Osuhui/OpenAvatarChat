import numpy as np
import queue
from loguru import logger

try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except Exception as e:
    logger.warning(f"sounddevice not available: {e}")
    SOUNDDEVICE_AVAILABLE = False


class AudioIO:
    def __init__(self, input_sample_rate=16000, output_sample_rate=24000, channels=1):
        self.input_sample_rate = input_sample_rate
        self.output_sample_rate = output_sample_rate
        self.channels = channels
        self.input_stream = None
        self.output_stream = None
        self.audio_queue = queue.Queue()
        self.output_queue = queue.Queue()
        self.running = False
        self.input_thread = None
        self.output_thread = None
        self.available = SOUNDDEVICE_AVAILABLE

    def start_input(self):
        """Start audio input from microphone"""
        if not self.available:
            logger.warning("sounddevice not available, skipping audio input")
            return
        if self.input_stream is not None:
            return

        def audio_callback(indata, frames, time, status):
            if status:
                logger.warning(f"Audio input status: {status}")
            # Convert to mono if needed
            if self.channels == 1 and indata.shape[1] > 1:
                audio_data = np.mean(indata, axis=1)
            else:
                audio_data = indata[:, 0] if self.channels == 1 else indata
            self.audio_queue.put(audio_data.astype(np.float32))

        try:
            self.input_stream = sd.InputStream(
                samplerate=self.input_sample_rate,
                channels=self.channels,
                callback=audio_callback
            )
            self.input_stream.start()
            logger.info("Audio input started")
        except Exception as e:
            logger.error(f"Failed to start audio input: {e}")
            self.available = False

    def start_output(self):
        """Start audio output to speakers"""
        if not self.available:
            logger.warning("sounddevice not available, skipping audio output")
            return
        if self.output_stream is not None:
            return

        def audio_callback(outdata, frames, time, status):
            if status:
                logger.warning(f"Audio output status: {status}")
            try:
                audio_data = self.output_queue.get_nowait()
                # Resample if needed (simplified, assume same rate for now)
                if len(audio_data) < frames:
                    # Pad with zeros
                    audio_data = np.pad(audio_data, (0, frames - len(audio_data)))
                elif len(audio_data) > frames:
                    audio_data = audio_data[:frames]
                outdata[:] = audio_data.reshape(-1, 1) if self.channels == 1 else audio_data
            except queue.Empty:
                outdata.fill(0)

        try:
            self.output_stream = sd.OutputStream(
                samplerate=self.output_sample_rate,
                channels=self.channels,
                callback=audio_callback
            )
            self.output_stream.start()
            logger.info("Audio output started")
        except Exception as e:
            logger.error(f"Failed to start audio output: {e}")
            self.available = False

    def get_audio_data(self, timeout=0.1):
        """Get audio data from queue"""
        try:
            return self.audio_queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def put_audio_data(self, data):
        """Put audio data to output queue"""
        self.output_queue.put(data)

    def stop(self):
        """Stop audio I/O"""
        if self.input_stream:
            self.input_stream.stop()
            self.input_stream.close()
            self.input_stream = None
        if self.output_stream:
            self.output_stream.stop()
            self.output_stream.close()
            self.output_stream = None
        logger.info("Audio I/O stopped")