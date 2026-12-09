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




class DistorsionDeSTest(unittest.TestCase):
    def test_vasho_se_marca_como_distorsion_de_la_s(self):
        # lo que oyó el reconocedor con «vasho»: «w ɑ5 tɕ u5» frente a «b a s o» (las vocales llevan tonos y variantes)
        e = ar.distorsion_de_s(["b", "a", "s", "o"], ["w", "ɑ5", "tɕ", "u5"])
        self.assertEqual(len(e), 1)
        self.assertEqual((e[0]["tipo"], e[0]["esperado"], e[0]["producido"], e[0]["posicion"]), ("distorsion", "s", "tɕ", "medial"))
        self.assertIn("ch", e[0]["evidencia"])

    def test_sh_y_th(self):
        self.assertIn("sh", ar.distorsion_de_s(["b", "a", "s", "o"], ["b", "a", "ʃ", "o"])[0]["evidencia"])
        self.assertIn("th", ar.distorsion_de_s(["s", "o", "p", "a"], ["θ", "o", "p", "a"])[0]["evidencia"])

    def test_s_bien_dicha_no_da_error(self):
        self.assertEqual(ar.distorsion_de_s(["b", "a", "s", "o"], ["b", "ɑ5", "s", "o"]), [])

    def test_sin_s_esperada_no_hay_error(self):
        self.assertEqual(ar.distorsion_de_s(["t", "o", "r", "t", "a"], ["t", "o", "ʃ", "t", "a"]), [])

    def test_otra_sustitucion_de_la_s_no_se_confunde(self):
        self.assertEqual(ar.distorsion_de_s(["s", "o", "p", "a"], ["t", "o", "p", "a"]), [])


class CorroboracionTest(unittest.TestCase):
    RESC = {"esperados": ["t", "o", "r", "t", "a"], "errores": [{"objetivo": True, "indice": 2}]}

    def test_acepta_si_el_reconocedor_de_sonidos_tambien_falla_en_ese_sonido(self):
        self.assertTrue(ar._corrobora(self.RESC, ["t", "o", "t", "a"]))

    def test_no_acepta_si_el_reconocedor_oye_bien_la_palabra(self):
        self.assertFalse(ar._corrobora(self.RESC, ["t", "ɔ5", "r", "t", "a"]))

    def test_no_acepta_sin_sonidos_reconocidos(self):
        self.assertFalse(ar._corrobora(self.RESC, []))


class JuezCombinadoTest(unittest.TestCase):
    MAL = {"scores": [-9.0, -8.0, -7.0, -6.0], "distancia": 0.8}
    BIEN = {"scores": [1.0, 2.0, 1.5, 2.5], "distancia": 0.0}

    def test_sin_modelo_de_audio_no_decide(self):
        self.assertIsNone(ar.juez_combinado(self.MAL, None))

    def test_sin_puntajes_no_decide(self):
        self.assertIsNone(ar.juez_combinado({"scores": [None], "distancia": 0.0}, {"prob": 0.9, "es_correcto": False}))

    def test_puntajes_malos_y_embeddings_de_error_dan_error(self):
        r = ar.juez_combinado(self.MAL, {"prob": 0.9, "es_correcto": False})
        self.assertTrue(r["hay_error"])

    def test_puntajes_buenos_y_embeddings_correctos_dan_correcta(self):
        r = ar.juez_combinado(self.BIEN, {"prob": 0.9, "es_correcto": True})
        self.assertFalse(r["hay_error"])


if __name__ == "__main__":
    unittest.main()
