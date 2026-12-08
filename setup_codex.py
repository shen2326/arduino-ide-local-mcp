"""Print or register one Codex MCP server, preserving all other bytes in config.toml."""

import argparse
import json
import os
import sys
import tempfile
import tomllib
from datetime import datetime
from pathlib import Path

from server import HERE, cli_paths


def config_block() -> str:
    cli, ide_config = cli_paths()
    q = lambda value: json.dumps(str(value), ensure_ascii=False)
    lines = [
        '[mcp_servers.arduino_local]', f'command = {q(sys.executable)}',
        f'args = ["-X", "utf8", {q(HERE / "server.py")}]', f'cwd = {q(HERE)}',
        'startup_timeout_sec = 20', 'tool_timeout_sec = 370', '',
        '[mcp_servers.arduino_local.env]', f'ARDUINO_CLI_PATH = {q(cli)}',
        'ARDUINO_MCP_ALLOW_UPLOAD = "0"',
        'ARDUINO_MCP_ALLOW_SERIAL_WRITE = "0"',
    ]
    if ide_config:
        lines.append(f'ARDUINO_CLI_CONFIG = {q(ide_config)}')
    lines += ['', '[mcp_servers.arduino_local.tools.arduino_upload]', 'approval_mode = "prompt"',
              '', '[mcp_servers.arduino_local.tools.arduino_serial_read]', 'approval_mode = "prompt"',
              '', '[mcp_servers.arduino_local.tools.arduino_serial_exchange]', 'approval_mode = "prompt"']
    return '\n'.join(lines) + '\n'


def register(config: Path, block: str) -> None:
    original = config.read_bytes() if config.exists() else None
    old = tomllib.loads(original.decode('utf-8-sig')) if original is not None else {}
    new_entry = tomllib.loads(block)['mcp_servers']['arduino_local']
    current = old.get('mcp_servers', {}).get('arduino_local')
    if current is not None:
        if current == new_entry:
            print(f'Already registered: {config}')
            return
        raise SystemExit('arduino_local already exists; refusing to overwrite the existing configuration.')
    separator = b'\r\n' if original and b'\r\n' in original else b'\n'
    addition = block.replace('\n', separator.decode('ascii')).encode('utf-8')
    updated = (original + separator * 2 if original else b'') + addition
    parsed = tomllib.loads(updated.decode('utf-8-sig'))
    assert parsed['mcp_servers'].pop('arduino_local') == new_entry
    if 'mcp_servers' not in old:
        parsed.pop('mcp_servers')
    assert parsed == old, 'The edit would change other Codex settings.'

    config.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if original is not None:
        backup = config.with_name(f'{config.name}.arduino-{datetime.now():%Y%m%d-%H%M%S-%f}.bak')
        with backup.open('xb') as handle:
            handle.write(original)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=config.parent, prefix='arduino-config-', delete=False) as handle:
            temp = Path(handle.name)
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        latest = config.read_bytes() if config.exists() else None
        if latest != original:
            raise SystemExit('Codex configuration changed during registration. No settings were overwritten.')
        os.replace(temp, config)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    print(f'Registered arduino_local: {config}')
    if backup is not None:
        print(f'Original backup: {backup}')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--register', action='store_true', help='Add the server to Codex; without this flag only print TOML')
    default = Path(os.environ.get('CODEX_HOME') or (Path.home() / '.codex')) / 'config.toml'
    parser.add_argument('--config', type=Path, default=default, help='Codex configuration path')
    args = parser.parse_args()
    block = config_block()
    if args.register:
        register(args.config, block)
    else:
        print(block, end='')


if __name__ == '__main__':
    main()
