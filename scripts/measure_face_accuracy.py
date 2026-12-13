"""False accept / false reject rates of the face login on the public LFW dataset.

    python scripts/measure_face_accuracy.py PATH/TO/lfw

The folder holds one sub-folder per person. People with 7 photos or more are enrolled with
their first 6 (as in the application); every other photo is compared with them. LFW contains
uncontrolled press photos taken years apart, so the false rejects are pessimistic.
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gestureos.auth.enrollment import SAMPLES
from gestureos.auth.face_recognizer import FaceRecognizer, TemplateMatcher


def main() -> None:
    recognizer = FaceRecognizer()

    def embed(path: Path) -> np.ndarray | None:
        image = cv2.imread(str(path))
        faces = recognizer.detect(image)
        return recognizer.embed(recognizer.align(image, faces[0])) if faces else None

    templates, genuine, strangers = {}, [], []
    for folder in sorted(p for p in Path(sys.argv[1]).iterdir() if p.is_dir()):
        photos = sorted(folder.glob("*.jpg"))
        enrolled = len(photos) > SAMPLES
        vectors = [v for p in photos[:SAMPLES + 10 if enrolled else 1]
                   if (v := embed(p)) is not None]
        if enrolled and len(vectors) > SAMPLES:
            templates[folder.name] = np.stack(vectors[:SAMPLES])
            genuine += [(folder.name, v) for v in vectors[SAMPLES:]]
        else:
            strangers += vectors[:1]
    matcher = TemplateMatcher(templates)
    own = np.array([matcher.score(name, v) for name, v in genuine])
    others = np.stack(strangers) @ matcher._means.T
    print(f"{len(templates)} enrolled users, {len(own)} genuine attempts, "
          f"{len(strangers)} strangers, {others.size} impostor comparisons")
    print("threshold   false rejects   false accepts (1 user)")
    for threshold in (0.363, 0.40, 0.45, 0.50, 0.55):
        print(f"{threshold:9.3f}   {np.mean(own < threshold):12.2%}   "
              f"{np.mean(others >= threshold):13.4%}")


if __name__ == "__main__":
    main()
