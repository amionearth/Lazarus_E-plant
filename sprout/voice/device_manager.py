import sounddevice as sd
from typing import List, Dict, Any, Optional

class DeviceManager:
    @staticmethod
    def get_input_devices() -> List[Dict[str, Any]]:
        devices = []
        try:
            device_list = sd.query_devices()
            hostapis = {i: h.get("name", "") for i, h in enumerate(sd.query_hostapis())}
            default_input = sd.default.device[0] if sd.default.device else -1
            for idx, dev in enumerate(device_list):
                if dev.get("max_input_channels", 0) > 0:
                    api_name = hostapis.get(dev.get("hostapi", 0), "")
                    clean_name = dev.get("name", "Unknown").strip()
                    # Mark if it's a built-in or physical microphone
                    is_array = "array" in clean_name.lower() or "realtek" in clean_name.lower()
                    display = f"{clean_name} [{api_name}]"
                    if idx == default_input:
                        display += " (Default)"
                    devices.append({
                        "index": idx,
                        "name": clean_name,
                        "api_name": api_name,
                        "display_name": display,
                        "channels": dev.get("max_input_channels", 1),
                        "default_samplerate": int(dev.get("default_samplerate", 16000)),
                        "is_default": idx == default_input,
                        "is_recommended": is_array and "wasapi" in api_name.lower(),
                        "hostapi": dev.get("hostapi", 0)
                    })
        except Exception as e:
            return [{"index": -1, "name": f"Error querying devices: {e}", "channels": 0, "is_default": False}]
        return devices

    @staticmethod
    def get_output_devices() -> List[Dict[str, Any]]:
        devices = []
        try:
            device_list = sd.query_devices()
            hostapis = {i: h.get("name", "") for i, h in enumerate(sd.query_hostapis())}
            default_output = sd.default.device[1] if sd.default.device else -1
            for idx, dev in enumerate(device_list):
                if dev.get("max_output_channels", 0) > 0:
                    api_name = hostapis.get(dev.get("hostapi", 0), "")
                    clean_name = dev.get("name", "Unknown").strip()
                    display = f"{clean_name} [{api_name}]"
                    if idx == default_output:
                        display += " (Default)"
                    devices.append({
                        "index": idx,
                        "name": clean_name,
                        "api_name": api_name,
                        "display_name": display,
                        "channels": dev.get("max_output_channels", 2),
                        "default_samplerate": int(dev.get("default_samplerate", 44100)),
                        "is_default": idx == default_output,
                        "hostapi": dev.get("hostapi", 0)
                    })
        except Exception as e:
            return [{"index": -1, "name": f"Error querying devices: {e}", "channels": 0, "is_default": False}]
        return devices

    @staticmethod
    def validate_device(index: Optional[int]) -> bool:
        if index is None:
            return True
        try:
            dev = sd.query_devices(index, "input")
            return dev is not None and dev.get("max_input_channels", 0) > 0
        except Exception:
            return False
