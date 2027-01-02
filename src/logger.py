
import csv
from pathlib import Path
from typing import Optional, TextIO

from processor import ProcessedReading


class DataLogger:

    # Writes processed measurement readings to a .csv file.
    def __init__(
        self
    ):

        self.path: Optional[Path] = None
        self.is_logging = False
        self.logged_samples = 0

        self.csv_file: Optional[TextIO] = None
        self.csv_writer = None

    def start_logging(
        self,
        path: str
    ) -> bool:

        # An active log must be stopped before a new one is started.
        if self.is_logging:
            return False

        file_path = Path(path)

        if file_path.suffix.lower() != ".csv":
            raise ValueError("path must end in .csv.")

        # Creates the log folder when it does not exist yet.
        file_path.parent.mkdir(parents=True, exist_ok=True)

        # Opens the file & writes the header row.
        self.csv_file = file_path.open("w", newline="", encoding="utf-8")
        self.csv_writer = csv.writer(self.csv_file)
        self.csv_writer.writerow(ProcessedReading._fields)

        self.path = file_path
        self.is_logging = True
        self.logged_samples = 0
        return True

    def log_readings(
        self,
        readings: list[ProcessedReading]
    ) -> bool:

        # Nothing is written when no log is active.
        if self.csv_file is None or self.csv_writer is None:
            return False

        self.csv_writer.writerows(readings)

        # Limits data loss if the program stops unexpectedly.
        self.csv_file.flush()

        self.logged_samples += len(readings)
        return True

    def stop_logging(
        self
    ) -> bool:

        if self.csv_file is None:
            return False

        # Closes the file & resets the logger state.
        self.csv_file.close()
        self.csv_file = None
        self.csv_writer = None

        self.is_logging = False
        return True

    def statistics(
        self
    ) -> dict:

        # Snapshot of the current or last log.
        return {
            "logged_samples": self.logged_samples,
            "log_file": str(self.path) if self.path is not None else None,
        }