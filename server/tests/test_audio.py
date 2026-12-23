import io

import av
import numpy as np
import pytest

from voicee.audio import CODECS, Encoder, RealtimeEncoder, alaw, mulaw, peaks, trim_silence

RATE = 24_000
TONE = (0.5 * np.sin(np.arange(RATE * 2) * 2 * np.pi * 440 / RATE)).astype(np.float32)


def decode(data) -> tuple[np.ndarray, int]:
    with av.open(data) as container:
        frames = [f.to_ndarray() for f in container.decode(audio=0)]
        return np.concatenate(frames, axis=1), container.streams.audio[0].codec_context.sample_rate


@pytest.mark.parametrize("fmt", ["wav", *CODECS])
@pytest.mark.parametrize("to_file", [True, False])
def test_formats_decode_to_the_right_length(fmt, to_file, tmp_path):
    path = tmp_path / "out.bin" if to_file else None
    encoder = Encoder(fmt, RATE, path)
    data = b"".join(encoder.encode(part) for part in np.array_split(TONE, 7))
    data += encoder.finish()
    samples, rate = decode(str(path) if path else io.BytesIO(data))
    assert samples.shape[1] / rate == pytest.approx(2, abs=0.12)


def test_streaming_sends_data_before_the_end():
    for fmt in ("mp3", "wav", "pcm", "aac", "flac", "opus"):
        assert Encoder(fmt, RATE).encode(TONE), fmt


def test_file_reports_exact_length(tmp_path):
    for fmt in ("wav", "mp3", "flac"):
        encoder = Encoder(fmt, RATE, tmp_path / fmt)
        encoder.encode(TONE)
        encoder.finish()
        with av.open(str(tmp_path / fmt)) as container:
            assert container.duration / 1e6 == pytest.approx(2, abs=0.08), fmt


@pytest.mark.parametrize(("ours", "codec"), [(mulaw, "pcm_mulaw"), (alaw, "pcm_alaw")])
def test_phone_codecs_match_ffmpeg(ours, codec):
    pcm = np.arange(-32768, 32768, dtype=np.int16)
    decoder = av.CodecContext.create(codec, "r")
    decoder.sample_rate = 8000
    decoder.layout = "mono"
    back = decoder.decode(av.Packet(ours(pcm)))[0].to_ndarray()[0].astype(int)
    error = np.abs(back - pcm.astype(int))
    # Both codecs keep about 5 significant bits.
    assert (error <= np.maximum(np.abs(pcm.astype(int)) * 0.04, 40)).all()


def test_resampling_in_pieces_keeps_length():
    encoder = RealtimeEncoder("pcm_s16le", RATE, 8000)
    out = b"".join(encoder.encode(p) for p in np.array_split(TONE, 13))
    out += encoder.encode(TONE[:0], last=True)
    assert len(out) // 2 == pytest.approx(16_000, abs=4)


def test_trim_and_peaks():
    padded = np.concatenate([np.zeros(RATE), TONE, np.zeros(RATE)]).astype(np.float32)
    assert len(trim_silence(padded, RATE)) / RATE == pytest.approx(2.08, abs=0.02)
    assert trim_silence(np.zeros(100, np.float32), RATE).size == 0
    outline = peaks(TONE)
    assert len(outline) == 240 and max(outline) == 1.0
