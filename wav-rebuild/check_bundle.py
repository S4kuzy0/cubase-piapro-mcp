"""Audition the actual VST3 state embedded in each Cubase MIDI Loop."""
import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import struct
from xml.etree import ElementTree as ET

import mido
import numpy as np
from pedalboard import load_plugin
import soundfile as sf

from vst import container


def loop_plugin(file, config):
    root = ET.parse(file)
    slot = root.find('.//member[@name="Synth Slot"]/member[@name="Plugin"]')
    name = slot.find('./string[@name="Plugin Name"]').get("value")
    raw = bytes.fromhex(slot.find('./bin[@name="audioComponent"]').text)
    if name == "Vital":
        return load_plugin(config["vital_plugin"]),container(raw)
    if name != "sfizz-multi":
        raise ValueError(f"Unknown instrument {name}")
    # Pedalboard on Windows faults inside sfizz-multi during construction, before
    # it receives state. Its stereo sibling accepts the same v5 SFZ payload.
    stereo = load_plugin(config["sfizz_plugin"],plugin_name="sfizz")
    index = 48+len(raw)
    data = b"VST3"+struct.pack("<I",1)+stereo.preset_data[8:40]+struct.pack("<Q",index)+raw
    data += (b"List"+struct.pack("<I",2)+b"Comp"+struct.pack("<QQ",48,len(raw))+
             b"Cont"+struct.pack("<QQ",index,0))
    return stereo,data


def check(directory, config):
    report = json.loads((directory/"analysis.json").read_text(encoding="utf-8"))
    sr = 44100
    length = report["source_seconds"]+.6
    mix = np.zeros((2,int(length*sr)),dtype="float32")
    results = {}
    for file in sorted((directory/"Cubase").glob("*.midiloop")):
        role = file.stem
        score = mido.MidiFile(directory/"MIDI"/f"{role}.mid")
        expected = Counter()
        events = []
        for track in score.tracks:
            time = 0
            active = defaultdict(deque)
            for msg in track:
                time += msg.time
                if msg.type not in ("note_on","note_off"):
                    continue
                seconds = mido.tick2second(time,score.ticks_per_beat,mido.bpm2tempo(report["bpm"]))
                events.append((bytes(msg.bytes()),seconds))
                if msg.type == "note_on" and msg.velocity:
                    active[(msg.channel,msg.note)].append((time,msg.velocity))
                else:
                    start,velocity = active[(msg.channel,msg.note)].popleft()
                    expected[start,time-start,msg.note,velocity,msg.channel] += 1
        root = ET.parse(file)
        observed = Counter()
        for note in root.findall('.//obj[@class="MMidiNote"]'):
            observed[tuple(int(note.find(f'./*[@name="{k}"]').get("value"))
                           for k in ("Start","Length","Data1","Data2","Channel"))] += 1
        if expected != observed:
            raise ValueError(f"{role}: note events differ from MIDI.")
        plugin,state = loop_plugin(file,config)
        plugin.preset_data = state
        def play(midi_events,seconds):
            return plugin(midi_events,sample_rate=sr,duration=seconds,num_channels=2,buffer_size=256,reset=True)
        audio = play(events,length)
        rms = np.sqrt(np.mean(audio**2))
        if not np.isfinite(audio).all() or rms<1e-7:
            raise ValueError(f"{role}: silent or invalid VST3 output.")
        result = {"notes":expected.total(),"vst3":plugin.name,"rms":float(rms)}
        if role in ("Lead","Bass","Pad"):
            def audition(key, duration):
                return play([(bytes((144,key,96)),0.),(bytes((128,key,0)),duration)],.85)
            low = audition(60,.18)
            high = audition(67,.18)
            held = audition(60,.61)
            different_pitch = float(np.sqrt(np.mean((high-low)**2)))
            gate = slice(round(.32*sr),round(.59*sr))
            different_gate = float(np.sqrt(np.mean((held[:,gate]-low[:,gate])**2)))
            if min(different_pitch,different_gate)<1e-5:
                raise ValueError(f"{role}: pitch or duration change had no measurable effect.")
            result.update(pitch_edit_rms=different_pitch,duration_edit_rms=different_gate)
        level = 10**(report["tracks"][role].get("preview_gain_db",0.)/20)
        mix[:,:min(audio.shape[1],mix.shape[1])] += audio[:,:mix.shape[1]]*level
        results[role] = result
        print(role,plugin.name,expected.total(),flush=True)
    if set(results) != {k for k,v in report["tracks"].items() if v["notes"]}:
        raise ValueError("The bundle is missing an instrument loop.")
    sf.write(directory/"Preview"/"VST3 Mix.wav",(mix*(.72/max(1.,np.max(abs(mix))))).T,
             sr,subtype="PCM_24")
    (directory/"vst3-check.json").write_text(json.dumps(results,indent=2),encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--config",type=Path,required=True)
    args = parser.parse_args()
    check(args.directory,json.loads(args.config.read_text(encoding="utf-8-sig")))
