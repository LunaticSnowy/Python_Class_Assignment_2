
"""
Packet: $PEND,<timestamp_ms>,<raw_adc>,<status>*<XOR_CHECKSUM>
A Teensy 4.1 is used over USB CDC.
"""

import multiprocessing as mp
import queue
from enum import IntEnum
from typing import NamedTuple, Optional

import serial

# Config.
PORT: str             = "COM3"
BAUDRATE: int         = 115200
SERIAL_TIMEOUT: float = 0.1

ADC_BITS: int = 12
ADC_MAX: int  = (2 ** ADC_BITS) - 1


class StatusFlag(IntEnum):
    # Must match the StatusFlag enum of the firmware.
    STATUS_OK           = 0
    ADC_ERROR           = 1
    ADC_SATURATION      = 2
    SENSOR_DISCONNECTED = 3
    ACQUISITION_ERROR   = 4
    INITIALIZING        = 5
    UNKNOWN_ERROR       = 255


class Reading(NamedTuple):
    # One validated packet.
    t_ms: int
    raw: int
    status: StatusFlag
    checksum_rx: int
    checksum_calc: int
    frequency: float


def calculate_checksum(
    data: str
) -> int:
    
    # XOR of every character between '$' and '*'.
    checksum = 0
    for char in data:
        checksum ^= ord(char)
    return checksum


def parse_packet(
    line: str
) -> Optional[tuple[int, int, StatusFlag, int, int]]:
    
    # Parses one packet; return None for mangled data & checksum mismatch.
    line = line.strip()
    if not line.startswith("$") or "*" not in line:
        return None

    try:
        payload, separator, checksum_text = line[1:].rpartition("*")
        if not separator or not checksum_text:
            return None

        # Verifies the checksum before the fields are read.
        received_checksum = int(checksum_text, 16)
        calculated_checksum = calculate_checksum(payload)

        if received_checksum != calculated_checksum:
            return None

        # Converts the text fields; invalid values reject the packet.
        fields = payload.split(",")
        if len(fields) != 4 or fields[0] != "PEND":
            return None

        timestamp = int(fields[1])
        raw_adc   = int(fields[2])
        status    = StatusFlag(int(fields[3]))

        if timestamp < 0 or not 0 <= raw_adc <= ADC_MAX:
            return None

        return (
            timestamp,
            raw_adc,
            status,
            received_checksum,
            calculated_checksum,
        )

    except (ValueError, TypeError):
        return None


def parse_line(
    raw: bytes
) -> Optional[Reading]:
    
    # Converts serial bytes to a validated Reading object.
    try:
        line = raw.decode("ascii", errors="ignore")
    except (AttributeError, UnicodeDecodeError):
        return None

    packet = parse_packet(line)
    if packet is None:
        return None

    timestamp, raw_adc, status, checksum_rx, checksum_calc = packet
    return Reading(
        t_ms=timestamp,
        raw=raw_adc,
        status=status,
        checksum_rx=checksum_rx,
        checksum_calc=checksum_calc,
        frequency=0.0,
    )


class SensorWorker(mp.Process):

    # Reads the Teensy serial stream in a child process and enqueues valid readings.
    def __init__(
        self,
        out_queue,
        port: Optional[str] = None,
        baudrate: int = BAUDRATE,
        serial_timeout: float = SERIAL_TIMEOUT
    ):
        
        super().__init__(daemon=True)
        self.out_queue = out_queue
        self.port = port if port is not None else PORT
        self.baudrate = baudrate
        self.serial_timeout = serial_timeout

        # Shared with the child process; used to stop it & count packets.
        self.stop_event = mp.Event()
        self.received_packets = mp.Value("i", 0)
        self.bad_lines = mp.Value("i", 0)
        self.dropped = mp.Value("i", 0)

    def run(
        self
    ) -> None:
        
        # Child process: opens serial, read/parse, enqueue, then cleans up.
        ser = None
        previous_time = None

        try:
            print(f"SensorWorker: connecting to MCU on {self.port}...", flush=True)

            # Opens the port in run(), not __init__. Referenced in the notebook.
            ser = serial.serial_for_url(
                self.port,
                self.baudrate,
                timeout=self.serial_timeout,
            )
            ser.reset_input_buffer()

            print("SensorWorker: connected; waiting for packets.", flush=True)

            while not self.stop_event.is_set():
                raw_line = ser.readline()
                if not raw_line:  # short serial timeout; check stop event again.
                    continue

                reading = parse_line(raw_line)
                if reading is None:
                    with self.bad_lines.get_lock():
                        self.bad_lines.value += 1
                    continue

                # Derives the sample frequency from the MCU timestamps.
                if previous_time is None:
                    frequency = 0.0
                else:
                    delta = reading.t_ms - previous_time
                    frequency = 1000.0 / delta if delta > 0 else 0.0

                previous_time = reading.t_ms
                reading = reading._replace(frequency=frequency)

                with self.received_packets.get_lock():
                    self.received_packets.value += 1

                # Never blocks the acquisition loop when the consumer is behind.
                try:
                    self.out_queue.put_nowait(reading)
                except queue.Full:
                    with self.dropped.get_lock():
                        self.dropped.value += 1

        finally:
            if ser is not None:
                ser.close()

            # Avoids a child hanging while flushing an undrained multiprocessing queue.
            self.out_queue.cancel_join_thread()
            print("SensorWorker: serial port closed; worker stopped.", flush=True)

    def stop(
        self, 
        timeout: float = 2.0
    ) -> bool:
        
        # Sets event, joins, and terminates only as a last resort.
        self.stop_event.set()
        self.join(timeout)

        if self.is_alive():
            self.terminate()
            self.join()
            return False

        return True

    def statistics(
        self
    ) -> dict:
        
        # Snapshot of counters shared with the parent process.
        return {
            "received_packets": self.received_packets.value,
            "invalid_packets": self.bad_lines.value,
            "dropped_packets": self.dropped.value,
        }


def main(
) -> None:
    
    # Standalone debug run: display readings in the parent process.
    ctx = mp.get_context()
    data_queue = ctx.Queue(maxsize=500)
    worker = SensorWorker(data_queue, port=PORT)

    print(f"Starting sensor worker on {PORT}...", flush=True)
    worker.start()
    print("Waiting for valid packets. Press Ctrl+C to stop.\n", flush=True)

    try:
        while True:
            try:
                reading = data_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            print(
                f"Timestamp: {reading.t_ms:8d} ms | "
                f"ADC: {reading.raw:4d} | "
                f"Status: {reading.status.name:20s} | "
                f"Checksum RX: 0x{reading.checksum_rx:02X} | "
                f"Checksum Calc: 0x{reading.checksum_calc:02X} | "
                f"Frequency: {reading.frequency:6.1f} Hz"
            )

    except KeyboardInterrupt:
        print("\nAcquisition stopped by user.")

    finally:
        stopped_politely = worker.stop()
        print(f"\nStopped politely: {stopped_politely}")
        stats = worker.statistics()
        print(f"Received packets: {stats['received_packets']}")
        print(f"Invalid packets:  {stats['invalid_packets']}")
        print(f"Dropped packets:  {stats['dropped_packets']}")
        data_queue.close()


if __name__ == "__main__":
    # Required for multiprocessing with the spawn start method.
    try:
        mp.set_start_method("spawn")
    except RuntimeError:
        # The host may already have selected a start method.
        pass
    main()