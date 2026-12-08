"""Bounded, explicit serial exchanges without firmware-specific assumptions."""
import time

def exchange(port, baud, command, newline, settle_seconds, seconds):
    import serial
    suffix = {'none': '', 'lf': '\n', 'cr': '\r', 'crlf': '\r\n'}[newline]
    payload = (command + suffix).encode('utf-8')
    if len(payload) > 4096:
        raise ValueError('UTF-8 command exceeds 4096 bytes')
    with serial.Serial(port, baudrate=baud, timeout=0.1, write_timeout=2) as connection:
        time.sleep(settle_seconds)
        written = connection.write(payload)
        if written != len(payload):
            raise IOError('Incomplete serial write; command may have been partially delivered')
        deadline = time.monotonic() + seconds
        data = bytearray()
        while time.monotonic() < deadline and len(data) < 12000:
            data.extend(connection.read(min(1024, 12000 - len(data))))
        return {'bytes_sent': written, 'text': data.decode('utf-8', errors='replace'),
                'response_limit_reached': len(data) == 12000}
