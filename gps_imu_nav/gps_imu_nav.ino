/*
 * Arduino Uno + u-blox NEO-M8N GPS + Bosch BNO055 IMU
 * ---------------------------------------------------
 * Outputs over Serial (115200 baud):
 *   - Magnetometer reading (uT, x/y/z) and magnetic heading (deg from North)
 *   - Roll (rotation about the Y axis) and pitch (rotation about the X axis)
 *   - Current GPS location (lat / lon / alt / sats)
 *
 * ---------------------------------------------------------------------------
 * WIRING
 * ---------------------------------------------------------------------------
 * NEO-M8N GPS (UART, via SoftwareSerial):
 *   VCC  -> 5V
 *   GND  -> GND
 *   TXD  -> D4  (Arduino RX  <- GPS TX)
 *   RXD  -> D3  (Arduino TX  -> GPS RX)
 *   PPS  -> D2  (optional, 1 pulse-per-second; not required for this sketch)
 *
 * BNO055 IMU (I2C):
 *   VIN      -> 5V        (or 3.3V; Adafruit boards have a regulator)
 *   GND      -> GND
 *   SCL/RX   -> A5        (Uno hardware I2C clock)
 *   SDA/TX   -> A4        (Uno hardware I2C data)
 *   ADC      -> GND       (I2C address select: GND = 0x28, 3V3 = 0x29)
 *   INT      -> not connected (data-ready interrupt, unused here)
 *   BOOT     -> not connected (bootloader pin, leave floating/high)
 *   RES      -> not connected (or tie to a digital pin for hard reset)
 *
 * NOTE: The BNO055 pins labelled SCL/RX and SDA/TX support BOTH I2C and UART.
 *       Leave the PS1/PS0 mode pins at their default (low) so the chip stays
 *       in I2C mode. We use the I2C functions of those pins (A5/A4).
 *
 * ---------------------------------------------------------------------------
 * LIBRARIES (install via Library Manager)
 * ---------------------------------------------------------------------------
 *   - TinyGPSPlus            by Mikal Hart
 *   - Adafruit BNO055        by Adafruit
 *   - Adafruit Unified Sensor (dependency of BNO055)
 * ---------------------------------------------------------------------------
 */

#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BNO055.h>
#include <SoftwareSerial.h>
#include <TinyGPSPlus.h>

// ---------- GPS ----------
static const uint8_t GPS_RX_PIN = 4;   // Arduino receives on D4  (wire to GPS TXD)
static const uint8_t GPS_TX_PIN = 3;   // Arduino transmits on D3 (wire to GPS RXD)
static const uint8_t PPS_PIN    = 2;   // optional pulse-per-second input
static const uint32_t GPS_BAUD  = 9600;

SoftwareSerial gpsSerial(GPS_RX_PIN, GPS_TX_PIN);
TinyGPSPlus gps;

// ---------- IMU ----------
// 0x28 when ADC pin is tied to GND, 0x29 when tied to 3.3V
Adafruit_BNO055 bno = Adafruit_BNO055(55, 0x28, &Wire);

// ---------- timing ----------
static const uint32_t PRINT_INTERVAL_MS = 200;  // 5 Hz output
uint32_t lastPrint = 0;

void setup() {
  Serial.begin(115200);
  while (!Serial) { /* wait for native USB boards; harmless on Uno */ }

  pinMode(PPS_PIN, INPUT);

  gpsSerial.begin(GPS_BAUD);

  Serial.println(F("Initializing BNO055..."));
  if (!bno.begin()) {
    Serial.println(F("ERROR: BNO055 not detected. Check wiring / I2C address."));
    while (1) { delay(10); }
  }

  // Use the on-board sensor fusion. NDOF gives an absolute orientation that
  // is referenced to magnetic North (accel + gyro + magnetometer fused).
  bno.setMode(OPERATION_MODE_NDOF);
  delay(50);
  bno.setExtCrystalUse(true);

  Serial.println(F("Ready. Output: mag, heading, roll/pitch, GPS."));
  Serial.println();
}

void loop() {
  // Continuously feed the GPS parser with any available bytes.
  while (gpsSerial.available() > 0) {
    gps.encode(gpsSerial.read());
  }

  if (millis() - lastPrint >= PRINT_INTERVAL_MS) {
    lastPrint = millis();
    printReport();
  }
}

void printReport() {
  // ---- Orientation (Euler) ----
  // From the BNO055 fusion output:
  //   orientation.x = heading / yaw (deg, 0 = magnetic North)
  //   orientation.y = roll  (rotation about the Y axis, deg)
  //   orientation.z = pitch (rotation about the X axis, deg)
  sensors_event_t orientationData;
  bno.getEvent(&orientationData, Adafruit_BNO055::VECTOR_EULER);
  float heading = orientationData.orientation.x;   // deg, 0 = magnetic North
  // Board faces the opposite direction to how it's mounted, so rotate the
  // compass reading by 180 degrees (wrap back into 0..360).
  heading = fmod(heading + 180.0, 360.0);
  float roll    = orientationData.orientation.y;   // deg, about Y axis
  float pitch   = orientationData.orientation.z;   // deg, about X axis

  // ---- Magnetometer (uT) ----
  sensors_event_t magData;
  bno.getEvent(&magData, Adafruit_BNO055::VECTOR_MAGNETOMETER);
  float mx = magData.magnetic.x;
  float my = magData.magnetic.y;
  float mz = magData.magnetic.z;

  // ---- GPS fields (0 / defaults until a fix is acquired) ----
  uint8_t fix  = gps.location.isValid() ? 1 : 0;
  double  lat  = gps.location.isValid() ? gps.location.lat()      : 0.0;
  double  lon  = gps.location.isValid() ? gps.location.lng()      : 0.0;
  double  alt  = gps.altitude.isValid() ? gps.altitude.meters()   : 0.0;
  uint8_t sats = gps.satellites.isValid() ? gps.satellites.value(): 0;
  double  hdop = gps.hdop.isValid()      ? gps.hdop.hdop()         : 99.99;

  // ---- Emit one compact CSV line, no labels, newline-terminated ----
  // Schema (fixed order, comma-separated):
  //   mx,my,mz,heading,roll,pitch,fix,lat,lon,alt,sats,hdop
  //   mag [uT] x2dp | heading/roll/pitch [deg] x1dp | fix 0|1
  //   lat/lon [deg] x6dp | alt [m] x1dp | sats int | hdop x2dp
  Serial.print(mx, 2);      Serial.print(',');
  Serial.print(my, 2);      Serial.print(',');
  Serial.print(mz, 2);      Serial.print(',');
  Serial.print(heading, 1); Serial.print(',');
  Serial.print(roll, 1);    Serial.print(',');
  Serial.print(pitch, 1);   Serial.print(',');
  Serial.print(fix);        Serial.print(',');
  Serial.print(lat, 6);     Serial.print(',');
  Serial.print(lon, 6);     Serial.print(',');
  Serial.print(alt, 1);     Serial.print(',');
  Serial.print(sats);       Serial.print(',');
  Serial.print(hdop, 2);
  Serial.print('\n');
}
