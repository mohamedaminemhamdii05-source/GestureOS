import cv2
import mediapipe as mp
import numpy as np
import math


class GestureEngine:
    def __init__(self):
        self.mp_hands = mp.solutions.hands
        self.hands    = self.mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.7
        )
        self.mp_draw   = mp.solutions.drawing_utils
        self.landmarks = []

    def detect(self, frame):
        """Detect hand landmarks in frame and draw skeleton"""
        rgb     = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = self.hands.process(rgb)
        self.landmarks = []

        if results.multi_hand_landmarks:
            for hand_landmarks in results.multi_hand_landmarks:
                self.mp_draw.draw_landmarks(
                    frame, hand_landmarks, self.mp_hands.HAND_CONNECTIONS
                )
                h, w, _ = frame.shape
                pts = []
                for lm in hand_landmarks.landmark:
                    pts.append((int(lm.x * w), int(lm.y * h)))
                self.landmarks = pts

        return frame

    def _fingers_up(self):
        """Returns list of 5 booleans — True if finger is up"""
        if len(self.landmarks) < 21:
            return [0, 0, 0, 0, 0]

        fingers = []

        # Thumb — compare x position (horizontal)
        fingers.append(1 if self.landmarks[4][0] < self.landmarks[3][0] else 0)

        # Other 4 fingers — compare y position (vertical, up = smaller y)
        for tip_id in [8, 12, 16, 20]:
            fingers.append(
                1 if self.landmarks[tip_id][1] < self.landmarks[tip_id - 2][1] else 0
            )

        return fingers

    def classify(self):
        """Classify current hand position into a gesture name"""
        if len(self.landmarks) < 21:
            return "none"

        fingers   = self._fingers_up()
        total_up  = sum(fingers)

        # ── Fist: all fingers closed ────────────────────────────────── #
        if total_up == 0:
            return "fist"

        # ── Open palm: 4 or 5 fingers up ────────────────────────────── #
        if total_up >= 4:
            return "open_palm"

        # ── Index only: pointing up ──────────────────────────────────── #
        if fingers == [0, 1, 0, 0, 0]:
            return "index_up"

        # ── Two fingers (peace sign) ─────────────────────────────────── #
        if fingers == [0, 1, 1, 0, 0]:
            return "two_fingers"

        # ── Three fingers up ─────────────────────────────────────────── #
        if fingers == [0, 1, 1, 1, 0]:
            return "three_fingers"

        # ── Thumb up ─────────────────────────────────────────────────── #
        if fingers == [1, 0, 0, 0, 0]:
            return "thumb_up"

        # ── OK sign: thumb and index tips close together ─────────────── #
        thumb_tip = self.landmarks[4]
        index_tip = self.landmarks[8]
        dist = math.hypot(
            thumb_tip[0] - index_tip[0],
            thumb_tip[1] - index_tip[1]
        )
        if dist < 45:
            return "ok_sign"

        return "unknown"

    def get_index_y(self):
        """Return Y coordinate of index fingertip (for volume control)"""
        if len(self.landmarks) >= 9:
            return self.landmarks[8][1]
        return None

    def get_pinch_distance(self):
        """Return distance between thumb and index (for zoom control)"""
        if len(self.landmarks) >= 9:
            thumb = self.landmarks[4]
            index = self.landmarks[8]
            return math.hypot(thumb[0] - index[0], thumb[1] - index[1])
        return None
