# Models

Model files are not in the repository. The worker loads `.onnx` files.

## Vehicle detection

Either download `yolo11n-onnx` from the artifacts of the latest CI run on GitHub, or export it on a computer with PyTorch:

```bash
pip install -e "./ai_engine[vision,train]"
cd ai_engine && python training/check_export.py yolo11n.pt
```

Copy the file to `backend/var/models/yolo11n.onnx` and set `DETECTOR=yolo` in `backend/.env`.

The standard model knows cars, motorcycles, buses, trucks and bicycles. It does **not** know three-wheelers, which need a model trained with local pictures. Name that class `three-wheeler`.

## Your own models

| Setting | Class names that are recognised |
| --- | --- |
| `YOLO_WEIGHTS` | `car`, `van`, `motorcycle`, `bus`, `truck`, `lorry`, `bicycle`, `three-wheeler` |
| `PLATE_WEIGHTS` | `plate`, `license-plate`, `number-plate` |
| `HELMET_WEIGHTS` | `no-helmet`, `without helmet` |
| `SEAT_BELT_WEIGHTS` | `no-seatbelt`, `without_seatbelt` |
| `PHONE_WEIGHTS` | `phone`, `cell phone`, `using-phone` |

Helmet, seat belt and phone models see a crop of the vehicle, so train them on such crops. Without a plate model, plates are found by their edges, which is clearly weaker on real traffic.

1. Name the pictures `<video>__<frame>.jpg` and label them in YOLO format.
2. Split them: `python training/split_by_video.py dataset/`. Frames of one video stay together, otherwise the test result is too good to be true.
3. Train on a GPU, for example in Google Colab: `python training/train.py data.yaml --name helmet`.

Number plates are read with PaddleOCR's PP-OCR models, which are installed with the package.

Ultralytics YOLO is licensed under AGPL-3.0. Check what that means before any use outside the university.
