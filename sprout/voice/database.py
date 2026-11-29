import sqlite3
from pathlib import Path
from datetime import datetime
import json

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "sprout_voice_lab.db"

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS benchmarks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        model_type TEXT NOT NULL,
        model_name TEXT NOT NULL,
        load_time REAL DEFAULT 0.0,
        inference_time REAL DEFAULT 0.0,
        audio_duration REAL DEFAULT 0.0,
        rtf REAL DEFAULT 0.0,
        cpu_percent REAL DEFAULT 0.0,
        ram_mb REAL DEFAULT 0.0,
        success INTEGER DEFAULT 1,
        error_msg TEXT DEFAULT '',
        timestamp TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS transcriptions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        audio_path TEXT NOT NULL,
        text TEXT NOT NULL,
        duration_s REAL DEFAULT 0.0,
        sample_rate INTEGER DEFAULT 16000,
        process_time_s REAL DEFAULT 0.0,
        engine TEXT NOT NULL,
        timestamp TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS detections (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        engine TEXT NOT NULL,
        model_name TEXT NOT NULL,
        score REAL DEFAULT 0.0,
        threshold REAL DEFAULT 0.5,
        latency_ms REAL DEFAULT 0.0,
        timestamp TEXT NOT NULL
    )
    """)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS recordings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        filename TEXT NOT NULL,
        filepath TEXT NOT NULL,
        duration_s REAL DEFAULT 0.0,
        sample_rate INTEGER DEFAULT 16000,
        file_size_bytes INTEGER DEFAULT 0,
        source TEXT DEFAULT 'manual',
        timestamp TEXT NOT NULL
    )
    """)
    conn.commit()
    conn.close()

# Benchmarks
def add_benchmark(model_type: str, model_name: str, load_time: float, inference_time: float,
                  audio_duration: float, rtf: float, cpu_percent: float, ram_mb: float,
                  success: bool, error_msg: str = ""):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO benchmarks (model_type, model_name, load_time, inference_time, audio_duration,
                            rtf, cpu_percent, ram_mb, success, error_msg, timestamp)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        model_type, model_name, float(load_time), float(inference_time),
        float(audio_duration), float(rtf), float(cpu_percent), float(ram_mb),
        1 if success else 0, error_msg, datetime.now().isoformat()
    ))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id

def get_benchmarks(limit: int = 50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM benchmarks ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

def clear_benchmarks():
    conn = get_connection()
    conn.execute("DELETE FROM benchmarks")
    conn.commit()
    conn.close()

# Transcriptions
def add_transcription(audio_path: str, text: str, duration_s: float, sample_rate: int,
                      process_time_s: float, engine: str):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO transcriptions (audio_path, text, duration_s, sample_rate, process_time_s, engine, timestamp)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        str(audio_path), text, float(duration_s), int(sample_rate),
        float(process_time_s), engine, datetime.now().isoformat()
    ))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id

def get_transcriptions(limit: int = 50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM transcriptions ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

# Detections
def add_detection(engine: str, model_name: str, score: float, threshold: float, latency_ms: float):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO detections (engine, model_name, score, threshold, latency_ms, timestamp)
    VALUES (?, ?, ?, ?, ?, ?)
    """, (
        engine, model_name, float(score), float(threshold),
        float(latency_ms), datetime.now().isoformat()
    ))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id

def get_detections(limit: int = 50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM detections ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

# Recordings
def add_recording(filename: str, filepath: str, duration_s: float, sample_rate: int,
                  file_size_bytes: int, source: str = "manual"):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO recordings (filename, filepath, duration_s, sample_rate, file_size_bytes, source, timestamp)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        filename, str(filepath), float(duration_s), int(sample_rate),
        int(file_size_bytes), source, datetime.now().isoformat()
    ))
    conn.commit()
    row_id = cursor.lastrowid
    conn.close()
    return row_id

def get_recordings(limit: int = 50):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM recordings ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows

def delete_recording(rec_id: int):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT filepath FROM recordings WHERE id = ?", (rec_id,))
    row = cursor.fetchone()
    if row:
        path = Path(row["filepath"])
        if path.exists():
            try:
                path.unlink()
            except Exception:
                pass
        cursor.execute("DELETE FROM recordings WHERE id = ?", (rec_id,))
        conn.commit()
    conn.close()
