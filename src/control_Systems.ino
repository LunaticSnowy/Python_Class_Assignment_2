
/*
  This is written for a Teensy 4.1.
  Uses USB CDC to transmit over the USB cable.
  Input for the "Pendulum Dashboard" assignment.
*/

#include <math.h>

constexpr unsigned long TX_FREQUENCY_HZ  = 100;
constexpr unsigned long TX_INTERVAL_US   = (1000000UL / TX_FREQUENCY_HZ);
unsigned  long          lastTransmission = 0;

// Internal states of the firmware.
enum class SystemState : uint8_t
{
    INITIALIZING,
    RUNNING,
    ERROR
};

SystemState systemState = SystemState::INITIALIZING;

// Used in every packet; must match StatusFlag in sensor_worker.py.
enum class StatusFlag : uint8_t
{
    STATUS_OK               = 0,
    ADC_ERROR               = 1,
    ADC_SATURATION          = 2,
    SENSOR_DISCONNECTED     = 3,
    ACQUISITION_ERROR       = 4,
    INITIALIZING            = 5,
    UNKNOWN_ERROR           = 255
};

StatusFlag currentStatus = StatusFlag::INITIALIZING;

// Simulated 12b ADC.
constexpr uint16_t ADC_BITS = 12;
constexpr uint16_t ADC_MAX  = (1U << ADC_BITS) - 1;
uint16_t lastRawADC = 0;

// Simulated ADC value.
uint16_t getRawADCValue(void)
{
    // Currently a sine wave to simulate oscillation.
    static uint32_t counter = 0;
    counter++;

    float value = 2048.0f +
                  1000.0f * sinf(counter * 0.02f);

    return (uint16_t)value;
}

bool acquireRawADCValue(uint16_t &rawADC)
{
    rawADC = getRawADCValue();

    // Validate ADC range.
    if (rawADC > ADC_MAX)
        return false;

    return true;
}

// Calculate 8b XOR checksum.
uint8_t calculateChecksum(const char *data)
{
    uint8_t checksum = 0;

    while (*data)
    {
        checksum ^= (uint8_t)*data;
        data++;
    }

    return checksum;
}

// Transmit packet.
void sendPacket(uint32_t timestamp,
                uint16_t rawADC,
                StatusFlag statusFlag)
{
    char payload[64];

    // Construct packet payload (without $ and *checksum).
    snprintf(payload, sizeof(payload),
             "PEND,%lu,%u,%u",
             (unsigned long)timestamp,
             rawADC,
             static_cast<uint8_t>(statusFlag));

    uint8_t checksum = calculateChecksum(payload);

    // Construct final packet.
    Serial.print('$');
    Serial.print(payload);
    Serial.print('*');

    // Always two hex digits.
    if (checksum < 0x10)
        Serial.print('0');

    Serial.println(checksum, HEX);
}

// Starts USB CDC.
void setup(void)
{
    Serial.begin(115200);
}

void loop(void)
{
    // Sends at a fixed 100 Hz without blocking.
    unsigned long currentTime = micros();

    if ((uint32_t)(currentTime - lastTransmission) >= TX_INTERVAL_US)
    {
        lastTransmission += TX_INTERVAL_US;
        uint32_t timestamp_ms = millis();

        // Iterate through system FSM.
        switch (systemState)
        {
            case SystemState::INITIALIZING:
            {
                // Reports INITIALIZING in the first packet.
                currentStatus = StatusFlag::INITIALIZING;

                // Initialization complete.
                systemState = SystemState::RUNNING;

                break;
            }

            case SystemState::RUNNING:
            {
                // Acquire ADC value.
                if (!acquireRawADCValue(lastRawADC))
                {
                    currentStatus = StatusFlag::ACQUISITION_ERROR;
                    systemState = SystemState::ERROR;

                    break;
                }

                // Check ADC saturation.
                if (lastRawADC >= ADC_MAX)
                {
                    currentStatus = StatusFlag::ADC_SATURATION;
                    systemState = SystemState::ERROR;

                    break;
                }

                currentStatus = StatusFlag::STATUS_OK;

                break;
            }

            case SystemState::ERROR:
            {
                /* 
                Error state is latched.
                Communication remains active for diagnostics.
                */
                break;
            }

            default:
            {
                currentStatus = StatusFlag::UNKNOWN_ERROR;
                systemState = SystemState::ERROR;

                break;
            }
        }

        sendPacket(timestamp_ms, lastRawADC, currentStatus);
    }
}