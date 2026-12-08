"""Hardware-free, real MCP + Arduino CLI smoke test. Never opens a serial port."""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


HERE = Path(__file__).resolve().parent
SKETCH = HERE / 'examples' / 'McpBlink' / 'McpBlink.ino'


async def main() -> None:
    settings = StdioServerParameters(command=sys.executable, args=['-X', 'utf8', str(HERE / 'server.py')],
                                     env={**os.environ, 'ARDUINO_MCP_ALLOW_UPLOAD': '0', 'ARDUINO_MCP_ALLOW_SERIAL_WRITE': '0'}, cwd=HERE)
    async with stdio_client(settings) as (read, write):
        async with ClientSession(read, write) as session:
            init = await asyncio.wait_for(session.initialize(), timeout=20)
            print(f'MCP handshake: {init.server_info.name}, protocol {init.protocol_version}')
            tools = {item.name for item in (await asyncio.wait_for(session.list_tools(), timeout=20)).tools}
            assert tools == {'arduino_status', 'arduino_detect_boards', 'arduino_installed_cores',
                             'arduino_compile', 'arduino_upload', 'arduino_serial_read', 'arduino_serial_exchange'}, tools
            print(f'Tool discovery: {len(tools)} tools')

            async def call(name, args=None, fail=False):
                result = await session.call_tool(name, args, read_timeout_seconds=260)
                assert result.is_error == fail, result
                assert fail or result.structured_content is not None, result
                return result.structured_content if not fail else result.content[0].text

            status = await call('arduino_status')
            assert status['version'] and not status['upload_enabled'] and not status['serial_write_enabled'], status
            print(f"CLI: {status['version']}; IDE configuration: {status['ide_config']}")
            cores = await call('arduino_installed_cores')
            print(f"Installed cores: {cores['cores']}")
            assert any(row['id'] == 'arduino:avr' for row in cores['cores']), '此测试需预装 Arduino AVR Boards'
            boards = await call('arduino_detect_boards')
            print(f"Detected ports: {len(boards['ports'])}")

            args = {'sketch_path': str(SKETCH), 'fqbn': 'arduino:avr:uno'}
            compile_result = await call('arduino_compile', args)
            # Arduino CLI's output language follows the IDE configuration.
            print(f"UNO compile succeeded:\n{compile_result['output']}")
            assert not (SKETCH.parent / 'build').exists(), '编译不应往示例目录写入 build'
            assert '开发板标识格式无效' in await call('arduino_compile', {**args, 'fqbn': '--help'}, fail=True)
            assert '无法找到草图' in await call('arduino_compile', {**args, 'sketch_path': str(SKETCH.with_name('Missing.ino'))}, fail=True)
            assert '烧录默认关闭' in await call('arduino_upload', {**args, 'port': 'COM1'}, fail=True)
            assert '仅支持本机串口' in await call('arduino_serial_read', {'port': '192.0.2.1'}, fail=True)
            assert '串口写入默认关闭' in await call('arduino_serial_exchange', {'port': 'COM1', 'command': 'T'}, fail=True)
            print('Validation: invalid FQBN, missing sketch, upload off, and network port rejected')


if __name__ == '__main__':
    asyncio.run(main())
