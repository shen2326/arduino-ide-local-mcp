"""Local stdio MCP for Arduino IDE 2's Arduino CLI."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal

from serial_session import exchange

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field


HERE = Path(__file__).resolve().parent
HOME = Path.home()
BUNDLED = Path('resources/app/lib/backend/resources/arduino-cli.exe')
FQBN_PATTERN = r'[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+=[A-Za-z0-9_.-]+(?:,[A-Za-z0-9_.-]+=[A-Za-z0-9_.-]+)*)?'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
BUILD = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
HARDWARE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)
FQBN = Annotated[str, Field(description='Arduino FQBN, e.g. arduino:avr:uno or arduino:avr:nano:cpu=atmega328old', max_length=256)]
SketchPath = Annotated[str, Field(description='Absolute path to the sketch folder or its main .ino file', min_length=1, max_length=2048)]
Port = Annotated[str, Field(description='Local serial port from arduino_detect_boards, e.g. COM3', min_length=1, max_length=240)]

mcp = MCPServer(
    'arduino-local', title='Arduino IDE 本地连接', version='0.2.0', log_level='WARNING',
    instructions='Only build trusted sketches. Ask the user before uploading, sending serial commands or opening a serial monitor; opening a port can reset some boards. Never infer the target board or port when unsure.',
)
operations = anyio.Lock()


def registered_ide_roots():
    """Find Arduino IDE 2 installations outside the standard Windows directories."""
    if os.name != 'nt':
        return
    import winreg

    uninstall = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, uninstall, access=winreg.KEY_READ | view) as parent:
                    for index in range(winreg.QueryInfoKey(parent)[0]):
                        try:
                            key_name = winreg.EnumKey(parent, index)
                            with winreg.OpenKey(parent, key_name, access=winreg.KEY_READ | view) as entry:
                                name = str(winreg.QueryValueEx(entry, 'DisplayName')[0])
                                if not re.fullmatch(r'Arduino IDE(?: 2(?:\.[\w.-]+)?)?', name, re.I):
                                    continue
                                for field in ('InstallLocation', 'DisplayIcon'):
                                    try:
                                        value = str(winreg.QueryValueEx(entry, field)[0]).strip()
                                    except OSError:
                                        continue
                                    value = os.path.expandvars(re.sub(r',\s*-?\d+$', '', value).strip(' "'))
                                    path = Path(value)
                                    if not (path.is_absolute() and re.fullmatch(r'[A-Za-z]:', path.drive)):
                                        continue
                                    yield path.parent if field == 'DisplayIcon' else path
                        except OSError:
                            continue
            except OSError:
                continue


def auto_cli() -> Path | None:
    if os.name == 'nt':
        standard = [
            HOME / 'AppData' / 'Local' / 'Programs' / 'Arduino IDE',
            Path(os.getenv('ProgramFiles', 'C:/Program Files')) / 'Arduino IDE',
        ]
        for root in (*standard, *registered_ide_roots()):
            candidate = root / BUNDLED
            if candidate.is_file():
                return candidate
    command_path = shutil.which('arduino-cli')
    if command_path and (os.name != 'nt' or Path(command_path).suffix.lower() == '.exe'):
        return Path(command_path)
    return None


def cli_paths() -> tuple[Path, Path | None]:
    override = os.getenv('ARDUINO_CLI_PATH')
    if override:
        cli = Path(override).expanduser()
        if not cli.is_absolute() or not cli.is_file() or (os.name == 'nt' and cli.suffix.lower() != '.exe'):
            raise ToolError('ARDUINO_CLI_PATH 必须指向存在的 Arduino CLI 可执行文件（Windows 下为 .exe）。')
    else:
        cli = auto_cli()
        if cli is None:
            raise ToolError('未找到 Arduino CLI。请在 MCP 配置里设置 ARDUINO_CLI_PATH，或把 arduino-cli 加入 PATH。')
    explicit_config = os.getenv('ARDUINO_CLI_CONFIG')
    config = Path(explicit_config).expanduser() if explicit_config else HOME / '.arduinoIDE' / 'arduino-cli.yaml'
    if explicit_config and (not config.is_absolute() or not config.is_file()):
        raise ToolError('ARDUINO_CLI_CONFIG 必须是存在的配置文件的绝对路径。')
    return cli.resolve(), config.resolve() if config.is_file() else None


def roots() -> tuple[Path, ...]:
    extra = os.getenv('ARDUINO_MCP_SKETCH_ROOTS', '')
    return tuple(p.resolve() for p in (
        HOME / 'Documents' / 'Arduino', HERE / 'examples',
        *(Path(item).expanduser() for item in extra.split(os.pathsep) if item),
    ) if p.is_absolute())


def sketch_dir(path_text: str) -> Path:
    requested = Path(path_text).expanduser()
    if not requested.is_absolute() or (os.name == 'nt' and not re.fullmatch(r'[A-Za-z]:', requested.drive)):
        raise ToolError('请提供本机草图目录或主 .ino 文件的绝对路径，不支持网络共享路径。')
    try:
        requested = requested.resolve(strict=True)
    except (OSError, ValueError, RuntimeError) as exc:
        raise ToolError('无法找到草图，请检查路径。') from exc
    folder = requested if requested.is_dir() else requested.parent
    if not any(folder.is_relative_to(root) for root in roots()):
        raise ToolError('草图不在允许的目录中。请查看 arduino_status，或在本地 MCP 配置中添加 ARDUINO_MCP_SKETCH_ROOTS。')
    main = folder / (folder.name + '.ino')
    if not main.is_file() or main.is_symlink() or (requested.is_file() and requested != main):
        raise ToolError(f'请选择主草图 {main.name}：Arduino 要求主 .ino 文件与目录同名。')
    return folder


def validate_fqbn(fqbn: str) -> str:
    if fqbn.startswith('-') or not re.fullmatch(FQBN_PATTERN, fqbn):
        raise ToolError('开发板标识格式无效。示例：arduino:avr:uno。')
    return fqbn


def validate_port(port: str) -> str:
    if os.name == 'nt' and re.fullmatch(r'COM[1-9][0-9]*', port, re.IGNORECASE | re.ASCII):
        return port.upper()
    if os.name != 'nt' and re.fullmatch(r'/dev/(?:tty[A-Za-z0-9_.-]+|cu\.[A-Za-z0-9_.-]+)', port):
        return port
    raise ToolError('仅支持本机串口（Windows 示例：COM3），不支持网络端口。')


def command(args: list[str]) -> list[str]:
    cli, config = cli_paths()
    return [str(cli), *(['--config-file', str(config)] if config else []), '--no-color', *args]


def cli_env(build_cache: Path | None = None) -> dict[str, str]:
    env = {**os.environ, 'ARDUINO_UPDATER_ENABLE_NOTIFICATION': 'false',
           'ARDUINO_SKETCH_ALWAYS_EXPORT_BINARIES': 'false',
           'ARDUINO_NETWORK_CLOUD_API_SKIP_BOARD_DETECTION_CALLS': 'true'}
    if build_cache:
        env['ARDUINO_BUILD_CACHE_PATH'] = str(build_cache)
    return env


def decode(data: bytes, limit: int = 12000) -> str:
    prefix = '…（仅显示最后一段）\n' if len(data) > limit else ''
    return prefix + data[-limit:].decode('utf-8', errors='replace').strip()


def run_cli_sync(args: list[str], timeout: int, cache: Path | None) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command(args), stdin=subprocess.DEVNULL, capture_output=True,
                                cwd=HERE, env=cli_env(cache), timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f'Arduino CLI 超过 {timeout} 秒未完成。\n{decode(exc.stderr or exc.stdout or b"")}') from exc
    except OSError as exc:
        raise ToolError(f'无法启动 Arduino CLI：{exc}') from exc
    if result.returncode:
        detail = '\n'.join(filter(None, (decode(result.stderr, 8000), decode(result.stdout, 4000))))
        hint = '确认已在 Arduino IDE 的开发板管理器中安装所需开发板包；若是烧录，请同时关闭占用端口的串口监视器。'
        raise ToolError(f'Arduino CLI 失败（退出码 {result.returncode}）。{hint}\n{detail}')
    return result


async def run_cli(args: list[str], *, timeout: int = 20, cache: Path | None = None) -> subprocess.CompletedProcess:
    return await anyio.to_thread.run_sync(partial(run_cli_sync, args, timeout, cache))


async def json_cli(*args: str) -> dict:
    result = await run_cli([*args, '--json'])
    try:
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError('expected an object')
        return data
    except ValueError as exc:
        raise ToolError('无法解析 Arduino CLI 的 JSON 输出，请确认使用 Arduino CLI 1.x。') from exc


async def connected() -> list[dict]:
    data = await json_cli('board', 'list', '--discovery-timeout', '2s')
    return [
        {'port': p.get('address'), 'label': p.get('label'), 'protocol': p.get('protocol'),
         'matching_boards': [{'name': b.get('name'), 'fqbn': b.get('fqbn')}
                             for b in (item.get('matching_boards') or [])]}
        for item in (data.get('detected_ports') or []) if (p := item.get('port'))
    ]


async def require_serial(port: str, fqbn: str | None = None) -> None:
    match = next((p for p in await connected() if p['protocol'] == 'serial' and p['port'] == port), None)
    if match is None:
        raise ToolError(f'未检测到本机串口 {port}；请连接开发板并重新检测。')
    reported = {b['fqbn'] for b in match['matching_boards'] if b['fqbn']}
    if fqbn and reported and ':'.join(fqbn.split(':')[:3]) not in reported:
        raise ToolError(f'{port} 检测到的开发板与 {fqbn} 不符；已停止烧录。')


def upload_enabled() -> bool:
    return os.getenv('ARDUINO_MCP_ALLOW_UPLOAD') == '1'


@mcp.tool(annotations=READ, structured_output=True)
async def arduino_status() -> dict[str, Any]:
    """Check Arduino CLI, IDE config, permitted sketch folders, and upload state."""
    cli, config = cli_paths()
    data = await json_cli('version')
    return {'version': data.get('VersionString'), 'cli': str(cli), 'ide_config': str(config) if config else None,
            'allowed_sketch_roots': [str(p) for p in roots()], 'upload_enabled': upload_enabled(),
            'serial_write_enabled': serial_write_enabled()}


@mcp.tool(annotations=READ, structured_output=True)
async def arduino_detect_boards() -> dict[str, Any]:
    """List detected ports and any matching board FQBNs. An unidentified serial device can still appear."""
    return {'ports': await connected()}


@mcp.tool(annotations=READ, structured_output=True)
async def arduino_installed_cores() -> dict[str, Any]:
    """List installed Arduino board packages and versions. Does not install or update packages."""
    data = await json_cli('core', 'list')
    return {'cores': [{'id': p.get('id'), 'version': p['installed_version']}
                      for p in (data.get('platforms') or []) if p.get('installed_version')]}


async def build(sketch: Path, fqbn: str, temp: Path) -> subprocess.CompletedProcess:
    return await run_cli(['compile', '--fqbn', fqbn, '--build-path', str(temp / 'build'), str(sketch)],
                         timeout=240, cache=temp / 'cache')


@mcp.tool(annotations=BUILD, structured_output=True)
async def arduino_compile(sketch_path: SketchPath, fqbn: FQBN) -> dict[str, Any]:
    """Verify/compile a trusted .ino sketch with the specified board. Never writes to hardware."""
    folder, fqbn = sketch_dir(sketch_path), validate_fqbn(fqbn)
    async with operations:
        with tempfile.TemporaryDirectory(prefix='arduino-mcp-') as tmp:
            result = await build(folder, fqbn, Path(tmp))
    return {'sketch': str(folder), 'fqbn': fqbn, 'output': decode(result.stdout), 'warnings': decode(result.stderr)}


@mcp.tool(annotations=HARDWARE, structured_output=True)
async def arduino_upload(sketch_path: SketchPath, fqbn: FQBN, port: Port) -> dict[str, Any]:
    """Compile and replace firmware on the explicitly selected serial board. Off by default. Ask the user first."""
    if not upload_enabled():
        raise ToolError('烧录默认关闭。用户可手动将 MCP 环境变量 ARDUINO_MCP_ALLOW_UPLOAD 设为 1，再重启 Codex。')
    folder, fqbn, port = sketch_dir(sketch_path), validate_fqbn(fqbn), validate_port(port)
    async with operations:
        await require_serial(port, fqbn)
        with tempfile.TemporaryDirectory(prefix='arduino-mcp-') as tmp:
            compiled = await build(folder, fqbn, Path(tmp))
            await require_serial(port, fqbn)
            uploaded = await run_cli(['upload', '--input-dir', str(Path(tmp) / 'build'), '--fqbn', fqbn,
                                      '--port', port, '--protocol', 'serial', str(folder)], timeout=90)
    return {'sketch': str(folder), 'port': port, 'fqbn': fqbn, 'compile_output': decode(compiled.stdout),
            'upload_output': decode(uploaded.stdout), 'warnings': decode(uploaded.stderr)}


def sample_serial(port: str, baud: int, seconds: int) -> dict:
    args = ['monitor', '--quiet', '--protocol', 'serial', '--port', port, '--config', f'baudrate={baud}']
    try:
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            with subprocess.Popen(command(args), stdin=subprocess.PIPE, stdout=output, stderr=errors,
                                  cwd=HERE, env=cli_env(), creationflags=NO_WINDOW) as proc:
                try:
                    code = proc.wait(timeout=seconds)
                    elapsed = False
                except subprocess.TimeoutExpired:
                    elapsed = True
                    proc.stdin.close()  # No bytes are sent to the board.
                    try:
                        code = proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        code = proc.wait()
            output.seek(max(0, output.seek(0, os.SEEK_END) - 12001))
            errors.seek(max(0, errors.seek(0, os.SEEK_END) - 4001))
            payload, stderr = output.read(), decode(errors.read(), 4000)
    except OSError as exc:
        raise ToolError(f'无法打开串口监视器：{exc}') from exc
    if code and not elapsed:
        raise ToolError(f'串口监视失败（退出码 {code}）。请关闭 IDE 中占用串口的监视器。\n{stderr or decode(payload)}')
    return {'port': port, 'baud': baud, 'seconds_requested': seconds, 'sample_completed': elapsed,
            'text': decode(payload), 'diagnostics': stderr}


@mcp.tool(annotations=HARDWARE, structured_output=True)
async def arduino_serial_read(port: Port, baud: Annotated[int, Field(ge=300, le=2000000)] = 115200,
                              seconds: Annotated[int, Field(ge=3, le=20)] = 5) -> dict[str, Any]:
    """Sample a local serial port for 3–20 seconds. Sends no commands, but opening can reset some boards. Ask first."""
    port = validate_port(port)
    async with operations:
        await require_serial(port)
        return await anyio.to_thread.run_sync(sample_serial, port, baud, seconds)


def serial_write_enabled() -> bool:
    return os.getenv('ARDUINO_MCP_ALLOW_SERIAL_WRITE') == '1'


@mcp.tool(annotations=HARDWARE, structured_output=True)
async def arduino_serial_exchange(
    port: Port,
    command: Annotated[str, Field(min_length=1, max_length=4096)],
    baud: Annotated[int, Field(ge=300, le=2000000)] = 115200,
    newline: Literal['none', 'lf', 'cr', 'crlf'] = 'none',
    settle_seconds: Annotated[float, Field(ge=0, le=10)] = 2,
    seconds: Annotated[int, Field(ge=1, le=20)] = 5,
) -> dict[str, Any]:
    """Open a local port, wait for possible reset, send one explicit UTF-8 command, and read feedback. Ask first. Never retries a command automatically."""
    if not serial_write_enabled():
        raise ToolError('串口写入默认关闭。请手动设置 ARDUINO_MCP_ALLOW_SERIAL_WRITE=1 并重启 Codex。')
    if len(command.encode('utf-8')) + len({'none': '', 'lf': '\n', 'cr': '\r', 'crlf': '\r\n'}[newline]) > 4096:
        raise ToolError('串口指令最多 4096 字节（包含结尾符）。')
    port = validate_port(port)
    async with operations:
        await require_serial(port)
        try:
            result = await anyio.to_thread.run_sync(exchange, port, baud, command, newline, settle_seconds, seconds)
        except (OSError, ValueError) as exc:
            raise ToolError(f'串口交互失败：{exc}。请检查端口连接、占用及权限。指令可能已部分或全部发送；不会自动重试。') from exc
    return {'port': port, 'baud': baud, **result}


if __name__ == '__main__':
    mcp.run(transport='stdio')
