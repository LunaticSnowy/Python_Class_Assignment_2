
from collections import deque
import queue
from enum import Enum
from math import sqrt
from statistics import mean
from typing import NamedTuple, Optional


ADC_BITS = 12
ADC_MAX  = (2 ** ADC_BITS) - 1


class PendulumMode(Enum):
    IDLE        = 0
    CALIBRATING = 1
    MEASURING   = 2


class ProcessedReading(NamedTuple):
    t_ms: int
    raw: int
    angle: float
    status: int


class DataProcessor:
    # Manages calibrating, angle conversion, buffers, and live statistics.

    def __init__(
        self,
        buffer_size: int = 1000,
        degrees_per_count: float = 1.0
    ):

        if buffer_size <= 0:
            raise ValueError("buffer_size must be greater than zero.")
        if degrees_per_count <= 0:
            raise ValueError("degrees_per_count must be greater than zero.")

        self.mode = PendulumMode.IDLE

        self.degrees_per_count = degrees_per_count

        self.zero_offset: Optional[float] = None
        self.calibrated = False
        self.calibration_samples = []

        self.timestamps = deque(maxlen=buffer_size)
        self.angles = deque(maxlen=buffer_size)
        self.processed_readings = deque(maxlen=buffer_size)

        self.measurement_angles = []

    def start_calibration(
        self
    ) -> bool:

        # Calibrating & measuring are mutually exclusive.
        if self.mode == PendulumMode.MEASURING:
            return False

        self.mode = PendulumMode.CALIBRATING
        self.calibration_samples.clear()
        return True

    def set_zero_offset(
        self
    ) -> bool:
        """ 
            Uses the average of collected calibration samples as the zero offset.
            
            This has introduced a issue since I'm simulating the samples.
                If the collected calibration samples don't cover exactly 1 period of my sine wave; it can't determine the zero offset reliably.
                I could potentially fix this later on; for now I will leave it as is.
        """
        
        if self.mode != PendulumMode.CALIBRATING:
            return False

        if not self.calibration_samples:
            return False

        self.zero_offset = mean(self.calibration_samples)
        self.calibrated = True
        return True

    def stop_calibration(
        self
    ) -> bool:

        if self.mode != PendulumMode.CALIBRATING:
            return False

        self.mode = PendulumMode.IDLE
        return True

    def start_measurement(
        self
    ) -> bool:

        # A zero offset must be established before measuring.
        if self.mode != PendulumMode.IDLE or not self.calibrated:
            return False

        self.mode = PendulumMode.MEASURING
        self.measurement_angles.clear()
        self.timestamps.clear()
        self.angles.clear()
        self.processed_readings.clear()
        return True

    def stop_measurement(
        self
    ) -> bool:

        if self.mode != PendulumMode.MEASURING:
            return False

        self.mode = PendulumMode.IDLE
        return True

    def process_reading(
        self,
        reading
    ) -> Optional[ProcessedReading]:

        # Ignore readings with a non OK sensor status.
        if int(reading.status) != 0:
            return None

        if not 0 <= reading.raw <= ADC_MAX:
            return None

        if self.mode == PendulumMode.CALIBRATING:
            self.calibration_samples.append(reading.raw)
            return None

        if self.mode != PendulumMode.MEASURING:
            return None

        if self.zero_offset is None:
            return None

        angle = (reading.raw - self.zero_offset) * self.degrees_per_count

        processed = ProcessedReading(
            t_ms=reading.t_ms,
            raw=reading.raw,
            angle=angle,
            status=int(reading.status)
        )

        self.timestamps.append(reading.t_ms)
        self.angles.append(angle)
        self.processed_readings.append(processed)
        self.measurement_angles.append(angle)

        return processed

    def process_queue(
        self,
        in_queue,
        max_items: Optional[int] = None
    ) -> list[ProcessedReading]:

        # Drains available readings without blocking the GUI.
        processed_readings = []
        items_read = 0

        while max_items is None or items_read < max_items:
            try:
                reading = in_queue.get_nowait()
            except queue.Empty:
                break

            items_read += 1
            processed = self.process_reading(reading)

            if processed is not None:
                processed_readings.append(processed)

        return processed_readings

    def calculate_statistics(
        self
    ) -> dict:

        # Calculates live statistics from the measurement buffer.
        if not self.angles:
            return {
                "current_angle": None,
                "minimum": None,
                "maximum": None,
                "rms": None,
                "sample_count": 0,
            }

        values = list(self.angles)
        rms = sqrt(sum(value ** 2 for value in values) / len(values))

        return {
            "current_angle": values[-1],
            "minimum": min(values),
            "maximum": max(values),
            "rms": rms,
            "sample_count": len(values),
        }

    def get_histogram(
        self,
        bins: int = 20
    ) -> tuple[list[int], list[float]]:

        # Returns histogram counts and bin edges for the angle buffer.
        if bins <= 0:
            raise ValueError("bins must be greater than zero.")

        values = list(self.angles)
        if not values:
            return [0] * bins, []

        minimum = min(values)
        maximum = max(values)

        if minimum == maximum:
            width = 1.0
            edges = [minimum - width / 2 + i * width / bins for i in range(bins + 1)]
        else:
            width = (maximum - minimum) / bins
            edges = [minimum + i * width for i in range(bins + 1)]

        counts = [0] * bins

        for value in values:
            index = int((value - edges[0]) / (edges[-1] - edges[0]) * bins)
            index = min(max(index, 0), bins - 1)
            counts[index] += 1

        return counts, edges

    def get_plot_data(
        self
    ) -> tuple[list[int], list[float]]:

        # Returns copies so callers cannot modify the internal ring buffers.
        return list(self.timestamps), list(self.angles)

    def get_calibration_statistics(
        self
    ) -> dict:

        return {
            "sample_count": len(self.calibration_samples),
            "zero_offset": self.zero_offset,
            "calibrated": self.calibrated,
        }
