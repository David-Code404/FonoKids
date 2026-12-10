# Este import va PRIMERO a propósito: si pyarrow (que transformers/pandas cargan más tarde, al abrir
# el modelo de audio) se importa después de torch/cv2/CUDA, en esta PC Windows el proceso muere con
# "heap corruption" (0xC0000374) justo al cargar wav2vec2. Cargándolo antes, el servidor arranca bien.
try:
    import pyarrow.compute  # noqa: F401
except Exception:
    pass

import math
import asyncio
import os
import shutil
import sys
import tempfile
import hashlib
import threading
import time
import wave
from collections import defaultdict
from datetime import datetime

import cv2
import numpy as np
import torch
import torch.nn as nn
from fastapi import FastAPI, Form, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
from audio_pronunciation import (
    TARGET_SAMPLE_RATE,
    extract_embedding,
    load_audio_16k,
    load_model as load_audio_model,
    score_pronunciation,
    score_word_in_sentence,
)

from train_audio_classifier import AudioClassifierHead

import db

AUDIO_CLASSIFIER_PATH = os.path.join(BASE_DIR, "models", "audio_classifier.pth")

SESSIONS_DIR = os.path.join(BASE_DIR, "data", "sesiones_continuas")
ARCHIVADO_SESSIONS_DIR = os.path.join(BASE_DIR, "dataARCHIVADO", "sesiones_continuas")
# [LABIOS DESACTIVADO] MODEL_PATH = os.path.join(BASE_DIR, "models", "best.pth")
MODELO_CARA_PATH = os.path.join(BASE_DIR, "models", "modelo_visual_cnn.pt")
MODELO_CONFORMER_PATH = os.path.join(BASE_DIR, "models", "best_cara_completa.pth")
# [LABIOS DESACTIVADO] USAR_MODELO_CARA = os.environ.get("FONOKIDS_CARA", "1") != "0"
MIN_DETECCION_CARA = 0.6
OJO_DERECHO_EXTERNO = 36
OJO_IZQUIERDO_EXTERNO = 45
GOAL_PER_WORD = 500

MIN_FRAMES_VALID = 15
MIN_DETECTION_RATE_VALID = 0.6

MAX_FRAME_WIDTH = 640

AUDIO_MIN_CONFIDENCE = 0.60

AUDIO_CONFIRMA_CON_GOP = 0.30
ACOUSTIC_MATCH_THRESHOLD = 0.80
VISUAL_MATCH_THRESHOLD = 0.75

SUFIJO_CORRECTO = "_correcto"
MARCADOR_INCORRECTO = "_incorrecto"


def _parse_clase_predicha(nombre_clase):
    if nombre_clase.endswith(SUFIJO_CORRECTO):
        return nombre_clase[: -len(SUFIJO_CORRECTO)], True, None

    idx = nombre_clase.find(MARCADOR_INCORRECTO)
    if idx != -1:
        palabra = nombre_clase[:idx]
        resto = nombre_clase[idx + len(MARCADOR_INCORRECTO):]
        subtipo = resto[1:] if resto.startswith("_") else None
        return palabra, False, subtipo or None

    return nombre_clase, None, None

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

LIP_INDICES = list(range(48, 68))
MOUTH_RIGHT_CORNER = 48
MOUTH_LEFT_CORNER = 54
SCALE_EPSILON = 1e-6
HRNET_BATCH_CHUNK_SIZE = 4


def build_hrnet_detector():
    import face_alignment
    import torch._dynamo

    torch._dynamo.config.suppress_errors = True

    if DEVICE == "cpu":
        print("[AVISO] No hay GPU disponible -- HRNet/FAN en CPU va a ser MUY lento.")

    detector = face_alignment.FaceAlignment(
        face_alignment.LandmarksType.TWO_D, device=DEVICE, flip_input=False, compile=False,
    )
    print(f">>> Detector HRNet/FAN corriendo en {DEVICE.upper()}. <<<")
    return detector


def detect_landmarks_batch(detector, frames_bgr):
    if not frames_bgr:
        return []

    frames_rgb = [cv2.cvtColor(f, cv2.COLOR_BGR2RGB) for f in frames_bgr]
    device = detector.face_detector.device
    chunk_size = HRNET_BATCH_CHUNK_SIZE
    detected_faces = []
    try:
        for start in range(0, len(frames_rgb), chunk_size):
            chunk = frames_rgb[start:start + chunk_size]
            batch = torch.stack([
                torch.from_numpy(np.ascontiguousarray(f)).permute(2, 0, 1) for f in chunk
            ]).to(device)
            try:
                chunk_faces = detector.face_detector.detect_from_batch(batch)
            except torch.cuda.OutOfMemoryError:
                print(f"[AVISO] Sub-lote de {len(chunk)} frames sin memoria, reintentando de a un frame.")
                chunk_faces = []
                for frame in chunk:
                    single = torch.from_numpy(np.ascontiguousarray(frame)).permute(2, 0, 1).unsqueeze(0).to(device)
                    chunk_faces.extend(detector.face_detector.detect_from_batch(single))
                    del single
            detected_faces.extend(chunk_faces)
            del batch
    except Exception as e:
        print(f"[AVISO] Deteccion en batch fallo ({e}), usando frame por frame.")
        detected_faces = None

    resultados = []
    for i, frame_rgb in enumerate(frames_rgb):
        if detected_faces is None:
            preds = detector.get_landmarks_from_image(frame_rgb)
        else:
            faces = detected_faces[i] if i < len(detected_faces) else []
            if not len(faces):
                resultados.append(None)
                continue
            preds = detector.get_landmarks_from_image(frame_rgb, detected_faces=faces)
        resultados.append(preds[0].astype(np.float32) if preds else None)
    return resultados


def normalize_lip_landmarks(landmarks_px):
    right_corner = landmarks_px[MOUTH_RIGHT_CORNER]
    left_corner = landmarks_px[MOUTH_LEFT_CORNER]

    mouth_center = (right_corner + left_corner) / 2.0
    mouth_vector = left_corner - right_corner
    scale = np.linalg.norm(mouth_vector)
    if scale < 1e-3:
        return None
    angle = math.atan2(mouth_vector[1], mouth_vector[0])

    cos_a, sin_a = math.cos(-angle), math.sin(-angle)
    rotation = np.array([[cos_a, -sin_a], [sin_a, cos_a]], dtype=np.float64)

    lip_pts = landmarks_px[LIP_INDICES].astype(np.float64)
    translated = lip_pts - mouth_center
    rotated = translated @ rotation.T
    normalized = rotated / (scale + SCALE_EPSILON)

    return normalized.astype(np.float32).flatten()


def normalize_face_landmarks(landmarks_px):
    ojo_derecho = landmarks_px[OJO_DERECHO_EXTERNO].astype(np.float64)
    ojo_izquierdo = landmarks_px[OJO_IZQUIERDO_EXTERNO].astype(np.float64)
    centro = (ojo_derecho + ojo_izquierdo) / 2.0
    vector_ojos = ojo_izquierdo - ojo_derecho
    escala = np.linalg.norm(vector_ojos)
    if escala < 1e-3:
        return None
    angulo = math.atan2(vector_ojos[1], vector_ojos[0])
    cos_a, sin_a = math.cos(-angulo), math.sin(-angulo)
    rotacion = np.array([[cos_a, -sin_a], [sin_a, cos_a]], dtype=np.float64)
    puntos = landmarks_px[:68].astype(np.float64)
    normalizados = ((puntos - centro) @ rotacion.T) / (escala + SCALE_EPSILON)
    return normalizados.astype(np.float32).flatten()


OUTLIER_MAX_JUMP = 0.15


def is_outlier(vector, last_valid_vector):
    if last_valid_vector is None:
        return False
    return float(np.abs(vector - last_valid_vector).max()) > OUTLIER_MAX_JUMP


def fill_missing_frames(positions):
    primeros_validos = [i for i, p in enumerate(positions) if p is not None]
    if not primeros_validos:
        return None

    primer_valido = primeros_validos[0]
    ultimo_valido_idx = primeros_validos[-1]
    relleno = list(positions)

    for i in range(primer_valido):
        relleno[i] = relleno[primer_valido]

    i = primer_valido
    while i < ultimo_valido_idx:
        if relleno[i + 1] is None:
            j = i + 1
            while relleno[j] is None:
                j += 1
            inicio, fin = relleno[i], relleno[j]
            pasos = j - i
            for k in range(1, pasos):
                t = k / pasos
                relleno[i + k] = (1 - t) * inicio + t * fin
            i = j
        else:
            i += 1

    for i in range(ultimo_valido_idx + 1, len(relleno)):
        relleno[i] = relleno[ultimo_valido_idx]

    return np.stack(relleno, axis=0).astype(np.float32)


SMOOTHING_ALPHA = 0.4


def smooth_positions(positions, alpha=SMOOTHING_ALPHA):
    smoothed = np.empty_like(positions)
    smoothed[0] = positions[0]
    for t in range(1, positions.shape[0]):
        smoothed[t] = alpha * positions[t] + (1 - alpha) * smoothed[t - 1]
    return smoothed.astype(np.float32)


def add_dynamics(positions):
    velocity = np.zeros_like(positions)
    velocity[1:] = positions[1:] - positions[:-1]

    acceleration = np.zeros_like(positions)
    acceleration[1:] = velocity[1:] - velocity[:-1]

    return np.concatenate([positions, velocity, acceleration], axis=1).astype(np.float32)


class CNNLiviana(nn.Module):
    """Modelo visual (cara completa): convoluciones separables en el tiempo con dilatacion (un TCN chico) y promedio sobre los
    cuadros reales. Entrenada con data/landmarks_cara_completa_npy: 94,5 % de acierto, 129 mil parametros, ~4 ms por clip."""

    def __init__(self, n_clases, entrada=408, canales=128, bloques=(1, 2, 4, 8), p=0.2):
        super().__init__()
        self.entrada = nn.Sequential(nn.Linear(entrada, canales), nn.GELU(), nn.Dropout(p))
        self.bloques = nn.ModuleList()
        for d in bloques:
            self.bloques.append(nn.Sequential(
                nn.Conv1d(canales, canales, 5, padding=2 * d, dilation=d, groups=canales),
                nn.Conv1d(canales, canales, 1), nn.BatchNorm1d(canales), nn.GELU(), nn.Dropout(p)))
        self.salida = nn.Linear(canales, n_clases)

    def forward(self, x, src_key_padding_mask):
        h = self.entrada(x).transpose(1, 2)
        m = (~src_key_padding_mask).float().unsqueeze(1)  # True = relleno
        for b in self.bloques:
            h = h + b(h) * m
        h = (h * m).sum(2) / m.sum(2).clamp(min=1)
        return self.salida(h)


def make_padding_mask(lengths, max_len, device):
    idx = torch.arange(max_len, device=device).unsqueeze(0)
    return idx >= lengths.unsqueeze(1)


def safe_torch_load(path):
    try:
        return torch.load(path, weights_only=True)
    except Exception:
        return torch.load(path, weights_only=False)


app = FastAPI(title="FonoKids API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_state = {
    "model": None, "landmarker": None, "class_names": None, "max_frames": None,
    "audio_model": None, "audio_feature_extractor": None, "audio_vocab": None,
    "audio_clf": None, "audio_clf_classes": None, "audio_clf_mean": None, "audio_clf_std": None,
    "model_cara": None, "class_names_cara": None, "max_frames_cara": None,
}


@app.on_event("startup")
async def load_everything():
    db.init_db()

    if not os.path.exists(MODELO_CARA_PATH):
        print(f"[AVISO] No encontré {MODELO_CARA_PATH} -- /predict queda deshabilitado. "
              "Entrenalo con scripts/experimento_modelos_visuales.py. "
              "El resto del server (dashboard, stats) funciona igual.")
        return

    ckpt_cara = safe_torch_load(MODELO_CARA_PATH)
    class_names = ckpt_cara["class_names"]
    max_frames = 60
    modelo_cara = CNNLiviana(n_clases=len(class_names)).to(DEVICE)
    modelo_cara.load_state_dict(ckpt_cara["state_dict"])
    modelo_cara.eval()
    print(f"Modelo visual (CNN liviana) cargado ({len(class_names)} clases, {sum(p.numel() for p in modelo_cara.parameters())} parametros).")
    # Modelo visual principal: TCN + Conformer (models/best_cara_completa.pth). Con FONOKIDS_VISUAL=cnn se usa la CNN liviana.
    if os.environ.get("FONOKIDS_VISUAL", "conformer") != "cnn" and os.path.exists(MODELO_CONFORMER_PATH):
        try:
            from conformer import LipReadingConformer
            ck_c = safe_torch_load(MODELO_CONFORMER_PATH)
            conf = LipReadingConformer(num_classes=len(ck_c["class_names"]), input_dim=ck_c["input_dim"]).to(DEVICE)
            conf.load_state_dict(ck_c["model_state_dict"])
            conf.eval()
            modelo_cara, class_names, max_frames = conf, ck_c["class_names"], ck_c["max_frames"]
            print(f"Modelo visual TCN + Conformer cargado ({len(class_names)} clases, {sum(p.numel() for p in conf.parameters())} parametros, "
                  f"val_acc guardado: {ck_c.get('val_acc', '?')}).")
        except Exception as e:
            print(f"[AVISO] No pude cargar el TCN + Conformer ({e}); sigo con la CNN liviana.")

    # [LABIOS DESACTIVADO] if not os.path.exists(MODEL_PATH):
        # [LABIOS DESACTIVADO] print(f"[AVISO] No encontré {MODEL_PATH} -- /predict queda deshabilitado. "
              # [LABIOS DESACTIVADO] "Entrenalo con train_landmarks_transformer.py o bajalo de Colab. "
              # [LABIOS DESACTIVADO] "El resto del server (dashboard, stats) funciona igual.")
        # [LABIOS DESACTIVADO] return

    # [LABIOS DESACTIVADO] checkpoint = safe_torch_load(MODEL_PATH)
    # [LABIOS DESACTIVADO] class_names = checkpoint["class_names"]
    # [LABIOS DESACTIVADO] max_frames = checkpoint["max_frames"]
    # [LABIOS DESACTIVADO] input_dim = checkpoint.get("input_dim", 120)

    # [LABIOS DESACTIVADO] model = LipReadingConformer(num_classes=len(class_names), input_dim=input_dim).to(DEVICE)
    # [LABIOS DESACTIVADO] model.load_state_dict(checkpoint["model_state_dict"])
    # [LABIOS DESACTIVADO] model.eval()

    print("Cargando detector de landmarks (HRNet/FAN)...")
    landmarker = build_hrnet_detector()

    if DEVICE == "cuda":
        try:
            print("Precalentando HRNet (primera compilación, puede tardar)...")
            dummy_frames = [np.zeros((240, 320, 3), dtype=np.uint8) for _ in range(3)]
            detect_landmarks_batch(landmarker, dummy_frames)
            print("Precalentamiento listo.")
        except Exception as e:
            print(f"[AVISO] Precalentamiento falló ({e}), no es grave -- "
                  "la primera predicción real puede tardar más de lo normal.")

    # [LABIOS DESACTIVADO] _state.update(model=model, landmarker=landmarker, class_names=class_names, max_frames=max_frames)
    _state.update(landmarker=landmarker, model_cara=modelo_cara, class_names_cara=class_names, max_frames_cara=max_frames)

    # [LABIOS DESACTIVADO] if USAR_MODELO_CARA and os.path.exists(MODELO_CARA_PATH):
        # [LABIOS DESACTIVADO] try:
            # [LABIOS DESACTIVADO] ckpt_cara = safe_torch_load(MODELO_CARA_PATH)
            # [LABIOS DESACTIVADO] modelo_cara = LipReadingConformer(
                # [LABIOS DESACTIVADO] num_classes=len(ckpt_cara["class_names"]), input_dim=ckpt_cara["input_dim"],
            # [LABIOS DESACTIVADO] ).to(DEVICE)
            # [LABIOS DESACTIVADO] modelo_cara.load_state_dict(ckpt_cara["model_state_dict"])
            # [LABIOS DESACTIVADO] modelo_cara.eval()
            # [LABIOS DESACTIVADO] _state.update(model_cara=modelo_cara, class_names_cara=ckpt_cara["class_names"],
                          # [LABIOS DESACTIVADO] max_frames_cara=ckpt_cara["max_frames"])
            # [LABIOS DESACTIVADO] print(f"Modelo de cara completa cargado ({len(ckpt_cara['class_names'])} clases, "
                  # [LABIOS DESACTIVADO] f"entrada {ckpt_cara['input_dim']}, val_acc guardado: {ckpt_cara.get('val_acc', '?')}).")
        # [LABIOS DESACTIVADO] except Exception as e:
            # [LABIOS DESACTIVADO] print(f"[AVISO] No se pudo cargar el modelo de cara completa ({e}) -- sigo solo con el de labios.")
    # [LABIOS DESACTIVADO] else:
        # [LABIOS DESACTIVADO] print("Modelo de cara completa desactivado o no encontrado -- se usa solo el de labios.")
    # [LABIOS DESACTIVADO] print(f"Listo. Device: {DEVICE}. Clases ({len(class_names)}): {class_names}")
    print(f"Listo. Device: {DEVICE}. Solo cara completa. Clases ({len(class_names)}): {class_names}")

    try:
        print("Cargando modelo de audio (wav2vec2, puede tardar la primera vez)...")
        audio_model, audio_fe, audio_vocab, _ = load_audio_model(device=DEVICE)
        _state.update(audio_model=audio_model, audio_feature_extractor=audio_fe, audio_vocab=audio_vocab)
        print("Modelo de audio listo.")
    except Exception as e:
        print(f"[AVISO] No se pudo cargar el modelo de audio ({e}) -- "
              "el veredicto va a usar solo el video, sin análisis de sonido.")

    if os.path.exists(AUDIO_CLASSIFIER_PATH):
        try:
            ckpt = safe_torch_load(AUDIO_CLASSIFIER_PATH)
            clf = AudioClassifierHead(
                ckpt["embedding_dim"], ckpt["hidden_dim"], len(ckpt["class_names"]), dropout=0.0,
            ).to(DEVICE)
            clf.load_state_dict(ckpt["state_dict"])
            clf.eval()
            _state.update(
                audio_clf=clf,
                audio_clf_classes=ckpt["class_names"],
                audio_clf_mean=ckpt["mean"],
                audio_clf_std=ckpt["std"],
            )
            print(f"Clasificador de audio entrenado cargado ({len(ckpt['class_names'])} clases, "
                  f"val_acc guardado: {ckpt.get('val_acc', '?')}).")
        except Exception as e:
            print(f"[AVISO] No se pudo cargar el clasificador de audio entrenado ({e}) -- "
                  "sigo solo con el GOP genérico.")
    else:
        print(f"[AVISO] No hay clasificador de audio entrenado todavía ({AUDIO_CLASSIFIER_PATH} "
              "no existe) -- corré train_audio_classifier.py cuando tengas datos suficientes.")


@app.on_event("shutdown")
def cleanup():
    landmarker = _state["landmarker"]
    if landmarker is not None and hasattr(landmarker, "close"):
        landmarker.close()


def preprocess_sequence(positions, max_frames):
    smoothed = smooth_positions(positions)
    sequence_np = add_dynamics(smoothed)
    sequence = torch.from_numpy(sequence_np).float()

    T = sequence.shape[0]
    if T < max_frames:
        real_length = T
        padding = torch.zeros((max_frames - T,) + sequence.shape[1:], dtype=sequence.dtype)
        sequence = torch.cat([sequence, padding], dim=0)
    elif T > max_frames:
        start = (T - max_frames) // 2
        sequence = sequence[start:start + max_frames]
        real_length = max_frames
    else:
        real_length = T

    mask = make_padding_mask(torch.tensor([real_length]), max_frames, sequence.device)
    return sequence.unsqueeze(0), mask


_REF_VOZ = {}


def _referencia_voz(palabra):
    """Grabación de tus datos (etiquetada «bien», con la mejor puntuación y de duración típica) de esa palabra: es el «cómo debía sonar» real."""
    import glob
    import re as _re
    p = _normalizar_palabra(palabra)
    if p in _REF_VOZ:
        return _REF_VOZ[p]
    rx = _re.compile(r"^\d+_\d+_" + _re.escape(p) + r"_ok(\d+)_bien\.wav$")
    cands = []
    for f in glob.glob(os.path.join(BASE_DIR, "data", "audios_para_etiquetar", "*.wav")):
        m = rx.match(os.path.basename(f))
        if m:
            try:
                with wave.open(f, "rb") as w:
                    dur = w.getnframes() / float(w.getframerate())
            except Exception:
                continue
            if 0.3 <= dur <= 3.5:
                cands.append((int(m.group(1)), dur, f))
    res = None
    if cands:
        mejor = max(c[0] for c in cands)
        top = [c for c in cands if c[0] >= mejor - 5]
        med = sorted(c[1] for c in top)[len(top) // 2]
        res = min(top, key=lambda c: abs(c[1] - med))[2]
    _REF_VOZ[p] = res
    return res


@app.get("/referencia_voz")
def referencia_voz(palabra: str):
    """Audio de referencia de una palabra tomado de tus grabaciones bien dichas (para comparar con lo que dijo el niño)."""
    f = _referencia_voz(palabra)
    if not f:
        raise HTTPException(status_code=404, detail="Sin grabación de referencia para esa palabra.")
    return FileResponse(f, media_type="audio/wav")


@app.get("/plantilla_labios")
def plantilla_labios(palabra: str):
    """Cómo se mueven los labios, en promedio, al decir BIEN esa palabra (de los datos entrenados). Solo existe para las palabras del modelo visual."""
    r = _plantilla_de(palabra)
    if r is None:
        return {"existe": False}
    return {"existe": True, **r}


@app.get("/health")
def health():
    return {"status": "ok", "device": DEVICE, "classes": _state["class_names_cara"],
            "cara_completa": _state["model_cara"] is not None}


VIDEO_EXTENSIONS = (".avi", ".webm", ".mp4", ".mov")


def _count_files(folder, extensions=VIDEO_EXTENSIONS):
    if not os.path.isdir(folder):
        return 0
    return len([f for f in os.listdir(folder) if f.lower().endswith(extensions)])


@app.get("/dataset/stats")
def dataset_stats():
    class_names_dirs = set()
    if os.path.isdir(SESSIONS_DIR):
        class_names_dirs.update(d for d in os.listdir(SESSIONS_DIR)
                                 if os.path.isdir(os.path.join(SESSIONS_DIR, d)))

    rows = []
    total_clips = 0
    for class_name in sorted(class_names_dirs):
        n_clips = _count_files(os.path.join(SESSIONS_DIR, class_name, "clips"))
        palabra, correcta, tipo_error = _parse_clase_predicha(class_name)
        rows.append({
            "class_name": class_name, "palabra": palabra, "correcta": correcta,
            "tipo_error": tipo_error, "clips": n_clips,
        })
        total_clips += n_clips

    return {
        "goal_per_word": GOAL_PER_WORD,
        "total_words": len(rows),
        "total_clips": total_clips,
        "words": rows,
    }


def _parse_clip_filename(class_name, filename):
    stem = os.path.splitext(filename)[0]
    prefix = class_name + "_"
    rest = stem[len(prefix):] if stem.lower().startswith(prefix.lower()) else stem
    if "_" in rest:
        person, _seq = rest.rsplit("_", 1)
        return person
    return None


@app.get("/dataset/recordings")
def dataset_recordings():
    from_db = db.get_recordings_grouped()
    if from_db is not None:
        return {"recordings": from_db}

    if not os.path.isdir(SESSIONS_DIR):
        return {"recordings": []}

    grouped = defaultdict(list)
    for class_name in os.listdir(SESSIONS_DIR):
        clips_dir = os.path.join(SESSIONS_DIR, class_name, "clips")
        if not os.path.isdir(clips_dir):
            continue
        for filename in os.listdir(clips_dir):
            if not filename.lower().endswith(VIDEO_EXTENSIONS):
                continue
            path = os.path.join(clips_dir, filename)
            person = _parse_clip_filename(class_name, filename) or "desconocido"
            mtime = os.path.getmtime(path)
            date = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d")
            grouped[(date, class_name, person)].append((mtime, filename))

    recordings = []
    for (date, class_name, person), files in grouped.items():
        files.sort(key=lambda f: f[0], reverse=True)
        palabra, correcta, tipo_error = _parse_clase_predicha(class_name)
        recordings.append({
            "date": date,
            "time": datetime.fromtimestamp(files[0][0]).strftime("%H:%M"),
            "class_name": class_name,
            "word": palabra,
            "correcta": correcta,
            "tipo_error": tipo_error,
            "person": person,
            "count": len(files),
            "thumbnail_file": files[0][1],
        })
    recordings.sort(key=lambda r: r["date"], reverse=True)

    return {"recordings": recordings}


@app.get("/dataset/thumbnail")
def dataset_thumbnail(word: str, filename: str):
    safe_filename = os.path.basename(filename)
    safe_word = os.path.basename(word)
    path = os.path.join(SESSIONS_DIR, safe_word, "clips", safe_filename)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Clip no encontrado.")

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        cap.release()
        raise HTTPException(status_code=422, detail="No se pudo leer el clip.")

    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()

    if not frames:
        raise HTTPException(status_code=422, detail="No se pudo leer ningún frame del clip.")
    frame = frames[len(frames) // 2]

    ok, buffer = cv2.imencode(".jpg", frame)
    if not ok:
        raise HTTPException(status_code=500, detail="No se pudo codificar la imagen.")
    return Response(content=buffer.tobytes(), media_type="image/jpeg")


_reference_cache = {}


def _pick_reference_clip(palabra):
    clips_dir = os.path.join(SESSIONS_DIR, f"{palabra}_correcto", "clips")
    if not os.path.isdir(clips_dir):
        return None
    candidatos = [f for f in os.listdir(clips_dir) if f.lower().endswith(VIDEO_EXTENSIONS)]
    if not candidatos:
        return None

    def _n_frames(filename):
        cap = cv2.VideoCapture(os.path.join(clips_dir, filename))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        return n

    mejor = max(candidatos, key=_n_frames)
    return os.path.join(clips_dir, mejor), mejor


@app.get("/reference/{palabra}")
def reference_landmarks(palabra: str):
    if _state["landmarker"] is None:
        raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo.")

    safe_palabra = os.path.basename(palabra)
    elegido = _pick_reference_clip(safe_palabra)
    if elegido is None:
        raise HTTPException(
            status_code=404,
            detail=f"No hay clips grabados en {safe_palabra}_correcto/clips/ todavía.",
        )
    clip_path, filename = elegido

    cached = _reference_cache.get(safe_palabra)
    if cached is not None and cached["filename"] == filename:
        return cached["response"]

    cap = cv2.VideoCapture(clip_path)
    if not cap.isOpened():
        cap.release()
        raise HTTPException(status_code=422, detail="No se pudo leer el clip de referencia.")
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        if w > MAX_FRAME_WIDTH:
            scale = MAX_FRAME_WIDTH / w
            frame = cv2.resize(frame, (MAX_FRAME_WIDTH, round(h * scale)), interpolation=cv2.INTER_AREA)
        frames.append(frame)
    cap.release()

    landmarks_por_frame = detect_landmarks_batch(_state["landmarker"], frames)
    positions = []
    last_valid_vector = None
    for landmarks_px in landmarks_por_frame:
        vector = normalize_lip_landmarks(landmarks_px) if landmarks_px is not None else None
        if vector is not None and is_outlier(vector, last_valid_vector):
            vector = None
        if vector is not None:
            last_valid_vector = vector
        positions.append(vector)

    filled = fill_missing_frames(positions)
    if filled is None:
        raise HTTPException(status_code=422, detail="No se detectó ninguna cara en el clip de referencia.")
    smoothed = smooth_positions(filled)

    frames_out = [smoothed[t].reshape(20, 2).tolist() for t in range(smoothed.shape[0])]
    response = {"palabra": safe_palabra, "frames": frames_out}
    _reference_cache[safe_palabra] = {"filename": filename, "response": response}
    return response


DEBUG_FRASES_DIR = os.path.join(BASE_DIR, "data", "debug_frases")
DEBUG_FRASES_MAX_ARCHIVOS = 80


def _guardar_debug_frase(audio_path, recortado_path, palabra, motivo):
    try:
        os.makedirs(DEBUG_FRASES_DIR, exist_ok=True)
        marca = time.strftime("%Y%m%d_%H%M%S")
        base = os.path.join(DEBUG_FRASES_DIR, f"{marca}_{palabra}_{motivo}")
        if audio_path and os.path.exists(audio_path):
            shutil.copyfile(audio_path, base + "_completo.wav")
        if recortado_path and os.path.exists(recortado_path):
            shutil.copyfile(recortado_path, base + "_recorte.wav")
        archivos = sorted(
            (os.path.join(DEBUG_FRASES_DIR, f) for f in os.listdir(DEBUG_FRASES_DIR)),
            key=os.path.getmtime,
        )
        for viejo in archivos[:-DEBUG_FRASES_MAX_ARCHIVOS]:
            os.remove(viejo)
    except Exception as e:
        print(f"[AVISO] No se pudo guardar el audio de depuracion ({e}).")


# ---------------------------------------------------------------- Etiquetado de audios (para afinar y medir el modelo de audio)
AUDIOS_ETIQUETAR_DIR = os.path.join(BASE_DIR, "data", "audios_para_etiquetar")
ETIQUETAS_CSV = os.path.join(BASE_DIR, "data", "etiquetas_audio.csv")
_etiquetas_lock = threading.Lock()


def _guardar_para_etiquetar(audio_path, palabra, veredicto, porcentaje):
    """Guarda (sin limite) el audio de cada intento de palabra, para que una persona le ponga la etiqueta real."""
    try:
        os.makedirs(AUDIOS_ETIQUETAR_DIR, exist_ok=True)
        limpia = "".join(ch for ch in palabra.lower() if ch.isalnum())[:14] or "x"
        nombre = f"{time.strftime('%Y%m%d_%H%M%S')}_{limpia}_ok{porcentaje}_{veredicto}.wav"
        shutil.copyfile(audio_path, os.path.join(AUDIOS_ETIQUETAR_DIR, nombre))
    except Exception as e:
        print(f"[AVISO] No se pudo guardar el audio para etiquetar ({e}).")


def _leer_etiquetas():
    etiquetas = {}
    if os.path.exists(ETIQUETAS_CSV):
        with open(ETIQUETAS_CSV, encoding="utf-8") as fh:
            for linea in fh.read().splitlines()[1:]:
                partes = linea.split(";")
                if len(partes) >= 3:
                    etiquetas[partes[0]] = partes[2]
    return etiquetas


def _datos_de_nombre(nombre):
    # 20261117_081204_gato_ok100_bien.wav  ->  palabra, porcentaje, veredicto del sistema
    partes = nombre[:-4].split("_")
    return {
        "archivo": nombre, "palabra": partes[2] if len(partes) > 2 else "?",
        "sistema": partes[4] if len(partes) > 4 else "?",
    }


@app.get("/etiquetar/pendientes")
def etiquetar_pendientes(limite: int = 30):
    """Audios que todavia no tienen etiqueta (los mas nuevos primero)."""
    if not os.path.isdir(AUDIOS_ETIQUETAR_DIR):
        return {"pendientes": [], "total": 0, "etiquetados": len(_leer_etiquetas())}
    hechas = _leer_etiquetas()
    todos = sorted((f for f in os.listdir(AUDIOS_ETIQUETAR_DIR) if f.endswith(".wav")), reverse=True)
    faltan = [f for f in todos if f not in hechas]
    return {"pendientes": [_datos_de_nombre(f) for f in faltan[:max(1, min(limite, 200))]], "total": len(todos),
            "etiquetados": len(hechas)}


@app.get("/etiquetar/audio")
def etiquetar_audio(archivo: str):
    base = os.path.basename(archivo)  # sin carpetas: solo archivos de esa carpeta
    ruta = os.path.join(AUDIOS_ETIQUETAR_DIR, base)
    if base != archivo or not base.endswith(".wav") or not os.path.isfile(ruta):
        raise HTTPException(status_code=404, detail="No existe ese audio.")
    return FileResponse(ruta, media_type="audio/wav")


@app.post("/etiquetar")
def etiquetar_guardar(datos: dict):
    archivo = os.path.basename(str((datos or {}).get("archivo", "")))
    etiqueta = str((datos or {}).get("etiqueta", ""))
    if etiqueta not in ("bien", "mal", "dudoso") or not os.path.isfile(os.path.join(AUDIOS_ETIQUETAR_DIR, archivo)):
        raise HTTPException(status_code=400, detail="Archivo o etiqueta no validos.")
    with _etiquetas_lock:
        nuevo = not os.path.exists(ETIQUETAS_CSV)
        with open(ETIQUETAS_CSV, "a", encoding="utf-8") as fh:
            if nuevo:
                fh.write("archivo;fecha;etiqueta\n")
            fh.write(f"{archivo};{datetime.now().isoformat(timespec='seconds')};{etiqueta}\n")
    return {"ok": True}


@app.get("/etiquetar/resumen")
def etiquetar_resumen():
    """Cuanto coincide el sistema con la persona: aciertos, falsos aprobados (el sistema dijo bien y era mal) y falsos rechazos."""
    etiquetas = _leer_etiquetas()
    c = {"bien_bien": 0, "mal_mal": 0, "falso_aprobado": 0, "falso_rechazo": 0, "dudoso": 0}
    por_palabra = {}
    for archivo, et in etiquetas.items():
        if et == "dudoso":
            c["dudoso"] += 1
            continue
        d = _datos_de_nombre(archivo)
        sis = d["sistema"]
        if sis not in ("bien", "mal"):
            continue
        if sis == et:
            c["bien_bien" if et == "bien" else "mal_mal"] += 1
        elif sis == "bien":
            c["falso_aprobado"] += 1
        else:
            c["falso_rechazo"] += 1
        p = por_palabra.setdefault(d["palabra"], {"total": 0, "acuerdo": 0})
        p["total"] += 1
        p["acuerdo"] += int(sis == et)
    n = c["bien_bien"] + c["mal_mal"] + c["falso_aprobado"] + c["falso_rechazo"]
    return {"etiquetados": len(etiquetas), "comparados": n, **c,
            "acuerdo_pct": round(100 * (c["bien_bien"] + c["mal_mal"]) / n, 1) if n else None, "por_palabra": por_palabra}


def _save_practice_clip(class_name, tmp_path, suffix):
    try:
        clips_dir = os.path.join(SESSIONS_DIR, class_name, "clips")
        os.makedirs(clips_dir, exist_ok=True)
        dest_name = f"{class_name}_web_{int(time.time() * 1000)}{suffix}"
        shutil.copy(tmp_path, os.path.join(clips_dir, dest_name))
        return dest_name
    except OSError as e:
        print(f"[AVISO] No se pudo guardar el clip de práctica ({e}).")
        return None


PREDICT_HARD_TIMEOUT_S = 90


def _score_audio_pronunciation(audio_path, palabra):
    if audio_path is None or not palabra:
        return None
    if _state["audio_model"] is None:
        return None
    try:
        return score_pronunciation(
            audio_path, palabra,
            _state["audio_model"], _state["audio_feature_extractor"], _state["audio_vocab"], DEVICE,
        )
    except Exception as e:
        print(f"[AVISO] Falló el análisis de audio ({e}) -- sigo solo con video.")
        return None


def _score_word_in_sentence(audio_path, frase, palabra):
    if audio_path is None or not frase or not palabra:
        return None
    if _state["audio_model"] is None:
        return None
    try:
        return score_word_in_sentence(
            audio_path, frase, palabra,
            _state["audio_model"], _state["audio_feature_extractor"], _state["audio_vocab"], DEVICE,
        )
    except Exception as e:
        print(f"[AVISO] Falló el análisis de frase ({e}).")
        return None


_MEND = {"modelo": None, "intentado": False}


def _classify_generico(audio_path):
    """Opinión GENÉRICA (sirve para cualquier palabra): regresión logística sobre el embedding de wav2vec2, entrenada con los audios de niños del dataset de Mendeley
    (models/errores_mendeley.joblib). Acierto en validación por grupos: 69 % (correcta o error). Solo se usa como opinión extra, nunca decide."""
    if not _MEND["intentado"]:
        _MEND["intentado"] = True
        ruta = os.path.join(BASE_DIR, "models", "errores_mendeley.joblib")
        try:
            import joblib
            _MEND["modelo"] = joblib.load(ruta)["binario"] if os.path.exists(ruta) else None
        except Exception as e:
            print(f"[AVISO] No se pudo cargar el modelo de niños de Mendeley ({e}).")
    m = _MEND["modelo"]
    if m is None or audio_path is None:
        return None
    try:
        emb = extract_embedding(audio_path, _state["audio_model"], _state["audio_feature_extractor"], DEVICE)
        pr = m.predict_proba(np.asarray(emb).reshape(1, -1))[0]
        clases = list(m.classes_)
        i = int(np.argmax(pr))
        return {"clase_predicha": clases[i], "prob": float(pr[i]), "es_correcto": clases[i] == "correcta"}
    except Exception as e:
        print(f"[AVISO] Falló el modelo de niños de Mendeley ({e}).")
        return None


def _classify_audio(audio_path, palabra):
    clf = _state["audio_clf"]
    if clf is None or audio_path is None or not palabra:
        return None
    class_names = _state["audio_clf_classes"]
    indices_de_la_palabra = [
        i for i, c in enumerate(class_names)
        if c == f"{palabra}_correcto" or c.startswith(f"{palabra}_incorrecto")
    ]
    if not indices_de_la_palabra:
        return None
    try:
        emb = extract_embedding(audio_path, _state["audio_model"], _state["audio_feature_extractor"], DEVICE)
        emb_norm = (emb - _state["audio_clf_mean"]) / _state["audio_clf_std"]
        x = torch.from_numpy(emb_norm.reshape(1, -1)).float().to(DEVICE)
        with torch.no_grad():
            probs = torch.softmax(clf(x), dim=1)[0]
        probs_familia = probs[indices_de_la_palabra]
        idx_local = int(torch.argmax(probs_familia).item())
        idx = indices_de_la_palabra[idx_local]
        clase_predicha = class_names[idx]
        return {
            "clase_predicha": clase_predicha,
            "prob": float(probs[idx].item()),
            "es_correcto": clase_predicha == f"{palabra}_correcto",
        }
    except Exception as e:
        print(f"[AVISO] Falló el clasificador de audio entrenado ({e}) -- sigo solo con el GOP.")
        return None


def _run_audio_only_pipeline(audio_path, palabra_esperada):
    t_start = time.time()

    es_palabra_completa = palabra_esperada and "_" not in palabra_esperada
    audio_resultado = (
        _score_audio_pronunciation(audio_path, palabra_esperada) if es_palabra_completa else None
    )
    audio_ok = (
        audio_resultado is not None
        and len(audio_resultado["sospechosos"]) == 0
        and audio_resultado["palabra_reconocida"]
    )
    audio_clf_resultado = _classify_audio(audio_path, palabra_esperada)
    prob_str = f"{audio_clf_resultado['prob']:.2f}" if audio_clf_resultado else "?"
    print(f"[predict-audio] audio GOP {'OK' if audio_resultado is None else ('bien' if audio_ok else 'sospechoso')} | "
          f"clasificador {'sin entrenar' if audio_clf_resultado is None else audio_clf_resultado['clase_predicha']} "
          f"prob={prob_str} (umbral {AUDIO_MIN_CONFIDENCE}) "
          f"({time.time() - t_start:.1f}s total)")

    if audio_clf_resultado is None:
        return {
            "valid": False,
            "reason": "no se pudo analizar el audio -- probá de nuevo",
        }

    audio_confiable = audio_clf_resultado["prob"] >= AUDIO_MIN_CONFIDENCE
    audio_dice_bien = audio_clf_resultado["es_correcto"]

    clase_predicha = audio_clf_resultado["clase_predicha"]
    palabra, _pronunciacion_correcta, tipo_error = _parse_clase_predicha(clase_predicha)

    if not audio_confiable:
        veredicto_final = "no_concluyente"
    else:
        veredicto_final = "bien" if audio_dice_bien else "a_practicar"

    if tipo_error is None and veredicto_final == "a_practicar" and audio_resultado is not None:
        tipo_error = audio_resultado.get("tipo_error_audio")

    confianza_suficiente = audio_confiable

    if confianza_suficiente:
        db.save_attempt(
            class_name=clase_predicha, palabra=palabra, correcta=(veredicto_final == "bien"),
            tipo_error=tipo_error if veredicto_final == "a_practicar" else None,
            prob=audio_clf_resultado["prob"],
        )

    return {
        "valid": True,
        "palabra": palabra,
        "correcta": (veredicto_final == "bien") if confianza_suficiente else None,
        "veredicto_final": veredicto_final,
        "audio": {
            "fonemas": audio_resultado["fonemas"],
            "scores": audio_resultado["scores"],
            "sospechosos": audio_resultado["sospechosos"],
            "reconocido_libre": audio_resultado["reconocido_libre"],
            "sonido_reconocido": audio_resultado["sonido_reconocido"],
            "palabra_reconocida": audio_resultado["palabra_reconocida"],
        } if audio_resultado is not None else None,
        "audio_clasificador": audio_clf_resultado,
        "tipo_error": tipo_error if (confianza_suficiente and veredicto_final == "a_practicar") else None,
        "palabra_distinta": False,
        "class_name": clase_predicha,
        "prob": audio_clf_resultado["prob"],
        "detected": None,
        "total": None,
        "confianza_suficiente": confianza_suficiente,
        "capture_file": None,
        "all_probs": None,
    }


def _run_prediction_pipeline(tmp_path, suffix, landmarker, model, class_names, max_frames,
                              audio_path=None, palabra_esperada=None):
    t_start = time.time()
    if DEVICE == "cuda":
        torch.cuda.empty_cache()
    cap = cv2.VideoCapture(tmp_path)
    if not cap.isOpened():
        raise HTTPException(status_code=400, detail="No se pudo leer el video enviado.")

    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        if w > MAX_FRAME_WIDTH:
            scale = MAX_FRAME_WIDTH / w
            frame = cv2.resize(frame, (MAX_FRAME_WIDTH, round(h * scale)), interpolation=cv2.INTER_AREA)
        frames.append(frame)
    cap.release()
    print(f"[predict] frames leídos: {len(frames)} ({time.time() - t_start:.1f}s)")

    total = len(frames)
    if total == 0:
        return {
            "valid": False,
            "reason": "no se pudo leer ningún frame del video -- el formato/códec "
                      "puede no ser compatible con el servidor (probá grabar en H.264/mp4)",
        }
    if total < MIN_FRAMES_VALID:
        return {
            "valid": False,
            "reason": f"toma muy corta ({total} frames, minimo {MIN_FRAMES_VALID}) "
                      "-- probablemente no se dijo la frase completa",
        }

    modelo_video = "cara_completa"
    if palabra_esperada is not None and not (
            f"{palabra_esperada}_correcto" in class_names and f"{palabra_esperada}_incorrecto" in class_names):
        # La palabra no está en el modelo de cara completa (hoy: perro): se evalúa solo con el audio.
        print(f"[predict] '{palabra_esperada}' no está en el modelo de cara completa -> solo audio")
        if audio_path is not None:
            return _run_audio_only_pipeline(audio_path, palabra_esperada)
        return {"valid": False, "reason": f"no hay modelo de video para '{palabra_esperada}' -- mandá también el audio"}

    landmarks_por_frame = detect_landmarks_batch(landmarker, frames)
    print(f"[predict] landmarks detectados ({time.time() - t_start:.1f}s)")

    positions = []
    detected = 0
    last_valid_vector = None
    for landmarks_px in landmarks_por_frame:
        vector = normalize_face_landmarks(landmarks_px) if landmarks_px is not None else None
        if vector is not None and is_outlier(vector, last_valid_vector):
            vector = None
        if vector is not None:
            detected += 1
            last_valid_vector = vector
        positions.append(vector)

    detection_rate = detected / total if total else 0
    filled = fill_missing_frames(positions)
    if filled is None or detection_rate < MIN_DETECCION_CARA:
        return {
            "valid": False,
            "reason": f"cara entera detectada solo en {detected}/{total} frames "
                      f"({detection_rate*100:.0f}%) -- encuadre malo, repetí la toma",
        }

    # [LABIOS DESACTIVADO] positions = []
    # [LABIOS DESACTIVADO] detected = 0
    # [LABIOS DESACTIVADO] last_valid_vector = None
    # [LABIOS DESACTIVADO] for landmarks_px in landmarks_por_frame:
        # [LABIOS DESACTIVADO] vector = normalize_lip_landmarks(landmarks_px) if landmarks_px is not None else None
        # [LABIOS DESACTIVADO] if vector is not None and is_outlier(vector, last_valid_vector):
            # [LABIOS DESACTIVADO] vector = None
        # [LABIOS DESACTIVADO] if vector is not None:
            # [LABIOS DESACTIVADO] detected += 1
            # [LABIOS DESACTIVADO] last_valid_vector = vector
        # [LABIOS DESACTIVADO] positions.append(vector)

    # [LABIOS DESACTIVADO] detection_rate = detected / total if total else 0
    # [LABIOS DESACTIVADO] filled = fill_missing_frames(positions)
    # [LABIOS DESACTIVADO] if filled is None or detection_rate < MIN_DETECTION_RATE_VALID:
        # [LABIOS DESACTIVADO] return {
            # [LABIOS DESACTIVADO] "valid": False,
            # [LABIOS DESACTIVADO] "reason": f"cara detectada solo en {detected}/{total} frames "
                      # [LABIOS DESACTIVADO] f"({detection_rate*100:.0f}%) -- encuadre malo, repetí la toma",
        # [LABIOS DESACTIVADO] }

    # [LABIOS DESACTIVADO] modelo_video = "labios"
    # [LABIOS DESACTIVADO] clases_cara = _state["class_names_cara"]
    # [LABIOS DESACTIVADO] if (_state["model_cara"] is not None and palabra_esperada is not None
            # [LABIOS DESACTIVADO] and f"{palabra_esperada}_correcto" in clases_cara and f"{palabra_esperada}_incorrecto" in clases_cara):
        # [LABIOS DESACTIVADO] posiciones_cara = []
        # [LABIOS DESACTIVADO] detectados_cara = 0
        # [LABIOS DESACTIVADO] ultimo_cara = None
        # [LABIOS DESACTIVADO] for landmarks_px in landmarks_por_frame:
            # [LABIOS DESACTIVADO] vector_cara = normalize_face_landmarks(landmarks_px) if landmarks_px is not None else None
            # [LABIOS DESACTIVADO] if vector_cara is not None and is_outlier(vector_cara, ultimo_cara):
                # [LABIOS DESACTIVADO] vector_cara = None
            # [LABIOS DESACTIVADO] if vector_cara is not None:
                # [LABIOS DESACTIVADO] detectados_cara += 1
                # [LABIOS DESACTIVADO] ultimo_cara = vector_cara
            # [LABIOS DESACTIVADO] posiciones_cara.append(vector_cara)
        # [LABIOS DESACTIVADO] tasa_cara = detectados_cara / total
        # [LABIOS DESACTIVADO] relleno_cara = fill_missing_frames(posiciones_cara)
        # [LABIOS DESACTIVADO] if relleno_cara is not None and tasa_cara >= MIN_DETECCION_CARA:
            # [LABIOS DESACTIVADO] filled = relleno_cara
            # [LABIOS DESACTIVADO] model = _state["model_cara"]
            # [LABIOS DESACTIVADO] class_names = clases_cara
            # [LABIOS DESACTIVADO] max_frames = _state["max_frames_cara"]
            # [LABIOS DESACTIVADO] modelo_video = "cara_completa"
        # [LABIOS DESACTIVADO] else:
            # [LABIOS DESACTIVADO] print(f"[predict] cara completa no usable ({detectados_cara}/{total} frames con la cara entera): uso el modelo de labios")
    sequence, mask = preprocess_sequence(filled, max_frames)
    sequence, mask = sequence.to(DEVICE), mask.to(DEVICE)
    with torch.inference_mode():
        logits = model(sequence, src_key_padding_mask=mask)
        probs = torch.softmax(logits, dim=1)[0]
    print(f"[predict] modelo visual ({modelo_video}) listo ({time.time() - t_start:.1f}s total)")

    sorted_probs, sorted_idx = torch.sort(probs, descending=True)
    top_idx = int(sorted_idx[0].item())
    top_prob = float(sorted_probs[0].item())
    second_prob = float(sorted_probs[1].item()) if len(sorted_probs) > 1 else 0.0
    margin = top_prob - second_prob
    clase_predicha = class_names[top_idx]
    print(f"[predict] video[{modelo_video}]: clase={clase_predicha} prob={top_prob:.2f} margin={margin:.2f} "
          f"(2da opcion: {class_names[int(sorted_idx[1].item())] if len(sorted_idx) > 1 else '?'} "
          f"{second_prob:.2f}) | esperado={palabra_esperada}")
    palabra, pronunciacion_correcta, tipo_error = _parse_clase_predicha(clase_predicha)

    def _palabra_base(nombre):
        return nombre.split("_")[0]

    palabra_distinta = False
    if palabra_esperada is not None and palabra != palabra_esperada:
        pidio_palabra_completa = palabra_esperada == _palabra_base(palabra_esperada)
        misma_palabra_base = _palabra_base(palabra) == _palabra_base(palabra_esperada)
        if not (pidio_palabra_completa and misma_palabra_base):
            pronunciacion_correcta = False
            tipo_error = None
            palabra_distinta = True

    all_probs = {class_names[i]: float(probs[i].item()) for i in range(len(class_names))}

    es_palabra_completa = (palabra_esperada or palabra) and "_" not in (palabra_esperada or palabra)
    audio_resultado = (
        _score_audio_pronunciation(audio_path, palabra_esperada or palabra)
        if es_palabra_completa else None
    )
    audio_ok = (
        audio_resultado is not None
        and len(audio_resultado["sospechosos"]) == 0
        and audio_resultado["palabra_reconocida"]
    )

    audio_clf_resultado = _classify_audio(audio_path, palabra_esperada or palabra)
    prob_str = f"{audio_clf_resultado['prob']:.2f}" if audio_clf_resultado else "?"
    print(f"[predict] audio GOP {'OK' if audio_resultado is None else ('bien' if audio_ok else 'sospechoso')} | "
          f"clasificador {'sin entrenar' if audio_clf_resultado is None else audio_clf_resultado['clase_predicha']} "
          f"prob={prob_str} (umbral {AUDIO_MIN_CONFIDENCE}) video_prob={top_prob:.2f} "
          f"({time.time() - t_start:.1f}s total)")

    acoustic_match = (
        audio_clf_resultado is not None
        and audio_clf_resultado["prob"] >= ACOUSTIC_MATCH_THRESHOLD
        and audio_clf_resultado["es_correcto"]
    )
    visual_match = top_prob >= VISUAL_MATCH_THRESHOLD and pronunciacion_correcta

    confianza_suficiente = audio_clf_resultado is not None

    audio_gop_ok = (
        audio_resultado is not None
        and not audio_resultado["sospechosos"]
        and audio_resultado["palabra_reconocida"]
    )
    audio_confirma = (
        audio_clf_resultado is not None
        and audio_clf_resultado["es_correcto"]
        and (audio_clf_resultado["prob"] >= AUDIO_MIN_CONFIDENCE
             or (audio_gop_ok and audio_clf_resultado["prob"] >= AUDIO_CONFIRMA_CON_GOP))
    )
    video_dice_mal_misma_palabra = (
        (not palabra_distinta) and top_prob >= VISUAL_MATCH_THRESHOLD and not pronunciacion_correcta
    )

    if not confianza_suficiente:
        veredicto_final = "no_concluyente"
        tipo_error = None
    elif acoustic_match and visual_match:
        veredicto_final = "bien"
        tipo_error = None
    elif audio_confirma and not video_dice_mal_misma_palabra:
        veredicto_final = "bien"
        tipo_error = None
        print(f"[predict] audio confirma '{palabra_esperada}' (clasificador {audio_clf_resultado['prob']:.2f}, "
              f"GOP {'bien' if audio_gop_ok else 'dudoso'}); el video ({palabra}, {top_prob:.2f}) no lo contradice "
              f"con seguridad -> bien")
    elif (not acoustic_match) and visual_match:
        veredicto_final = "a_practicar"
        tipo_error = "sustitucion_acustica"
    elif (not acoustic_match) and (not visual_match):
        veredicto_final = "a_practicar"
        tipo_error = "motor_severo"
    else:
        veredicto_final = "a_practicar"
        tipo_error = "compensacion_visual"

    capture_file = None
    if confianza_suficiente:
        capture_file = _save_practice_clip(clase_predicha, tmp_path, suffix)
        db.save_attempt(
            class_name=clase_predicha, palabra=palabra, correcta=(veredicto_final == "bien"),
            tipo_error=tipo_error if veredicto_final == "a_practicar" else None, prob=top_prob,
        )

    return {
        "valid": True,
        "palabra": palabra,
        "correcta": (veredicto_final == "bien") if confianza_suficiente else None,
        "veredicto_final": veredicto_final,
        "audio": {
            "fonemas": audio_resultado["fonemas"],
            "scores": audio_resultado["scores"],
            "sospechosos": audio_resultado["sospechosos"],
            "reconocido_libre": audio_resultado["reconocido_libre"],
            "sonido_reconocido": audio_resultado["sonido_reconocido"],
            "palabra_reconocida": audio_resultado["palabra_reconocida"],
        } if audio_resultado is not None else None,
        "audio_clasificador": audio_clf_resultado,
        "tipo_error": tipo_error if (confianza_suficiente and veredicto_final == "a_practicar") else None,
        "palabra_distinta": palabra_distinta and veredicto_final == "a_practicar",
        "class_name": clase_predicha,
        "prob": top_prob,
        "detected": detected,
        "total": total,
        "modelo_video": modelo_video,
        "confianza_suficiente": confianza_suficiente,
        "capture_file": capture_file,
        "all_probs": all_probs,
    }


@app.post("/predict")
async def predict(
    file: UploadFile = File(None),
    audio: UploadFile = File(None),
    palabra: str = Form(None),
):
    if _state["model_cara"] is None:
        raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo.")

    audio_path = None
    if audio is not None:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_audio:
            shutil.copyfileobj(audio.file, tmp_audio)
            audio_path = tmp_audio.name

    if file is None:
        if audio_path is None:
            raise HTTPException(status_code=400, detail="Hace falta mandar audio o video.")
        try:
            return _run_audio_only_pipeline(audio_path, palabra_esperada=palabra)
        finally:
            try:
                os.remove(audio_path)
            except OSError:
                pass

    landmarker = _state["landmarker"]
    model = _state["model_cara"]
    class_names = _state["class_names_cara"]
    max_frames = _state["max_frames_cara"]

    suffix = os.path.splitext(file.filename or "")[1] or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        return _run_prediction_pipeline(
            tmp_path, suffix, landmarker, model, class_names, max_frames,
            audio_path=audio_path, palabra_esperada=palabra,
        )
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        if audio_path is not None:
            try:
                os.remove(audio_path)
            except OSError:
                pass


def _normalizar_palabra(p):
    import unicodedata
    p = unicodedata.normalize("NFD", (p or "").strip().lower())
    return "".join(c for c in p if unicodedata.category(c) != "Mn")


# Umbral para que el video "vete" una palabra que el audio dio por buena: el modelo visual tiene que estar MUY seguro
# de que fue incorrecta (con grabaciones reales de la app falló bastante más que en validación).
VISUAL_VETO_PROB = 0.85


FORMA_CUADROS = 40


def _forma_labios(secuencia):
    """`secuencia`: lista de cuadros con los 20 puntos de los labios (48-67) ya normalizados con la distancia entre los ojos (None si no se vio la cara). Se recorta al tramo en
    que la boca se mueve (apertura de los labios) y se lleva a FORMA_CUADROS cuadros en el tiempo, para poder comparar dos pronunciaciones de la misma palabra."""
    pts = [f for f in secuencia if f is not None]
    if len(pts) < 5:
        return None
    arr = np.stack([np.asarray(f, dtype=np.float64).reshape(20, 2) for f in pts])
    ap = np.linalg.norm(arr[:, 14] - arr[:, 18], axis=1)           # apertura interna: puntos 62 y 66
    lo, hi = float(ap.min()), float(ap.max())
    activos = np.where(ap >= lo + 0.25 * (hi - lo))[0] if hi > lo else np.arange(len(arr))
    i0, i1 = max(0, int(activos.min()) - 2), min(len(arr) - 1, int(activos.max()) + 2)
    arr = arr[i0:i1 + 1]
    if len(arr) < 3:
        return None
    t_ant = np.linspace(0, 1, len(arr))
    t_nue = np.linspace(0, 1, FORMA_CUADROS)
    sal = np.empty((FORMA_CUADROS, 20, 2))
    for k in range(20):
        for c in range(2):
            sal[:, k, c] = np.interp(t_nue, t_ant, arr[:, k, c])
    return sal


_PLANTILLAS = {}


def _plantilla_de(palabra):
    """Promedio, en el tiempo, de los labios de las grabaciones CORRECTAS de esa palabra (los datos con los que se entrenó el TCN + Conformer): «cómo debió ser»."""
    p = _normalizar_palabra(palabra)
    if p in _PLANTILLAS:
        return _PLANTILLAS[p]
    carpeta = os.path.join(BASE_DIR, "data", "landmarks_cara_completa_npy", f"{p}_correcto")
    res = None
    if os.path.isdir(carpeta):
        formas = []
        for f in sorted(os.listdir(carpeta))[:150]:
            if not f.endswith(".npy"):
                continue
            a = np.load(os.path.join(carpeta, f))
            if a.ndim != 2 or a.shape[1] < 136:
                continue
            forma = _forma_labios(list(a[:, :136].reshape(-1, 68, 2)[:, 48:68]))
            if forma is not None:
                formas.append(forma)
        if len(formas) >= 5:
            m = np.mean(formas, axis=0)
            res = {"palabra": p, "n": len(formas), "cuadros": np.round(m, 3).tolist()}
    _PLANTILLAS[p] = res
    return res


UMBRAL_BOCA_CERRADA = 0.08       # apertura máxima (labios internos / distancia entre ojos) por debajo de la cual la boca estuvo cerrada


def _labios_de(landmarks_por_frame, tam=None):
    """Movimiento observable de los labios a partir de los 68 puntos de la cara (HRNet/FAN): apertura interna, ancho de la boca y cuánto cambia el ancho
    (los labios redondeados la reducen). Todo relativo a la distancia entre los ojos, así no depende de qué tan cerca esté la cámara.
    Es información visible de los labios y la mandíbula; el video frontal NO muestra la lengua."""
    aper, anch = [], []
    for lm in landmarks_por_frame:
        if lm is None or len(lm) < 68:
            continue
        escala = float(np.linalg.norm(lm[36] - lm[45]))
        if escala < 1e-3:
            continue
        aper.append(float(np.linalg.norm(lm[62] - lm[66])) / escala)
        anch.append(float(np.linalg.norm(lm[48] - lm[54])) / escala)
    if len(aper) < 3:
        return None
    anch_med = float(np.mean(anch))
    puntos = None
    if tam:
        w, h = float(tam[0]), float(tam[1])
        puntos = [[[round(float(p[0]) / w, 4), round(float(p[1]) / h, 4)] for p in lm[48:68]] if (lm is not None and len(lm) >= 68) else None for lm in landmarks_por_frame]
    forma = None
    try:
        norm_f = []
        for lm in landmarks_por_frame:
            v = normalize_face_landmarks(lm) if lm is not None else None
            norm_f.append(v.reshape(68, 2)[48:68] if v is not None else None)
        fm = _forma_labios(norm_f)
        forma = np.round(fm, 3).tolist() if fm is not None else None
    except Exception:
        forma = None
    # Boca cerrada: si al decir la palabra la apertura de los labios nunca pasa de UMBRAL_BOCA_CERRADA (relativa a la distancia entre los ojos), no movió los labios.
    # Con los 3 631 clips de palabras bien y mal dichas con que se entrenó el modelo visual, solo el 1 % de las tomas con voz queda por debajo de 0,068 y el 2 % por debajo
    # de 0,077; en los videos grabados desde el navegador al hablar sale entre 0,18 y 0,28.
    return {"boca_cerrada": bool(float(np.max(aper)) < UMBRAL_BOCA_CERRADA), "umbral_boca": UMBRAL_BOCA_CERRADA, "apertura_min": round(float(np.min(aper)), 3),
            "puntos": puntos, "forma_norm": forma, "apertura_media": round(float(np.mean(aper)), 3), "apertura_max": round(float(np.max(aper)), 3), "ancho_medio": round(anch_med, 3),
            "variacion_ancho": round((max(anch) - min(anch)) / anch_med, 3) if anch_med else None, "cuadros": len(landmarks_por_frame), "con_cara": len(aper)}


_REF_BOCA = {}


def _descriptor_boca(forma):
    """Cómo se mueve la boca, sin importar qué tan abierta es en términos absolutos: la curva de apertura (de 0 a 1) y la del ancho, a lo largo de la palabra."""
    f = np.asarray(forma, dtype=np.float64)
    ap = np.linalg.norm(f[:, 14] - f[:, 18], axis=1)
    an = np.linalg.norm(f[:, 0] - f[:, 6], axis=1)
    if ap.max() < 1e-6 or an.mean() < 1e-6:
        return None
    return np.concatenate([ap / ap.max(), an / an.mean() - 1.0])


def _referencia_boca(palabra):
    """Con las tomas CORRECTAS de esa palabra (los datos de landmarks con que se entrenó el modelo visual): el movimiento promedio de la boca y qué tanto se aleja cada
    toma buena de ese promedio. Sirve para decir qué tan parecida a una toma bien dicha es la boca de un niño."""
    p = _normalizar_palabra(palabra)
    if p in _REF_BOCA:
        return _REF_BOCA[p]
    carpeta = os.path.join(BASE_DIR, "data", "landmarks_cara_completa_npy", f"{p}_correcto")
    ref = None
    if os.path.isdir(carpeta):
        ds = []
        for f in sorted(os.listdir(carpeta))[:150]:
            if not f.endswith(".npy"):
                continue
            try:
                a = np.load(os.path.join(carpeta, f))
                forma = _forma_labios(list(a[:, :136].reshape(-1, 68, 2)[:, 48:68])) if a.ndim == 2 and a.shape[1] >= 136 else None
                d = _descriptor_boca(forma) if forma is not None else None
            except Exception:
                d = None
            if d is not None:
                ds.append(d)
        if len(ds) >= 10:
            m = np.mean(ds, axis=0)
            ref = {"media": m, "dist": np.sort([float(np.sqrt(np.mean((x - m) ** 2))) for x in ds]), "n": len(ds)}
    _REF_BOCA[p] = ref
    return ref


def _parecido_boca(forma_norm, palabra):
    """Qué tan parecido es el movimiento de la boca al de las tomas bien dichas de esa palabra: 0 a 100 (el % de tomas buenas que se alejan MÁS del promedio que esta).
    Un murmullo o la boca casi quieta da una curva plana y sale muy abajo. None si no hay referencia de esa palabra."""
    ref = _referencia_boca(palabra)
    if ref is None or forma_norm is None:
        return None
    d = _descriptor_boca(forma_norm)
    if d is None:
        return {"parecido": 0, "n_ref": ref["n"]}
    dist = float(np.sqrt(np.mean((d - ref["media"]) ** 2)))
    return {"parecido": int(round(100.0 * float(np.mean(ref["dist"] >= dist)))), "n_ref": ref["n"]}


FPS_MODELO = 30.0           # los clips con que se entrenó el modelo visual (40 a 60 cuadros en 1,5 a 2 s) van a ~30 cuadros por segundo
MAX_PASO_CUADROS_S = 0.1    # si el video tiene menos de ~10 cuadros por segundo la boca se mueve más rápido que el video y no se puede medir


def _a_fps_modelo(secuencia, instantes_ms):
    """Lleva la secuencia de puntos (cuadros x 136) a FPS_MODELO cuadros por segundo usando el instante REAL de cada cuadro. Los videos del navegador no van a una
    tasa fija (hay cortes de más de medio segundo), y la velocidad y la aceleración de los puntos que usa el modelo dependen del tiempo entre cuadros."""
    t = np.asarray(instantes_ms, dtype=np.float64) / 1000.0
    if len(t) != len(secuencia) or len(t) < 2:
        return secuencia
    t = np.maximum.accumulate(t + np.arange(len(t)) * 1e-6)          # estrictamente creciente
    rejilla = np.arange(t[0], t[-1], 1.0 / FPS_MODELO)
    if len(rejilla) < 2:
        return secuencia
    sec = np.asarray(secuencia, dtype=np.float64)
    return np.stack([np.interp(rejilla, t, sec[:, c]) for c in range(sec.shape[1])], axis=1).astype(np.float32)


def _clasificar_frames(frames, p, clases, en_modelo=True, landmarks=None, instantes=None):
    """Opinión del modelo visual (TCN + Conformer, solo cara completa) sobre UNA palabra, a partir de los cuadros de su video."""
    if instantes is not None and len(instantes) == len(frames) and len(frames) >= 2:
        pasos = np.diff(np.asarray(instantes, dtype=np.float64) / 1000.0)
        pasos = pasos[pasos > 0]
        if pasos.size and float(np.median(pasos)) > MAX_PASO_CUADROS_S:
            return {"valid": False, "en_modelo": en_modelo, "reason": f"el video tiene muy pocos cuadros por segundo ({1.0 / float(np.median(pasos)):.0f}): se usa solo el audio"}
    if len(frames) < MIN_FRAMES_VALID:
        return {"valid": False, "en_modelo": en_modelo, "reason": f"toma muy corta ({len(frames)} cuadros)"}

    landmarks_por_frame = landmarks if landmarks is not None else detect_landmarks_batch(_state["landmarker"], frames)
    positions, detected, ultimo = [], 0, None
    for lm in landmarks_por_frame:
        v = normalize_face_landmarks(lm) if lm is not None else None
        if v is not None and is_outlier(v, ultimo):
            v = None
        if v is not None:
            detected += 1
            ultimo = v
        positions.append(v)
    labios = _labios_de(landmarks_por_frame, (frames[0].shape[1], frames[0].shape[0]) if frames else None)
    if labios and labios.get("forma_norm") is not None:
        try:
            labios.update(_parecido_boca(labios["forma_norm"], p) or {})
        except Exception as e:
            print(f"[AVISO] No se pudo comparar la boca con la de referencia ({e}).", flush=True)
    filled = fill_missing_frames(positions)
    if filled is None or detected / len(frames) < MIN_DETECCION_CARA:
        return {"valid": False, "en_modelo": en_modelo, "reason": "no se vio la cara completa", "labios": labios}
    if not en_modelo:           # palabra que el modelo visual no conoce: solo se miden los labios
        return {"valid": True, "en_modelo": False, "labios": labios}

    if instantes is not None:
        filled = _a_fps_modelo(filled, instantes)
    sequence, mask = preprocess_sequence(filled, _state["max_frames_cara"])
    sequence, mask = sequence.to(DEVICE), mask.to(DEVICE)
    with torch.inference_mode():
        probs = torch.softmax(_state["model_cara"](sequence, src_key_padding_mask=mask), dim=1)[0]
    top = int(torch.argmax(probs).item())
    clase_top = clases[top]
    prob_top = float(probs[top].item())
    p_c = float(probs[clases.index(f"{p}_correcto")].item())
    p_i = float(probs[clases.index(f"{p}_incorrecto")].item())
    veto = clase_top == f"{p}_incorrecto" and prob_top >= VISUAL_VETO_PROB
    print(f"[predict_video] {p}: top={clase_top} {prob_top:.2f} | correcto={p_c:.2f} incorrecto={p_i:.2f} | veto={veto}")
    return {
        "valid": True, "en_modelo": True, "clase": clase_top, "prob": round(prob_top, 3),
        "prob_correcto": round(p_c, 3), "prob_incorrecto": round(p_i, 3), "veto": veto, "labios": labios,
    }


_CACHE_LM = {"ruta": None, "lm": {}}      # landmarks ya calculados de UN video subido (instante en ms -> puntos): las ventanas de palabras vecinas se cruzan y no se repiten


def _opinion_visual_tramo(ruta_video, t0, t1, palabra):
    """Opinión del TCN + Conformer sobre la boca en el tramo [t0, t1] (segundos) de un VIDEO SUBIDO, para una palabra que el modelo conoce.
    Devuelve {prob_correcto, clase, prob, ...} o None si el modelo no conoce la palabra, el archivo no tiene video o no se vio la cara."""
    if _state["model_cara"] is None or _state["landmarker"] is None:
        return None
    clases = _state["class_names_cara"]
    p = _normalizar_palabra(palabra)
    en_modelo = f"{p}_correcto" in clases and f"{p}_incorrecto" in clases      # si no la conoce, igual se miden los labios
    cap = cv2.VideoCapture(ruta_video)
    try:
        if not cap.isOpened():
            return None
        # El modelo visual se entrenó con tomas de ~2,4 s (≈60 cuadros): con solo el tramo de la palabra (0,5 s) se equivoca. Se le da una ventana de 2,4 s centrada en la palabra.
        centro = (t0 + t1) / 2.0
        # Palabra que el modelo no conoce: solo se miden los labios, basta el tramo de la palabra (antes se analizaban 2,4 s por cada palabra y un video de 36 s tardaba 14 minutos).
        ini, fin = (max(0.0, centro - 1.2), centro + 1.2) if en_modelo else (max(0.0, centro - max((t1 - t0) / 2 + 0.15, 0.4)), centro + max((t1 - t0) / 2 + 0.15, 0.4))
        frames, instantes = [], []
        # Se avanza cuadro a cuadro (sin saltar con «seek»: los .webm grabados en el navegador no siempre lo permiten) y solo se decodifica el tramo pedido.
        vueltas, ultimo_t, quietos = 0, -1.0, 0
        while len(frames) < 300:
            vueltas += 1
            if vueltas > 60000 or not cap.grab():          # tope: un archivo sin video o dañado no debe colgar el servidor
                break
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            quietos = quietos + 1 if t == ultimo_t else 0
            ultimo_t = t
            if quietos > 60:                               # el tiempo no avanza: no hay video de verdad
                break
            if t < ini:
                continue
            if t > fin:
                break
            ok, frame = cap.retrieve()
            if not ok:
                break
            h, w = frame.shape[:2]
            if w > MAX_FRAME_WIDTH:
                frame = cv2.resize(frame, (MAX_FRAME_WIDTH, round(h * MAX_FRAME_WIDTH / w)), interpolation=cv2.INTER_AREA)
            frames.append(frame)
            instantes.append(int(round(t * 1000)))
    finally:
        cap.release()
    if not frames:
        return None
    if _CACHE_LM["ruta"] != ruta_video:
        _CACHE_LM["ruta"], _CACHE_LM["lm"] = ruta_video, {}
    nuevos = [i for i, k in enumerate(instantes) if k not in _CACHE_LM["lm"]]
    if nuevos and len(frames) >= MIN_FRAMES_VALID:
        calculados = detect_landmarks_batch(_state["landmarker"], [frames[i] for i in nuevos])
        for i, lm in zip(nuevos, calculados):
            _CACHE_LM["lm"][instantes[i]] = lm
    lms = [_CACHE_LM["lm"].get(k) for k in instantes] if len(frames) >= MIN_FRAMES_VALID else None
    r = _clasificar_frames(frames, p, clases, en_modelo, landmarks=lms, instantes=instantes)
    if not r or not r.get("valid"):
        print(f"[opinion_visual] {p}: sin opinión de la boca ({(r or {}).get('reason', 'sin cuadros')})")
        return None
    if not en_modelo:
        r["concluyente"] = False
        return r
    # Solo vale si el modelo reconoce la boca como ESTA palabra (si cree que es otra, no hay opinión). Se compara «bien dicha» contra «mal dicha» de la misma palabra.
    suma = r["prob_correcto"] + r["prob_incorrecto"]
    r["concluyente"] = str(r["clase"]).startswith(p + "_") and suma >= 0.3
    r["rel_correcto"] = round(r["prob_correcto"] / suma, 3) if suma > 0 else None
    return r


# Para que la tarjeta gráfica (6 GB, compartida entre Whisper, wav2vec2 y HRNet) no se llene, solo se atiende UNA petición pesada de audio y UNA de video a la vez
# (las demás esperan su turno). Una petición de audio y otra de video sí pueden correr juntas: es lo que pasa cuando el video de una respuesta se analiza
# por detrás mientras el niño contesta la siguiente. Siempre se toma primero el candado de audio y luego el de video, así no hay bloqueos mutuos.
_CANDADO_AUDIO = asyncio.Lock()
_CANDADO_VIDEO = asyncio.Lock()
_RUTAS_AUDIO = ("/evaluacion/conversacion/turno", "/evaluacion/analizar", "/predict", "/predict_frase")
_RUTAS_VIDEO = ("/predict_video", "/plantilla_labios")


@app.middleware("http")
async def una_peticion_pesada_a_la_vez(request, call_next):
    ruta = request.url.path
    if ruta == "/evaluacion/archivo":                       # audio y video juntos
        async with _CANDADO_AUDIO:
            async with _CANDADO_VIDEO:
                return await call_next(request)
    if ruta in _RUTAS_AUDIO:
        async with _CANDADO_AUDIO:
            return await call_next(request)
    if ruta in _RUTAS_VIDEO:
        async with _CANDADO_VIDEO:
            return await call_next(request)
    return await call_next(request)


@app.post("/predict_video")
async def predict_video(file: UploadFile = File(...), palabra: str = Form(...)):
    """Opinión del modelo de cara completa (CNN liviana) sobre UNA palabra: solo video, sin audio.
    Para las palabras que no están en el modelo devuelve en_modelo=False."""
    if _state["model_cara"] is None:
        raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo.")
    clases = _state["class_names_cara"]
    p = _normalizar_palabra(palabra)
    en_modelo = f"{p}_correcto" in clases and f"{p}_incorrecto" in clases

    suffix = os.path.splitext(file.filename or "")[1] or ".webm"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    try:
        cap = cv2.VideoCapture(tmp_path)
        frames = []
        while cap.isOpened():
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            if w > MAX_FRAME_WIDTH:
                frame = cv2.resize(frame, (MAX_FRAME_WIDTH, round(h * MAX_FRAME_WIDTH / w)), interpolation=cv2.INTER_AREA)
            frames.append(frame)
        cap.release()
        return _clasificar_frames(frames, p, clases, en_modelo)
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


FRASE_DISTANCIA_MAXIMA = 0.48


def _distancia_frase(frase, resultado):
    try:
        import audio_pronunciation as _ap
        _ids, usados = _ap._phoneme_to_token_ids(_ap.texto_a_fonemas(frase), _state["audio_vocab"])
        reconocidos = resultado["reconocido_libre"].split()
        if not usados:
            return None
        d = _ap._distancia_edicion(usados, reconocidos)
        return d / max(len(usados), len(reconocidos), 1)
    except Exception:
        return None


@app.post("/predict_frase")
async def predict_frase(
    audio: UploadFile = File(...),
    frase: str = Form(...),
    palabra: str = Form(...),
):
    if _state["audio_model"] is None:
        raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo de audio.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_audio:
        shutil.copyfileobj(audio.file, tmp_audio)
        audio_path = tmp_audio.name

    audio_recortado_path = None
    try:
        resultado = _score_word_in_sentence(audio_path, frase, palabra)
        if resultado is None:
            return {"valid": False, "reason": "no se pudo analizar el audio -- probá de nuevo"}

        audio_recortado_path = resultado.get("audio_recortado_path")

        if not resultado.get("frase_completa_dicha", True):
            _guardar_debug_frase(audio_path, audio_recortado_path, palabra, "incompleta")
            return {
                "valid": False,
                "frase_incompleta": True,
                "reason": "decí toda la frase, despacito -- ¡vos podés!",
            }

        dist_frase = _distancia_frase(frase, resultado)
        if dist_frase is None:
            frase_ok = resultado.get("resto_de_la_frase_ok", True)
        else:
            frase_ok = dist_frase <= FRASE_DISTANCIA_MAXIMA
        if not frase_ok:
            _guardar_debug_frase(audio_path, audio_recortado_path, palabra,
                                 f"distinta_d{'' if dist_frase is None else round(dist_frase, 2)}")
            return {
                "valid": False,
                "frase_distinta": True,
                "reason": "repetí la frase de arriba tal cual -- ¡dale, de nuevo!",
            }

        clf_resultado = _classify_audio(audio_recortado_path, palabra) if audio_recortado_path else None

        gop_ok = len(resultado["sospechosos"]) == 0 and resultado["palabra_reconocida"]

        clf_confiable = clf_resultado is not None and clf_resultado["prob"] >= AUDIO_MIN_CONFIDENCE
        if clf_confiable:
            veredicto_final = "bien" if clf_resultado["es_correcto"] else "a_practicar"
            fuente = "clasificador"
        else:
            veredicto_final = "bien" if gop_ok else "a_practicar"
            fuente = "gop"
        tipo_error = resultado.get("tipo_error_audio") if veredicto_final == "a_practicar" else None

        if veredicto_final == "a_practicar" or not clf_confiable:
            _prob_dbg = f"{clf_resultado['prob']:.2f}" if clf_resultado else "sinclf"
            _guardar_debug_frase(audio_path, audio_recortado_path, palabra,
                                 f"{veredicto_final}_{fuente}_clf{_prob_dbg}")

        prob_str = f"{clf_resultado['prob']:.2f}" if clf_resultado else "?"
        clase_str = clf_resultado["clase_predicha"] if clf_resultado else "sin dato"
        print(f"[predict-frase] palabra={palabra!r} en frase={frase!r} | "
              f"GOP {'bien' if gop_ok else 'sospechoso'} | "
              f"clasificador {clase_str} prob={prob_str} | decide={fuente} -> {veredicto_final}")

        db.save_attempt(
            class_name=f"{palabra}_en_frase", palabra=palabra, correcta=(veredicto_final == "bien"),
            tipo_error=tipo_error, prob=clf_resultado["prob"] if clf_resultado else (0.0 if gop_ok else 1.0),
        )

        return {
            "valid": True,
            "palabra": palabra,
            "frase": frase,
            "correcta": veredicto_final == "bien",
            "veredicto_final": veredicto_final,
            "decidido_por": fuente,
            "audio": {
                "fonemas": resultado["fonemas"],
                "scores": resultado["scores"],
                "sospechosos": resultado["sospechosos"],
                "reconocido_libre": resultado["reconocido_libre"],
                "sonido_reconocido": resultado["sonido_reconocido"],
                "palabra_reconocida": resultado["palabra_reconocida"],
            },
            "audio_clasificador": clf_resultado,
            "tipo_error": tipo_error,
            "confianza_suficiente": True,
        }
    finally:
        if audio_recortado_path:
            try:
                os.remove(audio_recortado_path)
            except OSError:
                pass
        try:
            os.remove(audio_path)
        except OSError:
            pass


def _ciclos_pataka(tokens):
    siguiente = {"p": "t", "t": "k", "k": "p"}
    esperado, ciclos = "p", 0
    for tok in tokens:
        base = tok[:1]
        if base == esperado:
            if esperado == "k":
                ciclos += 1
            esperado = siguiente[esperado]
    return ciclos


_PALABRAS_DE_RELLENO = {"en", "un", "una", "el", "la", "los", "las", "de", "del", "y", "e", "o", "a", "al", "con", "por"}
_UMBRAL_SONIDO_MAL = -4.0


def _palabras_flojas(texto, resultado):
    try:
        import audio_pronunciation as _ap
        vocab = _state["audio_vocab"]
        palabras, pos, malas = texto.split(), 0, []
        for pal in palabras:
            _ids, usados = _ap._phoneme_to_token_ids(_ap.texto_a_fonemas(pal), vocab)
            n = len(usados)
            if n == 0:
                continue
            if pal.lower() not in _PALABRAS_DE_RELLENO:
                scores = resultado["scores"][pos:pos + n]
                if any(sc is None or sc < _UMBRAL_SONIDO_MAL for sc in scores):
                    malas.append(pal)
            pos += n
        if pos != len(resultado["fonemas"]):
            return None
        return malas
    except Exception:
        return None


@app.post("/ejercicio_resultado")
def ejercicio_resultado(
    ejercicio_id: str = Form(...),
    tipo: str = Form(...),
    correcto: bool = Form(...),
    fuerza: int = Form(None),
    aguante: int = Form(None),
    parejo: int = Form(None),
    voz: int = Form(None),
    porcentaje_ok: float = Form(None),
    tipo_error: str = Form(None),
):
    if tipo not in ("praxia", "soplo", "voz", "practica", "diagnostico", "evaluacion", "palabra"):
        raise HTTPException(status_code=400, detail="tipo tiene que ser praxia, soplo, voz, practica, diagnostico, evaluacion o palabra.")
    for nombre, valor in (("fuerza", fuerza), ("aguante", aguante), ("parejo", parejo), ("voz", voz)):
        if valor is not None and not 1 <= valor <= 3:
            raise HTTPException(status_code=400, detail=f"{nombre} va de 1 a 3 estrellas.")
    guardado = db.save_ejercicio(
        ejercicio_id=ejercicio_id[:40], tipo=tipo, correcto=correcto, fuerza=fuerza, aguante=aguante,
        parejo=parejo, voz=voz, porcentaje_ok=porcentaje_ok, tipo_error=tipo_error,
    )
    return {"guardado": guardado}


@app.get("/ejercicios/resumen")
def ejercicios_resumen():
    filas = db.get_ejercicios_resumen()
    return {"ejercicios": filas if filas is not None else [], "base_de_datos": filas is not None}


# Voz natural de Fofo: Piper (es_MX-voz-foni-high, licencia Apache-2.0), corre sin internet.
# Las frases ya dichas se guardan en data/voz_cache para no volver a generarlas.
PIPER_VOZ_PATH = os.path.join(BASE_DIR, "models", "piper", "es_MX-voz-foni-high.onnx")
_piper = {"voz": None, "fallo": False}
_piper_lock = threading.Lock()


def _voz_piper():
    if _piper["fallo"]:
        return None
    if _piper["voz"] is None:
        try:
            from piper import PiperVoice
            _piper["voz"] = PiperVoice.load(PIPER_VOZ_PATH)
            print("Voz natural de Fofo (Piper) cargada.")
        except Exception as e:
            print(f"[voz] Piper no disponible: {e}")
            _piper["fallo"] = True
            return None
    return _piper["voz"]


# Se carga en segundo plano al arrancar para que la primera frase de Fofo no tarde.
threading.Thread(target=_voz_piper, daemon=True).start()


def _precargar_llm():
    """Carga el modelo de lenguaje local cuando los modelos de audio ya están (así el primer turno de la charla no espera y la tarjeta ya sabe cuánto espacio queda)."""
    import time as _t
    for _ in range(600):
        if _state.get("audio_model") is not None:
            break
        _t.sleep(1)
    try:
        import llm as _llm
        if _llm.disponible():
            _llm._cargar()
    except Exception as e:
        print(f"[llm] No se pudo precargar: {e}", flush=True)


threading.Thread(target=_precargar_llm, daemon=True).start()


def _wav_a_array(ruta):
    with wave.open(ruta, "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0, w.getframerate()


def _array_a_wav(x, sr, ruta):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def _voz_con_g(voz, palabra, resto, ruta):
    """La voz de Piper dice las palabras que empiezan con G como si fueran con K ("gato" suena "cato"). Truco: se dice dentro
    de "el gato", donde la G sí sale sonora (se prueba varias veces y se comprueba con el modelo de audio), y se recorta desde
    la G. Devuelve True si pudo armar el audio en `ruta`."""
    import re as _re
    if _state["audio_model"] is None:
        return False
    vocab = _state["audio_vocab"]
    g_id = vocab.get("\u0261")
    if g_id is None:
        return False
    tmp = ruta + ".t.wav"
    elegido = None
    for _ in range(8):
        with wave.open(tmp, "wb") as w:
            voz.synthesize_wav(f"Di: ¡el {palabra}!", w)
        x, sr = _wav_a_array(tmp)
        wav = load_audio_16k(tmp)
        inp = _state["audio_feature_extractor"](wav.numpy(), sampling_rate=TARGET_SAMPLE_RATE, return_tensors="pt")
        with torch.inference_mode():
            ids = torch.argmax(_state["audio_model"](inp.input_values.to(DEVICE)).logits, -1)[0].tolist()
        if g_id in ids:
            elegido = (x, sr, ids.index(g_id) * 0.02)
            break
    if elegido is None:
        return False
    x, sr, t = elegido
    gato = x[max(int((t - 0.05) * sr), 0):]
    with wave.open(tmp, "wb") as w:
        voz.synthesize_wav("Di:", w)
    di, sr2 = _wav_a_array(tmp)
    partes = [di, np.zeros(int(0.18 * sr2), dtype=np.float32), gato]
    if resto.strip(" .,;:"):
        with wave.open(tmp, "wb") as w:
            voz.synthesize_wav(resto.strip(), w)
        partes += [np.zeros(int(0.25 * sr2), dtype=np.float32), _wav_a_array(tmp)[0]]
    _array_a_wav(np.concatenate(partes), sr2, ruta + ".tmp")
    try:
        os.remove(tmp)
    except OSError:
        pass
    return True


def _para_piper(t):
    """Piper dice la Y entre vocales como «dy» ("papaya" → «papa-dya», «papa ia»): se escribe con LL, que la voz dice bien."""
    import re as _re
    v = "aeiouáéíóú"
    t = _re.sub(rf"(?<=[{v}])y(?=[{v}])", "ll", t, flags=_re.IGNORECASE)
    return _re.sub(rf"([Yy])(?=[{v}])", lambda m: "Ll" if m.group(1) == "Y" else "ll", t)


_kokoro = {"pipe": None, "fallo": False}


def _kokoro_audio(texto, voz_k, velocidad):
    """Audio (array float, 24 kHz) de Kokoro (otra voz, ya descargada) o None si no está disponible."""
    if _kokoro["fallo"]:
        return None
    try:
        if _kokoro["pipe"] is None:
            from kokoro import KPipeline
            _kokoro["pipe"] = KPipeline(lang_code="e", repo_id="hexgrad/Kokoro-82M")
        trozos = [a.detach().cpu().numpy() if hasattr(a, "detach") else np.asarray(a) for _, _, a in _kokoro["pipe"](texto, voice=voz_k, speed=velocidad)]
        return np.concatenate(trozos).astype(np.float32) if trozos else None
    except Exception as e:
        print(f"[AVISO] Kokoro no disponible ({e}).")
        _kokoro["fallo"] = True
        return None


_voces_piper = {"lista": None}


def _todas_las_voces(voz_base):
    """La voz de siempre y las demás voces en español de Piper que estén en models/piper (compiten por decir mejor cada parte)."""
    if _voces_piper["lista"] is None:
        lista = [voz_base]
        from piper import PiperVoice
        for nombre in ("es_MX-ald-medium", "es_ES-davefx-medium", "es_ES-sharvard-medium", "es_AR-daniela-high"):
            ruta_v = os.path.join(BASE_DIR, "models", "piper", nombre + ".onnx")
            if os.path.exists(ruta_v):
                try:
                    lista.append(PiperVoice.load(ruta_v))
                except Exception as e:
                    print(f"[AVISO] No pude cargar la voz {nombre}: {e}")
        _voces_piper["lista"] = lista
    return _voces_piper["lista"]


_VOCES_NEURALES = ("es-AR-ElenaNeural", "es-ES-ElviraNeural", "es-MX-DaliaNeural", "es-MX-JorgeNeural", "es-US-PalomaNeural", "es-CO-SalomeNeural")
_neural = {"sin_red_hasta": 0.0}


def _edge_audio(texto, voz_e, rate):
    """Audio (array float, frecuencia) de una voz neuronal de Microsoft (edge-tts, necesita internet SOLO al generar; el resultado queda
    guardado en data/voz_cache). Devuelve None si no hay internet o falla."""
    if time.time() < _neural["sin_red_hasta"]:
        return None
    ruta_mp3 = os.path.join(tempfile.gettempdir(), f"fk_edge_{os.getpid()}_{threading.get_ident()}.mp3")
    try:
        import asyncio
        import edge_tts
        import torchaudio
        asyncio.run(edge_tts.Communicate(texto, voz_e, rate=rate, volume="+40%").save(ruta_mp3))
        w, sr = torchaudio.load(ruta_mp3)
        return w.mean(dim=0).numpy().astype(np.float32), int(sr)
    except Exception as e:
        print(f"[AVISO] Voz neuronal no disponible ({e}); sigo con las voces locales.")
        _neural["sin_red_hasta"] = time.time() + 120
        return None
    finally:
        try:
            os.remove(ruta_mp3)
        except OSError:
            pass


def _recorte_candidato(x, sr):
    """Quita silencios de los bordes, aplica fundidos y normaliza el volumen. Devuelve el audio listo o None si queda muy corto."""
    umbral = 0.02 * float(np.max(np.abs(x)) or 1.0)
    idx = np.where(np.abs(x) > umbral)[0]
    if len(idx) < int(0.05 * sr):
        return None
    trozo = x[max(idx[0] - int(0.03 * sr), 0):min(idx[-1] + int(0.05 * sr), len(x))].copy()
    n = min(int(0.015 * sr), len(trozo) // 4)
    trozo[:n] *= np.linspace(0.0, 1.0, n)
    trozo[-n:] *= np.linspace(1.0, 0.0, n)
    trozo = trozo / (float(np.max(np.abs(trozo))) or 1.0)
    trozo = (np.tanh(trozo * 3.0) / np.tanh(3.0) * 0.97).astype(np.float32)   # limitador suave: sube mucho el volumen sin deformar
    return np.concatenate([np.zeros(int(0.05 * sr), dtype=np.float32), trozo, np.zeros(int(0.1 * sr), dtype=np.float32)])


def _quitar_cola(x, sr, frag):
    """Recorta lo que sobra DESPUÉS del último sonido de `frag` (la «o» que se cuela en «per» y suena «pero»): alinea los sonidos de la parte
    con el modelo de audio y corta justo cuando termina el último. Si no puede alinear, deja el audio igual."""
    try:
        import torchaudio
        import torchaudio.functional as _F
        vocab = _state["audio_vocab"]
        fon = _texto_a_fonemas(frag)
        ids = [vocab[f] for f in fon if f in vocab]
        if len(ids) != len(fon) or not ids:
            return x
        w16 = torchaudio.functional.resample(torch.from_numpy(x), sr, TARGET_SAMPLE_RATE) if sr != TARGET_SAMPLE_RATE else torch.from_numpy(x)
        inp = _state["audio_feature_extractor"](w16.numpy(), sampling_rate=TARGET_SAMPLE_RATE, return_tensors="pt")
        with torch.inference_mode():
            lp = torch.log_softmax(_state["audio_model"](inp.input_values.to(DEVICE)).logits, dim=-1)
        lab, sc = _F.forced_align(lp, torch.tensor([ids], dtype=torch.int32, device=DEVICE), blank=vocab["<pad>"])
        spans = _F.merge_tokens(lab[0], sc[0].exp())
        if len(spans) != len(ids):
            return x
        fin = int((spans[-1].end * 0.02 + 0.07) * sr)
        if len(x) - fin < int(0.04 * sr):
            return x
        y = x[:fin].copy()
        n = min(int(0.02 * sr), len(y) // 4)
        y[-n:] *= np.linspace(1.0, 0.0, n)
        return y
    except Exception:
        return x


def _mejor_neural(frag, cand, hasta_puntaje=2.5, rates=("-50%", "-35%")):
    """Prueba el texto `frag` con las voces neuronales y devuelve (audio, sr, puntaje) de la que el modelo de audio lee MEJOR."""
    n_frag = len(_texto_a_fonemas(frag))
    mejor = None
    for ve in _VOCES_NEURALES:
        for rate in rates:
            r = _edge_audio(frag + ".", ve, rate)
            if r is None:
                if time.time() < _neural["sin_red_hasta"]:
                    return mejor
                continue
            audio = _recorte_candidato(_quitar_cola(r[0], r[1], frag), r[1])
            if audio is None:
                continue
            _array_a_wav(audio, r[1], cand)
            pt = _puntaje_parte(cand, frag, n_frag)
            print(f"[neural] {frag!r} {ve} {rate}: {pt}")
            if pt is not None and (mejor is None or pt > mejor[2]):
                mejor = (audio, r[1], pt)
            if mejor and mejor[2] >= hasta_puntaje:
                return mejor
    return mejor


def _variantes_escritas(frag):
    """Formas de escribir una parte para que la voz la diga mejor (la voz lee distinto «per», «pér» o «peer»)."""
    import re as _re
    v = [frag]
    m = _re.search(r"[aeiou]", frag)
    if m:
        i = m.start()
        v.append(frag[:i] + "áéíóú"["aeiou".index(frag[i])] + frag[i + 1:])
        v.append(frag[:i + 1] + frag[i] + frag[i + 1:])
    if "rr" in frag:
        v.append(frag.replace("rr", "rrr"))
    return list(dict.fromkeys(v))


def _puntaje_parte(ruta_wav, frag, n_frag):
    """Qué tan bien lee el modelo de audio la parte `frag` (más alto = mejor): puntaje medio de sus sonidos, castigando sobras o faltas,
    con un premio si lo que oye es EXACTAMENTE los sonidos de la parte."""
    r = _score_audio_pronunciation(ruta_wav, frag)
    sco = [v for v in ((r or {}).get("scores") or []) if v is not None]
    if not sco:
        return None
    libre = [t.replace("ː", "") for t in str((r or {}).get("reconocido_libre") or "").split()]
    esperado = [t.replace("ː", "") for t in _texto_a_fonemas(frag)]
    pt = float(np.mean(sco)) - 0.7 * max(0, len(libre) - n_frag) - 0.5 * max(0, n_frag - len(libre))
    if libre == esperado:
        pt += 3.0
    return pt


def _spans_de(x, sr, texto):
    """Alinea los sonidos de `texto` con el audio `x` (modelo de audio). Devuelve (fonemas, spans) o (None, None)."""
    try:
        import torchaudio.functional as _F
        vocab = _state["audio_vocab"]
        fon = _texto_a_fonemas(texto)
        ids = [vocab[f] for f in fon if f in vocab]
        if len(ids) != len(fon) or not ids:
            return None, None
        w16 = _F.resample(torch.from_numpy(x), sr, TARGET_SAMPLE_RATE) if sr != TARGET_SAMPLE_RATE else torch.from_numpy(x)
        inp = _state["audio_feature_extractor"](w16.numpy(), sampling_rate=TARGET_SAMPLE_RATE, return_tensors="pt")
        with torch.inference_mode():
            lp = torch.log_softmax(_state["audio_model"](inp.input_values.to(DEVICE)).logits, dim=-1)
        lab, sc = _F.forced_align(lp, torch.tensor([ids], dtype=torch.int32, device=DEVICE), blank=vocab["<pad>"])
        spans = _F.merge_tokens(lab[0], sc[0].exp())
        return (fon, spans) if len(spans) == len(ids) else (None, None)
    except Exception:
        return None, None


def _unir_con_fundido(a, b, sr, ms=12):
    n = min(int(ms / 1000 * sr), len(a), len(b))
    if n <= 0:
        return np.concatenate([a, b])
    f = np.linspace(0.0, 1.0, n, dtype=np.float32)
    return np.concatenate([a[:-n], a[-n:] * (1 - f) + b[:n] * f, b[n:]])


def _voz_vibrante(frag, palabra, ruta):
    """Partes que terminan en R (per, perr, car, carr). Suena natural: una voz neuronal dice la palabra ENTERA despacio (perro, perrrro...)
    y se corta justo donde termina la R, así la vibración sale como la dice una persona, con la sílaba de antes bien pegada. Se prueban
    varias voces y varias formas de escribirla (más R = vibra más) y se queda la que da la duración pedida: «per» una vibración corta,
    «perr» el doble de tiempo. Devuelve True si armó el audio en ruta+'.tmp'."""
    import re as _re
    m = _re.match(r"^(.+[aeiouáéíóú])(rr?)$", frag)
    if not m or "rr" not in palabra or _state["audio_model"] is None:
        return False
    pre, erre = m.group(1), m.group(2)
    objetivo = 0.30 if erre == "rr" else 0.15
    k = len(_texto_a_fonemas(pre))                          # índice del sonido R dentro de la palabra
    n_pre = k
    variantes = [palabra, palabra.replace("rr", "rrr"), palabra.replace("rr", "rrrr")]
    cand = ruta + ".v.wav"
    quitar = lambda t: t.replace("ː", "")
    mejor = None
    for ve in _VOCES_NEURALES[:3]:
        for var in variantes:
            r = _edge_audio(var + ".", ve, "-50%")
            if r is None:
                continue
            x, sr = r
            fon, spans = _spans_de(x, sr, palabra)
            if spans is None or k + 1 >= len(spans):
                continue
            dur = (spans[k + 1].start - spans[k].start) * 0.02       # la R dura hasta donde empieza la vocal siguiente
            umbral = 0.02 * float(np.max(np.abs(x)) or 1.0)
            idx = np.where(np.abs(x) > umbral)[0]
            ini = max((idx[0] if len(idx) else 0) - int(0.03 * sr), 0)
            for atras in (0.03, 0.06, 0.09, 0.12):
                fin = int((spans[k + 1].start * 0.02 - atras) * sr)  # un poco antes de la vocal siguiente (el pico del modelo llega tarde)
                if fin - ini < int(0.12 * sr):
                    continue
                pieza = x[ini:fin].copy()
                n = min(int(0.02 * sr), len(pieza) // 4)
                pieza[-n:] *= np.linspace(1.0, 0.0, n)
                _array_a_wav(np.concatenate([np.zeros(int(0.05 * sr), dtype=np.float32), pieza / (float(np.max(np.abs(pieza))) or 1.0) * 0.97, np.zeros(int(0.1 * sr), dtype=np.float32)]), sr, cand)
                rr_ = _score_audio_pronunciation(cand, frag) or {}
                libre = [quitar(t_) for t_ in str(rr_.get("reconocido_libre") or "").split()]
                # Solo vale si lo que se oye es la sílaba y después puras R (nada de «pedro», «perro» ni «vʌ» al final).
                limpio = len(libre) >= n_pre + 1 and all(t_ in ("r", "ɾ", "rr") for t_ in libre[n_pre:]) and len(libre) <= n_pre + 3
                print(f"[vibrante] {frag!r} {ve} {var} -{atras}: R {dur:.2f}s oye={libre} {'OK' if limpio else 'no'}")
                if not limpio:
                    continue
                dif = abs(dur - objetivo)
                if mejor is None or dif <= mejor[0] + 0.005:   # a igualdad, el corte más temprano (menos riesgo de que se cuele la vocal siguiente)
                    mejor = (dif, pieza.copy(), sr, dur)
        if mejor is not None and mejor[0] < 0.05:
            break
    if os.path.exists(cand):
        os.remove(cand)
    if mejor is None:
        return False
    _, pieza, sr, dur = mejor
    pieza = (pieza / (float(np.max(np.abs(pieza))) or 1.0) * 0.97).astype(np.float32)   # solo normaliza: igual que lo que se revisó (sin limitador, que levantaba la «o» final)
    n = min(int(0.02 * sr), len(pieza) // 4)
    pieza[:n] *= np.linspace(0.0, 1.0, n)
    pieza[-n:] *= np.linspace(1.0, 0.0, n)
    _array_a_wav(np.concatenate([np.zeros(int(0.05 * sr), dtype=np.float32), pieza, np.zeros(int(0.1 * sr), dtype=np.float32)]), sr, ruta + ".tmp")
    print(f"[voz-vibrante] {frag!r} de {palabra!r}: R natural de {dur:.2f}s (pedida {objetivo:.2f}s)")
    return True


def _voz_parte(voz, palabra, desde, hasta, ruta, frag=None):
    """Una parte de la palabra (rro, pe, car, carr) dicha como SONIDO, no deletreada: Piper lee «rro» como «erre erre o» y «pe» como
    el nombre de la letra. Se dice la palabra entera varias veces (la voz varía un poco cada vez), se alinean sus fonemas con el
    modelo de audio, se corta el tramo pedido con distintos finales y se queda con el que MEJOR suena (el que el modelo reconoce
    más limpio como `frag`, sin sobras de la sílaba siguiente). Devuelve True si armó el audio en ruta+'.tmp'."""
    import torchaudio.functional as _F
    from piper import SynthesisConfig
    if _state["audio_model"] is None:
        return False
    vocab = _state["audio_vocab"]
    fon = _texto_a_fonemas(palabra)
    ids = [vocab[f] for f in fon if f in vocab]
    if len(ids) != len(fon) or hasta > len(ids):
        return False
    blank = vocab["<pad>"]
    voces = _todas_las_voces(voz)
    tmp = ruta + ".t.wav"
    cand = ruta + ".c.wav"
    n_frag = len(_texto_a_fonemas(frag)) if frag else 0
    mejor, mejor_pt = None, -1e9
    if frag:
        nb = _mejor_neural(frag, cand)
        if nb:
            mejor, mejor_pt = (nb[0], nb[1]), nb[2]
    if mejor is not None and mejor_pt >= -8.0:
        # Una voz neuronal ya la dice bien: no hace falta seguir con las voces locales (que son más lentas y peores).
        _array_a_wav(mejor[0], mejor[1], ruta + ".tmp")
        for f_ in (tmp, cand):
            try:
                os.remove(f_)
            except OSError:
                pass
        print(f"[voz-parte] {frag!r} de {palabra!r}: neuronal, puntaje {mejor_pt:.2f}")
        return True
    for voz, largo_p, noise in [(vz_, l_, n_) for l_ in (1.0, 1.2) for n_ in (0.5, 0.35) for vz_ in voces]:
        if mejor_pt >= 2.5:
            break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
        with wave.open(tmp, "wb") as w:
            voz.synthesize_wav(_para_piper(palabra), w, syn_config=SynthesisConfig(length_scale=largo_p, noise_scale=noise, noise_w_scale=0.55))
        x, sr = _wav_a_array(tmp)
        wav = load_audio_16k(tmp)
        inp = _state["audio_feature_extractor"](wav.numpy(), sampling_rate=TARGET_SAMPLE_RATE, return_tensors="pt")
        with torch.inference_mode():
            lp = torch.log_softmax(_state["audio_model"](inp.input_values.to(DEVICE)).logits, dim=-1)
        lab, sc = _F.forced_align(lp, torch.tensor([ids], dtype=torch.int32, device=DEVICE), blank=blank)
        spans = _F.merge_tokens(lab[0], sc[0].exp())
        if len(spans) != len(ids):
            continue
        # Finales posibles: la parte puede terminar a la mitad, a los 3/4 o al final del último sonido (la R fuerte se alarga y se pega a la vocal siguiente).
        _fin = [(1.0, 0.12), (1.0, 0.2)] if hasta == len(ids) else [(1.0, e_) for e_ in (-0.02, 0.0, 0.03, 0.06)]
        for ini_extra, (frac, fin_extra) in [(a_, b_) for a_ in (0.04, 0.09) for b_ in _fin]:
            t0 = spans[desde].start * 0.02 - ini_extra   # un poco antes: las oclusivas (P, T, K) arrancan antes de que el modelo las marque
            if desde > 0:
                t0 = max(t0, spans[desde - 1].end * 0.02)
            t0 = max(t0, 0.0)
            _sp = spans[hasta - 1]
            t1 = (_sp.start + frac * (_sp.end - _sp.start)) * 0.02 + fin_extra
            trozo = x[max(int(t0 * sr), 0):int(t1 * sr)].copy()
            if len(trozo) < int(0.08 * sr):
                continue
            n = min(int(0.015 * sr), len(trozo) // 4)
            trozo[:n] *= np.linspace(0.0, 1.0, n)
            trozo[-n:] *= np.linspace(1.0, 0.0, n)
            pico = float(np.max(np.abs(trozo))) or 1.0
            trozo = trozo * min(0.9 / pico, 3.0)
            audio = np.concatenate([np.zeros(int(0.05 * sr), dtype=np.float32), trozo, np.zeros(int(0.1 * sr), dtype=np.float32)])
            pt = 0.0
            if frag:
                _array_a_wav(audio, sr, cand)
                pt = _puntaje_parte(cand, frag, n_frag)
                if pt is None:
                    continue
            if mejor is None or pt > mejor_pt:
                mejor, mejor_pt = (audio, sr), pt
            if not frag:
                break
        if not frag and mejor is not None:
            break
    # Además de cortar la palabra entera, se prueba decir la parte escrita de varias formas (per, pér, peer...) y se compara con lo cortado.
    if frag:
        for v in _variantes_escritas(frag):
            if mejor_pt >= 2.5:
                break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
            for voz, noise in [(vz_, n_) for n_ in (0.35, 0.5) for vz_ in voces]:
                if mejor_pt >= 2.5:
                    break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
                for largo in (1.25,):
                    if mejor_pt >= 2.5:
                        break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
                    try:
                        with wave.open(tmp, "wb") as w:
                            voz.synthesize_wav(_para_piper(v), w, syn_config=SynthesisConfig(length_scale=largo, noise_scale=noise, noise_w_scale=0.55))
                        x, sr = _wav_a_array(tmp)
                    except Exception:
                        continue
                    umbral = 0.02 * float(np.max(np.abs(x)) or 1.0)
                    idx = np.where(np.abs(x) > umbral)[0]
                    if len(idx) < int(0.05 * sr):
                        continue
                    trozo = x[max(idx[0] - int(0.03 * sr), 0):min(idx[-1] + int(0.05 * sr), len(x))].copy()
                    n = min(int(0.015 * sr), len(trozo) // 4)
                    trozo[:n] *= np.linspace(0.0, 1.0, n)
                    trozo[-n:] *= np.linspace(1.0, 0.0, n)
                    trozo = trozo * min(0.9 / (float(np.max(np.abs(trozo))) or 1.0), 3.0)
                    audio = np.concatenate([np.zeros(int(0.05 * sr), dtype=np.float32), trozo, np.zeros(int(0.1 * sr), dtype=np.float32)])
                    _array_a_wav(audio, sr, cand)
                    pt = _puntaje_parte(cand, frag, n_frag)
                    if pt is not None and (mejor is None or pt > mejor_pt):
                        mejor, mejor_pt = (audio, sr), pt
    # Otras voces (Kokoro): también compiten; gana la que el modelo de audio lee mejor.
    if frag:
        for v in _variantes_escritas(frag):
            if mejor_pt >= 2.5:
                break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
            for voz_k in ("ef_dora", "em_alex"):
                if mejor_pt >= 2.5:
                    break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
                for vel in (0.8,):
                    if mejor_pt >= 2.5:
                        break   # ya suena perfecto (el modelo lo oye exacto): no sigue buscando
                    x = _kokoro_audio(_para_piper(v), voz_k, vel)
                    if x is None or len(x) < 1200:
                        continue
                    sr = 24000
                    umbral = 0.02 * float(np.max(np.abs(x)) or 1.0)
                    idx = np.where(np.abs(x) > umbral)[0]
                    if len(idx) < int(0.05 * sr):
                        continue
                    trozo = x[max(idx[0] - int(0.03 * sr), 0):min(idx[-1] + int(0.05 * sr), len(x))].copy()
                    n = min(int(0.015 * sr), len(trozo) // 4)
                    trozo[:n] *= np.linspace(0.0, 1.0, n)
                    trozo[-n:] *= np.linspace(1.0, 0.0, n)
                    trozo = trozo * min(0.9 / (float(np.max(np.abs(trozo))) or 1.0), 3.0)
                    audio = np.concatenate([np.zeros(int(0.05 * sr), dtype=np.float32), trozo, np.zeros(int(0.1 * sr), dtype=np.float32)])
                    _array_a_wav(audio, sr, cand)
                    pt = _puntaje_parte(cand, frag, n_frag)
                    if pt is not None and (mejor is None or pt > mejor_pt):
                        mejor, mejor_pt = (audio, sr), pt
    for f in (tmp, cand):
        try:
            os.remove(f)
        except OSError:
            pass
    if mejor is None:
        return False
    print(f"[voz-parte] {frag!r} de {palabra!r}: mejor puntaje {mejor_pt:.2f}")
    _array_a_wav(mejor[0], mejor[1], ruta + ".tmp")
    return True


@app.post("/ninos/entrar")
def ninos_entrar(datos: dict):
    """El niño escribe su nombre: si ya había entrado antes se le devuelve su avance guardado; si no, se crea."""
    nombre = str((datos or {}).get("nombre", "")).strip()
    if not nombre:
        raise HTTPException(status_code=400, detail="Falta el nombre.")
    r = db.entrar_nino(nombre)
    if r is None:
        return {"id": None, "nombre": nombre, "nuevo": True, "estado": None}
    return r


@app.put("/ninos/{nino_id}/estado")
def ninos_guardar_estado(nino_id: int, datos: dict):
    """Guarda el avance del niño (test previo, logros, rachas...) para que lo recupere al volver a escribir su nombre."""
    import json as _json
    ok = db.guardar_estado_nino(nino_id, _json.dumps((datos or {}).get("estado", {}), ensure_ascii=False))
    return {"ok": ok}


@app.get("/voz")
def voz_de_fofo(texto: str, fuerte: int = 0, palabra: str = "", desde: int = -1, hasta: int = -1):
    """Audio WAV con la voz de Fofo diciendo `texto` (frases cortas). fuerte=1: más rápida, más expresiva y mucho más fuerte,
    para festejar (¡Bravo!)."""
    texto = " ".join(texto.split())[:200]
    if not texto:
        raise HTTPException(status_code=400, detail="Falta el texto.")
    carpeta = os.path.join(BASE_DIR, "data", "voz_cache")
    os.makedirs(carpeta, exist_ok=True)
    # Las palabras de práctica ("Di: naranja.") se dicen más despacio y parejas, sílaba por sílaba, para que se oiga bien cada sonido.
    palabra_lenta = texto.strip().lower().startswith("di:") and not fuerte
    es_parte = bool(palabra) and 0 <= desde < hasta
    clave = texto + (f"|{palabra}|{desde}|{hasta}" if es_parte else "")
    ruta = os.path.join(carpeta, hashlib.sha1(clave.encode("utf-8")).hexdigest()[:20] + ("_f" if fuerte else "") + ("_l" if palabra_lenta else "") + ("_p" if es_parte else "") + ".wav")
    if not os.path.exists(ruta):
        with _piper_lock:
            voz = _voz_piper()
            if voz is None:
                raise HTTPException(status_code=503, detail="La voz natural no está disponible.")
            tmp = ruta + ".tmp"
            import re as _re
            m = _re.match(r"^Di: (g(?:[aoulr]|ue|ui)[a-záéíóúñü]*)(.*)$", texto, _re.IGNORECASE)
            hecho_g = False
            hecho_parte = False
            if es_parte and not fuerte:
                try:
                    _mv = _re.match(r"^Di:\s*(.+?)\.?$", texto, _re.IGNORECASE)
                    if _mv and _voz_vibrante(_mv.group(1).strip().lower(), palabra.strip().lower(), ruta):
                        hecho_parte = True
                except Exception as e:
                    print(f"[AVISO] No pude armar la R vibrante ({e}).")
            if es_parte and not fuerte and not hecho_parte:
                try:
                    _mf = _re.match(r"^Di:\s*(.+?)\.?$", texto, _re.IGNORECASE)
                    hecho_parte = _voz_parte(voz, palabra.strip().lower(), desde, hasta, ruta, _mf.group(1).strip().lower() if _mf else None)
                except Exception as e:
                    print(f"[AVISO] No pude cortar la parte ({e}); uso la voz normal.")
                    hecho_parte = False
            if hecho_parte:
                hecho_g = True
            elif m and not fuerte:
                try:
                    hecho_g = _voz_con_g(voz, m.group(1).lower(), m.group(2), ruta)
                except Exception as e:
                    print(f"[AVISO] No pude armar la voz con G ({e}); uso la normal.")
                    hecho_g = False
            hecho_neural = False
            if palabra_lenta and not es_parte and not hecho_g and not hecho_parte:
                _mw = _re.match(r"^Di:\s*([a-záéíóúüñ]+)\.?$", texto, _re.IGNORECASE)
                if _mw:
                    try:
                        nb = _mejor_neural(_mw.group(1).lower(), ruta + ".c.wav", rates=("-40%", "-25%"))
                        if nb and nb[2] > -8.0:
                            _array_a_wav(nb[0], nb[1], ruta + ".tmp")
                            hecho_neural = True
                        try:
                            os.remove(ruta + ".c.wav")
                        except OSError:
                            pass
                    except Exception as e:
                        print(f"[AVISO] Voz neuronal falló ({e}); uso la normal.")
            if hecho_neural:
                hecho_g = True
            config = None
            if hecho_g:
                pass
            elif fuerte:
                from piper import SynthesisConfig
                config = SynthesisConfig(length_scale=0.86, noise_scale=0.95, noise_w_scale=1.0)
            elif palabra_lenta:
                from piper import SynthesisConfig
                config = SynthesisConfig(length_scale=1.25, noise_scale=0.5, noise_w_scale=0.55)
            else:
                config = None
            if not hecho_g:
                with wave.open(tmp, "wb") as w:
                    voz.synthesize_wav(_para_piper(texto), w, syn_config=config)
            # Si empieza con vocal o con H ("Hola"), la voz suelta un golpecito al arrancar y suena "gola" o "bola":
            # se recortan los primeros 90 ms y se entra con un fundido suave.
            primera = _re.sub(r"^[^a-záéíóúüñ]+", "", texto.lower())[:1]
            if primera and primera in "aeiouáéíóúüh" and not hecho_g:
                with wave.open(tmp, "rb") as r:
                    params, datos = r.getparams(), r.readframes(r.getnframes())
                x = np.frombuffer(datos, dtype=np.int16).astype(np.float32)
                ini = int(0.09 * params.framerate)
                if len(x) > ini * 3:
                    x = x[ini:].copy()
                    n = int(0.05 * params.framerate)
                    x[:n] *= np.linspace(0.0, 1.0, n)
                    with wave.open(tmp, "wb") as w:
                        w.setparams(params)
                        w.writeframes(x.astype(np.int16).tobytes())
            if fuerte and not hecho_g:
                # Sube mucho el volumen con un limitador suave (tanh) para que suene fuerte sin deformarse.
                with wave.open(tmp, "rb") as r:
                    params, datos = r.getparams(), r.readframes(r.getnframes())
                x = np.frombuffer(datos, dtype=np.int16).astype(np.float32) / 32768.0
                y = np.tanh(x * 5.0) * 0.97
                with wave.open(tmp, "wb") as w:
                    w.setparams(params)
                    w.writeframes((y * 32767).astype(np.int16).tobytes())
            os.replace(tmp, ruta)
    return FileResponse(ruta, media_type="audio/wav")


# Pares de sonidos que casi solo se distinguen por si la voz vibra (sonoro/sordo): g-k, b-p, d-t. Al modelo de audio le cuestan.
_PAR_SONORO = {"g": "c", "c": "g", "b": "p", "p": "b", "d": "t", "t": "d"}


def _contraste_inicial(audio_path, texto, scores):
    """Qué tan parecido suena el primer sonido al de su pareja ("gato" vs "cato"): puntaje del esperado y del de la pareja
    sobre el mismo audio. Hoy solo se anota en data/contraste_voz.csv para calibrar; todavía no cambia el veredicto."""
    t = (texto or "").strip().lower()
    if len(t) < 2 or t[0] not in _PAR_SONORO or t[1] not in "aou" or not scores or scores[0] is None:
        return None
    alt = _PAR_SONORO[t[0]] + t[1:]
    r = _score_audio_pronunciation(audio_path, alt)
    if not r or not r.get("scores") or r["scores"][0] is None:
        return None
    return {"alternativa": alt, "score_esperada": round(float(scores[0]), 2), "score_alternativa": round(float(r["scores"][0]), 2)}


# Detector de voz Silero (modelo pequeño, MIT, corre sin internet): dice cuánto rato hay voz de verdad en el audio.
_vad = {"modelo": None, "fallo": False}


def _segundos_de_voz(waveform):
    """Segundos con voz humana según Silero VAD, o None si el detector no está disponible."""
    if _vad["fallo"]:
        return None
    try:
        if _vad["modelo"] is None:
            from silero_vad import load_silero_vad
            _vad["modelo"] = load_silero_vad()
        from silero_vad import get_speech_timestamps
        tramos = get_speech_timestamps(
            waveform.float().cpu(), _vad["modelo"], sampling_rate=TARGET_SAMPLE_RATE,
            threshold=0.35, min_speech_duration_ms=120,
        )
        return sum(t["end"] - t["start"] for t in tramos) / TARGET_SAMPLE_RATE
    except Exception as e:  # sin Silero la app sigue con el método anterior
        print(f"[vad] no disponible: {e}")
        _vad["fallo"] = True
        return None


@app.post("/ejercicio_voz")
async def ejercicio_voz(
    audio: UploadFile = File(...),
    texto: str = Form(...),
    tipo: str = Form("trabalenguas"),
    dudas: int = Form(0),
):
    if _state["audio_model"] is None:
        raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo de audio.")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp_audio:
        shutil.copyfileobj(audio.file, tmp_audio)
        audio_path = tmp_audio.name

    try:
        waveform = load_audio_16k(audio_path)
        pico = float(waveform.abs().max()) if waveform.numel() else 0.0
        if pico < 0.01:
            return {"valid": False, "duda": True, "reason": "no te escuché -- ¡probá de nuevo, más fuerte!"}
        # Zona de duda: si el audio es muy flojo o tiene mucho ruido, no se marca mal: se pide repetir (como mucho 2 veces seguidas).
        if tipo == "palabra" and dudas < 2:
            w = waveform.numpy()
            n_v = len(w) // 400
            if n_v >= 8:
                niveles = np.array([float(np.sqrt(np.mean(w[i * 400:(i + 1) * 400] ** 2))) for i in range(n_v)])
                p90, p10 = float(np.percentile(niveles, 90)), float(np.percentile(niveles, 10))
                snr = 20 * math.log10(max(p90, 1e-6) / max(p10, 1e-5))
                # Umbrales suaves: los micrófonos de laptop suelen ser flojos y antes se rechazaba voz real con «no te oí bien».
                if p90 < 0.008:
                    return {"valid": False, "duda": True, "reason": "no te oí bien -- ¡habla más fuerte y repite!"}
                if snr < 6:
                    return {"valid": False, "duda": True, "reason": "hay mucho ruido, no te oí bien -- ¡repite!"}
        activo = (waveform.abs() > 0.05 * pico).nonzero()
        seg_habla = max(float(activo[-1] - activo[0]) / TARGET_SAMPLE_RATE, 0.5) if len(activo) else 0.5
        voz_seg = _segundos_de_voz(waveform)
        if voz_seg is not None:
            # Silero no oyó voz (ruido, golpes, un zumbido): no hay nada que evaluar.
            if voz_seg < 0.15:
                return {"valid": False, "duda": True, "reason": "no te escuché hablar -- ¡prueba de nuevo, más fuerte!"}
            seg_habla = max(voz_seg, 0.5)

        resultado = _score_audio_pronunciation(audio_path, texto)
        if resultado is None:
            return {"valid": False, "reason": "no se pudo analizar el audio -- probá de nuevo"}

        scores = resultado["scores"]
        flojos = set(resultado["sospechosos"])
        ok = [i for i, sc in enumerate(scores) if sc is not None and i not in flojos]
        pct_ok = len(ok) / max(len(scores), 1)

        salida = {
            "valid": True,
            "tipo": tipo,
            "porcentaje_ok": round(100 * pct_ok),
            "palabra_reconocida": resultado["palabra_reconocida"],
            "segundos_de_habla": round(seg_habla, 1),
            "tipo_error": resultado.get("tipo_error_audio"),
            "fonemas": resultado["fonemas"],
            "scores": [None if s is None else round(float(s), 2) for s in resultado["scores"]],
            "reconocido_libre": resultado.get("reconocido_libre"),
        }
        tokens = resultado["reconocido_libre"].split()
        if tipo == "sonido":
            # Sonido suelto ("nnn", "a"): el puntaje por fonema casi no distingue N de M ni D de R, así que
            # se exige que el sonido pedido aparezca en el reconocimiento libre; si no aparece, solo se acepta
            # con un puntaje casi perfecto (>= -0.5).
            objetivo = (resultado["fonemas"] or [""])[0]
            equivalentes = {"ɾ": {"ɾ", "r"}, "r": {"ɾ", "r"}, "ɡ": {"ɡ", "g"}, "g": {"ɡ", "g"}, "ʝ": {"ʝ", "j", "ɟ"}, "θ": {"θ", "s"}, "s": {"s", "θ"},
                           "b": {"b", "β", "v"}, "β": {"b", "β", "v"}, "d": {"d", "ð"}, "ð": {"d", "ð"},
                           # La CH suelta ("chhh") el modelo la oye partida en t / s / ts / sh
                           "tʃ": {"tʃ", "ʃ", "t", "s", "ts", "ʧ"}}
            buscados = equivalentes.get(objetivo, {objetivo})
            presentes = [t.replace("ː", "") for t in tokens]
            primero_sc = scores[0] if scores else None
            vocales_fon = set("aeiouɑɛɪɔʊəʌɨɐɜæœøyɯ")
            def _es_consonante(t):
                c = t[:1]
                return bool(c) and c.isalpha() and c not in vocales_fon and c != "h"
            n_pedido = sum(1 for t in presentes if (t in buscados) or (t[:1] in buscados))
            otras = [t for t in presentes if _es_consonante(t) and not ((t in buscados) or (t[:1] in buscados))]
            if objetivo in vocales_fon:
                # Vocal: aparece o puntaje casi perfecto.
                ok_sonido = bool(n_pedido > 0 or (primero_sc is not None and primero_sc >= -0.5))
            elif n_pedido > 0:
                # El sonido pedido tiene que pesar al menos tanto como las demás consonantes que oye el modelo
                # (decir RRRR en vez de NNNN deja una N suelta entre muchas R: no cuenta).
                ok_sonido = n_pedido >= len(otras)
            else:
                # Sonidos que se dicen "zumbando" (nnnn, mmmm, ssss...): el modelo casi no los reconoce. Si no oye
                # ninguna otra consonante clara ni una parecida (m en vez de n) y el puntaje no es malo, se acepta.
                grupos_conf = [{"m", "n", "ɲ", "ŋ", "l"}, {"l", "ɾ", "r", "d"}, {"s", "θ", "f", "x", "ʃ", "z"}]
                ok_sonido = False
                if primero_sc is not None and primero_sc >= -6.0 and len(otras) <= 2:
                    for g in grupos_conf:
                        if objetivo in g:
                            parecidos = g - buscados
                            ok_sonido = not any((t in parecidos) or (t[:1] in parecidos) for t in presentes)
                            break
            # La D y la R suenan casi igual sueltas (el modelo lee la R tocada como "d"): para ellas además se
            # exige un puntaje decente, aunque eso rechace algunas D bien dichas.
            if objetivo in ("d", "ð", "ɾ", "r") and (primero_sc is None or primero_sc < -3.5):
                ok_sonido = False
            salida["correcta"] = ok_sonido
            salida["reconocido_sonido"] = presentes
        elif tipo == "ritmo":
            ciclos = _ciclos_pataka(tokens)
            silabas = sum(1 for t in tokens if t[:1] in ("p", "t", "k"))
            salida.update({
                "ciclos": ciclos,
                "silabas": silabas,
                "silabas_por_segundo": round(silabas / seg_habla, 1),
                "correcta": ciclos >= 3,
            })
        else:
            malas = _palabras_flojas(texto, resultado)
            salida["palabras_flojas"] = malas if malas is not None else []
            # Palabras sueltas cortas (3-4 sonidos): un solo sonido dudoso baja a 67 %, así que
            # el corte es más flexible que en frases y trabalenguas.
            corte = 0.6 if tipo == "palabra" else 0.75
            if tipo == "palabra":
                # Palabra suelta: además del porcentaje, un sonido muy mal dicho tiene que fallar la palabra.
                #  - el PRIMER sonido (el que casi siempre se cambia: "tan" por "pan") no puede bajar de -3.5,
                #    salvo en las palabras que empiezan con n, ñ, y, ll o ch, que este modelo puntúa raro aunque
                #    estén bien dichas (en ellas el primer sonido no se evalúa);
                #  - ningún otro sonido puede bajar de -7 ("dato" por "gato", "supete" por "chupete").
                # Se endureció (antes -4.5 y -9) porque palabras mal dichas con voz real se aceptaban como bien;
                # falta calibrar con niños. Cada intento se anota en data/intentos_voz.csv para ajustar los umbrales.
                inicio_inestable = texto.strip().lower().startswith(("ñ", "y", "ll", "ch"))
                # La N inicial sí se mide bien (bien dicha ~0; si la omiten, "ido" por "nido", baja a -6 o menos).
                inicio_n = texto.strip().lower().startswith("n")
                evaluados = scores[1:] if inicio_inestable else scores
                validos = [s for s in evaluados if s is not None]
                primero = scores[0] if scores else None
                primer_sonido_mal = (primero is not None and primero < -3.5 and not inicio_inestable)
                # LL e Y al inicio ("llama", "yema"): el modelo puntúa muy bajo (-8 a -15) aunque estén bien dichas,
                # así que el primer sonido no se mide por puntaje sino por lo que se oye: tiene que sonar como y/ll
                # (j, ʝ, dʒ, ʎ, i...) y no como "l" ni quedar vacío ("lama", "ama").
                inicio_ll_y = texto.strip().lower().startswith(("ll", "y"))
                primero_tok = tokens[0].replace("ː", "") if tokens else ""
                inicio_ll_y_ok = primero_tok.startswith("dʒ") or primero_tok[:1] in ("j", "ʝ", "ɟ", "ʎ", "i", "ʒ", "ʃ")
                fon_lista = resultado.get("fonemas") or []
                libres = [t.replace("ː", "") for t in tokens]
                vocales_pal = set("aeiouɑɛɪɔʊəʌɨɐɜæ")
                # Un sonido muy mal dicho falla la palabra: -7 para consonantes. Las vocales se confunden menos con
                # otro sonido y la voz las puntúa más bajo al final de palabra ("mono"), así que para ellas -8.5.
                # La LL/Y dentro de la palabra ("silla") el modelo la puntúa -7 a -8 aunque esté bien: se juzga por
                # lo que se oye (y, ll, j, d suave...) y no por el puntaje.
                ll_medio_ok = any(t[:1] in ("j", "ʝ", "ɟ", "ʎ", "i", "ʒ", "ʃ", "ð") or t.startswith("dʒ") for t in libres)
                def _limite(i, f):
                    if f == "ʝ":
                        return None if (i > 0 and ll_medio_ok) else -7.0
                    if f in ("ɾ", "r"):
                        # La R suave se pierde o se vuelve "ll"/"l" ("capiballa", "capibala"): más estricto (-5.5).
                        # Pero si el reconocimiento libre oyó una r en lo que se dijo ("m a r r i p o s a"), la R sí
                        # sonó aunque el puntaje salga bajo (-5.5 a -9 con voz real): ahí se tolera hasta -9.5.
                        # Si se oye otra cosa en su lugar ("m a l i p o s a", "k a p i b a j a") sigue en -5.5.
                        r_oida = any(t[:1] in ("r", "ɾ", "ɹ", "ɽ", "ʁ") for t in libres)
                        return -9.5 if r_oida else -5.5
                    if f in vocales_pal:
                        return -8.5
                    # Consonante: bien dicha rara vez baja de -4. La consonante FINAL de la palabra ("sol", "mar", "pan") se
                    # dice más débil (se vuelve casi vocal) y puntúa más bajo aunque esté bien: ahí el límite es -7.
                    return -7.0 if i == len(fon_lista) - 1 else -5.0
                muy_mal_por_puntaje = any(
                    sc is not None and _limite(i, f) is not None and sc < _limite(i, f)
                    for i, (f, sc) in enumerate(zip(fon_lista, scores))
                    if not (inicio_inestable and i == 0)
                )
                if inicio_ll_y:
                    algun_sonido_muy_mal = muy_mal_por_puntaje or not inicio_ll_y_ok
                else:
                    algun_sonido_muy_mal = muy_mal_por_puntaje or (
                        inicio_inestable and primero is not None and primero < -9.0) or (
                        inicio_n and primero is not None and primero < -5.0)
                # La M inicial es nasal: si lo que se oye empieza con otro sonido ("besa" por "mesa") no es una M.
                if fon_lista and fon_lista[0] == "m" and libres and libres[0][:1] not in ("m", "n", "ŋ", "ɱ", "ɲ"):
                    algun_sonido_muy_mal = True
                # Sinfones (pr, br, tr, fr, pl, bl...): al decirlos mal se pierde la R o la L ("fesa" por "fresa").
                # Si la palabra tiene consonante + r/l, tiene que oírse alguna r/l.
                liquidas = {"r", "ɾ", "ɹ", "l", "ɫ", "ʎ", "ɻ", "ɽ", "ʁ"}
                consonantes_pal = {"p", "b", "t", "d", "k", "ɡ", "g", "f", "x"}
                tiene_sinfon = any(
                    fon_lista[i] in consonantes_pal and fon_lista[i + 1] in ("ɾ", "r", "l")
                    for i in range(len(fon_lista) - 1)
                )
                if tiene_sinfon and libres and not any(t[:1] in liquidas for t in libres):
                    algun_sonido_muy_mal = True
                # La R/RR: si la palabra tiene R y en lo que se oyó no aparece ninguna r ("cado" por "carro",
                # "pelo" por "perro"), la R no se dijo aunque el resto de los puntajes salgan bien.
                if any(f in ("ɾ", "r") for f in fon_lista) and libres and not any(t[:1] in ("r", "ɾ", "ɹ", "ɽ", "ʁ") for t in libres):
                    algun_sonido_muy_mal = True
                # Murmullo o susurro: si lo que se oye tiene menos de la mitad de los sonidos que tiene la palabra
                # ("t" para "pato"), no se pronunció la palabra aunque algunos puntajes salgan altos.
                if fon_lista and len(tokens) < 0.5 * len(fon_lista):
                    algun_sonido_muy_mal = True
                # La L que cierra sílaba ("dulce" dicho "duce", "alto" dicho "ato"): si se omite no se oye ninguna
                # l/r y su puntaje baja de -3.0, así que la palabra no puede darse por buena.
                for i, f in enumerate(fon_lista):
                    if (f == "l" and 0 < i < len(fon_lista) - 1 and fon_lista[i - 1] in vocales_pal
                            and fon_lista[i + 1] not in vocales_pal and scores[i] is not None and scores[i] < -3.0
                            and libres and not any(t[:1] in liquidas for t in libres)):
                        algun_sonido_muy_mal = True
                # La D entre vocales ("nido" dicho "nio") se omite o se vuelve casi nada: bien dicha sale ~0,
                # si la omiten baja a -3.5 o menos. Por eso una D que no es la primera no puede bajar de -3.0.
                d_omitida = any(
                    0 < i < len(fon_lista) - 1 and f in ("d", "ð") and sc is not None and sc < -3.0
                    for i, (f, sc) in enumerate(zip(fon_lista, scores))
                )
                # La M/N dentro de la palabra ("mamá" dicho "maá", "mono" dicho "moo"): bien dicha sale entre 0 y -4,
                # si se omite baja a -6 o menos, así que no puede bajar de -5.0.
                nasal_omitida = any(
                    0 < i < len(fon_lista) - 1 and f in ("m", "n") and sc is not None and sc < -5.0
                    for i, (f, sc) in enumerate(zip(fon_lista, scores))
                )
                salida["correcta"] = pct_ok >= corte and not primer_sonido_mal and not algun_sonido_muy_mal and not d_omitida and not nasal_omitida
            else:
                salida["correcta"] = (
                    pct_ok >= corte
                    and bool(resultado["palabra_reconocida"])
                    and not malas
                )
        if tipo in ("palabra", "diagnostico"):
            try:
                cont = _contraste_inicial(audio_path, texto, resultado.get("scores"))
                if cont:
                    # Duda: el modelo no distingue el sonido pedido de su pareja ("casa" y "gasa" puntúan casi igual): se pide repetir.
                    try:
                        dif = abs(float(cont["score_esperada"]) - float(cont["score_alternativa"]))
                        mejor = max(float(cont["score_esperada"]), float(cont["score_alternativa"]))
                    except (TypeError, ValueError):
                        dif, mejor = 99.0, -99.0
                    if tipo == "palabra" and dudas < 2 and dif < 0.8 and mejor > -3.0:
                        return {"valid": False, "duda": True, "reason": "no te oí bien -- ¡repite, por favor!"}
                    salida["contraste_inicio"] = cont
                    ruta_c = os.path.join(BASE_DIR, "data", "contraste_voz.csv")
                    nuevo_c = not os.path.exists(ruta_c)
                    with open(ruta_c, "a", encoding="utf-8") as fh:
                        if nuevo_c:
                            fh.write("fecha;palabra;score_esperada;alternativa;score_alternativa;veredicto\n")
                        fh.write(f"{datetime.now().isoformat(timespec='seconds')};{texto};{cont['score_esperada']};"
                                 f"{cont['alternativa']};{cont['score_alternativa']};{'bien' if salida['correcta'] else 'mal'}\n")
            except Exception as e:
                print(f"[contraste] {e}")
        palabra_corta = "".join(ch for ch in texto.lower() if ch.isalnum())[:14]
        tipo_seguro = "".join(ch for ch in tipo if ch.isalnum())[:12]  # el tipo viene del cliente: no puede traer / ni ..
        _guardar_debug_frase(audio_path, None, f"ej_{tipo_seguro}_{palabra_corta}", f"ok{salida['porcentaje_ok']}_{'bien' if salida['correcta'] else 'mal'}")
        if tipo == "palabra":
            _guardar_para_etiquetar(audio_path, texto, "bien" if salida["correcta"] else "mal", salida["porcentaje_ok"])
        try:
            ruta_log = os.path.join(BASE_DIR, "data", "intentos_voz.csv")
            nuevo_log = not os.path.exists(ruta_log)
            with open(ruta_log, "a", encoding="utf-8") as fh:
                if nuevo_log:
                    fh.write("fecha;palabra;tipo;porcentaje_ok;scores;veredicto\n")
                fh.write(f"{datetime.now().isoformat(timespec='seconds')};{texto};{tipo};{salida['porcentaje_ok']};"
                         f"{salida.get('scores')};{'bien' if salida['correcta'] else 'mal'}\n")
        except Exception:
            pass

        print(f"[ejercicio-voz] tipo={tipo} texto={texto!r} | ok={salida['porcentaje_ok']}% "
              f"reconocida={salida['palabra_reconocida']} | correcta={salida['correcta']}"
              + (f" ciclos={salida['ciclos']}" if tipo == "ritmo" else "")
              + (f" flojas={salida.get('palabras_flojas')}" if tipo != "ritmo" else ""))
        return salida
    except Exception as e:
        return {"valid": False, "reason": f"no se pudo analizar el audio ({e}) -- probá de nuevo"}
    finally:
        try:
            os.remove(audio_path)
        except OSError:
            pass


# ---- Evaluación Inteligente de la Pronunciación (módulo nuevo; usa el mismo motor de voz y MySQL)
import evaluacion_api
import asr_es as _asr_es
import asr_whisper as _asr_whisper


def _transcribir_conv(onda):
    """Texto de lo que dijo el niño: Whisper (entiende la palabra que quiso decir, aguanta ruido y voz aguda); si no está, el transcriptor de siempre."""
    t = _asr_whisper.transcribir(onda)
    return t if t is not None else _asr_es.transcribir(onda)

from audio_pronunciation import texto_a_fonemas as _texto_a_fonemas

evaluacion_api.registrar(app, {
    "cargar_audio": load_audio_16k,
    "puntuar": _score_audio_pronunciation,
    "segundos_de_voz": _segundos_de_voz,
    "modelo_listo": lambda: _state["audio_model"] is not None,
    "texto_a_fonemas": _texto_a_fonemas,
    "transcribir_es": _asr_es.transcribir,
    "transcribir_conv": _transcribir_conv, "transcribir_conf": _asr_whisper.transcribir_con_confianza, "clasificar_generico": _classify_generico, "clasificar_audio": _classify_audio, "opinion_visual": _opinion_visual_tramo,
    "puntuar_en_frase": _score_word_in_sentence,
})


if __name__ == "__main__":
    import uvicorn

    pid_file = os.path.join(BASE_DIR, "server", ".server.pid")
    with open(pid_file, "w") as f:
        f.write(str(os.getpid()))

    uvicorn.run(app, host="127.0.0.1", port=8000)
