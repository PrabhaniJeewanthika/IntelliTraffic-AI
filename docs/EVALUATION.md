# Evaluation

No accuracy on real roads has been measured yet. The numbers for the report have to come from labelled local videos that were not used for training.

## Violations

Write one row per real violation. List videos without violations with an empty type, because they show false alarms.

```csv
video,type,seconds
junction-day-01.mp4,RED_LIGHT,12.4
junction-day-01.mp4,WRONG_WAY,40.0
junction-night-02.mp4,,
```

```bash
python -m trafficai evaluate labels.csv --scene scene.json --weights yolo11n.onnx
```

This prints true positives, false positives, false negatives, precision, recall and F1 for each type. A detection counts when it is within two seconds of the real event, and each event counts once. Run it separately for day and night, rain and clear, light and heavy traffic.

## Other measurements

| Question | Measure | Where |
| --- | --- | --- |
| Vehicle and helmet detection | Precision, recall, mAP | `training/train.py`, on the test split |
| Speed | MAE, RMSE, percentage error, bias | `trafficai.evaluation.speed_errors`, against radar or GPS |
| Plates | Whole-plate and character accuracy, share of wrong plates | `trafficai.evaluation.plate_accuracy` |
| Processing speed | Video seconds and processing seconds | Stored with every job |
| Effect of the officer review (RQ5) | Share of rejected cases | Overview page |
| Usability | System Usability Scale | Questionnaire |

The share of **wrong** plates matters more than the share of unread ones: an unread plate goes to an officer, a wrong one can reach an innocent owner.
