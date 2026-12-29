
import multiprocessing as mp
import queue

from sensor_worker import SensorWorker

def main(
):
    readings = mp.Queue(maxsize=500)

    sensor = SensorWorker(
        out_queue=readings,
        port="COM3"
    )

    sensor.start()

    try:
        while True:
            try:
                reading = readings.get(timeout=0.5)

                print(f"Timestamp: {reading.t_ms} ms")
                print(f"Raw ADC:   {reading.raw}")
                print(f"Status:    {reading.status}")
                print("----------------------")

            except queue.Empty:
                continue

    except KeyboardInterrupt:
        print("Stopping sensor...")

    finally:
        sensor.stop()

        print("Worker statistics:")
        print(sensor.statistics())


if __name__ == "__main__":
    mp.freeze_support()
    main()