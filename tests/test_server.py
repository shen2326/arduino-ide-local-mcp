"""Arduino MCP regression tests; never start Arduino CLI or touch a serial port."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import server
from mcp.server.mcpserver.exceptions import ToolError


PORT = 'COM7' if os.name == 'nt' else '/dev/ttyACM7'
BOARD = 'arduino:avr:uno'
SKETCH = Path(__file__).resolve().parents[1] / 'examples' / 'McpBlink' / 'McpBlink.ino'


def detected_board(fqbn):
    return {'port': PORT, 'protocol': 'serial', 'matching_boards': [{'fqbn': fqbn}]}


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def test_upload_disabled_without_an_explicit_opt_in(self):
        for value in (None, '0', 'true'):
            with self.subTest(value=value), patch.dict(os.environ, clear=True):
                if value is not None:
                    os.environ['ARDUINO_MCP_ALLOW_UPLOAD'] = value
                with patch.object(server, 'run_cli', new_callable=AsyncMock) as cli:
                    with patch.object(server, 'connected', new_callable=AsyncMock) as detect:
                        with self.assertRaises(ToolError):
                            await server.arduino_upload(str(SKETCH), BOARD, PORT)
                        cli.assert_not_awaited()
                        detect.assert_not_awaited()

    async def test_upload_uses_the_same_build_directory_and_explicit_target(self):
        build_dir = None

        async def fake_cli(args, **kwargs):
            nonlocal build_dir
            if args[0] == 'compile':
                self.assertIsNone(build_dir, 'Compile should run exactly once')
                self.assertEqual(args[args.index('--fqbn') + 1], BOARD)
                self.assertEqual(Path(args[-1]), SKETCH.parent)
                build_dir = Path(args[args.index('--build-path') + 1])
                self.assertNotEqual(build_dir.parent, SKETCH.parent)
                build_dir.mkdir()
                (build_dir / 'McpBlink.ino.hex').write_bytes(b'fake fixture firmware')
            elif args[0] == 'upload':
                self.assertIsNotNone(build_dir, 'Upload cannot run before a successful compile')
                upload_dir = Path(args[args.index('--input-dir') + 1])
                self.assertEqual(upload_dir, build_dir)
                self.assertEqual((upload_dir / 'McpBlink.ino.hex').read_bytes(), b'fake fixture firmware')
                self.assertEqual(args[args.index('--fqbn') + 1], BOARD)
                self.assertEqual(args[args.index('--port') + 1], PORT)
                self.assertEqual(args[args.index('--protocol') + 1], 'serial')
            else:
                self.fail(f'Unexpected Arduino CLI call: {args!r}')
            return subprocess.CompletedProcess(args, 0, stdout=b'ok', stderr=b'')

        with patch.dict(os.environ, {'ARDUINO_MCP_ALLOW_UPLOAD': '1'}):
            with patch.object(server, 'connected', new_callable=AsyncMock) as detect:
                detect.return_value = [detected_board(BOARD)]
                with patch.object(server, 'run_cli', new_callable=AsyncMock, side_effect=fake_cli) as cli:
                    result = await server.arduino_upload(str(SKETCH), BOARD, PORT)
                    self.assertEqual([call.args[0][0] for call in cli.await_args_list], ['compile', 'upload'])
                self.assertEqual(detect.await_count, 2)

        self.assertEqual(result['port'], PORT)
        self.assertEqual(result['fqbn'], BOARD)
        self.assertFalse(build_dir.exists(), 'Temporary build output should be cleaned up')

    async def test_identified_board_mismatch_does_not_compile_or_upload(self):
        with patch.dict(os.environ, {'ARDUINO_MCP_ALLOW_UPLOAD': '1'}):
            with patch.object(server, 'connected', new_callable=AsyncMock) as detect:
                detect.return_value = [detected_board('arduino:avr:leonardo')]
                with patch.object(server, 'run_cli', new_callable=AsyncMock) as cli:
                    with self.assertRaises(ToolError) as error:
                        await server.arduino_upload(str(SKETCH), BOARD, PORT)
                    self.assertIn(BOARD, str(error.exception))
                    self.assertIn(PORT, str(error.exception))
                    cli.assert_not_awaited()
                detect.assert_awaited_once()

    async def test_board_identity_is_rechecked_after_compilation(self):
        with patch.dict(os.environ, {'ARDUINO_MCP_ALLOW_UPLOAD': '1'}):
            with patch.object(server, 'connected', new_callable=AsyncMock) as detect:
                detect.side_effect = [[detected_board(BOARD)], [detected_board('arduino:avr:leonardo')]]
                with patch.object(server, 'run_cli', new_callable=AsyncMock) as cli:
                    cli.return_value = subprocess.CompletedProcess([], 0, stdout=b'ok', stderr=b'')
                    with self.assertRaises(ToolError):
                        await server.arduino_upload(str(SKETCH), BOARD, PORT)
                    self.assertEqual([call.args[0][0] for call in cli.await_args_list], ['compile'])
                self.assertEqual(detect.await_count, 2)


class SketchPathTests(unittest.TestCase):
    def test_existing_sketch_outside_allowed_roots_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            allowed = root / 'allowed'
            allowed.mkdir()
            sibling = root / 'allowed-elsewhere'
            sibling.mkdir()
            outside_sketch = sibling / f'{sibling.name}.ino'
            outside_sketch.write_text('void setup() {}\nvoid loop() {}\n', encoding='utf-8')
            with patch.object(server, 'roots', return_value=(allowed,)):
                with self.assertRaises(ToolError):
                    server.sketch_dir(str(outside_sketch))

class SerialExchangeTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_does_not_touch_hardware(self):
        with patch.dict(os.environ, {'ARDUINO_MCP_ALLOW_SERIAL_WRITE': '0'}):
            with patch.object(server, 'require_serial', new_callable=AsyncMock) as detect:
                with self.assertRaises(ToolError):
                    await server.arduino_serial_exchange(PORT, 'T')
                detect.assert_not_awaited()

    async def test_enabled_passes_explicit_arguments(self):
        with patch.dict(os.environ, {'ARDUINO_MCP_ALLOW_SERIAL_WRITE': '1'}):
            with patch.object(server, 'require_serial', new_callable=AsyncMock) as detect:
                with patch.object(server, 'exchange', return_value={'text': 'ok', 'bytes_sent': 1}) as send:
                    result = await server.arduino_serial_exchange(PORT, 'T', 9600, 'none', 0, 1)
                detect.assert_awaited_once_with(PORT)
                send.assert_called_once_with(PORT, 9600, 'T', 'none', 0, 1)
                self.assertEqual(result['text'], 'ok')
