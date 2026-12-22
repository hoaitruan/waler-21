import time
from pathlib import Path

import cv2
import numpy as np

from waler21.core.recorder import (
    AudioSource,
    RecordRegion,
    ScreenRecorder,
    _convert_raw_audio_to_48k_stereo_i16,
    get_fullscreen_region,
)


def test_record_region_even_alignment():
    reg = RecordRegion(10, 15, 321, 243).aligned_even()
    assert reg.width == 320
    assert reg.height == 242

    tiny = RecordRegion(0, 0, 19, 25).aligned_even()
    assert tiny.width == 64
    assert tiny.height == 64


def test_audio_format_conversion_float_and_resample():
    # Mono 44.1kHz float32 -> Stereo 48kHz int16
    src = (np.sin(np.linspace(0, 20, 441, dtype=np.float32)) * 0.5).tobytes()
    out = _convert_raw_audio_to_48k_stereo_i16(
        src,
        441,
        src_rate=44100,
        src_channels=1,
        bits_per_sample=32,
        is_float=True,
    )
    assert out.dtype == np.int16
    assert out.shape == (480, 2)
    assert np.array_equal(out[:, 0], out[:, 1])


def test_screen_recorder_region_and_audio_modes(tmp_path: Path):
    fs = get_fullscreen_region(1)
    assert fs.width >= 64 and fs.width % 2 == 0
    assert fs.height >= 64 and fs.height % 2 == 0

    recorder = ScreenRecorder()
    for aud in (AudioSource.SYSTEM, AudioSource.MIC, AudioSource.NONE):
        out_mp4 = tmp_path / f"rec_{aud.value}.mp4"
        recorder.start(
            out_mp4,
            region=RecordRegion(0, 0, 240, 160),
            audio_source=aud,
            fps=15,
        )
        time.sleep(0.25)
        assert recorder.toggle_pause() is True
        time.sleep(0.10)
        assert recorder.toggle_pause() is False
        time.sleep(0.20)
        res = recorder.stop()

        assert out_mp4.exists()
        assert out_mp4.stat().st_size > 1000
        assert res.frames_written >= 3
        assert res.width == 240 and res.height == 160

        cap = cv2.VideoCapture(str(out_mp4))
        assert cap.isOpened()
        cap.release()
