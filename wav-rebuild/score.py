"""Decode Basic Pitch on the source timeline and keep drum hits and chords editable."""
from dataclasses import dataclass
import math

import mido
import numpy as np
import onnxruntime as ort
from scipy import ndimage, signal

RATE = 22050
HOP = 256
WINDOW = 43844
STRIDE = WINDOW - 30 * HOP


@dataclass(frozen=True)
class Note:
    start: float
    end: float
    key: int
    velocity: int


def split_keys(mono):
    # Estimate time-persistent harmony using local spectral energy, in bounded blocks.
    lead = np.empty_like(mono)
    for start in range(0, len(mono), RATE * 16):
        stop = min(len(mono), start + RATE * 16)
        left, right = max(0, start - RATE), min(len(mono), stop + RATE)
        data = np.pad(mono[left:right], (0, max(0, 2048-(right-left))))
        _, _, spec = signal.stft(data, nperseg=2048, noverlap=1792)
        mag = abs(spec)
        bed = ndimage.percentile_filter(mag, 35, size=(1, 39), mode="nearest")
        mask = np.clip(1 - bed / np.maximum(mag, 1e-9), 0.05, 0.95)
        _, foreground = signal.istft(spec*mask, nperseg=2048, noverlap=1792)
        lead[start:stop] = foreground[start-left:stop-left]
    return lead, mono - lead


class Transcriber:
    def __init__(self, model):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.run = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])

    def notes(self, audio, role):
        peak = np.max(abs(audio))
        if peak < 1e-6:
            return []
        x = np.pad(audio * (0.85 / peak), (15*HOP, WINDOW)).astype("float32")
        spans = []
        for i in range(0, len(audio), STRIDE):
            frame, onset = self.run.run(["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
                                        {self.run.get_inputs()[0].name: x[None, i:i+WINDOW, None]})
            spans.append(np.stack((frame[0, 15:-15], onset[0, 15:-15])))
        activation, attack = np.concatenate(spans, axis=1)
        frame_time = STRIDE / (142 * RATE)
        duration = len(audio)/RATE
        result = []
        low, high = {"Bass": (23, 63), "Lead": (46, 104), "Pad": (37, 96)}[role]
        relevant = activation[:,low-21:high-20]
        if role in ("Bass","Lead"):
            # Trace a continuous line through polyphonic activations; short-lived
            # harmonics must outweigh the accumulated evidence for the current pitch.
            values = relevant[0].copy()
            parents = np.empty(relevant.shape,dtype=np.int16)
            pitches = np.arange(relevant.shape[1])
            penalty = .70+.055*np.minimum(abs(pitches[:,None]-pitches),12)
            np.fill_diagonal(penalty,0.)
            for frame in range(1,len(relevant)):
                paths = values[:,None]-penalty
                parents[frame] = paths.argmax(axis=0)
                values = paths[parents[frame],pitches]+relevant[frame]
            chosen = np.empty(len(relevant),dtype=int)
            chosen[-1] = values.argmax()
            for frame in range(len(relevant)-1,0,-1):
                chosen[frame-1] = parents[frame,chosen[frame]]
            mask = pitches[None,:] == chosen[:,None]
        else:
            cutoff = np.partition(relevant,-4,axis=1)[:,-4]
            mask = relevant >= np.maximum(cutoff,.46*relevant.max(axis=1))[:,None]
        for key in range(low, high+1):
            salience = activation[:, key-21]
            active = (salience > (0.26 if role == "Pad" else 0.22)) & mask[:,key-low]
            islands = np.flatnonzero(np.diff(np.r_[False, active, False]))
            for a, b in islands.reshape(-1, 2):
                peaks, _ = signal.find_peaks(attack[a:b, key-21], height=.5, prominence=.20, distance=5)
                edges = [a, *(a+p for p in peaks if p >= 5 and b-a-p >= 4), b]
                for begin, end in zip(edges, edges[1:]):
                    s, e = begin*frame_time, min(duration, end*frame_time)
                    conf = float(np.max(salience[begin:end]))
                    if e-s >= (0.16 if role == "Pad" else .046) and conf > .31:
                        result.append(Note(s, e, key, round(40+75*min(1, conf))))
        return sorted(result, key=lambda n: (n.start, n.key))


DRUMS = {"Kick": (32, 175, 36, .30), "Clap": (550, 3200, 39, .18),
         "Hats": (5500, 10200, 42, .12)}


def percussion(audio, sr, role):
    lo, hi, key, duration = DRUMS[role]
    sos = signal.butter(3, [lo, hi], btype="bandpass", fs=sr, output="sos")
    filtered = signal.sosfilt(sos, audio, axis=0)
    hop = max(1, round(sr*.005))
    padded = np.pad(filtered, ((0, (-len(filtered)) % hop), (0, 0)))
    energy = np.sqrt(np.mean(padded.reshape(-1, hop, audio.shape[1])**2, axis=(1,2)))
    if energy.max() < 1e-6:
        return [], None
    smoothing, spacing, fraction = {"Kick":(4,.16,.20),"Clap":(2,.09,.32),"Hats":(1,.065,.29)}[role]
    envelope = ndimage.gaussian_filter1d(energy,smoothing)
    threshold = max(1e-7,float(np.quantile(envelope,.995))*fraction)
    peaks = signal.find_peaks(np.r_[0.,envelope,0.], height=threshold, prominence=threshold*.85,
                              distance=round(spacing*sr/hop))[0]-1
    hits = []
    for peak in peaks:
        begin = max(0,peak-round(.13*sr/hop))
        quiet = np.flatnonzero(envelope[begin:peak] < .18*envelope[peak])
        onset = begin+quiet[-1]+1 if len(quiet) else begin+int(np.argmin(envelope[begin:peak+1]))
        if not hits or onset > hits[-1]:
            hits.append(onset)
    if not hits:
        return [], None
    notes = []
    strengths = [np.max(energy[p:p+max(1,round(.08*sr/hop))]) for p in hits]
    for p, strength in zip(hits,strengths,strict=True):
        start = max(0., (p-1)*hop/sr)
        notes.append(Note(start, min(len(audio)/sr,start+.07), key,
                          round(38+87*min(1.,strength/max(np.quantile(strengths,.92),1e-7)))))
    # Pick a strong hit with enough space before the next attack.
    gaps = np.diff(np.r_[hits, len(energy)])*hop/sr
    best = int(np.argmax(np.array(strengths)*np.minimum(1., gaps/duration)))
    pos = round(notes[best].start*sr)
    width = max(hop, round(min(duration, gaps[best])*sr))
    sample = filtered[pos:pos+width].copy()
    fade = min(len(sample), round(.015*sr))
    sample[-fade:] *= np.linspace(1.,0.,fade)[:,None]
    sample *= .75 / max(np.max(abs(sample)),1e-9)
    return notes, sample


def tempo(kicks):
    times = np.array([note.start for note in kicks])
    all_gaps = np.diff(times)
    gaps = all_gaps[(all_gaps >= .30) & (all_gaps <= .95)]
    if len(gaps) < 3:
        return 120., "default"
    center = np.median(gaps)
    steps = np.rint(all_gaps/center).astype(int)
    regular = (steps >= 1) & (np.abs(all_gaps-steps*center)<.055)
    periods = []
    for run in np.split(np.arange(len(times)),np.flatnonzero(~regular)+1):
        if len(run) >= 4:
            pulses = np.r_[0,np.cumsum(steps[run[:-1]])]
            periods.append((len(run),np.polyfit(pulses,times[run],1)[0]))
    period = max(periods)[1] if periods else center
    bpm = 60/float(period)
    bpm = round(bpm) if abs(bpm-round(bpm)) < .15 else round(bpm,1)
    return float(bpm), "kick intervals"


def write_midi(path, tracks, bpm, duration):
    ticks = 480
    file = mido.MidiFile(type=1, ticks_per_beat=ticks)
    us = mido.bpm2tempo(bpm)
    conductor = file.add_track("Tempo")
    conductor.append(mido.MetaMessage("set_tempo", tempo=us))
    tick = lambda sec: round(mido.second2tick(sec,ticks,us))
    finish = max(ticks, math.ceil(tick(duration)/ticks)*ticks)
    for name, notes in tracks.items():
        track = file.add_track(name)
        channel = 9 if name in DRUMS else {"Bass":0,"Lead":1,"Pad":2}[name]
        events = []
        for note in notes:
            start = min(finish-1,tick(note.start))
            end = min(finish,max(start+1,tick(note.end)))
            events.extend([(start,1,note.key,note.velocity), (end,0,note.key,0)])
        last = 0
        for position, on, key, velocity in sorted(events):
            track.append(mido.Message("note_on" if on else "note_off", channel=channel,
                                      note=key, velocity=velocity, time=position-last))
            last = position
        track.append(mido.MetaMessage("end_of_track",time=finish-last))
    file.save(path)
