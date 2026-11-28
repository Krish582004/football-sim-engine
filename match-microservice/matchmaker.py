"""
Matchmaking, Season Simulation, IFAB 2026/27 Rules & Multi-Tier Human Broadcast Commentary Microservice.

Run from match-microservice/ directory:
    uvicorn matchmaker:app --reload
Or from the repository root:
    python match-microservice/matchmaker.py

Human Voice Priority Order:
  1. Real Recorded Human Clips in ../audio-packs/commentary/<event>/*.mp3|.wav (EAFC/eFootball style)
  2. ElevenLabs Expressive Human Studio Voices (ELEVENLABS_API_KEY env var or X-ElevenLabs-Key header)
  3. Local Offline Neural Human Voices via Kokoro-82M (pykokoro / kokoro-onnx: bm_george & bm_fable)
  4. Microsoft Neural UK Broadcast Duo via edge-tts >= 7.3.1 (en-GB-RyanNeural & en-GB-ThomasNeural)
"""
import hashlib
import io
import math
import os
import random
import sys
import urllib.error
import urllib.request
import json
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

from fastapi import FastAPI, Header, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response

# Ensure sibling core-sim module is importable regardless of working directory
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.abspath(os.path.join(_BASE_DIR, ".."))
_CORE_SIM_DIR = os.path.join(_REPO_ROOT, "core-sim")
_CLIENT_HTML_PATH = os.path.join(_REPO_ROOT, "client-visualizer", "index.html")
_AUDIO_PACK_DIR = os.path.join(_REPO_ROOT, "audio-packs", "commentary")
_TTS_CACHE_DIR = os.path.join(_BASE_DIR, ".tts_cache")

os.makedirs(_TTS_CACHE_DIR, exist_ok=True)
if _CORE_SIM_DIR not in sys.path:
    sys.path.insert(0, _CORE_SIM_DIR)

from ifab_rules_2026_27 import IFAB2026RulesEngine, IFABConstants

app = FastAPI(
    title="VectorPitch 2027 Match & Human Commentary Microservice",
    version="2026.27.2",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@dataclass
class ClubStanding:
    club_id: str
    name: str
    short_code: str
    rating: int
    played: int = 0
    won: int = 0
    drawn: int = 0
    lost: int = 0
    goals_for: int = 0
    goals_against: int = 0
    points: int = 0

    @property
    def goal_diff(self) -> int:
        return self.goals_for - self.goals_against


class MatchmakerService:
    @staticmethod
    def calculate_elo_delta(rating_a: float, rating_b: float, score_a: int, score_b: int, k_factor: float = 32.0) -> float:
        expected_a = 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / 400.0))
        actual_a = 1.0 if score_a > score_b else (0.5 if score_a == score_b else 0.0)
        return round(k_factor * (actual_a - expected_a), 2)

    @staticmethod
    def simulate_fixture(home: ClubStanding, away: ClubStanding, seed: int = 42) -> Dict:
        rng = random.Random(seed)
        rating_diff = (home.rating - away.rating) + 2.5
        lambda_home = max(0.4, 1.45 + rating_diff * 0.08)
        lambda_away = max(0.3, 1.15 - rating_diff * 0.06)

        home_goals = sum(1 for _ in range(5) if rng.random() < (lambda_home / 5.0))
        away_goals = sum(1 for _ in range(5) if rng.random() < (lambda_away / 5.0))

        home.played += 1
        away.played += 1
        home.goals_for += home_goals
        home.goals_against += away_goals
        away.goals_for += away_goals
        away.goals_against += home_goals

        if home_goals > away_goals:
            home.won += 1
            home.points += 3
            away.lost += 1
        elif home_goals < away_goals:
            away.won += 1
            away.points += 3
            home.lost += 1
        else:
            home.drawn += 1
            away.drawn += 1
            home.points += 1
            away.points += 1

        return {
            "home": home.name,
            "away": away.name,
            "home_goals": home_goals,
            "away_goals": away_goals,
            "home_xg": round(lambda_home, 2),
            "away_xg": round(lambda_away, 2),
        }


# ---------------------------------------------------------------------------
# HUMAN COMMENTARY ENGINE HELPERS (4-TIER REAL HUMAN VOICE STACK)
# ---------------------------------------------------------------------------
_KOKORO_PIPELINE = None
_LAST_TTS_ERROR: Optional[str] = None


def _list_human_clips() -> Dict[str, List[str]]:
    categories = ["kickoff", "goal", "save", "foul", "penalty", "offside", "banter", "fulltime"]
    found: Dict[str, List[str]] = {}
    for cat in categories:
        cat_dir = os.path.join(_AUDIO_PACK_DIR, cat)
        if os.path.isdir(cat_dir):
            clips = [
                os.path.join(cat_dir, fn)
                for fn in sorted(os.listdir(cat_dir))
                if fn.lower().endswith((".mp3", ".wav", ".ogg", ".m4a"))
            ]
            if clips:
                found[cat] = clips
    return found


def _detect_voice_engines(elevenlabs_key: Optional[str] = None) -> Dict:
    clips = _list_human_clips()
    total_clips = sum(len(v) for v in clips.values())
    clean_key = elevenlabs_key if isinstance(elevenlabs_key, str) else ""
    has_elevenlabs = bool((clean_key or os.environ.get("ELEVENLABS_API_KEY", "")).strip())

    has_kokoro = False
    try:
        import pykokoro  # noqa: F401
        has_kokoro = True
    except ImportError:
        try:
            import kokoro  # noqa: F401
            has_kokoro = True
        except ImportError:
            has_kokoro = False

    edge_version = None
    edge_needs_upgrade = False
    try:
        import edge_tts
        edge_version = getattr(edge_tts, "__version__", "unknown")
        parts = [int(p) for p in str(edge_version).split(".")[:3] if p.isdigit()]
        if len(parts) >= 2 and (parts[0], parts[1]) < (7, 3):
            edge_needs_upgrade = True
    except ImportError:
        edge_version = None

    active_engine = "none"
    if total_clips > 0:
        active_engine = "human_clips"
    elif has_elevenlabs:
        active_engine = "elevenlabs"
    elif has_kokoro:
        active_engine = "kokoro_local"
    elif edge_version is not None:
        active_engine = "edge_neural"

    return {
        "active_engine": active_engine,
        "human_clips_count": total_clips,
        "human_clip_categories": {k: len(v) for k, v in clips.items()},
        "elevenlabs_ready": has_elevenlabs,
        "kokoro_local_ready": has_kokoro,
        "edge_tts_ready": edge_version is not None,
        "edge_tts_version": edge_version,
        "edge_tts_needs_upgrade": edge_needs_upgrade,
        "last_error": _LAST_TTS_ERROR,
    }


def _synthesize_elevenlabs(text: str, speaker: str, intensity: str, api_key: str) -> Optional[bytes]:
    lead_voice = os.environ.get("ELEVENLABS_LEAD_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")
    analyst_voice = os.environ.get("ELEVENLABS_ANALYST_VOICE_ID", "onwK4e9ZLuTAKqWW03F9")
    voice_id = lead_voice if speaker == "LEAD" else analyst_voice

    is_hype = intensity.upper() == "HIGH"
    payload = json.dumps({
        "text": text,
        "model_id": "eleven_turbo_v2_5",
        "voice_settings": {
            "stability": 0.28 if is_hype else 0.48,
            "similarity_boost": 0.80,
            "style": 0.85 if is_hype else 0.42,
            "use_speaker_boost": True,
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128",
        data=payload,
        headers={
            "xi-api-key": api_key.strip(),
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read()


def _synthesize_kokoro_wav(text: str, speaker: str, intensity: str) -> Optional[bytes]:
    global _KOKORO_PIPELINE
    voice = "bm_george" if speaker == "LEAD" else "bm_fable"
    speed = 1.14 if (speaker == "LEAD" and intensity.upper() == "HIGH") else (1.04 if speaker == "LEAD" else 0.98)

    try:
        import wave
        import numpy as np

        try:
            import pykokoro
            if _KOKORO_PIPELINE is None:
                _KOKORO_PIPELINE = pykokoro.build_pipeline()
            res = _KOKORO_PIPELINE.run(text, voice=voice, speed=speed)
            samples = np.asarray(res.audio, dtype=np.float32)
            sr = int(getattr(res, "sample_rate", 24000))
        except ImportError:
            from kokoro import KPipeline
            if _KOKORO_PIPELINE is None:
                _KOKORO_PIPELINE = KPipeline(lang_code="b")
            chunks = [audio for _, _, audio in _KOKORO_PIPELINE(text, voice=voice, speed=speed)]
            if not chunks:
                return None
            samples = np.concatenate(chunks).astype(np.float32)
            sr = 24000

        pcm16 = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm16.tobytes())
        return buf.getvalue()
    except Exception:
        return None


# ---------------------------------------------------------------------------
# HEALTH CHECK & DIRECT GAME LAUNCH ENDPOINT
# ---------------------------------------------------------------------------
@app.get("/")
def health_check():
    status = _detect_voice_engines()
    return {
        "status": "ok",
        "service": "VectorPitch 2027 Backend",
        "ifab_edition": "2026/27",
        "neural_tts_ready": status["active_engine"] != "none",
        "voice_engine": status,
        "play_url": "http://127.0.0.1:8000/play",
    }


@app.get("/api/commentary/status")
def commentary_status(x_elevenlabs_key: Optional[str] = Header(default=None)):
    return _detect_voice_engines(elevenlabs_key=x_elevenlabs_key)


@app.get("/play")
def play_game():
    if os.path.exists(_CLIENT_HTML_PATH):
        return FileResponse(_CLIENT_HTML_PATH, media_type="text/html")
    return Response(content="client-visualizer/index.html not found", status_code=404)


# ---------------------------------------------------------------------------
# IFAB LAWS OF THE GAME 2026/27 AUTHORITATIVE BACKEND API ENDPOINTS
# ---------------------------------------------------------------------------
@app.get("/api/ifab/laws")
def get_ifab_2026_27_spec():
    return {
        "edition": "IFAB Laws of the Game 2026/27 (Effective 1 July 2026)",
        "var_categories": list(IFAB2026RulesEngine.VAR_REVIEWABLE_CATEGORIES),
        "constants": {
            "pitch_m": [IFABConstants.PITCH_LENGTH_M, IFABConstants.PITCH_WIDTH_M],
            "goal_m": [IFABConstants.GOAL_WIDTH_M, IFABConstants.GOAL_HEIGHT_M],
            "required_distance_m": IFABConstants.REQUIRED_DIST_M,
            "wall_attacker_clearance_m": IFABConstants.WALL_ATTACKER_CLEARANCE_M,
            "gk_hold_limit_sec": IFABConstants.GK_HOLD_LIMIT_SEC,
            "restart_delay_countdown_sec": IFABConstants.RESTART_DELAY_COUNTDOWN_SEC,
            "sub_exit_limit_sec": IFABConstants.SUB_EXIT_LIMIT_SEC,
            "off_field_penalty_sec": IFABConstants.OFF_FIELD_PENALTY_SEC,
            "min_players_per_team": IFABConstants.MIN_PLAYERS_PER_TEAM,
        },
    }


@app.post("/api/ifab/evaluate-foul")
def api_evaluate_foul(payload: dict):
    verdict = IFAB2026RulesEngine.evaluate_foul_law12(
        fouler_team=int(payload.get("fouler_team", 1)),
        victim_x=float(payload.get("victim_x", 32.0)),
        victim_z=float(payload.get("victim_z", 0.0)),
        severity=str(payload.get("severity", "RECKLESS")),
        is_dogso=bool(payload.get("is_dogso", False)),
        is_spa=bool(payload.get("is_spa", False)),
        made_attempt_at_ball=bool(payload.get("made_attempt_at_ball", True)),
        advantage_goal_scored=bool(payload.get("advantage_goal_scored", False)),
        is_deliberate_handball=bool(payload.get("is_deliberate_handball", False)),
    )
    return asdict(verdict)


@app.post("/api/ifab/evaluate-penalty")
def api_evaluate_penalty(payload: dict):
    verdict = IFAB2026RulesEngine.evaluate_penalty_outcome_law14(
        goal_scored=bool(payload.get("goal_scored", True)),
        atk_encroached_impact=bool(payload.get("atk_encroached_impact", False)),
        def_encroached_impact=bool(payload.get("def_encroached_impact", False)),
        gk_offended=bool(payload.get("gk_offended", False)),
        accidental_double_touch=bool(payload.get("accidental_double_touch", False)),
        deliberate_double_touch=bool(payload.get("deliberate_double_touch", False)),
        kicked_backwards=bool(payload.get("kicked_backwards", False)),
        illegal_feinting=bool(payload.get("illegal_feinting", False)),
        attacking_team=int(payload.get("attacking_team", 0)),
    )
    return asdict(verdict)


@app.post("/api/ifab/evaluate-restart")
def api_evaluate_restart(payload: dict):
    verdict = IFAB2026RulesEngine.evaluate_restart_delay_2026(
        restart_type=str(payload.get("restart_type", "THROW_IN")),
        delay_seconds=float(payload.get("delay_seconds", 6.0)),
        team=int(payload.get("team", 0)),
    )
    return asdict(verdict)


@app.post("/api/ifab/evaluate-substitution")
def api_evaluate_substitution(payload: dict):
    return IFAB2026RulesEngine.evaluate_substitution_protocol(
        subs_used=int(payload.get("subs_used", 0)),
        windows_used=int(payload.get("windows_used", 0)),
        is_halftime=bool(payload.get("is_halftime", False)),
        exit_duration_sec=float(payload.get("exit_duration_sec", 8.0)),
        is_concussion_sub=bool(payload.get("is_concussion_sub", False)),
        concussion_subs_used=int(payload.get("concussion_subs_used", 0)),
    )


@app.post("/api/ifab/evaluate-kickoff")
def api_evaluate_kickoff(payload: dict):
    verdict = IFAB2026RulesEngine.evaluate_kickoff_law8(
        kicking_team=int(payload.get("kicking_team", 0)),
        event=str(payload.get("event", "SETUP")),
        spot_x=float(payload.get("spot_x", 0.0)),
        spot_z=float(payload.get("spot_z", 0.0)),
    )
    return asdict(verdict)


# ---------------------------------------------------------------------------
# HUMAN BROADCAST COMMENTARY ENDPOINT (CLIPS -> ELEVENLABS -> KOKORO -> EDGE)
# ---------------------------------------------------------------------------
@app.get("/api/commentary/neural-tts")
async def api_neural_commentary_tts(
    text: str = Query(..., min_length=1),
    speaker: str = Query("LEAD"),
    intensity: str = Query("NORMAL"),
    event: str = Query("general"),
    engine: str = Query("auto"),
    x_elevenlabs_key: Optional[str] = Header(default=None),
):
    global _LAST_TTS_ERROR

    if engine in ("auto", "human_clips"):
        clips = _list_human_clips()
        ev_key = event.lower().strip()
        if ev_key in clips and clips[ev_key]:
            chosen = random.choice(clips[ev_key])
            media = "audio/wav" if chosen.lower().endswith(".wav") else "audio/mpeg"
            return FileResponse(chosen, media_type=media, headers={"X-Voice-Engine": "human_clips"})

    el_key = ((x_elevenlabs_key if isinstance(x_elevenlabs_key, str) else "") or os.environ.get("ELEVENLABS_API_KEY", "")).strip()
    if el_key and engine in ("auto", "elevenlabs"):
        cache_key = hashlib.sha256(f"el|{speaker}|{intensity}|{text}".encode()).hexdigest()[:24]
        cache_file = os.path.join(_TTS_CACHE_DIR, f"{cache_key}.mp3")
        if os.path.exists(cache_file) and os.path.getsize(cache_file) > 500:
            return FileResponse(cache_file, media_type="audio/mpeg", headers={"X-Voice-Engine": "elevenlabs"})
        try:
            audio = _synthesize_elevenlabs(text, speaker, intensity, el_key)
            if audio and len(audio) > 500:
                with open(cache_file, "wb") as f:
                    f.write(audio)
                _LAST_TTS_ERROR = None
                return Response(content=audio, media_type="audio/mpeg", headers={"X-Voice-Engine": "elevenlabs"})
        except Exception as exc:
            _LAST_TTS_ERROR = f"ElevenLabs error: {exc}"

    if engine in ("auto", "kokoro_local"):
        wav_bytes = _synthesize_kokoro_wav(text, speaker, intensity)
        if wav_bytes and len(wav_bytes) > 500:
            _LAST_TTS_ERROR = None
            return Response(content=wav_bytes, media_type="audio/wav", headers={"X-Voice-Engine": "kokoro_local"})

    if engine in ("auto", "edge_neural"):
        cache_key = hashlib.sha256(f"edge|{speaker}|{intensity}|{text}".encode()).hexdigest()[:24]
        cache_file = os.path.join(_TTS_CACHE_DIR, f"{cache_key}.mp3")
        if os.path.exists(cache_file) and os.path.getsize(cache_file) > 500:
            return FileResponse(cache_file, media_type="audio/mpeg", headers={"X-Voice-Engine": "edge_neural"})
        try:
            import edge_tts
        except ImportError:
            _LAST_TTS_ERROR = "edge-tts not installed. Run: pip install -U edge-tts>=7.3.1"
            return Response(
                content=_LAST_TTS_ERROR.encode("utf-8"),
                status_code=501,
                headers={"X-Voice-Error": _LAST_TTS_ERROR},
            )

        try:
            is_hype = intensity.upper() == "HIGH"
            voice = "en-GB-RyanNeural" if speaker == "LEAD" else "en-GB-ThomasNeural"
            rate = "+14%" if (speaker == "LEAD" and is_hype) else ("+5%" if speaker == "LEAD" else "+0%")
            pitch = "+6Hz" if (speaker == "LEAD" and is_hype) else ("+0Hz" if speaker == "LEAD" else "-2Hz")
            communicate = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
            audio_bytes = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_bytes.extend(chunk["data"])
            if len(audio_bytes) > 500:
                with open(cache_file, "wb") as f:
                    f.write(audio_bytes)
                _LAST_TTS_ERROR = None
                return Response(
                    content=bytes(audio_bytes),
                    media_type="audio/mpeg",
                    headers={"X-Voice-Engine": "edge_neural"},
                )
            _LAST_TTS_ERROR = "edge-tts returned empty audio (upgrade with: pip install -U edge-tts>=7.3.1)"
            return Response(content=_LAST_TTS_ERROR.encode("utf-8"), status_code=503, headers={"X-Voice-Error": _LAST_TTS_ERROR})
        except Exception as exc:
            err_msg = str(exc)
            if "403" in err_msg:
                _LAST_TTS_ERROR = "edge-tts HTTP 403 — upgrade now: pip install -U edge-tts>=7.3.1"
            else:
                _LAST_TTS_ERROR = f"edge-tts failed: {err_msg[:140]}"
            return Response(content=_LAST_TTS_ERROR.encode("utf-8"), status_code=503, headers={"X-Voice-Error": _LAST_TTS_ERROR})

    return Response(content=b"No human voice engine configured", status_code=503)


# ---------------------------------------------------------------------------
# STADIUM ANTHEMS, CHANTS & CUSTOM BLENDER 3D MODELS (.GLB)
# ---------------------------------------------------------------------------
@app.get("/api/stadium/audio")
def api_stadium_audio(team: str = Query("BAR"), kind: str = Query("anthem")):
    """Serves optional recorded club/nation anthems or chants from audio-packs/anthems/ or audio-packs/chants/."""
    safe_team = "".join(ch for ch in team.upper() if ch.isalnum())[:8]
    folder = "anthems" if kind.lower().strip() == "anthem" else "chants"
    base_dir = os.path.join(_REPO_ROOT, "audio-packs", folder)
    if os.path.isdir(base_dir):
        for ext, media in ((".mp3", "audio/mpeg"), (".wav", "audio/wav"), (".ogg", "audio/ogg")):
            for candidate in (f"{safe_team}_{folder[:-1]}{ext}", f"{safe_team}{ext}"):
                full = os.path.join(base_dir, candidate)
                if os.path.isfile(full):
                    return FileResponse(full, media_type=media)
    return Response(content=b"No recorded stadium clip found", status_code=404)


_CLUB_STADIUM_KEYWORDS = {
    "BAR": ["camp", "nou", "barca", "bar"],
    "RMA": ["bernabeu", "madrid", "rma"],
    "ATM": ["metropolitano", "wanda", "atleti", "atm"],
    "MCI": ["etihad", "city", "mci"],
    "LIV": ["anfield", "liverpool", "liv"],
    "ARS": ["emirates", "arsenal", "ars"],
    "BAY": ["allianz", "bayern", "munich", "bay"],
    "PSG": ["parc", "princes", "velodrome", "psg"],
    "INT": ["siro", "meazza", "inter", "int"],
    "MBG": ["salt", "lake", "vybk", "karaiskakis", "weser", "mbg"],
}


def _scan_all_model_files() -> List[str]:
    models_root = os.path.join(_REPO_ROOT, "client-visualizer", "models")
    found: List[str] = []
    if not os.path.isdir(models_root):
        return found
    for root, _, files in os.walk(models_root):
        for fn in sorted(files):
            if fn.lower().endswith((".glb", ".gltf")):
                found.append(os.path.join(root, fn))
    return found


@app.get("/api/models/list")
def list_available_models():
    """Debug endpoint: lists all .glb/.gltf files discovered anywhere under client-visualizer/models/."""
    models_root = os.path.join(_REPO_ROOT, "client-visualizer", "models")
    files = [os.path.relpath(p, models_root) for p in _scan_all_model_files()]
    return {"models_dir": models_root, "count": len(files), "files": files}


@app.get("/api/models/stadium/{team_code}")
def serve_club_stadium_glb(team_code: str):
    """Recursively finds the Home Club's .glb stadium anywhere under client-visualizer/models/."""
    code = "".join(ch for ch in team_code.upper() if ch.isalnum())[:8]
    keywords = _CLUB_STADIUM_KEYWORDS.get(code, [code.lower()])
    all_models = _scan_all_model_files()
    for full in all_models:
        low = os.path.basename(full).lower()
        if "football" in low or low in ("ball.glb", "ball.gltf"):
            continue
        if any(k in low for k in keywords):
            media = "model/gltf-binary" if low.endswith(".glb") else "model/gltf+json"
            return FileResponse(full, media_type=media)
    rel = [os.path.basename(p) for p in all_models]
    print(f"[STADIUM 404] No match for {code}. Found models: {rel}")
    return Response(content=f"No .glb stadium found for {code}. Found: {rel}".encode("utf-8"), status_code=404)


@app.get("/models/football.glb")
def serve_football_glb():
    """Serves custom 3D football model from client-visualizer/models/football.glb (or ball.glb fallback)."""
    models_dir = os.path.join(_REPO_ROOT, "client-visualizer", "models")
    for name in ("football.glb", "ball.glb"):
        full = os.path.join(models_dir, name)
        if os.path.isfile(full):
            return FileResponse(full, media_type="model/gltf-binary")
    return Response(content=b"football.glb not found in client-visualizer/models/", status_code=404)


@app.get("/models/{filename}")
def serve_custom_glb_model(filename: str):
    """Serves custom Blender/Mixamo .glb/.gltf 3D models from client-visualizer/models/."""
    safe_name = os.path.basename(filename)
    models_dir = os.path.join(_REPO_ROOT, "client-visualizer", "models")
    candidates = [safe_name]
    if safe_name.lower() == "ball.glb":
        candidates.append("football.glb")
    elif safe_name.lower() == "football.glb":
        candidates.append("ball.glb")
    for cand in candidates:
        full = os.path.join(models_dir, cand)
        if os.path.isfile(full):
            media = "model/gltf-binary" if cand.lower().endswith(".glb") else "model/gltf+json"
            return FileResponse(full, media_type=media)
    return Response(content=b"Model not found", status_code=404)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)