# Pendulum Dashboard

A real time dashboard for a pendulum. A Teensy sends readings over serial at 100 Hz and a PyQt6 application calibrates, plots and logs them.

## Running it

1. Upload `control_Systems.ino` to the Teensy.
2. Install the packages: `pip install -r requirements.txt`
3. Set `PORT` in `src\main.py` to the port of the board.
4. Run `python src\main.py`.

In the dashboard: **Start calibration**, **Set zero offset**, **Stop calibration**, **Start measuring** and then **Start logging**.

## Architecture

```
                            Teensy
                               |
                               | USB serial
                               v
         sensor.start() +--------------+              +------------+
        +-------------->| SensorWorker |--- enqueue ->| data_queue |
        |               +--------------+              +------------+
        |                                                   |
main.py +                                                   | 
        |                                                   | drain
        |                                                   v
        |                                           +---------------+           +------------+     Main Process:
        |                                           | DataProcessor |-readings->| MainWindow |--+--> DataLogger --> .csv
        |                                           +---------------+           +------------+  |
        |  app.exec()                                                                 ^         +--> plots & statistics
        +-----------------------------------------------------------------------------+         |
                                                                                                +--> PendulumWidget
```

`main.py` creates the queue and the objects, starts `SensorWorker` as a child process and then runs the `MainWindow`. The serial port is read in that child process, so waiting for data never freezes the `MainWindow`.

The arrows show where the readings go. A timer in `MainWindow` calls `DataProcessor` about every 33 ms, which takes the waiting readings from the queue and returns the measured ones. `MainWindow` then sends them on: to the log while logging is enabled, to the plots and to the pendulum. During calibration the processor keeps the samples themself.

Only control signals go the other way: on closing, the main process sets a stop event that ends `SensorWorker`.

## Files

| File | Responsibility |
|---|---|
| `src/main.py` | Holds configuration, creates the objects and starts the application. |
| `src/sensor_worker.py` | `SensorWorker` reads the serial port, parses each packet and puts it on the queue. |
| `src/processor.py` | `DataProcessor` manages the modes, calibration, angle conversion, buffers and statistics. |
| `src/logger.py` | `DataLogger` writes readings to a `.csv` file. |
| `src/gui/main_window.py` | `MainWindow` shows the plots, statistics and buttons. |
| `src/gui/pendulum_view.py` | `PendulumWidget` draws the pendulum. |

## Modes

The application is always in one of three modes: `IDLE`, `CALIBRATING` or `MEASURING`. Measuring is only possible after a calibration, and calibrating and measuring can never happen at the same time. The buttons that are not allowed in a mode are locked.

## Data packet

```
$PEND,<timestamp_ms>,<raw_adc>,<status>*<checksum>
```

The checksum is the XOR of all characters between `$` and `*`. Invalid packets are counted and thrown away.

A status other than `0` is a sensor fault. It is shown on the dashboard and logged without an angle and it is not used for plots, statistics or calibration.

## Output

- `logs/pendulum_<date>_<time>.csv` with the columns `t_ms`, `raw`, `angle` and `status`.
- `calibration.json`, written by **Save calibration**. It is a record only and is not loaded at startup.