# Arduino IDE 本地 MCP

[English](README.md) · [版本记录](CHANGELOG.md)

让 Windows 上的 Codex 复用 **Arduino IDE 2** 已有的工具链：检测开发板和 COM 口、在临时目录编译 `.ino` 草图、短时读取串口日志，并可选启用串口双向交互。**默认不烧录。**

这是独立项目，不是 Arduino 官方产品、IDE 菜单插件或 Arduino Cloud MCP。它通过标准输入输出（stdio）和 Codex 通信，不开启 HTTP 服务，不需要 API Key，也无需打开 Arduino IDE。

## 安装（Windows PowerShell）

1. 安装 Arduino IDE 2，并在**开发板管理器**里安装对应的板包。要编译自带的 UNO 示例，请安装 **Arduino AVR Boards**。
2. 克隆仓库并在 Python 3.11 或更高版本的环境中安装依赖。本项目在 Windows 上使用 Python 3.13 验证。

   ```powershell
   git clone https://github.com/shen2326/arduino-ide-local-mcp.git
   Set-Location arduino-ide-local-mcp
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. 生成或注册 Codex 配置：

   ```powershell
   # 只打印可复制的 TOML，不改设置。
   .\.venv\Scripts\python.exe -X utf8 setup_codex.py

   # 添加到 Codex；已有配置时先备份。
   .\.venv\Scripts\python.exe -X utf8 setup_codex.py --register
   codex mcp get arduino_local
   ```

   如果 `arduino_local` 已存在且设置不同，脚本不会覆盖。可先查看生成的 TOML 再手动调整对应条目，也可以把它放进受信项目的 `.codex/config.toml`，只在该项目启用。

4. 在 Codex 新开聊天；如果工具仍未出现，退出并重开 Codex。试着说：

   > 用 Arduino MCP 检测我的开发板，告诉我 COM 口和板型。不要烧录。

   不接开发板也能试编译：

   > 用 Arduino MCP 把仓库内的 `examples/McpBlink/McpBlink.ino` 按 `arduino:avr:uno` 编译，提交工具时使用草图绝对路径。只编译，不烧录。

## 配置与功能

在 Windows 上，安装脚本优先查找 Arduino IDE 2 自带的 CLI，找不到时再查 `PATH`。如果自动查找失败，或使用自定义 CLI 或配置，可先在 PowerShell 设置对应变量，再运行 `setup_codex.py`。请把示例路径换成你的实际文件。

```powershell
$env:ARDUINO_CLI_PATH = 'C:\path\to\arduino-cli.exe'
$env:ARDUINO_CLI_CONFIG = 'C:\path\to\arduino-cli.yaml'
```

默认允许 `Documents\Arduino` 和仓库的 `examples`。如需编译其他目录，在 `[mcp_servers.arduino_local.env]` 添加 `ARDUINO_MCP_SKETCH_ROOTS`；Windows 下多个绝对路径以分号分隔。主 `.ino` 文件需要与所在目录同名。

| 工具 | 用途 |
|---|---|
| `arduino_status` | 查看 CLI 版本、配置和允许的草图目录 |
| `arduino_detect_boards` | 查看端口和可识别的开发板标识（FQBN） |
| `arduino_installed_cores` | 查看已安装的开发板包及版本 |
| `arduino_compile` | 在临时目录编译，不烧录、不覆盖草图 |
| `arduino_upload` | 默认关闭；启用后编译并烧录到明确指定的板型和本机串口 |
| `arduino_serial_read` | 读取 3–20 秒串口输出，不向串口发送命令 |
| `arduino_serial_exchange` | 发送一条明确指令并读取反馈，默认关闭 |

## 硬件操作和注意事项

- 只有确实要烧录时，才在 Codex 配置的 `[mcp_servers.arduino_local.env]` 把 `ARDUINO_MCP_ALLOW_UPLOAD` 改为 `"1"`，并重启 Codex。烧录会替换板上程序，请先核对板型和 COM 口。生成的 Codex 配置要求对烧录和读串口弹出审批提示。
- 已安装用户先在仓库目录执行 `git pull`，再使用原虚拟环境重新安装 requirements.txt。串口写入需单独设置 `ARDUINO_MCP_ALLOW_SERIAL_WRITE = "1"`，并添加 `[mcp_servers.arduino_local.tools.arduino_serial_exchange]` 配置段及 `approval_mode = "prompt"`，然后重启 Codex。
- 例如固件确实支持时，可指定 COM3、9600 波特率、指令 T、不附加换行。默认等待复位 2 秒，只发送一次，读取有限反馈后释放串口。无响应不代表执行成功，失败后不得盲目重发。若其他程序占用串口，请先关闭其串口连接。
- 读串口前先关闭 Arduino IDE 中占用同一端口的监视器。部分板子打开串口时可能复位，即使没有发送数据。
- 只编译信任的草图和开发板包：构建钩子可以执行本地程序。MCP 不提供安装板包的工具，但草图的 `default_profile` 仍可能让底层 CLI 下载依赖。不要把它当作完全离线工具。参见 [Arduino 草图配置文档](https://docs.arduino.cc/arduino-cli/sketch-project-file)。

## 验证和卸载

安装 **Arduino AVR Boards** 后，在 PowerShell 运行：

```powershell
.\.venv\Scripts\python.exe -X utf8 smoke_test.py
```

测试会进行真实 MCP 握手、查询 CLI 和板包、枚举端口、编译 UNO 示例，并确认默认烧录被拒绝。已验证环境：Windows、Arduino CLI **1.6.0**、Arduino AVR Boards **1.8.8**、目标板型 `arduino:avr:uno`。**未实测真板烧录、真板串口读取或 macOS/Linux。** v0.2.0 双向串口交互已通过单元测试，尚未进行 Windows 真板交互验证。

以下单元测试不需要 CLI 或开发板，覆盖烧录权限、板型检查和草图目录限制：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

卸载全局注册：运行 `codex mcp remove arduino_local` 后重启 Codex。如果是手动添加的项目配置，只需移除该 MCP 条目。

项目采用 [MIT 许可证](LICENSE)。
