import io
import json
import time
import uuid
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

import numpy as np
from PIL import Image, ImageOps
import onnxruntime as ort

from app.config import settings
from app.schemas.crop_scan import (
    CropAnalysisResultOut,
    CropConditionSchema,
    AlternativePrediction,
    ModelMetadataOut,
    ExplainOut,
)
from app.schemas.observation import LocalizedText

logger = logging.getLogger(__name__)

# Agronomic localized labels and guidelines
CONDITION_MAP: Dict[str, Dict[str, Any]] = {
    # Rice classes (from Paddy Doctor / MobileNetV3)
    "bacterial_leaf_blight": {
        "id": "rice_blb",
        "name": {"en": "Bacterial leaf blight", "bn": "পাতা পোড়া রোগ (ব্যাকটেরিয়াল লিফ ব্লাইট)"},
        "category": "bacterial",
        "crop": "rice",
        "guidance": [
            {"en": "Avoid excess nitrogen fertilizer (urea); split application into multiple doses.", "bn": "অতিরিক্ত ইউরিয়া সার এড়িয়ে চলুন; কিস্তিতে প্রয়োগ করুন।"},
            {"en": "Keep irrigation water moving or drain standing water if infected plots are flooded.", "bn": "আক্রান্ত জমিতে দীর্ঘক্ষণ পানি জমিয়ে রাখবেন না; নিষ্কাশন ব্যবস্থা সচল রাখুন।"},
            {"en": "Consult your local DAE upazila agriculture office before applying copper bactericide.", "bn": "কপারযুক্ত ব্যাকটেরিসাইড ব্যবহারের পূর্বে স্থানীয় কৃষি কর্মকর্তার পরামর্শ নিন।"}
        ]
    },
    "blast": {
        "id": "rice_blast",
        "name": {"en": "Leaf blast", "bn": "ব্লাস্ট রোগ (লিফ ব্লাস্ট)"},
        "category": "fungal",
        "crop": "rice",
        "guidance": [
            {"en": "Maintain a standing water layer (2–3 inches) to discourage blast spore germination.", "bn": "জমিতে পর্যাপ্ত পানি (২-৩ ইঞ্চি) ধরে রাখুন যাতে ব্লাস্ট ছত্রাক দ্রুত ছড়াতে না পারে।"},
            {"en": "Avoid excessive nitrogen top-dressing during vegetative and tillering stages.", "bn": "কুশি ও বৃদ্ধির পর্যায়ে অতিরিক্ত নাইট্রোজেন সার ব্যবহার বন্ধ রাখুন।"},
            {"en": "Inspect neighboring plots for diamond-shaped lesions with gray centers.", "bn": "ধূসর কেন্দ্রযুক্ত চোখা দাগ দেখা দিলে দ্রুত স্থানীয় উপসহকারী কৃষি কর্মকর্তার পরামর্শ নিন।"}
        ]
    },
    "healthy": {
        "id": "crop_healthy",
        "name": {"en": "Healthy plant / leaf", "bn": "সুস্থ গাছ / পাতা"},
        "category": "healthy",
        "crop": "any",
        "guidance": [
            {"en": "No disease symptoms detected. Continue routine scouting and water monitoring.", "bn": "কোনো রোগের লক্ষণ দেখা যায়নি। নিয়মিত পর্যবেক্ষণ ও পরিমিত সেচ বজায় রাখুন।"},
            {"en": "Maintain balanced balanced N-P-K fertilizer according to soil test recommendations.", "bn": "সুষম সার প্রয়োগ অব্যাহত রাখুন।"}
        ]
    },
    "other": {
        "id": "crop_unclassified",
        "name": {"en": "No confident match", "bn": "নিশ্চিত কোনো মিল পাওয়া যায়নি"},
        "category": "unknown",
        "crop": "any",
        "guidance": [
            {"en": "The photo could not be matched to a known condition with enough certainty, so no diagnosis is shown.", "bn": "ছবিটি কোনো পরিচিত অবস্থার সাথে যথেষ্ট নিশ্চিতভাবে মেলেনি, তাই কোনো রোগনির্ণয় দেখানো হচ্ছে না।"},
            {"en": "Take a clear, well-lit photo of a single leaf in daylight, without glare or a busy background.", "bn": "দিনের আলোতে ঝলকানি বা ঘন পটভূমি ছাড়া একটি পাতার স্পষ্ট ছবি আবার তুলুন।"},
            {"en": "If symptoms keep spreading, show the leaf to your local agriculture officer or call 16123.", "bn": "লক্ষণ ছড়াতে থাকলে স্থানীয় কৃষি কর্মকর্তাকে দেখান বা ১৬১২৩ নম্বরে ফোন করুন।"}
        ]
    },
    # Potato classes (PlantVillage)
    "Potato with Early Blight": {
        "id": "potato_early_blight",
        "name": {"en": "Early blight (Alternaria solani)", "bn": "আগাম ধসা রোগ (আর্লি ব্লাইট)"},
        "category": "fungal",
        "crop": "potato",
        "guidance": [
            {"en": "Look for concentric brown rings on older lower leaves.", "bn": "নিচের দিকের পুরোনো পাতায় বৃত্তাকার বাদামি দাগ পর্যবেক্ষণ করুন।"},
            {"en": "Avoid overhead sprinkler irrigation; keep foliage dry.", "bn": "পাতার ওপর সরাসরি পানি ছিটানো এড়িয়ে চলুন।"},
            {"en": "Remove severely infected lower leaves and dispose away from the field.", "bn": "মারাত্মক আক্রান্ত পাতা ছিঁড়ে দূরে মাটির নিচে পুঁতে ফেলুন।"}
        ]
    },
    "Potato with Late Blight": {
        "id": "potato_late_blight",
        "name": {"en": "Late blight (Phytophthora infestans)", "bn": "নাবি ধসা রোগ (লেট ব্লাইট)"},
        "category": "fungal",
        "crop": "potato",
        "guidance": [
            {"en": "Critical alert: Late blight spreads rapidly under cold, foggy, high-humidity weather.", "bn": "সতর্কতা: কুয়াশাচ্ছন্ন ও আর্দ্র আবহাওয়ায় নাবি ধসা দ্রুত মহামারি রূপ নিতে পারে।"},
            {"en": "Check leaf margins and undersides for water-soaked dark lesions with white mold.", "bn": "পাতার কিনারে জলছাপ বাদামি দাগ ও নিচের অংশে সাদা পাউডার আছে কিনা দেখুন।"},
            {"en": "Urgent: Consult your Upazila Agriculture Officer (UAO) for preventative fungicide spray.", "bn": "জরুরি: প্রতিরোধমূলক অনুমোদিত ছত্রাকনাশক স্প্রে করার জন্য নিকটস্থ কৃষি অফিসে যোগাযোগ করুন।"}
        ]
    },
    "Healthy Potato Plant": {
        "id": "potato_healthy",
        "name": {"en": "Healthy potato foliage", "bn": "সুস্থ আলু পাতা"},
        "category": "healthy",
        "crop": "potato",
        "guidance": [
            {"en": "Foliage appears vigorous and free of blight lesions.", "bn": "গাছ সতেজ এবং ধসার কোনো দাগ পাওয়া যায়নি।"},
            {"en": "Keep alert during winter fog spells.", "bn": "শীতের কুয়াশার সময় নিয়মিত জমির নজরদারি রাখুন।"}
        ]
    },
    # Tomato classes (PlantVillage)
    "Tomato with Early Blight": {
        "id": "tomato_early_blight",
        "name": {"en": "Tomato early blight", "bn": "টমেটোর আগাম ধসা"},
        "category": "fungal",
        "crop": "tomato",
        "guidance": [
            {"en": "Prune affected bottom leaves to improve air circulation.", "bn": "বাতাস চলাচলের সুবিধার্থে নিচের আক্রান্ত পাতা কেটে ফেলুন।"},
            {"en": "Mulch the soil surface around plants to prevent splash dispersal.", "bn": "মাটিতে মালচিং ব্যবহার করুন যাতে সেচের পানি পাতায় ছিটকে না ওঠে।"}
        ]
    },
    "Tomato with Late Blight": {
        "id": "tomato_late_blight",
        "name": {"en": "Tomato late blight", "bn": "টমেটোর নাবি ধসা"},
        "category": "fungal",
        "crop": "tomato",
        "guidance": [
            {"en": "Remove infected leaves immediately under dry conditions.", "bn": "শুষ্ক আবহাওয়ায় দ্রুত আক্রান্ত অংশ অপসারণ করুন।"},
            {"en": "Seek advice on copper or systemic fungicides from extension officers.", "bn": "উপযুক্ত ছত্রাকনাশকের জন্য উপসহকারী কর্মকর্তার সহায়তা নিন।"}
        ]
    },
    "Tomato Yellow Leaf Curl Virus": {
        "id": "tomato_leaf_curl",
        "name": {"en": "Tomato yellow leaf curl virus (TYLCV)", "bn": "টমেটোর পাতা কোঁকড়ানো ভাইরাস (লিফ কার্ল)"},
        "category": "pest",
        "crop": "tomato",
        "guidance": [
            {"en": "Transmitted by whiteflies (Bemisia tabaci). Control whitefly populations.", "bn": "এই রোগটি সাদা মাছি পোকার মাধ্যমে ছড়ায়। সাদা মাছি দমনে হলুদ ফাঁদ ব্যবহার করুন।"},
            {"en": "Uproot and bury severely stunted and yellowed plants to protect neighbors.", "bn": "মারাত্মক হলুদ ও কোঁকড়ানো গাছ তুলে নষ্ট করে ফেলুন।"}
        ]
    },
    "Healthy Tomato Plant": {
        "id": "tomato_healthy",
        "name": {"en": "Healthy tomato foliage", "bn": "সুস্থ টমেটো পাতা"},
        "category": "healthy",
        "crop": "tomato",
        "guidance": [
            {"en": "Plant shows healthy chlorophyll and leaf structure.", "bn": "পাতা সুস্থ ও স্বাভাবিক।"},
            {"en": "Continue routine watering and staking.", "bn": "সময়মতো সেচ ও খুঁটি দেওয়া অব্যাহত রাখুন।"}
        ]
    },
    # Corn / Maize classes (PlantVillage)
    "Corn (Maize) with Common Rust": {
        "id": "maize_rust",
        "name": {"en": "Maize common rust (Puccinia sorghi)", "bn": "ভুট্টার মরিচা রোগ (কমন রাস্ট)"},
        "category": "fungal",
        "crop": "maize",
        "guidance": [
            {"en": "Brown to reddish pustules appear on upper and lower leaf surfaces.", "bn": "পাতার দুই পিঠেই লালচে-বাদামি গুঁড়া দাগ লক্ষ্য করুন।"},
            {"en": "Avoid excessive plant density; promote field sunlight and airflow.", "bn": "গাছের ঘনত্ব বেশি হলে বাতাস ও রোদের চলাচলের ব্যবস্থা করুন।"}
        ]
    },
    "Healthy Corn (Maize) Plant": {
        "id": "maize_healthy",
        "name": {"en": "Healthy maize foliage", "bn": "সুস্থ ভুট্টা পাতা"},
        "category": "healthy",
        "crop": "maize",
        "guidance": [
            {"en": "No rust or leaf blight spots detected.", "bn": "পাতা সম্পূর্ণ সুস্থ।"}
        ]
    }
}

def to_localized_text(val: Any) -> LocalizedText:
    if isinstance(val, LocalizedText):
        return val
    if isinstance(val, dict):
        return LocalizedText(en=str(val.get("en", "")), bn=str(val.get("bn", "")))
    return LocalizedText(en=str(val), bn=str(val))


@dataclass(frozen=True)
class Decision:
    """Outcome of applying a model's calibrated decision rule to its probabilities."""
    index: int
    label: str
    probability: float
    abstain: bool
    reason: Optional[str]


@dataclass(frozen=True)
class Interpretation:
    """What a model output means for the selected crop (see InferenceEngine._interpret)."""
    top_idx: int
    candidates: List[int]  # ranked class indices, "other" excluded where the model has one
    reason: Optional[str]  # low-confidence reason code, or None
    mismatch_note: str

    @property
    def unclassified(self) -> bool:
        return self.reason in ABSTAIN_REASONS


IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
_RESAMPLING = {
    "nearest": Image.Resampling.NEAREST,
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
    "lanczos": Image.Resampling.LANCZOS,
}
# Calibration values shipped with the rice model (rice_labels.json) and the class each
# per-class threshold applies to.
CALIBRATION_KEYS = ("threshold", "margin", "blast_threshold", "blb_threshold")
CLASS_THRESHOLD_KEYS = {"blast": "blast_threshold", "bacterial_leaf_blight": "blb_threshold"}


def looks_like_lfs_pointer(path: Path) -> bool:
    """A Git LFS pointer is a ~130-byte text stub that stands in for the real file when LFS objects
    were not fetched. Loading it as ONNX would fail with a confusing protobuf error."""
    try:
        if path.stat().st_size > 1024:
            return False
        return path.read_bytes().startswith(b"version https://git-lfs")
    except OSError:
        return False


class ModelSession:
    def __init__(self, model_id: str, model_path: Path, config_path: Optional[Path] = None):
        self.model_id = model_id
        self.model_path = model_path
        self.config_path = config_path
        self.session: Optional[ort.InferenceSession] = None
        self.labels: Dict[int, str] = {}
        self.input_name: str = "input"
        self.output_name: str = "logits"
        # Preprocessing and calibration, overridden by the model's config file when present.
        self.input_size: int = 224
        self.crop_pct: float = 1.0
        self.interpolation: str = "bilinear"
        self.mean: Tuple[float, float, float] = IMAGENET_MEAN
        self.std: Tuple[float, float, float] = IMAGENET_STD
        self.temperature: float = 1.0
        self.calibration: Dict[str, float] = {}
        self._load()

    def _load(self):
        if not self.model_path.exists():
            logger.warning(f"Model path does not exist: {self.model_path}")
            return
        if looks_like_lfs_pointer(self.model_path):
            logger.error(
                "%s is a Git LFS pointer, not model weights (the repository was cloned or built without "
                "the LFS files). Run `git lfs pull` and restart. This model is unavailable until then.",
                self.model_path.name,
            )
            return
        logger.info(f"Loading ONNX session from {self.model_path}")
        self.session = ort.InferenceSession(
            str(self.model_path),
            providers=["CPUExecutionProvider"]
        )
        inputs = self.session.get_inputs()
        outputs = self.session.get_outputs()
        if inputs:
            self.input_name = inputs[0].name
        if outputs:
            self.output_name = outputs[0].name

        if self.config_path and self.config_path.exists():
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._read_config(data)

    def _read_config(self, data: Any) -> None:
        if isinstance(data, list):
            self.labels = {i: c for i, c in enumerate(data)}
            return
        if not isinstance(data, dict):
            return

        if "classes" in data and isinstance(data["classes"], list):
            self.labels = {i: c for i, c in enumerate(data["classes"])}
        elif "id2label" in data and isinstance(data["id2label"], dict):
            self.labels = {int(k): v for k, v in data["id2label"].items()}
        elif "names" in data:
            if isinstance(data["names"], dict):
                self.labels = {int(k): v for k, v in data["names"].items()}
            elif isinstance(data["names"], list):
                self.labels = {i: c for i, c in enumerate(data["names"])}

        temperature = data.get("temperature")
        if isinstance(temperature, (int, float)) and temperature > 0:
            self.temperature = float(temperature)
        self.calibration = {
            key: float(data[key]) for key in CALIBRATION_KEYS if isinstance(data.get(key), (int, float))
        }

        crop_pct = data.get("crop_pct")
        if isinstance(crop_pct, (int, float)) and 0 < crop_pct <= 1:
            self.crop_pct = float(crop_pct)
        interpolation = str(data.get("interpolation", "")).lower()
        if interpolation in _RESAMPLING:
            self.interpolation = interpolation

        size = data.get("input_size")
        if isinstance(size, list) and len(size) == 3 and isinstance(size[1], int):
            self.input_size = size[1]
        elif isinstance(data.get("image_size"), int):
            self.input_size = data["image_size"]

        norm = data.get("normalisation") if isinstance(data.get("normalisation"), dict) else data
        mean, std = norm.get("mean"), norm.get("std")
        if isinstance(mean, list) and isinstance(std, list) and len(mean) == 3 and len(std) == 3:
            self.mean = (float(mean[0]), float(mean[1]), float(mean[2]))
            self.std = (float(std[0]), float(std[1]), float(std[2]))

    def is_ready(self) -> bool:
        return self.session is not None

    def preprocess(self, image: Image.Image) -> np.ndarray:
        """Evaluation transform: honour EXIF rotation, resize the short side to
        size/crop_pct, centre-crop to size, then normalise with the model's mean/std."""
        image = ImageOps.exif_transpose(image).convert("RGB")
        size = self.input_size
        resize_to = int(round(size / self.crop_pct))
        w, h = image.size
        scale = resize_to / min(w, h)
        new_w, new_h = max(size, round(w * scale)), max(size, round(h * scale))
        image = image.resize((new_w, new_h), _RESAMPLING[self.interpolation])
        left, top = (new_w - size) // 2, (new_h - size) // 2
        image = image.crop((left, top, left + size, top + size))

        arr = np.asarray(image, dtype=np.float32) / 255.0
        arr = (arr - np.array(self.mean, dtype=np.float32)) / np.array(self.std, dtype=np.float32)
        arr = np.transpose(arr, (2, 0, 1))
        return np.expand_dims(arr, axis=0).astype(np.float32)

    def predict_probs(self, tensor: np.ndarray) -> np.ndarray:
        """Temperature-scaled softmax over the model's logits."""
        if self.session is None:
            raise ModelUnavailableError(f"Model {self.model_id} is not loaded.")
        logits = self.session.run([self.output_name], {self.input_name: tensor})[0][0].astype(np.float64)
        logits = logits / self.temperature
        exp = np.exp(logits - np.max(logits))
        return exp / np.sum(exp)

    def predict_probs_many(self, tensors: np.ndarray, chunk: Optional[int] = None) -> np.ndarray:
        """Temperature-scaled softmax for a batch (N,3,H,W) -> (N,classes), run in chunks so memory
        stays bounded. Falls back to one-by-one for models exported with a fixed batch size of 1."""
        if self.session is None:
            raise ModelUnavailableError(f"Model {self.model_id} is not loaded.")
        chunk = max(1, chunk or settings.EXPLAIN_BATCH_SIZE)
        parts = []
        for i in range(0, len(tensors), chunk):
            part = tensors[i:i + chunk]
            try:
                logits = self.session.run([self.output_name], {self.input_name: part})[0]
            except Exception:
                logits = np.concatenate([
                    self.session.run([self.output_name], {self.input_name: part[j:j + 1]})[0]
                    for j in range(len(part))
                ])
            parts.append(logits)
        logits = np.concatenate(parts).astype(np.float64) / self.temperature
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        return exp / exp.sum(axis=1, keepdims=True)

    def decide(self, probs: np.ndarray) -> Decision:
        """Pick the top class, abstaining when it is the model's own 'other' class or when it
        fails the calibrated thresholds shipped with the model (if any)."""
        order = np.argsort(probs)[::-1]
        top = int(order[0])
        p1 = float(probs[top])
        p2 = float(probs[order[1]]) if len(order) > 1 else 0.0
        label = self.labels.get(top, f"Class_{top}")
        if label == "other":
            return Decision(top, label, p1, True, "model_other")
        if self.calibration:
            needed = self.calibration.get(CLASS_THRESHOLD_KEYS.get(label, ""), self.calibration.get("threshold", 0.0))
            if p1 < needed:
                return Decision(top, label, p1, True, "below_threshold")
            if p1 - p2 < self.calibration.get("margin", 0.0):
                return Decision(top, label, p1, True, "ambiguous")
        return Decision(top, label, p1, False, None)


CROP_TO_PLANTVILLAGE_PREFIX = {
    "potato": ["potato"],
    "tomato": ["tomato"],
    "maize": ["corn_(maize)"],
    "corn": ["corn_(maize)"],
    "pepper": ["pepper,_bell"],
    "chili": ["pepper,_bell"],
    "bell_pepper": ["pepper,_bell"],
    "apple": ["apple"],
    "grape": ["grape"],
    "peach": ["peach"],
    "cherry": ["cherry_(including_sour)"],
    "strawberry": ["strawberry"],
    "orange": ["orange"],
    "citrus": ["orange"],
    "soybean": ["soybean"],
    "squash": ["squash"],
    "blueberry": ["blueberry"],
    "raspberry": ["raspberry"],
}

def format_condition_details(raw_name: str, selected_crop: str = "") -> Dict[str, Any]:
    """Provides human-readable English, Bengali translations, categories, and agronomic guidance."""
    if raw_name in CONDITION_MAP:
        return CONDITION_MAP[raw_name]

    if "___" in raw_name:
        crop_part, disease_part = raw_name.split("___", 1)
        crop_clean = crop_part.replace("_", " ").replace("(including sour)", "").replace("(maize)", "").replace(", bell", "").strip().title()
        disease_clean = disease_part.replace("_", " ").strip()
        is_healthy = "healthy" in disease_part.lower()

        crop_bn_map = {
            "Apple": "আপেল", "Corn": "ভুট্টা", "Grape": "আঙুর", "Peach": "পিচ",
            "Pepper": "মরিচ", "Potato": "আলু", "Tomato": "টমেটো", "Cherry": "চেরি",
            "Blueberry": "ব্লুবেরি", "Orange": "কমলা", "Raspberry": "রাস্পবেরি",
            "Soybean": "সয়াবিন", "Squash": "মিষ্টি কুমড়া", "Strawberry": "স্ট্রবেরি"
        }
        crop_bn = crop_bn_map.get(crop_clean, crop_clean)

        if is_healthy:
            name_en = f"Healthy {crop_clean} Foliage"
            name_bn = f"সুস্থ {crop_bn} পাতা"
            category = "healthy"
            guidance = [
                {"en": f"No active disease symptoms detected on {crop_clean.lower()} foliage.", "bn": f"{crop_bn} পাতায় কোনো সক্রিয় রোগের লক্ষণ নেই।"},
                {"en": "Continue routine scout monitoring and balanced irrigation.", "bn": "নিয়মিত পর্যবেক্ষণ ও পরিমিত সেচ বজায় রাখুন।"}
            ]
        else:
            name_en = f"{crop_clean} — {disease_clean}"
            disease_bn_map = {
                "Early blight": "আগাম ধসা (আর্লি ব্লাইট)",
                "Late blight": "নাবি ধসা (লেট ব্লাইট)",
                "Bacterial spot": "ব্যাকটেরিয়াজনিত পাতার দাগ",
                "Common rust": "সাধারণ মরিচা রোগ",
                "Northern Leaf Blight": "নর্দার্ন লিফ ব্লাইট (পাতা ঝলসানো)",
                "Cercospora leaf spot Gray leaf spot": "সারকোস্পোরা পাতা দাগ",
                "Apple scab": "স্ক্যাব রোগ",
                "Black rot": "কালো পচন (ব্ল্যাক রট)",
                "Cedar apple rust": "সিডার মরিচা রোগ",
                "Powdery mildew": "পাউডারি মিলডিউ",
                "Esca (Black Measles)": "এসকা (কালো মিসলস) রোগ",
                "Leaf blight (Isariopsis Leaf Spot)": "পাতা পোড়া রোগ",
                "Haunglongbing (Citrus greening)": "সাইট্রাস গ্রিনিং (HLB)",
                "Leaf Mold": "লিফ মোল্ড",
                "Septoria leaf spot": "সেপটোরিয়া পাতার দাগ",
                "Spider mites Two-spotted spider mite": "লাল মাকড় (স্পাইডার মাইট)",
                "Target Spot": "টার্গেট স্পট",
                "Tomato Yellow Leaf Curl Virus": "পাতা কোঁকড়ানো ভাইরাস (TYLCV)",
                "Tomato mosaic virus": "মোজাইক ভাইরাস",
                "Leaf scorch": "পাতা ঝলসানো রোগ"
            }
            name_bn = f"{crop_bn}-এর {disease_bn_map.get(disease_clean, disease_clean)}"

            if "virus" in disease_part.lower() or "curl" in disease_part.lower() or "mosaic" in disease_part.lower():
                category = "viral"
                guidance = [
                    {"en": "Viral disease vector control is essential. Check for whiteflies or aphids.", "bn": "ভাইরাস রোগ বাহক পোকা (সাদা মাছি বা জাবপোকা) দমনে নজর দিন।"},
                    {"en": "Rogue out and destroy severely stunted or deformed plants.", "bn": "মারাত্মক আক্রান্ত গাছ দ্রুত জমি থেকে তুলে নষ্ট করে ফেলুন।"}
                ]
            elif "bacterial" in disease_part.lower() or "haunglongbing" in disease_part.lower():
                category = "bacterial"
                guidance = [
                    {"en": "Avoid overhead watering to minimize splash transmission between leaves.", "bn": "পাতার ওপর পানি ছিটানো এড়িয়ে চলুন যাতে জীবাণু না ছড়ায়।"},
                    {"en": "Consult an authorized DAE agriculture officer before applying copper bactericide.", "bn": "অনুমোদিত কপার ব্যাকটেরিসাইড ব্যবহারের আগে স্থানীয় কৃষি কর্মকর্তার পরামর্শ নিন।"}
                ]
            elif "mite" in disease_part.lower():
                category = "pest"
                guidance = [
                    {"en": "Spider mite webbing and stippling detected. Inspect undersides of leaves.", "bn": "পাতার নিচের অংশে মাকড় ও সূক্ষ্ম জাল আছে কিনা আতশ কাচ দিয়ে পরীক্ষা করুন।"},
                    {"en": "Apply registered miticide or neem oil extract under dry conditions.", "bn": "প্রয়োজনে নিম তেলের নির্যাস বা অনুমোদিত মাকড়নাশক ব্যবহার করুন।"}
                ]
            else:
                category = "fungal"
                guidance = [
                    {"en": f"Symptoms consistent with fungal {disease_clean}. Remove heavily infected foliage.", "bn": "ছত্রাকজনিত লক্ষণ শনাক্ত হয়েছে। মারাত্মক আক্রান্ত পাতা অপসারণ করুন।"},
                    {"en": "Seek advice from your Upazila Agriculture Officer (UAO) for recommended fungicide.", "bn": "উপযুক্ত ছত্রাকনাশকের মাত্রা ও স্প্রে বিধির জন্য উপজেলা কৃষি অফিসে যোগাযোগ করুন।"}
                ]

        return {
            "id": f"cond_{raw_name.replace('___', '_').replace(' ', '_').lower()}",
            "name": {"en": name_en, "bn": name_bn},
            "category": category,
            "crop": crop_clean.lower(),
            "guidance": guidance
        }

    return {
        "id": f"cond_{raw_name.lower().replace(' ', '_')}",
        "name": {"en": raw_name, "bn": f"{raw_name} (সম্ভাব্য)"},
        "category": "fungal",
        "crop": selected_crop or "any",
        "guidance": [
            {"en": f"Symptoms match {raw_name}. Monitor leaf progression daily.", "bn": f"লক্ষণগুলো {raw_name}-এর সাথে মিলেছে। প্রতিদিন পাতা পর্যবেক্ষণ করুন।"},
            {"en": "Confirm with local DAE agriculture officer before applying treatments.", "bn": "কোনো কীটনাশক ব্যবহারের আগে স্থানীয় কৃষি কর্মকর্তার পরামর্শ নিন।"}
        ]
    }


class ModelUnavailableError(RuntimeError):
    """Raised when the model mapped to a crop cannot run (missing or failed to load)."""


class UnsupportedCropError(ValueError):
    """Raised when no model exists for a crop and an explanation was requested."""


GENERAL_CROP_KEYS = ("general", "any")
ABSTAIN_REASONS = {"model_other", "below_threshold", "ambiguous", "low_score"}
CROP_NAMES: Dict[str, Dict[str, str]] = {
    "rice": {"en": "Rice", "bn": "ধান"},
    "potato": {"en": "Potato", "bn": "আলু"},
    "jute": {"en": "Jute", "bn": "পাট"},
    "wheat": {"en": "Wheat", "bn": "গম"},
    "maize": {"en": "Maize", "bn": "ভুট্টা"},
    "mustard": {"en": "Mustard", "bn": "সরিষা"},
    "tomato": {"en": "Tomato", "bn": "টমেটো"},
    "tea": {"en": "Tea", "bn": "চা"},
}
MODEL_META: Dict[str, Dict[str, str]] = {
    "plantvillage_efficientnetv2": {
        "license": "MIT",
        "dataset": "PlantVillage Benchmark Dataset (54,306 images across 38 classes, 14 crops)",
    },
    "rice_mobilenetv3": {
        "license": "CC-BY 4.0",
        "dataset": "Paddy Doctor Rice Disease Research Benchmark",
    },
}
DEFAULT_ACTIVE_MODELS: Dict[str, str] = {
    "rice": "rice_mobilenetv3",
    "potato": "plantvillage_efficientnetv2",
    "tomato": "plantvillage_efficientnetv2",
    "maize": "plantvillage_efficientnetv2",
    "corn": "plantvillage_efficientnetv2",
    "apple": "plantvillage_efficientnetv2",
    "grape": "plantvillage_efficientnetv2",
    "pepper": "plantvillage_efficientnetv2",
    "chili": "plantvillage_efficientnetv2",
    "general": "plantvillage_efficientnetv2",
}


class InferenceEngine:
    def __init__(self):
        self.models: Dict[str, ModelSession] = {}
        self.active_models: Dict[str, str] = dict(DEFAULT_ACTIVE_MODELS)
        self._initialize_default_models()

    def _initialize_default_models(self):
        # 1. Pretrained EfficientNetV2-S PlantVillage (38 classes)
        eff_path = settings.MODELS_DIR / "efficientnet_v2_s_best.onnx"
        eff_cfg = settings.MODELS_DIR / "classes.json"
        if eff_path.exists():
            self.models["plantvillage_efficientnetv2"] = ModelSession(
                "plantvillage_efficientnetv2", eff_path, eff_cfg
            )
            logger.info("Registered plantvillage_efficientnetv2 (38 classes, EfficientNetV2-S)")

        # 2. Rice leaf MobileNetV3 (Paddy Doctor / Bangladesh), with its calibration file
        rice_path = settings.MODELS_DIR / "rice_mobilenetv3.onnx"
        rice_cfg = settings.MODELS_DIR / "rice_labels.json"
        if rice_path.exists():
            self.models["rice_mobilenetv3"] = ModelSession("rice_mobilenetv3", rice_path, rice_cfg)
            logger.info("Registered rice_mobilenetv3")

        # 3. Baseline PlantVillage MobileNetV2
        pv_path = settings.MODELS_DIR / "mobilenetv2_plantvillage.onnx"
        pv_cfg = settings.MODELS_DIR / "config.json"
        if pv_path.exists():
            self.models["plantvillage_mobilenetv2"] = ModelSession(
                "plantvillage_mobilenetv2", pv_path, pv_cfg
            )

    # ------------------------------------------------------------------ registry
    def register_model_from_files(
        self,
        model_id: str,
        model_path: Path,
        config_path: Optional[Path] = None,
        classes: Optional[List[str]] = None
    ) -> ModelSession:
        """Dynamically load and register a newly uploaded ONNX model."""
        session = ModelSession(model_id, model_path, config_path)
        if not session.is_ready():
            raise ValueError(f"Failed to initialize ONNX runtime session for {model_id}")

        if not session.labels and classes:
            session.labels = {i: c for i, c in enumerate(classes)}

        self.models[model_id] = session
        logger.info(f"Dynamically registered model: {model_id} with {len(session.labels)} classes.")
        return session

    def remove_model(self, model_id: str) -> bool:
        """Remove a model and restore each affected crop to its default model, or unmap it
        when the default is unavailable (so the crop reports 'no model' instead of silently
        using a model trained for different crops)."""
        if model_id not in self.models:
            return False
        del self.models[model_id]
        for crop, mapped in list(self.active_models.items()):
            if mapped != model_id:
                continue
            default = DEFAULT_ACTIVE_MODELS.get(crop)
            default_session = self.models.get(default) if default else None
            if default and default != model_id and default_session and default_session.is_ready():
                self.active_models[crop] = default
            else:
                del self.active_models[crop]
        logger.info(f"Model {model_id} removed from inference engine.")
        return True

    def model_for_crop(self, crop: str) -> Tuple[Optional[str], Optional[ModelSession]]:
        model_id = self.active_models.get(crop.strip().lower())
        session = self.models.get(model_id) if model_id else None
        if session is not None and session.is_ready():
            return model_id, session
        return model_id, None

    def supports_crop(self, crop: str) -> bool:
        return self.model_for_crop(crop)[1] is not None

    def classes_for_crop(self, crop: str) -> List[LocalizedText]:
        """Conditions the active model can actually report for this crop."""
        model_id, session = self.model_for_crop(crop)
        if session is None:
            return []
        names = list(session.labels.values())
        if model_id == "plantvillage_efficientnetv2":
            prefixes = CROP_TO_PLANTVILLAGE_PREFIX.get(crop.strip().lower())
            if prefixes:
                names = [n for n in names if any(n.lower().startswith(p) for p in prefixes)]
        out: List[LocalizedText] = []
        for name in names:
            if name == "other":
                continue
            out.append(to_localized_text(format_condition_details(name, crop)["name"]))
        return out

    # ------------------------------------------------------------------ inference
    def test_model(self, model_id: str, image_bytes: bytes) -> Dict[str, Any]:
        """Run one model directly (no crop routing) and report latency and top-5 classes."""
        session = self.models.get(model_id)
        if not session or not session.is_ready():
            raise ValueError(f"Model {model_id} is not loaded or ready.")

        t0 = time.perf_counter()
        with Image.open(io.BytesIO(image_bytes)) as image:
            tensor = session.preprocess(image)
        probs = session.predict_probs(tensor)

        top_indices = np.argsort(probs)[::-1][:min(5, len(probs))]
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        top_class_idx = int(top_indices[0])
        return {
            "modelId": model_id,
            "latencyMs": latency_ms,
            "topClass": session.labels.get(top_class_idx, f"Class_{top_class_idx}"),
            "confidence": round(float(probs[top_class_idx]), 4),
            "topPredictions": [
                {
                    "className": session.labels.get(int(idx), f"Class_{idx}"),
                    "probability": round(float(probs[int(idx)]), 4),
                }
                for idx in top_indices
            ],
        }

    def explain(self, image: Image.Image, crop: str, grid: int = 8, window_cells: int = 2) -> ExplainOut:
        """Occlusion sensitivity: slide a mean-coloured square over the photo and measure how much
        the model's score for the class drops. Cells whose cover hurts the score most are where
        the model found its evidence. It needs only forward passes, so it works with ONNX Runtime
        (Grad-CAM would need gradients). It explains the model, not the plant: a bright cell means
        "the model relied on this", not "the disease is here"."""
        crop_lower = crop.strip().lower()
        key = "general" if crop_lower in GENERAL_CROP_KEYS else crop_lower
        model_id, session = self.model_for_crop(key)
        if session is None and key not in self.active_models:
            raise UnsupportedCropError(crop)
        if session is None or model_id is None:
            raise ModelUnavailableError(f"The AI model for '{crop}' is not loaded on this server.")

        tensor = session.preprocess(image)  # (1,3,S,S), already the model's own crop
        probs = session.predict_probs(tensor)
        interp = self._interpret(session, model_id, crop, probs)
        # Explain the class that was shown. When no condition was reported, explain the closest
        # candidate and say so (the UI labels it "not a diagnosis").
        if interp.unclassified and interp.candidates:
            target = interp.candidates[0]
        else:
            target = interp.top_idx
        base = float(probs[target])

        size = session.input_size
        cell = size // grid
        window = cell * window_cells
        offsets = list(range(0, size - window + 1, cell))
        positions = [(r, c) for r in offsets for c in offsets]
        batch = np.repeat(tensor, len(positions), axis=0)
        for k, (r, c) in enumerate(positions):
            batch[k, :, r:r + window, c:c + window] = 0.0  # 0 after normalisation = the dataset's mean colour
        drops = base - session.predict_probs_many(batch)[:, target]

        heat = np.zeros((grid, grid))
        hits = np.zeros((grid, grid))
        for (r, c), drop in zip(positions, drops):
            gr, gc = r // cell, c // cell
            heat[gr:gr + window_cells, gc:gc + window_cells] += drop
            hits[gr:gr + window_cells, gc:gc + window_cells] += 1
        heat = np.clip(heat / np.maximum(hits, 1), 0.0, None)
        peak = float(heat.max())
        # Normalise for display; a tiny peak means no region mattered much (diffuse evidence).
        normalised = heat / peak if peak > 1e-9 else heat
        diffuse = peak < 0.05

        info = format_condition_details(session.labels.get(target, f"Class_{target}"), crop)
        return ExplainOut(
            crop=crop,
            modelId=model_id,
            target=CropConditionSchema(
                id=info["id"], name=to_localized_text(info["name"]), category=info["category"]
            ),
            targetScore=round(base, 3),
            abstained=interp.unclassified,
            method="occlusion",
            gridSize=grid,
            grid=[[round(float(v), 3) for v in row] for row in normalised],
            peakDrop=round(peak, 3),
            diffuse=diffuse,
            cropFraction=session.crop_pct,
        )

    def _unsupported_result(self, crop: str) -> CropAnalysisResultOut:
        names = CROP_NAMES.get(crop.strip().lower(), {"en": crop.title(), "bn": crop})
        return CropAnalysisResultOut(
            id=f"scan_{uuid.uuid4().hex}",
            crop=crop,
            condition=CropConditionSchema(
                id="crop_unsupported",
                name=LocalizedText(
                    en=f"No AI model for {names['en']} yet",
                    bn=f"{names['bn']}-এর জন্য এখনো AI মডেল নেই",
                ),
                category="unknown",
            ),
            sampleConfidence=0.0,
            alternatives=[],
            severity="unknown",
            guidance=[
                LocalizedText(
                    en="Ankur has no disease model for this crop yet, so no diagnosis is shown.",
                    bn="এই ফসলের জন্য অঙ্কুরের এখনো কোনো রোগ শনাক্তকরণ মডেল নেই, তাই কোনো ফলাফল দেখানো হচ্ছে না।",
                ),
                LocalizedText(
                    en="Show the affected leaf to your Sub-Assistant Agriculture Officer or call the Krishi Call Center on 16123.",
                    bn="আক্রান্ত পাতা উপসহকারী কৃষি কর্মকর্তাকে দেখান অথবা কৃষি কল সেন্টারে ১৬১২৩ নম্বরে ফোন করুন।",
                ),
            ],
            supportedClasses=[],
            model=ModelMetadataOut(name="none", version="-", mode="api"),
            analyzedAt=datetime.now(timezone.utc).isoformat(),
            isDemo=False,
            safetyNotice=(
                f"No model is available for {names['en']}. Nothing was inferred from your photo. "
                "Consult an authorized Department of Agricultural Extension (DAE) officer."
            ),
            lowConfidence=True,
            lowConfidenceReason="unsupported_crop",
        )

    def _interpret(
        self, session: "ModelSession", model_id: str, crop: str, probs: np.ndarray
    ) -> "Interpretation":
        """Decide what a probability vector means for the selected crop: the leading class, the
        ranked candidates, and why (if at all) the result is low-confidence. Shared by `predict`
        and `explain` so the heatmap always describes the same decision the farmer was shown."""
        crop_lower = crop.strip().lower()

        def label_of(idx: int) -> str:
            return session.labels.get(int(idx), f"Class_{idx}")

        reason: Optional[str] = None
        mismatch_note = ""
        top_idx: int
        candidates: List[int]  # ranked, named (non-"other") classes for alternatives

        if model_id == "plantvillage_efficientnetv2":
            prefixes = CROP_TO_PLANTVILLAGE_PREFIX.get(crop_lower)
            global_order = [int(i) for i in np.argsort(probs)[::-1]]
            if prefixes:
                crop_indices = [
                    i for i, name in session.labels.items()
                    if any(name.lower().startswith(p) for p in prefixes)
                ]
                in_crop = sorted(crop_indices, key=lambda i: probs[i], reverse=True)
                global_top = global_order[0]
                if global_top in crop_indices:
                    top_idx, candidates = global_top, in_crop
                elif float(probs[global_top]) >= 0.60:
                    reason = "crop_mismatch"
                    top_idx, candidates = global_top, global_order
                    clean = format_condition_details(label_of(global_top))["name"]["en"]
                    mismatch_note = (
                        f"Symptoms strongly match {clean} ({round(float(probs[global_top]) * 100, 1)}%), "
                        f"which is a different crop species from the selected {crop.title()}."
                    )
                else:
                    top_idx, candidates = in_crop[0], in_crop
            else:
                top_idx, candidates = global_order[0], global_order
        else:
            decision = session.decide(probs)
            top_idx = decision.index
            reason = decision.reason
            candidates = [int(i) for i in np.argsort(probs)[::-1] if label_of(int(i)) != "other"]

        top_prob = float(probs[top_idx])
        if reason is None and top_prob < settings.LOW_CONFIDENCE_THRESHOLD:
            reason = "low_score"

        return Interpretation(top_idx=top_idx, candidates=candidates, reason=reason, mismatch_note=mismatch_note)

    def predict(self, image_path: Path, crop: str) -> CropAnalysisResultOut:
        crop_lower = crop.strip().lower()
        if crop_lower in GENERAL_CROP_KEYS:
            model_id, session = self.model_for_crop("general")
        else:
            model_id, session = self.model_for_crop(crop_lower)
            if session is None and crop_lower not in self.active_models:
                return self._unsupported_result(crop)
        if session is None or model_id is None:
            raise ModelUnavailableError(f"The AI model for '{crop}' is not loaded on this server.")

        with Image.open(image_path) as img:
            probs = session.predict_probs(session.preprocess(img))

        def label_of(idx: int) -> str:
            return session.labels.get(int(idx), f"Class_{idx}")

        interp = self._interpret(session, model_id, crop, probs)
        top_idx, candidates, reason = interp.top_idx, interp.candidates, interp.reason
        mismatch_note = interp.mismatch_note
        top_prob = float(probs[top_idx])
        unclassified = interp.unclassified
        ranked = [i for i in candidates if i != top_idx] if not unclassified else list(candidates)
        alt_indices = ranked[:2]

        if unclassified:
            # Do not name a condition the model is not sure about; show the closest
            # candidates as alternatives and report the best candidate's score.
            cond_info = CONDITION_MAP["other"]
            reported_prob = float(probs[candidates[0]]) if candidates else top_prob
        else:
            cond_info = format_condition_details(label_of(top_idx), crop)
            reported_prob = top_prob

        alternatives = []
        for alt_idx in alt_indices:
            alt_info = format_condition_details(label_of(alt_idx), crop)
            alternatives.append(AlternativePrediction(
                condition=CropConditionSchema(
                    id=alt_info["id"],
                    name=to_localized_text(alt_info.get("name", label_of(alt_idx))),
                    category=alt_info["category"],
                ),
                sampleConfidence=round(float(probs[int(alt_idx)]), 3),
            ))

        if reason == "crop_mismatch":
            safety = (
                f"Notice: {mismatch_note} Please verify leaf identity before applying treatments. "
                "Not an agronomic prescription. Always consult an authorized Department of Agricultural Extension (DAE) officer."
            )
        elif unclassified:
            safety = (
                "The model could not match this photo to a known condition with enough certainty, so no "
                "diagnosis is shown. Retake a close, well-lit photo of a single leaf. Not an agronomic "
                "prescription; consult an authorized Department of Agricultural Extension (DAE) officer."
            )
        else:
            safety = (
                "Model inference result generated using a self-hosted pretrained convolutional neural network. "
                "Not an agronomic or chemical prescription. Always consult an authorized Department of Agricultural "
                "Extension (DAE) officer before applying pesticides or fertilizers."
            )

        meta = MODEL_META.get(model_id, {"license": "Open Source", "dataset": "Agricultural Field Research Benchmark"})
        category = cond_info["category"]
        if unclassified:
            severity = "unknown"
        elif category == "healthy":
            severity = "none"
        else:
            severity = "moderate" if top_prob > 0.70 else "mild"

        return CropAnalysisResultOut(
            id=f"scan_{uuid.uuid4().hex}",
            crop=crop,
            condition=CropConditionSchema(
                id=cond_info["id"],
                name=to_localized_text(cond_info.get("name", label_of(top_idx))),
                category=category,
            ),
            sampleConfidence=round(reported_prob, 3),
            alternatives=alternatives,
            severity=severity,
            guidance=[to_localized_text(g) for g in cond_info.get("guidance", [])],
            supportedClasses=self.classes_for_crop(crop_lower if crop_lower not in GENERAL_CROP_KEYS else "general"),
            model=ModelMetadataOut(
                name=model_id,
                version="1.0.0-onnx",
                mode="api",
                license=meta["license"],
                dataset=meta["dataset"],
            ),
            analyzedAt=datetime.now(timezone.utc).isoformat(),
            isDemo=False,
            safetyNotice=safety,
            lowConfidence=reason is not None,
            lowConfidenceReason=reason,
        )


# Global engine singleton
inference_engine = InferenceEngine()
