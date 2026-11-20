"""Run the local Demucs model in its own Python environment."""
import math
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from scipy.signal import resample_poly


def separate(source, repository, directory):
    try:
        from demucs.apply import apply_model
        from demucs.pretrained import get_model
    except ImportError:
        import audio_separator
        sys.path.insert(0, str(Path(audio_separator.__file__).parent / "separator" / "uvr_lib_v5"))
        from demucs.apply import apply_model
        from demucs.pretrained import get_model

    model = get_model("htdemucs", repo=Path(repository)).eval()
    rate = model.samplerate
    audio, sr = sf.read(source, always_2d=True, dtype="float32")
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    if sr != rate:
        factor = math.gcd(rate, sr)
        audio = resample_poly(audio, rate // factor, sr // factor, axis=0)
    if not np.isfinite(audio).all() or np.max(np.abs(audio)) < 1e-7:
        raise ValueError("The selected audio is silent or contains invalid samples.")
    stereo = torch.from_numpy(audio.T.copy())
    center = stereo.mean()
    scale = stereo.std().clamp_min(1e-7)
    torch.set_num_threads(4)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Demucs on {device}", flush=True)
    with torch.inference_mode():
        stems = apply_model(model, ((stereo-center)/scale)[None], device=device,
                            shifts=0, split=True, overlap=0.25)[0].cpu().numpy()
    for name, stem in zip(model.sources, stems, strict=True):
        sf.write(Path(directory) / f"{name}.wav", stem.T * float(scale), rate, subtype="FLOAT")


if __name__ == "__main__":
    separate(*sys.argv[1:])
