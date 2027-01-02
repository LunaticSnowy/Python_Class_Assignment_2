
import multiprocessing as mp
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from sensor_worker import SensorWorker
from processor import DataProcessor
from logger import DataLogger
from gui.main_window import MainWindow, WindowConfig
from gui.pendulum_view import PendulumStyle

# Config.
# Serial.
PORT: str             = "COM3"
BAUDRATE: int         = 115200
SERIAL_TIMEOUT: float = 0.1
QUEUE_SIZE: int       = 500

# Processing.
SAMPLE_RATE_HZ: int      = 100
PLOT_WINDOW_S: int       = 10
BUFFER_SIZE: int         = SAMPLE_RATE_HZ * PLOT_WINDOW_S
DEGREES_PER_COUNT: float = 0.03

# Calibration & logging.
CALIBRATION_SAMPLES: int = 315
PROJECT_DIR: Path        = Path(__file__).resolve().parent.parent
CALIBRATION_FILE: str    = str(PROJECT_DIR / "calibration.json")
LOG_DIR: str             = str(PROJECT_DIR / "logs")

# Dashboard.
WINDOW_WIDTH: int    = 1100
WINDOW_HEIGHT: int   = 750
GUI_INTERVAL_MS: int = 33
HISTOGRAM_BINS: int  = 20
PLOT_BACKGROUND: str = "w"
PLOT_COLOR: str      = "#1565c0"
ERROR_COLOR: str     = "#c62828"
HISTOGRAM_COLOR: tuple[int, int, int, int] = (21, 101, 192, 150)

# Pendulum view.
PENDULUM_STYLE: PendulumStyle = PendulumStyle(
    minimum_size=260,
    length_ratio=0.4,
    bob_radius=14,
    pivot_radius=5,
    rod_width=3,
    background_color="white",
    rod_color="#37474f",
    bob_color="#1565c0",
    rest_line_color="#b0bec5"
)


def main(
) -> None:

    # The queue connects the sensor process to the GUI.
    data_queue = mp.Queue(maxsize=QUEUE_SIZE)

    sensor = SensorWorker(
        out_queue=data_queue,
        port=PORT,
        baudrate=BAUDRATE,
        serial_timeout=SERIAL_TIMEOUT
    )

    processor = DataProcessor(
        buffer_size=BUFFER_SIZE,
        degrees_per_count=DEGREES_PER_COUNT
    )

    logger = DataLogger()

    # Bundles the settings of the main window.
    window_config = WindowConfig(
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        gui_interval_ms=GUI_INTERVAL_MS,
        plot_window_s=PLOT_WINDOW_S,
        histogram_bins=HISTOGRAM_BINS,
        calibration_samples=CALIBRATION_SAMPLES,
        calibration_file=CALIBRATION_FILE,
        log_dir=LOG_DIR,
        plot_background=PLOT_BACKGROUND,
        plot_color=PLOT_COLOR,
        histogram_color=HISTOGRAM_COLOR,
        error_color=ERROR_COLOR
    )

    try:
        # Builds the window before the sensor starts.
        app = QApplication(sys.argv)

        window = MainWindow(
            data_queue=data_queue,
            sensor=sensor,
            processor=processor,
            logger=logger,
            config=window_config,
            pendulum_style=PENDULUM_STYLE
        )

        sensor.start()
        window.show()

        # Blocks until the window is closed.
        app.exec()

    finally:
        # Stops the processor.
        if processor.mode.name == "MEASURING":
            processor.stop_measurement()

        elif processor.mode.name == "CALIBRATING":
            processor.stop_calibration()

        # Closes an active log file.
        logger.stop_logging()

        # Stops the sensor worker.
        if sensor.is_alive():
            sensor.stop()

        # Final statistics.
        print("\nMeasurement statistics:")
        stats = processor.calculate_statistics()
        for name, value in stats.items():
            print(f"{name}: {value}")

        print("\nSensor statistics:")
        sensor_stats = sensor.statistics()
        for name, value in sensor_stats.items():
            print(f"{name}: {value}")

        print("\nLogger statistics:")
        logger_stats = logger.statistics()
        for name, value in logger_stats.items():
            print(f"{name}: {value}")

        # Releases the queue.
        data_queue.close()
        data_queue.join_thread()


if __name__ == "__main__":
    # Required for multiprocessing on Windows executables.
    mp.freeze_support()
    main()