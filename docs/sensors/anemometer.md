The anemometer that we currently have is an QS-FS01 adafruit anemometer.
An Arduino Nano reads it and sends one line per reading over USB serial
(CH340 converter, USB id `1a86:7523`).

## Serial port configuration

`log_anm.py`, detection (`beamnode.cli.detect`) and `tests/hardware/check_anemometer.py`
all choose the port the same way:

1. `anemometer.serial_port` in `config.json`, used exactly. Use a stable
   `/dev/serial/by-id/...` path, not `/dev/ttyUSBn`: the `ttyUSBn` numbers follow USB
   enumeration order and can swap after a reboot or replug, for example with the
   Victron VE.Direct cable (`0403:6015`) also attached.
2. If `serial_port` is unset, empty, `"auto"`, or the old default `/dev/ttyUSB1`, the single
   attached port with USB id `1a86:7523`. The old default logs a warning.
3. Otherwise, the logger exits with an error that lists every serial port it saw, and
   detection marks the anemometer as not detected. It never guesses a port.

`anemometer.baud_rate` sets the baud rate (default `9600`, matching the sketch below).

```json
"anemometer": {
  "serial_port": "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0",
  "baud_rate": 9600
}
```

Detection only reports the anemometer present when the configured port is actually
attached; a by-id path disappears while its adapter is unplugged.

Find the by-id path on the Pi with `ls -l /dev/serial/by-id/`. If two CH340 devices are
attached, auto-selection is ambiguous and `serial_port` must be set.

`log_anm.py` exit codes: `0` finished; `1` config unreadable or no single anemometer
port found; `2` data arrived but no line was a valid anemometer reading (usually the wrong
device). The scheduler logs any non-zero exit as an error.

To watch the raw lines: `python tests/hardware/check_anemometer.py [--port PATH]`.

## Arduino sketch

This is the sketch script for the arduino hooked up to the anemometer.
You will need the Arduino IDE to use this script to put onto the arduino if any changes are made.

// qs_fs01_Nano_v3_serial.ino
// Reads QS-FS01 analog output and prints to Serial.

const int ADC_PIN = A0;         // ADC1 pin (input only)
const float VREF = 5.0;         // Nano v3 ADC reference (approx)
const int ADC_MAX = 1023;       // 10-bit ADC

float runningTotal = 0.0;
unsigned long readingCount = 0;

void setup() {
  Serial.begin(9600);
  //int value = analogRead(A0);     // 0..4095
  delay(200);
  Serial.println("QS-FS01 Nano reader (0.4-2.0V) starting...");
}

void loop() {
  int raw = analogRead(ADC_PIN);
  float v = (raw / (float)ADC_MAX) * VREF;

  // QS-FS01 0.4-2.0V variant (common): map 0.4..2.0V to 0..32.4 m/s
  float wind_mph = 0;
  if (v > 0.45) {
    wind_mph = ((v - 0.4) / 1.6) * 32.4 * 2.237;
  }

  runningTotal += wind_mph;
  readingCount++;
  float avg_mph = runningTotal / readingCount;

  Serial.print("raw=");
  Serial.print(raw);
  Serial.print(" V=");
  Serial.print(v, 3);
  Serial.print(" wind_mph=");
  Serial.print(wind_mph, 2);
  Serial.print(" avg_mph=");
  Serial.print(avg_mph, 2);
  Serial.print(" over ");
  Serial.print(readingCount);
  Serial.println(" readings");

  delay(5000);
}
