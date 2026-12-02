"""Segundo intento con el dataset de Mendeley: en vez de usar los 1024 números del embedding (muchos para tan pocas grabaciones), se usan POCOS RASGOS que ya mide el
análisis fonético del proyecto cuando se sabe la palabra pedida: puntajes por sonido (GOP), parecido entre lo esperado y lo que oyó el modelo, y cuántos sonidos
faltan, sobran o cambian. Con eso se entrena un clasificador pequeño (correcta / error) y se evalúa por GRUPOS, solo con grabaciones originales, comparando con
(1) un modelo que siempre dice la clase más común y (2) las reglas actuales del proyecto (evaluacion.clasificar).

Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\entrenar_rasgos_mendeley.py
"""
import collections
import json
import os
import sys

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "server"))
CACHE = os.path.join(RAIZ, "data", "externo_mendeley_rasgos.json")
SALIDA_MODELO = os.path.join(RAIZ, "models", "errores_mendeley_rasgos.joblib")
SALIDA_METRICAS = os.path.join(RAIZ, "scripts", "_tmp", "metricas_rasgos.json")
NOMBRES = ["n", "min", "media", "desv", "bajo2", "bajo4", "primero", "ultimo", "min_extremos", "dist", "n_del", "n_sub", "n_ins", "reglas_error", "reglas_conf"]


def rasgos(wav, palabra, modelo, fe, vocab, dev):
    import audio_pronunciation as ap
    import evaluacion as ev
    r = ap.score_pronunciation(wav, palabra, modelo, fe, vocab, dev)
    sc = np.array([s if s is not None else -12.0 for s in r["scores"]], dtype=float)
    esp = [ev.norm(f) for f in r["fonemas"]]
    libre = r["reconocido_libre"].split()
    ops = ev.alinear([("R" if f in ("r", "ɾ") else f) for f in esp], [("R" if ev.norm(f) in ("r", "ɾ") else ev.norm(f)) for f in libre])
    errores, _ = ev.clasificar(esp, list(r["scores"]), libre, None)
    return [len(sc), sc.min(), sc.mean(), sc.std(), float((sc < -2).mean()), float((sc < -4).mean()), sc[0], sc[-1], min(sc[0], sc[-1]), r["distancia_normalizada"],
            sum(1 for t, _, _ in ops if t == "del"), sum(1 for t, _, _ in ops if t == "sub"), sum(1 for t, _, _ in ops if t == "ins"),
            len(errores), max([e.get("confianza", 0) for e in errores] or [0.0])]


def main():
    import entrenar_mendeley as em
    import probar_mendeley as pm
    filas = em.listar()
    # la palabra pedida sale del nombre del archivo: sonido_tipo_PALABRA_producida_posicion
    util = []
    for f in filas:
        meta = pm.parsear(os.path.basename(f["ruta"]))
        if meta and meta["objetivo"].isalpha():
            util.append({**f, "palabra": meta["objetivo"]})
    print(f"{len(util)} de {len(filas)} audios con palabra pedida; originales: {sum(1 for f in util if not f['aumentada'])}", flush=True)
    if os.path.exists(CACHE):
        X = {k: v for k, v in json.load(open(CACHE, encoding="utf-8")).items()}
    else:
        X = {}
    if len(X) < len(util):
        import torch
        from audio_pronunciation import load_model
        modelo, fe, vocab, dev = load_model("cuda" if torch.cuda.is_available() else "cpu")
        for i, f in enumerate(util):
            if f["ruta"] in X:
                continue
            try:
                X[f["ruta"]] = rasgos(f["ruta"], f["palabra"], modelo, fe, vocab, dev)
            except Exception as e:
                X[f["ruta"]] = None
            if i % 50 == 0:
                print(f"  rasgos {i}/{len(util)}", flush=True)
        json.dump(X, open(CACHE, "w", encoding="utf-8"))
    util = [f for f in util if X.get(f["ruta"]) is not None]
    A = np.array([X[f["ruta"]] for f in util], dtype=float)
    y = np.array(["correcta" if f["tipo"] == "correcta" else "error" for f in util])
    g = np.array([f["grupo"] for f in util])
    orig = np.array([not f["aumentada"] for f in util])
    print(f"{len(util)} audios con rasgos; originales: {int(orig.sum())}; correctas {int((y[orig]=='correcta').sum())} / errores {int((y[orig]=='error').sum())}", flush=True)

    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import confusion_matrix, f1_score
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    def reglas(A_):                       # lo que dicen hoy las reglas del proyecto: error si encontraron algún error
        return np.where(A_[:, NOMBRES.index("reglas_error")] > 0, "error", "correcta")

    modelos = {"logistica": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=2000, class_weight="balanced")),
               "arbol_boosting": lambda: GradientBoostingClassifier(n_estimators=60, max_depth=2, learning_rate=0.1, random_state=0)}
    base = collections.Counter(y[orig]).most_common(1)[0][1] / int(orig.sum())
    res = {"n_originales": int(orig.sum()), "base_clase_mas_comun": round(base, 3)}
    p_reg = reglas(A)
    res["reglas_actuales"] = {"exactitud": round(float(np.mean(p_reg[orig] == y[orig])), 3), "f1_macro": round(float(f1_score(y[orig], p_reg[orig], average="macro")), 3),
                              "matriz": confusion_matrix(y[orig], p_reg[orig], labels=["correcta", "error"]).tolist()}
    for nombre, fab in modelos.items():
        pred = np.full(len(y), "", dtype=object)
        for tr, te in GroupKFold(n_splits=5).split(A, y, g):
            pred[te] = fab().fit(A[tr], y[tr]).predict(A[te])
        res[nombre] = {"exactitud": round(float(np.mean(pred[orig] == y[orig])), 3), "f1_macro": round(float(f1_score(y[orig], pred[orig], average="macro")), 3),
                       "matriz": confusion_matrix(y[orig], pred[orig], labels=["correcta", "error"]).tolist()}
    print("\nSolo grabaciones originales (filas: real correcta/error; columnas: predicho correcta/error)")
    print(f"  clase más común      exactitud {res['base_clase_mas_comun']}")
    for k in ("reglas_actuales", "logistica", "arbol_boosting"):
        print(f"  {k:20} exactitud {res[k]['exactitud']}  F1 macro {res[k]['f1_macro']}  matriz {res[k]['matriz']}")
    json.dump(res, open(SALIDA_METRICAS, "w", encoding="utf-8"), indent=1)
    import joblib
    joblib.dump({"modelo": modelos["logistica"]().fit(A, y), "rasgos": NOMBRES, "metricas": res}, SALIDA_MODELO)
    print("modelo guardado en", SALIDA_MODELO)


if __name__ == "__main__":
    main()
