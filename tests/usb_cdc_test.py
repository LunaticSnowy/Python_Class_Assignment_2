
import serial
from enum import IntEnum

# Serial configuration.
PORT:     str = "COM3"
BAUDRATE: int = 115200

class StatusFlag(IntEnum):
    STATUS_OK           = 0
    ADC_ERROR           = 1
    ADC_SATURATION      = 2
    SENSOR_DISCONNECTED = 3
    ACQUISITION_ERROR   = 4
    INITIALIZING        = 5
    UNKNOWN_ERROR       = 255


# Calculate 8b XOR checksum.
def calculate_checksum(
    data: str
) -> int:

    checksum = 0

    for char in data:
        checksum ^= ord(char)

    return checksum


# Parse and validate packet.
def parse_packet(
    line: str
) -> None | tuple[int, int, StatusFlag, int, int]:

    line = line.strip()

    if not line.startswith("$"):
        return None

    try:
        payload, received_checksum = line[1:].split("*")

        received_checksum   = int(received_checksum, 16)
        calculated_checksum = calculate_checksum(payload)

        fields = payload.split(",")

        if len(fields) != 4 or fields[0] != "PEND":
            return None

        timestamp = int(fields[1])
        raw_adc   = int(fields[2])
        status    = StatusFlag(int(fields[3]))

        return (
            timestamp,
            raw_adc,
            status,
            received_checksum,
            calculated_checksum
        )

    except (ValueError, TypeError):
        return None


# Acquisition test.
def main(
) -> None:

    print(f"Connecting to MCU on {PORT}...")

    with serial.Serial(PORT, BAUDRATE, timeout=1) as ser:

        print("Connected!")
        print("Waiting for packets...\n")

        previous_time    = None
        received_packets = 0
        invalid_packets  = 0

        try:
            while True:

                line = ser.readline().decode(
                    "ascii", errors="ignore"
                )

                if not line:
                    continue

                packet = parse_packet(line)

                if packet is None:
                    invalid_packets += 1
                    print(f"INVALID PACKET: {line.strip()}")
                    continue

                (
                    timestamp,
                    raw_adc,
                    status,
                    received_checksum,
                    calculated_checksum
                ) = packet

                received_packets += 1

                # Calculate received frequency.
                if previous_time is not None:

                    delta = timestamp - previous_time

                    if delta > 0:
                        frequency = 1000.0 / delta
                    else:
                        frequency = 0.0

                else:
                    frequency = 0.0

                previous_time = timestamp

                print(
                    f"Timestamp: {timestamp:8d} ms | "
                    f"ADC: {raw_adc:4d} | "
                    f"Status: {status.name:20s} | "
                    f"Checksum RX: 0x{received_checksum:02X} | "
                    f"Checksum Calc: 0x{calculated_checksum:02X} | "
                    f"Frequency: {frequency:6.1f} Hz"
                )

        except KeyboardInterrupt:

            print("\nAcquisition stopped.")

            print(f"Received packets: {received_packets}")
            print(f"Invalid packets:  {invalid_packets}")


if __name__ == "__main__":
    main()
