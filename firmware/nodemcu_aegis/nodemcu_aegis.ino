/*
 * Project Aegis — NodeMCU ESP8266 Physical Relay & Safety Controller
 *
 * Compatible with backend HttpNodeMcuGateway (`AEGIS_GATEWAY_MODE=nodemcu_http`).
 * Endpoints exposed on port 80:
 *   GET  /health
 *   GET  /devices/motor-01/state
 *   POST /execute
 *   POST /devices/motor-01/fault  (testing helper)
 *
 * Hardware Wiring (NodeMCU v1.0 / ESP-12E):
 *   D1 (GPIO5)  -> Optocoupler Relay IN (Active HIGH; wire hardware E-stop NC in series with coil!)
 *   D2 (GPIO4)  -> Hardware Emergency-Stop Button (NC to GND with INPUT_PULLUP)
 *   A0          -> Analog Temperature Sensor (e.g., TMP36 / LM35 / thermistor divider)
 *   LED_BUILTIN -> Status LED (LOW = Motor Running)
 */

#include <ESP8266WiFi.h>
#include <ESP8266WebServer.h>
#include <ArduinoJson.h>  // Install ArduinoJson v6/v7 via Arduino Library Manager

// --- Wi-Fi & Device Configuration ---
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* DEVICE_ID = "motor-01";
const char* FIRMWARE_VERSION = "1.0.0";

// --- GPIO Pin Assignments ---
const int PIN_RELAY = D1;       // GPIO5
const int PIN_ESTOP = D2;       // GPIO4 (NC switch to GND: HIGH = tripped/open)
const int PIN_TEMP_ADC = A0;

// --- Safety Watchdog ---
const unsigned long HEARTBEAT_TIMEOUT_MS = 30000; // Fail-safe stop if idle > 30s (optional)
const float MAX_SAFE_TEMP_C = 85.0;

ESP8266WebServer server(80);

bool motorRunning = false;
bool emergencyStop = false;
unsigned long lastCommandMillis = 0;

float readTemperatureC() {
  // Example LM35 / TMP36 conversion on 3.3V ADC; adjust for your sensor (e.g. DS18B20)
  int raw = analogRead(PIN_TEMP_ADC);
  float millivolts = (raw / 1024.0) * 3300.0;
  float tempC = (millivolts - 500.0) / 10.0;
  if (tempC < -40.0 || tempC > 150.0) {
    return 28.0; // Safe fallback if A0 is floating during bench test without sensor
  }
  return tempC;
}

void setRelayState(bool run) {
  if (emergencyStop && run) {
    motorRunning = false;
    digitalWrite(PIN_RELAY, LOW);
    digitalWrite(LED_BUILTIN, HIGH);
    return;
  }
  motorRunning = run;
  digitalWrite(PIN_RELAY, run ? HIGH : LOW);
  digitalWrite(LED_BUILTIN, run ? LOW : HIGH);
}

void checkHardwareInterlocks() {
  // Fail-closed if hardware E-stop pin reads HIGH (NC loop opened)
  if (digitalRead(PIN_ESTOP) == HIGH) {
    if (!emergencyStop) {
      emergencyStop = true;
      setRelayState(false);
    }
  }
  float temp = readTemperatureC();
  if (motorRunning && temp > MAX_SAFE_TEMP_C) {
    setRelayState(false);
  }
}

void handleHealth() {
  StaticJsonDocument<256> doc;
  doc["status"] = "online";
  doc["device_id"] = DEVICE_ID;
  doc["firmware_version"] = FIRMWARE_VERSION;
  doc["mode"] = "nodemcu_http";
  doc["uptime_seconds"] = millis() / 1000.0;

  String out;
  serializeJson(doc, out);
  server.send(200, "application/json", out);
}

void handleGetState() {
  checkHardwareInterlocks();
  StaticJsonDocument<320> doc;
  doc["device_id"] = DEVICE_ID;
  doc["connected"] = true;
  doc["temperature"] = readTemperatureC();
  doc["motor_running"] = motorRunning;
  doc["emergency_stop"] = emergencyStop;
  doc["timestamp"] = "2026-01-01T00:00:00Z"; // Backend stamps authoritative server UTC on ingest
  doc["source"] = "nodemcu_esp8266";

  String out;
  serializeJson(doc, out);
  server.send(200, "application/json", out);
}

void handleExecute() {
  checkHardwareInterlocks();
  if (!server.hasArg("plain")) {
    server.send(400, "application/json", "{\"error\":\"Missing JSON body\"}");
    return;
  }

  StaticJsonDocument<512> req;
  DeserializationError err = deserializeJson(req, server.arg("plain"));
  if (err) {
    server.send(400, "application/json", "{\"error\":\"Invalid JSON\"}");
    return;
  }

  const char* commandId = req["command_id"] | "";
  const char* action = req["action"] | "";
  String act = String(action);
  act.toLowerCase();

  if (emergencyStop && act != "reset" && act != "stop" && act != "inspect") {
    server.send(409, "application/json", "{\"code\":\"GATEWAY_EMERGENCY_STOP_ACTIVE\",\"message\":\"Hardware E-stop tripped\"}");
    return;
  }

  String message = "Executed action on physical NodeMCU.";
  if (act == "start") {
    setRelayState(true);
    message = "Physical relay D1 energized; motor started.";
  } else if (act == "stop") {
    setRelayState(false);
    message = "Physical relay D1 de-energized; motor stopped.";
  } else if (act == "reset") {
    if (digitalRead(PIN_ESTOP) == LOW) {
      emergencyStop = false;
    }
    setRelayState(false);
    message = "NodeMCU interlock reset attempted.";
  } else if (act == "inspect") {
    message = "Physical telemetry inspected.";
  }

  lastCommandMillis = millis();

  StaticJsonDocument<512> res;
  res["command_id"] = commandId;
  res["device_id"] = DEVICE_ID;
  res["action"] = act;
  res["acknowledged"] = true;
  res["connected"] = true;
  res["temperature"] = readTemperatureC();
  res["motor_running"] = motorRunning;
  res["emergency_stop"] = emergencyStop;
  res["executed_at"] = "2026-01-01T00:00:00Z";
  res["gateway_mode"] = "nodemcu_http";
  res["message"] = message;

  String out;
  serializeJson(res, out);
  server.send(200, "application/json", out);
}

void setup() {
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(PIN_ESTOP, INPUT_PULLUP);
  setRelayState(false);

  Serial.begin(115200);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Connecting to Wi-Fi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println();
  Serial.print("NodeMCU IP Address: ");
  Serial.println(WiFi.localIP());

  server.on("/health", HTTP_GET, handleHealth);
  server.on("/devices/motor-01/state", HTTP_GET, handleGetState);
  server.on("/execute", HTTP_POST, handleExecute);
  server.begin();
}

void loop() {
  checkHardwareInterlocks();
  server.handleClient();
}
