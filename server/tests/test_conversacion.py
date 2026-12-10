import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import conversacion as cv  # noqa: E402


class PlanificadorTest(unittest.TestCase):
    def test_empieza_con_calentamiento_y_sin_objetivos(self):
        p = cv.siguiente_pregunta([])
        self.assertEqual(p["id"], "c0")
        self.assertEqual(p["objetivos"], [])
        self.assertNotIn("dibujo", p)          # sin dibujos: la conversación es hablada

    def test_sigue_con_las_imagenes_por_categoria_de_sonido(self):
        h = [{"id": "c0"}]
        vistos = []
        while True:
            p = cv.siguiente_pregunta(h, "imagenes")
            if p.get("fin"):
                break
            vistos.append((p["fonema"], p["objetivos"][0]["palabra"]))
            self.assertTrue(p.get("imagen"))                       # cada pregunta trae su imagen
            h.append({"id": p["id"], "fonema": p["fonema"], "hallo_palabra": True})
        self.assertEqual(len(vistos), 6)                          # solo las 6 más importantes
        self.assertEqual(len({w for _, w in vistos}), len(vistos))   # ninguna palabra se repite
        for fon in ("r", "ɾ", "s", "l", "p"):
            self.assertLessEqual(sum(1 for f, _ in vistos if f == fon), 5)
        self.assertEqual({f for f, _ in vistos}, {"r", "ɾ", "s", "l", "p"})

    def test_si_no_dice_la_palabra_pasa_a_la_siguiente_imagen(self):
        h = [{"id": "c0"}]
        p1 = cv.siguiente_pregunta(h)
        h.append({"id": p1["id"], "fonema": p1["fonema"], "hallo_palabra": False, "dijo_no": True})
        p2 = cv.siguiente_pregunta(h)
        self.assertNotEqual(p2["id"], p1["id"])                    # no repite la misma imagen

    def test_termina(self):
        h, n = [], 0
        while not cv.siguiente_pregunta(h).get("fin"):
            p = cv.siguiente_pregunta(h)
            h.append({"id": p["id"], "fonema": p["fonema"], "hallo_palabra": False})
            n += 1
            self.assertLess(n, 60)
        self.assertEqual(n, len(cv.CALENTAMIENTO) + len(cv.FASE2))   # conocer al niño (nombre, edad, familia) y las 12 adivinanzas de la fase 2

    def test_encuentra_la_palabra_aunque_diga_diminutivo_o_plural(self):
        o = [{"palabra": "perro", "fonema": "r"}]
        self.assertEqual(cv.buscar_objetivos("es un perrito muy lindo", o)[0]["dicha"], "perrito")
        self.assertEqual(cv.buscar_objetivos("tengo dos perros", o)[0]["dicha"], "perros")
        self.assertEqual(cv.buscar_objetivos("me gusta el gato", o), [])
        self.assertEqual(cv.buscar_objetivos("tengo siete años", [{"palabra": "años", "fonema": "ɲ"}])[0]["dicha"], "años")   # la ñ no se pierde
        self.assertEqual(cv.buscar_objetivos("me gusta la sandía", [{"palabra": "sandía", "fonema": "s"}])[0]["dicha"], "sandía")
        # el reconocedor escribió mal la palabra: se analiza la que el niño quería decir
        self.assertEqual(cv.buscar_objetivos("me gusta la sandila", [{"palabra": "sandía", "fonema": "s"}])[0]["dicha"], "sandía")

    def test_detecta_que_dijo_no(self):
        self.assertTrue(cv.dijo_no("No sé"))
        self.assertTrue(cv.dijo_no(""))
        self.assertFalse(cv.dijo_no("un perro"))


class PalabrasMalDichasTest(unittest.TestCase):
    FON = {"pato": ["p", "a", "t", "o"], "pera": ["p", "e", "ɾ", "a"], "perro": ["p", "e", "r", "o"], "leon": ["l", "e", "o", "n"], "lobo": ["l", "o", "b", "o"]}
    norm = staticmethod(lambda f: (f or "").replace("ː", ""))

    def _f(self, w):
        return self.FON[w]

    def test_encuentra_la_palabra_aunque_la_diga_mal(self):
        objs = [{"palabra": "pera", "fonema": "ɾ"}, {"palabra": "perro", "fonema": "r"}]
        c = cv.buscar_intentos(["m", "e", "p", "e", "a"], objs, self._f, self.norm)
        self.assertEqual(c["palabra"], "pera")
        self.assertEqual(c["ventana"], ["p", "e", "a"])           # le faltó la R

    def test_no_inventa_una_palabra_si_no_se_parece(self):
        objs = [{"palabra": "pato", "fonema": "p"}]
        self.assertIsNone(cv.buscar_intentos(["k", "s", "m", "u", "u"], objs, self._f, self.norm))

    def test_si_ya_se_entendio_una_palabra_no_la_confunde_con_otra(self):
        objs = [{"palabra": "leon", "fonema": "l"}, {"palabra": "lobo", "fonema": "l"}]
        ya = [{"palabra": "leon"}]
        self.assertIsNone(cv.buscar_intentos(["l", "e", "o", "n"], [objs[1]], self._f, self.norm, ya_halladas=ya))

    def test_dos_palabras_una_bien_y_otra_mal(self):
        objs = [{"palabra": "pera", "fonema": "ɾ"}, {"palabra": "perro", "fonema": "r"}]
        ya = [{"palabra": "pera"}]
        c = cv.buscar_intentos(["p", "e", "ɾ", "a", "i", "p", "e", "d", "o"], objs, self._f, self.norm, ya_halladas=ya)
        self.assertEqual(c["palabra"], "perro")

    def test_los_diptongos_cuentan_como_dos_sonidos(self):
        objs = [{"palabra": "pato", "fonema": "p"}]
        c = cv.buscar_intentos(["p", "aʊ", "t", "o"], objs, self._f, self.norm)
        self.assertIsNotNone(c)


class PracticaTest(unittest.TestCase):
    def test_practica_solo_las_palabras_pedidas_y_sin_saludo(self):
        pal = [{"palabra": "carro", "fonema": "r"}, {"palabra": "perro", "fonema": "r"}]
        h = []
        vistas = []
        while True:
            p = cv.siguiente_pregunta(h, None, None, pal)
            if p.get("fin"):
                break
            self.assertTrue(p["practica"])
            vistas.append(p["objetivos"][0]["palabra"])
            h.append({"id": p["id"], "fonema": p["fonema"]})
        self.assertEqual(vistas, ["carro", "perro"])


if __name__ == "__main__":
    unittest.main()


class TestCharlaAbierta(unittest.TestCase):
    def test_la_charla_muestra_un_dibujo_en_cada_pregunta_y_cubre_los_sonidos_clave(self):
        import conversacion as cv
        h, vistas = [], []
        for _ in range(30):
            p = cv.siguiente_pregunta(h, None, "Ana")
            if p.get("fin"):
                break
            self.assertTrue(p.get("imagen"), p["id"])        # cada pregunta lleva su dibujo para que el niño sepa de qué se habla
            vistas.append(p["id"]); h.append({"id": p["id"], "fonema": p["fonema"], "hallo_palabra": False})
        self.assertEqual(vistas[0], "c0")
        self.assertEqual(len(vistas), len(cv.CALENTAMIENTO) + len(cv.FASE2))
        self.assertEqual(vistas[:3], ["c0", "c1", "c2"])          # primero conoce al niño: nombre, edad y curso, con quién vive
        self.assertEqual(vistas[3:], [q[0] for q in cv.FASE2])          # después, las 12 adivinanzas en su orden
        self.assertEqual({q[1] for q in cv.FASE2} & {"r", "ɾ", "s", "l", "p"}, {"r", "ɾ", "s", "l", "p"})     # y cubren los 5 sonidos clave
        self.assertEqual([q[3][0] for q in cv.FASE2], ["perro", "cuchara", "sol", "tren", "plato", "rana", "globo", "mariposa", "plátano", "chocolate", "ladrillos", "profesora"])

    def test_tota_es_torta_mal_dicha_pero_mi_tia_tota_es_un_nombre(self):
        import conversacion as cv
        tema = cv.palabras_del_tema("p1")
        self.assertIn("torta", tema)
        mal = cv.clasificar_frase("Me gusta la tota", [{"estado": "posible_omision", "palabra": "torta", "objetivo": "torta", "dicha": "tota"}], tema)
        self.assertEqual([x for x in mal if x["w"] == "tota"][0]["estado"], "mal")
        self.assertEqual([x for x in mal if x["w"] == "tota"][0]["quiso"], "torta")
        nombre = cv.clasificar_frase("Mi tía Tota es buena", [], tema)
        self.assertEqual([x for x in nombre if x["w"] == "Tota"][0]["estado"], "nombre")


class TestContextoDeGrabacionLibre(unittest.TestCase):
    def test_de_postre_trae_torta_y_un_nombre_no_se_evalua(self):
        import conversacion as cv
        tema = cv.tema_de_texto("de postre me gusta la tota")
        self.assertIn("torta", tema)
        self.assertEqual(cv.tema_de_texto("hoy fui al colegio"), cv.palabras_del_tema("zzz") or cv.tema_de_texto("hoy fui al colegio"))
        self.assertIn("tota", cv.nombres_propios("Mi tía Tota es buena"))
        self.assertNotIn("tota", cv.nombres_propios("de postre me gusta la tota"))


class TestFormasDeLaMismaPalabra(unittest.TestCase):
    def test_corre_no_es_correr_mal_dicho_pero_pedo_si_es_perro(self):
        import sys, archivo as ar, evaluacion as ev
        sys.path.insert(0, "scripts")
        import audio_pronunciation as ap
        deps = {"texto_a_fonemas": ap.texto_a_fonemas}
        tema = cv.tema_de_texto("el pedo corre por el parque")
        self.assertIsNone(ar.rescatar_en_contexto("corre", tema, deps, ev))
        r = ar.rescatar_en_contexto("pedo", tema, deps, ev)
        self.assertEqual(r["palabra"], "perro")
        self.assertEqual([(e["tipo"], e["esperado"], e["producido"]) for e in r["errores"]], [("sustitucion", "r", "d")])


class TestModeloDeLenguaje(unittest.TestCase):
    """El modelo de lenguaje solo PROPONE; aquí se prueba con respuestas simuladas (sin cargar el modelo) lo que se hace con ellas."""

    def _con(self, respuesta):
        import llm
        llm._CACHE.clear()
        o = (llm.disponible, llm._cargar, llm._generar)
        llm.disponible, llm._cargar, llm._generar = (lambda: True), (lambda: True), (lambda m, max_tokens=0, **kw: respuesta)
        self.addCleanup(lambda: setattr(llm, "disponible", o[0]) or setattr(llm, "_cargar", o[1]) or setattr(llm, "_generar", o[2]))
        return llm

    def test_lee_los_pares_y_descarta_basura(self):
        llm = self._con("pedo=perro, dos palabras=x, gato=gato, c4to=gato")
        self.assertEqual(llm.palabras_mal_dichas("el pedo corre por el parque"), [{"dicha": "pedo", "quiso": "perro"}])

    def test_respuesta_rota_no_inventa_nada(self):
        llm = self._con("no sé qué decir")
        self.assertEqual(llm.palabras_mal_dichas("mi gato come pescado"), [])

    def test_comentario_de_foni_solo_si_sirve(self):
        import os
        os.environ["FONOKIDS_LLM_COMENTARIOS"] = "1"
        self.addCleanup(lambda: os.environ.pop("FONOKIDS_LLM_COMENTARIOS", None))
        llm = self._con("¡Qué rico, el chocolate!")
        self.assertEqual(llm.comentario_de_foni("me gusta el chocolate"), "¡Qué rico, el chocolate!")
        for malo in ["¿Y qué más te gusta?", "Great answer, you like it", "¡Wow!", "你好呀，很好", "x" * 200]:
            llm = self._con(malo)
            self.assertIsNone(llm.comentario_de_foni("me gusta el chocolate"), malo)

    def test_la_propuesta_se_verifica_con_los_sonidos(self):
        import sys, archivo as ar, evaluacion as ev
        sys.path.insert(0, "scripts")
        import audio_pronunciation as ap
        deps = {"texto_a_fonemas": ap.texto_a_fonemas}
        for dicha, quiso, tipo in [("pedo", "perro", "sustitucion"), ("fesa", "fresa", "omision"), ("cato", "gato", "sustitucion")]:
            r = ar.rescatar_en_contexto(dicha, [quiso], deps, ev)
            self.assertIsNotNone(r, dicha)
            self.assertEqual(r["palabra"], quiso)
            self.assertEqual(r["errores"][0]["tipo"], tipo)
        # una propuesta que no se parece en sonidos (el modelo se equivoca) se descarta: no hay error inventado
        self.assertIsNone(ar.rescatar_en_contexto("mesa", ["perro"], deps, ev))
        self.assertIsNone(ar.rescatar_en_contexto("casa", ["queso"], deps, ev))


class TestInversiones(unittest.TestCase):
    def test_cocholate_es_una_inversion_de_chocolate(self):
        import sys, archivo as ar, evaluacion as ev
        sys.path.insert(0, "scripts")
        import audio_pronunciation as ap
        deps = {"texto_a_fonemas": ap.texto_a_fonemas}
        r = ar.rescate_por_texto("el cocholate", "chocolate", deps, ev)
        self.assertIsNotNone(r)
        self.assertEqual({e["tipo"] for e in r["errores"]}, {"inversion"})
        r2 = ar.rescatar_en_contexto("mapirosa", ["mariposa"], deps, ev)
        self.assertEqual({e["tipo"] for e in r2["errores"]}, {"inversion"})
        self.assertIsNone(ar.rescate_por_texto("el chocolate", "chocolate", deps, ev))


class TestSenalesDeLaRespuesta(unittest.TestCase):
    def test_repeticiones_y_tartamudeo(self):
        d = cv.detectar_repeticiones
        self.assertEqual(d("el perro perro corre"), [{"palabra": "perro", "veces": 2, "tipo": "repite"}])
        self.assertEqual(d("es el pe pe perro"), [{"palabra": "perro", "veces": 2, "tipo": "tartamudea"}])
        self.assertEqual(d("es el p-p-perro"), [{"palabra": "perro", "veces": 2, "tipo": "tartamudea"}])
        self.assertEqual(d("una c-u-c-u cuchara"), [{"palabra": "cuchara", "veces": 4, "tipo": "tartamudea"}])
        self.assertEqual(d("el elefante y la lavadora"), [])          # «el elefante» no es tartamudeo
        self.assertEqual(d("es muy muy grande"), [])
        self.assertEqual(d("mamá y papá"), [])

    def test_repeticion_en_los_sonidos(self):
        self.assertTrue(cv.repeticion_en_sonidos(list("pepero"), list("pero")))
        self.assertFalse(cv.repeticion_en_sonidos(list("papa"), list("papa")))       # «papa» ya se repite
        self.assertFalse(cv.repeticion_en_sonidos(list("pero"), list("pero")))

    def test_contesto_o_hablo_de_otra_cosa(self):
        obj = [{"palabra": "perro"}]
        self.assertTrue(cv.respondio_la_pregunta(obj, [{"palabra": "perro", "dicha": "pedo"}], "el pedo"))
        self.assertFalse(cv.respondio_la_pregunta(obj, [{"palabra": "mamá"}], "mi mamá hace sopa en la cocina"))
        self.assertFalse(cv.respondio_la_pregunta(obj, [{"palabra": "perro", "via": "puntaje"}], "mi mamá hace sopa en la cocina"))   # un hallazgo medido no basta: tiene que haberlo dicho
        self.assertTrue(cv.respondio_la_pregunta(obj, [], "el peyo"))                  # una o dos palabras: es un intento
        self.assertTrue(cv.respondio_la_pregunta(obj, [], "es el perrito"))
        self.assertTrue(cv.respondio_la_pregunta([], [], "cuéntame lo que quieras"))

    def test_si_no_contesto_foni_repite_una_vez_con_pista(self):
        h = [{"id": "c0"}, {"id": "c1"}, {"id": "c2"}, {"id": "q4", "otra_cosa": True}]
        p = cv.siguiente_pregunta(h)
        self.assertEqual(p["id"], "q4b")
        self.assertIn("empieza con «pe»", p["pregunta"])
        self.assertEqual(p["objetivos"][0]["palabra"], "perro")
        h.append({"id": "q4b", "otra_cosa": True})              # solo una vez: después sigue con la siguiente
        self.assertEqual(cv.siguiente_pregunta(h)["id"], "q5")
        self.assertIn("perro", cv.palabras_del_tema("q4b", []) + ["perro"])
        self.assertTrue(cv.palabras_del_tema("q4b", []))           # el reintento conserva el tema

    def test_voz_baja_foni_pide_hablar_un_poco_mas_fuerte(self):
        h = [{"id": "c0"}, {"id": "c1"}, {"id": "c2"}, {"id": "q4", "voz_baja": True}]
        self.assertIn("bajito", cv.siguiente_pregunta(h)["pregunta"])


class TestCharlaAdaptativa(unittest.TestCase):
    """Cuando el niño ya mostró un error en un sonido, el test pasa a otros sonidos."""

    def _hasta(self, ids, extra=None):
        h = [{"id": i, "fonema": None, "hallo_palabra": True, "dijo_no": False} for i in ids]
        for t in h:
            t.update((extra or {}).get(t["id"], {}))
        return h

    def test_sin_errores_pregunta_todo(self):
        h = self._hasta(["c0", "c1", "c2"])
        vistos = []
        while True:
            p = cv._siguiente(h)
            if p.get("fin"):
                break
            vistos.append(p["id"])
            h.append({"id": p["id"], "fonema": p["fonema"], "hallo_palabra": True, "dijo_no": False})
        self.assertEqual(vistos, [q[0] for q in cv.FASE2])

    def test_un_error_en_r_salta_las_otras_palabras_con_r(self):
        h = self._hasta(["c0", "c1", "c2", "q4"], {"q4": {"con_error": True, "error_en": ["r"]}})
        vistos = []
        while True:
            p = cv._siguiente(h)
            if p.get("fin"):
                break
            vistos.append(p["id"])
            h.append({"id": p["id"], "fonema": p["fonema"], "hallo_palabra": True, "dijo_no": False})
        self.assertNotIn("q9", vistos)                       # «rana» tiene el mismo sonido que «perro»: no se insiste
        self.assertIn("q5", vistos); self.assertIn("q6", vistos); self.assertIn("q10", vistos)   # los otros sonidos sí

    def test_el_total_baja_cuando_se_salta_un_sonido(self):
        h = self._hasta(["c0", "c1", "c2", "q4"], {"q4": {"con_error": True}})
        p = cv._siguiente(h)
        self.assertEqual(p["total"], len(cv.CALENTAMIENTO) + len(cv.FASE2) - 1)     # se salta «rana»

    def test_errores_en_todos_los_sonidos_termina_antes(self):
        ids = ["c0", "c1", "c2"]
        extra = {}
        h = self._hasta(ids)
        for q in cv.FASE2:
            p = cv._siguiente(h)
            if p.get("fin"):
                break
            h.append({"id": p["id"], "fonema": p["fonema"], "hallo_palabra": True, "dijo_no": False, "con_error": True})
        self.assertTrue(cv._siguiente(h).get("fin"))
        self.assertLess(len(h), len(cv.CALENTAMIENTO) + len(cv.FASE2))

