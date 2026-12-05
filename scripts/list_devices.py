"""List audio devices. Put part of a name in config.yaml -> audio.input_device."""

import sounddevice as sd

default_in, default_out = sd.default.device
for i, d in enumerate(sd.query_devices()):
    kinds = []
    if d["max_input_channels"]:
        kinds.append("IN" + (" (default)" if i == default_in else ""))
    if d["max_output_channels"]:
        kinds.append("OUT" + (" (default)" if i == default_out else ""))
    api = sd.query_hostapis(d["hostapi"])["name"]
    print(f"{i:3d}  {', '.join(kinds):24s} {d['name']}  [{api}]")
