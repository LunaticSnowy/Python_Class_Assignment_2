
import multiprocessing as mp
import time
from datetime import datetime

from sensor_worker import SensorWorker
from processor import DataProcessor
from logger import DataLogger

# Config.
PORT: str = "COM3"
CALIBRATION_SAMPLES: int = 315
LOG_DIR: str = "logs"


def main(
) -> None:
    
    readings = mp.Queue(maxsize=500)

    sensor = SensorWorker(
        out_queue=readings,
        port=PORT
    )

    processor = DataProcessor(
        buffer_size=1000,
        degrees_per_count=0.03
    )

    logger = DataLogger()

    sensor.start()

    try:
        # Calibration.
        print("Starting calibration...")

        processor.start_calibration()

        while len(processor.calibration_samples) < CALIBRATION_SAMPLES:

            processor.process_queue(readings)

            if not sensor.is_alive():
                raise RuntimeError("Sensor worker stopped unexpectedly.")

            time.sleep(0.01)

        processor.set_zero_offset()
        
        processor.stop_calibration()

        print("Calibration complete.")
        print(f"Zero offset: {processor.zero_offset:.2f}")
        print("----------------------")

        # Measuring.
        processor.start_measurement()

        # A unique name per run; so earlier logs are not overwritten.
        logger.start_logging(f"{LOG_DIR}/pendulum_{datetime.now():%Y%m%d_%H%M%S}.csv")

        print("Starting measurement...\n")

        while True:

            processed_readings = processor.process_queue(readings)
            logger.log_readings(processed_readings)

            for reading in processed_readings:

                print(f"Timestamp: {reading.t_ms} ms")
                print(f"Raw ADC:   {reading.raw}")
                print(f"Angle:     {reading.angle:.2f} degrees")
                print(f"Status:    {reading.status}")
                print("----------------------")

            if not sensor.is_alive():
                raise RuntimeError("Sensor worker stopped unexpectedly.")

            time.sleep(0.01)

    except KeyboardInterrupt:
        print("\nStopping measurement...")

    finally:

        # Stops the processor.
        if processor.mode.name == "MEASURING":
            processor.stop_measurement()

        elif processor.mode.name == "CALIBRATING":
            processor.stop_calibration()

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

        readings.close()
        readings.join_thread()


if __name__ == "__main__":

    mp.freeze_support()
    main()