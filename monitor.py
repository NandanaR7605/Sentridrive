import cv2
import mediapipe as mp
import time
import threading
import pyttsx3
import pygame
import winsound
import sqlite3
import argparse
from pathlib import Path

# === DB CONFIG ===
DB_PATH = Path(__file__).resolve().parent / "sentridrive.db"

def log_incident(user_id, incident_type):
    """Store an incident into DB for given user"""
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT INTO incidents (user_id, type) VALUES (?, ?)", (user_id, incident_type))
    conn.commit()
    conn.close()

# === Voice alert ===
engine = pyttsx3.init()
def voice_alert(msg):
    def speak():
        engine.say(msg)
        engine.runAndWait()
    threading.Thread(target=speak, daemon=True).start()

# === Beep alert ===
last_beep_time = 0
def play_beep():
    winsound.Beep(500, 2000)

def beep_with_cooldown(cooldown=1):
    global last_beep_time
    if time.time() - last_beep_time > cooldown:
        play_beep()
        last_beep_time = time.time()
        return True
    return False

# === Shared variables for status messages ===
status_text = ""
last_status_time = 0
status_duration = 1.5  # seconds
rescue_call_active = False

# === Horn and simulated rescue call ===
def play_horn_and_call(user_id):
    global status_text, last_status_time, rescue_call_active

    pygame.mixer.init()
    pygame.mixer.music.load("car_horn.mp3")
    pygame.mixer.music.play(-1)
    time.sleep(10)
    pygame.mixer.music.stop()

    rescue_call_active = True
    status_text = "Calling the rescue team..."
    last_status_time = time.time()

    voice_alert("Driver is unresponsive. Calling the rescue team now.")
    log_incident(user_id, "Driver Unresponsive")
    time.sleep(3)
    rescue_call_active = False

# === EAR calculation ===
def calculate_ear(eye):
    A = ((eye[1][0] - eye[5][0])**2 + (eye[1][1] - eye[5][1])**2)**0.5
    B = ((eye[2][0] - eye[4][0])**2 + (eye[2][1] - eye[4][1])**2)**0.5
    C = ((eye[0][0] - eye[3][0])**2 + (eye[0][1] - eye[3][1])**2)**0.5
    return (A + B) / (2.0 * C)

# === MediaPipe Setup ===
mp_face = mp.solutions.face_mesh
mp_hands = mp.solutions.hands
face_mesh = mp_face.FaceMesh(refine_landmarks=True)
hands = mp_hands.Hands(max_num_hands=1)

LEFT_EYE = [362, 385, 387, 263, 373, 380]
RIGHT_EYE = [33, 160, 158, 133, 153, 144]
EAR_THRESHOLD = 0.18
EYE_CLOSED_FRAMES = 25
PHONE_USAGE_FRAMES = 140  # ~5 seconds at 20fps

# === Tracking Variables ===
closed_frames = 0
consec_alerts = 0
nonconsec_alerts = 0  # <-- for sleepy reminder
incident_triggered = False
horn_active = False
phone_frames = 0
voice_alert_given = False

# === Get user_id from CLI ===
parser = argparse.ArgumentParser()
parser.add_argument("--user_id", required=True, help="User ID from Flask session")
args = parser.parse_args()
USER_ID = args.user_id

# === Camera ===
cap = cv2.VideoCapture(0)

while True:
    ret, frame = cap.read()
    if not ret:
        break

    h, w, _ = frame.shape
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    face_result = face_mesh.process(rgb)
    hand_result = hands.process(rgb)

    # === Phone Usage Detection ===
    if face_result.multi_face_landmarks and hand_result.multi_hand_landmarks:
        face = face_result.multi_face_landmarks[0].landmark
        hand = hand_result.multi_hand_landmarks[0].landmark

        nose = face[1]
        tx, ty = int(hand[4].x * w), int(hand[4].y * h)  # Thumb
        ix, iy = int(hand[8].x * w), int(hand[8].y * h)  # Index
        nx, ny = int(nose.x * w), int(nose.y * h)        # Nose

        dist_thumb_nose = ((tx - nx) ** 2 + (ty - ny) ** 2) ** 0.5
        dist_index_nose = ((ix - nx) ** 2 + (iy - ny) ** 2) ** 0.5
        dist_thumb_index = ((tx - ix) ** 2 + (ty - iy) ** 2) ** 0.5

        if ((dist_thumb_nose < 100 or dist_index_nose < 100) and dist_thumb_index > 30):
            phone_frames += 1
        else:
            phone_frames = 0
    else:
        phone_frames = 0

    if phone_frames > PHONE_USAGE_FRAMES:
        voice_alert("Please avoid using your phone while driving.")
        phone_frames = 0
        status_text = "Phone Usage Detected"
        last_status_time = time.time()
        log_incident(USER_ID, "Phone Usage")

    # === Eye Monitoring ===
    if face_result.multi_face_landmarks:
        lm = face_result.multi_face_landmarks[0].landmark

        def get_eye_points(indices):
            return [(int(lm[i].x * w), int(lm[i].y * h)) for i in indices]

        left_eye = get_eye_points(LEFT_EYE)
        right_eye = get_eye_points(RIGHT_EYE)
        ear = (calculate_ear(left_eye) + calculate_ear(right_eye)) / 2.0

        cv2.putText(frame, f"EAR: {ear:.2f}", (30, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

        if ear < EAR_THRESHOLD:
            closed_frames += 1
            if closed_frames > EYE_CLOSED_FRAMES and not horn_active:
                if beep_with_cooldown():
                    consec_alerts += 1
                    if not incident_triggered:
                        status_text = "Drowsiness Detected"
                        last_status_time = time.time()
                        log_incident(USER_ID, "Drowsiness")
        else:
            if closed_frames > EYE_CLOSED_FRAMES:  
                # eye reopened after drowsy episode
                nonconsec_alerts += 1
                if nonconsec_alerts == 3 and not voice_alert_given:
                    voice_alert("You are feeling sleepy. Please take a break.")
                    voice_alert_given = True
                    nonconsec_alerts = 0

            closed_frames = 0
            consec_alerts = 0
            horn_active = False
            incident_triggered = False

    # === Incident detection after 3 consecutive alerts ===
    if consec_alerts >= 3 and not incident_triggered:
        horn_active = True
        incident_triggered = True
        consec_alerts = 0
        nonconsec_alerts = 0
        voice_alert_given = False
        status_text = "Driver Unresponsive – Incident Detected"
        last_status_time = time.time()
        threading.Thread(target=play_horn_and_call, args=(USER_ID,), daemon=True).start()

    # === Display message if active or within 1.5 seconds ===
    if rescue_call_active or (time.time() - last_status_time < status_duration):
        cv2.putText(frame, status_text, (30, 80),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 3)

    cv2.imshow("Driver Monitoring System", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        pygame.mixer.music.stop()
        break

cap.release()
cv2.destroyAllWindows()
