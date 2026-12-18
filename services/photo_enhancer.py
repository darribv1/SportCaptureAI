"""Conservative, non-destructive photo enhancement with OpenCV (not a neural model)."""
from pathlib import Path
import cv2
import numpy as np

def enhance_photo(source_path, output_path):
    source_path, output_path = Path(source_path), Path(output_path)
    raw = np.fromfile(str(source_path), dtype=np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Не удалось открыть исходную фотографию.")
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    luminance, a_channel, b_channel = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.35, tileGridSize=(8, 8))
    improved = clahe.apply(luminance)
    balanced = cv2.cvtColor(cv2.merge((improved, a_channel, b_channel)), cv2.COLOR_LAB2BGR)
    mean_luma = float(np.mean(improved))
    if mean_luma < 92 or mean_luma > 190:
        gamma = 0.88 if mean_luma < 92 else 1.06
        lut = np.array([min(255, round(((i / 255.0) ** gamma) * 255)) for i in range(256)], dtype=np.uint8)
        balanced = cv2.LUT(balanced, lut)
    softened = cv2.GaussianBlur(balanced, (0, 0), 1.0)
    result = cv2.addWeighted(balanced, 1.22, softened, -0.22, 0)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".jpg", result, [cv2.IMWRITE_JPEG_QUALITY, 94])
    if not ok:
        raise ValueError("Не удалось подготовить улучшенную фотографию.")
    encoded.tofile(str(output_path))
    return output_path
