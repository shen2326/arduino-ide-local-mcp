# Arduino IDE Local MCP

[简体中文](README.zh-CN.md) · [Changelog](CHANGELOG.md)

A small, local MCP server for using your existing **Arduino IDE 2 setup from Codex on Windows**. It finds boards and COM ports, compiles `.ino` sketches in a temporary directory, and can sample serial output and optionally exchange serial commands. **Uploading is disabled by default.**

This is an independent project, not an official Arduino product, an IDE menu extension, or Arduino Cloud MCP. It runs locally over standard input/output (`stdio`), with no HTTP listener or API key. Arduino IDE does not need to be open.

## Quick start (Windows PowerShell)

1. Install Arduino IDE 2 and install the package for your board in **Boards Manager**. To try the included UNO example, install **Arduino AVR Boards**.
2. Clone the repository and install the MCP server into a Python 3.11+ environment. Python 3.13 was used for the Windows verification.

   ```powershell
   git clone https://github.com/shen2326/arduino-ide-local-mcp.git
   Set-Location arduino-ide-local-mcp
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Generate or register the Codex configuration:

   ```powershell
   # Preview the TOML only; this does not change settings.
   .\.venv\Scripts\python.exe -X utf8 setup_codex.py

   # Add the server to Codex and back up the existing configuration, if present.
   .\.venv\Scripts\python.exe -X utf8 setup_codex.py --register
   codex mcp get arduino_local
   ```

   If `arduino_local` already exists with different settings, the script refuses to overwrite it. Review the printed TOML and update only that server's entry if desired. You can also paste the TOML into a trusted project's `.codex/config.toml` to scope it to that project.

4. Open a new Codex chat, or restart Codex if the tools do not appear. Try:

   > Use Arduino MCP to list connected boards and their COM ports. Do not upload.

   For a no-hardware build:

   > Use Arduino MCP to compile the included `examples/McpBlink/McpBlink.ino` for `arduino:avr:uno`. Use the sketch's absolute path. Do not upload.

## Configuration

On Windows, setup looks for the Arduino IDE 2–bundled CLI before falling back to `PATH`. If detection fails or you use a custom CLI or configuration, set the relevant variables in PowerShell **before** running `setup_codex.py`. Replace the sample paths with real files on your computer.

```powershell
$env:ARDUINO_CLI_PATH = 'C:\path\to\arduino-cli.exe'
$env:ARDUINO_CLI_CONFIG = 'C:\path\to\arduino-cli.yaml'
```

By default, the server permits sketches under your `Documents\Arduino` folder and the repository's `examples` folder. For other projects, add `ARDUINO_MCP_SKETCH_ROOTS` under `[mcp_servers.arduino_local.env]`. On Windows, separate multiple absolute paths with `;`. The `.ino` main file must match its containing folder's name.

| Tool | Purpose |
|---|---|
| `arduino_status` | Check the CLI version, configuration path, and allowed sketch folders |
| `arduino_detect_boards` | List ports and matching board identifiers (FQBNs) when detected |
| `arduino_installed_cores` | List installed board packages and versions |
| `arduino_compile` | Compile for an explicit FQBN, without uploading or replacing sketch files |
| `arduino_upload` | Compile and upload to an explicit FQBN and local serial port; off by default |
| `arduino_serial_read` | Sample a local serial port for 3–20 seconds without sending commands |
| `arduino_serial_exchange` | Send one explicit command and read the response; disabled by default |

## Hardware and trust boundaries

- **To enable uploads deliberately**, set `ARDUINO_MCP_ALLOW_UPLOAD = "1"` under `[mcp_servers.arduino_local.env]` in the Codex configuration and restart Codex. Verify the board and COM port before uploading; this replaces firmware. The generated Codex configuration sets upload and serial read to prompt for approval.
- Enable serial writes separately with `ARDUINO_MCP_ALLOW_SERIAL_WRITE = "1"` in the same environment table. Existing installations must also add `[mcp_servers.arduino_local.tools.arduino_serial_exchange]` with `approval_mode = "prompt"`; restart Codex after updating. Run `git pull` and reinstall requirements in the existing virtual environment first.
- For example, ask Codex to exchange command `T` on COM3 at 9600 baud (no newline) **only if your firmware expects it**. The tool waits two seconds by default for a possible reset, sends once, collects bounded feedback, and closes the port. An empty response is not proof of execution. Never retry blindly after an error. Port ownership by another application must be resolved by closing that application’s serial connection.
- Close any IDE serial monitor using the same port first. Opening a serial port can reset some boards, even without sending data.
- Compile only trusted sketches with trusted board packages: build hooks can run local programs. The server does not expose a package-installation tool. Arduino CLI can still fetch dependencies specified by a sketch's `default_profile`; this is not an offline-only tool. See [Arduino's sketch project file documentation](https://docs.arduino.cc/arduino-cli/sketch-project-file).

## Verification

With **Arduino AVR Boards** installed, run:

```powershell
.\.venv\Scripts\python.exe -X utf8 smoke_test.py
```

The smoke test checks an actual MCP handshake, CLI/package and port discovery, an UNO build, and the disabled-upload guard. It does not open a serial monitor or flash hardware. Verified on Windows with Arduino CLI **1.6.0**, Arduino AVR Boards **1.8.8**, and the UNO `arduino:avr:uno` build target. Live serial reads, physical uploads and macOS/Linux are not yet verified. v0.2.0 serial exchange is unit-tested; physical Windows exchange remains unverified.

Run the policy and upload-flow unit tests without a CLI or board:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To remove the global Codex registration, run `codex mcp remove arduino_local`, then restart Codex. For a manually configured project, remove only that server's entry from the project configuration.

Licensed under the [MIT License](LICENSE).
