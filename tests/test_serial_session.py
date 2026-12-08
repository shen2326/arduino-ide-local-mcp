import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from serial_session import exchange


class ExchangeTests(unittest.TestCase):
    def test_sends_once_and_closes_with_response(self):
        serial = types.ModuleType('serial')
        connection = MagicMock()
        serial.Serial = MagicMock()
        serial.Serial.return_value.__enter__.return_value = connection
        connection.write.return_value = 3
        connection.read.return_value = b'ok'
        with patch.dict(sys.modules, {'serial': serial}), patch('serial_session.time.sleep'), patch('serial_session.time.monotonic', side_effect=[0, 0, 2]):
            result = exchange('COM3', 9600, 'T', 'crlf', 2, 1)
        connection.write.assert_called_once_with(b'T\r\n')
        serial.Serial.return_value.__exit__.assert_called_once()
        self.assertEqual(result['text'], 'ok')

    def test_partial_write_is_not_retried(self):
        serial = types.ModuleType('serial')
        connection = MagicMock()
        serial.Serial = MagicMock()
        serial.Serial.return_value.__enter__.return_value = connection
        connection.write.return_value = 0
        with patch.dict(sys.modules, {'serial': serial}), patch('serial_session.time.sleep'):
            with self.assertRaises(IOError):
                exchange('COM3', 9600, 'T', 'none', 0, 1)
        connection.write.assert_called_once()
        serial.Serial.return_value.__exit__.assert_called_once()
