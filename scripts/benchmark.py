"""Measure frame rate and CPU load of both pipelines on a video file.

    python scripts/benchmark.py tests/assets/person_a.mp4
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gestureos.auth.face_recognizer import FaceRecognizer
from gestureos.auth.liveness import FaceMeter
from gestureos.camera import VideoFile
from gestureos.gestures.classifier import PoseClassifier
from gestureos.gestures.hand_tracker import HandTracker
from gestureos.ui import screens


def measure(name: str, frames: list[np.ndarray],
            work: Callable[[np.ndarray, float], object]) -> None:
    for i in range(10):  # warm-up
        work(frames[i % len(frames)], i / 30)
    wall, cpu = time.perf_counter(), time.process_time()
    for i, frame in enumerate(frames):
        work(frame, 1 + i / 30)
    wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
    print(f"{name:<26} {1000 * wall / len(frames):6.1f} ms/frame  {len(frames) / wall:6.1f} FPS"
          f"   CPU {100 * cpu / wall:4.0f} % of one core")


def main() -> None:
    source = VideoFile(Path(sys.argv[1]))
    frames = []
    while (frame := source.read(0)) is not None:
        frames.append(cv2.resize(frame.image, (640, 480)))
    tracker, meter, recognizer = HandTracker(), FaceMeter(), FaceRecognizer()
    classifier = PoseClassifier()

    def gestures(image: np.ndarray, t: float) -> None:
        hand = tracker.detect(image, t)
        if hand:
            classifier.classify(hand.shape)
        screens.background(image)

    def login(image: np.ndarray, t: float) -> None:
        faces = recognizer.detect(image)
        meter.measure(image, t)
        if faces and int(t * 30) % 4 == 0:
            recognizer.embed(recognizer.align(image, faces[0]))
        screens.background(image)

    measure("gestures (active session)", frames, gestures)
    measure("login (face + liveness)", frames, login)
    tracker.close()
    meter.close()


if __name__ == "__main__":
    main()
