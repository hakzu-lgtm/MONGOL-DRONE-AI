"""
Mongolia Drone AI Analysis - Web Version
RGB 카메라 + 열화상 카메라 듀얼 입력 지원
"""

import os
import sys
import uuid
import cv2
import numpy as np
from datetime import datetime
from flask import Flask, render_template, request, jsonify, Response, send_file
from werkzeug.utils import secure_filename
import threading
import queue
import json

# AI 탐지용 라이브러리
from ultralytics import YOLO
from sahi import AutoDetectionModel
from sahi.predict import get_sliced_prediction

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB max
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(__file__), 'uploads')
app.config['OUTPUT_FOLDER'] = os.path.join(os.path.dirname(__file__), 'outputs')

# 폴더 생성
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['OUTPUT_FOLDER'], exist_ok=True)

# ===== 커스텀 학습 모델 클래스 ID 및 색상 매핑 =====
LIVESTOCK_CLASSES = {
    0: "cow",
    1: "horse",
    2: "sheep",
    3: "goat",
    4: "camel",
}

TARGET_CLASS_IDS = [0, 1, 2, 3, 4]

# 모델 경로
MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "runs/livestock_v4/weights/best.pt")

# 클래스별 Bounding Box 색상 (BGR 포맷)
CLASS_COLORS = {
    "cow": (0, 0, 255),
    "horse": (255, 0, 0),
    "sheep": (0, 255, 0),
    "goat": (0, 255, 255),
    "camel": (0, 165, 255),
}

# 웹용 RGB 색상
CLASS_COLORS_RGB = {
    "cow": "#FF0000",
    "horse": "#0000FF",
    "sheep": "#00FF00",
    "goat": "#FFFF00",
    "camel": "#FFA500",
}

# ===== 열화상 카메라 해상도 정보 =====
THERMAL_CAMERA_RESOLUTIONS = {
    "DJI_M3T": {"width": 640, "height": 512, "name": "DJI Mavic 3T"},
    "DJI_M30T": {"width": 640, "height": 512, "name": "DJI Matrice 30T"},
    "DJI_H30T": {"width": 1280, "height": 1024, "name": "DJI Zenmuse H30T"},
}

# ===== 성능 설정 =====
DETECTION_INTERVAL = 5
LOW_CONF_THRESHOLD = 0.5
HIGH_CONF_THRESHOLD = 0.8
NEIGHBOR_WEIGHT = 0.15
NEIGHBOR_DISTANCE = 200

# 전역 변수
detection_model = None
processing_status = {}
rgb_video_info = {}  # RGB 비디오 정보 저장 (해상도 맞춤용)


def load_model():
    """SAHI용 YOLO 모델 로드"""
    global detection_model
    if detection_model is not None:
        return detection_model

    import torch
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    print(f"YOLO 모델 로딩 중... (디바이스: {device})")

    detection_model = AutoDetectionModel.from_pretrained(
        model_type="yolov8",
        model_path=MODEL_PATH,
        confidence_threshold=0.25,
        device=device
    )
    print(f"YOLO 모델 로딩 완료! (GPU: {torch.cuda.is_available()})")
    return detection_model


def detect_livestock(frame, model):
    """SAHI를 사용하여 프레임에서 가축 탐지"""
    result = get_sliced_prediction(
        frame,
        model,
        slice_height=640,
        slice_width=640,
        overlap_height_ratio=0.2,
        overlap_width_ratio=0.2,
    )
    return result


def apply_neighbor_weight(detection_result):
    """주변 고정확도 객체 기반 가중치 보정"""
    if detection_result is None:
        return detection_result

    detections = detection_result.object_prediction_list

    livestock_detections = [
        d for d in detections if d.category.id in TARGET_CLASS_IDS
    ]

    high_conf_detections = [
        d for d in livestock_detections if d.score.value >= HIGH_CONF_THRESHOLD
    ]

    for detection in livestock_detections:
        if detection.score.value > LOW_CONF_THRESHOLD:
            continue

        bbox = detection.bbox
        cx = (bbox.minx + bbox.maxx) / 2
        cy = (bbox.miny + bbox.maxy) / 2

        for high_conf in high_conf_detections:
            if high_conf == detection:
                continue

            hbox = high_conf.bbox
            hcx = (hbox.minx + hbox.maxx) / 2
            hcy = (hbox.miny + hbox.maxy) / 2

            distance = ((cx - hcx) ** 2 + (cy - hcy) ** 2) ** 0.5

            if distance <= NEIGHBOR_DISTANCE:
                if high_conf.category.id == detection.category.id:
                    original_score = detection.score.value
                    boosted_score = min(original_score + NEIGHBOR_WEIGHT, 0.99)
                    detection.score.value = boosted_score
                    break

    return detection_result


def calculate_statistics(detection_result):
    """탐지 결과에서 통계 계산"""
    stats = {
        "counts": {},
        "avg_conf": {},
        "total": 0
    }

    for class_name in ["cow", "horse", "sheep", "goat", "camel"]:
        stats["counts"][class_name] = 0
        stats["avg_conf"][class_name] = 0.0

    if detection_result is None:
        return stats

    confidences = {name: [] for name in stats["counts"]}

    for detection in detection_result.object_prediction_list:
        class_id = detection.category.id
        if class_id not in TARGET_CLASS_IDS:
            continue

        class_name = LIVESTOCK_CLASSES.get(class_id, "unknown")
        confidence = detection.score.value

        stats["counts"][class_name] += 1
        confidences[class_name].append(confidence)
        stats["total"] += 1

    for class_name in confidences:
        conf_list = confidences[class_name]
        if len(conf_list) > 0:
            stats["avg_conf"][class_name] = sum(conf_list) / len(conf_list)

    return stats


def draw_detections(frame, detection_result):
    """탐지된 객체에 Bounding Box 그리기"""
    if detection_result is None:
        return frame

    for detection in detection_result.object_prediction_list:
        class_id = detection.category.id
        class_name = detection.category.name

        if class_id not in TARGET_CLASS_IDS:
            continue

        class_key = LIVESTOCK_CLASSES.get(class_id, class_name.lower())
        color = CLASS_COLORS.get(class_key, (255, 255, 255))

        bbox = detection.bbox
        x1, y1, x2, y2 = int(bbox.minx), int(bbox.miny), int(bbox.maxx), int(bbox.maxy)
        confidence = detection.score.value

        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

        label = f"{class_key}: {confidence:.2f}"
        label_size, _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(frame, (x1, y1 - 25), (x1 + label_size[0], y1), color, -1)
        cv2.putText(frame, label, (x1, y1 - 7),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

    return frame


def draw_info_panel(frame, stats, is_thermal=False, camera_name=None):
    """우측 상단에 반투명 정보 패널 그리기"""
    h, w = frame.shape[:2]

    panel_width = 250
    panel_height = 300 if camera_name else 280
    panel_x = w - panel_width - 20
    panel_y = 20

    overlay = frame.copy()
    cv2.rectangle(
        overlay,
        (panel_x, panel_y),
        (panel_x + panel_width, panel_y + panel_height),
        (0, 0, 0),
        -1
    )

    alpha = 0.5
    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, frame)

    cv2.rectangle(
        frame,
        (panel_x, panel_y),
        (panel_x + panel_width, panel_y + panel_height),
        (100, 100, 100),
        2
    )

    text_x = panel_x + 15
    text_y = panel_y + 30
    line_height = 25

    # 카메라 타입 표시
    camera_type = "THERMAL" if is_thermal else "RGB"
    cv2.putText(
        frame, f"[ {camera_type} Detection ]",
        (text_x, text_y),
        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
    )
    text_y += line_height

    # 카메라 모델명 표시 (열화상인 경우)
    if camera_name:
        cv2.putText(
            frame, camera_name,
            (text_x, text_y),
            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1
        )
        text_y += line_height

    text_y += 5

    animals = ["cow", "horse", "sheep", "goat", "camel"]

    for animal in animals:
        count = stats["counts"].get(animal, 0)
        avg_conf = stats["avg_conf"].get(animal, 0.0)
        color = CLASS_COLORS.get(animal, (255, 255, 255))

        display_name = animal.capitalize()
        count_text = f"{display_name}: {count}"
        cv2.putText(
            frame, count_text,
            (text_x, text_y),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2
        )

        if count > 0:
            conf_text = f"  (Avg: {avg_conf:.2f})"
            cv2.putText(
                frame, conf_text,
                (text_x + 100, text_y),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1
            )

        text_y += line_height

    text_y += 5
    cv2.line(frame, (text_x, text_y), (text_x + panel_width - 30, text_y), (100, 100, 100), 1)
    text_y += 20

    total_text = f"Total: {stats['total']}"
    cv2.putText(
        frame, total_text,
        (text_x, text_y),
        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2
    )

    return frame


def resize_thermal_to_rgb(frame, target_width, target_height):
    """열화상 프레임을 RGB 해상도에 맞게 리사이즈 (레터박스/필러박스 적용)"""
    h, w = frame.shape[:2]

    # 비율 계산
    scale_w = target_width / w
    scale_h = target_height / h
    scale = min(scale_w, scale_h)

    # 새 크기 계산
    new_w = int(w * scale)
    new_h = int(h * scale)

    # 리사이즈
    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    # 검정색 배경 생성
    result = np.zeros((target_height, target_width, 3), dtype=np.uint8)

    # 중앙에 배치
    x_offset = (target_width - new_w) // 2
    y_offset = (target_height - new_h) // 2
    result[y_offset:y_offset + new_h, x_offset:x_offset + new_w] = resized

    return result


def process_video(job_id, rgb_path, thermal_path=None, thermal_camera=None):
    """비디오 처리 (백그라운드 스레드)"""
    global processing_status, rgb_video_info

    try:
        processing_status[job_id] = {
            "status": "loading",
            "progress": 0,
            "message": "모델 로딩 중...",
            "rgb_output": None,
            "thermal_output": None
        }

        model = load_model()

        processing_status[job_id]["status"] = "processing"
        processing_status[job_id]["message"] = "RGB 영상 분석 중..."

        # RGB 비디오 처리 및 정보 저장
        rgb_output, rgb_info = process_single_video(job_id, rgb_path, model, is_thermal=False)
        processing_status[job_id]["rgb_output"] = rgb_output
        rgb_video_info[job_id] = rgb_info

        # 열화상 비디오 처리 (있는 경우)
        if thermal_path:
            processing_status[job_id]["message"] = "열화상 영상 분석 중..."
            thermal_output, _ = process_single_video(
                job_id, thermal_path, model,
                is_thermal=True,
                progress_offset=50,
                thermal_camera=thermal_camera,
                target_resolution=rgb_info
            )
            processing_status[job_id]["thermal_output"] = thermal_output

        processing_status[job_id]["status"] = "completed"
        processing_status[job_id]["progress"] = 100
        processing_status[job_id]["message"] = "분석 완료!"

    except Exception as e:
        processing_status[job_id]["status"] = "error"
        processing_status[job_id]["message"] = str(e)
        print(f"Error processing video: {e}")
        import traceback
        traceback.print_exc()


def process_single_video(job_id, video_path, model, is_thermal=False, progress_offset=0,
                         thermal_camera=None, target_resolution=None):
    """단일 비디오 처리"""
    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        raise Exception(f"비디오를 열 수 없습니다: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    # 출력 해상도 결정
    if is_thermal and target_resolution:
        # 열화상은 RGB와 같은 해상도로 출력
        output_width = target_resolution["width"]
        output_height = target_resolution["height"]
    else:
        output_width = width
        output_height = height

    # 카메라 이름 가져오기
    camera_name = None
    if thermal_camera and thermal_camera in THERMAL_CAMERA_RESOLUTIONS:
        camera_name = THERMAL_CAMERA_RESOLUTIONS[thermal_camera]["name"]

    # 출력 파일 경로
    suffix = "thermal" if is_thermal else "rgb"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_filename = f"{job_id}_{suffix}_{timestamp}.mp4"
    output_path = os.path.join(app.config['OUTPUT_FOLDER'], output_filename)

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    video_writer = cv2.VideoWriter(output_path, fourcc, fps, (output_width, output_height))

    frame_count = 0
    last_detection_result = None

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_count += 1

        # 진행률 업데이트
        progress = int((frame_count / total_frames) * 50) + progress_offset
        processing_status[job_id]["progress"] = progress

        # 열화상인 경우 RGB 해상도에 맞게 리사이즈
        if is_thermal and target_resolution:
            frame = resize_thermal_to_rgb(frame, output_width, output_height)

        # AI 탐지 (5프레임마다)
        if frame_count % DETECTION_INTERVAL == 1 or last_detection_result is None:
            detection_result = detect_livestock(frame, model)
            detection_result = apply_neighbor_weight(detection_result)
            last_detection_result = detection_result

        detection_result = last_detection_result

        # 탐지 결과 그리기
        frame_with_detections = draw_detections(frame.copy(), detection_result)

        # 통계 패널 그리기
        stats = calculate_statistics(detection_result)
        frame_with_panel = draw_info_panel(frame_with_detections, stats, is_thermal, camera_name)

        # 저장
        video_writer.write(frame_with_panel)

    cap.release()
    video_writer.release()

    # 비디오 정보 반환
    video_info = {"width": output_width, "height": output_height, "fps": fps}
    return output_filename, video_info


@app.route('/')
def index():
    """메인 페이지"""
    return render_template('index.html')


@app.route('/upload', methods=['POST'])
def upload_videos():
    """비디오 업로드 처리"""
    if 'rgb_video' not in request.files:
        return jsonify({"error": "RGB 동영상 파일이 필요합니다."}), 400

    rgb_file = request.files['rgb_video']
    thermal_file = request.files.get('thermal_video')
    thermal_camera = request.form.get('thermal_camera')

    if rgb_file.filename == '':
        return jsonify({"error": "RGB 동영상 파일을 선택해주세요."}), 400

    # 작업 ID 생성
    job_id = str(uuid.uuid4())[:8]

    # RGB 파일 저장
    rgb_filename = secure_filename(f"{job_id}_rgb_{rgb_file.filename}")
    rgb_path = os.path.join(app.config['UPLOAD_FOLDER'], rgb_filename)
    rgb_file.save(rgb_path)

    # 열화상 파일 저장 (선택사항)
    thermal_path = None
    if thermal_file and thermal_file.filename != '':
        thermal_filename = secure_filename(f"{job_id}_thermal_{thermal_file.filename}")
        thermal_path = os.path.join(app.config['UPLOAD_FOLDER'], thermal_filename)
        thermal_file.save(thermal_path)

    # 백그라운드 처리 시작
    thread = threading.Thread(
        target=process_video,
        args=(job_id, rgb_path, thermal_path, thermal_camera)
    )
    thread.start()

    return jsonify({
        "job_id": job_id,
        "message": "분석이 시작되었습니다.",
        "has_thermal": thermal_path is not None
    })


@app.route('/status/<job_id>')
def get_status(job_id):
    """처리 상태 확인"""
    if job_id not in processing_status:
        return jsonify({"error": "작업을 찾을 수 없습니다."}), 404

    return jsonify(processing_status[job_id])


@app.route('/download/<filename>')
def download_video(filename):
    """처리된 비디오 다운로드"""
    file_path = os.path.join(app.config['OUTPUT_FOLDER'], filename)
    if os.path.exists(file_path):
        return send_file(file_path, as_attachment=True)
    return jsonify({"error": "파일을 찾을 수 없습니다."}), 404


@app.route('/stream/<filename>')
def stream_video(filename):
    """비디오 스트리밍 (웹 재생용)"""
    file_path = os.path.join(app.config['OUTPUT_FOLDER'], filename)
    if os.path.exists(file_path):
        return send_file(file_path, mimetype='video/mp4')
    return jsonify({"error": "파일을 찾을 수 없습니다."}), 404


@app.route('/api/colors')
def get_colors():
    """클래스별 색상 정보"""
    return jsonify(CLASS_COLORS_RGB)


@app.route('/api/cameras')
def get_cameras():
    """열화상 카메라 목록"""
    return jsonify(THERMAL_CAMERA_RESOLUTIONS)


if __name__ == '__main__':
    print("Mongolia Drone AI Analysis - Web Server")
    print("=" * 50)
    print("서버 시작: http://localhost:5000")
    print("")
    print("지원 열화상 카메라:")
    for key, info in THERMAL_CAMERA_RESOLUTIONS.items():
        print(f"  - {info['name']}: {info['width']}x{info['height']}")
    print("")
    app.run(host='0.0.0.0', port=5000, debug=True)
