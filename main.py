import cv2
import numpy as np
import os

os.makedirs("data", exist_ok=True)

from face_auth import FaceAuthSystem
from gesture_engine import GestureEngine
from action_controller import ActionController

def main():
    print("=" * 50)
    print("  🖐️   GESTUREOS — Starting up...")
    print("=" * 50)
    
    # --- FACE ID AUTHENTICATION ---
    auth = FaceAuthSystem()
    
    # Check if any users exist in database
    cursor = auth.conn.execute("SELECT COUNT(*) FROM users")
    user_count = cursor.fetchone()[0]
    
    if user_count == 0:
        print("\n⚠️  No users registered yet.")
        print("First time setup - let's register your face!")
        name = input("Enter your name: ").strip()
        if name:
            success = auth.register_face(name)
            if not success:
                print("❌ Registration failed. Exiting.")
                return
        else:
            print("❌ Cancelled.")
            return
    
    # Authenticate user
    user = auth.authenticate(timeout=8)
    
    if not user:
        print("\n❌ Access denied. Face not recognized.")
        response = input("Do you want to register a new face? (y/n): ").strip().lower()
        if response == 'y':
            name = input("Enter your name to register: ").strip()
            if name:
                auth.register_face(name)
                user = name
            else:
                return
        else:
            return
    
    print(f"\n✅ Logged in as: {user}")
    print("-" * 50)
    print("🎮 GESTURE CONTROLS:")
    print("   ☝️  Index finger up/down → Volume control")
    print("   ✌️  Two fingers → INCREASE brightness (+20% each time)")
    print("   🖖  Three fingers → DECREASE brightness (-20% each time)")
    print("   ✋  Open palm → Play/Pause media")
    print("   👊  Fist → Mute toggle")
    print("   🖐️  5 fingers spread → Lock screen")
    print("-" * 50)
    print("⌨️  Keyboard controls:")
    print("   Q → Quit")
    print("   R → Register new user")
    print("-" * 50)
    
    # --- INITIALIZE COMPONENTS ---
    engine = GestureEngine()
    controller = ActionController()
    
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("❌ Could not open camera!")
        return
    
    volume = 50
    brightness = 50
    last_gesture = "none"
    gesture_counter = 0
    GESTURE_HOLD_FRAMES = 8
    
    # Track if we already adjusted brightness for this gesture
    brightness_adjusted = False
    
    print("✅ Camera ready! Starting gesture detection...")
    
    while True:
        ret, frame = cap.read()
        if not ret:
            print("❌ Failed to grab frame")
            break
        
        frame = cv2.flip(frame, 1)
        frame = engine.detect(frame)
        gesture = engine.classify()
        
        # Smooth gesture detection
        if gesture == last_gesture:
            gesture_counter += 1
        else:
            gesture_counter = 0
            last_gesture = gesture
            brightness_adjusted = False  # Reset flag when gesture changes
        
        # Execute action when gesture is held
        if gesture_counter == GESTURE_HOLD_FRAMES:
            print(f"🤚 Gesture: {gesture}")
            
            if gesture == "fist":
                controller.toggle_mute()
            
            elif gesture == "open_palm":
                controller.media_control("play_pause")
            
            elif gesture == "index_up":
                index_y = engine.get_index_y()
                if index_y:
                    h = frame.shape[0]
                    # EXTREME SENSITIVITY: Only 30% of screen controls full range
                    new_volume = int(np.interp(index_y, [h * 0.35, h * 0.65], [100, 0]))
                    new_volume = max(0, min(100, new_volume))
                    if abs(new_volume - volume) >= 1:
                        volume = new_volume
                        controller.set_volume(volume)
            
            elif gesture == "two_fingers":
                # INCREASE brightness (+20% each time)
                if not brightness_adjusted:
                    new_brightness = min(100, brightness + 20)
                    if new_brightness != brightness:
                        brightness = new_brightness
                        controller.set_brightness(brightness)
                        print(f"   ✌️ Brightness +20% → {brightness}%")
                        brightness_adjusted = True
                    else:
                        print(f"   ✌️ Brightness already at max (100%)")
            
            elif gesture == "three_fingers":
                # DECREASE brightness (-20% each time)
                if not brightness_adjusted:
                    new_brightness = max(0, brightness - 20)
                    if new_brightness != brightness:
                        brightness = new_brightness
                        controller.set_brightness(brightness)
                        print(f"   🖖 Brightness -20% → {brightness}%")
                        brightness_adjusted = True
                    else:
                        print(f"   🖖 Brightness already at min (0%)")
            
            elif gesture == "five_fingers" and gesture_counter > 30:
                controller.lock_screen()
        
        # Draw HUD
        h, w = frame.shape[:2]
        
        # Semi-transparent background for HUD
        overlay = frame.copy()
        cv2.rectangle(overlay, (10, 10), (320, 150), (0, 0, 0), -1)
        frame = cv2.addWeighted(overlay, 0.6, frame, 0.4, 0)
        
        # User info
        cv2.putText(frame, f"USER: {user.upper()}", (20, 40),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (201, 168, 76), 2)
        
        # Current gesture
        gesture_display = gesture.replace("_", " ").upper()
        cv2.putText(frame, f"GESTURE: {gesture_display}", (20, 70),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 150), 1)
        
        # Volume display with bar
        cv2.putText(frame, f"VOL: {volume}%", (20, 95),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
        cv2.rectangle(frame, (80, 82), (80 + int(volume * 1.6), 92), (0, 200, 0), -1)
        
        # Brightness display with bar
        cv2.putText(frame, f"BRT: {brightness}%", (20, 115),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
        cv2.rectangle(frame, (80, 102), (80 + int(brightness * 1.6), 112), (0, 150, 200), -1)
        
        # Instructions
        cv2.putText(frame, "Q=Quit  R=Register", (20, h - 15),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.4, (100, 100, 100), 1)
        
        cv2.imshow("GestureOS - Hand Gesture Controller", frame)
        
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('r'):
            cv2.destroyAllWindows()
            new_name = input("Enter new user name: ").strip()
            if new_name:
                auth.register_face(new_name)
                auth._load_known_faces()
    
    cap.release()
    cv2.destroyAllWindows()
    print("\n👋 GestureOS closed. Goodbye!")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Interrupted. Goodbye!")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        input("Press ENTER to exit...")