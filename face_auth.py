import cv2
import mediapipe as mp
import numpy as np
import pickle
import sqlite3
import os

class FaceAuthSystem:
    def __init__(self, db_path="data/gestureos.db"):
        self.db_path = db_path
        self.face_detection = mp.solutions.face_detection.FaceDetection(
            model_selection=1,
            min_detection_confidence=0.6
        )
        self.known_faces = {}
        self._init_db()
        self._load_known_faces()
    
    def _init_db(self):
        os.makedirs("data", exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                face_encoding BLOB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.commit()
    
    def _extract_face_features(self, frame, detection):
        ih, iw, _ = frame.shape
        bbox = detection.location_data.relative_bounding_box
        x = int(bbox.xmin * iw)
        y = int(bbox.ymin * ih)
        w = int(bbox.width * iw)
        h = int(bbox.height * ih)
        
        x = max(0, x)
        y = max(0, y)
        w = min(w, iw - x)
        h = min(h, ih - y)
        
        if w <= 0 or h <= 0:
            return None
        
        face_roi = frame[y:y+h, x:x+w]
        if face_roi.size == 0:
            return None
        
        face_roi = cv2.resize(face_roi, (100, 100))
        gray = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist([gray], [0], None, [32], [0, 256])
        hist = cv2.normalize(hist, hist).flatten()
        aspect_ratio = w / h if h > 0 else 1
        features = np.append(hist, aspect_ratio)
        
        return features
    
    def _load_known_faces(self):
        cursor = self.conn.execute("SELECT name, face_encoding FROM users")
        for name, encoding_blob in cursor.fetchall():
            self.known_faces[name] = pickle.loads(encoding_blob)
        print(f"✅ Loaded {len(self.known_faces)} registered face(s)")
    
    def register_face(self, name):
        print(f"📷 Registering face for: {name}")
        print("Look at the camera. Press SPACE to capture, ESC to cancel.")
        
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("❌ Could not open camera!")
            return False
        
        features = None
        
        while True:
            ret, frame = cap.read()
            if not ret:
                continue
            
            frame = cv2.flip(frame, 1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.face_detection.process(rgb)
            
            if results.detections:
                for detection in results.detections:
                    bbox = detection.location_data.relative_bounding_box
                    ih, iw, _ = frame.shape
                    x = int(bbox.xmin * iw)
                    y = int(bbox.ymin * ih)
                    w = int(bbox.width * iw)
                    h = int(bbox.height * ih)
                    cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
                    cv2.putText(frame, "FACE DETECTED - Press SPACE", (x, y-10),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
            
            cv2.putText(frame, f"Register: {name}", (20, 40),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (201, 168, 76), 2)
            cv2.putText(frame, "Press SPACE to capture, ESC to cancel", (20, 70),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
            
            cv2.imshow("Register Face", frame)
            
            key = cv2.waitKey(1) & 0xFF
            if key == 32:
                if results.detections:
                    features = self._extract_face_features(rgb, results.detections[0])
                    if features is not None:
                        print(f"✅ Face captured for {name}!")
                        break
                    else:
                        print("❌ Could not extract features. Try again.")
                else:
                    print("❌ No face detected! Look at the camera.")
            elif key == 27:
                break
        
        cap.release()
        cv2.destroyAllWindows()
        
        if features is not None:
            encoding_blob = pickle.dumps(features)
            try:
                self.conn.execute(
                    "INSERT INTO users (name, face_encoding) VALUES (?, ?)",
                    (name, encoding_blob)
                )
                self.conn.commit()
                self.known_faces[name] = features
                print(f"✅ User '{name}' registered successfully!")
                return True
            except sqlite3.IntegrityError:
                print(f"❌ User '{name}' already exists!")
                return False
        return False
    
    def authenticate(self, timeout=10):
        print("🔍 Looking for authorized face...")
        
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            print("❌ Could not open camera!")
            return None
        
        import time
        start_time = time.time()
        authenticated_user = None
        
        while time.time() - start_time < timeout:
            ret, frame = cap.read()
            if not ret:
                continue
            
            frame = cv2.flip(frame, 1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self.face_detection.process(rgb)
            
            remaining = int(timeout - (time.time() - start_time))
            
            if results.detections:
                for detection in results.detections:
                    features = self._extract_face_features(rgb, detection)
                    
                    if features is not None:
                        best_match = None
                        best_score = 0
                        
                        for name, known_features in self.known_faces.items():
                            similarity = np.dot(features, known_features) / (
                                np.linalg.norm(features) * np.linalg.norm(known_features) + 1e-6
                            )
                            if similarity > best_score and similarity > 0.7:
                                best_score = similarity
                                best_match = name
                        
                        if best_match:
                            authenticated_user = best_match
                            break
                    
                    bbox = detection.location_data.relative_bounding_box
                    ih, iw, _ = frame.shape
                    x = int(bbox.xmin * iw)
                    y = int(bbox.ymin * ih)
                    w = int(bbox.width * iw)
                    h = int(bbox.height * ih)
                    
                    color = (0, 255, 0) if authenticated_user else (0, 255, 255)
                    cv2.rectangle(frame, (x, y), (x+w, y+h), color, 2)
                    
                    if authenticated_user:
                        cv2.putText(frame, f"WELCOME {authenticated_user.upper()}!", (x, y-10),
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            
            status = f"Scanning... {remaining}s"
            if authenticated_user:
                status = f"✓ Authenticated: {authenticated_user}"
            cv2.putText(frame, status, (20, 40),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (201, 168, 76), 2)
            cv2.putText(frame, "Press ESC to skip", (20, 70),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.4, (150, 150, 150), 1)
            
            cv2.imshow("GestureOS — Face ID", frame)
            
            key = cv2.waitKey(1) & 0xFF
            if key == 27:
                break
            if authenticated_user:
                break
        
        cap.release()
        cv2.destroyAllWindows()
        
        if authenticated_user:
            print(f"✅ Welcome back, {authenticated_user}!")
            return authenticated_user
        else:
            print("❌ No authorized face detected.")
            return None