# eval · วัดคุณภาพ

| ชุด | สคริปต์ | ไฟล์ผล |
|---|---|---|
| Validation 500 ภาพ | [`../train/val_eval.py`](../train/val_eval.py) | `results/train/val_predictions.jsonl` |
| ชุดวัดผลลับ 200 ภาพ | [`../loadgen/loadgen.py`](../loadgen/loadgen.py) คำสั่งย่อย `eval` | `results/quality/baseline_predictions.jsonl` · `predictions.jsonl` |

```bash
python3 ai/train/val_eval.py
python3 ai/loadgen/loadgen.py eval --model base
python3 ai/loadgen/loadgen.py eval --model stormeye
```

ทุกคำขอผ่าน NGINX `http://127.0.0.1:8080` ตามลำดับ `ORDER` ส่งพร้อมกัน 4 คำขอ รายการละ 1 ครั้ง ไม่ส่งซ้ำ
