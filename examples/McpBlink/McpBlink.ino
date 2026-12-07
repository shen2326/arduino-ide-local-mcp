void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
}

void loop() {
  digitalWrite(LED_BUILTIN, HIGH);
  Serial.println("McpBlink: LED on");
  delay(500);
  digitalWrite(LED_BUILTIN, LOW);
  delay(500);
}
