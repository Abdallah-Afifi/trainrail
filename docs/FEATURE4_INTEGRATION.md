# Feature 4: Environment Abstraction Layer - Integration Guide

## Overview

Feature 4 (Environment Abstraction Layer) has been successfully integrated into the Trainrail pipeline. It provides hardware-agnostic environment management with intelligent recommendations and drift detection.

## Components Integrated

### 1. **Models** (`apps/api/trainrail_api/models/`)

- `EnvironmentPreset` - SQLModel for hardware tier configurations
  - Location: `models/environment_preset.py`
  - 17 fields including framework versions, CUDA specs, RAM/VRAM requirements
  - Exported in `models/__init__.py`

### 2. **Services** (`apps/api/trainrail_api/services/`)

- `environment_recommender.py` - Recommendation engine and drift detection (~500 lines)
  - `recommend_environment()` - Ranks presets by fit score with VRAM requirements
  - `analyze_profile_drift()` - Detects success rate degradation over 7-day window
  - `list_environment_presets()` - Query helper with optional filtering
  - `_calculate_required_vram()` - Computes VRAM with strategy and recipe multipliers
  - `_get_min_hardware_tier()` - Maps model family to minimum required tier
  - `_diagnose_drift_cause()` - Heuristic failure pattern analysis
  - `_suggest_drift_remediation()` - Generates remediation steps

### 3. **Schemas** (`apps/api/trainrail_api/schemas/`)

- Extended `environments.py` with 5 new Pydantic models:
  - `EnvironmentPresetResponse` - Preset listing response
  - `EnvironmentRecommendationRequest` - Recommendation request payload
  - `EnvironmentRecommendationResponse` - Recommendation results
  - `ProfileDriftAnalysisResponse` - Drift analysis results
  - Related helper models for structured responses

### 4. **Routers** (`apps/api/trainrail_api/routers/`)

- Extended `environments.py` with 3 new endpoints:
  - `GET /environments/presets` - List presets with optional tier filtering
  - `POST /environments/recommend` - Get ranked recommendations
  - `GET /environments/profiles/{profile_id}/drift-analysis` - Analyze performance drift

### 5. **API Integration** (`apps/api/trainrail_api/main.py`)

- ✅ `environments` router already registered
- ✅ All Feature 4 endpoints accessible via FastAPI
- ✅ Security layer (require_api_key) applied to all endpoints

### 6. **Docker Integration**

- ✅ Dockerfile.api includes all dependencies (no changes needed)
- ✅ Dockerfile.worker includes API models via shared PYTHONPATH
- ✅ docker-compose.yml configured for multi-container deployment
- ✅ Database migrations handled by init_db() on startup

### 7. **Pipeline Integration**

- ✅ demo_e2e.sh updated with Feature 4 requests
  - Lists environment presets
  - Requests recommendations for Llama-2-7B QLoRA training
  - Calls drift analysis endpoint
- ✅ README.md updated with endpoint documentation
- ✅ runbook.md updated with Feature 4 usage examples

### 8. **Testing**

- ✅ 14 comprehensive tests in `tests/test_environment_abstraction_layer.py`
  - 100% pass rate
  - Coverage: presets, recommendations, drift detection, filtering

## How to Use Feature 4

### Local Development

1. **Start the API:**

```bash
cd /path/to/trainrail
& .\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = "apps\api;apps\worker"
python -m uvicorn trainrail_api.main:app --reload --app-dir apps/api
```

2. **List available presets:**

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
  http://127.0.0.1:8000/environments/presets
```

3. **Get recommendations:**

```bash
curl -X POST \
  -H "X-API-Key: trainrail-local-dev-key" \
  -H "Content-Type: application/json" \
  -d '{
    "model_family": "llama-2-7b",
    "recipe_type": "sft",
    "dataset_size": 10000,
    "training_strategy": "qlora",
    "preferred_executor": "container"
  }' \
  http://127.0.0.1:8000/environments/recommend
```

4. **Analyze drift:**

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
  http://127.0.0.1:8000/environments/profiles/{profile_id}/drift-analysis
```

### Docker Deployment

```bash
docker compose -f infra/docker-compose.yml up --build
```

Services automatically include:

- API with all Feature 4 endpoints
- Worker with model access for async operations
- Redis for queue management
- SQLite database with auto-initialization

## Resource Mapping

Feature 4 implements intelligent VRAM requirement calculations:

**Model Families (base VRAM):**

- llama-2-7b: 16GB (base), 10GB (LoRA), 6GB (QLoRA)
- llama-2-13b: 24GB, 14GB, 8GB
- llama-2-70b: 80GB, 48GB, 24GB
- mistral-7b: 16GB, 10GB, 6GB
- code-llama-7b: 16GB, 10GB, 6GB

**Recipe Multipliers:**

- SFT: 1x
- DPO: 2x (requires policy + reference model)
- Preference Optimization: 2.5x

**Training Strategies:**

- Full Fine-tune: 2x base VRAM
- LoRA: 1x base VRAM
- QLoRA: 0.75x base VRAM

**Drift Detection:**

- 7-day rolling window
- 15% success rate drop threshold
- Confidence scoring (0.0-1.0)
- Heuristic cause diagnosis
- Auto-generated remediation steps

## Files Changed

**New Files:**

- `apps/api/trainrail_api/models/environment_preset.py`
- `apps/api/trainrail_api/services/environment_recommender.py`
- `tests/test_environment_abstraction_layer.py`
- `docs/FEATURE4_INTEGRATION.md` (this file)

**Modified Files:**

- `apps/api/trainrail_api/schemas/environments.py` (added 5 schemas)
- `apps/api/trainrail_api/routers/environments.py` (added 3 endpoints)
- `apps/api/trainrail_api/models/__init__.py` (added EnvironmentPreset export)
- `README.md` (added Feature 4 documentation)
- `docs/runbook.md` (added Feature 4 examples)
- `scripts/demo_e2e.sh` (added Feature 4 demo requests)

## Testing Integration

**Unit Tests (100% pass rate):**

```bash
cd d:\trainrail-main
$env:PYTHONPATH = "apps\api;apps\worker"
python -m pytest tests/test_environment_abstraction_layer.py -v
# Results: 14 passed in 0.53s
```

**E2E Pipeline:**

```bash
docker compose -f infra/docker-compose.yml up --build
# In another terminal:
./scripts/demo_e2e.sh
# Demo now includes Feature 4 endpoints
```

## Key Features

✅ **Hardware Abstraction** - Decouple training code from hardware requirements  
✅ **Intelligent Recommendations** - VRAM-aware preset ranking with explanations  
✅ **Drift Detection** - Automated quality monitoring with root cause analysis  
✅ **Scaling Support** - From DEVELOPMENT (local) to PRODUCTION (multi-GPU cluster)  
✅ **Framework Agnostic** - Works with PyTorch, JAX, TensorFlow stacks  
✅ **Database Backed** - Full validation history and audit trail  
✅ **Well Tested** - 14 comprehensive tests with 100% pass rate

## Next Steps

1. **Pre-populate Presets** - Load hardware tiers via admin API or migration script
2. **Feature 5** - Implement Unified Training UX/API
3. **Monitoring** - Add Feature 4 metrics to dashboard
4. **Performance Tuning** - Optimize recommendation scoring for large preset libraries

## Troubleshooting

**Issue: API won't start**

- Ensure Python 3.11+ (Project requires 3.11+)
- Check PYTHONPATH includes both apps/api and apps/worker
- Verify all dependencies installed: `pip install -r requirements.txt`

**Issue: Endpoints return 404**

- Confirm environments router is imported in main.py
- Check Security layer (require_api_key) - requests must include X-API-Key header
- Review router prefix (/environments) in actual requests

**Issue: Tests fail**

- Ensure SQLite database exists (auto-created by init_db())
- Check file permissions on database directory
- Run pytest with: `$env:PYTHONPATH = "apps\api;apps\worker"`

## Architecture

```
Feature 4: Environment Abstraction Layer
├── Models (EnvironmentPreset SQLModel)
├── Services (Recommendation Engine + Drift Detection)
├── Schemas (Pydantic Request/Response Validation)
├── Routers (3 FastAPI Endpoints)
├── Tests (14 comprehensive tests, 100% pass)
└── Documentation (README, Runbook, this guide)

Integration Points:
├── FastAPI (main.py) - Router registration ✅
├── SQLModel (db.py) - Database initialization ✅
├── Docker (Dockerfile.api/worker) - Container builds ✅
├── Pipeline (demo_e2e.sh) - Demo requests ✅
└── CI/CD - Ready for GitHub Actions/etc
```

## Support

For questions or issues with Feature 4 integration:

1. Check `docs/runbook.md` for operational examples
2. Review test cases in `tests/test_environment_abstraction_layer.py`
3. Examine service logic in `apps/api/trainrail_api/services/environment_recommender.py`
4. Consult `docs/phase2-roadmap.md` for Track B context
