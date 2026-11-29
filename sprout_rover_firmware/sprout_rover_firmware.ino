#include <WiFi.h>
#include <WebServer.h>
#include <ESPmDNS.h>

#if __has_include("secrets.h")
  #include "secrets.h"
#else
  #include "secrets.example.h"
#endif

WebServer server(80);

// --- L298N Motor Pins ---
const int ENA = 14, IN1 = 27, IN2 = 26;
const int ENB = 32, IN3 = 25, IN4 = 33;
int motorSpeed = 200;
char currentDirection = 'S';

// --- Sensor Pins (NO PIR SENSOR) ---
const int MOISTURE_PIN = 34; // 2-Pin Moisture Probe
const int LDR_4PIN_1   = 35; // 4-Pin LDR #1 AO (Left)
const int LDR_4PIN_2   = 36; // 4-Pin LDR #2 AO (Right - SVP / GPIO 36)
const int LDR_3PIN_1   = 19; // 3-Pin LDR #1 DO (Left)
const int LDR_3PIN_2   = 21; // 3-Pin LDR #2 DO (Right)
const int TRIG_PIN     = 5;  // HC-SR04 TRIG (P5)
const int ECHO_PIN     = 18; // HC-SR04 ECHO (P18 - Requires voltage divider to 3.3V)

// --- Watchdog Safety Timer ---
const unsigned long CMD_TIMEOUT_MS = 1200;
unsigned long lastCmdTime = 0;
bool motorsActive = false;
String stopReason = "init";
String wifiMode = "STA";

// Single ultrasonic ping with 15ms timeout (~250cm max)
float singlePingCM() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  long duration = pulseIn(ECHO_PIN, HIGH, 15000);
  if (duration == 0) return -1.0;
  return (duration * 0.0343) / 2.0;
}

// Median-of-3 filter to eliminate sonar spikes
float readFilteredDistanceCM() {
  float a = singlePingCM();
  delayMicroseconds(500);
  float b = singlePingCM();
  delayMicroseconds(500);
  float c = singlePingCM();

  if (a < 0 && b < 0) return c;
  if (a < 0 && c < 0) return b;
  if (b < 0 && c < 0) return a;

  if ((a >= b && a <= c) || (a >= c && a <= b)) return a;
  if ((b >= a && b <= c) || (b >= c && b <= a)) return b;
  return c;
}

void moveForward(int s)  { digitalWrite(IN1, HIGH); digitalWrite(IN2, LOW);  digitalWrite(IN3, HIGH); digitalWrite(IN4, LOW);  ledcWrite(ENA, s); ledcWrite(ENB, s); }
void moveBackward(int s) { digitalWrite(IN1, LOW);  digitalWrite(IN2, HIGH); digitalWrite(IN3, LOW);  digitalWrite(IN4, HIGH); ledcWrite(ENA, s); ledcWrite(ENB, s); }
void turnLeft(int s)     { digitalWrite(IN1, LOW);  digitalWrite(IN2, HIGH); digitalWrite(IN3, HIGH); digitalWrite(IN4, LOW);  ledcWrite(ENA, s); ledcWrite(ENB, s); }
void turnRight(int s)    { digitalWrite(IN1, HIGH); digitalWrite(IN2, LOW);  digitalWrite(IN3, LOW);  digitalWrite(IN4, HIGH); ledcWrite(ENA, s); ledcWrite(ENB, s); }
void stopMotors()        { digitalWrite(IN1, LOW);  digitalWrite(IN2, LOW);  digitalWrite(IN3, LOW);  digitalWrite(IN4, LOW);  ledcWrite(ENA, 0); ledcWrite(ENB, 0); }

const char index_html[] PROGMEM = R"=====(
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
  <title>SPROUT Rover Firmware UI</title>
  <style>
    :root { --bg: #0b1120; --card: #1e293b; --border: #334155; --accent: #facc15; --blue: #38bdf8; --ok: #22c55e; --danger: #ef4444; }
    * { box-sizing: border-box; }
    body { font-family: system-ui, sans-serif; background: var(--bg); color: #f8fafc; margin: 0; padding: 14px; }
    header { display: flex; justify-content: space-between; align-items: center; max-width: 480px; margin: 0 auto 14px; border-bottom: 1px solid var(--border); padding-bottom: 8px; }
    h1 { font-size: 18px; margin: 0; color: var(--blue); }
    .grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; max-width: 480px; margin: 0 auto 16px; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
    .wide { grid-column: span 2; }
    .title { font-size: 11px; color: #94a3b8; text-transform: uppercase; font-weight: 700; display: flex; justify-content: space-between; }
    .reading { font-size: 24px; font-weight: 800; margin: 8px 0 4px; font-family: monospace; color: var(--accent); }
    .controls { max-width: 480px; margin: 0 auto; background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 14px; }
    .dpad { display: grid; grid-template-columns: repeat(3, 84px); gap: 10px; justify-content: center; }
    button { height: 72px; font-size: 16px; font-weight: 700; border: none; border-radius: 12px; background: #334155; color: #fff; }
    button:active { background: var(--blue); color: #0f172a; }
    .stop { background: var(--danger); }
  </style>
</head>
<body>
  <header>
    <h1>SPROUT ROVER EMBEDDED UI</h1>
    <span style="color:#22c55e;">ONLINE</span>
  </header>
  <div class="grid">
    <div class="card wide">
      <div class="title"><span>Ultrasonic Sonar</span><span>P5/P18</span></div>
      <div class="reading" id="dist">-- cm</div>
    </div>
    <div class="card wide">
      <div class="title"><span>Moisture Probe</span><span>P34</span></div>
      <div class="reading" id="moist">--</div>
    </div>
    <div class="card">
      <div class="title"><span>LDR Left</span><span>P35</span></div>
      <div class="reading" id="a1">--</div>
    </div>
    <div class="card">
      <div class="title"><span>LDR Right</span><span>P36</span></div>
      <div class="reading" id="a2">--</div>
    </div>
  </div>
  <div class="controls">
    <div class="dpad">
      <div></div><button onmousedown="send('F')" onmouseup="send('S')">FWD</button><div></div>
      <button onmousedown="send('L')" onmouseup="send('S')">LEFT</button>
      <button class="stop" onclick="send('S')">STOP</button>
      <button onmousedown="send('R')" onmouseup="send('S')">RIGHT</button>
      <div></div><button onmousedown="send('B')" onmouseup="send('S')">REV</button><div></div>
    </div>
  </div>
  <script>
    function send(d) { fetch('/move?dir=' + d); }
    setInterval(() => {
      fetch('/sensors').then(r => r.json()).then(d => {
        document.getElementById('dist').innerText = d.dist >= 0 ? d.dist.toFixed(1) + ' cm' : 'NO ECHO';
        document.getElementById('moist').innerText = d.moist;
        document.getElementById('a1').innerText = d.a1;
        document.getElementById('a2').innerText = d.a2;
      }).catch(()=>{});
    }, 200);
  </script>
</body>
</html>
)=====";

void setup() {
  Serial.begin(115200);
  Serial.println("\n[SPROUT] Initializing 4WD Rover Firmware...");

  // Motor direction pins
  pinMode(IN1, OUTPUT); pinMode(IN2, OUTPUT);
  pinMode(IN3, OUTPUT); pinMode(IN4, OUTPUT);

  // Attach PWM channels (1000 Hz, 8-bit resolution)
  ledcAttach(ENA, 1000, 8);
  ledcAttach(ENB, 1000, 8);
  stopMotors();

  // Sensors setup (NO PIR)
  pinMode(LDR_3PIN_1, INPUT);
  pinMode(LDR_3PIN_2, INPUT);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);

  // 1. Attempt Wi-Fi Station connection (10-second timeout)
  WiFi.mode(WIFI_STA);
  WiFi.begin(STA_SSID, STA_PASS);
  Serial.printf("[Wi-Fi] Connecting to STA: %s ", STA_SSID);

  unsigned long startAttempt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startAttempt < 10000) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    wifiMode = "STA";
    Serial.printf("\n[Wi-Fi] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
  } else {
    // 2. Fall back to standalone SoftAP
    WiFi.disconnect();
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASS);
    wifiMode = "SoftAP";
    Serial.printf("\n[Wi-Fi] Fallback to SoftAP: %s (192.168.4.1)\n", AP_SSID);
  }

  // Setup mDNS responder
  if (MDNS.begin("sprout-rover")) {
    MDNS.addService("http", "tcp", 80);
    Serial.println("[mDNS] Responder started: http://sprout-rover.local");
  }

  // HTTP Routes
  server.on("/", []() {
    server.send(200, "text/html", index_html);
  });

  server.on("/info", []() {
    String json = "{";
    json += "\"fw\":\"sprout-rover\",";
    json += "\"mode\":\"" + wifiMode + "\",";
    json += "\"ip\":\"" + (wifiMode == "STA" ? WiFi.localIP().toString() : WiFi.softAPIP().toString()) + "\",";
    json += "\"uptime_ms\":" + String(millis()) + ",";
    json += "\"watchdog_ms\":" + String(CMD_TIMEOUT_MS) + ",";
    json += "\"speed\":" + String(motorSpeed) + ",";
    json += "\"motors_active\":" + String(motorsActive ? "true" : "false") + ",";
    json += "\"stop_reason\":\"" + stopReason + "\"";
    json += "}";
    server.send(200, "application/json", json);
  });

  server.on("/sensors", []() {
    String json = "{";
    json += "\"dist\":"  + String(readFilteredDistanceCM(), 1) + ",";
    json += "\"moist\":" + String(analogRead(MOISTURE_PIN)) + ",";
    json += "\"a1\":"    + String(analogRead(LDR_4PIN_1)) + ",";
    json += "\"a2\":"    + String(analogRead(LDR_4PIN_2)) + ",";
    json += "\"d1\":"    + String(digitalRead(LDR_3PIN_1)) + ",";
    json += "\"d2\":"    + String(digitalRead(LDR_3PIN_2)) + ",";
    json += "\"ts\":"    + String(millis());
    json += "}";
    server.send(200, "application/json", json);
  });

  server.on("/move", []() {
    String dir = server.arg("dir");
    lastCmdTime = millis();

    if (dir == "F") {
      moveForward(motorSpeed);
      currentDirection = 'F';
      motorsActive = true;
    } else if (dir == "B") {
      moveBackward(motorSpeed);
      currentDirection = 'B';
      motorsActive = true;
    } else if (dir == "L") {
      turnLeft(motorSpeed);
      currentDirection = 'L';
      motorsActive = true;
    } else if (dir == "R") {
      turnRight(motorSpeed);
      currentDirection = 'R';
      motorsActive = true;
    } else {
      stopMotors();
      currentDirection = 'S';
      motorsActive = false;
      stopReason = "command_stop";
    }
    server.send(200, "text/plain", "OK");
  });

  server.on("/speed", []() {
    if (server.hasArg("val")) {
      int val = server.arg("val").toInt();
      motorSpeed = constrain(val, 0, 255);
      // If currently moving, re-apply speed immediately
      if (motorsActive) {
        if (currentDirection == 'F') moveForward(motorSpeed);
        else if (currentDirection == 'B') moveBackward(motorSpeed);
        else if (currentDirection == 'L') turnLeft(motorSpeed);
        else if (currentDirection == 'R') turnRight(motorSpeed);
      }
    }
    server.send(200, "text/plain", "OK");
  });

  server.begin();
  Serial.println("[HTTP] Server listening on port 80");
}

void loop() {
  server.handleClient();

  // Motor Watchdog Enforcement
  if (motorsActive && (millis() - lastCmdTime > CMD_TIMEOUT_MS)) {
    stopMotors();
    motorsActive = false;
    currentDirection = 'S';
    stopReason = "watchdog_timeout";
    Serial.println("[WATCHDOG] Motor command expired! Motors halted.");
  }
}
