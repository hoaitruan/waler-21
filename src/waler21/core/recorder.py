"""Zero-dependency native screen & audio recorder (Region / Fullscreen -> H.264 + AAC MP4).

On Windows 10/11:
  - Video: `mss` screen capture -> Windows Media Foundation `IMFSinkWriter` H.264 (.mp4)
  - Audio: Windows Core Audio WASAPI (`mmdevapi` / `IAudioClient`):
      * `AudioSource.SYSTEM`: Internal PC playback only (`eRender` + `AUDCLNT_STREAMFLAGS_LOOPBACK`)
      * `AudioSource.MIC`: External microphone only (`eCapture`)
      * `AudioSource.BOTH`: Live mix of internal system audio + external microphone
      * `AudioSource.NONE`: Silent video track only
On Linux/macOS (or fallback): OpenCV `mp4v` VideoWriter.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
import uuid
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import cv2
import mss
import numpy as np


class AudioSource(str, Enum):
    SYSTEM = "system"  # Internal computer audio only (WASAPI Loopback)
    MIC = "mic"        # External microphone audio only
    BOTH = "both"      # Mix of system audio + microphone
    NONE = "none"      # Mute (video only)


@dataclass(frozen=True)
class RecordRegion:
    """Physical pixel bounding box on the virtual desktop."""

    left: int
    top: int
    width: int
    height: int

    def aligned_even(self) -> RecordRegion:
        """Ensure width & height are even >= 64 for H.264 YUV420 encoding."""
        w = max(64, int(self.width) - (int(self.width) % 2))
        h = max(64, int(self.height) - (int(self.height) % 2))
        return RecordRegion(int(self.left), int(self.top), w, h)


@dataclass
class RecordingResult:
    output_path: Path
    duration_sec: float
    frames_written: int
    audio_source: AudioSource
    width: int
    height: int


def get_fullscreen_region(monitor_index: int = 1) -> RecordRegion:
    """Return physical bounds of primary monitor (1) or combined virtual desktop (0)."""
    with mss.mss() as sct:
        idx = monitor_index if 0 <= monitor_index < len(sct.monitors) else 1
        mon = sct.monitors[idx]
        return RecordRegion(
            left=int(mon["left"]),
            top=int(mon["top"]),
            width=int(mon["width"]),
            height=int(mon["height"]),
        ).aligned_even()


# ---------------------------------------------------------------------------
# Windows COM / WASAPI / Media Foundation structures (zero external packages)
# ---------------------------------------------------------------------------

class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, guid_str: str = "{00000000-0000-0000-0000-000000000000}") -> None:
        b = uuid.UUID(guid_str).bytes_le
        super().__init__(
            int.from_bytes(b[0:4], "little"),
            int.from_bytes(b[4:6], "little"),
            int.from_bytes(b[6:8], "little"),
            (ctypes.c_ubyte * 8)(*b[8:16]),
        )


class _WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class _WAVEFORMATEXTENSIBLE(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("Format", _WAVEFORMATEX),
        ("wValidBitsPerSample", wintypes.WORD),
        ("dwChannelMask", wintypes.DWORD),
        ("SubFormat", _GUID),
    ]


def _com_call(ptr: ctypes.c_void_p, index: int, restype, *argtypes):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn_type = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    fn = fn_type(vtbl[index])
    return lambda *args: fn(ptr, *args)


def _com_release(ptr: ctypes.c_void_p | None) -> None:
    if ptr is not None and ptr.value:
        _com_call(ptr, 2, wintypes.ULONG)()
        ptr.value = None


# WASAPI GUIDs & constants
_CLSID_MMDeviceEnumerator = _GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_IMMDeviceEnumerator = _GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
_IID_IAudioClient = _GUID("{1CB9AD4C-DBFA-4c32-B178-C2F568A703B2}")
_IID_IAudioCaptureClient = _GUID("{C8ADBD64-E71E-48a0-A4DE-185C395CD317}")
_KSDATAFORMAT_SUBTYPE_IEEE_FLOAT = _GUID("{00000003-0000-0010-8000-00aa00389b71}")
_AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
_AUDCLNT_BUFFERFLAGS_SILENT = 0x2

# Media Foundation GUIDs
_MF_MT_MAJOR_TYPE = _GUID("{48EBA18E-F8C9-4687-BF11-0A74C9F96A8F}")
_MF_MT_SUBTYPE = _GUID("{F7E34C9A-42E8-4714-B74B-CB29D72C35E5}")
_MF_MT_AVG_BITRATE = _GUID("{20332624-FB0D-4D9E-BD0D-CBF6786C102E}")
_MF_MT_INTERLACE_MODE = _GUID("{E2724BB8-E676-4806-B4B2-A8D6EFB44CCD}")
_MF_MT_FRAME_SIZE = _GUID("{1652C33D-D6B2-4012-B834-72030849A37D}")
_MF_MT_FRAME_RATE = _GUID("{C459A2E8-3D2C-4E44-B132-FEE5156C7BB0}")
_MF_MT_PIXEL_ASPECT_RATIO = _GUID("{C6376A1E-8D0A-4027-BE45-6D9A0AD39BB6}")
_MF_MT_AUDIO_NUM_CHANNELS = _GUID("{37E48BF5-645E-4C5B-89DE-ADA9E29B696A}")
_MF_MT_AUDIO_SAMPLES_PER_SECOND = _GUID("{5FAEEAE7-0290-4C31-9E8A-C534F68D9DBA}")
_MF_MT_AUDIO_BITS_PER_SAMPLE = _GUID("{F2DEB57F-40FA-4764-AA33-ED4F2D1FF669}")
_MF_MT_AUDIO_AVG_BYTES_PER_SECOND = _GUID("{1AAB75C8-CFEF-451C-AB95-AC034B8E1731}")
_MF_MT_AUDIO_BLOCK_ALIGNMENT = _GUID("{322DE230-9EEB-43BD-AB7A-FF412251541D}")

_MFMediaType_Video = _GUID("{73646976-0000-0010-8000-00AA00389B71}")
_MFMediaType_Audio = _GUID("{73647561-0000-0010-8000-00AA00389B71}")
_MFVideoFormat_H264 = _GUID("{34363248-0000-0010-8000-00AA00389B71}")
_MFVideoFormat_RGB32 = _GUID("{00000016-0000-0010-8000-00AA00389B71}")
_MFAudioFormat_AAC = _GUID("{00001610-0000-0010-8000-00AA00389B71}")
_MFAudioFormat_PCM = _GUID("{00000001-0000-0010-8000-00AA00389B71}")


def _convert_raw_audio_to_48k_stereo_i16(
    raw: bytes,
    n_frames: int,
    *,
    src_rate: int,
    src_channels: int,
    bits_per_sample: int,
    is_float: bool,
) -> np.ndarray:
    """Convert arbitrary WASAPI PCM/IEEE-float packet to (M, 2) int16 @ 48,000 Hz."""
    if n_frames <= 0 or not raw:
        return np.empty((0, 2), dtype=np.int16)

    if is_float and bits_per_sample == 32:
        samples = np.frombuffer(raw, dtype=np.float32).reshape(n_frames, src_channels)
        f_samples = np.clip(samples, -1.0, 1.0)
    elif bits_per_sample == 16:
        samples = np.frombuffer(raw, dtype=np.int16).reshape(n_frames, src_channels)
        f_samples = samples.astype(np.float32) / 32768.0
    elif bits_per_sample == 32:
        samples = np.frombuffer(raw, dtype=np.int32).reshape(n_frames, src_channels)
        f_samples = samples.astype(np.float32) / 2147483648.0
    else:
        return np.zeros((n_frames, 2), dtype=np.int16)

    # Channel mapping -> stereo
    if src_channels == 1:
        stereo = np.column_stack([f_samples[:, 0], f_samples[:, 0]])
    elif src_channels == 2:
        stereo = f_samples
    else:
        stereo = f_samples[:, :2]

    # Resample to 48000 Hz if needed via fast linear interpolation
    target_rate = 48000
    if src_rate != target_rate and src_rate > 0:
        out_len = max(1, int(round(n_frames * (target_rate / float(src_rate)))))
        x_old = np.linspace(0.0, 1.0, n_frames, endpoint=False)
        x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
        left = np.interp(x_new, x_old, stereo[:, 0])
        right = np.interp(x_new, x_old, stereo[:, 1])
        stereo = np.column_stack([left, right])

    return np.clip(stereo * 32767.0, -32768.0, 32767.0).astype(np.int16)


class _WASAPIEndpointStream:
    """Captures live audio packets from either Windows playback loopback or external mic."""

    def __init__(self, *, loopback: bool) -> None:
        self.loopback = loopback
        self._p_enum = ctypes.c_void_p()
        self._p_dev = ctypes.c_void_p()
        self._p_client = ctypes.c_void_p()
        self._p_capture = ctypes.c_void_p()
        self._pwfx_ptr: ctypes.c_void_p | None = None
        self.sample_rate = 48000
        self.channels = 2
        self.bits = 32
        self.block_align = 8
        self.is_float = True
        self.available = False

    def open(self) -> bool:
        if sys.platform != "win32":
            return False
        ole32 = ctypes.WinDLL("ole32")
        hr = ole32.CoCreateInstance(
            ctypes.byref(_CLSID_MMDeviceEnumerator),
            None,
            23,
            ctypes.byref(_IID_IMMDeviceEnumerator),
            ctypes.byref(self._p_enum),
        )
        if hr != 0:
            return False

        # eRender = 0 (system audio loopback), eCapture = 1 (external microphone)
        data_flow = 0 if self.loopback else 1
        hr_dev = _com_call(
            self._p_enum, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
        )(data_flow, 0, ctypes.byref(self._p_dev))
        if hr_dev != 0:
            self.close()
            return False

        hr_act = _com_call(
            self._p_dev,
            3,
            ctypes.c_long,
            ctypes.POINTER(_GUID),
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )(ctypes.byref(_IID_IAudioClient), 23, None, ctypes.byref(self._p_client))
        if hr_act != 0:
            self.close()
            return False

        pwfx = ctypes.POINTER(_WAVEFORMATEX)()
        if _com_call(
            self._p_client, 8, ctypes.c_long, ctypes.POINTER(ctypes.POINTER(_WAVEFORMATEX))
        )(ctypes.byref(pwfx)) != 0:
            self.close()
            return False

        self._pwfx_ptr = ctypes.cast(pwfx, ctypes.c_void_p)
        wfx = pwfx.contents
        self.sample_rate = int(wfx.nSamplesPerSec)
        self.channels = int(wfx.nChannels)
        self.bits = int(wfx.wBitsPerSample)
        self.block_align = int(wfx.nBlockAlign)
        if wfx.wFormatTag == 3:
            self.is_float = True
        elif wfx.wFormatTag == 0xFFFE:
            wfxe = ctypes.cast(pwfx, ctypes.POINTER(_WAVEFORMATEXTENSIBLE)).contents
            self.is_float = bytes(wfxe.SubFormat) == bytes(_KSDATAFORMAT_SUBTYPE_IEEE_FLOAT)
        else:
            self.is_float = False

        flags = _AUDCLNT_STREAMFLAGS_LOOPBACK if self.loopback else 0
        hr_init = _com_call(
            self._p_client,
            3,
            ctypes.c_long,
            ctypes.c_int,
            wintypes.DWORD,
            ctypes.c_int64,
            ctypes.c_int64,
            ctypes.c_void_p,
            ctypes.c_void_p,
        )(0, flags, 10_000_000, 0, pwfx, None)
        if hr_init != 0:
            self.close()
            return False

        hr_srv = _com_call(
            self._p_client, 14, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)
        )(ctypes.byref(_IID_IAudioCaptureClient), ctypes.byref(self._p_capture))
        if hr_srv != 0:
            self.close()
            return False

        if _com_call(self._p_client, 10, ctypes.c_long)() != 0:
            self.close()
            return False

        self.available = True
        return True

    def drain_48k_stereo(self) -> np.ndarray:
        """Drain all queued packets and return (N, 2) int16 @ 48 kHz."""
        if not self.available or not self._p_capture.value:
            return np.empty((0, 2), dtype=np.int16)

        chunks: list[np.ndarray] = []
        pkt_len = wintypes.UINT(0)
        get_next = _com_call(self._p_capture, 5, ctypes.c_long, ctypes.POINTER(wintypes.UINT))
        get_buf = _com_call(
            self._p_capture,
            3,
            ctypes.c_long,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.UINT),
            ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.POINTER(ctypes.c_uint64),
        )
        rel_buf = _com_call(self._p_capture, 4, ctypes.c_long, wintypes.UINT)

        while get_next(ctypes.byref(pkt_len)) == 0 and pkt_len.value > 0:
            p_data = ctypes.c_void_p()
            n_frames = wintypes.UINT(0)
            flags = wintypes.DWORD(0)
            dev_pos = ctypes.c_uint64(0)
            qpc_pos = ctypes.c_uint64(0)
            if get_buf(
                ctypes.byref(p_data),
                ctypes.byref(n_frames),
                ctypes.byref(flags),
                ctypes.byref(dev_pos),
                ctypes.byref(qpc_pos),
            ) != 0:
                break
            nf = int(n_frames.value)
            try:
                if nf > 0:
                    if flags.value & _AUDCLNT_BUFFERFLAGS_SILENT or not p_data.value:
                        out_nf = max(1, int(round(nf * (48000.0 / max(1, self.sample_rate)))))
                        chunks.append(np.zeros((out_nf, 2), dtype=np.int16))
                    else:
                        raw = ctypes.string_at(p_data.value, nf * self.block_align)
                        chunks.append(
                            _convert_raw_audio_to_48k_stereo_i16(
                                raw,
                                nf,
                                src_rate=self.sample_rate,
                                src_channels=self.channels,
                                bits_per_sample=self.bits,
                                is_float=self.is_float,
                            )
                        )
            finally:
                rel_buf(nf)

        if not chunks:
            return np.empty((0, 2), dtype=np.int16)
        return np.vstack(chunks)

    def close(self) -> None:
        if self._p_client.value and self.available:
            try:
                _com_call(self._p_client, 11, ctypes.c_long)()  # Stop
            except Exception:
                pass
        self.available = False
        _com_release(self._p_capture)
        _com_release(self._p_client)
        _com_release(self._p_dev)
        _com_release(self._p_enum)
        if self._pwfx_ptr is not None and self._pwfx_ptr.value:
            ctypes.WinDLL("ole32").CoTaskMemFree(self._pwfx_ptr)
            self._pwfx_ptr = None


class ScreenRecorder:
    """Asynchronous low-overhead screen + audio recorder (Region or Fullscreen)."""

    AUDIO_RATE = 48000
    AUDIO_CH = 2

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop_ev = threading.Event()
        self._pause_ev = threading.Event()
        self._started_ev = threading.Event()
        self._active = False
        self._paused = False
        self._start_perf = 0.0
        self._paused_accum = 0.0
        self._pause_begin = 0.0
        self._result: RecordingResult | None = None
        self._error: Exception | None = None
        self.current_region: RecordRegion | None = None
        self.current_audio: AudioSource = AudioSource.SYSTEM
        self.output_path: Path | None = None

    @property
    def is_recording(self) -> bool:
        return self._active

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def elapsed_sec(self) -> float:
        if not self._active:
            return 0.0
        now = self._pause_begin if self._paused else time.perf_counter()
        return max(0.0, now - self._start_perf - self._paused_accum)

    def start(
        self,
        output_path: Path,
        *,
        region: RecordRegion | None = None,
        audio_source: AudioSource = AudioSource.SYSTEM,
        fps: int = 24,
    ) -> None:
        if self._active:
            raise RuntimeError("A screen recording is already in progress")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        reg = (region or get_fullscreen_region(1)).aligned_even()
        self.current_region = reg
        self.current_audio = audio_source
        self.output_path = output_path
        self._result = None
        self._error = None
        self._stop_ev.clear()
        self._pause_ev.clear()
        self._started_ev.clear()
        self._paused = False
        self._paused_accum = 0.0
        self._active = True

        target = self._record_win32_mf if sys.platform == "win32" else self._record_cv2_fallback
        self._thread = threading.Thread(
            target=target,
            args=(output_path, reg, audio_source, max(5, min(60, fps))),
            name="waler21-screen-recorder",
            daemon=True,
        )
        self._thread.start()
        self._started_ev.wait(timeout=3.0)
        if self._error is not None:
            self._active = False
            raise self._error

    def toggle_pause(self) -> bool:
        if not self._active:
            return False
        if not self._paused:
            self._paused = True
            self._pause_begin = time.perf_counter()
            self._pause_ev.set()
        else:
            self._paused_accum += max(0.0, time.perf_counter() - self._pause_begin)
            self._paused = False
            self._pause_ev.clear()
        return self._paused

    def stop(self) -> RecordingResult:
        if not self._active:
            if self._result is not None:
                return self._result
            raise RuntimeError("Recorder is not running")
        if self._paused:
            self.toggle_pause()
        self._stop_ev.set()
        if self._thread is not None:
            self._thread.join(timeout=8.0)
        self._active = False
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result

    # ------------------------------------------------------------------
    # Windows Media Foundation H.264 + AAC + WASAPI Loopback/Mic Engine
    # ------------------------------------------------------------------
    def _record_win32_mf(
        self,
        out_mp4: Path,
        reg: RecordRegion,
        audio_source: AudioSource,
        fps: int,
    ) -> None:
        ole32 = ctypes.WinDLL("ole32")
        mfplat = ctypes.WinDLL("mfplat")
        mfreadwrite = ctypes.WinDLL("mfreadwrite")

        ole32.CoInitializeEx(None, 0)
        mf_started = False
        writer = ctypes.c_void_p()
        v_out = ctypes.c_void_p()
        v_in = ctypes.c_void_p()
        a_out = ctypes.c_void_p()
        a_in = ctypes.c_void_p()
        sys_stream: _WASAPIEndpointStream | None = None
        mic_stream: _WASAPIEndpointStream | None = None

        try:
            if mfplat.MFStartup(0x00020070, 0) != 0:
                raise RuntimeError("MFStartup failed")
            mf_started = True

            mfplat.MFCreateMediaType.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
            mfplat.MFCreateMediaType.restype = ctypes.c_long
            mfplat.MFCreateMemoryBuffer.argtypes = [wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
            mfplat.MFCreateMemoryBuffer.restype = ctypes.c_long
            mfplat.MFCreateSample.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
            mfplat.MFCreateSample.restype = ctypes.c_long
            mfreadwrite.MFCreateSinkWriterFromURL.argtypes = [
                wintypes.LPCWSTR,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_void_p),
            ]
            mfreadwrite.MFCreateSinkWriterFromURL.restype = ctypes.c_long

            def set_guid(mt, key, val):
                if _com_call(mt, 24, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.POINTER(_GUID))(
                    ctypes.byref(key), ctypes.byref(val)
                ) != 0:
                    raise RuntimeError("IMFAttributes::SetGUID failed")

            def set_u32(mt, key, val):
                if _com_call(mt, 21, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.c_uint32)(
                    ctypes.byref(key), int(val)
                ) != 0:
                    raise RuntimeError("IMFAttributes::SetUINT32 failed")

            def set_u64(mt, key, hi, lo):
                packed = (int(hi) << 32) | (int(lo) & 0xFFFFFFFF)
                if _com_call(mt, 22, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.c_uint64)(
                    ctypes.byref(key), packed
                ) != 0:
                    raise RuntimeError("IMFAttributes::SetUINT64 failed")

            out_mp4.unlink(missing_ok=True)
            if mfreadwrite.MFCreateSinkWriterFromURL(str(out_mp4), None, None, ctypes.byref(writer)) != 0:
                raise RuntimeError(f"Could not create MP4 sink writer at {out_mp4}")

            w, h = reg.width, reg.height
            # Dynamic crisp bitrate (~4–10 Mbps scaled to resolution)
            bitrate = max(1_800_000, min(12_000_000, int(w * h * fps * 0.14)))

            mfplat.MFCreateMediaType(ctypes.byref(v_out))
            set_guid(v_out, _MF_MT_MAJOR_TYPE, _MFMediaType_Video)
            set_guid(v_out, _MF_MT_SUBTYPE, _MFVideoFormat_H264)
            set_u32(v_out, _MF_MT_AVG_BITRATE, bitrate)
            set_u32(v_out, _MF_MT_INTERLACE_MODE, 2)
            set_u64(v_out, _MF_MT_FRAME_SIZE, w, h)
            set_u64(v_out, _MF_MT_FRAME_RATE, fps, 1)
            set_u64(v_out, _MF_MT_PIXEL_ASPECT_RATIO, 1, 1)

            v_stream = wintypes.DWORD(0)
            if _com_call(writer, 3, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))(
                v_out, ctypes.byref(v_stream)
            ) != 0:
                raise RuntimeError("Failed to add H.264 video stream")

            mfplat.MFCreateMediaType(ctypes.byref(v_in))
            set_guid(v_in, _MF_MT_MAJOR_TYPE, _MFMediaType_Video)
            set_guid(v_in, _MF_MT_SUBTYPE, _MFVideoFormat_RGB32)
            set_u32(v_in, _MF_MT_INTERLACE_MODE, 2)
            set_u64(v_in, _MF_MT_FRAME_SIZE, w, h)
            set_u64(v_in, _MF_MT_FRAME_RATE, fps, 1)
            set_u64(v_in, _MF_MT_PIXEL_ASPECT_RATIO, 1, 1)
            if _com_call(writer, 4, ctypes.c_long, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)(
                v_stream.value, v_in, None
            ) != 0:
                raise RuntimeError("Failed to configure RGB32 video input")

            # Open requested WASAPI endpoint(s)
            has_audio = False
            a_stream = wintypes.DWORD(0)
            if audio_source in (AudioSource.SYSTEM, AudioSource.BOTH):
                s = _WASAPIEndpointStream(loopback=True)
                if s.open():
                    sys_stream = s
            if audio_source in (AudioSource.MIC, AudioSource.BOTH):
                m = _WASAPIEndpointStream(loopback=False)
                if m.open():
                    mic_stream = m

            if sys_stream is not None or mic_stream is not None:
                mfplat.MFCreateMediaType(ctypes.byref(a_out))
                set_guid(a_out, _MF_MT_MAJOR_TYPE, _MFMediaType_Audio)
                set_guid(a_out, _MF_MT_SUBTYPE, _MFAudioFormat_AAC)
                set_u32(a_out, _MF_MT_AUDIO_SAMPLES_PER_SECOND, self.AUDIO_RATE)
                set_u32(a_out, _MF_MT_AUDIO_NUM_CHANNELS, self.AUDIO_CH)
                set_u32(a_out, _MF_MT_AUDIO_BITS_PER_SAMPLE, 16)
                set_u32(a_out, _MF_MT_AUDIO_AVG_BYTES_PER_SECOND, 20000)  # 160 kbps AAC
                if _com_call(writer, 3, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD))(
                    a_out, ctypes.byref(a_stream)
                ) == 0:
                    mfplat.MFCreateMediaType(ctypes.byref(a_in))
                    set_guid(a_in, _MF_MT_MAJOR_TYPE, _MFMediaType_Audio)
                    set_guid(a_in, _MF_MT_SUBTYPE, _MFAudioFormat_PCM)
                    set_u32(a_in, _MF_MT_AUDIO_SAMPLES_PER_SECOND, self.AUDIO_RATE)
                    set_u32(a_in, _MF_MT_AUDIO_NUM_CHANNELS, self.AUDIO_CH)
                    set_u32(a_in, _MF_MT_AUDIO_BITS_PER_SAMPLE, 16)
                    set_u32(a_in, _MF_MT_AUDIO_BLOCK_ALIGNMENT, self.AUDIO_CH * 2)
                    set_u32(a_in, _MF_MT_AUDIO_AVG_BYTES_PER_SECOND, self.AUDIO_RATE * self.AUDIO_CH * 2)
                    if _com_call(writer, 4, ctypes.c_long, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)(
                        a_stream.value, a_in, None
                    ) == 0:
                        has_audio = True

            if _com_call(writer, 5, ctypes.c_long)() != 0:
                raise RuntimeError("IMFSinkWriter::BeginWriting failed")

            def write_sample(stream_idx: int, payload: bytes, ts_100ns: int, dur_100ns: int) -> None:
                if not payload:
                    return
                buf = ctypes.c_void_p()
                mfplat.MFCreateMemoryBuffer(len(payload), ctypes.byref(buf))
                p_dst = ctypes.c_void_p()
                max_l = wintypes.DWORD()
                cur_l = wintypes.DWORD()
                _com_call(
                    buf,
                    3,
                    ctypes.c_long,
                    ctypes.POINTER(ctypes.c_void_p),
                    ctypes.POINTER(wintypes.DWORD),
                    ctypes.POINTER(wintypes.DWORD),
                )(ctypes.byref(p_dst), ctypes.byref(max_l), ctypes.byref(cur_l))
                ctypes.memmove(p_dst.value, payload, len(payload))
                _com_call(buf, 4, ctypes.c_long)()
                _com_call(buf, 6, ctypes.c_long, wintypes.DWORD)(len(payload))

                sample = ctypes.c_void_p()
                mfplat.MFCreateSample(ctypes.byref(sample))
                _com_call(sample, 42, ctypes.c_long, ctypes.c_void_p)(buf)
                _com_call(sample, 36, ctypes.c_long, ctypes.c_int64)(ts_100ns)
                _com_call(sample, 38, ctypes.c_long, ctypes.c_int64)(dur_100ns)
                _com_call(writer, 6, ctypes.c_long, wintypes.DWORD, ctypes.c_void_p)(stream_idx, sample)
                _com_release(sample)
                _com_release(buf)

            self._start_perf = time.perf_counter()
            self._started_ev.set()

            frame_interval = 1.0 / float(fps)
            frame_dur_100ns = int(round(10_000_000 / float(fps)))
            frames_written = 0
            audio_frames_written = 0
            bbox = {"left": reg.left, "top": reg.top, "width": w, "height": h}

            with mss.mss() as sct:
                next_tick = self._start_perf
                while not self._stop_ev.is_set():
                    if self._pause_ev.is_set():
                        # Discard incoming audio while paused so timestamps stay continuous
                        if sys_stream:
                            sys_stream.drain_48k_stereo()
                        if mic_stream:
                            mic_stream.drain_48k_stereo()
                        time.sleep(0.03)
                        next_tick = time.perf_counter()
                        continue

                    now = time.perf_counter()
                    rel_sec = max(0.0, now - self._start_perf - self._paused_accum)
                    v_ts_100ns = int(round(rel_sec * 10_000_000))

                    shot = sct.grab(bbox)
                    # mss.grab().raw is BGRA top-down; MF RGB32 expects bottom-up BGRA
                    bgra = np.frombuffer(shot.raw, dtype=np.uint8).reshape(h, w, 4)
                    bottom_up = np.ascontiguousarray(np.flipud(bgra))
                    write_sample(v_stream.value, bottom_up.tobytes(), v_ts_100ns, frame_dur_100ns)
                    frames_written += 1

                    if has_audio:
                        pcm_chunk = self._drain_and_sync_audio(
                            sys_stream,
                            mic_stream,
                            target_elapsed_sec=rel_sec,
                            already_written_frames=audio_frames_written,
                        )
                        if len(pcm_chunk) > 0:
                            a_ts = int(round((audio_frames_written / float(self.AUDIO_RATE)) * 10_000_000))
                            a_dur = int(round((len(pcm_chunk) / float(self.AUDIO_RATE)) * 10_000_000))
                            write_sample(a_stream.value, pcm_chunk.tobytes(), a_ts, max(1, a_dur))
                            audio_frames_written += len(pcm_chunk)

                    next_tick += frame_interval
                    sleep_for = next_tick - time.perf_counter()
                    if sleep_for > 0.001:
                        time.sleep(sleep_for)
                    elif sleep_for < -0.25:
                        next_tick = time.perf_counter()

            total_dur = max(0.05, time.perf_counter() - self._start_perf - self._paused_accum)
            _com_call(writer, 11, ctypes.c_long)()  # Finalize MP4 moov atom
            self._result = RecordingResult(
                output_path=out_mp4,
                duration_sec=total_dur,
                frames_written=frames_written,
                audio_source=audio_source if has_audio else AudioSource.NONE,
                width=w,
                height=h,
            )
        except Exception as exc:
            self._error = exc
            self._started_ev.set()
        finally:
            if sys_stream is not None:
                sys_stream.close()
            if mic_stream is not None:
                mic_stream.close()
            for ptr in (v_out, v_in, a_out, a_in, writer):
                _com_release(ptr)
            if mf_started:
                mfplat.MFShutdown()

    def _drain_and_sync_audio(
        self,
        sys_stream: _WASAPIEndpointStream | None,
        mic_stream: _WASAPIEndpointStream | None,
        *,
        target_elapsed_sec: float,
        already_written_frames: int,
    ) -> np.ndarray:
        sys_pcm = sys_stream.drain_48k_stereo() if sys_stream is not None else np.empty((0, 2), dtype=np.int16)
        mic_pcm = mic_stream.drain_48k_stereo() if mic_stream is not None else np.empty((0, 2), dtype=np.int16)

        # Pad silent system loopback gaps when no PC app is emitting audio packets
        expected_total = int(round(target_elapsed_sec * self.AUDIO_RATE))
        deficit = expected_total - (already_written_frames + max(len(sys_pcm), len(mic_pcm)))

        if sys_stream is not None and mic_stream is None:
            if len(sys_pcm) == 0 and deficit > int(self.AUDIO_RATE * 0.04):
                return np.zeros((deficit, 2), dtype=np.int16)
            return sys_pcm

        if mic_stream is not None and sys_stream is None:
            if len(mic_pcm) == 0 and deficit > int(self.AUDIO_RATE * 0.06):
                return np.zeros((deficit, 2), dtype=np.int16)
            return mic_pcm

        # Both system + mic active: mix cleanly in int32 without clipping
        n = max(len(sys_pcm), len(mic_pcm))
        if n == 0:
            if deficit > int(self.AUDIO_RATE * 0.04):
                return np.zeros((deficit, 2), dtype=np.int16)
            return np.empty((0, 2), dtype=np.int16)

        mix = np.zeros((n, 2), dtype=np.int32)
        if len(sys_pcm) > 0:
            mix[: len(sys_pcm)] += sys_pcm.astype(np.int32)
        if len(mic_pcm) > 0:
            mix[: len(mic_pcm)] += mic_pcm.astype(np.int32)
        return np.clip(mix, -32768, 32767).astype(np.int16)

    # ------------------------------------------------------------------
    # POSIX / Fallback OpenCV mp4v Video Recorder
    # ------------------------------------------------------------------
    def _record_cv2_fallback(
        self,
        out_mp4: Path,
        reg: RecordRegion,
        _audio_source: AudioSource,
        fps: int,
    ) -> None:
        w, h = reg.width, reg.height
        vw = cv2.VideoWriter(str(out_mp4), cv2.VideoWriter_fourcc(*"mp4v"), float(fps), (w, h))
        if not vw.isOpened():
            self._error = RuntimeError(f"Could not open fallback VideoWriter for {out_mp4}")
            self._started_ev.set()
            return

        self._start_perf = time.perf_counter()
        self._started_ev.set()
        frames_written = 0
        interval = 1.0 / float(fps)
        bbox = {"left": reg.left, "top": reg.top, "width": w, "height": h}
        try:
            with mss.mss() as sct:
                next_tick = self._start_perf
                while not self._stop_ev.is_set():
                    if self._pause_ev.is_set():
                        time.sleep(0.03)
                        next_tick = time.perf_counter()
                        continue
                    shot = sct.grab(bbox)
                    bgra = np.frombuffer(shot.raw, dtype=np.uint8).reshape(h, w, 4)
                    vw.write(bgra[:, :, :3])
                    frames_written += 1
                    next_tick += interval
                    rem = next_tick - time.perf_counter()
                    if rem > 0.001:
                        time.sleep(rem)
            dur = max(0.05, time.perf_counter() - self._start_perf - self._paused_accum)
            self._result = RecordingResult(
                output_path=out_mp4,
                duration_sec=dur,
                frames_written=frames_written,
                audio_source=AudioSource.NONE,
                width=w,
                height=h,
            )
        except Exception as exc:
            self._error = exc
        finally:
            vw.release()
