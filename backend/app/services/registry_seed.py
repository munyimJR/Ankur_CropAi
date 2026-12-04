"""Seed data for the model registry (single source; used at startup and by the models router)."""
import json
import logging

from sqlalchemy.orm import Session

from app.config import settings
from app.models.model_registry import RegisteredModel

logger = logging.getLogger(__name__)

CORE_MODEL_IDS = ("rice_mobilenetv3", "plantvillage_mobilenetv2", "plantvillage_efficientnetv2")


def _efficientnet_classes() -> list:
    classes_path = settings.MODELS_DIR / "classes.json"
    if not classes_path.exists():
        return []
    with open(classes_path, "r", encoding="utf-8") as f:
        return json.load(f).get("classes", [])


def seed_default_models(db: Session) -> None:
    """Insert any missing baseline models. Existing rows are left untouched."""
    existing = {row.id for row in db.query(RegisteredModel.id).all()}

    if "rice_mobilenetv3" not in existing:
        db.add(RegisteredModel(
            id="rice_mobilenetv3",
            name="Paddy Doctor Rice Disease Classifier (MobileNetV3)",
            version="1.0.0-onnx",
            crop_type="rice",
            framework="onnx",
            artifact_path="rice_mobilenetv3.onnx",
            input_shape="1, 3, 224, 224",
            supported_classes_json=json.dumps(["bacterial_leaf_blight", "blast", "healthy", "other"]),
            provenance_json=json.dumps({
                "sourceRepository": "Hugging Face (Raiyan465/kom-bish-rice-leaf)",
                "license": "CC-BY 4.0",
                "baseArchitecture": "MobileNetV3-Large-100",
                "trainingDataset": "Paddy Doctor (Kaggle paddy-disease-classification) + Mendeley Rice Leaf Datasets",
                "supportedCrops": ["rice"],
                "supportedDiseases": ["Bacterial leaf blight", "Leaf blast", "Healthy foliage", "Unclassified"],
                "limitations": (
                    "Recognises two diseases only (bacterial leaf blight, leaf blast). Trained on individual "
                    "leaf scans; field photos with heavy background foliage need a close-up crop. Predictions "
                    "below the calibrated confidence thresholds are reported as unclassified."
                ),
            }),
            is_active=True,
        ))

    if "plantvillage_efficientnetv2" not in existing:
        db.add(RegisteredModel(
            id="plantvillage_efficientnetv2",
            name="Crop Disease Classifier (EfficientNetV2-S — 38 Classes)",
            version="1.0.0-onnx",
            crop_type="multi (14 crop species: potato, tomato, maize, apple, grape, pepper, etc.)",
            framework="onnx",
            artifact_path="efficientnet_v2_s_best.onnx",
            input_shape="1, 3, 224, 224",
            supported_classes_json=json.dumps(_efficientnet_classes()),
            provenance_json=json.dumps({
                "sourceRepository": "Hugging Face (BiernyVR/crop-disease-classifier)",
                "sourceUrl": "https://huggingface.co/BiernyVR/crop-disease-classifier",
                "license": "MIT",
                "baseArchitecture": "EfficientNetV2-S (21.5M parameters)",
                "trainingDataset": "PlantVillage Benchmark Dataset (54,306 images across 38 disease & healthy categories spanning 14 crops)",
                "validationAccuracy": "99.89%",
                "macroF1": "~0.999",
                "supportedCrops": ["apple", "blueberry", "cherry", "corn", "grape", "orange", "peach", "pepper", "potato", "raspberry", "soybean", "squash", "strawberry", "tomato"],
                "supportedDiseases": [
                    "Apple Scab", "Black Rot", "Cedar Apple Rust", "Powdery Mildew",
                    "Cercospora / Gray Leaf Spot", "Common Rust", "Northern Leaf Blight",
                    "Esca (Black Measles)", "Isariopsis Leaf Spot", "Huanglongbing (Citrus Greening)",
                    "Bacterial Spot", "Early Blight", "Late Blight", "Leaf Mold",
                    "Septoria Leaf Spot", "Spider Mites", "Target Spot",
                    "Tomato Yellow Leaf Curl Virus (TYLCV)", "Tomato Mosaic Virus", "Leaf Scorch",
                ],
                "limitations": (
                    "The 99.89% figure is accuracy on the PlantVillage validation split (single leaves, "
                    "controlled backgrounds). Accuracy on real Bangladeshi field photos is lower and has "
                    "not been measured."
                ),
            }),
            is_active=True,
        ))

    if "plantvillage_mobilenetv2" not in existing:
        db.add(RegisteredModel(
            id="plantvillage_mobilenetv2",
            name="PlantVillage Multi-Crop Disease Classifier (MobileNetV2)",
            version="1.0.0-onnx",
            crop_type="multi",
            framework="onnx",
            artifact_path="mobilenetv2_plantvillage.onnx",
            input_shape="1, 3, 224, 224",
            supported_classes_json=json.dumps([
                "Potato with Early Blight", "Potato with Late Blight", "Healthy Potato Plant",
                "Tomato with Early Blight", "Tomato with Late Blight", "Tomato Yellow Leaf Curl Virus", "Healthy Tomato Plant",
                "Corn (Maize) with Common Rust", "Healthy Corn (Maize) Plant",
            ]),
            provenance_json=json.dumps({
                "sourceRepository": "Hugging Face (onnx-community/mobilenet_v2_1.0_224-plant-disease-identification-ONNX)",
                "license": "Apache-2.0",
                "baseArchitecture": "MobileNetV2-1.0-224 (INT8 Quantized)",
                "trainingDataset": "PlantVillage Benchmark Dataset (38 classes, 54,306 images)",
                "supportedCrops": ["potato", "tomato", "maize", "pepper", "apple", "grape"],
                "supportedDiseases": ["Early blight", "Late blight", "Leaf curl virus", "Common rust", "Bacterial spot"],
                "limitations": "PlantVillage benchmark photos were taken under controlled lab lighting. May be sensitive to bright tropical sunlight.",
            }),
            is_active=False,
        ))

    db.commit()
