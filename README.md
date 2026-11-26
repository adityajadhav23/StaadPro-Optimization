# StaadOpt: optimised steel portal frames with STAAD.Pro export

First working version (v0.1). Enter frame parameters in a React page, the Python backend
optimises the plate sizes with a genetic algorithm, and you download a STAAD.Pro `.std` file.

## Run it

Backend (Python 3.11+):

    cd backend
    pip install -r requirements.txt
    uvicorn app:app --port 8000

Frontend (Node 18+):

    cd frontend
    npm install
    npm run dev          # http://localhost:5173 (calls the API on port 8000)
    # or: npm run build, then the backend serves the UI at http://localhost:8000

## What is in it

| Path | What it does |
| --- | --- |
| `backend/staadopt/std_parser.py` | Reads `.std` files: joints, members, TAPERED properties, supports, loads, combinations, parameters. Recovers span, height, bay, slope and sections from a gable frame. |
| `backend/staadopt/std_exporter.py` | Writes a `.std` file in the same layout as the Flexipol sample (AISC 360-10 ASD CHECK CODE, steel take-off). |
| `backend/staadopt/loads.py` | Dead, live and 4 wind cases from the form inputs, plus ASD combinations. Wind coefficients are placeholders until the IS 875 Part 3 module is written. |
| `backend/staadopt/analysis.py` | 2D stiffness analysis; each tapered member split into 8 segments. About 6 ms per design. |
| `backend/staadopt/checks.py` | Simplified AISC 360-10 ASD checks (compression, tension, F5 flexure with LTB, shear, H1-1), deflection and sway. |
| `backend/staadopt/optimizer.py` | Genetic algorithm over 14 discrete plate-size variables, including the rafter incline (splice) point. |
| `backend/staadopt/ml.py` | Design predictor (k-nearest neighbours on `data/dataset.csv`). Seeds the GA. Will be replaced by LightGBM / MLP once there is more data. |
| `backend/generate_dataset.py` | Generates optimised frames + `.std` files, or adds your own `.std` files to the dataset. |
| `backend/data/` | `dataset.csv` (sample file + 10 generated frames) and `std/` with the 10 generated `.std` files. |
| `frontend/` | React UI: form, `.std` upload, frame drawing, member table, convergence, comparison, downloads. |

## Dataset

    python generate_dataset.py --n 10                    # 10 more random optimised frames
    python generate_dataset.py --from-std /path/to/files # add your real STAAD files

## Limits of v0.1

- The design checks are simplified and not yet compared with STAAD's CHECK CODE. Treat every result
  as a preliminary design and verify it in STAAD.Pro.
- Wind uses fixed placeholder pressure coefficients. Seismic and crane loads are not generated yet.
- Columns are prismatic; rafters taper (eave and ridge segments). Single-span symmetric gable frames only.
