"""Fit native Vital presets against recorded notes using the open Vital engine."""
import base64
import json

import numpy as np
from scipy import signal
import vita

from score import RATE


def instrument(preset, bpm):
    engine = vita.Synth()
    engine.set_sample_rate(RATE)
    if not engine.load_json(json.dumps(preset)):
        raise ValueError("Vital engine rejected the generated preset.")
    engine.set_bpm(bpm)
    return engine


def cycle(audio, notes):
    observations = []
    for note in notes:
        start = round(note.start*RATE)
        clip = audio[start:min(round(note.end*RATE), start+4096)]
        if len(clip) < 400:
            continue
        spectrum = abs(np.fft.rfft(clip*np.hanning(len(clip)),8192))
        fundamental = 440*2**((note.key-69)/12)
        partials = np.zeros(48)
        for n in range(1,49):
            center = n*fundamental*8192/RATE
            radius = max(2, round(min(fundamental*.24, n*fundamental*.012+4)*8192/RATE))
            lo, hi = round(center)-radius, round(center)+radius+1
            if 1 <= lo < hi <= len(spectrum):
                peak = max(spectrum[lo:hi])
                floor = min(spectrum[lo],spectrum[hi-1])
                partials[n-1] = max(0.,peak-.6*floor)
        if partials.max() > 1e-7:
            observations.append(partials/partials.max())
    if not observations:
        return None
    harmonics = np.median(observations,axis=0)
    phase = np.arange(2048)/2048
    wave = sum(amp*np.sin(2*np.pi*(i+1)*phase) for i,amp in enumerate(harmonics))
    return (wave/max(abs(wave).max(),1e-8)).astype("<f4")


def features(audio):
    mono = audio.mean(axis=0) if audio.ndim == 2 else audio
    mono = np.pad(mono,(0,max(0,1024-len(mono))))
    _, _, spec = signal.stft(mono,fs=RATE,nperseg=1024,noverlap=768)
    magnitude = abs(spec)
    band_edges = np.unique(np.rint(np.geomspace(1,513,30)).astype(int))
    bands = np.array([np.mean(magnitude[a:b],axis=0) for a,b in zip(band_edges,band_edges[1:])])
    return np.log1p(90*bands/max(bands.max(),1e-8))


def distance(reference, sound):
    actual = features(sound)
    frames = min(reference.shape[1],actual.shape[1])
    return float(np.mean(abs(reference[:,:frames]-actual[:,:frames])))


def audio_note(engine, note, tail):
    duration = max(.015, note.end-note.start)
    return engine.render(note.key, note.velocity/127, duration, duration+tail)


def spread(items, limit):
    if len(items) <= limit:
        return list(items)
    return [items[i] for i in np.linspace(0,len(items)-1,limit,dtype=int)]


def phrase(preset, bpm, notes, frames, offset=0.):
    engine = instrument(preset,bpm)
    result = np.zeros((2,frames),dtype="float32")
    for note in notes:
        start = round((note.start-offset)*RATE)
        if not 0 <= start < frames:
            continue
        sound = audio_note(engine,note,.45)
        size = min(sound.shape[1],frames-start)
        result[:,start:start+size] += sound[:,:size]
    return result


def fit(role, audio, notes, bpm):
    # Keep late audio out of patch selection. Score unseen notes separately.
    boundary = len(audio)/RATE*.75
    boundary_frame = round(boundary * RATE)
    train = [n for n in notes if round(n.end * RATE) <= boundary_frame]
    held = [n for n in notes if round(n.start * RATE) >= boundary_frame]
    if not train:
        train, held, boundary = list(notes), [], len(audio)/RATE
    selected = spread(train,80)
    wave = cycle(audio,selected)
    if wave is None:
        return None, {"status":"insufficient voiced audio"}
    engine = vita.Synth()
    engine.load_init_preset()
    preset = json.loads(engine.to_json())
    preset.update(preset_name=role,preset_style=role,synth_version="1.5.5",
                  comments="Oscillator and envelope estimated from source audio.")
    settings = preset["settings"]
    for table in settings["wavetables"]:
        table["version"]="1.5.5"
    table = settings["wavetables"][0]
    table["name"] = role+" harmonics"
    table["groups"][0]["components"][0]["keyframes"] = [
        {"position":0,"wave_data":base64.b64encode(wave.tobytes()).decode("ascii")}]
    settings.update(osc_1_random_phase=0.,velocity_track=.65,beats_per_minute=bpm/60)
    examples = []
    for note in spread(train,7):
        start = round(note.start*RATE)
        stop = min(round(boundary*RATE),round((note.end+.12)*RATE))
        examples.append((note,features(audio[start:stop])))

    def loss():
        instance = instrument(preset,bpm)
        return float(np.mean([distance(ref,audio_note(instance,n,.12)) for n,ref in examples]))

    best = loss()
    first = best
    def choose(candidates):
        nonlocal best
        previous = {key:settings[key] for key in candidates[0]}
        winner = previous
        for parameters in candidates:
            settings.update(parameters)
            score = loss()
            if score < best:
                best,winner = score,parameters
        settings.update(winner)

    choose([{"env_1_attack":a**.25,"env_1_release":r**.25,"env_1_decay":.6**.25,
             "env_1_sustain":s} for a in (.002,.028,.10) for r,s in ((.04,.82),(.18,.58))])
    choose([{"filter_1_on":1.,"filter_1_cutoff":cut,"filter_1_keytrack":.5}
            for cut in (70.,86.,100.)])
    choose([{"osc_1_unison_voices":voices,"osc_1_unison_detune":detune}
            for voices,detune in ((2.,1.7),(4.,2.8))])
    choose([{"delay_on":1.,"delay_sync":0.,"delay_frequency":float(np.log2(bpm/60/fraction)),
             "delay_feedback":.24,"delay_dry_wet":wet} for fraction in (.25,.5,.75) for wet in (.09,.23)])
    choose([{"reverb_on":1.,"reverb_dry_wet":wet,"reverb_decay_time":decay}
            for wet,decay in ((.10,-.8),(.22,.25))])
    offset = round(boundary*RATE)
    report = {"training_notes":len(train),"evaluation_notes":len(held),"fit_end_seconds":boundary,
              "initial_training_distance":first,"fitted_training_distance":best,
              "delay_enabled":bool(settings["delay_on"]),"reverb_enabled":bool(settings["reverb_on"])}
    if held and offset<len(audio):
        test = phrase(preset,bpm,held,len(audio)-offset,boundary)
        report["held_phrase_distance"] = distance(features(audio[offset:]),test)
    return preset,report
