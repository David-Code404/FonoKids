"""Pruebas del módulo de evaluación (lógica pura, sin modelos).
Ejecutar desde la raíz:  .venv-fonokids\\Scripts\\python.exe -m unittest discover -s server/tests -v
"""
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import evaluacion as ev  # noqa: E402
import banco_fonemas as bf  # noqa: E402


def tono(seg=1.0, amp=0.3, sr=16000, ruido=0.0, semilla=1):
    t = np.arange(int(seg * sr)) / sr
    rng = np.random.default_rng(semilla)
    # señal con «sílabas» (envolvente que sube y baja) para que haya diferencia entre voz y silencio
    env = (np.sin(2 * np.pi * 3 * t) > 0).astype(np.float32)
    return (amp * env * np.sin(2 * np.pi * 220 * t) + ruido * rng.standard_normal(len(t))).astype(np.float32)


class Calidad(unittest.TestCase):
    def test_audio_normal_es_valido(self):
        self.assertTrue(ev.control_calidad(tono())["ok"])

    def test_silencio_o_muy_bajo(self):
        self.assertEqual(ev.control_calidad(tono(amp=0.004))["motivo"], "muy_bajo")

    def test_saturado(self):
        x = np.clip(tono(amp=3.0), -1, 1)
        self.assertEqual(ev.control_calidad(x)["motivo"], "saturado")

    def test_mucho_ruido(self):
        self.assertEqual(ev.control_calidad(tono(amp=0.15, ruido=0.12))["motivo"], "ruido")

    def test_demasiado_corto(self):
        self.assertEqual(ev.control_calidad(tono(seg=0.1))["motivo"], "muy_corto")

    def test_sin_voz_segun_vad(self):
        self.assertEqual(ev.control_calidad(tono(), voz_s=0.05)["motivo"], "sin_voz")


class Clasificacion(unittest.TestCase):
    def test_correcta(self):
        a = ev.analizar(list("sol"), [-0.1, -0.5, -0.1], list("sol"), {"ok": True}, "s")
        self.assertEqual(a["estado"], "correcta")
        self.assertEqual(a["errores"], [])

    def test_sustitucion_s_por_ch(self):
        a = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["tʃ", "o", "l"], {"ok": True}, "s")
        e = a["errores"][0]
        self.assertEqual((e["tipo"], e["esperado"], e["producido"], e["posicion"]), ("sustitucion", "s", "tʃ", "inicial"))
        self.assertEqual(a["estado"], "posible_sustitucion")
        self.assertIn("-6.5", e["evidencia"])

    def test_omision_de_l_en_plato(self):
        a = ev.analizar(["p", "l", "a", "t", "o"], [-0.2, -7.0, -0.3, -0.2, -0.1], ["p", "a", "t", "o"], {"ok": True}, "pl")
        self.assertEqual(a["errores"][0]["tipo"], "omision")
        self.assertEqual(a["errores"][0]["esperado"], "l")
        self.assertEqual(a["estado"], "posible_omision")

    def test_adicion_de_vocal_en_flor(self):
        a = ev.analizar(["f", "l", "o", "ɾ"], [-0.2, -0.3, -0.2, -0.4], ["f", "o", "l", "o", "ɾ"], {"ok": True}, "fl")
        self.assertIn("adicion", [e["tipo"] for e in a["errores"]])
        self.assertEqual(a["estado"], "requiere_revision")   # una adición solo con reconocimiento libre no se confirma sola

    def test_distorsion_por_puntaje_bajo_sin_sustitucion(self):
        a = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["s", "o", "l"], {"ok": True}, "s")
        self.assertEqual(a["errores"][0]["tipo"], "distorsion")
        self.assertEqual(a["estado"], "requiere_revision")   # una distorsión nunca se confirma sin revisión profesional

    def test_desacuerdo_no_es_error(self):
        # el reconocimiento oyó otra cosa pero el puntaje del fonema esperado es bueno: no se declara error
        a = ev.analizar(["m", "a", "n", "o"], [-0.3, -0.2, -0.5, -0.2], ["n", "a", "n", "o"], {"ok": True}, "m")
        self.assertEqual(a["errores"], [])
        self.assertEqual(a["avisos"][0]["aviso"], "desacuerdo")
        self.assertEqual(a["estado"], "requiere_revision")

    def test_vibrante_simple_y_multiple_no_se_confunden_solas(self):
        a = ev.analizar(["p", "e", "r", "o"], [-0.2, -0.2, -0.3, -0.2], ["p", "e", "ɾ", "o"], {"ok": True}, "r")
        self.assertEqual(a["errores"], [])
        self.assertEqual(a["avisos"][0]["aviso"], "vibrante_simple_multiple")

    def test_alofonos_no_son_error(self):
        a = ev.analizar(["b", "o", "k", "a"], [-0.2, -0.2, -0.2, -0.2], ["β", "o", "k", "a"], {"ok": True}, "b")
        self.assertEqual(a["estado"], "correcta")

    def test_calidad_mala_nunca_marca_error(self):
        a = ev.analizar(["s", "o", "l"], [-9, -9, -9], ["t", "o", "l"], {"ok": False, "motivo": "ruido"}, "s")
        self.assertEqual(a["estado"], "no_concluyente")

    def test_vibrante_se_alinea_sin_inventar_errores(self):
        # el modelo oyó «r» donde se esperaba «ɾ» y un ruido final: antes se contaba como adición + sustitución
        a = ev.analizar(["f", "l", "o", "ɾ"], [-0.2, -0.3, -0.2, -0.4], ["f", "l", "oː", "r", "e"], {"ok": True}, "fl")
        self.assertEqual(a["errores"], [])

    def test_consonantes_sueltas_del_reconocimiento_no_son_adicion(self):
        a = ev.analizar(["p", "l", "a", "t", "o"], [-0.2] * 5, ["p", "l", "a", "t", "r", "o"], {"ok": True}, "pl")
        self.assertEqual(a["estado"], "correcta")
        self.assertEqual(a["errores"], [])

    def test_reconocimiento_poco_fiable_no_acusa(self):
        a = ev.analizar(["f", "l", "o", "ɾ"], [-0.4, -3.5, -3.2, -2.5], ["f", "oː", "ɾ", "l", "ɔ", "d", "ə"], {"ok": True}, "fl")
        self.assertEqual([e["tipo"] for e in a["errores"] if e["tipo"] != "distorsion"], [])
        self.assertEqual(a["estado"], "requiere_revision")

    def test_no_concluyente_no_deja_errores_ni_avisos(self):
        a = ev.analizar(["s", "o", "l"], [None] * 3, [], {"ok": False, "motivo": "sin_voz"}, "s")
        self.assertEqual((a["estado"], a["errores"], a["avisos"]), ("no_concluyente", [], []))

    def test_estados_validos(self):
        for caso in (["s", "o", "l"], ["t", "o", "l"]):
            a = ev.analizar(["s", "o", "l"], [-4, -1, -0.1], caso, {"ok": True}, "s")
            self.assertIn(a["estado"], ev.ESTADOS)


class SegundaOpinion(unittest.TestCase):
    """El transcriptor de español como segunda opinión (evaluacion.integrar_transcripcion)."""

    def test_adicion_confirmada_por_los_dos_modelos(self):
        # «folor» por «flor»: el de fonemas oyó una vocal de más (pero con ruido al final) y el de español escribió «folor»
        a = ev.analizar(["f", "l", "o", "ɾ"], [-0.2, -0.3, -0.2, -0.4], ["f", "o", "l", "o", "r", "e"], {"ok": True}, "fl", ["f", "o", "l", "o", "ɾ"], "folor")
        self.assertEqual(a["estado"], "posible_adicion")
        self.assertEqual(a["errores"][0]["posicion"], "medial")
        self.assertIn("folor", a["errores"][0]["evidencia"])

    def test_omision_solo_con_el_transcriptor_pide_revision(self):
        # «libo» por «libro»: el de fonemas no lo confirma -> evidencia baja -> revisión profesional
        a = ev.analizar(["l", "i", "b", "ɾ", "o"], [-0.2, -0.3, -0.5, -2.0, -0.3], ["l", "i", "h", "i", "d", "v", "o"], {"ok": True}, "br", ["l", "i", "b", "o"], "libo")
        self.assertEqual([e["tipo"] for e in a["errores"] if e["tipo"] == "omision"], ["omision"])
        self.assertEqual(a["estado"], "requiere_revision")

    def test_si_el_transcriptor_oye_la_palabra_bien_no_se_acusa(self):
        a = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["tʃ", "o", "l"], {"ok": True}, "s", ["s", "o", "l"], "sol")
        self.assertFalse([e for e in a["errores"] if e["tipo"] == "sustitucion"])
        self.assertIn("desacuerdo_transcripcion", [v["aviso"] for v in a["avisos"]])
        self.assertEqual(a["estado"], "requiere_revision")

    def test_transcripcion_confusa_no_cuenta(self):
        a = ev.analizar(["p", "l", "a", "t", "o"], [-0.2] * 5, ["p", "l", "a", "t", "o"], {"ok": True}, "pl", ["r", "e", "l", "a", "k", "t", "o"], "relacto")
        self.assertEqual(a["estado"], "correcta")
        self.assertEqual(a["transcripcion"]["resultado"], "no_informativa")

    def test_sustitucion_se_refuerza_si_coinciden(self):
        sola = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["tʃ", "o", "l"], {"ok": True}, "s")
        con = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["tʃ", "o", "l"], {"ok": True}, "s", ["tʃ", "o", "l"], "chol")
        self.assertGreater(con["errores"][0]["confianza"], sola["errores"][0]["confianza"])
        self.assertEqual(con["estado"], "posible_sustitucion")

    def test_si_los_dos_notan_el_mismo_sonido_manda_el_tipo_del_transcriptor(self):
        # fonemas: «sustitución» de la R; transcriptor: «libo» (omisión de la R). Se toma la omisión.
        a = ev.analizar(["l", "i", "b", "ɾ", "o"], [-0.2, -0.3, -0.5, -7.0, -0.3], ["l", "i", "b", "d", "o"], {"ok": True}, "br", ["l", "i", "b", "o"], "libo")
        tipos = [e["tipo"] for e in a["errores"] if e["esperado"] == "ɾ"]
        self.assertEqual(tipos, ["omision"])
        self.assertEqual(a["estado"], "posible_omision")

    def test_sin_transcriptor_todo_sigue_igual(self):
        a = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["tʃ", "o", "l"], {"ok": True}, "s", None, None)
        self.assertIsNone(a["transcripcion"])
        self.assertEqual(a["estado"], "posible_sustitucion")


class Banco(unittest.TestCase):
    def test_sin_repetidos_y_con_todos_los_datos(self):
        b = bf.banco(lambda p: list(p))
        claves = [(x["palabra"], x["fonema"], x["posicion"]) for x in b]
        self.assertEqual(len(claves), len(set(claves)))
        for x in b:
            for k in ("palabra", "emoji", "fonema", "posicion", "silabas", "longitud", "dificultad", "edad_min", "ipa"):
                self.assertIsNotNone(x[k], (x["palabra"], k))

    def test_cubre_los_fonemas_pedidos(self):
        pedidos = {"p", "b", "m", "f", "t", "d", "s", "n", "l", "ɾ", "r", "ɲ", "tʃ", "ʝ", "k", "g", "x"}
        self.assertTrue(pedidos <= set(bf.fonemas_del_banco()))

    def test_no_se_fuerzan_posiciones_imposibles(self):
        b = bf.banco()
        for f in ("p", "m", "r", "ɲ", "tʃ", "ʝ"):
            self.assertNotIn("final", {x["posicion"] for x in b if x["fonema"] == f}, f)

    def test_la_posicion_declarada_es_real(self):
        """La palabra tiene de verdad ese fonema (por su letra) en esa posición. Los casos de letra distinta del sonido se revisan aparte."""
        letras = {"p": "p", "b": "bv", "m": "m", "f": "f", "t": "t", "d": "d", "n": "n", "l": "l", "ɲ": "ñ", "k": "ckq", "g": "g", "x": "jg"}
        quitar = str.maketrans("áéíóú", "aeiou")
        for x in bf.banco():
            if x["fonema"] in ("s", "ɾ", "r", "tʃ", "ʝ") or len(x["fonema"]) == 2:
                continue
            w = x["palabra"].lower().translate(quitar)
            pos = [i for i, c in enumerate(w) if c in letras[x["fonema"]]]
            self.assertTrue(pos, f"{x['palabra']} no tiene /{x['fonema']}/")
            if x["posicion"] == "inicial":
                self.assertEqual(pos[0], 0, x["palabra"])
            elif x["posicion"] == "final":
                self.assertEqual(pos[-1], len(w) - 1, x["palabra"])
            else:
                self.assertTrue(any(0 < i < len(w) - 1 for i in pos), x["palabra"])


class Almacen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ev.PREFIJO = "evtest_"            # tablas de prueba: no tocan los datos reales
        try:
            ev.borrar_tablas()
        except ev.SinBaseDeDatos:
            raise unittest.SkipTest("MySQL no está encendido: se omiten las pruebas de almacenamiento")

    @classmethod
    def tearDownClass(cls):
        try:
            ev.borrar_tablas()
        finally:
            ev.PREFIJO = "eval_"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def test_consentimiento_perfil_revision_y_borrado(self):
        n = ev.registrar_consentimiento("Jhojan", "Mamá", True, 7)
        self.assertTrue(n["consentimiento"])
        clave = ev.clave_nombre("Jhojan")
        sid = ev.crear_sesion(clave, 7)
        a1 = ev.analizar(["s", "o", "l"], [-6.5, -0.9, -0.05], ["tʃ", "o", "l"], {"ok": True}, "s")
        a2 = ev.analizar(["s", "o", "l"], [-0.1, -0.5, -0.1], ["s", "o", "l"], {"ok": True}, "s")
        a3 = ev.analizar(["t", "a", "s", "a"], [0, 0, 0, 0], ["t", "a", "s", "a"], {"ok": False, "motivo": "ruido"}, "s")
        ruta_audio = ev.guardar_audio(clave, b"RIFFfake", carpeta=self.tmp)
        p1 = ev.guardar_produccion(clave, sid, "repeticion", "sol", "s", "inicial", a1, {"ok": True}, ruta_audio)
        ev.guardar_produccion(clave, sid, "denominacion", "sol", "s", "inicial", a2, {"ok": True}, None)
        ev.guardar_produccion(clave, sid, "repeticion", "taza", "s", "medial", a3, {"ok": False}, None)
        pf = ev.perfil(clave)
        self.assertEqual(pf["resumen"]["producciones"], 3)
        self.assertEqual(pf["resumen"]["validas"], 2)            # la de ruido no cuenta como válida
        self.assertEqual(pf["resumen"]["correctas"], 1)
        self.assertEqual(pf["por_fonema"][0]["fonema"], "s")
        self.assertEqual(pf["tipos_de_error"]["sustitucion"], 1)
        self.assertTrue(pf["recomendaciones"])
        # el profesional corrige: la sustitución en realidad era correcta
        ev.revisar(p1, "correcta", "Se escucha bien")
        self.assertEqual(ev.perfil(clave)["resumen"]["correctas"], 2)
        # el audio guardado se lee igual y se puede eliminar
        self.assertEqual(ev.leer_audio(ruta_audio), b"RIFFfake")
        self.assertEqual(ev.eliminar_audios(clave), 1)
        self.assertFalse(os.path.exists(ruta_audio))
        ev.eliminar_nino(clave)
        self.assertEqual(ev.perfil(clave)["resumen"]["producciones"], 0)

    def test_audio_cifrado(self):
        from cryptography.fernet import Fernet
        os.environ["FONOKIDS_CLAVE_AUDIO"] = Fernet.generate_key().decode()
        try:
            ruta = ev.guardar_audio("x", b"datos secretos", carpeta=self.tmp)
            self.assertTrue(ruta.endswith(".enc"))
            with open(ruta, "rb") as h:
                self.assertNotIn(b"datos secretos", h.read())
            self.assertEqual(ev.leer_audio(ruta), b"datos secretos")
        finally:
            os.environ.pop("FONOKIDS_CLAVE_AUDIO", None)


if __name__ == "__main__":
    unittest.main()
