import numpy as np

class User:
    def __init__(self, id, name, face_encoding, custom_gestures=None, sensitivity=1.0):
        self.id = id
        self.name = name
        self.face_encoding = face_encoding
        self.custom_gestures = custom_gestures or {
            "index_up":   "volume",
            "fist":       "mute",
            "open_palm":  "play_pause",
            "swipe_right":"next_slide",
            "swipe_left": "prev_slide",
            "two_fingers":"brightness",
            "five_spread":"lock_screen"
        }
        self.sensitivity = sensitivity

    def to_dict(self):
        return {
            "id":              self.id,
            "name":            self.name,
            "sensitivity":     self.sensitivity,
            "custom_gestures": self.custom_gestures
        }
