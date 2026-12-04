import json
import logging
import os
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.model_registry import RegisteredModel
from app.models.user import User
from app.ratelimit import scan_limiter
from app.schemas.model_info import (
    ModelsRegistryResponse,
    ModelTestResultOut,
    RegisteredModelOut,
    TopPrediction,
)
from app.schemas.observation import LocalizedText
from app.security import get_current_admin
from app.services.inference_service import CONDITION_MAP, inference_engine
from app.services.registry_seed import CORE_MODEL_IDS, seed_default_models
from app.services.uploads import validate_image_bytes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/models", tags=["Model Registry & Provenance"])

_CROP_KEY = re.compile(r"^[a-z][a-z_]{1,31}$")
_READ_CHUNK = 1024 * 1024
_MAX_LABELS_BYTES = 1024 * 1024


def _bn_name(class_name: str) -> str:
    return CONDITION_MAP.get(class_name, {}).get("name", {}).get("bn", class_name)


def _to_out(m: RegisteredModel) -> RegisteredModelOut:
    try:
        classes = json.loads(str(m.supported_classes_json))
    except Exception:
        classes = []
    try:
        prov = json.loads(str(m.provenance_json))
    except Exception:
        prov = {}

    return RegisteredModelOut(
        id=str(m.id),
        name=str(m.name),
        version=str(m.version),
        cropType=str(m.crop_type),
        framework=str(m.framework),
        inputShape=str(m.input_shape),
        supportedClasses=[LocalizedText(en=c, bn=_bn_name(c)) for c in classes],
        provenance=prov,
        isActive=bool(m.is_active),
        createdAt=m.created_at.isoformat() if hasattr(m.created_at, "isoformat") else str(m.created_at),
        activeForCrops=[crop for crop, active_id in inference_engine.active_models.items() if active_id == str(m.id)],
    )


async def _read_limited(upload: UploadFile, limit: int, what: str) -> bytes:
    """Read an upload in chunks and stop as soon as it exceeds `limit`."""
    chunks: List[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"{what} exceeds the {limit // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("", response_model=ModelsRegistryResponse)
def list_registered_models(db: Session = Depends(get_db)):
    """List all registered models, their classes, provenance, and active crop mappings."""
    db_models = db.query(RegisteredModel).order_by(RegisteredModel.created_at.desc()).all()
    if not db_models:
        seed_default_models(db)
        db_models = db.query(RegisteredModel).order_by(RegisteredModel.created_at.desc()).all()
    return ModelsRegistryResponse(
        models=[_to_out(m) for m in db_models],
        activeMappings=inference_engine.active_models,
    )


@router.get("/{model_id}", response_model=RegisteredModelOut)
def get_model_details(model_id: str, db: Session = Depends(get_db)):
    m = db.query(RegisteredModel).filter(RegisteredModel.id == model_id).first()
    if not m:
        seed_default_models(db)
        m = db.query(RegisteredModel).filter(RegisteredModel.id == model_id).first()
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found in registry")
    return _to_out(m)


@router.post("/upload", response_model=RegisteredModelOut, status_code=status.HTTP_201_CREATED)
async def upload_model(
    model_file: UploadFile = File(...),
    labels_file: Optional[UploadFile] = File(None),
    model_id: str = Form(..., max_length=64),
    name: str = Form(..., max_length=120),
    version: str = Form("1.0.0-onnx", max_length=32),
    crop_type: str = Form("rice", max_length=32),
    classes_text: Optional[str] = Form(None, max_length=4000),
    license: Optional[str] = Form("Open Source / CC-BY 4.0", max_length=120),
    dataset: Optional[str] = Form("Custom Bangladesh Field Dataset", max_length=200),
    set_active: bool = Form(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Admin endpoint: upload an ONNX model plus labels and register it without a restart."""
    clean_id = re.sub(r"[^a-zA-Z0-9_]", "_", model_id.strip().lower())
    if not clean_id.strip("_"):
        raise HTTPException(status_code=400, detail="Invalid model ID format.")
    if clean_id in CORE_MODEL_IDS:
        raise HTTPException(status_code=400, detail="Core baseline models cannot be overwritten.")
    crop_key = crop_type.strip().lower()
    if not _CROP_KEY.match(crop_key):
        raise HTTPException(status_code=400, detail="Invalid crop type.")
    if not model_file.filename or not model_file.filename.lower().endswith(".onnx"):
        raise HTTPException(status_code=400, detail="Invalid model format. Only ONNX (.onnx) is supported.")

    content = await _read_limited(model_file, settings.MAX_MODEL_UPLOAD_BYTES, "Model file")
    if len(content) < 1000:
        raise HTTPException(status_code=400, detail="Uploaded model file is too small or empty.")

    # Parse labels before touching disk.
    classes_list: List[str] = []
    labels_bytes: Optional[bytes] = None
    if labels_file and labels_file.filename:
        labels_bytes = await _read_limited(labels_file, _MAX_LABELS_BYTES, "Labels file")
        try:
            cfg_data = json.loads(labels_bytes.decode("utf-8"))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Failed to parse labels JSON: {e}")
        if isinstance(cfg_data, dict) and "classes" in cfg_data:
            classes_list = [str(c) for c in cfg_data["classes"]]
        elif isinstance(cfg_data, dict) and "id2label" in cfg_data:
            classes_list = [str(v) for v in cfg_data["id2label"].values()]
        elif isinstance(cfg_data, list):
            classes_list = [str(c) for c in cfg_data]
    elif classes_text and classes_text.strip():
        classes_list = [item.strip() for item in re.split(r"[,;\n\r]+", classes_text) if item.strip()]
    else:
        classes_list = ["disease_symptom_1", "healthy"]

    target_onnx = settings.MODELS_DIR / f"{clean_id}.onnx"
    target_cfg = settings.MODELS_DIR / f"{clean_id}_labels.json"
    staged_onnx = settings.MODELS_DIR / f"{clean_id}.onnx.uploading"
    staged_cfg = settings.MODELS_DIR / f"{clean_id}_labels.json.uploading"

    # Stage both files, prove ONNX Runtime can load them, and only then replace any existing
    # model, so a bad upload never destroys a working one.
    try:
        staged_onnx.write_bytes(content)
        if labels_bytes is not None:
            staged_cfg.write_bytes(labels_bytes)
        else:
            staged_cfg.write_text(json.dumps({"classes": classes_list, "model": clean_id}, indent=2), encoding="utf-8")
        session = inference_engine.register_model_from_files(
            model_id=clean_id, model_path=staged_onnx, config_path=staged_cfg, classes=classes_list
        )
        os.replace(staged_onnx, target_onnx)
        os.replace(staged_cfg, target_cfg)
        session.model_path, session.config_path = target_onnx, target_cfg
    except Exception as e:
        staged_onnx.unlink(missing_ok=True)
        staged_cfg.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail=f"Uploaded ONNX model could not be initialized by ONNX Runtime: {e}",
        )

    if set_active:
        inference_engine.active_models[crop_key] = clean_id

    prov_dict = {
        "sourceRepository": "Uploaded via Ankur Admin Model Panel",
        "license": license or "Open Source / CC-BY 4.0",
        "baseArchitecture": "Custom Convolutional Neural Network (ONNX)",
        "trainingDataset": dataset or "Custom Bangladesh Field Research Dataset",
        "supportedCrops": [crop_key],
        "supportedDiseases": classes_list,
        "limitations": "Ensure daylight close-up scan of individual leaves.",
    }

    db_model = db.query(RegisteredModel).filter(RegisteredModel.id == clean_id).first()
    if not db_model:
        db_model = RegisteredModel(id=clean_id)
        db.add(db_model)

    db_model.name = name
    db_model.version = version
    db_model.crop_type = crop_key
    db_model.framework = "onnx"
    db_model.artifact_path = f"{clean_id}.onnx"
    db_model.input_shape = "1, 3, 224, 224"
    db_model.supported_classes_json = json.dumps(classes_list)
    db_model.provenance_json = json.dumps(prov_dict)
    db_model.is_active = True
    db.commit()
    db.refresh(db_model)
    return _to_out(db_model)


@router.post("/{model_id}/activate")
def activate_model(
    model_id: str,
    crop: str = "rice",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Activate a registered model for a specific crop (Admin only)."""
    crop_key = crop.strip().lower()
    if not _CROP_KEY.match(crop_key):
        raise HTTPException(status_code=400, detail="Invalid crop name.")

    m = db.query(RegisteredModel).filter(RegisteredModel.id == model_id).first()
    if not m:
        seed_default_models(db)
        m = db.query(RegisteredModel).filter(RegisteredModel.id == model_id).first()
    if not m:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not registered in database")

    if model_id not in inference_engine.models:
        model_path = settings.MODELS_DIR / str(m.artifact_path)
        cfg_path = settings.MODELS_DIR / f"{model_id}_labels.json"
        if not model_path.exists():
            raise HTTPException(status_code=400, detail="Model binary file missing from storage.")
        try:
            inference_engine.register_model_from_files(model_id, model_path, cfg_path if cfg_path.exists() else None)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Model could not be loaded: {e}")

    inference_engine.active_models[crop_key] = model_id
    m.is_active = True
    db.commit()

    return {
        "status": "success",
        "message": f"Model '{model_id}' activated for crop '{crop_key}'.",
        "activeMappings": inference_engine.active_models,
    }


@router.post("/{model_id}/test", response_model=ModelTestResultOut, dependencies=[Depends(scan_limiter)])
def test_model_inference(model_id: str, file: UploadFile = File(...)):
    """Run a test leaf image through one specific model (public, size-limited, rate-limited)."""
    if model_id not in inference_engine.models:
        raise HTTPException(status_code=404, detail="Model not found or not loaded in engine.")

    data = file.file.read(settings.MAX_IMAGE_SIZE_BYTES + 1)
    validated = validate_image_bytes(data, file.content_type)
    try:
        res = inference_engine.test_model(model_id, validated.data)
    except Exception as e:
        logger.warning("Model test failed for %s: %s", model_id, e)
        raise HTTPException(status_code=400, detail="Inference failed for this image.")
    return ModelTestResultOut(
        modelId=res["modelId"],
        latencyMs=res["latencyMs"],
        topClass=res["topClass"],
        confidence=res["confidence"],
        topPredictions=[TopPrediction(**p) for p in res["topPredictions"]],
    )


@router.delete("/{model_id}")
def delete_model(
    model_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_admin),
):
    """Remove a custom model from storage, memory, and database (Admin only)."""
    if model_id in CORE_MODEL_IDS:
        raise HTTPException(status_code=400, detail="Cannot delete core baseline models.")
    m = db.query(RegisteredModel).filter(RegisteredModel.id == model_id).first()
    if m is None and model_id not in inference_engine.models:
        raise HTTPException(status_code=404, detail="Model not found.")

    inference_engine.remove_model(model_id)

    safe_id = re.sub(r"[^a-zA-Z0-9_]", "_", model_id)
    (settings.MODELS_DIR / f"{safe_id}.onnx").unlink(missing_ok=True)
    (settings.MODELS_DIR / f"{safe_id}_labels.json").unlink(missing_ok=True)

    if m:
        db.delete(m)
        db.commit()

    return {
        "status": "success",
        "message": f"Model '{model_id}' deleted successfully.",
        "activeMappings": inference_engine.active_models,
    }
