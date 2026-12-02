import os
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import archivo as ar  # noqa: E402


def _voz(seg, sr=16000):
    t = np.arange(int(seg * sr)) / sr
    return (0.3 * np.sin(2 * np.pi * 180 * t) * (1 + 0.5 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


class ArchivoTest(unittest.TestCase):
    def test_parte_en_frases_en_las_pausas(self):
        sil = np.zeros(int(0.8 * 16000), dtype=np.float32)
        x = np.concatenate([_voz(5), sil, _voz(5), sil, _voz(4)])
        segs = ar.partir(x)
        self.assertGreaterEqual(len(segs), 1)
        for a, b in segs:
            self.assertLessEqual((b - a) / 16000, 12.5)
        self.assertGreaterEqual(sum(b - a for a, b in segs) / 16000, 12)

    def test_ninguna_frase_pasa_del_maximo_aunque_no_haya_pausas(self):
        x = _voz(40)
        for a, b in ar.partir(x):
            self.assertLessEqual((b - a) / 16000, 12.1)

    def test_un_silencio_no_da_frases(self):
        self.assertEqual(ar.partir(np.zeros(16000 * 5, dtype=np.float32)), [])

    def test_extrae_el_audio_de_un_wav_y_lo_deja_en_16k_mono(self):
        x = _voz(2, 44100)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as t:
            ruta = t.name
        try:
            with wave.open(ruta, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(44100)
                w.writeframes((x * 32767).astype(np.int16).tobytes())
            y = ar.extraer_audio_16k(ruta)
            self.assertAlmostEqual(len(y) / 16000, 2.0, delta=0.1)
            self.assertGreater(float(np.abs(y).max()), 0.2)
        finally:
            os.remove(ruta)

    def test_un_archivo_roto_da_un_error_claro(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as t:
            t.write(b"esto no es un video")
            ruta = t.name
        try:
            with self.assertRaises(ar.SinAudio):
                ar.extraer_audio_16k(ruta)
        finally:
            os.remove(ruta)


if __name__ == "__main__":
    unittest.main()
