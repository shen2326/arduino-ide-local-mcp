# Changelog

## v0.2.0 — Serial exchange

- Add opt-in `arduino_serial_exchange` for UTF-8 commands, configurable line endings, reset settle time and bounded feedback.
- Serialize exchanges with existing hardware operations and release the port after each request; never auto-retry commands.
- Keep existing tools and upload restrictions unchanged.
- Add hardware-free regression tests and bilingual upgrade instructions.

Physical serial exchange on Windows still requires verification.

## v0.1.0 — Preview

- First public release of Arduino IDE Local MCP, a local stdio server focused on Codex and Arduino IDE 2 on Windows.
- Detect boards and serial ports, inspect installed board packages, and compile `.ino` sketches in a temporary directory.
- Optional serial snapshots send no serial commands. Firmware upload is disabled by default and requires an explicit board identifier and local serial port when enabled.
- Generate Codex configuration without changing files, or opt in to registration with a backup of the existing configuration.
- Includes an UNO Blink example, a smoke test, hardware-free unit tests, and English and Simplified Chinese setup instructions.

**Verified:** Windows, Arduino CLI 1.6.0, Arduino AVR Boards 1.8.8, real MCP handshake, port enumeration, UNO compile, and denial of upload while disabled. Serial reads, physical uploads, and macOS/Linux behavior are not yet verified.
