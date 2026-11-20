"""Transfer a Vital JSON patch through the installed VST3 and verify its returned state."""
import json
import struct
from pathlib import Path

import numpy as np
from pedalboard import load_plugin

VITAL_ID = b"56535456697461766974616C00000000"


def component(data):
    if data[:4] != b"VST3" or data[8:40].upper() != VITAL_ID.upper():
        raise ValueError("Expected a Vital VST3 preset.")
    position, = struct.unpack_from("<Q",data,40)
    if data[position:position+4] != b"List":
        raise ValueError("Missing VST3 chunk list.")
    count, = struct.unpack_from("<I",data,position+4)
    for i in range(count):
        name,offset,size = struct.unpack_from("<4sQQ",data,position+8+20*i)
        if name == b"Comp" and 48 <= offset <= offset+size <= position:
            return data[offset:offset+size]
    raise ValueError("Missing VST3 audio component.")


def state_parts(data):
    if (data[:4],data[16:20],data[24:28],data[32:36]) != (b"VstW",b"CcnK",b"FBCh",b"Vita"):
        raise ValueError("Unrecognized Vital 1.6 VST3 state layout.")
    if struct.unpack_from(">I",data,172)[0] != len(data)-176 or data[176:177] != b"{":
        raise ValueError("Unexpected Vital component length.")
    end = data.index(b"\0",176)
    return json.loads(data[176:end]),data[end:]


def container(comp):
    header = b"VST3"+struct.pack("<I",1)+VITAL_ID+struct.pack("<Q",48+len(comp))
    return (header+comp+b"List"+struct.pack("<I",2)+b"Comp"+struct.pack("<QQ",48,len(comp))+
            b"Cont"+struct.pack("<QQ",48+len(comp),0))


def export(plugin_path, patch_path, target):
    plugin = load_plugin(str(plugin_path))
    original = component(plugin.preset_data)
    init,tail = state_parts(original)
    patch = json.loads(patch_path.read_text(encoding="utf-8"))
    init.update(patch)
    payload = json.dumps(init,separators=(",",":"),allow_nan=False).encode()+tail
    header = bytearray(original[:176])
    struct.pack_into(">I",header,20,152+len(payload))
    struct.pack_into(">I",header,172,len(payload))
    plugin.preset_data = container(header+payload)
    result = plugin.preset_data
    restored,_ = state_parts(component(result))
    subset = ("env_1_attack","env_1_release","filter_1_cutoff","reverb_on","delay_on")
    if not all(np.isclose(restored["settings"][k],patch["settings"][k]) for k in subset):
        raise ValueError("Vital did not retain fitted controls.")
    def wave(state):
        return state["settings"]["wavetables"][0]["groups"][0]["components"][0]["keyframes"][0]["wave_data"]
    if wave(restored) != wave(patch):
        raise ValueError("Vital did not retain the fitted wavetable.")
    # Reload the returned plugin preset into another instance before writing it.
    second = load_plugin(str(plugin_path))
    second.preset_data = result
    audio = second([(bytes((0x90,67,95)),0.),(bytes((0x80,67,0)),.30)],
                   sample_rate=44100,duration=.65,num_channels=2,buffer_size=256)
    if not np.isfinite(audio).all() or np.max(abs(audio)) < 1e-5:
        raise ValueError("Vital VST3 produced silence or invalid samples after reopening.")
    target.write_bytes(result)
    return float(np.max(abs(audio)))
