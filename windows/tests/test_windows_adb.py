from windows.adb_transport import AdbManager


def test_windows_adb_output_without_usb_field_is_detected() -> None:
    output = """List of devices attached
R58M123456A    device product:a54x model:SM_A546B device:a54x transport_id:1
ZX1            unauthorized transport_id:2
adb-XY-abc._adb-tls-connect._tcp device model:Pixel transport_id:3
"""
    assert [d.serial for d in AdbManager.parse_devices(output)] == ["R58M123456A", "ZX1"]
