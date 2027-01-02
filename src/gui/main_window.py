
import json
import queue
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gui.pendulum_view import PendulumStyle, PendulumWidget
from logger import DataLogger
from processor import DataProcessor, PendulumMode
from sensor_worker import SensorWorker, StatusFlag


class WindowConfig(NamedTuple):
    # Settings of the main window; the values are set in main.py.
    width: int
    height: int
    gui_interval_ms: int
    plot_window_s: int
    histogram_bins: int
    calibration_samples: int
    calibration_file: str
    log_dir: str
    plot_background: str
    plot_color: str
    histogram_color: tuple[int, int, int, int]
    error_color: str


class MainWindow(QMainWindow):

    # Shows the processor state and passes button clicks on to it.
    def __init__(
        self,
        data_queue,
        sensor: SensorWorker,
        processor: DataProcessor,
        logger: DataLogger,
        config: WindowConfig,
        pendulum_style: PendulumStyle
    ):

        super().__init__()
        self.setWindowTitle("Pendulum dashboard")
        self.resize(config.width, config.height)

        self.data_queue = data_queue
        self.sensor = sensor
        self.processor = processor
        self.logger = logger
        self.config = config

        # Tracks a stopped sensor & a newly set zero offset.
        self.sensor_lost = False
        self.offset_is_new = False

        self.build_interface(pendulum_style)
        self.connect_buttons()
        self.clear_display()
        self.refresh()

        # Refreshes the screen at a fixed interval.
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_gui)
        self.timer.start(config.gui_interval_ms)

    def build_interface(
        self,
        pendulum_style: PendulumStyle
    ) -> None:

        # Digital pendulum.
        self.pendulum = PendulumWidget(pendulum_style)

        # Angle vs. time plot.
        self.angle_plot = pg.PlotWidget()
        self.angle_plot.setBackground(self.config.plot_background)
        self.angle_plot.showGrid(x=True, y=True)
        self.angle_plot.setLabel("left", "Angle", units="deg")
        self.angle_plot.setLabel("bottom", "Time", units="s")
        self.angle_plot.setXRange(-self.config.plot_window_s, 0)
        self.curve = self.angle_plot.plot(pen=pg.mkPen(self.config.plot_color, width=2))

        # Histogram of the angle distribution.
        self.hist_plot = pg.PlotWidget()
        self.hist_plot.setBackground(self.config.plot_background)
        self.hist_plot.setLabel("left", "Samples")
        self.hist_plot.setLabel("bottom", "Angle", units="deg")

        # A stepped curve cannot be created empty, hence the dummy bar.
        self.hist_item = pg.PlotCurveItem(
            x=[0, 1],
            y=[0],
            stepMode="center",
            fillLevel=0,
            brush=self.config.histogram_color
        )
        self.hist_plot.addItem(self.hist_item)

        # Labels for statistics & status.
        self.stats_label = QLabel()
        self.calibration_label = QLabel()
        self.sensor_label = QLabel("Sensor status: waiting for data")
        self.mode_label = QLabel()
        self.status_label = QLabel("Calibrate the sensor before measuring.")

        # Calibration & measurement controls.
        self.calibrate_button = QPushButton()
        self.offset_button = QPushButton("Set zero offset")
        self.save_button = QPushButton("Save calibration")
        self.measure_button = QPushButton()
        self.log_button = QPushButton()

        # Toggle buttons stay pressed while their action is active.
        for button in (self.calibrate_button, self.measure_button, self.log_button):
            button.setCheckable(True)

        # Pendulum on the left; plots on the right.
        plots = QVBoxLayout()
        plots.addWidget(self.angle_plot, stretch=2)
        plots.addWidget(self.hist_plot, stretch=1)

        top = QHBoxLayout()
        top.addWidget(self.pendulum, stretch=1)
        top.addLayout(plots, stretch=2)

        # Calibration & measurement controls are grouped separately.
        calibration_box = QGroupBox("Calibration")
        calibration_layout = QHBoxLayout(calibration_box)
        calibration_layout.addWidget(self.calibrate_button)
        calibration_layout.addWidget(self.offset_button)
        calibration_layout.addWidget(self.save_button)
        calibration_layout.addWidget(self.calibration_label, stretch=1)

        measurement_box = QGroupBox("Measurement")
        measurement_layout = QHBoxLayout(measurement_box)
        measurement_layout.addWidget(self.measure_button)
        measurement_layout.addWidget(self.log_button)
        measurement_layout.addWidget(self.mode_label)
        measurement_layout.addWidget(self.status_label, stretch=1)

        central = QWidget()
        root = QVBoxLayout(central)
        root.addLayout(top, stretch=1)
        root.addWidget(self.stats_label)
        root.addWidget(self.sensor_label)
        root.addWidget(calibration_box)
        root.addWidget(measurement_box)
        self.setCentralWidget(central)

    def connect_buttons(
        self
    ) -> None:

        # Buttons only request a change; refresh() shows the result.
        self.calibrate_button.toggled.connect(self.on_calibrate)
        self.offset_button.clicked.connect(self.on_set_offset)
        self.save_button.clicked.connect(self.on_save_calibration)
        self.measure_button.toggled.connect(self.on_measure)
        self.log_button.toggled.connect(self.on_log)

    def on_calibrate(
        self,
        checked: bool
    ) -> None:

        # Starts or stops calibration mode.
        if checked:
            self.processor.start_calibration()
            self.offset_is_new = False
            self.status_label.setText("Hold the pendulum still.")

        else:
            self.processor.stop_calibration()
            self.status_label.setText("Calibration stopped.")

        self.refresh()

    def on_set_offset(
        self
    ) -> None:

        # The processor only accepts this while calibrating.
        if self.processor.set_zero_offset():
            self.offset_is_new = True
            self.status_label.setText("Zero offset set.")

        self.refresh()

    def on_save_calibration(
        self
    ) -> None:

        # Writes the active calibration to a .json file.
        calibration = {
            "zero_offset": self.processor.zero_offset,
            "degrees_per_count": self.processor.degrees_per_count,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
        }

        try:
            Path(self.config.calibration_file).write_text(json.dumps(calibration, indent=4), encoding="utf-8")
            self.status_label.setText(f"Calibration saved to {self.config.calibration_file}.")

        except OSError as error:
            self.status_label.setText(f"Calibration not saved: {error}")

    def on_measure(
        self,
        checked: bool
    ) -> None:

        # Logging stops together with the measurement.
        if checked:
            if self.processor.start_measurement():
                self.clear_display()
                self.status_label.setText("Measuring.")

        else:
            self.status_label.setText("Measurement stopped.")
            self.stop_logging()
            self.processor.stop_measurement()

        self.refresh()

    def on_log(
        self,
        checked: bool
    ) -> None:

        if checked:
            # Every log gets a unique name; so earlier logs are kept.
            try:
                self.logger.start_logging(f"{self.config.log_dir}/pendulum_{datetime.now():%Y%m%d_%H%M%S}.csv")
                self.status_label.setText(f"Logging to {self.logger.path}.")

            except OSError as error:
                self.status_label.setText(f"Logging not started: {error}")

        else:
            self.stop_logging()

        self.refresh()

    def stop_logging(
        self
    ) -> None:

        # Reports the result only when a log was active.
        if self.logger.stop_logging():
            self.status_label.setText(
                f"Saved {self.logger.logged_samples} samples to {self.logger.path}."
            )

    def refresh(
        self
    ) -> None:

        # The one place that makes the buttons and labels match the processor mode.
        mode = self.processor.mode
        calibrating = mode == PendulumMode.CALIBRATING
        measuring = mode == PendulumMode.MEASURING
        sample_count = len(self.processor.calibration_samples)
        online = not self.sensor_lost

        # Syncs the toggle buttons without firing their signals again.
        for button, checked in (
            (self.calibrate_button, calibrating),
            (self.measure_button, measuring),
            (self.log_button, self.logger.is_logging),
        ):
            button.blockSignals(True)
            button.setChecked(checked)
            button.blockSignals(False)

        # Locks the buttons that are not allowed in this mode.
        self.calibrate_button.setEnabled(online and not measuring)
        self.offset_button.setEnabled(calibrating and sample_count >= self.config.calibration_samples)
        self.save_button.setEnabled(self.processor.calibrated and not measuring)
        self.measure_button.setEnabled(online and (measuring or (not calibrating and self.processor.calibrated)))
        self.log_button.setEnabled(measuring)

        self.calibrate_button.setText("Stop calibration" if calibrating else "Start calibration")
        self.measure_button.setText("Stop measuring" if measuring else "Start measuring")
        self.log_button.setText("Stop logging" if self.logger.is_logging else "Start logging")
        self.mode_label.setText(f"Mode: {mode.name}")

        # Calibration status indication.
        offset = self.processor.zero_offset

        if calibrating and not self.offset_is_new:
            self.calibration_label.setText(f"Samples: {sample_count}/{self.config.calibration_samples}")

        elif offset is not None:
            self.calibration_label.setText(f"Zero offset: {offset:.2f}")

        else:
            self.calibration_label.setText("Not calibrated")

    def update_gui(
        self
    ) -> None:

        # Detects a sensor process that has stopped.
        if not self.sensor_lost and not self.sensor.is_alive():
            self.handle_sensor_loss()

        if self.processor.mode == PendulumMode.CALIBRATING:
            remaining = self.config.calibration_samples - len(self.processor.calibration_samples)

            # Collects exactly calibration_samples; anything after that is discarded.
            if remaining > 0:
                self.processor.process_queue(self.data_queue, max_items=remaining)
                self.refresh()

            else:
                self.discard_readings()

            self.show_sensor_status()
            return

        # Also drains the queue when idle, so that no stale data piles up.
        readings = self.processor.process_queue(self.data_queue)
        self.show_sensor_status()

        if readings:
            self.logger.log_readings(readings)
            self.update_display()

    def discard_readings(
        self
    ) -> None:

        # Empties the queue without processing.
        while True:
            try:
                reading = self.data_queue.get_nowait()
            except queue.Empty:
                break

            self.processor.update_sensor_status(reading)

    def show_sensor_status(
        self
    ) -> None:

        status = self.processor.sensor_status

        if status is None:
            return

        faulty = status != StatusFlag.STATUS_OK
        text = f"Sensor status: {StatusFlag(status).name}"

        # The firmware latches its error state, so only a reset clears it.
        if faulty and status != StatusFlag.INITIALIZING:
            text += ". Reset the board, then restart the dashboard."

        self.sensor_label.setText(text)
        self.sensor_label.setStyleSheet(f"color: {self.config.error_color};" if faulty else "")

    def update_display(
        self
    ) -> None:

        # Time in seconds relative to the newest sample.
        timestamps, angles = self.processor.get_plot_data()

        # Nothing to draw while only faulty readings have arrived.
        if not timestamps:
            return

        seconds = (np.array(timestamps) - timestamps[-1]) / 1000.0
        self.curve.setData(seconds, np.array(angles))

        self.pendulum.set_angle(angles[-1])

        # Updates the histogram & live statistics.
        counts, edges = self.processor.get_histogram(bins=self.config.histogram_bins)
        self.hist_item.setData(edges, counts)

        stats = self.processor.calculate_statistics()
        self.stats_label.setText(
            f"Current: {stats['current_angle']:.2f}°     "
            f"Max: {stats['maximum']:.2f}°     "
            f"Min: {stats['minimum']:.2f}°     "
            f"RMS: {stats['rms']:.2f}°"
        )

    def clear_display(
        self
    ) -> None:

        # Resets the plots, pendulum & statistics.
        self.curve.setData([], [])
        self.hist_item.setData([0, 1], [0])
        self.pendulum.set_angle(0.0)
        self.stats_label.setText("Current: -     Max: -     Min: -     RMS: -")

    def handle_sensor_loss(
        self
    ) -> None:

        # Ends every active mode & locks the controls.
        self.sensor_lost = True
        self.stop_logging()
        self.processor.stop_measurement()
        self.processor.stop_calibration()
        self.status_label.setText(
            f"Sensor stopped. Check the connection on {self.sensor.port} and restart."
        )
        self.refresh()

    def closeEvent(
        self,
        a0: Optional[QCloseEvent]
    ) -> None:

        # Stops the timer, log & sensor before the window closes.
        self.timer.stop()
        self.logger.stop_logging()

        if self.sensor.is_alive():
            self.sensor.stop()

        super().closeEvent(a0)