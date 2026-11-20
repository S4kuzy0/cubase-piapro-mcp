"""Make an editable electronic arrangement from one local WAV."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
import soundfile as sf
from scipy import signal

from patches import fit, phrase
from score import DRUMS, RATE, Transcriber, percussion, split_keys, tempo, write_midi

MODEL_HASH = "2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec"


def digest(path):
    with open(path,"rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def read_voice(path):
    audio, rate = sf.read(path,dtype="float32",always_2d=True)
    divisor = math.gcd(rate,RATE)
    return signal.resample_poly(audio.mean(axis=1),RATE//divisor,rate//divisor)


def guide(output, tracks, bpm):
    text = [f"# Cubase 乐器轨导入\n\n新建空工程，速度设为 {bpm:g} BPM。所有文件从第 1 小节开始。"]
    for role in tracks:
        if not tracks[role]:
            continue
        if (output/"Cubase"/f"{role}.midiloop").exists():
            instrument = "sfizz" if role in DRUMS else "Vital"
            text.append(f"- {role}：将 Cubase/{role}.midiloop 拖到工程空白区域第 1 小节，载入 {instrument} 与对应乐段。")
        else:
            plugin = f"sfizz 并加载 Drums/{role}.sfz" if role in DRUMS else f"Vital 并加载 Vital/{role}.vital"
            text.append(f"- {role}：建立独立乐器轨，选择 {plugin}，把 MIDI/{role}.mid 拖入该轨。")
    text.append("\n双击乐段进入键盘编辑器。也可一次导入 Arrangement.mid 并自行路由其各轨。试听文件单独播放。导入完成后在 Cubase 中另存 .cpr。")
    (output/"Cubase 导入.md").write_text("\n".join(text),encoding="utf-8")


def run(source, target, config, override=None):
    info = sf.info(source)
    if info.channels not in (1,2) or info.frames < .5*info.samplerate:
        raise ValueError("Use at least half a second of mono or stereo audio.")
    if override is not None and not (20 <= override <= 400):
        raise ValueError("Choose a tempo between 20 and 400 BPM.")
    if digest(config["pitch_model"]) != MODEL_HASH:
        raise ValueError("The configured file is not the supported Basic Pitch ONNX model.")
    if target.exists():
        raise FileExistsError(f"Choose a new output directory: {target}")
    target.parent.mkdir(parents=True,exist_ok=True)
    target.mkdir()
    pending = target/"INCOMPLETE"
    pending.write_text("Conversion in progress. A failure leaves this marker.",encoding="utf-8")
    for folder in ("MIDI","Drums","Vital","Preview"):
        (target/folder).mkdir()
    duration = info.frames/info.samplerate
    report = {"source_sha256":digest(source),"source_seconds":duration,"tracks":{},
              "cubase_reopen_verified":False,"separation":"htdemucs, electronic instrumental roles"}
    tracks = {}
    with tempfile.TemporaryDirectory(dir=target.parent,prefix="wav-analysis-") as tmp:
        work = Path(tmp)
        child_env = os.environ.copy()
        child_env.pop("PYTHONPATH",None)
        subprocess.run([config["separation_python"],Path(__file__).with_name("separate.py"),
                        source,config["demucs_models"],work],env=child_env,check=True)
        drum_audio, drum_rate = sf.read(work/"drums.wav",always_2d=True,dtype="float32")
        mix = np.zeros((2,round(duration*RATE)),dtype=np.float32)
        for role in DRUMS:
            notes, sample = percussion(drum_audio,drum_rate,role)
            tracks[role] = notes
            report["tracks"][role] = {"notes":len(notes)}
            if sample is None:
                continue
            sf.write(target/"Drums"/f"{role}.wav",sample,drum_rate,subtype="PCM_24")
            (target/"Drums"/f"{role}.sfz").write_text(
                f"<region> sample={role}.wav key={DRUMS[role][2]} loop_mode=one_shot amp_veltrack=100\n",
                encoding="ascii")
            divisor = math.gcd(drum_rate,RATE)
            hit = signal.resample_poly(sample,RATE//divisor,drum_rate//divisor,axis=0).T
            part = np.zeros_like(mix)
            for note in notes:
                start = round(note.start*RATE)
                count = min(hit.shape[1],part.shape[1]-start)
                if count>0:
                    part[:,start:start+count] += hit[:,:count]*(note.velocity/127)**2
            mix += part
            sf.write(target/"Preview"/f"{role}.wav",part.T,RATE,subtype="FLOAT")
        bpm, basis = tempo(tracks["Kick"]) if override is None else (override,"provided")
        report.update(bpm=bpm,tempo_basis=basis)
        decoder = Transcriber(config["pitch_model"])
        # Vocals are a separate Demucs source; this renderer targets electronic instruments.
        voice = read_voice(work/"vocals.wav")
        instruments = read_voice(work/"other.wav")
        # Keep virtual-instrument lines misclassified as vocals in instrumental material.
        if config.get("instrumental",True):
            instruments += voice
        lead,pad = split_keys(instruments)
        for role,voice in (("Bass",read_voice(work/"bass.wav")),("Lead",lead),("Pad",pad)):
            print(f"Transcribing and fitting {role}",flush=True)
            notes = decoder.notes(voice,role)
            tracks[role] = notes
            preset,stats = fit(role,voice,notes,bpm)
            report["tracks"][role] = {"notes":len(notes),**stats}
            if preset is None:
                if notes:
                    raise ValueError(f"Insufficient voiced audio to fit {role}.")
                continue
            path = target/"Vital"/f"{role}.vital"
            path.write_text(json.dumps(preset,separators=(",",":"),allow_nan=False),encoding="utf-8")
            if config.get("vital_plugin"):
                from vst import export
                stats = report["tracks"][role]
                stats["vst3_reloaded_peak"] = export(config["vital_plugin"],path,path.with_suffix(".vstpreset"))
            # Audition from the serialized patch, with no access to original waveforms.
            sound = phrase(json.loads(path.read_text(encoding="utf-8")),bpm,notes,mix.shape[1])
            rms = float(np.sqrt(np.mean(sound**2)))
            if not np.isfinite(rms) or rms < 1e-7:
                raise RuntimeError(f"{role} patch did not render audible notes.")
            gain = min(4.,float(np.sqrt(np.mean(voice**2)))/rms)
            report["tracks"][role].update(preview_gain_db=round(20*math.log10(max(gain,1e-8)),2))
            mix += sound*gain
            sf.write(target/"Preview"/f"{role}.wav",sound.T*gain,RATE,subtype="FLOAT")
    for role,notes in tracks.items():
        write_midi(target/"MIDI"/f"{role}.mid",{role:notes},bpm,duration)
    if not any(tracks.values()):
        raise ValueError("No note events detected.")
    write_midi(target/"Arrangement.mid",tracks,bpm,duration)
    sf.write(target/"Preview"/"Mix.wav",(mix*min(1.,.82/max(1e-8,abs(mix).max()))).T,
             RATE,subtype="PCM_24")
    if config.get("sfizz_template"):
        subprocess.run([config["bridge_python"],Path(__file__).with_name("cubase_drums.py"),
                        target,config["sfizz_template"],str(bpm)],env=child_env,check=True)
    guide(target,tracks,bpm)
    (target/"analysis.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    pending.unlink()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav",nargs="?",type=Path)
    parser.add_argument("--config",required=True,type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--bpm",type=float)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    source = args.wav
    if source is None:
        from tkinter import Tk, filedialog
        root = Tk()
        root.withdraw()
        selected = filedialog.askopenfilename(title="选择要重建的 WAV",filetypes=[("Wave audio","*.wav")])
        root.destroy()
        if not selected:
            return
        source = Path(selected)
    target = args.out
    if target is None:
        parent = Path(config.get("output_root",source.parent))
        target = parent/(source.stem+" - Rebuild")
        index = 2
        while target.exists():
            target = parent/f"{source.stem} - Rebuild {index}"
            index += 1
    run(source.resolve(strict=True),target.resolve(),config,args.bpm)
    print(target.resolve(),flush=True)


if __name__ == "__main__":
    main()
